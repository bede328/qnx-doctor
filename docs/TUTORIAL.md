# Tutorial: Catch QNX 8.0 Real-Time Bugs Before They Reach the Target

*Best Codelab/Tutorial entry — qnx-doctor, QNX Global Hackathon*

In 10 minutes you will run a static safety check on a QNX 8.0 project,
understand the three most dangerous real-time bug classes it finds, fix them,
and wire the check into CI. No QNX installation or hardware required — this
is a host tool; it analyzes software that targets QNX 8.0.

## 1. Get the tool

```sh
git clone <qnx-doctor-repo> qnx-doctor
cd qnx-doctor
python3 qnx_doctor.py --version
```

Python 3.8+, standard library only.

## 2. Analyze a broken QNX project

```sh
python3 qnx_doctor.py fixtures/broken
echo "exit code: $?"   # 2 = errors found
```

You will see 7 errors and 8 warnings. The three that would hurt most on a
real target:

### Priority inversion (QD001)

```c
pthread_mutex_init(&lock, NULL);   /* no priority protocol */
```

On QNX's priority-driven scheduler, a low-priority thread holding this mutex
can block a high-priority thread indefinitely while medium-priority work
preempts the holder. Fix:

```c
pthread_mutexattr_t attr;
pthread_mutexattr_init(&attr);
pthread_mutexattr_setprotocol(&attr, PTHREAD_PRIO_INHERIT);
pthread_mutex_init(&lock, &attr);
```

### Blocking inside an interrupt handler (QD002)

```c
static const struct sigevent *my_isr_handler(void *area, int id) {
    printf("interrupt!\n");        /* blocks, allocates, does I/O */
    void *p = malloc(64);
    ...
}
```

ISR context must never block. Return a pulse event and do the work in a
thread:

```c
static struct sigevent event;
SIGEV_PULSE_INIT(&event, coid, SIGEV_PULSE_PRIO_INHERIT, PULSE_CODE, 0);
InterruptAttach(irq, isr_handler, &event, sizeof(event), 0);
/* worker thread: InterruptWait() -> process -> InterruptUnmask() */
```

### MsgSend without a timeout (QD004)

`MsgSend` blocks until the server replies. If the server dies, your thread
blocks forever. Arm a timeout first:

```c
struct timespec ts = {2, 0};
TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND | _NTO_TIMEOUT_REPLY,
             NULL, &ts, NULL);
MsgSend(coid, msg, sizeof(msg), reply, sizeof(reply));
```

The fixture also triggers QD003 (no explicit priority / priority 200 in the
system band), QD005 (`malloc` in an infinite loop + busy-wait), QD006 (mkifs
image without `procnto`/`libc.so`, `perms=777`), and QD007 (no LICENSE/README).

## 3. Analyze a safe project

```sh
python3 qnx_doctor.py fixtures/safe   # clean, exit code 0
```

Compare `fixtures/safe/server.c` with `fixtures/broken/bad.c` — same QNX IPC
shape (`ChannelCreate`/`MsgReceive`/`MsgReply`), but with priority
inheritance, an explicit priority of 20, a pulse-only ISR, and a blocking
receive loop instead of a busy-wait.

## 4. Analyze your own QNX 8.0 project

```sh
python3 qnx_doctor.py /path/to/your/project
python3 qnx_doctor.py /path/to/your/project --json > report.json
python3 qnx_doctor.py /path/to/your/project --html report.html
```

qnx-doctor scans C/C++ sources for QNX API call sites, parses mkifs
`*.build` image files and QNX `common.mk` makefiles, and checks repository
readiness (LICENSE, README with QNX version + build/run instructions).

## 5. Gate CI on it

```yaml
- name: QNX static safety check
  run: python3 qnx_doctor.py ./my-qnx-project   # fails the job on errors
```

Exit codes: `0` clean, `1` warnings, `2` errors.

## 6. Run the tests / extend a rule

```sh
python3 -m unittest discover -s tests   # 29 tests
```

Each rule is a small function in `qnx_doctor.py` (`analyze_source`,
`analyze_build_file`, `analyze_repo`). Add your own check, a fixture snippet
in `tests/test_qnx_doctor.py`, and a row in the README rule table.

## Recap

Compilers accept priority inversion, blocking ISRs, and unguarded `MsgSend`.
qnx-doctor catches them on the host, in seconds, before they become field
failures on a QNX 8.0 target.
