"""Serie bez data: ktere fotky patri k sobe a jaky cas se jim navrhne."""
import json
import math
import os
import random
import struct
import sys
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import date_finder as df                # noqa: E402
import date_period as dp                # noqa: E402
import monument_studio as ms            # noqa: E402
import phone_link as pl                 # noqa: E402
import photo_dates as pd                # noqa: E402
import test_dates                       # noqa: E402
from test_dates import at, look         # noqa: E402


class FinderTest(unittest.TestCase):
    writes = test_dates.DatesTest.writes

    def setUp(self):
        test_dates.DatesTest.setUp(self)
        df.VIEW["key"] = df.FOUND["key"] = None
        self.rnd = random.Random(5)
        self.vectors = {}

    def scene(self):
        return [self.rnd.gauss(0, 1) for _ in range(64)]

    def seen(self, cid, scene, noise=0.2):
        """Vektor fotky, na ktere je tahle scena"""
        v = [x + noise * self.rnd.gauss(0, 1) for x in scene]
        size = math.sqrt(sum(x * x for x in v))
        self.vectors[cid] = struct.pack("64e", *[x / size for x in v])

    def index(self):
        ms.sync()
        db = ai_search.open_index(pd.ai_file(ms))
        db.executemany("INSERT INTO vec(cid,kind,t,v) VALUES(?,'look',-1,?)", self.vectors.items())
        db.commit()
        db.close()

    def olympus(self, first, numbers, **kw):
        for k, n in enumerate(numbers):
            self.dev.photo(first + k, filename="P10100{:02}.JPG".format(n), camera_id=1, **kw)

    def concert(self):
        """Jako skutecny koncert: 40 fotek bez casu, jiny fotak fotil od 20:10 pres pulnoc a kazda desata scena je spolecna."""
        self.olympus(5000, range(10, 50))
        start = at("2005-11-18 20:10:00")
        for k in range(30):
            when = start + k * 1000
            self.dev.photo(4900 + k, ms.time.strftime("%Y-%m-%d %H:%M:%S", ms.time.gmtime(when)), taken_at=when,
                           filename="CIMG{:04}.JPG".format(k), camera_id=2)
            self.seen(4900 + k, self.scene())
        self.shared = {}
        for n, k in ((2, 1), (10, 6), (20, 15), (33, 26)):
            scene = self.scene()
            self.seen(5000 + n, scene)
            self.seen(4900 + k, scene)
            self.shared[5000 + n] = start + k * 1000
        for n in range(40):
            if 5000 + n not in self.vectors:
                self.seen(5000 + n, self.scene())

    def test_series_are_split_by_numbers_and_upload(self):
        self.olympus(100, [1, 2, 3, 5, 40, 41, 42])         # dira v cislech
        self.olympus(9000, [6, 7, 8])                       # jindy nahrane
        self.olympus(20000, [1, 2])                         # malo
        self.dev.photo(30000, filename="IMG_20200101_101010.jpg")
        ms.sync()
        self.assertEqual([g["ids"] for g in df.groups(ms)], [[100, 101, 102, 103], [104, 105, 106], [9000, 9001, 9002]])

    def test_two_events_with_the_same_numbers(self):
        """Smazana karta: pocitadlo zacalo znovu, stejna cisla jsou jine fotky."""
        self.olympus(100, [1, 2, 3])
        self.olympus(103, [1, 2, 3, 4])
        ms.sync()
        ms.LOOKS.update({i: look(self.rnd.getrandbits(128)) for i in range(100, 107)})
        self.assertEqual([g["ids"] for g in df.groups(ms)], [[103, 104, 105, 106], [100, 101, 102]])

    def test_second_copy_belongs_to_the_series(self):
        self.olympus(100, range(1, 9))
        self.olympus(5000, range(2, 8))
        self.olympus(9000, range(1, 9))                     # stejne nazvy, jine obrazky
        ms.sync()
        ms.LOOKS.update({100 + n: look(self.rnd.getrandbits(128)) for n in range(8)})
        ms.LOOKS.update({5000 + n: ms.LOOKS[101 + n] for n in range(6)})
        ms.LOOKS.update({9000 + n: look(self.rnd.getrandbits(128)) for n in range(8)})
        found = df.groups(ms)
        self.assertEqual([(g["key"], g["count"], len(g["ids"])) for g in found], [(100, 8, 14), (9000, 8, 8)])
        self.assertEqual(found[0]["ids"][:5], [100, 101, 5000, 102, 5001])

    def test_concert_gets_times_from_the_other_camera(self):
        self.concert()
        for k in range(20):                                 # jina akce, kam vedou sousedni cisla souboru
            self.dev.photo(200 + k, "2004-05-08 14:{:02}:00".format(k), filename="P10100{}.JPG".format(50 + k), camera_id=1)
            self.seen(200 + k, self.scene())
        self.index()
        g, = df.groups(ms)
        r = df.propose(ms, g["key"])
        self.assertEqual({p["id"]: p["s"] for p in r["pins"]}, self.shared)
        self.assertTrue(r["sure"])
        self.assertEqual(self.writes(), [])

    def test_phone_sets_a_series(self):
        self.concert()
        self.index()
        link = types.SimpleNamespace(app=ms, serial=lambda: "S1")
        ask = lambda do, **p: pl._series(link, dict(p, do=do, device="S1"))
        g, = ask("list")["series"]
        self.assertEqual((g["key"], g["clock"], g["why"]), (5000, False, "none"))
        r = ask("look", key=5000)
        self.assertEqual(({i: s for i, s in r["pins"]}, r["sure"], r["period"]), (self.shared, True, None))
        self.assertEqual(ask("look", key=1), {"failed": "changed"})
        ids = g["ids"]
        self.assertEqual(ask("keep", ids=ids), {})
        self.assertEqual(ask("list")["series"], [])
        ask("back", ids=ids)
        self.assertEqual(len(ask("list")["series"]), 1)
        self.assertEqual(self.writes(), [])
        items = [{"id": i, "s": at("2005-11-18 20:00:00") + 60 * n} for n, i in enumerate(ids)]
        with mock.patch.object(ms.WATCH, "holds", lambda: True):
            self.assertEqual(ask("set", items=items), {"failed": "down"})
        self.assertEqual(ask("set", items=[dict(items[0], s=5)]), {"failed": "refused"})
        self.assertEqual(self.writes(), [])
        self.assertEqual(ask("set", items=items), {"left": 0})
        self.assertEqual(ms.shot_time(ms.CAT.tables["content"][ids[3]]), items[3]["s"])
        self.assertEqual(ask("list")["series"], [])
        self.assertRaises(pl.LinkError, ask, "neco")

    def test_match_against_the_order_is_dropped(self):
        self.concert()
        scene = self.scene()                                # fotka z konce serie vypada jako zacatek vecera
        self.seen(5038, scene)
        self.seen(4903, scene)
        self.index()
        self.assertEqual({p["id"]: p["s"] for p in df.propose(ms, 5000)["pins"]}, self.shared)

    def test_no_match_means_no_time(self):
        self.olympus(5000, range(1, 11))
        for k in range(10):
            self.dev.photo(4980 + k, "2005-11-18 20:{:02}:00".format(k), filename="CIMG{}.JPG".format(k))
        for i in [*range(5000, 5010), *range(4980, 4990)]:
            self.seen(i, self.scene())
        self.index()
        r = df.propose(ms, 5000)
        self.assertEqual((r["pins"], r["sure"], r["day"]), ([], False, None))

    def test_look_alikes_in_random_order_give_no_time(self):
        """Porad totez podium: kazda fotka se nektere podoba, ale poradi nesedi."""
        self.olympus(5000, range(1, 41))
        start, scenes = at("2005-11-18 20:00:00"), [self.scene() for _ in range(40)]
        for k in range(40):
            self.dev.photo(4900 + k, taken_at=start + 600 * k, filename="CIMG{}.JPG".format(k), camera_id=2)
            self.seen(4900 + k, scenes[k])
            self.seen(5000 + k, scenes[39 - k if k % 2 else k * 7 % 40])
        self.index()
        self.assertEqual(df.propose(ms, 5000)["pins"], [])

    def test_camera_without_a_clock(self):
        """Vsechny fotky maji tentyz cas, poradi proto urci cisla souboru."""
        self.olympus(100, range(1, 7), taken="2003-01-01 00:00:00")
        ms.sync()
        g, = df.groups(ms)
        self.assertEqual((g["clock"], g["why"], g["ids"]), (False, "reset", list(range(100, 106))))

    def test_olympus_name_has_the_day(self):
        for k in range(4):
            self.dev.photo(100 + k, filename="P91300{}.JPG".format(32 + k))
            self.dev.photo(200 + k, "2006-09-21 11:0{}:00".format(k), filename="a{}.jpg".format(k))
            self.dev.photo(300 + k, "2007-09-13 16:0{}:00".format(k), filename="b{}.jpg".format(k))
            scene = self.scene()
            self.seen(100 + k, scene)
            self.seen(200 + k, scene)                       # podobna, ale z jineho dne
            self.seen(300 + k, scene, 0.7)
        self.index()
        self.assertEqual(df.propose(ms, 100)["day"], at("2007-09-13 16:00:00"))

    def test_two_equally_likely_events(self):
        self.concert()
        for k in range(30):                                 # stejne podobna akce o rok pozdeji
            self.dev.photo(1000 + k, "2006-11-18 20:{:02}:00".format(k), filename="d{}.jpg".format(k))
            self.vectors[1000 + k] = self.vectors[4900 + k]
        self.index()
        r = df.propose(ms, 5000)
        self.assertEqual((r["pins"], r["sure"], r["day"]), ([], False, None))

    def library(self):
        """Deset let fotek: kazdy mesic jeden den s peti fotkami, id jdou za sebou jako cas."""
        for m in range(120):
            for k in range(5):
                self.dev.photo(1000 + 100 * m + k, "{}-{:02}-10 12:0{}:00".format(2003 + m // 12, m % 12 + 1, k), filename="x{}_{}.jpg".format(m, k))

    def inside(self, period, when):
        return period["start"] <= at(when) <= period["end"]

    def test_period_from_what_was_uploaded_around(self):
        self.library()
        self.olympus(1000 + 100 * 45 + 50, range(1, 6))     # nahrane mezi 10. 10. a 10. 11. 2006
        self.index()
        r = df.propose(ms, 5550)
        self.assertEqual((r["pins"], r["day"]), ([], None))
        p = r["period"]
        self.assertTrue(p["sure"] and self.inside(p, "2006-10-20 12:00:00"))
        self.assertLess(p["end"] - p["start"], 70 * pd.DAY)
        self.assertEqual(p["by"], ["beside"])
        self.assertTrue(p["start"] <= p["guess"] <= p["end"] and p["guess"] % pd.DAY == pd.DAY // 2)
        self.assertEqual(p["days"], [])
        self.assertTrue(p["refs"] and all(p["start"] <= x["s"] <= p["end"] for x in p["refs"]))
        self.assertEqual(self.writes(), [])

    def test_period_shows_photos_of_the_same_people(self):
        self.library()
        self.olympus(90000, range(1, 9))                    # nahrane jindy, sousede nic nerikaji
        group = [1000 + 100 * m + 1 for m in range(60, 66)]
        self.dev.person(7)
        self.dev.face(70, group + list(range(90000, 90006)), 7, 1)
        self.dev.face(71, [1001, 90006], 8, 100)            # zamitnuty oblicej se nepocita
        self.index()
        p = df.propose(ms, 90000)["period"]
        self.assertEqual(p["by"], ["person"])
        self.assertFalse(p["sure"])
        self.assertTrue(p["refs"])
        self.assertLessEqual({x["id"] for x in p["refs"]}, set(group))

    def test_period_keeps_the_day_from_the_names(self):
        self.library()
        for k in range(3):
            self.dev.photo(90000 + k, filename="P30869{}.JPG".format(66 + k))
        self.dev.face(70, [90000, 90001, 4901], 0)
        self.index()
        p = df.propose(ms, 90000)["period"]
        self.assertEqual((p["named"], p["by"]), ((3, 8), ["name", "person"]))
        self.assertIsNone(p["guess"])                       # rok vybere clovek
        self.assertGreater(len(p["days"]), 1)
        self.assertTrue(all(ms.time.gmtime(s)[1:4] == (3, 8, 12) and p["start"] <= s <= p["end"] for s in p["days"]))

    def test_named_day_in_the_years_of_the_period(self):
        days = dp._named_days((2, 29), at("2003-01-01 00:00:00"), at("2008-02-28 00:00:00"))
        self.assertEqual(days, [at("2004-02-29 12:00:00")])

    def test_no_clue_means_no_period(self):
        self.library()
        self.olympus(90000, range(1, 6))
        self.index()
        self.assertIsNone(df.propose(ms, 90000)["period"])

    def test_upload_out_of_order_is_not_a_clue(self):
        day = pd.DAY
        near = [(i * 10 + k, s * day) for i, s in ((1, 100), (2, 200), (5, 230), (6, 300)) for k in range(3)]
        self.assertEqual(dp.between(near, 30, 40), (200 * day, 230 * day, True))
        self.assertIsNone(dp.between([(i, s - 150 * day if i >= 50 else s) for i, s in near], 30, 40))
        self.assertIsNone(dp.between([(i, s + 300 * day if i >= 50 else s) for i, s in near], 30, 40))

    def test_works_without_the_content_index(self):
        self.olympus(5000, range(1, 6))
        self.dev.photo(1, "2005-11-18 20:00:00")
        ms.sync()
        self.assertEqual(df.propose(ms, 5000)["pins"], [])
        ms.LOOKS.update({5002: look(0), 1: look(1)})
        ms.LOOKS_REV += 1
        r = df.propose(ms, 5000)
        self.assertEqual(([(p["id"], p["s"], p["ref"]) for p in r["pins"]], r["sure"]), ([(5002, at("2005-11-18 20:00:00"), 1)], True))

    def test_reset_clock_is_shifted(self):
        """Fotak s vynulovanymi hodinami: rozestupy plati, posun urci fotky, ktere se shodnou."""
        real, shift = at("2008-07-05 15:00:00"), at("2008-07-05 15:00:00") - at("2000-01-01 00:10:00")
        for k in range(12):
            self.dev.photo(500 + k, "2000-01-01 00:{}:00".format(10 + 3 * k), filename="a{}.jpg".format(k), camera_id=1)
            self.dev.photo(700 + k, "2008-07-05 15:{:02}:20".format(3 * k), filename="b{}.jpg".format(k), camera_id=2)
            scene = self.scene()
            self.seen(500 + k, scene)
            self.seen(700 + (k if k != 5 else 11), scene)
        self.index()
        g, = df.groups(ms)
        self.assertTrue(g["clock"])
        r = df.propose(ms, g["key"])
        self.assertTrue(r["sure"])
        self.assertAlmostEqual(r["shift"], shift, delta=60)
        self.assertAlmostEqual(r["pins"][0]["s"], real, delta=60)

    def test_estimated_dates_are_not_used_again(self):
        self.concert()
        self.index()
        pd.set_dates(ms, {"items": [{"id": i, "s": at("2005-11-18 21:00:00") + i} for i in range(5000, 5020)]})
        line, _ = df._events(ms)
        self.assertFalse({i for _, i in line} & set(range(5000, 5020)))

    def test_search_can_be_abandoned(self):
        self.concert()
        self.index()
        self.assertEqual(df.propose(ms, 5000, lambda: True), {})
        self.assertTrue(df.propose(ms, 5000)["pins"])

    def test_http(self):
        self.olympus(100, [1, 2, 3])
        ms.sync()
        self.assertEqual(json.loads(json.dumps(pd.get(ms, "/api/dates", {})[1]))["series"][0]["key"], 100)
        self.assertEqual(pd.get(ms, "/api/dates_series", {"key": "100"})[1]["pins"], [])
        self.assertIn("dSeries", pd.get(ms, "/finder.js", {})[1])
        with self.assertRaisesRegex(pd.DateError, "změnila"):
            df.propose(ms, 5)


if __name__ == "__main__":
    unittest.main()
