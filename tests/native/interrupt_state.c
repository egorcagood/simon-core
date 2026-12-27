#include "interrupt_state.h"
#include <stdio.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"failed line %d\n",__LINE__);return 1;}}while(0)
int main(void){
 struct steve_interrupt s={0};CHECK(steve_interrupt_begin(&s,1)==0);
 CHECK(steve_interrupt_playable(&s,1));CHECK(steve_interrupt_stop(&s,1,1.)==1);
 CHECK(!steve_interrupt_playable(&s,1));CHECK(s.pending);
 CHECK(steve_interrupt_begin(&s,2)<0);CHECK(steve_interrupt_ack(&s,2)<0);
 CHECK(steve_interrupt_ack(&s,1)==0);CHECK(!s.pending);
 CHECK(!steve_interrupt_playable(&s,1));CHECK(steve_interrupt_begin(&s,2)==0);
 CHECK(steve_interrupt_stop(&s,1,2.)==0);CHECK(steve_interrupt_playable(&s,2));
 CHECK(steve_interrupt_stop(&s,3,2.)<0);CHECK(steve_interrupt_stop(&s,2,2.)==1);
 CHECK(steve_interrupt_ack(&s,1)<0);CHECK(steve_interrupt_ack(&s,2)==0);
 CHECK(steve_interrupt_begin(&s,2)<0);CHECK(steve_interrupt_begin(&s,0)<0);
 CHECK(steve_interrupt_begin(&s,0x80000000u)<0);
 return 0;
}
