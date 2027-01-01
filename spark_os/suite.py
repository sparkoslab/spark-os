"""The apps: where they come from, starting and stopping them, and the watchdog that brings a crashed one back."""
import hashlib
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

from spark_os import config as cfg
from spark_os import net, setup

HERE = Path(__file__).resolve().parent
GRACE, MISSES, TRIES = 30, 5, 5          # seconds an app gets to come up; missed checks in a row before a restart; restarts before giving up


class Problem(Exception):
    """One plain sentence for the person."""


def registry(path=None):
    data = json.loads(Path(path or HERE / "registry.json").read_text(encoding="utf-8"))
    return os.environ.get("SPARK_OS_SOURCE") or data["base"], {m["id"]: m for m in data["modules"]}


def command_of(pid):
    try:
        if Path("/proc/self/cmdline").exists():                       # Linux, also where nobody installed ps
            return Path("/proc/%d/cmdline" % int(pid)).read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
        return subprocess.run(["ps", "-ww", "-p", str(int(pid)), "-o", "command="], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""


class Module:
    def __init__(self, info):
        self.info, self.id, self.name = info, info["id"], info["name"]
        self.lock = threading.RLock()                 # one start, stop or install at a time
        self.proc, self.port, self.wanted, self.state, self.say = None, info.get("port"), False, "", ""
        self.began, self.misses, self.crashes, self.again, self.data, self.line = 0, 0, [], 0, "", ""


class Suite:
    def __init__(self, home=None, config=None, sandbox=False, say=print):
        self.home, self.sandbox, self.say = Path(home or cfg.home()).absolute(), sandbox, say
        self.base, known = registry()
        self.modules = {k: Module(v) for k, v in known.items()}
        self.config = config if config is not None else cfg.load(self.home)
        if sandbox:
            for m in self.modules.values():
                m.port = None                                   # stand-ins take any free port, so they never meet the real apps
        self.ports, self.shell_port, self.closing = {}, 0, threading.Event()       # ports given on the command line, for this run only

    # ---- what is there ----
    def get(self, name):
        for m in self.modules.values():
            if name in (m.id, m.name.lower()) or "spark-" + name == m.id:
                return m
        raise Problem("There is no app called %s. The names are: %s" % (name, ", ".join(self.modules)))

    def dir(self, m):
        return self.home / "apps" / m.id

    def work(self, m):
        return self.dir(m) / m.info.get("dir", "")

    def installed(self, m):
        return (self.dir(m) / (".git" if not self.sandbox else "sandbox")).exists()

    def runs(self, m):
        return m.info["kind"] == "app" and m.info["status"] == "live"

    def state(self, m):
        if m.info["status"] != "live":
            return "upcoming"
        if m.state in ("installing", "starting", "running", "port", "failed"):
            return m.state
        if not self.installed(m):
            return "available"
        return "stopped" if self.runs(m) else "files"

    def view(self, m):
        i, state = m.info, self.state(m)
        return {"id": m.id, "name": m.name, "kind": i["kind"], "about": i["about"], "note": i["note"], "talks_to": i.get("talks_to", ""), "size_mb": i.get("size_mb", 0), "setup": i.get("setup", ""),
                "state": state, "say": m.say, "port": (self.port_for(m) or 0) if self.runs(m) else 0, "url": "http://localhost:%d" % m.port if state in ("running", "starting") else "",
                "data": m.data if state in ("running", "starting") else "", "page": "https://github.com/sparkoslab/" + m.id if i["status"] == "live" else ""}

    # ---- getting them ----
    def _git(self, *args):
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "true"}
        try:
            p = subprocess.run(["git", *args], capture_output=True, text=True, stdin=subprocess.DEVNULL, env=env, timeout=1800)
        except FileNotFoundError:
            raise Problem("git is missing, and it is needed to download apps. `spark-os doctor` says how to get it.") from None
        except subprocess.TimeoutExpired:
            raise Problem("The download took longer than half an hour, so it was stopped.") from None
        if p.returncode:
            last = [x for x in p.stderr.strip().splitlines() if x.strip()]
            raise Problem("git said: %s" % (last[-1].strip() if last else "it failed"))
        return p.stdout.strip()

    def install(self, m, update=False):
        """Download one app. True when something was downloaded."""
        if m.info["status"] != "live":
            raise Problem("%s isn't out yet, so there is nothing to install." % m.name)
        with m.lock:
            there = self.installed(m)
            if there and not update:
                return False
            before, m.state, m.say = m.state, "installing", "Updating" if there else "Downloading about %d MB" % m.info["size_mb"]
            try:
                self._fetch(m, there)
            finally:
                m.state, m.say = before if before != "installing" else "", ""
            return True

    def _fetch(self, m, there):
        target = self.dir(m)
        if self.sandbox:
            time.sleep(1)
            target.mkdir(parents=True, exist_ok=True)
            (target / "sandbox").touch()
            return
        net.count("downloads")
        if there:
            self._git("-C", str(target), "pull", "--ff-only", "--quiet")
            return
        if target.exists():
            raise Problem("%s is in the way: it exists but isn't a download of %s. Move it, then try again." % (target, m.name))
        part = target.with_name(".%s.part" % m.id)
        shutil.rmtree(part, ignore_errors=True)
        part.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._git("clone", "--quiet", "--depth", "1", self.base + m.id, str(part))
            if self.runs(m) and not (part / m.info.get("dir", "") / m.info["entry"]).is_file():
                raise Problem("The download of %s is missing its %s. Try `spark-os install` again later." % (m.name, m.info["entry"]))
            part.rename(target)
        finally:
            shutil.rmtree(part, ignore_errors=True)

    # ---- running them ----
    def port_for(self, m):
        return self.ports.get(m.id) or self.config["ports"].get(m.id) or (m.port if self.sandbox else m.info["port"])

    def _settings(self, m):
        """Hand the app its settings. A config.json you wrote or changed yourself is never touched. -> (whose data it shows, env, args)"""
        settings, env, args = setup.for_app(m.id, self.config)
        flag = [m.info["demo_flag"]] if m.info.get("demo_flag") else []
        made_up = "demo" if flag else ""                          # GPS and Auto have no demo switch: they always come with something to show
        if self.config["demo"]:
            return made_up, {}, flag
        f, stamp = self.work(m) / "config.json", self.home / "state" / (m.id + ".config")
        ours = f.is_file() and stamp.is_file() and hashlib.sha256(f.read_bytes()).hexdigest() == stamp.read_text().strip()
        if f.is_file() and not ours:
            return "yours", env, args
        if settings:
            text = setup.as_json(settings)
            cfg.write_private(f, text)
            cfg.write_private(stamp, hashlib.sha256(text.encode()).hexdigest())
            return "yours", env, args
        if m.info.get("own_setup"):                              # it has a setup page of its own, so it starts as yours
            return "", env, args
        return made_up, env, args + flag

    def start(self, m):
        with m.lock:
            if not self.runs(m):
                raise Problem("%s is something you build, so there is nothing to start. Its guide: %s" % (m.name, self.view(m)["page"]) if m.info["status"] == "live" else "%s isn't out yet." % m.name)
            if not self.installed(m):
                raise Problem("%s isn't installed. Run: spark-os install %s" % (m.name, m.id))
            if m.proc and m.proc.poll() is None:
                return
            m.wanted, m.crashes, m.misses = True, [], 0
            self._launch(m)

    def _launch(self, m):
        others = {o.port for o in self.modules.values() if o is not m and o.proc}      # an app that was just started may not hold its port yet
        m.port, m.again = self.port_for(m) or net.free_port(20000, others), 0
        if m.port in others or net.port_taken(m.port):
            m.state = "port"
            m.say = "Port %d is taken by another program. Try: spark-os up --port %s=%d" % (m.port, m.id, net.free_port(m.port, others))
            raise Problem("%s not started. %s" % (m.name, m.say))
        m.data, extra, args = self._settings(m)
        env = {**os.environ, **extra, "PYTHONUNBUFFERED": "1", "SPARK_OS_FOLDER": str(self.home)}
        if self.sandbox:
            env["PYTHONPATH"] = str(HERE.parent)
            cmd, cwd = [sys.executable, "-m", "spark_os.standin", m.id, "--port", str(m.port)], self.dir(m)
        else:
            venv, cwd = self.dir(m) / ".venv" / "bin" / "python", self.work(m)
            how = ["-m", m.info["package"]] if m.info.get("package") else [str(cwd / m.info["entry"])]
            cmd = [str(venv) if venv.exists() else sys.executable, *how, "--port", str(m.port), *args]
        log = self.home / "logs" / (m.id + ".log")
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size > 1_000_000:
            os.replace(log, log.with_suffix(".old.log"))
        try:
            with open(log, "ab") as out:
                m.proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            m.state, m.say = "failed", "It couldn't be started (%s)." % (e.strerror or e)
            raise Problem("%s: %s" % (m.name, m.say)) from None
        m.line = " ".join(cmd[1:])
        m.began, m.state, m.say = time.time(), "starting", ""
        self.remember()

    def stop(self, m):
        m.wanted = False                                        # first, so the watchdog doesn't bring it back
        with m.lock:
            m.wanted = False
            self._end(m)
            m.state, m.say, m.again = "", "", 0
            self.remember()

    def _end(self, m):
        if m.proc and m.proc.poll() is None:
            m.proc.terminate()
            try:
                m.proc.wait(5)
            except subprocess.TimeoutExpired:
                m.proc.kill()
                m.proc.wait(5)
        m.proc = None

    def restart(self, m):
        with m.lock:
            if m.proc or m.wanted:
                self.stop(m)
                self.start(m)

    def last_words(self, m):
        try:
            lines = (self.home / "logs" / (m.id + ".log")).read_text(encoding="utf-8", errors="replace").strip().splitlines()
            return lines[-1].strip()[:200] if lines else ""
        except OSError:
            return ""

    # ---- the watchdog ----
    def healthy(self, m):
        try:
            return net.get("http://127.0.0.1:%d/" % m.port, 4)[0] == 200
        except OSError:
            return False

    def look(self, m, now=None):
        """One check of one app: note that it is well, or bring it back."""
        now = now or time.time()
        if not m.wanted or not m.lock.acquire(blocking=False):
            return
        try:
            if m.again:
                if now >= m.again:
                    try:
                        self._launch(m)
                    except Problem as e:
                        self.say(str(e))
                        m.wanted = False
                return
            if m.proc is None:
                return
            if m.proc.poll() is not None:
                return self._crashed(m, now, "It stopped by itself")
            if self.healthy(m):
                m.state, m.misses, m.say = "running", 0, ""
                return
            if m.state == "starting" and now - m.began < GRACE:
                return
            m.misses += 1
            if m.misses >= MISSES or m.state == "starting":
                self._end(m)
                self._crashed(m, now, "It stopped answering")
        finally:
            m.lock.release()

    def _crashed(self, m, now, why):
        m.proc, m.misses = None, 0
        m.crashes = [t for t in m.crashes if now - t < 300] + [now]
        words = self.last_words(m)
        if len(m.crashes) > TRIES:
            m.wanted, m.state = False, "failed"
            m.say = "%s %d times in 5 minutes, so it is off now. Its last words: %s" % (why, len(m.crashes), words or "none")
        else:
            wait = 2 ** (len(m.crashes) - 1)
            m.state, m.again, m.say = "starting", now + wait, "%s. Starting it again." % why
        self.say("%s: %s" % (m.name, m.say))
        self.remember()

    def watch(self, every=2.0):
        def loop():
            while not self.closing.wait(every):
                for m in list(self.modules.values()):
                    try:
                        self.look(m)
                    except Exception as e:                       # the watchdog must outlive any one app
                        self.say("%s: %s: %s" % (m.name, type(e).__name__, e))
        t = threading.Thread(target=loop, daemon=True)
        t.start()
        return t

    def close(self):
        self.closing.set()
        for m in self.modules.values():
            m.wanted = False
        for m in self.modules.values():
            if m.proc:
                self.stop(m)
        if not self.sandbox and self.shell_port:
            self.note().unlink(missing_ok=True)

    # ---- the note another terminal reads ----
    def note(self):
        return self.home / "state" / "running.json"

    def remember(self, port=None):
        if self.sandbox:
            return
        if port:
            self.shell_port = port
        cfg.write_private(self.note(), json.dumps({"pid": os.getpid(), "port": self.shell_port,
                                                   "apps": {m.id: [m.proc.pid, m.line] for m in self.modules.values() if m.proc and m.proc.poll() is None}}))

    def other(self):
        """The Spark OS that is already running from this folder: {pid, port}, or None."""
        try:
            n = json.loads(self.note().read_text())
            return n if n["pid"] != os.getpid() and "spark_os" in command_of(n["pid"]) else None
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def sweep(self):
        """Stop apps left behind by a Spark OS that was cut off. Only a process we started, and only while its command line is still the one we gave it."""
        try:
            apps = [(name, int(pid), str(line)) for name, (pid, line) in json.loads(self.note().read_text())["apps"].items()]
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return []
        gone = []
        for name, pid, line in apps:
            if name in self.modules and line and line in command_of(pid):
                os.kill(pid, signal.SIGTERM)
                gone.append(self.modules[name].name)
                for _ in range(50):
                    if line not in command_of(pid):
                        break
                    time.sleep(.1)
        return gone
