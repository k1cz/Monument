"""Cteni ze sitove slozky: misto Samby je mistni slozka, prihlaseni do Windows je nahrazene."""
import calendar, hashlib, json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import original_read                    # noqa: E402
import pc_backup                        # noqa: E402
import quick_import                     # noqa: E402
import share_read as sr                 # noqa: E402
import test_compress                    # noqa: E402
import video_compress as vc             # noqa: E402

NET = "\\\\nas\\Photos"


class ShareVideoTest(unittest.TestCase):
    video, state, setUpCompress, tearDown = (getattr(test_compress.CompressTest, k) for k in ("video", "state", "setUp", "tearDown"))
    setUpDevice, tearDownDevice = test_compress.CompressTest.setUpDevice, test_compress.CompressTest.tearDownDevice
    make, ids, trashed = (getattr(test_compress.CompressTest, k) for k in ("make", "ids", "trashed"))

    def setUp(self):
        self.setUpCompress()
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = d.name
        for obj, k, v in ((original_read, "PAUSE", 0), (original_read, "WAITS", (0,)), (original_read, "PART", 2000), (sr, "PROBE", 500)):
            p = mock.patch.object(obj, k, v)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.dict(ms.CONFIG, {"share": {"on": True, "path": self.root}})
        p.start()
        self.addCleanup(p.stop)
        self.raw = self.dev.files[1]
        self.name = ms.CAT.tables["content"][1]["filename"]

    def put(self, raw, *where):
        folder = os.path.join(self.root, "Users", *where)
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, self.name)
        with open(path, "wb") as f:
            f.write(raw)
        return path

    def before(self):
        return {os.path.join(d, f): os.stat(os.path.join(d, f)).st_mtime_ns for d, _, fs in os.walk(self.root) for f in fs}

    def test_video_is_read_from_the_folder_and_nothing_is_written(self):
        self.put(bytes(len(self.raw)), "Alfa", "Aparat", "2024", "05")      # stejne jmeno i velikost, jiny obsah
        self.put(self.raw, "Beta", "Mobil", "2023", "11")
        files, seen = self.before(), []

        def look():
            with open(os.path.join(self.c.home(1), "source.mp4"), "rb") as f:
                seen.append(f.read())
        self.tool.during = look
        self.dev.reads, notes = [], []
        with mock.patch.object(vc.studio_log, "note", lambda kind, text, key=None: notes.append(text)):
            self.make()
            job = dict(self.c.jobs[1])
            self.c.discard(1)
            self.c.jobs[1] = job
        self.assertIn("1: original read, 9000 B from byte 0, source share", notes[0])
        self.assertIn("9000 -> 3030 B", notes[2])
        self.assertIn("removed from the queue in state ready, source share, 9000 -> 3030 B, score 95.4", notes[-1])
        self.assertEqual((self.state(), self.c.jobs[1]["via"], seen[0]), (vc.READY, "share", self.raw))
        self.assertEqual(len(self.dev.reads), 1 + 3)    # ze zarizeni jen maly kousek na porovnani a konec souboru (Log), ten tu po 2000 B
        a, b = map(int, self.dev.reads[-1][6:].split("-"))
        self.assertEqual(b - a + 1, 500)
        self.assertEqual(self.before(), files)

    def test_right_year_is_tried_in_all_cameras_first_without_listing_months(self):
        for where in (("Alfa", "Aparat", "2019", "05"), ("Alfa", "Aparat 2", "2024", "05"), ("Alfa", "Aparat", "2024", "06")):
            self.put(self.raw, *where)
        listed, real = [], sr.names
        with mock.patch.object(sr, "names", lambda p: listed.append(p) or real(p)):
            found = list(ms.SHARE.candidates(self.name, len(self.raw), "Alfa", "Aparat", 2024))
        users = os.path.join(self.root, "Users")
        self.assertEqual([os.path.relpath(p, users).split(os.sep)[1:4] for p in found],
                         [["Aparat", "2024", "06"], ["Aparat 2", "2024", "05"], ["Aparat", "2019", "05"]])
        self.assertLess(max(os.path.relpath(p, users).count(os.sep) for p in listed), 3)

    def test_missing_file_or_folder_falls_back_and_says_why(self):
        os.makedirs(os.path.join(self.root, "Users"))
        self.dev.reads = []
        with ms.CompressDevice().open(1) as r:
            self.assertEqual((r.via, r.why, r.read()), ("direct", "Soubor v síťové složce není", self.raw))
        ms.CONFIG["share"]["path"] = os.path.join(self.root, "nic")
        with ms.CompressDevice().open(1) as r:
            self.assertIn("není dostupná", r.why)
        ms.CONFIG["share"]["on"] = False
        with ms.CompressDevice().open(1) as r:
            self.assertEqual((r.via, r.why), ("direct", None))
        ms.CONFIG["share"].update(on=True, path=self.root)
        with mock.patch.object(sr, "FIND_LIMIT", 0.1), mock.patch.object(sr, "names", lambda p: threading.Event().wait(1) or []):
            with ms.CompressDevice().open(1) as r:
                self.assertEqual(r.why, "Síťová složka neodpovídá")

    def test_folder_that_goes_silent_is_resumed_later(self):
        self.put(self.raw, "Alfa", "Aparat", "2024", "05")
        real, broken = sr.read_range, [True]

        def read(path, start, size):
            if start >= 4000 and size > 500 and broken[0]:
                raise OSError("network name is no longer available")
            return real(path, start, size)
        with mock.patch.object(sr, "read_range", read):
            self.make()
            source = os.path.join(self.c.home(1), "source.mp4")
            self.assertEqual((self.state(), os.path.getsize(source)), (vc.QUEUED, 4000))
            self.assertTrue(self.c.status()["resting"])
            broken[0], self.c.resting = False, 0
            ms.HEALTH.note(True)
            while self.c.work(vc.QUEUED, self.c.make):
                pass
        self.assertEqual((self.state(), self.c.jobs[1]["via"]), (vc.READY, "share"))

    def big(self, size=6000, name="VID_9.mp4"):
        """Slozka QuickImport, ze ktere si zarizeni po zavreni bere soubory, a video, ktere vcelku neprojde."""
        quick, src = os.path.join(self.root, "QuickImport"), os.path.join(self.root, name)
        for d in (quick, os.path.join(self.root, "Users")):
            os.makedirs(d, exist_ok=True)
        with open(src, "wb") as f:
            f.write(os.urandom(size))
        self.swallow = False

        def sync():
            for n in os.listdir(quick):
                with open(os.path.join(quick, n), "rb") as f:
                    raw = f.read()
                os.remove(os.path.join(quick, n))
                if not self.swallow:
                    self.dev.store(n, raw, True)
            return real()
        real = ms.sync
        for obj, k, v in ((ms, "sync", sync), (pc_backup, "WHOLE", 5000), (sr, "WRITE", 1000), (quick_import, "WAITS", (0, 0)),
                          (ms.QUICK, "file", os.path.join(self.root, "quick_import.json"))):
            p = mock.patch.object(obj, k, v)
            p.start()
            self.addCleanup(p.stop)
        self.dev.calls.clear()
        return src, quick

    def upload(self, src, **kw):
        return pc_backup.upload(src, os.path.getsize(src), 1000, ms.backup_send, **kw)

    def uploads(self):
        return [p for m, p, _ in self.dev.calls if m == "UPLOAD"]

    def test_large_video_goes_through_quick_import(self):
        src, quick = self.big()
        seen = []
        cid, fresh = self.upload(src, progress=seen.append)
        with open(src, "rb") as f:
            self.assertEqual((fresh, self.dev.files[cid], self.uploads()), (True, f.read(), []))
        self.assertEqual((seen, os.listdir(quick), os.path.exists(ms.QUICK.file)), ([1000, 2000, 3000, 4000, 5000, 6000], [], False))
        self.assertEqual(self.upload(src), (cid, False))        # stejne by zarizeni beze slova zahodilo
        self.assertEqual(seen[-1], 6000)
        ms.CONFIG["share"]["path"] = os.path.join(self.root, "Users")
        self.assertEqual(ms.SHARE.import_dir(), quick)

    def test_everything_goes_through_the_folder_when_it_is_set(self):
        src, _ = self.big(size=800, name="IMG_2.jpg")
        self.assertFalse(pc_backup.ALL())
        self.upload(src)
        self.assertEqual(len(self.uploads()), 1)
        src, _ = self.big(size=900, name="IMG_3.jpg")
        ms.CONFIG["share"]["all"] = True
        cid, fresh = pc_backup.upload(src, 900, 1700000000, ms.backup_send)
        self.assertEqual((fresh, self.uploads()), (True, []))
        # zarizeni datum nedostalo, doplni se
        wall = calendar.timegm(time.localtime(1700000000))
        self.assertEqual(ms.CAT.tables["content"][cid]["taken_at"], wall)
        ms.CAT.tables["content"][cid].update(taken_at=1800000000, stored_at=1800000000)     # cas zarazeni misto data
        ms.share_date(cid, 1700000000)
        self.assertEqual(ms.CAT.tables["content"][cid]["taken_at"], wall)
        # bez slozky se jinudy neposila, opravene soubory pres ni nejdou
        with open(src, "ab") as f:
            f.write(b"x")
        with mock.patch.object(ms.SHARE, "import_dir", side_effect=OSError("off")), self.assertRaises(pc_backup.BackupError):
            self.upload(src)
        self.assertEqual(self.uploads(), [])
        self.upload(src, share=False)
        self.assertEqual(len(self.uploads()), 1)
        ms.CONFIG["share"]["on"] = False
        self.assertFalse(pc_backup.ALL())

    def test_photo_the_library_has_is_not_copied_again(self):
        src, quick = self.big(name="IMG_1.jpg")
        with open(src, "rb") as f:
            raw = f.read()
        mark = hashlib.sha1(raw).hexdigest()
        cid, fresh = ms.QUICK.send(src, 6000, sha1=mark)
        self.assertEqual((fresh, self.dev.files[cid]), (True, raw))
        ms.CAT.tables["content"][cid].update(filename="jine.jpg", checksum=mark)        # dorazila mezitim primo z telefonu
        with mock.patch.object(ms.SHARE, "drop", side_effect=AssertionError("nema se kopirovat")):
            self.assertEqual(ms.QUICK.send(src, 6000, sha1=mark), (cid, False))

    def test_incomplete_copy_goes_to_the_trash(self):
        src, quick = self.big()
        real, sent = os.remove, []

        def remove(path):       # zarizeni si zavreny soubor vezme driv, nez ho Studio stihne smazat
            if os.path.dirname(path) == quick and sys._getframe(1).f_code.co_name != "sync":
                raise PermissionError("in use")
            real(path)
        with mock.patch.object(os, "remove", remove), self.assertRaises(InterruptedError):
            self.upload(src, progress=sent.append, stop=lambda: len(sent) >= 3)
        half = [r for r in ms.CAT.tables["content"].values() if r["filename"] == "VID_9.mp4"]
        self.assertEqual([(r["filesize"], bool(r.get("deleted_at"))) for r in half], [(3000, True)])
        self.assertFalse(os.path.exists(ms.QUICK.file))
        self.assertTrue(self.upload(src)[1])

    def test_crash_during_copy_is_cleaned_before_next_one(self):
        src, quick = self.big()
        with open(src, "rb") as f:
            raw = f.read()
        ms.sync()
        with open(ms.QUICK.file, "w", encoding="utf-8") as f:
            json.dump({"name": "VID_9.mp4", "size": 6000, "path": src, "after": max(ms.CAT.tables["content"])}, f)
        self.dev.store("VID_9.mp4", bytes(2500), True)          # tohle neni nase, stejny ma jen nazev
        ms.QUICK.clean()
        self.assertEqual(self.trashed(), [])
        with open(ms.QUICK.file, "w", encoding="utf-8") as f:
            json.dump({"name": "VID_9.mp4", "size": 6000, "path": src, "after": max(ms.CAT.tables["content"])}, f)
        self.dev.store("VID_9.mp4", raw[:2000], True)
        ready = iter((False, True))
        with mock.patch.object(quick_import, "PAUSE", 0):
            ms.QUICK.recover(lambda: next(ready))           # po startu Studia
        self.assertEqual((len(self.trashed()), os.path.exists(ms.QUICK.file)), (1, False))
        cid, fresh = self.upload(src)
        self.assertEqual((fresh, self.dev.files[cid] == raw, len(self.trashed())), (True, True, 1))

    def test_video_that_was_not_filed_is_not_sent_again(self):
        src, _ = self.big()
        self.swallow = True
        with self.assertRaises(quick_import.NotFiled):
            self.upload(src)
        self.assertEqual(self.uploads(), [])

    def test_without_quick_import_large_video_goes_in_parts(self):
        src, quick = self.big()
        os.rmdir(quick)
        self.assertTrue(self.upload(src)[1])
        self.assertEqual(set(self.uploads()), {"content/chunk"})
        ms.CONFIG["share"]["on"] = False
        self.assertFalse(self.upload(src)[1])

    def test_page_never_gets_the_password(self):
        with mock.patch.object(sr, "protect", lambda p: "zasifrovane"), mock.patch.object(sr.Share, "check", lambda s: False):
            out = ms.share_save({"on": True, "path": "smb://nas/Photos/", "user": "ja", "password": "tajne"})
            with open(ms.CONFIG_FILE, encoding="utf-8") as f:
                saved = f.read()
            self.assertEqual((out["path"], out["password"], out["user"]), (NET, True, "ja"))
            self.assertEqual(json.loads(saved)["share"]["secret"], "zasifrovane")
            self.assertNotIn("tajne", saved + str(out))
            self.assertNotIn("zasifrovane", str(out) + str(sr.view(ms.CONFIG)) + str(ms.compress_status()))
            ms.share_save({"on": True, "path": NET, "user": "ja"})                      # heslo zustava
            self.assertEqual(ms.CONFIG["share"]["secret"], "zasifrovane")
            for changed in ({"path": "\\\\jiny\\Photos", "user": "ja"}, {"path": NET, "user": "on"}):
                with self.assertRaises(sr.ShareError):                                  # jinam se neposle
                    ms.share_save(dict(changed, on=True))
            ms.share_save({"on": True, "path": NET, "user": ""})
            self.assertNotIn("secret", ms.CONFIG["share"])


