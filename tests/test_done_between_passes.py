"""A session that turns done between two inbox passes, and the files the package ships."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_dispatch import D  # noqa: E402
from shepherd import cli, config, dispatch, registry  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestDoneBetweenPasses(D):
    def test_status_turns_done_before_the_inbox_reads_it(self):
        log = self.reg("w1")
        self.write(log, "[status 10:00] running · a\n")
        self.sh("inbox", "--once")
        self.write(log, "[status 10:05] done · delivered x\n")
        self.sh("status")
        self.assertEqual(registry.find(self.rows(), "w1")["state"], "done")
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox().count("done · delivered x"), 1, self.inbox())
        self.sh("inbox", "--once")
        self.sh("status")
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox().count("done · delivered x"), 1, self.inbox())

    def test_done_long_before_the_upgrade_is_not_reported(self):
        """State written by a version without st["live"]: a row that went done long ago, with
        unread lines past its offset, stays quiet through status / up / inbox."""
        log = self.reg("w3")
        self.write(log, "[status 09:00] running · a\n")
        self.sh("inbox", "--once")
        self.write(log, "[status 09:30] done · long ago\n")
        self.sh("status")
        self.assertEqual(registry.find(self.rows(), "w3")["state"], "done")
        cfg = config.load()
        st = dispatch._load_state(cfg)
        st.pop("live", None)                     # as the old code left it
        dispatch._save_state(cfg, st)
        before = self.inbox()
        self.sh("status")
        self.sh("up")
        self.sh("inbox", "--once")
        self.sh("status")
        self.sh("inbox", "--once")
        self.assertEqual(self.inbox(), before)
        self.assertNotIn("long ago", self.inbox())

    def test_old_done_rows_are_not_read_again(self):
        log = self.reg("w2", state="done")
        self.write(log, "[status 09:00] done · long ago\n")
        self.sh("inbox", "--once")
        self.assertNotIn("long ago", self.inbox())


class TestDataFiles(D):
    def test_from_a_checkout(self):
        self.assertTrue(os.path.isfile(config.data_path("templates", "handover-operator.md")))
        self.assertTrue(os.path.isfile(config.data_path("skills", "operator", "SKILL.md")))

    def test_skill_install_skips_then_backs_up(self):
        dst = os.path.join(self.t, "sk", "shepherd-operator")
        self.assertEqual(self.sh("skill", "install", "--dest", dst), 0, self.err)
        self.assertTrue(os.path.isfile(os.path.join(dst, "SKILL.md")))
        self.sh("skill", "install", "--dest", dst)
        self.assertIn("already installed", self.out)
        open(os.path.join(dst, "SKILL.md"), "a").write("mine\n")
        self.sh("skill", "install", "--dest", dst)
        self.assertIn("left as it is", self.out)
        self.assertTrue(open(os.path.join(dst, "SKILL.md")).read().endswith("mine\n"))
        self.assertEqual(self.sh("skill", "install", "--dest", dst, "--force"), 0, self.err)
        self.assertEqual([n for n in os.listdir(os.path.dirname(dst)) if ".bak-" in n], [])
        baks = os.path.join(self.t, "skill-backups")
        self.assertEqual(len([n for n in os.listdir(baks) if n.startswith("shepherd-operator.bak-")]), 1)
        self.assertIn(baks, self.out)
        self.assertFalse(open(os.path.join(dst, "SKILL.md")).read().endswith("mine\n"))

    def test_skill_backups_keep_the_newest_few(self):
        dst = os.path.join(self.t, "sk", "shepherd-operator")
        self.sh("skill", "install", "--dest", dst)
        for i in range(cli.SKILL_BACKUPS_KEPT + 2):
            open(os.path.join(dst, "SKILL.md"), "a").write("mine %d\n" % i)
            self.assertEqual(self.sh("skill", "install", "--dest", dst, "--force"), 0, self.err)
        baks = os.listdir(os.path.join(self.t, "skill-backups"))
        self.assertEqual(len(baks), cli.SKILL_BACKUPS_KEPT)
        self.assertEqual(os.listdir(os.path.join(self.t, "sk")), ["shepherd-operator"])


def _wheel(out):
    src = os.path.join(out, "src")
    os.makedirs(src)
    for f in ("pyproject.toml", "README.md", "LICENSE"):
        shutil.copy(os.path.join(ROOT, f), src)
    for d in ("shepherd", "templates", "skills"):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(src, d), ignore=shutil.ignore_patterns("__pycache__"))
    r = subprocess.run([sys.executable, "-m", "pip", "wheel", "-q", "--no-deps", "--no-build-isolation",
                        "-w", os.path.join(out, "dist"), src], capture_output=True, text=True)
    if r.returncode:
        return None, r.stderr
    whl = [f for f in os.listdir(os.path.join(out, "dist")) if f.endswith(".whl")]
    return (os.path.join(out, "dist", whl[0]) if whl else None), r.stderr


class TestWheel(unittest.TestCase):
    """The installed wheel (unpacked into an empty site dir, run with -I from elsewhere) finds the
    hand-over checklist and installs the skill without the repo."""
    def test_wheel_carries_templates_and_skills(self):
        try:
            import setuptools  # noqa: F401
            import pip  # noqa: F401
        except ImportError:
            self.skipTest("pip / setuptools not available")
        t = tempfile.mkdtemp()
        try:
            whl, err = _wheel(t)
            if not whl:
                self.skipTest("could not build a wheel offline: %s" % err[-300:])
            names = zipfile.ZipFile(whl).namelist()
            self.assertIn("shepherd/data/templates/handover-operator.md", names)
            self.assertIn("shepherd/data/skills/operator/SKILL.md", names)
            self.assertFalse([n for n in names if n.startswith("tests/")])
            site = os.path.join(t, "site")
            zipfile.ZipFile(whl).extractall(site)
            home = os.path.join(t, "home")
            os.makedirs(home)
            env = {"PATH": os.environ.get("PATH", ""), "HOME": home, "PYTHONPATH": site}
            code = ("import sys; sys.path.insert(0, %r); from shepherd import config, handover, cli; "
                    "p = handover.checklist_path(config.load()); print(p); "
                    "sys.exit(cli.main(['skill', 'install']))" % site)
            r = subprocess.run([sys.executable, "-c", code], cwd=t, env=env, capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            p = r.stdout.splitlines()[0]
            self.assertTrue(p.startswith(site) and os.path.isfile(p), r.stdout)
            self.assertTrue(os.path.isfile(os.path.join(home, ".claude", "skills", "shepherd-operator", "SKILL.md")))
        finally:
            shutil.rmtree(t, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
