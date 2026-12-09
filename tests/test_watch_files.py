"""inbox.watch_files: other tools' alert files go in the inbox, marked; ls shows the alert first;
missing / truncated / hung files; no /proc."""
import io, os, sys, contextlib, inspect, threading, time, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D, FAST
from shepherd import cli, config, dispatch


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        cli.main(list(argv))
    return out.getvalue()


class Watch(D):
    def setUp(self):
        super().setUp()
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "0"
        self.alerts = os.path.join(self.t, "alerts.log")

    def wcfg(self, **w):
        item = {"path": self.alerts, "source": "watchdog"}
        item.update(w)
        c = dict(FAST)
        c["inbox"] = {"watch_files": [item], "watch_timeout": 0.5}
        self.write_config(c)
        return config.load()

    def add(self, *lines):
        with open(self.alerts, "a", encoding="utf-8") as fh:
            for l in lines:
                fh.write(l + "\n")

    def test_default_empty(self):
        self.assertEqual(config.load()["inbox"]["watch_files"], [])

    def test_missing_file_skipped(self):
        cfg = self.wcfg()
        self.assertEqual(dispatch.scan_once(cfg), [])

    def test_lines_marked_and_unread(self):
        cfg = self.wcfg()
        self.add("13:21:53 D pile 4", "partial")
        with open(self.alerts, "a") as fh:
            fh.write("no newline yet")
        out = dispatch.scan_once(cfg)
        self.assertEqual(out, ["watchdog: 13:21:53 D pile 4", "watchdog: partial"])
        self.assertEqual(len(dispatch.scan_once.attention), 2)
        self.assertIn("watchdog: 13:21:53 D pile 4", dispatch.format_unread(cfg))
        self.assertEqual(dispatch.scan_once(cfg), [])          # nothing new
        with open(self.alerts, "a") as fh:
            fh.write("\n")
        self.assertEqual(dispatch.scan_once(cfg), ["watchdog: no newline yet"])

    def test_unmarked(self):
        cfg = self.wcfg(mark=False)
        self.add("x")
        dispatch.scan_once(cfg)
        self.assertEqual(dispatch.unread(cfg), [])

    def test_truncated_rotated_dedup(self):
        cfg = self.wcfg()
        self.add("a", "b", "c")
        dispatch.scan_once(cfg)
        os.replace(self.alerts, self.alerts + ".1")
        self.add("b", "d")
        self.assertEqual(dispatch.scan_once(cfg), ["watchdog: d"])

    def test_ls_alert_first(self):
        cfg = self.wcfg()
        dispatch.notify(cfg, "w", "hello")
        self.add("D pile 3")
        dispatch.scan_once(cfg)
        lines = run("ls").splitlines()
        self.assertEqual(lines[0], "watchdog ALERT: D pile 3")
        self.assertTrue(lines[1].startswith("inbox unread 2"))
        run("inbox", "ack", "--all-before", "23:59")
        self.assertNotIn("ALERT", run("ls"))

    def test_hung_read_does_not_stall(self):
        cfg = self.wcfg()
        self.add("x")
        gate = threading.Event()
        real = os.stat
        target = self.alerts

        def slow(p, *a, **k):
            if p == target:
                gate.wait(5)
            return real(p, *a, **k)
        dispatch.os.stat = slow
        try:
            t = time.time()
            self.assertEqual(dispatch.scan_once(cfg), [])
            self.assertLess(time.time() - t, 2)
        finally:
            gate.set()
            dispatch.os.stat = real
        time.sleep(0.05)
        self.assertEqual(dispatch.scan_once(cfg), ["watchdog: x"])  # next pass reads it

    def test_no_proc(self):
        src = inspect.getsource(dispatch.scan_watch_files) + inspect.getsource(dispatch._read_with_timeout)
        self.assertNotIn("/proc", src)


if __name__ == "__main__":
    unittest.main()
