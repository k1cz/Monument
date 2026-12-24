"""Spusteni:  python -m unittest discover tests"""
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import collage                          # noqa: E402
import ffmpeg_tool as ff                # noqa: E402
import monument_studio as ms            # noqa: E402
from fake_monument import FakeMonument  # noqa: E402

JPEG = b"\xff\xd8\xff\xe0kolaz"


class LayoutTest(unittest.TestCase):
    def test_cells_cover_the_area_exactly(self):
        for n in range(1, 17):
            photos = [((1.33, 0.75, 1.78)[k % 3], None) for k in range(n)]
            for cells in collage.layouts(photos, 1.33):
                self.assertEqual(len(cells), n)
                self.assertAlmostEqual(sum(w * h for _, _, w, h in cells), 1)
                for a in range(n):
                    x, y, w, h = cells[a]
                    self.assertTrue(min(w, h) > 0 and x > -1e-9 and y > -1e-9 and x + w < 1 + 1e-9 and y + h < 1 + 1e-9)
                    for X, Y, W, H in cells[a + 1:]:
                        self.assertFalse(x + w > X + 1e-9 and X + W > x + 1e-9 and y + h > Y + 1e-9 and Y + H > y + 1e-9)

    def test_little_is_cut_and_the_same_input_gives_the_same_result(self):
        photos = [(r, None) for r in (1.33, 0.75, 1.33, 1.33, 0.75, 1.78, 1.33)]
        for ratio in (0.5625, 0.75, 1, 1.33, 1.78):
            cells = collage.layouts(photos, ratio)[0]
            for (r, _), (_, _, w, h) in zip(photos, cells):
                cell = ratio * w / h
                self.assertGreater(min(cell / r, r / cell), 0.7)
        self.assertEqual(collage.layouts(photos, 1), collage.layouts(photos, 1))

    def test_group_photo_gets_a_cell_where_all_faces_fit(self):
        photos = [(1.5, None), (1.5, (0.02, 0.2, 0.98, 0.7)), (1.5, None), (0.75, None), (1.5, None)]
        for ratio in (0.75, 1, 1.33):
            _, _, w, h = collage.layouts(photos, ratio)[0][1]
            self.assertTrue(collage.fits(1.5, photos[1][1], ratio * w / h))

    def test_bad_input(self):
        for p in ({}, {"photos": []}, {"photos": [[1, None]] * 99}, {"photos": [[1, None]], "ratio": 99}):
            with self.assertRaises(collage.CollageError):
                collage.layout(p)


class ServerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name, value in (("CACHE_DIR", self.tmp.name), ("LOOKS", {}), ("CAT", None), ("PENDING", None), ("NEEDS_FULL", True),
                            ("dev_url", None), ("UI_PORT", 0), ("CATALOG_FILE", os.path.join(self.tmp.name, "catalog.json"))):
            self.addCleanup(setattr, ms, name, getattr(ms, name))
            setattr(ms, name, value)
        ms.CONFIG.update(clid="1", auth="x", host="fake")
        ms.VIEWS.clear()
        self.dev = FakeMonument()
        dev, ui = self.dev.serve(), ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=ui.serve_forever, daemon=True).start()
        for s in (dev, ui):
            self.addCleanup(s.server_close)
            self.addCleanup(s.shutdown)
        ms.UI_PORT, port = ui.server_address[1], dev.server_address[1]
        ms.dev_url = lambda p: "http://127.0.0.1:{}/v2/{}".format(port, p.lstrip("/").split("v2/", 1)[-1])
        for i in range(1, 7):       # sest fotek v sesti dnech
            self.dev.photo(i, "2023-07-0{} 10:00:00".format(i), width=4000, height=3000)
        for i in range(10, 20):     # serie deseti snimku
            self.dev.photo(i, "2023-08-01 10:00:{}".format(i), width=4000, height=3000)
        self.dev.photo(30, "2023-07-02 11:00:00", type=2, duration=8, filename="v.mp4")
        self.dev.photo(31, "2023-07-02 12:00:00", filename="Screenshot_1.png")
        self.dev.face(1, [2])
        ms.sync()
        self.addCleanup(lambda: ms._save_timer and ms._save_timer.cancel())
        self.dev.calls.clear()
        self.out = os.path.join(self.tmp.name, "Koláže")

    def plan(self, ids, **kw):
        return [k["id"] for k in collage.plan(ms, dict(kw, ids=list(ids)))["photos"]]

    def save(self, raw=JPEG, **q):
        q = dict({"kinds": "jpg", "name": "Léto: 1/2", "dir": self.out}, **q)
        return collage.save(ms, q, raw)

    def test_plan_picks_like_highlights(self):
        self.assertEqual(self.plan([*range(1, 7), 30, 31], count=9), [1, 2, 3, 4, 5, 6])        # bez videa a snimku obrazovky
        self.assertNotIn(3, self.plan(range(1, 7), count=5, skip=[3]))
        p = collage.plan(ms, {"ids": [1, 2], "count": 2})
        self.assertIsNone(p["photos"][0]["box"])
        self.assertEqual([round(v, 3) for v in p["photos"][1]["box"]], [0.3, 0.125, 0.55, 0.545])
        self.assertEqual(p["check"], [1, 2])

    def test_burst_is_kept(self):
        self.assertEqual(self.plan(range(10, 20), count=60, exact=True), list(range(10, 20)))
        self.assertEqual(self.plan(range(10, 20), count=4, exact=True), [10, 13, 16, 19])
        self.assertEqual(self.plan(range(10, 20), count=12), list(range(10, 20)))       # album jen s jednou serii
        self.assertEqual(self.plan([31, 1], count=6, exact=True), [1, 31])              # co clovek vybral, to plati

    def test_nothing_is_overwritten_or_sent(self):
        first, second = self.save()["files"][0], self.save()["files"][0]
        self.assertEqual((first["name"], second["name"]), ("Léto_ 1_2.jpg", "Léto_ 1_2 (2).jpg"))
        with open(first["path"], "rb") as f:
            self.assertEqual(f.read(), JPEG)
        self.assertEqual(self.dev.calls, [])

    def test_save_over_http(self):
        q = urllib.parse.urlencode({"kinds": "jpg", "name": "a", "dir": self.out})
        url = "http://127.0.0.1:{}/api/collage_save?{}".format(ms.UI_PORT, q)
        with urllib.request.urlopen(urllib.request.Request(url, JPEG)) as r:
            self.assertEqual(r.status, 200)
        self.assertEqual(os.listdir(self.out), ["a.jpg"])

    def test_upload_only_on_request(self):
        self.assertEqual(self.save(upload="1")["uploaded"], "new")
        self.assertEqual(self.save(upload="1", name="Jiny nazev")["uploaded"], "same")
        self.assertEqual([c[0] for c in self.dev.calls], ["UPLOAD", "UPLOAD"])
        self.dev.unsupported = ("jpg",)
        r = self.save(JPEG + b"2", upload="1")
        self.assertIn("nepřijímá", r["upload_error"])
        self.assertTrue(os.path.isfile(r["files"][0]["path"]))      # kopie v pocitaci zustane

    def test_bad_requests(self):
        for q in ({"kinds": "exe"}, {"kinds": ""}, {"kinds": "jpg,gif"}, {"dir": "relativni"}, {"raw": b"<html>"}):
            with self.assertRaises(collage.CollageError):
                self.save(**q)
        with self.assertRaises(collage.CollageError):
            collage.post(ms, "/api/collage_open", {"path": os.path.abspath(__file__)})

    @unittest.skipUnless(ff.find(), "ffmpeg neni nainstalovany")
    def test_gif_and_video(self):
        frames = subprocess.run([ff.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=160x120:r=5:d=1", "-f", "image2pipe",
                                 "-c:v", "mjpeg", "-"], stdout=subprocess.PIPE, check=True).stdout
        for delay in (200, 1000):       # spolecna a vlastni paleta
            gif, video = self.save(frames, kinds="gif,mp4", ms=str(delay))["files"]
            info = ff.probe(gif["path"])["streams"][0]
            self.assertEqual((info["codec_name"], info["nb_frames"], info["width"]), ("gif", "5", 160))
            self.assertAlmostEqual(float(info["duration"]), 5 * delay / 1000, delta=0.05)
            info = ff.probe(video["path"])["streams"][0]
            self.assertAlmostEqual(float(info["duration"]), 6 if delay == 200 else 10, delta=0.1)
        self.assertEqual(sorted(os.path.splitext(f)[1] for f in os.listdir(self.out)), [".gif", ".gif", ".mp4", ".mp4"])


if __name__ == "__main__":
    unittest.main()
