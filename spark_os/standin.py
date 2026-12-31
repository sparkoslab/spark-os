"""A pretend app for `spark-os serve --demo`: a real program on a real port, showing one page about the app it stands in for."""
import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from spark_os.suite import HERE, registry

PAGE = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%(name)s (stand-in)</title>
<style>:root{color-scheme:dark}body{margin:0;min-height:100vh;display:grid;place-content:center;justify-items:center;gap:14px;padding:28px;box-sizing:border-box;background:#000;color:#f3f8fb;font:16px/1.45 system-ui,sans-serif;text-align:center}
img{width:min(880px,90vw);border-radius:18px;box-shadow:0 0 0 1px rgba(210,240,255,.18)}h1{margin:0;font-size:26px}p{margin:0;max-width:52ch;color:rgba(214,230,240,.72)}code{color:#a8e3ff}</style>
%(picture)s<h1>%(name)s</h1><p>%(about)s</p><p>This is a stand-in from the Spark OS demo. For the real app, with its own demo data: <code>spark-os install %(id)s</code></p></html>"""


def main():
    p = argparse.ArgumentParser()
    p.add_argument("id")
    p.add_argument("--port", type=int, required=True)
    a = p.parse_args()
    info, shot = registry()[1][a.id], HERE / "web" / "shots" / (a.id + ".jpg")
    values = {k: html.escape(info[k]) for k in ("id", "name", "about")}
    page = (PAGE % {**values, "picture": '<img src="shot.jpg" alt="Picture of %s">' % values["name"] if shot.is_file() else ""}).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body, mime = (shot.read_bytes(), "image/jpeg") if self.path == "/shot.jpg" and shot.is_file() else (page, "text/html; charset=utf-8")
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    ThreadingHTTPServer(("127.0.0.1", a.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
