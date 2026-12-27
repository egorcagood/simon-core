#ifndef STEVE_VOLUME_CONTROL_H
#define STEVE_VOLUME_CONTROL_H
#include <math.h>
/* Own digital output only. Never writes the stock mixer or mic mute switch. */
struct steve_volume {int percent;unsigned held;int ceiling;};
static inline int steve_volume_limit(const struct steve_volume *v){
 int ceiling=(v->ceiling==6552 || v->ceiling==7862)?v->ceiling:3276;
 return v->percent>=0 && v->percent<=100?ceiling*v->percent/100:0;
}
static inline int steve_volume_step(struct steve_volume *v,int step){
 if(v->percent<0 || v->percent>100 || (step!=10 && step!=-10 && step!=20 && step!=-20))return -1;
 int before=v->percent;v->percent+=step;
 if(v->percent<0)v->percent=0;
 if(v->percent>100)v->percent=100;
 return before!=v->percent;
}
static inline int steve_volume_remote(struct steve_volume *v,unsigned opcode,int cancelled,int muted){
 if(opcode!=1 && opcode!=2)return -1;
 if(cancelled || muted!=0)return 0;
 /* Voice commands use a noticeable step; touch keys remain at ten points. */
 return steve_volume_step(v,opcode==1?20:-20);
}
static inline int steve_volume_key(struct steve_volume *v,unsigned type,unsigned code,int value){
 if(type==0 && code==3){v->held=0;return -1;}
 if(type!=1 || (code!=114 && code!=115))return 0;
 if(value<0 || value>2)return -1;
 unsigned bit=code==115?1u:2u;
 if(value==0){v->held&=~bit;return 0;}
 if(value==2 || (v->held&bit))return 0;
 v->held|=bit;return steve_volume_step(v,code==115?10:-10);
}
static inline double steve_volume_gain(const struct steve_volume *v,int peak){
 if(peak<=0 || peak>32768)return 0;
 if(v->percent<0 || v->percent>100)return 0;
 int ceiling=(v->ceiling==6552 || v->ceiling==7862)?v->ceiling:3276;
 return (peak>ceiling?(double)ceiling/peak:1.)*steve_volume_limit(v)/ceiling;
}
static inline double steve_volume_ramp(double from,double to,unsigned offset,unsigned count){
 if(!isfinite(from)||!isfinite(to)||from<0||from>1||to<0||to>1||!count)return 0;
 if(offset>=count)return to;
 return from+(to-from)*(double)offset/count;
}
#endif
