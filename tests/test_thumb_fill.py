"""Doplneni nahledu: poradi, pauzy, co uz je, se nestahuje znovu, a poznavani lidi se o novych nahledech dozvi."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import night                            # noqa: E402
import people_hidden                    # noqa: E402
import people_match                     # noqa: E402
import test_people                      # noqa: E402
import thumb_fill as tf                 # noqa: E402
import work                             # noqa: E402


class FillTest(unittest.TestCase):
    def setUp(self):
        test_people.MatchTest.setUp(self)
        for obj, name, value in ((tf, "FILL", None), (ms, "may_start", lambda asked: True), (night, "NIGHT", None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        test_people.MatchTest.library(self)     # nahled maji 1 az 6; nepojmenovane obliceje jsou na 7, 8 a 10
        self.dev.photo(20, "2020-05-02 10:00:00")
        self.dev.photo(21, "2020-05-03 10:00:00")
        self.dev.face(40, [20], 2, 1)           # potvrzena Bara
        self.dev.face(41, [21], 0, 100)         # odmitnuty oblicej, ten nikdo neposuzuje
        ms.sync()
        self.f = tf.fill(ms)

    def run_all(self):
        got, real = [], ms.fetch_thumb

        def fetch(cid, *a):
            got.append(cid)
            return real(cid, *a)
        with mock.patch.object(ms, "fetch_thumb", fetch):
            for _ in range(50):
                if not self.f.work():
                    return got

    def test_faces_without_a_name_go_first(self):
        s = self.f.status()
        self.assertEqual((s["free"], s["known"], s["on"]), (3, 1, False))
        self.assertEqual(self.run_all(), [])        # bez pokynu nic
        self.f.switch(True)
        got = self.run_all()
        # z kazdeho obliceje napred jedna fotka, pak dalsi, nakonec znami lide; fotky bez obliceju vubec
        self.assertEqual((set(got[:2]) & {7}, set(got[:3]), got[3:]), ({7}, {7, 8, 10}, [20]))
        s = self.f.status()
        self.assertEqual((s["on"], s["free"], s["known"], s["error"]), (False, 0, 0, None))

    def test_pause_keeps_what_is_done(self):
        self.f.switch(True)
        self.f.work()
        self.f.switch(False)
        self.assertEqual(self.run_all(), [])
        self.assertEqual(sum(self.f.count().values()), 3)
        self.f.switch(True)
        self.assertEqual(len(self.run_all()), 3)

    def test_goes_on_after_a_restart(self):
        self.f.switch(True, True)
        again = tf.Fill(ms)
        self.assertEqual((again.on, again.night, again.asked), (True, True, False))

    def test_put_aside_faces_are_not_downloaded(self):
        people_hidden.put(ms, [31, 32], people_hidden.NOBODY)
        self.f.switch(True)
        self.assertEqual(self.run_all(), [20])

    def test_silent_device_gets_a_rest(self):
        self.f.switch(True)
        with mock.patch.object(ms, "get_thumb", side_effect=ms.DeviceDown) as get:
            for _ in range(10):
                self.f.work()
        self.assertEqual((get.call_count, self.f.on, len(self.f.queue)), (tf.STOP_AFTER, True, 4))

    def test_photo_without_a_thumbnail_is_not_asked_again(self):
        self.f.switch(True)
        with mock.patch.object(ms, "fetch_thumb", return_value=(404, {}, b"")) as fetch:
            while self.f.work():
                pass
        self.assertEqual((fetch.call_count, self.f.on, len(self.f.lost)), (4, False, 4))

    def test_full_disk_stops_it(self):
        self.f.switch(True)
        with mock.patch.object(tf, "ROOM", 1 << 80):
            self.assertEqual(self.run_all(), [])
        self.assertEqual((self.f.on, bool(self.f.error)), (False, True))
        self.f.switch(True)
        with mock.patch.object(ms.os, "replace", side_effect=OSError("full")) as r:
            r.side_effect = lambda a, b: (_ for _ in ()).throw(OSError("full")) if b.endswith("_tn.jpg") else os.rename(a, b)
            self.f.work()
        self.assertEqual((self.f.on, bool(self.f.error)), (False, True))

    def test_steps_aside_for_other_work_and_waits_for_the_night(self):
        self.f.switch(True)
        with mock.patch.object(night, "working", return_value=True):
            self.assertFalse(self.f.work())
        self.f.switch(True, True)
        with mock.patch.object(night, "free", return_value=False):
            self.assertFalse(self.f.work())
        self.assertTrue(self.f.work())

    def test_recognition_learns_about_new_thumbnails(self):
        m = people_match.matcher(ms)
        before = m._count()
        self.f.switch(True)
        self.run_all()
        self.assertEqual((before, m._count()), (6, 10))

    def test_work_bar_shows_it(self):
        self.assertEqual(list(work.thumbs(ms)), [])
        self.f.switch(True)
        self.assertFalse(next(work.thumbs(ms))["run"])
        self.f.work()
        j = next(work.thumbs(ms))
        self.assertEqual((j["run"], j["done"], j["total"]), (True, 1, 4))


if __name__ == "__main__":
    unittest.main()
