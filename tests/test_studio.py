"""Spusteni:  python -m unittest discover tests"""
import hashlib
import http.client
import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import fake_monument                    # noqa: E402
from fake_monument import FakeMonument, ME, OTHER, png  # noqa: E402


def health_clock(test):
    """Rizene hodiny a stav zarizeni hned po spusteni Studia: ([sekundy], DeviceHealth)."""
    clock, health = [1000.0], ms.DeviceHealth()
    for obj, name, value in ((ms.time, "monotonic", lambda: clock[0]), (ms, "HEALTH", health), (ms.ai_search, "HEALTH", health)):
        p = mock.patch.object(obj, name, value)
        p.start()
        test.addCleanup(p.stop)
    return clock, health


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        ms.CACHE_DIR = self.tmp.name
        ms.THUMB_DIR = os.path.join(self.tmp.name, "thumbs")
        os.makedirs(ms.THUMB_DIR)
        ms.CATALOG_FILE = os.path.join(self.tmp.name, "catalog.json")
        ms.COVERS_FILE = os.path.join(self.tmp.name, "covers.json")
        ms.people_marks.FILE = os.path.join(self.tmp.name, "marks.json")
        ms.people_hidden.FILE = os.path.join(self.tmp.name, "hidden.json")
        ms.people_births.FILE = os.path.join(self.tmp.name, "births.json")
        ms.birthdays.FILE = os.path.join(self.tmp.name, "parties.json")
        ms.CONFIG.update(clid="1", auth="x", host="fake")
        ms.CAT, ms.PENDING, ms.NEEDS_FULL = None, None, True
        ms.VIEWS.clear()
        ms.REST = ms.DeviceRest()
        self.dev = FakeMonument()
        self.srv = self.dev.serve()
        port = self.srv.server_address[1]
        ms.dev_url = lambda p: "http://127.0.0.1:{}/v2/{}".format(port, p.lstrip("/").split("v2/", 1)[-1])
        real = time.sleep
        self.addCleanup(setattr, ms.time, "sleep", real)
        ms.time.sleep = lambda s: real(min(s, 0.01))

    def tearDown(self):
        if ms._save_timer:
            ms._save_timer.cancel()
        self.srv.shutdown()
        self.srv.server_close()
        self.tmp.cleanup()

    def ids(self):
        return [i["id"] for i in ms.view_library()["items"]]

    def album(self, aid):
        return next((a for a in ms.view_library()["albums"] if a["id"] == aid), None)

    def test_thumbnails_are_fetched_a_few_at_a_time(self):
        now, most, lock, real = {True: 0, False: 0}, {True: 0, False: 0, "all": 0}, threading.Lock(), time.perf_counter

        def slow(path, *a, **kw):
            scan = int(path.split("/")[-1].split("?")[0]) < 100
            with lock:
                now[scan] += 1
                most[scan] = max(most[scan], now[scan])
                most["all"] = max(most["all"], sum(now.values()))
            end = real() + 0.03
            while real() < end:
                pass
            with lock:
                now[scan] -= 1
            return 200, {"content-type": "image/jpeg"}, b"x"
        old, ms.dev_request = ms.dev_request, slow
        self.addCleanup(setattr, ms, "dev_request", old)
        jobs = [threading.Thread(target=ms.get_thumb, args=(n,), kwargs={"store": n >= 100})
                for n in list(range(1, 11)) + list(range(100, 110))]
        [j.start() for j in jobs]
        [j.join() for j in jobs]
        self.assertLessEqual(most["all"], 4)
        self.assertLessEqual(most[True], 2)

    def test_silent_device_gets_a_rest(self):
        calls, answer, clock = [], [0], [1000.0]
        old, mono = ms.dev_request, ms.time.monotonic
        self.addCleanup(setattr, ms, "dev_request", old)
        self.addCleanup(setattr, ms.time, "monotonic", mono)
        ms.time.monotonic = lambda: clock[0]
        ms.dev_request = lambda path, *a, **kw: calls.append(path) or (answer[0], {"content-type": "image/jpeg"}, b"x")
        for n in range(10):
            self.assertRaises(ms.DeviceDown, ms.get_thumb, n)
        self.assertEqual(len(calls), 3)
        clock[0] += 6                           # po pauze jeden pokus, pak delsi pauza
        for n in range(5):
            self.assertRaises(ms.DeviceDown, ms.get_thumb, n)
        clock[0] += 6
        self.assertRaises(ms.DeviceDown, ms.get_thumb, 1)
        self.assertEqual(len(calls), 4)
        clock[0], answer[0] = clock[0] + 6, 404     # odpoved "nahled neni" znamena, ze zarizeni zije
        self.assertIsNone(ms.get_thumb(1))
        self.assertFalse(ms.REST.resting())
        ms.get_thumb(2, gone=lambda: True)      # o tenhle uz prohlizec nestoji
        self.assertEqual(len(calls), 5)

    def test_bulk_reading_shares_the_rest(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def status(extra):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1])
            c.request("GET", "/api/img?id=1&size=fs" + extra, headers={"Host": "127.0.0.1:{}".format(ms.UI_PORT)})
            r = c.getresponse()
            r.read()
            c.close()
            return r.status
        self.assertEqual(status("&bulk=1"), 200)
        self.dev.fail_next = 3
        self.assertEqual([status("&bulk=1") for _ in range(4)], [503] * 4)
        self.assertTrue(ms.REST.resting())
        self.assertEqual(status(""), 200)       # co si clovek otevre sam, se neomezuje

    def test_bulk_reading_skips_what_the_browser_gave_up(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        asked, waiting, opened = [], threading.Event(), ms.dev_open
        self.addCleanup(setattr, ms, "dev_open", opened)
        ms.dev_open = lambda path, *a, **kw: asked.append(path) or opened(path, *a, **kw)

        class Slots:                            # rada, ve ktere se ceka, dokud prohlizec neodejde
            def __enter__(self):
                waiting.set()
                left.wait(5)

            def __exit__(self, *a):
                done.set()
        left, done, slots = threading.Event(), threading.Event(), ms.SCAN_SLOTS
        self.addCleanup(setattr, ms, "SCAN_SLOTS", slots)
        ms.SCAN_SLOTS = Slots()
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1])
        c.request("GET", "/api/img?id=1&size=fs&bulk=1", headers={"Host": "127.0.0.1:{}".format(ms.UI_PORT)})
        self.assertTrue(waiting.wait(5))
        c.close()
        left.set()
        self.assertTrue(done.wait(5))
        self.assertEqual(asked, [])

    def test_background_sync_backs_off(self):
        class Enough(Exception):
            pass
        waits, calls, real_json, real_sleep = [], [], ms.dev_json, ms.time.sleep
        up = [False]

        def sleep(s):
            waits.append(s)
            if len(waits) == 6:
                up[0] = True
            if len(waits) == 7:
                raise Enough
        self.addCleanup(setattr, ms, "dev_json", real_json)
        self.addCleanup(setattr, ms.time, "sleep", real_sleep)
        ms.dev_json = lambda path, *a, **kw: calls.append(path) or \
            ((200, {"lastTransactionId": 0}) if up[0] else (502, {}))
        ms.time.sleep = sleep
        self.assertRaises(Enough, ms.auto_sync)
        self.assertEqual(waits, [120, 240, 480, 600, 600, 600, 60])
        self.assertEqual(len(calls), 7)         # pri vypadku jediny dotaz na pokus

    def test_newest_first_unknown_dates_last(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        self.dev.photo(2, "2024-05-01 10:00:00")
        self.dev.photo(3)                                       # bez data i v nazvu
        self.dev.photo(4, filename="IMG_20220315_101112.jpg")   # datum jen v nazvu
        self.dev.photo(5, taken="", taken_at=-2051179199)       # hodiny foaku na roku 1905
        ms.sync()
        self.assertEqual(self.ids(), [2, 4, 1, 5, 3])

    def test_deleted_rows_disappear(self):
        for i in (1, 2, 3):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        self.dev.add("Content", [{"id": 1, "deleted_at": 1600000000}])
        self.dev.add("Content", [{"id": 2}], 20)
        ms.sync()
        self.assertEqual(self.ids(), [3])
        self.assertEqual([i["id"] for i in ms.view_trash()["items"]], [1])
        self.dev.add("Content", [{}], 21)
        ms.sync()
        self.assertEqual(self.ids(), [])

    def test_album_lifecycle(self):
        for i in range(1, 5):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        ms.sync()
        aid = ms.run_op({"op": "album_create", "name": " Test ", "ids": [1, 3]})["album"]
        self.assertEqual((self.album(aid)["name"], self.album(aid)["ids"]), ("Test", [3, 1]))
        ms.run_op({"op": "album_add", "album": aid, "ids": [4]})
        ms.run_op({"op": "album_remove", "album": aid, "ids": [1]})
        self.assertEqual(self.album(aid)["ids"], [4, 3])
        ms.run_op({"op": "album_cover", "album": aid, "id": 3})
        ms.run_op({"op": "album_rename", "album": aid, "name": "Jiny"})
        self.assertEqual((self.album(aid)["name"], self.album(aid)["cover"]), ("Jiny", 3))
        with self.assertRaisesRegex(ms.OpError, "Not changed"):
            ms.run_op({"op": "album_rename", "album": aid, "name": "Jiny"})
        ms.run_op({"op": "album_delete", "album": aid})
        self.assertIsNone(self.album(aid))
        self.assertEqual(len(self.ids()), 4)

    def deleted(self):
        return [(a["name"], a["ids"]) for a in ms.view_library()["deleted_albums"]]

    def test_deleted_album_can_be_restored(self):
        for i in (1, 2, 3):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        ms.sync()
        aid = ms.run_op({"op": "album_create", "name": "Test", "ids": [1, 2, 3]})["album"]
        ms.run_op({"op": "album_remove", "album": aid, "ids": [1]})
        self.assertEqual(self.deleted(), [])
        ms.run_op({"op": "album_delete", "album": aid})
        self.assertEqual((self.album(aid), self.deleted()), (None, [("Test", [3, 2])]))
        ms.save_catalog()
        ms.load_catalog()
        self.assertEqual(self.deleted(), [("Test", [3, 2])])
        ms.sync(full=True)                                      # stejny vysledek i z celeho logu
        self.assertEqual(self.deleted(), [("Test", [3, 2])])
        ms.run_op({"op": "trash", "ids": [2]})
        self.assertEqual(self.deleted(), [("Test", [3])])
        new = ms.run_op({"op": "album_create", "name": "Test", "ids": [3]})["album"]
        self.assertEqual((self.album(new)["ids"], self.deleted()), ([3], []))

    def test_deleted_albums_after_reset_or_without_name(self):
        for i in (1, 2):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        self.dev.write("POST", "album", {"name": "A", "cids": [1]})
        self.dev.write("DELETE", "album/{}".format(self.dev.log[-2]["rows"][0]["id"]), None)
        ms.sync()
        self.assertEqual(self.deleted(), [("A", [1])])
        for table in ("Content", "Album", "AlbumContent"):
            self.dev.add(table, [{}], 21)
        for i in (1, 2):                                        # po resetu se cisla opakuji
            self.dev.photo(i, "2021-05-0{} 10:00:00".format(i))
        self.dev.link(77, [2])                                  # vazba na album, ktere v logu neni
        ms.sync()
        self.assertEqual(self.deleted(), [("Album 77", [2])])

    def test_favorites_and_trash(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        ms.run_op({"op": "fav_add", "ids": [1]})
        self.assertEqual(ms.view_library()["items"][0].get("fav"), 1)
        ms.run_op({"op": "fav_remove", "ids": [1]})
        self.assertNotIn("fav", ms.view_library()["items"][0])
        ms.run_op({"op": "trash", "ids": [1]})
        self.assertEqual((self.ids(), ms.view_library()["trash"]), ([], 1))
        ms.run_op({"op": "recover", "ids": [1]})
        self.assertEqual(self.ids(), [1])

    def test_rejects_bad_ops_without_calling_device(self):
        ms.sync()
        for p in ({"op": "x"}, {"op": "trash", "ids": []}, {"op": "trash", "ids": ["1"]},
                  {"op": "album_delete"}, {"op": "album_create", "name": " "}):
            self.assertRaises(ms.OpError, ms.run_op, p)
        self.assertEqual(self.dev.calls, [])

    def test_sync_survives_outage_and_resumes(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        self.dev.fail_next = 2
        ms.sync()
        self.assertEqual(self.ids(), [1])
        self.dev.photo(2, "2021-05-01 10:00:00")
        self.dev.fail_next = 99
        self.assertRaises(RuntimeError, ms.sync)
        self.assertEqual(self.ids(), [1])
        self.dev.fail_next = 0
        self.assertTrue(ms.sync())
        self.assertFalse(ms.sync())
        self.assertEqual(self.ids(), [2, 1])

    def test_catalog_roundtrip_and_old_format(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        ms.save_catalog()
        tid = ms.CAT.last_tid
        ms.CAT = None
        ms.load_catalog()
        self.assertEqual((ms.CAT.last_tid, ms.NEEDS_FULL, self.ids()), (tid, False, [1]))
        with open(ms.CATALOG_FILE, "w") as f:
            json.dump({"built": 1, "tables": {"content": [{"id": 9, "type": 1, "taken_at": 0}, {}]}}, f)
        ms.load_catalog()
        self.assertEqual((ms.NEEDS_FULL, self.ids()), (True, [9]))
        ms.sync()
        self.assertEqual(self.ids(), [1])

    def test_duplicates_per_owner(self):
        self.dev.photo(1, "2020-05-01 10:00:00", checksum="a")
        self.dev.photo(2, "2020-05-01 10:00:00", checksum="a")
        self.dev.photo(3, "2020-05-01 10:00:00", checksum="a", user_id=OTHER)
        ms.sync()
        self.assertEqual([i["id"] for i in ms.view_library()["items"] if i.get("dup")], [2])

    # ---- uklid ----
    @staticmethod
    def look(bits, rgb="808080", contrast=40, sharp=1.0, ratio=1.5):
        return ["{:032x}".format(bits), rgb, ratio, contrast, sharp]

    def cleanup(self, looks):
        ms.LOOKS.clear()
        ms.NO_LOOKS.clear()
        ms.sync()
        ms.add_looks({str(k): v for k, v in looks.items()})
        self.addCleanup(ms._looks_timer.cancel)
        return ms.view_cleanup()

    def test_cleanup_copies_and_series(self):
        far = (1 << 60) - 1
        for i, sec in ((1, "00"), (2, "01"), (3, "05"), (4, "06")):
            self.dev.photo(i, "2020-05-01 10:00:" + sec)
        self.dev.photo(5)                                       # zmensena kopie bez data
        self.dev.photo(6, "2022-05-01 10:00:00")                # jina doba, podobna jen zhruba
        self.dev.photo(7, "2020-05-01 10:00:02", user_id=OTHER)
        self.dev.photo(1, "2020-05-01 10:00:00", width=640, height=640)
        out = self.cleanup({1: self.look(0), 2: self.look(0b111), 3: self.look((1 << 20) - 1), 4: self.look(far),
                            5: self.look(1), 6: self.look(0b11111111100), 7: self.look(0)})
        self.assertEqual([(g["ids"][0], sorted(g["ids"]), g["sure"], g["same"]) for g in out["copies"]],
                         [(1, [1, 2, 5], False, False)])
        self.assertEqual([sorted(g["ids"]) for g in out["series"]], [[1, 2, 3]])
        self.assertEqual((out["seen"], out["photos"]), (6, 6))

    def test_cleanup_keeps_albums_and_favorites(self):
        for i in (1, 2, 3, 4):
            self.dev.photo(i, "2020-05-01 10:00:00", checksum="a", filesize=10)
        ms.sync()
        ms.run_op({"op": "fav_add", "ids": [3]})
        ms.run_op({"op": "album_create", "name": "A", "ids": [4]})
        out = self.cleanup({})                                  # shodne soubory se poznaji i bez otisku
        g, = out["copies"]
        self.assertEqual((g["ids"], g["extra"], g["same"], g["sure"]), ([3, 4, 1, 2], [1, 2], True, True))
        ms.run_op({"op": "trash", "ids": g["extra"]})
        self.assertEqual(sorted(ms.view_cleanup()["copies"][0]["ids"]), [3, 4])

    def far_pair(self, big=None, small=None, look=None, taken=("2004-05-17 10:00:00", "2006-01-05 10:00:00")):
        self.dev.photo(1, taken[0], **dict(dict(width=2288, height=1712, filesize=600000), **(big or {})))
        self.dev.photo(2, taken[1], **dict(dict(width=640, height=479, filesize=100000), **(small or {})))
        g, = self.cleanup({1: self.look(0), 2: look or self.look(0b11, contrast=40.5, rgb="828080")})["copies"]
        self.assertFalse(g["sure"])
        return g

    def test_cleanup_smaller_copy_from_another_time(self):
        self.assertEqual(self.far_pair()["small"], {2: 1})
        for small in (dict(width=1700, height=1272), dict(width=640, height=470), dict(filesize=700000)):
            self.assertEqual(self.far_pair(small=small)["small"], {}, small)
        self.assertEqual(self.far_pair(big=dict(filename="a_opraveno.jpg"))["small"], {})   # zvetsena oprava
        for look in (self.look(0, rgb="888080"), self.look(0, contrast=44)):                # upravene barvy
            self.assertEqual(self.far_pair(look=look)["small"], {})

    def test_cleanup_smaller_copy_with_the_only_good_date(self):
        old = "2004-05-17 10:00:00"
        for bad in ("", "2000-01-01 00:03:00"):
            g = self.far_pair(taken=(bad, old))
            self.assertEqual((g["ids"], g["small"], g["date"], g["only"]), ([1, 2], {}, 2, {2: ["date"]}))
        g = self.far_pair(taken=(old, ""))
        self.assertEqual((g["small"], "date" in g), ({2: 1}, False))
        g = self.far_pair(taken=("", ""))
        self.assertEqual((g["small"], "date" in g), ({2: 1}, False))

    def test_cleanup_smaller_copy_of_the_same_name(self):
        name = dict(filename="P1010002.JPG")
        near = dict(width=1700, height=1272, filename="p1010002.jpg")       # vic nez polovina bodu
        self.assertEqual(self.far_pair(big=name, small=near)["small"], {2: 1})
        self.assertEqual(self.far_pair(big=name, small=dict(near, filesize=700000))["small"], {2: 1})
        self.assertEqual(self.far_pair(big=name, small=dict(near, filename="P1010003.JPG"))["small"], {})
        self.assertEqual(self.far_pair(big=name, small=dict(near, width=2288, height=1712))["small"], {})
        for look in (self.look(0, rgb="888080"), self.look(0, contrast=44)):
            self.assertEqual(self.far_pair(big=name, small=near, look=look)["small"], {})
        # stejny nazev z jineho roku, ale jina fotka
        self.assertEqual(self.cleanup({1: self.look(0), 2: self.look(0b11111)})["copies"], [])

    def test_cleanup_dark_photos_pair_only_by_name(self):
        for n, (a, b) in enumerate((("P1010054.JPG", "p1010054.jpg"), ("a.jpg", "b.jpg"))):
            self.dev.photo(1, "2005-11-19 01:46:29", width=1600, height=1200, filename=a)
            self.dev.photo(2, "2008-01-01 10:00:00", width=1200, height=900, filename=b)
            out = self.cleanup({1: self.look(0, contrast=12), 2: self.look(1, contrast=12)})["copies"]
            self.assertEqual([g["small"] for g in out], [] if n else [{2: 1}])

    def test_cleanup_smaller_copy_with_something_of_its_own(self):
        g = self.far_pair(small=dict(geo_lat=50.1, geo_lon=14.4))
        self.assertEqual((g["small"], g["extra"], g["only"]), ({}, [], {2: ["place"]}))
        self.dev.photo(1, "2004-05-17 10:00:00", width=2288, height=1712, geo_lat=50.1, geo_lon=14.4, filesize=600000)
        self.dev.person(7, "Jana")
        self.dev.face(70, [2], 7, 0)                            # jen odhad zarizeni nic neznamena
        ms.sync()
        self.assertNotIn("only", ms.view_cleanup()["copies"][0])
        self.dev.assign(70, 7, 1)
        ms.sync()
        self.assertEqual(ms.view_cleanup()["copies"][0]["only"], {2: ["face"]})
        self.dev.face(71, [1], 7, 1)
        ms.sync()
        self.assertEqual(ms.view_cleanup()["copies"][0]["small"], {2: 1})

    def video(self, cid, taken, length, **kw):
        self.dev.photo(cid, taken, **dict(dict(type=2, duration=length, width=1920, height=1080, filesize=1000 * cid,
                                               filename="v{}.mp4".format(cid)), **kw))

    def test_cleanup_copies_of_a_video(self):
        self.video(1, "2020-05-01 10:00:00", 30.0, filesize=90000)
        self.video(2, "2020-05-01 10:00:01", 30.1)                                      # zmenseny soubor z teze chvile
        self.video(3, "2021-07-01 08:00:00", 30.2, width=480, height=848)               # preposlany, v katalogu na vysku
        self.video(4, "2020-05-01 10:00:00", 31.0)                                      # jinak dlouhe, nahled nepotrebuje
        self.video(5, "2022-05-01 10:00:00", 29.9)                                      # stejne dlouhe, jiny obraz
        self.video(6, "2023-01-01 10:00:00", 8, filename="a.mp4", filesize=5)           # shodny soubor s jinym souctem
        self.video(7, "2023-01-01 10:00:00", 8, filename="a.mp4", filesize=5)
        self.video(8, "2024-01-01 10:00:00", 5)                                         # dve zabery z jednoho mista po sobe
        self.video(9, "2024-01-01 10:00:06", 5)
        out = self.cleanup({1: self.look(0), 2: self.look(0b1111111), 3: self.look(0b11), 5: self.look(1 << 40 | 0xfff),
                            8: self.look(7 << 60), 9: self.look(7 << 60 | 0x3f)})
        self.assertEqual({tuple(g["ids"]): (g["same"], g["sure"], g["extra"]) for g in out["copies"]},
                         {(1, 2, 3): (False, False, [2, 3]), (6, 7): (True, True, [7])})
        self.assertEqual((out["seen"], out["photos"], ms.looks_todo()), (6, 6, []))
        self.assertEqual(out["copies"][0]["small"], {})
        ms.run_op({"op": "trash", "ids": [3]})
        g, = [g for g in ms.view_cleanup()["copies"] if 1 in g["ids"]]
        self.assertEqual((g["ids"], g["sure"], g["extra"]), ([1, 2], True, [2]))

    def test_cleanup_video_copy_with_the_only_place(self):
        self.video(1, "2020-05-01 10:00:00", 30)
        self.video(2, "2020-05-01 10:00:00", 30, width=640, height=360, location_id=5)
        g, = self.cleanup({1: self.look(0), 2: self.look(0)})["copies"]
        self.assertEqual((g["ids"], g["extra"], g["only"]), ([1, 2], [], {2: ["place"]}))

    def test_cleanup_never_gives_up_the_larger_original(self):
        for sec in ("00", "09"):                                # ze stejne chvile i z jineho data
            when = "2020-05-01 10:00:00", ("2020-05-01 10:00:" if sec == "00" else "2021-05-01 10:00:") + sec
            self.dev.photo(1, when[0], width=1600, height=1200, filesize=900)
            self.dev.photo(2, when[1], width=640, height=480, filesize=100)
            ms.sync()
            if sec == "00":
                ms.run_op({"op": "fav_add", "ids": [2]})
            g, = self.cleanup({1: self.look(0), 2: self.look(0, sharp=2)})["copies"]
            self.assertEqual((g["ids"], g["extra"]), ([2, 1], []))

    def test_cleanup_plain_patterns_are_not_copies(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        self.dev.photo(2, "2021-05-01 10:00:00")
        self.assertEqual(self.cleanup({1: self.look(0, contrast=3), 2: self.look(0, contrast=3)})["copies"], [])
        self.assertEqual(self.cleanup({1: self.look(0), 2: self.look(0, rgb="c08080")})["copies"], [])
        self.assertEqual(len(self.cleanup({1: self.look(0), 2: self.look(0)})["copies"]), 1)

    def test_cleanup_lists(self):
        self.dev.photo(1, "2020-05-01 10:00:00", filename="Screenshot_20200501.jpg")
        self.dev.photo(2, "2020-06-01 10:00:00", filename="IMG_1.PNG", width=1170, height=2532)
        self.dev.photo(3, "2020-07-01 10:00:00", type=2, filesize=5)
        self.dev.photo(4, "2020-08-01 10:00:00", type=2, filesize=9 * 10 ** 6, width=1920, height=1080, duration=8.0)
        self.dev.photo(5, "2020-09-01 10:00:00")
        self.dev.photo(6, "2020-10-01 10:00:00")
        out = self.cleanup({1: self.look(1, sharp=0.01), 5: self.look(2 ** 90 - 1, sharp=0.03),
                            6: self.look(2 ** 40 - 1, sharp=0.01)})
        self.assertEqual((out["shots"], out["videos"], out["blurry"]), ([2, 1], [4, 3], [6, 5]))
        self.assertEqual(out["lean"], [])
        self.dev.photo(4, "2020-08-01 10:00:00", type=2, filesize=4 * 10 ** 6, width=1920, height=1080, duration=8.0)      # 2 Mbit/s na milion bodu
        ms.sync()
        self.assertEqual(self.cleanup({})["lean"], [4])

    def test_looks_are_saved_checked_and_forgotten(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        self.dev.photo(2, "2020-05-03 10:00:00")
        self.dev.photo(3, "2020-05-03 10:00:01")
        ms.LOOKS.clear()
        ms.sync()
        self.assertEqual(sorted(ms.looks_todo()[:2]), [2, 3])   # snimky tesne po sobe jdou prvni
        self.cleanup({1: self.look(5)})
        self.assertEqual(sorted(ms.looks_todo()), [2, 3])
        ms.save_looks()
        ms.LOOKS.clear()
        ms.load_looks()
        self.assertEqual(ms.LOOKS, {1: self.look(5)})
        for bad in ({"1": None}, {"1": ["x", "808080", 1, 1, 1]}, {"1": self.look(1)[:4]}):
            self.assertRaises(ms.OpError, ms.add_looks, bad)
        self.dev.add("Content", [{"id": 1}], 11)                # zmeneny obrazek se musi porovnat znovu
        ms.sync()
        self.assertIn(1, ms.looks_todo())

    def test_photo_that_cannot_be_compared_is_named_and_not_tried_again(self):
        for i in (1, 2, 3):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i), stored_at=int(time.time()) if i == 3 else 1000)
        self.cleanup({1: self.look(5)})
        ms.no_looks("bad", [2, 3, 99], "none")                  # 3 je prave nahrana, nahled teprve vznika
        out = ms.view_cleanup()
        self.assertEqual((ms.looks_todo(), out["bad"], out["why"], out["photos"], out["seen"]), ([3], [2], {2: "none"}, 2, 1))
        ms.save_looks()
        ms.NO_LOOKS.clear()
        ms.load_looks()
        ms.no_looks("skip", [2])
        self.assertEqual((ms.looks_todo(), ms.view_cleanup()["bad"]), ([3], []))
        ms.no_looks("again", [2])
        self.assertEqual(sorted(ms.looks_todo()), [2, 3])
        ms.no_looks("bad", [2], "broken")
        self.dev.add("Content", [{"id": 2}], 11)                # jiny obrazek se zkusi znovu sam
        ms.sync()
        self.assertEqual(sorted(ms.looks_todo()), [2, 3])
        ms.no_looks("bad", [2], "broken")
        ms.add_looks({"2": self.look(1)})
        self.assertEqual(ms.NO_LOOKS, {})
        self.assertRaises(ms.OpError, ms.no_looks, "bad", [2], "x")

    def test_scan_tells_a_missing_thumbnail_from_a_silent_device(self):
        for st, down in ((404, False), (500, False), (403, True), (503, True), (0, True)):
            with mock.patch.object(ms, "dev_request", lambda *a, **k: (st, {}, b"")):
                ms.REST = ms.DeviceRest()
                if down:
                    self.assertRaises(ms.DeviceDown, ms.get_thumb, 5, store=False)
                else:
                    self.assertIsNone(ms.get_thumb(5, store=False))

    # ---- nejlepsi ze serie ----
    def burst(self, faces, boxes=None, **kw):
        """Serie stejnych fotek 1, 2, ... po vterine; faces = posouzene obliceje, boxes = kolik jich zna zarizeni."""
        ms.FACES.clear()
        for i in range(1, len(faces) + 1):
            self.dev.photo(i, "2020-05-01 10:00:0{}".format(i), **kw.get("p{}".format(i), {}))
        for n in range(len(faces)):
            if (boxes or [1] * len(faces))[n]:
                self.dev.face(10 + n, [n + 1])
        out = self.cleanup({n + 1: self.look(n) for n in range(len(faces))})
        self.assertEqual(out["faces"], [0, len(faces)])
        ms.add_faces({str(n + 1): f for n, f in enumerate(faces) if f is not None})
        g, = ms.view_cleanup()["copies"]
        return g

    @staticmethod
    def face(x=0.3, sharp=0.4, shut=0.1, size=0.2):
        return [x, 0.4, size, sharp, shut]

    def test_best_of_series_open_eyes_and_sharp(self):
        f = self.face
        g = self.burst([[f(shut=0.7), f(0.7)], [f(sharp=0.05), f(0.7)], [f(), f(0.7)], [f()]])
        self.assertEqual((g["ids"], g["faces"]), ([3, 4, 1, 2], True))
        self.assertEqual(g["marks"], {1: [1, 0, 0], 2: [0, 1, 0], 4: [0, 0, 1]})

    def test_best_of_series_profile_without_eyes(self):
        f = self.face
        g = self.burst([[f(sharp=0.05, shut=-1)], [f(shut=-1)], [f(shut=0.9)]])
        self.assertEqual(g["marks"], {1: [0, 1, 0], 3: [1, 0, 0]})
        self.assertEqual(g["ids"][0], 2)

    def test_best_of_series_ignores_background_and_sleepers(self):
        f = self.face
        g = self.burst([[f(shut=0.6), f(0.8, shut=0.9, size=0.04)], [f(shut=0.62), f(0.8, size=0.04)]])
        self.assertNotIn("marks", g)

    def test_best_of_series_keeps_favorites_and_full_size(self):
        f = self.face
        big = dict(width=4000, height=3000)
        g = self.burst([[f(shut=0.7)], [f()], [f()]], p1=big, p2=big, p3=dict(width=400, height=300))
        self.assertEqual(g["ids"], [2, 1, 3])
        ms.run_op({"op": "fav_add", "ids": [1]})
        g, = ms.view_cleanup()["copies"]
        self.assertEqual((g["ids"][0], g["extra"]), (1, [2, 3]))

    def test_faces_todo_looks_where_other_shots_have_a_face(self):
        g = self.burst([None, [self.face()]], boxes=[1, 0])
        self.assertIs(g["faces"], False)
        self.assertNotIn("marks", g)                            # dokud neni posouzena cela skupina, nic se nemeni
        ms.FACES.clear()
        ms.LOOKS_REV += 1
        todo = dict(ms.faces_todo())
        self.assertEqual(todo[1], [[0.3, 0.2, 0.25, 0.3]])
        self.assertEqual([round(v, 4) for v in todo[2][0]], [0.2375, 0.125, 0.375, 0.45, 1])

    def test_faces_are_saved_checked_and_forgotten(self):
        self.burst([[self.face()], []])
        ms.save_looks()
        ms.FACES.clear()
        ms.load_looks()
        self.assertEqual(ms.FACES, {1: [self.face()], 2: []})
        for bad in ({"1": None}, {"1": [[1, 2]]}, {"1": [[0, 0, 0, 0, 0]]}, {"1": [[float("nan"), 0, 1, 0, 0]]}):
            self.assertRaises(ms.OpError, ms.add_faces, bad)
        self.dev.add("Content", [{"id": 1}], 11)
        ms.sync()
        self.assertNotIn(1, ms.FACES)

    def test_face_model_is_checked(self):
        self.addCleanup(setattr, ms, "MODEL_DIR", ms.MODEL_DIR)
        ms.MODEL_DIR = os.path.join(self.tmp.name, "model")
        self.addCleanup(setattr, ms.urllib.request, "urlopen", ms.urllib.request.urlopen)
        ms.urllib.request.urlopen = lambda *a, **k: io.BytesIO(b"something else")
        self.assertRaises(ms.OpError, ms.get_face_model)
        self.assertFalse(os.path.exists(ms.MODEL_DIR))

    def test_search(self):
        self.dev.add("Location", [{"id": 1, "name": "Pustevny", "district": "Trojanovice", "country_id": 7}])
        self.dev.add("Translation", [{"id": 1, "type": 4, "record_id": 7, "language": "en", "string": "Czechia"}])
        self.dev.photo(1, "2021-10-24 10:00:00", location_id=1)
        self.dev.photo(2, "2021-11-24 10:00:00")
        ms.sync()
        for q, want in (("pustevny", [1]), ("czech 2021", [1]), ("10/2021", [1]), ("24.10.2021", [1]),
                        ("24. 11. 2021", [2]), ("2021-11", [2]), ("říjen", [1]), ("2021", [2, 1]), ("nic", [])):
            self.assertEqual(ms.search(q), want, q)

    # ---- lide ----
    def people(self):
        lib = ms.view_library()
        return ({p["name"]: (sorted(p["ids"]), p["ask"]) for p in lib["people"]},
                {g["id"]: sorted(g["ids"]) for g in lib["groups"]})

    def crowd(self):
        for i in range(1, 9):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        self.dev.person(1, "Alena")
        self.dev.person(2, "Bořek")
        self.dev.person(3)
        self.dev.face(11, [1, 2], 1, 1)
        self.dev.face(12, [3], 1, 0)        # odhad, ze je to Alena
        self.dev.face(21, [4], 2, 1)
        self.dev.face(31, [5, 6], 3)        # nepojmenovana skupina
        self.dev.face(32, [7], 3)
        self.dev.face(41, [8])              # nikomu neprirazeny oblicej
        ms.sync()

    def test_people_groups_and_guesses(self):
        self.crowd()
        self.assertEqual(self.people(), ({"Alena": ([1, 2], 1), "Bořek": ([4], 0)}, {3: [5, 6, 7]}))
        self.assertEqual([(f["f"], f["n"]) for f in ms.guessed_faces(3)], [(31, 2), (32, 1)])
        ms.run_op({"op": "person_review", "person": 1, "accept": [12], "reject": []})
        self.assertEqual(self.people()[0]["Alena"], ([1, 2, 3], 0))

    def test_name_group_as_new_person(self):
        self.crowd()
        ms.run_op({"op": "person_name", "person": 3, "name": " Cyril ", "accept": [31], "reject": [32]})
        self.assertEqual(self.dev.calls[-2], ("PUT", "person/3", {"name": "Cyril", "acceptFaceIds": [31],
                                                                  "rejectFaceIds": [32]}))
        self.assertEqual(self.people()[0]["Cyril"], ([5, 6], 0))
        self.assertEqual(self.people()[1], {})

    def test_rejected_face_is_not_the_photo(self):
        self.crowd()
        self.dev.covers[3] = 7              # fotka skupiny je prave ten oblicej, ktery tam nepatri
        self.dev.face(51, [5], 2, 1)        # na fotce 5 je jeste nekdo, lepsi je fotka 6
        ms.sync()
        self.assertEqual(ms.get_thumb(3, "person"), png(7))
        before = ms.view_library()["groups"][0]["rv"]
        out = ms.run_op({"op": "person_name", "person": 3, "name": "Cyril", "accept": [31], "reject": [32]})
        self.assertNotIn("warning", out)
        self.assertEqual(self.dev.calls[-1], ("PUT", "person/3", {"profilePhotoContentId": 6}))
        self.assertEqual(ms.get_thumb(3, "person"), png(6))
        cyril = next(p for p in ms.view_library()["people"] if p["name"] == "Cyril")
        self.assertNotEqual(cyril["rv"], before)        # jinak prohlizec dal ukazuje starou

    def test_photo_not_set_keeps_the_name(self):
        self.crowd()
        self.dev.fail_cover = True
        out = ms.run_op({"op": "person_name", "person": 3, "name": "Cyril", "accept": [31], "reject": [32]})
        self.assertIn("warning", out)
        self.assertEqual(self.people()[0]["Cyril"], ([5, 6], 0))

    def test_person_photos(self):
        self.crowd()
        self.dev.photo(9, "2020-05-09 10:00:00", type=2)
        self.dev.face(13, [9], 1, 1)        # video fotkou osoby byt nemuze
        self.dev.face(51, [1], 2, 1)
        ms.sync()
        mine = ms.person_photos(lambda r, pid, ok: ok and pid == 1)
        self.assertEqual([f["cid"] for f in mine], [2, 1])
        ms.run_op({"op": "person_cover", "person": 1, "id": 1})
        self.assertEqual(ms.get_thumb(1, "person"), png(1))

    def test_rejected_faces_can_be_named(self):
        self.crowd()
        self.dev.face(33, [8], 3, 1)
        ms.run_op({"op": "person_rename", "person": 3, "name": "Dana"})
        ms.run_op({"op": "person_review", "person": 3, "accept": [], "reject": [32]})
        ms.run_op({"op": "person_review", "person": 3, "accept": [], "reject": [31]})
        self.assertEqual([f["f"] for f in ms.rejected_faces()], [31, 32])       # posledni zamitnuty prvni
        self.assertEqual(ms.view_library()["rejected"], 2)
        ms.run_op({"op": "person_name", "person": None, "name": "Cyril", "accept": [31, 32], "reject": []})
        self.assertEqual(self.people()[0]["Cyril"], ([5, 6, 7], 0))
        self.assertEqual((ms.rejected_faces(), ms.view_library()["rejected"]), ([], 0))

    def test_refused_reject_does_not_stop_naming(self):
        self.crowd()
        self.dev.fail_reject = True
        out = ms.run_op({"op": "person_name", "person": 3, "name": "Alena", "accept": [31], "reject": [32]})
        self.assertIn("warning", out)
        self.assertEqual(self.people()[0]["Alena"][0], [1, 2, 5, 6])

    def test_only_guess_can_be_rejected(self):
        self.crowd()
        ms.run_op({"op": "person_review", "person": 1, "accept": [], "reject": [12]})
        self.assertEqual(self.dev.calls[-1], ("PUT", "person/1", {"acceptFaceIds": [11], "rejectFaceIds": [12]}))
        self.assertEqual(self.people()[0]["Alena"], ([1, 2], 0))
        self.assertEqual([f["f"] for f in ms.rejected_faces()], [12])

    def test_reject_only_when_confirmed_face_is_refused(self):
        self.crowd()
        self.dev.fail_confirmed = True
        ms.run_op({"op": "person_review", "person": 1, "accept": [], "reject": [12]})
        self.assertEqual(self.dev.calls[-1], ("PUT", "person/1", {"acceptFaceIds": [], "rejectFaceIds": [12]}))
        self.assertEqual(self.people()[0]["Alena"], ([1, 2], 0))

    def test_refused_reject_is_remembered_here(self):
        self.crowd()
        self.dev.fail_reject = True
        out = ms.run_op({"op": "person_review", "person": 1, "accept": [], "reject": [12]})
        self.assertIn("warning", out)
        for _ in range(2):
            self.assertEqual(self.people()[0]["Alena"], ([1, 2], 0))
            self.assertEqual((ms.guessed_faces(1), [f["f"] for f in ms.rejected_faces()]), ([], [12]))
            ms.people_hidden._read.clear()      # jako po restartu, a zarizeni nabidku zopakuje
            self.dev.face(12, [], 1, 0)
            ms.sync()
        self.dev.fail_reject = False
        ms.run_op({"op": "person_name", "person": None, "name": "Alena", "accept": [12], "reject": []})
        self.assertEqual((self.people()[0]["Alena"], ms.rejected_faces()), (([1, 2, 3], 0), []))

    def test_unknown_group_goes_away_and_back(self):
        self.crowd()
        calls = len(self.dev.calls)
        ms.people_hidden.group(ms, {"person": 3, "on": True})
        lib = ms.view_library()
        self.assertEqual((lib["groups"], [g["id"] for g in lib["unknown"]], len(self.dev.calls)), ([], [3], calls))
        self.dev.person(9)                      # zarizeni skupinu posklada znovu pod jinym cislem
        self.dev.face(31, [], 9)
        self.dev.face(32, [], 9)
        ms.sync()
        self.assertEqual([g["id"] for g in ms.view_library()["unknown"]], [9])
        ms.people_hidden.group(ms, {"person": 9, "on": False})
        self.assertEqual([g["id"] for g in ms.view_library()["groups"]], [9])
        self.assertRaises(ms.people_hidden.HiddenError, ms.people_hidden.group, ms, {"person": 1, "on": True})

    def test_damaged_hidden_file_is_kept(self):
        self.crowd()
        with open(ms.people_hidden.FILE, "w") as f:
            f.write("{")
        self.assertEqual(self.people()[1], {3: [5, 6, 7]})
        self.assertRaises(ms.people_hidden.HiddenError, ms.people_hidden.group, ms, {"person": 3, "on": True})

    def test_taken_name_is_refused(self):
        self.crowd()
        with self.assertRaisesRegex(ms.OpError, "must be unique"):
            ms.run_op({"op": "person_rename", "person": 1, "name": "Alena"})

    def test_reject_survives_known_name(self):
        self.crowd()
        ms.run_op({"op": "person_name", "person": 3, "name": "Alena", "accept": [31], "reject": [32]})
        self.assertEqual(self.dev.calls[-2:], [("PUT", "person/3", {"acceptFaceIds": [31], "rejectFaceIds": [32]}),
                                               ("POST", "person/merge", {"pids": [1, 3], "fids": [31]})])
        self.assertEqual(self.people()[0]["Alena"], ([1, 2, 5, 6], 1))
        self.assertEqual([f["f"] for f in ms.rejected_faces()], [32])

    def test_name_group_as_known_person(self):
        self.crowd()
        ms.run_op({"op": "person_name", "person": 3, "name": "alena", "accept": [31, 32], "reject": []})
        self.assertEqual(self.dev.calls[-1], ("POST", "person/merge", {"pids": [1, 3], "fids": [31, 32]}))
        self.assertEqual(self.people()[0]["Alena"], ([1, 2, 5, 6, 7], 1))

    def test_name_single_face(self):
        self.crowd()
        ms.run_op({"op": "person_name", "person": None, "name": "Bořek", "accept": [41]})
        self.assertEqual(self.people()[0]["Bořek"][0], [4, 8])

    def test_merge_keeps_chosen_name(self):
        self.crowd()
        self.dev.merge_keeps = max          # zarizeni si necha tu druhou osobu
        out = ms.run_op({"op": "person_merge", "ids": [1, 2]})
        self.assertEqual(out["person"], 2)
        self.assertEqual(self.people()[0], {"Alena": ([1, 2, 3, 4], 0)})

    def test_person_edit_and_delete(self):
        self.crowd()
        ms.run_op({"op": "person_rename", "person": 2, "name": "Dana"})
        ms.run_op({"op": "person_cover", "person": 1, "id": 2})
        ms.run_op({"op": "person_remove", "person": 1, "ids": [1]})
        self.assertEqual(self.people()[0], {"Alena": ([2], 1), "Dana": ([4], 0)})
        ms.run_op({"op": "person_delete", "ids": [1]})
        self.assertEqual(list(self.people()[0]), ["Dana"])
        self.assertEqual(len(self.ids()), 8)
        calls = len(self.dev.calls)
        for p in ({"op": "person_merge", "ids": [2]}, {"op": "person_merge", "ids": [2, 99]},
                  {"op": "person_review", "person": 2}, {"op": "person_name", "name": "X", "accept": []},
                  {"op": "person_name", "name": " ", "accept": [41]}):
            self.assertRaises(ms.OpError, ms.run_op, p)
        self.assertEqual(len(self.dev.calls), calls)

    def test_people_the_device_did_not_see(self):
        self.crowd()
        pm, calls = ms.people_marks, len(self.dev.calls)
        def mark(on=True, person=1, ids=(8,)):
            return pm.mark(ms, {"person": person, "ids": list(ids), "on": on})
        before = self.people()[0]["Alena"][0]
        self.assertEqual(mark(ids=[1, 8]), 1)       # na 1 ji zarizeni vidi samo
        self.assertEqual(self.people()[0]["Alena"][0], sorted(before + [8]))
        self.assertEqual(ms.item_detail(8)["marks"], [{"pid": 1, "name": "Alena"}])
        self.assertEqual((mark(), mark(False), mark(False), mark()), (0, 1, 0, 1))
        for bad in ({"person": 99, "ids": [8], "on": True}, {"person": 3, "ids": [8], "on": True}, {"person": 1, "ids": [], "on": True}, {"person": 1, "ids": ["8"], "on": True}):
            self.assertRaises(pm.MarkError, pm.mark, ms, bad)
        self.assertEqual(len(self.dev.calls), calls)
        # odebrani: zarizeni se ptame jen na fotku, na ktere obliceje zna
        ms.run_op({"op": "person_remove", "person": 1, "ids": [8]})
        self.assertEqual(len(self.dev.calls), calls)
        mark()
        ms.run_op({"op": "person_remove", "person": 1, "ids": [1, 8]})
        self.assertEqual(self.dev.calls[-1], ("DELETE", "person/1/content", [1]))
        self.assertEqual(self.people()[0]["Alena"][0], [2])
        # slouceni a nahrazena fotka
        mark()
        self.dev.merge_keeps = max
        ms.run_op({"op": "person_merge", "ids": [1, 2]})
        self.assertIn(8, self.people()[0]["Alena"][0])
        self.assertEqual(pm.shown(ms), {(2, 8)})
        pm.copy(ms, 8, 7)
        self.assertEqual(pm.shown(ms), {(2, 7), (2, 8)})
        # poskozeny soubor nic nerozbije a zustane, jak je
        with open(pm.FILE, "w") as f:
            f.write('{"marks": [[1, 2]]}')
        ms.set_catalog(ms.CAT)
        self.assertNotIn(8, self.people()[0]["Alena"][0])
        self.assertRaises(pm.MarkError, mark, True, 2)
        with open(pm.FILE) as f:
            self.assertEqual(f.read(), '{"marks": [[1, 2]]}')

    # ---- mista, stitky, vylety ----
    def places(self):
        self.dev.add("Translation", [{"id": 1, "type": 4, "record_id": 7, "language": "en", "string": "Croatia"},
                                     {"id": 2, "type": 1, "record_id": 5, "language": "en", "string": "Rovinj"}])
        self.dev.add("Location", [{"id": 1, "city_id": 5, "country_id": 7}])

    def test_places_are_guessed_nearby_only(self):
        self.places()
        self.dev.photo(1, "2020-05-01 10:00:00", location_id=1, geo_lat=45.08, geo_lon=13.64)
        self.dev.photo(2, "2020-05-02 10:00:00", geo_lat=45.09, geo_lon=13.65)
        self.dev.photo(3, "2020-05-03 10:00:00", geo_lat=45.50, geo_lon=13.64)
        self.dev.photo(4, "2020-05-04 10:00:00", geo_lat=0.0, geo_lon=0.0)
        ms.sync()
        lib = ms.view_library()
        by = {i["id"]: i for i in lib["items"]}
        self.assertEqual(lib["places"], [{"c": "Chorvatsko", "n": "Rovinj"}])
        self.assertEqual([by[i].get("p") for i in (1, 2, 3, 4)], [0, 0, None, None])
        self.assertEqual((by[2]["la"], "la" in by[4]), (45.09, False))
        self.assertEqual(ms.search("chorvatsko"), [2, 1])
        self.assertIn("poblíž", ms.item_detail(2)["place"])

    def test_czech_tags_are_merged(self):
        self.dev.add("Tag", [{"id": 1, "name": "bike"}, {"id": 2, "name": "bicycle"}, {"id": 3, "name": "Moje"}])
        self.dev.add("TagContent", [{"id": 1, "content_id": 1, "tag_id": 1}, {"id": 2, "content_id": 1, "tag_id": 2},
                                    {"id": 3, "content_id": 1, "tag_id": 3}])
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        lib = ms.view_library()
        self.assertEqual([lib["tags"][t]["name"] for t in lib["items"][0]["t"]], ["Moje", "kolo"])
        self.assertEqual((ms.search("kolo"), ms.search("bicycle")), ([1], [1]))

    def test_trips(self):
        self.places()
        n = 0
        for d in range(1, 29):
            away = d in (10, 11, 13)        # 12. se nefotilo, vylet to neprerusi
            for k in range(0 if d == 12 else 5):
                n += 1
                pos = {} if k == 4 else dict(geo_lat=45.08, geo_lon=13.64, location_id=1) if away else \
                    dict(geo_lat=49.59, geo_lon=17.25)
                self.dev.photo(n, "2020-05-{:02d} 1{}:00:00".format(d, k), **pos)
        ms.sync()
        trips = ms.view_trips()["items"]
        self.assertEqual([(t["place"], t["country"], len(t["ids"]), (t["b"] - t["a"]) // 86400) for t in trips],
                         [("Rovinj", "Chorvatsko", 15, 3)])

    def test_trip_cover_is_kept(self):
        self.places()
        for d in range(1, 29):
            for k in range(5):
                pos = dict(geo_lat=45.08, geo_lon=13.64, location_id=1) if d in (10, 11, 12) else \
                    dict(geo_lat=49.59, geo_lon=17.25)
                self.dev.photo(d * 10 + k, "2020-05-{:02d} 1{}:00:00".format(d, k), **pos)
        ms.sync()

        def trip(user=None):
            return ms.trips_shown(user)["items"][0]
        first = trip()
        ms.set_trip({"trip": first["id"], "id": 104}, "photo")
        ms.set_trip({"trip": first["id"], "id": 112, "user": ME}, "photo")
        self.assertEqual((trip()["cover"], trip(ME)["cover"]), (112, 112))
        for bad in (10, 9999, "x"):         # z domova, neznama, nesmysl
            with self.assertRaises(ms.OpError):
                ms.set_trip({"trip": first["id"], "id": bad}, "photo")
        for k in range(5):                  # vylet zacne o den driv, ma tedy jine id
            self.dev.photo(900 + k, "2020-05-09 2{}:00:00".format(k % 4), geo_lat=45.08, geo_lon=13.64, location_id=1)
            self.dev.photo(90 + k, "2020-05-09 1{}:00:00".format(k), geo_lat=45.08, geo_lon=13.64, location_id=1)
        ms.sync()
        self.assertNotEqual(trip()["id"], first["id"])
        self.assertEqual(trip()["cover"], 112)
        ms.run_op({"op": "trash", "ids": [112]})
        self.assertNotIn(trip()["cover"], (104, 112))
        ms.run_op({"op": "recover", "ids": [112]})
        self.assertEqual(trip()["cover"], 112)
        for damaged in ("{", "[]", '{"trips": 5}', '{"trips": [{"ids": [1], "at": 1}]}', '{"trips": ["x"]}'):
            with open(ms.COVERS_FILE, "w") as f:
                f.write(damaged)
            self.assertIn(trip()["cover"], trip()["ids"])
            with self.assertRaises(ms.OpError):
                ms.set_trip({"trip": trip()["id"], "id": 104}, "photo")
            with open(ms.COVERS_FILE) as f:
                self.assertEqual(f.read(), damaged)

    def test_trip_name_is_kept(self):
        self.places()
        for d in range(1, 29):
            for k in range(9):
                pos = dict(geo_lat=45.08, geo_lon=13.64, location_id=1) if d in (10, 11, 12, 20, 21) else \
                    dict(geo_lat=49.59, geo_lon=17.25)
                self.dev.photo(d * 10 + k, "2020-05-{:02d} 1{}:00:00".format(d, k), **pos)
        ms.sync()

        def trips(user=None):
            return [(t.get("name"), t["cover"]) for t in ms.trips_shown(user)["items"]]
        with open(ms.COVERS_FILE, "w") as f:
            f.write('{"trips": [104]}')     # zapis z prvni verze, jen cisla fotek
        later, first = ms.trips_shown()["items"]
        self.assertEqual(trips(), [(None, later["cover"]), (None, 104)])
        ms.set_trip({"trip": first["id"], "name": "Moře"}, "name")
        ms.set_trip({"trip": first["id"], "name": " Moře s dětmi ", "user": ME}, "name")
        self.assertEqual(trips(), [(None, later["cover"]), ("Moře s dětmi", 104)])
        self.assertEqual(trips(ME), trips())
        with open(ms.COVERS_FILE, encoding="utf-8") as f:
            rows = json.load(f)["trips"]
        self.assertEqual([sorted(r) for r in rows], [["at", "ids", "photo"], ["at", "ids", "name"]])
        self.assertLessEqual(len(rows[1]["ids"]), ms.TRIP_MARKS)
        ms.run_op({"op": "trash", "ids": list(range(100, 109))})        # zmizi cely prvni den, vylet ma jine id
        self.assertNotEqual(ms.trips_shown()["items"][1]["id"], first["id"])
        self.assertEqual(trips()[1][0], "Moře s dětmi")
        with self.assertRaises(ms.OpError):
            ms.set_trip({"trip": 5, "name": "Nikde"}, "name")
        ms.set_trip({"trip": ms.trips_shown()["items"][1]["id"], "name": ""}, "name")
        self.assertFalse(trips()[1][0])

    def test_trips_of_one_user(self):
        self.places()
        n = 0
        for d in range(1, 29):
            for user in (ME, OTHER):        # druhy uzivatel zustal cely mesic doma
                away = user == ME and d in (10, 11, 12)
                for k in range(5):
                    n += 1
                    pos = dict(geo_lat=45.08, geo_lon=13.64, location_id=1) if away else \
                        dict(geo_lat=49.59, geo_lon=17.25)
                    self.dev.photo(n, "2020-05-{:02d} 1{}:00:00".format(d, k), user_id=user, **pos)
        ms.sync()
        self.assertEqual([len(t["ids"]) for t in ms.view_trips(ME)["items"]], [15])
        self.assertEqual(ms.view_trips(OTHER)["items"], [])
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port, ms.UI_PORT = srv.server_address[1], srv.server_address[1]
        try:
            for user, trips in ((ME, 1), (OTHER, 0), (999, 0), ("x", 0)):
                c = http.client.HTTPConnection("127.0.0.1", port)
                c.request("GET", "/api/trips?user={}".format(user))
                self.assertEqual(len(json.loads(c.getresponse().read())["items"]), trips, user)
                c.close()
        finally:
            ms.UI_PORT = 8787
            srv.shutdown()
            srv.server_close()

    def test_tiles_are_cached_and_checked(self):
        ms.TILE_DIR = os.path.join(self.tmp.name, "tiles")
        seen = []

        class Reply:
            def __init__(self, req, timeout):
                seen.append(req)

            def read(self):
                return b"\x89PNGx"

            def __enter__(self):
                return self

            def __exit__(self, *a):
                pass
        real, ms.urllib.request.urlopen = ms.urllib.request.urlopen, Reply
        try:
            self.assertEqual([ms.get_tile(3, 1, 2) for _ in range(2)], [b"\x89PNGx"] * 2)
            self.assertIsNone(ms.get_tile(3, 8, 0))
        finally:
            ms.urllib.request.urlopen = real
        self.assertEqual([r.full_url for r in seen], ["https://tile.openstreetmap.org/3/1/2.png"])
        self.assertNotIn("Authorization", seen[0].headers)     # klic k zarizeni tam nesmi odejit

    def test_export_keeps_names_and_skips_existing(self):
        self.dev.photo(1, "2020-05-01 10:00:00", filename="a.jpg")
        self.dev.photo(2, "2020-05-02 10:00:00", filename="a.jpg")
        self.dev.photo(3, filename="../zly.jpg")
        ms.sync()
        out = os.path.join(self.tmp.name, "out")

        def run():
            job = ms.new_export_job(out)
            ms.export_worker(job, [1, 2, 3], True)
            return job["ok"], job["skip"], job["errors"]
        self.assertEqual(run(), (3, 0, []))
        self.assertEqual(sorted(os.listdir(os.path.join(out, "2020", "05"))), ["a.jpg", "a_2.jpg"])
        self.assertEqual(os.listdir(os.path.join(out, "Bez data")), ["zly.jpg"])
        self.assertEqual(run(), (0, 3, []))

    # ---- otaceni ----
    def rotatable(self, **kw):
        real = fake_monument.image
        self.addCleanup(setattr, fake_monument, "image", real)
        fake_monument.image = lambda cid, size="tn": b"\xff\xd8" + size.encode() + str(cid).encode()
        ms.SAFE_DIR = os.path.join(self.tmp.name, "originals")
        self.dev.photo(1, "2020-05-01 10:00:00", **kw, filesize=7)
        ms.sync()

    def test_rotation_is_saved_and_reverted(self):
        self.rotatable()
        self.assertEqual(ms.get_thumb(1), b"\xff\xd8tn1")
        self.assertEqual(ms.rotation_source(1), (0, b"\xff\xd8orig1"))
        out = ms.save_rotation(1, 90, b"\xff\xd8turned\r\n--x", (64, 48))
        self.assertEqual(ms.view_library()["items"][0]["r"], out["r"])
        self.assertEqual(ms.get_thumb(1), b"\xff\xd8turned\r\n--x")
        self.assertEqual(ms.rotation_source(1), (90, b"\xff\xd8orig1"))       # original zustal
        self.assertEqual(os.listdir(ms.SAFE_DIR), [])
        ms.save_rotation(1, 0, b"", (64, 48))
        self.assertEqual((self.dev.edits, ms.get_thumb(1)), ({}, b"\xff\xd8tn1"))

    def test_rotation_waits_until_device_redraws(self):
        self.rotatable()
        self.dev.edit_lag = 4
        self.assertFalse(ms.save_rotation(1, 90, b"\xff\xd8turned", (64, 48))["stale"])
        self.assertEqual(ms.dev_request(ms.image_path(1, "fs"))[2], b"\xff\xd8turned")
        rv = ms.view_library()["items"][0]["r"]
        self.assertEqual(rv, ms.CAT.last_tid)       # verze z logu, dalsi synchronizace ji uz nezmeni
        ms.save_rotation(1, 180, b"\xff\xd8again", (64, 48))
        self.assertEqual(ms.rotation_source(1)[0], 180)

    def test_rotation_keeps_backup_when_device_loses_original(self):
        self.rotatable()
        self.dev.loses_original = True
        with self.assertRaisesRegex(ms.OpError, "Záloha"):
            ms.save_rotation(1, 90, b"\xff\xd8turned", (64, 48))
        self.assertEqual(self.dev.edits, {})
        with open(os.path.join(ms.SAFE_DIR, "1_p1.jpg"), "rb") as f:
            self.assertEqual(f.read(), b"\xff\xd8orig1")

    def test_rotation_refuses_phone_edits_and_foreign_photos(self):
        self.rotatable()
        self.dev.edits[1] = b"\xff\xd8x", json.dumps({"operations": [{"type": "filter", "options": {}}]}).encode()
        self.assertRaises(ms.OpError, ms.save_rotation, 1, 90, b"\xff\xd8turned", (1, 1))
        self.dev.photo(2, "2020-05-01 10:00:00", user_id=OTHER)
        self.dev.photo(3, "2020-05-01 10:00:00", type=2)
        ms.sync()
        for cid in (2, 3, 99):
            self.assertRaises(ms.OpError, ms.save_rotation, cid, 90, b"\xff\xd8turned", (1, 1))
        self.assertEqual(self.dev.calls, [])

    def export(self, ids, **kw):
        out = os.path.join(self.tmp.name, "out")
        jid = ms.export_start(dict({"ids": ids, "dir": out}, **kw))["job"]
        job = ms.EXPORT_JOBS[jid]
        for _ in range(500):
            if job["finished"]:
                break
            threading.Event().wait(0.01)
        self.assertTrue(job["finished"])
        return job

    def test_export_album_into_its_own_folder(self):
        for i in (1, 2):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        ms.sync()
        req = {"ids": [1, 2], "dir": os.path.join(self.tmp.name, "out"), "folder": "Léto 2020 / moře?"}
        plan = ms.export_plan(*ms.export_params(req))
        self.assertEqual((plan["have"], plan["bytes"]), (0, sum(len(png(i)) for i in (1, 2))))
        self.assertFalse(os.path.exists(req["dir"]))            # odhad nic nezaklada
        job = self.export([1, 2], folder=req["folder"])
        self.assertEqual((job["ok"], job["bytes"]), (2, plan["bytes"]))
        out = os.path.join(req["dir"], "Léto 2020 _ moře_")
        self.assertEqual(sorted(os.listdir(out)), ["p1.jpg", "p2.jpg"])
        with open(os.path.join(out, "p1.jpg"), "rb") as f:
            self.assertEqual(f.read(), png(1))
        self.assertEqual(ms.export_plan(*ms.export_params(req))["have"], 2)

    def test_export_never_overwrites_other_files(self):
        self.dev.photo(1, "2020-05-01 10:00:00", filename="a.jpg")
        ms.sync()
        out = os.path.join(self.tmp.name, "out")
        os.makedirs(out)
        for name in ("a.jpg", "a_1.jpg"):
            with open(os.path.join(out, name), "w") as f:
                f.write("moje")
        self.assertEqual(self.export([1])["ok"], 1)
        self.assertEqual(self.export([1])["skip"], 1)
        self.assertEqual(sorted(os.listdir(out)), ["a.jpg", "a_1.jpg", "a_1_2.jpg"])
        for name in ("a.jpg", "a_1.jpg"):
            with open(os.path.join(out, name)) as f:
                self.assertEqual(f.read(), "moje")

    def test_export_with_wrong_size_in_catalog_makes_no_copies(self):
        self.dev.photo(1, "2020-05-01 10:00:00", filesize=5)
        self.dev.photo(2, "2020-05-01 10:00:00", filesize=None)
        ms.sync()
        self.assertEqual(self.export([1, 2])["ok"], 2)
        self.assertEqual(self.export([1, 2])["skip"], 2)
        self.assertEqual(sorted(os.listdir(os.path.join(self.tmp.name, "out"))), ["p1.jpg", "p2.jpg"])

    def test_export_survives_outage(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        self.dev.fail_next = 2
        self.assertEqual(self.export([1])["ok"], 1)
        self.dev.fail_next = 99
        job = self.export([1], folder="jinam")
        self.assertEqual((job["fail"], job["errors"][0][0]), (1, "p1.jpg"))
        self.assertEqual(os.listdir(os.path.join(self.tmp.name, "out", "jinam")), [])

    def test_export_stops_when_device_is_gone(self):
        for i in range(1, 10):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        ms.sync()
        self.dev.fail_next = 999
        job = self.export(list(range(1, 10)))
        self.assertEqual((job["stopped"], job["fail"]), ("Zařízení neodpovídá", 5))

    def test_export_stops_when_folder_is_not_writable(self):
        for i in (1, 2):
            self.dev.photo(i, "2020-05-0{} 10:00:00".format(i))
        ms.sync()
        with open(os.path.join(self.tmp.name, "soubor"), "w"):
            pass
        job = self.export([1, 2], dir=os.path.join(self.tmp.name, "soubor"), folder="x")
        self.assertEqual((job["stopped"], job["done"]), ("Do složky nejde zapisovat", 0))

    def test_export_refuses_full_disk_and_second_run(self):
        self.dev.photo(1, "2020-05-01 10:00:00", filesize=10 ** 18)
        self.dev.photo(2, "2020-05-01 10:00:00")
        ms.sync()
        self.assertRaisesRegex(ms.OpError, "dost místa", self.export, [1])
        self.assertRaisesRegex(ms.OpError, "celou cestu", self.export, [2], dir="relativni")
        ms.EXPORT_JOBS["bezi"] = ms.new_export_job("x")
        try:
            self.assertRaisesRegex(ms.OpError, "běží", self.export, [2])
        finally:
            del ms.EXPORT_JOBS["bezi"]

    def test_folder_names(self):
        self.assertEqual([ms.safe_folder(n) for n in ("a/b", "..", "CON", " Alpy. ", None)],
                         ["a_b", "", "_CON", "Alpy", ""])
        for d in ("B", "a", ".skryta"):
            os.makedirs(os.path.join(self.tmp.name, "d", d))
        got = ms.list_folders(os.path.join(self.tmp.name, "d", "neni"))
        self.assertEqual([d["name"] for d in got["dirs"]], ["a", "B"])
        self.assertEqual(got["parent"], os.path.normpath(self.tmp.name))

    def test_foreign_pages_are_refused(self):
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        port, ms.UI_PORT = srv.server_address[1], srv.server_address[1]
        try:
            for hdr, want in (({}, 200), ({"Origin": "http://127.0.0.1:%d" % port}, 200),
                              ({"Origin": "https://evil.example"}, 403), ({"Host": "evil.example"}, 403)):
                c = http.client.HTTPConnection("127.0.0.1", port)
                c.request("GET", "/api/status", headers=hdr)
                self.assertEqual(c.getresponse().status, want, hdr)
                c.close()
        finally:
            ms.UI_PORT = 8787
            srv.shutdown()
            srv.server_close()


class PhoneCodeTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(ms.CONFIG.update, dict(ms.CONFIG))
        ms.CONFIG.update(host="10.0.0.5", port=8201, clid="12", auth="tajny-klic", serial="S1")

    def test_code_is_a_qr_code_of_the_connection(self):
        real, seen = ms.qr_code.matrix, []
        self.addCleanup(setattr, ms.qr_code, "matrix", real)
        ms.qr_code.matrix = lambda d: seen.append(d) or real(d)
        rows = ms.phone_code()
        self.assertEqual(json.loads(seen[0].decode().split(":", 1)[1]),
                         {"host": "10.0.0.5", "port": "8201", "clid": "12", "auth": "tajny-klic", "serial": "S1"})
        self.assertEqual({len(r) for r in rows}, {len(rows)})
        for y, x in ((0, 0), (0, -7), (-7, 0)):      # tri rohove znacky
            self.assertEqual([r[x:][:7] for r in rows[y:][:7]],
                             ["1111111", "1000001", "1011101", "1011101", "1011101", "1000001", "1111111"])

    def test_known_code(self):
        # precteno nezavislou cteckou (OpenCV)
        text = "\n".join("".join(map(str, r)) for r in ms.qr_code.matrix(b"homephotos"))
        self.assertEqual(hashlib.sha1(text.encode()).hexdigest(), "5beb29949254f26abd0deae758289b35f220b729")

    def test_no_code_without_credentials(self):
        ms.CONFIG.update(auth="")
        self.assertRaises(ValueError, ms.phone_code)

    def test_code_is_not_given_to_a_plain_link(self):
        srv = ms.ThreadingHTTPServer(("127.0.0.1", 0), ms.Handler)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(setattr, ms, "UI_PORT", ms.UI_PORT)
        ms.UI_PORT = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def status(**kw):
            url = "http://127.0.0.1:{}/api/phone_code".format(ms.UI_PORT)
            try:
                with urllib.request.urlopen(urllib.request.Request(url, **kw)) as r:
                    return r.status, r.read()
            except urllib.error.HTTPError as e:
                return e.code, e.read()
        self.assertNotIn(b"rows", status()[1])
        self.assertEqual(status(data=b"{}", headers={"Origin": "http://evil.example"})[0], 403)
        self.assertIn(b"rows", status(data=b"{}")[1])


class PageTest(unittest.TestCase):
    def test_script_declares_each_name_once(self):
        # dvoji const/let na nejvyssi urovni shodi cely skript stranky, snadno vznikne pri slucovani vetvi
        names = re.findall(r"^(?:const|let|(?:async )?function) +([\w$]+)", ms.INDEX_HTML, re.M)
        self.assertGreater(len(names), 100)
        self.assertEqual([n for n in sorted(set(names)) if names.count(n) > 1], [])

    def test_every_page_is_in_the_menu_or_in_a_tab(self):
        page = ms.INDEX_HTML
        menu = re.findall(r'<a href="#(\w+)"', page[page.index('id="nav"'):page.index("</nav>")])
        groups = re.findall(r"^(?:const SECTIONS=\{)? *(\w+):(\[\[.*?\]\])", page[page.index("const SECTIONS="):page.index("const sectionOf=")], re.M)
        tabs = {g: re.findall(r"\['(\w+)'", pages) for g, pages in groups}
        for group, pages in tabs.items():
            self.assertIn(group, menu)
            self.assertEqual(group, pages[0])       # the menu opens the first tab
        self.assertEqual(sorted(set(menu) | set(sum(tabs.values(), []))), sorted([
            "albums", "approve", "backup", "best", "birthdays", "cleanup", "compress", "copies", "copycheck", "dates", "device", "explorer", "facecheck", "favorites", "filefix",
            "films", "library", "map", "memories", "people", "settings", "trash", "trips", "turns"]))


class ScanTest(unittest.TestCase):
    def test_subnets_keep_only_private(self):
        self.addCleanup(setattr, ms.socket, "getaddrinfo", ms.socket.getaddrinfo)
        self.addCleanup(setattr, ms.socket, "socket", ms.socket.socket)
        ms.socket.getaddrinfo = lambda *a, **k: [
            (0, 0, 0, "", ("192.168.1.42", 0)), (0, 0, 0, "", ("10.0.5.9", 0)),
            (0, 0, 0, "", ("172.16.3.3", 0)), (0, 0, 0, "", ("172.32.0.1", 0)),   # 172.32 neni privatni
            (0, 0, 0, "", ("8.8.8.8", 0)), (0, 0, 0, "", ("127.0.0.1", 0))]
        ms.socket.socket = lambda *a, **k: (_ for _ in ()).throw(OSError())  # bez vychoziho rozhrani
        nets = ms.local_subnets()
        self.assertCountEqual(nets, ["192.168.1", "10.0.5", "172.16.3"])

    def test_scan_collects_hits(self):
        self.addCleanup(setattr, ms, "local_subnets", ms.local_subnets)
        self.addCleanup(setattr, ms, "probe_monument", ms.probe_monument)
        ms.local_subnets = lambda: ["192.168.9"]
        ms.probe_monument = lambda ip, port, t: ({"host": ip, "port": port, "version": "3.3.5",
                                                  "build": 6154} if ip == "192.168.9.50" else None)
        out = ms.scan_network(8201)
        self.assertEqual(out["nets"], ["192.168.9.0/24"])
        self.assertEqual(out["found"], [{"host": "192.168.9.50", "port": 8201, "version": "3.3.5", "build": 6154}])

    def test_probe_accepts_version_rejects_junk(self):
        class R:
            def __init__(self, b): self.b = b
            def read(self, n=-1): return self.b
            def __enter__(self): return self
            def __exit__(self, *a): return False
        self.addCleanup(setattr, ms.urllib.request, "urlopen", ms.urllib.request.urlopen)
        ms.urllib.request.urlopen = lambda *a, **k: R(b'{"version":"3.3.5","build":6154}')
        self.assertEqual(ms.probe_monument("1.2.3.4", 8201, 0.1)["version"], "3.3.5")
        ms.urllib.request.urlopen = lambda *a, **k: R(b"<html>not a monument</html>")
        self.assertIsNone(ms.probe_monument("1.2.3.4", 8201, 0.1))
        def boom(*a, **k): raise OSError("refused")
        ms.urllib.request.urlopen = boom
        self.assertIsNone(ms.probe_monument("1.2.3.4", 8201, 0.1))

    def test_page_and_status_name_the_same_build(self):
        self.assertRegex(ms.BUILD, "^[0-9a-f]{12}$")
        self.assertIn("const BUILD='{}'".format(ms.BUILD), ms.INDEX_HTML)


if __name__ == "__main__":
    unittest.main()
