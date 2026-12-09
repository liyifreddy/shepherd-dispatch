#!/usr/bin/env python3
"""Fake agent for the self-tests: never calls a model.

argv[1] is the tool it pretends to be (claude / opencode / codex), the rest is what shepherd passed.
FAKE_MODE: good (writes a status line) · fix (only when resumed) · never · stuck · fail (exit 1)
           · hang (sleeps) · nofile (interactive: writes no session file) · nomodel (no assistant reply)
FAKE_LOG: log to append to · FAKE_CALLS: jsonl of calls · FAKE_SEEN_MODEL: model to report.
"""
import json, os, re, sqlite3, sys, time, uuid

tool, a = sys.argv[1], sys.argv[2:]
mode = os.environ.get("FAKE_MODE", "good")
with open(os.environ.get("FAKE_CALLS", os.devnull), "a") as f:
    f.write(json.dumps({"tool": tool, "argv": a, "env_model": os.environ.get("OPENCODE_CONFIG_CONTENT"),
                        "env_shepherd": {k: os.environ.get(k) for k in ("SHEPHERD_ROLE", "SHEPHERD_NAME")}}) + "\n")
headless = (tool == "claude" and a[:1] == ["-p"]) or (tool == "codex") or (tool == "opencode" and a[:1] == ["run"])
resume = "--resume" in a or "resume" in a or "-s" in a


def create_v2(c):
    c.execute("create table if not exists session_v2 (id text primary key, project_id text, parent_id text, slug text, "
              "directory text, title text, version text, time_created int, time_updated int)")
    c.execute("create table if not exists session_message (id text primary key, session_id text, type text, seq int, "
              "time_created int, time_updated int, data text)")
    c.execute("create table if not exists session_pending (id text, session_id text, type text, data text, "
              "delivery text, admitted_seq int, time_created int)")


def write_log():
    log = os.environ.get("FAKE_LOG")
    if not log:
        return
    os.makedirs(os.path.dirname(log), exist_ok=True)
    with open(log, "a", encoding="utf-8") as f:
        f.write("## step\ndid something.\n")
        hm = time.strftime("%H:%M")
        if mode == "good" or (mode == "fix" and resume):
            f.write("\n[status %s] done · fake agent delivered\n" % hm)
        if mode == "handover":
            # a real predecessor runs `shepherd eod --handover` (registry mark), then writes the line
            sid = next((a[i + 1] for i, x in enumerate(a[:-1]) if x in ("--resume", "-s")), None)
            sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
            from shepherd import config as _c, registry as _r
            cfg = _c.load()
            with _r.locked(cfg) as rows:
                for r in rows:
                    if sid and r["native_id"] == sid:
                        r["state"], r["note"] = "done", (r["note"] + "; " if r["note"] else "") + "handed-over (fake eod)"
            f.write("\n[status %s] handed over · hand-over page written\n" % hm)
        if mode == "stuck":
            f.write("\n[status %s] stuck · fake agent needs a decision\n" % hm)


if mode == "fail":
    print("ERROR: model_not_found", file=sys.stderr); sys.exit(1)
if mode == "hang":
    time.sleep(60)

if headless:
    write_log()
    if tool == "claude":
        print(json.dumps({"session_id": "fake-cc-1", "total_cost_usd": 0.0, "num_turns": 1, "is_error": False}))
    elif tool == "codex":
        print(json.dumps({"type": "thread.started", "thread_id": "fake-codex-1"}))
        print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 10, "cached_input_tokens": 5, "output_tokens": 2}}))
    else:
        print(json.dumps({"type": "step_start", "sessionID": "ses_fake1"}))
        print(json.dumps({"type": "step_finish", "sessionID": "ses_fake1", "part": {"cost": 0.0001}}))
    sys.exit(0)

# interactive
if "--resume" in a or "--session" in a:   # reopening an existing session writes no new session file
    sys.exit(0)
if mode == "nofile":
    sys.exit(0)
if tool == "claude":
    prompt = a[-1]
    model = a[a.index("--model") + 1] if "--model" in a else "default"
    seen = os.environ.get("FAKE_SEEN_MODEL", "claude-%s-9" % model)
    d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", os.getcwd()))
    os.makedirs(d, exist_ok=True)
    sid = str(uuid.uuid4())
    with open(os.path.join(d, sid + ".jsonl"), "w") as f:
        f.write(json.dumps({"type": "queue-operation", "content": prompt}) + "\n")
        f.write(json.dumps({"type": "user", "sessionId": sid, "message": {"role": "user", "content": prompt}}) + "\n")
        if mode != "nomodel":
            f.write(json.dumps({"type": "assistant", "sessionId": sid, "message": {"role": "assistant", "model": seen}}) + "\n")
elif tool == "opencode":
    prompt = a[a.index("--prompt") + 1]
    model = json.loads(os.environ.get("OPENCODE_CONFIG_CONTENT", "{}")).get("model", "x/default")
    prov, _, mid = model.partition("/")
    c = sqlite3.connect(os.environ["SHEPHERD_OPENCODE_DB"])
    if os.environ.get("FAKE_OC_SCHEMA") == "v2":       # opencode 2.x: session_v2 + session_message
        create_v2(c)
        sid, t = "ses_" + uuid.uuid4().hex[:8], int(time.time() * 1000)
        c.execute("insert into session_v2 (id, project_id, parent_id, slug, directory, title, version, time_created, "
                  "time_updated) values (?,?,?,?,?,?,?,?,?)", (sid, "p", None, "s", os.getcwd(), "a title", "2", t, t))
        c.execute("insert into session_message values (?,?,?,?,?,?,?)",
                  ("m1", sid, "user", 1, t, t, json.dumps({"time": {"created": t}, "text": prompt})))
        if mode != "nomodel":
            c.execute("insert into session_message values (?,?,?,?,?,?,?)",
                      ("m2", sid, "assistant", 2, t + 1, t + 1, json.dumps({"model": {"id": os.environ.get("FAKE_SEEN_MODEL", mid),
                                                                                       "providerID": prov}})))
        c.commit()
        write_log()
        sys.exit(0)
    c.execute("create table if not exists message (id text, session_id text, time_created int, time_updated int, data text)")
    c.execute("create table if not exists part (id text, message_id text, session_id text, time_created int, time_updated int, data text)")
    sid, t = "ses_" + uuid.uuid4().hex[:8], int(time.time() * 1000)
    c.execute("insert into part values (?,?,?,?,?,?)", ("p1", "m1", sid, t, t, json.dumps({"type": "text", "text": prompt})))
    if mode != "nomodel":
        c.execute("insert into message values (?,?,?,?,?)", ("m2", sid, t + 1, t + 1,
                  json.dumps({"role": "assistant", "providerID": prov, "modelID": os.environ.get("FAKE_SEEN_MODEL", mid)})))
    c.commit()
write_log()
