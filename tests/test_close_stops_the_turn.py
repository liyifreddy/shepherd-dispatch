"""close ends the running turn of tools that go on without their window (OpenCode's service, Hermes's gateway,
Codex's daemon), says so when it could not, and ls shows a closed session that still runs. The service is a small
HTTP server here; Hermes and Codex are their state files and a fake tmux."""
import base64
import json
import os
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D  # noqa: E402
from test_hermes import EMPTY  # noqa: E402
from shepherd import adapters, config, dispatch, registry  # noqa: E402

try:
    from shepherd import stop
except ImportError:             # so that these tests run, and fail, on a shepherd without it
    stop = None


class Service(HTTPServer):
    """What OpenCode's background service answers. active: running sessions; shells: [(id, session)]."""

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.active, self.shells, self.calls = set(), [], []
        self.deaf = self.broken = False     # ignores an interrupt; answers errors
        self.wakes = {}                     # shell id -> session that gets a turn when the shell is gone
        threading.Thread(target=self.serve_forever, daemon=True).start()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do(self):
        s = self.server
        path = self.path.split("?")[0]
        if self.headers.get("Authorization") != "Basic " + base64.b64encode(b"opencode:pw").decode():
            return self.answer(401, {})
        if s.broken:
            return self.answer(500, {})
        if self.command != "GET":
            s.calls.append((self.command, path))
        if path == "/api/session/active":
            return self.answer(200, {"data": {i: {"type": "running"} for i in s.active}})
        if path == "/api/shell":
            return self.answer(200, {"data": [{"id": i, "command": "sleep 99", "metadata": {"sessionID": o}}
                                              for i, o in s.shells]})
        if path.startswith("/api/shell/"):
            i = path.rsplit("/", 1)[1]
            s.shells = [x for x in s.shells if x[0] != i]
            if i in s.wakes:
                s.active.add(s.wakes.pop(i))
            return self.answer(204)
        if path.endswith("/interrupt"):
            if not s.deaf:
                s.active.discard(path.split("/")[3])
            return self.answer(200, {"interrupted": True})
        self.answer(404, {})

    do_GET = do_POST = do_DELETE = do

    def answer(self, code, d=None):
        self.send_response(code)
        body = b"" if d is None else json.dumps(d).encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class Closing(D):
    def setUp(self):
        super().setUp()
        if stop:
            for k, v in (("WAIT", 2), ("QUIET", 0.4), ("PRESS", 0.3), ("NO_WAY", 0.6)):
                m = mock.patch.object(stop, k, v)
                m.start()
                self.addCleanup(m.stop)

    def keys(self):
        try:
            with open(os.environ["FAKE_TMUX_CALLS"]) as f:
                return [c[-1] for c in map(json.loads, f) if c[0] == "send-keys"]
        except FileNotFoundError:
            return []


