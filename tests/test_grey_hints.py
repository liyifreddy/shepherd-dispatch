"""The input box is read by the cursor, per tool, as tmux shows it (`capture-pane -e -p` and
`#{cursor_x} #{cursor_y}`). Seen on current Claude Code, Codex and OpenCode: an empty box keeps the
cursor right after the prompt sign (OpenCode: where text starts), hints / placeholders are drawn
from the cursor on (Claude Code, Codex: dim; OpenCode: the footer's muted colour), typed text ends
at the cursor. Text before the cursor is typed; text after it that is not drawn as that tool's hint
is refused (a hint, or the cursor moved back?), and so is text when the cursor is not on the box."""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from shepherd import config, dispatch

E = "\x1b"
NB = "\xa0"
RULE = E + "[38;5;244m" + "─" * 40 + " name ─"
FOOT = E + "[39m  " + E + "[38;5;220m⏵⏵ auto mode on" + E + "[38;5;248m (shift+tab to cycle)" + E + "[39m"
QUOTE = "  > a quoted line from the output\n  | a table row"


def claude(box, x, below=None, above=QUOTE):
    """A Claude Code screen: output, the box between two rules, the footer; cursor (x, box row)."""
    head = above.split("\n") + [E + "[38;5;248m⎿" + E + "[39m done", RULE]
    return "\n".join(head + [box, RULE, FOOT] + (below or [])), (x, len(head))


def codex(box, x):
    lines = ["  " + E + "[38;2;99;168;248m>_ " + E + "[1m" + E + "[39mOpenAI Codex" + E + "[0;2m (v0.1)" + E + "[0m",
             "", box, "", "  " + E + "[38;2;246;226;183mmodel medium" + E + "[39m · ~/proj"]
    return "\n".join(lines), (x, 2)


with open(os.path.join(HERE, "fakes", "opencode_screen.txt"), encoding="utf-8") as fh:
    OC = fh.read()
OC_Y = next(i for i, l in enumerate(OC.split("\n")) if "Ask anything" in l)
OC_X = dispatch._SGR.sub("", OC.split("\n")[OC_Y]).index("Ask")


def opencode(muted, text=None, text_fg=None, at_end=True):
    """The real OpenCode screen in a theme: placeholder and footer muted parts in `muted`; with
    `text`, typed in text_fg, the cursor after it (at_end) or moved back to its start."""
    s = OC.replace("38;2;128;128;128", muted)
    if text is None:
        return s, (OC_X, OC_Y)
    s = s.replace(E + "[" + muted + "mAsk anything", E + "[" + text_fg + "m" + text + E + "[" + muted + "m")
    return s, (OC_X + (len(text) if at_end else 0), OC_Y)


# one-dark: text #abb2bf, muted #5c6370; solarized dark: text #839496 (base0), muted #586e75
ONE_DARK = ("38;2;171;178;191", "38;2;92;99;112")
SOLARIZED = ("38;2;131;148;150", "38;2;88;110;117")

EMPTY = {
    "claude idle hint": claude(E + "[39m❯" + NB + E + "[2mcommit the reviewed files" + E + "[0m", 2) + ("claude",),
    "claude idle hint, wide": claude(E + "[39m❯" + NB + E + "[2m提交日志" + E + "[0m", 2) + ("claude",),
    "claude busy, grey prompt": claude(E + "[38;5;248m❯" + NB + E + "[39m", 2) + ("claude",),
    "claude queued hint": claude(E + "[38;5;248m❯" + NB + E + "[2m" + E + "[39mPress up to edit queued messages"
                                 + E + "[0m", 2) + ("claude",),
    "claude empty": claude(E + "[39m❯" + NB, 2) + ("claude",),
    "codex placeholder": codex(E + "[1m›" + E + "[0m " + E + "[2mAsk Codex to do anything" + E + "[0m", 2) + ("codex",),
    "opencode placeholder": opencode("38;2;128;128;128") + ("opencode",),
    "opencode one-dark placeholder": opencode(ONE_DARK[1]) + ("opencode",),
    "opencode solarized placeholder": opencode(SOLARIZED[1]) + ("opencode",),
}

