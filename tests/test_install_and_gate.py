"""install.sh in a throwaway home, and the privacy gate on made-up leaks and on this repo.

The leaks are put together from pieces, so that this file is clean itself."""
import gzip
import os
import subprocess
import sys
import unittest

from helpers import ROOT, HomeCase, make_repo

sys.path.insert(0, str(ROOT / "scripts"))
import privacy_gate as gate  # noqa: E402


class Installer(HomeCase):
    def install(self, script, *args, **env):
        return subprocess.run(["sh", str(script), *args], capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL,
                              env={**os.environ, "HOME": str(self.tmp), "SPARK_OS_BIN": str(self.tmp / "bin"), **env})

    def test_from_a_copy_of_the_repo(self):
        r = self.install(ROOT / "install.sh")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("serve --demo", r.stdout)
        out = subprocess.run([str(self.tmp / "bin" / "spark-os"), "--version"], capture_output=True, text=True, cwd=self.tmp)
        self.assertRegex(out.stdout, r"^Spark OS \d")

    def test_downloaded_alone_it_fetches_the_program_and_updates_it(self):
        odd = self.tmp / "it's here"
        make_repo(odd, {"spark_os/__init__.py": "", "spark_os/cli.py": "def main(): print('version one')"})
        alone = self.tmp / "dl" / "install.sh"
        alone.parent.mkdir()
        alone.write_text((ROOT / "install.sh").read_text())
        home = str(self.tmp / "my 'home'")
        self.assertIn("version one", self.install(alone, "x", SPARK_OS_REPO=str(odd), SPARK_OS_HOME=home).stdout)
        make_repo(odd, {"spark_os/cli.py": "def main(): print('version number two')"})
        self.assertIn("version number two", self.install(alone, "x", SPARK_OS_REPO=str(odd), SPARK_OS_HOME=home).stdout)

    def test_someone_elses_command_is_left_alone(self):
        f = self.tmp / "bin" / "spark-os"
        f.parent.mkdir()
        f.write_text("mine")
        self.assertEqual(self.install(ROOT / "install.sh").returncode, 1)
        self.assertEqual(f.read_text(), "mine")


class Gate(HomeCase):
    def test_finds_leaks(self):
        for what, line in {"home or VPN address": "host = 10." + "0.0.7", "VPN name": "box.tail" + "abc123.ts" + ".net", "public IP address": "8.8." + "4.4", "email address": "jo.doe@" + "mail.com", "home folder": "/Users" + "/jo/x",
                           "private key": "-----BEGIN OPENSSH " + "PRIVATE KEY-----", "token": "gh" + "p_" + "a1" * 18, "hardware address": "aa:bb:cc:" + "dd:ee:0f", "ssh key": "ssh-" + "ed25519 " + "AAAA" + "C3" * 20,
                           "network name or password": "ss" + "id: HomeNet5"}.items():
            with self.subTest(what):
                self.assertIn(what, [h[1] for h in gate.scan(line.encode())])
                self.assertIn(what, [h[1] for h in gate.scan(gzip.compress(line.encode()))])
        self.assertIn("home or VPN address", [h[1] for h in gate.scan(b"100." + b"64.1.2")])

    def test_lets_examples_through(self):
        for line in ("127.0.0.1 0.0.0.0 192.0.2.1 192.168.1.50", "you@example.com 1+x@users.noreply.github.com noreply@anthropic.com", "/home/you/x ~/x", "12:34:56", "version 1.2.3", 'ssid = ""', "ssid = your-network"):
            self.assertEqual(gate.scan(line.encode()), [], line)

    def test_a_waiver_needs_a_reason_and_never_covers_your_words(self):
        line = "10." + "0.0.7  # privacy-gate: ok"
        self.assertTrue(gate.scan(line.encode()))
        self.assertEqual(gate.scan((line + " made-up").encode()), [])
        self.assertTrue(gate.scan((line + " made-up Zebra").encode(), ["zebra"]))

    def test_pictures(self):
        self.assertTrue(gate.scan(b"\xff\xd8\xff\xe1\x00\x10Exif\0\0"))
        self.assertEqual(gate.scan(b"\xff\xd8\xff\xdb"), [])

    def test_history_names_and_authors_count(self):
        repo = self.tmp / "r"
        make_repo(repo, {"a.txt": "call Zebra", "b.txt": "x"})
        make_repo(repo, {"a.txt": "clean now"})
        hits, files, commits = gate.check(repo, ["zebra"])
        self.assertEqual(([h[0] for h in hits], files, commits), (["history"], 2, 2))
        self.assertEqual(gate.check(repo, ["zebra"], history=False)[0], [])
        make_repo(repo, {"Zebra.txt": "x"})
        self.assertIn("file name", [h[0] for h in gate.check(repo, ["zebra"], history=False)[0]])
        self.assertTrue([h for h in gate.check(repo, ["test@example"])[0] if h[0] == "commit"])
        self.assertEqual(gate.main([str(repo), "--words", str(self.tmp / "missing")]), 2)
        self.assertEqual(gate.main([str(self.tmp / "nowhere")]), 2)

    def test_this_repo_is_clean(self):
        if not (ROOT / ".git").exists():
            self.skipTest("not a git copy")
        self.assertEqual(gate.check(ROOT)[0], [])


if __name__ == "__main__":
    unittest.main()