class TestOpenCode(Closing):
    def setUp(self):
        super().setUp()
        self.s = Service()
        self.addCleanup(self.s.server_close)
        self.addCleanup(self.s.shutdown)
        self.service()
        self.reg("o1", tool="opencode")
        with sqlite3.connect(os.environ["SHEPHERD_OPENCODE_DB"]) as c:
            c.execute("create table session_v2 (id text, parent_id text, directory text, time_created int)")
            c.execute("create table session_message (id text, session_id text, type text, seq int, time_created int, "
                      "time_updated int, data text)")
            c.executemany("insert into session_v2 values (?,?,?,1)",
                          [("sid-o1", None, "/w"), ("child", "sid-o1", "/w"), ("other", None, "/w")])

    def service(self, pid=None):
        with open(os.environ["SHEPHERD_OPENCODE_SERVICE"], "w") as f:
            json.dump({"url": "http://127.0.0.1:%d" % self.s.server_port, "pid": pid or os.getpid(), "password": "pw"}, f)

    def test_running_turn_is_stopped(self):
        self.s.active = {"sid-o1", "other"}
        self.assertEqual(self.sh("close", "o1", "--force"), 0, self.err)
        self.assertEqual(self.s.calls, [("POST", "/api/session/sid-o1/interrupt")])
        self.assertEqual(self.s.active, {"other"})
        self.assertIn("stopped: sid-o1", self.out)
        self.assertEqual(self.row("o1")["state"], "closed")

    def test_also_without_force(self):
        self.s.active = {"sid-o1"}
        self.assertEqual(self.sh("close", "o1"), 0, self.err)
        self.assertEqual(self.s.active, set())

    def test_kept_window_goes_on(self):
        self.s.active = {"sid-o1"}
        self.assertEqual(self.sh("close", "o1", "--keep-window"), 0, self.err)
        self.assertEqual(self.s.calls, [])

    def test_not_stopped_says_so(self):
        self.s.active, self.s.deaf = {"sid-o1"}, True
        self.assertEqual(self.sh("close", "o1", "--force"), 3)
        self.assertIn("NOT STOPPED, the session still runs: sid-o1", self.out)
        self.assertIn("not stopped", self.row("o1")["note"])

    def test_no_answer_is_not_stopped(self):
        self.s.broken = True
        self.assertEqual(self.sh("close", "o1", "--force"), 3)
        self.assertIn("cannot tell whether sid-o1 still runs", self.out)

    def test_nothing_runs(self):
        t0 = time.time()
        self.assertEqual(self.sh("close", "o1"), 0, self.err)
        self.assertEqual(self.s.calls, [])
        self.assertIn("no turn was running", self.out)
        self.assertLess(time.time() - t0, 2)

    def test_no_service(self):
        self.s.active = {"sid-o1"}
        self.service(pid=2 ** 22 + 1)            # no such process
        self.assertEqual(self.sh("close", "o1", "--force"), 0, self.err)
        self.assertEqual(self.s.calls, [])

    def test_a_subagent_in_the_background_is_stopped_too(self):
        self.s.active = {"child"}
        self.assertEqual(self.sh("close", "o1", "--force"), 0, self.err)
        self.assertEqual(self.s.active, set())
        self.assertIn("stopped: sid-o1", self.out)

    def test_background_command_needs_force(self):
        # when it ends OpenCode gives the session a new turn, also after an interrupt
        self.s.shells, self.s.wakes = [("sh_1", "sid-o1"), ("sh_2", "other")], {"sh_1": "sid-o1"}
        self.assertEqual(self.sh("close", "o1"), 0, self.err)
        self.assertIn("still running in the background", self.out)
        self.assertIn("sleep 99", self.out)
        self.assertEqual(self.s.calls, [])
        self.assertEqual(self.sh("close", "o1", "--force"), 0, self.err)
        self.assertEqual(self.s.shells, [("sh_2", "other")])
        self.assertEqual(self.s.active, set())
        self.assertIn(("POST", "/api/session/sid-o1/interrupt"), self.s.calls)

    def test_ls_shows_a_closed_session_that_runs(self):
        self.reg("o2", tool="opencode")
        self.sh("close", "o1")
        self.sh("close", "o2")
        self.s.active = {"child"}
        self.assertEqual(self.sh("ls"), 0, self.err)
        self.assertIn("closed · STILL RUNNING", self.out)
        self.assertIn("without its window: o1 ", self.out)
        self.assertNotIn("o2", self.out)
        self.s.active = set()
        self.sh("ls", "--all")
        self.assertNotIn("STILL RUNNING", self.out)
        self.s.broken = True
        self.assertEqual(self.sh("ls", "--all"), 0, self.err)

    def test_claude_code_ends_with_its_window(self):
        self.reg("c1")
        self.assertEqual(self.sh("close", "c1", "--force"), 0, self.err)
        self.assertEqual((self.s.calls, self.keys()), ([], []))


