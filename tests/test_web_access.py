# -*- coding: utf-8 -*-
import http.client, json, os, socket, ssl, sys, tempfile, threading, time, types, unittest

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import monument_studio as ms            # noqa: E402
import phone_link as pl                 # noqa: E402
import web_access as wa                 # noqa: E402


class WebAccessTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.patch(wa, "FILE", os.path.join(tmp.name, "web_access.json"))
        self.patch(pl, "CERT", os.path.join(tmp.name, "cert.pem"))
        self.app = types.SimpleNamespace(write_atomic=ms.write_atomic, Handler=ms.Handler, INDEX_HTML=ms.INDEX_HTML,
                                         local_ips=lambda vpn=False: ["127.0.0.1"] + ["100.70.1.2"] * vpn)
        self.link = self.make()
        self.link.switch(True)
        self.here = "127.0.0.1:{}".format(self.link.port)

    def patch(self, where, name, value):
        self.addCleanup(setattr, where, name, getattr(where, name))
        setattr(where, name, value)

    def make(self):
        link = wa.Access(self.app, port=0, bind="127.0.0.1")
        self.addCleanup(link.stop)
        return link

    def connect(self):
        c = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=ssl._create_unverified_context(), timeout=10)
        self.addCleanup(c.close)
        return c

    def ask(self, path, body=None, cookie=None, over=None, **headers):
        """(stav, hlavicky, telo); over = uz otevrene spojeni."""
        c = over or self.connect()
        if cookie:
            headers["Cookie"] = cookie
        if body is not None:
            headers.setdefault("Origin", "https://" + self.here)
        c.request("GET" if body is None else "POST", path, body if body is None or isinstance(body, bytes) else json.dumps(body), headers)
        r = c.getresponse()
        return r.status, r.headers, r.read()

    def code(self):
        return self.link.new_code()["url"].partition("#")[2]

    def sign_in(self):
        st, hd, _ = self.ask("/pair", {"code": self.code()}, **{"User-Agent": "Mozilla/5.0 (Linux; Android 15) Chrome/140 Mobile Safari/537"})
        self.assertEqual(st, 200)
        return hd["Set-Cookie"].partition(";")[0]

    def test_off_until_it_is_turned_on(self):
        self.link.switch(False)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", self.link.port), 1).close()
        self.assertRaises(pl.LinkError, self.link.new_code)
        os.remove(wa.FILE)
        fresh = self.make()
        fresh.start()
        self.assertIsNone(fresh.server)

    def test_stranger_gets_only_the_sign_in_page(self):
        for path in ("/api/catalog", "/api/config", "/api/img?id=1", "/api/web", "/update", "/ai.js", "/web_access.json", "//api/catalog"):
            self.assertEqual(self.ask(path)[0], 401, path)
        for path in ("/api/op", "/api/config", "/api/update", "/api/web_code", "/api/edit_save?x=1", "/"):
            self.assertEqual(self.ask(path, {})[0], 401, path)
        st, hd, body = self.ask("/")
        self.assertEqual((st, hd["Location"], body), (303, "/pair", b""))
        self.assertEqual(self.ask("/pair")[0], 200)
        self.assertEqual(self.ask("/api/catalog", cookie=wa.COOKIE + "=spatny")[0], 401)
        try:                    # velke telo se od neprihlaseneho nedocte, spojeni se utne
            self.assertEqual(self.ask("/api/op", b"x" * 3000000)[0], 401)
        except (ConnectionError, ssl.SSLError):
            pass
        self.assertEqual(self.ask("/pair")[0], 200)

    def test_code_works_once_and_opens_studio(self):
        got = self.link.new_code("100.70.1.2")
        self.assertTrue(got["url"].startswith("https://100.70.1.2:"))
        self.assertTrue(self.link.new_code("evil.example")["url"].startswith("https://" + self.here + "/pair#"))
        code = self.code()
        for bad in ("spatny", "", None, ["x"], "\ud800"):
            self.assertEqual(self.ask("/pair", {"code": bad})[0], 403)
        self.assertEqual(self.ask("/pair", b"[1]")[0], 403)
        st, hd, _ = self.ask("/pair", {"code": code})
        cookie = hd["Set-Cookie"]
        self.assertEqual(st, 200)
        for flag in ("__Host-", "Secure", "HttpOnly", "SameSite=Strict", "Path=/"):
            self.assertIn(flag, cookie)
        self.assertEqual(self.ask("/pair", {"code": code})[0], 403)
        cookie = cookie.partition(";")[0]
        with open(wa.FILE, encoding="utf-8") as f:
            self.assertNotIn(cookie.partition("=")[2], f.read())
        st, hd, body = self.ask("/", cookie="a=b; " + cookie)
        self.assertEqual((st, hd["X-Frame-Options"]), (200, "DENY"))
        self.assertIn(b'<body class="remote">', body)
        self.assertNotIn('<body class="remote">', ms.INDEX_HTML)
        self.assertEqual(self.ask("/api/status", cookie=cookie)[0], 200)
        self.code()             # prihlaseny prohlizec si druhy zaznam neudela
        self.assertEqual(self.ask("/pair", {"code": "cokoli"}, cookie)[0], 200)
        self.assertEqual(len(self.link.status()["phones"]), 1)

    def test_old_code_is_refused(self):
        code = self.code()
        self.link.code = (code, time.monotonic() - 1)
        self.assertEqual(self.ask("/pair", {"code": code})[0], 403)

    def test_foreign_page_and_foreign_name_are_refused(self):
        cookie = self.sign_in()
        for origin in ("https://evil.example", "null", "http://" + self.here, "https://127.0.0.1:8787"):
            self.assertEqual(self.ask("/api/log", {}, cookie, Origin=origin)[0], 403)
            self.assertEqual(self.ask("/api/status", cookie=cookie, Origin=origin)[0], 403)
            self.assertEqual(self.ask("/pair", {"code": self.code()}, Origin=origin)[0], 403)
        self.assertEqual(self.ask("/api/status", cookie=cookie, Host="evil.example:{}".format(self.link.port))[0], 403)
        c = self.connect()
        c.request("POST", "/api/log", "{}", {"Cookie": cookie})         # zapis bez Origin
        self.assertEqual(c.getresponse().status, 403)
        self.assertEqual(self.ask("/api/log", {"items": []}, cookie)[0], 200)

    def test_what_stays_on_the_computer(self):
        cookie = self.sign_in()
        for path in sorted(wa.ONLY_HERE):
            self.assertEqual(self.ask(path, cookie=cookie)[0], 403, path)
        for path in sorted(wa.ONLY_HERE_POST):
            self.assertEqual(self.ask(path, {"do": "switch", "on": False}, cookie)[0], 403, path)
        self.assertEqual(self.ask("/api/raw?path=v2/settings", cookie=cookie)[0], 403)
        self.assertEqual(self.ask("/api/config", cookie=cookie)[0], 200)
        self.assertTrue(self.link.status()["on"])

    def test_update_is_for_signed_in_devices_only(self):
        self.patch(ms.updates, "UPDATER", ms.updates.Updater())
        begun = []
        ms.updates.UPDATER.begin = begun.append
        self.assertEqual(self.ask("/api/update", {"do": "restart"})[0], 401)
        cookie = self.sign_in()
        self.assertEqual(self.ask("/api/update", {"do": "restart"}, cookie, Origin="https://evil.example")[0], 403)
        self.assertEqual(begun, [])
        self.assertEqual(self.ask("/api/update", {"do": "restart"}, cookie)[0], 200)
        self.assertEqual(begun, ["restart"])
        self.assertEqual(self.ask("/update", cookie=cookie)[0], 200)

    def test_it_can_tell_whether_it_answers(self):
        self.assertTrue(self.link.answers())
        self.patch(wa, "PAGE", None)
        self.assertFalse(self.link.answers())
        self.link.stop()
        self.assertFalse(self.link.answers())

    def test_busy_port_is_tried_again(self):
        port = self.link.port
        self.link.stop()
        s = socket.socket()
        s.bind(("127.0.0.1", port))
        s.listen()
        threading.Timer(.8, s.close).start()
        self.link.start(20)
        self.assertTrue(self.link.answers())

    def test_every_blocked_address_exists(self):
        """Kdyby se adresa ve Studiu prejmenovala, zakaz by prestal platit potichu."""
        root, code = os.path.dirname(os.path.abspath(wa.__file__)), ""
        for name in ("monument_studio.py", "phone_link.py", "updates.py", "collage.py", "photo_book.py"):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                code += f.read()
        for path in wa.ONLY_HERE_POST - {"/api/web", "/api/web_code"}:
            self.assertIn('"{}"'.format(path), code)

    def test_signed_out_device_ends_at_once(self):
        cookie = self.sign_in()
        phone, = self.link.status()["phones"]
        self.assertEqual(phone["name"], "Android, Chrome")
        c = self.connect()
        self.assertEqual(self.ask("/api/status", cookie=cookie, over=c)[0], 200)
        sock = c.sock
        self.assertEqual(self.ask("/api/status", cookie=cookie, over=c)[0], 200)
        self.assertIs(c.sock, sock)         # spojeni se drzi
        self.link.drop(phone["id"])
        self.assertEqual(sock.recv(10), b"")
        self.assertEqual(self.ask("/api/status", cookie=cookie)[0], 401)
        cookie, c = self.sign_in(), self.connect()
        self.ask("/api/status", cookie=cookie, over=c)
        sock = c.sock
        self.link.switch(False)
        self.assertEqual(sock.recv(10), b"")

    def test_running_download_is_cut_when_signed_out(self):
        begun, done = threading.Event(), threading.Event()

        def endless(handler, p, q):
            handler.send_response(200)
            handler.end_headers()
            try:
                while True:
                    handler.wfile.write(b"x" * 65536)
                    begun.set()
            except OSError:
                done.set()
        self.patch(ms.Handler, "_get", endless)
        cookie, c = self.sign_in(), self.connect()
        c.request("GET", "/api/film_file", headers={"Cookie": cookie})
        r = c.getresponse()
        self.assertEqual(r.headers["Connection"], "close")      # bez delky musi konec oznamit zavreni
        self.assertTrue(begun.wait(5))
        self.link.drop(self.link.phones[0]["id"])
        self.assertTrue(done.wait(5))

    def test_sign_in_survives_a_restart_and_lapses_unused(self):
        cookie = self.sign_in()
        self.link.stop()
        self.link = self.make()
        self.link.start()
        self.here = "127.0.0.1:{}".format(self.link.port)
        self.assertEqual(self.ask("/api/status", cookie=cookie)[0], 200)
        self.link.phones[0]["seen"] = time.time() - wa.UNUSED - 5
        self.assertEqual(self.ask("/api/status", cookie=cookie)[0], 401)
        self.assertEqual(self.link.status()["phones"], [])

    def test_only_home_and_vpn_addresses(self):
        ok = lambda ip: self.link.server.verify_request(None, (ip, 1))
        self.assertTrue(all(map(ok, ("10.8.0.2", "192.168.0.9", "172.31.0.1", "100.64.0.1", "127.0.0.1"))))
        self.assertFalse(any(map(ok, ("8.8.8.8", "100.128.0.1", "172.32.0.1"))))

    def test_unclear_length_is_refused(self):
        cookie = self.sign_in()
        for h in ({"Content-Length": "-1"}, {"Content-Length": "x"}, {"Transfer-Encoding": "chunked"}):
            c = self.connect()
            c.putrequest("POST", "/api/log")
            for k, v in dict(h, Cookie=cookie, Origin="https://" + self.here).items():
                c.putheader(k, v)
            c.endheaders()
            self.assertEqual(c.getresponse().status, 400)

    def test_plain_connection_gets_nothing(self):
        with socket.create_connection(("127.0.0.1", self.link.port), 5) as s:
            s.sendall(b"GET /pair HTTP/1.0\r\n\r\n")
            try:
                self.assertNotIn(b"Studio", s.recv(200))
            except ConnectionError:
                pass


if __name__ == "__main__":
    unittest.main()
