"""The `spark-os` command."""
import argparse
import getpass
import json
import os
import shutil
import signal
import sys
import tempfile
import threading
import time

from spark_os import __version__, doctor, net, setup, shell
from spark_os import config as cfg
from spark_os.suite import Problem, Suite, command_of

COLOR = {"ok": "32", "note": "33", "need": "31", "dim": "2", "b": "1"}
WORDS = {"upcoming": "not out yet", "available": "not installed", "stopped": "installed, not running", "files": "downloaded", "installing": "installing", "starting": "starting",
         "running": "running", "port": "port is taken", "failed": "keeps stopping"}
MARK = {"running": "ok", "files": "ok", "starting": "note", "installing": "note", "port": "need", "failed": "need"}


def say(text=""):
    print(text, flush=True)


def paint(kind, text):
    return "\033[%sm%s\033[0m" % (COLOR[kind], text) if sys.stdout.isatty() and not os.environ.get("NO_COLOR") else text


# ---- doctor, init ----
def cmd_doctor(a):
    try:
        url = cfg.load()["ai"]["url"]
    except cfg.ConfigError as e:
        url = ""
        if not a.json:
            say(paint("need", "Your settings can't be read: %s" % e))
    r = doctor.check(url, str(cfg.home()))
    if a.json:
        say(json.dumps(r, indent=2))
    else:
        for i in r["items"]:
            say("%s  %s %s" % (paint(i["state"], {"ok": " ok ", "note": "note", "need": "FIX "}[i["state"]]), i["label"].ljust(21), i["text"]))
        say("\n" + paint("b", r["summary"]))
    return 0 if r["ready"] else 1


def ask(label, hint="", secret=False):
    text = "  %s%s: " % (label, " (e.g. %s)" % hint if hint else "")
    return (getpass.getpass(text) if secret else input(text)).strip()


def cmd_init(a):
    f = cfg.path()
    if f.exists() and not a.force:
        say("You already have settings at %s. They were not touched. To start over: spark-os init --force" % f)
        return 0
    config = json.loads(json.dumps(cfg.DEFAULTS))
    config["demo"] = a.demo
    if not a.defaults and not a.demo:
        if not sys.stdin.isatty():
            raise Problem("There is no keyboard here to answer questions. Use: spark-os init --defaults")
        say("Press Enter to skip anything. You can change it all later on the Setup page.\n")
        found = setup.suggestions(doctor.engines())["ai"]
        for card in setup.CARDS:
            if not card["fields"]:
                continue
            say(paint("b", card["name"]) + "  " + card["about"])
            if card["id"] == "ai" and found:
                say("  Found on this computer: %s at %s" % (found[0]["label"], found[0]["values"]["url"]))
            while True:
                values = {}
                for field in card["fields"]:
                    values[field["key"]] = ask(field["label"], field["hint"], (card["id"], field["key"]) in cfg.SECRET)
                    if not values[field["key"]] and field is card["fields"][0]:
                        break
                if not values[card["fields"][0]["key"]]:
                    break
                try:
                    config = setup.merge(card["id"], values, config)
                    say("  " + setup.test(card["id"], config)[1])
                    break
                except ValueError as e:
                    say("  " + str(e) + " Try again, or press Enter to skip.")
            say()
    if f.exists():
        kept = f.with_name("config.%s.yaml" % time.strftime("%Y%m%d-%H%M%S"))
        cfg.write_private(kept, f.read_text(encoding="utf-8", errors="replace"))
        say("Your old settings are kept at %s" % kept)
    cfg.save(config)
    say("Settings written to %s" % f)
    return 0


# ---- install ----
def cmd_install(a):
    s = Suite(say=say)
    everything = a.module == ["all"]
    chosen = [m for m in s.modules.values() if m.info["status"] == "live"] if everything else [s.get(n) for n in a.module]
    failed = 0
    for m in chosen:
        try:
            if m.info["status"] == "live" and not s.installed(m):
                say("Downloading %s (about %d MB)" % (m.name, m.info["size_mb"]))
            new = s.install(m, a.update)
            extra = "" if s.runs(m) else " The files and guide are in %s" % s.dir(m)
            say("%s  %s %s.%s" % (paint("ok", " ok "), m.name, "is up to date" if new and a.update else "installed" if new else "was already installed", extra))
        except Problem as e:
            failed += 1
            say("%s  %s" % (paint("need", "FAIL"), e if str(e).startswith(m.name) else "%s: %s" % (m.name, e)))
    if everything:
        later = [m.name for m in s.modules.values() if m.info["status"] != "live"]
        if later:
            say("Not out yet: %s." % ", ".join(later))
    if not failed:
        say("Next: spark-os up" + ("" if cfg.exists() else " --demo"))
    return 1 if failed else 0


# ---- up, serve, down, status ----
def port_value(text):
    name, _, number = text.rpartition("=")
    if not number.isdigit() or not 1 <= int(number) <= 65535:
        raise argparse.ArgumentTypeError("use --port 18330 for the Spark OS page, or --port spark-printer=18331 for one app")
    return name, int(number)


def run(suite, port, start, verb):
    """Serve the page, start `start`, watch everything, until Ctrl-C or `spark-os down`."""
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, lambda *_: stop.set())
    server = shell.listen(suite, port, verb)
    port = server.server_address[1]
    suite.remember(port)                                         # before anything runs: a folder that can't be written ends here, in one line
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for m in start:
            if stop.is_set():
                break
            try:
                suite.start(m)
                say("%s  %s on http://localhost:%d" % (paint("ok", "start"), m.name.ljust(8), m.port))
            except Problem as e:
                say("%s  %s" % (paint("need", "skip "), e))
        suite.watch()
        say("\nSpark OS is running. Open " + paint("b", "http://localhost:%d" % port))
        say("Ctrl-C stops it and every app.")
        stop.wait()
    finally:
        say("\nStopping.")
        suite.close()
        server.shutdown()
        server.server_close()
    return 0


