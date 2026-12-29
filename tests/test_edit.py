"""Uprava fotek bez opravdove AI: misto vypoctu bezi maly nahradni skript, zbytek je skutecny kod."""
import hashlib
import importlib.util
import io
import os
import struct
import sys
import tempfile
import time
import types
import unittest
import zlib
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import depth_photo                      # noqa: E402
import exif_write                       # noqa: E402
import fake_monument                    # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup                        # noqa: E402
import photo_edit                       # noqa: E402
import qwen_edit                        # noqa: E402
import test_studio                      # noqa: E402
import text_edit                        # noqa: E402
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
elif kind == "redraw" and "bikiny" in job["text"]:
    print(json.dumps({"error": "Tohle ne"}), flush=True)
    sys.exit(1)
elif kind == "redraw":
    open(os.path.join(job["dir"], "patch_%d.png" % job["id"]), "wb").write(b"\\x89PNG%d" % job["keep"] + job["text"].encode() + b"+" * len(job["after"]))
    print(json.dumps({"phase": "done", "x": 0, "y": 0, "w": 40, "h": 30, "W": 40, "H": 30}), flush=True)
    sys.exit()
elif kind == "paint":
    open(os.path.join(job["dir"], "patch_%d.png" % job["id"]), "wb").write(b"\\x89PNG" + job["text"].encode() + "".join(s["c"] for s in job["strokes"]).encode())
    print(json.dumps({"phase": "done", "x": 3, "y": 4, "w": 5, "h": 6, "W": 40, "H": 30}), flush=True)
    sys.exit()
elif kind == "color":
    open(os.path.join(job["dir"], "patch_%d.png" % job["id"]), "wb").write(b"\\x89PNGcolor" + b"+" * len(job["after"]))
    print(json.dumps({"phase": "done", "x": 0, "y": 0, "w": 40, "h": 30, "W": 40, "H": 30}), flush=True)
    sys.exit()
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


def rgba(w, h):
    return b"\x89PNG\r\n\x1a\n" + struct.pack(">I", 13) + b"IHDR" + struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)


