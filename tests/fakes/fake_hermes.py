#!/usr/bin/env python3
"""Fake Hermes Agent for the self-tests: `chat -q`, `-z`, `--resume` and `sessions list / export / rename`,
answering in the shapes Hermes 1.1 prints. Its store is the JSON file FAKE_HERMES_STORE; FAKE_HERMES_TYPED names
a jsonl file of the fake tmux whose user lines count as typed into the session "local-live"."""
import json
import os
import sys
import time
import uuid

a = sys.argv[1:]
STORE = os.environ["FAKE_HERMES_STORE"]
with open(os.environ.get("FAKE_CALLS", os.devnull), "a") as f:
    f.write(json.dumps({"tool": "hermes", "argv": a}) + "\n")
try:
    with open(STORE, encoding="utf-8") as fh:
        st = json.load(fh)
except FileNotFoundError:
    st = []


def save():
    with open(STORE, "w", encoding="utf-8") as fh:
        json.dump(st, fh)


def opt(k):
    return a[a.index(k) + 1] if k in a else None


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def new(text, source):
    t = time.time()
    sid = "local-" + uuid.uuid4().hex * 2
    st.insert(0, {"id": sid, "source": source, "title": "Do a fake task", "model": opt("-m") or "m-default",
                  "cwd": os.getcwd(), "model_config": json.dumps({
                      "_usage_anchor": {"prompt_tokens": 17441, "completion_tokens": 31},
                      "_context_route": {"context_length": 1000000}}),
                  "messages": [{"role": "user", "content": text, "timestamp": t},
                               {"role": "assistant", "content": "ok", "timestamp": t + 1}]})
    save()


if os.environ.get("FAKE_HERMES_DOWN"):
    sys.exit("cannot open the session store")
if a[0] == "-z":
    if "--resume" not in a:
        new(a[1], "oneshot")
        log = os.environ.get("FAKE_LOG")
        if log:
            os.makedirs(os.path.dirname(log), exist_ok=True)
            with open(log, "a", encoding="utf-8") as fh:
                fh.write("\n[status 10:00] done · fake\n")
    print("ok")
elif a[0] == "chat":
    if "--resume" in a and "-m" in a:
        sys.exit("Error: Resume retains gateway session policy; creation overrides are unsupported on resume.")
    if "-q" in a:
        new(opt("-q"), "cli")
elif a[:2] == ["sessions", "list"]:
    need = opt("--workspace") or ""
    print("%-28s %-18s %-13s %s" % ("Title", "Workspace", "Last Active", "ID"))
    print("─" * 110)
    rows = [s for s in st if need in s["cwd"] and ("--all" in a or s["source"] != "oneshot")]
    for s in rows[:int(opt("--limit") or 20)]:
        print("%-28s %-18s %-13s %s" % (s["title"][:26] or "—", os.path.basename(s["cwd"]), "just now", s["id"]))
    print("  … more (use --limit 40 to see more)")
elif a[:2] == ["sessions", "export"]:
    s = next((s for s in st if s["id"] == opt("--session-id")), None)
    if not s:
        print("No session '%s'. Run: hermes sessions list to find the id." % opt("--session-id"))
        sys.exit(1)
    s = dict(s, messages=list(s["messages"]))
    typed = os.environ.get("FAKE_HERMES_TYPED")
    if typed and s["id"] == "local-live" and os.path.exists(typed):
        for line in open(typed, encoding="utf-8"):
            c = json.loads(line)
            if c.get("type") == "user":
                s["messages"].append({"role": "user", "content": c["message"]["content"], "timestamp": time.time()})
    if opt("--only") == "user-prompts":
        for i, m in enumerate(m for m in s["messages"] if m["role"] == "user"):
            print(json.dumps({"session_id": s["id"], "index": i + 1, "created_at": iso(m["timestamp"]),
                              "role": "user", "text": m["content"]}))
    else:
        print(json.dumps(s))
elif a[:2] == ["sessions", "rename"]:
    sid, title = a[2], " ".join(a[3:])
    other = next((s for s in st if s["title"] == title and s["id"] != sid), None)
    if other:
        print("Error: Title '%s' is already in use by session %s" % (title, other["id"]))
        sys.exit(1)
    next(s for s in st if s["id"] == sid)["title"] = title
    save()
    print("Session '%s' renamed to: %s" % (sid, title))
else:
    sys.exit("fake hermes: unsupported %s" % a)
