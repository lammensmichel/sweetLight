/*
 * artnet2dmx  --  Art-Net  ->  Enttec Open DMX USB (FTDI FT232) DMX512 node
 *
 * Cible : Raspberry Pi + interface "Enttec Open DMX USB" (VID:PID 0403:6001)
 *         vue par le noyau comme /dev/ttyUSB0 (driver ftdi_sio).
 *
 * - Ecoute l'Art-Net en UDP sur le port 6454 (toutes interfaces).
 * - Repond a l'ArtPoll par un ArtPollReply (le logiciel Sweetlight/TLC
 *   detecte alors le noeud automatiquement).
 * - Genere en continu la trame DMX512 (BREAK + MAB + start code + 512 canaux)
 *   sur le port serie a 250000 bauds 8N2, cadence reglable (~40 Hz).
 *
 * Sortie optionnelle EFK D512S (boitier USB de Sweetlight, VID:PID 1069:1044), option -D :
 * protocole releve par capture usbmon de Sweetlight 9.4.7 -> D512S (2026-10-14) : configuration 1,
 * son unique interface (numero 1, lu dans le descripteur), puis par trame 512 octets de DMX BRUT (octet 0 = canal 1, pas de start code, pas
 * d'en-tete, pas de chiffrement) ecrits DEUX fois sur l'EP bulk 0x01, suivis d'une lecture de
 * 512 octets sur l'EP bulk 0x82 (entree DMX). Aucune requete "vendor". Le D512S tourne dans son
 * propre thread : l'Enttec et le D512S sont independants (l'un peut etre absent).
 * Le fichier <etat>.d512s-off (cf -s) fait lacher le D512S (bascule vers VirtualHere,
 * voir d512s-mode.sh).
 *
 * Dependances : libftdi1 (Enttec, -L), libusb-1.0 (D512S).
 *
 * Build :  make
 *
 * Usage :  ./artnet2dmx [options]
 *   -d <dev>        peripherique serie          (defaut /dev/ttyUSB0)
 *   -u <univers>    port-address Art-Net 0..32767 (defaut 0)
 *   -f <fps>        trames DMX par seconde 1..44 (defaut 40)
 *   -t <ms>         timeout perte de signal      (defaut 3000, 0 = jamais)
 *   -z              a l'expiration du timeout : blackout (defaut : fige)
 *   -n <nom>        nom court du noeud pour l'ArtPollReply
 *   -v              verbeux (stats 1x/s)
 *   -h              aide
 */

#define _GNU_SOURCE
#include "tampon.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include <stdbool.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>
#include <signal.h>
#include <time.h>
#include <dirent.h>
#include <pthread.h>
#include <sys/ioctl.h>
#include <sys/socket.h>
#include <arpa/inet.h>
#include <net/if.h>
#include <ifaddrs.h>

#include <asm/termbits.h>   /* struct termios2, BOTHER, CSTOPB, ... */
#include <asm/ioctls.h>     /* TCGETS2, TCSETS2, TIOCSBRK, TIOCCBRK */
#include <linux/serial.h>   /* struct serial_struct, ASYNC_LOW_LATENCY */
#include <libftdi1/ftdi.h>  /* mode -L : acces USB direct + BREAK materiel */
#include <libusb-1.0/libusb.h>  /* sortie D512S (-D) */

#ifndef TIOCSBRK
#define TIOCSBRK 0x5427
#endif
#ifndef TIOCCBRK
#define TIOCCBRK 0x5428
#endif

/* ------------------------------------------------------------------ */

#define ARTNET_PORT      6454
#define DMX_SLOTS        512
#define OP_POLL          0x2000
#define OP_POLLREPLY     0x2100
#define OP_DMX           0x5000

static volatile sig_atomic_t g_run = 1;

/* tampon DMX partage entre le thread reseau et le thread DMX */
static pthread_mutex_t g_lock = PTHREAD_MUTEX_INITIALIZER;
static uint8_t  g_dmx[DMX_SLOTS];          /* niveaux courants (sans start code) */
static uint64_t g_last_rx_ms = 0;          /* date du dernier ArtDmx accepte    */
static uint64_t g_pkts = 0;                /* compteur paquets DMX acceptes     */
static unsigned g_pps = 0;                 /* paquets/seconde (maj 1x/s)        */
static char     g_src[16] = "-";           /* IP source du dernier ArtDmx pris  */
/* Console écoutée (choisie sur la page web, persistée) : 0 = toutes,
 * 1 = dot2 / grandMA (adressage Art-Net 2.x), 2 = Sweetlight (toute autre adresse).
 * Évite le mélange quand deux consoles envoient le même univers. */
static int      g_srcmode = 0;
static int      g_tampon = 120;            /* memoire tampon anti-saccades, ms (0 = coupee) */
static Tampon   g_tp, g_tp2;               /* Enttec, D512S */
static int      g_dev_ok = 0;              /* 1 = interface DMX ouverte et OK   */

/* config */
static char     o_dev[64]  = "/dev/ttyUSB0";
static volatile int g_dev_reopen = 0;      /* 1 = le thread DMX doit rouvrir o_dev */
static int      o_universe = 0;
static int      o_fps      = 40;
static long     o_timeout  = 3000;
static bool     o_blackout = false;
static bool     o_verbose  = false;
static bool     o_libftdi  = false;        /* -L : backend libftdi (BREAK materiel) */
static bool     o_base1    = false;        /* -1 : numerotation 1-indexee (style Sweetlight) */
static int      o_http     = 9090;         /* port moniteur web, 0 = desactive  */
static const char *o_state = NULL;         /* fichier ou persister l'univers    */
static char     o_name[18] = "PiDMX";

/* sortie D512S (-D) : univers propre, tampon propre */
#define D512S_VID 0x1069
#define D512S_PID 0x1044
static int      o_d512s_univ = -1;         /* -1 = desactive                    */
static uint8_t  g_dmx2[DMX_SLOTS];
static uint64_t g_last_rx2_ms = 0;
static int      g_d512s_ok = 0;            /* 1 = D512S ouvert et trames OK     */
static char     g_d512s_off[300] = "";     /* fichier-interrupteur (<etat>.d512s-off) */
static int      g_d512s_if = 1;            /* numero d'interface (lu dans le descripteur) */

static struct ftdi_context *g_ftdi = NULL;

/* ------------------------------------------------------------------ */

static uint64_t now_us(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000ULL + (uint64_t)ts.tv_nsec / 1000ULL;
}

