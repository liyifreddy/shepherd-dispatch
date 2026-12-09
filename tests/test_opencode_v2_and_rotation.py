"""opencode 2.x session store (session_v2 / session_message): ids found at start, resume, backfill;
sessions that cannot be resumed are listed first and loudly; a queued message counts as sent; the inbox
file is rotated by day and unread / ack stay fast; op starts the next operator only on eod's registry
mark; every tmux call has a timeout; {name} in start --log is filled in."""
import json
import os
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_dispatch import D  # noqa: E402
from test_shepherd import Base  # noqa: E402
from shepherd import adapters, cli, config, dispatch, registry  # noqa: E402


def v2_db(path):
    c = sqlite3.connect(path)
    c.execute("create table if not exists session_v2 (id text primary key, project_id text, parent_id text, slug text, "
              "directory text, title text, version text, time_created int, time_updated int)")
    c.execute("create table if not exists session_message (id text primary key, session_id text, type text, seq int, "
              "time_created int, time_updated int, data text)")
    c.execute("create table if not exists session_pending (id text, session_id text, type text, data text, "
              "delivery text, admitted_seq int, time_created int)")
    c.commit()
    return c


def v2_session(path, sid, first, cwd, t=None, model="deepseek-x"):
    c = v2_db(path)
    t = int((t or time.time()) * 1000)
    c.execute("insert into session_v2 (id, project_id, parent_id, slug, directory, title, version, time_created, "
              "time_updated) values (?,?,?,?,?,?,?,?,?)", (sid, "p", None, "s", cwd, "t", "2", t, t))
    c.execute("insert into session_message values (?,?,?,?,?,?,?)",
              (sid + "-u", sid, "user", 1, t, t, json.dumps({"text": first}, ensure_ascii=False)))
    c.execute("insert into session_message values (?,?,?,?,?,?,?)",
              (sid + "-a", sid, "assistant", 2, t + 1, t + 1,
               json.dumps({"model": {"id": model, "providerID": "opencode-go"},
                           "tokens": {"input": 10, "output": 5, "reasoning": 0, "cache": {"read": 100, "write": 0}}})))
    c.commit()
    c.close()


