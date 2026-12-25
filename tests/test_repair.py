"""Oprava fotek bez opravdove AI: misto vypoctu bezi maly nahradni skript, zbytek je skutecny kod."""
import io
import json
import os
import subprocess
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import fake_monument                    # noqa: E402
import monument_studio as ms            # noqa: E402
import photo_repair                     # noqa: E402
import test_studio                      # noqa: E402

WORKER = """
import json, os, sys, time
kind, job = sys.argv[1], json.load(open(sys.argv[2], encoding="utf-8"))
print("nejaky vypis knihovny")
if job["mode"] == "sharp":
    print(json.dumps({"phase": "run", "part": 0.1}), flush=True)
    time.sleep(60)
if job["scale"] == 4:
    print(json.dumps({"error": "Nejde to"}), flush=True)
    sys.exit(1)
if kind == "run":
    for n in ("before.jpg", "after.jpg", "after.png"):
        open(os.path.join(job["dir"], n), "wb").write(n.encode())
else:
    open(job["out"], "wb").write(json.dumps(job).encode())
print(json.dumps({"phase": "done", "w": 20, "h": 10}), flush=True)
"""


def jpeg(w, h):
    return (b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x0b\x08" + h.to_bytes(2, "big") + w.to_bytes(2, "big") +
            b"\x01\x01\x11\x00" + b"\0" * 20)


class RepairTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        worker = os.path.join(self.tmp.name, "worker.py")
        with open(worker, "w", encoding="utf-8") as f:
            f.write(WORKER)
        env = types.SimpleNamespace(ai_ready=lambda *m: True, ai_python=lambda: sys.executable,
                                    MODEL_DIR=os.path.join(self.tmp.name, "models"))
        self.photo = jpeg(10, 5)
        for p in (mock.patch.object(photo_repair, "WORKER", worker), mock.patch.object(photo_repair, "JOB", None),
                  mock.patch.object(photo_repair, "ai_env", env),
                  mock.patch.object(fake_monument, "image", lambda cid, size="tn": self.photo)):
            p.start()
            self.addCleanup(p.stop)
        self.dev.photo(1, "1984-07-14 15:20:00", filename="babicka.jpg", geo_lat=49.5, geo_lon=18.25)
        self.dev.photo(2, filename="video.mp4", type=2)
        ms.sync()

    def run_job(self, **kw):
        jid = photo_repair.start(ms, dict({"id": 1, "mode": "faithful", "scale": 2}, **kw))["job"]
        return jid, self.wait(jid, ("done", "error", "cancelled"))

    def wait(self, jid, phases):
        for _ in range(2000):
            st = photo_repair.get(ms, "/api/repair_status", {"job": jid})[1]
            if st["phase"] in phases:
                return st
            time.sleep(0.01)
        self.fail("uloha neskoncila: {}".format(st))

    def test_copy_keeps_date_and_place_and_never_overwrites(self):
        jid, st = self.run_job()
        self.assertEqual((st["phase"], st["w"], st["h"]), ("done", 20, 10))
        self.assertEqual(photo_repair.get(ms, "/api/repair_image", {"job": jid, "kind": "after"}), ("image/jpeg", b"after.jpg"))
        out = os.path.join(self.tmp.name, "out")
        os.makedirs(out)
        paths = [photo_repair.save(ms, {"job": jid, "to": "folder", "dir": out, "strength": 70})["path"] for _ in range(2)]
        self.assertEqual([os.path.basename(p) for p in paths], ["babicka_opraveno.jpg", "babicka_opraveno_2.jpg"])
        with open(paths[0], encoding="utf-8") as f:
            job = json.load(f)
        self.assertEqual(time.gmtime(job["taken"])[:5], (1984, 7, 14, 15, 20))
        self.assertEqual((job["lat"], job["lon"], job["strength"]), (49.5, 18.25, 70))
        self.assertEqual(time.localtime(os.path.getmtime(paths[0]))[:5], (1984, 7, 14, 15, 20))
        self.assertEqual([c for c in self.dev.calls if c[0] != "GET"], [])      # do zarizeni se nic nezapsalo

    def test_failure_is_reported_and_next_job_can_start(self):
        _, st = self.run_job(scale=4)
        self.assertEqual((st["phase"], st["error"]), ("error", "Nejde to"))
        self.assertEqual(self.run_job()[1]["phase"], "done")

    def test_cancel_stops_the_worker_and_cleans_up(self):
        jid = photo_repair.start(ms, {"id": 1, "mode": "sharp", "scale": 1})["job"]
        self.wait(jid, ("run",))
        with self.assertRaises(ValueError):
            photo_repair.start(ms, {"id": 1, "mode": "faithful", "scale": 1})
        photo_repair.cancel(jid)
        self.assertEqual(self.wait(jid, ("cancelled",))["error"], "Oprava skončila předčasně")
        self.assertFalse(os.path.exists(photo_repair.JOB["dir"]))

    def test_refuses_videos_big_results_and_missing_ai(self):
        for bad in ({"id": 2}, {"id": 99}, {"scale": 3}, {"mode": "x"}):
            with self.assertRaises(ValueError):
                photo_repair.start(ms, dict({"id": 1, "mode": "faithful", "scale": 1}, **bad))
        self.photo = jpeg(6000, 4000)
        self.assertIn("moc velký", self.run_job()[1]["error"])
        photo_repair.ai_env.ai_ready = lambda *m: False
        with mock.patch.object(photo_repair, "HERE", self.tmp.name):        # neposilat na soubor, ktery tu neni
            self.assertEqual([photo_repair.info(ms, 1)[k] for k in ("ready", "installer")], [False, False])
            open(os.path.join(self.tmp.name, "install-ai.bat"), "w").close()
            self.assertTrue(photo_repair.info(ms, 1)["installer"])
        with self.assertRaises(ValueError):
            photo_repair.start(ms, {"id": 1, "mode": "faithful", "scale": 1})

    def test_rotation_from_the_device_is_passed_on(self):
        edits = {"operations": [{"type": "orientation", "options": {"rotation": 90}}]}
        self.dev.edits[1] = self.photo, json.dumps(edits).encode()
        self.assertTrue(self.run_job()[1]["turned"])
        self.assertEqual(photo_repair.JOB["spec"]["rotate"], 90)

    def test_upload_to_the_monument_makes_a_new_photo(self):
        jid, _ = self.run_job()
        with mock.patch.object(photo_repair.pc_backup, "upload", wraps=photo_repair.pc_backup.upload) as up:
            res = photo_repair.save(ms, {"job": jid, "to": "monument", "lang": "en"})
        self.assertTrue(res["new"])
        self.assertNotEqual(res["cid"], 1)
        path, _, when, _ = up.call_args[0]
        self.assertEqual((os.path.basename(path), time.localtime(when)[:5]), ("babicka_restored.jpg", (1984, 7, 14, 15, 20)))
        with mock.patch.object(photo_repair.pc_backup, "upload", side_effect=photo_repair.pc_backup.BackupError("Plno")):
            with self.assertRaisesRegex(ValueError, "Plno"):
                photo_repair.save(ms, {"job": jid, "to": "monument"})