static uint64_t now_ms(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000u + ts.tv_nsec / 1000000u;
}

static void sleep_us(long us)
{
    struct timespec ts = { us / 1000000, (us % 1000000) * 1000 };
    nanosleep(&ts, NULL);
}

static void on_sig(int s) { (void)s; g_run = 0; }

static void save_state(void)
{
    if (!o_state) return;
    FILE *f = fopen(o_state, "w");
    if (f) { fprintf(f, "u=%d\nd=%s\nm=%d\nt=%d\n", o_universe, o_dev, g_srcmode, g_tampon); fclose(f); }
}

static void load_state(void)
{
    if (!o_state) return;
    FILE *f = fopen(o_state, "r");
    if (!f) return;
    char line[80];
    while (fgets(line, sizeof line, f)) {
        if (!strncmp(line, "u=", 2)) {
            int v = atoi(line + 2);
            if (v >= 0 && v <= 32767) o_universe = v;
        } else if (!strncmp(line, "m=", 2)) {
            int v = atoi(line + 2);
            if (v >= 0 && v <= 2) g_srcmode = v;
        } else if (!strncmp(line, "t=", 2)) {
            int v = atoi(line + 2);
            if (v >= 0 && v <= 300) g_tampon = v;
        } else if (!strncmp(line, "d=", 2)) {
            char *nl = strchr(line, '\n'); if (nl) *nl = 0;
            if (!strncmp(line + 2, "/dev/", 5))
                snprintf(o_dev, sizeof o_dev, "%s", line + 2);
        }
    }
    fclose(f);
}

/* liste les peripheriques serie plausibles dans /dev (ttyUSB*, ttyACM*, dmx*) */
static int list_devs(char *out, size_t cap)
{
    DIR *d = opendir("/dev");
    if (!d) return 0;
    struct dirent *e;
    int n = 0;
    size_t len = 0;
    len += (size_t)snprintf(out, cap, "[");
    while ((e = readdir(d))) {
        if (strncmp(e->d_name, "ttyUSB", 6) && strncmp(e->d_name, "ttyACM", 6) &&
            strncmp(e->d_name, "dmx", 3))
            continue;
        len += (size_t)snprintf(out + len, cap - len, "%s\"/dev/%s\"",
                                n ? "," : "", e->d_name);
        n++;
    }
    snprintf(out + len, cap - len, "]");
    closedir(d);
    return n;
}

/* ------------------------------------------------------------------ */
/*  Backend libftdi (-L) : acces USB direct, BREAK genere par le FT232 */
/* ------------------------------------------------------------------ */

#define FD_FTDI 4242    /* pseudo-fd : on est en mode libftdi              */

static int ftdi_open_dev(void)
{
    if (g_ftdi) { ftdi_usb_close(g_ftdi); ftdi_free(g_ftdi); g_ftdi = NULL; }
    g_ftdi = ftdi_new();
    if (!g_ftdi) return -1;
    if (ftdi_usb_open(g_ftdi, 0x0403, 0x6001) < 0) {
        fprintf(stderr, "artnet2dmx: ftdi_usb_open: %s\n",
                ftdi_get_error_string(g_ftdi));
        ftdi_free(g_ftdi); g_ftdi = NULL; return -1;
    }
    ftdi_usb_reset(g_ftdi);
    ftdi_set_baudrate(g_ftdi, 250000);
    ftdi_set_line_property(g_ftdi, BITS_8, STOP_BIT_2, NONE);
    ftdi_setflowctrl(g_ftdi, SIO_DISABLE_FLOW_CTRL);
    ftdi_set_latency_timer(g_ftdi, 1);
    ftdi_usb_purge_buffers(g_ftdi);
    return 0;
}

static int ftdi_send_frame(const uint8_t *levels)
{
    uint8_t frame[1 + DMX_SLOTS];
    frame[0] = 0;
    memcpy(frame + 1, levels, DMX_SLOTS);

    if (ftdi_set_line_property2(g_ftdi, BITS_8, STOP_BIT_2, NONE, BREAK_ON) < 0)
        return -1;
    sleep_us(150);                                 /* BREAK >= 92us */
    if (ftdi_set_line_property2(g_ftdi, BITS_8, STOP_BIT_2, NONE, BREAK_OFF) < 0)
        return -1;
    sleep_us(12);                                  /* MAB >= 8us */
    int w = ftdi_write_data(g_ftdi, frame, (int)sizeof frame);
    return (w == (int)sizeof frame) ? 0 : -1;
}

/* ------------------------------------------------------------------ */
/*  Port serie : 250000 bauds, 8 bits, pas de parite, 2 stops (8N2)   */
/* ------------------------------------------------------------------ */

static int serial_open(const char *dev)
{
    if (o_libftdi)
        return ftdi_open_dev() == 0 ? FD_FTDI : -1;

    int fd = open(dev, O_RDWR | O_NOCTTY | O_CLOEXEC);
    if (fd < 0) { perror("open(serie)"); return -1; }

    struct termios2 t;
    if (ioctl(fd, TCGETS2, &t) < 0) { perror("TCGETS2"); close(fd); return -1; }

    t.c_cflag &= ~(CBAUD | CSIZE | PARENB | CRTSCTS);
    t.c_cflag |= BOTHER | CS8 | CSTOPB | CLOCAL | CREAD;   /* 8N2, pas de modem ctrl */
    t.c_ispeed = 250000;
    t.c_ospeed = 250000;

    t.c_iflag = 0;                       /* raw */
    t.c_oflag = 0;
    t.c_lflag = 0;
    t.c_cc[VMIN]  = 0;
    t.c_cc[VTIME] = 0;

    if (ioctl(fd, TCSETS2, &t) < 0) { perror("TCSETS2"); close(fd); return -1; }

    /* low-latency : reduit le timer FTDI (best effort) */
    struct serial_struct ss;
    if (ioctl(fd, TIOCGSERIAL, &ss) == 0) {
        ss.flags |= ASYNC_LOW_LATENCY;
        ioctl(fd, TIOCSSERIAL, &ss);
    }
    return fd;
}

/* change la vitesse du port (termios2 BOTHER, debit arbitraire) */
static int set_speed(int fd, unsigned baud)
{
    struct termios2 t;
    if (ioctl(fd, TCGETS2, &t) < 0) return -1;
    t.c_cflag &= ~CBAUD;
    t.c_cflag |= BOTHER;
    t.c_ispeed = baud;
    t.c_ospeed = baud;
    return ioctl(fd, TCSETS2, &t);
}

