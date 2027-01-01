"""Kontrola zaloh: porovnani katalogu s vymyslenou kopii. Kopie se jen cte a zarizeni se nikdo na nic nepta."""
import hashlib
import json
import os
import struct
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import backup_check as bc               # noqa: E402
import monument_studio as ms            # noqa: E402
import night                            # noqa: E402
import test_studio                      # noqa: E402
from fake_monument import OTHER         # noqa: E402
from pc_backup import name_key          # noqa: E402

DAY = "2024-05-01 10:00:00"


def jpeg(fill, date=DAY, size=3000, end=b"\xff\xd9"):
    """JPEG s datem v EXIF a obrazovymi daty ze znaku fill."""
    tiff = (b"II*\0" + struct.pack("<I", 8) + struct.pack("<HHHII", 1, 0x8769, 4, 1, 26) + b"\0" * 4 +
            struct.pack("<HHHII", 1, 0x9003, 2, 20, 44) + b"\0" * 4 + date.replace("-", ":").encode() + b"\0")
    exif = b"Exif\0\0" + tiff
    return b"\xff\xd8\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif + b"\xff\xda\0\4\0\0" + fill * size + end


def box(kind, body=b""):
    return struct.pack(">I", len(body) + 8) + kind + body


def mp4(fill, size=3000):
    return box(b"ftyp", b"isom") + box(b"mdat", fill * size) + box(b"moov", box(b"mvhd", bytes(20)))


class BrokenTest(unittest.TestCase):
    def check(self, data, name):
        import io
        return bc.broken(io.BytesIO(data), len(data), name)

    def test_only_visible_damage_counts(self):
        ok, film = jpeg(b"a"), mp4(b"v")
        for data, name, want in (
                (ok, "a.jpg", None), (ok + b"trailer of a phone", "a.jpg", None), (ok[:-500], "a.jpg", "cut"),
                (ok[:1000] + bytes(len(ok) - 1000), "a.jpg", "cut"), (ok[:30], "a.jpg", "cut"), (b"", "a.jpg", "empty"),
                (bytes(5000), "a.cr2", "zeros"), (b"something else entirely", "a.jpg", None), (b"II*\0data", "a.dng", None),
                (film, "a.mp4", None), (film[:-40], "a.mp4", "cut"), (film[:500], "a.mp4", "cut"),
                (film[:500] + bytes(len(film) - 500), "a.mp4", "cut"), (film + b"junk", "a.mp4", None),
                (box(b"ftyp", b"heic") + box(b"meta", b"x") + box(b"mdat", b"y" * 50), "a.heic", None),
                (box(b"ftyp", b"heic") + box(b"meta", b"x") + box(b"mdat", b"y" * 50)[:-9], "a.heic", "cut"),
                (test_studio.png(1), "a.png", None), (test_studio.png(1)[:-14], "a.png", "cut")):
            self.assertEqual(self.check(data, name), want, (name, len(data)))

    def test_folder_on_the_monument_is_not_another_copy(self):
        config = {"host": "10.10.10.212", "share": {"path": "\\\\mybox\\Users"}}
        with mock.patch.object(bc.socket, "gethostbyname", lambda h: {"nas": "10.10.10.9", "box2": "10.10.10.212"}[h]):
            for path, want in (("\\\\10.10.10.212\\Users", True), ("\\\\MYBOX\\x", True), ("\\\\box2\\x", True),
                               ("\\\\?\\UNC\\10.10.10.212\\Users", True), ("\\\\nas\\photos", False), ("/mnt/disk", False)):
                self.assertEqual(bc.on_device(path, config), want, path)


