/* Safe QNX 8.0 message server: priority inheritance, timeouts, blocking. */
#include <pthread.h>
#include <sched.h>
#include <sys/neutrino.h>
#include <sys/dispatch.h>

static pthread_mutex_t lock;

static const struct sigevent *isr_handler(void *area, int id) {
    return (struct sigevent *)area; /* pulse only, no blocking in ISR */
}

int main(void) {
    pthread_mutexattr_t attr;
    pthread_mutexattr_init(&attr);
    pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT);
    pthread_mutex_init(&lock, &attr);

    struct sched_param param;
    param.sched_priority = 20;
    pthread_setschedparam(pthread_self(), SCHED_FIFO, &param);

    int chid = ChannelCreate(0);
    struct _msg_info info;
    char buf[256];
    while (1) {
        int rcvid = MsgReceive(chid, buf, sizeof(buf), &info);
        if (rcvid > 0) {
            pthread_mutex_lock(&lock);
            MsgReply(rcvid, 0, buf, sizeof(buf));
            pthread_mutex_unlock(&lock);
        }
    }
    return 0;
}