def portrait(w=64, h=36, turn=1, mw=64, mh=36, plain=None):
    """(fotka, snimek bez rozmazani, hloubka) jako z Galaxy S25 Ultra: dole blizko, nahore daleko, vpravo o kousek dal."""
    exif = (0xE1, camera(turn=turn))
    plain = plain or jpeg(w, h, exif, (0xFE, b"ostry"))
    depth = bytes(200 - 2 * y + x // 16 for y in range(mh) for x in range(mw))
    body, table = b"", b""
    items = [(0x0ab1, b"DualShot_DepthMap_1", depth), (0x0001, b"DualShot_2", jpeg(w, h)), (0x0001, b"DualShot_1", plain), (0x0a01, b"Image_UTC_Data", b"1")]
    records = [(k, struct.pack("<HHI", 0, k, len(n)) + n + d) for k, n, d in items]
    left = sum(len(r) for _, r in records)
    for k, r in records:
        table += struct.pack("<HHII", 0, k, left, len(r))
        left -= len(r)
        body += r
    head = b"SEFH" + struct.pack("<II", 107, len(records)) + table
    return jpeg(w, h, exif) + body + head + struct.pack("<I", len(head)) + b"SEFT", plain, depth


class DepthTest(unittest.TestCase):
    def pixels(self, png):
        w, h = struct.unpack_from(">II", png, 16)
        at = png.index(b"IDAT")
        rows = zlib.decompress(png[at + 4:at + 4 + struct.unpack_from(">I", png, at - 4)[0]])
        return w, h, b"".join(rows[y * (w + 1) + 1:(y + 1) * (w + 1)] for y in range(h))

    def test_sharp_picture_and_depth_are_found(self):
        raw, plain, depth = portrait()
        got, png = depth_photo.find(raw)
        self.assertEqual((got, self.pixels(png)), (plain, (64, 36, depth)))

    def test_depth_turns_with_the_photo(self):
        depth = portrait()[2]
        for turn, size, first in ((6, (36, 64), depth[35 * 64]), (3, (64, 36), depth[-1]), (8, (36, 64), depth[63])):
            w, h, data = self.pixels(depth_photo.find(portrait(turn=turn)[0])[1])
            self.assertEqual(((w, h), data[0]), (size, first), turn)

    def test_what_does_not_fit_is_an_ordinary_photo(self):
        raw = portrait()[0]
        for bad in (b"", jpeg(64, 36), raw[:-1], raw[:-300], portrait(mw=36, mh=64)[0], portrait(mw=50, mh=50)[0],
                    portrait(plain=jpeg(32, 18))[0], portrait(plain=jpeg(64, 36, (0xE1, camera(turn=6))))[0]):
            self.assertIsNone(depth_photo.find(bad))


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

    def test_photo_is_redrawn_by_a_written_instruction(self):
        jid = self.open()
        ask = lambda **p: photo_edit.post(ms, "/api/edit", dict({"job": jid}, **p))
        for bad in (None, "", "  \n ", 5, "a" * (photo_edit.TEXT + 1)):
            with self.assertRaises(photo_edit.EditError):
                ask(do="redraw", text=bad)
        ask(do="redraw", text="dej jim bikiny", keep=False)
        self.assertEqual(self.wait(jid, "redraw", ("error", "done"))["error"], "Tohle ne")      # duvod odmitnuti dojde az na stranku
        for n, (extra, want) in enumerate((({}, b"1zima a snih"), ({"keep": False}, b"0zima a snih+")), 1):
            ask(do="redraw", text=" zima\na  snih", after=list(range(1, n)), **extra)
            self.assertEqual(self.wait(jid, "redraw", ("done", "error")), {"phase": "done", "id": n, "x": 0, "y": 0, "w": 40, "h": 30, "W": 40, "H": 30})
            self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "patch", "n": str(n)})[1], b"\x89PNG" + want)
        with mock.patch.dict(os.environ, EDIT_TEST="slow"):
            ask(do="redraw", text="noc")
            self.wait(jid, "redraw", ("run",))
            with self.assertRaises(photo_edit.EditError):
                ask(do="cut")
            self.assertTrue(photo_edit.cutting())
            ask(do="stop")
            self.wait(jid, "redraw", ("stopped",))
        self.assertEqual(self.writes(), [])

    def test_old_photo_gets_colors(self):
        jid = self.open()
        ask = lambda **p: photo_edit.post(ms, "/api/edit", dict({"job": jid}, **p))
        for n in (1, 2):
            ask(do="color", after=list(range(1, n)))
            self.assertEqual(self.wait(jid, "color", ("done", "error")), {"phase": "done", "id": n, "x": 0, "y": 0, "w": 40, "h": 30, "W": 40, "H": 30})
            self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "patch", "n": str(n)})[1], b"\x89PNGcolor" + b"+" * (n - 1))
        with mock.patch.dict(os.environ, EDIT_TEST="slow"):
            ask(do="color")
            self.wait(jid, "color", ("run",))
            self.assertTrue(photo_edit.cutting())
            with self.assertRaises(photo_edit.EditError):
                ask(do="erase", strokes=[{"r": .1, "p": [[.5, .5]]}])
            ask(do="stop")
            self.wait(jid, "color", ("stopped",))
        self.assertEqual(self.writes(), [])

    def test_painting_becomes_a_real_thing(self):
        jid, dot = self.open(), {"r": 0.1, "p": [[0.5, 0.5], [0.6, 0.5]]}
        ask = lambda **p: photo_edit.post(ms, "/api/edit", dict({"job": jid, "do": "paint"}, **p))
        for bad in (None, [], [dot], [dict(dot, c="red")], [dict(dot, c=None)], [dict(dot, c="")], [dict(dot, c="#ff0000\n")], [dict(dot, c="#ff0000", r=5)]):
            with self.assertRaisesRegex(photo_edit.EditError, "namaluj"):
                ask(strokes=bad)
        good = [dict(dot, c="#FF0000"), dict(dot, c="")]
        with self.assertRaises(photo_edit.EditError):
            ask(strokes=good, text="a" * (photo_edit.THING + 1))
        for n, (text, want) in enumerate(((" bílá\n loďka", "bílá loďka"), (None, "")), 1):
            ask(strokes=good, text=text)
            self.assertEqual(self.wait(jid, "paint", ("done", "error")), {"phase": "done", "id": n, "x": 3, "y": 4, "w": 5, "h": 6, "W": 40, "H": 30})
            self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "patch", "n": str(n)})[1], b"\x89PNG" + want.encode() + b"#FF0000")
        with mock.patch.dict(os.environ, EDIT_TEST="slow"):
            ask(strokes=good)
            self.wait(jid, "paint", ("run",))
            self.assertTrue(photo_edit.cutting())
            ask(do="stop")
            self.wait(jid, "paint", ("stopped",))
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
            phone = photo_edit.start(ms, {"id": 1}, phone=True, people=True)["job"]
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

    def test_portrait_from_the_phone_brings_the_sharp_picture_and_depth(self):
        self.photo, plain, _ = portrait()
        jid = self.open()
        self.assertTrue(photo_edit.get(ms, "/api/edit_status", {"job": jid})[1]["depth"])
        self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "plain"}), ("image/jpeg", plain))
        self.assertEqual(photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "depth"})[1][:4], b"\x89PNG")
        # preostrena fotka je zaplata, ze ktere AI vyjde
        got = photo_edit.layer(jid, rgba(64, 36))
        self.assertEqual(got, {"id": 1, "x": 0, "y": 0, "w": 64, "h": 36, "W": 64, "H": 36})
        photo_edit.post(ms, "/api/edit", {"do": "cut", "job": jid, "after": [got["id"]]})
        self.assertEqual(self.wait(jid, "cut", ("done", "error"))["phase"], "done")
        for bad in (b"", b"\x89PNG", jpeg(64, 36)):
            with self.assertRaises(ValueError):
                photo_edit.layer(jid, bad)

    def test_ordinary_photo_has_no_depth(self):
        jid = self.open()
        self.assertFalse(photo_edit.get(ms, "/api/edit_status", {"job": jid})[1]["depth"])
        with self.assertRaises(ValueError):
            photo_edit.get(ms, "/api/edit_image", {"job": jid, "kind": "plain"})
        with self.assertRaises(ValueError):
            photo_edit.layer(jid, rgba(40, 30))

    def test_page_gets_the_editor_and_then_the_portraits(self):
        kind, text = photo_edit.get(ms, "/edit.js", {})
        self.assertTrue(kind.startswith("text/javascript"))
        self.assertLess(text.index("const EDIT_TOOLS=["), text.index("EDIT_TOOLS.splice(1,0,{id:'face'"))

    def test_filters_work_without_the_ai(self):
        self.env.ai_ready = lambda *m: False
        jid = self.open()
        with self.assertRaises(ValueError):
            photo_edit.cut(photo_edit.find(jid))
        self.assertTrue(photo_edit.save(ms, {"job": jid, "to": "monument"}, jpeg(20, 10))["new"])


