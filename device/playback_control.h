/* Dormant canary parser only: no polling, audio, subprocess or device access.
 * A caller owns one instance per active token and provides bytes from a
 * separate metadata buffer, never its playback PCM buffer. This header does
 * not enable full-duplex capture or establish an echo-safe interrupt source.
 */
#ifndef STEVE_PLAYBACK_CONTROL_H
#define STEVE_PLAYBACK_CONTROL_H
#include <stdint.h>
#include <stddef.h>
#include <limits.h>
#include <string.h>

struct steve_play_control {
 uint32_t current_token;
 unsigned heartbeat_count;
 int cancel_requested,deferred_prompt,deferred_status;
 unsigned char header[5],payload[4];
 unsigned header_used,payload_used,payload_length;
 int invalid;
};

/* Tokens are session-local positive 31-bit integers. An invalid initial
 * token leaves a persistently invalid parser until explicitly reinitialized.
 */
static inline void steve_play_control_init(struct steve_play_control *s,uint32_t current_token){
 memset(s,0,sizeof(*s));s->current_token=current_token;s->deferred_status=-1;
 s->invalid=current_token==0 || current_token>INT32_MAX;
}

static inline uint32_t steve_play_control_u32(const unsigned char *bytes){
 return ((uint32_t)bytes[0]<<24) | ((uint32_t)bytes[1]<<16) |
        ((uint32_t)bytes[2]<<8) | (uint32_t)bytes[3];
}

/* Applies only complete, length-validated metadata. Status never requests
 * cancellation. A matching cancel latches for this token and discards any
 * deferred cue/status; later valid metadata cannot reopen it.
 */
static inline int steve_play_control_complete(struct steve_play_control *s){
 unsigned kind=s->header[0];
 if(kind==3){if(s->heartbeat_count<UINT_MAX)s->heartbeat_count++;}
 else if(kind==4){
  if(s->payload[0]>4)return -1;
  if(!s->cancel_requested)s->deferred_status=s->payload[0];
 }else{
  uint32_t token=steve_play_control_u32(s->payload);
  if(!token || token>INT32_MAX)return -1;
  if(token==s->current_token){
   if(kind==11){s->cancel_requested=1;s->deferred_prompt=0;s->deferred_status=-1;}
   else if(!s->cancel_requested)s->deferred_prompt=1;
  }
 }
 s->header_used=s->payload_used=s->payload_length=0;
 return 0;
}

/* Consume all bytes, including any number of complete frames and a partial
 * final frame. Return 0 for valid complete/partial input, -1 on malformed
 * input; that failure persists, and following calls consume nothing.
 * Accepted wire frames: heartbeat3/empty, status4/one byte0..4, and
 * CANCEL11 or PROMPT14/four-byte big-endian token. Old cue7 and PCM5/10 are
 * rejected: active canary metadata must never swallow or overwrite PCM.
 * A truncated frame alone is not an error or cancellation; the integrating
 * caller must separately enforce EOF/deadline policy.
 */
static inline int steve_play_control_feed(struct steve_play_control *s,const unsigned char *bytes,size_t count){
 if(s->invalid)return -1;
 if(count && !bytes){s->invalid=1;return -1;}
 for(size_t i=0;i<count;i++){
  if(s->header_used<sizeof(s->header)){
   s->header[s->header_used++]=bytes[i];
   if(s->header_used<sizeof(s->header))continue;
   uint32_t length=steve_play_control_u32(s->header+1);
   unsigned kind=s->header[0];
   if(!((kind==3 && length==0) || (kind==4 && length==1) ||
        ((kind==11 || kind==14) && length==4))){s->invalid=1;return -1;}
   s->payload_length=(unsigned)length;
   if(length)continue;
  }else s->payload[s->payload_used++]=bytes[i];
  if(s->payload_used==s->payload_length && steve_play_control_complete(s)){
   s->invalid=1;return -1;
  }
 }
 return 0;
}
#endif
