"""The Spark OS page: a small web server that only this computer can reach.

- it listens on 127.0.0.1 and nowhere else
- a request under any other host name is refused (stops DNS rebinding from web pages)
- actions need a header that a page on another site can't send (stops cross-site clicks)
- the browser is told to load and call nothing but this server"""
import json
import mimetypes
import os
import sys
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from spark_os import __version__, doctor, net, setup
from spark_os import config as cfg
from spark_os.suite import HERE, Problem

WEB = HERE / "web"
CSP = "default-src 'self'; img-src 'self' data:; style-src 'self'; object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"


def page_file(path):
    """The file in the web folder, or None: outside it, not there, or a name no file can have (too long, or with a zero byte in it)."""
    try:
        f = (WEB / (path.lstrip("/") or "index.html")).resolve()
        return f if f.is_relative_to(WEB) and f.is_file() else None
    except (OSError, ValueError):
        return None


class Bad(Exception):
    def __init__(self, code, text):
        super().__init__(text)
        self.code = code


class Shell:
    def __init__(self, suite):
        self.suite, self.saving = suite, threading.Lock()
        self.first = suite.sandbox or not cfg.exists(suite.home)

    def state(self):
        s = self.suite
        return {"version": __version__, "sandbox": s.sandbox, "demo": s.config["demo"], "first_run": self.first, "apps": [s.view(m) for m in s.modules.values()],
                "cards": setup.view(s.config), "net": dict(net.counts), "file": "config.yaml in your Spark OS folder" if "SPARK_OS_HOME" in os.environ else "~/.spark-os/config.yaml"}

    def doctor(self):
        out = doctor.check(self.suite.config["ai"]["url"], str(self.suite.home))
        return {**out, "suggest": setup.suggestions(out["engines"])}

    def app(self, body):
        s = self.suite
        m, do = s.modules.get(str(body.get("id"))), body.get("do")
        if not m or do not in ("install", "start", "stop"):
            raise Bad(400, "unknown app or action")
        if do == "install":
            if m.info["status"] != "live":
                raise Problem("%s isn't out yet." % m.name)
            threading.Thread(target=self._install, args=(m,), daemon=True).start()
        elif do == "start":
            s.start(m)
        else:
            s.stop(m)
        return self.state()

    def _install(self, m):
        try:
            if self.suite.install(m) and self.suite.runs(m):
                self.suite.start(m)
        except Problem as e:
            m.say = str(e)

    def setup(self, body):
        card, values, s = str(body.get("card")), body.get("values"), self.suite
        if card not in setup.BY_ID or not (values is None or isinstance(values, dict)):
            raise Bad(400, "unknown card")
        with self.saving:
            demo = s.config["demo"]                             # --demo is for this run only, so it isn't written down
            config = setup.merge(card, values, cfg.load(s.home))    # from the file, so an edit made by hand meanwhile isn't lost
            cfg.save(config, s.home)
            s.config.clear()
            s.config.update(config, demo=demo)
            self.first = False
        worked, text = setup.test(card, config) if values is not None else (True, "Disconnected.")
        m = s.modules[setup.BY_ID[card]["for"]]
        if m.proc:
            threading.Thread(target=self._restart, args=(m,), daemon=True).start()
        return {**self.state(), "worked": worked, "text": text}

    def _restart(self, m):
        try:
            self.suite.restart(m)
        except Problem as e:
            m.say = str(e)

    def finish(self, _):
        """The first-run guide is done: keep the settings file, so it doesn't open again."""
        with self.saving:
            if not cfg.exists(self.suite.home):
                cfg.save(cfg.load(self.suite.home), self.suite.home)
            self.first = False
        return self.state()


def handler(shell):
    gets = {"/api/state": shell.state, "/api/doctor": shell.doctor}
    posts = {"/api/app": shell.app, "/api/setup": shell.setup, "/api/finish": shell.finish}

    class Handler(BaseHTTPRequestHandler):
        protocol_version, server_version, sys_version, timeout = "HTTP/1.1", "SparkOS", "", 60

        def log_message(self, *_):
            pass

        def send(self, code, body, mime="application/json"):
            if not isinstance(body, bytes):
                body = json.dumps(body, ensure_ascii=False).encode()
            self.send_response(code)
            for k, v in (("Content-Type", mime), ("Content-Length", str(len(body))), ("Content-Security-Policy", CSP), ("X-Content-Type-Options", "nosniff"),
                         ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")):
                self.send_header(k, v)
            if code >= 400:
                self.close_connection = True
                self.send_header("Connection", "close")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def run(self, table):
            host = (self.headers.get("Host") or "").lower()
            if (host if host.endswith("]") else host.rsplit(":", 1)[0]) not in ("localhost", "127.0.0.1", "[::1]"):
                return self.send(403, {"error": "Open it as http://localhost"})
            try:
                path = urllib.parse.urlsplit(self.path).path
            except ValueError:
                return self.send(400, {"error": "bad address"})
            try:
                if self.command == "POST":
                    size = self.headers.get("Content-Length", "")
                    raw = self.rfile.read(int(size)) if size.isdigit() and int(size) <= 1_000_000 else b""       # read it even if the answer is no: hanging up on unread bytes can lose the answer
                    if self.headers.get("X-Spark") != "1":
                        raise Bad(403, "missing X-Spark header")
                    if not size.isdigit() or int(size) > 100_000:
                        raise Bad(413, "too big, or no length")
                    try:
                        body = json.loads(raw or b"{}")
                    except (ValueError, RecursionError):
                        raise Bad(400, "not JSON") from None
                    if not isinstance(body, dict):
                        raise Bad(400, "expected a JSON object")
                    if path not in table:
                        raise Bad(404, "not found")
                    return self.send(200, table[path](body))
                if path in table:
                    return self.send(200, table[path]())
                f = page_file(path)
                if not f:
                    raise Bad(404, "not found")
                kind = {".js": "text/javascript", ".html": "text/html; charset=utf-8", ".svg": "image/svg+xml"}.get(f.suffix) or mimetypes.guess_type(f.name)[0] or "application/octet-stream"
                return self.send(200, f.read_bytes(), kind)
            except Bad as e:
                return self.send(e.code, {"error": str(e)})
            except (Problem, ValueError, cfg.ConfigError) as e:         # something the person can fix
                return self.send(409, {"error": str(e)})
            except (BrokenPipeError, ConnectionResetError):
                raise
            except Exception as e:
                print("error in %s: %r" % (path, e), file=sys.stderr, flush=True)
                return self.send(500, {"error": "Something went wrong inside Spark OS (%s)." % type(e).__name__})

        def safely(self, table):
            try:
                self.run(table)
            except (BrokenPipeError, ConnectionResetError, TimeoutError):
                self.close_connection = True

        def do_GET(self):
            self.safely(gets)

        do_HEAD = do_GET

        def do_POST(self):
            self.safely(posts)

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):       # a cut line is everyday business, not worth a page of text
            super().handle_error(request, client_address)


def listen(suite, port, verb="up"):
    """The page's server, or one plain sentence when the port is taken."""
    me = "python3 -m spark_os" if Path(sys.argv[0]).name == "__main__.py" else "spark-os"      # the command may not be installed yet
    if port and net.port_taken(port):
        raise Problem("Port %d is taken by another program. Try: %s %s --port %d" % (port, me, verb, net.free_port(port)))
    try:
        return Server(("127.0.0.1", port), handler(Shell(suite)))
    except OSError as e:
        raise Problem("Can't use port %d (%s). Try: %s %s --port %d" % (port, e.strerror, me, verb, net.free_port(port))) from None
