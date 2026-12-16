"""close takes an OpenCode session's tab out of OpenCode's own tab bar (a stand-in tabs.json); the session
and the other tabs stay, the old file is kept in the state dir."""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D  # noqa: E402
from shepherd import config, registry  # noqa: E402


def tab(sid, title):
    return {"sessionID": sid, "title": title}


class TabClose(D):
    def tabs(self, data=None):
        p = os.environ["SHEPHERD_OPENCODE_TABS"]
        if data is not None:
            with open(p, "w", encoding="utf-8") as f:
                json.dump(data, f)
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def state(self, name):
        return [r for r in registry.load(config.load()) if r["name"] == name][-1]["state"]

    def test_close_takes_only_its_tab_out(self):
        self.reg("o1", tool="opencode")
        self.tabs({"global": {"tabs": [tab("sid-o1", "one"), tab("sid-x", "other")], "unread": {"sid-o1": 1}},
                   "cwd": {"/w": {"tabs": [tab("sid-o1", "one")], "unread": {}}}, "extra": 7})
        self.assertEqual(self.sh("close", "o1"), 0, self.err)
        self.assertIn("opencode tab closed", self.out)
        t = self.tabs()
        self.assertEqual(t["global"]["tabs"], [tab("sid-x", "other")])
        self.assertEqual(t["global"]["unread"], {})
        self.assertEqual(t["cwd"]["/w"]["tabs"], [])
        self.assertEqual(t["extra"], 7)
        baks = os.listdir(os.path.join(os.environ["SHEPHERD_STATE_DIR"], "tab-backups"))
        self.assertEqual(len(baks), 1)
        self.assertEqual(self.state("o1"), "closed")

    def test_no_tab_or_no_file_still_closes(self):
        self.reg("o2", tool="opencode")
        self.assertEqual(self.sh("close", "o2"), 0, self.err)
        self.assertNotIn("tab", self.out)
        self.reg("o3", tool="opencode")
        self.tabs({"global": {"tabs": [tab("sid-x", "other")]}})
        self.assertEqual(self.sh("close", "o3"), 0, self.err)
        self.assertEqual(self.tabs()["global"]["tabs"], [tab("sid-x", "other")])
        self.assertFalse(os.path.isdir(os.path.join(os.environ["SHEPHERD_STATE_DIR"], "tab-backups")))

    def test_broken_tabs_file_is_left_alone(self):
        self.reg("o4", tool="opencode")
        with open(os.environ["SHEPHERD_OPENCODE_TABS"], "w") as f:
            f.write("{not json")
        self.assertEqual(self.sh("close", "o4"), 0, self.err)
        with open(os.environ["SHEPHERD_OPENCODE_TABS"]) as f:
            self.assertEqual(f.read(), "{not json")

    def test_claude_session_does_not_touch_tabs(self):
        self.reg("c1")
        self.tabs({"global": {"tabs": [tab("sid-c1", "same id")]}})
        self.assertEqual(self.sh("close", "c1"), 0, self.err)
        self.assertEqual(len(self.tabs()["global"]["tabs"]), 1)
