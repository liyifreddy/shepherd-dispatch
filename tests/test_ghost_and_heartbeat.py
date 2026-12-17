"""dim suggestion text in the input box is not "typed"; the background inbox
leaves a heartbeat and ls / status / eod say so when it is not running.
Pane texts are written in the shape of each tool's screen (colours as `capture-pane -e` gives them)."""
import json, os, sys, time, glob
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from shepherd import config, dispatch

E = "\x1b"
PANES = {
    # Claude Code: bordered box, grey "Try ..." suggestion after the prompt glyph
    "claude_ghost": "● Done.\n" + E + "[2m╭────╮" + E + "[0m\n│ > " + E + "[2mTry \"fix lint errors\"" + E + "[22m   │\n╰────╯\n  ? for shortcuts",
    "claude_ghost_256": "│ > " + E + "[38;5;246mcommit the changes" + E + "[39m │",
    "claude_ghost_rgb": "> " + E + "[38;2;153;153;153mrun the tests" + E + "[39m",
    "claude_typed": "│ > rm -rf build" + E + "[7m " + E + "[27m │",
    "claude_typed_after_ghost": "│ > " + E + "[2mTry x" + E + "[0m" + "\n│ > half typed │",
    # Codex: "›" prompt, dim placeholder
    "codex_ghost": "▌ Ready\n› " + E + "[2mImplement {feature}" + E + "[0m\n\n  model medium · ~/proj",
    "codex_typed": "› " + E + "[1mexplain this" + E + "[0m",
    # opencode: "> " prompt with a truecolour grey placeholder
    "opencode_ghost": "  opencode\n> " + E + "[38;2;128;128;128mAsk anything..." + E + "[0m\n  enter send",
    "opencode_typed": "> " + E + "[38;2;238;238;238mhello there" + E + "[0m",
}

class Ghost(D):
    def pane(self, text):
        st_p = os.environ["FAKE_TMUX_STATE"]; st = json.load(open(st_p))
        st.setdefault("_pane", {})["agents:b"] = text; json.dump(st, open(st_p, "w"))
    def plan(self):
        return dispatch.send_plan(config.load(), "b", "hello there, a message")
    def test_ghost_not_typed(self):
        self.reg("b")
        for k in ("claude_ghost", "codex_ghost"):
            self.pane(PANES[k]); p = self.plan()
            self.assertEqual(p["refused"], "", (k, p)); self.assertFalse(p["input"], k)
    def test_typed_refused(self):
        self.reg("b")
        # hints in a colour only (not dim) are not hints by default: send.ghost_sgr is empty
        for k in ("claude_typed", "claude_typed_after_ghost", "codex_typed", "opencode_typed",
                  "claude_ghost_256", "claude_ghost_rgb", "opencode_ghost"):
            self.pane(PANES[k]); p = self.plan()
            self.assertTrue(p["refused"].startswith("input box not empty: "), (k, p)); self.assertTrue(p["input"], k)
    def test_send_through_ghost(self):
        self.reg("b"); self.pane(PANES["claude_ghost"])
        self.sh("send", "b", "--text", "hello")
        self.assertNotIn("input box not empty", self.out + self.err)
        calls = [json.loads(l) for l in open(os.environ["FAKE_TMUX_CALLS"])]
        self.assertTrue([c for c in calls if c[0] == "paste-buffer"])
        self.assertTrue([c for c in calls if c[0] == "capture-pane" and "-e" in c])
    def test_strip(self):
        self.assertEqual(dispatch.strip_ghost("a" + E + "[2mb" + E + "[22mc"), "ac")
        self.assertEqual(dispatch.strip_ghost("a" + E + "[90mb" + E + "[0mc", ["90"]), "ac")
        self.assertEqual(dispatch.strip_ghost("a" + E + "[90mb" + E + "[0mc"), "abc")
        self.assertEqual(dispatch.strip_ghost("a" + E + "[31mb" + E + "[0mc", ["90"]), "abc")

class Heartbeat(D):
    def first(self, *a):
        self.sh(*a); return (self.out.splitlines() or [""])[0]
    def test_never_started(self):
        self.assertIn("INBOX NOT RUNNING (never started)", self.first("ls"))
        self.assertTrue(self.first("ls", "--md").startswith("(no sessions)") or "INBOX" not in self.first("ls", "--md"))
    def test_alive_then_dead(self):
        cfg = config.load()
        dispatch.write_heartbeat(cfg, 60, True)
        self.assertNotIn("INBOX", self.first("ls"))
        hb = json.load(open(dispatch.heartbeat_path(cfg))); hb["time"] -= 1000
        json.dump(hb, open(dispatch.heartbeat_path(cfg), "w"))
        self.assertIn("no pass since", self.first("status"))
        hb["time"] = time.time(); hb["pid"] = 2 ** 22 + 12345
        json.dump(hb, open(dispatch.heartbeat_path(cfg), "w"))
        self.assertIn("is gone", self.first("eod"))
        self.assertTrue(dispatch._pid_alive(1))
    def test_wake_exit_marks(self):
        la = self.reg("a"); cfg = config.load(); dispatch.scan_once(cfg)
        self.write(la, "[status 10:00] done · x\n")
        dispatch.inbox_loop(cfg, interval=0.01, wake=True, quiet=True)
        self.assertIn("exited at", dispatch.inbox_alive(cfg))
        self.assertIn("inbox unread 1", self.first("ls"))      # unread lines come first
        self.assertIn("woke", self.out.splitlines()[1])
    def test_off(self):
        self.cfg(inbox={"warn_dead": False})
        self.assertNotIn("INBOX", self.first("ls"))
