/* Broken QNX project: every rule fires. */
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/neutrino.h>

static pthread_mutex_t lock;

static const struct sigevent *my_isr_handler(void *area, int id) {
    printf("interrupt!\n");
    void *p = malloc(64);
    (void)p;
    return NULL;
}

int main(void) {
    pthread_mutex_init(&lock, NULL);
    struct sched_param param;
    param.sched_priority = 200;
    int chid = ChannelCreate(0);
    int coid = ConnectAttach(0, 0, 1, 0, 0);
    char msg[64], reply[64];
    MsgSend(coid, msg, sizeof(msg), reply, sizeof(reply));
    while (1) {
        void *buf = malloc(128);
        (void)buf;
    }
    return 0;
}