def cmd_up(a, autostart=True):
    s = Suite(say=say)
    if a.demo:
        s.config["demo"] = True
    page = s.config["shell"]["port"]
    for name, number in a.port:
        if name:
            s.ports[s.get(name).id] = number
        else:
            page = number
    other = s.other()
    if other:
        raise Problem("Spark OS is already running: http://localhost:%d  To stop it: spark-os down" % other["port"])
    left = s.sweep()
    if left:
        say("Stopped what was left from last time: %s." % ", ".join(left))
    apps = [m for m in s.modules.values() if s.runs(m) and s.installed(m)]
    if autostart and not apps:
        say("No apps yet. Get them on the page, or with: spark-os install all\n")
    return run(s, page, [m for m in apps if not s.config["skip"].get(m.id)] if autostart else [], "up" if autostart else "serve")


def cmd_serve(a):
    if not a.demo:
        return cmd_up(a, autostart=False)
    folder = tempfile.mkdtemp(prefix="spark-os-demo-")
    try:
        s = Suite(home=folder, config=json.loads(json.dumps({**cfg.DEFAULTS, "demo": True})), sandbox=True, say=say)
        page = cfg.DEFAULTS["shell"]["port"]
        for name, number in a.port:
            if name:
                s.ports[s.get(name).id] = number
            else:
                page = number
        apps = [m for m in s.modules.values() if s.runs(m)]
        for m in apps[:-1]:                                      # the last one is left for you to install
            s.dir(m).mkdir(parents=True)
            (s.dir(m) / "sandbox").touch()
        say("This is a demo: the apps are stand-ins, nothing is downloaded, and it is all gone when you stop it.\n")
        return run(s, page, apps[:-1], "serve --demo")
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def cmd_down(_):
    s = Suite(say=say)
    other = s.other()
    if other:
        os.kill(other["pid"], signal.SIGTERM)
        for _ in range(300):
            if "spark_os" not in command_of(other["pid"]):
                break
            time.sleep(.1)
        else:
            raise Problem("It is still stopping. Look again with: spark-os status")
    left = s.sweep()
    say("Stopped." if other or left else "Spark OS wasn't running.")
    return 0


def cmd_status(a):
    s = Suite(say=say)
    other, live = s.other(), None
    if other:
        try:
            live = net.get_json("http://127.0.0.1:%d/api/state" % other["port"], 5)
        except OSError:
            pass
    apps = live["apps"] if live else [s.view(m) for m in s.modules.values()]
    if a.json:
        say(json.dumps({"running": bool(live), "port": other["port"] if other else 0, "apps": apps}, indent=2))
        return 0
    say(paint("b", "Spark OS is running: http://localhost:%d" % other["port"]) if live else "Spark OS has started but its page doesn't answer." if other else "Spark OS is not running. Start it with: spark-os up")
    say()
    for m in apps:
        say("  %s %s %s" % (m["name"].ljust(13), paint(MARK.get(m["state"], "dim"), WORDS[m["state"]].ljust(23)), "  ".join(x for x in (m["url"], "made-up data" if m["data"] == "demo" else "", m["say"]) if x)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="spark-os", description="One command and one page for every Spark OS Lab app, on your own computer.")
    p.add_argument("--version", action="version", version="Spark OS " + __version__)
    sub = p.add_subparsers(dest="cmd", metavar="COMMAND")

    def add(name, fn, text):
        c = sub.add_parser(name, help=text, description=text)
        c.set_defaults(fn=fn)
        return c

    add("doctor", cmd_doctor, "check this computer and say what is missing").add_argument("--json", action="store_true")
    c = add("init", cmd_init, "make your settings file")
    c.add_argument("--defaults", action="store_true", help="ask nothing")
    c.add_argument("--demo", action="store_true", help="ask nothing, and have every app show made-up data")
    c.add_argument("--force", action="store_true", help="start over; the old file is kept beside it")
    c = add("install", cmd_install, "download one app, several, or all")
    c.add_argument("module", nargs="+", metavar="APP", help="spark-printer, spark-gps ... or all")
    c.add_argument("--update", action="store_true", help="also bring installed ones up to date")
    for name, fn, text in (("up", cmd_up, "start the page and every installed app"), ("serve", cmd_serve, "start only the page; --demo needs nothing installed")):
        c = add(name, fn, text)
        c.add_argument("--demo", action="store_true", help="real apps with made-up data" if name == "up" else "stand-in apps, nothing downloaded, nothing kept")
        c.add_argument("--port", type=port_value, action="append", default=[], metavar="[APP=]PORT", help="another port for the page, or for one app")
    add("down", cmd_down, "stop Spark OS and every app")
    add("status", cmd_status, "what is installed and what is running").add_argument("--json", action="store_true")
    a = p.parse_args(argv)
    if not a.cmd:
        p.print_help()
        return 0
    try:
        return a.fn(a)
    except (Problem, cfg.ConfigError) as e:
        print(e, file=sys.stderr, flush=True)
        return 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Nothing more was changed.", file=sys.stderr)
        return 130
    except OSError as e:
        print("Spark OS can't use %s (%s)." % (e.filename or "a file or port", e.strerror or e), file=sys.stderr)
        return 1
