"""Kopie fotek druheho uzivatele k sobe proti falesnemu zarizeni."""
import hashlib
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import copy_to_me as cm                 # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup as pb                  # noqa: E402
import test_studio                      # noqa: E402
from fake_monument import ME, OTHER     # noqa: E402


class CopyTest(unittest.TestCase):
    setUpDevice, tearDownDevice = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def setUp(self):
        self.setUpDevice()
        self.addCleanup(setattr, pb, "CHUNK", pb.CHUNK)
        pb.CHUNK, cm.COPIER = 1000, None
        self.file(1, location_id=7)
        ms.sync()

    def tearDown(self):
        cm.COPIER = None
        self.tearDownDevice()

    def file(self, cid, size=300, name=None, **kw):
        raw, name = ((b"%d," % cid) * size)[:size], name or "p{}.jpg".format(cid)
        self.dev.files[cid] = raw
        self.dev.photo(cid, "2024-05-01 10:00:00", **dict(dict(user_id=OTHER, filename=name, filesize=size,
                                                               checksum=hashlib.sha1(raw).hexdigest()), **kw))

    def run_all(self):
        m = cm.copier(ms)
        for _ in range(30):
            if not m.work():
                break
        return m

    def copy(self, *ids):
        cm.copier(ms).add(list(ids or (1,)))
        return self.run_all()

    def rows(self, user):
        return [c for c in ms.CAT.tables["content"].values() if c["user_id"] == user and not c.get("deleted_at")]

    def uploads(self):
        return len([c for c in self.dev.calls if c[0] == "UPLOAD"])

    def assertFails(self, m, text):
        self.assertEqual(m.jobs[1]["state"], cm.ERROR)
        self.assertIn(text, m.jobs[1]["error"])

    def test_copy_has_the_same_content_date_and_place_and_the_original_is_untouched(self):
        before = dict(ms.CAT.tables["content"][1])
        m = self.copy()
        self.assertEqual(m.jobs[1]["state"], cm.DONE, m.jobs[1])
        new, = self.rows(ME)
        self.assertEqual(self.dev.files[new["id"]], self.dev.files[1])
        self.assertEqual((ms.shot_time(new), new["location_id"]), (ms.shot_time(before), 7))
        self.assertEqual(ms.CAT.tables["content"][1], before)
        self.assertFalse([c for c in self.dev.calls if c[0] == "DELETE" or c[0] == "PUT" and 1 in c[2]["cids"]])
        self.assertFalse(os.path.exists(m.home(1)))

    def test_large_video_goes_in_parts(self):
        self.file(5, 3500, "v.mp4", type=2, checksum=pb.name_key("v.mp4", 3500))
        ms.sync()
        self.assertEqual(self.copy(5).jobs[5]["state"], cm.DONE)
        self.assertEqual([r["filename"] for r in self.rows(ME)], ["v.mp4"])

    def test_own_photos_and_files_i_already_have_are_left_out(self):
        self.file(2, user_id=ME)
        self.file(3, user_id=ME, checksum=hashlib.sha1(self.dev.files[1]).hexdigest())
        self.file(4, edited=1)
        ms.sync()
        self.assertEqual(cm.plan(ms, [1, 2, 4]), {"copy": 1, "have": 1, "edited": 1, "bytes": 300})
        with self.assertRaises(cm.CopyError):
            cm.copier(ms).add([1, 2])

    def have(self):
        return {i["id"] for i in ms.view_library()["items"] if i.get("have")}

    def test_library_remembers_what_i_already_have(self):
        self.file(2)
        ms.sync()
        self.assertEqual(self.have(), set())
        m = self.copy(1)
        self.assertEqual(self.have(), {1})
        copy = m.jobs[1]["new_id"]
        m.clear()       # seznam hotovych na tom nic nemeni
        self.dev.add("Content", [{"id": copy, "edited": 1, "taken_at": 86400 * 400, "filename": "jiny.jpg"}])
        ms.sync()
        self.assertEqual((self.have(), cm.plan(ms, [1, 2])["have"]), ({1}, 1))
        ms.run_op({"op": "trash", "ids": [copy]})
        self.assertEqual((self.have(), cm.plan(ms, [1, 2])["have"]), (set(), 0))

    def test_same_video_is_recognised_by_either_kind_of_checksum(self):
        self.file(5, 3500, "V.mp4", type=2)                                                 # otisk obsahu
        self.file(6, 3500, "v.mp4", type=2, user_id=ME, checksum=pb.name_key("v.mp4", 3500))  # otisk nazvu
        self.file(7, 3500, "w.mp4", type=2)
        self.file(8, 300, "p1.jpg")         # fotka se stejnym nazvem a velikosti jako moje, ale jiny obsah
        self.file(9, 300, "p1.jpg", user_id=ME)
        ms.sync()
        self.assertEqual(self.have(), {5})

    def test_damaged_copy_is_reported(self):
        store = self.dev.store
        self.dev.store = lambda name, raw, *a, **kw: store(name, raw[:-1] + b"!", *a, **kw)
        self.assertFails(self.copy(), "liší")

    def test_device_that_returns_the_original_instead_of_a_copy(self):
        self.dev.stored[hashlib.sha1(self.dev.files[1]).hexdigest()] = 1
        self.assertFails(self.copy(), "samostatný soubor")

    def test_same_file_in_my_trash(self):
        self.file(3, user_id=ME, deleted_at=5, checksum=hashlib.sha1(self.dev.files[1]).hexdigest())
        self.dev.stored[hashlib.sha1(self.dev.files[1]).hexdigest()] = 3
        ms.sync()
        self.assertFails(self.copy(), "v koši")

    def test_dropped_copy_is_uploaded_again(self):
        self.dev.hold = True
        m = self.copy()
        self.assertEqual(m.jobs[1]["state"], cm.WAITING)
        self.dev.release(drop=True)
        self.dev.hold = False
        m.jobs[1]["next"] = 0
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["drops"], len(self.rows(ME))), (cm.DONE, 1, 1))

    def test_retry_does_not_upload_twice(self):
        write, self.dev.write = self.dev.write, lambda method, *a: 403 if method == "PUT" else write(method, *a)
        photo = self.dev.photo
        self.dev.photo = lambda cid, *a, **kw: photo(cid, *a, **dict(kw, taken_at=0, taken=""))    # nahrano bez data
        m = self.copy()
        self.assertFails(m, "datum")
        self.dev.write = write
        m.retry()
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], self.uploads()), (cm.DONE, 1))

    def test_refused_place_does_not_spoil_the_copy(self):
        """Skutecne zarizeni zapis mista hned po nahrani odmita."""
        write = self.dev.write
        self.dev.write = lambda method, path, body: 400 if method == "PUT" and "location_id" in body else write(method, path, body)
        m = self.copy()
        self.assertEqual((m.jobs[1]["state"], m.status()["noplace"]), (cm.DONE, 1))

    def test_copy_with_coordinates_needs_no_place(self):
        self.file(1, location_id=7, geo_lat=49.6, geo_lon=17.2)
        ms.sync()
        photo = self.dev.photo
        self.dev.photo = lambda cid, *a, **kw: photo(cid, *a, **dict(kw, geo_lat=49.6, geo_lon=17.2))
        m = self.copy()
        self.assertEqual((m.jobs[1]["state"], m.status()["noplace"]), (cm.DONE, 0))
        self.assertFalse([c for c in self.dev.calls if c[0] == "PUT" and "location_id" in c[2]])

    def test_outage_pauses_the_queue_which_survives_a_restart(self):
        m = cm.copier(ms)
        m.add([1])
        self.dev.fail_next = 1000
        m.work()
        self.assertEqual((m.jobs[1]["state"], m.status()["resting"], self.uploads()), (cm.QUEUED, True, 0))
        self.dev.fail_next, cm.COPIER = 0, None
        self.assertEqual(self.run_all().jobs[1]["state"], cm.DONE)

    def test_queue_waits_for_a_recovered_device(self):
        clock, health = test_studio.health_clock(self)
        self.file(2)
        ms.sync()
        m = cm.copier(ms)
        m.add([1])
        self.assertFalse(m.status()["settling"])        # co clovek prave zadal, zacne hned
        cm.COPIER = None                                # nove spusteni Studia
        m = cm.copier(ms)
        self.assertFalse(m.work())
        self.assertTrue(m.status()["settling"])
        m.add([2])                                      # nova fotka nespusti i tu starou
        self.assertTrue(m.work())
        self.assertEqual((m.jobs[1]["state"], m.jobs[2]["state"] == cm.QUEUED), (cm.QUEUED, False))
        health.note(False)
        clock[0] += 300
        health.note(True)
        self.assertFalse(m.work())                      # po vypadku pocka i to, co clovek zadal
        clock[0] += 601
        self.assertFalse(m.status()["settling"])
        self.assertTrue(m.work())


if __name__ == "__main__":
    unittest.main()
