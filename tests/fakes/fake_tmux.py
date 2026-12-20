#!/usr/bin/env python3
"""Fake tmux for the self-tests: keeps sessions/windows in $FAKE_TMUX_STATE (JSON) and
runs the window's shell command in the background, like a real window would."""
import json, os, subprocess, sys

st_path = os.environ["FAKE_TMUX_STATE"]
st = json.load(open(st_path)) if os.path.exists(st_path) else {}
a = sys.argv[1:]
with open(os.environ.get("FAKE_TMUX_CALLS", os.devnull), "a") as f:
    f.write(json.dumps(a) + "\n")


def opt(flag):
    return a[a.index(flag) + 1] if flag in a else None


def save():
    json.dump(st, open(st_path, "w"))


cmd = a[0]
if cmd == "has-session":
    sys.exit(0 if opt("-t") in st else 1)
if cmd == "list-sessions":
    print("\n".join(k for k in st if not k.startswith("_"))); sys.exit(0)
if cmd == "list-windows":
    s = opt("-t")
    if s not in st:
        print("can't find session: %s" % s, file=sys.stderr); sys.exit(1)
    print("\n".join(st[s])); sys.exit(0)
if cmd == "list-panes":
    t = opt("-t") or ""; s_, _, w = t.partition(":")
    if w not in st.get(s_, []):
        print("can't find window: %s" % t, file=sys.stderr); sys.exit(1)
    print("1" if t in st.get("_dead", []) else "0"); sys.exit(0)
# like a real server: the environment of the client that starts it becomes the global environment
# every window gets (st["_server_env"], SHEPHERD_ROLE / SHEPHERD_NAME only); set-environment -g -u drops one
OWN = ("SHEPHERD_ROLE", "SHEPHERD_NAME")
if cmd == "set-environment":
    if "-g" in a and "-u" in a:
        st.setdefault("_server_env", {}).pop(a[-1], None); save()
    sys.exit(0)
if cmd == "show-environment":
    print("\n".join("%s=%s" % kv for kv in st.get("_server_env", {}).items())); sys.exit(0)
