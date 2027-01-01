"""Nova videa ulozena rovnou zmensena, proti falesnemu zarizeni."""
import hashlib
import json
import os
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ffmpeg_tool                      # noqa: E402
import fresh_video as fv                # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup as pb                  # noqa: E402
import phone_link as pl                 # noqa: E402
import phone_videos as pv               # noqa: E402
import test_backup                      # noqa: E402
import test_compress                    # noqa: E402
import updates                          # noqa: E402
from fake_monument import ME, OTHER     # noqa: E402

DATE = "2024-05-01T08:00:00.000000Z"


class Tool(test_compress.FakeTool):
    def __init__(self):
        super().__init__()
        for i in (self.source, self.result):
            i["format"]["tags"]["creation_time"] = DATE
            i["format"]["duration"] = "0.001"       # jinak by tak maly soubor vysel jako uz uspory
        self.card, self.score = True, 95

    def has_encoder(self, name):
        return self.card

    def probe(self, path):
        return self.result if "_komprese" in path else self.source

    def run(self, args, on_progress=None, cancelled=None, cwd=None):
        super().run(args, on_progress, cancelled, cwd)
        if cwd:
            with open(os.path.join(cwd, "vmaf.json"), "w") as f:
                json.dump({"pooled_metrics": {"vmaf": {"mean": self.score}}}, f)


