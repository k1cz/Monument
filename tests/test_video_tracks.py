"""Prenos stop se senzory. GPS stopa je z titulku od ffmpegu, prejmenovana na znacku GoPro."""
import os
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ffmpeg_tool                      # noqa: E402
import test_compress                    # noqa: E402
import video_compress as vc             # noqa: E402
import video_tracks as vt               # noqa: E402

MARKS = b"\0\0\0\1\0\0\7\xd0"         # jedna znacka ve 2. sekunde
SRT = "".join("{}\n00:00:0{},{}00 --> 00:00:0{},{}00\nGPS5 49.59{} 17.25{} rychlost {}\n\n".format(
    i + 1, i // 5, i % 5 * 2, (i + 1) // 5, (i + 1) % 5 * 2, i, i, "x" * i) for i in range(20))


@unittest.skipUnless(ffmpeg_tool.find() and ffmpeg_tool.has_encoder("libx265"), "chybi ffmpeg s libx265")
class TracksTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = d.name

    def path(self, name):
        return os.path.join(self.dir, name)

    def source(self, name="source.mp4", kind=(b"gpmd", b"meta"), camera=True):
        """Video se zvukem, stopou senzoru a nastavenim kamery v udta."""
        with open(self.path("a.srt"), "w") as f:
            f.write(SRT)
        src = self.path(name)
        subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=4", "-f", "lavfi", "-i",
                        "sine=d=4", "-i", self.path("a.srt"), "-map", "0", "-map", "1", "-map", "2", "-c:v", "libx264", "-preset", "ultrafast",
                        "-c:a", "aac", "-c:s", "mov_text", "-timecode", "10:00:00:00", "-y", src], check=True)
        with open(src, "r+b") as f:
            start, body, end = vt.find_moov(f)
            moov = vt.read_moov(f).replace(b"tx3g", kind[0]).replace(b"sbtl", kind[1])
            if camera:
                kinds = [k for k, _, _ in vt.boxes(moov)]
                extra = vt.box(b"GPMF", b"nastaveni") + vt.box(b"HMMT", MARKS)
                moov = b"".join(vt.box(k, moov[a:b] + (extra if k == b"udta" else b"")) for k, a, b in vt.boxes(moov))
                if b"udta" not in kinds:
                    moov += vt.box(b"udta", extra)
            f.seek(start)
            f.write(vt.box(b"moov", moov))
            f.truncate()
        return src

    def convert(self, src, out):
        info = ffmpeg_tool.probe(src)
        test_compress.SoftTool().run(vc.encode_args(info, src, out, 28), lambda s: None)
        return info

    def raw(self, path):
        s = next(s for s in ffmpeg_tool.probe(path)["streams"] if s["codec_tag_string"] == "gpmd")
        return subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-i", path, "-map", "0:{}".format(s["index"]), "-c", "copy", "-f", "data", "-"],
                              check=True, capture_output=True).stdout

    def packets(self, path, tag):
        s = next(s for s in ffmpeg_tool.probe(path)["streams"] if s["codec_tag_string"] == tag)
        return subprocess.run([ffmpeg_tool.find()[1], "-v", "error", "-select_streams", str(s["index"]), "-show_entries",
                               "packet=pts_time,duration_time,size", "-of", "csv", path], check=True, capture_output=True, text=True).stdout

    def test_sensor_track_is_the_same_for_a_reader(self):
        for name in ("x.mp4", "x.mov"):
            src, out = self.source(), self.path(name)
            before = self.convert(src, out)
            self.assertEqual(vc.losses(before, ffmpeg_tool.probe(out)), ["telemetry"])
            self.assertEqual(vt.carry(src, out), 1)
            vc.add_location(out, test_compress.PLACE)
            after = ffmpeg_tool.probe(out)
            self.assertEqual(vc.losses(before, after), [])
            vc.check(before, after)
            self.assertEqual(self.packets(src, "gpmd"), self.packets(out, "gpmd"))
            self.assertEqual(self.raw(src), self.raw(out))
            self.assertIn(b"GPS5 49.5919 17.2519", self.raw(out))
            self.assertEqual(vc.location(after), test_compress.PLACE)
            with open(out, "rb") as f:
                udta = vt.child(vt.read_moov(f), b"udta")
            self.assertEqual((vt.child(udta, b"GPMF"), vt.child(udta, b"HMMT")), (b"nastaveni", MARKS))
            subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-xerror", "-i", out, "-f", "null", "-"], check=True)
            ids = [s["id"] for s in after["streams"]]
            self.assertEqual(len(ids), len(set(ids)))
            self.assertEqual(vt.carry(src, out), 0)             # podruhe uz neni co pridat

    def test_uneven_phone_video_keeps_every_frame(self):
        src, out = self.path("src.mp4"), self.path("out.mp4")
        subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=60:d=5", "-vf",
                        "settb=1/90000,setpts='900+N*1500+mod(N*7,13)*100'", "-fps_mode", "passthrough", "-enc_time_base", "1/90000",
                        "-c:v", "libx264", "-preset", "ultrafast", "-y", src], check=True)
        before = self.convert(src, out)
        after = ffmpeg_tool.probe(out)
        frames = [vc.video_stream(i)["nb_frames"] for i in (before, after)]
        self.assertEqual(frames, ["300", "300"])
        times = [sorted(subprocess.run([ffmpeg_tool.find()[1], "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time",
                                        "-of", "csv=p=0", p], check=True, capture_output=True, text=True).stdout.split()) for p in (src, out)]
        for a, b in zip(*([float(t) - float(v[0]) for t in v] for v in times)):
            self.assertAlmostEqual(a, b, 4)
        vc.video_stream(after)["nb_frames"] = "290"
        with self.assertRaisesRegex(vc.CompressError, "chybí snímky"):
            vc.check(before, after)

    def test_samsung_record_stays_last(self):
        src, out = self.source(), self.path("out.mp4")
        record = vt.box(b"sefd", b"SEFH" + b"x" * 40 + b"SEFT")
        with open(src, "ab") as f:
            f.write(record)
        before, _, _, _ = vc.convert(test_compress.SoftTool(), src, out, "small", lambda *_: None, lambda: False, "x")
        with open(out, "rb") as f:
            raw = f.read()
        self.assertTrue(raw.endswith(record))
        self.assertEqual(raw.count(b"sefd"), 1)
        self.assertEqual(vt.tail(self.source("bez.mp4"), out), 0)

    def test_drone_subtitles_and_unknown_tracks(self):
        for kind in ((b"tx3g", b"sbtl"), (b"djmd", b"meta"), (b"camm", b"meta")):
            src, out = self.source(kind=kind, camera=False), self.path("x.mp4")
            before = self.convert(src, out)
            vt.carry(src, out)
            after = ffmpeg_tool.probe(out)
            self.assertEqual(vc.losses(before, after), [], kind)
            tag = kind[0].decode()
            self.assertEqual(self.packets(src, tag), self.packets(out, tag))

    def test_failure_leaves_the_video_as_it_was(self):
        src, out = self.source(), self.path("x.mp4")
        self.convert(src, out)
        with open(out, "rb") as f:
            whole = f.read()
        with open(src, "r+b") as f:             # data stopy v originalu chybi
            t = next(t for t in vt.tracks(vt.read_moov(f)) if t.format == b"gpmd")
            start, body, end = vt.find_moov(f)
            moov = vt.read_moov(f)
            wrong = t.raw.replace(vt.child(t.stbl, b"stco")[-4:], b"\x7f\xff\xff\xf0")
            f.seek(start)
            f.write(vt.box(b"moov", moov.replace(t.raw, wrong)))
        with self.assertRaises(vt.TrackError):
            vt.carry(src, out)
        with open(out, "rb") as f:
            self.assertEqual(f.read(), whole)
        with open(src, "wb") as f:
            f.write(b"nesmysl" * 100)
        with self.assertRaises(vt.TrackError):
            vt.carry(src, out)
        with open(out, "rb") as f:
            self.assertEqual(f.read(), whole)


if __name__ == "__main__":
    unittest.main()
