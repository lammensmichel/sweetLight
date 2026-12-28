/* test_tampon.c : retards Wi-Fi simules (comme ceux mesures le 27/12/2026) -> regularite en sortie */
#include <stdio.h>
#include <stdlib.h>
#include "tampon.h"
static int cmp(const void*a,const void*b){long x=*(const long*)a,y=*(const long*)b;return (x>y)-(x<y);}
static int essai(const char*nom,int ms,double per,int pire,int attendu){
  static Tampon p; static uint8_t out[512],f[512]; tp_vide(&p); srand(7); memset(out,0,512);
  static long a[4000],g[4000]; int n=3000,k=0,ordre=0,perdu=0; long dern=0,av=-1; double t0=1e9;
  long prev=0; for(int i=0;i<n;i++){ double env=i*per; long phase=(long)env%524000;           /* trou toutes les 524 ms */
    long r=rand()%6000; if(phase<pire) r+=pire-phase; a[i]=(long)(t0+env)+r; if(a[i]<prev) a[i]=prev+50; prev=a[i]; }
  int i=0; for(long now=(long)t0;now<a[n-1]+600000;now+=1000){
    while(i<n&&a[i]<=now){ memset(f,0,512); f[0]=i&255; f[1]=i>>8; tp_entre(&p,out,f,512,a[i],ms); i++; }
    if(now%25000==0){ tp_sort(&p,out,now); long v=out[0]|out[1]<<8; if(v!=av){ if(v<av)ordre++; if(v>av+1)perdu+=(int)(v-av-1); if(dern&&now-(long)t0>8000000)g[k++]=now-dern; dern=now; av=v; } } }
  qsort(g,k,sizeof*g,cmp); long p95=g[k*95/100],mx=g[k-1];
  int ok=!ordre&&av==n-1&&(!attendu||mx<=attendu); printf("%-34s tampon %3d ms : ecart sortie med %ld p95 %ld max %ld ms, sautees %d, tard %u, desordre %d  %s\n",nom,ms,g[k/2]/1000,p95/1000,mx/1000,perdu,p.tard,ordre,ok?"OK":"ECHEC"); return !ok; }
int main(void){ int e=0;
  e+=essai("Wi-Fi mauvais, sans tampon",0,50000,100000,0); e+=essai("Wi-Fi mauvais",120,50000,100000,75000);
  e+=essai("periode 48,7 ms",120,48700,100000,75000); e+=essai("source 44 Hz",120,22700,100000,75000);
  e+=essai("source 4 Hz",120,250000,60000,0); e+=essai("reseau parfait",120,50000,0,75000); e+=essai("retards 150, tampon 180",180,50000,150000,75000); return e; }
