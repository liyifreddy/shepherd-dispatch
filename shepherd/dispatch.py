"""send, inbox and relay.

send   paste a message into a registered session's tmux window, then look for the
       message id in that session's own transcript. If it is not there but still sits in
       the input box, press Enter once more; if it is still not there, say so and stop
       (never keep pressing). Every attempt is one line in deliveries.tsv.
inbox  scan the logs of the sessions the registry says are live (no file-name globs, so
       a newly named session is never missed), append status lines and request keywords
       to the inbox file, and list registered sessions whose log is missing.
relay  a log block "RELAY -> <name>" ... (blank line / end marker) is delivered with
       send by inbox, under guards: recipient registered and live, each block once
       (content hash), size limit, per-pair rate limit. Off by default (relay.enabled).
"""
import contextlib
import datetime
import faulthandler
import fcntl
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import unicodedata
import time

from . import adapters, config, registry

LIVE = ("starting", "unverified", "running", "waiting", "stuck")
DELIVERY_FIELDS = ["time", "sender", "to", "bytes", "id", "result", "via", "note"]


def _now():
    return datetime.datetime.now().astimezone()


def _stamp():
    return _now().isoformat(timespec="seconds")


class TmuxHung(RuntimeError):
    """A tmux call did not return within tmux.timeout seconds (the server is not answering)."""


def tmux_server_pids():
    """Pids of tmux servers of this user, from /proc/<pid>/comm ("tmux: server"). -> list of ints."""
    out = []
    try:
        uid = os.getuid()
        for d in os.listdir("/proc"):
            if not d.isdigit():
                continue
            try:
                if os.stat("/proc/" + d).st_uid != uid:
                    continue
                with open("/proc/%s/comm" % d) as fh:
                    if fh.read().strip() == "tmux: server":
                        out.append(int(d))
            except OSError:
                continue
    except OSError:
        pass
    return sorted(out)


def hung_message(cfg, args):
    pids = tmux_server_pids()
    tpl = cfg["tmux"].get("hung_msg") or ("tmux server not answering (pid {pid}) after {secs}s on `tmux {cmd}`; "
                                          "kill it (kill -KILL {pid}), then `shepherd up` rebuilds the session")
    return tpl.format(pid=",".join(str(p) for p in pids) or "?", secs=cfg["tmux"].get("timeout", 10),
                      cmd=" ".join(args[:1]))


def run_tmux(cfg, args, stdin=None, env=None):
    """Every tmux call goes through here, with tmux.timeout seconds (0 = none). Raises TmuxHung."""
    b = os.environ.get("SHEPHERD_TMUX", cfg["tmux"]["bin"])
    t = float(cfg["tmux"].get("timeout") or 0) or None
    try:
        return subprocess.run([b] + list(args), input=stdin, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              universal_newlines=True, env=env, timeout=t)
    except subprocess.TimeoutExpired:
        raise TmuxHung(hung_message(cfg, list(args)))


def _tmux(cfg, *args, stdin=None):
    return run_tmux(cfg, args, stdin=stdin)


def _sleep(s):
    if s and s > 0:
        time.sleep(s)


# ---------------------------------------------------------------- deliveries log
def deliveries_path(cfg):
    return os.path.join(cfg["state_dir"], "deliveries.tsv")


def log_delivery(cfg, **f):
    p = deliveries_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    new = not os.path.isfile(p)
    with open(p, "a", encoding="utf-8") as fh:
        if new:
            fh.write("\t".join(DELIVERY_FIELDS) + "\n")
        fh.write("\t".join(" ".join(str(f.get(k, "")).split()) for k in DELIVERY_FIELDS) + "\n")


def read_deliveries(cfg):
    p = deliveries_path(cfg)
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    return [dict(zip(DELIVERY_FIELDS, l.split("\t"))) for l in lines[1:] if l.strip()]


# ---------------------------------------------------------------- send
class SendResult:
    def __init__(self, ok, result, msg_id="", note=""):
        self.ok, self.result, self.id, self.note = ok, result, msg_id, note

    def __str__(self):
        return "%s%s" % (self.result, (" · " + self.note) if self.note else "")


def msg_id(sender, to, body):
    seed = "%s\0%s\0%s\0%f" % (sender, to, body, time.time())
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8]


def _no_window(r):
    if r["window"] == "outside":
        return "runs outside tmux (the operator); reach it through the inbox or its reminders"
    return "no tmux window (%s)" % (r["window"] or "none")


_SGR = re.compile(r"\x1b\[([0-9;:]*)m")
_OTHER_ESC = re.compile(r"\x1b(?:\[[0-9;?]*[A-Za-ln-z]|\][^\x07]*\x07|[()][A-Za-z0-9])")


def _sgr_apply(params, st, ghost_fg=()):
    """Apply one SGR parameter list to the drawing state st (dim, ital, inv, fg, fg_ghost).
    Dim (2 / 22), italic (3 / 23), inverse (7 / 27) and the foreground colour (30-37, 90-97, 38;5;n, 38;2;r;g;b / 39)
    are kept apart: 39 resets the colour only, so text drawn \\e[2m\\e[39m stays dim. fg_ghost is set
    only for a colour listed in ghost_fg (send.ghost_sgr, an optional override; empty by default)."""
    ps = re.split("[;:]", params) if params else ["0"]
    i = 0
    while i < len(ps):
        p = ps[i] or "0"
        if p in ("38", "48") and i + 1 < len(ps):
            if ps[i + 1] == "5" and i + 2 < len(ps):
                if p == "38":
                    code = "38;5;" + ps[i + 2]
                    st["fg"], st["fg_ghost"] = code, code in ghost_fg
                i += 3
                continue
            if ps[i + 1] == "2" and i + 4 < len(ps):
                if p == "38":
                    code = "38;2;" + ";".join(ps[i + 2:i + 5])
                    st["fg"], st["fg_ghost"] = code, code in ghost_fg
                i += 5
                continue
        if p == "0":
            st.update(dim=False, ital=False, inv=False, fg="", fg_ghost=False)
        elif p == "2":
            st["dim"] = True
        elif p == "22":
            st["dim"] = False
        elif p == "3":
            st["ital"] = True
        elif p == "23":
            st["ital"] = False
        elif p == "7":
            st["inv"] = True
        elif p == "27":
            st["inv"] = False
        elif p == "39":
            st["fg"], st["fg_ghost"] = "", False
        elif p.isdigit() and (30 <= int(p) <= 37 or 90 <= int(p) <= 97):
            st["fg"], st["fg_ghost"] = p, p in ghost_fg
        i += 1


def _width(c):
    """Terminal cells a character takes (wide East Asian characters 2, combining marks 0)."""
    if unicodedata.combining(c):
        return 0
    return 2 if unicodedata.east_asian_width(c) in ("W", "F") else 1


def _cells(line, ghost_fg=()):
    """The visible characters of one captured line with how and where each was drawn.
    -> [dict(c, col, dim, ital, inv, fg, listed)]: col is the screen column (what tmux's cursor_x counts),
    fg the foreground code ("" = the terminal's default), listed True for a colour in send.ghost_sgr."""
    ghost_fg = set(ghost_fg or ())
    st = {"dim": False, "ital": False, "inv": False, "fg": "", "fg_ghost": False}
    out, pos, col = [], 0, 0

    def take(text):
        nonlocal col
        for c in _OTHER_ESC.sub("", text):
            out.append({"c": c, "col": col, "dim": st["dim"], "ital": st["ital"], "inv": st["inv"],
                        "fg": st["fg"], "listed": st["fg_ghost"]})
            col += _width(c)

    for m in _SGR.finditer(line):
        take(line[pos:m.start()])
        _sgr_apply(m.group(1), st, ghost_fg)
        pos = m.end()
    take(line[pos:])
    return out


def strip_ghost(line, ghost_fg=()):
    """Drop text drawn dim (SGR 2) or in a colour listed in ghost_fg, then all other escapes."""
    return "".join(x["c"] for x in _cells(line, ghost_fg) if not (x["dim"] or x["listed"]))


def _shown(raw, n=200):
    """A captured line as one printable line: ESC as \\e, tabs as spaces, cut to n characters."""
    s = raw.replace("\x1b", "\\e").replace("\t", " ").replace("\r", "")
    return s if len(s) <= n else s[:n] + "…"


def _drawn(cells):
    """How some characters were drawn, for a refusal note: "dim, 38;5;250" / "default colour"."""
    seen = []
    for x in cells:
        if not x["c"].strip():
            continue
        d = ("dim " if x["dim"] else "") + ("italic " if x["ital"] else "") + (x["fg"] or "default colour")
        if d not in seen:
            seen.append(d)
    return ", ".join(seen) or "nothing"


def window_alive(cfg, window):
    """True when the tmux window exists and at least one of its panes is not dead."""
    if ":" not in (window or ""):
        return False
    p = _tmux(cfg, "list-panes", "-t", window, "-F", "#{pane_dead}")
    return p.returncode == 0 and any(x.strip() != "1" for x in p.stdout.split())


def _reopen_if_done(cfg, r, sender, write=True):
    """A done session whose window is still alive may take more work. -> refusal reason or ""."""
    if r["state"] in LIVE:
        return ""
    if r["state"] != "done":
        return "state is %s" % r["state"]
    if not window_alive(cfg, r["window"]):
        return "state is done and its window is gone; shepherd resume %s" % r["name"]
    return ""


def mark_reopened(cfg, name, sender):
    """done -> running after a send or `shepherd reopen`; the note says who reopened it."""
    with registry.locked(cfg) as rows:
        r = registry.find(rows, name)
        if r and r["state"] == "done":
            r["state"] = "running"
            r["ended"] = ""
            r["note"] = "done -> running (%s reopened)" % sender
            return True
    return False


_MISMATCH = re.compile(r"model mismatch: wanted (.*?), saw ([^;]+)")


def settle_row(cfg, name):
    """A message was seen in `name`'s own session: an `unverified` left from its start is out of date.
    -> running, with the model that answers there. A model that really differs from the wanted one stays
    unverified, with the model seen now in the note."""
    r = registry.find(registry.load(cfg), name)
    if not r or not (r["state"] == "unverified" or r["model"].startswith("<")):
        return
    from . import usage
    m = _MISMATCH.search(r["note"])
    seen = adapters.real_model(usage.context(cfg, r)[2]) or (adapters.real_model(m.group(2).strip()) if m else "")
    wanted = m.group(1) if m else ""
    f = {"model": seen or wanted or adapters.real_model(r["model"])}
    if wanted and not adapters.get(cfg, r["tool"]).model_matches(wanted, seen):
        f["note"] = _MISMATCH.sub(lambda _: "model mismatch: wanted %s, saw %s" % (wanted, seen), r["note"], count=1)
    elif r["state"] == "unverified":
        f.update(state="running", note="verified by a delivery " + _stamp())
    registry.update(cfg, name, **f)


def find_message(cfg, ad, r, mid, since):
    """The last look before "not-delivered". -> ("verified" / "queued" / "", note).
    First the registered session: its messages, then the tool's queue (a message whose second Enter
    worked on a busy session is only there). Then other sessions of the same name in the same folder,
    from the registered start (or `since`) on: a session restarted under its name may be registered with the id of the
    one before. The message id in one of them proves which is live; the registry gets that id."""
    if ad.transcript_has(r["cwd"], r["native_id"], mid):
        return "verified", ""
    if ad.transcript_queued(r["cwd"], r["native_id"], mid):
        return "queued", "in %s's queue (busy); read when its turn ends" % r["name"]
    started = adapters._epoch(r.get("started"))
    first = cfg["prompt"]["first_line"].format(name=r["name"])
    for h in ad.find_sessions(r["cwd"], first, min(started or since, since)):
        if h["id"] == r["native_id"]:
            continue
        got = "verified" if ad.transcript_has(r["cwd"], h["id"], mid) else \
            "queued" if ad.transcript_queued(r["cwd"], h["id"], mid) else ""
        if got:
            registry.update(cfg, r["name"], native_id=h["id"])
            return got, "found in session %s; the registry had %s, corrected" % (h["id"], r["native_id"])
    return "", ""


CHOICE_BOX = ("the window shows the 'resume from summary' choice box, not its input box: answer it first "
              "(shepherd resume picks resume.summary_box.choose; by hand: Down, Enter for the full session)")


def input_box(cfg, window, tool=None):
    """Text in the input box of `window` that a human typed, or "" / None (no box seen).
    Read with colours and the cursor (input_box_detail)."""
    d = input_box_detail(cfg, window, tool=tool)
    return None if d is None or d.get("guess") else "" if d.get("asks") else d["text"]


def box_seen(cfg, window, tool=None):
    """Does `window` show the input box of its tool (empty or not), or a question of it?"""
    d = input_box_detail(cfg, window, tool=tool)
    return d is not None and not d.get("guess")


_SHELL = re.compile(r"^-?(?:\S*/)?(?:ba|z|da|k|mk|c|tc|fi)?sh$")