class SignInTest(unittest.TestCase):
    def share(self, code, **kw):
        calls = []
        for k, v in (("sign_in", lambda *a: calls.append(a) or code), ("unprotect", lambda s: s[::-1])):
            p = mock.patch.object(sr, k, v)
            p.start()
            self.addCleanup(p.stop)
        return sr.Share(lambda: dict({"path": NET + "\\Users", "user": "ja", "secret": "olseh"}, **kw)), calls

    def test_sign_in(self):
        s, calls = self.share(0)
        self.assertEqual((s.connect(), s.connect()), (False, False))
        self.assertEqual(calls, [(NET, "ja", "heslo")])     # jednou a jen ke sdileni
        self.assertTrue(self.share(sr.OTHER_LOGIN)[0].connect())
        for code, text in ((1326, "nepřijal"), (53, "není dostupná")):
            with self.assertRaisesRegex(sr.ShareError, text):
                self.share(code)[0].connect()
        s, calls = self.share(0, user="")
        s.connect()
        self.assertEqual(calls, [])                         # bez jmena plati prihlaseni Windows

    def test_addresses(self):
        for text in ("smb://nas/Photos/", "//nas/Photos", '"\\\\nas\\Photos\\"', NET):
            self.assertEqual(sr.clean_path(text), NET)
        self.assertEqual((sr.server(NET), sr.server("/mnt/x")), ("nas", None))

    def test_silent_folder_can_be_stopped(self):
        with self.assertRaises(InterruptedError):
            sr.limited(lambda: time.sleep(2), 60, lambda: True)

    @unittest.skipUnless(os.name == "nt", "jen Windows")
    def test_password_round_trip(self):
        secret = sr.protect("Příliš žluťoučký")
        self.assertNotIn("Příliš", secret)
        self.assertEqual(sr.unprotect(secret), "Příliš žluťoučký")


if __name__ == "__main__":
    unittest.main()
