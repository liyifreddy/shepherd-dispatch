"""Tool adapters. Each knows how to start its tool (interactive in tmux, or headless),
where the tool keeps its session files, and how to read back the native session id
and the model that actually answered.

Claude Code and OpenCode are implemented; Codex is headless-only. Other tools plug in
through config: "adapters": {"mytool": {"class": "my_pkg.my_mod:MyAdapter", ...}}.
"""
import glob
import importlib
import json
import os
import re
import sqlite3


class Adapter:
    name = "base"

    # Remote Control (watch / drive the session from a phone). Only tools that have it override this.
    supports_remote_control = False

    def remote_control_args(self, name):
        return []

    def __init__(self, opts):
        self.opts = opts or {}
        self.bin = os.environ.get("SHEPHERD_BIN_" + self.name.upper(), self.opts.get("bin", self.name))

    # --- to implement ---
    def interactive(self, name, model, effort, prompt):
        """-> (env dict to set, argv) for a session inside a tmux window."""
        raise NotImplementedError("%s: interactive start not supported" % self.name)

    def headless(self, name, model, effort, message, cwd, native_id=None, extra=None):
        """-> argv for a one-shot run (resume when native_id is given)."""
        raise NotImplementedError("%s: headless run not supported" % self.name)

    def resume_interactive(self, name, model, effort, native_id):
        """-> (env dict to set, argv) that reopens session native_id inside a tmux window."""
        raise NotImplementedError("%s: interactive resume not supported" % self.name)

    def parse_headless(self, stdout):
        """-> (native_id, usage text, is_error)."""
        return None, "", False

    def find_session(self, cwd, first_line, since):
        """-> {"id": ..., "model": ... or ""} for the session whose first user message
        starts with first_line and was written at or after `since` (epoch seconds), or None."""
        return None

    def session_exists(self, cwd, native_id):
        """True / False if the stored session native_id is there; None if this tool cannot tell."""
        return None

    def transcript_has(self, cwd, native_id, needle):
        """True / False if the session's stored user messages contain `needle`;
        None if this tool's transcripts cannot be read."""
        return None

    def transcript_queued(self, cwd, native_id, needle):
        """True if `needle` sits in the tool's queue of messages typed while it was busy (it will be read
        when the current turn ends); False if not; None if this tool's queue cannot be read."""
        return None

    def find_sessions(self, cwd, first_line, since):
        """All matching sessions, newest first (find_session gives the first). -> list of dicts."""
        hit = self.find_session(cwd, first_line, since)
        return [hit] if hit else []

    def where_to_look(self, cwd, first_line):
        """One line: where a human finds this tool's session id by hand."""
        return "%s session files, first message starting %r" % (self.name, first_line)

    def model_matches(self, wanted, seen):
        if not wanted or not seen:
            return True
        w, s = wanted.lower(), seen.lower()
        return w == s or w in s or s.endswith("/" + w)


def first_line_matches(text, first_line):
    """True if text starts with first_line as a whole word: "You are w1" matches
    "You are w1, ..." and "You are w1" but not "You are w10" or "You are w1.2"."""
    text = text.lstrip()
    if not text.startswith(first_line):
        return False
    rest = text[len(first_line):]
    if not rest:
        return True
    if rest[0].isalnum() or rest[0] in "_-":
        return False
    # "." ends a sentence ("You are w1. Do ...") but is part of a name in "w.1"
    return not (rest[0] == "." and len(rest) > 1 and not rest[1].isspace())


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


