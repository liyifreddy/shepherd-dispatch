#!/usr/bin/env python3
"""A fake interactive Claude Code that stays up and reads its input box, for the real-tmux smoke test.

argv: what shepherd passes to `claude` (prompt last; or --resume <id>). Never calls a model.
Writes a Claude-style session file under $SHEPHERD_CLAUDE_PROJECTS and, on start, one status line
to the log named in the prompt. Every input line goes into the session file (so `send` can verify);
a line starting with "LOG " is also appended to the log.
"""
import json, os, re, sys, uuid

a = sys.argv[1:]
d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
os.makedirs(d, exist_ok=True)
model = a[a.index("--model") + 1] if "--model" in a else "default"
seen = "claude-%s-9" % model
log = None


def put(f, o):
    with open(f, "a", encoding="utf-8") as h:
        h.write(json.dumps(o) + "\n")


if "--resume" in a:
    sid = a[a.index("--resume") + 1]
    f = os.path.join(d, sid + ".jsonl")
    for line in open(f, encoding="utf-8"):
        m = re.search(r"Log:\s*(\S+\.md)", line)
        if m:
            log = m.group(1)
            break
else:
    prompt = a[-1]
    sid = str(uuid.uuid4())
    f = os.path.join(d, sid + ".jsonl")
    put(f, {"type": "user", "sessionId": sid, "message": {"role": "user", "content": prompt}})
    put(f, {"type": "assistant", "sessionId": sid, "message": {"role": "assistant", "model": seen,
            "usage": {"input_tokens": 1000, "output_tokens": 10}}})
    m = re.search(r"Log:\s*(\S+\.md)", prompt)
    log = m.group(1) if m else None
    if log:
        os.makedirs(os.path.dirname(log), exist_ok=True)
        with open(log, "a", encoding="utf-8") as h:
            h.write("[status 00:01] stuck · please decide: written right after start\n")

while True:
    sys.stdout.write("> ")
    sys.stdout.flush()
    line = sys.stdin.readline()
    if not line:
        break
    line = line.rstrip("\n")
    if not line.strip():
        continue
    put(f, {"type": "user", "sessionId": sid, "message": {"role": "user", "content": line}})
    put(f, {"type": "assistant", "sessionId": sid, "message": {"role": "assistant", "model": seen,
            "usage": {"input_tokens": 1000, "output_tokens": 10}}})
    if log and line.startswith("LOG "):
        with open(log, "a", encoding="utf-8") as h:
            h.write(line[4:] + "\n")
    print("got: " + line[:80])
