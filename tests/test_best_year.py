"""Nejlepsi fotky roku: navrh, zmeny vyberu a co se nesmi stat.  python -m unittest discover tests"""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import best_year as by                  # noqa: E402
import highlights as hl                 # noqa: E402
import monument_studio as ms            # noqa: E402
import test_studio                      # noqa: E402

DAY = 86400
Y2026 = 1767225600      # 1. 1. 2026


def look(bits=0, sharp=0.5):
    return ["{:032x}".format(bits), "808080", 1.5, 40, sharp]


class ChooseTest(unittest.TestCase):
    def test_every_month_is_there_even_when_one_trip_has_most_photos(self):
        shots = [hl.Shot(n, Y2026 + 190 * DAY + 300 * n) for n in range(2000)]
        shots += [hl.Shot(5000 + 10 * m + n, Y2026 + (31 * m + n) * DAY) for m in range(12) for n in range(4)]
        got = by.choose(shots, 60)
        months = {hl.time.gmtime(k.s).tm_mon for k in shots if k.id in got}
        self.assertEqual((len(got), months), (60, set(range(1, 13))))
        self.assertEqual(got, by.choose(shots, 60))

    def test_people_and_trips_take_turns(self):
        shots = [hl.Shot(n, Y2026 + n * DAY // 2, known=1, faces=1) for n in range(600)]
        people = {n: [1] if n % 10 else [2] for n in range(600)}        # druhy clovek je na kazde desate
        got = by.choose(shots, 40, people=people)
        self.assertGreater(sum(people[i] == [2] for i in got), 6)
        trips = {n: 7 for n in range(300, 303)}
        self.assertTrue(set(trips) & set(by.choose(shots, 40, trips=trips)))

    def test_no_twins_blurry_or_closed_eyes_and_few_videos(self):
        burst = [hl.Shot(n, Y2026 + n, look=look(n)) for n in range(5)]
        self.assertEqual(by.choose(burst, 10, worse={0, 1, 2, 4}), [3])
        blurry = [hl.Shot(1, Y2026, look=look(sharp=0.01)), hl.Shot(2, Y2026 + DAY, look=look(sharp=0.01), fav=True)]
        self.assertEqual(by.choose(blurry, 10), [2])                    # oblibenou vybral clovek
        mixed = [hl.Shot(n, Y2026 + n * DAY, video=n % 2 == 0, dur=20) for n in range(300)]
        self.assertEqual(sum(i % 2 == 0 for i in by.choose(mixed, 40)), 6)
        self.assertFalse(any(i % 2 == 0 for i in by.choose(mixed, 40, videos=False)))

    def test_chosen_ones_stay_and_are_not_repeated(self):
        shots = [hl.Shot(n, Y2026 + n * DAY, fav=n < 20) for n in range(100)]
        got = by.choose(shots, 10, fixed=[shots[90], shots[91]])
        self.assertTrue({90, 91} <= set(got))
        self.assertEqual((len(got), len(set(got))), (10, 10))
        self.assertEqual(by.choose([], 10, fixed=[shots[3]]), [3])


class ServerTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        for name, value in (("FILE", os.path.join(self.tmp.name, "best.json")),):
            p = mock.patch.object(by, name, value)
            p.start()
            self.addCleanup(p.stop)
        for p in (mock.patch.object(by.photo_kinds.ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai")),
                  mock.patch.object(ms, "LOOKS", {}), mock.patch.object(ms, "NO_LOOKS", {})):
            p.start()
            self.addCleanup(p.stop)
        for n in range(1, 41):
            self.dev.photo(n, "2026-{:02}-{:02} 10:00:00".format(1 + n % 12, 1 + n % 28), filename="a{}.jpg".format(n), width=4000, height=3000)
        self.dev.photo(50, "2025-12-31 23:59:00", filename="b.jpg")
        self.dev.photo(51, "2026-05-05 12:00:00", filename="IMG-20260505-WA0001.jpg")
        self.dev.photo(52, "2026-05-06 12:00:00", filename="Screenshot_1.png")
        self.dev.photo(53, "2026-05-07 12:00:00", filename="IMG_20190507_120000.jpg")       # datum kopirovani, ne foceni
        self.dev.photo(54, "2026-05-08 12:00:00", filename="cizi.jpg", user_id=test_studio.OTHER)
        ms.sync()
        self.dev.calls.clear()

    def ask(self, **p):
        return by.post(ms, "/api/best", dict({"year": 2026}, **p))

    def test_proposal_leaves_out_what_does_not_belong(self):
        d = self.ask()
        self.assertEqual((sorted(d["ids"]), d["of"], d["edited"]), (list(range(1, 41)), 40, False))
        self.assertEqual(sorted(d["check"]), list(range(1, 41)))
        self.assertIn(54, self.ask(do="set", others=True)["ids"])
        self.assertEqual(self.ask(year=2025)["ids"], [50])
        self.assertEqual(self.ask(year=2000)["ids"], [])
        self.assertEqual(self.dev.calls, [])        # do zarizeni se nic nezapsalo

    def test_changes_last_and_nothing_removed_comes_back(self):
        seen = self.ask(do="set", count=10)["ids"]
        d = self.ask(do="remove", ids=seen[:2], seen=seen)
        self.assertEqual((d["ids"], d["edited"], d["check"]), (seen[2:], True, []))
        d = self.ask(do="swap", ids=[seen[2]])
        self.assertEqual((len(d["ids"]), d["fresh"]), (8, 1))
        d = self.ask(do="set")                      # doplnit
        self.assertEqual((len(d["ids"]), set(d["ids"]) & set(seen[:3])), (10, set()))
        self.assertTrue(set(seen[3:]) <= set(d["ids"]))
        d = self.ask(do="set", count=40)
        self.assertEqual(len(d["ids"]), 37)
        self.assertEqual(self.ask(do="reset")["edited"], False)
        self.assertEqual(len(self.ask(do="set", count=10)["ids"]), 10)

    def test_added_by_hand_survives_and_goes_to_its_year(self):
        seen = self.ask(do="set", count=5)["ids"]
        r = by.post(ms, "/api/best_add", {"ids": [50, 51, 52, 54]})
        self.assertEqual(r, {"added": {2025: 0, 2026: 3}, "nodate": 0})
        self.assertEqual(set(self.ask()["ids"]), set(seen) | {51, 52, 54})
        self.assertEqual(set(self.ask(do="set", count=3)["ids"]), {51, 52, 54})
        by.replace(ms, 51, 7)                       # opravena fotka dostala nove cislo
        self.assertEqual(set(self.ask()["ids"]), {7, 52, 54})

    def test_deleted_photo_disappears_and_returns(self):
        seen = self.ask(do="set", count=5)["ids"]
        gone = self.ask(do="remove", ids=seen[:1], seen=seen)["ids"][0]
        ms.run_op({"op": "trash", "ids": [gone]})
        self.assertNotIn(gone, self.ask()["ids"])
        ms.run_op({"op": "recover", "ids": [gone]})
        self.assertIn(gone, self.ask()["ids"])

    def test_whole_selection_goes_to_the_film(self):
        ids = self.ask(do="set", count=30)["ids"]
        p = ms.film_plan({"ids": ids, "exact": True, "seconds": 0, "skip": ids[:1]})
        self.assertEqual(([k["id"] for k in p["picks"]], p["check"]), (ids[1:], []))
        self.assertLess(len(ms.film_plan({"ids": ids, "exact": True, "seconds": 30})["picks"]), 15)

    def test_bad_input_and_damaged_file(self):
        for p in ({"year": "x"}, {"do": "neco"}, {"do": "set", "count": 0}, {"do": "set", "count": "9"}, {"do": "remove", "ids": []},
                  {"do": "remove", "ids": ["1"]}):
            with self.assertRaises(ValueError):
                self.ask(**p)
        self.assertFalse(os.path.exists(by.FILE))
        for text in ("{", json.dumps([1])):
            with open(by.FILE, "w") as f:
                f.write(text)
            with self.assertRaisesRegex(ValueError, "poškozený"):
                self.ask(do="set", count=5)
            with open(by.FILE) as f:
                self.assertEqual(f.read(), text)


if __name__ == "__main__":
    unittest.main()
