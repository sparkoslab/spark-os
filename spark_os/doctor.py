"""`spark-os doctor`: what this computer has, and what that means, in plain words. It looks and asks; it changes nothing."""
import concurrent.futures
import os
import platform
import shutil
import subprocess

from spark_os import net

ENGINES = [(11434, "Ollama"), (8000, "vLLM"), (8080, "llama.cpp"), (1234, "LM Studio")]


def run(*cmd, timeout=6):
    """What a program prints, or None when it isn't there or fails."""
    exe = shutil.which(cmd[0]) or next((d + cmd[0] for d in ("/usr/sbin/", "/usr/bin/") if os.path.exists(d + cmd[0])), None)
    if not exe:
        return None
    try:
        p = subprocess.run([exe, *cmd[1:]], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL)
        return p.stdout.strip() if p.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def memory_gb():
    try:
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2 ** 30)
    except (ValueError, OSError, AttributeError):
        return 0


def system(run=run):
    name, arch = platform.system(), platform.machine()
    if name == "Darwin":
        label = "macOS %s" % (run("sw_vers", "-productVersion") or platform.mac_ver()[0])
        chip = run("sysctl", "-n", "machdep.cpu.brand_string") or arch
    else:
        label, chip = name, arch
        for line in (_read("/etc/os-release") or "").splitlines():
            if line.startswith("PRETTY_NAME="):
                label = line.split("=", 1)[1].strip("\"'")
        for line in (_read("/proc/cpuinfo") or "").splitlines():
            if line.startswith("model name"):
                chip = line.split(":", 1)[1].strip()
                break
    return {"os": name, "label": label, "arch": arch, "chip": chip, "cores": os.cpu_count() or 1, "memory_gb": memory_gb()}


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return None


def gpu(sys_info, run=run):
    if sys_info["os"] == "Darwin" and sys_info["arch"] == "arm64":
        return {"kind": "apple", "name": sys_info["chip"], "count": 1, "memory_gb": sys_info["memory_gb"], "shared": True}
    out = run("nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits")
    cards = [[p.strip() for p in line.rsplit(",", 1)] for line in (out or "").splitlines() if "," in line]
    if cards:
        sizes = [int(m) for _, m in cards if m.isdigit()]
        shared = not sizes                                      # chips that share memory with the processor report [N/A]
        return {"kind": "nvidia", "name": cards[0][0], "count": len(cards), "memory_gb": sys_info["memory_gb"] if shared else round(sum(sizes) / 1024), "shared": shared}
    return {"kind": "cpu", "name": "", "count": 0, "memory_gb": 0, "shared": False}


def engine_at(url, name="", get=net.get_json, timeout=1.5):
    """An AI engine at this address: its name, its /v1 address and its models. None when nothing answers like one."""
    scheme, host, port, path = net.split(url)
    base = "%s://%s:%d" % (scheme, "[%s]" % host if ":" in host else host, port)

    def ask(where):
        try:
            got = get(base + where, timeout)
        except net.NotLocal:
            raise
        except OSError:
            return None
        return got if isinstance(got, dict) else None

    prefix = path if path.endswith("/v1") else path + "/v1"
    got = ask(prefix + "/models")
    if not got or not isinstance(got.get("data"), list):
        return None
    rows = [m for m in got["data"] if isinstance(m, dict) and m.get("id")]
    owner = str(rows[0].get("owned_by", "")).lower() if rows else ""
    name = {"vllm": "vLLM", "llamacpp": "llama.cpp", "library": "Ollama"}.get(owner) or name or dict(ENGINES).get(port) or "AI engine"
    return {"name": name, "url": base + prefix, "models": [str(m["id"]) for m in rows]}


def engines(get=net.get_json, extra=""):
    """Every engine that answers on its usual port on this computer, and the one in your settings."""
    asks = [("http://localhost:%d" % p, n) for p, n in ENGINES]
    if extra:
        asks.insert(0, (extra, ""))

    def ask(a):
        try:
            return engine_at(*a, get=get)
        except ValueError:
            return None

    with concurrent.futures.ThreadPoolExecutor(len(asks)) as pool:
        found = [e for e in pool.map(ask, asks) if e]
    return list({e["url"]: e for e in found}.values())