TYPED = {   # name: (screen, cursor, tool, what was typed)
    "claude typed": claude(E + "[39m❯" + NB + "half typed words", 18) + ("claude", "half typed words"),
    "claude typed while busy": claude(E + "[38;5;248m❯" + NB + E + "[39mplease hold on", 16)
                               + ("claude", "please hold on"),
    "claude typed, wide": claude(E + "[39m❯" + NB + "你好", 6) + ("claude", "你好"),
    "claude typed, cursor moved back": claude(E + "[39m❯" + NB + "hello", 2) + ("claude", "hello"),
    "claude typed, grey > line under the box": claude(
        E + "[39m❯" + NB + "deploy now", 12,
        below=[E + "[38;5;244m> " + E + "[2mstatus: main · 3 files" + E + "[0m", E + "[2m› more" + E + "[0m"])
        + ("claude", "deploy now"),
    "claude one letter, drawn cursor on it": claude(E + "[39m❯" + NB + E + "[7mx" + E + "[27m", 3) + ("claude", "x"),
    "claude typed in 256-colour 250": claude(E + "[39m❯" + NB + E + "[38;5;250mI typed this" + E + "[39m", 14)
                                      + ("claude", "I typed this"),
    "claude 246 hint, no override": claude(E + "[39m❯" + NB + E + "[38;5;246mrun the tests" + E + "[39m", 2)
                                    + ("claude", "run the tests"),
    "codex typed": codex(E + "[1m›" + E + "[0m hello", 7) + ("codex", "hello"),
    "codex typed, cursor moved back": codex(E + "[1m›" + E + "[0m hello", 2) + ("codex", "hello"),
    "opencode one-dark typed": opencode(ONE_DARK[1], "hello there", ONE_DARK[0]) + ("opencode", "hello there"),
    "opencode solarized typed": opencode(SOLARIZED[1], "hello there", SOLARIZED[0]) + ("opencode", "hello there"),
    "opencode typed, cursor moved back": opencode(ONE_DARK[1], "hello there", ONE_DARK[0], at_end=False)
                                         + ("opencode", "hello there"),
}


def claude_rows(rows, x, row, top=RULE):
    """A Claude Code box of several lines; the cursor in column x of its line `row`."""
    head = QUOTE.split("\n") + [top]
    return "\n".join(head + rows + [RULE, FOOT]), (x, len(head) + row), "claude"


def codex_rows(rows, x, row):
    head = ["› an earlier message", "", "• an answer", ""]
    foot = ["", "  " + E + "[38;2;246;226;183mmodel medium" + E + "[39m · ~/proj",
            "  " + E + "[1m?" + E + "[0m for shortcuts"]
    return "\n".join(head + rows + foot), (x, len(head) + row), "codex"


def opencode_rows(rows, x, row, beside=""):
    """The real OpenCode screen with several lines in its box (`beside`: text right of the box)."""
    lines = OC.split("\n")
    blank = lines[OC_Y - 1]
    white = E + "[48;2;30;30;30m"
    assert white in blank
    new = [blank.replace(white + "  ", white + "  " + E + "[38;2;238;238;238m" + r + E + "[38;2;255;255;255m", 1)
           .replace(" " * len(r) + E + "[48;2;10;10;10m", E + "[48;2;10;10;10m" + beside) for r in rows]
    return "\n".join(lines[:OC_Y] + new + lines[OC_Y + 1:]), (OC_X + x, OC_Y + row), "opencode"


CL, CX = E + "[39m❯", E + "[1m›" + E + "[0m"      # an empty first line: the prompt sign alone
SECOND = "  second line"
MULTI = {   # name: (screen, cursor, tool), the words that must be read as typed
    "claude, only line 2, cursor on line 1": (claude_rows([CL, SECOND], 2, 0), "second line"),
    "claude, only line 2, cursor after it": (claude_rows([CL, SECOND], 13, 1), "second line"),
    "claude, cursor on an empty line 3": (claude_rows([CL + NB + "first", SECOND, ""], 2, 2), "first second line"),
    "claude, line 3 is only >": (claude_rows([CL, SECOND, "  >"], 2, 2), "second line >"),
    "claude, a typed row of dashes": (claude_rows([CL, "  " + "─" * 20, SECOND], 2, 0), "─" * 20 + " second line"),
    "claude, prompt sign scrolled away": (claude_rows(["  row 15", "  row 16", ""], 2, 2,
                                                      top="─── ↑ 18 more " + "─" * 30), "row 15 row 16"),
    "codex, only line 2, cursor on line 1": (codex_rows([CX, SECOND], 2, 0), "second line"),
    "codex, only line 2, cursor after it": (codex_rows([CX, SECOND], 13, 1), "second line"),
    "codex, only line 3": (codex_rows([CX, "", "  third line"], 2, 0), "third line"),
    "codex, cursor on an empty line 3": (codex_rows([CX + " first", SECOND, ""], 2, 2), "first second line"),
    "opencode, only line 2, cursor on line 1": (opencode_rows(["", "second line"], 0, 0), "second line"),
    "opencode, only line 2, cursor after it": (opencode_rows(["", "second line"], 11, 1), "second line"),
    "opencode, cursor on an empty line 3": (opencode_rows(["first", "second line", ""], 0, 2), "first second line"),
}