/* Emet une trame DMX complete : BREAK + MAB + startcode(0) + 512 octets.
 * BREAK genere par commutation de vitesse (pas de TIOCSBRK, qui echoue sur
 * certains FT232 via ftdi_sio) : un octet 0x00 a 50000 bauds = 9 bits bas
 * (~180us de BREAK) suivis des 2 stops (~40us de MAB). */
static void dmx_close(int fd)
{
    if (o_libftdi) {
        if (g_ftdi) { ftdi_usb_close(g_ftdi); ftdi_free(g_ftdi); g_ftdi = NULL; }
    } else if (fd >= 0) {
        close(fd);
    }
}

static int dmx_send(int fd, const uint8_t *levels)
{
    if (o_libftdi) return ftdi_send_frame(levels);

    uint8_t frame[1 + DMX_SLOTS];
    frame[0] = 0;                                  /* start code DMX512 */
    memcpy(frame + 1, levels, DMX_SLOTS);

    if (set_speed(fd, 50000) < 0) return -1;
    uint8_t brk = 0x00;
    if (write(fd, &brk, 1) != 1) return -1;
    ioctl(fd, TCSBRK, 1);                          /* tcdrain */
    sleep_us(2500);                                /* garantit que l'octet BREAK (200us
                                                     a 50000 bd + latence USB) est
                                                     physiquement sorti avant de changer */

    if (set_speed(fd, 250000) < 0) return -1;
    size_t off = 0, n = sizeof(frame);
    while (off < n) {
        ssize_t w = write(fd, frame + off, n - off);
        if (w < 0) { if (errno == EINTR) continue; return -1; }
        off += (size_t)w;
    }
    ioctl(fd, TCSBRK, 1);                          /* tcdrain avant le prochain BREAK */
    return 0;
}

/* ------------------------------------------------------------------ */
/*  Thread DMX : cadence reguliere                                    */
/* ------------------------------------------------------------------ */

static void *dmx_thread(void *arg)
{
    int fd = *(int *)arg;
    const long period_us = 1000000L / (o_fps > 0 ? o_fps : 40);
    uint8_t local[DMX_SLOTS];
    bool blacked = false;
    int errs = 0;

    memset(local, 0, sizeof(local));

    while (g_run) {
        uint64_t t0 = now_ms();

        if (g_dev_reopen) {                        /* changement de peripherique demande */
            g_dev_reopen = 0;
            g_dev_ok = 0;
            dmx_close(fd);
            fd = serial_open(o_dev);
            fprintf(stderr, "artnet2dmx: sortie -> %s (%s)\n",
                    o_dev, fd >= 0 ? "OK" : "echec");
            if (fd < 0) { sleep_us(1000000); continue; }
        }

        pthread_mutex_lock(&g_lock);
        tp_sort(&g_tp, g_dmx, now_us());
        uint64_t last = g_last_rx_ms;
        bool have_signal = (o_timeout <= 0) || (last != 0 && (t0 - last) < (uint64_t)o_timeout);
        if (have_signal || !o_blackout)
            memcpy(local, g_dmx, DMX_SLOTS);          /* niveaux courants / figes */
        pthread_mutex_unlock(&g_lock);

        if (!have_signal && o_blackout) {
            if (!blacked) { memset(local, 0, sizeof(local)); blacked = true; }
        } else {
            blacked = false;
        }

        if (dmx_send(fd, local) < 0) {
            if (++errs == 1)
                fprintf(stderr, "artnet2dmx: erreur ecriture DMX (%s)\n", strerror(errno));
            g_dev_ok = 0;
            /* le peripherique a peut-etre change de /dev/ttyUSBx (re-enumeration
             * USB) : on ferme et on rouvre en boucle jusqu'a ce que ca reparte */
            dmx_close(fd);
            fd = -1;
            sleep_us(500000);
            while (g_run && fd < 0) {
                fd = serial_open(o_dev);
                if (fd < 0) sleep_us(1000000);
            }
            if (fd >= 0) {
                fprintf(stderr, "artnet2dmx: peripherique %s rouvert, reprise\n", o_dev);
                errs = 0;
            }
            continue;
        }
        errs = 0;
        g_dev_ok = 1;

        long spent_us = (long)(now_ms() - t0) * 1000;
        long rest = period_us - spent_us;
        if (rest > 2000) sleep_us(rest);
    }
    if (fd >= 0) {
        uint8_t z[DMX_SLOTS]; memset(z, 0, sizeof z);
        dmx_send(fd, z);
        dmx_close(fd);
    }
    return NULL;
}

/* ------------------------------------------------------------------ */
/*  Thread D512S (libusb) : meme logique de signal que l'Enttec        */
/* ------------------------------------------------------------------ */

static bool d512s_disabled(void)
{
    return g_d512s_off[0] && access(g_d512s_off, F_OK) == 0;
}

static void d512s_release(libusb_device_handle **h, bool zero)
{
    if (!*h) return;
    if (zero) {
        uint8_t z[DMX_SLOTS]; int tr;
        memset(z, 0, sizeof z);
        libusb_bulk_transfer(*h, 0x01, z, DMX_SLOTS, &tr, 500);
        libusb_bulk_transfer(*h, 0x01, z, DMX_SLOTS, &tr, 500);
    }
    libusb_release_interface(*h, g_d512s_if);
    libusb_close(*h);
    *h = NULL;
    g_d512s_ok = 0;
}

