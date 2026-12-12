#!/usr/bin/env python3
"""qnx-doctor — Static Safety & Readiness Analyzer for QNX 8.0 projects.

A host-based developer tool (Linux/macOS/Windows, Python 3 stdlib only) that
statically analyzes a QNX 8.0 project tree and reports real-time safety and
readiness problems before the code ever reaches a target:

  * QNX build files: common.mk / Makefile fragments, mkifs image build
    files (*.build), *.bsh boot scripts, procnto/startup configuration.
  * QNX API usage catalog: ChannelCreate, ConnectAttach, MsgSend/MsgReceive,
    MsgSendPulse, InterruptAttach, TimerTimeout, ClockPeriod, shm_open,
    sched_setscheduler / pthread_setschedparam, sync mutexes, pulses.
  * Real-time risk rules (each finding: severity, file:line, explanation,
    fix hint):
      QD001 priority inversion — mutex without PTHREAD_PRIO_INHERIT/PROTECT
      QD002 blocking call in interrupt handler (printf/malloc/MsgSend/...)
      QD003 real-time thread without explicit priority / out-of-range priority
      QD004 MsgSend without a timeout guard (TimerTimeout) — deadlock risk
      QD005 dynamic allocation / busy-wait inside a real-time loop
      QD006 mkifs image missing essential entries / loose file permissions
      QD007 repository readiness (license, build/run README, QNX version)

Output: colored terminal report, JSON (--json), single-file HTML (--html).
Exit code: 0 = clean, 1 = warnings, 2 = errors (CI friendly).
"""
import argparse
import html
import json
import os
import re
import sys

VERSION = "1.0.0"

# ---------------------------------------------------------------- QNX catalog
QNX_APIS = {
    "ChannelCreate": "IPC channel creation (QNX Neutrino message passing)",
    "ChannelCreate_r": "IPC channel creation, resource-manager variant",
    "ConnectAttach": "attach a connection to a channel (client side IPC)",
    "ConnectDetach": "detach an IPC connection",
    "MsgSend": "synchronous message send (blocks until reply)",
    "MsgReceive": "receive a message or pulse on a channel",
    "MsgReply": "reply to a received message",
    "MsgSendPulse": "non-blocking pulse send",
    "MsgDeliverEvent": "deliver a sigevent to a client",
    "InterruptAttach": "attach an interrupt handler (ISR context)",
    "InterruptAttachEvent": "attach an interrupt event (thread context)",
    "InterruptWait": "wait for an interrupt event",
    "TimerTimeout": "arm a timeout for a blocking kernel call",
    "ClockPeriod": "set/read the system clock period (tick)",
    "shm_open": "POSIX shared memory (QNX typed memory capable)",
    "procmgr_ability": "QNX process manager ability control",
    "resmgr_attach": "resource manager dispatch attach",
    "dispatch_create": "resource manager dispatch handle",
    "iofunc_attr_init": "resource manager I/O function attributes",
    "sched_setscheduler": "set scheduling policy/priority",
    "pthread_setschedparam": "set thread scheduling parameters",
    "pthread_mutexattr_setprotocol": "set mutex priority protocol",
    "SyncMutexLock": "QNX sync mutex lock",
    "SIGEV_PULSE_INIT": "initialize a pulse sigevent",
}

BLOCKING_IN_ISR = ["printf", "fprintf", "malloc", "calloc", "realloc", "free",
                   "MsgSend", "MsgReceive", "sleep", "usleep", "nanosleep",
                   "pthread_mutex_lock", "fopen", "open", "read", "write"]

SOURCE_EXTS = {".c", ".h", ".cpp", ".cc", ".hpp", ".cxx"}
BUILD_NAMES = {"common.mk", "Makefile", "makefile", "GNUmakefile"}
SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", "venv"}

SEVERITY_ORDER = {"error": 0, "warning": 1, "info": 2}


class Finding:
    def __init__(self, rule, severity, path, line, message, hint):
        self.rule, self.severity, self.path = rule, severity, path
        self.line, self.message, self.hint = line, message, hint

    def to_dict(self):
        return dict(rule=self.rule, severity=self.severity, file=self.path,
                    line=self.line, message=self.message, hint=self.hint)


