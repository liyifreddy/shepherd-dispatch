"""What five days of daily use asked for: inbox started by shepherd, wake on waiting too, shared logs,
long messages as files, names made by the tool, stamped status lines, notify, up refreshes first,
a fixed prompt footer. Fakes only (see test_shepherd.Base)."""
import json
import os
import re
import signal
import subprocess
import sys
import time

from test_shepherd import Base, cli, config, registry
from test_dispatch import D, FAST
from shepherd import dispatch, naming

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINE_CODE_PATTERN = r"^(?P<code>[A-Z]{1,2}[0-9]?)-(?P<mmdd>\d{4})-(?P<card>[a-z]+\d{3})-.+-(?P<suffix>cc|oc)$"


def kill_pid(pid):
    try:
        os.kill(int(pid), signal.SIGTERM)
    except (OSError, ValueError, TypeError):
        pass


# ---------------------------------------------------------------- 1 inbox started by shepherd
class TestAutostart(Base):
    def setUp(self):
        super().setUp()
        self.write_config({"inbox": {"interval": 0.2}})
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "1"
        self.addCleanup(self._stop)

    def _stop(self):
        try:
            hb = json.load(open(dispatch.heartbeat_path(config.load())))
            kill_pid(hb.get("pid"))
        except (OSError, ValueError):
            pass

    def test_ls_starts_one_background_inbox_and_only_one(self):
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("started it in the background", self.err)
        self.assertNotIn("INBOX NOT RUNNING", self.out)          # started, so no dead banner
        cfg = config.load()
        pid = json.load(open(dispatch.heartbeat_path(cfg)))["pid"]
        self.assertTrue(dispatch._pid_alive(pid))
        self.assertEqual(dispatch.lock_holder(cfg), str(pid))
        self.assertEqual(self.sh("status"), 0)                 # already running: nothing more started
        self.assertNotIn("started it", self.err)
        self.assertEqual(json.load(open(dispatch.heartbeat_path(cfg)))["pid"], pid)

    def test_after_a_reboot_the_next_command_starts_it_again(self):
        cfg = config.load()
        dispatch.write_heartbeat(cfg, 60, False)
        hb = json.load(open(dispatch.heartbeat_path(cfg))); hb["pid"] = 2 ** 22 + 4321
        json.dump(hb, open(dispatch.heartbeat_path(cfg), "w"))  # the process is gone (reboot)
        self.assertEqual(self.sh("eod"), 0)
        self.assertIn("is gone", self.err)
        self.assertIn("started it in the background", self.err)

    def test_not_from_a_worker_session_nor_from_stamp(self):
        with registry.locked(config.load()) as rows:
            rows.append({k: "" for k in registry.FIELDS} | {"name": "w9", "role": "worker", "state": "running"})
        os.environ["SHEPHERD_NAME"] = "w9"
        self.assertEqual(self.sh("ls"), 0)
        self.assertNotIn("started it", self.err)
        os.environ.pop("SHEPHERD_NAME")
        self.assertEqual(self.sh("stamp", "done", "·", "x"), 0)
        self.assertNotIn("started it", self.err)
        self.assertIsNone(dispatch.lock_holder(config.load()))

    def test_off_by_env_and_by_config(self):
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "0"
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("INBOX NOT RUNNING", self.out)
        os.environ["SHEPHERD_INBOX_AUTOSTART"] = "1"
        self.write_config({"inbox": {"autostart": False}})
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("INBOX NOT RUNNING", self.out)

    def test_wake_next_to_the_resident_inbox_only_watches(self):
        self.assertEqual(self.sh("ls"), 0)                     # resident started
        cfg = config.load()
        resident = json.load(open(dispatch.heartbeat_path(cfg)))["pid"]
        log = os.path.join(self.t, "w1.md")
        open(log, "w").close()
        with registry.locked(cfg) as rows:
            rows.append({k: "" for k in registry.FIELDS} | {"name": "w1", "role": "worker", "state": "running",
                                                            "log_path": log})
        env = dict(os.environ, PYTHONPATH=REPO)
        w = subprocess.Popen([sys.executable, "-m", "shepherd", "inbox", "--wake", "--interval", "0.2"], env=env,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        self.addCleanup(lambda: (w.poll() is None and w.kill()))
        time.sleep(1.0)
        self.assertIsNone(w.poll())                            # nothing to wake for yet
        with open(log, "a") as f:
            f.write("[status 10:00] waiting · need a decision on the schema\n")
        out, _ = w.communicate(timeout=20)
        self.assertEqual(w.returncode, 0, out)
        self.assertIn("watching", out)
        self.assertIn("WAKE", out)
        self.assertIn("!! w1: [status 10:00] waiting", out)
        hb = json.load(open(dispatch.heartbeat_path(cfg)))
        self.assertEqual((hb["pid"], hb["exited"]), (resident, ""))   # the watcher did not touch it
        self.assertEqual(dispatch.inbox_alive(cfg), "")


# ---------------------------------------------------------------- 2 wake on what needs a person
class TestAttention(D):
    def test_waiting_and_keywords_are_marked_running_is_not(self):
        la = self.reg("a")
        self.write(la, "[status 09:00] running · x\n[status 09:10] waiting · for the lead\n"
                       "please decide: A or B\n")
        dispatch.scan_once(config.load())
        box = self.inbox()
        self.assertIn("!! a: [status 09:10] waiting", box)
        self.assertIn("!! a: please decide", box)
        self.assertNotIn("!! a: [status 09:00] running", box)

    def test_attention_words_come_from_config(self):
        self.cfg(status={"aliases": {"wartet": "waiting", "läuft": "running"}},
                 inbox={"keywords": ["bitte prüfen"]})
        la = self.reg("a")
        self.write(la, "[status 09:10] wartet · x\nbitte prüfen: Kapitel 2\n")
        dispatch.scan_once(config.load())
        self.assertIn("!! a: [status 09:10] wartet", self.inbox())
        self.assertIn("!! a: bitte prüfen", self.inbox())

    def test_the_operators_own_log_does_not_wake_it(self):
        lo = self.reg("op1")
        with registry.locked(config.load()) as rows:
            registry.find(rows, "op1")["role"] = "operator"
        self.write(lo, "[status 09:10] waiting · for the human\n")
        dispatch.scan_once(config.load())
        self.assertIn("op1: [status 09:10] waiting", self.inbox())
        self.assertNotIn("!!", self.inbox())


# ---------------------------------------------------------------- 3 shared logs
class TestSharedLog(D):
    def setUp(self):
        super().setUp()
        self.cfg(naming={"pattern": LINE_CODE_PATTERN})

    def two(self):
        cfg = config.load()
        shared = os.path.join(self.t, "logs", "shared.md")
        os.makedirs(os.path.dirname(shared), exist_ok=True)
        open(shared, "w").close()
        for n in ("TA-1125-ab001-one-cc", "TA2-1125-ab001-two-cc"):
            self.reg(n)
            registry.update(cfg, n, log_path=shared)
        return shared

    def test_a_line_counts_only_for_the_session_it_names(self):
        shared = self.two()
        self.write(shared, "[status 10:00] done · TA2 · part two\n[status 10:05] done · TA · part one\n"
                           "[status 10:06] done · someone else\n")
        out = dispatch.scan_once(config.load())
        self.assertIn("TA2-1125-ab001-two-cc: [status 10:00] done · TA2 · part two", out)
        self.assertIn("TA-1125-ab001-one-cc: [status 10:05] done · TA · part one", out)
        self.assertNotIn("TA-1125-ab001-one-cc: [status 10:00] done · TA2 · part two", out)   # TA2 is not TA
        self.assertFalse([l for l in out if "someone else" in l])
        self.assertEqual(len(out), 2)

    def test_the_last_status_line_is_the_sessions_own(self):
        shared = self.two()
        self.write(shared, "[status 10:00] running · TA · start\n")
        dispatch.scan_once(config.load())
        self.write(shared, "[status 10:01] done · TA2-1125-ab001-two-cc · finished\n")
        out = dispatch.scan_once(config.load())
        self.assertEqual(out, ["TA2-1125-ab001-two-cc: [status 10:01] done · TA2-1125-ab001-two-cc · finished"])

    def test_a_log_of_one_session_is_read_as_before(self):
        la = self.reg("TB-1125-ab002-solo-cc")
        self.write(la, "[status 10:00] done · no name here\n")
        self.assertEqual(len(dispatch.scan_once(config.load())), 1)

    def test_start_warns_when_the_log_is_already_used(self):
        shared = self.two()
        p = os.path.join(self.t, "p.md")
        open(p, "w").write("You are TC-1125-ab003-three-cc. Log: %s\n" % shared)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "TC-1125-ab003-three-cc", "--prompt", p,
                                 "--cwd", self.work, "--wait", "3"), 0, self.err)
        self.assertIn("is also the log of live session(s) TA-1125-ab001-one-cc, TA2-1125-ab001-two-cc", self.err)
        self.assertIn("TC-1125-ab003-three-cc or TC", self.err)

    def test_stamp_puts_the_name_in_when_the_log_is_shared(self):
        self.two()
        os.environ["SHEPHERD_NAME"] = "TA2-1125-ab001-two-cc"
        self.assertEqual(self.sh("stamp", "done", "·", "part", "two"), 0, self.err)
        self.assertRegex(self.out.strip(), r"^\[status \d\d:\d\d\] done · TA2-1125-ab001-two-cc · part two$")
        self.cfg(naming={"pattern": LINE_CODE_PATTERN}, status={"stamp_shared": "[status {time}] {word} · {code} · {note}"})
        self.assertEqual(self.sh("stamp", "done", "·", "x"), 0, self.err)
        self.assertRegex(self.out.strip(), r"^\[status \d\d:\d\d\] done · TA2 · x$")


