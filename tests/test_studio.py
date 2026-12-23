"""Spusteni:  python -m unittest discover tests"""
import http.client
import json
import os
import sys
import tempfile
import threading
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
from fake_monument import FakeMonument, ME, OTHER  # noqa: E402


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        ms.CACHE_DIR = self.tmp.name
        ms.THUMB_DIR = os.path.join(self.tmp.name, "thumbs")
        os.makedirs(ms.THUMB_DIR)
        ms.CATALOG_FILE = os.path.join(self.tmp.name, "catalog.json")
        ms.CONFIG.update(clid="1", auth="x", host="fake")
        ms.CAT, ms.PENDING, ms.NEEDS_FULL = None, None, True
        ms.VIEWS.clear()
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

    def test_search(self):
        self.dev.add("Location", [{"id": 1, "name": "Pustevny", "district": "Trojanovice", "country_id": 7}])
        self.dev.add("Translation", [{"id": 1, "type": 4, "record_id": 7, "language": "en", "string": "Czechia"}])
        self.dev.photo(1, "2021-10-24 10:00:00", location_id=1)
        self.dev.photo(2, "2021-11-24 10:00:00")
        ms.sync()
        for q, want in (("pustevny", [1]), ("czech 2021", [1]), ("10/2021", [1]), ("24.10.2021", [1]),
                        ("24. 11. 2021", [2]), ("2021-11", [2]), ("říjen", [1]), ("2021", [2, 1]), ("nic", [])):
            self.assertEqual(ms.search(q), want, q)

    def test_export_keeps_names_and_skips_existing(self):
        self.dev.photo(1, "2020-05-01 10:00:00", filename="a.jpg")
        self.dev.photo(2, "2020-05-02 10:00:00", filename="a.jpg")
        self.dev.photo(3, filename="../zly.jpg")
        ms.sync()
        out = os.path.join(self.tmp.name, "out")

        def run():
            job = {"dir": out, "cancel": False, "done": 0, "ok": 0, "skip": 0, "fail": 0, "errors": []}
            ms.export_worker(job, [1, 2, 3], True)
            return job["ok"], job["skip"], job["errors"]
        self.assertEqual(run(), (3, 0, []))
        self.assertEqual(sorted(os.listdir(os.path.join(out, "2020", "05"))), ["a.jpg", "a_2.jpg"])
        self.assertEqual(os.listdir(os.path.join(out, "Bez data")), ["zly.jpg"])
        self.assertEqual(run(), (0, 3, []))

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


if __name__ == "__main__":
    unittest.main()
