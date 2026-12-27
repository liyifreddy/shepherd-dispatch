"""shepherd up / attach / doctor. Fakes only (see test_shepherd.Base)."""
import glob
import json, re
import os
import subprocess
import sys
import time
import unittest

from test_shepherd import Base, cli, config, registry


class TestUp(Base):
    def setUp(self):
        super().setUp()
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "operator": {"cwd": self.work, "in_tmux": True}})

    def tm(self):
        return json.load(open(os.environ["FAKE_TMUX_STATE"]))

    def test_up_starts_operator_in_window_0_and_records_session(self):
        self.assertEqual(self.sh("up"), 0, self.err)
        cfg = config.load()
        name = cli.operator_fields(cfg)["name"]
        sess = cli.tmux_names(cfg, name)[0]
        self.assertEqual(self.tm()[sess], [name])            # the operator is the first window
        r = self.row(name)
        self.assertEqual((r["role"], r["state"]), ("operator", "running"))
        self.assertTrue(r["log_path"].endswith("%s.md" % name))
        self.assertEqual(open(cli.current_file(cfg)).read().strip(), sess)
        self.assertIn("shepherd attach", self.out)

    def test_up_twice_does_not_start_a_second_operator(self):
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("already up", self.out)
        self.assertEqual(len([r for r in self.rows() if r["role"] == "operator"]), 1)

    def test_up_resumes_live_workers_and_closes_old_operator(self):
        p, _ = self.prompt("w1")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w1", "--prompt", p, "--cwd", self.work), 0)
        p, _ = self.prompt("op-old")
        self.assertEqual(self.sh("start", "--role", "operator", "--name", "op-old", "--prompt", p, "--cwd", self.work), 0)
        os.remove(os.environ["FAKE_TMUX_STATE"])               # a reboot: no tmux windows left
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("resumed w1", self.out)
        self.assertNotIn("resumed op-old", self.out)
        self.assertEqual(self.row("op-old")["state"], "closed")

    def test_up_again_after_reboot_keeps_one_live_operator_row(self):
        """same name, same day, a second `up` closes the earlier row."""
        self.assertEqual(self.sh("up"), 0, self.err)
        os.remove(os.environ["FAKE_TMUX_STATE"])               # a reboot
        self.assertEqual(self.sh("up"), 0, self.err)
        name = cli.operator_fields(config.load())["name"]
        live = [r for r in self.rows() if r["name"] == name and r["state"] not in ("closed", "failed")]
        self.assertEqual(len(live), 1)
        self.assertEqual(self.sh("ls"), 0)
        self.assertEqual(len([l for l in self.out.splitlines() if l.startswith(name + " ")]), 1)
        self.sh("usage")                                       # live only; --all also lists the closed row
        self.assertEqual(len([l for l in self.out.splitlines() if l.split()[:1] == [name]]), 1, self.out)

    def test_up_when_everything_is_up_exits_0(self):
        """workers whose windows are open count as up, not as an error."""
        p, _ = self.prompt("w1")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w1", "--prompt", p, "--cwd", self.work), 0)
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("w1 already up", self.out)
        self.assertNotIn("not resumed", self.err)

    def test_up_writes_operator_log_with_title(self):
        """the first inbox pass finds the operator's log."""
        self.assertEqual(self.sh("up"), 0, self.err)
        f = cli.operator_fields(config.load())
        with open(f["log"], encoding="utf-8") as fh:
            self.assertTrue(fh.readline().startswith("# %s" % f["name"]))
        self.sh("inbox", "--once")
        self.assertNotIn("log was not found", self.out + self.err)

    def test_up_passes_its_config_to_the_operator(self):
        """the operator runs in ~ and must still read the same config file."""
        self.assertEqual(self.sh("up"), 0, self.err)
        calls = open(os.environ["FAKE_TMUX_CALLS"]).read()
        self.assertIn("SHEPHERD_CONFIG=" + os.environ["SHEPHERD_CONFIG"], calls)

    def test_config_lookup_order_and_doctor_names_the_file(self):
        """$SHEPHERD_CONFIG, then ~/.config/shepherd/config.json, then ./.shepherd/config.json."""
        home = os.path.join(self.t, "home")
        user = os.path.join(home, ".config", "shepherd", "config.json")
        os.makedirs(os.path.dirname(user))
        os.makedirs(os.path.join(self.work, ".shepherd"))
        local = os.path.join(self.work, ".shepherd", "config.json")
        for p in (user, local):
            with open(p, "w") as fh:
                json.dump({}, fh)
        os.environ["HOME"] = home
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.work)
        self.assertEqual(config.find_file(), os.environ["SHEPHERD_CONFIG"])
        del os.environ["SHEPHERD_CONFIG"]
        self.assertEqual(config.find_file(), user)
        os.remove(user)
        self.assertEqual(config.find_file(), local)
        self.sh("doctor")
        self.assertIn("config in use: %s" % local, self.out)

    def test_up_dry_run_starts_nothing(self):
        self.assertEqual(self.sh("up", "-n"), 0, self.err)
        self.assertFalse(os.path.exists(os.environ["FAKE_TMUX_STATE"]))
        self.assertEqual(self.rows(), [])

    def test_attach_finds_session_without_a_name(self):
        self.assertEqual(self.sh("attach", "--print"), 2)
        self.assertIn("shepherd up", self.err)
        self.sh("up")
        os.environ.pop("TMUX", None)
        self.assertEqual(self.sh("attach", "--print"), 0, self.err)
        sess = open(cli.current_file(config.load())).read().strip()
        self.assertIn("attach-session -t %s" % sess, self.out)
        os.environ["TMUX"] = "/tmp/x,1,0"
        self.assertEqual(self.sh("attach", "--print"), 0)
        self.assertIn("switch-client", self.out)
        self.assertEqual(self.sh("attach"), 0)

    def desk_config(self):
        """a naming.pattern the placeholder name cannot match, tmux.session needs only the date."""
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "operator": {"cwd": self.work, "name": "OP-{mmdd}-001-op-cc", "in_tmux": True},
                           "naming": {"pattern": r"^(?P<code>[A-Z]{1,2})-(?P<mmdd>\d{4})-(?P<card>\d{3})-.+-(?P<suffix>cc)$"},
                           "tmux": {"session": "desk-{mmdd}", "window": "{code}-{card}"}})
        return "desk-" + cli.now().strftime("%m%d")

    def test_attach_after_up_into_an_existing_session(self):
        """repro: today's session made elsewhere first, then up, then attach."""
        sess = self.desk_config()
        st = {sess: ["other"]}
        json.dump(st, open(os.environ["FAKE_TMUX_STATE"], "w"))
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("already exists", self.out)
        self.assertEqual(open(cli.current_file(config.load())).read().strip(), sess)
        os.environ.pop("TMUX", None)
        self.assertEqual(self.sh("attach", "--print"), 0, self.err)
        self.assertIn("attach-session -t %s" % sess, self.out)
        self.assertNotIn("nothing started", self.err)

    def test_attach_without_up_record_uses_today_then_the_only_match(self):
        sess = self.desk_config()
        os.environ.pop("TMUX", None)
        self.assertEqual(self.sh("attach", "--print"), 2)
        self.assertIn("shepherd up", self.err)
        self.assertNotIn("nothing started", self.err)
        self.assertNotIn("naming.pattern", self.err)
        json.dump({sess: ["w"]}, open(os.environ["FAKE_TMUX_STATE"], "w"))
        self.assertEqual(self.sh("attach", "--print"), 0, self.err)
        self.assertIn("-t %s" % sess, self.out)
        json.dump({"desk-0101": ["w"], "misc": ["w"]}, open(os.environ["FAKE_TMUX_STATE"], "w"))
        self.assertEqual(self.sh("attach", "--print"), 0, self.err)
        self.assertIn("-t desk-0101", self.out)
        json.dump({"desk-0101": ["w"], "desk-0102": ["w"]}, open(os.environ["FAKE_TMUX_STATE"], "w"))
        self.assertEqual(self.sh("attach", "--print"), 2)
        self.assertIn("desk-0101, desk-0102", self.err)

    def test_doctor(self):
        self.assertEqual(self.sh("doctor"), 0, self.out)
        os.environ["SHEPHERD_TMUX"] = "/nonexistent/tmux"
        self.assertEqual(self.sh("doctor"), 1)
        self.assertIn("brew install tmux", self.out)
        self.assertIn("WSL", self.out)