static void *d512s_thread(void *arg)
{
    (void)arg;
    libusb_context *ctx = NULL;
    if (libusb_init(&ctx) != 0) {
        fprintf(stderr, "artnet2dmx: D512S : libusb_init a echoue, sortie D512S desactivee\n");
        return NULL;
    }
    libusb_device_handle *h = NULL;
    const long period_us = 1000000L / (o_fps > 0 ? o_fps : 40);
    uint8_t local[DMX_SLOTS], in[DMX_SLOTS];
    bool blacked = false, said_missing = false, said_off = false;
    memset(local, 0, sizeof local);

    while (g_run) {
        if (d512s_disabled()) {                    /* bascule vers VirtualHere */
            if (h) { d512s_release(&h, false); }
            if (!said_off) {
                fprintf(stderr, "artnet2dmx: D512S lache (%s present : mode VirtualHere)\n", g_d512s_off);
                said_off = true;
            }
            sleep_us(1000000);
            continue;
        }
        said_off = false;

        if (!h) {
            h = libusb_open_device_with_vid_pid(ctx, D512S_VID, D512S_PID);
            if (!h) {
                if (!said_missing)
                    fprintf(stderr, "artnet2dmx: D512S introuvable (1069:1044) - debranche, ou pris "
                                    "par VirtualHere (sudo d512s-mode.sh artnet) ; nouvel essai chaque seconde\n");
                said_missing = true;
                sleep_us(1000000);
                continue;
            }
            libusb_set_auto_detach_kernel_driver(h, 1);
            int r = libusb_set_configuration(h, 1);
            if (r != 0 && r != LIBUSB_ERROR_BUSY)
                fprintf(stderr, "artnet2dmx: D512S : set_configuration : %s\n", libusb_error_name(r));
            /* le D512S a une seule interface, numerotee 1 (pas 0) : on la lit */
            struct libusb_config_descriptor *cd = NULL;
            if (libusb_get_active_config_descriptor(libusb_get_device(h), &cd) == 0 && cd) {
                if (cd->bNumInterfaces > 0 && cd->interface[0].num_altsetting > 0)
                    g_d512s_if = cd->interface[0].altsetting[0].bInterfaceNumber;
                libusb_free_config_descriptor(cd);
            }
            r = libusb_claim_interface(h, g_d512s_if);
            if (r != 0) {
                if (!said_missing)
                    fprintf(stderr, "artnet2dmx: D512S occupe (%s) - VirtualHere l'utilise-t-il ? "
                                    "(sudo d512s-mode.sh artnet)\n", libusb_error_name(r));
                said_missing = true;
                libusb_close(h); h = NULL;
                sleep_us(2000000);
                continue;
            }
            said_missing = false;
            fprintf(stderr, "artnet2dmx: D512S ouvert (interface %d), univers Art-Net %d\n",
                    g_d512s_if, o_d512s_univ);
        }

        uint64_t t0 = now_ms();
        pthread_mutex_lock(&g_lock);
        tp_sort(&g_tp2, g_dmx2, now_us());
        uint64_t last = g_last_rx2_ms;
        bool have_signal = (o_timeout <= 0) || (last != 0 && (t0 - last) < (uint64_t)o_timeout);
        if (have_signal || !o_blackout)
            memcpy(local, g_dmx2, DMX_SLOTS);
        pthread_mutex_unlock(&g_lock);
        if (!have_signal && o_blackout) {
            if (!blacked) { memset(local, 0, sizeof local); blacked = true; }
        } else {
            blacked = false;
        }

        /* comme Sweetlight : la trame deux fois, puis lecture de l'entree DMX */
        int tr = 0;
        int r = libusb_bulk_transfer(h, 0x01, local, DMX_SLOTS, &tr, 1000);
        if (r == 0) r = libusb_bulk_transfer(h, 0x01, local, DMX_SLOTS, &tr, 1000);
        if (r == 0) {
            int r2 = libusb_bulk_transfer(h, 0x82, in, DMX_SLOTS, &tr, 50);
            if (r2 != 0 && r2 != LIBUSB_ERROR_TIMEOUT && r2 != LIBUSB_ERROR_OVERFLOW) r = r2;
        }
        if (r != 0) {
            fprintf(stderr, "artnet2dmx: D512S : erreur USB %s - reconnexion\n", libusb_error_name(r));
            d512s_release(&h, false);
            sleep_us(500000);
            continue;
        }
        g_d512s_ok = 1;

        long rest = period_us - (long)(now_ms() - t0) * 1000;
        if (rest > 2000) sleep_us(rest);
    }
    d512s_release(&h, true);
    libusb_exit(ctx);
    return NULL;
}

/* ------------------------------------------------------------------ */
/*  Reseau : Art-Net                                                  */
/* ------------------------------------------------------------------ */

static uint32_t local_ipv4(void)
{
    struct ifaddrs *ifa, *p;
    uint32_t ip = htonl(0x7f000001);
    if (getifaddrs(&ifa) == 0) {
        for (p = ifa; p; p = p->ifa_next) {
            if (!p->ifa_addr || p->ifa_addr->sa_family != AF_INET) continue;
            if (p->ifa_flags & IFF_LOOPBACK) continue;
            ip = ((struct sockaddr_in *)p->ifa_addr)->sin_addr.s_addr;
            break;
        }
        freeifaddrs(ifa);
    }
    return ip;
}

static void send_pollreply(int sock, const struct sockaddr_in *to)
{
    uint8_t r[239];
    memset(r, 0, sizeof(r));
    memcpy(r, "Art-Net\0", 8);
    r[8] = OP_POLLREPLY & 0xff;
    r[9] = OP_POLLREPLY >> 8;

    uint32_t ip = local_ipv4();
    memcpy(r + 10, &ip, 4);                 /* IP */
    r[14] = ARTNET_PORT & 0xff;             /* port 0x1936 LE */
    r[15] = ARTNET_PORT >> 8;

    r[18] = 0; r[19] = 0;                   /* NetSwitch / SubSwitch */
    r[20] = 0x00; r[21] = 0xff;             /* Oem */
    r[23] = 0xd2;                           /* Status1 : indicators + prog par reseau */
    r[24] = 0x50; r[25] = 0x1a;             /* ESTA code "PI" ~ perso */

    snprintf((char *)(r + 26), 18, "%s", o_name);        /* ShortName  */
    if (o_d512s_univ >= 0)
        snprintf((char *)(r + 44), 64, "artnet2dmx %s Enttec univ %d + D512S univ %d",
                 o_name, o_universe, o_d512s_univ);                        /* LongName */
    else
        snprintf((char *)(r + 44), 64, "artnet2dmx %s univ %d", o_name, o_universe);

    r[173] = 1;                             /* NumPorts = 1 */
    r[174] = 0x80;                          /* PortType[0] : sortie DMX512 */
    r[182] = 0x80;                          /* GoodOutput[0] : donnees transmises */
    r[190] = (uint8_t)(o_universe & 0x0f);  /* SwOut[0] */
    if (o_d512s_univ >= 0) {                /* 2e port : le D512S */
        r[173] = 2;
        r[175] = 0x80;
        r[183] = 0x80;
        r[191] = (uint8_t)(o_d512s_univ & 0x0f);
    }
    r[212] = 1;                             /* Style : StNode */

    sendto(sock, r, sizeof(r), 0, (const struct sockaddr *)to, sizeof(*to));
}

