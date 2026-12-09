"""config `language`: the i18n pack's config words load as a preset; keys in the file override it."""
import os, sys, unittest
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE); sys.path.insert(0, os.path.dirname(HERE))
from test_dispatch import D
from shepherd import config, i18n


class Language(D):
    def test_language_only(self):
        self.write_config({"language": "zh"})
        cfg = config.load()
        z = i18n.PACKS["zh"]["config"]
        self.assertEqual(cfg["prompt"]["first_line"], z["prompt"]["first_line"])
        self.assertEqual(cfg["inbox"]["unread_banner"], z["inbox"]["unread_banner"])
        self.assertEqual(cfg["inbox"]["alert_banner"], z["inbox"]["alert_banner"])
        self.assertEqual(config.state_of(cfg, "完成"), "done")
        self.assertEqual(config.state_of(cfg, "done"), "done")   # built-in English words still read

    def test_language_plus_override(self):
        self.write_config({"language": "zh", "inbox": {"alert_banner": "告警 {source}: {text}"},
                           "status": {"aliases": {"已交": "done"}}})
        cfg = config.load()
        self.assertEqual(cfg["inbox"]["alert_banner"], "告警 {source}: {text}")
        self.assertEqual(cfg["inbox"]["unread_banner"], i18n.PACKS["zh"]["config"]["inbox"]["unread_banner"])
        self.assertEqual(config.state_of(cfg, "已交"), "done")
        self.assertEqual(config.state_of(cfg, "受阻"), "stuck")

    def test_old_lang_key_and_none(self):
        self.write_config({"lang": "de"})
        self.assertEqual(config.load()["prompt"]["first_line"], i18n.PACKS["de"]["config"]["prompt"]["first_line"])
        self.write_config({})
        self.assertEqual(config.load()["prompt"]["first_line"], config.DEFAULTS["prompt"]["first_line"])

    def test_bad_language(self):
        self.write_config({"language": "fr"})
        with self.assertRaises(SystemExit):
            config.load()


if __name__ == "__main__":
    unittest.main()