def _shell_there(cfg, window):
    """True when a shell waits for a command in `window` (its tool has exited; tmux.keep_window leaves a
    shell): every foreground process of its terminal is a shell without a script or a -c command. Its prompt
    may look like an input box ("❯"). False also when it cannot be told."""
    tty = _tmux(cfg, "display-message", "-p", "-t", window, "#{pane_tty}").stdout.strip()
    if not tty.startswith("/dev/"):
        return False
    try:
        p = subprocess.run(["ps", "-t", tty[len("/dev/"):], "-o", "stat=,args="], stdout=subprocess.PIPE,
                           stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    front = [l.split()[1:] for l in p.stdout.splitlines() if l.split() and "+" in l.split()[0]]
    return bool(front) and all(a and _SHELL.match(a[0]) and all(
        x.startswith("--") or re.match(r"^-[a-bd-z]+$", x) for x in a[1:]) for a in front)


SHELL_THERE = ("no input box: the tool has exited and a shell is in the window; nothing pasted "
               "(shepherd resume %s)")


def _wait_most(cfg, via, seconds):
    """How long send may wait for something: a relay stops the inbox meanwhile, so relay.wait_seconds at most."""
    s = float(seconds or 0)
    return min(s, float(cfg["relay"].get("wait_seconds") or 0)) if via == "relay" else s


def box_wait(cfg, tool, via="direct"):
    sc = cfg["send"]
    by = sc.get("box_wait_by_tool") or {}
    return _wait_most(cfg, via, by[tool] if tool in by else sc.get("box_wait_seconds"))


def await_box(cfg, r, via="direct"):
    """Wait until r's window shows its tool's input box. -> (input_box_detail, "") or (None, why not).
    With send.input_re "" the box is not read at all: (None, "")."""
    if not cfg["send"].get("input_re"):
        return None, ""
    wait = box_wait(cfg, r["tool"], via)
    deadline = time.time() + wait
    while True:
        if _shell_there(cfg, r["window"]):
            return None, SHELL_THERE % r["name"]
        det = _look(cfg, r)
        if det is not None and not det.get("guess"):
            return det, ""
        if time.time() >= deadline:
            break
        _sleep(min(1.0, max(0.05, wait / 20)))
    if resume_choice(cfg, r["window"]):
        return None, CHOICE_BOX
    last = det["text"] if det else ""
    return None, "no input box seen in %gs, nothing pasted (still starting? look at the window; send.box_wait_seconds)%s" % (
        wait, '; the cursor is on the line "%s"' % _shown(last, 80) if last else "")


@contextlib.contextmanager
def send_lock(cfg, to, wait):
    """One send at a time per session. Two at once read each other's text as someone typing, press Enter on
    it, or both land in one message. Yields a function that lets the next one go before the block ends."""
    d = os.path.join(cfg["state_dir"], "send_locks")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, hashlib.sha256(to.encode("utf-8")).hexdigest()[:16] + ".lock")
    with open(p, "a+") as fh:
        try:
            registry.flock_wait(fh, fcntl.LOCK_EX, wait if wait > 0 else 0.01, p)      # 0 there means: wait for ever
        except registry.LockBusy as e:
            fh.seek(0)               # who has it, as it wrote itself: /proc/locks can take too long on a busy machine
            pid = fh.read().strip()
            raise registry.LockBusy(p, e.holders or ([(int(pid), "WRITE")] if pid.isdigit() else []), e.waited)
        try:
            fh.truncate(0)
            fh.write(str(os.getpid()))
            fh.flush()
            yield lambda: fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def _look(cfg, r):
    """input_box_detail of r's window; what reads as a question is looked at again, up to 3 times. While Hermes
    starts a turn its status line is missing for a moment, and the sign "☤ ❯" then looks like that of a question."""
    d = input_box_detail(cfg, r["window"], tool=r["tool"])
    for _ in range(3):
        if not (d and d.get("asks")):
            break
        time.sleep(0.3)
        d = input_box_detail(cfg, r["window"], tool=r["tool"])
    return d


def _asks(cfg, r):
    """True when r's window shows a question of the tool: an Enter now would answer it."""
    d = _look(cfg, r) if r["tool"] == "hermes" else None
    return bool(d and d.get("asks"))


ASKS = "%s is asking something in its window: nothing pressed, an Enter would answer it; answer it there first"


def _cursor(cfg, window):
    """tmux's cursor in `window`: (x, y) on the visible screen, or None when hidden / unknown."""
    p = _tmux(cfg, "display-message", "-p", "-t", window, "#{cursor_x} #{cursor_y} #{cursor_flag}")
    try:
        x, y, flag = p.stdout.split()[:3]
        return (int(x), int(y)) if p.returncode == 0 and flag == "1" else None
    except ValueError:
        return None


# How each tool marks text in its input box that nobody typed, read only after the cursor:
#   claude, codex: suggestions / placeholders drawn dim (SGR 2).
#   opencode: no suggestions; an empty box shows a placeholder in the theme's muted colour, the colour
#   of the "·" in the footer under the box (read from the screen, not a fixed colour).
#   hermes: placeholders and suggestions all in italics and in one colour of the skin (whichever it is);
#   typed text is upright.
HINT_STYLE = {"claude": "dim", "codex": "dim", "opencode": "placeholder", "hermes": "italic"}


def input_box_detail(cfg, window=None, screen=None, cursor=None, tool=None):
    """The input box of `window` (or of the captured `screen` with `cursor` = (x, y)).
    -> None when no box is seen, else {"text": what a human typed ("" when nothing), "raw": the box
    lines with text as captured, "reading": why it was read so}; "asks": True when it is no place to type
    but the answer to a question the tool is asking (Hermes: an approval, a choice); "guess": True when no
    box is recognised and "text" is only the line the cursor is in (a tool still loading, a shell); "busy":
    True when the box says a turn is running (Hermes only).
    Judged by the cursor, over every line of the box (_box_rows): an empty box keeps the cursor right
    after the prompt sign, so text before the cursor, on its line or a line above, was typed; text after
    it, on its line or a line below, is a hint only when drawn the way `tool` draws hints (HINT_STYLE;
    send.ghost_sgr colours count too). Anything else - text after the cursor drawn like normal text
    (a hint, or someone moved the cursor back?), no cursor on the box - counts as typed, and send
    refuses: pasting into a half-typed box would send someone's words with ours, and the transcript
    check afterwards could not tell."""
    sc = cfg["send"]
    if not sc.get("input_re"):
        return None
    if screen is None:
        cap = _tmux(cfg, "capture-pane", "-p", "-e", "-t", window)
        if cap.returncode != 0:
            return None
        screen = cap.stdout
        if cursor is None:
            cursor = _cursor(cfg, window)
    ghost_fg = sc.get("ghost_sgr") or ()
    raw = screen.split("\n")
    cells = [_cells(l, ghost_fg) for l in raw]
    plain = ["".join(x["c"] for x in cs) for cs in cells]
    cy = cursor[1] if cursor is not None else None
    rows, kind = _box_rows(sc, cells, plain, cy, tool)
    if rows is None:
        return None
    if kind == "guess":
        return {"text": plain[cy].strip(), "raw": raw[cy], "guess": True,
                "reading": "no input box recognised, the cursor is in this line"}
    if kind == "asks":
        i = min(rows)
        return {"text": plain[i].strip(), "raw": raw[i], "asks": True,
                "reading": "the prompt sign says Hermes waits for an answer or runs a command, not for a message; an "
                           "Enter would go there"}
    # the box's shape says which tool drew it: a bar box is OpenCode's, whatever the registry says
    style = "placeholder" if kind == "bar" else (HINT_STYLE.get(tool) or "dim")
    muted = _bar_muted(raw[_bar_footer(sc, plain)], ghost_fg) if kind == "bar" else None
    part = [dict(x, row=i) for i in sorted(rows) for x in rows[i]]
    filled = [i for i in sorted(rows) if any(x["c"].strip() for x in rows[i])]
    res = {"text": "", "raw": " | ".join(raw[i] for i in filled), "reading": ""}
    if kind == "busy":
        res["busy"] = True
    if not filled:
        res.update(raw=raw[cy if cy in rows else min(rows)], reading="box empty")
        return res
    text_all = " ".join("".join(x["c"] for x in rows[i]).strip() for i in filled)
    if cy not in rows:
        res.update(text=text_all, reading="the cursor is not on the box line (%s), so typed text cannot be told "
                   "from a hint; drawn %s" % ("hidden" if cursor is None else "row %d" % cy, _drawn(part)))
        return res
    inv = [x for x in rows[cy] if x["inv"]]             # a cursor the program draws itself
    at = (cy, inv[0]["col"] if inv else cursor[0])
    before = [x for x in part if (x["row"], x["col"]) < at and x["c"].strip()]
    after = [x for x in part if (x["row"], x["col"]) >= at and x["c"].strip()]
    if before:
        res.update(text=text_all, reading="text before the cursor (column %d%s): typed; drawn %s" % (
            at[1], "" if any(x["row"] == cy for x in before) else ", on a line above it", _drawn(before)))
        return res

    def hint(x):
        if x["listed"]:
            return True
        if style == "dim":
            return x["dim"]
        if style == "italic":
            return x["ital"] and x["fg"] != "" and x["fg"] == after[0]["fg"]
        return muted is not None and x["fg"] == muted

    if all(hint(x) for x in after):
        res["reading"] = "only a hint after the cursor (%s)" % (
            style if style != "placeholder" else "placeholder colour %s" % muted)
        return res
    odd = [x for x in after if not hint(x)]
    res.update(text=text_all, reading="nothing before the cursor, but the text after it%s is drawn %s, not as %s "
               "hints are drawn (%s): a hint, or the cursor moved back over typed text" % (
                   "" if any(x["row"] == cy for x in odd) else ", on a line below,", _drawn(odd),
                   "OpenCode" if kind == "bar" else (tool or "prompt-box"),
                   {"dim": "dim", "italic": "italic, in one colour"}.get(style, "the footer's muted colour %s" % muted)))
    return res


def _is_rule(line):
    """A horizontal rule drawn from the first column: Claude Code's lines above and below its box.
    Typed lines are indented under the prompt sign, so a typed row of dashes is not one."""
    return line[:1] in ("─", "━", "═") and sum(line.count(c) for c in "─━═") >= 10


def _box_rows(sc, cells, plain, cy, tool=None):
    """Every line of the input box the cursor (row cy, None when hidden) is in.
    -> ({row: its cells inside the box}, "prompt" | "bar"), ({cy: ...}, "guess") when no box is seen but the
    cursor is in some text, or (None, "").
      Claude Code  the prompt sign, then lines indented under it, down to the rule below; a long input
                   scrolls the prompt sign away, then all lines between the two rules.
      Codex        the prompt sign, then indented lines (blank ones too), down to the blank line over
                   the status line at the bottom of the screen ("model · directory").
      OpenCode     the lines with the bar, down to its footer.
      Hermes       see _hermes_rows; its kind is "asks" when the prompt sign shows a question, "busy" when
                   it shows a running turn.
    What cannot be told from the box (no rule, no status line) counts as part of it."""
    if tool == "hermes":
        return _hermes_rows(cells, plain, cy)
    foot, n = _bar_footer(sc, plain), len(plain)
    bar = _bar_rows(sc, cells, plain, foot) if foot is not None else None

    def sign(i):
        return re.match(sc["input_re"], plain[i]) if plain[i].strip() else None

    def top(i):                     # a prompt sign in the first column: not a typed "> ..." line
        return sign(i) if not plain[i][:1].isspace() else None

    def end(p):
        """First row below the box whose prompt sign is on row p."""
        for j in range(p + 1, n):
            if _is_rule(plain[j]) or plain[j][:1] in ("╰", "└"):
                return j
        last = max(j for j in range(p, n) if plain[j].strip())
        k = last
        while k > p and plain[k].strip():
            k -= 1
        if k > p and any(" · " in plain[j] for j in range(k, last + 1)):
            return k                # the status line at the bottom, with a blank line above it
        return last + 1

    def prompt_box(p):
        m = sign(p)
        framed = plain[p].lstrip()[:1] in ("│", "|")
        rows = {p: cells[p][m.start("input"):m.end("input")]}
        for j in range(p + 1, max(p + 1, end(p))):
            row = cells[j]
            if framed:              # an old-style box: its frame on both sides is not text
                ink = [k for k, x in enumerate(row) if x["c"].strip()]
                edge = {k for k in (ink[:1] + ink[-1:]) if row[k]["c"] in "│|"}
                row = [x for k, x in enumerate(row) if k not in edge]
            rows[j] = row
        return rows

    if bar and (cy in bar or tool == "opencode"):
        return bar, "bar"
    if cy is not None and cy < n:
        if top(cy):
            return prompt_box(cy), "prompt"
        up = next((i for i in range(cy - 1, -1, -1) if top(i) or _is_rule(plain[i])), None)
        if up is not None and top(up) and cy < end(up):
            return prompt_box(up), "prompt"
        down = next((i for i in range(cy + 1, n) if _is_rule(plain[i])), None)
        if up is not None and down is not None and _is_rule(plain[up]) and not _is_rule(plain[cy]) \
                and any(plain[i].strip() for i in range(up + 1, down)):
            return {i: cells[i] for i in range(up + 1, down)}, "prompt"     # the sign is scrolled away
        if sign(cy):
            return prompt_box(cy), "prompt"
    low = next((i for i in range(n - 1, -1, -1) if sign(i)), None)     # the cursor is on no box
    if low is not None:
        return prompt_box(low), "prompt"
    if bar:
        return bar, "bar"
    if tool in HINT_STYLE and cy is not None and cy < n and plain[cy].strip():
        return {cy: cells[cy]}, "guess"         # a cursor in text, but no box recognised: do not paste
    return None, ""


HERMES_ROWS = 8         # its box grows to this many lines, then scrolls
_HERMES_SIGN = re.compile(r"^(?P<state>[^❯>$#›»→]{0,24}?)[❯>$#›»→](?:[ \xa0]|$)")


_HERMES_WORKS = re.compile(r"^─+ [⠀-⣿] ")
_HERMES_TOP = re.compile(r"^─(?:─ [⠀-⣿] |─* .* ─\s*$)")


def _hermes_top(line):
    """The rule over Hermes's box. It also carries what Hermes is doing ("── ⠹ running a command · 14s ───") and
    the session's name ("─── name ─"); a long command or name leaves hardly any dashes of it."""
    return _is_rule(line) or bool(_HERMES_TOP.match(line))


def _hermes_rows(cells, plain, cy):
    """Hermes's box, between two rules: the prompt sign, then lines that are not indented; under the lower
    rule its status line, which starts with an icon ("☤ model · 17K/1M · ..."). While it works the sign has that
    icon before it ("☤ ❯"), and a message typed then goes into the running turn. A profile's name may stand
    there too. Any other mark before the sign ("⚠ ❯", "? ❯", a key, a spinner) is a question or a command:
    typed text and Enter would answer it."""
    n = len(plain)
    low = next((i for i in range(n - 1, 0, -1) if _is_rule(plain[i])), None)
    if low is not None:
        for i in range(low - 1, max(low - HERMES_ROWS, 1) - 1, -1):
            m = _HERMES_SIGN.match(plain[i])
            if not m or not _hermes_top(plain[i - 1]):
                continue
            status = next((l.split() for l in plain[low + 1:] if l.strip()), [""])
            marks = [w for w in m.group("state").split() if w != status[0] and not re.fullmatch(r"[\w.-]+", w)]
            rows = {j: cells[j] for j in range(i, low)}
            if marks:
                return rows, "asks"
            rows[i] = cells[i][m.end():]
            return rows, "busy" if status[0] in m.group("state").split() else "prompt"
        top = next((i for i in range(low - 1, -1, -1) if _hermes_top(plain[i])), None)
        if top is not None and 0 < low - top - 1 <= HERMES_ROWS and any(plain[i].strip() for i in range(top + 1, low)):
            # the sign is scrolled away; what Hermes is doing still stands in the rule
            return {i: cells[i] for i in range(top + 1, low)}, "busy" if _HERMES_WORKS.match(plain[top]) else "prompt"
    if cy is not None and cy < n and plain[cy].strip():
        return {cy: cells[cy]}, "guess"         # e.g. Hermes has exited and a shell is there: do not paste
    return None, ""


