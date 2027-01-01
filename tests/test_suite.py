import json
import os
import signal
import subprocess
import sys
import time
import unittest

from helpers import APP, ROOT, Answers, HomeCase, a_port, make_repo, wait
from spark_os import config as cfg
from spark_os import net, suite

PRINTER = {"host": "192.168.1.50", "serial": "01S00A000000000", "access_code": "12345678"}


class Commands(HomeCase):
    def test_a_command_line_is_found_without_ps(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)", "spark_os"])
        self.addCleanup(lambda: (p.kill(), p.wait()))
        self.assertIn("spark_os", wait(lambda: suite.command_of(p.pid)))
        if sys.platform == "linux":
            self.setenv("PATH", str(self.tmp))                    # a small Linux has no ps
            self.assertIn("spark_os", suite.command_of(p.pid))
        self.assertEqual(suite.command_of(2 ** 30), "")


class Registry(unittest.TestCase):
    def test_every_entry_is_complete(self):
        base, apps = suite.registry()
        self.assertEqual(base, "https://github.com/sparkoslab/")
        self.assertEqual(set(apps), {"spark-home", "spark-security-cams", "spark-printer", "spark-orders", "spark-gps", "spark-auto", "spark-voice", "spark-cortex", "spark-remote", "sparks-eye", "spark-stream", "spark-vpn", "spark-switch", "spark-gridfinity-glow", "spark-labels", "spark-room", "spark-orb-v1", "spark-dual-rack", "spark-ams-stacker"})
        live = [m for m in apps.values() if m["status"] == "live" and m["kind"] == "app"]
        self.assertEqual(len({m["port"] for m in live} | {cfg.DEFAULTS["shell"]["port"]}), len(live) + 1, "two apps want the same port")
        for m in apps.values():
            self.assertTrue(m["name"] and m["about"])
            self.assertIn(m["status"], ("live", "upcoming"))
            if m["status"] == "live":
                self.assertTrue(m["size_mb"] and m["note"], m["id"])
        for m in live:
            self.assertTrue(m["entry"] and m["talks_to"], m["id"])


