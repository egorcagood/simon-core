/* Dedicated nonblocking local control, separate from network PCM. Included
 * after baseline mark/child helpers; all files live in a new private RAM base. */
#ifndef STEVE_STOP_CHANNEL_H
#define STEVE_STOP_CHANNEL_H
#include "interrupt_state.h"
static int local_stop_enabled,local_stop_fd=-1,local_stop_player;
static char local_stop_base[256];
static struct steve_interrupt local_stop_state;
static unsigned char local_stop_partial[5];static unsigned local_stop_used;
static uint32_t local_stop_waiting,local_stop_capture_token;static double local_stop_since;
static uint32_t steve_stop_u32(const unsigned char *b){return ((uint32_t)b[0]<<24)|((uint32_t)b[1]<<16)|((uint32_t)b[2]<<8)|b[3];}
static void steve_stop_bytes(unsigned char *b,uint32_t t){b[0]=(unsigned char)(t>>24);b[1]=(unsigned char)(t>>16);b[2]=(unsigned char)(t>>8);b[3]=(unsigned char)t;}
static int steve_stop_path(char *out,size_t count,const char *name){return snprintf(out,count,"%s/%s",local_stop_base,name)>=(int)count?-1:0;}
static int steve_stop_publish(const char *name,uint32_t token){
 char path[300],temp[310];if(steve_stop_path(path,sizeof(path),name) || snprintf(temp,sizeof(temp),"%s.new",path)>=(int)sizeof(temp))return -1;
 int fd=open(temp,O_WRONLY|O_CREAT|O_TRUNC|O_NOFOLLOW|O_CLOEXEC,0600);if(fd<0)return -1;
 struct stat st;unsigned char b[4];steve_stop_bytes(b,token);
 int okay=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_uid==getuid() && (st.st_mode&0777)==0600 && write(fd,b,4)==4;
 if(close(fd))okay=0;
 if(!okay || rename(temp,path))return -1;
 return 0;
}
static int steve_stop_read(const char *name,uint32_t *token){
 char path[300];if(steve_stop_path(path,sizeof(path),name))return -1;
 int fd=open(path,O_RDONLY|O_NOFOLLOW|O_CLOEXEC);if(fd<0){if(errno==ENOENT){*token=0;return 0;}return -1;}
 struct stat st;unsigned char b[5];int okay=fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_uid==getuid() && (st.st_mode&0777)==0600;
 ssize_t n=okay?read(fd,b,5):-1;close(fd);if(n!=4)return -1;
 *token=steve_stop_u32(b);return *token<=0x7fffffffu?0:-1;
}
static int steve_stop_init(const char *base,int player){
 if(!local_stop_enabled)return 0;
 if(snprintf(local_stop_base,sizeof(local_stop_base),"%s",base)>=(int)sizeof(local_stop_base))return -1;
 local_stop_player=player;char path[300];if(steve_stop_path(path,sizeof(path),"stop.fifo"))return -1;
 if(player && mkfifo(path,0600))return -1;
 local_stop_fd=open(path,O_RDWR|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW);if(local_stop_fd<0)return -1;
 struct stat st;if(fstat(local_stop_fd,&st) || !S_ISFIFO(st.st_mode) || st.st_uid!=getuid() || (st.st_mode&0777)!=0600)return -1;
 return 0;
}
static int steve_stop_check(int *cancel){
 if(!local_stop_enabled || !local_stop_player)return 0;
 for(unsigned batch=0;batch<32;batch++){
  ssize_t n=read(local_stop_fd,local_stop_partial+local_stop_used,5-local_stop_used);
  if(n<0){if(errno==EINTR)continue;if(errno==EAGAIN)break;return -1;}
  if(!n)break;
  local_stop_used+=(unsigned)n;
  if(local_stop_used==5){
   unsigned kind=local_stop_partial[0];uint32_t token=steve_stop_u32(local_stop_partial+1);local_stop_used=0;
   if(kind==1){if(steve_interrupt_begin(&local_stop_state,token))return -1;continue;}
   if(kind!=2)return -1;
   int result=steve_interrupt_stop(&local_stop_state,token,now());if(result<0)return -1;
   if(result){
    *cancel=1;led.listen_until=led.ack_until=led.error_until=0;
    if(unlink(led.busy) && errno!=ENOENT)return -1;
    fprintf(stderr,"STEVE_LOCAL_CANCEL token=%u\n",token);
   }
  }
 }
 if(local_stop_state.pending){*cancel=1;if(now()-local_stop_state.since>12)return -1;}
 return 0;
}
/* Upstream aplay1.2.1 handles SIGINT through its PCM close path; this vendor
 * build reports that version, but its cleanup behavior is not yet verified.
 * A hard-killed or unexpectedly terminated player is NOT a reusable sound path.
 * Own direct child remains unreaped until waitpid below, so its PID cannot reuse.
 * This changes only the negotiated candidate, not legacy cancellation/mute. */
static int steve_stop_finish_child(pid_t child){
 if(kill(child,SIGINT)<0 && errno!=ESRCH)return -1;
 for(unsigned i=0;i<75;i++){
  int status=0;pid_t result=waitpid(child,&status,WNOHANG);
  if(result==child){
   int clean=WIFEXITED(status) && (WEXITSTATUS(status)==0 || WEXITSTATUS(status)==1);
   fprintf(stderr,"STEVE_STOP_CHILD graceful=%d\n",clean);
   return clean?0:-1;
  }
  if(result<0 && errno!=EINTR)return -1;
  if(stopping)break;
  (void)poll(0,0,10);
 }
 /* Only the graceful wait above is bounded. Existing emergency child_end uses
  * a blocking reap; an uninterruptible child can still stall until supervision.
  * Caller fails closed: no STOP ACK or new cue. Hardware recovery is unproved. */
 (void)child_end(child,1);
 fprintf(stderr,"STEVE_STOP_CHILD graceful=0\n");
 return -1;
}
static int steve_stop_onset(unsigned char *out,size_t *used,size_t capacity){
 if(local_stop_waiting || local_stop_capture_token>=0x7fffffffu || *used+9>capacity)return -1;
 uint32_t token=++local_stop_capture_token;unsigned char b[5]={1};steve_stop_bytes(b+1,token);
 if(write(local_stop_fd,b,5)!=5 || header(out+*used,25,4))return -1;
 memcpy(out+*used+5,b+1,4);*used+=9;return 0;
}
/* One writer (capture), fixed five-byte atomic FIFO message. Caller appends the
 * matching STOP to its existing serialized upstream stream after any partial PCM. */
static int steve_stop_request(unsigned char *out,size_t *used,size_t capacity){
 if(local_stop_waiting)return 0;
 uint32_t token=local_stop_capture_token;if(!token)return 0;
 unsigned char b[5]={2};steve_stop_bytes(b+1,token);
 if(write(local_stop_fd,b,5)!=5)return -1;
 local_stop_waiting=token;local_stop_since=now();
 if(*used+9>capacity || header(out+*used,22,4))return -1;
 memcpy(out+*used+5,b+1,4);*used+=9;return 1;
}
static int steve_stop_capture_barrier(void){
 if(!local_stop_waiting)return 0;
 uint32_t token=0;if(steve_stop_read("stop-ack",&token))return -1;
 if(token==local_stop_waiting){local_stop_waiting=0;return 1;}
 return now()-local_stop_since>12?-1:0;
}
#endif