_HERMES_COUNT = re.compile(r"(?i)\bqueued\b|排队中|排隊中")


def _hermes_queue(plain, mid, text):
    """Is a message just sent in the queue Hermes lists over its box? After `resume` of a session cut off in
    a turn, Hermes ends that turn first and what is sent meanwhile waits there. -> "queued", "hidden" (there is
    a queue, but it does not show this message's id: "+2 more", or the line is cut), or "".
      " Queue · 1 queued · /queue list · ..."      the command is the same in every language
      "   1. [a -> b · #id] text..."               then "   +2 more" when there are others
      " ... 1 queued ... · next: [a -> b · #id]"   the same, folded into one line"""
    low = next((i for i in range(len(plain) - 1, 0, -1) if _is_rule(plain[i])), 0)
    top = next((i for i in range(low - 1, 0, -1) if _hermes_top(plain[i])), None)
    if top is None:
        return ""
    head = next((i for i in range(top - 1, max(top - 7, -1), -1) if "/queue list" in plain[i]
                 and "·" in plain[i].split("/queue list")[0]), None)
    if head is None:
        line = next((l for l in reversed(plain[:top]) if l.strip()), "")
        return "queued" if mid in line and _HERMES_COUNT.search(line.split(mid)[0]) else ""
    flat = " ".join(text.split())
    for line in plain[head + 1:top]:
        item = re.match(r"\s+\d+\. (.*?)(…|\.\.\.)?\s*$", line)
        if item and mid in line:
            return "queued"
        if re.match(r"\s+\+\d", line) or item and item.group(2) and item.group(1) and flat.startswith(item.group(1)):
            return "hidden"
    return ""


def _hermes_said_queued(plain, mid, text):
    """Did Hermes print that this message waits for the next turn? The line has the first 80 characters of the
    message, wrapped at the window's edge: "  Queued for the next turn: [a -> b · #id] text...", in any language. The
    one for a message that went into the running turn has it in quotes."""
    want = _squash(text)
    want = want[:want.find(mid) + len(mid)] if mid in want else ""
    for i, line in enumerate(plain):
        m = re.match(r"  [^\s❯'\"][^:：'\"]*[:：]\s*(?=[^\s'\"])", line)
        if m and (_squash("".join([line[m.end():]] + plain[i + 1:i + 4])).startswith(want) if want else mid in line):
            return True
    return False


def _bar_footer(sc, plain):
    """Index of the footer line of a bar box (send.bar_footer_re), or None."""
    bars = sc.get("bar_chars") or ()
    foot = sc.get("bar_footer_re")
    if not bars or not foot:
        return None
    pat = re.compile(r"^\s*(?:%s)(?P<rest>.*)$" % "|".join(re.escape(b) for b in bars))
    for i in range(len(plain) - 1, -1, -1):
        m = pat.match(plain[i])
        if m and re.search(foot, m.group("rest").strip()):
            return i
    return None


def _bar_rows(sc, cells, plain, foot):
    """{row: cells right of the bar} for the bar lines directly above the footer, cut at the box's right
    edge (the end of the "▀" line under the footer) so that text beside the box is not read."""
    bars = sc.get("bar_chars") or ()
    under = [x["col"] for x in cells[foot + 1] if x["c"] == "▀"] if foot + 1 < len(cells) else []
    rows, i = {}, foot - 1
    while i >= 0 and plain[i].lstrip()[:1] in bars:
        k = len(plain[i]) - len(plain[i].lstrip())
        rows[i] = [x for x in cells[i][k + 1:] if not under or x["col"] <= under[-1]]
        i -= 1
    return rows


def _bar_muted(footer_raw, ghost_fg=()):
    """OpenCode's muted colour: the foreground of the "·" in the footer under its box, or None."""
    for x in _cells(footer_raw, ghost_fg):
        if x["c"] == "·":
            return x["fg"] or None
    return None


def box_refusal(d):
    """The refusal note for a box with text in it: the text, the line as captured, how it was read."""
    return 'input box not empty: "%s" · line: %s · %s' % (
        _shown(d["text"], 80), _shown(d["raw"]), d["reading"])


def resume_choice(cfg, window=None, screen=None):
    """Claude Code's "resume from summary" choice box, when it is what the window shows now.
    -> None, or {"options": [(number, text)], "cursor": index of the marked option (0 if none)}.
    A box with an input box drawn below it has been answered (the screen moved on)."""
    sb = cfg["resume"].get("summary_box") or {}
    if not sb.get("detect_re") or not sb.get("option_re"):
        return None
    if screen is None:
        cap = _tmux(cfg, "capture-pane", "-p", "-t", window)
        if cap.returncode != 0:
            return None
        screen = cap.stdout
    lines = [_OTHER_ESC.sub("", _SGR.sub("", l)) for l in screen.splitlines()]
    hit = [i for i, l in enumerate(lines) if re.search(sb["detect_re"], l)]
    if not hit:
        return None
    opts, cursor = [], 0
    for i, l in enumerate(lines):
        m = re.match(sb["option_re"], l)
        if m and abs(i - hit[-1]) <= 12:
            if m.group("cursor"):
                cursor = len(opts)
            opts.append((i, int(m.group("num")), m.group("text")))
    if not opts:
        return None
    inp = cfg["send"].get("input_re")
    for l in lines[opts[-1][0] + 1:]:
        if inp and l.strip() and re.match(inp, l) and not re.match(sb["option_re"], l):
            return None
    return {"options": [(n, t) for _, n, t in opts], "cursor": cursor}


def answer_resume_choice(cfg, window, box):
    """Pick resume.summary_box.choose in the box: arrow keys to it, then Enter.
    -> (picked option text, "") or (None, why not)."""
    sb = cfg["resume"]["summary_box"]
    choose = (sb.get("choose") or "full").lower()
    if choose not in ("full", "summary"):
        return None, "summary_box.choose is %r: left for a human" % choose
    want = sb.get("full_re") if choose == "full" else sb.get("summary_re")
    idx = next((k for k, (_, t) in enumerate(box["options"]) if want and re.search(want, t)), None)
    if idx is None:
        return None, "no option matches summary_box.%s_re" % choose
    step = idx - box["cursor"]
    for _ in range(abs(step)):
        if _tmux(cfg, "send-keys", "-t", window, "Down" if step > 0 else "Up").returncode != 0:
            return None, "tmux send-keys failed"
    if _tmux(cfg, "send-keys", "-t", window, "Enter").returncode != 0:
        return None, "tmux send-keys failed"
    return box["options"][idx][1], ""


