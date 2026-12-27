/* Connection-local cancellation barrier. Pure state; no hardware claims. */
#ifndef STEVE_INTERRUPT_STATE_H
#define STEVE_INTERRUPT_STATE_H
#include <stdint.h>
struct steve_interrupt {uint32_t token,stopped_through;int pending;double since;};
static inline int steve_interrupt_begin(struct steve_interrupt *s,uint32_t token){
 if(!token || token>0x7fffffffu || token<=s->token || s->pending)return -1;
 s->token=token;return 0;
}
static inline int steve_interrupt_playable(const struct steve_interrupt *s,uint32_t token){
 return token && token==s->token && token>s->stopped_through && !s->pending;
}
static inline int steve_interrupt_stop(struct steve_interrupt *s,uint32_t token,double at){
 if(!token || token>s->token)return -1;
 if(token<s->token || token<=s->stopped_through || s->pending)return 0;
 s->pending=1;s->since=at;return 1;
}
static inline int steve_interrupt_ack(struct steve_interrupt *s,uint32_t token){
 if(!s->pending || token!=s->token)return -1;
 s->stopped_through=token;s->pending=0;return 0;
}
#endif