try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


@unittest.skipUnless(np, "jen s Pillow a numpy (prostredi ai-env)")
class WorkerTest(unittest.TestCase):
    def setUp(self):
        import tempfile
        import repair_worker
        self.w = repair_worker
        self.w.say = lambda **kw: None
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.job = {"dir": self.tmp.name, "strength": 100, "out": os.path.join(self.tmp.name, "out.jpg"),
                    "taken": 458666400, "lat": 49.5, "lon": -18.25}

    def path(self, n):
        return os.path.join(self.tmp.name, n)

    def test_exif_is_kept_and_completed(self):
        e = Image.Exif()
        e[0x010F], e[0x0112] = "Kodak", 6
        e[0x8769] = {0x9003: "2015:01:02 03:04:05", 0x9291: "55", 0x829A: 0.5}
        Image.new("RGB", (40, 20), "red").save(self.path("source.jpg"), exif=e)
        Image.new("RGB", (40, 80), "red").save(self.path("after.png"))
        self.w.save(self.job)
        im = Image.open(self.job["out"])
        x = im.getexif()
        sub, gps = x.get_ifd(0x8769), x.get_ifd(0x8825)
        self.assertEqual((im.size, x[0x010F], x[0x0112]), ((40, 80), "Kodak", 1))     # otoceni uz je v obrazku
        self.assertEqual((sub[0x9003], sub[0x829A], sub.get(0x9291)), ("1984:07:14 15:20:00", 0.5, None))
        self.assertEqual((gps[1], gps[3], gps[2], gps[4]), ("N", "W", (49, 30, 0), (18, 15, 0)))

    def start_worker(self, code, parent):
        with open(self.path("job.json"), "w", encoding="utf-8") as f:
            json.dump(dict(self.job, parent=parent), f)
        return subprocess.Popen([sys.executable, "-c", code, "save", self.path("job.json")], cwd=os.path.dirname(HERE),
                                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE)

    def test_real_process_imports_numpy_while_watching_the_app(self):
        code = "import repair_worker as w; w.save = lambda job: (__import__('numpy'), w.say(phase='done')); w.main()"
        p = self.start_worker(code, os.getpid())
        self.addCleanup(p.kill)
        self.assertIn(b"done", p.communicate(timeout=60)[0])
        self.assertEqual(p.returncode, 0)

    def test_worker_ends_with_the_app(self):
        app = subprocess.Popen([sys.executable, "-c", "input()"], stdin=subprocess.PIPE)
        code = "import repair_worker as w, time; w.save = lambda job: (w.say(phase='on'), time.sleep(60)); w.main()"
        p = self.start_worker(code, app.pid)
        self.addCleanup(p.kill)
        self.assertIn(b"on", p.stdout.readline())
        self.assertIsNone(p.poll())
        app.communicate(b"\n")
        self.assertEqual(p.wait(20), 1)
        p.stdout.close()

    def test_strength_mixes_original_and_result(self):
        Image.new("L", (32, 32), 100).save(self.path("source.jpg"))
        Image.new("L", (64, 64), 200).save(self.path("after.png"))
        self.w.save(dict(self.job, strength=25))
        im = Image.open(self.job["out"])
        self.assertEqual((im.mode, im.size), ("L", (64, 64)))
        self.assertAlmostEqual(im.getpixel((30, 30)), 125, delta=2)

    def test_rotation_is_clockwise(self):
        a = np.zeros((16, 32, 3), np.uint8)
        a[:, :16] = 255                                  # vlevo bila
        Image.fromarray(a).save(self.path("source.jpg"), quality=100)
        im, _, _ = self.w.load(dict(self.job, rotate=90))
        self.assertEqual(im.size, (16, 32))
        self.assertGreater(im.getpixel((8, 4))[0], 200)     # po otoceni doprava je nahore

    def test_tiles_fit_the_free_memory(self):
        self.assertEqual([self.w.tile_size("swinir", mb) for mb in (7000, 4000, 2000, 900)], [256, 192, 128, 96])
        self.assertEqual([self.w.tile_size("scunet", mb) for mb in (7000, 900)], [384, 192])

    def test_free_memory_counts_other_programs(self):
        with mock.patch.object(self.w.subprocess, "run") as run:
            run.return_value.stdout = b"4390\r\n"
            self.assertEqual(self.w.free_memory(7032), 4390)
            run.return_value.stdout = b"[N/A]\r\n"
            self.assertEqual(self.w.free_memory(7032), 7032)
            run.side_effect = FileNotFoundError
            self.assertEqual(self.w.free_memory(7032), 7032)

    def test_lighten_raises_shadows_and_keeps_lights_and_detail(self):
        a = np.full((300, 400, 3), (70, 55, 50), np.uint8)
        a[:, 200:] = 250
        a[::10, :200] -= 20                         # kresba v tmave casti
        out = self.w.lighten(a).astype(int)
        dark = out[5::10, 60:140]
        self.assertGreater(dark[..., 0].mean(), 95)
        self.assertAlmostEqual(dark[..., 0].mean() / dark[..., 2].mean(), 1.4, delta=.05)        # stejny odstin
        self.assertGreater((dark - out[::10, 60:140]).mean(), 20)
        self.assertLessEqual(abs(out[:, 260:] - 250).max(), 4)
        self.assertLess(self.w.lighten(np.full((50, 50, 3), 3, np.uint8)).max(), 12)             # cerna zustane cerna

    def test_revive_stretches_levels_only_as_needed(self):
        ramp = np.repeat(np.linspace(80, 180, 256).astype(np.uint8)[None, :, None], 3, 2).repeat(8, 0)
        out = self.w.revive(ramp)
        self.assertLess(out.min(), 40)
        self.assertGreater(out.max(), 220)
        full = np.repeat(np.arange(256, dtype=np.uint8)[None, :, None], 3, 2).repeat(8, 0)
        self.assertLessEqual(abs(self.w.revive(full).astype(int) - full).max(), 6)
        flat = np.full((8, 8, 3), 120, np.uint8)
        self.assertLessEqual(abs(self.w.revive(flat).astype(int) - 120).max(), 2)


if __name__ == "__main__":
    unittest.main()
