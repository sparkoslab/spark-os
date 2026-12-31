import stat
import unittest

from helpers import HomeCase
from spark_os import config as cfg


class Config(HomeCase):
    def test_defaults_survive_a_round_trip(self):
        cfg.save(cfg.DEFAULTS)
        self.assertEqual(cfg.load(), cfg.DEFAULTS)

    def test_no_file_means_defaults(self):
        self.assertEqual(cfg.load(), cfg.DEFAULTS)
        self.assertFalse(cfg.exists())

    def test_awkward_values_survive(self):
        c = cfg.load()
        for value in ['a"b', "a: b # c", " spaces ", "00123456", "true", "ünï💡", "back\\slash", "'", "{}", "- x", "tab\there"]:
            c["orders"]["password"] = value
            cfg.save(c)
            self.assertEqual(cfg.load()["orders"]["password"], value)

    def test_real_yaml_reads_it_the_same(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML isn't installed")
        c = cfg.load()
        c["orders"]["password"], c["ports"] = 'p#: "x"', {"spark-gps": 9000}
        self.assertEqual(yaml.safe_load(cfg.dump(c)), c)

    def test_written_by_hand(self):
        c = cfg.fit(cfg.parse("---\n# mine\ndemo: yes\nprinter:   # the big one\n    host: 192.168.1.50 # office\n    access_code: 01234567\n    serial: 'it''s'\nports:\n  spark-gps: 9000\nskip: {}\nshell:\n  port: 9001\n"))
        self.assertTrue(c["demo"])
        self.assertEqual(c["printer"], {"host": "192.168.1.50", "access_code": "01234567", "serial": "it's"})
        self.assertEqual((c["ports"], c["shell"]["port"], c["ai"]["url"]), ({"spark-gps": 9000}, 9001, ""))

    def test_mistakes_are_said_with_their_line(self):
        for text, said in (("demo: maybe", "true or false"), ("a: 1\nnonsense", "line 2"), ("shell:\n\tport: 1", "tabs"), ("shell:\n  port: abc", "a number"), ("shell:\n  port: 99999", "65535"),
                           ("ai:\n  url: x\n    model: y", "line 3"), ("ai: x", "lines below"), ("  a: 1", "line 1"), ("a: 1\na: 2", "twice"), ('a: "x', "quotes"), ("a: [1]", "in quotes"), ("ai:\n  - x", "line 2")):
            with self.subTest(text), self.assertRaises(cfg.ConfigError) as e:
                cfg.fit(cfg.parse(text))
            self.assertIn(said, str(e.exception))

    def test_unknown_settings_are_kept(self):
        cfg.save(cfg.fit(cfg.parse("later:\n  x: 1\nword: hi\n")))
        self.assertEqual((cfg.load()["later"], cfg.load()["word"]), ({"x": "1"}, "hi"))

    def test_only_you_can_read_it_and_the_last_version_is_kept(self):
        cfg.save(cfg.DEFAULTS)
        cfg.save({**cfg.DEFAULTS, "demo": True})
        self.assertEqual(stat.S_IMODE(cfg.path().stat().st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(self.home.stat().st_mode), 0o700)
        before = self.home / "config.previous.yaml"
        self.assertIn("demo: false", before.read_text())
        self.assertEqual(stat.S_IMODE(before.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