class TestKey(Closing):
    """Hermes and Codex: the interrupt key in the window; each key ends one turn."""

    def start(self, tool, sid, turns, shot=None):
        self.reg("k1", tool="claude")
        registry.update(config.load(), "k1", tool=tool, native_id=sid)
        self.turns = turns
        self.write_state()
        with open(os.environ["FAKE_TMUX_STATE"]) as f:
            st = json.load(f)
        if shot:
            st.setdefault("_pane", {})["agents:k1"], st.setdefault("_cursor", {})["agents:k1"] = shot
        with open(os.environ["FAKE_TMUX_STATE"], "w") as f:
            json.dump(st, f)
        real = dispatch._tmux

        def tmux(cfg, *a):
            if a[0] == "send-keys":
                self.turns -= 1
                self.write_state()
            return real(cfg, *a)
        m = mock.patch.object(dispatch, "_tmux", tmux)
        m.start()
        self.addCleanup(m.stop)


class TestHermes(TestKey):
    def write_state(self):
        d = os.path.join(self.t, "hermes-home")
        os.environ["HERMES_HOME"] = d
        os.makedirs(os.path.join(d, "runtime"), exist_ok=True)
        rows = [{"session_id": "2026_1", "surface": "cli", "metadata": {"live_session_id": "local-1"}},
                {"session_id": "agent:main:local:dm:local-22", "surface": "gateway:local"}]
        if self.turns > 0:
            rows.append({"session_id": "agent:main:local:dm:local-1", "surface": "gateway:local"})
        with open(os.path.join(d, "runtime", "active_sessions.json"), "w") as f:
            json.dump({"entries": rows}, f)

    def test_stopped_also_what_waited_in_the_queue(self):
        self.start("hermes", "local-1", 3, EMPTY["working"])
        self.assertEqual(self.sh("close", "k1", "--force"), 0, self.err)
        self.assertEqual(self.keys(), ["C-c"] * 3)
        self.assertIn("stopped: local-1", self.out)

    def test_idle_gets_no_key(self):
        self.start("hermes", "local-1", 0, EMPTY["placeholder"])
        self.assertEqual(self.sh("close", "k1", "--force"), 0, self.err)
        self.assertEqual(self.keys(), [])

    def test_window_that_does_not_show_the_turn_gets_no_key(self):
        self.start("hermes", "local-1", 1, EMPTY["placeholder"])
        self.assertEqual(self.sh("close", "k1", "--force"), 3)
        self.assertEqual(self.keys(), [])
        self.assertIn("NOT STOPPED, the session still runs: local-1", self.out)
        self.assertIn("shepherd resume k1, send it a line", self.out)
        self.sh("ls")
        self.assertIn("closed · STILL RUNNING", self.out)


class TestCodex(TestKey):
    def write_state(self):
        d = os.path.join(os.environ["CODEX_HOME"], "sessions", "2026")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "rollout-1-c0de.jsonl"), "w") as f:
            for kind in ("task_started", "task_complete", "task_started") + (() if self.turns > 0 else ("turn_aborted",)):
                f.write(json.dumps({"type": "event_msg", "payload": {"type": kind}}, separators=(",", ":")) + "\n")

    def test_stopped(self):
        self.start("codex", "c0de", 1)
        self.assertEqual(self.sh("close", "k1", "--force"), 0, self.err)
        self.assertEqual(self.keys(), ["Escape"])
        self.assertIn("stopped: c0de", self.out)

    def test_an_unfinished_turn_counts_without_a_window_only_while_it_is_written(self):
        self.start("codex", "c0de", 1)
        ad = adapters.get(config.load(), "codex")
        self.assertEqual((ad.turn_running("c0de"), ad.running(["c0de", "beef"])), (True, {"c0de"}))
        old = time.time() - 3600
        os.utime(ad.rollout("c0de"), (old, old))
        self.assertEqual((ad.turn_running("c0de"), ad.turn_running("c0de", window=True), ad.running(["c0de"])),
                         (False, True, set()))
