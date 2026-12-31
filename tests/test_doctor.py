import json
import unittest
from unittest import mock

from helpers import Answers, HomeCase
from spark_os import doctor

OPENAI = {"object": "list", "data": [{"id": "qwen", "owned_by": "vllm"}]}


def programs(**out):
    """A pretend `run`: the first word of a command decides the answer."""
    return lambda *cmd, **_: out.get(cmd[0].replace("-", "_"))


def nothing(url, timeout=0):
    raise OSError("refused")


class Doctor(HomeCase):
    def look(self, run, get=nothing, there=(), system="Linux", arch="x86_64", memory=32, **more):
        with mock.patch("platform.system", return_value=system), mock.patch("platform.machine", return_value=arch), mock.patch.object(doctor, "memory_gb", return_value=memory), \
                mock.patch("shutil.which", side_effect=lambda n: "/opt/bin/" + n if n in there else None):
            r = doctor.check(home=str(self.tmp), run=run, get=get, **more)
        return r, {i["id"]: i for i in r["items"]}

    def test_apple_silicon(self):
        r, i = self.look(programs(sw_vers="26.1", sysctl="Apple M4"), system="Darwin", arch="arm64", memory=16, there=("git",))
        self.assertEqual((r["gpu"]["kind"], r["gpu"]["memory_gb"], r["ready"]), ("apple", 16, True))
        self.assertIn("macOS 26.1", i["system"]["text"])
        self.assertIn("Apple M4", i["memory"]["text"])

    def test_intel_mac_is_processor_only(self):
        r, i = self.look(programs(sysctl="Intel"), system="Darwin", there=("git",))
        self.assertEqual((r["gpu"]["kind"], i["gpu"]["state"]), ("cpu", "note"))

    def test_two_nvidia_cards(self):
        r, i = self.look(programs(nvidia_smi="NVIDIA RTX A, 24576\nNVIDIA RTX A, 24576"), there=("git",))
        self.assertEqual((r["gpu"]["kind"], r["gpu"]["count"], r["gpu"]["memory_gb"], r["gpu"]["shared"]), ("nvidia", 2, 48, False))
        self.assertIn("2 x NVIDIA RTX A, 48 GB", i["gpu"]["text"])

    def test_nvidia_chip_that_shares_memory(self):
        r, i = self.look(programs(nvidia_smi="NVIDIA GB10, [N/A]"), memory=120, there=("git",))
        self.assertEqual((r["gpu"]["memory_gb"], r["gpu"]["shared"]), (120, True))
        self.assertIn("shared", i["gpu"]["text"])

    def test_bare_linux_box(self):
        r, i = self.look(programs(), memory=4)
        self.assertFalse(r["ready"])
        self.assertIn("git", r["summary"])
        self.assertEqual({k: v["state"] for k, v in i.items() if k in ("git", "gpu", "memory", "ai", "docker", "ffmpeg")}, dict(git="need", gpu="note", memory="note", ai="note", docker="note", ffmpeg="note"))

    def test_a_fresh_macs_git_is_only_a_stub(self):
        with mock.patch("platform.system", return_value="Darwin"), mock.patch("shutil.which", return_value="/usr/bin/git"):
            self.assertFalse(doctor.git_ready(programs()))
            self.assertTrue(doctor.git_ready(programs(xcode_select="/Library/Developer/CommandLineTools")))

    def test_docker_installed_but_off(self):
        with mock.patch("shutil.which", return_value="/usr/bin/docker"):
            self.assertEqual((doctor.docker(programs()), doctor.docker(programs(docker="29.0"))), ("stopped", "running"))

    def test_finds_engines_on_their_usual_ports(self):
        def get(url, timeout=0):
            if ":11434/v1/models" in url:
                return {"data": [{"id": "llama3", "owned_by": "library"}, {"id": "b", "owned_by": "library"}]}
            if ":8000/v1/models" in url:
                return OPENAI
            if ":8080" in url:
                return {"status": "a different program"}
            raise OSError
        r, _ = self.look(programs(), get, there=("git",))
        self.assertEqual([(e["name"], e["url"], len(e["models"])) for e in r["engines"]], [("Ollama", "http://localhost:11434/v1", 2), ("vLLM", "http://localhost:8000/v1", 1)])

    def test_a_real_engine_address_with_and_without_v1(self):
        with Answers({"/v1/models": (200, OPENAI), "/bad/v1/models": (200, "<html>")}) as a:
            for url in (a.url, a.url + "/", a.url + "/v1"):
                self.assertEqual(doctor.engine_at(url), {"name": "vLLM", "url": a.url + "/v1", "models": ["qwen"]})
            self.assertIsNone(doctor.engine_at(a.url + "/bad"))

    def test_command_prints_plain_lines_and_json(self):
        out = self.cli("doctor")
        self.assertIn("Python", out.stdout)
        self.assertNotIn("Traceback", out.stdout + out.stderr)
        self.assertIn("items", json.loads(self.cli("doctor", "--json").stdout))
        self.assertFalse(self.home.exists(), "doctor must not create anything")


if __name__ == "__main__":
    unittest.main()