if cmd in ("new-session", "new-window"):
    s = opt("-s") if cmd == "new-session" else opt("-t").rstrip(":")
    if not any(not k.startswith("_") for k in st):
        st["_server_env"] = {k: os.environ[k] for k in OWN if k in os.environ}
    st.setdefault(s, []).append(opt("-n")); save()
    env = {k: v for k, v in os.environ.items() if k not in OWN}
    env.update(st.get("_server_env", {}), SHELL="true")
    subprocess.Popen(["sh", "-c", a[-1]], cwd=opt("-c"), env=env, stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    sys.exit(0)
if cmd in ("attach-session", "switch-client"):
    sys.exit(0 if opt("-t") in st else 1)
if cmd == "kill-window":
    s, w = opt("-t").split(":", 1)
    if w in st.get(s, []):
        st[s].remove(w); save(); sys.exit(0)
    sys.exit(1)
# --- send support. st["_buf"]: buffers; st["_input"][target]: text in the input box;
# st["_enters"][target]: Enter count; st["_transcripts"][target]: {"kind": claude|opencode, "path", "sid"}.
# FAKE_TMUX_SUBMIT: first (Enter submits) · second (first Enter is lost) · never.
if cmd == "load-buffer":
    st.setdefault("_buf", {})[opt("-b")] = open(a[-1], encoding="utf-8").read(); save(); sys.exit(0)
if cmd == "paste-buffer":
    t = opt("-t"); s_, w = t.split(":", 1)
    if w not in st.get(s_, []):
        print("can't find window: %s" % t, file=sys.stderr); sys.exit(1)
    new = st["_buf"].pop(opt("-b"))
    st.setdefault("_input", {})[t] = st.setdefault("_input", {}).get(t, "") + new
    if os.environ.get("FAKE_TMUX_PLACEHOLDER"):     # Claude Code draws a paste as "[Pasted text #N +M lines]"
        k = st.setdefault("_pastes", {}); k[t] = k.get(t, 0) + 1
        st.setdefault("_shown", {})[t] = "[Pasted text #%d +%d lines]" % (k[t], new.count("\n"))
    save(); sys.exit(0)
# FAKE_TMUX_RESUME_BOX: a resumed window first shows Claude Code's "resume from summary" choice box
# (the screen of 2026-12-16): Down / Up move the mark, Enter picks (st["_boxpick"][target] = number).
# "stuck": the box takes no keys. "late": the box comes only after the first look.
BOX = os.environ.get("FAKE_TMUX_RESUME_BOX")
BOX_OPTS = ["Resume from summary (instant, recommended)", "Resume full session as-is", "Don't ask again"]


def box_open(t):
    return BOX and ":" in (t or "") and t not in st.get("_boxpick", {})


if cmd == "send-keys" and box_open(opt("-t")) and a[-1] in ("Down", "Up", "Enter"):
    t = opt("-t")
    st.setdefault("_boxkeys", {}).setdefault(t, []).append(a[-1])
    if BOX != "stuck":
        cur = st.setdefault("_boxcur", {}).get(t, 0)
        if a[-1] == "Down":
            st["_boxcur"][t] = min(cur + 1, len(BOX_OPTS) - 1)
        elif a[-1] == "Up":
            st["_boxcur"][t] = max(cur - 1, 0)
        else:
            st.setdefault("_boxpick", {})[t] = cur + 1
    save(); sys.exit(0)
if cmd == "send-keys":
    t = opt("-t"); en = st.setdefault("_enters", {}); en[t] = en.get(t, 0) + 1
    mode = os.environ.get("FAKE_TMUX_SUBMIT", "first")
    text = st.get("_input", {}).get(t, "")
    if text and (mode == "first" or (mode == "second" and en[t] >= 2)):
        tr = st.get("_transcripts", {}).get(t)
        if tr and tr["kind"] == "claude" and os.environ.get("FAKE_TMUX_QUEUE"):
            # the session is busy: Claude Code queues the message (queue-operation enqueue), no user line yet
            with open(tr["path"], "a") as f:
                f.write(json.dumps({"type": "queue-operation", "operation": "enqueue", "sessionId": tr["sid"],
                                    "content": text}, ensure_ascii=False) + "\n")
            if os.environ.get("FAKE_TMUX_QUEUE") == "screen":
                st.setdefault("_pane", {})[t] = "working...\n" + text + "\n  Queued (press up to edit)\n> "
                open(tr["path"], "w").close()      # nothing in the transcript: only the screen shows it
        elif tr and tr["kind"] == "claude":
            with open(tr["path"], "a") as f:
                f.write(json.dumps({"type": "user", "sessionId": tr["sid"], "message": {"role": "user", "content": text}}, ensure_ascii=False) + "\n")
        elif tr and tr["kind"] == "opencode":
            import sqlite3, time as _t
            c = sqlite3.connect(tr["path"]); ms = int(_t.time() * 1000)
            tabs = {n for (n,) in c.execute("select name from sqlite_master where type = 'table'")}
            if os.environ.get("FAKE_TMUX_QUEUE") and "session_pending" in tabs:
                c.execute("insert into session_pending values (?,?,?,?,?,?,?)",
                          ("q" + str(ms), tr["sid"], "user", json.dumps({"text": text}), "queue", 0, ms))
            elif "session_message" in tabs:
                c.execute("insert into session_message values (?,?,?,?,?,?,?)",
                          ("u" + str(ms), tr["sid"], "user", 99, ms, ms, json.dumps({"text": text})))
            else:
                c.execute("insert into part values (?,?,?,?,?,?)", ("px", "mx", tr["sid"], ms, ms, json.dumps({"type": "text", "text": text})))
            c.commit()
        # FAKE_TMUX_TYPED_NEXT: someone types this right after the Enter
        st["_input"][t] = os.environ.get("FAKE_TMUX_TYPED_NEXT", "")
        st.get("_shown", {}).pop(t, None)
    save(); sys.exit(0)


def in_box(t):
    """What the input box shows: the text, or st["_shown"][target] when the tool draws it otherwise."""
    return st.get("_shown", {}).get(t) or st.get("_input", {}).get(t, "")



def fake_cursor(pane):
    """Where a tool would leave its cursor: on the input box line, after what was typed there (dim text
    and the opencode placeholder colour are not typed). -> (x, y) or None."""
    import re as _re, unicodedata as _u
    lines = pane.split("\n")
    plain = [_re.sub(r"\x1b\[[0-9;:]*m", "", l) for l in lines]
    foot = next((i for i in range(len(plain) - 1, -1, -1) if _re.search(r"┃\s+\S+ · \S", plain[i])), None)
    for i in range(len(lines) - 1, -1, -1):
        m = _re.match(r"^\s*[│|]?\s*[>❯›](?:[ \xa0]|$)", plain[i])
        if m:
            start = len(m.group(0))
        elif foot is not None and i < foot and "┃" in plain[i] and plain[i].split("┃", 1)[1].strip():
            rest = plain[i].split("┃", 1)[1]
            start = len(plain[i].split("┃", 1)[0]) + 1 + len(rest) - len(rest.lstrip())
        else:
            continue
        x, col, dim, fg, pos = start, 0, False, "", 0
        cells = []
        for mm in list(_re.finditer(r"\x1b\[([0-9;:]*)m", lines[i])) + [None]:
            seg = lines[i][pos:mm.start() if mm else len(lines[i])]
            for c in seg:
                cells.append((c, col, dim or fg == "38;2;128;128;128"))
                col += 2 if _u.east_asian_width(c) in ("W", "F") else 1
            if mm:
                ps, j = (mm.group(1) or "0").split(";"), 0
                while j < len(ps):
                    q = ps[j] or "0"
                    if q in ("38", "48") and j + 1 < len(ps):
                        n = 3 if ps[j + 1] == "5" else 5
                        if q == "38":
                            fg = ";".join(ps[j:j + n])
                        j += n
                        continue
                    if q == "0":
                        dim, fg = False, ""
                    elif q == "2":
                        dim = True
                    elif q == "22":
                        dim = False
                    elif q == "39":
                        fg = ""
                    j += 1
                pos = mm.end()
        # the prompt column in cells (wide characters before it shift it)
        cstart = next((cc for k, (c, cc, h) in enumerate(cells) if k == start), col)
        x = cstart
        for c, cc, h in cells[start:]:
            if c.strip() and c not in "│" and not h:
                x = cc + (2 if _u.east_asian_width(c) in ("W", "F") else 1)
        return x, i
    return None


def fake_pane(t):
    pane = st.get("_pane", {}).get(t)
    if pane is None and os.environ.get("FAKE_TMUX_PANE"):
        pane = os.environ["FAKE_TMUX_PANE"]
    if pane is None and os.environ.get("FAKE_TMUX_STYLE") == "opencode":
        return None
    if pane is None:
        pane = "some output\n> " + in_box(t)
    return pane


if cmd == "display-message":
    t = opt("-t")
    cur = st.get("_cursor", {}).get(t)
    if cur is None:
        pane = fake_pane(t)
        if pane is None and os.environ.get("FAKE_TMUX_STYLE") == "opencode":
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "opencode_screen.txt"),
                      encoding="utf-8") as fh:
                pane = fh.read()
            typed = st.get("_input", {}).get(t, "")
            if typed:
                import re as _re
                pane = _re.sub(r"\x1b\[38;2;128;128;128mAsk anything[^\x1b]*", typed.replace("\\", "\\\\"), pane, count=1)
        cur = fake_cursor(pane) if pane is not None else None
    print("%d %d %d" % (cur[0], cur[1], 1) if cur else "0 0 0"); sys.exit(0)
