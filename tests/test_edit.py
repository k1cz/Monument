"""Uprava fotek bez opravdove AI: misto vypoctu bezi maly nahradni skript, zbytek je skutecny kod."""
import importlib.util
import os
import struct
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import exif_write                       # noqa: E402
import fake_monument                    # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup                        # noqa: E402
import photo_edit                       # noqa: E402
import test_studio                      # noqa: E402
import updates                          # noqa: E402

WORKER = """
import json, os, sys, time
kind, job = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8"))
print("nejaky vypis knihovny")
mode = os.environ.get("EDIT_TEST")
if mode == "slow":
    print(json.dumps({"phase": "run", "part": 0}), flush=True)
    time.sleep(60)
if mode == "bad":
    print(json.dumps({"error": "Nejde to"}), flush=True)
    sys.exit(1)
if kind == "cut":
    open(os.path.join(job["dir"], "mask.png"), "wb").write(b"\\x89PNG" + str(job["rotate"]).encode() + b"+" * len(job["after"]))
elif kind == "erase":
    open(os.path.join(job["dir"], "patch_%d.png" % job["id"]), "wb").write(b"\\x89PNGpatch%d" % job["id"])
    print(json.dumps({"phase": "done", "x": 3, "y": 4, "w": 5, "h": 6, "W": 40, "H": 30, "after": len(job["after"])}), flush=True)
    sys.exit()
else:
    os.rename(os.path.join(job["dir"], "source.heic"), os.path.join(job["dir"], "source.jpg"))
print(json.dumps({"phase": "done"}), flush=True)
"""


def jpeg(w, h, *segments):
    return (b"\xff\xd8" + b"".join(b"\xff" + bytes([k]) + struct.pack(">H", len(d) + 2) + d for k, d in segments) +
            b"\xff\xc0\x00\x0b\x08" + struct.pack(">HH", h, w) + b"\x01\x01\x11\x00" + b"\xff\xda\x00\x02" + b"\0" * 20 + b"\xff\xd9")


def camera(order="<", turn=6):
    """EXIF z fotaku: vyrobce, orientace, datum a rozmery."""
    text = b"Pokusny\0" + b"2019:01:02 03:04:05\0"
    main = 8 + 2 + 12 * 3 + 4
    sub = main + 2 + 12 * 3 + 4
    p = lambda f, *a: struct.pack(order + f, *a)
    return (b"Exif\0\0" + (b"II" if order == "<" else b"MM") + p("HI", 42, 8) +
            p("H", 3) + p("HHII", 0x010F, 2, 8, sub) + p("HHIHH", 0x0112, 3, 1, turn, 0) + p("HHII", 0x8769, 4, 1, main) + p("I", 1234) +
            p("H", 3) + p("HHII", 0x9003, 2, 20, sub + 8) + p("HHII", 0xA002, 4, 1, 4000) + p("HHII", 0xA003, 4, 1, 3000) + p("I", 0) + text)


class EditTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        worker = os.path.join(self.tmp.name, "worker.py")
        with open(worker, "w", encoding="utf-8") as f:
            f.write(WORKER)
        self.env = types.SimpleNamespace(ai_ready=lambda *m: True, ai_python=lambda: sys.executable,
                                         MODEL_DIR=os.path.join(self.tmp.name, "models"))
        self.photo = jpeg(40, 30, (0xE1, camera()))
        for p in (mock.patch.object(photo_edit, "WORKER", worker), mock.patch.object(photo_edit, "JOBS", {}),
                  mock.patch.object(photo_edit, "ai_env", self.env),
                  mock.patch.object(fake_monument, "image", lambda cid, size="tn": self.photo)):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: [photo_edit.close(j) for j in list(photo_edit.JOBS)])
        self.dev.photo(1, "1984-07-14 15:20:00", filename="babicka.jpg", geo_lat=49.5, geo_lon=18.25)
        self.dev.photo(2, filename="video.mp4", type=2)
        self.dev.photo(3, filename="surova.dng")
        ms.sync()

    def wait(self, jid, what, phases):
        for _ in range(2000):
            st = photo_edit.get(ms, "/api/edit_status", {"job": jid})[1]
            if st[what] and st[what]["phase"] in phases:
                return st[what]
            time.sleep(0.01)
        self.fail("uloha neskoncila: {}".format(st))

    def open(self, cid=1, **kw):
        jid = photo_edit.start(ms, {"id": cid}, **kw)["job"]
        self.assertEqual(self.wait(jid, "load", ("done", "error")), {"phase": "done"})
        return jid

    def writes(self):
        return [c for c in self.dev.calls if c[0] != "GET"]

    def test_copy_in_a_folder_keeps_date_place_and_camera(self):
        jid, out = self.open(), os.path.join(self.tmp.name, "out")
        os.makedirs(out)
        self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "source"}), ("image/jpeg", self.photo))
        paths = [photo_edit.save(ms, {"job": jid, "to": "folder", "dir": out}, jpeg(20, 10))["path"] for _ in range(2)]
        self.assertEqual([os.path.basename(p) for p in paths], ["babicka_upraveno.jpg", "babicka_upraveno_2.jpg"])
        with open(paths[0], "rb") as f:
            raw = f.read()
        self.assertEqual(exif_write.taken(raw), "1984:07:14 15:20:00")      # plati datum z Monumentu, ne z puvodniho souboru
        self.assertIn(b"Pokusny", raw)
        self.assertIn(struct.pack("<H", 0x8825), raw)                       # poloha
        self.assertEqual(time.localtime(os.path.getmtime(paths[0]))[:5], (1984, 7, 14, 15, 20))
        png = photo_edit.save(ms, {"job": jid, "to": "folder", "dir": out, "lang": "en"}, b"\x89PNGx")["path"]
        self.assertEqual(os.path.basename(png), "babicka_edited.png")
        self.assertEqual(self.writes(), [])                                 # do zarizeni se nic nezapsalo

    def test_copy_goes_to_the_monument_as_a_new_photo(self):
        jid = self.open()
        got = photo_edit.save(ms, {"job": jid, "to": "monument"}, jpeg(20, 10))
        self.assertTrue(got["new"])
        self.assertNotEqual(got["cid"], 1)
        self.assertIn(b"Pokusny", self.dev.files[got["cid"]])
        for q, raw in (({"to": "monument"}, b"\x89PNGx"), ({"to": "monument"}, b"<html>"), ({"to": "jinam"}, jpeg(2, 2)),
                       ({"to": "folder", "dir": "tady"}, jpeg(2, 2)), ({"to": "monument", "job": "0"}, jpeg(2, 2))):
            with self.assertRaises(ValueError):
                photo_edit.save(ms, dict({"job": jid}, **q), raw)

    def test_foreground_is_found_and_studio_does_not_restart_meanwhile(self):
        jid = self.open()
        with self.assertRaises(ValueError):
            photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "mask"})
        with mock.patch.dict(os.environ, EDIT_TEST="slow"):
            photo_edit.post(ms, "/api/edit", {"do": "cut", "job": jid})
            self.wait(jid, "cut", ("run",))
        with mock.patch.object(updates, "_app", ms):
            self.assertIn("edit", updates.long_jobs())
            photo_edit.post(ms, "/api/edit", {"do": "stop", "job": jid})
            self.assertEqual(self.wait(jid, "cut", ("stopped", "error"))["phase"], "stopped")
            self.assertNotIn("edit", updates.long_jobs())
        with mock.patch.dict(os.environ, EDIT_TEST="bad"):
            photo_edit.post(ms, "/api/edit", {"do": "cut", "job": jid})
            self.assertEqual(self.wait(jid, "cut", ("error", "done"))["error"], "Nejde to")
        photo_edit.post(ms, "/api/edit", {"do": "cut", "job": jid})         # po chybe jde zkusit znovu
        self.wait(jid, "cut", ("done",))
        self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "mask"}), ("image/png", b"\x89PNG0"))

    def test_eraser_makes_patches_that_build_on_each_other(self):
        jid, dot = self.open(), [{"r": 0.1, "p": [[0.5, 0.5], [0.6, 0.5]]}]
        ask = lambda **p: photo_edit.post(ms, "/api/edit", dict({"job": jid}, **p))
        for bad in (None, [], [{"r": 0.1, "p": []}], [{"r": 0.1, "p": [["a", 1]]}], [{"r": 5, "p": [[0, 0]]}], [{"r": 0.1, "p": [[float("nan"), 0]]}]):
            with self.assertRaises(photo_edit.EditError):
                ask(do="erase", strokes=bad)
        with self.assertRaises(photo_edit.EditError):
            ask(do="erase", strokes=dot, after=[1])                         # takova zaplata neni
        with mock.patch.dict(os.environ, EDIT_TEST="slow"):
            ask(do="erase", strokes=dot)
            self.wait(jid, "erase", ("run",))
            self.assertTrue(photo_edit.cutting())
            for busy in ("erase", "cut"):
                with self.assertRaises(photo_edit.EditError):
                    ask(do=busy, strokes=dot)
            ask(do="stop")
            self.wait(jid, "erase", ("stopped",))
        for n in (1, 2):
            ask(do="erase", strokes=dot, after=list(range(1, n)))
            self.assertEqual(self.wait(jid, "erase", ("done", "error")), {"phase": "done", "id": n, "x": 3, "y": 4, "w": 5, "h": 6, "W": 40, "H": 30})
            self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "patch", "n": str(n)}), ("image/png", b"\x89PNGpatch%d" % n))
        for n in (None, "3", "../1"):
            with self.assertRaises(photo_edit.EditError):
                photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "patch", "n": n})
        for after, mask in (([], b"\x89PNG0"), ([1, 2], b"\x89PNG0++"), ([1, 2], b"\x89PNG0++"), ([], b"\x89PNG0")):    # popredi se hleda na fotce po mazani
            ask(do="cut", after=after)
            self.wait(jid, "cut", ("done",))
            self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "mask"})[1], mask)
        self.assertEqual(self.writes(), [])

    def test_closing_stops_the_worker_and_cleans_up(self):
        jid = self.open()
        folder = photo_edit.JOBS[jid]["dir"]
        with mock.patch.dict(os.environ, EDIT_TEST="slow"):
            photo_edit.cut(photo_edit.find(jid))
            self.wait(jid, "cut", ("run",))
        photo_edit.close(jid)
        for _ in range(500):
            if not os.path.exists(folder):
                break
            time.sleep(0.01)
        self.assertFalse(os.path.exists(folder))
        with self.assertRaises(ValueError):
            photo_edit.find(jid)

    def test_only_a_few_photos_stay_open_and_the_phone_takes_one_place(self):
        first = [self.open() for _ in range(photo_edit.KEEP - 1)]
        for _ in range(3):
            phone = photo_edit.start(ms, {"id": 1}, phone=True)["job"]
            for _ in range(2000):
                if (photo_edit.JOBS[phone]["cut"] or {}).get("phase") == "done":
                    break
                time.sleep(0.01)
            self.assertEqual(photo_edit.JOBS[phone]["cut"], {"phase": "done"})      # telefonu se popredi hleda samo
        self.assertEqual(list(photo_edit.JOBS), first + [phone])
        with self.assertRaises(ValueError):
            photo_edit.find(first[0], phone=True)       # telefon na upravy otevrene v pocitaci nesaha
        self.open()
        self.assertEqual(len(photo_edit.JOBS), photo_edit.KEEP)
        self.assertNotIn(first[0], photo_edit.JOBS)

    def test_heic_needs_the_add_on_and_other_files_are_refused(self):
        self.photo = b"\0\0\0\x18ftypheic" + jpeg(4, 3)
        jid = self.open()
        self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "source"}), ("image/jpeg", self.photo))
        self.env.ai_ready = lambda *m: False
        for raw, why in ((self.photo, "HEIC"), (b"BM....", "formát")):
            self.photo = raw
            jid = photo_edit.start(ms, {"id": 1})["job"]
            self.assertIn(why, self.wait(jid, "load", ("error", "done"))["error"])
        for cid in (2, 3, 99):
            with self.assertRaises(ValueError):
                photo_edit.start(ms, {"id": cid})

    def test_filters_work_without_the_ai(self):
        self.env.ai_ready = lambda *m: False
        jid = self.open()
        with self.assertRaises(ValueError):
            photo_edit.cut(photo_edit.find(jid))
        self.assertTrue(photo_edit.save(ms, {"job": jid, "to": "monument"}, jpeg(20, 10))["new"])