class TestOperatorOutside(Base):
    """the operator runs outside tmux; `up` does not start it, `op` resumes or starts it here."""
    def setUp(self):
        super().setUp()
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "operator": {"cwd": self.work, "name": "op-{mmdd}-{seq:03d}"}})
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"

    def ops(self):
        return [r for r in self.rows() if r["role"] == "operator"]

    def test_up_makes_session_resumes_workers_starts_no_operator(self):
        p, _ = self.prompt("w1")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w1", "--prompt", p, "--cwd", self.work), 0)
        os.remove(os.environ["FAKE_TMUX_STATE"])               # a reboot
        self.assertEqual(self.sh("up"), 0, self.err)
        self.assertIn("resumed w1", self.out)
        self.assertEqual(self.ops(), [])
        sess = open(cli.current_file(config.load())).read().strip()
        self.assertIn(cli.HOME_WINDOW, json.load(open(os.environ["FAKE_TMUX_STATE"]))[sess])
        self.sh("eod")
        self.assertNotIn(":" + cli.HOME_WINDOW, self.out)

    def test_op_starts_first_operator_outside_and_print_writes_nothing(self):
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertIn("-001 · new", self.out)
        self.assertEqual(self.rows(), [])
        self.assertEqual(self.sh("op"), 0, self.err)
        r = self.ops()[0]
        self.assertTrue(r["name"].endswith("-001"))
        self.assertEqual((r["window"], r["state"]), ("outside", "starting"))
        self.assertIn("exec: env", self.out)

    def test_op_resumes_today_and_refuses_new_until_handed_over(self):
        self.sh("op")
        name = self.ops()[0]["name"]
        registry.update(config.load(), name, native_id="sid-1")
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertIn("%s · resumed · id sid-1" % name, self.out)
        self.assertIn("--resume sid-1", self.out)
        # yesterday's operator not handed over, not running, resumed headless but never hands over: no new one
        registry.update(config.load(), name, started="2000-01-01T09:00:00")
        self.assertEqual(self.sh("op"), 1)
        self.assertIn("has not handed over", self.out)
        self.assertIn("did not hand over", self.err)
        self.assertEqual(len(self.ops()), 1)
        # the log says done, but eod has not marked it: still no new one
        registry.update(config.load(), name, state="done", started=time.strftime("%Y-%m-%dT09:00:00"))
        self.assertEqual(self.sh("op"), 3)
        self.assertIn("eod --handover", self.err)
        self.assertEqual(len(self.ops()), 1)
        # handed over (eod's registry mark): the next number
        registry.update(config.load(), name, state="done", note="handed-over 18:00")
        self.assertEqual(self.sh("op"), 0, self.err)
        self.assertTrue(self.ops()[-1]["name"].endswith("-002"), self.ops()[-1]["name"])

    def fake_transcript(self, name, model):
        cfg = config.load()
        d = os.path.join(os.environ["SHEPHERD_CLAUDE_PROJECTS"], re.sub(r"[^A-Za-z0-9]", "-", self.work))
        os.makedirs(d, exist_ok=True)
        text = cfg["prompt"]["first_line"].format(name=name) + ", new."
        with open(os.path.join(d, "sid-op-%s.jsonl" % model), "w") as f:
            f.write(json.dumps({"type": "user", "sessionId": "sid-op-" + model,
                                "message": {"role": "user", "content": text}}) + "\n")
            f.write(json.dumps({"type": "assistant", "sessionId": "sid-op-" + model,
                                "message": {"role": "assistant", "model": model}}) + "\n")

    def test_op_fills_native_id_itself(self):
        """op execs the agent; its detached binder finds the id by the first line, checks the model."""
        self.sh("op")
        r = self.ops()[0]
        self.assertEqual(cli.op_bind(config.load(), r["name"], 1), 3)    # nothing written yet: unverified
        self.assertEqual(self.ops()[0]["state"], "unverified")
        want = config.load()["roles"]["operator"].get("model") or "x"
        self.fake_transcript(r["name"], "claude-%s-9" % want)
        self.assertEqual(cli.op_bind(config.load(), r["name"], 2), 0)
        r = self.ops()[0]
        self.assertEqual((r["native_id"], r["state"]), ("sid-op-claude-%s-9" % want, "running"))
        self.assertIn("verified (op)", r["note"])
        self.assertEqual(cli.op_bind(config.load(), r["name"], 1), 0)    # already filled: left alone

    def test_op_bind_model_mismatch(self):
        self.sh("op")
        r = self.ops()[0]
        want = config.load()["roles"]["operator"].get("model")
        if not want:
            self.skipTest("operator role has no model")
        self.fake_transcript(r["name"], "other-model-1")
        self.assertEqual(cli.op_bind(config.load(), r["name"], 1), 3)
        r = self.ops()[0]
        self.assertEqual((r["native_id"], r["state"]), ("sid-op-other-model-1", "unverified"))
        self.assertIn("model mismatch (op)", r["note"])

    def test_send_refuses_operator_outside(self):
        self.sh("op")
        name = self.ops()[0]["name"]
        self.assertEqual(self.sh("send", name, "--text", "hello there operator"), 2)
        self.assertIn("outside tmux", self.out + self.err)
        self.assertEqual(self.sh("ls"), 0)
        self.assertIn(name, self.out)


