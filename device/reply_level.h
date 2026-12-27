#ifndef STEVE_REPLY_LEVEL_H
#define STEVE_REPLY_LEVEL_H
/* Opt-in own voice only: no upward gain pumping at PCM frame boundaries.
 * A later higher peak may lower gain to preserve the bounded digital ceiling.
 * This is not loudness metering, acoustic calibration, AEC or gap repair. */
struct steve_reply_level {int peak;};
static inline int steve_reply_level_observe(struct steve_reply_level *s,int peak){
 if(peak<1 || peak>32768 || s->peak<0 || s->peak>32768)return -1;
 if(peak>s->peak)s->peak=peak;
 return s->peak;
}
static inline double steve_reply_level_gain(const struct steve_reply_level *s,const struct steve_volume *v){
 if(s->peak<1 || s->peak>32768 || v->percent<0 || v->percent>100)return 0;
 return (s->peak>6552?6552.0/s->peak:1.)*v->percent/100.;
}
static inline void steve_reply_level_boundary(struct steve_reply_level *s,unsigned type,unsigned value,int cancelled){
 if(cancelled || type==6 || type==7 || (type==4 && (value==0 || value==2)))s->peak=0;
}
#endif