class OpenCodeV2(Base):
    def setUp(self):
        super().setUp()
        os.environ["FAKE_OC_SCHEMA"] = "v2"

    def test_start_finds_id_in_v2_store(self):
        p, _ = self.prompt("o1")
        self.assertEqual(self.sh("start", "--role", "bulk", "--name", "o1", "--prompt", p, "--cwd", self.work), 0, self.err)
        r = self.row("o1")
        self.assertEqual(r["state"], "running")
        self.assertTrue(r["native_id"].startswith("ses_"), r)
        self.assertEqual(r["model"], "opencode-go/deepseek-v4.1-flash")

    def test_resume_uses_session_flag_and_checks_it_exists(self):
        p, _ = self.prompt("o2")
        self.sh("start", "--role", "bulk", "--name", "o2", "--prompt", p, "--cwd", self.work)
        sid = self.row("o2")["native_id"]
        json.dump({}, open(os.environ["FAKE_TMUX_STATE"], "w"))                # reboot: tmux gone
        self.assertEqual(self.sh("resume", "o2", "--gap", "0"), 0, self.err)
        end = time.time() + 5
        while time.time() < end:          # the window runs the agent in the background
            call = [json.loads(l) for l in open(os.environ["FAKE_CALLS"])][-1]
            if "--session" in call["argv"]:
                break
            time.sleep(0.1)
        self.assertEqual(call["argv"][-2:], ["--session", sid])
        # the session is gone from the store: listed first, exit 4, never a fresh empty session
        c = sqlite3.connect(os.environ["SHEPHERD_OPENCODE_DB"])
        c.execute("delete from session_v2"); c.execute("delete from session_message"); c.commit(); c.close()
        json.dump({}, open(os.environ["FAKE_TMUX_STATE"], "w"))
        self.assertEqual(self.sh("resume", "o2", "--gap", "0"), 4)
        self.assertTrue(self.out.startswith("CANNOT RESUME 1"), self.out)
        self.assertIn("session %s not found" % sid, self.out)
        self.assertIn("session_v2 / session_message", self.out)

    def test_backfill_dry_run_then_write_then_resume(self):
        cfg = config.load()
        with registry.locked(cfg) as rows:
            for n in ("old1", "old2"):
                rows.append({"name": n, "role": "bulk", "tool": "opencode", "model": "", "effort": "",
                             "window": "agents:" + n, "native_id": "", "cwd": self.work, "prompt_path": "",
                             "prompt_sha256": "", "log_path": "", "state": "unverified",
                             "started": "2026-11-30T09:00:00+01:00", "ended": "", "note": "unverified"})
        db = os.environ["SHEPHERD_OPENCODE_DB"]
        # first line of an older prompt: only the short form "You are old1" matches the name
        v2_session(db, "ses_aaa", "You are old1. Do a fake task.", self.work, t=time.time() - 60)
        v2_session(db, "ses_other", "You are old10, new.", self.work)
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn("2 registered session(s) cannot be resumed", self.out.splitlines()[0])
        self.assertEqual(self.sh("backfill", "-n"), 3)                     # old2 not found
        self.assertIn("old1 · opencode · unverified · ses_aaa", self.out)
        self.assertIn("old2 · opencode · unverified · not found", self.out)
        self.assertIn("nothing written", self.out)
        self.assertEqual(self.row("old1")["native_id"], "")
        self.assertEqual(self.sh("backfill"), 3)
        r = self.row("old1")
        self.assertEqual((r["native_id"], r["state"], r["model"]), ("ses_aaa", "running", "opencode-go/deepseek-x"))
        self.assertIn("native id backfilled", r["note"])
        self.assertEqual(self.row("old2")["native_id"], "")
        self.sh("ls")
        self.assertIn("1 registered session(s) cannot be resumed after a reboot (old2: no native id)",
                      self.out.splitlines()[0])
        self.assertEqual(self.sh("resume", "old1", "--gap", "0"), 0, self.err)

    def test_up_lists_what_cannot_be_resumed_first_and_exits_nonzero(self):
        cfg = config.load()
        with registry.locked(cfg) as rows:
            rows.append({"name": "lost1", "role": "bulk", "tool": "opencode", "model": "", "effort": "",
                         "window": "agents:lost1", "native_id": "", "cwd": self.work, "prompt_path": "",
                         "prompt_sha256": "", "log_path": "", "state": "running",
                         "started": "2026-11-30T09:00:00+01:00", "ended": "", "note": ""})
        code = self.sh("up")
        self.assertEqual(code, 4, self.out + self.err)
        self.assertIn("cannot be resumed", self.out.splitlines()[0])
        self.assertIn("CANNOT RESUME 1", self.out)
        self.assertIn("lost1 · opencode · no native id registered, none found", self.out)

    def test_send_and_usage_read_v2(self):
        p, _ = self.prompt("o3")
        self.sh("start", "--role", "bulk", "--name", "o3", "--prompt", p, "--cwd", self.work)
        ad = adapters.get(config.load(), "opencode")
        sid = self.row("o3")["native_id"]
        self.assertTrue(ad.transcript_has(self.work, sid, "fake task"))
        self.assertFalse(ad.transcript_has(self.work, sid, "not there"))
        self.assertTrue(ad.session_exists(self.work, sid))
        self.assertFalse(ad.session_exists(self.work, "ses_nope"))


