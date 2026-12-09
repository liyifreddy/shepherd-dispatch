"""`shepherd usage`: how full each live session's context is, and how often it got stuck or was sent back.

Context: the newest usage record in the tool's own transcript (Claude Code jsonl: message.usage of the
last assistant line; OpenCode: tokens of the last assistant message). If none can be read, tokens are
estimated from the transcript size and marked "est". The window comes from usage.windows (by model).
Errors: lines in the session's log matching usage.stuck_keywords (plus status lines in state stuck)
and usage.sent_back_keywords.
"""
import json
import os
import re
import sqlite3

from . import adapters, config

TAIL = 512 * 1024


def window_for(cfg, model):
    for pat, n in cfg["usage"]["windows"]:
        if re.search(pat, model or ""):
            return int(n)
    return 0


def _claude_tokens(path):
    """-> (tokens or None, model). Reads only the tail of the file."""
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        fh.seek(max(0, size - TAIL))
        lines = fh.read().decode("utf-8", "replace").splitlines()
    for line in reversed(lines):
        if '"usage"' not in line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        msg = o.get("message") if isinstance(o, dict) and isinstance(o.get("message"), dict) else {}
        u = msg.get("usage")
        if o.get("type") == "assistant" and isinstance(u, dict):
            n = sum(int(u.get(k) or 0) for k in ("input_tokens", "cache_creation_input_tokens",
                                                  "cache_read_input_tokens", "output_tokens"))
            if n:
                return n, msg.get("model", "")
    return None, ""


def _tables(c):
    return {n for (n,) in c.execute("select name from sqlite_master where type = 'table'")}


def _oc_tokens_of(m):
    """(tokens, model) of one assistant message dict (v1: modelID / providerID; v2: model {id, providerID})."""
    t = m.get("tokens") if isinstance(m, dict) else None
    if not isinstance(t, dict):
        return 0, ""
    cache = t.get("cache") or {}
    n = sum(int(t.get(k) or 0) for k in ("input", "output", "reasoning")) \
        + int(cache.get("read") or 0) + int(cache.get("write") or 0)
    mo = m.get("model")
    if isinstance(mo, dict) and mo.get("id"):
        model = "%s/%s" % (mo.get("providerID", ""), mo["id"]) if mo.get("providerID") else mo["id"]
    elif m.get("modelID"):
        model = "%s/%s" % (m.get("providerID", ""), m["modelID"])
    else:
        model = ""
    return n, model


def _opencode_tokens(db, sid):
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
    try:
        tabs = _tables(c)
        rows = []
        if "session_message" in tabs:     # opencode 2.x
            rows = c.execute("select data from session_message where session_id = ? and type = 'assistant' "
                             "order by seq desc limit 50", (sid,)).fetchall()
        if not rows and "message" in tabs:
            rows = c.execute("select data from message where session_id = ? order by time_created desc",
                             (sid,)).fetchall()
            rows = [(d,) for (d,) in rows if '"assistant"' in d]
    finally:
        c.close()
    for (d,) in rows:
        try:
            m = json.loads(d)
        except ValueError:
            continue
        n, model = _oc_tokens_of(m)
        if n:
            return n, model
    return None, ""


def _opencode_bytes(db, sid):
    c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
    try:
        tabs = _tables(c)
        n = 0
        for tab in ("session_message", "part"):
            if tab in tabs:
                n += c.execute("select coalesce(sum(length(data)), 0) from %s where session_id = ?" % tab,
                               (sid,)).fetchone()[0]
        return n
    finally:
        c.close()


