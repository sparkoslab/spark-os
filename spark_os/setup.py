"""The setup cards: what each one asks, how it is checked, and how an app gets the answers."""
import copy
import glob
import ipaddress
import json
import os
import re

from spark_os import config as cfg
from spark_os import doctor, net

CARDS = [
    {"id": "ai", "name": "AI model", "for": "spark-auto", "about": "Your own model server: Ollama, LM Studio, llama.cpp or vLLM. Leave it empty and Auto looks for one on this computer.",
     "fields": [{"key": "url", "label": "Address", "hint": "http://localhost:11434"}, {"key": "model", "label": "Model (optional)", "hint": "the first one, if empty"}]},
    {"id": "printer", "name": "3D printer", "for": "spark-printer", "about": "A Bambu Lab printer. On its screen turn on LAN Only, then Developer Mode. The address, serial number and access code are there too.",
     "fields": [{"key": "host", "label": "Address on your network", "hint": "192.168.1.50"}, {"key": "serial", "label": "Serial number", "hint": ""}, {"key": "access_code", "label": "Access code", "hint": ""}]},
    {"id": "cams", "name": "Cameras", "for": "spark-security-cams", "about": "Your Frigate server. No Frigate? Cams can also show cameras by address: its own guide shows how.",
     "fields": [{"key": "frigate_url", "label": "Frigate address", "hint": "http://192.168.1.50:5000"}]},
    {"id": "orders", "name": "Mailbox", "for": "spark-orders", "about": "The mailbox your order emails go to. Use an app password from your email service, not your normal one. It is opened read-only.",
     "fields": [{"key": "server", "label": "Mail server (IMAP)", "hint": "imap.gmail.com"}, {"key": "user", "label": "Email address", "hint": "you@example.com"}, {"key": "password", "label": "App password", "hint": ""}]},
    {"id": "car", "name": "Car scanner", "for": "spark-auto", "about": "Bluetooth LE scanners pair in the browser, inside Auto: leave this empty. Only a USB scanner goes here.",
     "fields": [{"key": "serial_port", "label": "USB port", "hint": "/dev/ttyUSB0"}]},
    {"id": "home", "name": "Lights and plugs", "for": "spark-home", "about": "Smart bulbs, plugs and climate.", "fields": []},
]
BY_ID = {c["id"]: c for c in CARDS}
NEEDED = {"ai": ["url"], "printer": ["host", "serial", "access_code"], "cams": ["frigate_url"], "orders": ["server", "user"], "car": ["serial_port"]}


def done(card, config):
    """Whether this card has everything it needs."""
    have = config.get(card) or {}
    return card in NEEDED and all(have.get(k) for k in NEEDED[card]) and (card != "orders" or bool(have.get("password") or have.get("password_env")))


def view(config):
    """The cards for the page. Secrets never leave the file: the page only learns that there is one."""
    out = []
    for c in CARDS:
        have = config.get(c["id"]) or {}
        fields = [{**f, "secret": (c["id"], f["key"]) in cfg.SECRET, "value": "" if (c["id"], f["key"]) in cfg.SECRET else have.get(f["key"], ""), "saved": bool(have.get(f["key"]))} for f in c["fields"]]
        out.append({**c, "fields": fields, "done": done(c["id"], config)})
    return out


def _at_home(host):
    try:
        net.addresses(host, 80)
    except net.NotLocal:
        raise
    except (OSError, UnicodeError):
        raise ValueError("Can't find %s on your network." % host) from None


