/* Single externally locked producer/consumer queue. Overflow/old data are fatal
 * discontinuities, never silent drops into a partially recognized question. */
#ifndef STEVE_CAPTURE_QUEUE_H
#define STEVE_CAPTURE_QUEUE_H
#include <stdint.h>
#include <string.h>
struct steve_capture_chunk {
 uint64_t at_ns;
 uint32_t epoch,sequence,muted;
 int16_t raw[1536*8];
};
struct steve_capture_queue {
 struct steve_capture_chunk chunks[4];unsigned head,count;
};
static inline void steve_capture_clear(struct steve_capture_queue *q){memset(q,0,sizeof(*q));}
static inline int steve_capture_push(struct steve_capture_queue *q,const struct steve_capture_chunk *c){
 if(q->count>=4 || !c->epoch || !c->sequence || c->muted>1)return -1;
 struct steve_capture_chunk *dest=&q->chunks[(q->head+q->count)%4];*dest=*c;
 if(c->muted)memset(dest->raw,0,sizeof(dest->raw));
 q->count++;return 0;
}
static inline int steve_capture_pop(struct steve_capture_queue *q,struct steve_capture_chunk *c,uint64_t now){
 memset(c,0,sizeof(*c));if(!q->count)return 0;
 struct steve_capture_chunk *src=&q->chunks[q->head];
 int okay=now>=src->at_ns && now-src->at_ns<=128000000;
 if(okay)*c=*src;
 memset(src,0,sizeof(*src));q->head=(q->head+1)%4;q->count--;
 return okay?1:-1;
}
#endif
