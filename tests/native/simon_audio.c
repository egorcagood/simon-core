/* Synthetic capture frames only. Never opens a microphone. */
#define SIMON_TEST
#include "../../device/simon_audio.c"
#include <assert.h>

int main(void) {
    struct steve_filter f={0};
    int16_t raw[960*8]={0};
    unsigned char frame[641]={0};
    for (int i=0;i<960;i++) raw[8*i+6]=15000;
    assert(convert(&f,raw,frame)==0);
    for (int i=0;i<641;i++) assert(!frame[i]);
    for (int i=0;i<960;i++) raw[8*i+2]=3000;
    assert(convert(&f,raw,frame)==0);
    int16_t sample;
    memcpy(&sample,frame+639,2);
    assert(sample>2900 && sample<3100);
    int p[2];
    assert(!pipe(p));
    assert(!transfer(p[1],frame,sizeof(frame),1));
    close(p[1]);
    unsigned char data[641];
    assert(!transfer(p[0],data,sizeof(data),0));
    assert(!memcmp(data,frame,sizeof(data)));
    assert(transfer(p[0],data,sizeof(data),0)==-1);
    assert(muted(p[0])<0);
    close(p[0]);
    return 0;
}