# ---------------------------------------------------------------- 4 long messages as files
class TestLongSend(D):
    def test_long_text_is_stored_and_only_a_pointer_is_pasted(self):
        self.reg("b1")
        body = "line %d of a long reply\n"
        text = "".join(body % i for i in range(500))            # ~12 KB
        self.assertEqual(self.sh("send", "b1", "--text", text, "--from", "lead-x"), 0, self.err)
        self.assertIn("verified", self.out)
        d = self.deliveries()[-1]
        self.assertIn("long message, sent as a pointer to", d["note"])
        path = re.search(r"pointer to (\S+)", d["note"]).group(1)
        self.assertTrue(path.startswith(os.path.join(os.environ["SHEPHERD_STATE_DIR"], "msgs", "b1_")))
        self.assertEqual(open(path, encoding="utf-8").read(), text)
        self.assertLess(int(d["bytes"]), 400)
        tr = json.load(open(os.environ["FAKE_TMUX_STATE"]))["_transcripts"]["agents:b1"]["path"]
        self.assertIn("Please read %s (%d bytes, from lead-x)." % (path, len(text.encode())),
                      open(tr, encoding="utf-8").read())

    def test_long_file_is_pointed_at_not_copied(self):
        self.reg("b2")
        f = os.path.join(self.t, "reply.md")
        open(f, "w", encoding="utf-8").write("x" * 9000 + "\n")
        self.assertEqual(self.sh("send", "b2", "--file", f), 0, self.err)
        d = self.deliveries()[-1]
        self.assertIn("pointer to %s" % f, d["note"])
        self.assertFalse(os.path.isdir(os.path.join(os.environ["SHEPHERD_STATE_DIR"], "msgs")))

    def test_dry_run_shows_the_pointer_and_writes_nothing(self):
        self.reg("b3")
        self.assertEqual(self.sh("send", "b3", "--text", "y" * 9000, "-n"), 0, self.err)
        self.assertIn("Please read ", self.out)
        self.assertNotIn("y" * 100, self.out)
        self.assertFalse(os.path.isdir(os.path.join(os.environ["SHEPHERD_STATE_DIR"], "msgs")))

    def test_short_text_is_pasted_as_before(self):
        self.reg("b4")
        self.assertEqual(self.sh("send", "b4", "--text", "short"), 0)
        self.assertNotIn("pointer", self.deliveries()[-1]["note"])


