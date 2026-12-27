"""`shepherd usage`: how full each live session's context is, and how often it got stuck or was sent back.

Context: the newest usage record in the tool's own transcript (Claude Code jsonl: message.usage of the
last assistant line; OpenCode: tokens of the last assistant message; Hermes: its session export). If none can be read, tokens are
estimated from the transcript size and marked "est". The window is the one the tool itself works with (own_window);
if that cannot be read, usage.context_window / usage.windows (by model), else it is unknown and no
percentage is shown.
Errors: lines in the session's log matching usage.stuck_keywords (plus status lines in state stuck)
and usage.sent_back_keywords.
"""
import fnmatch
import glob
import json
import os
import re
import sqlite3

from . import adapters, config
from .adapters import number

TAIL = 512 * 1024


def _model_fits(pat, model):
    """A model name fits a config pattern: a wildcard for a family ("claude-opus-*", also tried on the
    part after "provider/") or a regular expression."""
    if fnmatch.fnmatchcase(model, pat) or fnmatch.fnmatchcase(model.rsplit("/", 1)[-1], pat):
        return True
    try:
        return bool(re.search(pat, model))
    except re.error:
        return False


def window_for(cfg, model, tool="", r=None, tokens=None):
    """-> (context window in tokens, where it came from); (0, "") when not known.
    Order: the tool's own number (own_window), usage.context_window {model pattern: tokens},
    usage.windows [[pattern, tokens]], then usage.default_window (0 = unknown; then no percentage is
    shown, never one against a guess). A session that uses more `tokens` than the tool's number shows
    that number to be wrong: then a configured one that holds them counts instead."""
    uc = cfg["usage"]
    m = model or ""
    n, src = own_window(cfg, m, tool, r, tokens)
    if n and not (tokens and tokens > n):
        return n, src
    own = (n, src)
    n, src = _configured(uc, m)
    return own if own[0] and n < tokens else (n, src)


def _configured(uc, model):
    """-> (window, which setting) from the config, (0, "") when it has none for this model."""
    for pat, v in (uc.get("context_window") or {}).items():
        if _model_fits(pat, model) and (number(v) or _size(v)):
            return number(v) or _size(v), "usage.context_window"
    for pat, v in uc.get("windows") or []:
        if _model_fits(pat, model) and (number(v) or _size(v)):
            return number(v) or _size(v), "usage.windows"
    n = number(uc.get("default_window"))
    return (n, "usage.default_window") if n else (0, "")


def own_window(cfg, model, tool, r=None, tokens=None):
    """-> (window, source) as the tool itself has it, (0, "") when that cannot be read."""
    try:
        ad = adapters.get(cfg, tool) if tool else None
    except SystemExit:
        ad = None
    if hasattr(ad, "projects_dir"):
        return _claude_window(ad, model, (r or {}).get("cwd") or "", tokens)
    if hasattr(ad, "rollout"):
        n = _codex_usage(ad.rollout((r or {}).get("native_id")))[2]
        return (n, "codex session file") if n else (0, "")
    if hasattr(ad, "context"):
        n = ad.context((r or {}).get("native_id"))[2]
        return (n, "%s session" % tool) if n else (0, "")
    if tool == "opencode" or "/" in model:
        n = _opencode_limit(cfg, model, ad)
        return (n, "opencode models") if n else (0, "")
    return 0, ""


# ---- Claude Code. Its session file does not hold the window. It is put together from what Claude Code
# keeps on disk: the model's full window (cache/model-catalog/*.json, runtime.max_input_tokens) and the
# auto-compact window, where the session is compacted and which its own percentage is of
# (code.claude.com/docs/en/statusline: used_percentage; .../model-config: context window and auto-compaction).

def _json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _walk(o):
    """Every dict inside o."""
    if isinstance(o, dict):
        yield o
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)


def _size(v, bare_k=False):
    """500000, "500k", "1M" -> tokens; 0 when it is no usable size (Claude Code takes 100000 and up).
    bare_k: a bare number under 1000 means thousands, as in `--autocompact 500`."""
    m = re.match(r"^\s*(\d+(?:\.\d+)?)\s*([kKmM]?)\s*$", str(v if v is not None else ""))
    if not m:
        return 0
    n = float(m.group(1)) * {"": 1000 if bare_k and float(m.group(1)) < 1000 else 1,
                             "k": 1000, "m": 1000000}[m.group(2).lower()]
    return int(n) if n >= 100000 else 0