class Queued(D):
    def test_claude_queued_counts_as_sent(self):
        os.environ["FAKE_TMUX_QUEUE"] = "1"
        self.reg("q1")
        self.assertEqual(self.sh("send", "q1", "--text", "while you are busy"), 0, self.err)
        d = self.deliveries()[-1]
        self.assertEqual(d["result"], "queued")
        self.assertIn("busy", d["note"])
        st = json.load(open(os.environ["FAKE_TMUX_STATE"]))
        self.assertEqual(st["_enters"]["agents:q1"], 1)                      # no extra Enter pressed

    def test_queued_on_screen(self):
        os.environ["FAKE_TMUX_QUEUE"] = "screen"
        self.reg("q2")
        self.assertEqual(self.sh("send", "q2", "--text", "while you are busy"), 0, self.err)
        self.assertEqual(self.deliveries()[-1]["result"], "queued")

    def test_opencode_pending_counts_as_sent(self):
        os.environ["FAKE_TMUX_QUEUE"] = "1"
        self.reg("q3", tool="opencode")
        v2_db(os.environ["SHEPHERD_OPENCODE_DB"]).close()
        self.assertEqual(self.sh("send", "q3", "--text", "while you are busy"), 0, self.err)
        self.assertEqual(self.deliveries()[-1]["result"], "queued")

    def test_not_queued_still_not_delivered(self):
        os.environ["FAKE_TMUX_SUBMIT"] = "never"
        self.reg("q4")
        self.assertEqual(self.sh("send", "q4", "--text", "never arrives"), 3)
        self.assertEqual(self.deliveries()[-1]["result"], "not-delivered")


class InboxRotate(D):
    def test_big_inbox_unread_and_ack_fast(self):
        cfg = config.load()
        p = cfg["inbox"]["file"]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            for i in range(3000):
                f.write("- [ ] 10:%02d w%d: [status 10:00] running · %s\n" % (i % 60, i, "x" * 150))
                f.write("- [ ] 11:%02d !! w%d: [status 11:00] done · %s #%s\n"
                        % (i % 60, i, "y" * 100, dispatch._new_id(str(i))))
        self.assertGreater(os.path.getsize(p), 600000)
        t = time.time()
        self.assertEqual(self.sh("inbox", "unread"), 0)
        self.assertEqual(self.sh("inbox", "ack", "--all-before", "11:30"), 0)
        self.assertLess(time.time() - t, 3.0)
        self.assertEqual(len(dispatch.unread(cfg)), 1500)

    def test_day_headings_and_rotation(self):
        cfg = self.cfg(inbox=dict(FAST_INBOX))
        p = cfg["inbox"]["file"]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write("- [ ] 09:00 legacy: info line\n"
                    "- [x] 09:01 !! legacy: acked #aaaaa\n"
                    "- [ ] 09:02 !! legacy: still open #bbbbb\n"
                    "## 2026-11-20\n"
                    "- [ ] 10:00 w1: info\n"
                    "- [x] 10:01 !! w1: acked #ccccc\n"
                    "## 2026-11-30\n"
                    "- [ ] 12:00 w2: recent info\n"
                    "- [x] 12:01 !! w2: recent acked #ddddd\n")
        dispatch._save_wake_offset(cfg, os.path.getsize(p))
        import datetime
        n = dispatch.rotate_inbox(cfg, today=datetime.date(2026, 12, 1))
        self.assertEqual(n, 4)
        text = open(p, encoding="utf-8").read()
        self.assertIn("still open #bbbbb", text)
        self.assertIn("## 2026-11-30\n- [ ] 12:00 w2: recent info", text)
        self.assertNotIn("legacy: info line", text)
        self.assertNotIn("## 2026-11-20", text)
        arch = dispatch.archive_dir(cfg)
        self.assertIn("legacy: acked", open(os.path.join(arch, "undated.md"), encoding="utf-8").read())
        self.assertIn("w1: acked", open(os.path.join(arch, "2026-11-20.md"), encoding="utf-8").read())
        self.assertEqual(dispatch.new_marked_lines(cfg), [])                     # nothing woken twice
        self.assertEqual(dispatch.rotate_inbox(cfg, today=datetime.date(2026, 12, 1)), 0)   # once a day
        # new lines go under today's heading
        dispatch.notify(cfg, "w3", "hello")
        self.assertIn("## %s\n- [ ]" % time.strftime("%Y-%m-%d"), open(p, encoding="utf-8").read())
        self.assertEqual(len(dispatch.new_marked_lines(cfg)), 1)

    def test_archive_days_zero_never_moves(self):
        cfg = self.cfg(inbox=dict(FAST_INBOX, archive_days=0))
        p = cfg["inbox"]["file"]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write("- [x] 09:01 !! legacy: acked #aaaaa\n")
        self.assertEqual(dispatch.rotate_inbox(cfg, force=True), 0)
        self.assertIn("legacy", open(p).read())

    def test_legacy_file_without_headings_waits(self):
        """An inbox from an older shepherd has no headings: its lines are not moved until the first
        heading written after the upgrade is itself old enough."""
        import datetime
        cfg = self.cfg(inbox=dict(FAST_INBOX))
        p = cfg["inbox"]["file"]
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "w").write("- [x] 09:01 !! legacy: acked #aaaaa\n- [ ] 09:02 legacy: info\n")
        self.assertEqual(dispatch.rotate_inbox(cfg, force=True), 0)
        open(p, "a").write("## 2026-12-01\n- [ ] 10:00 new: line\n")
        self.assertEqual(dispatch.rotate_inbox(cfg, today=datetime.date(2026, 12, 2), force=True), 0)
        self.assertEqual(dispatch.rotate_inbox(cfg, today=datetime.date(2026, 12, 4), force=True), 3)
        self.assertEqual(open(p).read(), "")


