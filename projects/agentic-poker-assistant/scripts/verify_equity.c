/* Independent exact/Monte Carlo equity checker used by the poker-domain-expert to verify
   golden-set numbers (D2). Not the product generator. Build: cc -O2 -o /tmp/veq verify_equity.c
   Usage: veq cats   exact 7-card category counts
           veq headsup "AsKd" "QhQc"      exact over all 1,712,304 boards
          veq hh_class AK_o QQ          exact, averaged over all non-conflicting suit combos
          veq random "7h2c" N seed      Monte Carlo vs random hand
          veq randclass 72o N seed      Monte Carlo, suits random (class average) vs random hand */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
static const char *RK="23456789TJQKA", *ST="cdhs";
static int score7(const int *c){ /* c: card ids 0..51, rank=c/4... id = r*4+s */
  int rc[13]={0}, sc[4]={0}; unsigned sm[4]={0};
  for(int i=0;i<7;i++){int r=c[i]>>2,s=c[i]&3; rc[r]++; sc[s]++; sm[s]|=1u<<r;}
  int fs=-1; for(int s=0;s<4;s++) if(sc[s]>=5) fs=s;
  #define STR(m,out) {out=-1; unsigned mm=(m); for(int k_=12;k_>=4;k_--){ unsigned w=0x1Fu<<(k_-4); if((mm&w)==w){out=k_;break;}} if(out<0 && (mm&0x100Fu)==0x100Fu) out=3;}
  int h;
  if(fs>=0){ STR(sm[fs],h); if(h>=0) return (8<<20)|h; 
    int v=0,n=0; for(int r=12;r>=0&&n<5;r--) if(sm[fs]>>r&1){v=(v<<4)|r;n++;} return (5<<20)|v; }
  int q=-1,t=-1,p1=-1,p2=-1,tr2=-1;
  for(int r=12;r>=0;r--){ if(rc[r]==4&&q<0) q=r; else if(rc[r]==3){ if(t<0) t=r; else if(tr2<0) tr2=r;} else if(rc[r]==2){ if(p1<0)p1=r; else if(p2<0)p2=r; } }
  if(q>=0){ int k=-1; for(int r=12;r>=0;r--) if(rc[r]>0&&r!=q){k=r;break;} return (7<<20)|(q<<4)|k; }
  if(t>=0){ int pr=p1; if(tr2>pr) pr=tr2; if(pr>=0) return (6<<20)|(t<<4)|pr; }
  unsigned all=0; for(int r=0;r<13;r++) if(rc[r]) all|=1u<<r;
  STR(all,h); if(h>=0) return (4<<20)|h;
  if(t>=0){ int v=t,n=0; for(int r=12;r>=0&&n<2;r--) if(rc[r]==1){v=(v<<4)|r;n++;} return (3<<20)|v; }
  if(p1>=0&&p2>=0){ int k=-1; for(int r=12;r>=0;r--) if(rc[r]>0&&r!=p1&&r!=p2){k=r;break;} return (2<<20)|(p1<<8)|(p2<<4)|k; }
  if(p1>=0){ int v=p1,n=0; for(int r=12;r>=0&&n<3;r--) if(rc[r]==1){v=(v<<4)|r;n++;} return (1<<20)|v; }
  { int v=0,n=0; for(int r=12;r>=0&&n<5;r--) if(rc[r]){v=(v<<4)|r;n++;} return v; }
}
static int card(const char*s){ int r=strchr(RK,s[0])-RK; int t=strchr(ST,s[1])-ST; return r*4+t; }
static void exact(int a0,int a1,int b0,int b1,double*w,double*t,double*l){
  int used[52]={0}; used[a0]=used[a1]=used[b0]=used[b1]=1; int d[48],n=0;
  for(int i=0;i<52;i++) if(!used[i]) d[n++]=i;
  long W=0,T=0,L=0;
  for(int i=0;i<n;i++)for(int j=i+1;j<n;j++)for(int k=j+1;k<n;k++)for(int l2=k+1;l2<n;l2++)for(int m=l2+1;m<n;m++){
    int A[7]={a0,a1,d[i],d[j],d[k],d[l2],d[m]}, B[7]={b0,b1,d[i],d[j],d[k],d[l2],d[m]};
    int sa=score7(A),sb=score7(B); if(sa>sb)W++; else if(sa<sb)L++; else T++; }
  double N=W+T+L; *w=W/N;*t=T/N;*l=L/N; }
