"""shepherd: keep a ledger of the AI coding sessions you run in tmux.

  shepherd op     [--lang xx]                                        the operator in this terminal (no config: first-time setup)
  shepherd init   [--defaults] [--lang en|zh|de]                     first-time setup; --defaults: minimal config, no questions
  shepherd start  --role R --name N --prompt F [--cwd D] [--log L]   start in a tmux window, verify, register
                  (--name auto --line L --card C --desc D: the next name; {name} in the prompt is filled in)
  shepherd name   --line L --card C --desc D [--reserve]             the next session name from naming.make
  shepherd stamp  WORD [· NOTE] [--log L]                            a status line with the real time
  shepherd notify TEXT [--from N]                                    a session tells the operator: a marked inbox line
  shepherd status [N ...] [-v]                                       read status lines from logs, update registry
  shepherd ls     [--all] [--md|--tsv]                               print the registry
  shepherd close  N [--keep-window]                                  mark closed, close its window
  shepherd eod    [--md]                                             end-of-day list: live sessions, loose loops, open work
  shepherd resume [--all-live | N ...] [--nudge]                     reopen sessions by their native id after a reboot
  shepherd run    --role R --name N --prompt F ...                   headless run; ask once more if the status line is missing
  shepherd check  --log L                                            check one log's last status line
  shepherd send   N (--file F | --text T) [-n]                       paste into N's window, verify in its transcript
  shepherd usage  [N ...] [--all] [--md]                            context use + stuck / sent-back counts, hand-over advice
  shepherd inbox  [--once] [--interval s] [--from-start] [--wake]    scan live sessions' logs into the inbox (+ relay); one loop at a time
  shepherd inbox  unread | ack ID ... | ack --all-before HH:MM       marked lines not acked yet (all) / tick them
  shepherd inbox  rotate                                             move lines older than inbox.archive_days to the archive now
  shepherd hook   stop | snippet                                     the operator's Claude Code Stop hook: holds it while no `inbox --wake` waits

  shepherd backfill [-n] [N ...]                                     fill in missing native ids from the tools' own stores

Exit codes: 0 ok · 1 tool error / timeout · 2 bad input (nothing started) · 3 started but not verified / stuck
· 4 resume / up: some registered sessions cannot be resumed (listed first).
"""
import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time

from . import __version__, adapters, config, dispatch, firstrun, handover, naming, registry, stop, usage

LIVE = ("starting", "unverified", "running", "waiting", "stuck")


def now():
    return datetime.datetime.now().astimezone()


def stamp(t=None):
    return (t or now()).isoformat(timespec="seconds")


def wsl_path(p):
    """C:\\x\\y.md -> /mnt/c/x/y.md when running under WSL; anything else unchanged."""
    m = re.match(r"^([A-Za-z]):[\\/](.*)$", p or "")
    if m and os.path.isdir("/mnt/" + m.group(1).lower()):
        return "/mnt/%s/%s" % (m.group(1).lower(), m.group(2).replace("\\", "/"))
    return p


def err(*lines):
    for l in lines:
        print("x " + l, file=sys.stderr)


# ---------------------------------------------------------------- status lines
def read_status(cfg, path, anywhere=False):
    """-> (problem or None, state or None, raw line). Problem None = last non-empty line is a known status line.
    anywhere=True: the last status line in the log counts even when other lines follow it (`status`)."""
    if not path:
        return "no log path registered", None, ""
    if not os.path.isfile(path):
        return "log does not exist yet: %s" % path, None, ""
    with open(path, encoding="utf-8", errors="replace") as f:
        lines = [l.rstrip() for l in f if l.strip()]
    last = lines[-1] if lines else ""
    if anywhere:
        last = next((l for l in reversed(lines) if re.search(cfg["status"]["line_re"], l)), last)
    m = re.search(cfg["status"]["line_re"], last)
    if not m:
        return "last line is not a status line: %s" % (last[:80] or "(empty)"), None, last
    st = config.state_of(cfg, m.group("word"))
    if not st:
        return "unknown status word %r (add it to status.aliases)" % m.group("word"), None, last
    return None, st, last


# ---------------------------------------------------------------- input checks
def prompt_unusable(path):
    """-> why the prompt file cannot be used (missing, unreadable or empty), or ""."""
    if not os.path.isfile(path):
        return "prompt file not found: %s" % path
    try:
        with open(path, encoding="utf-8") as f:
            if not f.read().strip():
                return "prompt file is empty: %s" % path
    except (OSError, UnicodeDecodeError) as e:
        return "prompt file cannot be read (%s): %s" % (e, path)
    return ""


def drop_reserved(cfg, name):
    """A start with --name auto failed: give the reserved name back, so the next one is not skipped."""
    with registry.locked(cfg) as rows:
        rows[:] = [r for r in rows if not (r["name"] == name and r["state"] == "reserved")]


def check_inputs(cfg, a, tool):
    """Shared checks for start and run. -> (problems, prompt text, log path)."""
    bad = []
    pat = cfg["naming"].get("pattern")
    if not a.name or re.search(r"\s", a.name):
        bad.append("session name must be non-empty and contain no whitespace: %r" % a.name)
    elif pat and not re.search(pat, a.name):
        bad.append("session name does not match naming.pattern %s: %s" % (pat, a.name))
    suf = cfg["naming"].get("tool_suffix", {}).get(tool)
    if suf and not a.name.endswith("-" + suf):
        bad.append("name %s should end with -%s for tool %s" % (a.name, suf, tool))
    text = None
    if not os.path.isfile(a.prompt):
        bad.append("prompt file not found: %s" % a.prompt)
    else:
        try:
            with open(a.prompt, encoding="utf-8") as f:
                text = f.read()
        except UnicodeDecodeError as e:
            bad.append("prompt file is not UTF-8 (byte %d): %s" % (e.start, a.prompt))
        if text is not None and not text.strip():
            bad.append("prompt file is empty: %s" % a.prompt)
            text = None
    orig = text
    if text and a.name:
        text = text.replace("{name}", a.name)
    first = cfg["prompt"]["first_line"].format(name=a.name)
    if text:
        line1 = next(l for l in text.splitlines() if l.strip()).strip()
        if not line1.startswith(first):
            bad.append("prompt must start with %r, it starts with %r" % (first, line1[:60]))
    log = a.log.replace("{name}", a.name) if a.log and a.name else a.log
    if not log and text:
        found = [m.group(1) for m in re.finditer(cfg["prompt"]["log_re"], text)]
        found = [f for f in found if "*" not in f]
        named = [f for f in found if a.name in os.path.basename(f)]
        log = (named or found or [None])[-1]
    log = os.path.expanduser(wsl_path(log)) if log else None
    if text and not log:
        bad.append("no log path: pass --log or write it in the prompt (prompt.log_re)")
    if text:
        text = add_footer(cfg, text, a.name, log, bad)
        try:
            note = adapters.get(cfg, tool).prompt_note()
        except SystemExit:
            note = ""
        if note and note not in text:
            text = text.rstrip("\n") + "\n\n" + note + "\n"
    a.filled = text is not None and text != orig
    if not os.path.isdir(a.cwd):
        bad.append("working directory not found: %s" % a.cwd)
    if not a.force:
        r = registry.find(registry.load(cfg), a.name)
        if r and r["state"] not in ("closed", "reserved"):
            bad.append("%s is already registered (state %s); close it or pass --force" % (a.name, r["state"]))
    return bad, text, log


def add_footer(cfg, text, name, log, bad):
    """prompt.footer (file) and prompt.footer_text, appended unless the prompt already holds them
    or one of prompt.footer_skip_if."""
    pc = cfg["prompt"]
    parts = []
    if pc.get("footer"):
        fp = os.path.expanduser(wsl_path(pc["footer"]))
        try:
            with open(fp, encoding="utf-8") as fh:
                parts.append(fh.read())
        except (OSError, UnicodeDecodeError) as e:
            bad.append("prompt.footer: %s" % e)
    if pc.get("footer_text"):
        parts.append(pc["footer_text"])
    f = {"name": name or "", "log": log or ""}
    for part in parts:
        part = handover.fill(part, f).strip("\n")
        if not part.strip() or " ".join(part.split()) in " ".join(text.split()):
            continue
        if any(k and k in text for k in pc.get("footer_skip_if") or []):
            continue
        text = text.rstrip("\n") + "\n\n" + part + "\n"
    return text


def resolve_role(cfg, a):
    role = cfg["roles"].get(a.role) if a.role else None
    if a.role and role is None:
        return None, "unknown role %r (configured: %s)" % (a.role, ", ".join(cfg["roles"]))
    role = dict(role or {})
    for k in ("tool", "model", "effort"):
        if getattr(a, k, None):
            role[k] = getattr(a, k)
    if not role.get("tool"):
        return None, "give --role or --tool"
    return role, None


def project_dir(cfg, role=None):
    """The configured project directory: role "cwd", else start.cwd, else operator.cwd when the
    config file sets it (not the built-in "~"). -> path or None."""
    for d in ((role or {}).get("cwd"), cfg["start"].get("cwd")):
        if d:
            return os.path.abspath(os.path.expanduser(wsl_path(d)))
    op = cfg.get("operator", {}).get("cwd")
    if op and op != config.DEFAULTS["operator"]["cwd"]:
        return os.path.abspath(os.path.expanduser(wsl_path(op)))
    return None


def default_cwd(cfg, a, role=None):
    """--cwd not given: the project directory from the config; none configured -> the current
    directory, with a hint on stderr."""
    if getattr(a, "cwd", None):
        return
    d = project_dir(cfg, role or (cfg["roles"].get(a.role) if getattr(a, "role", None) else None))
    if d:
        a.cwd = d
        return
    a.cwd = "."
    print("note: no --cwd and no project directory configured (start.cwd / a role's cwd / operator.cwd): "
          "using the current directory %s" % os.getcwd(), file=sys.stderr)


def ask_in_window(cfg, window):
    """The line in `window` that matches start.ask_re (a first-run question such as "trust this
    folder"), or None."""
    pats = cfg["start"].get("ask_re") or []
    if not pats:
        return None
    cap = dispatch.run_tmux(cfg, ("capture-pane", "-p", "-t", window))
    if cap.returncode != 0:
        return None
    for line in cap.stdout.splitlines():
        if any(re.search(p, line) for p in pats):
            return line.strip()
    return None


def norm_paths(a, cfg=None):
    if cfg is not None:
        default_cwd(cfg, a)
    a.cwd = os.path.abspath(os.path.expanduser(wsl_path(a.cwd or ".")))
    a.prompt = os.path.abspath(os.path.expanduser(wsl_path(a.prompt)))


def clean_env_args(cfg):
    """`env -u X ...` arguments for variables configured in env_unset."""
    out = []
    for pat in cfg.get("env_unset", []):
        for k in os.environ:
            if k == pat or (pat.endswith("*") and k.startswith(pat[:-1])):
                out += ["-u", k]
    return out


# ---------------------------------------------------------------- tmux
def tmux(cfg, *args, check=False, env=None):
    """tmux with tmux.timeout seconds; a server that does not answer raises dispatch.TmuxHung."""
    r = dispatch.run_tmux(cfg, args, env=env)
    if check and r.returncode != 0:
        raise subprocess.CalledProcessError(r.returncode, r.args, r.stdout, r.stderr)
    return r


# who a session is: shepherd sets these for each session it starts, never passes them on.
# A tmux server started from the operator's shell would otherwise keep the operator's in its global
# environment and hand them to every window it opens later.
OWN_ENV = ("SHEPHERD_ROLE", "SHEPHERD_NAME")


def clean_env(cfg):
    """os.environ without the env_unset variables and without SHEPHERD_ROLE / SHEPHERD_NAME
    (for starting the tmux server itself)."""
    drop = set(clean_env_args(cfg)[1::2]) | set(OWN_ENV)
    return {k: v for k, v in os.environ.items() if k not in drop}


def own_env(name, role):
    """`env` words that set who the new session is, whatever the shell or tmux server had:
    SHEPHERD_NAME=name, SHEPHERD_ROLE=role (unset when it has no role)."""
    return (["SHEPHERD_ROLE=%s" % role] if role else ["-u", "SHEPHERD_ROLE"]) + ["SHEPHERD_NAME=%s" % name]


def scrub_server_env(cfg):
    """Drop SHEPHERD_ROLE / SHEPHERD_NAME from the tmux server's global environment (a server
    started by an older version, or by hand from the operator's shell, has them). Errors are ignored."""
    for k in OWN_ENV:
        try:
            tmux(cfg, "set-environment", "-g", "-u", k)
        except dispatch.TmuxHung:
            return


def session_identity(cfg, env=None):
    """-> "operator", "worker", or "" (a plain shell shepherd did not start).
    The operator is SHEPHERD_ROLE == operator.role AND SHEPHERD_NAME the name of an operator in the
    registry that is not closed / done / failed. SHEPHERD_ROLE == operator.role with no SHEPHERD_NAME
    is the operator too: an older `op` set only the role, and every session `start` / `resume`
    opens has its own SHEPHERD_NAME. Anything else carrying SHEPHERD_ROLE or SHEPHERD_NAME is a worker
    (also a worker that inherited the operator's role: its name is not the operator's)."""
    env = os.environ if env is None else env
    role, name = env.get("SHEPHERD_ROLE", ""), env.get("SHEPHERD_NAME", "")
    op_role = cfg["operator"]["role"]
    if role != op_role:
        return "worker" if (role or name) else ""
    if not name:
        return "operator"
    live = [r["name"] for r in registry.load(cfg)
            if r["role"] == op_role and r["state"] not in ("closed", "done", "failed")]
    return "operator" if name in live else "worker"


HOME_WINDOW = "shepherd"   # first window `up` makes when the operator is not in tmux


class BadName(ValueError):
    """A session name the configured tmux templates cannot be filled from."""


def tmux_names(cfg, name):
    d = now()
    fields = {"name": name, "mmdd": d.strftime("%m%d"), "date": d.strftime("%Y-%m-%d")}
    pat = cfg["naming"].get("pattern")
    m = re.search(pat, name) if pat else None
    win_fields = dict(fields, **{k: v for k, v in (m.groupdict() if m else {}).items() if v is not None})
    try:
        return cfg["tmux"]["session"].format(**fields), cfg["tmux"]["window"].format(**win_fields)
    except (KeyError, IndexError, ValueError) as e:
        why = ("does not match naming.pattern %s" % pat) if pat and not m else "gives no field %s" % e
        raise BadName("session name %s %s, needed by tmux.window %r / tmux.session %r"
                      % (name, why, cfg["tmux"]["window"], cfg["tmux"]["session"]))


def tmux_windows(cfg, session):
    r = tmux(cfg, "list-windows", "-t", session, "-F", "#{window_name}")
    return r.stdout.split() if r.returncode == 0 else []