def _spill(cfg, to, body, sender, src_path=None, write=True, show=None):
    """A message longer than send.max_bytes, or one that would lose characters: store it (or use src_path, the file it came from) and
    return (path, the short text to paste instead)."""
    sc = cfg["send"]
    if src_path:
        path = os.path.abspath(src_path)
    else:
        d = os.path.expanduser(sc.get("spill_dir") or "{state_dir}/msgs").format(state_dir=cfg["state_dir"])
        safe = re.sub(r"[^\w.-]+", "_", to)
        path = os.path.join(d, "%s_%s.md" % (safe, _now().strftime("%Y%m%d-%H%M%S")))
        n = 1
        while os.path.exists(path):
            n += 1
            path = os.path.join(d, "%s_%s-%d.md" % (safe, _now().strftime("%Y%m%d-%H%M%S"), n))
        if write:
            os.makedirs(d, exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(body if body.endswith("\n") else body + "\n")
    short = sc["spill_text"].format(path=show(path) if show else path, bytes=len(body.encode("utf-8")), sender=sender, to=to)
    return path, short


def _adapter(cfg, r):
    try:
        return adapters.get(cfg, r["tool"])
    except SystemExit:
        return adapters.Adapter({})


def _too_long(cfg, sender, to, body):
    sc = cfg["send"]
    head = sc["header"].format(sender=sender, to=to, id="x" * 8)
    return len((head + "\n" + body.strip("\n")).encode("utf-8")) > sc["max_bytes"]


def _pastes_path(cfg):
    return os.path.join(cfg["state_dir"], "last_paste.json")


def _body_key(body):
    return hashlib.sha256(" ".join(body.split()).encode("utf-8")).hexdigest()[:16]


def _load_pastes(cfg):
    try:
        with open(_pastes_path(cfg), encoding="utf-8") as fh:
            d = json.load(fh)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _save_pastes(cfg, d):
    p = _pastes_path(cfg)
    try:
        tmp = p + ".%d.tmp" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.replace(tmp, p)
    except OSError:
        pass


def _squash(text):
    """Text without whitespace: the box wraps and indents lines, which says nothing about the words."""
    return "".join(text.split())


def _lone_placeholder(cfg, box):
    """The box shows one paste placeholder ("[Pasted text #3 +9 lines]") and nothing else."""
    b = " ".join((box or "").split())
    ph = cfg["send"].get("paste_placeholder_re") or r"^\[Pasted text #\d+"
    return bool(re.match(ph, b) and re.fullmatch(r"\[[^\[\]]*\]", b))


def _remember_paste(cfg, to, body, mid, text, n, box=None):
    """What send pasted last into `to`'s box: its body hash, id and text, so a later send of the same
    body can tell it is still sitting there (its Enter was lost). `box`: the box read right after the
    paste, before Enter; when the tool drew the paste as a placeholder, that one (its number) is ours."""
    d = _load_pastes(cfg)
    d[to] = {"body": _body_key(body), "id": mid, "bytes": n, "time": time.time(),
             "lines": [" ".join(l.split()) for l in text.splitlines() if l.strip()],
             "placeholder": " ".join(box.split()) if _lone_placeholder(cfg, box) else ""}
    _save_pastes(cfg, d)


def _forget_paste(cfg, to, mid):
    """The message arrived: the same text in `to`'s box from now on was put there by someone else."""
    d = _load_pastes(cfg)
    if mid and (d.get(to) or {}).get("id") == mid:
        del d[to]
        _save_pastes(cfg, d)


def _left_in_box(cfg, to, body, box):
    """-> {"id", "bytes"} when `to`'s input box holds this same message, pasted by an earlier send, and
    nothing else; else None. The whole box must match: the pasted text from its first to its last
    word, or the very placeholder the tool drew for it. Anything typed or pasted before or after it,
    another placeholder, or only a part of the text in sight is not ours to submit."""
    last = _load_pastes(cfg).get(to)
    if not last or last.get("body") != _body_key(body):
        return None
    b = _squash(box)
    if b and b in (_squash("".join(last.get("lines", []))), _squash(last.get("placeholder") or "")):
        return last
    return None


def send_plan(cfg, to, body, sender=None, via="direct", src_path=None):
    """What send would do, without pasting or pressing anything and without logging a delivery.
    -> dict: refused (reason or ""), window, tool, native_id, id, text, bytes, input (box content or None)."""
    sc = cfg["send"]
    sender = sender or sc.get("sender") or "human"
    r = registry.find(registry.load(cfg), to)
    out = {"refused": "", "window": "", "tool": "", "native_id": "", "id": "", "text": "", "bytes": 0, "input": None,
           "spill": ""}
    if r is None:
        return dict(out, refused="not in the registry")
    out.update(window=r["window"], tool=r["tool"], native_id=r["native_id"])
    why = _reopen_if_done(cfg, r, sender)
    if why:
        return dict(out, refused=why)
    if ":" not in r["window"]:
        return dict(out, refused=_no_window(r))
    det = input_box_detail(cfg, r["window"], tool=r["tool"])
    if det is not None and det.get("guess"):
        det = None
    out["input"] = None if det is None else det["text"]
    ad = _adapter(cfg, r)
    if sc.get("spill", True) and body.strip() and (_too_long(cfg, sender, to, body) or ad.paste_loses(body)):
        out["spill"], body = _spill(cfg, to, body, sender, src_path, write=False, show=ad.show_path)
    mid = msg_id(sender, to, body)
    head = (sc["relay_header"] if via == "relay" else sc["header"]).format(sender=sender, to=to, id=mid)
    text = ad.paste_text(head + "\n" + body.strip("\n"))
    n = len(text.encode("utf-8"))
    out.update(id=mid, text=text, bytes=n)
    if sc.get("input_re") and _shell_there(cfg, r["window"]):
        out["refused"] = SHELL_THERE % r["name"]
    elif out["input"] and resume_choice(cfg, r["window"]):
        out["refused"] = CHOICE_BOX
    elif out["input"] and _left_in_box(cfg, to, body, out["input"]) is None:
        out["refused"] = box_refusal(det)
    elif n < sc["min_bytes"] or n > sc["max_bytes"] or not body.strip():
        out["refused"] = "size %d bytes outside %d-%d" % (n, sc["min_bytes"], sc["max_bytes"])
    return out


def _submit(cfg, r, steer):
    """Submit what is in the box of r's window. -> the key pressed. Enter, but Tab while Hermes runs a turn: that
    queues the message for after the turn, where Enter puts it into the turn (`steer`). "" when Hermes asks
    something by now: no key then, it would answer that."""
    det = _look(cfg, r) if r["tool"] == "hermes" else None
    if det and det.get("asks"):
        return ""
    key = "Tab" if det and det.get("busy") and not steer else "Enter"
    _tmux(cfg, "send-keys", "-t", r["window"], key)
    return key


def send(cfg, to, body, sender=None, via="direct", verify_seconds=None, src_path=None, steer=None):
    """Deliver `body` to session `to`. -> SendResult. Never raises for delivery problems.
    Longer than send.max_bytes: stored in a file (src_path: that file) and "please read <file>" is sent.
    Sends to one session go one after the other (send_lock). steer: into the running turn of a busy Hermes
    instead of its queue (default: send.hermes_busy)."""
    if steer is None:
        steer = cfg["send"].get("hermes_busy") == "steer"
    sender = sender or cfg["send"].get("sender") or "human"
    try:
        with send_lock(cfg, to, _wait_most(cfg, via, cfg["send"].get("lock_wait_seconds"))) as let_go:
            return _send(cfg, to, body, sender, via, verify_seconds, src_path, let_go, steer)
    except registry.LockBusy as e:
        if not e.lock_path.startswith(os.path.join(cfg["state_dir"], "send_locks")):
            raise
        note = "another send to it is still running (pid %s, waited %ds); nothing pasted, try again" % (e.pid or "?", e.waited)
        log_delivery(cfg, time=_stamp(), sender=sender, to=to, bytes=0, id="", result="refused", via=via, note=note)
        return SendResult(False, "refused", "", note)


def _send(cfg, to, body, sender, via, verify_seconds, src_path, let_go, steer):
    sc = cfg["send"]
    r = registry.find(registry.load(cfg), to)

    spilled = []
    was_done = False
    src_body = body

    def done(ok, result, mid="", note="", nbytes=0):
        if result in ("verified", "queued"):
            _forget_paste(cfg, to, mid)
            settle_row(cfg, to)
        if ok and was_done and mark_reopened(cfg, to, sender):
            note = "done -> running" + ("; " + note if note else "")
        if spilled:
            note = ("%s, sent as a pointer to %s" % (spilled[1], spilled[0])) + ("; " + note if note else "")
        log_delivery(cfg, time=_stamp(), sender=sender, to=to, bytes=nbytes, id=mid, result=result, via=via, note=note)
        return SendResult(ok, result, mid, note)

    if r is None:
        return done(False, "refused", note="not in the registry")
    why = _reopen_if_done(cfg, r, sender)
    if why:
        return done(False, "refused", note=why)
    was_done = r["state"] == "done"
    if ":" not in r["window"]:
        return done(False, "refused", note=_no_window(r))
    det, why = await_box(cfg, r, via)
    if why:
        return done(False, "refused", note=why)
    box = None if det is None else det["text"]
    left = None
    t0 = time.time()
    if box and resume_choice(cfg, r["window"]):
        return done(False, "refused", note=CHOICE_BOX)
    if box:
        # this very message and nothing else, left in the box by an earlier send whose Enter got lost:
        # press Enter and verify it, instead of refusing; anything else in the box is someone's typing
        left = _left_in_box(cfg, to, body, box)
        if left is None:
            return done(False, "refused", note=box_refusal(det))
    if left is not None:
        mid, n = left["id"], left.get("bytes", 0)
        key = _submit(cfg, r, steer)
        if not key:
            return done(False, "not-delivered", mid, "in the input box since an earlier send: " + ASKS % r["name"], n)
        extra = "already in the input box (an earlier send); pressed " + key
        _sleep(sc["enter_delay"])
        box = input_box(cfg, r["window"], r["tool"])        # "" when the tool asks something: no Enter then
        if box and _left_in_box(cfg, to, body, box):        # still ours alone, not typed since
            _tmux(cfg, "send-keys", "-t", r["window"], "Enter")
            extra += " twice" if extra.endswith("Enter") else ", then Enter"
            _sleep(sc["enter_delay"])
            box = input_box(cfg, r["window"], r["tool"])
        ad = adapters.get(cfg, r["tool"])
        if r["tool"] == "hermes" and box == "":
            let_go()
            return done(*hermes_settle(cfg, ad, r, mid, "", extra, _wait_most(cfg, via, sc.get("turn_wait_seconds")), t0), n)
        wait = sc["verify_seconds"] if verify_seconds is None else verify_seconds
        deadline = time.time() + wait
        while True:
            hit = ad.transcript_has(r["cwd"], r["native_id"], mid)
            if hit or hit is None or time.time() >= deadline:
                break
            _sleep(sc["poll_seconds"])
        if hit is None:
            return done(True, "sent-unverified", mid, extra + "; cannot read %s transcripts" % r["tool"], n)
        got, why = find_message(cfg, ad, r, mid, t0)
        if got:
            return done(True, got, mid, extra + ("; " + why if why else ""), n)
        return done(False, "not-delivered", mid, extra + "; still not in the transcript; use another channel", n)
    ad = _adapter(cfg, r)
    lost = ad.paste_loses(body)
    if sc.get("spill", True) and body.strip() and (_too_long(cfg, sender, to, body) or lost):
        path, body = _spill(cfg, to, body, sender, src_path, show=ad.show_path)
        spilled += [path, "characters a paste would lose (%s)" % lost[:20] if lost else "long message"]
    elif lost:
        return done(False, "refused", note="a paste would lose these characters: %s (send.spill is off)" % lost[:20])
    mid = msg_id(sender, to, body)
    head = (sc["relay_header"] if via == "relay" else sc["header"]).format(sender=sender, to=to, id=mid)
    text = ad.paste_text(head + "\n" + body.strip("\n"))
    n = len(text.encode("utf-8"))
    if n < sc["min_bytes"] or n > sc["max_bytes"] or not body.strip():
        return done(False, "refused", mid, "size %d bytes outside %d-%d" % (n, sc["min_bytes"], sc["max_bytes"]), n)
    fd, tmp = tempfile.mkstemp(prefix="shepherd-send-", suffix=".txt")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        buf = "shepherd-" + mid
        p = _tmux(cfg, "load-buffer", "-b", buf, tmp)
        if p.returncode == 0:
            p = _tmux(cfg, "paste-buffer", "-p", "-d", "-b", buf, "-t", r["window"])
    finally:
        os.remove(tmp)
    if p.returncode != 0:
        return done(False, "failed", mid, "tmux: " + p.stderr.strip()[:120], n)
    _sleep(sc["enter_delay"])
    _remember_paste(cfg, to, src_body, mid, text, n, input_box(cfg, r["window"], r["tool"]))
    if sc.get("input_re") and _shell_there(cfg, r["window"]):       # it exited meanwhile: no Enter in a shell
        return done(False, "not-delivered", mid, "pasted, not submitted: the tool exited just then and a shell is in "
                    "the window; clear its line, then shepherd resume %s" % r["name"], n)
    if _asks(cfg, r):                # it opened between the look at the box and now
        return done(False, "not-delivered", mid, "pasted, not submitted: " + ASKS % r["name"], n)
    key = _submit(cfg, r, steer)
    if not key:
        return done(False, "not-delivered", mid, "pasted, not submitted: " + ASKS % r["name"], n)
    extra = ""
    _sleep(sc["enter_delay"])
    box = input_box(cfg, r["window"], r["tool"])
    if box:                          # the key was lost (or the turn ended just before the Tab): the text still sits there
        _tmux(cfg, "send-keys", "-t", r["window"], "Enter")
        extra = "needed a second Enter" if key == "Enter" else "still in the box after Tab, pressed Enter as well"
    elif key == "Tab" and box is not None:
        let_go()                     # queued, also when Hermes asks something now; no key is pressed any more
        return done(*hermes_settle(cfg, ad, r, mid, text, extra, _wait_most(cfg, via, sc.get("turn_wait_seconds")), t0), n)

    wait = sc["verify_seconds"] if verify_seconds is None else verify_seconds

    def seen():
        deadline = time.time() + wait
        while True:
            hit = ad.transcript_has(r["cwd"], r["native_id"], mid)
            if hit or hit is None or time.time() >= deadline:
                return hit
            _sleep(sc["poll_seconds"])

    hit = seen()
    if hit is None:
        return done(True, "sent-unverified", mid, "cannot read %s transcripts for %s" % (r["tool"], to), n)
    if hit:
        return done(True, "verified", mid, extra, n)

    def look():
        got, why = find_message(cfg, ad, r, mid, t0)
        return got and done(True, got, mid, "; ".join(x for x in (extra, why) if x), n)

    # e.g. the session is busy: the message waits in the tool's queue and is read when the turn ends
    res = look()
    if res:
        return res
    cap = _tmux(cfg, "capture-pane", "-p", "-t", r["window"])
    tail = [l for l in cap.stdout.splitlines() if l.strip()][-sc["pane_lines"]:]
    qre = sc.get("queued_re")
    if r["tool"] == "hermes":
        qre = None                   # its own list, whatever the language; not a word somewhere in its output
        det = input_box_detail(cfg, r["window"], tool=r["tool"])
        if det is not None and not det.get("guess"):
            boxed = bool(det["text"]) and not det.get("asks")
            if not boxed:
                let_go()             # submitted, no key is pressed any more: the next send may go
            return done(*hermes_settle(cfg, ad, r, mid, text, extra, _wait_most(cfg, via, sc.get("turn_wait_seconds")), t0,
                                       boxed=boxed), n)
    if qre and any(mid in l for l in tail) and any(re.search(qre, l) for l in tail):
        return done(True, "queued", mid, "shown as queued in %s's window (busy); read when its turn ends" % to, n)
    if extra:
        return done(False, "not-delivered", mid, "still not in the transcript after a second Enter; use another channel", n)
    if any(mid in l for l in tail):
        _tmux(cfg, "send-keys", "-t", r["window"], "Enter")
        extra = "needed a second Enter"
        seen()
        res = look()
        if res:
            return res
        return done(False, "not-delivered", mid, "still in the input box after a second Enter; use another channel", n)
    return done(False, "not-delivered", mid, "not in transcript nor on screen; use another channel", n)


HERMES_UNREAD = 15      # seconds without an answer from Hermes's record until send stops asking


def hermes_settle(cfg, ad, r, mid, text, extra, wait, since, boxed=False):
    """What became of a message that left Hermes's box but is not in its record yet. A message that comes in
    while a turn runs is recorded when Hermes takes it, often only as the next turn, or waits in the queue on
    its screen; one that comes in just as the turn ends Hermes may drop ("cannot confirm that it was delivered").
    So: look until it is found, or no turn runs any more. boxed: it still shows in the box although the keys were
    pressed; Hermes's screen can stand still for some seconds and take them later. A record that cannot be read
    says nothing about the message: that is never "not-delivered", and after HERMES_UNREAD seconds of it send stops
    looking. A question Hermes opens meanwhile says nothing about it either: its queue list is hidden until the answer
    (the line it printed when it queued the message is not), and what was in the box may be put away until then.
    since: when this send began.
    -> (ok, result, id, note) for done()."""
    def note(s):
        return "; ".join(x for x in (extra, s) if x)

    unread = ("submitted, but Hermes's record of this session could not be read, so whether it arrived is not known: "
              "do not send it again, look at the window")
    deadline = time.time() + wait
    idle = asking = unread_looks = 0
    unread_from = None
    while True:
        began = time.time()
        cap = _tmux(cfg, "capture-pane", "-p", "-t", r["window"])
        det = input_box_detail(cfg, r["window"], tool=r["tool"])
        q = _hermes_queue(cap.stdout.splitlines(), mid, text)
        hit = ad.transcript_has(r["cwd"], r["native_id"], mid)      # read after the screen, so never older
        if hit:
            return True, "verified", mid, note("")
        if (q == "hidden" or det is not None and det.get("asks")) and _hermes_said_queued(cap.stdout.splitlines(), mid, text):
            q = "queued"             # past the third of the list, or no list at all while a question is open
        if q == "queued":
            return True, "queued", mid, note("in %s's queue on its screen; read when the running turn ends" % r["name"])
        if q:
            return True, "sent-unverified", mid, note("submitted; %s has a queue on its screen that does not show this "
                                                      "message's id: do not send it again, look there" % r["name"])
        boxed = bool(boxed and det is not None and det["text"] and not det.get("guess"))
        idle = idle + 1 if hit is False and det is not None and not boxed and not det.get("busy") and not det.get("asks") else 0
        asking = asking + 1 if det is not None and det.get("asks") else 0       # one look: a half-drawn screen
        if idle >= 3 or asking >= 3:                # not one look between two turns
            got, why = find_message(cfg, ad, r, mid, since)
            if got:
                return True, got, mid, note(why)
            if asking and mid in det["text"]:
                return False, "not-delivered", mid, note("still in the input box: %s opened a question before the key "
                                                         "arrived; answer it there, then send again" % r["name"])
            if asking:
                return True, "sent-unverified", mid, note("the key was pressed, then %s opened a question; the message is "
                                                          "not seen in its queue or record: do not send it again, answer "
                                                          "the question and look at the window" % r["name"])
            if not ad.session_exists(r["cwd"], r["native_id"]):     # no such session, or not readable: looked in vain
                return True, "sent-unverified", mid, note(unread)
            return False, "not-delivered", mid, note("not in transcript nor on screen, and no turn is running: Hermes "
                                                     "did not take it (it can drop a message that comes in just as a "
                                                     "turn ends); send it again")
        if time.time() >= deadline and boxed:
            return False, "not-delivered", mid, note("still in the input box after %gs; look at the window" % wait)
        unread_looks = unread_looks + 1 if hit is None else 0
        unread_from = None if hit is not None else unread_from or began
        if hit is None and (time.time() >= deadline or unread_looks > 1 and time.time() - unread_from >= HERMES_UNREAD):
            return True, "sent-unverified", mid, note(unread)
        if time.time() >= deadline:
            return True, "sent-unverified", mid, note("submitted while a turn runs; Hermes has not recorded it yet: do "
                                                      "not send it again before that turn has ended and it is not there")
        _sleep(cfg["send"]["poll_seconds"])


# ---------------------------------------------------------------- inbox
def _state_path(cfg):
    return os.path.join(cfg["state_dir"], "inbox_state.json")


def _load_state(cfg):
    try:
        with open(_state_path(cfg), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"offsets": {}, "relayed": [], "missing": []}


def _save_state(cfg, st):
    p = _state_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False)
    os.replace(tmp, p)


_DAY_RE = re.compile(r"^## (\d{4}-\d{2}-\d{2})\s*$")


def _day_path(cfg):
    return os.path.join(cfg["state_dir"], "inbox_day")