static uint64_t S; static uint64_t rnd(){ S^=S<<13;S^=S>>7;S^=S<<17; return S; }
static void mc(int a0,int a1,int fixed,int N,double*eq){
  double acc=0; for(int it=0;it<N;it++){
    int u[52]={0}; int h0=a0,h1=a1;
    if(!fixed){ do{ h0=rnd()%52; h1=rnd()%52;}while(h0==h1);} u[h0]=u[h1]=1;
    int pick[7],n=0; while(n<7){int c=rnd()%52; if(!u[c]){u[c]=1;pick[n++]=c;}}
    /* class-fixed handled by caller */
    int A[7]={h0,h1,pick[2],pick[3],pick[4],pick[5],pick[6]}, B[7]={pick[0],pick[1],pick[2],pick[3],pick[4],pick[5],pick[6]};
    int sa=score7(A),sb=score7(B); acc+= sa>sb?1.0:(sa==sb?0.5:0.0); }
  *eq=acc/N; }

static void cats(void){ long cnt[9]={0}; int c[7];
  for(c[0]=0;c[0]<52;c[0]++)for(c[1]=c[0]+1;c[1]<52;c[1]++)for(c[2]=c[1]+1;c[2]<52;c[2]++)for(c[3]=c[2]+1;c[3]<52;c[3]++)
  for(c[4]=c[3]+1;c[4]<52;c[4]++)for(c[5]=c[4]+1;c[5]<52;c[5]++)for(c[6]=c[5]+1;c[6]<52;c[6]++) cnt[score7(c)>>20]++;
  const char*nm[9]={"high","pair","twopair","trips","straight","flush","fullhouse","quads","straightflush"};
  long tot=0; for(int i=0;i<9;i++){tot+=cnt[i]; printf("%s %ld\n",nm[i],cnt[i]);} printf("total %ld\n",tot); }
int main(int argc,char**argv){
  if(!strcmp(argv[1],"cats")){ cats(); return 0; }
  if(!strcmp(argv[1],"headsup")){ double w,t,l; exact(card(argv[2]),card(argv[2]+2),card(argv[3]),card(argv[3]+2),&w,&t,&l);
    printf("A win %.6f tie %.6f lose %.6f equityA %.6f\n",w,t,l,w+t/2); return 0; }
  if(!strcmp(argv[1],"hh_class")){ /* args: hand classes like AKo QQ */
    const char*x=argv[2],*y=argv[3]; double sw=0,st=0,sl=0; long pairs=0;
    int xr0=strchr(RK,x[0])-RK, xr1=strchr(RK,x[1])-RK, yr0=strchr(RK,y[0])-RK, yr1=strchr(RK,y[1])-RK;
    char xt=x[2], yt=y[2];
    for(int s0=0;s0<4;s0++)for(int s1=0;s1<4;s1++){
      int xs = (xr0==xr1)? (s0<s1) : 1; if(!xs) continue;
      if(xr0!=xr1){ if(xt=='s'&&s0!=s1) continue; if(xt=='o'&&s0==s1) continue; }
      int a0=xr0*4+s0,a1=xr1*4+s1; if(a0==a1) continue;
      for(int t0=0;t0<4;t0++)for(int t1=0;t1<4;t1++){
        if(yr0==yr1){ if(!(t0<t1)) continue; } else { if(yt=='s'&&t0!=t1) continue; if(yt=='o'&&t0==t1) continue; }
        int b0=yr0*4+t0,b1=yr1*4+t1; if(b0==b1||b0==a0||b0==a1||b1==a0||b1==a1) continue;
        double w,t,l; exact(a0,a1,b0,b1,&w,&t,&l); sw+=w;st+=t;sl+=l;pairs++; } }
    printf("pairs %ld win %.6f tie %.6f lose %.6f equityA %.6f\n",pairs,sw/pairs,st/pairs,sl/pairs,(sw+st/2)/pairs); return 0; }
  if(!strcmp(argv[1],"random")){ S=strtoull(argv[4],0,10)*2654435761ULL+88172645463325252ULL; double e; mc(card(argv[2]),card(argv[2]+2),1,atoi(argv[3]),&e); printf("equity %.6f\n",e); return 0; }
  if(!strcmp(argv[1],"randclass")){ /* hero class random suits, e.g. 72o AA AKs */
    S=strtoull(argv[4],0,10)*2654435761ULL+88172645463325252ULL; const char*x=argv[2]; int N=atoi(argv[3]);
    int r0=strchr(RK,x[0])-RK,r1=strchr(RK,x[1])-RK; char t=x[2]; double acc=0;
    for(int it=0;it<N;it++){ int s0,s1; do{ s0=rnd()%4; s1=rnd()%4; }while( (r0==r1)? (s0==s1) : (t=='s'?s0!=s1:s0==s1) );
      int h0=r0*4+s0,h1=r1*4+s1; double e; mc(h0,h1,1,1,&e); acc+=e; }
    printf("equity %.6f\n",acc/N); return 0; }
  return 1; }