if cmd == "capture-pane":
    pane = st.get("_pane", {}).get(opt("-t"))
    if pane is None and box_open(opt("-t")):
        t = opt("-t")
        looks = st.setdefault("_boxlooks", {})
        looks[t] = looks.get(t, 0) + 1
        save()
        if BOX != "late" or looks[t] > 1:
            cur = st.get("_boxcur", {}).get(t, 0)
            pane = ("✻ Crunched for 5m 44s\n\n" + "─" * 80 + "\n  This session is 10h 20m old and 350k tokens.\n\n"
                    "  Resuming the full session uses a lot of your usage limits. Resuming from a\n  summary uses less.\n\n"
                    + "\n".join("  %s %d. %s" % ("❯" if i == cur else " ", i + 1, o) for i, o in enumerate(BOX_OPTS))
                    + "\n\n  enter to confirm · esc to cancel")
        else:
            pane = "loading session..."
    if pane is None and os.environ.get("FAKE_TMUX_PANE"):   # every window shows this (e.g. a trust box)
        pane = os.environ["FAKE_TMUX_PANE"]
    late = int(os.environ.get("FAKE_TMUX_BOX_LATE") or 0)   # the tool draws its box only after this many looks
    if pane is None and late:
        seen = st.setdefault("_looks", {})
        seen[opt("-t")] = seen.get(opt("-t"), 0) + 1
        save()
        if seen[opt("-t")] <= late:
            pane = "loading session..."
    if pane is None and os.environ.get("FAKE_TMUX_STYLE") == "opencode":
        # a real opencode 2.0.26 screen (no prompt sign; a bar box); typed text replaces the placeholder
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "opencode_screen.txt"),
                  encoding="utf-8") as fh:
            pane = fh.read()
        typed = st.get("_input", {}).get(opt("-t"), "")
        if typed:
            import re as _re
            pane = _re.sub(r"\x1b\[38;2;128;128;128mAsk anything[^\x1b]*", typed.replace("\\", "\\\\"), pane, count=1)
    if pane is None:
        pane = "some output\n> " + in_box(opt("-t"))
    if "-e" not in a:
        import re as _re
        pane = _re.sub(r"\x1b\[[0-9;:]*m", "", pane)
    print(pane); sys.exit(0)
print("fake tmux: unsupported %s" % a, file=sys.stderr); sys.exit(2)
