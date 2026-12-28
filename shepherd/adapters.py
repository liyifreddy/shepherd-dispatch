"""Tool adapters. Each knows how to start its tool (interactive in tmux, or headless),
where the tool keeps its session files, and how to read back the native session id
and the model that actually answered.

Claude Code, OpenCode and Hermes Agent are implemented; Codex is headless-only. Other tools plug in
through config: "adapters": {"mytool": {"class": "my_pkg.my_mod:MyAdapter", ...}}.
"""
import base64
import datetime
import glob
import importlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request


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

    # Does a turn go on when the window it was started in is closed? (shepherd/stop.py) If so: the key that interrupts
    # it in the window, or interrupt() for a tool that is told otherwise.
    outlives_window = False
    stop_key = ""
    stop_by_hand = ""               # what to do when no window shows the turn; {name} {id}

    def may_run(self):
        """False when no session of this tool can run without a window now."""
        return True

    def turn_running(self, native_id, window=False):
        """Does a turn of this session run now? None if this tool cannot tell. window: its window is still open."""
        return None

    def running(self, ids):
        """Those of `ids` with a running turn, whose windows are gone."""
        return {i for i in ids if self.turn_running(i)}

    def interrupt(self, native_id):
        raise NotImplementedError(self.name)

    def background(self, native_id):
        """Commands the session left running in the background, as far as the tool tells."""
        return []

    def stop_background(self, native_id):
        pass

    def mark(self, native_id):
        """Something that changes whenever the session's record gets something new."""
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

    def last_turn(self, cwd, native_id):
        """What the stored session says about its latest turns, or None when it cannot be read:
        {"human": epoch of the last message typed in (by a person, or pasted by the operator) or None,
         "reply": epoch of the last answer given after it or None,
         "last": epoch of the newest entry or None, "what": that entry in a few words}."""
        return None

    def name_session(self, cwd, native_id, name):
        """Give the stored session `name` in the tool's own session list, with the tool's own command.
        -> "" when it carries the name (or the tool names it at the start, or has no names), else why not."""
        return ""

    def prompt_note(self):
        """Something every launch prompt for this tool must say (e.g. how paths look to it), or ""."""
        return ""

    def paste_text(self, text):
        """text as it can be pasted into this tool's window."""
        return text

    def paste_loses(self, text):
        """The characters of text that would not arrive when pasted, even after paste_text; "" if none."""
        return ""

    def show_path(self, path):
        """A local path as this tool can open it."""
        return path

    # headless output carries no session id: `run` looks it up with find_session afterwards
    headless_id_from_store = False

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


_LOG_NAMED = re.compile(r"""--log[ =]+['"]?(/[^\s'"`]+)""")


def logs_named(text):
    """The last log a session named itself (`shepherd stamp ... --log <path>`, an absolute path); None if none."""
    hits = _LOG_NAMED.findall(text or "")
    return hits[-1] if hits else None


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def _epoch(v):
    """ISO time ("2026-12-16T08:30:57.432Z") or epoch seconds / milliseconds -> epoch seconds, or None."""
    if v is None or v == "":
        return None
    if isinstance(v, (int, float)):
        return v / 1000.0 if v > 1e11 else float(v)
    try:
        s = str(v).strip()
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        s = re.sub(r"(\.\d{6})\d+", r"\1", s)
        return datetime.datetime.fromisoformat(s).timestamp()
    except ValueError:
        return None


def _short(s, n=100):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1] + "…"


def real_model(name):
    """name, or "" for "<synthetic>": the lines Claude Code writes itself (an API error, a tool call made
    from code), which say nothing about the model that answers."""
    return "" if str(name or "").startswith("<") else (name or "")


def number(v):
    """v as a whole number of tokens, or 0 when it is none (text, a dict, true, nan, negative)."""
    if isinstance(v, str) and re.match(r"^\s*[0-9]{1,15}\s*$", v):
        v = int(v)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 < v < 1e15:
        return 0
    return int(v)


def tail_lines(path, max_bytes):
    """The last max_bytes of a text file as lines (the first, cut one dropped); [] when unreadable."""
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(0, size - max_bytes))
            data = fh.read()
    except OSError:
        return []
    lines = data.decode("utf-8", "replace").splitlines()
    return lines[1:] if size > max_bytes and lines else lines