# ---------------------------------------------------------------- start
def cmd_start(cfg, a):
    norm_paths(a, cfg)
    role, why = resolve_role(cfg, a)
    if why:
        err(why, "nothing started.")
        return 2
    auto = a.name == "auto" and not a.dry_run
    if a.name == "auto":
        why = prompt_unusable(a.prompt)
        if why:
            err(why, "nothing started, no name reserved.")
            return 2
        try:
            if a.dry_run:
                a.name = naming.next_name(cfg, registry.load(cfg), a.line, a.card, a.desc, role["tool"])
            else:
                a.name = naming.reserve(cfg, a.line, a.card, a.desc, role["tool"], a.role, stamp())
        except naming.MakeNameError as e:
            err(str(e), "nothing started.")
            return 2
        print("name: %s" % a.name)
    try:
        ad = adapters.get(cfg, role["tool"])
    except SystemExit as e:
        err(str(e), "nothing started.")
        return 2
    bad, text, log = check_inputs(cfg, a, role["tool"])
    cap = int((cfg.get("limits") or {}).get("max_live") or 0)
    if cap and not bad:
        live = [r for r in registry.load(cfg) if r["state"] in LIVE and r["role"] != cfg["operator"]["role"]
                and r["name"] != a.name]
        if len(live) >= cap:
            bad.append("limits.max_live is %d and %d sessions are live (%s); close one first"
                       % (cap, len(live), ", ".join(r["name"] for r in live)))
    sess = win = None
    if not bad:
        try:
            sess, win = tmux_names(cfg, a.name)
        except BadName as e:
            bad.append(str(e))
    if not bad and win in tmux_windows(cfg, sess):
        bad.append("tmux window %s:%s already exists" % (sess, win))
    if not bad and log:
        others = [r["name"] for r in registry.load(cfg) if r["state"] in LIVE and r["name"] != a.name
                  and r["log_path"] and os.path.abspath(r["log_path"]) == os.path.abspath(log)]
        if others:
            print("warning: log %s is also the log of live session(s) %s; one log per session is safer. "
                  "The inbox now counts a line in it for %s only when it carries %s"
                  % (log, ", ".join(others), a.name, " or ".join(dispatch.short_ids(cfg, a.name))), file=sys.stderr)
    if not bad:
        try:
            env, argv = ad.interactive(a.name, role.get("model"), role.get("effort"), text)
            argv = with_rc(ad, argv, a.name, session_rc(cfg, a.role, role))
        except NotImplementedError as e:
            bad.append(str(e))
    if bad:
        if auto:
            drop_reserved(cfg, a.name)
        err(*bad)
        err("nothing started.")
        return 2
    prefix = [x.format(name=a.name) for x in cfg.get("launcher_prefix", [])]
    env = dict(env, **(getattr(a, "extra_env", None) or {}))
    for k in OWN_ENV:
        env.pop(k, None)
    envs = ["%s=%s" % kv for kv in env.items()] + own_env(a.name, a.role or "")
    full = ["env"] + clean_env_args(cfg) + envs + prefix + argv
    shell = " ".join(shlex.quote(x) for x in full)
    if cfg["tmux"].get("keep_window", True):
        shell += '; echo; echo "[%s exited: $?]"; exec "${SHELL:-sh}"' % a.name
    first = cfg["prompt"]["first_line"].format(name=a.name)
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if a.dry_run:
        print("ok: %s · role %s · %s %s %s · window %s:%s · log %s · sha256 %s"
              % (a.name, a.role or "-", role["tool"], role.get("model") or "", role.get("effort") or "",
                 sess, win, log, sha))
        print("command: " + " ".join(shlex.quote(x) for x in prefix + argv[:-1]) + " <prompt>")
        a.name_out = a.name
        return 0
    if getattr(a, "filled", False):
        # {name} filled in or the footer added: keep the prompt that was really sent
        pdir = os.path.join(cfg["state_dir"], "prompts")
        os.makedirs(pdir, exist_ok=True)
        a.prompt = os.path.join(pdir, "%s.prompt.md" % a.name)
        with open(a.prompt, "w", encoding="utf-8") as fh:
            fh.write(text)
    with registry.locked(cfg) as rows:
        row = {"name": a.name, "role": a.role or "", "tool": role["tool"], "model": role.get("model", ""),
               "effort": role.get("effort", ""), "window": "%s:%s" % (sess, win), "native_id": "",
               "cwd": a.cwd, "prompt_path": a.prompt, "prompt_sha256": sha, "log_path": log or "",
               "state": "starting", "started": stamp(), "ended": "", "note": ""}
        held = registry.find(rows, a.name)
        if held and held["state"] == "reserved":
            held.update(row)
        else:
            rows.append(row)
    since = time.time()
    if tmux(cfg, "has-session", "-t", sess).returncode != 0:
        r = tmux(cfg, "new-session", "-d", "-s", sess, "-n", win, "-c", a.cwd, shell, env=clean_env(cfg))
    else:
        r = tmux(cfg, "new-window", "-d", "-t", sess + ":", "-n", win, "-c", a.cwd, shell)
    if r.returncode != 0:
        registry.update(cfg, a.name, state="failed", ended=stamp(), note="tmux: " + r.stderr.strip()[:200])
        err("tmux failed: " + r.stderr.strip())
        return 1
    print("started %s in %s:%s; looking for its session file ..." % (a.name, sess, win))
    a.name_out = a.name
    known = {r["native_id"] for r in registry.load(cfg) if r["native_id"]}
    found, deadline = None, time.time() + a.wait
    while True:
        found = new_session(ad, a.cwd, first, since, known)
        if found and found.get("model"):
            break
        asked = None if found else ask_in_window(cfg, "%s:%s" % (sess, win))
        if asked:
            want = project_dir(cfg, role) or a.cwd
            msg = handover.fill(cfg["start"].get("ask_msg") or "the window is asking whether to trust {dir}",
                                {"dir": a.cwd, "cwd": want})
            registry.update(cfg, a.name, state="unverified", note="window asks: %s" % asked[:120])
            err(msg, "window %s:%s says: %s (nothing was answered)" % (sess, win, asked[:160]))
            return 4
        if time.time() >= deadline:
            break
        time.sleep(cfg["start"]["poll_seconds"])
    if not found:
        registry.update(cfg, a.name, state="unverified",
                        note="first line %r not seen in %s session files within %ds" % (first, role["tool"], a.wait))
        err("not verified: no %s session whose first message starts with %r (waited %ds)" % (role["tool"], first, a.wait),
            "it may still be starting; check the window, then `shepherd status %s`." % a.name)
        return 3
    note, code = "verified", 0
    if not found.get("model"):
        note, code = "id found; model not seen yet", 3
    elif not ad.model_matches(role.get("model"), found["model"]):
        note, code = "model mismatch: wanted %s, saw %s" % (role.get("model"), found["model"]), 3
    registry.update(cfg, a.name, native_id=found["id"], state="running" if code == 0 else "unverified",
                    model=found.get("model") or role.get("model", ""), note=note)
    name_in_tool(ad, a.cwd, found["id"], a.name)
    print("%s · id %s · model %s · %s" % (a.name, found["id"], found.get("model") or "?", note))
    if code:
        err(note)
    else:
        print(handover.fill(cfg["start"].get("started_msg") or "started {name} (card {card})",
                            {"name": a.name, "card": card_of(cfg, a)}))
    return code


def name_in_tool(ad, cwd, sid, name):
    """The session's name in the tool's own session list = its shepherd name; a failure is only said."""
    why = ad.name_session(cwd, sid, name)
    if why:
        print("warning: %s is not named so in %s's own session list: %s" % (name, ad.name, why), file=sys.stderr)


def new_session(ad, cwd, first, since, known):
    """find_session, but never one that is registered already: a session closed a moment ago and started
    again under its name leaves a file with the same first line, still fresh."""
    hit = ad.find_session(cwd, first, since)
    if not hit or hit["id"] not in known:
        return hit
    return next((h for h in ad.find_sessions(cwd, first, since) if h["id"] not in known
                 and os.path.abspath(h.get("directory") or cwd) == os.path.abspath(cwd)), None)


def card_of(cfg, a):
    """The card as the name spells it (naming.pattern group "card"), else --card, else "-";
    with start.card_format (e.g. "{line}-{num}") spelled that way."""
    pat = cfg["naming"].get("pattern")
    m = re.search(pat, a.name) if pat else None
    fmt = cfg["start"].get("card_format") or "{card}"
    if fmt == "{card}":
        return (m.groupdict().get("card") if m else None) or getattr(a, "card", None) or "-"
    raw = getattr(a, "card", None) or (m.groupdict().get("card") if m else None)
    if not raw:
        return "-"
    num = "".join(re.findall(r"\d+", raw))
    lead = re.match(r"^\D*", raw).group(0).rstrip("-_")
    line = getattr(a, "line", None) or (m.groupdict().get("line") if m and "line" in m.groupdict() else None) or lead
    if fmt != "{card}" and (not num or not line):
        return raw
    return fmt.format(card=raw, num=num, line=line)


# ---------------------------------------------------------------- status / ls
def cmd_status(cfg, a):
    out = []
    with registry.locked(cfg) as rows:
        for r in rows:
            if a.names and r["name"] not in a.names:
                continue
            if not a.names and r["state"] in ("closed", "failed", "released"):
                continue
            why, st, raw = read_status(cfg, r["log_path"], anywhere=True)
            if not r["native_id"] and r["state"] in ("starting", "unverified"):
                sid = backfill_id(cfg, r)
                if sid:
                    r["native_id"] = sid
                    if not st:
                        r["state"] = "running"
            if st and st != r["state"]:
                r["state"] = st
                if st == "closed" and not r["ended"]:
                    r["ended"] = stamp()
                if st == "done":
                    r["note"] = "done by the log's last line"
            shown = r["state"]
            if r["state"] == "done" and dispatch.window_alive(cfg, r["window"]):
                shown = "done · window open"
            out.append((r["name"], shown, why or "", raw, dict(r)))
    role = cfg["operator"]["role"]
    for name, st, why, raw, r in out:
        line = "%-40s %-10s" % (name, st)
        if why:
            line += "  (%s)" % why
        elif a.verbose:
            line += "  " + raw
        if r.get("role") != role and r["state"] not in dispatch.NOT_CHECKED and r.get("log_path"):
            lag = dispatch.reply_after_log_text(cfg, r, dispatch.reply_after_log(cfg, r))
            if lag:
                line += "  · " + lag
        print(line)
    return 0


def backfill_id(cfg, r):
    """Native id of a row started without one (e.g. by `op`, which execs the agent), found the way start does."""
    try:
        ad = adapters.get(cfg, r["tool"])
    except SystemExit:
        return ""
    since = epoch(r["started"])
    hit = ad.find_session(r["cwd"], cfg["prompt"]["first_line"].format(name=r["name"]), since) if since else None
    return (hit or {}).get("id") or ""


SHORT = ["name", "role", "tool", "model", "window", "native_id", "state", "started", "note"]


def cmd_ls(cfg, a):
    rows = registry.load(cfg)
    ghosts = set() if a.tsv else stop.closed_but_running(cfg, rows)     # listed also without --all
    if not a.all:
        rows = [r for r in rows if r["state"] not in ("closed", "failed", "released") or r["name"] in ghosts]
    rows = [dict(r, state=r["state"] + " · STILL RUNNING") if r["name"] in ghosts
            and r["state"] in ("closed", "failed", "released") else r for r in rows]
    if a.tsv:
        print("\t".join(registry.FIELDS))
        for r in rows:
            print("\t".join(r[k] for k in registry.FIELDS))
        return 0
    cols = registry.FIELDS if a.long else SHORT
    if a.md:
        print("| " + " | ".join(cols) + " |")
        print("|" + "---|" * len(cols))
        for r in rows:
            print("| " + " | ".join(r[k].replace("|", "\\|") for k in cols) + " |")
        return 0
    if not rows:
        print("(no sessions)")
        return 0
    rows = [dict(r, state="done · window open") if r["state"] == "done" and dispatch.window_alive(cfg, r["window"])
            else r for r in rows]
    w = {k: min(40, max(len(k), *(len(r[k]) for r in rows))) for k in cols}
    print("  ".join(k.ljust(w[k]) for k in cols))
    for r in rows:
        print("  ".join(r[k][:w[k]].ljust(w[k]) for k in cols))
    if ghosts:
        print("· closed, but the turn still runs without its window: %s (shepherd close NAME --force stops it)"
              % " · ".join(sorted(ghosts)))
    role = cfg["operator"]["role"]
    for r in rows:
        if r["name"] not in ghosts and r.get("role") != role and r["state"] not in dispatch.NOT_CHECKED \
                and r.get("log_path"):
            other = dispatch.other_log_text(cfg, r, dispatch.reply_after_log(cfg, r))
            if other:
                print("· " + other)
    return 0


# ---------------------------------------------------------------- close / eod
def cmd_close(cfg, a):
    r = registry.find(registry.load(cfg), a.name)
    if not r:
        err("not registered: %s" % a.name)
        return 2
    lag = dispatch.reply_after_log(cfg, r) if r["state"] not in dispatch.NOT_CHECKED else None
    if lag and lag["state"] == "late" and not a.force:
        err(handover.fill(cfg["inbox"].get("close_refused_msg") or
                          "{item}: what it said after that may be missing from its log; ask it to add it, "
                          "then close (or close --force)", {"item": dispatch.reply_after_log_text(cfg, r, lag)}),
            "not closed.")
        return 3
    if lag and lag["state"] == "unknown":
        print(dispatch.reply_after_log_text(cfg, r, lag) + "; not checked")
    msg = ended = ""
    if not a.keep_window:           # before the window goes: two tools are stopped by a key in it
        if not r["native_id"]:
            r = dict(r, native_id=backfill_id(cfg, r))
        ended, said = stop.stop(cfg, r, a.force)
    if r["window"] and ":" in r["window"] and not a.keep_window:
        s, w = r["window"].split(":", 1)
        if w in tmux_windows(cfg, s):
            k = tmux(cfg, "kill-window", "-t", r["window"])
            msg = "window closed" if k.returncode == 0 else "window not closed: " + k.stderr.strip()
        if ended == "stopped" and stop.closed_but_running(cfg, [dict(r, state="closed")]):
            ended, said = "running", "NOT STOPPED, the session runs again: %s" % r["native_id"]
    if r["tool"] == "opencode" and r.get("native_id"):
        try:
            n = adapters.get(cfg, "opencode").close_tab(r["native_id"], os.path.join(cfg["state_dir"], "tab-backups"))
        except (SystemExit, Exception) as e:      # the tab bar must never stop a close
            n, msg = None, (msg + " · " if msg else "") + "opencode tab not closed: %s" % e
        if n:
            msg = (msg + " · " if msg else "") + "opencode tab closed (old tabs.json in %s)" % os.path.join(
                cfg["state_dir"], "tab-backups")
    bad = ended in ("running", "unknown")
    if not a.keep_window and said:
        msg = (msg + " · " if msg else "") + said
    registry.update(cfg, a.name, state="closed", ended=stamp(), native_id=r["native_id"],
                    note=(r["note"] + "; " if r["note"] else "") + (a.note or "closed") + ("; not stopped" if bad else ""))
    print("%s closed%s" % (a.name, " · " + msg if msg else ""))
    return 3 if bad else 0


def loose_loops(cfg):
    pats = [re.compile(p) for p in cfg["eod"]["loop_patterns"]]
    me = {os.getpid(), os.getppid()}
    try:
        ps = subprocess.run(["ps", "-eo", "pid=,etimes=,args="], stdout=subprocess.PIPE,
                            universal_newlines=True).stdout
    except OSError:
        return []
    out = []
    for line in ps.splitlines():
        parts = line.split(None, 2)
        if len(parts) < 3 or int(parts[0]) in me:
            continue
        if any(p.search(parts[2]) for p in pats):
            out.append((parts[0], parts[1], parts[2][:120]))
    return out


