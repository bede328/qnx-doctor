# Paket Submit QNX Global Hackathon — untuk parent (browser)
Deadline: 16 Des 2026 02:00 WIB (15 Des 14:00 ET). Target submit ≤15 Des 23:00 WIB.
Aturan terverifikasi ulang 12 Des 2026 dari https://qnx.devpost.com/rules:
gratis, 18+, Indonesia eligible (dilarang: Brazil/Russia/Crimea/Cuba/Iran/
North Korea + sanksi OFAC), host-tool Linux yang menganalisis software
target QNX 8.0 eligible eksplisit, repo publik + lisensi open-source
terdeteksi, video YouTube publik <3 menit, satu kategori, materi Inggris.

## Langkah browser (urut)
1. Join hackathon di https://qnx.devpost.com/ — akun Devpost gratis,
   email nyon39697@gmail.com (login Google bila tersedia). Password jangan
   dikarang; bila diminta buat password, Bogol set via kartu aman.
2. Buat repo publik GitHub baru bernama `qnx-doctor` (akun bede328),
   push seluruh isi ~/workspace/qnx-doctor/ (termasuk LICENSE MIT di root —
   pastikan lisensi terdeteksi di About). JANGAN push folder demo/ bila
   ingin repo ramping — video tetap di YouTube; demo/qnx-doctor-demo.mp4
   boleh ikut, tidak wajib.
3. Upload video demo ke YouTube (publik): file
   ~/workspace/qnx-doctor/demo/qnx-doctor-demo.mp4 (98 detik, 1280x720,
   tanpa musik berhak cipta). Judul: "qnx-doctor — Static Safety Analyzer
   for QNX 8.0 Projects (QNX Global Hackathon)". Salin URL.
4. Submit di Devpost, isian persis di bawah. Screenshot konfirmasi.
5. Tutorial bonus: field Best Codelab/Tutorial isi URL
   https://github.com/bede328/qnx-doctor/blob/main/docs/TUTORIAL.md
   (sesuaikan bila nama repo/branch beda).

## Isian form Devpost (copy-paste, Inggris)
- Project name: qnx-doctor — Static Safety & Readiness Analyzer for QNX 8.0 Projects
- Tagline: Catch QNX real-time bugs on the host — priority inversion,
  blocking ISRs, unguarded MsgSend, broken boot images — before they reach
  the target.
- Category: Developer Tooling & Host Tools
- Built with: python, qnx-8.0, static-analysis, cli
- Repository URL: https://github.com/bede328/qnx-doctor
- Video URL: (URL YouTube dari langkah 3)
- Tutorial URL: (langkah 5)

### Description (paste)
## Inspiration
The most expensive QNX bugs are design-level real-time mistakes that
compilers happily accept: a mutex without priority inheritance, a printf
inside an interrupt handler, a MsgSend that blocks forever when a server
dies, a busy-wait loop starving the system, an mkifs boot image missing
procnto. I wanted a host tool that catches these in seconds, before code
reaches a target board or QEMU image.

## What it does
qnx-doctor statically analyzes a QNX 8.0 project tree on Linux/macOS/Windows
(Python 3, standard library only) and reports seven rule classes with
severity, file:line, explanation, and a concrete fix hint:
QD001 priority inversion (mutex without PTHREAD_PRIO_INHERIT/PROTECT),
QD002 blocking calls in interrupt handlers, QD003 thread-priority problems
(QNX range 1-255), QD004 MsgSend without a TimerTimeout guard, QD005 malloc
in infinite loops and busy-wait loops, QD006 mkifs image problems (missing
procnto/libc.so/libm.so, no devc-*/devb-* driver, perms=777), and QD007
repository readiness (LICENSE, README with QNX version and build/run).
Output is a colored terminal report, JSON for CI, or a single-file HTML
report; exit codes 0/1/2 plug into CI as a gate.

## Evidence of QNX use
qnx_doctor.py contains a QNX Neutrino API catalog (ChannelCreate,
ConnectAttach, MsgSend/MsgReceive/MsgReply, MsgSendPulse, InterruptAttach,
TimerTimeout, ClockPeriod, shm_open, resmgr_attach, procmgr_ability) with
call-site detection; analyze_build_file() parses QNX-specific artifacts
(mkifs *.build image files, common.mk recursive makefiles, *.bsh boot
scripts); the rules encode QNX semantics (priority inheritance, ISR
restrictions and the SIGEV_PULSE_INIT + InterruptWait pattern,
_NTO_TIMEOUT_SEND/_NTO_TIMEOUT_REPLY). fixtures/ ships three synthetic
QNX 8.0 projects (safe/broken/mixed) with real QNX IPC code and mkifs
images. The broken fixture yields 7 errors and 8 warnings; the safe fixture
is clean.

## How we built it
Pure Python 3 standard library: comment-aware source scanning, brace-matched
handler/loop extraction, and small focused rule functions. 29 unit tests
cover every rule, the fixtures, JSON/HTML output, and exit codes.

## Challenges
Distinguishing real QNX risk from look-alikes without a compiler front end:
comments must not trigger rules, ISR bodies must be brace-matched, and a
blocking receive loop must not be flagged as busy-wait. The test suite pins
each of these behaviors.

## Accomplishments
A zero-dependency host tool that runs anywhere, analyzes a project in well
under a second, and turns QNX real-time design rules into CI-checkable
findings with fix hints a developer can apply immediately.

## What we learned
QNX's priority-driven scheduling makes design-level checks unusually
valuable: most catastrophic failures are visible statically, in the source
and the image build file, long before runtime.

## What's next
More rules (typed-memory flags, resmgr iofunc checks, ClockPeriod misuse),
SARIF output for code-scanning dashboards, and an SDP-aware mode that reads
QNX_TARGET headers when available.

### Build/run instructions (paste)
QNX version targeted: QNX 8.0 (QNX Everywhere / SDP 8.0). Target: host tool
on Linux/macOS/Windows analyzing software for QNX 8.0 (any supported
hardware or QEMU). Toolchain: Python 3.8+, standard library only, no build
step. Run: python3 qnx_doctor.py fixtures/broken (7 errors, 8 warnings,
exit 2); python3 qnx_doctor.py fixtures/safe (clean, exit 0);
python3 -m unittest discover -s tests (29 tests).

## Catatan jujur
- Video demo berupa slide terminal (teks Inggris terbakar, tanpa narasi
  suara/musik) 98 detik — memenuhi <3 menit + publik; kualitas sederhana.
- Peluang orde ≤1% (~4.000 pendaftar, 16 hadiah). Biaya $0.
- Stop condition 15 Des 18:00 WIB sudah terlewati aman: inti jalan 12 Des.
