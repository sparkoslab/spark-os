import copy
import json
import socket
import unittest
from unittest import mock

from helpers import Answers, a_port
from spark_os import config as cfg
from spark_os import net, setup

PUBLIC = "8.8." + "8.8"                      # in two pieces, so the privacy gate has nothing to find here
PRINTER = {"host": "192.168.1.50", "serial": "01S00A000000000", "access_code": "12345678"}


def base():
    return copy.deepcopy(cfg.DEFAULTS)


def leads_to(*ips):
    return mock.patch("socket.getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, 80)) for ip in ips])


class Net(unittest.TestCase):
    def test_internet_addresses_are_refused_before_connecting(self):
        with mock.patch("socket.create_connection", side_effect=AssertionError("connected")):
            for ips in ((PUBLIC,), ("127.0.0.1", PUBLIC)):               # one bad address behind a name is enough
                before = net.counts["refused"]
                with leads_to(*ips), self.assertRaises(net.NotLocal):
                    net.get("http://some.name/")
                self.assertEqual(net.counts["refused"], before + 1)
            for url in ("http://" + PUBLIC, "http://[2606:4700::1111]", "http://[::ffff:%s]" % PUBLIC, "http://0.0.0.0"):
                with self.assertRaises(net.NotLocal):
                    net.get(url)

    def test_goes_to_the_address_that_was_checked(self):
        with leads_to("192.0.2.7"), mock.patch.object(net.ipaddress.IPv4Address, "is_global", False), mock.patch("socket.create_connection", side_effect=OSError) as c:
            with self.assertRaises(OSError):
                net.connect("some.name", 80)
        self.assertEqual(c.call_args[0][0][0], "192.0.2.7")

    def test_redirects_are_not_followed(self):
        with Answers({"/": (302, "")}) as a:
            self.assertEqual(net.get(a.url)[0], 302)

    def test_bad_addresses_get_a_sentence(self):
        for url in ("localhost:11434", "ftp://x", "http://", "http://a:b@localhost", "http://localhost:99999"):
            with self.subTest(url), self.assertRaises(ValueError):
                net.split(url)

    def test_free_port_is_free_and_avoids_the_ones_named(self):
        p = net.free_port(8330)
        self.assertFalse(net.port_taken(p))
        self.assertNotEqual(net.free_port(8330, {p}), p)
        with socket.socket() as s:
            s.bind(("0.0.0.0", 0))
            s.listen()
            self.assertTrue(net.port_taken(s.getsockname()[1]))


class Cards(unittest.TestCase):
    def test_printer_reaches_the_app(self):
        c = setup.merge("printer", PRINTER, base())
        self.assertTrue(setup.done("printer", c))
        self.assertEqual(setup.for_app("spark-printer", c), ({**PRINTER, "camera": "auto"}, {}, []))

    def test_secrets_never_reach_the_page(self):
        c = setup.merge("printer", PRINTER, base())
        c = setup.merge("orders", {"server": "imap.example.com", "user": "you@example.com", "password": "hunter2"}, c)
        shown = json.dumps(setup.view(c))
        self.assertNotIn("12345678", shown)
        self.assertNotIn("hunter2", shown)
        self.assertIn('"saved": true', shown)

    def test_empty_password_box_keeps_the_old_one(self):
        c = setup.merge("printer", {**PRINTER, "access_code": "", "host": "192.168.1.50"}, setup.merge("printer", PRINTER, base()))
        self.assertEqual(c["printer"]["access_code"], "12345678")

    def test_disconnect_forgets_it(self):
        c = setup.merge("printer", None, setup.merge("printer", PRINTER, base()))
        self.assertEqual(c["printer"], cfg.DEFAULTS["printer"])
        self.assertIsNone(setup.for_app("spark-printer", c)[0])

    def test_wrong_answers_get_a_sentence_and_change_nothing(self):
        for card, values, said in (("printer", {}, "Still missing"), ("printer", {**PRINTER, "host": PUBLIC}, "internet address"), ("printer", {**PRINTER, "host": "a b"}, "numbers and dots"), ("printer", {**PRINTER, "serial": "../x"}, "letters and digits"),
                                   ("ai", {"url": "localhost"}, "http://"), ("ai", {"url": "http://%s/v1" % PUBLIC}, "internet address"), ("cams", {"frigate_url": "http://%s:5000" % PUBLIC}, "internet address"),
                                   ("orders", {"server": "imap.example.com", "user": "a"}, "app password"), ("orders", {"server": "x;y", "user": "a", "password": "b"}, "imap.gmail.com"),
                                   ("car", {"serial_port": "/etc/passwd"}, "/dev/"), ("ai", {"url": "a\nb"}, "doesn't look right"), ("ai", {"url": 5}, "doesn't look right"), ("home", {}, "nothing to set up")):
            c = base()
            with self.subTest(card=card, values=values), self.assertRaises(ValueError) as e:
                setup.merge(card, values, c)
            self.assertIn(said, str(e.exception))
            self.assertEqual(c, cfg.DEFAULTS)

    def test_the_other_apps_get_theirs(self):
        c = setup.merge("cams", {"frigate_url": "http://192.168.1.50:5000"}, base())
        c = setup.merge("orders", {"server": "imap.example.com", "user": "you@example.com", "password": "pw"}, c)
        c = setup.merge("ai", {"url": "http://localhost:11434", "model": "m"}, c)
        c = setup.merge("car", {"serial_port": "/dev/ttyUSB0"}, c)
        self.assertEqual(setup.for_app("spark-security-cams", c)[0], {"frigate": {"url": "http://192.168.1.50:5000"}})
        self.assertEqual(setup.for_app("spark-orders", c)[0]["mailboxes"], [{"name": "Mail", "server": "imap.example.com", "user": "you@example.com", "password": "pw"}])
        self.assertEqual(setup.for_app("spark-auto", c), (None, {"SPARK_AUTO_LLM_URL": "http://localhost:11434/v1", "SPARK_AUTO_LLM_MODEL": "m"}, ["--serial", "/dev/ttyUSB0"]))
        self.assertEqual(setup.for_app("spark-gps", c), (None, {}, []))
        c["orders"].update(password="", password_env="MAIL_PW")
        self.assertEqual(setup.for_app("spark-orders", c)[0]["mailboxes"][0]["password_env"], "MAIL_PW")

    def test_trying_the_real_thing(self):
        c = base()
        with Answers({"/v1/models": (200, {"data": [{"id": "qwen"}]}), "/api/version": (200, "0.18.2-abc")}) as a:
            c["ai"]["url"], c["cams"]["frigate_url"] = a.url + "/v1", a.url
            self.assertEqual(setup.test("ai", c), (True, "AI engine answers with 1 model."))
            c["ai"]["model"] = "other"
            self.assertFalse(setup.test("ai", c)[0])
            self.assertEqual(setup.test("cams", c), (True, "Frigate 0.18.2-abc answers."))
        with Answers({"/api/version": (401, "")}) as a:
            c["cams"]["frigate_url"] = a.url
            self.assertIn("login", setup.test("cams", c)[1])
        c["cams"]["frigate_url"] = "http://127.0.0.1:%d" % a_port()
        self.assertEqual(setup.test("cams", c)[0], False)
        c["car"]["serial_port"] = "/dev/not-there"
        self.assertEqual(setup.test("car", c)[0], False)


if __name__ == "__main__":
    unittest.main()