def read_text(path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def strip_comments(src):
    """Blank out // and /* */ comments, preserving line numbers."""
    src = re.sub(r"/\*.*?\*/",
                 lambda m: "\n" * m.group(0).count("\n"), src, flags=re.S)
    return re.sub(r"//[^\n]*", "", src)


def iter_files(root):
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in sorted(filenames):
            yield os.path.join(dirpath, name)


def rel(root, path):
    return os.path.relpath(path, root)


# ------------------------------------------------------------------- QD001-5
def analyze_source(root, path, findings, api_hits):
    text = read_text(path)
    clean = strip_comments(text)
    lines = clean.splitlines()
    rp = rel(root, path)

    for api in QNX_APIS:
        for m in re.finditer(r"\b" + re.escape(api) + r"\s*\(", clean):
            line = clean[:m.start()].count("\n") + 1
            api_hits.append({"api": api, "file": rp, "line": line,
                             "what": QNX_APIS[api]})

    # QD001 priority inversion: mutex init without priority protocol nearby
    if re.search(r"pthread_mutex_init\s*\(", clean):
        if not re.search(r"PTHREAD_PRIO_INHERIT|PTHREAD_PRIO_PROTECT", clean):
            for i, ln in enumerate(lines, 1):
                if "pthread_mutex_init" in ln:
                    findings.append(Finding(
                        "QD001", "error", rp, i,
                        "Mutex initialized without a priority protocol: a "
                        "low-priority holder can block a high-priority thread "
                        "(priority inversion) on QNX.",
                        "Set pthread_mutexattr_setprotocol(&attr, "
                        "PTHREAD_PRIO_INHERIT) before pthread_mutex_init, or "
                        "use a QNX sync mutex (SyncMutexLock)."))

    # QD002 blocking calls inside interrupt handlers
    handler_spans = []
    for m in re.finditer(r"\b(\w*(?:isr|handler|interrupt)\w*)\s*\([^)]*\)\s*\{",
                         clean, flags=re.I):
        depth, j = 1, m.end()
        while j < len(clean) and depth:
            depth += {"{": 1, "}": -1}.get(clean[j], 0)
            j += 1
        handler_spans.append((m.start(), j, m.group(1)))
    for start, end, name in handler_spans:
        body = clean[start:end]
        for call in BLOCKING_IN_ISR:
            for m in re.finditer(r"\b" + call + r"\s*\(", body):
                line = clean[:start + m.start()].count("\n") + 1
                findings.append(Finding(
                    "QD002", "error", rp, line,
                    f"Blocking call {call}() inside interrupt handler "
                    f"{name}(): ISR context must not block, allocate, or do I/O.",
                    "Return a sigevent (SIGEV_PULSE_INIT) and do the work in "
                    "a thread woken by InterruptWait()."))

    # QD003 explicit priority for threads that use QNX IPC / RT APIs
    uses_rt = re.search(r"\b(ChannelCreate|MsgReceive|InterruptAttach|"
                        r"ClockPeriod)\s*\(", clean)
    sets_prio = re.search(r"sched_setscheduler|pthread_setschedparam|"
                          r"pthread_attr_setschedparam", clean)
    if uses_rt and not sets_prio:
        findings.append(Finding(
            "QD003", "warning", rp, 1,
            "File uses QNX real-time IPC but never sets an explicit thread "
            "priority; default priority makes scheduling analysis impossible.",
            "Call pthread_setschedparam() with a deliberate priority "
            "(QNX range 1-255; typical application band 10-30)."))
    for m in re.finditer(r"sched_priority\s*=\s*(\d+)", clean):
        prio = int(m.group(1))
        if prio < 1 or prio > 255:
            line = clean[:m.start()].count("\n") + 1
            findings.append(Finding(
                "QD003", "error", rp, line,
                f"sched_priority={prio} is outside the QNX priority range "
                "1-255.", "Pick a priority inside 1-255."))
        elif prio > 63:
            line = clean[:m.start()].count("\n") + 1
            findings.append(Finding(
                "QD003", "warning", rp, line,
                f"sched_priority={prio} is in the system/driver band (>63); "
                "application threads there can starve system services.",
                "Keep application priorities in the 10-30 band unless this "
                "is a driver."))

    # QD004 MsgSend without TimerTimeout in the same file
    if re.search(r"\bMsgSend\s*\(", clean) and \
            not re.search(r"\bTimerTimeout\s*\(", clean):
        for i, ln in enumerate(lines, 1):
            if re.search(r"\bMsgSend\s*\(", ln):
                findings.append(Finding(
                    "QD004", "warning", rp, i,
                    "MsgSend() with no TimerTimeout() anywhere in this file: "
                    "if the server dies or never replies, this thread blocks "
                    "forever (deadlock).",
                    "Arm TimerTimeout(CLOCK_REALTIME, _NTO_TIMEOUT_SEND | "
                    "_NTO_TIMEOUT_REPLY, ...) before MsgSend, or use "
                    "MsgSendPulse for fire-and-forget notifications."))

    # QD005 allocation / busy-wait inside loops
    for m in re.finditer(r"\b(while\s*\(\s*1\s*\)|for\s*\(\s*;\s*;\s*\))\s*\{",
                         clean):
        depth, j = 1, m.end()
        while j < len(clean) and depth:
            depth += {"{": 1, "}": -1}.get(clean[j], 0)
            j += 1
        body = clean[m.end():j]
        for call in ("malloc", "calloc", "realloc"):
            for cm in re.finditer(r"\b" + call + r"\s*\(", body):
                line = clean[:m.end() + cm.start()].count("\n") + 1
                findings.append(Finding(
                    "QD005", "warning", rp, line,
                    f"{call}() inside an infinite loop: allocation latency is "
                    "unbounded and fragments the heap in a real-time path.",
                    "Allocate once before the loop, or use a fixed pool / "
                    "typed memory (shm_open with SHMCTL_ flags)."))
        if not re.search(r"MsgReceive|InterruptWait|sched_yield|delay|"
                         r"nanosleep|usleep|sleep|pthread_cond_wait|sem_wait",
                         body):
            line = clean[:m.start()].count("\n") + 1
            findings.append(Finding(
                "QD005", "error", rp, line,
                "Infinite loop with no blocking call: this busy-waits and "
                "starves lower-priority threads on QNX.",
                "Block on MsgReceive()/InterruptWait(), or at minimum "
                "sched_yield() / delay()."))


# --------------------------------------------------------------------- QD006
ESSENTIAL_IMAGE_ENTRIES = ["procnto", "libc.so", "libm.so"]


def analyze_build_file(root, path, findings):
    rp = rel(root, path)
    text = read_text(path)
    if path.endswith(".build"):
        for entry in ESSENTIAL_IMAGE_ENTRIES:
            if entry not in text:
                findings.append(Finding(
                    "QD006", "error", rp, 1,
                    f"mkifs image build file has no '{entry}' entry; the "
                    "image will not boot to a usable QNX system.",
                    f"Add {entry} (and its dependencies) to the image, e.g. "
                    f"via [type=link] or a plain file entry."))
        if "devc-" not in text and "devb-" not in text:
            findings.append(Finding(
                "QD006", "warning", rp, 1,
                "Image has no console/block device driver (devc-*/devb-*); "
                "no console output or storage at boot.",
                "Add devc-con (or your board's devc-*) and a devb-* driver "
                "if you need a filesystem."))
        for i, ln in enumerate(text.splitlines(), 1):
            m = re.search(r"\[.*perms=0?777.*\]", ln)
            if m:
                findings.append(Finding(
                    "QD006", "warning", rp, i,
                    "Image entry with perms=777: world-writable files in a "
                    "boot image are a security and safety hazard.",
                    "Tighten to perms=755 (executables) or 644 (data)."))
    if os.path.basename(path) in BUILD_NAMES or path.endswith(".mk"):
        if "qnx" not in text.lower() and "QNX" not in text:
            findings.append(Finding(
                "QD006", "info", rp, 1,
                "Build file never mentions QNX; qnx-doctor cannot confirm "
                "this builds against the QNX SDP.",
                "Reference $(QNX_TARGET) / qcc so the QNX toolchain is "
                "explicit."))
        if re.search(r"^\s*USEFILE\s*=", text, flags=re.M) is None and \
                os.path.basename(path) == "common.mk":
            findings.append(Finding(
                "QD006", "info", rp, 1,
                "common.mk without USEFILE: QNX recursive makefiles usually "
                "declare the use file for the binary.",
                "Add USEFILE=... pointing at your .use file."))


# --------------------------------------------------------------------- QD007
def analyze_repo(root, findings):
    names = {n.lower() for n in os.listdir(root)} if os.path.isdir(root) \
        else set()
    if not any(n.startswith(("license", "copying")) for n in names):
        findings.append(Finding(
            "QD007", "warning", ".", 0,
            "No LICENSE file at repository root (required for the QNX "
            "hackathon and for reuse).",
            "Add an open-source LICENSE (e.g. MIT) at the root."))
    readme = next((n for n in os.listdir(root)
                   if n.lower().startswith("readme")), None) \
        if os.path.isdir(root) else None
    if not readme:
        findings.append(Finding(
            "QD007", "warning", ".", 0, "No README at repository root.",
            "Add a README with build/run instructions."))
    else:
        text = read_text(os.path.join(root, readme))
        if not re.search(r"qnx\s*8", text, flags=re.I):
            findings.append(Finding(
                "QD007", "info", readme, 1,
                "README never states the QNX version (8.0).",
                "State 'QNX 8.0 (QNX Everywhere / SDP 8.0)' plus target "
                "and toolchain."))
        if not re.search(r"build|run|usage", text, flags=re.I):
            findings.append(Finding(
                "QD007", "info", readme, 1,
                "README has no build/run/usage section.",
                "Document how to build and run the project."))


def analyze(root):
    findings, api_hits = [], []
    for path in iter_files(root):
        ext = os.path.splitext(path)[1].lower()
        if ext in SOURCE_EXTS:
            analyze_source(root, path, findings, api_hits)
        elif path.endswith((".build", ".mk", ".bsh")) or \
                os.path.basename(path) in BUILD_NAMES:
            analyze_build_file(root, path, findings)
    analyze_repo(root, findings)
    findings.sort(key=lambda f: (SEVERITY_ORDER[f.severity], f.path, f.line))
    return findings, api_hits


# -------------------------------------------------------------------- output
COLORS = {"error": "\033[31m", "warning": "\033[33m", "info": "\033[36m"}
RESET = "\033[0m"


def report_text(root, findings, api_hits, fix_hints=True, color=True):
    out = [f"qnx-doctor {VERSION} — analyzing {root}", ""]
    if api_hits:
        apis = sorted({h["api"] for h in api_hits})
        out.append(f"QNX APIs found ({len(api_hits)} call sites): "
                   + ", ".join(apis))
        out.append("")
    if not findings:
        out.append("✓ No findings. This QNX project looks ready.")
    for f in findings:
        tag = f.severity.upper()
        if color:
            tag = f"{COLORS[f.severity]}{tag}{RESET}"
        loc = f"{f.path}:{f.line}" if f.line else f.path
        out.append(f"[{tag}] {f.rule} {loc} — {f.message}")
        if fix_hints:
            out.append(f"        fix: {f.hint}")
    counts = {s: sum(1 for f in findings if f.severity == s)
              for s in SEVERITY_ORDER}
    out.append("")
    out.append(f"Summary: {counts['error']} error(s), "
               f"{counts['warning']} warning(s), {counts['info']} info.")
    return "\n".join(out)


def report_html(root, findings, api_hits):
    rows = "\n".join(
        f"<tr class='{f.severity}'><td>{f.rule}</td><td>{f.severity}</td>"
        f"<td>{html.escape(f.path)}:{f.line}</td>"
        f"<td>{html.escape(f.message)}<br><em>fix: "
        f"{html.escape(f.hint)}</em></td></tr>" for f in findings)
    apis = ", ".join(sorted({h["api"] for h in api_hits})) or "none"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8">
<title>qnx-doctor report</title><style>
body{{font-family:system-ui,sans-serif;margin:2rem}}
table{{border-collapse:collapse;width:100%}}
td,th{{border:1px solid #ccc;padding:.4rem;text-align:left}}
tr.error{{background:#fde8e8}}tr.warning{{background:#fff6db}}
tr.info{{background:#e8f4fd}}</style></head><body>
<h1>qnx-doctor {VERSION}</h1><p>Project: {html.escape(root)}</p>
<p>QNX APIs found: {html.escape(apis)}</p>
<table><tr><th>Rule</th><th>Severity</th><th>Location</th><th>Finding</th></tr>
{rows}</table></body></html>"""


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="qnx-doctor",
        description="Static Safety & Readiness Analyzer for QNX 8.0 projects")
    ap.add_argument("path", nargs="?", default=".",
                    help="QNX project directory to analyze (default: .)")
    ap.add_argument("--json", action="store_true", help="emit JSON report")
    ap.add_argument("--html", metavar="FILE", help="write HTML report to FILE")
    ap.add_argument("--fix-hints", action="store_true", default=True,
                    help="show fix hints (default)")
    ap.add_argument("--no-fix-hints", dest="fix_hints", action="store_false")
    ap.add_argument("--no-color", action="store_true")
    ap.add_argument("--version", action="version",
                    version=f"qnx-doctor {VERSION}")
    args = ap.parse_args(argv)

    root = os.path.abspath(args.path)
    if not os.path.isdir(root):
        print(f"qnx-doctor: not a directory: {args.path}", file=sys.stderr)
        return 2
    findings, api_hits = analyze(root)
    if args.html:
        with open(args.html, "w", encoding="utf-8") as f:
            f.write(report_html(root, findings, api_hits))
    if args.json:
        print(json.dumps({
            "tool": "qnx-doctor", "version": VERSION, "root": root,
            "qnx_api_call_sites": api_hits,
            "findings": [f.to_dict() for f in findings],
        }, indent=2))
    else:
        color = not args.no_color and sys.stdout.isatty()
        print(report_text(root, findings, api_hits, args.fix_hints, color))
    if any(f.severity == "error" for f in findings):
        return 2
    if any(f.severity == "warning" for f in findings):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
