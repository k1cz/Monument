# -*- coding: utf-8 -*-
import hashlib, http.client, json, os, socket, ssl, sys, tempfile, threading, time, types, unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import monument_studio as ms            # noqa: E402
import phone_link as pl                 # noqa: E402
import tls_cert                         # noqa: E402


class PhoneLinkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in ("FILE", "CERT"):
            self.patch(pl, name, os.path.join(tmp.name, name))
        self.app = types.SimpleNamespace(write_atomic=ms.write_atomic, CONFIG={"serial": "S1", "auth": "tajny-klic"},
                                         local_ips=lambda: ["10.0.0.7", "192.168.1.5"])
        self.link = self.make()
        self.texts = []
        real = pl.qr_code.matrix
        self.patch(pl.qr_code, "matrix", lambda b: self.texts.append(b.decode()) or real(b))

    def patch(self, where, name, value):
        self.addCleanup(setattr, where, name, getattr(where, name))
        setattr(where, name, value)

    def make(self):
        link = pl.Link(self.app, port=0, bind="127.0.0.1")
        self.addCleanup(link.stop)
        return link

    def ask(self, path, body=None, key=None, method="POST", **headers):
        c = ssl.create_default_context()
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
        h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=10)
        try:
            if key:
                headers["Authorization"] = "Bearer " + key
            h.request(method, path, None if body is None else json.dumps(body), headers)
            self.seen = hashlib.sha256(h.sock.getpeercert(True)).hexdigest() if h.sock else None
            r = h.getresponse()
            return r.status, json.loads(r.read() or b"{}")
        finally:
            h.close()

    def saved(self):
        with open(pl.FILE, encoding="utf-8") as f:
            return f.read()

    def code(self):
        self.link.new_code()
        kind, _, text = self.texts[-1].partition(":")
        self.assertEqual(kind, "homephotos-studio")
        return json.loads(text)

    def pair(self, name="Pixel"):
        return self.ask("/link/pair", {"code": self.code()["code"], "name": name})[1]["key"]

    def test_nothing_listens_until_it_is_turned_on(self):
        self.link.start()
        self.assertIsNone(self.link.server)
        self.assertFalse(self.link.status()["on"])
        self.assertFalse(os.path.exists(pl.CERT))
        self.assertRaises(pl.LinkError, self.link.new_code)
        self.link.switch(True)
        self.assertTrue(self.link.status()["on"])
        port = self.link.port
        self.link.switch(False)
        with self.assertRaises(OSError):
            socket.create_connection(("127.0.0.1", port), 1).close()
        self.assertFalse(json.loads(self.saved())["on"])

    def test_phone_pairs_once_with_the_code_and_can_be_disconnected(self):
        self.link.switch(True)
        code = self.code()
        self.assertEqual((code["hosts"], code["port"], code["key"]),
                         (["10.0.0.7", "192.168.1.5"], self.link.port, tls_cert.fingerprint(pl.CERT)))
        self.assertNotIn("tajny-klic", self.texts[-1])
        self.assertEqual(self.ask("/link/pair", {"code": "spatny", "name": "x"})[0], 403)
        st, got = self.ask("/link/pair", {"code": code["code"], "name": " Můj\n telefon " + "x" * 99})
        self.assertEqual((st, got["device"]), (200, hashlib.sha256(b"S1").hexdigest()))
        self.assertEqual(self.ask("/link/pair", {"code": code["code"], "name": "druhy"})[0], 403)    # podruhe uz ne
        phone, = self.link.status()["phones"]
        self.assertTrue(phone["name"].startswith("Můj telefon x"))
        self.assertEqual(len(phone["name"]), 40)
        self.assertNotIn(got["key"], self.saved())      # na disku je jen otisk klice
        self.assertNotIn("hash", phone)
        self.patch(pl.ai_search, "find_text", lambda q: {"text": [], "speech": []})
        self.assertEqual(self.ask("/link/find", {"q": "a"}, got["key"])[0], 200)
        self.link.drop(phone["id"])
        self.assertEqual(self.ask("/link/find", {"q": "a"}, got["key"])[0], 401)

    def test_code_expires_and_is_forgotten_when_turned_off(self):
        self.link.switch(True)
        old = self.code()["code"]
        self.link.code = (old, time.monotonic() - 1)
        self.assertEqual(self.ask("/link/pair", {"code": old})[0], 403)
        self.assertEqual(self.ask("/link/pair", {"code": ""})[0], 403)
        self.code()
        self.link.switch(False)
        self.assertIsNone(self.link.code)

    def test_phone_and_key_survive_a_restart(self):
        self.link.switch(True)
        key, mark = self.pair(), tls_cert.fingerprint(pl.CERT)
        self.link.stop()
        self.link = self.make()
        self.link.start()
        self.patch(pl.ai_search, "find_text", lambda q: {"text": [], "speech": []})
        self.assertEqual(self.ask("/link/find", {"q": "a"}, key)[0], 200)
        self.assertEqual(tls_cert.fingerprint(pl.CERT), mark)

    def test_only_search_is_reachable_and_only_with_a_key(self):
        self.link.switch(True)
        key = self.pair()
        self.patch(pl.ai_search, "status", lambda: {"installed": True, "done": {"look": [3, 5]}, "error": "C:\\x"})
        self.assertEqual(self.ask("/link/status", {}, key)[1],
                         {"version": 1, "device": hashlib.sha256(b"S1").hexdigest(), "search": {"describe": True, "done": {"look": [3, 5]}}})
        for bad in (None, "x", "á", key[:-1]):
            self.assertEqual(self.ask("/link/status", {}, bad.encode().decode("latin-1") if bad else None)[0], 401)
        for path in ("/", "/api/config", "/api/phone_code", "/api/img?id=1", "/link/../api/config"):
            self.assertEqual(self.ask(path, {}, key)[0], 404)
            self.assertEqual(self.ask(path, None, key, "GET")[0], 404)
        self.assertEqual(self.ask("/link/hello", None, None, "GET"), (200, {"version": 1}))
        self.assertEqual(self.ask("/link/status", {}, key, Origin="https://evil.example")[0], 400)
        self.assertEqual(self.ask("/link/find", {"q": "x" * 5000}, key)[0], 400)
        self.assertEqual(self.ask("/link/find", ["q"], key)[0], 400)
        self.assertEqual(self.ask("/link/find", {"q": "  "}, key)[0], 400)

    def test_search_gives_numbers_of_photos_and_only_good_matches(self):
        self.link.switch(True)
        key = self.pair()
        self.patch(pl.ai_search, "find_text", lambda q: {"text": [{"id": 1, "x": q}], "speech": [{"id": 2, "x": "y", "t": 3.5}]})
        self.patch(pl.ai_search, "find_look", lambda q, lang: [[7, 4.0, 0], [8, 2.5, 12.0], [9, 2.4, 0]])
        self.assertEqual(self.ask("/link/find", {"q": "účet 2021"}, key)[1],
                         {"text": [{"id": 1, "x": "účet"}], "speech": [{"id": 2, "x": "y", "t": 3.5}], "years": [2021]})
        self.assertEqual(self.ask("/link/look", {"q": "pes", "lang": "cs"}, key)[1], {"hits": [[7, 4.0, 0], [8, 2.5, 12.0]]})

        def broken(q, lang):
            raise RuntimeError("Hledání popisem neodpovědělo")
        self.patch(pl.ai_search, "find_look", broken)
        self.assertEqual(self.ask("/link/look", {"q": "pes"}, key), (503, {"error": "Hledání popisem neodpovědělo"}))

    def test_foreign_addresses_are_refused_and_a_silent_client_blocks_nobody(self):
        self.link.switch(True)
        ok = lambda ip: self.link.server.verify_request(None, (ip, 1))
        self.assertTrue(all(map(ok, ("10.10.10.4", "192.168.0.9", "172.31.0.1", "127.0.0.1"))))
        self.assertFalse(any(map(ok, ("8.8.8.8", "172.32.0.1", "100.64.0.1", "193.168.0.9"))))
        with socket.create_connection(("127.0.0.1", self.link.port)):
            self.assertEqual(self.ask("/link/hello", None, None, "GET")[0], 200)

    def test_damaged_file_turns_it_off_and_is_kept(self):
        with open(pl.FILE, "w") as f:
            f.write('{"on": true, "pho')
        self.link = self.make()
        self.link.start()
        self.assertIsNone(self.link.server)
        self.assertRaises(pl.LinkError, self.link.switch, True)
        self.assertEqual(self.saved(), '{"on": true, "pho')

    def test_busy_port_is_said_and_stays_off(self):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            s.listen()
            self.link.port = s.getsockname()[1]
            self.assertRaises(pl.LinkError, self.link.switch, True)
        self.assertFalse(self.link.status()["on"])
        self.assertFalse(json.loads(self.saved())["on"])

    def test_floor_is_the_same_as_on_the_page(self):
        with open(os.path.join(ms.APP_DIR, "ai_search.js"), encoding="utf-8") as f:
            self.assertIn("LOOK_FLOOR={},".format(pl.ai_search.LOOK_FLOOR), f.read())


if __name__ == "__main__":
    unittest.main()