def git_ready(run=run):
    where = shutil.which("git")
    if where == "/usr/bin/git" and platform.system() == "Darwin":        # on a fresh Mac this is only a stub that opens an install window
        return bool(run("xcode-select", "-p"))
    return bool(where)


def docker(run=run):
    if not shutil.which("docker"):
        return "missing"
    return "running" if run("docker", "info", "--format", "{{.ServerVersion}}") else "stopped"


def check(ai_url="", home=None, run=run, get=net.get_json):
    """Everything at once. `items` are lines to show: ok, note (works, could be better) or need (has to be fixed)."""
    s = system(run)
    g, found, dock = gpu(s, run), engines(get, ai_url), docker(run)
    git, ffmpeg = git_ready(run), bool(shutil.which("ffmpeg"))
    where = home or os.path.expanduser("~")
    while not os.path.exists(where):
        where = os.path.dirname(where)
    free = shutil.disk_usage(where).free // 10 ** 9
    items = []

    def add(key, label, state, text):
        items.append({"id": key, "label": label, "state": state, "text": text})

    known = s["os"] in ("Darwin", "Linux")
    add("system", "System", "ok" if known else "note", "%s on %s" % (s["label"], s["arch"]) + ("" if known else ". Only macOS and Linux are supported."))
    add("memory", "Processor and memory", "ok" if s["memory_gb"] >= 8 or not s["memory_gb"] else "note",
        "%s, %d cores, %s GB of memory" % (s["chip"], s["cores"], s["memory_gb"] or "unknown") + (". The apps will run; AI models need more." if 0 < s["memory_gb"] < 8 else ""))
    if g["kind"] == "apple":
        add("gpu", "Graphics", "ok", "Apple Silicon. It shares the %d GB of memory, so AI models run on it well." % g["memory_gb"])
    elif g["kind"] == "nvidia":
        add("gpu", "Graphics", "ok", "%s%s, %d GB%s. Good for AI models." % ("%d x " % g["count"] if g["count"] > 1 else "", g["name"], g["memory_gb"], " shared with the system" if g["shared"] else ""))
    else:
        add("gpu", "Graphics", "note", "No Apple Silicon or NVIDIA card found. Every app runs, but AI models will be slow.")
    add("python", "Python", "ok", platform.python_version())
    add("git", "git", "ok" if git else "need", "Ready" if git else "Missing, and needed to download apps. " + ("Run: xcode-select --install" if s["os"] == "Darwin" else "Install the `git` package."))
    add("disk", "Free space", "ok" if free >= 1 else "need", "%d GB. All the apps together take about 0.2 GB." % free)
    if found:
        for e in found:
            n = len(e["models"])
            add("ai", "AI engine", "ok" if n else "note", "%s at %s, %s" % (e["name"], e["url"], "%d model%s (%s)" % (n, "" if n == 1 else "s", e["models"][0]) if n else "but it has no model yet"))
    else:
        add("ai", "AI engine", "note", "None is running here. Optional: only the repair chat in Auto uses one. Ollama is the easiest to start with.")
    add("docker", "Docker", "ok" if dock == "running" else "note",
        {"running": "Running", "stopped": "Installed, but not running. Only Frigate (camera alerts) needs it.", "missing": "Not installed. Only Frigate (camera alerts) needs it."}[dock])
    add("ffmpeg", "ffmpeg", "ok" if ffmpeg else "note", "Ready" if ffmpeg else "Not installed. Some cameras and printers send video that needs it.")
    needs = [i["label"] for i in items if i["state"] == "need"]
    return {"ready": not needs, "summary": "Ready for Spark OS." if not needs else "Almost: fix %s first." % " and ".join(needs), "system": s, "gpu": g, "engines": found, "items": items}

