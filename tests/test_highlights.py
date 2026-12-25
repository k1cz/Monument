"""Spusteni:  python -m unittest discover tests"""
import hashlib
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ffmpeg_tool as ff                # noqa: E402
import highlights as hl                 # noqa: E402
import monument_studio as ms            # noqa: E402
import phone_link as pl                 # noqa: E402
import fake_monument                    # noqa: E402
from fake_monument import FakeMonument, OTHER  # noqa: E402

DAY = 86400
T0 = 1688198400     # 1. 7. 2023 8:00


def look(bits=0, sharp=0.5, rgb="808080"):
    return ["{:032x}".format(bits), rgb, 1.5, 40, sharp]


class PickTest(unittest.TestCase):
    def ids(self, shots, seconds=30, **kw):
        return [k.id for k in hl.pick(shots, seconds, **kw)]

    def test_every_day_gets_a_place_in_time_order(self):
        # prvni den tisic fotek, dalsi dny po peti
        shots = [hl.Shot(n, T0 + 30 * n) for n in range(1000)]
        shots += [hl.Shot(1000 + 10 * d + n, T0 + d * DAY + 600 * n) for d in range(1, 6) for n in range(5)]
        got = hl.pick(shots, 30)
        self.assertEqual([k.s for k in got], sorted(k.s for k in got))
        self.assertEqual({(k.s - T0) // DAY for k in got}, set(range(6)))
        self.assertAlmostEqual(hl.film_seconds(got), 30, delta=4)

    def test_favorite_and_faces_win_and_blurry_loses(self):
        shots = [hl.Shot(n, T0 + 20 * n, look=look(int(hashlib.md5(b"%d" % n).hexdigest(), 16))) for n in range(40)]
        shots[7].fav = True
        shots[21].known = 2
        shots[30].fav, shots[30].look = True, look(1, 0.01)
        shots[31] = hl.Shot(31, T0 + 620, look=look(5, 0.01))
        got = self.ids(shots, 10)
        self.assertIn(7, got)
        self.assertIn(21, got)
        self.assertNotIn(31, got)

    def test_no_two_of_a_kind(self):
        burst = [hl.Shot(n, T0 + n) for n in range(20)]
        self.assertEqual(len(self.ids(burst)), 2)               # serie: vzdy aspon 15 s od sebe
        same = [hl.Shot(n, T0 + 100 * n, look=look(12345)) for n in range(20)]
        self.assertEqual(len(self.ids(same)), 1)

    def test_one_scene_does_not_fill_the_film(self):
        shots = [hl.Shot(n, T0 + 20 * n, fav=n < 12) for n in range(12)]            # 4 minuty oblibenych u jednoho stolu
        shots += [hl.Shot(100 + n, T0 + 3000 + 600 * n) for n in range(12)]
        self.assertLessEqual(len([i for i in self.ids(shots, 24) if i < 100]), 2)

    def test_clips_are_limited_and_can_be_off(self):
        shots = [hl.Shot(n, T0 + 100 * n, video=n % 2 == 0, dur=20) for n in range(400)]
        shots.append(hl.Shot(900, T0 + 50, video=True, dur=1))      # moc kratke
        got = hl.pick(shots, 120)
        clips = [k for k in got if k.video]
        self.assertTrue(5 <= len(clips) <= 10, len(clips))
        self.assertNotIn(900, [k.id for k in got])
        self.assertFalse(any(k.video for k in hl.pick(shots, 120, clips=False)))

    def test_removed_item_is_replaced(self):
        shots = [hl.Shot(n, T0 + 100 * n) for n in range(50)]
        first = self.ids(shots)
        second = self.ids(shots, skip=first[:1])
        self.assertNotIn(first[0], second)
        self.assertEqual(len(first), len(second))

    def test_nothing_to_pick(self):
        self.assertEqual(hl.pick([hl.Shot(1, None)], 30), [])
        self.assertEqual((hl.film_seconds([]), hl.captions([])), (0, {}))

    def test_captions(self):
        trip = [hl.Shot(n, T0 + n * 3600, place=p) for n, p in enumerate(["Pula"] * 4 + ["Rovinj", "Pula", "Pula", "Pula"])]
        self.assertEqual(hl.captions(trip), {0: "Pula", 4: "Rovinj", 7: "Pula"})
        self.assertEqual(hl.captions(trip[:4]), {})             # jedno misto uz je v nazvu
        year = [hl.Shot(n, T0 + n * 20 * DAY, place="Brno") for n in range(8)]
        self.assertEqual(list(hl.captions(year).values())[:2], ["Červenec · Brno", "Srpen · Brno"])
        self.assertEqual(hl.captions(year, "en")[0], "July · Brno")


class PhotoTest(unittest.TestCase):
    def test_orientation_is_read_and_removed(self):
        for e, mark in (("<", b"II*\0"), (">", b"MM\0*")):
            tiff = mark + struct.pack(e + "IHHHIHH", 8, 1, 0x0112, 3, 1, 6, 0)
            exif = b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + tiff
            sof = b"\xff\xc0" + struct.pack(">HBHH", 11, 8, 300, 400) + b"\1\1\x11\0"
            rest = b"\xff\xda\0\2data\xff\xd9"
            self.assertEqual(hl.jpeg_info(b"\xff\xd8" + exif + sof + rest), (400, 300, 6, b"\xff\xd8" + sof + rest))
        self.assertEqual(hl.jpeg_info(b"neco")[2:], (1, b"neco"))
        hl.jpeg_info(b"\xff\xd8\xff\xe1\0")     # useknuty soubor nesmi spadnout

    def test_faces_are_never_cut(self):
        self.assertTrue(hl.framing(4000, 3000)[0])
        self.assertFalse(hl.framing(3000, 4000)[0])                     # na vysku zustane cela
        self.assertFalse(hl.framing(4000, 3000, [(.1, .02, .2, .3), (.6, .6, .2, .3)])[0])
        fill, _, y, _, _ = hl.framing(4000, 3000, [(.4, .05, .1, .1)])
        self.assertEqual((fill, y), (True, 0))                          # oblicej nahore: orizne se jen spodek

    def test_zoom_keeps_faces_at_the_edge(self):
        for a, b in ((0, 0.2), (0.02, 0.6), (0.5, 0.99), (0.3, 0.4), (0.03, 0.98)):
            c = hl.zoom_center(a, b)
            left = (1 - 1 / hl.ZOOM) * c
            self.assertTrue(0 <= c <= 1 and left <= a + 1e-9 and left + 1 / hl.ZOOM >= b - 1e-9 or b - a > 1 / hl.ZOOM, (a, b, c))


@unittest.skipUnless(ff.find(), "ffmpeg neni nainstalovany")
class FilmTest(unittest.TestCase):
    """Cela cesta: falesne zarizeni -> server aplikace -> hotove video."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        video = os.path.join(self.tmp.name, "v.mp4")
        subprocess.run([ff.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=8", "-f", "lavfi", "-i",
                        "sine=d=8", "-pix_fmt", "yuv420p", video], check=True)
        with open(video, "rb") as f:
            self.video = f.read()
        real = fake_monument.image
        fake_monument.image = lambda cid, size="tn": {5: self.video, 6: b"rozbite"}.get(cid) or real(cid)
        self.addCleanup(setattr, fake_monument, "image", real)
        for mod, name, value in ((hl, "PAUSE", 0), (hl, "W", 320), (hl, "H", 180), (ms, "CACHE_DIR", self.tmp.name), (ms, "FILMS", None),
                                 (ms, "LOOKS", {}), (ms, "CAT", None), (ms, "PENDING", None), (ms, "NEEDS_FULL", True),
                                 (ms, "dev_url", None), (ms, "UI_PORT", 0), (ms, "EXPORT_TRIES", 1),
                                 (ms, "CATALOG_FILE", os.path.join(self.tmp.name, "catalog.json"))):
            self.addCleanup(setattr, mod, name, getattr(mod, name))
            setattr(mod, name, value)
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
        for i in range(1, 9):
            self.dev.photo(i, "2023-07-0{} 10:00:00".format(i), width=4000, height=3000, user_id=OTHER if i == 8 else 100,
                           **({"type": 2, "duration": 8, "filename": "v.mp4"} if i == 5 else {}))
        ms.sync()
        self.addCleanup(lambda: ms._save_timer and ms._save_timer.cancel())

    def wait(self):
        job = ms.get_films().job
        end = time.time() + 60
        while not job["finished"] and time.time() < end:
            time.sleep(0.05)
        self.assertTrue(job["finished"])
        return job

    def test_plan(self):
        p = ms.film_plan({"year": 2023, "seconds": 30, "others": False})
        self.assertEqual([k["id"] for k in p["picks"]], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual((sorted(p["check"]), p["of"]), ([1, 2, 3, 4, 6, 7], 7))
        self.assertEqual(ms.film_plan({"year": 2022})["picks"], [])

    def test_film_is_made_and_bad_photo_left_out(self):
        out = os.path.join(self.tmp.name, "Videa")
        self.dev.calls.clear()
        ms.film_start({"ids": [1, 5, 6, 7], "title": "Léto: 100 % 'nej'", "subtitle": "2023", "dir": out})
        with self.assertRaisesRegex(hl.FilmError, "předchozí"):
            ms.film_start({"ids": [1, 2], "dir": out})
        job = self.wait()
        self.assertEqual((job["error"], [r[0] for r in job["skipped"]]), ("", [6]))
        self.assertEqual(os.listdir(out), ["Léto_ 100 % 'nej' 2023.mp4"])
        info = ff.probe(job["path"])
        kinds = {s["codec_type"]: s for s in info["streams"]}
        frames = 2 * hl.PHOTO + hl.CLIP - 2 * hl.FADE
        self.assertEqual(int(kinds["video"]["nb_frames"]), frames)
        self.assertAlmostEqual(float(kinds["audio"]["duration"]), frames / 30, delta=0.1)
        self.assertEqual([r["path"] for r in ms.film_status()["films"]], [job["path"]])
        self.assertFalse(os.path.exists(ms.get_films().file("work")))
        self.assertEqual(self.dev.calls, [])            # na zarizeni se nic nezapsalo

    def test_silent_device_is_left_alone(self):
        self.addCleanup(setattr, ms, "dev_request", ms.dev_request)
        asked = []
        ms.dev_request = lambda path, **kw: asked.append(path) or (0, {}, b"")
        ms.film_start({"ids": [1, 2, 3, 4, 6, 7, 8], "dir": self.tmp.name})
        self.assertIn("přestalo odpovídat", self.wait()["error"])
        self.assertEqual(len(asked), 4)

    def test_cancel_leaves_no_file(self):
        out = os.path.join(self.tmp.name, "Videa")
        ms.film_start({"ids": [1, 2, 3, 4], "dir": out})
        ms.get_films().job["cancel"] = True
        job = self.wait()
        self.assertEqual((job["path"], job["error"], os.listdir(out)), ("", "", []))

    def test_processor_takes_over_when_card_fails(self):
        self.addCleanup(hl.ENCODERS.update, {"h264_nvenc": hl.ENCODERS["h264_nvenc"]})
        self.addCleanup(setattr, hl, "best_encoder", hl.best_encoder)
        hl.ENCODERS["h264_nvenc"] = ["-c:v", "takovy_neni"]
        hl.best_encoder = lambda: "h264_nvenc"
        ms.film_start({"ids": [1, 2], "dir": self.tmp.name})
        job = self.wait()
        self.assertEqual((job["error"], job["encoder"], bool(job["path"])), ("", "libx264", True))

    def test_music(self):
        films = ms.get_films()
        song = os.path.join(self.tmp.name, "a.wav")
        subprocess.run([ff.find()[0], "-v", "error", "-f", "lavfi", "-i", "sine=d=1", song], check=True)
        with open(song, "rb") as f:
            raw = f.read()
        self.assertEqual(films.set_music("../Můj song.wav", raw), "Můj song.wav")
        ms.film_start({"ids": [1, 2], "dir": self.tmp.name, "music": True})
        self.assertIn("audio", [s["codec_type"] for s in ff.probe(self.wait()["path"])["streams"]])
        for name, data in (("a.exe", raw), ("a.mp3", b"nic")):
            with self.assertRaises(hl.FilmError):
                films.set_music(name, data)

    def test_phone_has_a_film_made(self):
        link = types.SimpleNamespace(app=ms, serial=lambda: "")
        def ask(do, **kw):
            return pl._film(link, dict(kw, do=do))
        self.addCleanup(setattr, ms, "film_status", ms.film_status)
        real = ms.film_status
        ms.film_status = lambda: dict(real(), dir=self.tmp.name)
        plan = ask("plan", year=2023, seconds=30, clips=False, skip=[3])
        self.assertEqual([k["id"] for k in plan["picks"]], [1, 2, 4, 6, 7])
        job = ask("start", ids=[1, 2], title="Léto", texts=True)["job"]
        self.wait()
        state = ask("state")
        self.assertEqual((state["job"]["job"], state["job"]["finished"], state["job"]["error"]), (job, True, None))
        self.assertEqual([(f["name"], f["key"]) for f in state["films"]], [("Léto", state["job"]["film"])])
        film = ask("file", key=state["job"]["film"])
        with open(film.path, "rb") as f:
            self.assertEqual((film.start, film.size, f.read(12)[4:8]), (0, state["films"][0]["size"], b"ftyp"))
        self.assertEqual(ask("start", ids=[1]), {"failed": "few"})

    def test_open_only_known_films(self):
        with self.assertRaises(ms.OpError):
            ms.film_open({"path": os.path.join(self.tmp.name, "v.mp4")})


if __name__ == "__main__":
    unittest.main()
