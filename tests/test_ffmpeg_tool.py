"""Spusteni:  python -m unittest discover tests"""
import hashlib
import io
import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ffmpeg_tool as ff            # noqa: E402

SRC = ["-f", "lavfi", "-i", "testsrc2=s=320x240:r=25:d=2"]


@unittest.skipUnless(ff.find(), "ffmpeg neni nainstalovany")
class RunTest(unittest.TestCase):
    def test_run_reports_progress_and_probe_reads_result(self):
        seen = []
        with tempfile.TemporaryDirectory() as d:
            out = os.path.join(d, "a.mkv")
            ff.run(SRC + ["-c:v", "ffv1", out], seen.append)
            info = ff.probe(out)
            with self.assertRaises(ff.FfmpegError):
                ff.probe(os.path.join(d, "neni.mkv"))
        self.assertEqual(info["streams"][0]["width"], 320)
        self.assertAlmostEqual(seen[-1], 2, delta=0.1)

    def test_failure_carries_the_reason(self):
        with self.assertRaisesRegex(ff.FfmpegError, "neni-tu"):
            ff.run(["-i", "neni-tu.mp4", "-f", "null", "-"])

    def test_cancel(self):
        with self.assertRaises(InterruptedError):
            ff.run(["-re", "-f", "lavfi", "-i", "testsrc2=d=60", "-f", "null", "-"], cancelled=lambda: True)

    def test_encoder_must_really_work(self):
        self.assertTrue(ff.has_encoder("mpeg4"))
        self.assertFalse(ff.has_encoder("takovy_neni"))


class InstallTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name in ("DIR", "BUILDS"):
            self.addCleanup(setattr, ff, name, getattr(ff, name))
        ff.DIR = os.path.join(self.tmp.name, "ffmpeg")
        ff.BUILDS = "file://" + self.tmp.name.replace(os.sep, "/") + "/" if os.name != "nt" else \
            "file:///" + self.tmp.name.replace(os.sep, "/") + "/"

    def offer(self, spoil=False):
        sums = ""
        for v in ("9.1", "8.1"):
            raw = io.BytesIO()
            with zipfile.ZipFile(raw, "w") as z:
                for exe in ("ffmpeg", "ffprobe", "ffplay"):
                    z.writestr("build/bin/{}.exe".format(exe), exe + v)
            name = "ffmpeg-n{0}-latest-win64-gpl-{0}.zip".format(v)
            with open(os.path.join(self.tmp.name, name), "wb") as f:
                f.write(raw.getvalue())
            sums += "{}  {}\n".format(hashlib.sha256(raw.getvalue() + b"x" * spoil).hexdigest(), name)
        with open(os.path.join(self.tmp.name, "checksums.sha256"), "w") as f:
            f.write(sums)

    def test_takes_older_build_and_only_two_programs(self):
        self.offer()
        job = {}
        ff.install(job)
        self.assertEqual(sorted(os.listdir(ff.DIR)), ["ffmpeg.exe", "ffprobe.exe"])
        with open(os.path.join(ff.DIR, "ffmpeg.exe")) as f:
            self.assertEqual(f.read(), "ffmpeg8.1")
        self.assertGreater(job["bytes"], 0)

    def test_damaged_or_stopped_download_leaves_nothing(self):
        self.offer(spoil=True)
        with self.assertRaisesRegex(ff.FfmpegError, "poškozený"):
            ff.install({})
        with self.assertRaises(InterruptedError):
            ff.install({"cancel": True})
        self.assertEqual(os.listdir(ff.DIR), [])


if __name__ == "__main__":
    unittest.main()