def _on(v):
    return str(v if v is not None else "").strip().lower() in ("1", "true", "yes", "on")


def _claude_window(ad, model, cwd, tokens=None):
    if not model:
        return 0, ""
    home, state = ad.home_files()
    base = re.sub(r"\[1m\]$", "", model)
    full = 0
    for f in sorted(glob.glob(os.path.join(home, "cache", "model-catalog", "*.json")), key=os.path.getmtime,
                    reverse=True):
        full = next((n for n in (number(d["runtime"].get("max_input_tokens")) for d in _walk(_json(f))
                                if d.get("id") == base and isinstance(d.get("runtime"), dict)) if n), 0)
        if full:
            break
    if not full:
        return 0, ""
    # settings files, the one that wins first
    files = ["/etc/claude-code/managed-settings.json"] + \
        ([os.path.join(cwd, ".claude", n) for n in ("settings.local.json", "settings.json")] if cwd else []) + \
        [os.path.join(home, "settings.json")]
    sets = [_json(f) for f in files]

    def env(k):
        return next((s["env"][k] for s in sets if isinstance(s.get("env"), dict) and k in s["env"]), os.environ.get(k))
    if _on(env("CLAUDE_CODE_DISABLE_1M_CONTEXT")):
        full = min(full, 200000)
    if _on(env("DISABLE_AUTO_COMPACT")) or any(s.get("autoCompactEnabled") is False for s in sets):
        return full, "claude model catalog (auto-compact off)"
    args = [str(x) for x in ad.opts.get("args", [])]
    flag = next((a.split("=", 1)[1] if "=" in a else (args + [""])[i + 1] for i, a in enumerate(args)
                 if a.split("=", 1)[0] == "--autocompact"), None)
    auto = _size(env("CLAUDE_CODE_AUTO_COMPACT_WINDOW")) or _size(flag, bare_k=True)
    for s in sets:
        if auto or flag:                       # `--autocompact auto` drops a saved size too
            break
        ms = s.get("modelSettings") if isinstance(s.get("modelSettings"), dict) else {}
        one = ms.get(base) if isinstance(ms.get(base), dict) else {}
        auto = _size(one.get("autoCompactWindow")) or _size(s.get("autoCompactWindow"))
    if not auto:
        # nothing set: the size Claude Code tuned for the model. It keeps a {"windows": {model: tokens}}
        # table among the feature flags cached in .claude.json; the flag's own name is not relied on
        auto = next((d["windows"][base] for d in _walk(_json(state)) if isinstance(d.get("windows"), dict)
                     and isinstance(d["windows"].get(base), int) and d["windows"][base] >= 100000), 0)
    if not auto and full > 200000:
        return 0, ""                           # compacted well before the full window, we cannot say where
    if not auto or auto >= full:
        return full, "claude model catalog"
    if tokens and tokens > auto:
        # e.g. a session resumed past it: Claude Code then uses the full window until it compacts
        return full, "claude model catalog (past its %dk auto-compact window)" % round(auto / 1000)
    return auto, "claude auto-compact window"


def _codex_usage(path):
    """-> (tokens or None, model, window) from codex's rollout file: its newest token_count event."""
    n, model, win = None, "", 0
    for line in reversed(adapters.tail_lines(path, adapters.TAIL_BYTES) if path else []):
        if '"token_count"' not in line and '"turn_context"' not in line:
            continue
        try:
            o = json.loads(line)
        except ValueError:
            continue
        p = o.get("payload") if isinstance(o, dict) and isinstance(o.get("payload"), dict) else {}
        info = p.get("info") if isinstance(p.get("info"), dict) else {}
        if n is None and p.get("type") == "token_count" and isinstance(info.get("last_token_usage"), dict):
            n = number(info["last_token_usage"].get("total_tokens")) or None
            win = number(info.get("model_context_window"))
        elif not model and o.get("type") == "turn_context":
            model = p.get("model") or ""
        if n is not None and model:
            break
    return n, model, win