class ExifTest(unittest.TestCase):
    def test_camera_data_move_to_the_new_picture(self):
        for order in "<>":
            source = jpeg(4000, 3000, (0xE0, b"JFIF\0"), (0xE1, camera(order)))
            new = exif_write.carry(jpeg(20, 10, (0xE0, b"JFIF\0")), source)
            self.assertEqual(exif_write.taken(new), "2019:01:02 03:04:05")
            self.assertEqual(exif_write.picture(new), exif_write.picture(jpeg(20, 10, (0xE0, b"JFIF\0"))))
            want = bytearray(camera(order, 1))          # orientace srovnana, rozmery nove, nahled odpojeny
            for tag, value in ((0xA002, 20), (0xA003, 10)):
                at = want.index(struct.pack(order + "HHI", tag, 4, 1))
                struct.pack_into(order + "I", want, at + 8, value)
            struct.pack_into(order + "I", want, 6 + 8 + 2 + 36, 0)
            self.assertIn(bytes(want), new)

    def test_damaged_or_missing_camera_data_are_left_out(self):
        new = jpeg(20, 10)
        for source in (jpeg(4, 3), jpeg(4, 3, (0xE1, camera()[:40])), jpeg(4, 3, (0xE1, b"Exif\0\0nesmysl")), b"\x89PNG"):
            self.assertEqual(exif_write.carry(new, source), new)
            self.assertIsNone(exif_write.taken(source))

    def test_wide_colors_are_recognised(self):
        icc = b"ICC_PROFILE\0\1\1"
        self.assertTrue(exif_write.wide_gamut(jpeg(4, 3, (0xE2, icc + "Display P3".encode("utf-16-be")))))
        self.assertFalse(exif_write.wide_gamut(jpeg(4, 3, (0xE2, icc + b"sRGB"))))
        self.assertFalse(exif_write.wide_gamut(b"nic"))


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("torch", "numpy", "PIL")), "needs the AI add-on")
class FillTest(unittest.TestCase):
    """Skladani domalovanych mist; misto site LaMa je tu jednobarevna vypln."""

    def setUp(self):
        import numpy as np
        import torch
        import edit_worker
        import erase_fill
        self.np, self.worker, self.fill = np, edit_worker, erase_fill

        class Net:
            device = "cpu"

            def __call__(self, x, m):
                self.seen = max(getattr(self, "seen", 0), *x.shape[-2:])
                self.pink = bool(((x[:, 1] < .1) & (m[:, 0] == 0)).any())
                return x * (1 - m) + m * (x * (1 - m)).sum((2, 3), keepdim=True) / (1 - m).sum()
        self.net = Net()
        self.photo = np.random.default_rng(1).integers(90, 160, (1300, 1500, 3), np.uint8)

    def test_only_brushed_pixels_change_and_the_texture_is_full_size(self):
        np, strokes = self.np, [{"r": .2, "p": [[.5, .5], [.55, .5]]}, {"r": .004, "p": [[0, .05], [1, .06]]}]
        hole = self.worker.brushed((1500, 1300), strokes)
        self.assertEqual((bool(hole[650, 460]), bool(hole[650, 440]), bool(hole[940, 780]), bool(hole[960, 780])), (True, False, True, False))
        self.photo[hole] = (255, 0, 255)            # mazana vec nesmi prosaknout ani do vysledku, ani do toho, co vidi sit
        out = self.fill.fill(self.photo, hole, self.net)
        self.assertTrue((out[~hole] == self.photo[~hole]).all())
        self.assertFalse(self.net.pink)
        self.assertLess(self.net.seen, 1000)
        self.assertLess(out[hole][:, 0].max(), 200)
        self.assertGreater(out[hole][:, 1].min(), 50)
        middle = out[550:750, 650:850].astype(float)
        self.assertGreater(np.diff(middle, axis=0).std(), .7 * np.diff(self.photo[1000:1200, 100:300].astype(float), axis=0).std())
        self.assertGreater(self.fill.memory(hole), 600)

    def test_every_brushed_pixel_belongs_to_a_piece(self):
        np = self.np
        for size in ((1, 1), (7, 900), (1300, 1500), (4000, 64)):
            hole = np.random.default_rng(2).random(size) < .002
            hole[0, 0] = hole[-1, -1] = True
            left = hole.copy()
            for n, unit, box, (a, b, c, d) in self.fill.pieces(hole):
                self.assertTrue(box[0] <= a < c <= box[2] and box[1] <= b < d <= box[3])
                left[b:d, a:c] = False
            self.assertFalse(left.any())


class WholeTest(unittest.TestCase):
    def test_large_copy_goes_in_one_piece(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        path, raw = os.path.join(self.tmp.name, "velka.jpg"), jpeg(20, 10) + b"\0" * pc_backup.CHUNK
        with open(path, "wb") as f:
            f.write(raw)
        cid, fresh = pc_backup.upload(path, len(raw), 1000, ms.backup_send, whole=True)
        self.assertTrue(fresh)
        self.assertEqual(self.dev.files[cid], raw)
        self.assertFalse([c for c in self.dev.calls if "chunk" in str(c)])


if __name__ == "__main__":
    unittest.main()