FAST_INBOX = {"interval": 0.1}


class TmuxHang(Base):
    def setUp(self):
        super().setUp()
        hang = os.path.join(self.t, "bin", "tmux-hang")
        with open(hang, "w") as f:
            f.write("#!/bin/sh\nsleep 30\n")
        os.chmod(hang, 0o755)
        os.environ["SHEPHERD_TMUX"] = hang
        self.write_config({"start": {"wait_seconds": 1, "poll_seconds": 0.2}, "tmux": {"timeout": 0.5}})

    def test_start_reports_hung_server_instead_of_hanging(self):
        p, _ = self.prompt("h1")
        t = time.time()
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "h1", "--prompt", p, "--cwd", self.work), 1)
        self.assertLess(time.time() - t, 5)
        self.assertIn("tmux server not answering", self.err)
        self.assertIn("shepherd up", self.err)

    def test_ls_and_up_do_not_hang(self):
        cfg = config.load()
        with registry.locked(cfg) as rows:
            rows.append({"name": "d1", "role": "x", "tool": "claude", "model": "", "effort": "", "window": "agents:d1",
                         "native_id": "x", "cwd": self.work, "prompt_path": "", "prompt_sha256": "", "log_path": "",
                         "state": "done", "started": "", "ended": "", "note": ""})
        t = time.time()
        self.assertEqual(self.sh("ls"), 1)
        self.assertEqual(self.sh("up"), 1)
        self.assertLess(time.time() - t, 8)
        self.assertIn("not answering", self.err)


class LogName(Base):
    def test_name_in_log_is_filled(self):
        p, _ = self.prompt("n1")
        logt = os.path.join(self.t, "logs", "2026-12-01_{name}.md")
        self.assertEqual(self.sh("start", "--role", "lead", "--name", "n1", "--prompt", p, "--cwd", self.work,
                                 "--log", logt), 0, self.err)
        self.assertEqual(self.row("n1")["log_path"], os.path.join(self.t, "logs", "2026-12-01_n1.md"))


class Zh(Base):
    def test_zh_banners(self):
        self.write_config({"language": "zh", "start": {"wait_seconds": 1, "poll_seconds": 0.2}})
        cfg = config.load()
        self.assertIn("续不起", cfg["resume"]["cannot_banner"])
        self.assertIn("tmux 服务器没响应", cfg["tmux"]["hung_msg"])
        self.assertEqual(cli.handed_over({"note": "x; handed-over 2026-12-01T18:00"}), True)
        self.assertEqual(cli.handed_over({"note": "done by the log's last line"}), False)