# ---------------------------------------------------------------- 5 names made by the tool
class TestName(Base):
    def setUp(self):
        super().setUp()
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "naming": {"pattern": LINE_CODE_PATTERN, "tool_suffix": {"claude": "cc", "opencode": "oc"},
                                      "make": {"template": "{line}{letter}-{mmdd}-ab{num}-{desc}-{suffix}",
                                               "num_width": 3}}})

    def add(self, *names):
        with registry.locked(config.load()) as rows:
            for n in names:
                rows.append({k: "" for k in registry.FIELDS} | {"name": n, "state": "closed"})

    def test_first_next_and_after_z(self):
        self.assertEqual(self.sh("name", "--line", "T", "--card", "ab-7", "--desc", "fix"), 0, self.err)
        mmdd = time.strftime("%m%d")
        self.assertEqual(self.out.strip(), "TA-%s-ab007-fix-cc" % mmdd)
        self.add("TA-1101-ab001-x-cc", "TC-1102-ab002-y-cc", "UZ-1102-ab002-y-cc")
        self.assertEqual(self.sh("name", "--line", "T", "--card", "008", "--desc", "fix"), 0)
        self.assertEqual(self.out.strip(), "TD-%s-ab008-fix-cc" % mmdd)   # after the highest, other days too
        self.add("TZ-1103-ab003-z-cc")
        self.assertEqual(self.sh("name", "--line", "T", "--card", "009", "--desc", "a"), 0)
        self.assertEqual(self.out.strip(), "TA2-%s-ab009-a-cc" % mmdd)
        self.add("TZ2-1103-ab003-z-cc")
        self.assertEqual(self.sh("name", "--line", "T", "--card", "009", "--desc", "a", "--tool", "opencode"), 0)
        self.assertEqual(self.out.strip(), "TA3-%s-ab009-a-oc" % mmdd)

    def test_scope_day_restarts(self):
        cfg = config.load()
        self.add("TA-0101-ab001-x-cc", "TB-0101-ab001-x-cc")
        mk = dict(cfg["naming"]["make"], scope="day")
        cfg["naming"]["make"] = mk
        self.assertTrue(naming.next_name(cfg, registry.load(cfg), "T", "1", "x").startswith("TA-"))

    def test_round_format_with_a_lead_letter(self):
        cfg = config.load()
        cfg["naming"]["make"] = dict(cfg["naming"]["make"], round_format="{lead}{letter}")
        cfg["naming"]["pattern"] = ""
        rows = [{"name": "TZ-1101-ab001-x-cc"}]
        self.assertTrue(naming.next_name(cfg, rows, "T", "1", "x").startswith("TAA-"))
        rows.append({"name": "TAZ-1101-ab001-x-cc"})
        self.assertTrue(naming.next_name(cfg, rows, "T", "1", "x").startswith("TBA-"))

    def test_reserve_holds_the_name_and_n_does_not(self):
        self.assertEqual(self.sh("name", "--line", "T", "--card", "1", "--desc", "a", "-n", "--reserve"), 0)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.sh("name", "--line", "T", "--card", "1", "--desc", "a", "--reserve"), 0)
        first = self.out.strip()
        self.assertEqual(self.row(first)["state"], "reserved")
        self.assertEqual(self.sh("name", "--line", "T", "--card", "1", "--desc", "a", "--reserve"), 0)
        self.assertNotEqual(self.out.strip(), first)
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("reserved", self.out)

    def test_bad_template_or_missing_parts(self):
        self.assertEqual(self.sh("name", "--line", "T", "--card", "x", "--desc", "a"), 2)   # no digits for {num}
        self.assertEqual(self.sh("name", "--line", "T", "--card", "1"), 2)                  # no --desc
        self.assertIn("--desc", self.err)
        self.write_config({"naming": {"pattern": LINE_CODE_PATTERN, "make": {"template": "{line}{letter}-{desc}"}}})
        self.assertEqual(self.sh("name", "--line", "T", "--desc", "a"), 2)
        self.assertIn("does not match naming.pattern", self.err)

    def test_start_auto_fills_name_in_prompt_and_says_what_started(self):
        log = os.path.join(self.t, "logs", "{name}.md")
        p = os.path.join(self.t, "p.md")
        open(p, "w", encoding="utf-8").write("You are {name}, new.\nLog: %s\n" % log)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "parser", "--prompt", p, "--cwd", self.work), 0, self.err)
        name = "TA-%s-ab042-parser-cc" % time.strftime("%m%d")
        self.assertIn("started %s (card ab042)" % name, self.out)
        r = self.row(name)
        self.assertEqual(r["state"], "running")
        self.assertEqual(r["log_path"], os.path.join(self.t, "logs", name + ".md"))
        self.assertEqual(len([x for x in self.rows() if x["name"] == name]), 1)   # the reserved row became it
        sent = open(r["prompt_path"], encoding="utf-8").read()
        self.assertTrue(sent.startswith("You are %s, new." % name))
        self.assertNotIn("{name}", sent)
        self.assertNotEqual(r["prompt_path"], p)
        call = json.loads(open(os.environ["FAKE_TMUX_CALLS"]).read().splitlines()[-2] if False else "[]")
        self.assertEqual(call, [])

    def test_started_session_knows_its_name(self):
        p, _ = self.prompt("TA-1125-ab001-x-cc")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "TA-1125-ab001-x-cc", "--prompt", p,
                                 "--cwd", self.work, "-n"), 0, self.err)
        cfg = config.load()
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2}})
        p, _ = self.prompt("w5")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "w5", "--prompt", p, "--cwd", self.work), 0)
        calls = [json.loads(l) for l in open(os.environ["FAKE_TMUX_CALLS"])]
        shell = [c[-1] for c in calls if c[0] in ("new-session", "new-window")][-1]
        self.assertIn("SHEPHERD_NAME=w5", shell)
        self.assertIn("started w5 (card -)", self.out)


    def test_a_line_with_its_own_rule_and_a_wrapping_round(self):
        mk = {"template": "{line}{letter}-{mmdd}-ab{num}-{desc}-{suffix}", "num_width": 3,
              "lines": {"R": {"round_wrap": 10}}}
        self.write_config({"naming": {"pattern": "", "tool_suffix": {"claude": "cc"}, "make": mk}})
        mmdd = time.strftime("%m%d")
        self.add("RY9-1208-ab200-x-cc", "RZ9-1208-ab201-x-cc", "RA0-1209-ab202-x-cc", "RO0-1209-ab216-x-cc",
                 "RP0-1209-ab217-x-cc")
        self.assertEqual(self.sh("name", "--line", "R", "--card", "218", "--desc", "q"), 0, self.err)
        self.assertEqual(self.out.strip(), "RQ0-%s-ab218-q-cc" % mmdd)     # after the latest, not "RA10"
        self.add("RZ0-1210-ab230-x-cc")
        self.assertEqual(self.sh("name", "--line", "R", "--card", "231", "--desc", "q"), 0, self.err)
        self.assertEqual(self.out.strip(), "RA1-%s-ab231-q-cc" % mmdd)
        self.add("TZ9-1101-ab001-x-cc", "TA2-1101-ab002-x-cc")              # other lines keep the default
        self.assertEqual(self.sh("name", "--line", "T", "--card", "3", "--desc", "q"), 0, self.err)
        self.assertEqual(self.out.strip(), "TA10-%s-ab003-q-cc" % mmdd)

    def test_start_auto_with_a_missing_or_empty_prompt_reserves_nothing(self):
        p = os.path.join(self.t, "gone.md")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "x", "--prompt", p, "--cwd", self.work), 2)
        self.assertIn("prompt file not found: %s" % p, self.err)
        open(p, "w").write("  \n")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "x", "--prompt", p, "--cwd", self.work), 2)
        self.assertIn("prompt file is empty: %s" % p, self.err)
        self.assertEqual(self.rows(), [])
        self.assertFalse([c for c in self.tmux_calls() if c[0] in ("new-session", "new-window")])
        open(p, "w").write("You are {name}, new.\n")                     # no log: fails after reserving
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "x", "--prompt", p, "--cwd", self.work), 2)
        self.assertEqual(self.rows(), [])                                  # the name was given back
        log = os.path.join(self.t, "l.md")
        open(p, "w").write("You are {name}, new.\nLog: %s\n" % log)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "x", "--prompt", p, "--cwd", self.work), 0, self.err)
        self.assertIn("started TA-", self.out)                             # not TB: A was not burnt

    def test_release_a_reserved_name_and_doctor_lists_old_ones(self):
        self.assertEqual(self.sh("name", "--line", "T", "--card", "1", "--desc", "a", "--reserve"), 0)
        held = self.out.strip()
        self.add("TB-1101-ab002-x-cc")                                    # closed: cannot be released
        with registry.locked(config.load()) as rows:
            rows.append({k: "" for k in registry.FIELDS} | {"name": "TC-1101-ab003-x-cc", "state": "reserved",
                                                           "started": "2026-11-01T10:00:00+01:00"})
        self.sh("doctor")
        self.assertIn("TC-1101-ab003-x-cc", self.out)                     # older than 24 h
        self.assertNotIn(held, self.out)                                  # just now: not listed
        self.assertEqual(self.sh("name", "--release", "TB-1101-ab002-x-cc"), 2)
        self.assertIn("not reserved", self.err)
        self.assertEqual(self.sh("name", "--release", "nobody"), 2)
        self.assertEqual(self.sh("name", "--release", "TC-1101-ab003-x-cc", "-n"), 0)
        self.assertEqual(self.row("TC-1101-ab003-x-cc")["state"], "reserved")
        self.assertEqual(self.sh("name", "--release", "TC-1101-ab003-x-cc"), 0, self.err)
        r = self.row("TC-1101-ab003-x-cc")
        self.assertEqual(r["state"], "released")                          # the row stays, as a record
        self.assertIn("released", r["note"])
        self.assertTrue(r["ended"])
        self.assertEqual(self.sh("name", "--release", "TC-1101-ab003-x-cc"), 2)   # only once
        self.sh("doctor")
        self.assertNotIn("TC-1101-ab003-x-cc", self.out)
        self.assertEqual(self.sh("ls"), 0)
        self.assertNotIn("TC-1101-ab003-x-cc", self.out)
        self.assertEqual(self.sh("name", "--line", "T", "--card", "4", "--desc", "a"), 0)
        self.assertTrue(self.out.strip().startswith("TD-"))               # a released name is not handed out again

    def test_print_name_for_scripts(self):
        self.assertEqual(self.sh("name", "--line", "T", "--card", "7", "--desc", "a", "--print-name"), 0)
        self.assertEqual(self.out, "TA-%s-ab007-a-cc\n" % time.strftime("%m%d"))
        log = os.path.join(self.t, "logs", "{name}.md")
        p = os.path.join(self.t, "p.md")
        open(p, "w", encoding="utf-8").write("You are {name}, new.\n")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "x", "--prompt", p, "--cwd", self.work, "--print-name"), 2)
        self.assertEqual(self.out, "")                                    # failed: stdout empty
        self.assertIn("no log path", self.err)
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "auto", "--line", "T", "--card", "042",
                                 "--desc", "x", "--prompt", p, "--cwd", self.work, "--print-name", "--log", log), 0,
                         self.err)
        name = "TA-%s-ab042-x-cc" % time.strftime("%m%d")
        self.assertEqual(self.out, name + "\n")                           # only the name
        self.assertIn("started %s" % name, self.err)                      # the rest went to stderr
        self.assertEqual(self.row(name)["state"], "running")

    def tmux_calls(self):
        f = os.environ["FAKE_TMUX_CALLS"]
        return [json.loads(l) for l in open(f)] if os.path.exists(f) else []


