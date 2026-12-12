# qnx-doctor — Static Safety & Readiness Analyzer for QNX 8.0 Projects

**Category: Developer Tooling & Host Tools** (QNX Global Hackathon)

qnx-doctor is a host-based developer tool that statically analyzes a
**QNX 8.0 (QNX Everywhere / SDP 8.0)** project on your Linux/macOS/Windows
workstation and reports real-time safety and readiness problems *before* the
code reaches a target board or QEMU image. It needs no QNX installation, no
hardware, and no third-party Python packages — just Python 3.

## Why

The most expensive QNX bugs are design-level real-time mistakes: a mutex
without priority inheritance that inverts priorities under load, a `printf`
inside an interrupt handler, a `MsgSend` that blocks forever when a server
dies, a busy-wait loop that starves the system, or an mkifs boot image that
is missing `procnto`. Compilers accept all of these. qnx-doctor flags them in
seconds, with file:line locations and concrete fix hints, and its exit code
plugs straight into CI.

## Evidence of QNX use (where to look)

- `qnx_doctor.py` → `QNX_APIS`: a catalog of QNX Neutrino APIs
  (`ChannelCreate`, `ConnectAttach`, `MsgSend`/`MsgReceive`/`MsgReply`,
  `MsgSendPulse`, `InterruptAttach`, `TimerTimeout`, `ClockPeriod`,
  `shm_open`, `resmgr_attach`, `procmgr_ability`, …) with call-site
  detection in C/C++ sources.
- `analyze_build_file()`: parsers/checks for QNX-specific build artifacts —
  mkifs image build files (`*.build`: `procnto`, `libc.so`, `devc-*`/`devb-*`
  drivers, `perms=` attributes), QNX recursive makefiles (`common.mk`,
  `USEFILE`, `$(QNX_TARGET)`/`qcc` references), `*.bsh` boot scripts.
- Rules QD001–QD007 encode QNX real-time semantics: priority inheritance
  (`PTHREAD_PRIO_INHERIT`), ISR context restrictions and the
  `SIGEV_PULSE_INIT` + `InterruptWait` pattern, QNX priority range 1–255,
  `_NTO_TIMEOUT_SEND`/`_NTO_TIMEOUT_REPLY` timeouts for message passing.
- `fixtures/` contains three synthetic QNX 8.0 projects (safe / broken /
  mixed) with real QNX IPC code and mkifs image files.

## Rules

| Rule | Severity | Checks |
|------|----------|--------|
| QD001 | error | Mutex without `PTHREAD_PRIO_INHERIT`/`PROTECT` → priority inversion |
| QD002 | error | Blocking call (`printf`, `malloc`, `MsgSend`, …) in an interrupt handler |
| QD003 | warning/error | RT thread without explicit priority; priority outside 1–255 or in the system band |
| QD004 | warning | `MsgSend` with no `TimerTimeout` guard → deadlock risk |
| QD005 | warning/error | `malloc` in an infinite loop; busy-wait loop with no blocking call |
| QD006 | error/warning/info | mkifs image missing `procnto`/`libc.so`/`libm.so`, no `devc-*`/`devb-*`, `perms=777`; build file never mentions QNX |
| QD007 | warning/info | No LICENSE, no README, README without QNX version or build/run section |

## Build & run instructions

- **QNX version targeted:** QNX 8.0 (QNX Everywhere / SDP 8.0)
- **Target:** host tool — runs on Linux/macOS/Windows; analyzes software
  targeting QNX 8.0 on any supported hardware or QEMU
- **Toolchain:** Python 3.8+ (standard library only), no build step

```sh
git clone <this-repo> qnx-doctor
cd qnx-doctor

# Analyze the bundled broken fixture (7 errors, 8 warnings, exit code 2)
python3 qnx_doctor.py fixtures/broken

# Analyze the safe fixture (clean, exit code 0)
python3 qnx_doctor.py fixtures/safe

# Analyze your own QNX project, JSON for CI, HTML report for humans
python3 qnx_doctor.py /path/to/your/qnx-project
python3 qnx_doctor.py /path/to/your/qnx-project --json
python3 qnx_doctor.py /path/to/your/qnx-project --html report.html

# Run the test suite (29 tests)
python3 -m unittest discover -s tests
```

Exit codes: `0` clean, `1` warnings only, `2` errors found — drop it into CI
as a gate before building your QNX image.

## Example output

See [`docs/example-broken.txt`](docs/example-broken.txt) and
[`docs/example-safe.txt`](docs/example-safe.txt). Tutorial:
[`docs/TUTORIAL.md`](docs/TUTORIAL.md).

## License

MIT — see [LICENSE](LICENSE).
