"""The page: its web API over real HTTP, and a real browser clicking through it (skipped without Playwright)."""
import http.client
import json
import threading
import unittest

from helpers import HomeCase, wait
from spark_os import config as cfg
from spark_os import shell, suite

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None


class PageCase(HomeCase):
    sandbox = True

    def setUp(self):
        super().setUp()
        self.s = suite.Suite(self.home, sandbox=self.sandbox, say=lambda _: None)
        for name in ("spark-printer", "spark-gps") if self.sandbox else ():
            (self.home / "apps" / name).mkdir(parents=True)
            (self.home / "apps" / name / "sandbox").touch()
        self.server = shell.listen(self.s, 0)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": .05}, daemon=True).start()
        self.s.watch(.2)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.s.close)

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=15)
        c.request(method, path, None if body is None else body if isinstance(body, str) else json.dumps(body), {"X-Spark": "1", **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = c.getresponse()
        data = r.read()
        c.close()
        self.headers = r.headers
        return r.status, json.loads(data) if "json" in r.headers["Content-Type"] else data

    def app(self, name):
        return next(a for a in self.ask("GET", "/api/state")[1]["apps"] if a["id"] == name)


class Api(PageCase):
    def test_state_and_page(self):
        code, s = self.ask("GET", "/api/state")
        self.assertEqual((code, s["sandbox"], s["first_run"], len(s["apps"]), s["net"]["downloads"]), (200, True, True, 19, 0))
        for path in ("/", "/app.js", "/shell.css", "/glass.css", "/icon.svg", "/shots/spark-gps.jpg"):
            self.assertEqual(self.ask("GET", path)[0], 200, path)
        self.assertIn("default-src 'self'", self.headers["Content-Security-Policy"])
        self.assertEqual(self.ask("GET", "/api/doctor")[0], 200)

    def test_the_door_is_shut(self):
        self.assertEqual(self.ask("GET", "/api/state", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("GET", "/api/state", Host="localhost.evil.example:80")[0], 403)
        self.assertEqual(self.ask("GET", "/api/state", Host="[::1]:80")[0], 200)
        self.assertEqual(self.ask("POST", "/api/finish", {}, X_Spark="0")[0], 403)
        for path in ("/../cli.py", "/%2e%2e/cli.py", "/shots", "/nothing", "//etc/passwd", "/%00", "/" + "a" * 300, "/" + "a/" * 3000):
            self.assertEqual(self.ask("GET", path)[0], 404, path[:60])
        self.assertEqual(self.ask("GET", "http://[x/", Host="localhost")[0], 400)
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_bad_requests_get_an_answer(self):
        later = self.s.get("spark-voice")
        later.info = {**later.info, "status": "upcoming"}
        for path, body, code in (("/api/app", "nope", 400), ("/api/app", "[]", 400), ("/api/app", {"id": "x", "do": "start"}, 400), ("/api/app", {"id": "spark-gps", "do": "explode"}, 400), ("/api/app", {"id": [], "do": "start"}, 400), ("/api/setup", {"card": {}}, 400),
                                 ("/api/app", {"id": "spark-voice", "do": "install"}, 409), ("/api/app", {"id": "spark-orders", "do": "start"}, 409), ("/api/setup", {"card": "x"}, 400), ("/api/setup", {"card": "ai", "values": 5}, 400),
                                 ("/api/nothing", {}, 404), ("/api/app", "x" * 200_000, 413), ("/api/app", "x" * 900_000, 413)):
            with self.subTest(path=path, body=str(body)[:40]):
                got, out = self.ask("POST", path, body)
                self.assertEqual((got, bool(out["error"])), (code, True))

    def test_start_stop_install(self):
        self.ask("POST", "/api/app", {"id": "spark-gps", "do": "start"})
        a = wait(lambda: self.app("spark-gps")["state"] == "running" and self.app("spark-gps"))
        self.assertRegex(a["url"], r"^http://localhost:\d+$")
        self.ask("POST", "/api/app", {"id": "spark-gps", "do": "stop"})
        self.assertEqual(self.app("spark-gps")["state"], "stopped")
        self.ask("POST", "/api/app", {"id": "spark-auto", "do": "install"})
        wait(lambda: self.app("spark-auto")["state"] == "running")

    def test_setup_saves_and_hides_the_password(self):
        good = {"server": "imap.example.com", "user": "you@example.com", "password": "hunter2"}
        code, out = self.ask("POST", "/api/setup", {"card": "orders", "values": good})
        self.assertEqual((code, out["worked"], out["first_run"]), (200, True, False))
        self.assertNotIn("hunter2", json.dumps(out))
        self.assertEqual(cfg.load(self.home)["orders"]["password"], "hunter2")
        self.assertEqual(self.ask("POST", "/api/setup", {"card": "ai", "values": {"url": "http://8.8." + "8.8"}})[0], 409)
        self.ask("POST", "/api/setup", {"card": "orders", "values": None})
        self.assertEqual(cfg.load(self.home)["orders"]["password"], "")


class DemoStaysOutOfTheFile(PageCase):
    sandbox = False

    def test_up_demo_is_for_this_run_only(self):
        self.s.config["demo"] = True
        self.ask("POST", "/api/finish", {})
        self.assertFalse(cfg.load(self.home)["demo"])
        self.ask("POST", "/api/setup", {"card": "car", "values": {"serial_port": "/dev/ttyUSB0"}})
        self.assertEqual((cfg.load(self.home)["demo"], self.s.config["demo"]), (False, True))


@unittest.skipUnless(sync_playwright, "Playwright isn't installed")
class Browser(PageCase):
    def test_guide_apps_and_setup(self):
        problems = []
        with sync_playwright() as p:
            try:
                b = p.chromium.launch()
            except Exception as e:
                self.skipTest("no browser for Playwright (%s)" % str(e).splitlines()[0])
            pg = b.new_page(viewport={"width": 390, "height": 844})
            pg.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: problems.append(str(e)))
            pg.on("request", lambda r: None if r.url.startswith(("http://localhost:%d/" % self.port, "data:")) else problems.append("outside: " + r.url))
            pg.goto("http://localhost:%d/" % self.port)
            pg.locator("#guide[open] [data-check=python]").wait_for()
            pg.click("[data-next]")
            form = pg.locator("#guide form[data-card=orders]")
            form.locator("[name=server]").fill("imap.example.com")
            form.locator("[name=user]").fill("you@example.com")
            form.locator("[name=password]").fill("<b>pw</b>")
            form.locator("button.primary").click()
            form.locator(".result.good").wait_for()
            self.assertEqual(form.locator("[name=password]").input_value(), "")
            pg.click("[data-next]")
            pg.click("[data-pick=spark-auto]")
            pg.click("[data-next]")
            pg.locator("[data-app=spark-auto][data-state=running]").wait_for(timeout=15000)
            pg.click("[data-app=spark-printer] [data-do=start]")
            pg.locator("[data-app=spark-printer][data-state=running]").wait_for(timeout=15000)
            with pg.expect_popup() as pop:
                pg.click("[data-app=spark-printer] a.primary")
            pop.value.locator("text=stand-in").wait_for()
            pop.value.close()
            pg.click("[data-app=spark-printer] [data-do=stop]")
            pg.locator("[data-app=spark-printer][data-state=stopped]").wait_for()
            self.assertEqual(pg.inner_text("#cloud"), "0 external cloud calls")
            self.assertLessEqual(pg.evaluate("document.documentElement.scrollWidth - innerWidth"), 0)
            pg.click("#tabs [data-tab=setup]")
            pg.locator("#setup form[data-card=orders] .pill.ok").wait_for()
            pg.reload()
            pg.locator("#setup form[data-card=orders]").wait_for()                # still on Setup
            pg.click("#tabs [data-tab=apps]")
            pg.locator("[data-app=spark-gps]").wait_for()
            self.assertEqual(pg.locator("#guide[open]").count(), 0, "the guide opens once")
            b.close()
        self.assertEqual([x for x in problems if "outside" in x or "Failed to load" not in x], [])


if __name__ == "__main__":
    unittest.main()