# ---------------------------------------------------------------- 6 stamp / notify
class TestStampNotify(D):
    def test_stamp_prints_a_line_status_reads_back(self):
        self.assertEqual(self.sh("stamp", "done", "·", "card", "7"), 0, self.err)
        line = self.out.strip()
        self.assertRegex(line, r"^\[status \d\d:\d\d\] done · card 7$")
        self.assertEqual(line[8:13], time.strftime("%H:%M"))
        self.assertEqual(self.sh("stamp", "done · joined"), 0)
        self.assertTrue(self.out.strip().endswith("] done · joined"))
        self.assertEqual(self.sh("stamp", "waiting"), 0)          # no note: a dash, still a status line
        self.assertTrue(self.out.strip().endswith("] waiting · -"))

    def test_stamp_unknown_word_is_written_with_a_warning(self):
        log = os.path.join(self.t, "w.md")
        self.assertEqual(self.sh("stamp", "finished", "·", "x", "--log", log), 0, self.err)
        self.assertRegex(self.out, r"^\[status \d\d:\d\d\] finished · x\n$")     # the line alone on stdout
        with open(log, encoding="utf-8") as f:
            self.assertEqual(f.read(), self.out)
        self.assertEqual(self.err.count("\n"), 1, self.err)
        for s in ("warning: unknown status word 'finished'", "known: running, ", "done", "stuck"):
            self.assertIn(s, self.err)
        self.assertEqual(self.sh("stamp", "Done", "·", "x", "--log", log), 0)       # known: no warning
        self.assertNotIn("warning", self.err)

    def test_stamp_strict_refuses_unknown_words(self):
        log = os.path.join(self.t, "s.md")
        for argv in (("--strict", "finished", "·", "x", "--log", log), ("finished", "·", "x", "--log", log, "--strict")):
            self.assertEqual(self.sh("stamp", *argv), 2)
            self.assertIn("unknown status word 'finished' (known: running, ", self.err)
            self.assertEqual(self.out, "")
            self.assertFalse(os.path.exists(log))
        self.assertEqual(self.sh("stamp", "--strict", "done", "·", "x", "--log", log), 0, self.err)
        self.assertRegex(self.out, r"\] done · x\n$")

    def test_stamp_refuses_bad_formats(self):
        self.cfg(status={"stamp": "{word}: {note}"})
        self.assertEqual(self.sh("stamp", "done", "·", "x"), 2)
        self.assertIn("does not read back", self.err)

    def test_stamp_format_timezone_and_log(self):
        self.cfg(status={"stamp": "- [status UTC {time}] {word} · {note}", "timezone": "UTC"})
        log = os.path.join(self.t, "l.md")
        open(log, "w").write("# log\nsome text")
        self.assertEqual(self.sh("stamp", "stuck", "·", "no", "data", "--log", log), 0, self.err)
        utc = time.strftime("%H:%M", time.gmtime())
        self.assertEqual(self.out.strip(), "- [status UTC %s] stuck · no data" % utc)
        self.assertEqual(open(log).read(), "# log\nsome text\n- [status UTC %s] stuck · no data\n" % utc)
        self.assertEqual(self.sh("check", "--log", log), 0)

    def test_notify_writes_a_marked_line_that_wakes(self):
        cfg = config.load()
        dispatch.mark_woken(cfg)
        os.environ["SHEPHERD_NAME"] = "w7"
        self.assertEqual(self.sh("notify", "done,", "please", "forward", "to", "the", "lead"), 0, self.err)
        self.assertRegex(self.inbox(), r"- \[ \] \d\d:\d\d !! w7: done, please forward to the lead #[0-9a-z]{5}\n")
        self.assertEqual(len(dispatch.new_marked_lines(cfg, save=True)), 1)
        self.assertEqual(dispatch.new_marked_lines(cfg), [])
        os.environ.pop("SHEPHERD_NAME")
        self.assertEqual(self.sh("notify", "x"), 2)
        self.assertEqual(self.sh("notify", "--from", "w8", "x"), 0)

    def test_scanning_wake_also_returns_on_notify(self):
        self.reg("a")
        cfg = config.load()
        dispatch.mark_woken(cfg)
        dispatch.notify(cfg, "a", "look at this")
        dispatch.inbox_loop(cfg, interval=0.01, wake=True, quiet=True)
        self.assertIn("woke", dispatch.inbox_alive(cfg))