def context(cfg, r):
    """-> (tokens or None, estimated?, model seen, note)."""
    sid = r.get("native_id")
    if not sid:
        return None, False, "", "no native id"
    try:
        ad = adapters.get(cfg, r["tool"])
    except SystemExit as e:
        return None, False, "", str(e)
    bpt = float(cfg["usage"].get("bytes_per_token") or 8)
    try:
        if hasattr(ad, "projects_dir"):
            f = os.path.join(ad.projects_dir(r["cwd"]), sid + ".jsonl")
            if not os.path.isfile(f):
                return None, False, "", "transcript not found"
            n, model = _claude_tokens(f)
            if n:
                return n, False, model, ""
            return int(os.path.getsize(f) / bpt), True, "", "no usage field; from file size"
        if hasattr(ad, "db_path"):
            db = ad.db_path()
            if not os.path.isfile(db):
                return None, False, "", "database not found"
            n, model = _opencode_tokens(db, sid)
            if n:
                return n, False, model, ""
            b = _opencode_bytes(db, sid)
            if b:
                return int(b / bpt), True, "", "no tokens field; from stored size"
            return None, False, "", "nothing stored for this session"
    except (OSError, sqlite3.Error) as e:
        return None, False, "", "cannot read: %s" % e
    return None, False, "", "no transcript reader for %s" % r["tool"]


def errors(cfg, log):
    """-> (stuck count, sent-back count) from the session's log."""
    if not log or not os.path.isfile(log):
        return 0, 0
    uc = cfg["usage"]
    sk = [k.lower() for k in uc.get("stuck_keywords", [])]
    bk = [k.lower() for k in uc.get("sent_back_keywords", [])]
    st_re = re.compile(cfg["status"]["line_re"])
    stuck = back = 0
    with open(log, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            low = line.lower()
            m = st_re.search(line.rstrip())
            if (m and config.state_of(cfg, m.group("word")) == "stuck") or any(k in low for k in sk):
                stuck += 1
            if any(k in low for k in bk):
                back += 1
    return stuck, back


def measure(cfg, r):
    uc = cfg["usage"]
    n, est, seen, note = context(cfg, r)
    model = seen or r.get("model") or ""
    win = window_for(cfg, model)
    pct = (n / win) if (n is not None and win) else None
    stuck, back = errors(cfg, r.get("log_path"))
    level, advice = "", ""
    if pct is not None and pct >= uc["stop"]:
        level, advice = "stop", uc["advice"]["stop"]
    elif pct is not None and pct >= uc["warn"]:
        level, advice = "warn", uc["advice"]["warn"]
    if uc.get("errors_warn") and stuck + back >= uc["errors_warn"]:
        level = level or "errors"
        advice = "; ".join(x for x in (advice, uc["advice"]["errors"]) if x)
    return {"name": r["name"], "tool": r["tool"], "model": model, "tokens": n, "est": est, "window": win,
            "pct": pct, "stuck": stuck, "sent_back": back, "level": level, "advice": advice, "note": note}


def render(cfg, rows, md=False):
    head = ["name", "tool", "model", "context", "%", "stuck", "sent back", "advice"]
    out = []
    for u in rows:
        if u["tokens"] is None:
            ctx = pct = "?"
        else:
            ctx = "%s%dk / %s" % ("~" if u["est"] else "", round(u["tokens"] / 1000),
                                  ("%dk" % round(u["window"] / 1000)) if u["window"] else "?")
            pct = ("%d%s" % (round(u["pct"] * 100), " est" if u["est"] else "")) if u["pct"] is not None else "?"
        adv = u["advice"] or "-"
        if u["note"]:
            adv += " (%s)" % u["note"]
        mark = {"stop": "!! ", "warn": "! ", "errors": "! "}.get(u["level"], "")
        out.append([mark + u["name"], u["tool"], u["model"] or "-", ctx, pct,
                    str(u["stuck"]), str(u["sent_back"]), adv])
    if not out:
        return "no sessions."
    if md:
        lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
        return "\n".join(lines + ["| " + " | ".join(c.replace("|", "/") for c in row) + " |" for row in out])
    w = [max(len(row[i]) for row in out + [head]) for i in range(len(head))]
    return "\n".join("  ".join(c.ljust(w[i]) for i, c in enumerate(row)).rstrip() for row in [head] + out)