class CursorRules(D):
    def read(self, screen, cursor, tool):
        return dispatch.input_box_detail(config.load(), screen=screen, cursor=cursor, tool=tool)

    def test_hints_read_as_empty(self):
        for k, (screen, cur, tool) in EMPTY.items():
            d = self.read(screen, cur, tool)
            self.assertIsNotNone(d, k)
            self.assertEqual(d["text"], "", (k, d))

    def test_typed_is_refused(self):
        for k, (screen, cur, tool, said) in TYPED.items():
            d = self.read(screen, cur, tool)
            self.assertTrue(d and d["text"].startswith(said), (k, d))
            note = dispatch.box_refusal(d)
            self.assertTrue(note.startswith('input box not empty: "%s' % said), (k, note))
            self.assertIn("\\e[", note, k)                    # the captured line, escapes shown
            self.assertIn("drawn ", note, k)                   # and how it was read
            self.assertNotIn("quoted line", note, k)           # not another line on screen

    def test_every_line_of_the_box_counts(self):
        for k, (args, said) in MULTI.items():
            d = self.read(*args)
            self.assertIsNotNone(d, k)
            self.assertEqual(d["text"], said, (k, d))
            self.assertIn(said.split()[-1], dispatch.box_refusal(d), k)    # the line it is about is shown
        d = self.read(*MULTI["claude, only line 2, cursor on line 1"][0])
        self.assertIn("on a line below", d["reading"])
        self.assertIn("second line", d["raw"])

    def test_empty_or_hint_on_several_lines(self):
        hint = [CL + NB + E + "[2ma long suggestion", E + "[2m  that wraps" + E + "[0m"]
        for k, args in {"claude, wrapped hint": claude_rows(hint, 2, 0),
                        "claude, two empty lines": claude_rows([CL, ""], 2, 1),
                        "codex, two empty lines": codex_rows([CX, ""], 2, 0),
                        "opencode, two empty lines": opencode_rows(["", ""], 0, 1),
                        "opencode, text beside the box": opencode_rows(["", ""], 0, 0, beside=" Context")}.items():
            d = self.read(*args)
            self.assertIsNotNone(d, k)
            self.assertEqual(d["text"], "", (k, d))

    def test_send_refuses_typing_on_another_line(self):
        self.reg("b")
        for k in ("claude, only line 2, cursor on line 1", "claude, prompt sign scrolled away"):
            (screen, cur, _), said = MULTI[k]
            self.show(screen, cur)
            self.sh("send", "b", "--text", "hello")
            self.assertEqual(self.deliveries()[-1]["result"], "refused", k)
            self.assertIn('input box not empty: "%s"' % said, self.deliveries()[-1]["note"], k)
        with open(os.environ["FAKE_TMUX_CALLS"]) as fh:
            self.assertNotIn("paste-buffer", fh.read())

    def test_cursor_moved_back_says_so(self):
        d = self.read(*TYPED["claude typed, cursor moved back"][:3])
        self.assertIn("cursor moved back", d["reading"])
        d = self.read(*TYPED["opencode typed, cursor moved back"][:3])
        self.assertIn("muted colour", d["reading"])

    def test_no_cursor_on_the_box(self):
        screen, _, tool = EMPTY["claude idle hint"]
        d = self.read(screen, None, tool)                      # hidden cursor: a hint cannot be told
        self.assertEqual(d["text"], "commit the reviewed files")
        self.assertIn("cursor is not on the box line (hidden)", d["reading"])
        screen, _, tool = EMPTY["claude empty"]
        self.assertEqual(self.read(screen, None, tool)["text"], "")    # nothing in the box: empty either way

    def test_ghost_sgr_is_an_override(self):
        screen, cur, tool, _ = TYPED["claude 246 hint, no override"]
        self.cfg(send={"ghost_sgr": ["38;5;246"]})
        self.assertEqual(self.read(screen, cur, tool)["text"], "")
        screen, cur, tool, _ = TYPED["claude typed in 256-colour 250"]
        self.assertEqual(self.read(screen, cur, tool)["text"], "I typed this")
        # a listed colour before the cursor is still typed
        self.assertEqual(self.read(screen, cur, tool)["text"], "I typed this")

    # --- through send, with the fake tmux showing the screen and the cursor
    def show(self, screen, cursor):
        st_p = os.environ["FAKE_TMUX_STATE"]
        with open(st_p) as fh:
            st = json.load(fh)
        st.setdefault("_pane", {})["agents:b"] = screen
        st.setdefault("_cursor", {})["agents:b"] = list(cursor)
        with open(st_p, "w") as fh:
            json.dump(st, fh)

    def test_send_refuses_with_the_line(self):
        self.reg("b")
        screen, cur, _, _ = TYPED["claude typed, grey > line under the box"]
        self.show(screen, cur)
        self.sh("send", "b", "--text", "hello")
        self.assertIn('input box not empty: "deploy now" · line: ', self.out + self.err)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "refused")
        self.assertIn("text before the cursor", d["note"])
        self.assertNotIn("\t", d["note"])

    def test_send_through_queued_hint(self):
        self.reg("b")
        screen, cur, _ = EMPTY["claude queued hint"]
        self.show(screen, cur)
        self.sh("send", "b", "--text", "hello")
        self.assertNotIn("input box not empty", self.out + self.err)

    def test_dim_survives_colour_reset(self):
        self.assertEqual(dispatch.strip_ghost("a" + E + "[2m" + E + "[39mb" + E + "[0mc"), "ac")
        self.assertEqual(dispatch.strip_ghost("a" + E + "[38;5;248mb" + E + "[39mc"), "abc")    # colour alone
        cells = dispatch._cells("❯" + NB + "你好x")
        self.assertEqual([x["col"] for x in cells], [0, 1, 2, 4, 6])                          # wide = 2 columns


if __name__ == "__main__":
    import unittest
    unittest.main()