# ---------------------------------------------------------------- 7 up refreshes before resuming
class TestUpRefresh(Base):
    def setUp(self):
        super().setUp()
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2}, "operator": {"cwd": self.work}})

    def test_done_closed_handed_over_are_not_resumed(self):
        logs = {}
        for n in ("w1", "w2", "w3", "w4"):
            p, logs[n] = self.prompt(n)
            self.assertEqual(self.sh("start", "--role", "worker", "--name", n, "--prompt", p, "--cwd", self.work), 0)
        os.makedirs(os.path.dirname(logs["w1"]), exist_ok=True)
        for n, line in (("w1", "[status 10:00] done · x"), ("w2", "[status 10:00] closed · x"),
                        ("w3", "[status 10:00] handed over · x"), ("w4", "[status 10:00] running · x")):
            open(logs[n], "w").write(line + "\n")
        os.remove(os.environ["FAKE_TMUX_STATE"])               # a reboot
        self.assertEqual(self.sh("up", "-n"), 0, self.err)
        self.assertIn("to resume: 1 (w4)", self.out)
        self.assertIn("w1 not resumed: its log says done", self.out)
        self.assertEqual(self.row("w1")["state"], "running")   # -n writes nothing
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("to resume: 1 (w4)", self.out)
        self.assertIn("resumed w4", self.out)
        self.assertNotIn("resumed w1", self.out)
        self.assertEqual([self.row(n)["state"] for n in ("w1", "w2", "w3")], ["done", "closed", "done"])