class FreshTest(unittest.TestCase):
    write, run_job, states = (getattr(test_backup.BackupTest, n) for n in ("write", "run_job", "states"))
    ids, setUpDevice, tearDownDevice, tearDown = (getattr(test_backup.BackupTest, n) for n in ("ids", "setUpDevice", "tearDownDevice", "tearDown"))

    def setUp(self):
        for where, name in ((ms, "FRESH"), (ms, "COMPRESS"), (ms, "FRESH_FILE"), (ms, "CONFIG_FILE"), (pv, "_videos")):
            self.addCleanup(setattr, where, name, getattr(where, name))
        self.addCleanup(ms.CONFIG.pop, "fresh", None)
        ms.FRESH = ms.COMPRESS = pv._videos = None
        test_backup.BackupTest.setUp(self)

    def start(self, on=True):
        """Studio s nahradnim ffmpegem; druhe volani odpovida restartu."""
        ms.FRESH_FILE, ms.CONFIG_FILE = (os.path.join(self.tmp.name, n) for n in ("small_videos.json", "config.json"))
        ms.FRESH = ms.BACKUP = None
        self.f, self.tool = ms.get_fresh(), Tool()
        self.f.tool = self.tool
        self.b = ms.get_backup()
        ms.CONFIG["fresh"] = {"on": on, "quality": "normal"}

    def stored(self):
        ms.sync()
        return {r["filename"]: r for r in ms.CAT.tables["content"].values() if r.get("type") and not r.get("deleted_at")}

    def test_folder_backup_stores_the_smaller_version_and_knows_it(self):
        self.start()
        raw = test_compress.mp4(9000)
        path = self.write("GX01.mp4", raw)
        self.write("a.jpg", b"fotka")
        job = self.run_job()
        self.assertEqual((job["error"], self.b.errors, self.states()), (None, {}, {"GX01.mp4": "ok", "a.jpg": "ok"}))
        rows = self.stored()
        self.assertIn("GX01_komprese.mp4", rows)
        self.assertNotIn("GX01.mp4", rows)
        self.assertEqual(rows["GX01_komprese.mp4"]["filesize"], self.f.all()[hashlib.sha1(raw).hexdigest()]["size"])
        with open(path, "rb") as f:
            self.assertEqual(f.read(), raw)                 # original v pocitaci se nemeni
        self.assertEqual(os.listdir(self.f.folder), [])
        cid = rows["GX01_komprese.mp4"]["id"]
        self.assertTrue(ms.get_compress().finished(rows["GX01_komprese.mp4"]))
        self.assertEqual(ms.get_compress().past[cid]["replaced"], "normal")

        self.start()                                        # po restartu a i bez otisku v backup.json
        self.b.sums, self.b.seen = {}, {}
        self.assertEqual((self.run_job()["sent"], self.states()["GX01.mp4"]), (0, "ok"))
        self.write("kopie/jiny nazev.mp4", raw)
        self.assertEqual((self.run_job()["sent"], self.states()["kopie/jiny nazev.mp4"]), (0, "ok"))

        ms.run_op({"op": "trash", "ids": [cid]})            # zmensena verze v kosi uz za zalohu neplati
        self.run_job(send=False)
        self.assertEqual(self.states()["GX01.mp4"], "trash")

    def test_original_goes_when_anything_is_wrong(self):
        def lost(t):
            t.source["streams"].append({"index": 2, "codec_type": "data", "codec_tag_string": "gpmd"})

        cases = {"off": lambda t: ms.CONFIG["fresh"].update(on=False), "card": lambda t: setattr(t, "card", False),
                 "gain": lambda t: setattr(t, "new_size", 8800), "score": lambda t: setattr(t, "score", 89), "lost": lost,
                 "frames": lambda t: t.result["streams"][0].update(nb_frames="200"),
                 "one_frame": lambda t: t.result["streams"][0].update(nb_frames="299"),
                 "log": lambda t: t.source["streams"][0].update(color_primaries="bt2020"),
                 "nodate": lambda t: t.source["format"]["tags"].pop("creation_time"),
                 "date": lambda t: t.result["format"]["tags"].update(creation_time="2020-01-01T00:00:00Z"),
                 "error": lambda t: setattr(t, "during", mock.Mock(side_effect=ffmpeg_tool.FfmpegError("x")))}
        for i, (name, spoil) in enumerate(cases.items()):
            with self.subTest(name):
                self.start()
                spoil(self.tool)
                self.write(name + ".mp4", test_compress.mp4(9000 + i))
                self.run_job()
                self.assertIn(name + ".mp4", self.stored())
                self.assertEqual((self.states()[name + ".mp4"], self.f.all()), ("ok", {}))

    def test_hdr10_plus_is_accepted(self):
        self.start()
        for i in (self.tool.source, self.tool.result):
            i["streams"][0]["color_transfer"] = "smpte2084"
        self.write("hdr.mp4", test_compress.mp4(9000))
        self.run_job()
        self.assertIn("hdr_komprese.mp4", self.stored())

    def test_dropped_smaller_version_is_followed_by_the_original(self):
        self.start()
        raw = test_compress.mp4(9000)
        self.write("a.mp4", raw)
        self.b.dropped[hashlib.sha1(raw).hexdigest()] = 1
        self.run_job()
        self.assertIn("a.mp4", self.stored())

    def test_stopping_during_the_conversion_sends_nothing(self):
        self.start()
        self.write("a.mp4", test_compress.mp4(9000))
        self.tool.during = self.b.stop
        self.run_job()
        self.assertEqual((self.stored(), self.b.errors, self.f.all(), os.listdir(self.f.folder)), ({}, {}, {}, []))

    def test_damaged_record_does_not_stop_the_backup(self):
        self.start()
        with open(ms.FRESH_FILE, "w") as f:
            f.write("{")
        self.start()
        self.assertEqual(self.f.all(), {})
        self.assertTrue(os.path.exists(ms.FRESH_FILE + ".damaged"))

    def test_setting_needs_a_card(self):
        self.start(False)
        self.assertEqual(ms.fresh_status(), {"on": False, "quality": "normal", "able": True, "count": 0, "saved": 0})
        self.assertTrue(ms.fresh_save({"on": True, "quality": "small"})["on"])
        with open(ms.CONFIG_FILE) as f:
            self.assertEqual(json.load(f)["fresh"], {"on": True, "quality": "small"})
        self.tool.card = False
        self.assertRaises(ms.OpError, ms.fresh_save, {"on": True, "quality": "small"})
        self.assertFalse(ms.fresh_save({"on": False, "quality": "small"})["on"])
        for bad in ({}, {"on": 1, "quality": "small"}, {"on": True, "quality": "x"}):
            self.assertRaises(ms.OpError, ms.fresh_save, bad)

    # ---- telefon ----
    def phone(self):
        """Nahradni QuickImport, ktery polozku rovnou zaradi do katalogu."""
        self.drive = []

        def quick(path, size, progress, sha1):
            with open(path, "rb") as f:
                raw = f.read()
            self.drive.append(os.path.basename(path))
            cid = 900 + len(self.drive)
            self.dev.photo(cid, "2024-05-01 10:00:00", type=2, filename=os.path.basename(path), filesize=len(raw), checksum="q{}".format(cid))
            ms.sync()
            return cid, True
        for where, name, value in ((ms, "QUICK", types.SimpleNamespace(send=quick)), (ms, "may_start", lambda asked: True),
                                   (ms, "SHARE", types.SimpleNamespace(import_dir=lambda: None)), (pv, "WAIT", 0.01), (pv.pc_backup, "ALL", lambda: True)):
            p = mock.patch.object(where, name, value)
            p.start()
            self.addCleanup(p.stop)
        pv._videos = None
        return pv.videos(ms)

    def carry(self, v, raw, name="VID.mp4", **kw):
        ask = (name, len(raw), hashlib.sha1(raw).hexdigest())
        said = v.offer(*ask, **kw)
        if "key" in said:
            said = v.part(said["key"], said["from"], raw)
        for _ in range(500):
            if "sent" not in said:
                return said
            time.sleep(0.01)
            said = v.offer(*ask, **kw)
        self.fail("the video did not finish")

    def test_phone_video(self):
        self.start()
        v, raw = self.phone(), test_compress.mp4(9000)
        sha1 = hashlib.sha1(raw).hexdigest()
        self.assertEqual(self.carry(v, raw), {"id": 901, "new": True})      # starsi appka o zmenseni nevi
        other = test_compress.mp4(9100)
        said, mark = self.carry(v, other, small=ME), hashlib.sha1(other).hexdigest()
        small = {k: self.f.all()[mark][k] for k in ("size", "sha1")}
        self.assertEqual((said, self.drive), ({"id": 902, "new": True, "small": small}, ["VID.mp4", "VID_komprese.mp4"]))
        self.assertEqual(os.listdir(os.path.join(ms.CACHE_DIR, "phone")), [])
        pv._videos = None                                                    # po restartu se uz nic neposila
        self.assertEqual(pv.videos(ms).offer("jinak.mp4", 9100, mark, ME), {"id": 902, "new": False, "small": small})

        link = types.SimpleNamespace(app=ms, serial=lambda: "S1")
        ask = {"device": "S1", "user": ME, "files": [{"sha1": mark, "size": 9100}, {"sha1": sha1, "size": 9000}]}
        with mock.patch.object(pl, "_same_device"):
            self.assertEqual(pl._small(link, ask), {"found": [dict(small, original=mark, id=902, checksum="q902")]})
            self.assertEqual(pl._small(link, dict(ask, files=[{"sha1": mark, "size": 9101}])), {"found": []})
            self.assertEqual(pl._small(link, dict(ask, user=OTHER)), {"failed": "user"})
            for bad in (None, [1], [{"sha1": "x", "size": 1}], [{"sha1": mark}], ask["files"] * 101):
                self.assertRaises(pl.LinkError, pl._small, link, dict(ask, files=bad))
            ms.run_op({"op": "trash", "ids": [902]})
            self.assertEqual(pl._small(link, ask), {"found": []})

    def test_phone_conversion_waits_out_a_cancelled_restart(self):
        self.start()
        v, held = self.phone(), []

        def during():
            if not held:
                held.append(1)
                updates._hold.set()
                threading.Timer(0.1, updates._hold.clear).start()
        self.addCleanup(updates._hold.clear)
        self.tool.during = during
        self.assertIn("small", self.carry(v, test_compress.mp4(9000), small=ME))
        self.assertEqual(self.drive, ["VID_komprese.mp4"])

    @unittest.skipUnless(ffmpeg_tool.find() and ffmpeg_tool.has_encoder("libx265"), "chybi ffmpeg s libx265")
    def test_real_conversion(self):
        self.start()
        self.f.tool = test_compress.SoftTool()
        src = os.path.join(self.tmp.name, "20240501_080000.mp4")
        subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-f", "lavfi", "-i", "sine=d=2",
                        "-c:v", "libx264", "-preset", "ultrafast", "-qp", "8", "-c:a", "aac", "-metadata", "creation_time=" + DATE,
                        "-metadata", "location=" + test_compress.PLACE, src], check=True)
        done = []
        with mock.patch.object(fv, "SAFE", 0), mock.patch("video_compress.read_score", lambda path: 95.0):
            small = self.f.shrink(src, "a" * 40, progress=done.append)
        self.assertLess(small.size, os.path.getsize(src))
        self.assertEqual((os.path.basename(small.path), done == sorted(done), 0 <= done[-1] <= 1), ("20240501_080000_komprese.mp4", True, True))
        self.assertEqual(pb.taken_at(small.path), pb.taken_at(src))
        small.drop()
        self.assertEqual(os.listdir(self.f.folder), [])


if __name__ == "__main__":
    unittest.main()
