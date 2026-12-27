#ifndef STEVE_STREAM_STATE_H
#define STEVE_STREAM_STATE_H
/* A transport heartbeat permits stock shutdown, but is not application-ready.
 * The first control/PCM frame follows initial mute/capture and ends startup grace.
 */
struct steve_peer_state { int application_ready; };
static inline void steve_peer_observe(struct steve_peer_state *state,unsigned kind){
 if(kind==4 || kind==5 || kind==6 || kind==7)state->application_ready=1;
}
static inline int steve_peer_timeout(const struct steve_peer_state *state){
 return state->application_ready?15:45;
}
#endif
