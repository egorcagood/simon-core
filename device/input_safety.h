#ifndef STEVE_INPUT_SAFETY_H
#define STEVE_INPUT_SAFETY_H
#include <errno.h>
#include <stdint.h>
#include <unistd.h>
struct steve_input_event {int32_t seconds,micros;uint16_t type,code;int32_t value;};
_Static_assert(sizeof(struct steve_input_event)==16,"ARMhf evdev ABI");
/* Returns unsafe on mute/drop/invalid stream; caller never accepts partial audio. */
static inline int steve_drain_input(int fd) {
 struct steve_input_event ev[16];
 for(unsigned batch=0;batch<256;batch++) {
  ssize_t n=read(fd,ev,sizeof(ev));
  if(n<0) {if(errno==EINTR)continue;return errno==EAGAIN?0:1;}
  if(n<=0 || n%(ssize_t)sizeof(ev[0])) return 1;
  for(size_t i=0;i<(size_t)n/sizeof(ev[0]);i++)
   if((ev[i].type==0 && ev[i].code==3) || (ev[i].type==5 && ev[i].code==14 && ev[i].value!=0)) return 1;
 }
 return 1; /* overload fails closed */
}
#endif