def _append_inbox(cfg, lines, attention=()):
    """Append lines under today's "## YYYY-MM-DD" heading (written once per day), so the file can be
    rotated by day (rotate_inbox)."""
    if not lines:
        return
    p = cfg["inbox"]["file"]
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    now = _now()
    hm, day = now.strftime("%H:%M"), now.strftime("%Y-%m-%d")
    mark = cfg["inbox"].get("attention_mark", "!!")
    with open(p, "a", encoding="utf-8") as fh:
        registry.flock_wait(fh, fcntl.LOCK_EX, registry.lock_timeout(cfg), p)
        try:
            with open(_day_path(cfg), encoding="utf-8") as dh:
                last = dh.read().strip()
        except OSError:
            last = ""
        if last != day or fh.tell() == 0:
            fh.write("## %s\n" % day)
            with open(_day_path(cfg), "w", encoding="utf-8") as dh:
                dh.write(day + "\n")
        for l in lines:
            if l in attention:
                fh.write("- [ ] %s %s %s #%s\n" % (hm, mark, l, _new_id(l)))
            else:
                fh.write("- [ ] %s %s\n" % (hm, l))


def archive_dir(cfg):
    d = cfg["inbox"].get("archive_dir") or "{state_dir}/inbox-archive"
    return os.path.expanduser(d.format(state_dir=cfg["state_dir"]))


def rotate_inbox(cfg, today=None, force=False):
    """Move old lines out of the inbox file into archive_dir/<day>.md: every line under a day heading
    older than inbox.archive_days days, except marked lines not acked yet - those stay until acked.
    Lines from before the first heading (written by an older shepherd) are at least as old as that
    heading and go with it (to undated.md). Runs at most once a day (force: now).
    -> number of lines moved (0 when nothing to do or archive_days is 0)."""
    days = int(cfg["inbox"].get("archive_days", 2) or 0)
    p = cfg["inbox"]["file"]
    if days <= 0 or not os.path.isfile(p):
        return 0
    today = today or _now().date()
    stamp_p = os.path.join(cfg["state_dir"], "inbox_rotated")
    if not force:
        try:
            with open(stamp_p, encoding="utf-8") as fh:
                if fh.read().strip() == today.isoformat():
                    return 0
        except OSError:
            pass
    cut = (today - datetime.timedelta(days=days)).isoformat()
    rx = re.compile(_ITEM % re.escape(cfg["inbox"].get("attention_mark", "!!")))
    moved = 0
    with open(p, "r+", encoding="utf-8", errors="replace") as fh:
        registry.flock_wait(fh, fcntl.LOCK_EX, registry.lock_timeout(cfg), p)
        raw = fh.read()
        lines = raw.split("\n")
        tail = lines.pop() if lines and lines[-1] == "" else None
        keep, out = [], {}
        day, held = None, []        # held: a heading waiting for a kept line under it
        first_day = next((m.group(1) for m in map(_DAY_RE.match, lines) if m), None)
        for l in lines:
            m = _DAY_RE.match(l)
            if m:
                day, held = m.group(1), [l]
                continue
            old = (first_day is not None and first_day < cut) if day is None else day < cut
            if old:
                im = rx.match(l)
                if not (im and im.group("box") == " "):
                    out.setdefault(day or "undated", []).append(l)
                    moved += 1
                    continue
            keep += held + [l]
            held = []
        keep += held if day and day >= cut else []
        if moved:
            d = archive_dir(cfg)
            os.makedirs(d, exist_ok=True)
            for k, ls in out.items():
                with open(os.path.join(d, "%s.md" % k), "a", encoding="utf-8") as ah:
                    ah.write("\n".join(ls) + "\n")
            text = "\n".join(keep) + ("\n" if keep else "")
            fh.seek(0)
            fh.write(text)
            fh.truncate()
            # what `inbox --wake` has seen so far: everything kept is old news except lines after the old offset
            try:
                with open(_wake_offset_path(cfg), encoding="utf-8") as wh:
                    off = int(json.load(wh).get("offset", 0))
            except (OSError, ValueError, TypeError, AttributeError):
                off = None
            if off is not None:
                unseen = raw.encode("utf-8")[off:].decode("utf-8", errors="replace")
                ks = set(keep)
                kept_unseen = [l for l in unseen.split("\n") if l and l in ks]
                tail_bytes = sum(len(l.encode("utf-8")) + 1 for l in kept_unseen)
                _save_wake_offset(cfg, max(0, len(text.encode("utf-8")) - tail_bytes))
    os.makedirs(os.path.dirname(stamp_p), exist_ok=True)
    with open(stamp_p, "w", encoding="utf-8") as fh:
        fh.write(today.isoformat() + "\n")
    return moved


def _new_id(text):
    """A short id for a marked line, so the operator can ack it: 5 base-36 characters."""
    n = int(hashlib.sha1(("%s|%s|%s" % (time.time_ns(), os.getpid(), text)).encode("utf-8")).hexdigest(), 16)
    out = ""
    for _ in range(5):
        n, r = divmod(n, 36)
        out += "0123456789abcdefghijklmnopqrstuvwxyz"[r]
    return out


_ITEM = r"^- \[(?P<box>[ xX])\] (?P<hm>\d{1,2}:\d{2}) %s (?P<text>.*?)(?: #(?P<id>[0-9a-z]{5}))?$"


def _items_of(cfg, lines):
    """Marked items among `lines` (one pass, one compiled regex)."""
    rx = re.compile(_ITEM % re.escape(cfg["inbox"].get("attention_mark", "!!")))
    mark = " %s " % cfg["inbox"].get("attention_mark", "!!")
    out = []
    for i, l in enumerate(lines):
        if mark not in l:
            continue
        m = rx.match(l)
        if not m:
            continue
        iid = m.group("id") or "h" + hashlib.sha1(l[6:].encode("utf-8")).hexdigest()[:5]
        out.append({"idx": i, "id": iid, "hm": m.group("hm"), "done": m.group("box") != " ",
                    "text": m.group("text"), "raw": l})
    return out


def marked_items(cfg):
    """Every marked (!!) line in the inbox file. -> list of dicts: idx (line number), id, hm, done, text, raw.
    Lines written before ids existed get a stable id from their text. One pass over the file."""
    p = cfg["inbox"]["file"]
    if not os.path.isfile(p):
        return []
    with open(p, encoding="utf-8", errors="replace") as fh:
        return _items_of(cfg, fh.read().splitlines())


def unread(cfg):
    """Marked lines not acked yet, oldest first (all of them, never cut)."""
    return [it for it in marked_items(cfg) if not it["done"]]


def _hm_key(hm):
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


def ack(cfg, ids=(), before=None):
    """Tick marked lines: by id, or every unread one written before HH:MM. -> (acked ids, unknown ids).
    Reads and rewrites the file once, under its lock."""
    p = cfg["inbox"]["file"]
    if not os.path.isfile(p):
        return [], list(ids)
    with open(p, "r+", encoding="utf-8", errors="replace") as fh:
        registry.flock_wait(fh, fcntl.LOCK_EX, registry.lock_timeout(cfg), p)
        lines = fh.read().split("\n")
        want = set(ids)
        done, seen, acked_before = [], set(), set()
        for it in _items_of(cfg, lines):
            if it["done"]:
                acked_before.add(it["id"])
                continue
            hit = it["id"] in want or (before and _hm_key(it["hm"]) < _hm_key(before))
            if hit:
                lines[it["idx"]] = "- [x]" + it["raw"][5:]
                done.append(it["id"])
            seen.add(it["id"])
        unknown = [i for i in ids if i not in seen and i not in acked_before]
        if done:
            fh.seek(0)
            fh.write("\n".join(lines))
            fh.truncate()
    return done, unknown


def format_unread(cfg, items=None):
    """The unread lines and a last line with the count. -> text (empty when none)."""
    items = unread(cfg) if items is None else items
    if not items:
        return ""
    out = ["%s #%s %s" % (it["hm"], it["id"], it["text"]) for it in items]
    out.append((cfg["inbox"].get("unread_footer") or
                "unread {n}; when done: shepherd inbox ack <id ...> (or --all-before HH:MM)").format(n=len(items)))
    return "\n".join(out)


def unread_banner(cfg):
    n = len(unread(cfg))
    if not n:
        return ""
    return (cfg["inbox"].get("unread_banner") or "inbox unread {n}: shepherd inbox unread").format(n=n)


def notify(cfg, sender, text):
    """A session tells the operator something directly: one marked line in the inbox file. -> the line."""
    one = " ".join(str(text).split())[:cfg["inbox"]["max_line"]]
    item = "%s: %s" % (sender, one)
    _append_inbox(cfg, [item], [item])
    return item


_MARKED = r"^- \[[ xX]\] \d{1,2}:\d{2} %s "


def _wake_offset_path(cfg):
    return os.path.join(cfg["state_dir"], "wake_offset.json")


def new_marked_lines(cfg, save=False):
    """Marked (attention) lines appended to the inbox file since the last wake. -> list.
    The offset is kept in {state_dir}/wake_offset.json, so a line written while nobody watched
    still wakes the next `inbox --wake`. The first time ever, it starts at the current end."""
    p = cfg["inbox"]["file"]
    size = os.path.getsize(p) if os.path.isfile(p) else 0
    try:
        with open(_wake_offset_path(cfg), encoding="utf-8") as fh:
            off = int(json.load(fh).get("offset", 0))
    except (OSError, ValueError, TypeError, AttributeError):
        off = None
    if off is None:
        off = size
        _save_wake_offset(cfg, off)
    if off > size:                       # inbox file rotated or cut: start at its end
        off = size
        _save_wake_offset(cfg, off)
    if size == off:
        return []
    with open(p, "rb") as fh:
        fh.seek(off)
        raw = fh.read()
    cut = raw.rfind(b"\n") + 1
    rx = re.compile(_MARKED % re.escape(cfg["inbox"].get("attention_mark", "!!")))
    lines = [l for l in raw[:cut].decode("utf-8", errors="replace").splitlines() if rx.match(l)]
    if save:
        _save_wake_offset(cfg, off + cut)
    return lines


def _save_wake_offset(cfg, off):
    p = _wake_offset_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p + ".tmp", "w", encoding="utf-8") as fh:
        json.dump({"offset": off}, fh)
    os.replace(p + ".tmp", p)


def mark_woken(cfg):
    """Everything in the inbox file so far has woken the operator once."""
    p = cfg["inbox"]["file"]
    _save_wake_offset(cfg, os.path.getsize(p) if os.path.isfile(p) else 0)


def _is_attention(cfg, status_re, kws, line):
    """A line the operator must act on: a status line whose state is in inbox.attention_states,
    or a line with one of inbox.keywords."""
    m = status_re.search(line)
    if m and config.state_of(cfg, m.group("word")) in cfg["inbox"].get("attention_states", ("done", "stuck")):
        return True
    return any(k in line.lower() for k in kws)


def parse_relays(cfg, text, unclosed=None):
    """-> (blocks [(to, body)], consumed chars). An unterminated block at the end is not consumed.
    A status line ends a block (it is left for the inbox). A block with more than relay.max_lines
    body lines and no end yet is skipped; (to, first line) goes to `unclosed` if a list is given."""
    rc = cfg["relay"]
    start = re.compile(rc["start_re"])
    status_re = re.compile(cfg["status"]["line_re"])
    end = rc.get("end_marker") or None
    max_lines = rc.get("max_lines") or 0
    lines = text.splitlines(True)
    blocks, pos, i, consumed = [], 0, 0, 0
    offs = []
    for l in lines:
        offs.append(pos)
        pos += len(l)
    offs.append(pos)
    while i < len(lines):
        m = start.match(lines[i].strip())
        if not m:
            i += 1
            consumed = offs[i]
            continue
        j, body, closed, nxt = i + 1, [], False, None
        while j < len(lines):
            s = lines[j].rstrip("\r\n")
            if not s.strip() or (end and s.strip() == end):
                closed, nxt = True, j + 1
                break
            if status_re.search(s.strip()):
                closed, nxt = True, j          # status line: end here, keep it for the inbox
                break
            body.append(s)
            j += 1
        if not closed:
            if max_lines and len(body) > max_lines:
                if unclosed is not None:
                    unclosed.append((m.group("to"), body[0] if body else ""))
                i += 1                         # drop the header; the rest is read as plain lines
                consumed = offs[i]
                continue
            return blocks, offs[i]
        blocks.append((m.group("to"), "\n".join(body)))
        i = nxt
        consumed = offs[i] if i < len(offs) else pos
    return blocks, consumed


def _pair_count(cfg, a, b, since):
    n = 0
    for d in read_deliveries(cfg):
        if d.get("via") != "relay" or d.get("result") not in ("verified", "sent-unverified", "queued"):
            continue
        if {d["sender"], d["to"]} != {a, b}:
            continue
        try:
            t = datetime.datetime.fromisoformat(d["time"]).timestamp()
        except ValueError:
            continue
        if t >= since:
            n += 1
    return n


def relay_one(cfg, st, sender, to, body):
    """-> inbox line or None (delivered)."""
    rc = cfg["relay"]
    h = hashlib.sha256(("%s\0%s\0%s" % (sender, to, body.strip())).encode("utf-8")).hexdigest()[:16]
    if h in st["relayed"]:
        return None
    st["relayed"].append(h)
    short = body.strip().splitlines()[0][:80] if body.strip() else "(empty)"
    if sender == to:
        return "%s: relay -> %s refused: a session cannot relay to itself: %s" % (sender, to, short)
    if not rc.get("enabled"):
        return "%s: relay request -> %s (relay off, forward by hand): %s" % (sender, to, short)
    n = len(body.encode("utf-8"))
    if n > rc["max_bytes"]:
        return "%s: relay -> %s held: %d bytes > relay.max_bytes %d" % (sender, to, n, rc["max_bytes"])
    if _pair_count(cfg, sender, to, time.time() - rc["window_seconds"]) >= rc["max_per_window"]:
        return "%s: relay -> %s held: %d deliveries between them in %ds already" % (
            sender, to, rc["max_per_window"], rc["window_seconds"])
    res = send(cfg, to, body, sender=sender, via="relay")
    if res.ok:
        return None
    return "%s: relay -> %s not delivered (%s): %s" % (sender, to, res, short)


def short_ids(cfg, name):
    """[full name, short id] — the short id is naming.short_group of naming.pattern, if 2+ characters."""
    ids = [name]
    pat, grp = cfg["naming"].get("pattern"), cfg["naming"].get("short_group")
    m = re.search(pat, name) if pat and grp else None
    if m and grp in m.groupdict() and m.group(grp) and len(m.group(grp)) >= 2:
        ids.append(m.group(grp))
    return ids