/* ------------------------------------------------------------------ */
/*  Moniteur web : petit serveur HTTP, page + JSON /dmx               */
/* ------------------------------------------------------------------ */

static const char HTML_PAGE[] =
"<!doctype html><html lang=fr><head><meta charset=utf-8>"
"<meta name=viewport content='width=device-width,initial-scale=1'>"
"<title>artnet2dmx moniteur</title><style>"
"*{box-sizing:border-box}body{margin:0;background:#111;color:#ddd;"
"font:13px/1.4 system-ui,sans-serif}"
"header{padding:10px 14px;background:#1a1a1a;position:sticky;top:0;"
"display:flex;flex-wrap:wrap;gap:14px;align-items:center;border-bottom:1px solid #333}"
"header b{color:#fff}.k{color:#888}.ok{color:#4caf50}.no{color:#e57373}"
"input{width:70px;background:#000;color:#fff;border:1px solid #444;border-radius:4px;padding:3px 5px;font:inherit}"
"button{background:#2a6;color:#fff;border:0;border-radius:4px;padding:4px 10px;font:inherit;cursor:pointer}"
"button:active{background:#185}"
"#grid{display:grid;grid-template-columns:repeat(16,1fr);gap:2px;padding:8px}"
"@media(min-width:900px){#grid{grid-template-columns:repeat(32,1fr)}}"
".c{background:#000;border-radius:3px;padding:3px 1px;text-align:center;"
"font-variant-numeric:tabular-nums;overflow:hidden}"
".c .n{font-size:9px;color:#666;display:block}.c .v{font-size:12px;color:#fff}"
"select{background:#000;color:#fff;border:1px solid #444;border-radius:4px;padding:3px 5px;font:inherit}"
"</style></head><body>"
"<header><span><b>artnet2dmx</b></span>"
"<span class=k>console</span><select id=msel style='font-weight:bold'>"
"<option value=0>Toutes</option><option value=1>dot2 / grandMA</option>"
"<option value=2>Sweetlight</option></select>"
"<span class=k>tampon</span><select id=tsel title='lisse les a-coups du Wi-Fi ; ajoute ce retard'>"
"<option value=0>coupe</option><option value=60>60 ms</option><option value=90>90 ms</option><option value=120>120 ms</option><option value=150>150 ms</option><option value=200>200 ms</option><option value=300>300 ms</option></select>"
"<span class=k>trou max</span> <b id=trou>-</b>"
"<span class=k>univers</span><input id=uni type=number min=0 max=32767 title='le meme numero que dans Sweetlight, dot2 ou grandMA3'><span class=k id=memo></span>"
"<button id=setu>OK</button>"
"<span class=k>sortie</span><select id=dsel></select><button id=setd>OK</button>"
"<span class=k>source</span> <b id=src>-</b>"
"<span class=k>paquets/s</span> <b id=pps>0</b>"
"<span class=k>signal</span> <b id=sig>-</b>"
"<span class=k>interface</span> <b id=dev>-</b>"
"<span class=k>D512S</span> <b id=d5>-</b></header>"
"<div id=grid></div>"
"<script>"
"const U=document.getElementById('uni'),D=document.getElementById('dsel');"
"let uEdit=0,dEdit=0,devsLoaded=false;"
"U.addEventListener('input',()=>uEdit=Date.now());"
"D.addEventListener('change',()=>dEdit=Date.now());"
"document.getElementById('setu').onclick=async()=>{"
"const r=await(await fetch('set?u='+encodeURIComponent(U.value))).json();"
"U.value=r.u;uEdit=0;};"
"document.getElementById('setd').onclick=async()=>{"
"const r=await(await fetch('setdev?d='+D.value)).json();"    /* chemin /dev/xxx : pas d'encodage */
"dEdit=0;};"
"async function loadDevs(){try{const l=await(await fetch('devs')).json();"
"const keep=D.value;D.innerHTML='';"
"l.forEach(p=>{const o=document.createElement('option');o.value=p;o.textContent=p;D.appendChild(o);});"
"if(keep&&l.includes(keep))D.value=keep;devsLoaded=true;}catch(e){}}"
"loadDevs();setInterval(loadDevs,8000);"
"const T=document.getElementById('tsel');let tEdit=0;T.onchange=async()=>{tEdit=Date.now();const r=await(await fetch('settampon?t='+T.value)).json();T.value=r.t;};"
"const M=document.getElementById('msel');let mEdit=0;"
"M.onchange=async()=>{mEdit=Date.now();const r=await(await fetch('setsrc?m='+M.value)).json();M.value=r.m;};"
"const g=document.getElementById('grid');let cells=[];"
"for(let i=0;i<512;i++){const d=document.createElement('div');d.className='c';"
"d.innerHTML='<span class=n>'+(i+1)+'</span><span class=v>0</span>';"
"g.appendChild(d);cells.push(d.lastChild);}"
"async function tick(){try{const r=await fetch('dmx',{cache:'no-store'});"
"const j=await r.json();"
"if(Date.now()-uEdit>3000)U.value=j.u;U.min=j.b;document.getElementById('memo').textContent=j.b?'= univers '+j.u+' de ton logiciel':'numero Art-Net';"               /* laisse 3s apres une modif */
"if(devsLoaded&&Date.now()-dEdit>3000&&j.dev!==D.value"
"&&[...D.options].some(o=>o.value===j.dev))D.value=j.dev;"
"if(Date.now()-mEdit>3000)M.value=j.m;if(Date.now()-tEdit>3000)T.value=j.t;{const e=document.getElementById('trou');e.textContent=j.trou_in+' > '+j.trou_out+' ms';e.className=j.trou_out>100?'no':'ok';}"
"document.getElementById('src').textContent=j.src;"
"document.getElementById('pps').textContent=j.pps;"
"const dv=document.getElementById('dev');"
"dv.textContent=j.dev+(j.devok?' \\u2014 connectee':' \\u2014 DECONNECTEE');"
"dv.className=j.devok?'ok':'no';"
"const d5=document.getElementById('d5');"
"if(j.d512s<0){d5.textContent='desactive';d5.className='k';}"
"else{d5.textContent='univers '+j.d512s+(j.d512sok?' \\u2014 connecte':' \\u2014 DECONNECTE / VirtualHere');d5.className=j.d512sok?'ok':'no';}"
"const s=document.getElementById('sig');const live=j.pps>0&&j.age<3000;"
"if(live){s.textContent='OK ('+j.age+'ms)';s.className='ok';}"
"else{s.textContent=j.total?'PERDU \\u2014 trame figee':'aucun signal';s.className='no';}"
"g.style.opacity=live?'1':'0.4';"
"for(let i=0;i<512;i++){const v=j.dmx[i];cells[i].textContent=v;"
"const p=cells[i].parentNode;"
"p.style.background=v?('rgb('+Math.round(40+v*0.8)+','+Math.round(30+v*0.5)+',0)'):'#000';}"
"}catch(e){}}"
"setInterval(tick,200);tick();"
"</script></body></html>";

