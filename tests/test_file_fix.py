"""Opravy zapsane do souboru fotky a vymena za puvodni, proti falesnemu zarizeni."""
import base64
import gzip
import hashlib
import io
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import copy_to_me as cm                 # noqa: E402
import exif_write                       # noqa: E402
import file_fix as ff                   # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup as pb                  # noqa: E402
import photo_dates as pd                # noqa: E402
import test_studio                      # noqa: E402
from fake_monument import OTHER         # noqa: E402
from test_dates import PLAIN, at        # noqa: E402

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None

WHEN = at("2018-07-14 15:20:01")


class FileFixTest(unittest.TestCase):
    setUpDevice, tearDownDevice = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def setUp(self):
        self.setUpDevice()
        self.addCleanup(setattr, pd, "FILE", pd.FILE)
        self.addCleanup(setattr, pd, "STATE", None)
        self.addCleanup(setattr, ff, "FIXER", None)
        pd.FILE, pd.STATE, ff.FIXER = os.path.join(ms.CACHE_DIR, "dates.json"), None, None
        self.addCleanup(setattr, ms, "BACKUP", ms.BACKUP)
        self.addCleanup(setattr, ms, "BACKUP_FILE", ms.BACKUP_FILE)
        ms.BACKUP, ms.BACKUP_FILE = None, os.path.join(ms.CACHE_DIR, "backup.json")
        self.file(1)
        self.file(2, PLAIN + b"2")
        ms.sync()

    def tearDown(self):
        self.tearDownDevice()

    def file(self, cid, raw=PLAIN, name=None, **kw):
        self.dev.files[cid] = raw
        self.dev.photo(cid, "2018-07-14 15:20:01", **dict(dict(filename=name or "p{}.jpg".format(cid), filesize=len(raw), taken_at=WHEN,
                                                               checksum=hashlib.sha1(raw).hexdigest()), **kw))

    def fixed(self, *ids, pos=None):
        """Jako po opraveni na strance Oprava data."""
        for i in ids:
            pd.state()["fixed"][i] = {"old": {"s": None, "at": 0, "loc": 0}, "s": WHEN, "at": 1, "pos": pos, "loc": 0,
                                      "refs": [], "sum": ms.CAT.tables["content"][i]["checksum"]}

    def turned(self, cid, ops):
        head = base64.b64encode(gzip.compress(json.dumps({"operations": ops}).encode())).decode()
        real = ms.get_original
        self.addCleanup(setattr, ms, "get_original", real)
        ms.get_original = lambda i, *a: ({"x-monument-edits": head}, b"") if i == cid else real(i, *a)
        self.dev.add("Content", [{"id": cid, "edited": 1}])
        ms.sync()

    def run_all(self):
        m = ff.fixer(ms)
        for _ in range(30):
            if not m.work():
                break
        return m

    def write(self, *ids):
        ff.fixer(ms).add(list(ids))
        return self.run_all()

    def confirm(self, *ids, **kw):
        ff.fixer(ms).confirm(list(ids), **kw)
        return self.run_all()

    def row(self, cid):
        return ms.CAT.tables["content"][cid]

    def trashed(self):
        return [c[2] for c in self.dev.calls if c[:2] == ("DELETE", "content")]

    def todo(self):
        return [c["id"] for c in ff.fixer(ms).status()["todo"]]

    def test_offers_only_own_photos_with_a_fix(self):
        self.file(3, user_id=OTHER)
        self.file(4, name="p4.heic")
        self.file(5, deleted_at=5)
        ms.sync()
        self.fixed(1, 3, 4, 5)
        self.assertEqual(self.todo(), [1])
        with self.assertRaises(ff.FixError):
            ff.fixer(ms).add([2, 3, 4, 5])

    def test_original_goes_to_trash_only_after_confirmation(self):
        self.fixed(1, pos=(49.5, 17.25))
        ms.run_op({"op": "fav_add", "ids": [1]})
        ms.run_op({"op": "album_create", "name": "A", "ids": [1]})
        m = self.write(1)
        job = m.jobs[1]
        self.assertEqual((job["state"], job["lost"]), (ff.REVIEW, []), job)
        self.assertEqual((self.trashed(), self.todo()), ([], []))
        new = self.dev.files[job["new_id"]]
        self.assertEqual(pb._exif_date(new), "2018:07:14 15:20:01")
        self.assertEqual(exif_write.picture(new), exif_write.picture(PLAIN))
        self.assertEqual(self.dev.files[1], PLAIN)
        row = self.row(job["new_id"])
        self.assertEqual((row["filename"], ms.shot_time(row)), ("p1_exif.jpg", WHEN))
        self.assertEqual([len(x) if isinstance(x, set) else x for x in m.dev.links(job["new_id"])[::2]], [1, True])
        self.assertFalse(m.work())
        self.confirm(1)
        self.assertEqual((job["state"], self.trashed()), (ff.DONE, [[1]]))
        self.assertTrue(self.row(1)["deleted_at"])
        self.assertFalse(self.row(job["new_id"]).get("deleted_at"))
        self.assertIn(hashlib.sha1(PLAIN).hexdigest(), ms.get_backup().seen)

    def test_missing_people_need_a_separate_yes(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1)
        m = self.write(1)
        self.assertEqual(m.jobs[1]["lost"], ["people"])
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (ff.REVIEW, []))
        self.confirm(1, accepted=True)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (ff.DONE, [[1]]))

    def test_people_recognised_later_are_enough(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1)
        m = self.write(1)
        self.dev.face(10, [m.jobs[1]["new_id"]], 7, 1)
        self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], ff.DONE)

    def test_keeping_the_original_trashes_only_the_new_one(self):
        self.fixed(1)
        m = self.write(1)
        new = m.jobs[1]["new_id"]
        m.undo([1])
        self.assertEqual((self.trashed(), m.jobs, self.todo()), ([[new]], {}, [1]))

    def test_original_changed_before_confirmation(self):
        self.fixed(1)
        m = self.write(1)
        self.dev.add("Content", [{"id": 1, "taken_at": WHEN + 5, "taken": "2018-07-14 15:20:06"}])
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, []))
        self.assertIn("mezitím změnila", m.jobs[1]["error"])

    def test_new_version_lost_before_confirmation(self):
        self.fixed(1)
        m = self.write(1)
        ms.run_op({"op": "trash", "ids": [m.jobs[1]["new_id"]]})
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, [[m.jobs[1]["new_id"]]]))

    def test_refused_trash_asks_again(self):
        self.fixed(1)
        m = self.write(1)
        real, self.dev.write = self.dev.write, lambda method, path, body: 403 if method == "DELETE" else real(method, path, body)
        self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], cm.ERROR)
        self.dev.write = real
        m.retry()
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], bool(self.row(1)["deleted_at"])), (ff.REVIEW, False))

    def test_damaged_upload_never_replaces_the_original(self):
        self.fixed(1)
        store = self.dev.store
        self.dev.store = lambda name, raw, *a, **kw: store(name, raw[:-1] + b"!", *a, **kw)
        m = self.write(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, []))
        with self.assertRaises(ff.FixError):
            m.confirm([1])

    def test_new_version_deleted_before_confirmation(self):
        self.fixed(1)
        m = self.write(1)
        new = m.jobs[1]["new_id"]
        self.dev.gone.add(new)
        self.dev.add("Content", [{"id": new}], 20)
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, []))

    def test_queue_stops_after_two_deleted_versions(self):
        for i in range(3, 7):
            self.file(i, PLAIN + bytes([i]))
        ms.sync()
        self.fixed(1, 2, 3, 4, 5, 6)
        release = self.dev.release
        self.dev.release = lambda drop=False: release(drop=True)
        m = self.write(1, 2, 3, 4, 5, 6)
        self.assertEqual([j["state"] for j in m.jobs.values()], [cm.ERROR] * 2)
        self.assertEqual((m.status()["halted"], len([c for c in self.dev.calls if c[0] == "UPLOAD"]), self.trashed()), (4, 2, []))
        self.assertEqual(len(self.todo()), 6)
        self.dev.release = release
        m.retry()
        self.run_all()
        self.assertEqual(({j["state"] for j in m.jobs.values()}, m.status()["halted"]), ({ff.REVIEW}, 0))

    def test_survives_a_restart(self):
        self.fixed(1)
        self.write(1)
        ff.FIXER = None
        m = self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], ff.DONE)

    def test_rotation_alone_keeps_the_date_in_the_file(self):
        self.turned(2, [{"type": "orientation", "options": {"rotation": 90}}])
        m = self.write(2)
        self.assertEqual((m.jobs[2]["state"], m.jobs[2]["turn"], m.jobs[2]["when"]), (ff.REVIEW, 90, None), m.jobs[2])
        self.assertIsNone(pb._exif_date(self.dev.files[m.jobs[2]["new_id"]]))

    def test_other_edits_are_refused(self):
        self.turned(2, [{"type": "transform", "options": {}}])
        self.assertIn("v mobilu", self.write(2).jobs[2]["error"])
        self.assertFalse([c for c in self.dev.calls if c[0] == "UPLOAD"])

    def test_http(self):
        self.assertIn("fileFixPage", ff.get(ms, "/file_fix.js", {})[1])
        self.assertIsNone(ff.get(ms, "/api/jine", {}))
        self.assertIsNone(ff.post(ms, "/api/jine", {}))
        self.fixed(1)
        self.assertEqual(ff.post(ms, "/api/filefix", {"do": "add", "ids": [1]})["n"]["queued"], 1)
        with self.assertRaises(ff.FixError):
            ff.post(ms, "/api/filefix", {"do": "smazat"})