def ids_re(cfg, name):
    """Regex that finds the session's full name or short id, not as part of a longer id (B2 is not B)."""
    alts = "|".join(re.escape(i) for i in sorted(short_ids(cfg, name), key=len, reverse=True))
    return re.compile(r"(?<![A-Za-z0-9])(?:%s)(?![A-Za-z0-9])" % alts)


def shared_logs(rows):
    """log path -> names of the live sessions writing it, for logs written by more than one."""
    by = {}
    for r in rows:
        if r["log_path"]:
            by.setdefault(os.path.abspath(r["log_path"]), []).append(r["name"])
    return {k: v for k, v in by.items() if len(set(v)) > 1}


def _fingerprint(name, line):
    """Session + line text (a status line carries its own time) -> short hash."""
    return hashlib.sha1(("%s\t%s" % (name, line)).encode("utf-8")).hexdigest()[:16]


# ---------------------------------------------------------------- read marks (resume)
# `resume` marks a session's log as read up to its current end before it opens the window, so
# the status lines written before the resume (its old "done" line) do not reach the inbox again.
# The resident inbox owns inbox_state.json; the mark goes to its own small file and the inbox
# takes it in at the start of its next pass.
def _marks_path(cfg):
    return os.path.join(cfg["state_dir"], "inbox_marks.json")


def _with_marks(cfg, fn):
    p = _marks_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    fd = os.open(p + ".lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        try:
            with open(p, encoding="utf-8") as fh:
                marks = json.load(fh)
        except (OSError, ValueError):
            marks = {}
        out, marks2 = fn(marks)
        if marks2 is not None:
            tmp = p + ".%d.tmp" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(marks2, fh, ensure_ascii=False)
            os.replace(tmp, p)
        return out
    finally:
        os.close(fd)


def mark_log_read(cfg, name, log):
    """Record `log` as read to its last whole line for session `name`, with the fingerprints of
    its status / keyword lines and its last status line. -> bytes marked, or None (no log)."""
    if not log:
        return None
    raw = _read_log(log, float(cfg["inbox"].get("log_timeout", 5) or 0))
    if raw is None or raw is _LOG_TIMEOUT:
        return None
    raw = raw[:raw.rfind(b"\n") + 1]
    status_re = re.compile(cfg["status"]["line_re"])
    kws = [k.lower() for k in cfg["inbox"]["keywords"]]
    fps, last = [], ""
    for l in raw.decode("utf-8", errors="replace").splitlines():
        s = l.strip()
        if s and (status_re.search(s) or any(k in s.lower() for k in kws)):
            fps.append(_fingerprint(name, s))
            if status_re.search(s):
                last = s
    key = "%s\t%s" % (name, log)
    keep = cfg["inbox"].get("seen_keep", 5000)
    _with_marks(cfg, lambda m: (None, dict(m, **{key: {"offset": len(raw), "fps": fps[-keep:], "last": last}})))
    return len(raw)


def _apply_read_marks(cfg, st):
    """Take the marks `resume` left into the inbox state (then drop them)."""
    if not os.path.exists(_marks_path(cfg)):
        return
    marks = _with_marks(cfg, lambda m: (m, {} if m else None))
    for key, m in (marks or {}).items():
        st.setdefault("offsets", {})[key] = max(int(m.get("offset") or 0), 0)
        fps = st.setdefault("seen", {}).setdefault(key, [])
        have = set(fps)
        fps.extend(f for f in m.get("fps") or [] if f not in have)
        if m.get("last"):
            st.setdefault("last_status", {})[key] = m["last"]


def _read_with_timeout(path, off, timeout):
    """(size, bytes from off) of a file, read in a daemon thread. -> None when it is missing,
    unreadable, or did not answer in timeout seconds (the thread is left behind, the caller goes on)."""
    box = {}

    def work():
        try:
            size = os.stat(path).st_size
            start = 0 if size < off else off       # got shorter: truncated or rotated
            with open(path, "rb") as fh:
                fh.seek(start)
                box["v"] = (start, fh.read())
        except OSError:
            box["v"] = None
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout)
    return box.get("v")


def watch_sources(cfg):
    return [w.get("source") or os.path.basename(w["path"]) for w in cfg["inbox"].get("watch_files") or []
            if w.get("path")]


def scan_watch_files(cfg, st):
    """New whole lines of inbox.watch_files. -> (lines, marked lines), each "<source>: <line>"."""
    ic = cfg["inbox"]
    out, att = [], []
    for w in ic.get("watch_files") or []:
        if not w.get("path"):
            continue
        path = os.path.expanduser(w["path"])
        src = w.get("source") or os.path.basename(path)
        key = "watch\t" + path
        off = st.setdefault("watch_offsets", {}).get(key, 0)
        got = _read_with_timeout(path, off, ic.get("watch_timeout", 3))
        if got is None:
            continue
        start, raw = got
        cut = raw.rfind(b"\n") + 1
        raw = raw[:cut]
        fps = st.setdefault("seen", {}).setdefault(key, [])
        have = set(fps)
        for l in raw.decode("utf-8", errors="replace").splitlines():
            s = l.strip()
            if not s:
                continue
            fp = _fingerprint(src, s)
            if fp in have:
                continue
            have.add(fp)
            fps.append(fp)
            item = "%s: %s" % (src, s[:ic["max_line"]])
            out.append(item)
            if w.get("mark", True):
                att.append(item)
        del fps[:-ic.get("seen_keep", 5000)]
        st["watch_offsets"][key] = start + len(raw)
    return out, att


def alert_banner(cfg):
    """The newest unread marked line from a watch file, as inbox.alert_banner. -> text or ''."""
    srcs = watch_sources(cfg)
    if not srcs:
        return ""
    for it in reversed(unread(cfg)):
        src, _, text = it["text"].partition(": ")
        if src in srcs:
            return (cfg["inbox"].get("alert_banner") or "{source} ALERT: {text}").format(source=src, text=text)
    return ""


_LOG_TIMEOUT = object()
_log_readers = {}          # path -> the helper thread still reading it (a hung disk)


def _read_log(path, timeout):
    """Whole log file, read in a helper thread. -> bytes, None (missing / unreadable) or
    _LOG_TIMEOUT (no answer in `timeout` seconds; while that read is still stuck, later calls for
    the same path return _LOG_TIMEOUT at once instead of starting another thread)."""
    old = _log_readers.get(path)
    if old is not None and old.is_alive():
        return _LOG_TIMEOUT
    box = {}

    def work():
        try:
            with open(path, "rb") as fh:
                box["v"] = fh.read()
        except OSError:
            box["v"] = None
    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(timeout if timeout and timeout > 0 else None)
    if t.is_alive():
        _log_readers[path] = t
        return _LOG_TIMEOUT
    _log_readers.pop(path, None)
    return box.get("v")


def _watchdog(cfg, secs):
    """Arm the pass watchdog: if the pass is not done in `secs` seconds, write every thread's stack
    to stderr, leave one line a human can read in the inbox (why it stopped, where the stack is,
    that the next shepherd command starts a new inbox), then exit. -> Event; set() disarms it.
    A thread, so it fires even when the main thread waits in the kernel; faulthandler (armed 30 s
    later) is the fallback when no Python thread can run."""
    stop = threading.Event()

    def fire():
        if stop.wait(secs):
            return
        try:
            faulthandler.dump_traceback(file=sys.stderr, all_threads=True)
        except Exception:
            pass
        where = "the registry read" if any(
            t.is_alive() for t in registry._slow_reader.values()) else "a step of the pass"
        stacks = os.path.join(cfg["state_dir"], "inbox.out")
        line = ("inbox: a pass did not finish in %ds (stuck in %s; every thread's stack is at the end of "
                "%s); this inbox exits, the next shepherd command starts a new one" % (secs, where, stacks))
        print("Timeout: " + line, file=sys.stderr, flush=True)
        t = threading.Thread(target=lambda: _append_inbox(cfg, [line]), daemon=True)
        t.start()
        t.join(10)                      # the inbox file may sit on the same stalled disk
        os._exit(70)
    threading.Thread(target=fire, daemon=True, name="inbox-watchdog").start()
    return stop


def scan_once(cfg, from_start=False):
    """One pass. -> list of inbox lines written.
    A log shared by several live sessions: a line counts for a session only when it holds that
    session's name or short id (else every session would get every other one's lines).
    The registry is read once without a lock; every log is read in a helper thread with
    inbox.log_timeout seconds (a log that does not answer is skipped this pass and tried again next
    pass), and once inbox.pass_budget seconds are spent the remaining logs wait for the next pass."""
    ic = cfg["inbox"]
    st = _load_state(cfg)
    _apply_read_marks(cfg, st)
    allrows = registry.load_timed(cfg, float(ic.get("registry_timeout", 20) or 0))
    rows = [r for r in allrows if r["state"] in LIVE]
    # A row that `status` / `up` turned to done between two passes is no longer live, but the
    # lines it wrote since the last pass (its done line among them) are still unread. Scan such a
    # row once more, only when the previous pass saw it live (st["live"]) and its log is longer
    # than the offset read then. Rows done before that pass (also all rows done before the first
    # pass that keeps st["live"]) are never read again.
    was_live = set(st.get("live") or [])
    st["live"] = ["%s\t%s" % (r["name"], r["log_path"]) for r in rows if r["log_path"]]
    tail_rows = [r for r in allrows if r["state"] == "done" and r["log_path"]
                 and "%s\t%s" % (r["name"], r["log_path"]) in was_live
                 and "%s\t%s" % (r["name"], r["log_path"]) in st["offsets"]]
    log_timeout = float(ic.get("log_timeout", 5) or 0)
    budget = float(ic.get("pass_budget", 60) or 0)
    t0 = time.time()
    slow = []
    kws = [k.lower() for k in ic["keywords"]]
    status_re = re.compile(cfg["status"]["line_re"])
    shared = shared_logs(rows)
    quiet_names = {r["name"] for r in rows if r["role"] == cfg["operator"]["role"]}
    out, missing = [], []
    tails = set()
    for r in tail_rows:
        try:
            if os.path.getsize(r["log_path"]) > st["offsets"]["%s\t%s" % (r["name"], r["log_path"])]:
                tails.add(r["name"])
        except OSError:
            pass
    rows += [r for r in tail_rows if r["name"] in tails]
    for r in rows:
        mine = ids_re(cfg, r["name"]) if r["log_path"] and os.path.abspath(r["log_path"]) in shared else None
        ours = (lambda s: True) if mine is None else (lambda s, rx=mine: bool(rx.search(s)))
        log = r["log_path"]
        if not log:
            missing.append(r["name"])
            continue
        if budget and time.time() - t0 > budget:
            slow.append((r["name"], "pass budget %gs spent" % budget))
            continue
        whole_b = _read_log(log, log_timeout)
        if whole_b is _LOG_TIMEOUT:
            slow.append((r["name"], "no answer in %ss" % (log_timeout if log_timeout else "?")))
            continue
        if whole_b is None:
            missing.append(r["name"])
            continue
        key = "%s\t%s" % (r["name"], log)
        size = len(whole_b)
        if key not in st["offsets"]:
            # First time this session's log is seen (also when it appeared only now): read it
            # from the top, so what the session wrote before this pass is not lost.
            st["offsets"][key] = 0
        off = 0 if from_start else st["offsets"][key]
        if size < off:          # truncated or rewritten: start over
            off = 0
        raw = whole_b[off:]
        text = raw.decode("utf-8", errors="replace")
        # Only whole lines; keep a trailing partial line for the next pass.
        cut = text.rfind("\n") + 1
        text = text[:cut]
        unclosed = []
        blocks, consumed = parse_relays(cfg, text, unclosed)
        for to, first in unclosed:
            out.append("%s: relay -> %s not closed after %d lines, not delivered: %s"
                       % (r["name"], to, cfg["relay"]["max_lines"], first[:80]))
        relay_lines = set()
        for to, body in blocks:
            relay_lines.update(l.strip() for l in body.splitlines())
            line = relay_one(cfg, st, r["name"], to, body)
            if line:
                out.append(line)
        fps = st.setdefault("seen", {}).setdefault(key, [])
        have = set(fps)
        for l in text[:consumed].splitlines():
            s = l.strip()
            if not s or s in relay_lines or re.match(cfg["relay"]["start_re"], s):
                continue
            if (status_re.search(s) or any(k in s.lower() for k in kws)) and ours(s):
                fp = _fingerprint(r["name"], s)
                if fp in have:           # already taken in (the log was cut or edited above the offset)
                    continue
                have.add(fp)
                fps.append(fp)
                out.append("%s: %s" % (r["name"], s[:ic["max_line"]]))
        del fps[:-ic.get("seen_keep", 5000)]
        st["offsets"][key] = off + len(text[:consumed].encode("utf-8"))
        # A status line rewritten in place above the read offset (e.g. "Status: running" at the top
        # turned into "Status: done") is never in the new bytes. Compare the log's last status line
        # with the one seen last time and report it when it changed.
        whole = whole_b.decode("utf-8", errors="replace")
        last = next((l.strip() for l in reversed(whole.splitlines())
                     if status_re.search(l.strip()) and ours(l.strip())), "")
        seen = st.setdefault("last_status", {})
        if last and last != seen.get(key):
            item = "%s: %s" % (r["name"], last[:ic["max_line"]])
            if key in seen and item not in out and _fingerprint(r["name"], last) not in have:   # first sight: the normal scan above reads it
                out.append(item)
        if last:
            seen[key] = last
    for n in missing:
        if n not in st["missing"]:
            out.append("check: %s is registered as live but its log was not found" % n)
    st["missing"] = missing
    was_slow = set(st.get("slow") or [])
    for n, why in slow:
        print("inbox: %s skipped this pass (%s); tried again next pass" % (n, why), file=sys.stderr, flush=True)
        if n not in was_slow:
            out.append("check: %s's log was skipped (%s); the inbox tries again every pass" % (n, why))
    st["slow"] = [n for n, _ in slow]
    att = [l for l in out if l.split(": ", 1)[0] not in quiet_names
           and _is_attention(cfg, status_re, kws, l.split(": ", 1)[-1])]
    wout, watt = scan_watch_files(cfg, st)
    out += wout
    att += watt
    _append_inbox(cfg, out, att)
    _save_state(cfg, st)
    scan_once.attention = att
    return out