class Apps(HomeCase):
    def make(self, *names, **config):
        self.pretend_apps(*names)
        self.said = []
        s = suite.Suite(self.home, cfg.fit({k: v for k, v in config.items()}), say=self.said.append)
        self.addCleanup(s.close)
        for n in names:
            s.ports[n] = a_port()
        return s

    def up(self, s, name):
        m = s.get(name)
        s.install(m)
        s.start(m)
        self.healthy(s, m)
        return m

    def healthy(self, s, m):
        wait(lambda: s.look(m) or m.state == "running")

    def answer(self, m):
        return json.loads(net.get("http://127.0.0.1:%d/" % m.port)[1])

    def test_install_update_and_the_plain_errors(self):
        s = self.make("spark-printer")
        m = s.get("printer")
        self.assertEqual(s.state(m), "available")
        self.assertTrue(s.install(m))
        self.assertFalse(s.install(m))
        self.assertEqual(s.state(m), "stopped")
        make_repo(self.source / "spark-printer", {"new.txt": "x"})
        self.assertTrue(s.install(m, update=True))
        self.assertTrue((s.dir(m) / "new.txt").exists())
        later = s.get("spark-voice")
        later.info = {**later.info, "status": "upcoming"}
        self.assertEqual(s.state(later), "upcoming")
        for name, said in (("spark-voice", "isn't out yet"), ("spark-gps", "git said")):
            with self.assertRaises(suite.Problem) as e:
                s.install(s.get(name))
            self.assertIn(said, str(e.exception))
        self.assertEqual([p.name for p in (self.home / "apps").iterdir()], ["spark-printer"], "a failed download leaves nothing behind")
        with self.assertRaises(suite.Problem):
            s.get("nonsense")

    def test_a_folder_in_the_way_is_left_alone(self):
        s = self.make("spark-gps")
        mine = s.dir(s.get("gps")) / "mine.txt"
        mine.parent.mkdir(parents=True)
        mine.write_text("keep")
        with self.assertRaises(suite.Problem):
            s.install(s.get("gps"))
        self.assertEqual(mine.read_text(), "keep")

    def test_start_answer_stop(self):
        s = self.make("spark-printer", "spark-gps")
        m, gps = self.up(s, "printer"), self.up(s, "gps")
        self.assertIn("--demo", self.answer(m)["args"])
        self.assertNotIn("--demo", self.answer(gps)["args"], "GPS has no such switch")
        self.assertEqual((s.view(m)["data"], s.view(gps)["data"]), ("demo", ""))
        s.stop(m)
        self.assertEqual(s.state(m), "stopped")
        self.assertFalse(net.port_taken(s.ports["spark-printer"]))
        s.close()
        self.assertFalse(net.port_taken(s.ports["spark-gps"]))

    def test_a_home_folder_given_the_short_way(self):
        self.home = os.path.relpath(self.home)
        self.up(self.make("spark-printer"), "printer")

    def test_settings_reach_the_app_and_yours_are_never_touched(self):
        s = self.make("spark-printer", printer=PRINTER)
        m = self.up(s, "printer")
        got = self.answer(m)
        self.assertEqual(json.loads(got["config"])["serial"], PRINTER["serial"])
        self.assertNotIn("--demo", got["args"])
        self.assertEqual(s.view(m)["data"], "yours")
        f = s.work(m) / "config.json"
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        s.config["printer"]["serial"] = "NEW1"                       # ours: brought up to date
        s.restart(m)
        self.assertEqual(json.loads(f.read_text())["serial"], "NEW1")
        f.write_text('{"mine": 1}')                                  # changed by hand: left alone from now on
        s.restart(m)
        self.assertEqual(f.read_text(), '{"mine": 1}')
        s.config["demo"] = True
        s.restart(m)
        self.assertEqual((f.read_text(), m.data), ('{"mine": 1}', "demo"))

    def test_disconnecting_goes_back_to_made_up_data(self):
        s = self.make("spark-printer", printer=PRINTER)
        m = self.up(s, "printer")
        s.config["printer"] = dict(cfg.DEFAULTS["printer"])
        s.restart(m)
        self.healthy(s, m)
        self.assertIn("--demo", self.answer(m)["args"])

    def test_an_app_that_is_a_package_with_its_own_setup(self):
        s = self.make()
        make_repo(self.tmp / "source" / "spark-new", {"spark_new/__main__.py": APP})
        s.modules["spark-new"] = suite.Module({"id": "spark-new", "name": "New", "kind": "app", "status": "live", "port": a_port(), "size_mb": 1, "about": "", "note": "",
                                               "package": "spark_new", "entry": "spark_new/__main__.py", "demo_flag": "--demo", "own_setup": True})
        m = self.up(s, "new")
        self.assertNotIn("--demo", self.answer(m)["args"])
        self.assertIn("-m spark_new --port", json.loads(s.note().read_text())["apps"]["spark-new"][1])
        s.config["demo"] = True
        s.restart(m)
        self.healthy(s, m)
        self.assertIn("--demo", self.answer(m)["args"])

    def test_taken_port_is_one_plain_line(self):
        with Answers({}) as other:
            s = self.make("spark-printer")
            m, taken = s.get("printer"), int(other.url.rsplit(":", 1)[1])
            s.install(m)
            s.ports[m.id] = taken
            with self.assertRaises(suite.Problem) as e:
                s.start(m)
            self.assertRegex(str(e.exception), r"^Printer not started\. Port %d is taken by another program\. Try: spark-os up --port spark-printer=\d+$" % taken)
            self.assertEqual(s.view(m)["state"], "port")

    def test_two_apps_on_one_port(self):
        s = self.make("spark-printer", "spark-gps")
        s.ports["spark-gps"] = s.ports["spark-printer"]
        s.install(s.get("printer"))
        s.install(s.get("gps"))
        s.start(s.get("printer"))
        with self.assertRaises(suite.Problem):
            s.start(s.get("gps"))

    def test_watchdog_brings_a_crashed_app_back(self):
        s = self.make("spark-printer")
        m = self.up(s, "printer")
        old = m.proc.pid
        os.kill(old, signal.SIGKILL)
        m.proc.wait()
        s.look(m)
        self.assertIn("Starting it again", m.say)
        s.look(m, time.time() + 2)
        self.healthy(s, m)
        self.assertNotEqual(m.proc.pid, old)

    def test_watchdog_restarts_an_app_that_hangs(self):
        s = self.make("spark-printer")
        m = self.up(s, "printer")
        old = m.proc
        (s.work(m) / "sick").touch()
        for _ in range(suite.MISSES - 1):
            s.look(m)
        self.assertIsNone(old.poll(), "one slow answer is no reason to restart")
        s.look(m)
        self.assertIsNotNone(old.poll())
        self.assertIn("stopped answering", m.say)

    def test_watchdog_gives_up_and_says_why(self):
        s = self.make("spark-printer")
        m = s.get("printer")
        s.install(m)
        (s.work(m) / "crash").touch()
        s.start(m)
        now = time.time()
        for i in range(suite.TRIES + 1):
            wait(lambda: m.proc.poll() is not None)
            s.look(m, now + i)
            s.look(m, now + i + 40)
        self.assertEqual(s.state(m), "failed")
        self.assertIn("I fell over", m.say)
        (s.work(m) / "crash").unlink()
        s.start(m)                                                    # a press on Start tries again
        self.healthy(s, m)

    def test_stopped_stays_stopped(self):
        s = self.make("spark-printer")
        m = self.up(s, "printer")
        s.stop(m)
        s.look(m, time.time() + 100)
        self.assertIsNone(m.proc)

    def test_sweep_only_stops_what_we_started(self):
        s = self.make("spark-printer")
        m = self.up(s, "printer")
        note = json.loads(s.note().read_text())
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        s.note().write_text(json.dumps({"pid": 1, "port": 1, "apps": {"spark-gps": [other.pid, "some/server.py --port 1"], "spark-printer": note["apps"]["spark-printer"]}}))
        fresh = suite.Suite(self.home, say=print)
        self.assertEqual(fresh.sweep(), ["Printer"])
        m.proc.wait(5)
        self.assertIsNone(other.poll())
        m.wanted = False
        self.assertTrue(ROOT.exists())

    def test_garbage_in_the_note_is_harmless(self):
        s = self.make()
        s.note().parent.mkdir(parents=True)
        for text in ("", "{}", "[]", '{"pid": "x", "apps": 5}'):
            s.note().write_text(text)
            self.assertEqual((s.other(), s.sweep()), (None, []))


if __name__ == "__main__":
    unittest.main()
