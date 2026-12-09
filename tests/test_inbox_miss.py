"""done lines that the inbox used to miss; `inbox --wake`."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from shepherd import config, dispatch

ZH = json.load(open(os.path.join(os.path.dirname(HERE), "examples", "zh", "config.json"), encoding="utf-8"))


class Forms(D):
    def test_default_forms(self):
        import re
        rx = re.compile(config.load()["status"]["line_re"])
        for l in ["[status 10:00] done · x", "- [status UTC 10:00] done · x", "Status: done · x",
                  "status: Done · x", "[status] stuck · x"]:
            self.assertTrue(rx.search(l), l)
        self.assertFalse(rx.search("the status: we are done · x"))

    def test_zh_forms(self):
        import re
        rx = re.compile(ZH["status"]["line_re"])
        done = next(k for k, v in ZH["status"]["aliases"].items() if v == "done")   # the example's word
        for l in ["【状态 本地 16:41】{0} · c-086", "- 【状态 本地 16:41】{0} · c-086", "状态：{0} · c-085",
                  "状态: {0} · c-085", "【状态】{0} · c-085", "- 状态：{0} · c-083 · 做完"]:
            l = l.format(done)
            m = rx.search(l); self.assertTrue(m, l); self.assertEqual(m.group("word"), done)


class InPlace(D):
    def scan(self): return dispatch.scan_once(config.load())

    def test_status_edited_above_offset(self):
        la = self.reg("b")
        self.write(la, "# b\n\n[status 09:45] running · card\n\nnotes\n"); self.scan()
        self.write(la, "more notes\n"); self.scan()
        txt = open(la, encoding="utf-8").read().replace("[status 09:45] running", "[status 09:57] done")
        open(la, "w", encoding="utf-8").write(txt)
        out = self.scan()
        self.assertIn("b: [status 09:57] done · card", out)
        self.assertIn("!! b: [status 09:57] done · card", self.inbox())
        self.assertEqual(self.scan(), [])           # reported once

    def test_no_double_on_append(self):
        la = self.reg("a"); self.write(la, "[status 09:00] running · x\n"); self.scan()
        self.write(la, "[status 10:00] done · x\n"); out = self.scan()
        self.assertEqual(out, ["a: [status 10:00] done · x"])


class Wake(D):
    def test_wake_returns_on_done(self):
        la = self.reg("a"); self.write(la, "[status 09:00] running · x\n")
        dispatch.scan_once(config.load())
        self.write(la, "[status 10:00] done · x\n")
        lines = dispatch.inbox_loop(config.load(), interval=0.01, wake=True, quiet=True)
        self.assertEqual(dispatch.scan_once.attention, ["a: [status 10:00] done · x"])
        self.assertIn("a: [status 10:00] done · x", lines)

    def test_running_is_not_attention(self):
        la = self.reg("a"); self.write(la, "[status 09:00] running · x\n")
        dispatch.scan_once(config.load())
        self.assertEqual(dispatch.scan_once.attention, [])
        self.assertNotIn("!!", self.inbox())


if __name__ == "__main__":
    import unittest
    unittest.main()