def merge(card, values, config):
    """A new config with this card's answers in it. Raises ValueError with a sentence for the person. values None empties the card."""
    if card not in NEEDED:
        raise ValueError("There is nothing to set up here yet.")
    out = copy.deepcopy(config)
    if values is None:
        out[card] = copy.deepcopy(cfg.DEFAULTS[card])
        return out
    mine = out[card]
    for f in BY_ID[card]["fields"]:
        v = values.get(f["key"], "")
        if not isinstance(v, str) or len(v) > 500 or re.search(r"[\x00-\x1f\x7f]", v):
            raise ValueError("%s doesn't look right." % f["label"])
        v = v.strip()
        if not v and (card, f["key"]) in cfg.SECRET:
            continue                                                # an empty password box means: keep the one you have
        mine[f["key"]] = v
    missing = [f["label"].split(" (")[0].lower() for f in BY_ID[card]["fields"] if f["key"] in NEEDED[card] and not mine[f["key"]]]
    if card == "orders" and not (mine["password"] or mine["password_env"]):
        missing.append("app password")
    if missing:
        raise ValueError("Still missing: %s." % ", ".join(missing))
    if card == "ai":
        scheme, host, port, path = net.split(mine["url"])
        _at_home(host)
        path = path if path.endswith("/v1") else path + "/v1"
        mine["url"] = "%s://%s:%d%s" % (scheme, "[%s]" % host if ":" in host else host, port, path)
    elif card == "cams":
        _at_home(net.split(mine["frigate_url"])[1])
    elif card == "printer":
        if not re.fullmatch(r"[A-Za-z0-9.-]+", mine["host"]):
            raise ValueError("The address is just numbers and dots, like 192.168.1.50")
        if not re.fullmatch(r"[A-Za-z0-9]+", mine["serial"]) or not re.fullmatch(r"[A-Za-z0-9]+", mine["access_code"]):
            raise ValueError("The serial number and access code are only letters and digits.")
        try:
            ipaddress.ip_address(mine["host"])
        except ValueError:
            pass
        else:
            _at_home(mine["host"])
    elif card == "orders" and not re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z0-9-]+", mine["server"]):
        raise ValueError("The mail server is a name like imap.gmail.com")
    elif card == "car" and not re.fullmatch(r"/dev/[A-Za-z0-9._/-]+", mine["serial_port"]):
        raise ValueError("A USB port looks like /dev/ttyUSB0")
    return out


def test(card, config):
    """Try the real thing. (worked, a sentence)"""
    c = config[card]
    try:
        if card == "ai":
            e = doctor.engine_at(c["url"])
            if not e:
                return False, "Nothing there answers like an AI engine. Is it running?"
            if c["model"] and c["model"] not in e["models"]:
                return False, "%s answers, but it has no model called %s." % (e["name"], c["model"])
            return bool(e["models"]), "%s answers with %d model%s." % (e["name"], len(e["models"]), "" if len(e["models"]) == 1 else "s") if e["models"] else "%s answers, but it has no model yet." % e["name"]
        if card == "printer":
            net.connect(c["host"], 8883, 3).close()
            return True, "Something answers on the printer's port. Open Printer to see if the serial number and code are right."
        if card == "cams":
            status, body = net.get(c["frigate_url"].rstrip("/") + "/api/version", 3)
            if status in (401, 403):
                return False, "It wants a login. Add username and password in the Cams app's own config.json, or use port 5000."
            text = body[:40].decode("utf-8", "replace").strip()
            return (True, "Frigate %s answers." % text) if status == 200 and re.match(r"\d+\.\d+", text) else (False, "Something answers, but it isn't Frigate.")
        if card == "orders":
            return True, "Saved. Spark OS doesn't sign in itself: Orders does, and says so if the password is wrong."
        if card == "car":
            return (True, "The scanner is plugged in.") if os.path.exists(c["serial_port"]) else (False, "Nothing is plugged in at %s." % c["serial_port"])
    except net.NotLocal as e:
        return False, str(e)
    except OSError as e:
        return False, "No answer (%s)." % (e.strerror or e)
    return False, "There is nothing to test here yet."


def suggestions(engines):
    """Things already found on this computer, ready to be picked."""
    ports = sorted(p for pattern in ("/dev/ttyUSB*", "/dev/ttyACM*", "/dev/cu.usbserial*", "/dev/cu.wchusbserial*", "/dev/cu.SLAB*") for p in glob.glob(pattern))
    return {"ai": [{"label": e["name"], "values": {"url": e["url"]}} for e in engines], "car": [{"label": p, "values": {"serial_port": p}} for p in ports]}


def for_app(module, config):
    """(settings for the app's config.json or None, extra environment, extra arguments)"""
    c = config
    if module == "spark-printer" and done("printer", c):
        return {"host": c["printer"]["host"], "serial": c["printer"]["serial"], "access_code": c["printer"]["access_code"], "camera": "auto"}, {}, []
    if module == "spark-security-cams" and done("cams", c):
        return {"frigate": {"url": c["cams"]["frigate_url"]}}, {}, []
    if module == "spark-orders" and done("orders", c):
        o = c["orders"]
        box = {"name": "Mail", "server": o["server"], "user": o["user"]}
        box.update({"password_env": o["password_env"]} if o["password_env"] else {"password": o["password"]})
        return {"mailboxes": [box], "days": 60, "check_minutes": 10}, {}, []
    if module == "spark-auto":
        env = {k: v for k, v in (("SPARK_AUTO_LLM_URL", c["ai"]["url"]), ("SPARK_AUTO_LLM_MODEL", c["ai"]["model"])) if v}
        return None, env, ["--serial", c["car"]["serial_port"]] if done("car", c) else []
    return None, {}, []


def as_json(settings):
    return json.dumps(settings, indent=2, ensure_ascii=False) + "\n"