def _opencode_models(cfg, ad=None):
    """opencode's own model list: 2.x keeps it in its database (kv models-dev:catalog), older ones in
    ~/.cache/opencode/models.json. usage.opencode_models names another file."""
    own = cfg["usage"].get("opencode_models")
    db = ad.db_path() if hasattr(ad, "db_path") else ""
    if not own and db and os.path.isfile(db):
        if _OC_CACHE.get("db") != db:
            _OC_CACHE.update(db=db, kv=_opencode_kv(db))
        if _OC_CACHE["kv"]:
            return _OC_CACHE["kv"]
    p = os.path.expanduser(own or "~/.cache/opencode/models.json")
    key = (p, os.path.getmtime(p)) if os.path.isfile(p) else None
    if key is None:
        return {}
    if _OC_CACHE.get("key") != key:
        _OC_CACHE.update(key=key, data=_json(p))
    return _OC_CACHE["data"]


def _opencode_kv(db):
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            if "kv" not in _tables(c):
                return {}
            row = c.execute("select value from kv where key = 'models-dev:catalog'").fetchone()
        finally:
            c.close()
        d = json.loads(row[0]) if row else {}
        body = d.get("body") if isinstance(d, dict) else None
        d = json.loads(body) if isinstance(body, str) else body
        return d if isinstance(d, dict) else {}
    except (sqlite3.Error, ValueError):
        return {}


_OC_CACHE = {}


def _opencode_limit(cfg, model, ad=None):
    """limit.context of "provider/model" in opencode's model list; with no exact provider match,
    the model id under any provider, only if every provider that lists it says the same."""
    prov, _, mid = model.partition("/") if "/" in model else ("", "", model)
    data = _opencode_models(cfg, ad)

    def lim(p, i):
        mm = ((data.get(p) or {}).get("models") or {}).get(i) if isinstance(data.get(p), dict) else None
        c = mm["limit"].get("context") if isinstance(mm, dict) and isinstance(mm.get("limit"), dict) else None
        return number(c)
    if prov and lim(prov, mid):
        return lim(prov, mid)
    seen = {lim(p, mid) for p in data} - {0}
    return seen.pop() if len(seen) == 1 else 0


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
            n = sum(number(u.get(k)) for k in ("input_tokens", "cache_creation_input_tokens",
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
    cache = t.get("cache") if isinstance(t.get("cache"), dict) else {}
    n = sum(number(t.get(k)) for k in ("input", "output", "reasoning")) \
        + number(cache.get("read")) + number(cache.get("write"))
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
        if hasattr(ad, "rollout"):
            f = ad.rollout(sid)
            if not f:
                return None, False, "", "transcript not found"
            n, model, _ = _codex_usage(f)
            return n, False, model, "" if n else "no token count yet"
        if hasattr(ad, "context"):
            n, model, _ = ad.context(sid)
            return n, False, model, "" if n else "no token count in %s's session export" % r["tool"]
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
    win, src = window_for(cfg, model, r.get("tool", ""), r, n)
    if n is not None and win and n > win and not est:
        # more tokens in use than the window allows: the window is wrong for this model
        note = "; ".join(x for x in (note, "%dk is over the %dk from %s; set usage.context_window for %s "
                                     "to its real size (a number that holds these tokens counts instead)"
                                     % (round(n / 1000), round(win / 1000), src, model or "this model")) if x)
        win = 0
    elif n is not None and not win:
        note = "; ".join(x for x in (note, "unknown window for %s; set usage.context_window" % (model or "this model")) if x)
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
    return {"name": r["name"], "tool": r["tool"], "model": model, "tokens": n, "est": est, "window": win, "window_src": src if win else "",
            "pct": pct, "stuck": stuck, "sent_back": back, "level": level, "advice": advice, "note": note}


def render(cfg, rows, md=False):
    head = ["name", "tool", "model", "context", "%", "stuck", "sent back", "advice"]
    out = []
    for u in rows:
        if u["tokens"] is None:
            ctx = pct = "?"
        else:
            ctx = "%s%dk / %s" % ("~" if u["est"] else "", round(u["tokens"] / 1000),
                                  ("%dk" % round(u["window"] / 1000)) if u["window"] else "unknown window")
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