static void http_send(int c, const char *st, const char *ct, const char *b, size_t bl)
{
    char h[220];
    int hl = snprintf(h, sizeof h,
        "HTTP/1.1 %s\r\nContent-Type: %s\r\nContent-Length: %zu\r\n"
        "Connection: close\r\nAccess-Control-Allow-Origin: *\r\n\r\n", st, ct, bl);
    if (write(c, h, hl) < 0) return;
    size_t off = 0;
    while (off < bl) {
        ssize_t w = write(c, b + off, bl - off);
        if (w <= 0) break;
        off += (size_t)w;
    }
}

static void *http_thread(void *arg)
{
    (void)arg;
    int srv = socket(AF_INET, SOCK_STREAM, 0);
    if (srv < 0) return NULL;
    int on = 1;
    setsockopt(srv, SOL_SOCKET, SO_REUSEADDR, &on, sizeof on);
    struct sockaddr_in a;
    memset(&a, 0, sizeof a);
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = INADDR_ANY;
    a.sin_port = htons((uint16_t)o_http);
    if (bind(srv, (struct sockaddr *)&a, sizeof a) < 0 || listen(srv, 8) < 0) {
        fprintf(stderr, "artnet2dmx: moniteur web indisponible (port %d): %s\n",
                o_http, strerror(errno));
        close(srv);
        return NULL;
    }
    struct timeval tv = { 1, 0 };
    setsockopt(srv, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof tv);
    fprintf(stderr, "artnet2dmx: moniteur web sur http://<ip-du-pi>:%d/\n", o_http);

    while (g_run) {
        int c = accept(srv, NULL, NULL);
        if (c < 0) continue;
        char req[1024];
        ssize_t rl = recv(c, req, sizeof req - 1, 0);
        if (rl <= 0) { close(c); continue; }
        req[rl] = 0;

        if (strncmp(req, "GET /set?u=", 11) == 0) {
            int v = atoi(req + 11);
            if (o_base1) v -= 1;              /* l'utilisateur compte a partir de 1 */
            if (v >= 0 && v <= 32767 && v != o_universe) {
                pthread_mutex_lock(&g_lock);
                o_universe = v;
                memset(g_dmx, 0, DMX_SLOTS);       /* on repart propre */
                tp_vide(&g_tp);
                g_last_rx_ms = 0; g_pkts = 0; g_pps = 0;
                snprintf(g_src, sizeof g_src, "-");
                pthread_mutex_unlock(&g_lock);
                save_state();
                fprintf(stderr, "artnet2dmx: univers Art-Net -> %d (via web)\n", v);
            }
            char b[64];
            int bl = snprintf(b, sizeof b, "{\"u\":%d}",
                              o_base1 ? o_universe + 1 : o_universe);
            http_send(c, "200 OK", "application/json", b, bl);
        } else if (strncmp(req, "GET /setsrc?m=", 14) == 0) {
            int v = atoi(req + 14);
            if (v >= 0 && v <= 2 && v != g_srcmode) {
                pthread_mutex_lock(&g_lock);
                g_srcmode = v;
                tp_vide(&g_tp); tp_vide(&g_tp2);
                snprintf(g_src, sizeof g_src, "-");
                pthread_mutex_unlock(&g_lock);
                save_state();
                fprintf(stderr, "artnet2dmx: console ecoutee -> %s (via web)\n",
                        v == 1 ? "dot2/grandMA" : v == 2 ? "Sweetlight" : "toutes");
            }
            char r[32];
            int rl = snprintf(r, sizeof r, "{\"m\":%d}", g_srcmode);
            http_send(c, "200 OK", "application/json", r, rl);
        } else if (strncmp(req, "GET /settampon?t=", 17) == 0) {
            int v = atoi(req + 17);
            if (req[17] >= '0' && req[17] <= '9' && v <= 300 && v != g_tampon) {
                pthread_mutex_lock(&g_lock);
                if (g_tp.nb)  tp_sort(&g_tp,  g_dmx,  UINT64_MAX / 2);
                if (g_tp2.nb) tp_sort(&g_tp2, g_dmx2, UINT64_MAX / 2);
                tp_vide(&g_tp); tp_vide(&g_tp2);
                g_tampon = v;
                pthread_mutex_unlock(&g_lock);
                save_state();
                fprintf(stderr, "artnet2dmx: tampon -> %d ms (via web)\n", v);
            }
            char r[32];
            int rl = snprintf(r, sizeof r, "{\"t\":%d}", g_tampon);
            http_send(c, "200 OK", "application/json", r, rl);
        } else if (strncmp(req, "GET /setdev?d=", 14) == 0) {
            char raw[80] = {0}, p[64] = {0};
            sscanf(req + 14, "%79[^ &]", raw);
            /* decodage URL minimal (%2F -> /) */
            size_t k = 0;
            for (size_t i = 0; raw[i] && k < sizeof p - 1; i++) {
                if (raw[i] == '%' && raw[i + 1] && raw[i + 2]) {
                    char h[3] = { raw[i + 1], raw[i + 2], 0 };
                    p[k++] = (char)strtol(h, NULL, 16);
                    i += 2;
                } else {
                    p[k++] = raw[i];
                }
            }
            if (!strncmp(p, "/dev/", 5) && !strstr(p, "..")) {
                snprintf(o_dev, sizeof o_dev, "%s", p);
                save_state();
                g_dev_reopen = 1;
                fprintf(stderr, "artnet2dmx: sortie demandee -> %s (via web)\n", p);
            }
            char b[96];
            int bl = snprintf(b, sizeof b, "{\"dev\":\"%s\"}", o_dev);
            http_send(c, "200 OK", "application/json", b, bl);
        } else if (strncmp(req, "GET /devs", 9) == 0) {
            char b[1024];
            if (o_libftdi)
                snprintf(b, sizeof b, "[\"libftdi 0403:6001\"]");
            else
                list_devs(b, sizeof b);
            http_send(c, "200 OK", "application/json", b, strlen(b));
        } else if (strncmp(req, "GET /dmx", 8) == 0) {
            uint8_t snap[DMX_SLOTS];
            char src[16];
            unsigned pps;
            uint64_t age, total;
            unsigned ta, ts, tard;
            pthread_mutex_lock(&g_lock);
            if (!g_dev_ok) tp_sort(&g_tp, g_dmx, now_us());   /* sans interface, la page reste vivante */
            ta = g_tp.max_a / 1000; ts = g_tp.max_s / 1000; tard = g_tp.tard;
            memcpy(snap, g_dmx, DMX_SLOTS);
            snprintf(src, sizeof src, "%s", g_src);
            pps = g_pps;
            total = g_pkts;
            age = g_last_rx_ms ? (now_ms() - g_last_rx_ms) : 999999;
            pthread_mutex_unlock(&g_lock);

            char j[5200];
            int jl = snprintf(j, sizeof j,
                "{\"b\":%d,\"u\":%d,\"m\":%d,\"src\":\"%s\",\"pps\":%u,\"age\":%llu,\"total\":%llu,"
                "\"dev\":\"%s\",\"devok\":%d,\"d512s\":%d,\"d512sok\":%d,"
                "\"t\":%d,\"trou_in\":%u,\"trou_out\":%u,\"tard\":%u,\"dmx\":[",
                o_base1 ? 1 : 0, o_base1 ? o_universe + 1 : o_universe, g_srcmode,
                src, pps, (unsigned long long)age,
                (unsigned long long)total,
                o_libftdi ? "libftdi 0403:6001" : o_dev, g_dev_ok,
                (o_base1 && o_d512s_univ >= 0) ? o_d512s_univ + 1 : o_d512s_univ, g_d512s_ok, g_tampon, ta, ts, tard);
            for (int i = 0; i < DMX_SLOTS; i++)
                jl += snprintf(j + jl, sizeof j - jl, "%s%d", i ? "," : "", snap[i]);
            jl += snprintf(j + jl, sizeof j - jl, "]}");
            http_send(c, "200 OK", "application/json", j, jl);
        } else if (strncmp(req, "GET / ", 6) == 0 ||
                   strncmp(req, "GET /index", 10) == 0 ||
                   strncmp(req, "GET /?", 6) == 0) {
            http_send(c, "200 OK", "text/html; charset=utf-8",
                      HTML_PAGE, sizeof HTML_PAGE - 1);
        } else {
            http_send(c, "404 Not Found", "text/plain", "not found", 9);
        }
        close(c);
    }
    close(srv);
    return NULL;
}