class CheckTest(unittest.TestCase):
    setUpDevice, tearDownDevice = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def setUp(self):
        self.setUpDevice()
        self.disk = os.path.join(self.tmp.name, "disk")
        os.makedirs(self.disk)
        for obj, name, value in ((ms, "BACKUP", None), (ms, "COMPRESS", None), (ms, "BACKUP_FILE", os.path.join(self.tmp.name, "backup.json")),
                                 (ms.file_fix, "FIXER", None), (ms, "FRESH", None), (bc, "CHECKER", None), (bc, "TICK", 0.01), (bc, "RETRY", 0),
                                 (night, "NIGHT", None)):
            if hasattr(obj, name):
                p = mock.patch.object(obj, name, value)
                p.start()
                self.addCleanup(p.stop)
        self.k = bc.checker(ms)

    def tearDown(self):
        for c in list(self.k.copies):
            self.k.stop(c)
        self.wait(lambda: not self.k.thread)
        self.tearDownDevice()

    def wait(self, done):
        end = time.monotonic() + 10
        while not done():
            self.assertLess(time.monotonic(), end, "nothing happened")
            time.sleep(0.005)

    def item(self, cid, data, name, taken=DAY, **kw):
        video = name.endswith(".mp4")
        value = name_key(name, len(data)) if video else hashlib.sha1(data).hexdigest()
        self.dev.photo(cid, taken, **dict(dict(filename=name, filesize=len(data), checksum=value, type=2 if video else 1), **kw))

    def put(self, rel, data, age=5000):
        path = os.path.join(self.disk, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        at = int(time.time()) - age
        os.utime(path, (at, at))
        return path

    def run_check(self, again=False):
        if self.k.copies:
            self.k.begin(self.k.copies[0], again)
        else:
            self.k.add(self.disk)
        c = self.k.copies[0]
        self.wait(lambda: not c.want and not self.k.thread)
        self.assertIsNone(c.error)
        return self.states()

    def states(self):
        return {i: v[:2] for i, v in self.k.result(self.k.copies[0]).items()}

    def everything(self):
        out = {}
        for top, _, names in os.walk(self.disk):
            for n in names:
                with open(os.path.join(top, n), "rb") as f:
                    out[os.path.join(top, n)] = (os.stat(f.name).st_mtime_ns, f.read())
        return out

    def test_every_state_and_nothing_is_touched(self):
        a = {c: jpeg(c.encode()) for c in "abcdefghijk"}
        self.item(1, a["a"], "a.jpg")
        self.put("2024/renamed on the disk.jpg", a["a"])
        self.item(2, a["b"], "b.jpg")                       # nikde
        self.item(3, a["c"], "c.jpg")
        self.put("x/C.JPG", a["c"][:-700])                  # useknuta kopie
        self.item(4, a["d"], "d.jpg")
        self.put("x/d.jpg", a["d"][:1500] + bytes(len(a["d"]) - 1500))      # stejna velikost, zbytek nuly
        self.item(5, a["e"], "e.jpg")
        self.put("x/e.jpg", jpeg(b"E", size=2000))          # mensi, stejny den
        self.item(6, a["f"], "IMG_0001.jpg")
        self.put("x/IMG_0001.jpg", jpeg(b"F", "2019-01-01 10:00:00", 2500))       # jiny snimek stejneho nazvu
        self.item(7, a["g"], "g.jpg")
        self.put("x/g.jpg", jpeg(b"G"))                     # stejna velikost, jiny obsah, nic spatneho neni videt
        self.item(8, mp4(b"v"), "v.mp4")
        self.put("v.mp4", mp4(b"v"))
        self.item(9, mp4(b"w", 4000), "w.mp4")
        self.put("w.mp4", mp4(b"w", 4000)[:900] + bytes(len(mp4(b"w", 4000)) - 900))
        self.item(10, a["h"], "h.jpg")
        self.put("h.jpg", b"")
        self.item(11, a["i"], "theirs.jpg", user_id=OTHER)
        self.item(12, a["j"], "deleted.jpg", deleted_at=5)
        self.item(13, a["k"], "scan.jpg", "1985-05-01 10:00:00")
        self.put("scan.jpg", jpeg(b"S", "0000-00-00 00:00:00"))
        self.put(".Trashes/b.jpg", a["b"])
        ms.sync()
        before, calls = self.everything(), len(self.dev.calls)
        self.assertEqual(self.run_check(), {
            1: ("same", None), 2: ("missing", None), 3: ("damaged", "cut"), 4: ("damaged", "cut"), 5: ("version", "smaller"),
            6: ("missing", "other"), 7: ("version", "same_size"), 8: ("named", None), 9: ("damaged", "cut"), 10: ("damaged", "empty"),
            13: ("version", "same_size")})
        self.assertEqual(self.everything(), before)
        self.assertEqual(len(self.dev.calls), calls)

    def test_known_files_are_not_read_again_and_silent_damage_is_found(self):
        photo, film = jpeg(b"a"), mp4(b"v")
        self.item(1, photo, "a.jpg")
        self.item(2, film, "v.mp4")
        self.put("a.jpg", photo)
        path = self.put("v.mp4", film)
        ms.sync()
        self.run_check()
        with mock.patch.object(bc.Folder, "open", side_effect=AssertionError("read again")):
            self.assertEqual(self.run_check(), {1: ("same", None), 2: ("named", None)})
        st = os.stat(path)
        with open(path, "r+b") as f:        # jeden bajt uvnitr, datum souboru zustane
            f.seek(600)
            f.write(b"!")
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.run_check()[2], ("named", None))
        self.assertEqual(self.run_check(again=True), {1: ("same", None), 2: ("damaged", "changed")})
        self.put("v.mp4", film)             # oprava ze zalohy muze zachovat i datum
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual(self.run_check()[2], ("named", None))

    def test_result_follows_the_catalog(self):
        self.item(1, jpeg(b"a"), "a.jpg")
        self.put("a.jpg", jpeg(b"a"))
        ms.sync()
        self.run_check()
        self.item(2, jpeg(b"b"), "b.jpg", stored_at=int(time.time()) + 60)
        self.item(3, jpeg(b"c"), "c.jpg", stored_at=5)
        ms.sync()
        self.assertEqual(self.states(), {1: ("same", None), 2: ("missing", "new"), 3: ("missing", None)})

    def test_originals_from_before_a_change_in_studio(self):
        old, new = jpeg(b"a", "2001-01-01 00:00:00"), jpeg(b"a") + b"longer"
        self.item(1, old, "a.jpg", deleted_at=5)
        self.item(2, new, "a.jpg")
        self.item(3, mp4(b"s", 1000), "film_komprese.mp4")
        self.item(4, jpeg(b"z"), "gone.jpg", deleted_at=5)      # jen smazana, zadna nova verze k ni nepatri
        self.item(5, jpeg(b"y", size=100), "gone.jpg", "2020-01-01 10:00:00")
        self.put("a.jpg", old)
        self.put("film.mp4", mp4(b"s", 9000))
        self.put("gone.jpg", jpeg(b"z"))
        ms.sync()
        fixer = ms.file_fix.fixer(ms)
        fixer.jobs[1] = {"id": 1, "new_id": 2, "state": ms.file_fix.DONE, "was": [hashlib.sha1(old).hexdigest(), 0, False], "at": 0}
        want = {2: ("version", "before"), 3: ("version", "before"), 5: ("missing", "other")}
        self.assertEqual(self.run_check(), want)
        fixer.jobs.clear()                  # seznam oprav clovek vyprazdnil, kos vysypal
        self.k.copies[0].changes += 1
        self.assertEqual(self.states(), want)
        bc.CHECKER = None
        self.k = bc.checker(ms)
        self.assertEqual(self.states(), want)

    def test_video_whose_content_studio_knows(self):
        self.item(1, mp4(b"v"), "v.mp4")
        self.put("other name.mp4", mp4(b"v"))
        ms.sync()
        ms.get_backup().remote["1"] = hashlib.sha1(mp4(b"v")).hexdigest()
        self.assertEqual(self.run_check(), {1: ("same", None)})

    def test_unreadable_file_and_folder_are_said(self):
        self.item(1, jpeg(b"a"), "a.jpg")
        self.item(2, jpeg(b"b"), "b.jpg")
        self.put("a.jpg", jpeg(b"a"))
        self.put("locked/b.jpg", jpeg(b"b"))
        ms.sync()
        scandir = os.scandir

        def deny(path):
            if str(path).endswith("locked"):
                raise PermissionError
            return scandir(path)
        with mock.patch.object(bc.os, "scandir", deny), mock.patch.object(bc.Folder, "open", side_effect=OSError("bad sector")):
            self.assertEqual(self.run_check(), {1: ("unread", None), 2: ("missing", None)})
        self.assertEqual(self.k.status()["copies"][0]["blind"], ["locked"])
        self.assertEqual(self.run_check(), {1: ("same", None), 2: ("same", None)})      # priste se zkusi znovu

    def test_disconnected_disk_waits_and_goes_on(self):
        for n in range(1, 5):
            self.item(n, jpeg(b"%d" % n), "%d.jpg" % n)
            self.put("%d.jpg" % n, jpeg(b"%d" % n))
        ms.sync()
        away, real, opened = self.disk + "-away", bc.Folder.open, []

        def unplug(folder, rel):
            opened.append(rel)
            if len(opened) == 3:
                os.rename(self.disk, away)
            return real(folder, rel)
        with mock.patch.object(bc.Folder, "open", unplug):
            self.k.add(self.disk)
            c = self.k.copies[0]
            self.wait(lambda: c.waiting == "offline")
            self.assertEqual(sorted(s for s, _ in self.states().values()), ["pending", "pending", "same", "same"])
            os.rename(away, self.disk)
            self.wait(lambda: not c.want)
        self.assertEqual({s for s, _ in self.states().values()}, {"same"})
        self.assertEqual(len(opened), 5)        # dva prectene se necetly znovu
        os.rename(self.disk, away)              # pod stejnym pismenem je pripojeny jiny, prazdny disk
        os.makedirs(self.disk)
        self.k.begin(c)
        self.wait(lambda: not c.want)
        self.assertIn("správný disk", c.error)
        self.assertEqual({s for s, _ in self.states().values()}, {"same"})

    def test_restart_goes_on_where_it_stopped(self):
        for n in range(1, 4):
            self.item(n, jpeg(b"%d" % n), "%d.jpg" % n)
            self.put("%d.jpg" % n, jpeg(b"%d" % n))
        ms.sync()
        real, opened = bc.Checker.read_one, []
        held = mock.patch.object(ms.updates, "held", lambda: len(opened) >= 2)

        def one(k, c, rel, progress):
            real(k, c, rel, progress)
            opened.append(rel)
        with held, mock.patch.object(bc.Checker, "read_one", one):
            self.k.add(self.disk)
            old = self.k
            self.wait(lambda: len(opened) == 2 and not old.copies[0].phase and os.path.exists(old.copies[0].file))
            bc.CHECKER = None
            self.k = bc.checker(ms)
            self.assertTrue(self.k.copies[0].want)
            self.assertEqual(sum("h" in f for f in self.k.copies[0].files.values()), 2)
            old.copies[0].want = False
            self.wait(lambda: not old.thread)
        with mock.patch.object(bc.Checker, "read_one", one):
            self.k.start()
            self.wait(lambda: not self.k.copies[0].want)
        self.assertEqual(opened, ["1.jpg", "2.jpg", "3.jpg"])

    def test_night_mode_keeps_reading_for_the_night(self):
        self.item(1, jpeg(b"a"), "a.jpg")
        self.item(2, jpeg(b"b"), "b.jpg")
        self.put("a.jpg", jpeg(b"a"))
        ms.sync()
        free = [False]
        with mock.patch.object(night, "free", lambda: free[0]):
            self.k.add(self.disk)
            c = self.k.copies[0]
            self.wait(lambda: c.waiting == "night")
            self.assertEqual(self.states(), {1: ("pending", None), 2: ("missing", None)})       # co chybi uplne, je videt hned
            self.k.read_now(c)
            self.wait(lambda: not c.want)
        self.assertEqual(self.states()[1], ("same", None))
        self.assertEqual(self.k.read_since(time.time() - 60)["done"], 1)

    def test_page_api(self):
        self.item(1, jpeg(b"a"), "a.jpg")
        self.item(2, jpeg(b"b"), "b.jpg", "")
        ms.sync()
        for bad in ("relative", os.path.join(self.disk, "nope")):
            self.assertRaises(bc.CheckError, self.k.add, bad)
        self.run_check()
        self.assertRaises(bc.CheckError, self.k.add, self.disk)
        ask = lambda path, **q: json.loads(json.dumps(bc.get(ms, path, q)[1]))
        st = ask("/api/backup_check")
        self.assertEqual((st["mine"], st["copies"][0]["n"], st["copies"][0]["path"]), (2, {"missing": 2}, self.disk))
        self.assertEqual(ask("/api/backup_check_list", id="1", state="missing")["months"], [["none", 1], ["2024-05", 1]])
        self.assertEqual([x["name"] for x in ask("/api/backup_check_list", id="1", state="missing", month="2024-05")["items"]], ["a.jpg"])
        bc.post(ms, "/api/backup_check", {"do": "remove", "id": 1})
        self.assertEqual((self.k.copies, os.listdir(self.disk)), ([], []))
        self.assertRaises(bc.CheckError, bc.post, ms, "/api/backup_check", {"do": "start", "id": 1})


if __name__ == "__main__":
    unittest.main()