def inbox_loop(cfg, interval=None, once=False, from_start=False, quiet=False, wake=False):
    """wake=True: return as soon as a pass finds an attention line (done / stuck status, or a
    keyword line). An operator agent runs `shepherd inbox --wake` as a background job; its exit
    wakes the agent, so a delivery does not depend on the agent remembering to look."""
    interval = interval or cfg["inbox"]["interval"]
    if wake:
        new_marked_lines(cfg)            # first wake ever: start at the current end of the file
    while True:
        if not once:
            write_heartbeat(cfg, interval, wake)
            if wake:
                write_waker(cfg, interval)
            try:
                rotate_inbox(cfg)
            except OSError as e:
                print("inbox rotation failed: %s" % e, file=sys.stderr, flush=True)
        dog = 0 if once else float(cfg["inbox"].get("pass_timeout", 150) or 0)
        if dog > 0:
            # A pass that does not end in pass_timeout seconds is stuck in a way no timeout above
            # catches (a loop in our code, a C call that never returns). Write every thread's stack
            # to stderr ({state_dir}/inbox.out for the background inbox) and exit: whatever it held is
            # let go, and the next shepherd command starts a fresh inbox.
            try:
                faulthandler.dump_traceback_later(dog + 30, exit=True, file=sys.stderr)
            except Exception:                 # no real file behind stderr (tests, odd hosts)
                dog = 0
            if dog > 0:
                dog_stop = _watchdog(cfg, dog)
        try:
            lines = scan_once(cfg, from_start=from_start)
        except TmuxHung as e:
            if once:
                raise
            print(str(e), file=sys.stderr, flush=True)      # keep scanning logs; tmux may come back
            scan_once.attention = []
            lines = []
        except (registry.LockBusy, registry.ReadSlow) as e:
            if once:
                raise
            print("inbox %s: %s; this pass is skipped, the next one tries again"
                  % (_now().strftime("%H:%M:%S"), e), file=sys.stderr, flush=True)
            scan_once.attention = []
            lines = []
        finally:
            if dog > 0:
                dog_stop.set()
                faulthandler.cancel_dump_traceback_later()
        if not once:
            write_heartbeat(cfg, interval, wake)          # after the pass too: a long pass is not "hung"
        from_start = False
        if not quiet:
            for l in lines:
                print(l, flush=True)
        if once:
            return lines
        if wake:
            marked = new_marked_lines(cfg, save=True)
            if scan_once.attention or marked:
                print("WAKE: %d line(s) need the operator; read %s, then start `shepherd inbox --wake` again"
                      % (max(len(marked), len(scan_once.attention)), cfg["inbox"]["file"]), flush=True)
                print_unread(cfg)
                write_heartbeat(cfg, interval, wake, exited="woke")
                return lines
        time.sleep(interval)
scan_once.attention = []


def print_unread(cfg):
    """At every wake: all unread marked lines, not only the new one, and the count last."""
    txt = format_unread(cfg)
    print("== unread ==\n" + txt if txt else "unread 0", flush=True)


def wake_watch(cfg, interval=None, quiet=False):
    """`inbox --wake` while another (resident) inbox scans: only watch the inbox file and return
    on the first new marked line (a done / waiting / stuck status, a keyword line, a notify).
    Writes no heartbeat, scans nothing. If the resident inbox dies, starts a new one (autostart)."""
    interval = interval or cfg["inbox"]["interval"]
    while True:
        write_waker(cfg, min(interval, 5))
        marked = new_marked_lines(cfg, save=True)
        if marked:
            if not quiet:
                for l in marked:
                    print(l, flush=True)
                print("WAKE: %d line(s) need the operator; read %s, then start `shepherd inbox --wake` again"
                      % (len(marked), cfg["inbox"]["file"]), flush=True)
                print_unread(cfg)
            return marked
        if not lock_holder(cfg) or inbox_hung(cfg):
            got = ensure_inbox(cfg)
            if got is None and not lock_holder(cfg):
                return None              # nobody scans: the caller scans itself
        time.sleep(min(interval, 5))


# ---------------------------------------------------------------- one looping inbox at a time
def inbox_lock(cfg):
    """Take {state_dir}/inbox.lock for a looping `shepherd inbox` (also --wake).
    -> (fd, None) when taken (close the fd to let go; process exit does too), or (None, pid of the holder)."""
    os.makedirs(cfg["state_dir"], exist_ok=True)
    p = os.path.join(cfg["state_dir"], "inbox.lock")
    fd = os.open(p, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        try:
            holder = os.read(fd, 32).decode("ascii", "replace").strip() or "?"
        finally:
            os.close(fd)
        return None, holder
    os.ftruncate(fd, 0)
    os.write(fd, str(os.getpid()).encode())
    return fd, None


def lock_holder(cfg):
    """pid (text) of the looping inbox holding inbox.lock, or None when nobody holds it."""
    p = os.path.join(cfg["state_dir"], "inbox.lock")
    if not os.path.isfile(p):
        return None
    fd = os.open(p, os.O_RDONLY)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return os.read(fd, 32).decode("ascii", "replace").strip() or "?"
        fcntl.flock(fd, fcntl.LOCK_UN)
        return None
    finally:
        os.close(fd)


def autostart_on(cfg):
    if os.environ.get("SHEPHERD_INBOX_AUTOSTART", "").strip() in ("0", "false", "no", "off"):
        return False
    return bool(cfg["inbox"].get("autostart", True)) and bool(cfg.get("_path"))


def code_version():
    """Hash of the installed package's .py files: a reinstall changes it, so an inbox still running
    the old code can be told apart from one running what is installed now."""
    if code_version.cached is None:
        h = hashlib.sha256()
        d = os.path.dirname(os.path.abspath(__file__))
        for f in sorted(os.listdir(d)):
            if f.endswith(".py"):
                with open(os.path.join(d, f), "rb") as fh:
                    h.update(f.encode() + b"\0" + fh.read())
        code_version.cached = h.hexdigest()[:16]
    return code_version.cached
code_version.cached = None


def _is_shepherd_inbox(pid):
    """True when pid's command line is a `shepherd ... inbox` process (Linux /proc; elsewhere: ps)."""
    try:
        # in a helper thread with a limit: reading cmdline of a process stuck in the kernel can hang
        if not os.path.isdir("/proc/%d" % int(pid)):
            raise OSError("no /proc")
        raw = registry._read_text("/proc/%d/cmdline" % int(pid), 1.0)
        argv = [x for x in raw.split("\0") if x]
    except (OSError, ValueError):
        try:
            argv = subprocess.run(["ps", "-o", "args=", "-p", str(int(pid))], capture_output=True,
                                  text=True, timeout=5).stdout.split()
        except (OSError, ValueError, subprocess.SubprocessError):
            return False
    return "inbox" in argv and any("shepherd" in os.path.basename(x) or x == "shepherd" for x in argv)


def replace_old_inbox(cfg, wait=5.0):
    """The looping inbox from the heartbeat runs other code than is installed now (a reinstall):
    stop it (only when its pid really is a shepherd inbox) -> its pid, else None."""
    try:
        with open(heartbeat_path(cfg), encoding="utf-8") as fh:
            hb = json.load(fh)
    except (OSError, ValueError):
        return None
    pid = hb.get("pid")
    if hb.get("exited") or hb.get("code") == code_version() or not _pid_alive(pid):
        return None
    if not _is_shepherd_inbox(pid):
        return None
    holder = lock_holder(cfg)
    if holder and holder != str(pid):
        return None                      # the lock is someone else's: leave both alone
    try:
        os.kill(int(pid), 15)
    except OSError:
        return None
    deadline = time.time() + wait
    while time.time() < deadline and _pid_alive(pid) and lock_holder(cfg):
        time.sleep(0.05)
    if lock_holder(cfg):
        return None
    return int(pid)


def ensure_inbox(cfg, wait=3.0):
    """Start the looping inbox in the background when none is running, or when the running one is
    old code or hung (stops it first: stop_inbox). -> (pid, why it was needed, old pid or None,
    what happened to the old one or "") when one was started, else None.
    Alone by inbox.lock: two callers at once leave one running."""
    if not autostart_on(cfg):
        return None
    old, how = replace_old_inbox(cfg), ""
    why = "old code (pid %d)" % old if old else ""
    if not old:
        hung = inbox_hung(cfg)
        if hung:
            why = inbox_alive(cfg)
            how = stop_inbox(cfg, hung)["how"]
            old = hung
    why = why or inbox_alive(cfg)
    if not why or lock_holder(cfg):
        return None
    pid = spawn_inbox(cfg, wait)
    return pid, why, old, how


def spawn_inbox(cfg, wait=3.0):
    """Start a looping `shepherd inbox` in the background, its own session, output appended to
    {state_dir}/inbox.out; wait up to `wait` seconds for its first heartbeat. -> its pid."""
    os.makedirs(cfg["state_dir"], exist_ok=True)
    pkg_parent = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    env = {k: v for k, v in os.environ.items() if k not in ("SHEPHERD_NAME", "SHEPHERD_ROLE")}
    env["PYTHONPATH"] = pkg_parent + ((os.pathsep + env["PYTHONPATH"]) if env.get("PYTHONPATH") else "")
    argv = [sys.executable, "-m", "shepherd"] + (["--config", cfg["_path"]] if cfg.get("_path") else []) + ["inbox"]
    with open(os.path.join(cfg["state_dir"], "inbox.out"), "a") as out:
        p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, env=env,
                             start_new_session=True, close_fds=True, cwd=cfg["state_dir"])
    deadline = time.time() + wait
    while time.time() < deadline:
        try:
            with open(heartbeat_path(cfg), encoding="utf-8") as fh:
                if json.load(fh).get("pid") == p.pid:
                    break
        except (OSError, ValueError):
            pass
        if p.poll() is not None:
            break
        time.sleep(0.05)
    return p.pid


# ---------------------------------------------------------------- a hung inbox is replaced
def _proc_state(pid):
    """One-letter state from /proc/<pid>/status (R, S, D, Z, T ...), read in a helper thread with
    a 1 s limit (never cmdline or maps: those can hang on a stuck process). "" when unknown."""
    txt = registry._read_text("/proc/%d/status" % int(pid), 1.0)
    for line in txt.splitlines():
        if line.startswith("State:"):
            return line.split()[1] if len(line.split()) > 1 else ""
    return ""


def _gone(pid):
    """True when pid is not there or only a zombie (it exited; its locks are let go)."""
    if not _pid_alive(pid):
        return True
    return _proc_state(pid) == "Z"


def inbox_hung(cfg):
    """pid (int) of the resident inbox when it is hung: its heartbeat is older than the grace of
    inbox_alive, its process is there (not a zombie) and it still holds inbox.lock (so it is a
    looping shepherd inbox: nothing else writes its pid there). Else None."""
    try:
        with open(heartbeat_path(cfg), encoding="utf-8") as fh:
            hb = json.load(fh)
    except (OSError, ValueError):
        return None
    pid = hb.get("pid")
    if hb.get("exited") or not pid:
        return None
    grace = max(3 * float(hb.get("interval") or 60), float(cfg["inbox"].get("stale_seconds") or 0))
    if time.time() - float(hb.get("time", 0)) <= grace:
        return None
    if lock_holder(cfg) != str(pid) or _gone(pid):
        return None
    return int(pid)


def _signal(pid, sig):
    os.kill(int(pid), sig)


def _bypass_path(cfg):
    return os.path.join(cfg["state_dir"], "inbox_bypass.json")


def stop_inbox(cfg, pid, term_wait=None, kill_wait=None):
    """Stop the resident inbox `pid`: TERM, then KILL. When it is still there after that (stuck in
    the kernel, state D, where no signal lands), rename the lock files it holds out of the way
    (inbox.lock, and sessions.tsv.lock when it holds that) so new commands and a new inbox take fresh
    ones, and note it in inbox_bypass.json (ls / status / up / op say so first while it lives).
    -> {"how": "stopped" | "killed" | "bypassed" | "gone", "renamed": [...]}"""
    ic = cfg["inbox"]
    term_wait = float(ic.get("term_wait", 3) if term_wait is None else term_wait)
    kill_wait = float(ic.get("kill_wait", 3) if kill_wait is None else kill_wait)
    res = {"how": "gone", "renamed": []}
    for sig, wait, how in ((15, term_wait, "stopped"), (9, kill_wait, "killed")):
        if _gone(pid):
            return res
        try:
            _signal(pid, sig)
        except ProcessLookupError:
            return res
        except OSError:
            break
        end = time.time() + wait
        while time.time() < end:
            if _gone(pid):
                res["how"] = how
                return res
            time.sleep(0.05)
    if _gone(pid):
        res["how"] = "killed"
        return res
    stamp = time.strftime("%Y%m%d-%H%M%S")
    reg_lock = registry.path(cfg) + ".lock"
    targets = [os.path.join(cfg["state_dir"], "inbox.lock")]
    if any(p == int(pid) for p, _ in registry.flock_holders(reg_lock)):
        targets.append(reg_lock)
    for t in targets:
        dst = "%s.stuck-%s-%s" % (t, pid, stamp)
        try:
            os.rename(t, dst)
            res["renamed"].append(dst)
        except OSError as e:
            print("could not move %s aside: %s" % (t, e), file=sys.stderr, flush=True)
    try:
        with open(_bypass_path(cfg), "w", encoding="utf-8") as fh:
            json.dump({"pid": int(pid), "time": time.time(), "renamed": res["renamed"],
                       "state": _proc_state(pid)}, fh)
    except OSError:
        pass
    res["how"] = "bypassed"
    return res


def bypass_banner(cfg):
    """While an inbox that could not be killed is still there: the line saying so. -> text or ''."""
    try:
        with open(_bypass_path(cfg), encoding="utf-8") as fh:
            b = json.load(fh)
    except (OSError, ValueError):
        return ""
    if _gone(b.get("pid")):
        try:
            os.remove(_bypass_path(cfg))
        except OSError:
            pass
        return ""
    when = datetime.datetime.fromtimestamp(b.get("time", 0)).astimezone().strftime("%H:%M")
    return (cfg["inbox"].get("bypass_banner") or
            "INBOX pid {pid} HUNG AND COULD NOT BE KILLED (state {state}) since {when}; its locks were moved "
            "aside ({files}), a new inbox runs; the stuck process stays until a reboot").format(
        pid=b.get("pid"), state=b.get("state") or "?", when=when,
        files=", ".join(os.path.basename(x) for x in b.get("renamed") or []) or "-")


