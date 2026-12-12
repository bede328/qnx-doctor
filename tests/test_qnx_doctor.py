import json
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import qnx_doctor as qd

ROOT = os.path.join(os.path.dirname(__file__), "..")
FIX = os.path.join(ROOT, "fixtures")


def rules(findings):
    return {f.rule for f in findings}


class FixtureTests(unittest.TestCase):
    def test_safe_clean(self):
        f, _ = qd.analyze(os.path.join(FIX, "safe"))
        self.assertEqual(f, [])

    def test_broken_all_rules(self):
        f, _ = qd.analyze(os.path.join(FIX, "broken"))
        self.assertTrue({"QD001", "QD002", "QD003", "QD004", "QD005",
                         "QD006", "QD007"} <= rules(f))

    def test_mixed_partial(self):
        f, _ = qd.analyze(os.path.join(FIX, "mixed"))
        self.assertIn("QD001", rules(f))
        self.assertNotIn("QD004", {x.rule for x in f if x.path == "server.c"})

    def test_api_catalog_hits(self):
        _, hits = qd.analyze(os.path.join(FIX, "safe"))
        apis = {h["api"] for h in hits}
        self.assertTrue({"ChannelCreate", "MsgReceive", "MsgSend",
                         "TimerTimeout"} <= apis)

    def test_exit_codes(self):
        for name, code in [("safe", 0), ("broken", 2)]:
            r = subprocess.run([sys.executable,
                                os.path.join(ROOT, "qnx_doctor.py"),
                                os.path.join(FIX, name), "--no-color"],
                               capture_output=True, text=True)
            self.assertEqual(r.returncode, code, name)

    def test_json_output(self):
        r = subprocess.run([sys.executable,
                            os.path.join(ROOT, "qnx_doctor.py"),
                            os.path.join(FIX, "broken"), "--json"],
                           capture_output=True, text=True)
        data = json.loads(r.stdout)
        self.assertEqual(data["tool"], "qnx-doctor")
        self.assertTrue(data["findings"])
        self.assertTrue(data["qnx_api_call_sites"])

    def test_html_output(self):
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "r.html")
            qd.main([os.path.join(FIX, "broken"), "--html", out,
                     "--no-color"])
            self.assertIn("QD001", open(out).read())


class RuleTests(unittest.TestCase):
    def analyze_snippet(self, src, name="x.c", extra=None):
        d = tempfile.mkdtemp()
        with open(os.path.join(d, name), "w") as f:
            f.write(src)
        with open(os.path.join(d, "LICENSE"), "w") as f:
            f.write("MIT\n")
        with open(os.path.join(d, "README.md"), "w") as f:
            f.write("QNX 8.0 build run\n")
        for n, c in (extra or {}).items():
            with open(os.path.join(d, n), "w") as f:
                f.write(c)
        return qd.analyze(d)[0]

    def test_qd001_fires(self):
        f = self.analyze_snippet("void f(){pthread_mutex_init(&m,0);}")
        self.assertIn("QD001", rules(f))

    def test_qd001_inherit_ok(self):
        f = self.analyze_snippet(
            "void f(){pthread_mutexattr_setprotocol(&a,PTHREAD_PRIO_INHERIT);"
            "pthread_mutex_init(&m,&a);}")
        self.assertNotIn("QD001", rules(f))

    def test_qd001_protect_ok(self):
        f = self.analyze_snippet(
            "void f(){int p=PTHREAD_PRIO_PROTECT;pthread_mutex_init(&m,0);}")
        self.assertNotIn("QD001", rules(f))

    def test_qd002_printf_isr(self):
        f = self.analyze_snippet(
            "void my_handler(void){printf(\"x\");}")
        self.assertIn("QD002", rules(f))

    def test_qd002_pulse_isr_ok(self):
        f = self.analyze_snippet(
            "const struct sigevent* isr_handler(void*a,int i){return a;}")
        self.assertNotIn("QD002", rules(f))

    def test_qd002_msgsend_isr(self):
        f = self.analyze_snippet("void interrupt_handler(void){MsgSend(1,0,0,0,0);}")
        self.assertIn("QD002", rules(f))

    def test_qd003_no_priority(self):
        f = self.analyze_snippet("int main(){ChannelCreate(0);}")
        self.assertIn("QD003", rules(f))

    def test_qd003_priority_set(self):
        f = self.analyze_snippet(
            "int main(){ChannelCreate(0);pthread_setschedparam(0,0,0);}")
        self.assertNotIn("QD003", rules(f))

    def test_qd003_out_of_range(self):
        f = self.analyze_snippet("void f(){p.sched_priority=300;}")
        self.assertTrue(any(x.rule == "QD003" and x.severity == "error"
                            for x in f))

    def test_qd003_system_band(self):
        f = self.analyze_snippet("void f(){p.sched_priority=100;}")
        self.assertTrue(any(x.rule == "QD003" and x.severity == "warning"
                            for x in f))

    def test_qd004_msgsend_no_timeout(self):
        f = self.analyze_snippet("void f(){MsgSend(1,0,0,0,0);}")
        self.assertIn("QD004", rules(f))

    def test_qd004_with_timeout_ok(self):
        f = self.analyze_snippet(
            "void f(){TimerTimeout(0,0,0,0,0);MsgSend(1,0,0,0,0);}")
        self.assertNotIn("QD004", rules(f))

    def test_qd005_malloc_loop(self):
        f = self.analyze_snippet(
            "void f(){while(1){malloc(8);MsgReceive(0,0,0,0);}}")
        self.assertIn("QD005", rules(f))

    def test_qd005_busy_wait(self):
        f = self.analyze_snippet("void f(){while(1){x++;}}")
        self.assertTrue(any(x.rule == "QD005" and x.severity == "error"
                            for x in f))

    def test_qd005_blocking_loop_ok(self):
        f = self.analyze_snippet(
            "void f(){while(1){MsgReceive(0,0,0,0);}}")
        self.assertNotIn("QD005", rules(f))

    def test_qd006_missing_procnto(self):
        f = self.analyze_snippet("int main(){}", extra={"i.build": "libc.so\n"})
        self.assertIn("QD006", rules(f))

    def test_qd006_perms777(self):
        f = self.analyze_snippet(
            "int main(){}", extra={
                "i.build": "procnto\nlibc.so\nlibm.so\ndevc-con\n"
                           "[perms=777] /x = y\n"})
        self.assertTrue(any("777" in x.message for x in f))

    def test_qd006_good_image(self):
        f = self.analyze_snippet(
            "int main(){}", extra={
                "i.build": "procnto\nlibc.so\nlibm.so\ndevc-con\n"})
        self.assertNotIn("QD006", rules(f))

    def test_qd007_no_license(self):
        d = tempfile.mkdtemp()
        open(os.path.join(d, "x.c"), "w").write("int main(){}")
        f, _ = qd.analyze(d)
        self.assertIn("QD007", rules(f))

    def test_comments_ignored(self):
        f = self.analyze_snippet(
            "// pthread_mutex_init(&m,0);\n/* MsgSend(1,0,0,0,0); */\n"
            "int main(){}")
        self.assertNotIn("QD001", rules(f))
        self.assertNotIn("QD004", rules(f))

    def test_line_numbers(self):
        f = self.analyze_snippet("\n\nvoid f(){MsgSend(1,0,0,0,0);}")
        hit = [x for x in f if x.rule == "QD004"][0]
        self.assertEqual(hit.line, 3)

    def test_bad_dir_exit(self):
        self.assertEqual(qd.main(["/nonexistent-xyz"]), 2)


if __name__ == "__main__":
    unittest.main()