class Claude(Adapter):
    name = "claude"
    supports_remote_control = True

    def remote_control_args(self, name):
        # claude --remote-control [name]: interactive session with Remote Control on, named.
        return [self.opts.get("remote_control_flag", "--remote-control"), name]

    def projects_dir(self, cwd):
        root = os.path.expanduser(os.environ.get("SHEPHERD_CLAUDE_PROJECTS", "~/.claude/projects"))
        return os.path.join(root, re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(cwd)))

    def _model_args(self, model, effort):
        a = []
        if model:
            a += ["--model", model]
        if effort:
            a += ["--effort", effort]
        return a

    def interactive(self, name, model, effort, prompt):
        names = [x.format(name=name) for x in self.opts.get("name_args", [])]
        return {}, [self.bin] + names + self._model_args(model, effort) + list(self.opts.get("args", [])) + [prompt]

    def resume_interactive(self, name, model, effort, native_id):
        return {}, [self.bin, "--resume", native_id] + self._model_args(model, effort) + list(self.opts.get("args", []))

    def headless(self, name, model, effort, message, cwd, native_id=None, extra=None):
        extra = extra or {}
        c = [self.bin, "-p", message, "--output-format", "json",
             "--permission-mode", extra.get("permission_mode") or "auto"] + self._model_args(model, effort)
        if native_id:
            c += ["--resume", native_id]
        for d in extra.get("add_dir", []):
            c += ["--add-dir", d]
        return c + list(self.opts.get("args", []))

    def parse_headless(self, text):
        try:
            j = json.loads(text.strip().splitlines()[-1]) if text.strip() else {}
        except ValueError:
            j = {}
        usage = ""
        if "total_cost_usd" in j:
            usage = "$%.4f total, %s turns" % (j["total_cost_usd"], j.get("num_turns", "?"))
        return j.get("session_id"), usage, bool(j.get("is_error"))

    def _match_file(self, f, first_line, since):
        """{"id", "model", "created"} when transcript f starts with first_line and is not older than since."""
        try:
            if since and os.path.getmtime(f) < since - 2:
                return None
            sid, model, hit = None, "", False
            with open(f, encoding="utf-8", errors="replace") as fh:
                for i, line in enumerate(fh):
                    if i > 400:
                        break
                    try:
                        o = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(o, dict):
                        continue
                    msg = o.get("message") if isinstance(o.get("message"), dict) else {}
                    if not hit and o.get("type") == "user" and msg.get("role") == "user":
                        if not first_line_matches(_text_of(msg.get("content")), first_line):
                            return None      # first user message is someone else's prompt
                        hit, sid = True, o.get("sessionId") or os.path.basename(f)[:-6]
                    elif hit and o.get("type") == "assistant" and msg.get("model"):
                        model = msg["model"]
                        break
            if hit:
                return {"id": sid, "model": model, "created": os.path.getmtime(f)}
        except OSError:
            return None
        return None

    def find_session(self, cwd, first_line, since):
        hits = self.find_sessions(cwd, first_line, since)
        return {"id": hits[0]["id"], "model": hits[0]["model"]} if hits else None

    def session_exists(self, cwd, native_id):
        if not native_id:
            return False
        d = self.projects_dir(cwd)
        if os.path.isfile(os.path.join(d, native_id + ".jsonl")):
            return True
        needle = '"sessionId":"%s"' % native_id
        for f in glob.glob(os.path.join(d, "*.jsonl")):
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    if needle in fh.readline().replace(" ", ""):
                        return True
            except OSError:
                continue
        return False

    def transcript_queued(self, cwd, native_id, needle):
        """Claude Code writes a message typed while it is busy as a queue-operation "enqueue" line
        (content) and, when it is taken in mid-turn, a queued_command attachment (prompt)."""
        if not native_id:
            return None
        f = os.path.join(self.projects_dir(cwd), native_id + ".jsonl")
        if not os.path.isfile(f):
            return False
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if needle not in line or "queue" not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(o, dict):
                    continue
                if o.get("type") == "queue-operation" and o.get("operation") == "enqueue" \
                        and needle in _text_of(o.get("content")):
                    return True
                att = o.get("attachment") if isinstance(o.get("attachment"), dict) else {}
                if o.get("type") == "attachment" and att.get("type") == "queued_command" \
                        and needle in _text_of(att.get("prompt")):
                    return True
        return False

    def where_to_look(self, cwd, first_line):
        return "%s/*.jsonl, first user message starting %r" % (self.projects_dir(cwd), first_line)

    def find_sessions(self, cwd, first_line, since):
        """Like find_session, but every match, newest first."""
        out = []
        for f in glob.glob(os.path.join(self.projects_dir(cwd), "*.jsonl")):
            one = self._match_file(f, first_line, since)
            if one:
                out.append(one)
        out.sort(key=lambda o: o["created"], reverse=True)
        return out

    def transcript_has(self, cwd, native_id, needle):
        if not native_id:
            return None
        f = os.path.join(self.projects_dir(cwd), native_id + ".jsonl")
        if not os.path.isfile(f):
            return False
        with open(f, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if needle not in line and json.dumps(needle)[1:-1] not in line:
                    continue
                try:
                    o = json.loads(line)
                except ValueError:
                    continue
                msg = o.get("message") if isinstance(o, dict) and isinstance(o.get("message"), dict) else {}
                if o.get("type") == "user" and needle in _text_of(msg.get("content")):
                    return True
        return False


class OpenCode(Adapter):
    """OpenCode keeps sessions in one SQLite file. Two layouts are read:
    v2 (opencode 2.x): session_v2 (id, title, directory, time_created) + session_message
        (type user / assistant, data JSON with "text" or "content", assistant "model": {"id", "providerID"});
    v1: part (session_id, data JSON {"type": "text", "text"}) + message (assistant "modelID", "providerID").
    v2 is looked at first; v1 is the fallback for older databases."""
    name = "opencode"

    def db_path(self):
        return os.path.expanduser(os.environ.get("SHEPHERD_OPENCODE_DB", "~/.local/share/opencode/opencode.db"))

    def _connect(self):
        return sqlite3.connect("file:%s?mode=ro" % self.db_path(), uri=True, timeout=5)

    @staticmethod
    def _tables(c):
        return {n for (n,) in c.execute("select name from sqlite_master where type = 'table'")}

    @staticmethod
    def _v2_text(data):
        """Text of a v2 session_message data JSON: "text", or the text parts of "content"."""
        try:
            m = json.loads(data)
        except ValueError:
            return ""
        if not isinstance(m, dict):
            return ""
        if isinstance(m.get("text"), str):
            return m["text"]
        return _text_of(m.get("content"))

    @staticmethod
    def _v2_model(data):
        try:
            m = json.loads(data)
        except ValueError:
            return ""
        mo = m.get("model") if isinstance(m, dict) else None
        if isinstance(mo, dict) and mo.get("id"):
            return "%s/%s" % (mo.get("providerID", ""), mo["id"]) if mo.get("providerID") else mo["id"]
        if isinstance(mo, str):
            return mo
        return ""

    def interactive(self, name, model, effort, prompt):
        env = {"OPENCODE_CONFIG_CONTENT": json.dumps({"model": model})} if model else {}
        return env, [self.bin] + list(self.opts.get("args", [])) + ["--prompt", prompt]

    def resume_interactive(self, name, model, effort, native_id):
        # `opencode --session <id>` creates a new empty session when the id is unknown:
        # callers check session_exists() first.
        env = {"OPENCODE_CONFIG_CONTENT": json.dumps({"model": model})} if model else {}
        return env, [self.bin] + list(self.opts.get("args", [])) + ["--session", native_id]

    def headless(self, name, model, effort, message, cwd, native_id=None, extra=None):
        c = [self.bin, "run"] + list(self.opts.get("headless_args", [])) + (["-m", model] if model else []) \
            + ["--auto", "--format", "json"]
        if native_id:
            c += ["-s", native_id]
        return c + [message]

    def parse_headless(self, text):
        sid, cost, err = None, 0.0, False
        for line in text.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            m = re.search(r'"sessionI[Dd]"\s*:\s*"([^"]+)"', line)
            if m and not sid:
                sid = m.group(1)
            if e.get("type") in ("step_finish", "step-finish"):
                p = e.get("part") or e
                cost += float(p.get("cost") or 0)
            if e.get("type") == "error":
                err = True
        return sid, ("$%.4f" % cost if cost else ""), err

    def find_sessions(self, cwd, first_line, since):
        """Every session whose first user message starts with first_line, created at or after `since`,
        newest first. -> list of {"id", "model", "created" (epoch s), "directory"}."""
        if not os.path.isfile(self.db_path()):
            return []
        out = []
        try:
            c = self._connect()
            try:
                tabs = self._tables(c)
                ms = int((since - 2) * 1000) if since else 0
                if "session_v2" in tabs and "session_message" in tabs:
                    for sid, created, directory in c.execute(
                            "select id, time_created, directory from session_v2 where time_created >= ? "
                            "and parent_id is null order by time_created desc", (ms,)).fetchall():
                        first = c.execute("select data from session_message where session_id = ? and type = 'user' "
                                          "order by seq limit 1", (sid,)).fetchone()
                        if not first or not first_line_matches(self._v2_text(first[0]), first_line):
                            continue
                        model = ""
                        for (d,) in c.execute("select data from session_message where session_id = ? "
                                              "and type = 'assistant' order by seq limit 3", (sid,)):
                            model = self._v2_model(d)
                            if model:
                                break
                        out.append({"id": sid, "model": model, "created": created / 1000.0, "directory": directory})
                if "part" in tabs:
                    seen = {o["id"] for o in out}
                    rows = c.execute("select session_id, data, time_created from part where time_created >= ? "
                                     "order by time_created", (ms,)).fetchall()
                    firsts = {}
                    for sid, data, t in rows:
                        if sid in seen or sid in firsts:
                            continue
                        try:
                            p = json.loads(data)
                        except ValueError:
                            continue
                        if p.get("type") == "text":
                            firsts[sid] = (p.get("text", ""), t)
                    for sid, (text, t) in firsts.items():
                        if not first_line_matches(text, first_line):
                            continue
                        model = ""
                        if "message" in tabs:
                            for (d,) in c.execute("select data from message where session_id = ? order by time_created",
                                                  (sid,)):
                                try:
                                    m = json.loads(d)
                                except ValueError:
                                    continue
                                if m.get("role") == "assistant" and m.get("modelID"):
                                    model = "%s/%s" % (m.get("providerID", ""), m["modelID"])
                                    break
                        out.append({"id": sid, "model": model, "created": t / 1000.0, "directory": ""})
            finally:
                c.close()
        except sqlite3.Error:
            return out
        out.sort(key=lambda o: o["created"], reverse=True)
        return out

    def find_session(self, cwd, first_line, since):
        hits = self.find_sessions(cwd, first_line, since)
        if not hits:
            return None
        here = [h for h in hits if h["directory"] and os.path.abspath(h["directory"]) == os.path.abspath(cwd)]
        h = (here or hits)[0]
        return {"id": h["id"], "model": h["model"]}

    def session_exists(self, cwd, native_id):
        if not native_id:
            return False
        if not os.path.isfile(self.db_path()):
            return None
        try:
            c = self._connect()
            try:
                tabs = self._tables(c)
                for tab, col in (("session_v2", "id"), ("session", "id"), ("session_message", "session_id"),
                                 ("part", "session_id")):
                    if tab in tabs and c.execute("select 1 from %s where %s = ? limit 1" % (tab, col),
                                                 (native_id,)).fetchone():
                        return True
                return False
            finally:
                c.close()
        except sqlite3.Error:
            return None

    def _texts(self, native_id, needle, tables):
        """True / False if a stored text of native_id in one of `tables` holds needle; None if unreadable."""
        if not native_id or not os.path.isfile(self.db_path()):
            return None
        like = "%" + needle.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        try:
            c = self._connect()
            try:
                tabs = self._tables(c)
                q = {
                    "session_message": "select data from session_message where session_id = ? and type = 'user' "
                                       "and data like ? escape '\\'",
                    "part": "select data from part where session_id = ? and data like ? escape '\\'",
                    "session_pending": "select data from session_pending where session_id = ? and data like ? escape '\\'",
                    "session_inbox": "select payload from session_inbox where session_id = ? and payload like ? escape '\\'",
                }
                for t in tables:
                    if t not in tabs:
                        continue
                    for (d,) in c.execute(q[t], (native_id, like)):
                        if t == "part":
                            try:
                                p = json.loads(d)
                            except ValueError:
                                continue
                            if p.get("type") == "text" and needle in p.get("text", ""):
                                return True
                        elif needle in self._v2_text(d):
                            return True
                return False
            finally:
                c.close()
        except sqlite3.Error:
            return None

    def transcript_has(self, cwd, native_id, needle):
        return self._texts(native_id, needle, ("session_message", "part"))

    def transcript_queued(self, cwd, native_id, needle):
        return self._texts(native_id, needle, ("session_pending", "session_inbox"))

    def where_to_look(self, cwd, first_line):
        return "opencode database %s: session_v2 / session_message, first user message starting %r" \
            % (self.db_path(), first_line)


class Codex(Adapter):
    """Headless only (codex exec); interactive start is left to a plug-in."""
    name = "codex"

    def headless(self, name, model, effort, message, cwd, native_id=None, extra=None):
        extra = extra or {}
        conf = ["-c", 'sandbox_mode="workspace-write"']   # resume takes no -s; force the sandbox with -c
        if extra.get("add_dir"):
            conf += ["-c", "sandbox_workspace_write.writable_roots=%s" % json.dumps(extra["add_dir"])]
        if extra.get("net"):
            conf += ["-c", "sandbox_workspace_write.network_access=true"]
        if model:
            conf += ["-m", model]
        if native_id:   # resume takes no -C: relies on cwd
            return [self.bin, "exec", "resume", "--json", "--skip-git-repo-check"] + conf + [native_id, message]
        return [self.bin, "exec", "--json", "-C", cwd, "--skip-git-repo-check"] + conf + [message]

    def parse_headless(self, text):
        sid, tin, tout, tcache, err = None, 0, 0, 0, False
        for line in text.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("type") == "thread.started":
                sid = sid or e.get("thread_id")
            if e.get("type") == "turn.completed":
                u = e.get("usage") or {}
                tin += u.get("input_tokens", 0)
                tout += u.get("output_tokens", 0)
                tcache += u.get("cached_input_tokens", 0)
            if e.get("type") in ("error", "turn.failed"):
                err = True
        return sid, ("tokens in %d (cached %d) out %d" % (tin, tcache, tout) if tin or tout else ""), err


BUILTIN = {"claude": Claude, "opencode": OpenCode, "codex": Codex}


def get(cfg, tool):
    opts = cfg.get("adapters", {}).get(tool)
    if opts is None and tool not in BUILTIN:
        raise SystemExit("unknown tool: %s (known: %s)" % (tool, ", ".join(sorted(set(BUILTIN) | set(cfg.get("adapters", {}))))))
    opts = opts or {}
    cls = BUILTIN.get(tool)
    if opts.get("class"):
        mod, _, attr = opts["class"].partition(":")
        cls = getattr(importlib.import_module(mod), attr)
    a = cls(opts)
    if cls.name != tool:
        a.name = tool
    return a
