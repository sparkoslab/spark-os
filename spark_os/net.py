"""Every connection Spark OS itself makes goes through here, and only to this computer or your home network.

A name is looked up once, every address behind it has to be a private one, and the connection goes to exactly that address.
Redirects and proxies are ignored. The one thing that reaches the internet is `git`, when you install or update an app."""
import http.client
import ipaddress
import json
import socket
import ssl
import threading
import urllib.parse

LIMIT = 2_000_000
counts = {"home": 0, "refused": 0, "downloads": 0}
_lock = threading.Lock()


class NotLocal(ValueError):
    pass


def count(what):
    with _lock:
        counts[what] += 1


def addresses(host, port):
    """Where this name leads, if that is inside the home. Raises NotLocal for an internet address, OSError for an unknown name."""
    out = []
    for family, _, _, _, where in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM):
        ip = ipaddress.ip_address(where[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_global or ip.is_multicast or ip.is_unspecified:
            count("refused")
            raise NotLocal("%s is an internet address. Spark OS only talks to this computer and your home network." % host)
        out.append(where)
    return out


def connect(host, port, timeout=2.0):
    error = OSError("no address")
    for where in addresses(host, port):
        count("home")
        try:
            return socket.create_connection(where[:2], timeout)
        except OSError as e:
            error = e
    raise error


def split(url):
    """http(s)://host[:port][/path] -> parts, or ValueError in plain words."""
    u = urllib.parse.urlsplit(url.strip())
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ValueError("The address should start with http:// and look like http://localhost:11434")
    if u.username or u.password:
        raise ValueError("Leave the name and password out of the address.")
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise ValueError("The number after the colon isn't a port.") from None
    return u.scheme, u.hostname, port, u.path.rstrip("/")


def get(url, timeout=2.0):
    """(status, body) of a GET inside the home."""
    scheme, host, port, _ = split(url)
    u = urllib.parse.urlsplit(url.strip())
    sock = connect(host, port, timeout)
    try:
        if scheme == "https":                       # devices at home sign their own certificates; nothing secret is sent here
            context = ssl.create_default_context()
            context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
            sock = context.wrap_socket(sock, server_hostname=host)
        c = http.client.HTTPConnection(host, port, timeout=timeout)
        c.sock = sock
        c.request("GET", (u.path or "/") + ("?" + u.query if u.query else ""), headers={"Connection": "close"})
        r = c.getresponse()
        return r.status, r.read(LIMIT)
    except http.client.HTTPException as e:
        raise OSError("it doesn't speak HTTP (%s)" % type(e).__name__) from None
    finally:
        sock.close()


def get_json(url, timeout=2.0):
    """The JSON behind an address, or None when there is something else there."""
    status, body = get(url, timeout)
    if status != 200:
        return None
    try:
        return json.loads(body)
    except ValueError:
        return None


def port_taken(port):
    """True when a program already has this port on this computer."""
    for host in ("127.0.0.1", "::1"):
        try:
            socket.create_connection((host, port), .5).close()
            return True
        except OSError:
            pass
    s = socket.socket()
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", port))
        return False
    except OSError:
        return True
    finally:
        s.close()


def free_port(near, avoid=()):
    """A port to use or suggest instead of a taken one."""
    for p in [near + 10000, *range(near + 10001, near + 10050)]:
        if p < 65536 and p not in avoid and not port_taken(p):
            return p
    s = socket.socket()
    try:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]
    finally:
        s.close()
