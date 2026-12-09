"""Marked inbox lines carry ids; unread / ack; --wake prints every unread line; ls first line; eod stops."""
import argparse, io, os, sys, contextlib
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from test_up import TestHandover
from shepherd import cli, config, dispatch


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(list(argv))
    return code, out.getvalue()


class Unread(D):
    def setUp(self):
        super().setUp()
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "0"

    def three(self):
        cfg = config.load()
        for t in ("one", "two", "three"):
            dispatch.notify(cfg, "w", t)
        dispatch._append_inbox(cfg, ["plain line"])
        return cfg

    def test_ids_and_unread_lists_all(self):
        cfg = self.three()
        items = dispatch.unread(cfg)
        self.assertEqual([i["text"] for i in items], ["w: one", "w: two", "w: three"])
        self.assertEqual(len({i["id"] for i in items}), 3)
        code, out = run("inbox", "unread")
        self.assertEqual(code, 0)
        for i in items:
            self.assertIn("#%s w: " % i["id"], out)
        self.assertIn("unread 3", out.splitlines()[-1])

    def test_ack_by_id_and_before(self):
        cfg = self.three()
        a, b, c = [i["id"] for i in dispatch.unread(cfg)]
        code, out = run("inbox", "ack", "#" + b)
        self.assertEqual(code, 0, out)
        self.assertEqual([i["id"] for i in dispatch.unread(cfg)], [a, c])
        self.assertIn("- [x]", open(cfg["inbox"]["file"]).read())
        self.assertEqual(run("inbox", "ack", "nope1")[0], 2)
        self.assertEqual(run("inbox", "ack", "--all-before", "23:59")[0], 0)
        self.assertEqual(dispatch.unread(cfg), [])
        self.assertIn("plain line", open(cfg["inbox"]["file"]).read())
        self.assertEqual(run("inbox", "ack")[0], 2)

    def test_old_lines_without_id(self):
        cfg = config.load()
        os.makedirs(os.path.dirname(cfg["inbox"]["file"]), exist_ok=True)
        with open(cfg["inbox"]["file"], "w") as f:
            f.write("- [ ] 09:00 !! w: old one\n")
        (it,) = dispatch.unread(cfg)
        self.assertTrue(it["id"].startswith("h"))
        self.assertEqual(dispatch.ack(cfg, [it["id"]])[0], [it["id"]])
        self.assertEqual(dispatch.unread(cfg), [])

    def test_wake_prints_all_unread(self):
        cfg = self.three()
        dispatch.mark_woken(cfg)
        la = self.reg("a"); self.write(la, "[status 09:00] running · x\n")
        dispatch.scan_once(config.load())
        self.write(la, "[status 10:00] done · x\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            dispatch.inbox_loop(config.load(), interval=0.01, wake=True, quiet=True)
        txt = out.getvalue()
        for t in ("w: one", "w: two", "w: three", "a: [status 10:00] done"):
            self.assertIn(t, txt)
        self.assertIn("unread 4", txt.splitlines()[-1])

    def test_wake_watch_prints_all_unread(self):
        cfg = self.three()
        dispatch.mark_woken(cfg)
        dispatch.notify(cfg, "w", "four")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            dispatch.wake_watch(cfg, interval=0.01)
        txt = out.getvalue()
        self.assertIn("w: one", txt)
        self.assertIn("unread 4", txt.splitlines()[-1])

    def test_ls_first_line(self):
        self.three()
        code, out = run("ls")
        self.assertEqual(out.splitlines()[0], "inbox unread 3: shepherd inbox unread")
        run("inbox", "ack", "--all-before", "23:59")
        code, out = run("ls")
        self.assertNotIn("inbox unread", out)

    def test_card_keeps_hyphen(self):
        cfg = config.load()
        cfg["start"]["card_format"] = "{line}-{num}"
        cfg["naming"]["pattern"] = r"^(?P<code>[^-]+)-(?P<mmdd>\d{4})-(?P<card>[^-]+)-.+$"
        ns = argparse.Namespace(name="kP-1125-k098-x-cc", card=None, line=None)
        self.assertEqual(cli.card_of(cfg, ns), "k-098")
        ns = argparse.Namespace(name="kP-1125-k098-x-cc", card="098", line="k")
        self.assertEqual(cli.card_of(cfg, ns), "k-098")
        cfg["start"]["card_format"] = "{card}"
        self.assertEqual(cli.card_of(cfg, ns), "k098")      # default: as the name spells it


class EodStops(TestHandover):
    def test_eod_handover_stops_on_unread(self):
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "0"
        self.first_op(yesterday=False)
        dispatch.notify(config.load(), "w", "please look")
        self.assertEqual(self.sh("eod", "--handover", "-n"), 3, self.out)
        self.assertIn("STOP 0", self.out)
        self.assertIn("w: please look", self.out)
        self.assertNotIn("\n1   sessions", self.out)


del TestHandover

if __name__ == "__main__":
    import unittest
    unittest.main()