@unittest.skipUnless(Image, "Pillow neni nainstalovany")
class OrientationTest(unittest.TestCase):
    def test_every_orientation_and_turn(self):
        """Prohlizec, ktery EXIF respektuje, musi videt totez co puvodni fotka otocena po smeru hodin."""
        pic = Image.new("RGB", (32, 16), "blue")
        pic.paste("red", (0, 0, 16, 8))
        for first in [None] + list(range(1, 9)):
            exif = Image.Exif()
            exif[0x010F] = "Vyrobce"
            if first:
                exif[0x0112] = first
            buf = io.BytesIO()
            pic.save(buf, "JPEG", exif=exif, quality=100, subsampling=0)
            seen = ImageOps.exif_transpose(Image.open(io.BytesIO(buf.getvalue())))
            for turn in (90, 180, 270):
                out = ImageOps.exif_transpose(Image.open(io.BytesIO(exif_write.stamp(buf.getvalue(), None, None, turn))))
                self.assertEqual((out.size, out.tobytes()), ((want := seen.rotate(-turn, expand=True)).size, want.tobytes()), (first, turn))

    def test_time_zone_stays_when_the_date_does(self):
        exif = Image.Exif()
        exif.get_ifd(0x8769).update({0x9003: "2000:01:01 00:00:00", 0x9011: "+05:00"})
        buf = io.BytesIO()
        Image.new("RGB", (8, 8)).save(buf, "JPEG", exif=exif)
        sub = Image.open(io.BytesIO(exif_write.stamp(buf.getvalue(), None, None, 90))).getexif().get_ifd(0x8769)
        self.assertEqual((sub[0x9003], sub[0x9011]), ("2000:01:01 00:00:00", "+05:00"))


if __name__ == "__main__":
    unittest.main()
