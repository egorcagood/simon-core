/* Own small raw-mic baseline, NOT VQE/AEC or a trained wake-word model. */
#ifndef STEVE_AUDIO_FRONTEND_H
#define STEVE_AUDIO_FRONTEND_H
#include <stdint.h>
#include <string.h>
#include <math.h>
#define STEVE_FRAME 320
#define STEVE_MAX_SAMPLES 240000
#define STEVE_PRE_SAMPLES 9600
static inline int steve_audio_incomplete(int pending,size_t sent,size_t length){return pending && sent<length;}
struct steve_filter {double history[63];unsigned cursor,phase;};
static int steve_filter_feed(struct steve_filter *f,int16_t sample,int16_t *out) {
 static const double taps[63]={-0.000807213777153151,-0.000513849715336269,0.000123057008247740,0.000885885441686963,0.00138045398099223,0.00115532115993689,-1.52040893008097e-18,-0.00173453027201060,-0.00308238885777656,-0.00288220068174642,-0.000563834885094707,0.00315776342469908,0.00625985101829904,0.00634369809226759,0.00219101756529828,-0.00495411908118068,-0.0113730125173310,-0.0125471390915737,-0.00590899298609015,0.00683572645776903,0.0194508538543126,0.0237229785309465,0.0140038743023087,-0.00848267067372966,-0.0341468524298976,-0.0478342888330553,-0.0352706358823733,0.00960568366118471,0.0800609513792364,0.157407402125211,0.217469777014618,0.240094869334668,0.217469777014618,0.157407402125211,0.0800609513792364,0.00960568366118471,-0.0352706358823733,-0.0478342888330553,-0.0341468524298976,-0.00848267067372966,0.0140038743023087,0.0237229785309465,0.0194508538543126,0.00683572645776903,-0.00590899298609016,-0.0125471390915737,-0.0113730125173310,-0.00495411908118068,0.00219101756529828,0.00634369809226759,0.00625985101829904,0.00315776342469908,-0.000563834885094707,-0.00288220068174642,-0.00308238885777656,-0.00173453027201060,-1.52040893008097e-18,0.00115532115993689,0.00138045398099223,0.000885885441686963,0.000123057008247740,-0.000513849715336269,-0.000807213777153151};
 f->history[f->cursor]=sample;f->cursor=(f->cursor+1)%63;
 if(++f->phase<3)return 0;
 f->phase=0;double value=0;
 for(unsigned i=0;i<63;i++)value+=taps[i]*f->history[(f->cursor+62-i)%63];
 if(value>32767)value=32767;
 if(value< -32768)value=-32768;
 *out=(int16_t)lrint(value);return 1;
}
struct steve_vad {int16_t clip[STEVE_MAX_SAMPLES],pre[STEVE_PRE_SAMPLES];unsigned used,pre_used,voiced,silence,cooldown,noise_frames,endpoint_frames;uint64_t noise_energy,noise_sum;int ready;};
static void steve_vad_reset(struct steve_vad *v) {
 memset(v->clip,0,v->used*sizeof(int16_t));memset(v->pre,0,v->pre_used*sizeof(int16_t));
 v->used=v->pre_used=v->voiced=v->silence=0;v->ready=0;v->cooldown=25;
}
static int steve_vad_feed(struct steve_vad *v,const int16_t frame[STEVE_FRAME],int blocked) {
 /* Playback owns the acoustic guard. Erase blocked input, but do not add a
  * second 500ms blind interval after that guard has already finished. */
 if(blocked){steve_vad_reset(v);v->cooldown=0;return 0;}
 if(v->ready)steve_vad_reset(v);
 if(v->cooldown){v->cooldown--;return 0;}
 int64_t energy=0;for(unsigned i=0;i<STEVE_FRAME;i++)energy+=(int64_t)frame[i]*frame[i];
 /* One unmuted idle second before admission. Without this, a room floor above
  * the initial threshold would be classified as voice forever and never learnt.
  * Calibration stores only aggregate energy, not audio. No export during it. */
 if(v->noise_frames<50){
  v->noise_sum+=(uint64_t)energy;
  if(++v->noise_frames==50)v->noise_energy=v->noise_sum/50;
  return 0;
 }
 /* Estimate only idle sub-threshold background, never muted/busy audio.
  * Start at 3x noise RMS, retain a quiet syllable at 2x; fixed floors prevent
  * digital silence from making every tiny fluctuation look like speech. */
 uint64_t factor=v->used?4:9;
 uint64_t threshold=v->noise_energy*factor;
 uint64_t floor=(uint64_t)(v->used?16*16:24*24)*STEVE_FRAME;
 if(threshold<floor)threshold=floor;
 int voice=(uint64_t)energy>=threshold;
 if(!v->used) {
  if(!voice) {
   v->noise_energy=(v->noise_energy*63+(uint64_t)energy)/64;
   if(v->pre_used==STEVE_PRE_SAMPLES) {
    memmove(v->pre,v->pre+STEVE_FRAME,(STEVE_PRE_SAMPLES-STEVE_FRAME)*sizeof(int16_t));v->pre_used-=STEVE_FRAME;
   }
   memcpy(v->pre+v->pre_used,frame,STEVE_FRAME*sizeof(int16_t));v->pre_used+=STEVE_FRAME;return 0;
  }
  memcpy(v->clip,v->pre,v->pre_used*sizeof(int16_t));v->used=v->pre_used;
  memset(v->pre,0,v->pre_used*sizeof(int16_t));v->pre_used=0;
 }
 memcpy(v->clip+v->used,frame,STEVE_FRAME*sizeof(int16_t));v->used+=STEVE_FRAME;
 if(voice){v->voiced++;v->silence=0;}else v->silence++;
 if(v->used>=STEVE_MAX_SAMPLES || v->silence>=(v->endpoint_frames==25?25u:45u)) {
  if(v->voiced<8){steve_vad_reset(v);return 0;}
  v->ready=1;return (int)v->used;
 }
 return 0;
}
#endif