class TestHandover(Base):
    """`eod --handover` and `op` getting a hand-over from the last operator."""
    def setUp(self):
        super().setUp()
        self.hdir = os.path.join(self.t, "handover")
        self.tpl = os.path.join(self.t, "launch.tpl.md")
        with open(self.tpl, "w", encoding="utf-8") as f:
            f.write("You are {name}, new. Taking over from {prev} (id {prev_id}).\nRead {handover}.\nLog: {log}\n")
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "operator": {"cwd": self.work, "name": "op-{mmdd}-{seq:03d}", "handover_dir": self.hdir,
                                        "prompt_template": self.tpl, "handover_timeout": 3, "handover_poll": 0.2}})
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"

    def ops(self):
        return [r for r in self.rows() if r["role"] == "operator"]

    def first_op(self, yesterday=True, sid="sid-old-1"):
        self.sh("op")
        r = self.ops()[0]
        registry.update(config.load(), r["name"], native_id=sid,
                        started="2000-01-01T09:00:00" if yesterday else r["started"])
        os.environ["FAKE_LOG"] = r["log_path"]
        return r["name"], r["log_path"]

    def page(self):
        os.makedirs(self.hdir, exist_ok=True)
        p = os.path.join(self.hdir, "2000-01-01-1800.md")
        open(p, "w").write("# hand-over\n")
        return p

    def test_eod_handover_stops_at_gaps_then_hands_over(self):
        name, log = self.first_op(yesterday=False)
        self.assertEqual(self.sh("eod", "--handover", "-n"), 3, self.out)
        self.assertIn("STOP 5", self.out)
        self.assertEqual(self.row(name)["state"], "starting")
        page = self.page()
        # eod marks the registry first; the status line is written after it
        self.assertEqual(self.sh("eod", "--handover"), 0, self.out)
        self.assertIn("8   last: append the status line", self.out)
        self.assertEqual(self.row(name)["state"], "done")
        self.assertIn("handed-over", self.row(name)["note"])
        cfg = config.load()
        launch = cfg["operator"]["prompt_file"]
        text = open(launch).read()
        self.assertIn("from %s (id sid-old-1)" % name, text)
        self.assertIn(page, text)
        self.assertIn("{name}", text)                                  # filled by op on the day it starts
        self.assertTrue(glob.glob(os.environ["SHEPHERD_CONFIG"] + ".bak-*"))
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertIn("-002 · new", self.out)
        self.assertIn("handed over; hand-over page: %s" % page, self.out)
        self.assertEqual(self.sh("op"), 0, self.err)
        new = self.ops()[-1]
        self.assertIn("You are %s, new. Taking over from %s" % (new["name"], name), open(new["prompt_path"]).read())

    def test_op_prev_still_running_prints_request_starts_nothing(self):
        name, _ = self.first_op(sid="sid-alive-83")
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "--resume", "sid-alive-83"])
        self.addCleanup(p.kill)
        time.sleep(0.3)
        self.assertEqual(self.sh("op"), 3, self.err)
        self.assertIn("still running (pid %d)" % p.pid, self.out)
        self.assertIn("hand-over checklist", self.out)
        self.assertTrue(os.path.isfile(os.path.join(self.hdir, "request_%s.md" % name)))
        self.assertEqual(len(self.ops()), 1)

    def test_op_prev_gone_resumed_headless_hands_over_then_next_starts(self):
        name, log = self.first_op()
        self.page()
        os.environ["FAKE_MODE"] = "handover"
        self.assertEqual(self.sh("op", "--print"), 0, self.err)
        self.assertIn("resuming it headless (id sid-old-1", self.out)
        self.assertEqual(len(self.ops()), 1)
        self.assertEqual(self.sh("op"), 0, self.err)
        self.assertIn("%s handed over." % name, self.out)
        self.assertEqual(self.row(name)["state"], "done")
        self.assertTrue(self.ops()[-1]["name"].endswith("-002"))
        calls = [json.loads(l) for l in open(os.environ["FAKE_CALLS"])]
        hl = [c for c in calls if c["argv"][:1] == ["-p"]][-1]["argv"]
        self.assertIn("sid-old-1", hl)

    def test_op_prev_gone_times_out_starts_nothing(self):
        name, _ = self.first_op()
        os.environ["FAKE_MODE"] = "hang"
        self.assertEqual(self.sh("op"), 1)
        self.assertIn("timeout", self.err)
        self.assertEqual(len(self.ops()), 1)
        self.assertNotEqual(self.row(name)["state"], "done")

    def test_op_after_handed_over_starts_next(self):
        name, _ = self.first_op()
        registry.update(config.load(), name, state="done", note="handed-over")
        self.assertEqual(self.sh("op"), 0, self.err)
        self.assertTrue(self.ops()[-1]["name"].endswith("-002"))

    def test_status_backfills_op_id_and_reads_last_status_line(self):
        self.write_config({"start": {"wait_seconds": 5, "poll_seconds": 0.2},
                           "operator": {"cwd": self.work, "name": "op-{mmdd}-{seq:03d}"}})
        os.environ.pop("SHEPHERD_OP_NOEXEC")
        self.sh("op", "--print")
        # simulate op's exec: register, then run the fake agent the way op would
        os.environ["SHEPHERD_OP_NOEXEC"] = "1"
        self.sh("op")
        r = self.ops()[0]
        subprocess.run([os.environ["SHEPHERD_BIN_CLAUDE"], open(r["prompt_path"]).read()], cwd=self.work)
        self.assertEqual(self.sh("status"), 0)
        r = self.row(r["name"])
        self.assertTrue(r["native_id"])
        self.assertEqual(r["state"], "running")
        # a worker whose log goes on after its status line
        p, log = self.prompt("w1")
        self.assertEqual(self.sh("start", "--role", "worker", "--name", "w1", "--prompt", p, "--cwd", self.work), 0)
        os.makedirs(os.path.dirname(log), exist_ok=True)
        open(log, "w").write("x\n[status 18:00] done · delivered\n- please forward to the lead · x\n")
        self.sh("status")
        self.assertEqual(self.row("w1")["state"], "done")