# user entries Claude Code writes itself (background-task notices, slash-command echoes): not typed in
_NOT_TYPED = ("<task-notification", "<local-command", "<command-name", "<command-message", "<bash-")

# how much of a transcript's end last_turn reads (a long session's file is tens of MB)
TAIL_BYTES = int(os.environ.get("SHEPHERD_TAIL_BYTES") or 4 * 1024 * 1024)


class Claude(Adapter):
    name = "claude"
    supports_remote_control = True

    def remote_control_args(self, name):
        # claude --remote-control [name]: interactive session with Remote Control on, named.
        return [self.opts.get("remote_control_flag", "--remote-control"), name]

    def projects_dir(self, cwd):
        root = os.path.expanduser(os.environ.get("SHEPHERD_CLAUDE_PROJECTS", "~/.claude/projects"))
        return os.path.join(root, re.sub(r"[^A-Za-z0-9]", "-", os.path.abspath(cwd)))

    def home_files(self):
        """-> (Claude Code's own folder, its state file .claude.json): next to the projects folder when
        SHEPHERD_CLAUDE_PROJECTS moves that, else ~/.claude and ~/.claude.json."""
        moved = os.environ.get("SHEPHERD_CLAUDE_PROJECTS")
        home = os.path.dirname(os.path.abspath(os.path.expanduser(moved or "~/.claude/projects")))
        return home, os.path.join(home if moved else os.path.dirname(home), ".claude.json")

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
                    elif hit and o.get("type") == "assistant" and real_model(msg.get("model")):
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

    def last_turn(self, cwd, native_id):
        """Read from the end of the session's .jsonl. A human message is a user entry with typed text (not a
        tool result, not a meta / compact-summary entry); a reply is an assistant entry with text."""
        if not native_id:
            return None
        f = os.path.join(self.projects_dir(cwd), native_id + ".jsonl")
        if not os.path.isfile(f):
            return None
        human = reply = last = seen = None
        what = ""
        for line in tail_lines(f, TAIL_BYTES):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            if not isinstance(o, dict) or o.get("isSidechain") or o.get("type") not in ("user", "assistant"):
                continue
            t = _epoch(o.get("timestamp"))
            if t is None:
                continue
            msg = o.get("message") if isinstance(o.get("message"), dict) else {}
            content = msg.get("content")
            if o["type"] == "user":
                if o.get("isMeta") or o.get("isCompactSummary"):
                    continue
                if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result"
                                                     for c in content):
                    last, what = t, "tool result"
                    continue
                text = _text_of(content)
                if not text.strip() or text.lstrip().startswith(_NOT_TYPED):
                    continue
                human, reply, last, what = t, None, t, "message in: " + _short(text, 80)
                continue
            texts, tools = [], []
            for c in content if isinstance(content, list) else []:
                if isinstance(c, dict) and c.get("type") == "text" and c.get("text", "").strip():
                    texts.append(c["text"])
                elif isinstance(c, dict) and c.get("type") == "tool_use":
                    inp = c.get("input") if isinstance(c.get("input"), dict) else {}
                    arg = inp.get("command") or inp.get("description") or inp.get("file_path") or inp.get("code") or ""
                    seen = logs_named(inp.get("command") or inp.get("code") or "") or seen
                    tools.append("%s %s" % (c.get("name") or "tool", _short(arg, 80)))
            if isinstance(content, str) and content.strip():
                texts.append(content)
            for x in texts:
                seen = logs_named(x) or seen
            if texts:
                reply = t if human is not None else reply
            if texts or tools:
                last = t
                what = ("tool " + tools[-1]) if tools else ("text: " + _short(texts[-1], 80))
        return {"human": human, "reply": reply, "last": last, "what": what, "log_seen": seen}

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

    def tabs_path(self):
        return os.path.expanduser(os.environ.get("SHEPHERD_OPENCODE_TABS",
                                                 "~/.local/state/opencode/latest/tui/tabs.json"))

    def close_tab(self, native_id, backup_dir, keep=5):
        """Take this session's tab out of OpenCode's own tab bar (tabs.json: "global" and each "cwd" scope
        hold "tabs" [{"sessionID", "title"}] and "unread" {id: ...}). The session itself is not touched; a
        running OpenCode picks the file up. The old file is copied to backup_dir first (newest keep kept).
        -> number of tabs closed, or None when there is no tabs file or it cannot be read."""
        p = self.tabs_path()
        if not native_id or not os.path.isfile(p):
            return None
        try:
            with open(p, "rb") as fh:
                raw = fh.read()
            t = json.loads(raw.decode("utf-8"))
        except (OSError, ValueError):
            return None
        if not isinstance(t, dict):
            return None
        scopes = [t.get("global")] + list((t.get("cwd") or {}).values())
        gone, changed = 0, False
        for s in scopes:
            if not isinstance(s, dict):
                continue
            tabs = s.get("tabs") or []
            keep_tabs = [x for x in tabs if not (isinstance(x, dict) and x.get("sessionID") == native_id)]
            gone += len(tabs) - len(keep_tabs)
            if "tabs" in s:
                s["tabs"] = keep_tabs
            if isinstance(s.get("unread"), dict) and native_id in s["unread"]:
                s["unread"].pop(native_id)
                changed = True
            changed = changed or len(tabs) != len(keep_tabs)
        if not changed:
            return 0
        os.makedirs(backup_dir, exist_ok=True)
        with open(os.path.join(backup_dir, "tabs-%s.json" % datetime.datetime.now().strftime("%Y%m%d-%H%M%S-%f")),
                  "wb") as fh:
            fh.write(raw)
        for old in sorted(f for f in os.listdir(backup_dir) if f.startswith("tabs-"))[:-keep]:
            os.remove(os.path.join(backup_dir, old))
        tmp = p + ".tmp-shepherd"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(t, fh, ensure_ascii=False)
        os.replace(tmp, p)
        return gone

    # --- its background service (2.x) runs the turns, not the window. It is asked over HTTP, as OpenCode's own
    # programs do; not with `opencode api`, which starts a service where none runs.
    outlives_window = True

    def _service(self):
        """(url, password) of the service sessions run in, or None: no service, turns end with their window."""
        args = list(self.opts.get("args", []))
        if "--standalone" in args:
            return None
        for i, a in enumerate(args):
            if a.startswith("--server"):
                url = a.partition("=")[2] or (args[i + 1] if i + 1 < len(args) else "")
                return url.rstrip("/"), os.environ.get("OPENCODE_SERVER_PASSWORD", "")
        p = os.environ.get("SHEPHERD_OPENCODE_SERVICE") or os.path.join(
            os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), "opencode", "service.json")
        try:
            with open(p, encoding="utf-8") as fh:
                d = json.load(fh)
            os.kill(int(d["pid"]), 0)
            return d["url"].rstrip("/"), d.get("password") or ""
        except PermissionError:
            return None                 # that pid is someone else's process by now
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return None

    def _api(self, method, path, **query):
        """The service's answer as a dict ({} when it has no body), None when it gives none."""
        at = self._service()
        if not at:
            return None
        q = urllib.request.Request(at[0] + path + ("?" + urllib.parse.urlencode(query) if query else ""), method=method)
        q.add_header("Authorization", "Basic " + base64.b64encode(("opencode:" + at[1]).encode()).decode())
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # it is on this machine
            with opener.open(q, timeout=10) as a:
                d = json.loads(a.read().decode("utf-8") or "{}")
            return d if isinstance(d, dict) else None
        except (OSError, ValueError):
            return None

    def _active(self):
        """Ids of the sessions with a running turn, or None."""
        if not self._service():
            return set()
        d = self._api("GET", "/api/session/active")
        return set(d["data"]) if d and isinstance(d.get("data"), dict) else None

    def _query(self, sql, args=()):
        try:
            c = self._connect()
            try:
                return c.execute(sql, args).fetchall()
            finally:
                c.close()
        except sqlite3.Error:
            return []

    def _tree(self, native_id):
        """{id: directory} of a session and the sessions its subagents run in."""
        return dict([(native_id, "")] + self._query(
            "with recursive t(id) as (select ? union select s.id from session_v2 s join t on s.parent_id = t.id) "
            "select s.id, s.directory from session_v2 s join t on s.id = t.id", (native_id,)))

    def may_run(self):
        return self._service() is not None

    def turn_running(self, native_id, window=False):
        a = self._active()
        return None if a is None else bool(a & set(self._tree(native_id)))

    def running(self, ids):
        out, ids = set(), set(ids)
        for sid in self._active() or ():
            seen = set()
            while sid and sid not in seen:
                seen.add(sid)
                if sid in ids:
                    out.add(sid)
                sid = next((p for (p,) in self._query("select parent_id from session_v2 where id = ?", (sid,))), None)
        return out

    def interrupt(self, native_id):
        for sid in (self._active() or set()) & set(self._tree(native_id)):
            self._api("POST", "/api/session/%s/interrupt" % sid)

    def _shells(self, native_id):
        tree, out = self._tree(native_id), []
        if not self._service():
            return []
        for d in {x for x in tree.values() if x}:
            got = (self._api("GET", "/api/shell", **{"location[directory]": d}) or {}).get("data") or []
            out += [(x["id"], d, x.get("command") or "") for x in got if (x.get("metadata") or {}).get("sessionID") in tree]
        return out

    def background(self, native_id):
        return [c for _, _, c in self._shells(native_id)]

    def stop_background(self, native_id):
        for i, d, _ in self._shells(native_id):
            self._api("DELETE", "/api/shell/" + i, **{"location[directory]": d})

    def mark(self, native_id):
        ids = sorted(self._tree(native_id))
        return self._query("select count(*), max(time_updated) from session_message where session_id in (%s)"
                           % ",".join("?" * len(ids)), ids)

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

    def last_turn(self, cwd, native_id):
        """From the database: v2 session_message (type user / assistant), else v1 message (data "role").
        A user message is a human one; a reply is an assistant message after it (time_updated: when it ended)."""
        if not native_id or not os.path.isfile(self.db_path()):
            return None
        try:
            c = self._connect()
            try:
                tabs = self._tables(c)
                rows = []
                if "session_message" in tabs:
                    rows = [(typ, tc, tu, self._v2_text(d)) for typ, tc, tu, d in c.execute(
                        "select type, time_created, time_updated, data from session_message where session_id = ? "
                        "and type in ('user', 'assistant') order by time_created, seq", (native_id,))]
                if not rows and "message" in tabs:
                    for tc, tu, d in c.execute("select time_created, time_updated, data from message "
                                               "where session_id = ? order by time_created", (native_id,)):
                        try:
                            role = (json.loads(d) or {}).get("role")
                        except (ValueError, AttributeError):
                            role = None
                        if role in ("user", "assistant"):
                            rows.append((role, tc, tu, ""))
            finally:
                c.close()
        except sqlite3.Error:
            return None
        if not rows:
            return None
        human = reply = last = None
        what = ""
        for typ, tc, tu, text in rows:
            t0, t1 = _epoch(tc), _epoch(tu) or _epoch(tc)
            if typ == "user":
                human, reply, last, what = t0, None, t0, "message in: " + _short(text, 80)
            else:
                if human is not None:
                    reply = t1
                last, what = t1, ("text: " + _short(text, 80)) if text.strip() else "assistant step"
        return {"human": human, "reply": reply, "last": last, "what": what}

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

    # A Codex with its app-server daemon runs the turn there; the window only shows it.
    outlives_window = True
    stop_key = "Escape"
    stop_by_hand = "codex resume {id}, then Esc"
    RECENT = 600                    # seconds

    def turn_running(self, native_id, window=False):
        """The last turn in the rollout file has begun and not ended. Without a window that is also what a Codex
        that was killed leaves behind: then it counts only while the file is being written."""
        f = self.rollout(native_id)
        if not f:
            return None if window else False
        try:
            if not window and time.time() - os.path.getmtime(f) > self.RECENT:
                return False
            with open(f, "rb") as fh:
                data = fh.read()
        except OSError:
            return None
        end = max(data.rfind(b'"type":"task_complete"'), data.rfind(b'"type":"turn_aborted"'))
        return data.rfind(b'"type":"task_started"') > end

    def running(self, ids):
        new = [f for f in glob.glob(os.path.join(self.sessions_dir(), "**", "rollout-*.jsonl"), recursive=True)
               if time.time() - os.path.getmtime(f) <= self.RECENT]
        return {i for i in ids if any(i in os.path.basename(f) for f in new) and self.turn_running(i)}

    def mark(self, native_id):
        f = self.rollout(native_id)
        return os.path.getsize(f) if f else None

    def sessions_dir(self):
        return os.path.join(os.path.expanduser(os.environ.get("CODEX_HOME") or "~/.codex"), "sessions")

    def rollout(self, native_id):
        """The session's rollout file, or None."""
        hits = glob.glob(os.path.join(self.sessions_dir(), "**", "rollout-*%s*.jsonl" % native_id),
                         recursive=True) if native_id else []
        return max(hits, key=os.path.getmtime) if hits else None

    def last_turn(self, cwd, native_id):
        """From codex's rollout file (sessions/YYYY/MM/DD/rollout-...-<id>.jsonl): response_item messages
        with role user / assistant. Codex adds its own user-role context blocks (they start with "<"):
        those are not counted as typed in."""
        f = self.rollout(native_id)
        if not f:
            return None
        human = reply = last = None
        what = ""
        for line in tail_lines(f, TAIL_BYTES):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            p = o.get("payload") if isinstance(o, dict) and isinstance(o.get("payload"), dict) else {}
            if o.get("type") != "response_item" or p.get("type") != "message":
                continue
            t = _epoch(o.get("timestamp"))
            text = "".join(c.get("text", "") for c in p.get("content") or [] if isinstance(c, dict))
            if t is None:
                continue
            if p.get("role") == "user" and text.strip() and not text.lstrip().startswith("<"):
                human, reply, last, what = t, None, t, "message in: " + _short(text, 80)
            elif p.get("role") == "assistant":
                if human is not None:
                    reply = t
                last, what = t, "text: " + _short(text, 80)
        return {"human": human, "reply": reply, "last": last, "what": what}


