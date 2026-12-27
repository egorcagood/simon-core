/* Aggregate levels only. No samples, text or identifying fields are retained. */
#ifndef STEVE_CAPTURE_STATS_H
#define STEVE_CAPTURE_STATS_H
#include <stdint.h>
#include <math.h>
#include <string.h>
struct steve_capture_stats {uint64_t energy[2];unsigned samples,blocked,peak[2];};
static inline void steve_capture_stats_add(struct steve_capture_stats *s,int16_t a,int16_t b,int blocked){
 int v[2]={a,b};s->samples++;if(blocked)s->blocked++;
 for(unsigned i=0;i<2;i++){s->energy[i]+=(int64_t)v[i]*v[i];unsigned peak=v[i]<0?(unsigned)-v[i]:(unsigned)v[i];if(peak>s->peak[i])s->peak[i]=peak;}
}
static inline unsigned steve_capture_rms(uint64_t energy,unsigned samples){return samples?(unsigned)sqrt((double)energy/samples):0;}
static inline void steve_capture_stats_reset(struct steve_capture_stats *s){memset(s,0,sizeof(*s));}
#endif