def cmd_eod(cfg, a):
    rows = registry.load(cfg)
    live = [r for r in rows if r["state"] in LIVE]
    registered = {r["window"] for r in rows if r["state"] in LIVE}
    sessions = sorted({r["window"].split(":", 1)[0] for r in rows if ":" in r["window"]})
    stray = ["%s:%s" % (s, w) for s in sessions for w in tmux_windows(cfg, s)
             if "%s:%s" % (s, w) not in registered and w not in a.ignore_window and w != HOME_WINDOW]
    loops = loose_loops(cfg)
    open_work = [r for r in rows if r["state"] in LIVE and r["state"] != "done"]
    h = (lambda t: print("\n## " + t)) if a.md else (lambda t: print("\n== " + t))
    h("live sessions (%d)" % len(live))
    for r in live:
        print("- %s · %s · %s · %s" % (r["name"], r["state"], r["window"], r["note"]))
    h("tmux windows not in the registry (%d)" % len(stray))
    for w in stray:
        print("- " + w)
    h("background loops / waits (%d) — nobody registered these; stop or keep on purpose" % len(loops))
    for pid, secs, args in loops:
        print("- pid %s · %s min · %s" % (pid, int(secs) // 60, args))
    h("not delivered yet (%d)" % len(open_work))
    for r in open_work:
        print("- %s · %s · log %s" % (r["name"], r["state"], r["log_path"]))
    if getattr(a, "handover", False):
        return eod_handover(cfg, a)
    return 0


HANDED_OVER = "handed-over"   # written into the note by `eod --handover` (and `op` after a resumed hand-over)


def handed_over(r):
    """The registry says this operator handed over (eod --handover marked it). A log line alone is not enough."""
    return bool(r) and HANDED_OVER in (r.get("note") or "")


def current_operator(cfg, rows):
    ops = [r for r in rows if r["role"] == cfg["operator"]["role"]]
    return ops[-1] if ops else None


def eod_handover(cfg, a):
    """Walk the operator's hand-over checklist; do what can be done here, stop at the first gap."""
    dry = a.dry_run
    h = (lambda t: print("\n## " + t)) if a.md else (lambda t: print("\n== " + t))
    h("hand-over%s" % (" (dry run: nothing written)" if dry else ""))
    if not dry:
        cmd_status(cfg, argparse.Namespace(names=[], verbose=False))
    rows = registry.load(cfg)
    me = current_operator(cfg, rows)
    if not me:
        err("no operator registered; nothing to hand over")
        return 2
    f = operator_fields(cfg, seq=next_seq(cfg, rows))
    hdir = f["handover_dir"]
    checklist = handover.checklist_path(cfg)
    print("operator: %s · log %s" % (me["name"], me["log_path"]))
    print("checklist: %s%s" % (checklist, "" if os.path.isfile(checklist) else "  (missing)"))
    left = dispatch.unread(cfg)
    if left:
        print("STOP 0 " + dispatch.unread_banner(cfg))
        print(dispatch.format_unread(cfg, left))
        return 3
    stop = []

    def step(n, ok, text, fix=None):
        print("%s %s %s" % ("ok  " if ok else "STOP", n, text))
        if not ok:
            stop.append("%s %s" % (n, fix or text))
        return ok
    # 1: executor sessions still live
    others = [r for r in rows if r["state"] in LIVE and r["role"] != me["role"]]
    print("1   sessions still live (%d): close the delivered ones (`shepherd close N`), keep the rest on purpose"
          % len(others))
    for r in others:
        print("    - %s · %s · %s" % (r["name"], r["state"], r["log_path"]))
    print("2   register: project tables / numbering tables / today's lessons -> see the checklist (manual)")
    # 3: archive draft
    old = handover.archive_draft(rows, LIVE)
    draft = os.path.join(hdir, "archive-draft-%s.tsv" % f["date"])
    if old and not dry:
        os.makedirs(hdir, exist_ok=True)
        with open(draft, "w", encoding="utf-8") as fh:
            fh.write("\t".join(registry.FIELDS) + "\n")
            for r in old:
                fh.write("\t".join(r[k] for k in registry.FIELDS) + "\n")
    print("3   archive draft: %d registry rows closed and untouched for 2 days%s; project tables per the checklist"
          % (len(old), (" -> " + draft) if old and not dry else ""))
    print("4   commit the named files (manual)")
    # 5: hand-over page written today
    midnight = now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
    page = handover.newest_page(cfg, hdir, since=midnight) if os.path.isdir(hdir) else None
    step("5", bool(page), "hand-over page today: %s" % (page or "none in %s" % hdir),
         "write the hand-over page (done / open and who waits / first things next / lessons; tmux session first)")
    # 6: next launch prompt from the template
    tpl = cfg["operator"].get("prompt_template")
    launch = None
    if not tpl:
        step("6", False, "operator.prompt_template is not set", "set operator.prompt_template in the config")
    elif not os.path.isfile(os.path.expanduser(tpl)):
        step("6", False, "prompt template not found: %s" % tpl)
    else:
        vals = {"prev": me["name"], "prev_id": me["native_id"] or "?", "prev_log": me["log_path"],
                "handover": page or "?", "checklist": checklist, "handover_dir": hdir}
        launch = os.path.expanduser(handover.fill(cfg["operator"].get("launch_file") or "", vals))
        with open(os.path.expanduser(tpl), encoding="utf-8") as fh:
            text = handover.fill(fh.read(), {k: v for k, v in vals.items() if k in handover.HANDOVER_KEYS})
        if not dry:
            os.makedirs(os.path.dirname(launch), exist_ok=True)
            with open(launch, "w", encoding="utf-8") as fh:
                fh.write(text)
            if cfg.get("_path") and cfg["operator"].get("prompt_file") != launch:
                b = handover.backup_config(cfg["_path"])
                handover.set_prompt_file(cfg["_path"], launch)
                print("    config backed up to %s" % b)
        step("6", True, "next launch prompt %s %s; operator.prompt_file -> it"
             % ("would be written to" if dry else "written:", launch))
    # self-check
    if launch and not dry:
        cfg2 = config.load(cfg.get("_path"))
        step("6a", os.path.isfile(launch), "launch prompt exists")
        step("6b", os.path.expanduser(cfg2["operator"].get("prompt_file") or "") == launch,
             "config operator.prompt_file points to it")
    print("6c  `shepherd op` will then start: %s (new)" % f["name"])
    # 7: the registry mark. `op` starts the next operator only on this mark (HANDED_OVER in the note),
    # never on a log line, so the hand-over status line is written after this step, not before.
    words = cfg["operator"].get("handover_words") or ["handed over"]
    if stop:
        step("7", False, "registry mark handed-over", "fix the steps above, then run this again")
        print("\nnot handed over yet; missing:")
        for s1 in stop:
            print("- " + s1)
        return 3
    if not dry and not handed_over(me):
        registry.update(cfg, me["name"], state="done", ended=me["ended"] or stamp(),
                        note=(me["note"] + "; " if me["note"] else "") + HANDED_OVER + " " + stamp())
    step("7", True, "registry %s %s handed-over (`shepherd op` starts the next operator on this mark only)"
         % ("would mark" if dry else "marks", me["name"]))
    if not handover.log_handed_over(cfg, me["log_path"], read_status):
        print("8   last: append the status line with %r to %s" % (words[0], me["log_path"]))
    print("\nhanded over." if not dry else "\nall checks pass (dry run).")
    return 0


# ---------------------------------------------------------------- resume
def epoch(iso):
    try:
        return datetime.datetime.fromisoformat(iso).timestamp()
    except (TypeError, ValueError):
        return None


def cmd_resume(cfg, a):
    """Reopen registered sessions by native id, each in a new tmux window in its own cwd."""
    rows = registry.load(cfg)
    if getattr(a, "from_file", None):
        try:
            with open(a.from_file, encoding="utf-8") as fh:
                a.names = list(a.names) + [l.split("#", 1)[0].strip() for l in fh
                                           if l.split("#", 1)[0].strip()]
        except OSError as e:
            err("--from-file: %s" % e, "nothing resumed.")
            return 2
    send_body = None
    if getattr(a, "send", None):
        try:
            with open(a.send, encoding="utf-8") as fh:
                send_body = fh.read()
        except OSError as e:
            err("--send: %s" % e, "nothing resumed.")
            return 2
    if a.all_live == bool(a.names):
        err("give session names or --all-live (not both)")
        return 2
    if a.all_live:
        targets = [r for r in rows if r["state"] in LIVE]
    else:
        targets, missing = [], []
        for n in a.names:
            r = registry.find(rows, n)
            (targets.append(r) if r else missing.append(n))
        if missing:
            err("not registered: " + ", ".join(missing), "nothing resumed.")
            return 2
    if not targets:
        print("(nothing to resume)")
        return 0
    rc = cfg["resume"]
    gap = rc["gap_seconds"] if a.gap is None else a.gap
    batch = a.max or rc.get("max_batch") or 0
    par = max(1, int((a.parallel if getattr(a, "parallel", None) else rc.get("parallel")) or 1))
    plan, skipped, cannot = [], [], []      # skipped: not now (window open); cannot: no way to resume
    for r in targets:
        try:
            ad = adapters.get(cfg, r["tool"])
        except SystemExit as e:
            cannot.append((r, str(e), ""))
            continue
        if not r.get("cwd"):
            # a row with no cwd (imported, or older): the configured project directory, never ours
            r = dict(r, cwd=project_dir(cfg, cfg["roles"].get(r.get("role") or "")) or os.getcwd())
        sid = r["native_id"]
        if not sid:
            # no id recorded (start was not verified): look again, the same way start does; never guess
            hit = find_native(cfg, ad, r)
            if hit:
                sid = hit["id"]
                if not a.dry_run:          # a rehearsal never writes the registry
                    registry.update(cfg, r["name"], native_id=sid,
                                    note=(r["note"] + "; " if r["note"] else "") + "native id found at resume " + stamp())
            else:
                cannot.append((r, "no native id registered, none found", look_hint(cfg, ad, r)))
                continue
        if ad.session_exists(r["cwd"], sid) is False:
            cannot.append((r, "session %s not found in %s's store" % (sid, r["tool"]), look_hint(cfg, ad, r)))
            continue
        if not os.path.isdir(r["cwd"]):
            cannot.append((r, "working directory not found: %s" % r["cwd"], ""))
            continue
        if ":" in r["window"] and not a.force:
            s0, w0 = r["window"].split(":", 1)
            if w0 in tmux_windows(cfg, s0):
                skipped.append((r["name"], "window %s is still open (pass --force to open another)" % r["window"]))
                continue
        try:
            env, argv = ad.resume_interactive(r["name"], r["model"], r["effort"], sid)
            argv = with_rc(ad, argv, r["name"], session_rc(cfg, r["role"]))
        except NotImplementedError as e:
            cannot.append((r, str(e), ""))
            continue
        plan.append((r, sid, env, argv))
    if cannot:
        print_cannot(cfg, cannot)
    later = plan[batch:] if batch else []
    plan = plan[:batch] if batch else plan
    if a.dry_run:
        for r, sid, env, argv in plan:
            sess, win = tmux_names(cfg, r["name"])
            print("would resume %s · %s · id %s · cwd %s · window %s:%s" % (r["name"], r["tool"], sid, r["cwd"], sess, win))
            print("command: " + resume_shell(cfg, r, env, argv))
        if plan:
            print("in waves of %d, %gs apart%s" % (par, gap, "; memory gate first: " + " ".join(gate_argv(cfg, len(plan)))
                                                    if gate_argv(cfg, len(plan)) else ""))
        return 0
    if plan:
        why = memory_gate(cfg, len(plan))
        if why:
            err(why, "nothing resumed.")
            return 5
    done, code, table = [], 0, []
    for w0 in range(0, len(plan), par):
        wave, opened = plan[w0:w0 + par], []
        for i, (r, sid, env, argv) in enumerate(wave):
            sess, win = tmux_names(cfg, r["name"])
            if win in tmux_windows(cfg, sess):
                win = "%s-r%s" % (win, now().strftime("%H%M%S"))
            if (i or w0) and gap:
                time.sleep(gap)
            # its log is read up to here: the status lines from before the resume are not new
            dispatch.mark_log_read(cfg, r["name"], r["log_path"])
            shell = resume_shell(cfg, r, env, argv)
            if tmux(cfg, "has-session", "-t", sess).returncode != 0:
                t = tmux(cfg, "new-session", "-d", "-s", sess, "-n", win, "-c", r["cwd"], shell, env=clean_env(cfg))
            else:
                t = tmux(cfg, "new-window", "-d", "-t", sess + ":", "-n", win, "-c", r["cwd"], shell)
            if t.returncode != 0:
                table.append((r["name"], False, "", "tmux failed: " + t.stderr.strip()[:100]))
                code = 1
                continue
            opened.append((r, sid, "%s:%s" % (sess, win)))
        for r, sid, window, ok, why in verify_opened(cfg, opened):
            if ok is False:
                table.append((r["name"], False, window, why))
                code = 1
                continue
            if ok == BOX:
                # the window is open but waits for an answer: keep its window in the registry, never say
                # resumed, send nothing
                stopped = handover.fill(cfg["resume"]["summary_box"].get("stopped_msg") or
                                        "stopped at the 'resume from summary' choice box ({why})",
                                        {"why": why, "window": window})
                registry.update(cfg, r["name"], window=window,
                                note=(r["note"] + "; " if r["note"] else "") + "resume stopped at the choice box " + stamp())
                err("%s not resumed: %s" % (r["name"], stopped))
                if send_body is not None:
                    err("%s: nothing sent (--send waits for the input box)" % r["name"])
                table.append((r["name"], False, window, stopped))
                if code == 0:
                    code = 3
                continue
            state = r["state"] if r["state"] in ("running", "waiting", "stuck") else "running"
            registry.update(cfg, r["name"], window=window, state=state, ended="",
                            note=(r["note"] + "; " if r["note"] else "") + "resumed " + stamp())
            done.append((r, window))
            detail = "ready" if ok else why
            settled = bool(ok)
            res = None
            if send_body is not None:
                # box not recognised in time (some tools draw it late or in a shape not recognised):
                # deliver the same way `shepherd send` does; it refuses typed text and checks the
                # transcript, so a message is never silently lost or left for a human
                res = dispatch.send(cfg, r["name"], send_body, src_path=a.send)
                settled = res.ok
                if not ok and res.ok:
                    detail = "delivered (%s; %s)" % (why.replace("opened; ", ""), "sent as `shepherd send` does")
                detail += " · send " + str(res)
            if ok and why:
                detail = "ready; " + why
            print("resumed %s · id %s · %s%s" % (r["name"], sid, window,
                                                 (" · " + why if why else "") if ok else " · " + detail.split(" · send ")[0]),
                  flush=True)
            if res is not None:
                print("send %s · %s" % (r["name"], res), flush=True)
            if not settled and code == 0:
                code = 3
            table.append((r["name"], True, window, detail))
    if a.nudge and done:
        time.sleep(cfg["resume"]["nudge_wait"] if a.nudge_wait is None else a.nudge_wait)
        for r, win in done:
            det, why = dispatch.await_box(cfg, dict(r, window=win))
            if why:
                print("nudge %s · not sent: %s" % (r["name"], why))
                code = code or 3
                continue
            text = (a.nudge_text or cfg["resume"]["nudge"]).format(name=r["name"], log=r["log_path"] or "(no log)")
            ok = tmux(cfg, "send-keys", "-t", win, "-l", text).returncode == 0 \
                and tmux(cfg, "send-keys", "-t", win, "Enter").returncode == 0
            print("nudge %s · %s" % (r["name"], "sent (check it arrived: shepherd status / the window)" if ok else "tmux send-keys failed"))
            if not ok:
                code = 1
    for n, why in skipped:
        err("%s not resumed: %s" % (n, why))
        table.append((n, False, "", why))
    for r, *_ in later:
        err("%s not resumed: over resume.max_batch %d this call; run again after these have settled" % (r["name"], batch))
        table.append((r["name"], False, "", "over --max %d" % batch))
    for r, why, _ in cannot:
        table.append((r["name"], False, "", why))
    if len(table) > 1:
        print_resume_table(cfg, table)
    if cannot and code != 1:
        code = 4
    elif (skipped or later) and code == 0:
        code = 3
    return code


def resume_shell(cfg, r, env, argv):
    prefix = [x.format(name=r["name"]) for x in cfg.get("launcher_prefix", [])]
    env = {k: v for k, v in env.items() if k not in OWN_ENV}
    full = (["env"] + clean_env_args(cfg) + ["%s=%s" % kv for kv in env.items()]
            + own_env(r["name"], r.get("role") or "") + prefix + argv)
    shell = " ".join(shlex.quote(x) for x in full)
    if cfg["tmux"].get("keep_window", True):
        shell += '; echo; echo "[%s exited: $?]"; exec "${SHELL:-sh}"' % r["name"]
    return shell


def gate_argv(cfg, n):
    """resume.gate_cmd for n sessions ({n}, {mem}: n x resume.mem_per_session in MB) or []."""
    g = cfg["resume"].get("gate_cmd") or []
    per = str(cfg["resume"].get("mem_per_session") or "1G").strip().upper()
    m = re.match(r"^([\d.]+)\s*([KMG]?)", per)
    mb = float(m.group(1)) * {"K": 1 / 1024, "M": 1, "G": 1024, "": 1 / 1048576}[m.group(2)] if m else 1024
    return [x.format(n=n, mem="%dM" % max(1, round(mb * n))) for x in g]


def memory_gate(cfg, n):
    """Run resume.gate_cmd once before a batch (e.g. a dingo-pack admission). -> "" or why not."""
    argv = gate_argv(cfg, n)
    if not argv:
        return ""
    try:
        p = subprocess.run(argv, capture_output=True, text=True, timeout=cfg["resume"].get("gate_timeout", 300))
    except (OSError, subprocess.SubprocessError) as e:
        return "memory gate %s failed: %s" % (argv[0], e)
    if p.returncode != 0:
        tail = [l for l in (p.stderr + p.stdout).splitlines() if l.strip()][-1:]
        return "memory gate said no for %d session(s) (exit %d%s)" % (n, p.returncode, ": " + tail[0] if tail else "")
    return ""


BOX = "box"     # verify_opened: the window stopped at the resume choice box


def verify_opened(cfg, opened):
    """Wait (resume.verify_seconds) until each new window shows its tool's input box. -> rows
    (r, sid, window, True ready / None opened but not seen ready / False window gone / BOX stopped at
    the "resume from summary" choice box, why). The choice box is answered with resume.summary_box.choose
    (at most twice per window, the second time only if the box is still there after a few seconds)."""
    wait = float(cfg["resume"].get("verify_seconds", 60) or 0)
    left = {w: (r, sid) for r, sid, w in opened}
    res, picked = {}, {}            # picked: window -> [option text, tries, time of the last try]
    deadline = time.time() + wait
    while left:
        for w in list(left):
            alive = dispatch.window_alive(cfg, w)
            # input box first, then the choice box: the choice box's marked line also reads as an input
            # box, so a box drawn between the two looks is still caught by the second
            ready = alive and (not cfg["send"].get("input_re") or dispatch.box_seen(cfg, w, left[w][0]["tool"]))
            box = dispatch.resume_choice(cfg, w) if alive else None
            if not alive:
                res[w] = (False, "window exited right after the resume (look: tmux capture-pane -p -t %s)" % w)
            elif box is not None:
                p = picked.get(w)
                if p and (p[1] >= 2 or time.time() - p[2] < 3):
                    continue                    # keys sent: give the screen time to move on
                text, why = dispatch.answer_resume_choice(cfg, w, box)
                if text is None:
                    res[w] = (BOX, why)
                else:
                    picked[w] = [text, (p[1] if p else 0) + 1, time.time()]
                    continue
            elif ready:
                res[w] = (True, "picked %r in the resume choice box" % picked[w][0] if w in picked else "")
            else:
                continue
            del left[w]
        if not left or time.time() >= deadline:
            break
        time.sleep(min(1.0, max(0.05, wait / 20)))
    for w in left:
        if w in picked and dispatch.resume_choice(cfg, w) is not None:
            res[w] = (BOX, "picked %r, the box is still there after %gs" % (picked[w][0], wait))
        else:
            res[w] = (None, "opened; input box not recognised within %gs (window is open)" % wait)
    return [(r, sid, w) + res[w] for r, sid, w in opened]


def print_resume_table(cfg, table):
    hd = cfg["resume"].get("table_words") or ["resumed", "not resumed"]
    print("== resume ==", flush=True)
    for name, ok, win, why in table:
        print("  %s · %s%s%s" % (name, hd[0] if ok else hd[1], (" · " + win) if win else "", (" · " + why) if why else ""),
              flush=True)


def first_lines(cfg, name):
    """The configured first line for name, then its shorter form up to the name ("You are {name}")."""
    tpl = cfg["prompt"]["first_line"]
    out = [tpl.format(name=name)]
    short = tpl.split("{name}")[0] + name if "{name}" in tpl else ""
    if short and short not in out:
        out.append(short)
    return out


def find_native(cfg, ad, r, every=False):
    """The tool session of registry row r, found by its first line (since it was registered; the
    shorter first line as a fallback). -> the newest hit {"id", "model", ...} or None; every=True: all hits."""
    since = epoch(r["started"]) or 0
    for fl in first_lines(cfg, r["name"]):
        hits = [h for h in ad.find_sessions(r["cwd"], fl, since) if h and h.get("id")]
        if hits:
            here = [h for h in hits if os.path.abspath(h.get("directory") or r["cwd"]) == os.path.abspath(r["cwd"])]
            hits = here + [h for h in hits if h not in here]
            return hits if every else hits[0]
    return [] if every else None


def look_hint(cfg, ad, r):
    return "look in %s; then `shepherd backfill %s`" % (ad.where_to_look(r["cwd"], first_lines(cfg, r["name"])[0]),
                                                        r["name"])


def print_cannot(cfg, cannot):
    """The loud table: registered sessions that cannot be resumed, first, before anything else."""
    head = cfg["resume"].get("cannot_banner") or "CANNOT RESUME {n} registered session(s):"
    print(head.format(n=len(cannot)), flush=True)
    for r, why, hint in cannot:
        print("  - %s · %s · %s%s" % (r["name"], r["tool"], why, (" · " + hint) if hint else ""), flush=True)


def cannot_resume(cfg, rows=None):
    """Live registered sessions that a reboot would lose: no native id, or an id their tool does not
    know. Cheap (no search). -> list of (row, why)."""
    rows = registry.load(cfg) if rows is None else rows
    out = []
    for r in rows:
        if r["state"] not in LIVE:
            continue
        if not r["native_id"]:
            out.append((r, "no native id"))
            continue
        try:
            ad = adapters.get(cfg, r["tool"])
        except SystemExit:
            continue
        if ad.session_exists(r["cwd"], r["native_id"]) is False:
            out.append((r, "session %s not in %s's store" % (r["native_id"], r["tool"])))
    return out


def cmd_backfill(cfg, a):
    """Fill the native id of registry rows that have none, from the tools' own stores (claude: session
    files, opencode: its database), by the first line; -n only lists."""
    rows = registry.load(cfg)
    if a.names:
        miss = [n for n in a.names if not registry.find(rows, n)]
        if miss:
            err("not registered: " + ", ".join(miss), "nothing written.")
            return 2
        targets = [registry.find(rows, n) for n in a.names]
    else:
        targets = [r for r in rows if not r["native_id"] and r["state"] not in ("reserved", "released")]
    if not targets:
        print("(no registered session without a native id)")
        return 0
    found, missing = 0, 0
    for r in targets:
        if r["native_id"] and not a.names:
            continue
        try:
            ad = adapters.get(cfg, r["tool"])
        except SystemExit as e:
            print("%s · %s · %s · skipped: %s" % (r["name"], r["tool"], r["state"], e))
            missing += 1
            continue
        hits = find_native(cfg, ad, r, every=True)
        if not hits:
            missing += 1
            print("%s · %s · %s · not found · %s" % (r["name"], r["tool"], r["state"], look_hint(cfg, ad, r)))
            continue
        h = hits[0]
        found += 1
        more = " (%d matches, newest in its cwd taken)" % len(hits) if len(hits) > 1 else ""
        same = r["native_id"] == h["id"]
        print("%s · %s · %s · %s%s%s" % (r["name"], r["tool"], r["state"], h["id"], more,
                                        " (already registered)" if same else ""))
        if a.dry_run or same:
            continue
        with registry.locked(cfg) as rs:
            x = registry.find(rs, r["name"])
            old = x["native_id"]
            x["native_id"] = h["id"]
            if h.get("model") and not x["model"]:
                x["model"] = h["model"]
            if x["state"] in ("starting", "unverified"):
                x["state"] = "running"
            x["note"] = (x["note"] + "; " if x["note"] else "") + "native id %s %s" % (
                ("backfilled" if not old else "replaced %s ->" % old), stamp())
        name_in_tool(ad, r["cwd"], h["id"], r["name"])
    print("%s: %d found, %d not found%s" % ("dry run" if a.dry_run else "backfill", found, missing,
                                           "; nothing written" if a.dry_run else ""))
    return 0 if not missing else 3


# ---------------------------------------------------------------- up / attach / doctor
def cmd_skill(cfg, a):
    """skill install: copy the operator skill shipped with shepherd to ~/.claude/skills/shepherd-operator.
    skill path: print where the shipped skill is (for OpenCode / Codex, append its AGENTS.md)."""
    src = config.data_path("skills", "operator")
    if a.action == "path":
        print(src)
        return 0
    if not os.path.isfile(os.path.join(src, "SKILL.md")):
        print("shipped skill not found at %s" % src, file=sys.stderr)
        return 1
    dst = os.path.expanduser(a.dest or "~/.claude/skills/shepherd-operator")
    if os.path.exists(dst):
        same = all(os.path.isfile(os.path.join(dst, f)) and
                   open(os.path.join(src, f), "rb").read() == open(os.path.join(dst, f), "rb").read()
                   for f in os.listdir(src) if os.path.isfile(os.path.join(src, f)))
        if same:
            print("already installed, same as shipped: %s" % dst)
            return 0
        if not a.force:
            print("%s exists and differs from the shipped skill; left as it is (--force backs it up and replaces it)"
                  % dst)
            return 0
        bak = skill_backup(dst)
        print("backed up the old one to %s (outside the skills folder, so it is not loaded as a second skill; "
              "the newest %d are kept)" % (bak, SKILL_BACKUPS_KEPT))
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", "__init__.py"))
    print("installed the operator skill: %s" % dst)
    return 0


SKILL_BACKUPS_KEPT = 3


def skill_backup(dst):
    """Move an installed skill folder to <skills folder>/../skill-backups/<name>.bak-<time> and keep the newest
    SKILL_BACKUPS_KEPT there. A copy left inside the skills folder is loaded by Claude Code as a second skill
    of the same name. -> the backup's path."""
    base = os.path.basename(os.path.normpath(dst))
    where = os.path.join(os.path.dirname(os.path.dirname(os.path.normpath(dst))), "skill-backups")
    os.makedirs(where, exist_ok=True)
    bak = os.path.join(where, "%s.bak-%s" % (base, datetime.datetime.now().strftime("%Y%m%d-%H%M%S")))
    n = 1
    while os.path.exists(bak):
        n += 1
        bak = os.path.join(where, "%s.bak-%s-%d" % (base, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"), n))
    shutil.move(dst, bak)
    old = sorted(p for p in os.listdir(where) if p.startswith(base + ".bak-"))
    for p in old[:-SKILL_BACKUPS_KEPT]:
        shutil.rmtree(os.path.join(where, p), ignore_errors=True)
    return bak


def skill_path():
    for p in (config.data_path("skills", "operator", "SKILL.md"),
              os.path.expanduser("~/.claude/skills/shepherd-operator/SKILL.md")):
        if os.path.isfile(p):
            return p
    return "the shepherd-operator skill (skills/operator/ in the shepherd-dispatch repo)"


def current_file(cfg):
    return os.path.join(cfg["state_dir"], "current_tmux")


OUTSIDE = "outside"   # registry window of an operator that runs outside tmux (`shepherd op`)


def seq_re(template):
    """Regex for names made from the operator.name template: {mmdd} any 4 digits, {seq...} captured."""
    out, pos = "", 0
    for m in re.finditer(r"\{(\w+)(?::[^}]*)?\}", template):
        out += re.escape(template[pos:m.start()])
        out += r"(?P<seq>\d+)" if m.group(1) == "seq" and "(?P<seq>" not in out else (r"\d+" if m.group(1) == "seq" else r".+?")
        pos = m.end()
    return re.compile("^" + out + re.escape(template[pos:]) + "$")


def next_seq(cfg, rows):
    """Highest {seq} among registered operator names + 1 (1 when there is none)."""
    rx = seq_re(cfg["operator"]["name"])
    seen = [int(m.group("seq")) for r in rows for m in [rx.match(r["name"])] if m and "seq" in m.groupdict()]
    return max(seen) + 1 if seen else 1


def operator_fields(cfg, seq=None):
    d = now()
    op = cfg["operator"]
    f = {"mmdd": d.strftime("%m%d"), "date": d.strftime("%Y-%m-%d"), "state_dir": cfg["state_dir"]}
    if "{seq" in op["name"]:
        f["seq"] = seq if seq is not None else next_seq(cfg, registry.load(cfg))
    f["name"] = op["name"].format(**f)
    f["log"] = os.path.expanduser(op["log"].format(**f))
    f["handover_dir"] = os.path.expanduser(op["handover_dir"].format(**f))
    f["skill"] = skill_path()
    return f


def cmd_up(cfg, a):
    """Create today's tmux session, start the operator in window 0, resume what was live."""
    op = cfg["operator"]
    role_name = op["role"]
    code = 0
    if not op.get("in_tmux", False):
        # the operator runs outside tmux (`shepherd op`): only make the session and resume the others
        d = now()
        sess = cfg["tmux"]["session"].format(name="", mmdd=d.strftime("%m%d"), date=d.strftime("%Y-%m-%d"))
        if tmux(cfg, "has-session", "-t", sess).returncode != 0:
            if a.dry_run:
                print("would create tmux session %s" % sess)
            else:
                t = tmux(cfg, "new-session", "-d", "-s", sess, "-n", HOME_WINDOW, "-c",
                         os.path.expanduser(op.get("cwd") or "~"), env=clean_env(cfg))
                if t.returncode != 0:
                    err("tmux failed: " + t.stderr.strip(), "nothing started.")
                    return 1
                print("created tmux session %s" % sess)
        return up_rest(cfg, a, sess, role_name, code)
    f = operator_fields(cfg)
    name = a.name or f["name"]
    f["name"] = name
    sess, win = tmux_names(cfg, name)
    if role_name not in cfg["roles"]:
        err("operator.role %r is not in roles (configured: %s)" % (role_name, ", ".join(cfg["roles"])), "nothing started.")
        return 2
    rows = registry.load(cfg)
    if tmux(cfg, "has-session", "-t", sess).returncode == 0 and win in tmux_windows(cfg, sess):
        print("operator already up: %s in %s:%s" % (name, sess, win))
    else:
        # earlier operators (yesterday's, or before a reboot) hand over to this one
        old = [r for r in rows if r["role"] == role_name and r["state"] in LIVE and r["name"] != name]
        mine = registry.find(rows, name)
        if a.dry_run:
            for r in old:
                print("would close earlier operator %s" % r["name"])
        else:
            for r in old:
                registry.update(cfg, r["name"], state="closed", ended=stamp(),
                                note=(r["note"] + "; " if r["note"] else "") + "replaced by %s (up)" % name)
            if mine and mine["state"] not in ("closed", "failed"):
                # same name, earlier today (before a reboot): close that row, the new start adds one
                registry.update(cfg, name, state="closed", ended=stamp(),
                                note=(mine["note"] + "; " if mine["note"] else "") + "replaced by a new start (up)")
        os.makedirs(os.path.dirname(f["log"]), exist_ok=True)
        os.makedirs(f["handover_dir"], exist_ok=True)
        if not a.dry_run and not os.path.isfile(f["log"]):
            with open(f["log"], "w", encoding="utf-8") as fh:
                fh.write("# %s · %s\n\n" % (name, f["date"]))
        if op.get("prompt_file"):
            src = os.path.expanduser(op["prompt_file"])
            try:
                with open(src, encoding="utf-8") as fh:
                    text = fh.read().format(**f)
            except OSError as e:
                err("operator.prompt_file: %s" % e, "nothing started.")
                return 2
        else:
            text = op["prompt"].format(**f)
        pdir = os.path.join(cfg["state_dir"], "operator")
        os.makedirs(pdir, exist_ok=True)
        ppath = os.path.join(pdir, "%s.prompt.md" % name)
        with open(ppath, "w", encoding="utf-8") as fh:
            fh.write(text)
        if tmux(cfg, "has-session", "-t", sess).returncode == 0:
            print("note: tmux session %s already exists; the operator goes into a new window, not window 0" % sess)
        ns = argparse.Namespace(name=name, role=role_name, tool=None, model=None, effort=None, prompt=ppath,
                                cwd=os.path.expanduser(op.get("cwd") or "~"), log=f["log"],
                                force=bool(mine), dry_run=a.dry_run, wait=a.wait or cfg["start"]["wait_seconds"],
                                extra_env={"SHEPHERD_CONFIG": cfg["_path"]} if cfg.get("_path") else {})
        code = cmd_start(cfg, ns)
        if code == 2 or code == 1:
            return code
    return up_rest(cfg, a, sess, role_name, code)


def up_rest(cfg, a, sess, role_name, code):
    """The part of `up` after the operator: remember the session, resume the other live sessions."""
    if not a.dry_run:
        # a server started from the operator's shell kept its SHEPHERD_ROLE / SHEPHERD_NAME: drop them
        scrub_server_env(cfg)
        # an operator started by `op` (exec'd, so nobody wrote its id back): fill in id and state now
        mine = [r["name"] for r in registry.load(cfg) if r["role"] == role_name and r["state"] in ("starting", "unverified")]
        if mine:
            with open(os.devnull, "w") as dn:
                so, sys.stdout = sys.stdout, dn
                try:
                    cmd_status(cfg, argparse.Namespace(names=mine, verbose=False))
                finally:
                    sys.stdout = so
        os.makedirs(cfg["state_dir"], exist_ok=True)
        with open(current_file(cfg), "w") as fh:
            fh.write(sess + "\n")
    if not a.no_resume:
        # first read every log's last status line: what is delivered / closed / handed over is not resumed
        cand = [r for r in registry.load(cfg) if r["state"] in LIVE and r["role"] != role_name]
        fresh = {}
        for r in cand:
            why, st, _ = read_status(cfg, r["log_path"], anywhere=True)
            fresh[r["name"]] = st if st else r["state"]
        gone = [n for n, st in fresh.items() if st not in LIVE]
        if gone and not a.dry_run:
            with open(os.devnull, "w") as dn:
                so, sys.stdout = sys.stdout, dn
                try:
                    cmd_status(cfg, argparse.Namespace(names=gone, verbose=False))
                finally:
                    sys.stdout = so
        for n in gone:
            print("%s not resumed: its log says %s" % (n, fresh[n]))
        live = [r for r in cand if fresh[r["name"]] in LIVE]
        print("to resume: %d%s" % (len(live), (" (%s)" % ", ".join(r["name"] for r in live)) if live else ""))
        up_now = [r["name"] for r in live if ":" in r["window"]
                  and r["window"].split(":", 1)[1] in tmux_windows(cfg, r["window"].split(":", 1)[0])]
        for n in up_now:
            print("%s already up" % n)
        live = [r["name"] for r in live if r["name"] not in up_now]
        if live:
            ns = argparse.Namespace(names=live, all_live=False, gap=None, max=None, force=False,
                                    nudge=a.nudge, nudge_text=None, nudge_wait=None, dry_run=a.dry_run)
            c = cmd_resume(cfg, ns)
            if c == 1 or (c == 4 and code != 1) or (c == 3 and code == 0):
                code = c
        elif not up_now:
            print("(nothing else to resume)")
    print("open it with: shepherd attach   (tmux session %s)" % sess)
    return code


def today_session(cfg):
    """Today's tmux session from tmux.session; needs only the date, never a session name.
    None when the template asks for anything else (e.g. {code})."""
    d = now()
    try:
        return cfg["tmux"]["session"].format(mmdd=d.strftime("%m%d"), date=d.strftime("%Y-%m-%d"))
    except (KeyError, IndexError, ValueError):
        return None


def session_regex(cfg):
    """tmux.session as a regex: {mmdd}/{date}/any other field -> a wildcard."""
    parts = re.split(r"(\{[^{}]*\})", cfg["tmux"]["session"])
    return re.compile("^" + "".join(".+?" if p.startswith("{") and p.endswith("}") else re.escape(p)
                                    for p in parts if p) + "$")


def op_prompt(cfg, f):
    """-> (prompt path, text) for a new operator, or raise OSError for a missing prompt_file."""
    op = cfg["operator"]
    if firstrun.setup_stage(cfg):
        text = firstrun.setup_prompt(cfg, f)
    elif op.get("prompt_file"):
        with open(os.path.expanduser(handover.fill(op["prompt_file"], f)), encoding="utf-8") as fh:
            text = handover.fill(fh.read(), f)
    else:
        text = handover.fill(op["prompt"], f)
    pdir = os.path.join(cfg["state_dir"], "operator")
    return os.path.join(pdir, "%s.prompt.md" % f["name"]), text


def op_bind(cfg, name, deadline=None):
    """Find the native id of an operator row `op` registered without one (op execs the agent, so nobody is
    left to look): poll the tool's session files for the first line, as start does; fill native_id, check
    the model, state starting -> running (or unverified with the reason). -> exit code like start (0 / 3)."""
    wait = cfg["start"]["wait_seconds"] if deadline is None else deadline
    end, poll = time.time() + wait, cfg["start"]["poll_seconds"]
    found = None
    while True:
        r = registry.find(registry.load(cfg), name)
        if not r or r["native_id"] or r["state"] not in ("starting", "unverified"):
            return 0                                  # someone else filled it (status / up) or it ended
        ad = adapters.get(cfg, r["tool"])
        since = epoch(r["started"])
        found = ad.find_session(r["cwd"], cfg["prompt"]["first_line"].format(name=name), since) if since else None
        if (found and found.get("model")) or time.time() >= end:
            break
        time.sleep(poll)
    role = cfg["roles"].get(r["role"]) or {}
    if not found:
        registry.update(cfg, name, state="unverified",
                        note=(r["note"] + "; " if r["note"] else "") + "op: first line not seen within %ds" % wait)
        return 3
    note, code = "verified (op)", 0
    if not found.get("model"):
        note, code = "id found (op); model not seen yet", 3
    elif not ad.model_matches(role.get("model") or r["model"], found["model"]):
        note, code = "model mismatch (op): wanted %s, saw %s" % (role.get("model") or r["model"], found["model"]), 3
    registry.update(cfg, name, native_id=found["id"], state="running" if code == 0 else "unverified",
                    model=found.get("model") or r["model"], note=(r["note"] + "; " if r["note"] else "") + note)
    return code


def op_bind_background(cfg, name, wait):
    """Fork a detached child that runs op_bind while this process execs the agent."""
    try:
        if os.fork() != 0:
            return
    except OSError:
        return
    try:
        os.setsid()
        if os.fork() != 0:
            os._exit(0)
        fd = os.open(os.devnull, os.O_RDWR)
        for k in (0, 1, 2):
            os.dup2(fd, k)
        op_bind(cfg, name, wait)
    except Exception:                                 # noqa: BLE001 - never disturb the operator
        pass
    os._exit(0)


def op_rc(cfg):
    """operator.remote_control, else the operator role's own remote_control."""
    op = cfg["operator"]
    if "remote_control" in op and op["remote_control"] is not None:
        return bool(op["remote_control"])
    return bool(cfg["roles"].get(op.get("role"), {}).get("remote_control"))


def session_rc(cfg, role_name, role=None):
    """Remote Control for a session `start` / `resume` opens: its role's own remote_control when set,
    else start.remote_control; the operator's role follows operator.remote_control."""
    if role_name == cfg["operator"].get("role"):
        return op_rc(cfg)
    own = (cfg["roles"].get(role_name) or role or {}).get("remote_control")
    return bool(cfg["start"].get("remote_control") if own is None else own)


def with_rc(ad, argv, name, on):
    """Put the tool's Remote Control flag right after the binary, before a trailing prompt."""
    if not on or not ad.supports_remote_control:
        return argv
    return argv[:1] + ad.remote_control_args(name) + argv[1:]


def cmd_op(cfg, a):
    """Run the operator in this terminal: resume today's, or start the next one once the last handed over.
    No config yet: first-time mode (language, probe, then the operator sets things up with the user)."""
    if not cfg.get("_path"):
        return firstrun.first_time(cfg, a)
    op = cfg["operator"]
    role_name = op["role"]
    if role_name not in cfg["roles"]:
        err("operator.role %r is not in roles (configured: %s)" % (role_name, ", ".join(cfg["roles"])), "nothing started.")
        return 2
    rows = registry.load(cfg)
    ops = [r for r in rows if r["role"] == role_name]
    prev = ops[-1] if ops else None
    today = now().strftime("%Y-%m-%d")
    env_extra = {"SHEPHERD_CONFIG": cfg["_path"]} if cfg.get("_path") else {}
    env_extra["SHEPHERD_ROLE"] = role_name       # the Stop hook (`shepherd hook stop`) acts only on this
    # only the registry mark from `eod --handover` counts as handed over, never the log's last line:
    # the predecessor may write "handed over" before eod has written the next launch prompt
    open_prev = prev and not handed_over(prev) and prev["state"] not in ("closed", "failed")
    if open_prev and not prev["started"].startswith(today) and not firstrun.setup_stage(cfg):
        return op_get_handover(cfg, a, prev)
    if prev and firstrun.setup_stage(cfg):
        print(firstrun.i18n.pack(cfg.get("lang"))["continue_setup"].format(stage=firstrun.setup_stage(cfg)))
    if open_prev and prev["state"] == "done" and not firstrun.setup_stage(cfg):
        err("%s: its log says done / handed over, but `shepherd eod --handover` has not marked it in the "
            "registry yet; it runs that first (it writes the next launch prompt), then `shepherd op` again"
            % prev["name"], "nothing started.")
        return 3
    if open_prev:
        ad = adapters.get(cfg, prev["tool"])
        sid = prev["native_id"]
        if not sid:
            since = epoch(prev["started"])
            hit = ad.find_session(prev["cwd"], cfg["prompt"]["first_line"].format(name=prev["name"]), since) if since else None
            sid = hit.get("id") if hit else ""
        if not sid:
            err("%s: no native id registered or found in %s session files; not guessing one" % (prev["name"], prev["tool"]))
            return 2
        env, argv = ad.resume_interactive(prev["name"], prev["model"], prev["effort"], sid)
        argv = with_rc(ad, argv, prev["name"], op_rc(cfg))
        name, cwd, what = prev["name"], prev["cwd"], "resumed · id %s" % sid
        fields = dict(window=OUTSIDE, native_id=sid, state="running", ended="",
                      note=(prev["note"] + "; " if prev["note"] else "") + "resumed outside tmux (op) " + stamp())
        new_row = None
    else:
        f = operator_fields(cfg, seq=next_seq(cfg, rows))
        name = f["name"]
        if registry.find(rows, name) and registry.find(rows, name)["state"] not in ("closed", "failed", "done"):
            err("%s is already registered and not closed" % name, "nothing started.")
            return 2
        try:
            ppath, text = op_prompt(cfg, f)
        except (OSError, KeyError, IndexError, ValueError) as e:
            err("operator.prompt_file: %s" % e, "nothing started.")
            return 2
        role = cfg["roles"][role_name]
        ad = adapters.get(cfg, role["tool"])
        env, argv = ad.interactive(name, role.get("model"), role.get("effort"), text)
        argv = with_rc(ad, argv, name, op_rc(cfg))
        cwd = os.path.expanduser(op.get("cwd") or "~")
        what = "new · after %s" % (prev["name"] if prev else "nobody")
        if prev:
            page = handover.newest_page(cfg, f["handover_dir"]) if os.path.isdir(f["handover_dir"]) else None
            print(handover.fill(op.get("handed_over_msg") or "previous operator {prev} handed over; hand-over page: {handover}",
                                {"prev": prev["name"], "handover": page or "(none found)"}))
        new_row = {"name": name, "role": role_name, "tool": role["tool"], "model": role.get("model", ""),
                   "effort": role.get("effort", ""), "window": OUTSIDE, "native_id": "", "cwd": cwd,
                   "prompt_path": ppath, "prompt_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                   "log_path": f["log"], "state": "starting", "started": stamp(), "ended": "",
                   "note": "started outside tmux (op)"}
    prefix = [x.format(name=name) for x in cfg.get("launcher_prefix", [])]
    env_extra["SHEPHERD_NAME"] = name            # the hook and `inbox --wake` know the operator by name too
    full = ["env"] + clean_env_args(cfg) + ["%s=%s" % kv for kv in dict(env, **env_extra).items()] + prefix + argv
    print("operator: %s · %s · cwd %s" % (name, what, cwd))
    if op_rc(cfg) and ad.supports_remote_control:
        print(handover.fill(op.get("rc_first_time_msg") or "remote control on as {name}", {"name": name, "tool": ad.name}))
    if a.print:
        shown = full[:-1] + ["<prompt>"] if new_row else full
        print("cd %s && %s" % (shlex.quote(cwd), " ".join(shlex.quote(x) for x in shown)))
        return 0
    if new_row:
        os.makedirs(os.path.dirname(ppath), exist_ok=True)
        with open(ppath, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.makedirs(os.path.dirname(new_row["log_path"]), exist_ok=True)
        if not os.path.isfile(new_row["log_path"]):
            with open(new_row["log_path"], "w", encoding="utf-8") as fh:
                fh.write("# %s · %s\n\n" % (name, today))
        with registry.locked(cfg) as rs:
            rs.append(new_row)
    else:
        registry.update(cfg, name, **fields)
    sys.stdout.flush()
    bind_wait = int(op.get("bind_wait_seconds", 600))
    if os.environ.get("SHEPHERD_OP_NOEXEC"):      # tests: show what would run, do not replace the process
        print("exec: " + " ".join(shlex.quote(x) for x in full))
        return 0
    if new_row and bind_wait > 0:
        op_bind_background(cfg, name, bind_wait)  # fills native_id once the agent wrote its first line
    os.chdir(cwd)
    os.execvp(full[0], full)


def op_get_handover(cfg, a, prev):
    """The last operator is from an earlier day and did not hand over: ask it to, then start the next one."""
    op = cfg["operator"]
    f = operator_fields(cfg, seq=next_seq(cfg, registry.load(cfg)))
    sid = prev["native_id"] or backfill_id(cfg, prev)
    checklist = handover.checklist_path(cfg)
    req = handover.fill(op.get("handover_request") or "", {"prev": prev["name"], "checklist": checklist,
                                                           "log": prev["log_path"], "name": prev["name"]})
    req_path = os.path.join(f["handover_dir"], "request_%s.md" % prev["name"])
    pid = handover.process_alive(sid, prev["name"])
    print(handover.fill(op.get("not_handed_over") or "previous operator {name} has not handed over yet",
                        {"name": prev["name"]}))
    if pid:
        if not a.print:
            os.makedirs(f["handover_dir"], exist_ok=True)
            with open(req_path, "w", encoding="utf-8") as fh:
                fh.write(req + "\n")
        print("it is still running (pid %d): nothing started. Paste this into its window%s:\n"
              % (pid, "" if a.print else " (also in %s)" % req_path))
        print(req)
        print("\nwhen it answers that it has handed over, run `shepherd op` again.")
        return 3
    if not sid:
        err("%s: not running, and no native id registered or found in %s session files; not guessing one"
            % (prev["name"], prev["tool"]), "nothing started.")
        return 2
    ad = adapters.get(cfg, prev["tool"])
    cmd = ad.headless(prev["name"], prev["model"], prev["effort"], req, prev["cwd"], sid,
                      {"permission_mode": "auto"})
    timeout = int(op.get("handover_timeout") or 1200)
    print("it is not running: resuming it headless (id %s, %s %s, cwd %s) to hand over; up to %d min"
          % (sid, prev["model"], prev["effort"], prev["cwd"], timeout // 60))
    if a.print:
        print("would run: " + " ".join(shlex.quote(x) for x in cmd[:2] + ["<hand-over request>"] + cmd[3:]))
        print("then start the next operator: %s" % f["name"])
        return 0
    if not os.path.isdir(prev["cwd"]):
        err("working directory not found: %s" % prev["cwd"], "nothing started.")
        return 2
    os.makedirs(f["handover_dir"], exist_ok=True)
    with open(req_path, "w", encoding="utf-8") as fh:
        fh.write(req + "\n")
    out = os.path.join(cfg["state_dir"], "operator", "handover-%s.out" % prev["name"])
    os.makedirs(os.path.dirname(out), exist_ok=True)
    started = time.time()

    def last_step():
        """(HH:MM, how long ago, what) of the newest entry in the predecessor's transcript."""
        try:
            turn = ad.last_turn(prev["cwd"], sid)
        except Exception:
            turn = None
        if not turn or not turn.get("last") or turn["last"] < started - 5:
            return "-", "-", "nothing new in its transcript yet" if turn else "its transcript cannot be read"
        ago = int(time.time() - turn["last"])
        return dispatch._hm(cfg, turn["last"]), ("%dm%02ds" % (ago // 60, ago % 60)), turn.get("what") or "?"

    def progress(secs):
        t, ago, what = last_step()
        return handover.fill(op.get("handover_progress_msg") or
                             "  waiting for {prev} to hand over · {min} of {max} min · its last step ({time}, {ago} ago): {what}",
                             {"prev": prev["name"], "min": secs // 60, "max": timeout // 60, "time": t, "ago": ago,
                              "what": what})
    res = handover.run_headless_until(
        cmd, prev["cwd"], out, lambda: handed_over(registry.find(registry.load(cfg), prev["name"])),
        timeout, float(op.get("handover_poll", 5)), lambda s: print(s, flush=True), progress,
        op.get("handover_progress_seconds", 60))
    if res != "done":
        t, _, what = last_step()
        _, rargv = ad.resume_interactive(prev["name"], prev["model"], prev["effort"], sid)
        resume = "cd %s && %s" % (shlex.quote(prev["cwd"]), " ".join(shlex.quote(x) for x in rargv))
        err(handover.fill(op.get("handover_failed_msg") or
                          "{prev} did not hand over ({res}; limit {max} min). Its last step ({time}): {what}. "
                          "Headless output: {out}. Next: open it by hand ({resume}), finish the hand-over there, "
                          "then run `shepherd op` again.",
                          {"prev": prev["name"], "res": res, "max": timeout // 60, "time": t, "what": what,
                           "out": out, "resume": resume}),
            "nothing started; see its log %s" % prev["log_path"])
        return 1
    cfg2 = config.load(cfg.get("_path"))
    r = registry.find(registry.load(cfg2), prev["name"])
    if r["state"] != "done" or not handed_over(r):
        registry.update(cfg2, prev["name"], state="done", ended=r["ended"] or stamp(),
                        note=r["note"] if handed_over(r) else
                        (r["note"] + "; " if r["note"] else "") + HANDED_OVER + " (op) " + stamp())
    print("%s handed over." % prev["name"])
    return cmd_op(cfg2, a)


def cmd_attach(cfg, a):
    """Open the tmux session in use: the one `up` last recorded, else today's, else the only matching one.
    Never starts anything."""
    has = lambda s: bool(s) and tmux(cfg, "has-session", "-t", s).returncode == 0
    looked = []
    sess = None
    if a.session:
        looked = [a.session]
        sess = a.session if has(a.session) else None
    else:
        try:
            with open(current_file(cfg)) as fh:
                cur = fh.read().strip()
        except OSError:
            cur = ""
        if cur:
            looked.append("%s (recorded by up)" % cur)
            sess = cur if has(cur) else None
        if not sess:
            today = today_session(cfg)
            if today and today != cur:
                looked.append("%s (today, from tmux.session)" % today)
                sess = today if has(today) else None
        if not sess:
            r = tmux(cfg, "list-sessions", "-F", "#{session_name}")
            rx = session_regex(cfg)
            found = [s for s in (r.stdout.split() if r.returncode == 0 else []) if rx.match(s)]
            looked.append("tmux sessions matching %r" % cfg["tmux"]["session"])
            if len(found) == 1:
                sess = found[0]
            elif len(found) > 1:
                err("more than one tmux session could be the one (%s); open one with `shepherd attach SESSION`"
                    % ", ".join(found))
                return 2
    if not sess:
        err("no tmux session to open (looked for: %s). `shepherd up` makes one, or name it: `shepherd attach SESSION`"
            % "; ".join(looked))
        return 2
    b = os.environ.get("SHEPHERD_TMUX", cfg["tmux"]["bin"])
    argv = [b, "switch-client", "-t", sess] if os.environ.get("TMUX") else [b, "attach-session", "-t", sess]
    if a.print:
        print(" ".join(shlex.quote(x) for x in argv))
        return 0
    return subprocess.call(argv)


INSTALL_TMUX = [
    "Debian / Ubuntu:  sudo apt install tmux",
    "Fedora:           sudo dnf install tmux",
    "Arch:             sudo pacman -S tmux",
    "macOS:            brew install tmux",
    "Windows:          use WSL (wsl --install), then the Ubuntu line inside it",
]


def stop_hook_files(cfg):
    """Claude Code settings files (user, and the operator's cwd) with a Stop hook running `shepherd hook stop`."""
    cwd = os.path.expanduser(cfg.get("operator", {}).get("cwd") or "~")
    out = []
    for p in [os.path.expanduser("~/.claude/settings.json"), os.path.expanduser("~/.claude/settings.local.json"),
              os.path.join(cwd, ".claude", "settings.json"), os.path.join(cwd, ".claude", "settings.local.json")]:
        try:
            with open(p, encoding="utf-8") as fh:
                stop = (json.load(fh).get("hooks") or {}).get("Stop") or []
        except (OSError, ValueError, AttributeError):
            continue
        if any("shepherd hook stop" in str(h.get("command", "")) for g in stop if isinstance(g, dict)
               for h in g.get("hooks") or [] if isinstance(h, dict)):
            out.append(p)
    return out


def cmd_doctor(cfg, a):
    """Check tmux, the agent CLIs the roles use, the config, the state dir and the operator skill."""
    bad = 0

    def line(ok, what, hint=None):
        nonlocal bad
        print("%s  %s" % ("ok " if ok else "MISSING" if ok is False else "note", what))
        if ok is False:
            bad += 1
        for h in ([hint] if isinstance(hint, str) else hint or []):
            print("         " + h)

    tb = os.environ.get("SHEPHERD_TMUX", cfg["tmux"]["bin"])
    line(bool(shutil.which(tb)), "tmux (%s)" % tb, None if shutil.which(tb) else INSTALL_TMUX)
    line(True if cfg.get("_path") else None, "config in use: %s" % (cfg.get("_path") or "none found; English defaults in use"),
         "looked in: --config, $SHEPHERD_CONFIG, ~/.config/shepherd/config.json, ./.shepherd/config.json"
         if not cfg.get("_path") else None)
    tools = sorted({r.get("tool") for r in cfg["roles"].values() if r.get("tool")})
    for t in tools:
        try:
            ad = adapters.get(cfg, t)
        except SystemExit as e:
            line(False, "tool %s: %s" % (t, e))
            continue
        used = ", ".join(sorted(k for k, r in cfg["roles"].items() if r.get("tool") == t))
        found = shutil.which(ad.bin)
        line(bool(found), "%s CLI (%s) for roles: %s" % (t, ad.bin, used),
             None if found else "install it and log in once by hand, or remove the roles that use it")
    op = cfg.get("operator", {})
    rc_roles = sorted(k for k in cfg["roles"] if session_rc(cfg, k))
    for k in rc_roles:
        t = cfg["roles"][k].get("tool")
        try:
            ok = adapters.get(cfg, t).supports_remote_control
        except SystemExit:
            continue
        line(True if ok else None, "remote control for role %s (%s)%s" % (k, t, "" if ok else
             ": %s has no Remote Control; ignored" % t))
    line(op.get("role") in cfg["roles"], "operator role %r" % op.get("role"),
         None if op.get("role") in cfg["roles"] else "add it under roles, or set operator.role")
    try:
        os.makedirs(cfg["state_dir"], exist_ok=True)
        ok = os.access(cfg["state_dir"], os.W_OK)
    except OSError:
        ok = False
    line(ok, "state dir writable: %s" % cfg["state_dir"])
    sk = [os.path.expanduser("~/.claude/skills/shepherd-operator/SKILL.md")]
    line(True if any(os.path.isfile(p) for p in sk) else None,
         "operator skill for Claude Code: %s" % ("installed" if any(os.path.isfile(p) for p in sk) else "not installed"),
         None if any(os.path.isfile(p) for p in sk) else
         "run `shepherd skill install` (Claude Code); OpenCode / Codex: append %s to the operator's AGENTS.md"
         % config.data_path("skills", "operator", "AGENTS.md"))
    if cfg["inbox"].get("stop_hook", True) and cfg["roles"].get(op.get("role"), {}).get("tool") == "claude":
        found = stop_hook_files(cfg)
        line(True if found else None, "operator Stop hook (holds the operator while no `inbox --wake` waits): %s"
             % (", ".join(found) if found else "not installed"),
             None if found else ["add to ~/.claude/settings.json (it acts only where $SHEPHERD_ROLE is set; "
                                 "`shepherd op` sets it):", HOOK_SNIPPET])
    try:
        unknown, had = [], set()
        for r in registry.load(cfg):
            if r["state"] in LIVE:
                u = usage.measure(cfg, r)
                if u["tokens"] is not None and u["model"] and u["model"] not in had:
                    had.add(u["model"])
                    unknown += [] if u["window"] else [u["model"]]
    except (OSError, ValueError):
        unknown = []
    if unknown:
        line(None, "context window not known for: %s (`shepherd usage` shows no percentage)" % ", ".join(unknown),
             'their tool does not say it; set it in the config, a wildcard covers a family: '
             '"usage": {"context_window": {"%s*": 200000}}' % re.sub(r"[\d.]+.*$", "", unknown[0]))
    try:
        held = old_reserved(cfg)
    except (OSError, ValueError):
        held = []
    if held:
        line(None, "%d name(s) reserved more than 24 hours ago and never started" % len(held),
             ["%s · reserved %s (%.0f h)" % (r["name"], r["started"], age) for r, age in held]
             + ["give each back once you know it has no window and no log: shepherd name --release NAME"])
    print("%d missing" % bad if bad else "all set: `shepherd up`, then `shepherd attach`")
    return 1 if bad else 0


# ---------------------------------------------------------------- headless run (the prototype)
def running_headless(cfg):
    d = os.path.join(cfg["state_dir"], "locks")
    os.makedirs(d, exist_ok=True)
    alive = []
    for f in glob.glob(os.path.join(d, "*")):
        try:
            os.kill(int(os.path.basename(f)), 0)
            alive.append(f)
        except (ValueError, ProcessLookupError):
            os.remove(f)
        except PermissionError:
            alive.append(f)
    return d, alive


def run_once(a, ad, role, sid, msg, tag, runs):
    cmd = ad.headless(a.name, role.get("model"), role.get("effort"), msg, a.cwd, sid,
                      {"add_dir": a.add_dir, "net": a.net, "permission_mode": a.claude_mode})
    out, er = os.path.join(runs, tag + ".out"), os.path.join(runs, tag + ".err")
    t0 = time.time()
    with open(out, "w") as fo, open(er, "w") as fe, open(os.devnull) as fi:
        p = subprocess.Popen(cmd, cwd=a.cwd, stdin=fi, stdout=fo, stderr=fe, start_new_session=True)
        try:
            rc = p.wait(timeout=a.timeout)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM)
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
            rc = 124
    with open(out, encoding="utf-8", errors="replace") as f:
        nsid, usage, is_err = ad.parse_headless(f.read())
    return {"rc": rc, "sid": nsid or sid, "usage": usage, "err": is_err, "secs": round(time.time() - t0)}


def cmd_run(cfg, a):
    norm_paths(a, cfg)
    a.add_dir = [os.path.abspath(wsl_path(d)) for d in a.add_dir]
    a.timeout = a.timeout or cfg["headless"]["timeout"]
    role, why = resolve_role(cfg, a)
    if why:
        err(why, "nothing started.")
        return 2
    try:
        ad = adapters.get(cfg, role["tool"])
    except SystemExit as e:
        err(str(e), "nothing started.")
        return 2
    bad, text, log = check_inputs(cfg, a, role["tool"])
    lockdir, alive = running_headless(cfg)
    limit = a.limit or cfg["headless"]["limit"]
    if not bad and len(alive) >= limit:
        bad.append("%d headless sessions already running (limit %d): %s" % (len(alive), limit, lockdir))
    if not bad:
        try:
            ad.headless(a.name, role.get("model"), role.get("effort"), "x", a.cwd)
        except NotImplementedError as e:
            bad.append(str(e))
    if bad:
        err(*bad)
        err("nothing started.")
        return 2
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if a.dry_run:
        print("ok: %s · %s · model %s · log %s · sha256 %s" % (a.name, role["tool"], role.get("model") or "default", log, sha))
        print("command: " + " ".join(shlex.quote(x) for x in
                                     ad.headless(a.name, role.get("model"), role.get("effort"), "<prompt>", a.cwd)))
        return 0
    runs = os.path.join(cfg["state_dir"], "runs")
    os.makedirs(runs, exist_ok=True)
    with registry.locked(cfg) as rows:
        rows.append({"name": a.name, "role": a.role or "", "tool": role["tool"], "model": role.get("model", ""),
                     "effort": role.get("effort", ""), "window": "headless", "native_id": "", "cwd": a.cwd,
                     "prompt_path": a.prompt, "prompt_sha256": sha, "log_path": log, "state": "running",
                     "started": stamp(), "ended": "", "note": ""})
    lock = os.path.join(lockdir, str(os.getpid()))
    with open(lock, "w") as f:
        f.write(a.name)
    try:
        stem = "%s_%s" % (now().strftime("%Y%m%d-%H%M%S"), re.sub(r"[^\w.-]", "_", a.name))
        t0 = time.time()
        r = run_once(a, ad, role, None, text, stem + "_start", runs)
        if not r["sid"] and ad.headless_id_from_store:
            hit = ad.find_session(a.cwd, cfg["prompt"]["first_line"].format(name=a.name), t0)
            if hit:
                r["sid"] = hit["id"]
                name_in_tool(ad, a.cwd, hit["id"], a.name)
        if r["sid"]:
            registry.update(cfg, a.name, native_id=r["sid"])
        steps = ["start exit %d %ds" % (r["rc"], r["secs"])]
        why, st, _ = read_status(cfg, log)
        fixes = 0
        while why and r["rc"] == 0 and r["sid"] and fixes < a.max_fix:
            fixes += 1
            msg = cfg["headless"]["fix_message"].format(log=log, why=why)
            r2 = run_once(a, ad, role, r["sid"], msg, "%s_fix%d" % (stem, fixes), runs)
            steps.append("fix%d exit %d %ds" % (fixes, r2["rc"], r2["secs"]))
            r = dict(r2, usage=r2["usage"] or r["usage"])
            why, st, _ = read_status(cfg, log)
        if r["rc"] != 0:
            result, code, state = "error · exit %d%s" % (r["rc"], " (timeout)" if r["rc"] == 124 else ""), 1, "failed"
        elif why:
            result, code, state = "stuck · status line still missing after %d fix(es)" % fixes, 3, "stuck"
        elif st == "stuck":
            result, code, state = "stuck · reported by the agent", 3, "stuck"
        else:
            result, code, state = "ok · state %s" % st, 0, st
        if not r["sid"]:
            result += " · no session id"
        note = "%s · %s · usage %s" % (" / ".join(steps), result, r["usage"] or "?")
        registry.update(cfg, a.name, native_id=r["sid"] or "", state=state, note=note,
                        ended=stamp() if state in ("done", "failed", "closed") else "")
        print("%s · id %s · %s" % (a.name, r["sid"] or "?", note))
        return code
    finally:
        if os.path.exists(lock):
            os.remove(lock)


def cmd_check(cfg, a):
    why, st, _ = read_status(cfg, os.path.expanduser(wsl_path(a.log)))
    print(why or "ok · " + st)
    return 1 if why else 0


def cmd_send(cfg, a):
    if a.file:
        try:
            with open(os.path.expanduser(wsl_path(a.file)), encoding="utf-8") as f:
                body = f.read()
        except (OSError, UnicodeDecodeError) as e:
            err("cannot read %s: %s" % (a.file, e), "nothing sent.")
            return 2
    else:
        body = a.text
    if a.dry_run:
        plan = dispatch.send_plan(cfg, a.name, body, sender=a.sender,
                                  src_path=os.path.expanduser(wsl_path(a.file)) if a.file else None)
        if plan.get("refused"):
            err("%s · refused · %s" % (a.name, plan["refused"]), "nothing sent.")
            return 2
        print("dry run: %s · window %s · %d bytes · id #%s" % (a.name, plan["window"], plan["bytes"], plan["id"]))
        print("verify: look for %r in %s transcript %s" % (plan["id"], plan["tool"], plan["native_id"] or "(no native id)"))
        print("input box now: %s" % (repr(plan["input"]) if plan["input"] is not None else "(not seen)"))
        if plan.get("spill"):
            print("longer than send.max_bytes: sent as a pointer to %s" % plan["spill"])
        print("----- text to paste -----")
        print(plan["text"])
        print("----- end -----")
        return 0
    src = os.path.expanduser(wsl_path(a.file)) if a.file else None
    res = dispatch.send(cfg, a.name, body, sender=a.sender, verify_seconds=a.verify, src_path=src, steer=a.steer)
    print("%s · %s" % (a.name, res))
    if res.result == "refused":
        return 2
    return 0 if res.ok else 3


def cmd_usage(cfg, a):
    rows = registry.load(cfg)
    if a.names:
        rows = [r for r in rows if r["name"] in a.names]
        missing = set(a.names) - {r["name"] for r in rows}
        if missing:
            err("not in the registry: " + ", ".join(sorted(missing)))
            return 2
    elif not a.all:
        rows = [r for r in rows if r["state"] in LIVE]
    out = [usage.measure(cfg, r) for r in rows]
    print(usage.render(cfg, out, md=a.md))
    return 3 if any(u["level"] for u in out) else 0


def cmd_inbox(cfg, a):
    if a.action == "restart":
        old, how, new = dispatch.restart_inbox(cfg)
        if new is None:
            err("inbox.lock is still held (pid %s); no new inbox started" % dispatch.lock_holder(cfg))
            return 1
        print(handover.fill(cfg["inbox"].get("restart_msg") or
                            "inbox restarted: old pid {old} ({how}), new pid {pid}",
                            {"old": old or "-", "how": how_word(cfg, how) if how else "-", "pid": new}), flush=True)
        stuck = dispatch.bypass_banner(cfg)
        if stuck:
            print(stuck, flush=True)
        return 0
    if a.action == "rotate":
        n = dispatch.rotate_inbox(cfg, force=True)
        print("moved %d line(s) to %s" % (n, dispatch.archive_dir(cfg)))
        return 0
    if a.action == "unread":
        txt = dispatch.format_unread(cfg)
        print(txt or (cfg["inbox"].get("unread_footer") or "unread {n}").format(n=0).split(";")[0])
        late = dispatch.reply_after_log_banner(cfg)
        if late:
            print(late)
        return 0
    if a.action == "ack":
        if not a.ids and not a.all_before:
            err("ack needs ids or --all-before HH:MM", "nothing acked.")
            return 2
        if a.all_before and not re.match(r"^\d{1,2}:\d{2}$", a.all_before):
            err("--all-before wants HH:MM", "nothing acked.")
            return 2
        done, unknown = dispatch.ack(cfg, [i.lstrip("#") for i in a.ids], before=a.all_before)
        print("acked %d: %s" % (len(done), " ".join(done) or "-"))
        if unknown:
            err("unknown id(s): " + " ".join(unknown))
        left = len(dispatch.unread(cfg))
        print((cfg["inbox"].get("unread_footer") or "unread {n}").format(n=left) if left else "unread 0")
        return 2 if unknown else 0
    if a.ids or a.all_before:
        err("ids / --all-before go with `inbox ack`", "nothing done.")
        return 2
    if a.wake and not a.once and session_identity(cfg) == "worker":
        # only the operator keeps a waker: a worker's would replace the operator's (one waker
        # per config) and take the operator's messages
        print(handover.fill(cfg["inbox"].get("not_operator_waker") or
                            "you are not the operator ({name}); no inbox --wake needed, nothing started",
                            {"name": os.environ.get("SHEPHERD_NAME") or os.environ.get("SHEPHERD_ROLE") or "-"}),
              flush=True)
        return 0
    if a.wake and not a.once:
        # the waker: registered in waker.json while it waits (the operator's Stop hook and the first
        # line of every command look there), removed when it exits; its last line says how to re-arm
        # one waker at a time: take waker.lock; an older waker on this config is replaced
        replaced = []

        def by_newer(*_):
            replaced.append(1)
            sys.exit(0)
        signal.signal(signal.SIGUSR1, by_newer)
        lock_fd, old = dispatch.take_waker_lock(cfg)
        if old:
            print(handover.fill(cfg["inbox"].get("waker_replaced_msg") or
                                "replaced the waiting inbox --wake (pid {old}); this one waits now",
                                {"old": ", ".join(map(str, old))}), flush=True)
        dispatch.write_waker(cfg, min(a.interval or cfg["inbox"]["interval"], 5))
        for sig in (signal.SIGTERM, signal.SIGHUP):
            signal.signal(sig, lambda *_: sys.exit(0))
        try:
            return _inbox_run(cfg, a)
        finally:
            dispatch.clear_waker(cfg)
            if replaced:
                print(cfg["inbox"].get("waker_gone_line") or
                      "replaced by a newer inbox --wake; nothing to do, do not re-arm", flush=True)
            else:
                try:
                    late = dispatch.reply_after_log_banner(cfg)
                except Exception:          # a hint never keeps the waker from saying how to re-arm
                    late = ""
                if late:
                    print(late, flush=True)
                print(cfg["inbox"].get("rearm_line") or "re-arm: shepherd inbox --wake (as a background job)",
                      flush=True)
            os.close(lock_fd)
    return _inbox_run(cfg, a)


def _inbox_run(cfg, a):
    fd = None
    if not a.once:
        if a.wake:
            dispatch.ensure_inbox(cfg)
        # one looping inbox at a time: a second one (e.g. started again with `&`) would double every line
        fd, holder = dispatch.inbox_lock(cfg)
        if fd is None and a.wake:
            # another inbox scans: only watch the inbox file for lines that need the operator
            print("inbox running (pid %s); watching %s for lines that need you" % (holder, cfg["inbox"]["file"]),
                  flush=True)
            try:
                if dispatch.wake_watch(cfg, a.interval) is not None:
                    return 0
            except KeyboardInterrupt:
                return 0
            fd, holder = dispatch.inbox_lock(cfg)
        if fd is None:
            print("inbox already running (pid %s); not starting a second one" % holder)
            return 0
    try:
        dispatch.inbox_loop(cfg, interval=a.interval, once=a.once, from_start=a.from_start, wake=a.wake)
    except KeyboardInterrupt:
        pass
    finally:
        if fd is not None:
            os.close(fd)
    return 0


def release_name(cfg, name):
    """A reserved name that was never started: mark it released (the row stays, as a record).
    -> "" or why not."""
    with registry.locked(cfg) as rows:
        r = registry.find(rows, name)
        if r is None:
            return "%s is not in the registry" % name
        if r["state"] != "reserved":
            return "%s is %s, not reserved; only a reserved name can be released" % (name, r["state"])
        r["state"] = "released"
        r["ended"] = stamp()
        r["note"] = (r["note"] + "; " if r["note"] else "") + "released " + r["ended"]
    return ""


def old_reserved(cfg, hours=24, rows=None):
    """Reserved rows older than `hours`: names held but never started. -> [(row, age in hours)]."""
    out = []
    for r in registry.load(cfg) if rows is None else rows:
        if r["state"] != "reserved":
            continue
        try:
            t = datetime.datetime.fromisoformat(r["started"])
        except (TypeError, ValueError):
            continue
        if t.tzinfo is None:
            t = t.astimezone()
        age = (now() - t).total_seconds() / 3600
        if age > hours:
            out.append((r, age))
    return out


def cmd_name(cfg, a):
    if a.release:
        if a.dry_run:
            r = registry.find(registry.load(cfg), a.release)
            why = "" if r and r["state"] == "reserved" else \
                ("%s is not in the registry" % a.release if r is None else "%s is %s, not reserved" % (a.release, r["state"]))
        else:
            why = release_name(cfg, a.release)
        if why:
            err(why, "nothing released.")
            return 2
        print("%s %s" % ("would release" if a.dry_run else "released", a.release))
        return 0
    if not a.line:
        err("--line is needed to make a name (or --release NAME)")
        return 2
    role, _ = resolve_role(cfg, a) if (a.role or a.tool) else ({}, None)
    if a.role and not role:
        err("unknown role %r (configured: %s)" % (a.role, ", ".join(cfg["roles"])))
        return 2
    tool = (role or {}).get("tool")
    try:
        if a.reserve and not a.dry_run:
            name = naming.reserve(cfg, a.line, a.card, a.desc, tool, a.role, stamp())
        else:
            name = naming.next_name(cfg, registry.load(cfg), a.line, a.card, a.desc, tool)
    except naming.MakeNameError as e:
        err(str(e))
        return 2
    print(name)
    a.name_out = name
    return 0


def unknown_word(cfg, word):
    """What is wrong with a status word the config does not know, or ""."""
    if config.state_of(cfg, word):
        return ""
    return "unknown status word %r (known: %s)" % (" ".join(word.split()), ", ".join(cfg["status"]["aliases"]))


def stamp_line(cfg, word, note, name=None):
    """-> (line, problem or None). An unknown word is no problem here (cmd_stamp warns)."""
    sc = cfg["status"]
    t = now()
    if sc.get("timezone"):
        try:
            from zoneinfo import ZoneInfo
            t = t.astimezone(ZoneInfo(sc["timezone"]))
        except Exception as e:      # unknown zone, no tz data
            return "", "status.timezone %r: %s" % (sc["timezone"], e)
    word = " ".join(word.split())
    if not word:
        return "", "give a status word"
    name = name or os.environ.get("SHEPHERD_NAME") or ""
    tpl = sc.get("stamp") or "[status {time}] {word} · {note}"
    if name and sc.get("stamp_shared"):
        rows = registry.load(cfg)
        me = registry.find(rows, name)
        if me and me["log_path"] and name in dispatch.shared_logs(
                [r for r in rows if r["state"] in LIVE or r["name"] == name]).get(os.path.abspath(me["log_path"]), []):
            tpl = sc["stamp_shared"]
    ids = dispatch.short_ids(cfg, name) if name else [""]
    line = handover.fill(tpl, {"time": t.strftime("%H:%M"), "date": t.strftime("%Y-%m-%d"), "word": word,
                               "note": " ".join(note.split()) or "-", "name": name or "-", "code": ids[-1] or "-"})
    m = re.search(sc["line_re"], line)
    if not m or config.state_of(cfg, m.group("word")) != config.state_of(cfg, word):
        return "", "status.stamp gives %r, which status.line_re does not read back; fix the config" % line
    return line, None


def cmd_relog(cfg, a):
    """Point a registered session at the log it really writes (the status check and inbox read that one)."""
    if not registry.find(registry.load(cfg), a.name):
        err("not registered: %s" % a.name)
        return 2
    path = os.path.abspath(os.path.expanduser(a.log))
    if not os.path.isfile(path):
        err("no such file: %s; nothing changed" % path)
        return 2
    old = registry.update(cfg, a.name, log_path=path)
    print("%s · log %s" % (a.name, old["log_path"]))
    return 0


def cmd_reopen(cfg, a):
    r = registry.find(registry.load(cfg), a.name)
    if not r:
        err("not registered: %s" % a.name)
        return 2
    if r["state"] != "done":
        err("%s is %s, not done; nothing changed" % (a.name, r["state"]))
        return 2
    dispatch.mark_reopened(cfg, a.name, a.sender or os.environ.get("SHEPHERD_NAME") or "human")
    print("%s · done -> running" % a.name)
    return 0


def cmd_stamp(cfg, a):
    text = " ".join(a.text)
    parts = re.split(r"\s*·\s*", text, 1)
    word, note = parts[0], (parts[1] if len(parts) > 1 else "")
    line, why = stamp_line(cfg, word, note, a.name)
    odd = unknown_word(cfg, word) if not why else ""
    if why or (odd and a.strict):
        err(why or odd + "; nothing written (--strict)")
        return 2
    log = a.log
    if not log:
        me = registry.find(registry.load(cfg), a.name or os.environ.get("SHEPHERD_NAME") or "")
        log = me["log_path"] if me and me["log_path"] else ""
        if log:
            print("log from the registry: %s" % log, file=sys.stderr)
    if log:
        p = os.path.expanduser(wsl_path(log))
        try:
            with open(p, "a+", encoding="utf-8") as fh:
                fh.seek(0, os.SEEK_END)
                fh.write(("\n" if fh.tell() else "") + line + "\n")
        except OSError as e:
            err("cannot write %s: %s" % (p, e))
            return 1
    print(line)
    if odd:
        print("warning: %s; written as it is, but status and inbox do not read it as a state" % odd, file=sys.stderr)
    return 0


def cmd_notify(cfg, a):
    sender = a.sender or os.environ.get("SHEPHERD_NAME")
    if not sender:
        err("who is this from? pass --from NAME (sessions started by shepherd have $SHEPHERD_NAME)")
        return 2
    text = " ".join(a.text).strip()
    if not text:
        err("nothing to say")
        return 2
    print("- %s %s" % (now().strftime("%H:%M"), dispatch.notify(cfg, sender, text)))
    if not registry.find(registry.load(cfg), sender):
        print("note: %s is not in the registry" % sender, file=sys.stderr)
    return 0


# ---------------------------------------------------------------- main
def parser():
    ap = argparse.ArgumentParser(prog="shepherd", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", help="JSON config file")
    ap.add_argument("--version", action="version", version="shepherd-dispatch " + __version__)
    sub = ap.add_subparsers(dest="cmd")
    sub.required = True

    def common(p):
        p.add_argument("--name", required=True, help="session name; with start: auto = the next name (--line --card --desc)")
        p.add_argument("--line", help="with --name auto: the line prefix (naming.make)")
        p.add_argument("--card", help="with --name auto: the card / ticket")
        p.add_argument("--desc", help="with --name auto: a short description")
        p.add_argument("--role")
        p.add_argument("--tool")
        p.add_argument("--model")
        p.add_argument("--effort")
        p.add_argument("--prompt", required=True)
        p.add_argument("--cwd", help="working directory (default: start.cwd / the role's cwd / operator.cwd from the config, else the current one)")
        p.add_argument("--log", help="session log path (default: taken from the prompt)")
        p.add_argument("--force", action="store_true", help="start even if the name is registered and not closed")
        p.add_argument("-n", "--dry-run", action="store_true")

    s = sub.add_parser("up", help="create today's tmux session and resume live sessions (operator in window 0 only with operator.in_tmux)")
    s.add_argument("--name", help="operator session name (default operator.name)")
    s.add_argument("--no-resume", action="store_true", help="do not resume other live sessions")
    s.add_argument("--nudge", action="store_true", help="nudge resumed sessions (see resume --nudge)")
    s.add_argument("--wait", type=int, help="seconds to wait for the operator's session file")
    s.add_argument("-n", "--dry-run", action="store_true")
    s.set_defaults(fn=cmd_up)

    s = sub.add_parser("op", help="run the operator in this terminal: resume today's, or start the next one "
                                  "(no config yet: first-time setup)")
    s.add_argument("--print", action="store_true", help="print the command it would run; start and write nothing")
    s.add_argument("--lang", help="first-time setup only: en, zh or de (else it asks)")
    s.set_defaults(fn=cmd_op)

    s = sub.add_parser("init", help="first-time setup: --defaults writes a minimal config without questions; "
                                    "without it, the operator sets things up with you")
    s.add_argument("--defaults", action="store_true", help="no questions: probe the machine, write a minimal config")
    s.add_argument("--lang", help="en, zh or de (questions, templates, status words)")
    s.add_argument("--answers", help="(the operator) write config and templates from this answers file")
    s.add_argument("--finish", action="store_true", help="(the operator) mark setup done after the trial session")
    s.add_argument("--force", action="store_true", help="replace an existing config (a backup is kept)")
    s.add_argument("--print", action="store_true", help="show what would start; write nothing")
    s.set_defaults(fn=firstrun.cmd_init)

    s = sub.add_parser("attach", help="open the tmux session in use (no name needed)")
    s.add_argument("session", nargs="?", help="a tmux session name (default: the one `up` made, else today's)")
    s.add_argument("--print", action="store_true", help="print the tmux command instead of running it")
    s.set_defaults(fn=cmd_attach)

    s = sub.add_parser("doctor", help="check tmux, agent CLIs, config, state dir, operator skill")
    s.set_defaults(fn=cmd_doctor)

    s = sub.add_parser("skill", help="install the operator skill for Claude Code (or print where it is)")
    s.add_argument("action", choices=["install", "path"])
    s.add_argument("--dest", help="where to install (default ~/.claude/skills/shepherd-operator)")
    s.add_argument("--force", action="store_true", help="replace a different copy (the old one is backed up)")
    s.set_defaults(fn=cmd_skill)

    s = sub.add_parser("start", help="start a session in a tmux window and register it")
    common(s)
    s.add_argument("--print-name", action="store_true",
                   help="for scripts: stdout is only the session name, one line, once the session is started "
                        "(exit code says whether it was verified); nothing on stdout when nothing started; "
                        "everything else on stderr")
    s.add_argument("--wait", type=int, help="seconds to wait for the session file (default start.wait_seconds)")
    s.set_defaults(fn=cmd_start)

    s = sub.add_parser("name", help="the next session name from naming.make (--reserve holds it in the registry)")
    s.add_argument("--line", help="the line prefix (needed unless --release)")
    s.add_argument("--card", default="")
    s.add_argument("--desc", default="")
    s.add_argument("--role", help="role whose tool gives the name suffix")
    s.add_argument("--tool", help="tool that gives the name suffix (default naming.make.default_tool)")
    s.add_argument("--model", help=argparse.SUPPRESS)
    s.add_argument("--effort", help=argparse.SUPPRESS)
    s.add_argument("--reserve", action="store_true", help="hold the name in the registry (state reserved)")
    s.add_argument("--release", metavar="NAME", help="give back a reserved name that was never started "
                                                     "(state released; the row stays as a record)")
    s.add_argument("--print-name", action="store_true", help="stdout: the name only, one line (errors on stderr)")
    s.add_argument("-n", "--dry-run", action="store_true", help="only print the name, never reserve")
    s.set_defaults(fn=cmd_name)

    s = sub.add_parser("stamp", help="print a status line with the real time (status.stamp); --log also appends it")
    s.add_argument("text", nargs="+", help="WORD [· NOTE]")
    s.add_argument("--log", help="also append the line to this log")
    s.add_argument("--name", help="session name (default $SHEPHERD_NAME)")
    s.add_argument("--strict", action="store_true", help="refuse (exit 2, nothing written) a word that is not in "
                                                         "status.aliases, instead of a warning")
    s.set_defaults(fn=cmd_stamp)

    s = sub.add_parser("reopen", help="done -> running in the registry (no paste), so send takes it again")
    s.add_argument("name")
    s.add_argument("--from", dest="sender", help="who reopened it (default $SHEPHERD_NAME)")
    s.set_defaults(fn=cmd_reopen)

    s = sub.add_parser("relog", help="change the log a session is registered with (when it writes another one)")
    s.add_argument("name")
    s.add_argument("log")
    s.set_defaults(fn=cmd_relog)

    s = sub.add_parser("notify", help="tell the operator: one marked line in the inbox (wakes `inbox --wake`)")
    s.add_argument("text", nargs="+")
    s.add_argument("--from", dest="sender", help="sender (default $SHEPHERD_NAME)")
    s.set_defaults(fn=cmd_notify)

    s = sub.add_parser("status", help="read status lines from logs into the registry")
    s.add_argument("names", nargs="*")
    s.add_argument("-v", "--verbose", action="store_true", help="also print the raw status line")
    s.set_defaults(fn=cmd_status)

    s = sub.add_parser("ls", help="print the registry")
    s.add_argument("--all", action="store_true", help="include closed / failed")
    s.add_argument("--long", action="store_true", help="all columns")
    g = s.add_mutually_exclusive_group()
    g.add_argument("--md", action="store_true")
    g.add_argument("--tsv", action="store_true")
    s.set_defaults(fn=cmd_ls)

    s = sub.add_parser("close", help="stop a session's running turn, close its tmux window, mark it closed "
                                     "(exit 3: the turn could not be stopped)")
    s.add_argument("name")
    s.add_argument("--keep-window", action="store_true")
    s.add_argument("--note")
    s.add_argument("--force", action="store_true",
                   help="close even when it replied after its log was last written (inbox.reply_after_log_minutes); "
                        "also ends commands an OpenCode session left in the background")
    s.set_defaults(fn=cmd_close)

    s = sub.add_parser("eod", help="end-of-day list; --handover walks the operator's hand-over checklist")
    s.add_argument("--md", action="store_true")
    s.add_argument("--handover", action="store_true",
                   help="then walk the hand-over checklist: fill the next launch prompt, point the config at it, "
                        "check, mark the operator handed-over; stops at the first gap")
    s.add_argument("-n", "--dry-run", action="store_true", help="with --handover: check and show, write nothing")
    s.add_argument("--ignore-window", action="append", default=[], help="window name to leave out (repeatable)")
    s.set_defaults(fn=cmd_eod)

    s = sub.add_parser("backfill", help="fill in missing native ids from the tools' own session stores (-n: only list)")
    s.add_argument("names", nargs="*", help="these rows (also ones that have an id: checked / replaced); default: every row without one")
    s.add_argument("-n", "--dry-run", action="store_true")
    s.set_defaults(fn=cmd_backfill)
    s = sub.add_parser("resume", help="reopen registered sessions by native id after a reboot")
    s.add_argument("names", nargs="*")
    s.add_argument("--all-live", action="store_true", help="every session whose state is not done / closed / failed")
    s.add_argument("--from-file", help="session names, one per line (# comments), added to the names given")
    s.add_argument("--gap", type=float, help="seconds between two starts in a wave (default resume.gap_seconds)")
    s.add_argument("--parallel", type=int, help="sessions per wave, each wave checked before the next "
                                                "(default resume.parallel)")
    s.add_argument("--max", type=int, help="at most this many this call (default resume.max_batch, 0 = all)")
    s.add_argument("--send", metavar="FILE", help="once a resumed window is ready, send this file to it "
                                                  "(as `shepherd send`, verified)")
    s.add_argument("--force", action="store_true", help="open a new window even if the old one is still open")
    s.add_argument("--nudge", action="store_true", help="after resuming, type resume.nudge into each window")
    s.add_argument("--nudge-text", help="text to type instead of resume.nudge ({name}, {log})")
    s.add_argument("--nudge-wait", type=float, help="seconds before the nudge (default resume.nudge_wait)")
    s.add_argument("-n", "--dry-run", action="store_true")
    s.set_defaults(fn=cmd_resume)

    s = sub.add_parser("run", help="headless run; resume once to ask for a missing status line")
    common(s)
    s.add_argument("--timeout", type=int)
    s.add_argument("--net", action="store_true", help="codex: allow network in the sandbox")
    s.add_argument("--add-dir", action="append", default=[], help="extra writable directory")
    s.add_argument("--claude-mode", default="auto", help="claude --permission-mode (default auto)")
    s.add_argument("--max-fix", type=int)
    s.add_argument("--limit", type=int, help="max headless sessions at once (default headless.limit)")
    s.set_defaults(fn=cmd_run)

    s = sub.add_parser("check", help="check one log's last status line")
    s.add_argument("--log", required=True)
    s.set_defaults(fn=cmd_check)
    s = sub.add_parser("send", help="paste a message into a session's window and verify it arrived")
    s.add_argument("name")
    g = s.add_mutually_exclusive_group(required=True)
    g.add_argument("--file")
    g.add_argument("--text")
    s.add_argument("--from", dest="sender", help="sender name in the header (default send.sender)")
    s.add_argument("--verify", type=float, help="seconds to wait for the transcript (default send.verify_seconds)")
    s.add_argument("--steer", action="store_true", default=None,
                   help="Hermes only: put the message into the running turn instead of its queue (default send.hermes_busy)")
    s.add_argument("-n", "--dry-run", action="store_true",
                   help="print the full text, target window and the id to verify by; paste nothing, press nothing")
    s.set_defaults(fn=cmd_send)

    s = sub.add_parser("usage", help="context use and error counts of live sessions, with hand-over advice")
    s.add_argument("names", nargs="*")
    s.add_argument("--all", action="store_true", help="include done / closed sessions")
    s.add_argument("--md", action="store_true", help="Markdown table")
    s.set_defaults(fn=cmd_usage)

    s = sub.add_parser("inbox", help="scan live sessions' logs into the inbox file; deliver relays")
    s.add_argument("action", nargs="?", choices=["unread", "ack", "rotate", "restart"],
                   help="unread: every marked line not acked yet; ack: tick them (ids or --all-before); "
                        "rotate: move old lines to the archive now (inbox.archive_days); "
                        "restart: stop the resident inbox (TERM, KILL, locks moved aside if it cannot "
                        "die) and start a new one")
    s.add_argument("ids", nargs="*", help="with ack: the ids shown by `inbox unread`")
    s.add_argument("--all-before", metavar="HH:MM", help="with ack: every unread line written before HH:MM")
    s.add_argument("--once", action="store_true", help="one pass, then exit")
    s.add_argument("--interval", type=float)
    s.add_argument("--wake", action="store_true", help="exit after the first pass that finds a done / stuck status or a keyword line (run it as a background job of the operator agent: the exit wakes it)")
    s.add_argument("--from-start", action="store_true", help="first pass rereads whole logs, also those read before (new logs are always read from the top)")
    s.set_defaults(fn=cmd_inbox)
    return ap


# Never start the background inbox: inbox itself, setup, and what sessions run to report.
NO_AUTOSTART = ("inbox", "init", "stamp", "notify", "check", "hook", "skill")


def inside_worker(cfg):
    """Run from inside a session shepherd started (not the operator): a background inbox started
    there would live in that session's process group / memory limit, so it is not started."""
    me = os.environ.get("SHEPHERD_NAME")
    if not me:
        return False
    r = registry.find(registry.load(cfg), me)
    return not (r and r["role"] == cfg["operator"]["role"])


def _free_text(argv):
    """stamp / notify: every word that is not one of their own options is text, also words
    starting with "-" (e.g. `shepherd stamp done · resume with claude --resume X`), so the text
    needs no quotes. The text goes after "--" to keep argparse off it."""
    argv = list(sys.argv[1:] if argv is None else argv)
    own = {"stamp": ("--log", "--name"), "notify": ("--from",)}
    flags = {"stamp": ("--strict",)}
    i = 0
    while i < len(argv) and argv[i].startswith("-"):
        i += 2 if argv[i] == "--config" else 1
    if i >= len(argv) or argv[i] not in own or "-h" in argv[i + 1:] or "--help" in argv[i + 1:]:
        return argv
    head, opts, text = argv[:i + 1], [], []
    rest = argv[i + 1:]
    j = 0
    while j < len(rest):
        w = rest[j]
        if w in own[argv[i]] and j + 1 < len(rest):
            opts += [w, rest[j + 1]]
            j += 2
            continue
        if w in flags.get(argv[i], ()) or any(w.startswith(o + "=") for o in own[argv[i]]):
            opts.append(w)
        elif w != "--":
            text.append(w)
        j += 1
    return head + opts + ["--"] + text


def operator_live(cfg):
    """An operator is registered and not closed / done / failed (handed-over operators are done)."""
    role = cfg["operator"]["role"]
    return any(r["role"] == role and r["state"] not in ("closed", "done", "failed")
               for r in registry.load(cfg))


def no_waker(cfg):
    """-> why, when an operator is registered and no `inbox --wake` waits; else ""."""
    try:
        if not operator_live(cfg):
            return ""
    except (OSError, ValueError, KeyError):
        return ""
    return dispatch.waker_alive(cfg)


HOOK_SNIPPET = ('{"hooks": {"Stop": [{"hooks": [{"type": "command", "timeout": 15, "command": '
                '"[ -z \\"${SHEPHERD_ROLE:-}\\" ] || shepherd hook stop"}]}]}}')


def hook_stop(cfg, data, env=None):
    """Claude Code Stop hook for the operator. -> the reason to block, or None to let it stop.
    Acts only on the operator (session_identity: its role AND its registered name; `op` sets both):
    other sessions, also one that inherited the operator's role, are never held."""
    env = os.environ if env is None else env
    inb = cfg["inbox"]
    if env.get("SHEPHERD_ROLE", "") != cfg["operator"]["role"] or not inb.get("stop_hook", True):
        return None
    if session_identity(cfg, env) != "operator":
        return None
    deadline = time.time() + float(inb.get("stop_hook_wait", 3) or 0)
    why = dispatch.waker_alive(cfg)
    while why and time.time() < deadline:     # a waker started a moment ago registers within a second
        time.sleep(0.2)
        why = dispatch.waker_alive(cfg)
    p = os.path.join(cfg["state_dir"], "stop_hook.json")
    sid = str(data.get("session_id") or "")
    try:
        with open(p, encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {}
    if not why:
        if st.get("n"):
            with open(p, "w", encoding="utf-8") as fh:
                json.dump({}, fh)
        return None
    n = (st.get("n", 0) if st.get("sid") == sid and data.get("stop_hook_active") else 0) + 1
    limit = int(inb.get("stop_hook_max_blocks", 3) or 0)
    if limit and n > limit:
        n, why = 0, None                      # never hold it forever: let go, start counting again
    os.makedirs(cfg["state_dir"], exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"sid": sid, "n": n}, fh)
    if why is None:
        return None
    return (inb.get("stop_hook_msg") or "inbox waker not running ({why})").format(why=why)


def hook_main(args):
    """`shepherd hook stop`: reads the hook's JSON on stdin; prints {"decision": "block", ...} or
    nothing. Exits 0 always: a broken hook must never hold the operator. `shepherd hook snippet`:
    the settings.json entry."""
    if args[:1] == ["snippet"]:
        print(HOOK_SNIPPET)
        return 0
    if args[:1] != ["stop"] or not os.environ.get("SHEPHERD_ROLE"):
        return 0
    try:
        signal.signal(signal.SIGALRM, lambda *_: os._exit(0))
        signal.alarm(10)
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
        data = json.loads(raw) if raw.strip() else {}
        cfg = config.load(None)
        why = hook_stop(cfg, data if isinstance(data, dict) else {})
        signal.alarm(0)
        if why:
            print(json.dumps({"decision": "block", "reason": why}, ensure_ascii=False), flush=True)
    except BaseException:                       # noqa: anything at all -> let it stop
        pass
    return 0


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["hook"]:
        return hook_main(args[1:])
    a = parser().parse_args(_free_text(argv))
    if not getattr(a, "print_name", False):
        return _run(a)
    # --print-name: everything else goes to stderr; stdout gets the session name, one line, only
    # when it is real (a name made, or a session started), else nothing
    real = sys.stdout
    a.name_out = ""
    sys.stdout = sys.stderr
    try:
        code = _run(a)
    finally:
        sys.stdout = real
    if a.name_out:
        print(a.name_out, flush=True)
    return code


def _run(a):
    cfg = config.load(a.config)
    if getattr(a, "wait", 0) is None:
        a.wait = cfg["start"]["wait_seconds"]
    if getattr(a, "max_fix", 0) is None:
        a.max_fix = cfg["headless"]["max_fix"]
    if a.cmd not in NO_AUTOSTART and not inside_worker(cfg) \
            and cfg.get("_path") and not firstrun.setup_stage(cfg):
        got = dispatch.ensure_inbox(cfg)
        if got and len(got) > 3 and got[2] and got[3]:
            print(handover.fill(cfg["inbox"].get("hung_replaced_msg") or
                                "the inbox (pid {old}) was hung ({why}); {how} it and started a new one (pid {pid})",
                                {"pid": got[0], "old": got[2], "why": got[1], "how": how_word(cfg, got[3])}),
                  file=sys.stderr, flush=True)
        elif got and len(got) > 2 and got[2]:
            print(handover.fill(cfg["inbox"].get("replaced_msg") or "inbox replaced (old pid {old})",
                                {"pid": got[0], "old": got[2]}), file=sys.stderr, flush=True)
        elif got:
            print(handover.fill(cfg["inbox"].get("autostart_msg") or "inbox started (pid {pid})",
                                {"pid": got[0], "why": got[1]}), file=sys.stderr, flush=True)
    if a.cmd in ("ls", "status") and cfg.get("_path") and not firstrun.setup_stage(cfg) \
            and not getattr(a, "tsv", False) and not getattr(a, "md", False):
        wk = dispatch.waker_pids(cfg)
        if len(wk) > 1:
            print(handover.fill(cfg["inbox"].get("many_wakers_banner") or
                                "{n} inbox --wake are waiting (pids {pids}); one is enough: start one more "
                                "`shepherd inbox --wake` in the background and it replaces them all",
                                {"n": len(wk), "pids": " ".join(map(str, wk))}), flush=True)
    if a.cmd not in NO_AUTOSTART and cfg["inbox"].get("warn_no_waker", True) and cfg.get("_path") \
            and not firstrun.setup_stage(cfg) and not inside_worker(cfg) \
            and not getattr(a, "tsv", False) and not getattr(a, "md", False):
        why = no_waker(cfg)
        if why:
            print((cfg["inbox"].get("no_waker_banner") or "NOBODY WAITS ON THE INBOX ({why})").format(why=why),
                  flush=True)
    if a.cmd in ("ls", "status", "up", "op") and cfg.get("_path") and not firstrun.setup_stage(cfg) \
            and not getattr(a, "tsv", False) and not getattr(a, "md", False):
        lost = cannot_resume(cfg)
        if lost:
            print((cfg["resume"].get("cannot_ls_banner") or "{n} registered session(s) cannot be resumed after a "
                   "reboot ({names}): shepherd backfill -n").format(
                n=len(lost), names=", ".join("%s: %s" % (r["name"], w) for r, w in lost)), flush=True)
        for banner in (dispatch.alert_banner(cfg), dispatch.unread_banner(cfg)):
            if banner:
                print(banner, flush=True)
        if a.cmd != "status":           # status says it per row
            late = dispatch.reply_after_log_banner(cfg)
            if late:
                print(late, flush=True)
    if a.cmd in ("ls", "status", "eod", "up", "op") and cfg["inbox"]["warn_dead"] \
            and cfg.get("_path") and not firstrun.setup_stage(cfg) \
            and not getattr(a, "tsv", False) and not getattr(a, "md", False):
        why = dispatch.inbox_alive(cfg)
        if why:
            print(cfg["inbox"]["dead_banner"]
                  .format(why=why, cmd=cfg["inbox"]["start_cmd"]),
                  flush=True)
        stuck = dispatch.bypass_banner(cfg)
        if stuck:
            print(stuck, flush=True)
    for attempt in (1, 2):
        try:
            return a.fn(cfg, a)
        except BadName as e:
            err(str(e), "nothing started.")
            return 2
        except dispatch.TmuxHung as e:
            err(str(e))
            return 1
        except registry.LockBusy as e:
            hung = dispatch.inbox_hung(cfg)
            if attempt == 1 and hung and e.pid == hung:
                # the holder is our own resident inbox and it is hung: replace it, then try once more
                how = dispatch.stop_inbox(cfg, hung)["how"]
                print(handover.fill(cfg["inbox"].get("hung_stopped_msg") or
                                    "the lock was held by the hung inbox (pid {old}); {how} it, trying again",
                                    {"old": hung, "how": how_word(cfg, how)}), file=sys.stderr, flush=True)
                if not inside_worker(cfg) and a.cmd not in NO_AUTOSTART:
                    dispatch.ensure_inbox(cfg)
                continue
            return lock_busy(cfg, e)


def how_word(cfg, how):
    return (cfg["inbox"].get("how_words") or {}).get(how) or how


def lock_busy(cfg, e):
    """Say who holds the lock and for how long; exit code 5."""
    what = dispatch.describe_pid(cfg, e.pid)
    hint = ("shepherd inbox restart" if "inbox" in what else
            "look at it without ps: timeout 1 cat /proc/%s/wchan" % e.pid)
    msg = (cfg.get("registry") or {}).get("lock_busy_msg") or \
        "{file} lock held by pid {pid} ({what}) for {secs}s; nothing done. Next: {hint}"
    err(handover.fill(msg, {"file": os.path.basename(e.lock_path).replace(".lock", ""), "pid": e.pid or "?",
                            "what": what, "secs": int(round(e.waited)), "hint": hint}))
    return 5


if __name__ == "__main__":
    sys.exit(main())
