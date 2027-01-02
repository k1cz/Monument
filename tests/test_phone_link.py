# -*- coding: utf-8 -*-
import hashlib, http.client, json, os, re, socket, ssl, sys, tempfile, threading, time, types, unittest, unittest.mock, warnings

sys.path[:0] = [os.path.dirname(os.path.abspath(__file__)), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
import monument_studio as ms            # noqa: E402
import phone_link as pl                 # noqa: E402
import tls_cert                         # noqa: E402
import updates                          # noqa: E402
from test_updates import fake_apk       # noqa: E402


class PhoneLinkTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name in ("FILE", "CERT"):
            self.patch(pl, name, os.path.join(tmp.name, name))
        self.app = types.SimpleNamespace(write_atomic=ms.write_atomic, WATCH=ms.WATCH, CONFIG={"serial": "S1", "auth": "tajny-klic"},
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

    def ask(self, path, body=None, key=None, method="POST", read=lambda raw: json.loads(raw or b"{}"), **headers):
        c = ssl.create_default_context()
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
        h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=10)
        try:
            if key:
                headers["Authorization"] = "Bearer " + key
            h.request(method, path, None if body is None else json.dumps(body), headers)
            self.seen = hashlib.sha256(h.sock.getpeercert(True)).hexdigest() if h.sock else None
            r = h.getresponse()
            return r.status, read(r.read())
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

    def test_phone_takes_the_new_app(self):
        self.patch(pl.app_apk, "DIR", os.path.dirname(pl.FILE))
        self.link.switch(True)
        key = self.pair()
        self.assertEqual(self.ask("/link/app", {}, key), (200, {"app": None}))
        path = os.path.join(pl.app_apk.DIR, "app.apk")
        fake_apk(path, 21, "0.19")
        with open(path, "rb") as f:
            raw = f.read()
        app = self.ask("/link/app", {}, key)[1]["app"]
        self.assertEqual(app, {"code": 21, "name": "0.19", "size": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "news": []})
        for start in (0, 100):
            self.assertEqual(self.ask("/link/app_file", {"sha256": app["sha256"], "from": start}, key, read=bytes), (200, raw[start:]))
        self.assertEqual(self.ask("/link/app_file", {"sha256": "0" * 64}, key)[0], 409)
        for start in (-1, len(raw), "1", True):
            self.assertEqual(self.ask("/link/app_file", {"sha256": app["sha256"], "from": start}, key)[0], 400)
        self.assertEqual(self.ask("/link/app", {})[0], 401)
        self.assertEqual(self.ask("/link/app_file", {"sha256": app["sha256"]})[0], 401)

    def test_large_video_is_saved_through_the_network_drive(self):
        pv, drive, share = pl.phone_videos, [], [True]

        def quick(path, size, progress, sha1):
            with open(path, "rb") as f:
                drive.append((os.path.basename(path), f.read()))
            if not results:
                raise pv.NotFiled("?")
            return results.pop(0)

        def import_dir():
            if not share[0]:
                raise OSError("off")
        results, root = [None, (9, True), (10, True)], os.path.join(os.path.dirname(pl.FILE), "phone")
        self.patch(pv, "_videos", None)
        self.patch(pv, "WAIT", 0.01)
        self.patch(pv.pc_backup, "ALL", lambda: True)
        may = iter((False, True))
        self.app.__dict__.update(CACHE_DIR=os.path.dirname(root), LOCK=threading.RLock(), CAT=object(), my_user_id=lambda cat: 5, may_start=lambda asked: next(may, True),
                                 SHARE=types.SimpleNamespace(import_dir=import_dir), QUICK=types.SimpleNamespace(send=quick))
        self.link.switch(True)
        key, raw = self.pair(), os.urandom(5000)
        video = {"device": self.link.serial(), "user": 5, "name": "VID.mp4", "size": 5000, "sha1": hashlib.sha1(raw).hexdigest()}

        def offer(**kw):
            return self.ask("/link/video", dict(video, **kw), key)[1]

        def part(mark, start, body, key=key, **kw):
            c = ssl.create_default_context()
            c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
            h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=10)
            self.addCleanup(h.close)
            h.request("POST", "/link/video_part", body, dict({"Authorization": "Bearer " + key, "X-Video": mark, "X-From": str(start)}, **kw))
            r = h.getresponse()
            return r.status, json.loads(r.read())

        def wait(**kw):
            for _ in range(300):
                out = offer(**kw)
                if "sent" not in out:
                    return out
                time.sleep(0.01)
        for bad in ("../VID.mp4", "a\\VID.mp4", ".VID.mp4", "con.mp4", "VID.exe", "a:b.mp4", "VID.mp4 "):
            self.assertEqual(offer(name=bad), {"failed": "name", "photos": True})
        self.assertEqual(offer(user=6), {"failed": "user"})
        for kw in ({"size": 0}, {"size": True}, {"sha1": "x"}, {"sha1": None}, {"name": 5}):
            self.assertEqual(self.ask("/link/video", dict(video, **kw), key)[0], 400)
        self.assertEqual(self.ask("/link/video", dict(video, device="x"), key)[0], 409)
        self.assertEqual(self.ask("/link/video", video)[0], 401)
        share[0] = False
        self.assertEqual(offer(), {"failed": "share"})
        share[0] = True
        with unittest.mock.patch.object(pv, "RESERVE", 1 << 60):
            self.assertEqual(offer(), {"failed": "space"})
        mark = offer()["key"]
        self.assertEqual(part(mark, 0, raw[:2000]), (200, {"key": mark, "from": 2000}))
        self.assertEqual(part(mark, 0, raw[:2000])[1]["from"], 2000)            # podruhe totez
        self.assertEqual(part(mark, 2000, raw)[1]["from"], 2000)                # vic, nez kolik ma mit
        self.assertEqual(part("jine", 0, raw)[1], {"failed": "gone"})
        self.assertEqual(part(mark, 2000, raw[2000:], key="spatny")[0], 401)
        self.assertEqual(part(mark, 2000, raw[2000:], Origin="http://x")[0], 401)
        self.assertEqual(part(mark, -1, raw)[0], 400)
        with unittest.mock.patch.object(pv, "MOST_PART", 100):
            self.assertEqual(part(mark, 2000, raw[2000:])[0], 400)
        pv._videos = None               # Studio mezitim zacalo znovu
        self.assertEqual(part(mark, 2000, raw[2000:])[1], {"failed": "gone"})
        self.assertEqual(offer(), {"key": mark, "from": 2000})
        self.assertEqual(drive, [])
        part(mark, 2000, raw[2000:])
        self.assertEqual(wait(), {"failed": "share"})           # slozka mezitim vypadla, video tu zustalo
        self.assertEqual(wait(), {"id": 9, "new": True})
        self.assertEqual(drive, [("VID.mp4", raw)] * 2)
        self.assertEqual((os.listdir(root), offer()), ([], {"id": 9, "new": True}))

        # fotka jde stejne, jen se nikdy nezmensuje
        part(offer(name="IMG.heic", small=True)["key"], 0, raw)
        self.assertEqual(wait(name="IMG.heic", small=True), {"id": 10, "new": True})
        self.assertEqual(drive.pop(), ("IMG.heic", raw))

        # cestu urcuje Studio: mensi soubory jdou webovou sluzbou, kdyz neni nastaveno jinak, a slozka k tomu byt nemusi
        web = []
        self.app.backup_send = None
        with unittest.mock.patch.object(pv.pc_backup, "ALL", lambda: False), \
                unittest.mock.patch.object(pv.pc_backup, "upload", lambda path, size, when, *a, **kw: web.append((os.path.basename(path), when)) or (11, True)):
            share[0] = False
            part(offer(name="W.jpg", taken=1700000000)["key"], 0, raw)
            self.assertEqual(wait(name="W.jpg"), {"id": 11, "new": True})
            with unittest.mock.patch.object(pv.pc_backup, "WHOLE", 4000):
                self.assertEqual(offer(name="W.mp4"), {"failed": "share"})
            share[0] = True
        self.assertEqual(web, [("W.jpg", 1700000000)])

        # jiny obsah, nez telefon ohlasil, se nikam neposle
        other = offer(name="B.mp4")["key"]
        part(other, 0, bytes(5000))
        self.assertEqual((wait(name="B.mp4"), len(drive), os.listdir(root)), ({"failed": "damaged"}, 2, []))
        part(offer(name="B.mp4")["key"], 0, raw)
        self.assertEqual((wait(name="B.mp4"), os.listdir(root)), ({"failed": "refused"}, []))

        # nedoposlane se po case uklidi
        part(offer(name="C.mp4")["key"], 0, raw[:10])
        with unittest.mock.patch.object(pv, "KEEP", -1):
            offer(name="D.mp4")
        self.assertEqual(len(os.listdir(root)), 1)
        self.assertEqual(offer(name="C.mp4")["from"], 0)

    def test_phone_cannot_update_studio_and_waits_during_restart(self):
        self.link.switch(True)
        key = self.pair()
        for path in ("/api/update", "/link/update", "/update"):
            self.assertEqual(self.ask(path, {"do": "update"}, key)[0], 404)
        updates._hold.set()
        self.addCleanup(updates._hold.clear)
        self.assertEqual(self.ask("/link/app", {}, key)[0], 503)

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

    def test_trips_are_shared_and_nothing_else_is_written(self):
        covers = os.path.join(os.path.dirname(pl.FILE), "covers.json")
        self.patch(ms, "COVERS_FILE", covers)
        self.app.share_trips = ms.share_trips
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def share(rows, device=device, key=key):
            return self.ask("/link/trips", {"device": device, "trips": rows}, key)
        def stored():
            with open(covers, encoding="utf-8") as f:
                return f.read()
        old = {"name": "Rovinj", "ids": [1, 2], "at": 10}
        self.assertEqual(share([old]), (200, {"device": device, "trips": [old]}))
        new, photo = {"name": "Moře", "ids": [1, 2, 3], "at": 20}, {"photo": 2, "ids": [2], "at": 5}
        self.assertEqual(share([photo, new, old])[1]["trips"], [photo, new])       # starsi nazev je prekryty
        self.assertEqual(share([])[1]["trips"], [photo, new])
        for bad in (5, None, {}, {"name": "x", "ids": [], "at": 30}, {"name": "x", "ids": [1] * 21, "at": 30}, {"name": "x", "ids": ["1"], "at": 30},
                    {"name": "x" * 101, "ids": [1], "at": 30}, {"name": "a\nb", "ids": [1], "at": 30}, {"name": "\ud83d", "ids": [1], "at": 30},
                    {"name": "x", "photo": 1, "ids": [1], "at": 30}, {"photo": True, "ids": [1], "at": 30}, {"name": "x", "ids": [1], "at": 1e20},
                    {"name": 5, "ids": [1], "at": 30}, {"name": "x", "ids": [1], "at": True}):
            self.assertEqual(share([bad])[1]["trips"], [photo, new], bad)
        self.assertEqual(share([dict(photo, at=6, extra="../x")])[1]["trips"], [dict(photo, at=6), new])
        before = stored()
        self.assertEqual(share([dict(new, at=99)], device="jiny")[0], 409)
        self.assertEqual(share([dict(new, at=99)], key="spatny")[0], 401)
        self.assertEqual(share("x")[0], 400)
        self.assertEqual(stored(), before)
        many = [{"name": "ž" * 100, "ids": list(range(10 ** 7 + n * 20, 10 ** 7 + n * 20 + 20)), "at": 1000 + n} for n in range(300)]
        self.assertEqual(len(share(many)[1]["trips"]), 302)         # seznam je vetsi nez bezny dotaz
        with open(covers, "w", encoding="utf-8") as f:
            f.write("{")
        self.assertNotEqual(share([new])[0], 200)
        self.assertEqual(stored(), "{")     # poskozeny soubor zustava, jak je

    def test_marks_of_people_are_shared(self):
        self.patch(pl.people_marks, "FILE", os.path.join(os.path.dirname(pl.FILE), "marks.json"))
        self.app.LOCK, self.app.CAT, self.app.write_atomic = threading.RLock(), None, ms.write_atomic
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def share(*rows, device=device):
            code, got = self.ask("/link/marks", {"device": device, "marks": list(rows)}, key)
            return got["marks"] if code == 200 else code
        self.assertEqual(share([1, 5, 1, 10], [1, 6, 1, 11]), [[1, 5, 1, 10], [1, 6, 1, 11]])
        self.assertEqual(share([1, 5, 0, 20], [1, 6, 0, 3]), [[1, 6, 1, 11], [1, 5, 0, 20]])     # novejsi plati, i zruseni
        self.assertEqual(share([1, 5, 1, 20]), [[1, 6, 1, 11], [1, 5, 1, 20]])      # pri stejnem case na obou stranach stejne
        same = share()
        for bad in (5, None, [1, 5, 1], [1, 5, 2, 99], [1, 5, True, 99], ["1", 5, 1, 99], [-1, 5, 1, 99], [1, 5, 1, 1 << 60], [1.5, 5, 1, 99]):
            self.assertEqual(share(bad), same, bad)
        self.assertEqual(share([1, 5, 0, 99], device="jiny"), 409)
        self.assertEqual(self.ask("/link/marks", {"device": device, "marks": "x"}, key)[0], 400)
        self.assertEqual(len(share(*([7, n + 1, 1, 1000 + n] for n in range(3000)))), 3002)

    def test_unknown_groups_are_shared(self):
        self.patch(pl.people_hidden, "FILE", os.path.join(os.path.dirname(pl.FILE), "hidden.json"))
        self.app.LOCK, self.app.CAT, self.app.write_atomic = threading.RLock(), None, ms.write_atomic
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def share(rows, device=device):
            code, got = self.ask("/link/hidden", {"device": device, "faces": rows}, key)
            return got["faces"] if code == 200 else code
        pl.people_hidden.put(self.app, [7], 50)         # "neni to Alena", reklo se ve Studiu
        self.assertEqual(share([[900, 1], [901, 1]]), [[7, 50], [900, 0], [901, 0]])
        self.assertEqual(share([[900, 0], [7, 0]]), [[7, 50], [901, 0]])
        for bad in ("x", [5], [[1]], [["1", 1]], [[0, 1]], [[True, 1]]):
            self.assertEqual(share(bad), 400, bad)
        self.assertEqual((share([], device="jiny"), share([])), (409, [[7, 50], [901, 0]]))

    def test_phone_learns_which_photos_move(self):
        self.patch(pl.motion_store, "store", lambda app: types.SimpleNamespace(overview=lambda: ([5, 9], [7])))
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        self.assertEqual(self.ask("/link/motion", {"device": device}, key), (200, {"ids": [5, 9]}))
        self.assertEqual(self.ask("/link/motion", {"device": "jiny"}, key)[0], 409)

    def test_phone_sees_the_work_and_the_best_of_a_year(self):
        self.link.switch(True)
        key, device = self.pair(), {"device": hashlib.sha256(b"S1").hexdigest()}
        self.patch(pl.work, "brief", lambda app: [{"k": "turn", "run": False, "wait": 2, "why": "night", "until": "23:00", "name": "tajne"}])
        self.assertEqual(self.ask("/link/work", device, key), (200, {"down": False, "jobs": [{"k": "turn", "run": False, "wait": 2, "why": "night", "until": "23:00"}]}))
        self.app.CAT, told = None, []
        self.assertEqual(self.ask("/link/best", dict(device, year=2020), key)[1], {"failed": "empty"})
        self.app.CAT = object()

        def change(app, p):
            told.append(p)
            if p["year"] < 0:
                raise pl.best_year.BestError("Neplatný rok")
            return {"year": 2020, "ids": [1], "count": 60, "videos": True, "edited": False, "of": 9, "others": False}
        self.patch(pl.best_year, "change", change)
        self.assertEqual(self.ask("/link/best", dict(device, year=2020, do="swap", ids=[2], seen=[1, 2], others=True), key),
                         (200, {"year": 2020, "ids": [1], "count": 60, "videos": True, "edited": False, "of": 9}))
        self.assertEqual(told, [{"do": "swap", "year": 2020, "ids": [2], "seen": [1, 2]}])
        self.assertEqual(self.ask("/link/best", dict(device, year=-1), key)[0], 400)
        for path in ("/link/work", "/link/best", "/link/approve", "/link/series", "/link/check"):
            self.assertNotIn(path, pl.EDITS)
            self.assertEqual(self.ask(path, {"device": "x", "do": "list", "year": 2020}, key)[0], 409)

    def test_phone_uses_smart_albums(self):
        self.link.switch(True)
        key, device = self.pair(), {"device": hashlib.sha256(b"S1").hexdigest()}
        self.app.CAT = None
        self.assertEqual(self.ask("/link/smart", dict(device, do="list"), key)[1], {"failed": "empty"})
        self.app.CAT, told = object(), []

        def act(app, p):
            told.append(p)
            if p["do"] == "save":
                raise pl.photo_rule.RuleError("Chybí pravidlo")
            return {"albums": []}
        self.patch(pl.smart_albums, "act", act)
        self.assertEqual(self.ask("/link/smart", dict(device, do="list"), key), (200, {"albums": []}))
        self.assertTrue(told[0]["brief"])
        self.assertEqual(self.ask("/link/smart", dict(device, do="save"), key)[0], 400)
        self.assertEqual(self.ask("/link/smart", {"device": "jiny", "do": "list"}, key)[0], 409)
        self.assertNotIn("/link/smart", pl.EDITS)

    def test_phone_looks_at_the_backup_check(self):
        self.link.switch(True)
        key, device = self.pair(), {"device": hashlib.sha256(b"S1").hexdigest()}
        copy = {"id": 3, "path": "E:\\Fotky", "want": True, "phase": "read", "waiting": None, "job": {"done": 1, "total": 2, "bytes": 3, "all_bytes": 4}, "n": {"missing": 1}, "why": {}, "files": 9,
                "blind": [], "scanned": 1.5, "finished": 0, "error": None, "again": False}

        class Checker:
            def status(self):
                return {"ready": True, "mine": 7, "copies": [copy], "night": None}

            def get(self, cid):
                if cid != 3:
                    raise pl.backup_check.CheckError("neni")
                return copy

            def listing(self, c, state, month=None):
                return {"items": [{"id": 8, "path": "tajne"}]} if month else {"months": [["2020-05", 1]]}
        self.patch(pl.backup_check, "checker", lambda app: Checker())
        self.assertEqual(self.ask("/link/check", device, key)[1], {"ready": True, "mine": 7, "copies": [
            {"id": 3, "path": "E:\\Fotky", "want": True, "phase": "read", "waiting": None, "n": {"missing": 1}, "scanned": 1.5, "finished": 0, "error": None, "done": 1, "total": 2}]})
        self.assertEqual(self.ask("/link/check", dict(device, id=3, state="missing"), key)[1], {"months": [["2020-05", 1]]})
        self.assertEqual(self.ask("/link/check", dict(device, id=3, state="missing", month="2020-05"), key)[1], {"ids": [8]})
        self.assertEqual(self.ask("/link/check", dict(device, id=4, state="missing"), key)[1], {"failed": "gone"})
        self.assertEqual(self.ask("/link/check", dict(device, id=3, state="x"), key)[0], 400)

    def test_phone_goes_through_stamps(self):
        marked = []
        def mark(app, cid, what):
            if cid == 5:
                raise ValueError("Položka neexistuje")
            marked.append((cid, what))
            return {"ok": True}
        self.patch(pl.stamps, "lists", lambda app: {"stamps": [3, 1], "stamped": [2], "unread": 7, "info": {1: [5, 4, 3]}})
        self.patch(pl.stamps, "mark", mark)
        self.app.CAT = None
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        ask = lambda do, **p: self.ask("/link/stamps", dict({"device": device, "do": do}, **p), key)
        self.assertEqual(ask("list"), (200, {"failed": "empty"}))
        self.app.CAT = object()
        self.assertEqual(ask("list"), (200, {"stamps": [3, 1], "stamped": [2], "unread": 7}))
        self.assertEqual(ask("mark", id=3, **{"as": "done"})[0], 200)
        self.assertEqual(ask("mark", id=1, **{"as": "no"})[0], 200)
        for bad in ({"id": 5, "as": "no"}, {"id": "3", "as": "no"}, {"id": 3}, {"id": 3, "as": None}, {"id": True, "as": "no"}):
            self.assertEqual(ask("mark", **bad)[0], 400, bad)
        self.assertEqual(ask("delete")[0], 400)
        self.assertEqual(ask("mark", id=3, device="jiny", **{"as": "no"})[0], 409)
        self.assertEqual(marked, [(3, "done"), (1, "no")])

    def test_phone_learns_what_is_in_the_photos(self):
        pk, started = pl.photo_kinds, []
        seen = {"ready": True, "busy": False, "error": None, "todo": 0, "unread": 2, "rev": 1, "size": {1: 5}, "noface": [1], "stranger": [],
                "kinds": dict({k: [] for k in pk.KINDS}, draw=[1], wa=[2], plain=[3])}
        self.patch(pk, "view", lambda app: seen)
        self.patch(pk, "start", lambda: started.append(1))
        self.app.CAT = None
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        ask = lambda do, **p: self.ask("/link/kinds", dict({"device": device, "do": do}, **p), key)
        self.assertEqual(ask("state"), (200, {"failed": "empty"}))
        self.app.CAT = object()
        want = {"ready": True, "busy": False, "broken": False, "unread": 2, "kinds": dict({k: [] for k in pk.KINDS}, draw=[1])}
        self.assertEqual(ask("start"), (200, want))
        self.assertEqual(started, [])               # neni co zarazovat
        seen["todo"] = 4
        self.assertEqual(ask("state"), (200, want))
        self.assertEqual(started, [])
        self.assertEqual(ask("start"), (200, want))
        self.assertEqual(started, [1])
        self.assertEqual(ask("smazat")[0], 400)
        self.assertEqual(ask("state", device="jiny")[0], 409)

    def test_photo_is_restored_only_the_way_the_page_does_it(self):
        pr, calls = pl.photo_repair, []
        def says(name, answer):
            def f(app, *a):
                calls.append((name,) + a)
                if isinstance(answer, Exception):
                    raise answer
                return answer
            self.patch(pr, name, f)
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def ask(do, **kw):
            return self.ask("/link/repair", dict(kw, do=do), key)
        says("info", {"ready": True, "installer": True, "w": 10, "h": 5, "scales": [1, 2], "scale": 2})
        self.assertEqual(ask("info", id=5, device=device), (200, {"ready": True, "w": 10, "h": 5, "scales": [1, 2], "scale": 2}))
        says("start", {"job": "7"})
        self.assertEqual(ask("start", id=5, device=device, mode="sharp", scale=2, revive=True, lighten=True, dir="C:/")[1], {"job": "7"})
        self.assertEqual(calls[-1], ("start", {"id": 5, "mode": "sharp", "scale": 2, "revive": True, "lighten": True}))
        done = len(calls)
        self.assertEqual((ask("start", id=5, device="jiny")[0], ask("start", id="5", device=device)[0], ask("format")[0]), (409, 400, 400))
        self.assertEqual(ask("save", job="7", strength=101)[0], 400)
        self.assertEqual(self.ask("/link/repair", {"do": "start", "id": 5, "device": device}, "spatny")[0], 401)
        self.assertEqual(len(calls), done)
        says("save", {"cid": 9, "new": True})
        self.assertEqual(ask("save", job="7", strength=70, lang="cs", to="folder", dir="C:/")[1], {"new": True})
        self.assertEqual(calls[-1][1], {"job": "7", "to": "monument", "strength": 70, "lang": "cs"})       # do slozky ne
        says("start", pr.RepairError("Ještě se opravuje jiná fotka"))
        self.assertEqual(ask("start", id=5, device=device), (200, {"failed": "busy"}))
        says("start", pr.RepairError("C:/tajna/cesta"))
        self.assertEqual(ask("start", id=5, device=device), (200, {"failed": "failed"}))

    def test_phone_tells_that_the_device_has_no_storage(self):
        self.link.switch(True)
        key, device, told = self.pair(), self.link.serial(), []
        self.patch(self.app, "WATCH", types.SimpleNamespace(told=lambda: told.append(1), phone=lambda: {"state": "down" if told else "ok"}))
        self.assertEqual(self.ask("/link/monument", {"device": device}, key)[0], 400)
        self.assertEqual(self.ask("/link/monument", {"device": "jiny", "refused": True}, key)[0], 409)
        self.assertEqual(told, [])
        self.assertEqual(self.ask("/link/monument", {"device": device, "refused": True}, key), (200, {"monument": {"state": "down"}}))
        self.assertIn("monument", self.ask("/link/status", {}, key)[1])
        with self.assertRaises(pl.NotAllowed):
            pl._allowed("/link/monument", {"refused": True})

    def test_restored_picture_and_its_trouble_get_to_the_phone(self):
        pr = pl.photo_repair
        self.link.switch(True)
        key = self.pair()
        job = {"id": "7", "phase": "done", "error": None, "dir": os.path.dirname(pl.FILE), "part": 1, "w": 2, "h": 1, "edited": False, "turned": False}
        self.patch(pr, "JOB", job)
        big = os.urandom(3 << 20)
        with open(os.path.join(job["dir"], "after.jpg"), "wb") as f:
            f.write(big)
        c = ssl.create_default_context()
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
        h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=10)
        self.addCleanup(h.close)
        h.request("POST", "/link/repair", json.dumps({"do": "picture", "job": "7", "kind": "after"}), {"Authorization": "Bearer " + key})
        r = h.getresponse()
        self.assertEqual((r.getheader("Content-Type"), r.read()), ("image/jpeg", big))
        self.assertEqual(self.ask("/link/repair", {"do": "picture", "job": "7", "kind": "../phones"}, key), (200, {"failed": "failed"}))
        self.assertEqual(self.ask("/link/repair", {"do": "status", "job": "8"}, key)[1], {"failed": "gone"})
        job.update(phase="error", error="Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.")
        self.assertEqual(self.ask("/link/repair", {"do": "status", "job": "7"}, key)[1]["error"], "memory")

    def test_phone_gets_the_mask_of_its_own_photo_only(self):
        pe, calls = pl.photo_edit, []
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def ask(do, **kw):
            return self.ask("/link/cutout", dict(kw, do=do), key)
        self.patch(pe, "start", lambda app, p, phone=False, people=False: calls.append((p, phone, people)) or {"job": "7", "ai": True, "installer": True})
        self.patch(pe, "ai_ready", lambda: False)
        self.assertEqual(ask("start", id=5, device=device), (200, {"failed": "no_ai"}))
        self.patch(pe, "ai_ready", lambda: True)
        self.assertEqual((ask("start", id=5, device="jiny")[0], ask("start", id="5", device=device)[0]), (409, 400))
        self.assertEqual(calls, [])
        self.assertEqual(ask("start", id=5, device=device, dir="C:/"), (200, {"job": "7"}))
        self.assertEqual(calls, [({"id": 5}, True, True)])
        folder = os.path.dirname(pl.FILE)
        job = {"id": "7", "phone": True, "dir": os.path.join(folder, "7"), "load": {"phase": "load"}, "cut": None, "busy": 0, "proc": None, "closed": False}
        os.makedirs(job["dir"])
        self.patch(pe, "JOBS", {"7": job, "8": dict(job, id="8", phone=False)})
        self.assertEqual(ask("status", job="7")[1], {"phase": "load", "part": 0, "error": None})
        job["load"] = {"phase": "done"}
        self.assertEqual(ask("status", job="7")[1]["phase"], "wait")
        job["cut"] = {"phase": "download", "part": 0.5}
        self.assertEqual(ask("status", job="7")[1], {"phase": "download", "part": 0.5, "error": None})
        self.assertEqual(ask("mask", job="7")[1], {"failed": "failed"})
        job["cut"] = {"phase": "error", "error": "C:/tajna/cesta"}
        self.assertEqual(ask("status", job="7")[1]["error"], "failed")
        job["cut"] = {"phase": "done"}
        with open(os.path.join(job["dir"], "mask.png"), "wb") as f:
            f.write(b"\x89PNGx")
        self.assertEqual(self.ask("/link/cutout", {"do": "mask", "job": "7"}, key, read=bytes), (200, b"\x89PNGx"))
        self.assertEqual([ask(do, job="8")[1] for do in ("status", "mask", "stop")], [{"failed": "gone"}] * 3)
        self.assertEqual(ask("stop", job="7"), (200, {"ok": True}))
        self.assertEqual(list(pe.JOBS), ["8"])
        self.assertEqual(ask("save", job="8")[1], {"failed": "gone"})

    def test_photo_of_the_phone_is_edited_without_a_monument(self):
        self.app.CONFIG["serial"], self.app.CAT = "", None
        self.link.switch(True)
        key, pe = self.pair(), pl.photo_edit
        self.patch(pe, "JOBS", {})
        self.patch(pe, "ai_ready", lambda: True)
        self.patch(pe, "adopt", lambda job, raw: job.update(load={"phase": "done"}))
        self.app.CACHE_DIR = os.path.dirname(pl.FILE)
        self.assertEqual(self.ask("/link/status", {}, key)[1]["device"], "")
        job = self.ask("/link/edit", {"do": "open", "name": "a.jpg", "size": 3}, key)[1]["job"]
        self.assertIn(job, pe.JOBS)
        self.assertEqual(self.ask("/link/edit", {"do": "close", "job": job}, key)[0], 200)

    def test_phone_for_editing_only_gets_nothing_of_the_library(self):
        self.app.CAT = None
        self.link.switch(True)
        full, pe = self.pair(), pl.photo_edit
        self.patch(pe, "JOBS", {})
        self.patch(pe, "ai_ready", lambda: True)
        self.app.CACHE_DIR = os.path.dirname(pl.FILE)
        self.link.new_code(True)
        got = self.ask("/link/pair", {"code": json.loads(self.texts[-1].partition(":")[2])["code"], "name": "Dite"})[1]
        key, mine = got["key"], self.link.serial()
        self.assertEqual(got["device"], "")
        said = self.ask("/link/status", {}, key)[1]
        self.assertEqual((said["device"], said["edits"], said["search"]["done"]), ("", True, 0))
        for path in set(pl.POSTS) - pl.EDITS:       # i kdyby otisk zarizeni znal odjinud
            self.assertEqual(self.ask(path, {"device": mine, "q": "a", "do": "state"}, key)[0], 403, path)
        self.assertEqual(self.ask("/link/edit", {"do": "open", "id": 1, "device": mine}, key)[0], 403)
        self.assertEqual(self.ask("/link/video_part", {}, key)[0], 403)
        job = self.ask("/link/edit", {"do": "open", "name": "a.jpg", "size": 3}, key)[1]["job"]
        self.assertIn(job, pe.JOBS)
        self.assertNotEqual(self.ask("/link/edit_part", {}, key, **{"X-Video": job})[0], 403)
        self.assertEqual(self.ask("/link/app", {}, key)[0], 200)
        # driv sparovany telefon ma dal vsechno a jde prepnout, i po restartu
        self.assertEqual(self.ask("/link/status", {}, full)[1]["device"], mine)
        one, two = self.link.status()["phones"]
        self.assertEqual((bool(one["edits"]), two["edits"]), (False, True))
        self.link.limit(one["id"], True)
        self.link.limit(two["id"], False)
        self.link.stop()
        self.link = self.make()
        self.link.start()
        self.assertEqual(self.ask("/link/status", {}, full)[1]["device"], "")
        self.assertEqual(self.ask("/link/status", {}, key)[1]["device"], mine)
        self.pair()                                 # dalsi obycejny kod uz omezeny neni
        self.assertFalse(self.link.status()["phones"][-1].get("edits"))

    def test_phone_has_its_own_photo_edited(self):
        """Pocita se jen naoko, zbytek je skutecny kod uprav."""
        pe, runs = pl.photo_edit, []
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def ask(do, **kw):
            return self.ask("/link/edit", dict(kw, do=do), key)
        def spawn(kind, job, **spec):
            runs.append((kind, spec))
            if "nahý" in spec.get("text", ""):
                raise pe.EditError("Tohle neudělám: svlečené nebo sexuální obrázky lidí tenhle nástroj nevytváří")
            name = "mask.png" if kind == "cut" else "patch_%d.png" % spec["id"]
            with open(os.path.join(job["dir"], name), "wb") as f:
                f.write(b"\x89PNG" + kind.encode())
            yield dict({"phase": "done"}, **({} if kind == "cut" else dict(x=1, y=2, w=3, h=4, W=40, H=30)))
        def done(step):
            for _ in range(200):
                now = ask("status", job=job, step=step)[1]
                if now["phase"] in ("done", "error", "stopped"):
                    return now
                time.sleep(.01)
        self.patch(pe, "JOBS", {})
        self.patch(pe, "spawn", spawn)
        self.patch(pe, "row", lambda app, cid: {"id": cid, "filename": "a.jpg"})
        self.patch(pe, "fetch", lambda app, job, c: job.update(load={"phase": "done"}))
        self.app.CACHE_DIR = os.path.dirname(pl.FILE)
        self.patch(pe, "ai_ready", lambda: False)
        self.assertEqual(ask("open", id=5, device=device), (200, {"failed": "no_ai"}))
        self.patch(pe, "ai_ready", lambda: True)
        self.assertEqual((ask("open", id=5, device="jiny")[0], ask("open", id="5", device=device)[0]), (409, 400))
        self.patch(pl.qwen_edit, "size", lambda: 11.4)
        self.assertEqual(self.ask("/link/status", {}, key)[1]["qwen"], 11.4)
        job = ask("open", id=5, device=device)[1]["job"]
        self.assertEqual(done("load"), {"phase": "done"})
        self.assertEqual((runs, ask("status", job=job, step="dir")[0], ask("save", job=job)[0]), ([], 400, 400))
        line = {"r": .05, "p": [[.1, .2], [.3, .4]]}
        self.assertEqual(ask("erase", job=job, strokes=[line], after=[])[1], {"ok": True})
        self.assertEqual(done("erase"), dict(phase="done", id=1, x=1, y=2, w=3, h=4, W=40, H=30))
        self.assertEqual(self.ask("/link/edit", {"do": "patch", "job": job, "n": 1}, key, read=bytes), (200, b"\x89PNGerase"))
        self.assertEqual(ask("patch", job=job, n="../1")[1], {"failed": "failed"})
        ask("redraw", job=job, text="zima", keep=False, after=[1])
        self.assertEqual((done("redraw")["id"], runs[-1][1]["keep"], [p["id"] for p in runs[-1][1]["after"]]), (2, False, [1]))
        self.assertNotIn("model", runs[-1][1])
        ask("redraw", job=job, text="nahý", after=[])
        self.assertEqual((done("redraw"), runs[-1][1]["keep"]), ({"phase": "error", "error": "naked"}, True))
        for model in ("qwen", "../x"):
            ask("redraw", job=job, text="nahý", model=model, after=[])
            done("redraw")
            self.assertEqual(runs[-1][1].get("model"), "qwen" if model == "qwen" else None)
        ask("color", job=job, after=[1, 2])
        self.assertEqual(done("color")["id"], 3)
        ask("paint", job=job, strokes=[dict(line, c="#ff0000")], text="loďka", after=[1])
        self.assertEqual((done("paint")["id"], runs[-1][1]["text"], ask("paint", job=job, strokes=[line])[1]), (4, "loďka", {"failed": "empty"}))
        ask("cut", job=job, after=[1])
        self.assertEqual(done("cut"), {"phase": "done"})
        self.assertEqual(self.ask("/link/edit", {"do": "mask", "job": job}, key, read=bytes), (200, b"\x89PNGcut"))
        self.assertEqual([ask("erase", job=job, strokes=s)[1] for s in ([], "x", [dict(line, r=9)])], [{"failed": "empty"}] * 3)
        self.assertEqual(ask("color", job=job, after=[9])[1], {"failed": "gone"})
        self.assertEqual(ask("redraw", job=job, text="x" * 500)[1], {"failed": "long"})
        self.assertEqual(ask("close", job=job), (200, {"ok": True}))
        self.assertEqual(ask("status", job=job, step="cut")[1], {"failed": "gone"})

        # fotka, ktera je jen v telefonu
        raw = b"\xff\xd8\xff" + os.urandom(3000)
        self.assertEqual([ask("open", name=n, size=s)[1] for n, s in (("a.dng", 9), ("a.jpg", 1 << 40), ("a.jpg", 0))],
                         [{"failed": "format"}, {"failed": "large"}, {"failed": "large"}])
        self.assertEqual([ask("open", size=9)[0], ask("open", name="a.jpg", size="9")[0]], [400, 400])
        job = ask("open", name="a.jpg", size=len(raw))[1]["job"]

        def part(start, body, key=key, mark=None):
            c = ssl.create_default_context()
            c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
            h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=10)
            self.addCleanup(h.close)
            h.request("POST", "/link/edit_part", body, {"Authorization": "Bearer " + key, "X-Video": mark or job, "X-From": str(start)})
            r = h.getresponse()
            return r.status, json.loads(r.read())
        self.assertEqual(part(0, raw, key="x")[0], 401)
        self.assertEqual(part(0, raw, mark="7")[1], {"failed": "gone"})
        self.assertEqual(part(0, raw[:1000])[1], {"from": 1000})
        self.assertEqual(part(0, raw[:1000])[1], {"from": 1000})        # ztracena odpoved, nic se nepridalo dvakrat
        self.assertEqual(ask("erase", job=job, strokes=[line])[1], {"failed": "failed"})
        self.assertEqual(ask("status", job=job, step="load")[1]["phase"], "send")
        self.assertEqual(part(1000, raw[1000:])[1], {"from": len(raw)})
        self.assertEqual(done("load"), {"phase": "done"})
        with open(os.path.join(pe.JOBS[job]["dir"], "source.jpg"), "rb") as f:
            self.assertEqual(f.read(), raw)
        self.assertEqual(ask("erase", job=job, strokes=[line])[1], {"ok": True})
        self.assertEqual(done("erase")["id"], 1)

    def test_every_trouble_still_exists(self):
        with open(os.path.join(pl.APP_DIR, "photo_edit.py"), encoding="utf-8") as f:
            source = f.read()
        for text in pl.CUTOUT_TROUBLE:
            self.assertIn('EditError("' + text + '"', source)
        for name in ("edit_worker.py", "text_edit.py", "repair_worker.py"):
            with open(os.path.join(pl.APP_DIR, name), encoding="utf-8") as f:
                source += f.read()
        for text in pl.EDIT_TROUBLE:
            self.assertIn('"' + text + '"', source)
        source = ""
        for name in ("photo_repair.py", "repair_worker.py"):
            with open(os.path.join(pl.APP_DIR, name), encoding="utf-8") as f:
                source += f.read().split("JS = r")[0]
        for text in pl.REPAIR_TROUBLE:
            self.assertIn('"' + text + '"', source)
        source = ""
        for name in ("highlights.py", "monument_studio.py"):
            with open(os.path.join(pl.APP_DIR, name), encoding="utf-8") as f:
                source += f.read()
        for text in pl.FILM_TROUBLE:
            self.assertRegex(source, r'(FilmError|OpError)\("' + re.escape(text) + '"')

        source = ""
        for name in ("video_compress.py", "quick_import.py"):
            with open(os.path.join(pl.APP_DIR, name), encoding="utf-8") as f:
                source += f.read()
        for text in pl.COMPRESS_TROUBLE:
            self.assertRegex(source, r'((CompressError|Unavailable|BackupError|NotFiled)\(|LOG = )"' + re.escape(text) + '[":]')
        for text in pl.COMPRESS_REASON:
            self.assertRegex(source, r'((CompressError|NotFiled)\(|(CUT|BROKEN|RUIN) = )"' + re.escape(text))
        self.assertEqual([pl._compress_reason(t) for t in (pl.video_compress.CUT, pl.video_compress.BROKEN, pl.video_compress.RUIN, "C:/tajna")], ["cut", "broken", "ruin", None])

    def test_phone_settles_more_videos_at_once(self):
        told = []
        c = types.SimpleNamespace(jobs={1: {"state": "error"}, 2: {"state": "send"}, 3: {"state": "error"}}, retry=lambda i: told.append(["retry", i]), discard=lambda i: told.append(["discard", i]),
                                  replace=lambda ids: told.append(["replace", ids]))
        self.app.get_compress, self.app.OpError = lambda: c, ms.OpError
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        ask = lambda do, **p: self.ask("/link/compress", dict({"device": device, "do": do}, **p), key)[0]
        self.assertEqual(ask("retry", ids=[1, 2, 3, 4], state="error"), 200)
        self.assertEqual(told, [["retry", 1], ["retry", 3]])
        self.assertEqual(ask("discard", ids=[2], state="send"), 200)
        self.assertEqual(told[2:], [["discard", 2]])
        for bad in ({"ids": []}, {"ids": [1]}, {"ids": [1], "state": ""}, {"ids": list(range(101)), "state": "error"}, {"ids": "1", "state": "error"}):
            self.assertEqual(ask("discard", **bad), 400, bad)
        self.assertEqual(ask("replace", ids=[1, 3], state="ready"), 400)        # original se nahrazuje jen po jednom
        self.assertEqual(len(told), 3)

    def test_film_is_made_only_the_way_the_page_does_it(self):
        folder = os.path.dirname(pl.FILE)
        path, big, calls = os.path.join(folder, "Rovinj.mp4"), os.urandom(3 << 20), []
        with open(path, "wb") as f:
            f.write(big)
        films = [{"path": path, "name": "Rovinj", "cover": 5, "seconds": 31.6, "made": 9}, {"path": path + "x", "name": "Pryč", "cover": 1, "seconds": 1, "made": 1}]
        job = {"id": "7", "phase": "render", "done": 1, "total": 4, "skipped": [[5, "C:/tajna"]], "finished": False, "cancel": False, "error": "", "path": ""}
        studio = types.SimpleNamespace(job=job, films=lambda: films, music=lambda: "a.mp3")
        def start(p):
            calls.append(p)
            if p["ids"] == [1]:
                raise ms.OpError("Na sestřih je tu málo fotek")
            return {"job": "8"}
        self.app.__dict__.update(OpError=ms.OpError, get_films=lambda: studio, film_status=lambda: {"dir": "/videa"}, film_start=start,
                                 film_plan=lambda p: calls.append(p) or {"picks": [{"id": 1, "v": 0, "text": ""}], "of": 9, "seconds": 5, "check": [1]})
        self.patch(pl.ffmpeg_tool, "find", lambda: ("ffmpeg", "ffprobe"))
        self.link.switch(True)
        key, device = self.pair(), self.link.serial()
        def ask(do, **kw):
            return self.ask("/link/film", dict(kw, do=do), key)
        state = ask("state", device=device)[1]
        self.assertNotIn(folder, json.dumps(state))        # cesty v pocitaci telefon nezajimaji
        self.assertNotIn("tajna", json.dumps(state))
        film = state["films"][0]
        self.assertEqual([(f["name"], f["cover"], f["seconds"], f["size"]) for f in state["films"]], [("Rovinj", 5, 32, len(big))])
        self.assertEqual((state["ready"], state["song"], state["job"]["skipped"], state["job"]["film"]), (True, "a.mp3", 1, None))
        job.update(finished=True, path=path)
        self.assertEqual(ask("state", device=device)[1]["job"]["film"], film["key"])
        job["error"] = "C:/tajna"
        self.assertEqual(ask("state", device=device)[1]["job"]["error"], "failed")

        self.assertEqual(ask("plan", device=device, year=2023, seconds=60, clips=True, lang="cs", others=True)[1], {"picks": [{"id": 1, "v": 0, "text": ""}], "of": 9, "seconds": 5})
        self.assertEqual(calls[-1], {"lang": "cs", "year": 2023, "others": False, "seconds": 60, "clips": True, "skip": []})
        many = list(range(10 ** 7, 10 ** 7 + 20000))
        self.assertEqual(ask("plan", device=device, ids=many, seconds=60)[0], 200)
        self.assertEqual(calls[-1]["ids"], many)
        self.assertEqual(ask("start", device=device, ids=[1, 2], title=" a\nb\ud83d", subtitle=5, texts=True, dir="C:/Windows", music=True)[1], {"job": "8"})
        self.assertEqual(calls[-1], {"lang": "", "ids": [1, 2], "dir": folder, "music": True, "texts": True, "title": "ab", "subtitle": ""})
        films.clear()
        self.assertEqual(ask("start", device=device, ids=[1]), (200, {"failed": "few"}))
        self.assertEqual(calls[-1]["dir"], "/videa")
        done = len(calls)
        for bad in (dict(do="plan", ids=[1], seconds=9999), dict(do="plan", ids=["1"], seconds=60), dict(do="plan", seconds=60), dict(do="start", year=2023), dict(do="open")):
            self.assertEqual(ask(device=device, **bad)[0], 400, bad)
        self.assertEqual(ask("start", device="jiny", ids=[1, 2])[0], 409)
        self.assertEqual(self.ask("/link/film", {"do": "state", "device": device}, "spatny")[0], 401)
        self.assertEqual(len(calls), done)
        ask("stop", job="6")
        self.assertFalse(job["cancel"])
        ask("stop", job="7")
        self.assertTrue(job["cancel"])

        # stazeni, i od mista, kde se prerusilo
        films.append({"path": path, "name": "Rovinj", "cover": 5, "seconds": 31.6, "made": 9})
        def fetch(**kw):
            c = ssl.create_default_context()
            c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
            h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=10)
            self.addCleanup(h.close)
            h.request("POST", "/link/film", json.dumps(dict(kw, do="file")), {"Authorization": "Bearer " + key})
            r = h.getresponse()
            return r.getheader("Content-Type"), r.read()
        self.assertEqual(fetch(key=film["key"]), ("video/mp4", big))
        self.assertEqual(fetch(key=film["key"], **{"from": len(big) - 5}), ("video/mp4", big[-5:]))
        self.assertEqual(ask("file", key=film["key"], **{"from": len(big)})[0], 400)
        for other in (path, "../phones.json", None):
            self.assertEqual(ask("file", key=other), (200, {"failed": "gone"}))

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
                         {"version": 1, "device": hashlib.sha256(b"S1").hexdigest(), "search": {"describe": True, "done": {"look": [3, 5]}}, "qwen": pl.qwen_edit.size(),
                          "monument": {"state": "ok"}})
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
                         {"text": [{"id": 1}], "speech": [{"id": 2, "t": 3.5}], "years": [2021]})
        self.assertEqual(self.ask("/link/look", {"q": "pes", "lang": "cs"}, key)[1], {"hits": [[7, 4.0, 0], [8, 2.5, 12.0]]})

        def broken(q, lang):
            raise RuntimeError("Hledání popisem neodpovědělo")
        self.patch(pl.ai_search, "find_look", broken)
        self.assertEqual(self.ask("/link/look", {"q": "pes"}, key), (503, {}))

    def test_foreign_addresses_are_refused_and_a_silent_client_blocks_nobody(self):
        self.link.switch(True)
        ok = lambda ip: self.link.server.verify_request(None, (ip, 1))
        self.assertTrue(all(map(ok, ("10.10.10.4", "192.168.0.9", "172.31.0.1", "127.0.0.1"))))
        self.assertFalse(any(map(ok, ("8.8.8.8", "172.32.0.1", "100.64.0.1", "193.168.0.9"))))
        with socket.create_connection(("127.0.0.1", self.link.port)):
            self.assertEqual(self.ask("/link/hello", None, None, "GET")[0], 200)

    def test_nothing_but_the_greeting_answers_without_pairing(self):
        self.link.switch(True)
        for path in list(pl.POSTS) + ["/", "/api/config", "/api/phones_code", "/phones.json", "/phone_link.pem"]:
            self.assertEqual(self.ask(path, {"q": "a"})[0], 401)
            self.assertEqual(self.ask(path, None, None, "GET")[0], 404)
        for method in ("PUT", "DELETE", "HEAD", "OPTIONS"):
            c = ssl._create_unverified_context()
            h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=5)
            h.request(method, "/link/find")
            self.assertEqual(h.getresponse().status, 501)
            h.close()
        # hodne zanoreny JSON a nesmyslny kod nic neshodi
        self.assertEqual(self.ask("/link/pair", {"code": "\ud800"})[0], 403)
        self.assertEqual(self.ask("/link/pair", {"code": ["x"]})[0], 403)
        deep = "[" * 4000
        c = ssl._create_unverified_context()
        h = http.client.HTTPSConnection("127.0.0.1", self.link.port, context=c, timeout=5)
        h.request("POST", "/link/pair", deep)
        self.assertEqual(h.getresponse().status, 400)
        h.close()

    def test_only_encrypted_and_modern(self):
        self.link.switch(True)
        with socket.create_connection(("127.0.0.1", self.link.port), 5) as s:
            s.sendall(b"GET /link/hello HTTP/1.0\r\n\r\n")
            try:
                self.assertNotIn(b"version", s.recv(200))
            except ConnectionError:
                pass
        old = ssl._create_unverified_context()
        old.set_ciphers("ALL:@SECLEVEL=0")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            old.minimum_version, old.maximum_version = ssl.TLSVersion.TLSv1, ssl.TLSVersion.TLSv1_1
        with socket.create_connection(("127.0.0.1", self.link.port), 5) as s, self.assertRaises((ssl.SSLError, ConnectionError)):
            old.wrap_socket(s)

    def open(self):
        s = ssl._create_unverified_context().wrap_socket(socket.create_connection(("127.0.0.1", self.link.port), 5))
        self.addCleanup(s.close)
        return s

    def test_slow_sender_is_cut_off_and_one_address_cannot_take_everything(self):
        self.patch(pl, "ASK_LIFE", 1)
        self.link.switch(True)
        slow = [self.open() for _ in range(pl.MOST_FROM_ONE)]
        with self.assertRaises(OSError):
            self.ask("/link/hello", None, None, "GET")
        self.assertTrue(self.link.server.free.acquire(blocking=False))     # na jine adresy misto zbylo
        self.link.server.free.release()
        began = time.monotonic()
        try:
            while time.monotonic() - began < 5:
                slow[0].sendall(b"P")           # po bajtech, kazdy vcas
                time.sleep(.1)
            self.fail("neodpojeno")
        except OSError:
            pass
        time.sleep(.3)
        self.assertEqual(self.ask("/link/hello", None, None, "GET")[0], 200)
        self.assertEqual(self.link.server.busy, {})

    def test_phone_dropped_or_link_turned_off_during_a_question_gets_nothing(self):
        self.link.switch(True)
        key = self.pair()

        def dropped(q, lang):
            self.link.drop(self.link.phones[0]["id"])
            return [[7, 4.0, 0]]
        self.patch(pl.ai_search, "find_look", dropped)
        self.assertEqual(self.ask("/link/look", {"q": "pes"}, key), (401, {}))
        key, s = self.pair(), self.open()
        self.link.switch(False)
        body = b'{"q": "pes"}'
        s.sendall(b"POST /link/status HTTP/1.0\r\nAuthorization: Bearer " + key.encode() + b"\r\nContent-Length: %d\r\n\r\n" % len(body) + body)
        try:
            self.assertEqual(s.recv(100), b"")
        except OSError:
            pass

    def test_answer_may_take_longer_than_the_question(self):
        self.patch(pl, "ASK_LIFE", 1)
        self.link.switch(True)
        key = self.pair()
        self.patch(pl.ai_search, "find_look", lambda q, lang: time.sleep(1.6) or [[7, 4.0, 0]])
        self.assertEqual(self.ask("/link/look", {"q": "pes"}, key)[1], {"hits": [[7, 4.0, 0]]})

    def test_damaged_file_turns_it_off_and_is_kept(self):
        with open(pl.FILE, "w") as f:
            f.write('{"on": true, "pho')
        self.link = self.make()
        self.link.start()
        self.assertIsNone(self.link.server)
        self.assertRaises(pl.LinkError, self.link.switch, True)
        self.assertEqual(self.saved(), '{"on": true, "pho')
        with open(pl.FILE, "w") as f:
            f.write("[]")
        self.assertTrue(self.make().broken)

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
