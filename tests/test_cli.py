"""The command itself, run the way a person runs it."""
import json
import os
import signal
import subprocess
import sys
import unittest

from helpers import ROOT, Answers, HomeCase, a_port, wait
from spark_os import config as cfg
from spark_os import net, suite


class Cli(HomeCase):
    def begin(self, *args, port):
        p = subprocess.Popen([sys.executable, "-m", "spark_os", *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

        def end():
            if p.poll() is None:
                p.terminate()
            p.communicate(timeout=20)
        self.addCleanup(end)
        wait(lambda: p.poll() is not None or net.port_taken(port))
        return p

    def state(self, port):
        return {a["id"]: a["state"] for a in net.get_json("http://127.0.0.1:%d/api/state" % port, 5)["apps"]}

    def test_init(self):
        r = self.cli("init", "--defaults")
        self.assertEqual((r.returncode, cfg.load()), (0, cfg.DEFAULTS))
        cfg.path().write_text("demo: true\n")
        self.assertIn("not touched", self.cli("init", "--defaults").stdout)
        self.assertEqual(cfg.path().read_text(), "demo: true\n")
        self.cli("init", "--demo", "--force")
        self.assertTrue(cfg.load()["demo"])
        self.assertEqual([f.read_text() for f in self.home.glob("config.2*.yaml")], ["demo: true\n"])

    def test_init_without_a_keyboard(self):
        r = self.cli("init")
        self.assertEqual((r.returncode, len(r.stderr.strip().splitlines())), (1, 1))
        self.assertIn("--defaults", r.stderr)

    def test_init_asks(self):
        import pty
        main, side = pty.openpty()
        p = subprocess.Popen([sys.executable, "-m", "spark_os", "init"], cwd=ROOT, stdin=side, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        os.close(side)
        os.write(main, b"\n\n\n\n/dev/nope\n")                       # skip four cards, then a USB scanner that isn't there
        out = p.communicate(timeout=30)[0]
        os.close(main)
        self.assertEqual((p.returncode, cfg.load()["car"]["serial_port"]), (0, "/dev/nope"), out)
        self.assertIn("Nothing is plugged in", out)

    def test_broken_settings_are_one_line(self):
        self.home.mkdir()
        cfg.path().write_text("demo: true\nwhat is this\n")
        for cmd in ("up", "status", "install spark-gps"):
            r = self.cli(*cmd.split())
            self.assertEqual((r.returncode, len(r.stderr.strip().splitlines())), (1, 1), r.stderr)
            self.assertIn("line 2", r.stderr)

    def test_install_all_then_up_status_down(self):
        apps = ("spark-security-cams", "spark-printer", "spark-orders", "spark-gps", "spark-auto", "spark-home", "spark-room", "spark-voice", "spark-cortex", "spark-remote", "sparks-eye", "spark-stream", "spark-vpn", "spark-switch", "spark-gridfinity-glow", "spark-labels", "spark-orb-v1", "spark-dual-rack", "spark-ams-stacker")
        self.pretend_apps(*apps)
        r = self.cli("install", "all")
        self.assertEqual((r.returncode, r.stdout.count("installed.")), (0, 19), r.stdout)
        self.assertNotIn("Not out yet", r.stdout)
        port, ports = a_port(), {a: a_port() for a in apps[:16]}
        p = self.begin("up", "--demo", "--port", str(port), *(x for a, n in ports.items() for x in ("--port", "%s=%d" % (a, n))), port=port)
        wait(lambda: [self.state(port)[a] for a in apps] == ["running"] * 16 + ["files"] * 3)
        self.assertIn("already running", self.cli("up").stderr)
        out = self.cli("status").stdout
        self.assertEqual(out.count(" running "), 16, out)
        self.assertEqual(json.loads(self.cli("status", "--json").stdout)["port"], port)
        self.assertEqual(self.cli("down").stdout, "Stopped.\n")
        self.assertEqual(p.wait(10), 0)
        self.assertFalse(any(net.port_taken(n) for n in (port, *ports.values())))
        self.assertIn("wasn't running", self.cli("down").stdout)
        self.assertIn("not running", self.cli("status").stdout)

    def test_down_after_a_hard_kill(self):
        self.pretend_apps("spark-gps")
        self.cli("install", "spark-gps")
        port, gps = a_port(), a_port()
        p = self.begin("up", "--port", str(port), "--port", "spark-gps=%d" % gps, port=port)
        wait(lambda: self.state(port)["spark-gps"] == "running")
        os.kill(p.pid, signal.SIGKILL)
        p.wait()
        self.assertTrue(net.port_taken(gps))
        self.assertEqual(self.cli("down").stdout, "Stopped.\n")
        self.assertFalse(net.port_taken(gps))

    def test_taken_page_port_is_one_line_with_a_hint(self):
        with Answers({}) as other:
            port = other.url.rsplit(":", 1)[1]
            for cmd in (("up",), ("serve",), ("serve", "--demo")):
                r = self.cli(*cmd, "--port", port)
                self.assertEqual(r.returncode, 1)
                self.assertRegex(r.stderr, r"\APort %s is taken by another program\. Try: python3 -m spark_os %s --port \d+\n\Z" % (port, " ".join(cmd)))

    @unittest.skipIf(not os.getuid(), "an administrator can write anywhere")
    def test_a_folder_that_cannot_be_written_is_one_line(self):
        self.tmp.chmod(0o500)
        self.addCleanup(self.tmp.chmod, 0o700)
        r = self.cli("serve", "--port", str(a_port()))
        self.assertEqual((r.returncode, r.stdout), (1, ""))
        self.assertRegex(r.stderr, r"\ASpark OS can't use .*\n\Z")

    def test_demo_needs_nothing_and_leaves_nothing(self):
        port = a_port()
        self.setenv("TMPDIR", str(self.tmp))
        p = self.begin("serve", "--demo", "--port", str(port), port=port)
        apps = [m for m in suite.registry()[1].values() if m["status"] == "live" and m["kind"] == "app"]
        wait(lambda: list(self.state(port).values()).count("running") == len(apps) - 1)          # the last one is left for you to install
        p.send_signal(signal.SIGINT)
        self.assertEqual(p.wait(20), 0)
        self.assertEqual(list(self.tmp.glob("spark-os-demo-*")), [])
        self.assertFalse(self.home.exists())

    def test_bad_words(self):
        for args in (("up", "--port", "abc"), ("up", "--port", "spark-gps=0"), ("nonsense",)):
            r = self.cli(*args)
            self.assertEqual(r.returncode, 2)
            self.assertNotIn("Traceback", r.stderr)
        self.assertEqual(self.cli("install", "nonsense").returncode, 1)
        self.assertEqual(self.cli().returncode, 0)


if __name__ == "__main__":
    unittest.main()