/* ------------------------------------------------------------------ */

static int artnet_loop(int serial_fd)
{
    int sock = socket(AF_INET, SOCK_DGRAM, 0);
    if (sock < 0) { perror("socket"); return -1; }

    int on = 1;
    setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &on, sizeof(on));
    setsockopt(sock, SOL_SOCKET, SO_BROADCAST, &on, sizeof(on));

    struct sockaddr_in a;
    memset(&a, 0, sizeof(a));
    a.sin_family = AF_INET;
    a.sin_addr.s_addr = INADDR_ANY;
    a.sin_port = htons(ARTNET_PORT);
    if (bind(sock, (struct sockaddr *)&a, sizeof(a)) < 0) {
        perror("bind(6454)"); close(sock); return -1;
    }

    struct timeval tv = { 1, 0 };
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

    pthread_t th, hth;
    static int sfd;
    sfd = serial_fd;
    if (pthread_create(&th, NULL, dmx_thread, &sfd) != 0) {
        perror("pthread_create"); close(sock); return -1;
    }
    pthread_t d2th;
    bool have_d512s = false;
    if (o_d512s_univ >= 0 && pthread_create(&d2th, NULL, d512s_thread, NULL) == 0)
        have_d512s = true;
    bool have_http = false;
    if (o_http > 0 && pthread_create(&hth, NULL, http_thread, NULL) == 0)
        have_http = true;

    fprintf(stderr,
        "artnet2dmx: pret. dev=%s univers=%d D512S=%s fps=%d timeout=%ldms %s\n",
        o_dev, o_universe, o_d512s_univ >= 0 ? "oui" : "non", o_fps, o_timeout,
        o_blackout ? "(blackout si perte)" : "(fige si perte)");

    uint8_t buf[1024];
    uint64_t last_log = now_ms(), last_pkts = 0;

    while (g_run) {
        struct sockaddr_in from;
        socklen_t fl = sizeof(from);
        ssize_t n = recvfrom(sock, buf, sizeof(buf), 0,
                             (struct sockaddr *)&from, &fl);

        if (n >= 12 && memcmp(buf, "Art-Net\0", 8) == 0) {
            uint16_t op = buf[8] | (buf[9] << 8);

            if (op == OP_DMX && n >= 18) {
                int port_addr = ((buf[15] & 0x7f) << 8) | buf[14];
                /* trace : 1er ArtDmx vu par (source,univers) — aide au diagnostic */
                static int seen_pa[64]; static char seen_ip[64][16]; static int seen_n = 0;
                int known = 0;
                for (int i = 0; i < seen_n; i++)
                    if (seen_pa[i] == port_addr &&
                        strcmp(seen_ip[i], inet_ntoa(from.sin_addr)) == 0) { known = 1; break; }
                if (!known && seen_n < 64) {
                    seen_pa[seen_n] = port_addr;
                    snprintf(seen_ip[seen_n], 16, "%s", inet_ntoa(from.sin_addr));
                    seen_n++;
                    fprintf(stderr, "artnet2dmx: ArtDmx de %s univers %d%s\n",
                            inet_ntoa(from.sin_addr), port_addr,
                            (port_addr == o_universe || port_addr == o_d512s_univ)
                                ? " (PRIS EN COMPTE)" : " (ignore, pas mon univers)");
                }
                {   /* console choisie sur la page web : on ignore l'autre */
                    int is_ma = (ntohl(from.sin_addr.s_addr) >> 24) == 2;
                    if ((g_srcmode == 1 && !is_ma) || (g_srcmode == 2 && is_ma)) continue;
                }
                if (o_d512s_univ >= 0 && port_addr == o_d512s_univ) {   /* sortie D512S */
                    int len = (buf[16] << 8) | buf[17];
                    if (len > DMX_SLOTS) len = DMX_SLOTS;
                    if (len > (int)(n - 18)) len = (int)(n - 18);
                    if (len > 0) {
                        pthread_mutex_lock(&g_lock);
                        tp_entre(&g_tp2, g_dmx2, buf + 18, len, now_us(), g_tampon);
                        g_last_rx2_ms = now_ms();
                        if (port_addr != o_universe) g_pkts++;   /* compte une fois par paquet */
                        pthread_mutex_unlock(&g_lock);
                    }
                }
                if (port_addr == o_universe) {
                    int len = (buf[16] << 8) | buf[17];
                    if (len > DMX_SLOTS) len = DMX_SLOTS;
                    if (len > (int)(n - 18)) len = (int)(n - 18);
                    if (len > 0) {
                        pthread_mutex_lock(&g_lock);
                        tp_entre(&g_tp, g_dmx, buf + 18, len, now_us(), g_tampon);
                        g_last_rx_ms = now_ms();
                        g_pkts++;
                        snprintf(g_src, sizeof g_src, "%s", inet_ntoa(from.sin_addr));
                        pthread_mutex_unlock(&g_lock);
                    }
                }
            } else if (op == OP_POLL) {
                send_pollreply(sock, &from);
                static uint64_t last_poll_log = 0;
                uint64_t tp = now_ms();
                if (tp - last_poll_log > 2000) {
                    fprintf(stderr, "artnet2dmx: ArtPoll recu de %s -> ArtPollReply envoye\n",
                            inet_ntoa(from.sin_addr));
                    last_poll_log = tp;
                }
            } else if (o_verbose) {
                fprintf(stderr, "artnet2dmx: paquet Art-Net op=0x%04x de %s (ignore)\n",
                        op, inet_ntoa(from.sin_addr));
            }
        }

        uint64_t t = now_ms();
        if (t - last_log >= 1000) {
            pthread_mutex_lock(&g_lock);
            uint64_t p = g_pkts;
            uint64_t age = g_last_rx_ms ? (t - g_last_rx_ms) : 0;
            g_pps = (p >= last_pkts) ? (unsigned)(p - last_pkts) : 0;  /* p peut etre remis a 0 */
            pthread_mutex_unlock(&g_lock);
            if (o_verbose)
                fprintf(stderr, "  %u pkt/s  (total %llu, dernier il y a %llums)\n",
                        g_pps, (unsigned long long)p, (unsigned long long)age);
            last_pkts = p;
            last_log = t;
        }
    }

    g_run = 0;
    pthread_join(th, NULL);
    if (have_d512s) pthread_join(d2th, NULL);
    if (have_http) pthread_join(hth, NULL);
    close(sock);
    return 0;
}

