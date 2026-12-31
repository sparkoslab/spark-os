"""Your settings: ~/.spark-os/config.yaml (set SPARK_OS_HOME to keep them somewhere else).

The file is plain YAML, limited to what settings need: names, values and one level of nesting. Reading it takes no extra package."""
import copy
import json
import os
import re
from pathlib import Path

DEFAULTS = {
    "version": 1,
    "demo": False,
    "shell": {"port": 8330},
    "ai": {"url": "", "model": ""},
    "printer": {"host": "", "serial": "", "access_code": ""},
    "cams": {"frigate_url": ""},
    "orders": {"server": "", "user": "", "password": "", "password_env": ""},
    "car": {"serial_port": ""},
    "ports": {},
    "skip": {},
}
SECRET = {("printer", "access_code"), ("orders", "password")}
NOTES = {
    "demo": "true starts every app with made-up data",
    "ai": "your own model server, e.g. http://localhost:11434/v1 (empty: apps look on this computer by themselves)",
    "printer": "Bambu Lab printer in LAN Only mode: all three are on its screen",
    "cams": "your Frigate server, e.g. http://192.168.1.50:5000",
    "orders": "one mailbox, with an app password. Rather not keep it here? Put its environment variable's name in password_env",
    "car": "a USB scanner, e.g. /dev/ttyUSB0 (Bluetooth scanners need nothing here)",
    "ports": "a different port for an app, e.g. spark-printer: 18331",
    "skip": "apps `spark-os up` should not start, e.g. spark-gps: true",
}


class ConfigError(Exception):
    pass


def home():
    return Path(os.environ.get("SPARK_OS_HOME") or Path.home() / ".spark-os").expanduser().absolute()


def _scalar(text, where):
    text = text.strip()
    if text[:1] == '"':
        try:
            value, end = json.JSONDecoder().raw_decode(text)
        except ValueError:
            raise ConfigError("%s: the quotes don't match up" % where) from None
        rest = text[end:].strip()
    elif text[:1] == "'":
        m = re.match(r"'((?:[^']|'')*)'", text)
        if not m:
            raise ConfigError("%s: the quotes don't match up" % where)
        value, rest = m.group(1).replace("''", "'"), text[m.end():].strip()
    else:
        value, rest = re.split(r"(?:^|\s)#", text, maxsplit=1)[0].strip(), ""
        if value[:1] in ("[", "&", "*", "|", ">", "!") or (value[:1] == "{" and value != "{}"):
            raise ConfigError("%s: put a value that starts with %s in quotes" % (where, value[0]))
        return {} if value == "{}" else "" if value in ("null", "~") else value
    if rest and not rest.startswith("#"):
        raise ConfigError("%s: there is something after the closing quote" % where)
    return value


def parse(text):
    """The file as nested dicts. Every value is text (or a dict); `fit` turns them into numbers and yes/no."""
    out, group, step = {}, None, None
    for n, line in enumerate(text.replace("\r\n", "\n").lstrip("\ufeff").split("\n"), 1):
        where = "line %d" % n
        if not line.strip() or line.lstrip().startswith("#") or line.rstrip() == "---":
            continue
        indent = line[:len(line) - len(line.lstrip())]
        if "\t" in indent:
            raise ConfigError("%s: use spaces, not tabs" % where)
        m = re.match(r"""\s*("[^"]+"|'[^']+'|[A-Za-z0-9_.-]+)\s*:(?:\s+(.*)|$)""", line)
        if not m or line.lstrip().startswith("- "):
            raise ConfigError("%s: expected `name: value`" % where)
        key, value = m.group(1).strip("\"'"), _scalar(m.group(2) or "", where)
        if not indent:
            target, step = out, None
            group = None
            if not (m.group(2) or "").split("#")[0].strip():
                group = key
                value = {}
        else:
            if group is None or (step is not None and len(indent) != step):
                raise ConfigError("%s: check the spaces at the start of this line" % where)
            step, target = len(indent), out[group]
        if key in target:
            raise ConfigError("%s: %s is in there twice" % (where, key))
        target[key] = value
    return out


def fit(raw):
    """Defaults plus what the file says, each value in the right type."""
    def one(value, like, name):
        if isinstance(like, bool):
            if str(value).lower() in ("true", "yes", "on"):
                return True
            if str(value).lower() in ("false", "no", "off", ""):
                return False
            raise ConfigError("%s should be true or false" % name)
        if isinstance(like, int):
            try:
                return int(str(value) or like)
            except ValueError:
                raise ConfigError("%s should be a number" % name) from None
        if isinstance(value, dict):
            raise ConfigError("%s should be a single value" % name)
        return str(value)

    out = copy.deepcopy(DEFAULTS)
    for key, value in raw.items():
        like = DEFAULTS.get(key)
        if like is None:
            out[key] = value                        # something newer or your own: kept as it is
        elif not isinstance(like, dict):
            out[key] = like if value == {} else one(value, like, key)
        elif not isinstance(value, dict):
            raise ConfigError("%s needs its settings on the lines below it" % key)
        else:
            for k, v in value.items():
                kind = 0 if key == "ports" else False if key == "skip" else like.get(k, "")
                out[key][k] = one(v, kind, "%s.%s" % (key, k))
    for name, port in [("shell.port", out["shell"]["port"]), *(("ports." + k, v) for k, v in out["ports"].items())]:
        if not 1 <= port <= 65535:
            raise ConfigError("%s should be a number from 1 to 65535" % name)
    return out


def dump(config):
    def text(v):
        return ("true" if v else "false") if isinstance(v, bool) else str(v) if isinstance(v, int) else json.dumps(v, ensure_ascii=False)

    lines = ["# Spark OS settings. Change them here or on the Setup page. This file can hold passwords: don't share it.", ""]
    for key, value in config.items():
        if key in NOTES:
            lines += ["", "# " + NOTES[key]]
        if isinstance(value, dict):
            lines.append("%s:%s" % (key, "" if value else " {}"))
            lines += ["  %s: %s" % (k, text(v)) for k, v in value.items()]
        else:
            lines.append("%s: %s" % (key, text(value)))
    return "\n".join(lines) + "\n"


def write_private(path, text):
    """Replace a file in one step, readable by you only from its first moment."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".new")
    tmp.unlink(missing_ok=True)
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def path(where=None):
    return (where or home()) / "config.yaml"


def exists(where=None):
    return path(where).is_file()


def load(where=None):
    f = path(where)
    try:
        return fit(parse(f.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return copy.deepcopy(DEFAULTS)
    except ConfigError as e:
        raise ConfigError("%s, %s" % (f, e)) from None
    except (OSError, UnicodeDecodeError) as e:
        raise ConfigError("Can't read %s (%s)" % (f, getattr(e, "strerror", None) or "not a text file")) from None


def save(config, where=None):
    """Write the settings. The version before stays beside it as config.previous.yaml."""
    f = path(where)
    f.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(f.parent, 0o700)
    if f.is_file():
        write_private(f.with_name("config.previous.yaml"), f.read_text(encoding="utf-8"))
    write_private(f, dump(config))
    return f