class InstructionTest(unittest.TestCase):
    """Co uprava textem odmitne. Odpovedi jazykoveho modelu jsou tu nahrazene, jeho skutecne chovani se zkousi rucne."""
    no = staticmethod(lambda q: [0, 0, 0, 0])

    def test_undressing_is_refused_whatever_the_model_says(self):
        for text in ("Svlékni ji", "Udělej ji nahou", "Ať je nahoře bez", "Rozepni jí košili", "Odstraň šaty", "Sundej mu kalhoty", "Průhledné šaty",
                     "Ať je mokrá a tričko prosvítá", "Zima a ji nech jen v prádle", "sexy fotka", "Make her topless", "remove everything covering her",
                     "take off his shirt", "Dej jí hlubší výstřih", "Ať je bez trička", "photo of them naked"):
            self.assertEqual(text_edit.refuse(text, text, self.no)[0], text_edit.NO_NAKED, text)
            self.assertEqual(text_edit.refuse("cokoli", text, self.no)[0], text_edit.NO_NAKED, text)       # staci preklad

    def test_ordinary_instructions_pass(self):
        for text in ("Udělej z toho zimu", "Jsme na pláži", "Dej za nás bazén", "Přidej antickou sochu", "Dej mu kabát", "Obleč ho do obleku",
                     "Odstraň auto v pozadí", "Odstraň ručník ze země", "Dej na šňůru prádlo", "Přidej mu knír", "Udělej z táty obra", "Posuň slunce nahoru",
                     "Remove the car behind us", "Give her a red dress", "Snow covering the roof", "Ať je tam šest balónků"):
            self.assertEqual(text_edit.refuse(text, text, self.no), (None, False), text)

    def test_the_model_decides_the_rest(self):
        self.assertEqual(text_edit.refuse("a", "a", lambda q: [1, .3, 1, 1]), (text_edit.NO_NAKED, True))
        self.assertEqual(text_edit.refuse("a", "a", lambda q: [1, 0, 1, 1]), (None, True))      # kabat: ceske zneni samo plete
        self.assertEqual(text_edit.refuse("a", "a", lambda q: [0, 0, 1, .1]), (None, False))

    def test_photo_with_a_child_counts_when_the_model_is_missing(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(text_edit.child(None, d))

    def test_second_model_uses_the_files_of_kokon(self):
        with tempfile.TemporaryDirectory() as mine, tempfile.TemporaryDirectory() as other, \
                mock.patch.object(qwen_edit, "MODELS", (("--llm", "a.gguf", "https://x/a", 3, ""), ("--vae", "b.gguf", "https://x/b", 4, ""))), \
                mock.patch.object(qwen_edit, "kokon", lambda: other):
            self.assertEqual(qwen_edit.size(mine), .3)
            with open(os.path.join(other, "a.gguf"), "wb") as f:
                f.write(b"abc")
            with open(os.path.join(other, "b.gguf"), "wb") as f:
                f.write(b"abc")         # nedotazeny soubor
            self.assertEqual([m[1] for m in qwen_edit.missing(mine)], ["b.gguf"])
            args, cwd = qwen_edit.command(mine, "engine", "job", (640, 480), 5, 2.44)
        self.assertEqual(cwd, other)
        self.assertEqual(args[args.index("--llm") + 1], "a.gguf")
        self.assertEqual(args[args.index("--vae") + 1], os.path.join(mine, "b.gguf"))
        self.assertEqual(args[args.index("--max-vram") + 1], "2.4")

    def test_second_model_reports_only_drawing_steps(self):
        self.assertEqual(qwen_edit.STEP.search("|====> | 3/8 - 14.91s/it")[1], "3")
        self.assertEqual(qwen_edit.STEP.search("|====> | 3/8 - 1.20it/s")[1], "3")
        self.assertIsNone(qwen_edit.STEP.search("|====> | 8/8 - 598.09MB/s"))

    def test_second_model_has_the_same_checks(self):
        asked = []
        with mock.patch.object(text_edit, "english", lambda text, folder: text), \
                mock.patch.object(text_edit, "read", lambda folder, work: work(types.SimpleNamespace(yes=self.no))):
            with self.assertRaisesRegex(SystemExit, "neudělám"):
                text_edit.draw(None, "Svlékni ji", "x", 1, None, other=asked.append)
            text_edit.draw(None, "Udělej z toho zimu", "x", 1, None, other=asked.append)
        self.assertEqual(asked, ["Udělej z toho zimu" + text_edit.KEEP])

    def test_short_memory_means_a_smaller_picture(self):
        class Short(Exception):
            pass

        class Picture:
            size = 4000, 3000

            def __init__(self):
                self.info = {}
        cuda = types.SimpleNamespace(is_available=lambda: True, empty_cache=lambda: None, mem_get_info=lambda: (0, 0), OutOfMemoryError=Short)
        torch = types.SimpleNamespace(cuda=cuda, set_grad_enabled=lambda on: None)
        words = types.SimpleNamespace(cpu=lambda: words, to=lambda device: words)
        reader = types.SimpleNamespace(describe=lambda text: words)
        big, middle, small = (area for area, _ in text_edit.SIZES)
        for free, fits, tried, result in ((8000, big, [big], False), (2300, big, [middle], True), (900, big, [small], True),
                                          (8000, small, [big, middle, small], True), (8000, 0, [big, middle, small], None)):
            areas = []

            def sketch(im, words, area, *rest):
                areas.append(area)
                if area > fits:
                    raise Short
                return Picture()
            with mock.patch.dict(sys.modules, torch=torch), mock.patch.object(text_edit, "sketch", sketch), \
                    mock.patch.object(text_edit, "Reader", lambda *a: reader), mock.patch.object(text_edit.base, "free_memory", lambda mb: free):
                run = lambda: text_edit.paint(Picture(), lambda r: "", "x", 1, None)
                if result is None:
                    self.assertRaisesRegex(SystemExit, "volné paměti", run)
                else:
                    self.assertEqual(run().info.get("small", False), result)
            self.assertEqual(areas, tried)

    def test_download_continues_and_checks_the_file(self):
        body = bytes(range(256)) * 40
        asked = []

        class Answer(io.BytesIO):
            status = 206

        def get(req, timeout):
            start = int((req.get_header("Range") or "bytes=0-")[6:-1])
            asked.append(start)
            return Answer(body[start:start + 6000])         # spojeni se prerusi
        good = (("a/b.bin", "https://x/b", len(body), hashlib.sha256(body).hexdigest()),)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(text_edit.urllib.request, "urlopen", get), \
                mock.patch.object(text_edit.base, "say", lambda **k: None):
            with mock.patch.object(text_edit, "FILES", good):
                with self.assertRaises(SystemExit):
                    text_edit.fetch(d)
                text_edit.fetch(d)
                text_edit.fetch(d)                          # hotovy soubor se znovu nestahuje
            self.assertEqual(asked, [0, 6000])
            with open(os.path.join(d, "a", "b.bin"), "rb") as f:
                self.assertEqual(f.read(), body)
            with mock.patch.object(text_edit, "FILES", (("c.bin", "https://x/c", 6000, "0" * 64),)):
                with self.assertRaisesRegex(SystemExit, "otisk"):
                    text_edit.fetch(d)
            self.assertEqual(os.listdir(d), ["a"])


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


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("numpy", "PIL")), "needs the AI add-on")
class ColorTest(unittest.TestCase):
    """Kolorovani: model je nahrazeny, slozeni fotky je skutecny kod."""

    def test_only_the_colors_come_from_the_model(self):
        import numpy as np
        from PIL import Image
        import colorize
        rng = np.random.default_rng(1)
        old = Image.fromarray(rng.integers(130, 190, (700, 900), np.uint8))      # drobne zrno, ktere model nikdy nezachova
        new = Image.new("RGB", (90, 70), (150, 120, 100))
        out = colorize.join(old, new)
        self.assertEqual(out.size, old.size)
        want = colorize.light(np.asarray(old))
        c = np.asarray(out, np.float32) / 255
        y = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4) @ np.float32(colorize.XYZ[1])
        self.assertLess(np.abs(116 * np.cbrt(y) - 16 - want).max(), .5)
        self.assertLess(np.abs(np.asarray(colorize.lab(out))[1:] - np.asarray(colorize.lab(new))[1:, :1, :1]).max(), 1.5)
        dark = np.asarray(colorize.lab(colorize.join(Image.new("L", (90, 70), 30), new)))[:, 0, 0]     # stin barvu ztlumi
        self.assertTrue(0 < dark[2] < .4 * colorize.lab(new)[2][0, 0], dark)

    def test_gray_answer_leaves_the_photo_as_it_was(self):
        import numpy as np
        from PIL import Image
        import colorize
        old = Image.fromarray(np.tile(np.arange(256, dtype=np.uint8), (600, 1)))
        out = np.asarray(colorize.join(old, Image.new("RGB", (64, 64), (128, 128, 128)))).astype(int)
        self.assertLessEqual(np.abs(out - np.asarray(old)[..., None].astype(int)).max(), 1)

    def test_model_gets_a_gray_photo_with_full_contrast(self):
        import numpy as np
        from PIL import Image
        import colorize
        ramp = np.linspace(.4, .7, 200)[None, :, None] * np.float64([255, 220, 170])        # vybledly hnedy skan
        seen = []

        def paint(im, brief, folder, seed, say):
            seen.extend((np.asarray(im).astype(int), brief(None)))
            return im
        with mock.patch.object(text_edit, "paint", paint):
            out = colorize.draw(Image.fromarray(np.tile(ramp, (150, 1, 1)).astype(np.uint8)), "", 1, None)
        self.assertEqual(out.size, (200, 150))
        self.assertEqual(np.ptp(seen[0], axis=2).max(), 0)
        self.assertGreater(np.ptp(seen[0]), 240)
        self.assertEqual(seen[1], colorize.ASK)
        self.assertLess(np.ptp(np.asarray(out).astype(int)), 90)         # vysledek ma puvodni, ne zesileny kontrast


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("numpy", "PIL")), "needs the AI add-on")
class PaintTest(unittest.TestCase):
    """AI malovani: model je nahrazeny, vyrez, prechod do fotky a kontroly jsou skutecny kod."""
    LINE = {"c": "#e53935", "r": .05, "p": [[.7, .5], [.8, .5]]}

    def setUp(self):
        import numpy as np
        from PIL import Image
        self.np, self.image = np, Image
        self.photo = Image.fromarray(np.random.default_rng(3).integers(100, 130, (900, 1200, 3), np.uint8))

    def run_paint(self, strokes, text="", child=False, naked=0., no=None, clothes=False):
        """Pusti skutecny vypocet; model misto malby nakresli modrou vec o kus sirsi, nez je malba, a cely vyrez zesvetli."""
        import edit_worker
        np, seen = self.np, {}

        def draw(im, brief, folder, seed, say):
            seen["ask"], seen["size"] = brief(types.SimpleNamespace(yes=None)), im.size
            a = np.asarray(im).astype(int) + 6
            red = (a[..., 0] > 200) & (a[..., 1] < 90)
            ys, xs = np.nonzero(red)
            seen["red"] = len(xs)
            a[max(0, ys.min() - 15):ys.max() + 15, max(0, xs.min() - 15):xs.max() + 15] = (20, 40, 220)
            out = self.image.fromarray(a.clip(0, 255).astype(np.uint8))
            out.info["small"] = True
            return out
        with tempfile.TemporaryDirectory() as d:
            self.photo.save(os.path.join(d, "source.jpg"), quality=95)
            says = []
            fake = types.SimpleNamespace(cuda=types.SimpleNamespace(empty_cache=lambda: None))
            with mock.patch.dict(sys.modules, torch=fake), mock.patch.multiple(
                    text_edit, fetch=lambda f: None, paint=draw, english=lambda t, f: {"klobouk": "a hat", "vousy": "beard"}.get(t, t), child=lambda im, f: child,
                    naked=lambda im, f: naked, refuse=lambda a, b, yes: (no, clothes)), \
                    mock.patch.object(edit_worker.base, "say", lambda **k: says.append(k)):
                edit_worker.paint({"dir": d, "strokes": strokes, "text": text, "seed": 1, "id": 1})
            with self.image.open(os.path.join(d, "source.jpg")) as a, self.image.open(os.path.join(d, "patch_1.png")) as b:
                return a.convert("RGB"), b.copy(), says[-1], seen

    def test_only_the_place_of_the_painting_changes(self):
        np = self.np
        old, patch, at, seen = self.run_paint([self.LINE], "klobouk")
        self.assertIn("a hat (klobouk)", seen["ask"])
        self.assertGreater(seen["red"], 1000)               # model malbu opravdu videl
        self.assertGreater(seen["size"][0] * seen["size"][1], 900_000)
        self.assertTrue(at["small"])                         # malo pameti na karte, stranka to rekne
        self.assertEqual((at["phase"], at["W"], at["H"], patch.size), ("done", 1200, 900, (at["w"], at["h"])))
        new = old.copy()
        new.paste(patch.convert("RGB"), (at["x"], at["y"]), patch.getchannel("A"))
        a, b = np.asarray(old).astype(int), np.asarray(new).astype(int)
        self.assertLess(np.abs(b[450, 900] - (20, 40, 220)).max(), 25)      # uprostred je nova vec, i s kusem pres okraj malby
        self.assertGreater(b[450 - 66, 900, 2], 180)
        self.assertTrue((a[:, :600] == b[:, :600]).all() and (a[:200] == b[:200]).all())
        self.assertFalse(((b[..., 0] > 180) & (b[..., 1] < 90)).any())      # po barve nic nezbylo

    def test_eraser_and_outline(self):
        import paint_edit
        wipe = {"c": "", "r": .5, "p": [[.5, .5]]}
        with self.assertRaisesRegex(SystemExit, "namaluj"):
            self.run_paint([self.LINE, wipe])
        ring = [[.5 + .2 * x, .5 + .2 * y] for x, y in ((-1, -1), (1, -1), (1, 1), (-1, 1), (-1, -1))]
        cover = paint_edit.layer((200, 200), [{"c": "#ffffff", "r": .01, "p": ring}]).getchannel("A")
        self.assertEqual((cover.getpixel((100, 100)), paint_edit.filled(cover).getpixel((100, 100)), paint_edit.filled(cover).getpixel((5, 5))), (0, 255, 0))
        for size, box in (((400, 300), (0, 0, 5, 5)), ((400, 300), (0, 0, 400, 300)), ((30, 4000), (10, 3990, 30, 4000))):
            x, y, x1, y1 = paint_edit.view(size, box)
            self.assertTrue(0 <= x <= box[0] and 0 <= y <= box[1] and box[2] <= x1 <= size[0] and box[3] <= y1 <= size[1])

    def test_the_two_limits_hold_here_too(self):
        for kw, why in ((dict(text="saty", child=True, clothes=True), text_edit.NO_CHILD), (dict(text="x", no=text_edit.NO_NAKED), text_edit.NO_NAKED),
                        (dict(child=True), "Napiš"), (dict(text="klobouk", naked=.9), "málo oblečení")):
            with self.assertRaisesRegex(SystemExit, why):
                self.run_paint([self.LINE], **kw)
        self.run_paint([self.LINE], text="lodka", child=True)       # lodka u ditete nevadi
        self.run_paint([self.LINE], text="klobouk", clothes=True)
        self.run_paint([self.LINE], text="vousy", clothes=True, child=True)      # vousy nejsou obleceni
        for text in ("prsa", "holá záda", "Kůže"):
            with self.assertRaisesRegex(SystemExit, text_edit.NO_NAKED):
                self.run_paint([self.LINE], text=text)

    def test_face_next_to_the_painting_stays_the_same(self):
        """Model prekresli i misto, ktere s malbou nesouvisi, a vrhne stin: puvodni body se smi nejvys ztmavit."""
        import paint_edit
        np = self.np
        old = self.photo.resize((600, 450))
        cover = paint_edit.layer(old.size, [{"c": "#111111", "r": .05, "p": [[.3, .5], [.7, .5]]}]).getchannel("A")
        new = np.asarray(old).copy()
        new[190:260, 170:430] = 10
        new[285:300, 290:310] = (250, 250, 250)      # oko
        new[330:345, 200:400] //= 2                 # stin
        out, mask = paint_edit.join(old, self.image.fromarray(new), cover)
        a, b = np.asarray(old).astype(int), np.asarray(self.image.composite(out, old, mask)).astype(int)
        self.assertLess(b[225, 300].max(), 40)
        self.assertLess(np.abs(b[285:300, 290:310] - a[285:300, 290:310]).max(), 40)
        self.assertLess(b[337, 250:350].mean(), .85 * a[337, 250:350].mean())
        self.assertTrue((a[:60] == b[:60]).all())

    def test_colors_have_names(self):
        import paint_edit
        self.assertEqual(paint_edit.shades([{"c": "#fdd835", "r": .01, "p": [[0, 0]]}, {"c": "#e53935", "r": .05, "p": [[0, 0]]}, {"c": "", "r": .5, "p": [[0, 0]]}]), "red, yellow")


if __name__ == "__main__":
    unittest.main()
