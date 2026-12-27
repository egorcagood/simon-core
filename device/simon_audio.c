/* Simon Lite 2 audio bridge. Fixed audio protocol on stdin/stdout only.
 * Capture: one flag (1 = blocked), then 320 mono samples at 16 kHz.
 * Playback: P + 960 stereo frames at 48 kHz, E drains, H heartbeat.
 * Never open capture in --check. Never open a socket or alter the mixer.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/input.h>
#include <poll.h>
#include <signal.h>
#include <stdio.h>
#include <sys/ioctl.h>
#include <sys/prctl.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#include "input_safety.h"
#include "audio_frontend.h"

static int transfer(int fd, void *data, size_t n, int writing) {
    unsigned char *p = data;
    while (n) {
        ssize_t got = writing ? write(fd,p,n) : read(fd,p,n);
        if (got < 0 && errno == EINTR) continue;
        if (got <= 0) return -1;
        n -= got;
        p += got;
    }
    return 0;
}

static int muted(int fd) {
    unsigned char bits[8]={0};
    if (ioctl(fd,EVIOCGSW(sizeof(bits)),bits)<0) return -1;
    return (bits[SW_MUTE_DEVICE/8]>>(SW_MUTE_DEVICE%8))&1;
}

static int convert(struct steve_filter *filter, const int16_t *raw, unsigned char *packet) {
    int count=0;
    for (int i=0;i<960;i++) {
        int16_t sample;
        if (steve_filter_feed(filter,raw[8*i+2],&sample)) {
            memcpy(packet+1+2*count,&sample,sizeof(sample));
            count++;
        }
    }
    return count == STEVE_FRAME ? 0 : -1;
}

#ifndef SIMON_TEST
static int audio_child(int play, pid_t *pid) {
    int fds[2];
    if (pipe2(fds,O_CLOEXEC)) return -1;
    pid_t parent=getpid();
    *pid=fork();
    if (*pid<0) { close(fds[0]);close(fds[1]);return -1; }
    if (!*pid) {
        if (prctl(PR_SET_PDEATHSIG,SIGTERM) || getppid()!=parent) _exit(125);
        if (dup2(fds[play?0:1],play?0:1)<0) _exit(125);
        int null=open("/dev/null",O_RDWR);
        if (null<0 || dup2(null,play?1:0)<0) _exit(125);
        if (play)
            execl("/usr/bin/aplay","aplay","-q","-N","-D","dmix_spk_plug",
                  "-t","raw","-f","S16_LE","-c","2","-r","48000",(char*)0);
        else
            execl("/usr/bin/arecord","arecord","-q","-N","-D","hw:0,1",
                  "-t","raw","-f","S16_LE","-c","8","-r","48000",(char*)0);
        _exit(126);
    }
    close(fds[play?0:1]);
    return fds[play?1:0];
}

static long seconds(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_MONOTONIC,&t)) _exit(9);
    return t.tv_sec;
}

int main(int argc,char **argv) {
    if (argc!=2) return 2;
    int gpio=open("/dev/input/event1",O_RDONLY|O_NONBLOCK|O_CLOEXEC);
    char name[80]={0};
    if (gpio<0 || ioctl(gpio,EVIOCGNAME(sizeof(name)-1),name)<0 ||
        strcmp(name,"gpio-keys") || muted(gpio)<0) return 3;
    if (!strcmp(argv[1],"--check")) return 0;
    if (strcmp(argv[1],"--stream")) return 2;
    signal(SIGPIPE,SIG_IGN);
    int cap=-1,out=-1,warmup=15;
    pid_t rec=-1,play=-1;
    struct steve_filter filter={0};
    long last=seconds();
    for (;;) {
        alarm(5); /* fail closed even if a pipe stops draining */
        if (seconds()-last>8) return 4;
        int block=muted(gpio);
        if (block<0 || steve_drain_input(gpio)) return 5;
        if (block) {
            if (cap>=0) return 5;
            unsigned char silence[641]={1};
            if (transfer(1,silence,sizeof(silence),1)) return 6;
            usleep(20000);
        } else if (cap<0) {
            cap=audio_child(0,&rec);
            if (cap<0) return 6;
        }
        struct pollfd fds[]={{0,POLLIN,0},{cap,POLLIN,0},{gpio,POLLIN,0}};
        if (poll(fds,3,block?0:1000)<0) return 6;
        for (int i=0;i<3;i++)
            if (fds[i].revents&(POLLERR|POLLHUP|POLLNVAL)) return 6;
        if (fds[2].revents && steve_drain_input(gpio)) return 5;
        if (fds[1].revents&POLLIN) {
            int16_t raw[960*8];
            unsigned char frame[641]={0};
            if (transfer(cap,raw,sizeof(raw),0) || steve_drain_input(gpio) ||
                muted(gpio)!=0) return 5;
            if (warmup) { frame[0]=1; warmup--; }
            else if (convert(&filter,raw,frame)) return 6;
            if (steve_drain_input(gpio) || muted(gpio)!=0 ||
                transfer(1,frame,sizeof(frame),1)) return 5;
        }
        if (fds[0].revents&POLLIN) {
            unsigned char tag,pcm[3840];
            if (transfer(0,&tag,1,0)) return 6;
            last=seconds();
            if (tag=='H') continue;
            if (tag=='E') {
                if (out>=0) { close(out);out=-1; }
                continue;
            }
            if (tag!='P' || transfer(0,pcm,sizeof(pcm),0)) return 6;
            if (block || muted(gpio)!=0 || steve_drain_input(gpio)) return 5;
            if (out<0) {
                if (play>0) {
                    int status=0;
                    if (waitpid(play,&status,0)<0 || status!=0) return 7;
                }
                out=audio_child(1,&play);
                if (out<0) return 7;
            }
            if (transfer(out,pcm,sizeof(pcm),1)) return 7;
        }
    }
}
#endif
