"""Grey hint text in today's input boxes is not typed text.
The screens are written the way `tmux capture-pane -e -p` gives them from a current Claude Code
(prompt sign grey while it works, hints drawn \\e[2m\\e[39m) and from OpenCode (true-colour grey
placeholder in a bar box). Hints, a working session's empty box and the queued-message hint read
as empty; a box someone typed into is refused, and the refusal shows the line and how it was read."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from shepherd import config, dispatch

E = "\x1b"
NB = "\xa0"
RULE = E + "[38;5;244m" + "─" * 40 + " name ─\n" + E + "[39m"
FOOT = "\n" + RULE + "  " + E + "[38;5;220m⏵⏵ auto mode on" + E + "[38;5;248m (shift+tab to cycle)" + E + "[39m"


def claude(box_line, above=""):
    return (above + E + "[38;5;248m⎿" + E + "[39m done\n" + RULE + box_line + FOOT)


SENT = E + "[38;5;248m" + E + "[48;5;236m❯ " + E + "[38;5;231m[lead -> b · #0000aaaa]" + E + "[39m\n"
QUOTE = "  > a quoted line from the output\n  | a table row\n"

PANES = {
    # idle, a suggestion after the prompt sign (SGR 2)
    "claude_hint": claude(E + "[39m❯" + NB + E + "[2mcommit the reviewed files and the log" + E + "[0m"),
    # working: the prompt sign itself is grey and the box is empty
    "claude_busy_empty": claude(E + "[38;5;248m❯" + NB + E + "[39m", above=SENT + QUOTE),
    # working with a message queued: dim set, then only the colour reset (39)
    "claude_queued_hint": claude(E + "[38;5;248m❯" + NB + E + "[2m" + E + "[39mPress up to edit queued messages"
                                 + E + "[0m", above=QUOTE),
    # a hint drawn in a lighter grey of the 256-colour ramp, and in a near-grey true colour
    "claude_hint_250": claude(E + "[39m❯" + NB + E + "[38;5;250mrun the tests" + E + "[39m"),
    "claude_hint_rgb": claude(E + "[39m❯" + NB + E + "[38;2;120;124;140mrun the tests" + E + "[39m"),
    # a drawn cursor (inverse) on the first character of a hint
    "claude_cursor_hint": claude(E + "[39m❯" + NB + E + "[7mc" + E + "[27m" + E + "[2mommit it" + E + "[0m"),
    # someone typed, while the session works (grey sign) and while idle
    "claude_typed_busy": claude(E + "[38;5;248m❯" + NB + E + "[39mplease hold on" + E + "[7m " + E + "[27m",
                                above=QUOTE),
    "claude_typed": claude(E + "[39m❯" + NB + "half typed words"),
}


class GreyHints(D):
    def pane(self, text):
        st_p = os.environ["FAKE_TMUX_STATE"]
        with open(st_p) as fh:
            st = json.load(fh)
        st.setdefault("_pane", {})["agents:b"] = text
        with open(st_p, "w") as fh:
            json.dump(st, fh)

    def plan(self):
        return dispatch.send_plan(config.load(), "b", "hello there, a message")

    def test_hints_read_as_empty(self):
        self.reg("b")
        for k in ("claude_hint", "claude_busy_empty", "claude_queued_hint", "claude_hint_250",
                  "claude_hint_rgb", "claude_cursor_hint"):
            self.pane(PANES[k]); p = self.plan()
            self.assertEqual(p["refused"], "", (k, p))
            self.assertEqual(p["input"], "", k)          # the box is seen, and it is empty

    def test_opencode_placeholder_reads_as_empty(self):
        with open(os.path.join(HERE, "fakes", "opencode_screen.txt"), encoding="utf-8") as fh:
            screen = fh.read()
        d = dispatch.input_box_detail(config.load(), screen=screen)
        self.assertEqual(d["text"], "")
        self.assertIn("Ask anything", d["raw"])
        typed = screen.replace(E + "[38;2;128;128;128mAsk anything", E + "[38;2;238;238;238mhello there"
                               + E + "[38;2;128;128;128m")
        d = dispatch.input_box_detail(config.load(), screen=typed)
        self.assertEqual(d["text"], "hello there")
        self.assertIn("38;2;238;238;238", d["reading"])

    def test_typed_refused_with_the_line(self):
        self.reg("b")
        for k, said in (("claude_typed_busy", "please hold on"), ("claude_typed", "half typed words")):
            self.pane(PANES[k]); p = self.plan()
            self.assertTrue(p["refused"].startswith('input box not empty: "%s"' % said), (k, p))
            self.assertIn("\\e[", p["refused"], k)                      # the captured line, escapes shown
            self.assertIn("drawn in default colour", p["refused"], k)
            self.assertNotIn("quoted line", p["refused"], k)             # not an earlier line on screen

    def test_send_refusal_note(self):
        self.reg("b"); self.pane(PANES["claude_typed"])
        self.sh("send", "b", "--text", "hello")
        self.assertIn('input box not empty: "half typed words"', self.out + self.err)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "refused")
        self.assertTrue(d["note"].startswith('input box not empty: "half typed words" · line: '), d)
        self.assertNotIn("\t", d["note"])

    def test_send_through_queued_hint(self):
        self.reg("b"); self.pane(PANES["claude_queued_hint"])
        self.sh("send", "b", "--text", "hello")
        self.assertNotIn("input box not empty", self.out + self.err)

    def test_dim_survives_colour_reset(self):
        self.assertEqual(dispatch.strip_ghost("a" + E + "[2m" + E + "[39mb" + E + "[0mc"), "ac")
        self.assertEqual(dispatch.strip_ghost("a" + E + "[38;5;248mb" + E + "[22mc" + E + "[39md"), "ad")
        self.assertEqual(dispatch.strip_ghost("a" + E + "[38;5;153mb" + E + "[39m"), "ab")      # blue, not grey
        self.assertEqual(dispatch.strip_ghost("a" + E + "[38;2;238;238;238mb"), "ab")          # near white


if __name__ == "__main__":
    import unittest
    unittest.main()
