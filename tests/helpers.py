"""Shared by the tests: a throwaway home folder, and tiny pretend apps in local git repos, so no test touches the internet or your settings."""
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

APP = '''import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
print("args " + " ".join(sys.argv[1:]), flush=True)
if os.path.exists("crash"): sys.exit("I fell over")
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps({"args": sys.argv[1:], "config": open("config.json").read() if os.path.exists("config.json") else None, "ai": os.environ.get("SPARK_AUTO_LLM_URL")}).encode()
        self.send_response(500 if os.path.exists("sick") else 200); self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass
class S(HTTPServer):
    allow_reuse_address = True
S(("127.0.0.1", int(sys.argv[sys.argv.index("--port") + 1])), H).serve_forever()
'''


def a_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def wait(test, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        got = test()
        if got:
            return got
        time.sleep(.05)
    raise AssertionError("waited %d seconds for nothing" % seconds)


def make_repo(folder, files):
    for name, text in files.items():
        f = folder / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text)
    if not (folder / ".git").exists():
        subprocess.run(["git", "init", "-q", "-b", "main", str(folder)], check=True)
    git = ["git", "-C", str(folder), "-c", "user.name=Test", "-c", "user.email=test@example.com", "-c", "commit.gpgsign=false"]
    subprocess.run([*git, "add", "-A"], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "a version"], check=True)


class HomeCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.home = self.tmp / "home"
        self.setenv("SPARK_OS_HOME", str(self.home))

    def setenv(self, name, value):
        old = os.environ.get(name)
        os.environ[name] = value
        self.addCleanup(lambda: os.environ.pop(name) if old is None else os.environ.__setitem__(name, old))

    def pretend_apps(self, *names):
        """Local repos the installer can clone. The real registry says where each one's program is."""
        info = {m["id"]: m for m in json.loads((ROOT / "spark_os" / "registry.json").read_text())["modules"]}
        self.source = self.tmp / "source"
        for name in names:
            make_repo(self.source / name, {info[name].get("dir", ".") + "/" + info[name].get("entry", "server.py"): APP})
        self.setenv("SPARK_OS_SOURCE", str(self.source) + "/")

    def cli(self, *args, **more):
        return subprocess.run([sys.executable, "-m", "spark_os", *args], cwd=ROOT, capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL, **more)


class Answers:
    """A small web server that says what it is told to: {"/path": (status, body)}."""

    def __init__(self, table):
        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = table.get(self.path, (404, "no"))
                body = body.encode() if isinstance(body, str) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                if status == 302:
                    self.send_header("Location", "http://203.0.113.9/")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass
        self.server = HTTPServer(("127.0.0.1", 0), H)
        self.url = "http://127.0.0.1:%d" % self.server.server_port
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05}, daemon=True).start()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