class Hermes(Adapter):
    """Hermes Agent (Nous Research), its classic prompt (`hermes chat --cli`). Everything stored is read and
    named through Hermes's own command (`hermes sessions list / export / rename`), never from its database:
    with Hermes on Windows and shepherd in WSL the two would open one live SQLite file from two systems."""
    name = "hermes"
    headless_id_from_store = True
    LIST = 20                       # how many of the newest sessions find_sessions looks at
    _firsts = {}                    # (bin, id) -> (first message, its epoch, epoch of the last one seen)
    _full = {}                      # (bin, id) -> (time read, export); reused for a few seconds

    def __init__(self, opts):
        super().__init__(opts)
        if not self.bin:            # default: Hermes on this system, else the Windows one, seen from WSL
            own = shutil.which("hermes")
            win = shutil.which("hermes.exe")
            self.bin = "hermes" if own and not own.startswith("/mnt/") or not win else "hermes.exe"
        self.windows = self.bin.lower().endswith(".exe")

    # --- starting
    def _model_args(self, model, effort):
        return (["-m", model] if model else []) + (["--reasoning", effort] if effort else [])

    def _fits(self, text):
        # Windows takes at most 32767 characters of command line
        if self.windows and len(text) + text.count('"') > 30000:
            raise NotImplementedError("hermes: the prompt has %d characters, too long for a Windows command "
                                      "line; put the text in a file and name it in a short prompt" % len(text))

    def interactive(self, name, model, effort, prompt):
        # -q on a terminal is the first message of an interactive session, not a one-shot run
        self._fits(prompt)
        return {}, [self.bin, "chat", "--cli"] + self._model_args(model, effort) \
            + list(self.opts.get("args", [])) + ["-q", prompt]

    def resume_interactive(self, name, model, effort, native_id):
        # a stored session keeps its model and effort; Hermes refuses to resume with -m
        return {}, [self.bin, "chat", "--cli", "--resume", native_id] + list(self.opts.get("args", []))

    def headless(self, name, model, effort, message, cwd, native_id=None, extra=None):
        # -z prints the last answer only and approves every command by itself
        self._fits(message)
        return [self.bin, "-z", message] \
            + (["--resume", native_id] if native_id else self._model_args(model, effort)) + list(self.opts.get("args", []))

    def prompt_note(self):
        note = self.opts.get("prompt_note")
        if note is not None or not self.windows:
            return note or ""
        return ("You run on Windows; the paths above are WSL paths. /mnt/c/x is C:\\x (each drive likewise), any "
                "other /x/y is %sx\\y, which your file tools can read but not write. Write there, and run shepherd, "
                "through WSL: wsl.exe -e bash -lc '<command>'. shepherd does not know who calls it from there: "
                "give --from <your session name> to notify, --name <it> --log <your log> to stamp." % self.show_path("/"))

    # --- pasting. What tmux pastes reaches a Windows program as key presses; symbols and punctuation outside
    # ASCII (a middle dot, arrows, dashes, curly quotes, emoji) get lost there. Letters of any script and
    # full-width characters arrive.
    ASCII = {"·": "-", "•": "-", "→": "->", "←": "<-", "—": "--", "–": "-", "…": "...", "“": '"', "”": '"',
             "„": '"', "‘": "'", "’": "'", "\xa0": " ", "×": "x", "≤": "<=", "≥": ">=", "≠": "!=", "±": "+/-"}

    def paste_text(self, text):
        return "".join(self.ASCII.get(c, c) for c in text) if self.windows else text

    def paste_loses(self, text):
        if not self.windows:
            return ""

        def arrives(c):
            return c < "\x7f" or ord(c) < 0x10000 and (
                unicodedata.category(c)[0] == "L" or unicodedata.east_asian_width(c) in ("W", "F"))
        return "".join(sorted({c for c in self.paste_text(text) if not arrives(c)}))

    def show_path(self, path):
        if not self.windows:
            return path
        try:
            p = subprocess.run(["wslpath", "-w", path], capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.SubprocessError):
            return path
        return p.stdout.strip() if p.returncode == 0 and p.stdout.strip() else path

    # --- the turn runs in Hermes's gateway; the window only shows it
    outlives_window = True
    stop_key = "C-c"                # what waits in the queue is taken next, so it can need more than one
    stop_by_hand = "shepherd resume {name}, send it a line (only then its window shows the running turn), close it again"

    def turn_running(self, native_id, window=False):
        """Hermes lists what is open in runtime/active_sessions.json; the gateway itself stands there with a session
        only while it runs a turn of it."""
        exe = shutil.which(self.bin) or self.bin
        home = os.environ.get("HERMES_HOME") or (os.path.dirname(os.path.dirname(os.path.abspath(exe))) if self.windows
                                                 else os.path.expanduser("~/.hermes"))
        try:
            with open(os.path.join(home, "runtime", "active_sessions.json"), encoding="utf-8") as fh:
                d = json.load(fh)
        except (OSError, ValueError):
            return None
        rows = d.get("entries") if isinstance(d, dict) else None
        if not isinstance(rows, list):
            return None
        return any(isinstance(e, dict) and str(e.get("surface") or "").startswith("gateway")
                   and str(e.get("session_id") or "").split(":")[-1] == native_id for e in rows)     # "agent:main:local:dm:<id>"

    # --- stored sessions
    def _sessions(self, *args):
        """`hermes sessions ...` -> (exit code, output), (None, "") when it could not be run."""
        try:
            p = subprocess.run([self.bin, "sessions"] + list(args), stdin=subprocess.DEVNULL, capture_output=True,
                               timeout=float(self.opts.get("sessions_timeout") or 30))
        except (OSError, subprocess.SubprocessError):
            return None, ""
        return p.returncode, (p.stdout + p.stderr).decode("utf-8", "replace")

    @staticmethod
    def _json_lines(out):
        rows = []
        for line in out.split("\n"):
            if line.startswith("{"):
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    pass
        return [r for r in rows if isinstance(r, dict)]

    def _typed(self, native_id):
        """The session's user messages, oldest first; None when they cannot be read, False when Hermes has
        no such session."""
        if not native_id:
            return False
        rc, out = self._sessions("export", "--session-id", native_id, "--only", "user-prompts", "-")
        if rc == 0:
            return self._json_lines(out)
        return False if rc is not None and native_id in out else None

    def export(self, native_id):
        """The stored session with all its messages, or None. Hermes refuses very long ones."""
        key = (self.bin, native_id)
        t, d = self._full.get(key, (0, None))
        if time.time() - t > 3:
            rc, out = self._sessions("export", "--session-id", native_id, "-") if native_id else (1, "")
            d = (self._json_lines(out) or [None])[0] if rc == 0 else None
            self._full[key] = (time.time(), d)
        return d

    @staticmethod
    def _messages(d):
        return [m for m in (d or {}).get("messages") or [] if isinstance(m, dict)]

    def _model(self, d):
        """The model of an exported session once it has answered, else ""."""
        return str(d.get("model") or "") if any(m.get("role") == "assistant" for m in self._messages(d)) else ""

    def find_sessions(self, cwd, first_line, since):
        rc, out = self._sessions("list", "--all", "--limit", str(self.LIST), "--workspace",
                                 os.path.basename(os.path.abspath(cwd)))
        ids, body = [], False
        for line in out.splitlines() if rc == 0 else []:
            if line.startswith("─"):
                body = True
            elif body and re.search(r"\s\S*\d\S{7,}$", line.rstrip()):
                ids.append(line.split()[-1])
        hits, idle = [], 0
        for sid in ids:             # the list is by last activity, newest first
            key = (self.bin, sid)
            if key not in self._firsts:
                rows = self._typed(sid)
                if not rows:
                    continue
                self._firsts[key] = (str(rows[0].get("text") or ""), _epoch(rows[0].get("created_at")) or 0,
                                     _epoch(rows[-1].get("created_at")) or 0)
            text, t, latest = self._firsts[key]
            if t >= int(since) and first_line_matches(text, first_line):
                hits.append((t, sid))
            idle = idle + 1 if latest < int(since) else 0
            if idle >= 3:           # nothing typed there since: the rest is older still (each look takes a second)
                break
        return [{"id": sid, "model": self._model(self.export(sid) or {}), "created": t}
                for t, sid in sorted(hits, reverse=True)]

    def find_session(self, cwd, first_line, since):
        return next(iter(self.find_sessions(cwd, first_line, since)), None)

    def session_exists(self, cwd, native_id):
        rows = self._typed(native_id)
        return None if rows is None else rows is not False

    def transcript_has(self, cwd, native_id, needle):
        rows = self._typed(native_id)
        return None if rows is None else any(needle in str(r.get("text") or "") for r in rows or [])

    def transcript_queued(self, cwd, native_id, needle):
        return None                 # its queue is on its screen only: dispatch._hermes_queue

    def last_turn(self, cwd, native_id):
        d = self.export(native_id)
        if not d:
            return None
        human = reply = last = None
        what = ""
        for m in self._messages(d):
            t, role, text = _epoch(m.get("timestamp")), m.get("role"), _text_of(m.get("content"))
            if t is None:
                continue
            if role == "user":
                if m.get("display_kind"):       # a notice Hermes wrote itself (a background job ended)
                    continue
                text = re.sub(r"^\[OUT-OF-BAND USER MESSAGE[^\]]*\]\s*", "", text)
                human, reply, last, what = t, None, t, "message in: " + _short(text, 80)
            elif role == "assistant":
                if human is not None:
                    reply = t
                last, what = t, ("text: " + _short(text, 80)) if text.strip() else "assistant step"
        return {"human": human, "reply": reply, "last": last, "what": what}

    def context(self, native_id):
        """-> (tokens or None, model, window or 0) as Hermes itself counts them (its status line): the last
        request plus its answer, and the context length of the model's route."""
        d = self.export(native_id) or {}
        mc = d.get("model_config")
        try:
            mc = json.loads(mc) if isinstance(mc, str) else mc
        except ValueError:
            mc = None
        mc = mc if isinstance(mc, dict) else {}
        use = mc.get("_usage_anchor") if isinstance(mc.get("_usage_anchor"), dict) else {}
        route = mc.get("_context_route") if isinstance(mc.get("_context_route"), dict) else {}
        n = number(use.get("prompt_tokens"))
        return (n + number(use.get("completion_tokens"))) if n else None, str(d.get("model") or ""), \
            number(route.get("context_length"))

    def name_session(self, cwd, native_id, name):
        """Hermes titles a session by its first messages; a title set with `sessions rename` stays. Titles are
        unique: when an older session holds the name, this one gets the start of its id added."""
        out = ""
        short = re.sub(r"^local-", "", native_id)[:8]
        for title in (name, "%s (%s)" % (name, short)):
            rc, out = self._sessions("rename", native_id, title)
            if rc == 0:
                return ""
        return "hermes sessions rename failed: %s" % (_short(out) or "no answer from %s" % self.bin)

    def model_matches(self, wanted, seen):
        return super().model_matches(wanted, seen) or super().model_matches((wanted or "").rsplit("/", 1)[-1], seen)

    def where_to_look(self, cwd, first_line):
        return "`%s sessions list --all`, a session whose first message starts with %r" % (self.bin, first_line)


BUILTIN = {"claude": Claude, "opencode": OpenCode, "codex": Codex, "hermes": Hermes}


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