class TestSkill(Base):
    def test_agents_md_matches_skill_md(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "skills", "operator", "SKILL.md"), encoding="utf-8") as f:
            skill = f.read().split("---\n", 2)[2].lstrip("\n")
        with open(os.path.join(root, "skills", "operator", "AGENTS.md"), encoding="utf-8") as f:
            agents = f.read().split("-->\n", 1)[1].lstrip("\n")
        self.assertEqual(skill, agents)

    def test_zh_operator_name_fits_zh_naming(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        os.environ["SHEPHERD_CONFIG"] = os.path.join(root, "examples", "zh", "config.json")
        cfg = config.load()
        name = cli.operator_fields(cfg)["name"]
        self.assertRegex(name, cfg["naming"]["pattern"])
        self.assertTrue(name.endswith("-" + cfg["naming"]["tool_suffix"][cfg["roles"]["operator"]["tool"]]))
        cli.tmux_names(cfg, name)          # window template fills from the name

    def test_zh_naming_knows_every_tool(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "examples", "zh", "config.json"), encoding="utf-8") as f:
            naming = json.load(f)["naming"]
        self.assertEqual(naming["tool_suffix"]["hermes"], "hm")
        for suffix in naming["tool_suffix"].values():
            self.assertRegex("甲A-1227-甲001-查资料-" + suffix, naming["pattern"])
        self.assertNotRegex("甲A-1227-甲001-查资料-xx", naming["pattern"])


if __name__ == "__main__":
    unittest.main()
