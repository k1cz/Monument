"""Presun mezi uzivateli proti falesnemu zarizeni."""
import hashlib
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import move_photos as mp                # noqa: E402
import pc_backup as pb                  # noqa: E402
import test_studio                      # noqa: E402
from fake_monument import ME, OTHER     # noqa: E402


class MoveTest(unittest.TestCase):
    setUpDevice, tearDownDevice = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def setUp(self):
        self.setUpDevice()
        self.addCleanup(setattr, ms, "CONFIG_FILE", ms.CONFIG_FILE)
        ms.CONFIG_FILE = os.path.join(self.tmp.name, "config.json")
        self.addCleanup(ms.CONFIG.pop, "others", None)
        self.addCleanup(setattr, pb, "CHUNK", pb.CHUNK)
        pb.CHUNK, mp.MOVER = 1000, None
        self.dev.logins["2"] = (OTHER, "key2")
        self.dev.add("Client", [{"id": 2, "user_id": OTHER, "type": 1}])
        self.file(1)
        ms.sync()

    def tearDown(self):
        mp.MOVER = None
        self.tearDownDevice()

    def file(self, cid, size=300, name=None, **kw):
        raw = (b"%d," % cid) * size
        raw, name = raw[:size], name or "p{}.jpg".format(cid)
        self.dev.files[cid] = raw
        self.dev.photo(cid, "2024-05-01 10:00:00", **dict(dict(filename=name, filesize=size,
                                                               checksum=hashlib.sha1(raw).hexdigest()), **kw))

    def login(self):
        mp.add_account(ms, "2", "key2")

    def run_all(self):
        m = mp.mover(ms)
        for _ in range(30):
            if not m.work():
                break
        return m

    def move(self, *ids, to=OTHER):
        mp.mover(ms).add(list(ids or (1,)), to)
        return self.run_all()

    def rows(self, user):
        return [c for c in ms.CAT.tables["content"].values() if c["user_id"] == user and not c.get("deleted_at")]

    def deletes(self):
        return [c for c in self.dev.calls if c[0] == "DELETE"]

    def assertStays(self, m, text):
        self.assertEqual(m.jobs[1]["state"], mp.ERROR)
        self.assertIn(text, m.jobs[1]["error"])
        self.assertIsNone(ms.CAT.tables["content"][1].get("deleted_at"))
        self.assertEqual(self.deletes(), [])

    def test_sign_in_is_checked_and_never_sent_to_the_browser(self):
        for clid, auth in (("2", "bad"), ("1", "x"), ("9", "x"), ("", ""), ("2", "a\nb")):
            with self.assertRaises(mp.MoveError):
                mp.add_account(ms, clid, auth)
        self.assertNotIn("others", ms.CONFIG)
        self.login()
        with open(ms.CONFIG_FILE) as f:
            self.assertEqual(json.load(f)["others"], {str(OTHER): {"clid": "2", "auth": "key2"}})
        self.assertNotIn("key2", json.dumps(mp.post(ms, "/api/move", {"do": "retry"})))
        mp.remove_account(ms, OTHER)
        self.assertEqual(set(mp.accounts(ms)), {ME})

    def test_photo_changes_owner_with_date_and_place(self):
        self.file(1, location_id=7)
        ms.sync()
        self.login()
        m = self.move()
        self.assertEqual(m.jobs[1]["state"], mp.DONE, m.jobs[1])
        new = self.rows(OTHER)[0]
        self.assertEqual((self.rows(ME), self.dev.files[new["id"]]), ([], self.dev.files[1]))
        self.assertEqual((ms.shot_time(new), new["location_id"]), (ms.shot_time(ms.CAT.tables["content"][1]), 7))
        self.assertTrue(ms.CAT.tables["content"][1]["deleted_at"])
        self.assertFalse(os.path.exists(m.home(1)))

    def test_large_video_goes_in_parts_and_back_to_me(self):
        key = pb.name_key("v.mp4", 3500)
        self.file(5, 3500, "v.mp4", type=2, user_id=OTHER, checksum=key)
        ms.sync()
        self.login()
        self.move(5, to=ME)
        self.assertEqual(sorted(r["filename"] for r in self.rows(ME)), ["p1.jpg", "v.mp4"])
        self.assertEqual(self.rows(OTHER), [])

    def test_without_their_sign_in_only_a_copy_for_me(self):
        self.file(5, user_id=OTHER)
        ms.sync()
        with self.assertRaises(mp.MoveError):
            mp.mover(ms).add([1], OTHER)
        m = self.move(5, to=ME)
        self.assertEqual((m.jobs[5]["state"], m.status()["kept"], self.deletes()), (mp.DONE, 1, []))
        self.assertEqual((len(self.rows(ME)), len(self.rows(OTHER))), (2, 1))

    def test_damaged_copy_keeps_the_original(self):
        self.login()
        store = self.dev.store
        self.dev.store = lambda name, raw, *a, **kw: store(name, raw[:-1] + b"!", *a, **kw)
        self.assertStays(self.move(), "liší")

    def test_device_that_allows_one_copy_only_keeps_the_original(self):
        self.login()
        self.dev.shared_store = True
        self.dev.stored[hashlib.sha1(self.dev.files[1]).hexdigest()] = 1
        self.assertStays(self.move(), "samostatný soubor")

    def test_file_the_new_owner_already_has_is_not_uploaded(self):
        for damaged in (True, False):
            with self.subTest(damaged=damaged):
                self.file(5, user_id=OTHER, checksum=hashlib.sha1(self.dev.files[1]).hexdigest())
                self.dev.files[5] = b"z" * 300 if damaged else self.dev.files[1]
                ms.sync()
                self.login()
                m = self.move()
                self.assertFalse([c for c in self.dev.calls if c[0] == "UPLOAD"])
                if damaged:
                    self.assertStays(m, "liší")
                else:
                    self.assertEqual(m.jobs[1]["state"], mp.DONE)

    def test_original_waits_until_the_device_stores_the_copy(self):
        self.login()
        self.dev.hold = True
        m = self.move()
        self.assertEqual((m.jobs[1]["state"], self.deletes()), (mp.WAITING, []))
        self.dev.release(drop=True)     # zarizeni kopii zahodi, nahraje se znovu
        self.dev.hold = False
        m.jobs[1]["next"] = 0
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["drops"], len(self.rows(OTHER))), (mp.DONE, 1, 1))

    def test_refused_trash_is_reported_and_retry_only_finishes(self):
        self.login()
        write, self.dev.write = self.dev.write, lambda method, *a: 403 if method == "DELETE" else write(method, *a)
        m = self.move()
        self.assertIn("u obou", m.jobs[1]["error"])
        self.dev.write = write
        m.retry()
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], len([c for c in self.dev.calls if c[0] == "UPLOAD"])), (mp.DONE, 1))

    def test_outage_right_after_the_trash_still_ends_as_done(self):
        self.login()
        write = self.dev.write

        def last(method, *a):
            code = write(method, *a)
            if method == "DELETE":
                self.dev.fail_next = 1000
            return code
        self.dev.write = last
        m = self.move()
        self.assertEqual(m.jobs[1]["state"], mp.QUEUED)
        self.dev.fail_next, m.resting = 0, 0
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], len(self.deletes())), (mp.DONE, 1))

    def test_edited_photo_is_left_out(self):
        self.file(2, edited=1)
        ms.sync()
        self.login()
        to = next(u for u in mp.plan(ms, [1, 2])["to"] if u["id"] == OTHER)
        self.assertEqual((to["move"], to["edited"]), (1, 1))
        with self.assertRaises(mp.MoveError):
            mp.mover(ms).add([2], OTHER)

    def test_outage_pauses_the_queue_and_changes_nothing(self):
        self.login()
        mp.mover(ms).add([1], OTHER)
        self.dev.fail_next = 1000
        m = mp.mover(ms)
        m.work()
        self.assertEqual((m.jobs[1]["state"], m.status()["resting"], self.deletes()), (mp.QUEUED, True, []))
        self.dev.fail_next = 0
        m.resting = 0
        self.run_all()
        self.assertEqual(m.jobs[1]["state"], mp.DONE)

    def test_queue_survives_restart(self):
        self.login()
        mp.mover(ms).add([1], OTHER)
        mp.MOVER = None
        self.assertEqual(self.run_all().jobs[1]["state"], mp.DONE)


if __name__ == "__main__":
    unittest.main()