def restart_inbox(cfg, wait=3.0):
    """`shepherd inbox restart`: stop the resident inbox if one holds inbox.lock (stop_inbox), then
    start a new one, autostart setting or not. -> (old pid or None, how, new pid or None)."""
    holder = lock_holder(cfg)
    old, how = None, ""
    if holder and holder.isdigit():
        old = int(holder)
        how = stop_inbox(cfg, old)["how"]
    if lock_holder(cfg):
        return old, how, None
    return old, how, spawn_inbox(cfg, wait)


def describe_pid(cfg, pid):
    """A few words on what pid is, for "lock held by pid X (...)": the resident inbox, the waker,
    or the process name. Reads the inbox's own files and /proc/<pid>/comm only."""
    if pid is None:
        return "?"
    try:
        with open(heartbeat_path(cfg), encoding="utf-8") as fh:
            hb = json.load(fh)
    except (OSError, ValueError):
        hb = {}
    if hb.get("pid") == pid and lock_holder(cfg) == str(pid):
        when = datetime.datetime.fromtimestamp(hb.get("time", 0)).astimezone().strftime("%H:%M")
        return "the resident shepherd inbox, last pass %s" % when
    try:
        with open(waker_path(cfg), encoding="utf-8") as fh:
            if json.load(fh).get("pid") == pid:
                return "the operator's shepherd inbox --wake"
    except (OSError, ValueError):
        pass
    comm = registry._read_text("/proc/%d/comm" % int(pid), 1.0).strip()
    st = _proc_state(pid)
    return "%s%s" % (comm or "unknown process", (", state " + st) if st else "")


# ---------------------------------------------------------------- inbox heartbeat
def heartbeat_path(cfg):
    return os.path.join(cfg["state_dir"], "inbox_heartbeat.json")


def write_heartbeat(cfg, interval, wake, exited=""):
    p = heartbeat_path(cfg)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".%d.tmp" % os.getpid()
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"pid": os.getpid(), "time": time.time(), "interval": interval, "wake": bool(wake),
                   "exited": exited, "code": code_version()}, fh)
    os.replace(tmp, p)


def _pid_alive(pid):
    try:
        os.kill(int(pid), 0)
    except PermissionError:
        return True                    # exists, owned by someone else
    except (OSError, ValueError, TypeError):
        return False
    return True


def inbox_alive(cfg):
    """-> "" when a looping `shepherd inbox` wrote its heartbeat recently and its process is there,
    else why not. The background inbox can die with nobody noticing (killed in a memory storm,
    woke and was not started again); `ls`, `status`, `eod`, `up` and `op` print this first."""
    p = heartbeat_path(cfg)
    try:
        with open(p, encoding="utf-8") as fh:
            hb = json.load(fh)
    except (OSError, ValueError):
        return "never started"
    when = datetime.datetime.fromtimestamp(hb.get("time", 0)).astimezone().strftime("%H:%M")
    if hb.get("exited"):
        return "exited at %s (%s) and was not started again" % (when, hb["exited"])
    if not _pid_alive(hb.get("pid")):
        return "its process (pid %s) is gone; last pass %s" % (hb.get("pid"), when)
    grace = max(3 * float(hb.get("interval") or 60), float(cfg["inbox"].get("stale_seconds") or 0))
    if time.time() - hb.get("time", 0) > grace:
        if _gone(hb.get("pid")):
            return "its process (pid %s) is gone; last pass %s" % (hb.get("pid"), when)
        return "no pass since %s (pid %s hung?)" % (when, hb.get("pid"))
    return ""


# ---------------------------------------------------------------- the waker (`inbox --wake`)
# The resident inbox scans; the waker is the operator's background `inbox --wake` whose exit wakes
# the operator. They are apart: a resident inbox running says nothing about whether anybody waits on
# it. The waker writes {state_dir}/waker.json (pid, time, interval) while it waits and removes it
# when it exits, so `waker_alive` sees a waker that woke and was not started again.
def waker_path(cfg):
    return os.path.join(cfg["state_dir"], "waker.json")


def write_waker(cfg, interval):
    p = waker_path(cfg)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".%d.tmp" % os.getpid()
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"pid": os.getpid(), "time": time.time(), "interval": interval}, fh)
        os.replace(tmp, p)
    except OSError as e:
        print("waker heartbeat not written: %s" % e, file=sys.stderr, flush=True)


def _waker_lock_path(cfg):
    return os.path.join(cfg["state_dir"], "waker.lock")


def _flock_try(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _argv_of(pid):
    raw = registry._read_text("/proc/%d/cmdline" % int(pid), 1.0)
    return [x for x in raw.split("\0") if x]


def _is_waker_argv(argv):
    return "inbox" in argv and "--wake" in argv and "--once" not in argv \
        and any("shepherd" in os.path.basename(x) or x == "shepherd" for x in argv)


def _same_config(cfg, pid, argv):
    """Does waker pid run on cfg's state dir? Judged by its --config / SHEPHERD_CONFIG /
    SHEPHERD_STATE_DIR (read from /proc with a time limit)."""
    env = dict(e.split("=", 1) for e in registry._read_text("/proc/%d/environ" % int(pid), 1.0).split("\0")
               if "=" in e)
    if env.get("SHEPHERD_STATE_DIR", "") != os.environ.get("SHEPHERD_STATE_DIR", ""):
        return False
    path = argv[argv.index("--config") + 1] if "--config" in argv[:-1] else env.get("SHEPHERD_CONFIG", "")
    mine = cfg.get("_path") or ""
    if path:
        return os.path.abspath(os.path.expanduser(path)) == os.path.abspath(mine)
    return os.path.abspath(mine) == os.path.abspath(os.path.expanduser("~/.config/shepherd/config.json")) \
        and not os.environ.get("SHEPHERD_CONFIG")


def waker_pids(cfg):
    """Live `inbox --wake` processes on this config, other than this process: the waker.lock
    holder, waker.json's pid, and (Linux) any found under /proc. -> sorted pids."""
    out = set()
    try:
        with open(_waker_lock_path(cfg), encoding="utf-8") as fh:
            out.add(int(fh.read().strip() or 0))
    except (OSError, ValueError):
        pass
    try:
        with open(waker_path(cfg), encoding="utf-8") as fh:
            out.add(int(json.load(fh).get("pid") or 0))
    except (OSError, ValueError, TypeError):
        pass
    out = {p for p in out if p and _pid_alive(p) and _is_waker_argv(_argv_of(p) or ["shepherd", "inbox", "--wake"])}
    if os.path.isdir("/proc"):
        for d in os.listdir("/proc"):
            if not d.isdigit() or int(d) in out:
                continue
            try:
                if os.stat("/proc/" + d).st_uid != os.getuid():
                    continue
            except OSError:
                continue
            comm = registry._read_text("/proc/%s/comm" % d, 0.5).strip()
            if not (comm.startswith("python") or comm.startswith("shepherd")):
                continue                 # cmdline of other processes is not read (it can hang)
            argv = _argv_of(d)
            if _is_waker_argv(argv) and _same_config(cfg, d, argv):
                out.add(int(d))
    out.discard(os.getpid())
    return sorted(p for p in out if not _gone(p))


def take_waker_lock(cfg, wait=5.0):
    """One waker at a time: take {state_dir}/waker.lock; every other waker on this config is told to
    go (SIGUSR1: it prints that it was replaced and exits 0; KILL after `wait` s). -> (fd, [old pids])."""
    os.makedirs(cfg["state_dir"], exist_ok=True)
    fd = os.open(_waker_lock_path(cfg), os.O_RDWR | os.O_CREAT, 0o600)
    old = waker_pids(cfg)
    for p in old:
        try:
            _signal(p, signal.SIGUSR1)
        except OSError:
            pass
    deadline = time.time() + wait
    got = _flock_try(fd)
    while time.time() < deadline and (not got or any(not _gone(p) for p in old)):
        time.sleep(0.05)
        got = got or _flock_try(fd)
    for p in old:
        if not _gone(p):
            try:
                _signal(p, signal.SIGKILL)
            except OSError:
                pass
    end = time.time() + 2
    while not got and time.time() < end:
        time.sleep(0.05)
        got = _flock_try(fd)
    os.ftruncate(fd, 0)
    os.pwrite(fd, str(os.getpid()).encode(), 0)
    return fd, old


def clear_waker(cfg, pid=None):
    """Remove waker.json when it is this process's (another waker may have taken it over)."""
    p = waker_path(cfg)
    try:
        with open(p, encoding="utf-8") as fh:
            if json.load(fh).get("pid") != (pid or os.getpid()):
                return
        os.remove(p)
    except (OSError, ValueError):
        pass


def waker_alive(cfg):
    """-> "" when an `inbox --wake` waits now (its file is fresh and its pid is there), else why not.
    Reads one small file and signals the pid with 0: nothing under /proc, quick enough for a hook."""
    try:
        with open(waker_path(cfg), encoding="utf-8") as fh:
            w = json.load(fh)
    except (OSError, ValueError):
        return "no inbox --wake waiting"
    when = datetime.datetime.fromtimestamp(w.get("time", 0)).astimezone().strftime("%H:%M")
    if not _pid_alive(w.get("pid")):
        return "inbox --wake (pid %s) is gone; last seen %s" % (w.get("pid"), when)
    grace = max(3 * float(w.get("interval") or 60), float(cfg["inbox"].get("stale_seconds") or 0), 30)
    if time.time() - w.get("time", 0) > grace:
        return "inbox --wake (pid %s) silent since %s" % (w.get("pid"), when)
    return ""


# ---------------------------------------------------------------- replied after the log
NOT_CHECKED = ("closed", "failed", "released", "reserved")


def _hm(cfg, t):
    """Epoch -> HH:MM in status.timezone (else the machine's); MM-DD HH:MM when not today."""
    d = datetime.datetime.fromtimestamp(t).astimezone()
    today = _now()
    tz = cfg["status"].get("timezone")
    if tz:
        try:
            from zoneinfo import ZoneInfo
            d, today = d.astimezone(ZoneInfo(tz)), today.astimezone(ZoneInfo(tz))
        except Exception:
            pass
    return d.strftime("%H:%M" if d.date() == today.date() else "%m-%d %H:%M")


def reply_after_log(cfg, r):
    """Did the session answer someone later than it last wrote its log? Only a hint for the operator.
    -> None (check off, inbox.reply_after_log_minutes 0) or a dict:
       {"state": "late" | "ok" | "unknown", "reply": epoch or None, "log": epoch or None, "why": text}
    "late": its last reply (to a message typed in, by a person or pasted by the operator) came more than
    reply_after_log_minutes after the log's last change. "unknown": the transcript (or the log) cannot
    be read; never guessed."""
    mins = float(cfg["inbox"].get("reply_after_log_minutes", 5) or 0)
    if mins <= 0:
        return None
    out = {"state": "unknown", "reply": None, "log": None, "why": ""}
    if not r.get("native_id"):
        return dict(out, why="no native id")
    try:
        out["log"] = os.path.getmtime(os.path.expanduser(r.get("log_path") or ""))
    except OSError:
        out["log"] = None
    try:
        turn = adapters.get(cfg, r["tool"]).last_turn(r.get("cwd") or os.getcwd(), r["native_id"])
    except (SystemExit, Exception) as e:          # a reader must never break ls / close
        return dict(out, why="%s transcript: %s" % (r["tool"], e))
    if turn is None:
        return dict(out, why="%s transcript not readable" % r["tool"])
    # the log it last stamped into, when that is not the registered one: compare with the newer of the two
    seen = turn.get("log_seen")
    if seen and os.path.abspath(os.path.expanduser(seen)) != os.path.abspath(os.path.expanduser(r["log_path"])):
        out["other_log"] = seen
        try:
            t = os.path.getmtime(seen)
            out["log"] = t if out["log"] is None else max(out["log"], t)
        except OSError:
            pass
    if out["log"] is None:
        return dict(out, why="log not readable")
    out["reply"] = turn.get("reply")
    late = out["reply"] is not None and out["reply"] > out["log"] + mins * 60
    return dict(out, state="late" if late else "ok")


def reply_after_log_text(cfg, r, res):
    """One short phrase for a row: "" when nothing to say."""
    ic = cfg["inbox"]
    if not res:
        return ""
    other = other_log_text(cfg, r, res)
    if res["state"] == "ok":
        return other
    if res["state"] == "late":
        main = handover_fill(ic.get("reply_after_log_item") or "{name} replied {reply}, log last written {log}",
                             {"name": r["name"], "reply": _hm(cfg, res["reply"]), "log": _hm(cfg, res["log"])})
    else:
        main = handover_fill(ic.get("reply_unknown_item") or "{name}: reply time unknown ({why})",
                             {"name": r["name"], "why": res["why"]})
    return main + ("; " + other if other else "")


def other_log_text(cfg, r, res):
    """"<name> last stamped log X, not the registered Y (...)" or "" when it writes the registered one."""
    if not res or not res.get("other_log"):
        return ""
    return handover_fill(cfg["inbox"].get("other_log_item") or
                         "{name} last stamped log {seen}, not the registered {log} (to re-register: "
                         "shepherd relog {name} {seen})",
                         {"name": r["name"], "seen": res["other_log"], "log": r["log_path"]})


def handover_fill(text, f):
    from . import handover
    return handover.fill(text, f)


def reply_after_log_rows(cfg, rows=None):
    """[(row, result)] for the sessions worth checking: not closed, not the operator, with a log."""
    rows = registry.load(cfg) if rows is None else rows
    role = cfg["operator"]["role"]
    out = []
    for r in rows:
        if r["state"] in NOT_CHECKED or r.get("role") == role or not r.get("log_path"):
            continue
        res = reply_after_log(cfg, r)
        if res is not None:
            out.append((r, res))
    return out


def reply_after_log_banner(cfg, rows=None):
    """The line ls / status / up / op / inbox unread print while a session replied after its log; "" if none."""
    late = [(r, res) for r, res in reply_after_log_rows(cfg, rows) if res["state"] == "late"]
    if not late:
        return ""
    return handover_fill(cfg["inbox"].get("reply_after_log_banner") or
                         "REPLIED AFTER ITS LOG: {items} (a hint: ask it to put what it said into its log "
                         "before you forward it, commit, hand over or close it)",
                         {"items": "; ".join(reply_after_log_text(cfg, r, res) for r, res in late)})
