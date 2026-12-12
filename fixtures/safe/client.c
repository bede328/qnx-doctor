#include <sys/neutrino.h>
#include <time.h>
int main(void) {
    int coid = ConnectAttach(0, 0, 1, 0, 0);
    char msg[64] = "ping", reply[64];
    struct timespec ts = {2, 0};
    TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
                 NULL, &ts, NULL);
    MsgSend(coid, msg, sizeof(msg), reply, sizeof(reply));
    return 0;
}
