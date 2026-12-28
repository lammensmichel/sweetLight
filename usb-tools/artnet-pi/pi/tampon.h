/* tampon.h : memoire tampon anti-saccades (Wi-Fi). Les trames arrivent par a-coups ; on les rejoue
 * a leur rythme d'origine, avec un retard fixe (tampon_ms). 0 = desactive (sortie immediate).
 * L'appelant tient le verrou. Temps en microsecondes (horloge monotone). */
#ifndef TAMPON_H
#define TAMPON_H
#include <stdint.h>
#include <string.h>
#define TP_N 32
#define TP_L 512
typedef struct {
    uint8_t  d[TP_N][TP_L];
    uint64_t t[TP_N];                 /* date de sortie prevue */
    int      tete, nb;
    double   ligne, per;              /* date theorique d'envoi de la derniere trame, periode estimee */
    uint64_t arr, sor;                /* derniere arrivee, derniere sortie */
    uint64_t fen_t; int fen_n;        /* fenetre d'estimation de la periode */
    uint64_t st_t; uint32_t ga, gs, max_a, max_s;   /* trous max (us) : en cours, et fenetre finie */
    unsigned tard;                    /* trames arrivees apres leur date de sortie */
} Tampon;

static inline void tp_stat(Tampon *p, uint64_t now)
{
    if (now - p->st_t >= 5000000ULL) { p->max_a = p->ga; p->max_s = p->gs; p->ga = p->gs = 0; p->st_t = now; }
}
static inline void tp_vide(Tampon *p) { memset(p, 0, sizeof *p); }

/* recopie dans out la derniere trame dont l'heure est venue ; renvoie le nombre de trames sorties */
static inline int tp_sort(Tampon *p, uint8_t *out, uint64_t now)
{
    int k = 0;
    while (p->nb > 0 && p->t[p->tete] <= now) {
        memcpy(out, p->d[p->tete], TP_L);
        p->tete = (p->tete + 1) % TP_N; p->nb--; k++;
    }
    if (k) {
        if (p->sor && now - p->sor < 1000000ULL && now - p->sor > p->gs) p->gs = (uint32_t)(now - p->sor);
        p->sor = now;
    }
    tp_stat(p, now);
    return k;
}

static inline void tp_entre(Tampon *p, uint8_t *out, const uint8_t *src, int len, uint64_t now, int ms)
{
    uint64_t dt = p->arr ? now - p->arr : 0;
    int reprise = !p->arr || dt > 600000ULL;
    if (!reprise && dt > p->ga) p->ga = (uint32_t)dt;
    p->arr = now;
    if (len > TP_L) len = TP_L;
    if (p->per < 1) p->per = 50000;
    if (reprise) { p->ligne = (double)now; p->fen_t = now; p->fen_n = 0; }
    else {
        if (++p->fen_n >= 20 && now - p->fen_t >= 3000000ULL) {      /* periode moyenne sur 3 s */
            double m = (double)(now - p->fen_t) / p->fen_n;
            p->per = (m > p->per * 1.3 || m < p->per * 0.7) ? m : p->per * 0.7 + m * 0.3;
            p->fen_t = now; p->fen_n = 0;
        }
        p->ligne += p->per;
        double ecart = (double)now - p->ligne;
        if (ecart <= 0) p->ligne = (double)now;                      /* plus tot que prevu : nouvelle reference */
        else if (ecart > 400000) p->ligne = (double)now;             /* la source a ralenti */
        else p->ligne += ecart * 0.04;                               /* suit doucement la derive */
    }
    if (ms <= 0) {                                                   /* tampon coupe */
        p->nb = 0;
        memcpy(out, src, (size_t)len); memset(out + len, 0, (size_t)(TP_L - len));
        if (p->sor && now - p->sor < 1000000ULL && now - p->sor > p->gs) p->gs = (uint32_t)(now - p->sor);
        p->sor = now; tp_stat(p, now);
        return;
    }
    uint64_t due = (uint64_t)p->ligne + (uint64_t)ms * 1000ULL;
    if (due < now) { due = now; p->tard++; }
    if (p->nb == TP_N) { p->tete = (p->tete + 1) % TP_N; p->nb--; }  /* plein : la plus vieille saute */
    int i = (p->tete + p->nb) % TP_N;
    if (p->nb > 0) { uint64_t av = p->t[(p->tete + p->nb - 1) % TP_N]; if (due < av) due = av; }  /* jamais dans le desordre */
    memcpy(p->d[i], src, (size_t)len); memset(p->d[i] + len, 0, (size_t)(TP_L - len));
    p->t[i] = due; p->nb++;
}
#endif