/* ------------------------------------------------------------------ */

static void usage(const char *p)
{
    fprintf(stderr,
      "usage: %s [-d dev] [-u univers] [-f fps] [-t ms] [-z] [-p port] [-n nom] [-v]\n"
      "  -d <dev>   peripherique serie (defaut /dev/ttyUSB0)\n"
      "  -u <n>     port-address Art-Net 0..32767 (defaut 0)\n"
      "  -f <n>     trames/s 1..44 (defaut 40)\n"
      "  -t <ms>    timeout perte de signal (defaut 3000, 0=jamais)\n"
      "  -z         blackout a l'expiration (defaut : fige la derniere trame)\n"
      "  -L         backend libftdi (acces USB direct 0403:6001, BREAK materiel)\n"
      "  -1         numerotation univers a partir de 1 dans le web (style Sweetlight :\n"
      "             web 'univers 1' = Art-Net univers 0)\n"
      "  -p <port>  moniteur web HTTP (defaut 9090, 0=desactive)\n"
      "  -s <fic>   fichier d'etat (univers/sortie modifiables depuis le web, persistants)\n"
      "  -n <nom>   nom du noeud (ArtPollReply, defaut PiDMX)\n"
      "  -D <n>     active la sortie EFK D512S (USB 1069:1044) sur le port-address Art-Net n\n"
      "             (peut etre le meme que -u : les deux boitiers sortent alors le meme DMX)\n"
      "  -v         verbeux\n", p);
}

int main(int argc, char **argv)
{
    int c;
    while ((c = getopt(argc, argv, "d:u:f:t:z1Lp:s:n:D:vh")) != -1) {
        switch (c) {
        case 'd': snprintf(o_dev, sizeof o_dev, "%s", optarg); break;
        case '1': o_base1 = true; break;
        case 'u': o_universe = atoi(optarg); break;
        case 'f': o_fps = atoi(optarg); break;
        case 't': o_timeout = atol(optarg); break;
        case 'z': o_blackout = true; break;
        case 'L': o_libftdi = true; break;
        case 'p': o_http = atoi(optarg); break;
        case 's': o_state = optarg; break;
        case 'n': snprintf(o_name, sizeof(o_name), "%s", optarg); break;
        case 'D': o_d512s_univ = atoi(optarg); break;
        case 'v': o_verbose = true; break;
        case 'h': usage(argv[0]); return 0;
        default:  usage(argv[0]); return 2;
        }
    }
    load_state();                 /* le fichier d'etat (web) prime sur -u/-d */
    if (o_fps < 1)  o_fps = 1;
    if (o_fps > 44) o_fps = 44;
    if (o_universe < 0 || o_universe > 32767 || o_d512s_univ > 32767) {
        fprintf(stderr, "univers hors bornes\n"); return 2;
    }
    if (o_state) snprintf(g_d512s_off, sizeof g_d512s_off, "%s.d512s-off", o_state);

    signal(SIGINT,  on_sig);
    signal(SIGTERM, on_sig);
    signal(SIGPIPE, SIG_IGN);

    int fd = serial_open(o_dev);
    if (fd < 0) {
        if (o_d512s_univ < 0) return 1;
        /* l'Enttec peut etre absent : le D512S fonctionne quand meme, l'Enttec sera
         * rouvert par son thread des qu'il est branche */
        fprintf(stderr, "artnet2dmx: Enttec absent au demarrage, on continue (D512S actif)\n");
    }

    /* essaie une priorite temps-reel douce (ignore si pas le droit) */
    struct sched_param sp = { .sched_priority = 20 };
    sched_setscheduler(0, SCHED_FIFO, &sp);

    int rc = artnet_loop(fd);   /* le thread DMX ferme le peripherique en sortant */
    fprintf(stderr, "artnet2dmx: arret.\n");
    return rc;
}