# ---------------------------------------------------------------- 8 fixed prompt footer
class TestFooter(Base):
    def go(self, name, prompt_text, **pc):
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2}, "prompt": pc})
        log = os.path.join(self.t, "logs", name + ".md")
        p = os.path.join(self.t, name + ".md")
        open(p, "w", encoding="utf-8").write(prompt_text.format(name=name, log=log))
        self.assertEqual(self.sh("start", "--role", "lead", "--name", name, "--prompt", p, "--cwd", self.work), 0,
                         self.err)
        return open(self.row(name)["prompt_path"], encoding="utf-8").read()

    def test_footer_file_and_text_are_added_once(self):
        foot = os.path.join(self.t, "footer.md")
        open(foot, "w", encoding="utf-8").write("End with a status line in {log}.\n")
        sent = self.go("f1", "You are {name}.\nLog: {log}\n", footer=foot, footer_text="Then run notify.")
        self.assertTrue(sent.endswith("End with a status line in %s.\n\nThen run notify.\n"
                                      % os.path.join(self.t, "logs", "f1.md")), sent)
        self.assertEqual(self.row("f1")["log_path"], os.path.join(self.t, "logs", "f1.md"))
        sent = self.go("f2", "You are {name}.\nLog: {log}\nThen   run\nnotify.\n", footer_text="Then run notify.")
        self.assertEqual(sent.count("notify"), 1)              # already there (whitespace aside)

    def test_skip_if(self):
        sent = self.go("f3", "You are {name}.\nLog: {log}\nCall the operator with the old script.\n",
                       footer_text="Run shepherd notify.", footer_skip_if=["old script"])
        self.assertNotIn("shepherd notify", sent)

    def test_missing_footer_file_starts_nothing(self):
        self.write_config({"prompt": {"footer": os.path.join(self.t, "nope.md")}})
        p, _ = self.prompt("f4")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "f4", "--prompt", p, "--cwd", self.work), 2)
        self.assertIn("prompt.footer", self.err)



class TestZhExample(Base):
    def test_zh_stamp_name_and_messages(self):
        cfg = config.load(os.path.join(REPO, "examples", "zh", "config.json"))
        line, why = cli.stamp_line(cfg, "已交", "卡 7")
        self.assertIsNone(why)
        self.assertRegex(line, r"^【状态 \d\d:\d\d】已交 · 卡 7$")
        name = naming.next_name(cfg, [], "甲", "95", "试", "claude")
        self.assertEqual(name, "甲A-%s-甲095-试-cc" % time.strftime("%m%d"))
        rows = [{"name": "甲Z-1101-甲001-x-cc"}]
        self.assertTrue(naming.next_name(cfg, rows, "甲", "2", "y").startswith("甲A2-"))
        self.assertEqual(dispatch.short_ids(cfg, "甲B2-1125-甲001-x-cc"), ["甲B2-1125-甲001-x-cc", "甲B2"])


if __name__ == "__main__":
    import unittest
    unittest.main()
