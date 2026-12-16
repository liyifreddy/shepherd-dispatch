"""Operator hand-over: `shepherd eod --handover` walks the checklist; `shepherd op` gets a
predecessor that did not hand over to do it before the next operator starts."""
import datetime
import glob
import json
import os
import re
import shutil
import signal
import subprocess
import time
from . import config


# Filled in by `eod --handover`; {name} {mmdd} {date} {log} stay for `op` to fill on the day it starts.
HANDOVER_KEYS = ("prev", "prev_id", "prev_log", "handover", "checklist")


def fill(text, f):
    """str.format for the known fields only; anything else (also {{ }}) is left as it is."""
    def rep(m):
        k, spec = m.group(1), m.group(2) or ""
        return format(f[k], spec) if k in f else m.group(0)
    return re.sub(r"\{(\w+)(?::([^{}]*))?\}", rep, text)


def checklist_path(cfg):
    p = cfg["operator"].get("handover_checklist")
    if p:
        return os.path.expanduser(p)
    return config.data_path("templates", "handover-operator.md")


def log_handed_over(cfg, path, read_status):
    """True when the log's last status line uses one of operator.handover_words."""
    _, _, raw = read_status(cfg, path, anywhere=True)
    m = re.search(cfg["status"]["line_re"], raw or "")
    words = [" ".join(w.split()).lower() for w in cfg["operator"].get("handover_words", [])]
    return bool(m) and " ".join(m.group("word").split()).lower() in words


def newest_page(cfg, hdir, since=None):
    skip = {os.path.basename(x) for x in glob.glob(os.path.join(hdir, "launch*")) +
            glob.glob(os.path.join(hdir, "request_*")) + glob.glob(os.path.join(hdir, "archive-draft-*"))}
    pages = [p for p in glob.glob(os.path.join(hdir, cfg["operator"].get("handover_glob") or "*.md"))
             if os.path.isfile(p) and os.path.basename(p) not in skip]
    if since is not None:
        pages = [p for p in pages if os.path.getmtime(p) >= since]
    return max(pages, key=os.path.getmtime) if pages else None


def process_alive(native_id, name):
    """A process whose command line holds the native id (resumed) or the session name (`-n name`)."""
    me = {os.getpid(), os.getppid()}
    try:
        ps = subprocess.run(["ps", "-eo", "pid=,args="], stdout=subprocess.PIPE, universal_newlines=True).stdout
    except OSError:
        return None
    for line in ps.splitlines():
        pid, _, args = line.strip().partition(" ")
        if not pid.isdigit() or int(pid) in me or "shepherd" in args:
            continue
        if (native_id and native_id in args.split()) or (name and name in args.split()):
            return int(pid)
    return None


def backup_config(path):
    b = "%s.bak-%s" % (path, datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))
    shutil.copy2(path, b)
    return b


def set_prompt_file(cfg_path, launch):
    with open(cfg_path, encoding="utf-8") as f:
        raw = json.load(f)
    raw.setdefault("operator", {})["prompt_file"] = launch
    tmp = cfg_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(raw, f, ensure_ascii=False, indent=1)
        f.write("\n")
    os.replace(tmp, cfg_path)


def archive_draft(rows, live, days=2):
    """Rows a hand-over moves out: closed / failed / done and not touched in the last `days` days."""
    cut = time.time() - days * 86400

    def t(iso):
        try:
            return datetime.datetime.fromisoformat(iso).timestamp()
        except (TypeError, ValueError):
            return None
    out = []
    for r in rows:
        if r["state"] in live:
            continue
        last = max([x for x in (t(r["ended"]), t(r["started"])) if x] or [0])
        if last < cut:
            out.append(r)
    return out


def run_headless_until(cmd, cwd, out_path, done, timeout, poll, say, progress=None, every=60):
    """Run cmd until done() is true, it exits, or timeout. -> 'done' | 'exited rc' | 'timeout'.
    Every `every` seconds says progress(seconds so far) (default: minutes waited)."""
    with open(out_path, "w") as fo, open(os.devnull) as fi:
        p = subprocess.Popen(cmd, cwd=cwd, stdin=fi, stdout=fo, stderr=subprocess.STDOUT, start_new_session=True)
    t0 = time.time()
    last = -1
    while True:
        if done():
            if p.poll() is None:
                try:
                    p.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
            return "done"
        rc = p.poll()
        if rc is not None:
            return "done" if done() else "exited %s" % rc
        secs = int(time.time() - t0)
        if secs >= timeout:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            return "timeout"
        step = max(1, int(every or 60))
        if secs // step != last:
            last = secs // step
            if progress is None:
                say("  ... %d min, waiting for the hand-over status line" % (secs // 60))
            elif secs:
                try:
                    say(progress(secs))
                except Exception as e:      # a progress line must never stop the wait
                    say("  ... %d min, waiting (%s)" % (secs // 60, e))
        time.sleep(poll)
