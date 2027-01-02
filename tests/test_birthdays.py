"""Narozeniny rok po roku: kdy se slavilo, zmeny a pripominky. Lide i data jsou vymysleni.  python -m unittest discover tests"""
import datetime
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import birthdays as bd                  # noqa: E402
import monument_studio as ms            # noqa: E402
import phone_link as pl                 # noqa: E402
import test_studio                      # noqa: E402

DAY = 86400
D0 = bd._number(datetime.date(2022, 6, 15))         # streda


def facts(day, n=5, hour=15, people=(1,), **kw):
    return [bd.Fact(day * 1000 + k, day * DAY + hour * 3600 + 60 * k, me=1 in people, people=people, **kw) for k in range(n)]


def found(by_day, near=lambda day: {}, age=5):
    return [(d - D0, why, sure) for d, why, sure in bd.days_of(D0, age, by_day, near)]


class DaysTest(unittest.TestCase):
    def test_party_on_the_weekend_after(self):
        by = {D0: facts(D0), D0 + 3: facts(D0 + 3, cake=True), D0 + 4: facts(D0 + 4), D0 + 10: facts(D0 + 10)}
        self.assertEqual(found(by), [(0, ["day"], True), (3, ["cake"], True)])

    def test_without_cake_it_is_only_a_guess(self):
        self.assertEqual(found({D0 + 3: facts(D0 + 3), D0 + 5: facts(D0 + 5, 50)}), [(3, ["weekend"], False)])
        self.assertEqual(found({D0: facts(D0), D0 + 3: facts(D0 + 3)}), [(0, ["day"], True)])
        family = {D0: facts(D0), D0 + 3: facts(D0 + 3, people=(1, 2, 3, 4))}
        self.assertEqual(found(family), [(0, ["day"], True), (3, ["crowd"], False)])
        self.assertEqual(found({D0 + 1: facts(D0 + 1)}), [])

    def test_cake_of_a_sibling_is_not_mine(self):
        by = {D0 + 10: facts(D0 + 10, cake=True, people=(1, 2))}
        self.assertEqual(found(by), [(10, ["cake"], True)])
        self.assertEqual(found(by, lambda day: {2: day - D0 - 10}), [])
        between = {D0 + 3: facts(D0 + 3, cake=True, people=(1, 2))}      # spolecna oslava mezi dvojimi narozeninami
        self.assertEqual(found(between, lambda day: {2: day - D0 - 5}), [(3, ["cake"], True)])

    def test_at_most_two_parties_and_far_cake_needs_the_person(self):
        by = {D0 + k: facts(D0 + k, cake=True) for k in (1, 3, 9, 12)}
        self.assertEqual([d for d, _, _ in found(by)], [1, 3])
        self.assertEqual(found({D0 + 12: facts(D0 + 12, cake=True, people=())}), [])
        self.assertEqual(found({D0 + 3: facts(D0 + 3, cake=True, people=())}), [(3, ["cake"], False)])

    def test_birth(self):
        self.assertEqual(found({D0: facts(D0, people=()), D0 + 1: facts(D0 + 1)}, age=0), [(1, ["birth"], True)])
        self.assertEqual(found({D0: facts(D0, people=())}, age=0), [(0, ["birth"], False)])

    def test_night_belongs_to_the_evening_and_date_only_to_its_day(self):
        self.assertEqual(bd.Fact(1, D0 * DAY + 3600).day, D0 - 1)
        self.assertEqual(bd.Fact(1, D0 * DAY).day, D0)

    def test_only_the_party_part_of_the_day(self):
        day = facts(D0, 2, 15) + facts(D0, 2, 16, people=()) + facts(D0, 2, 8, people=())
        self.assertEqual(len(bd._party(day)), 4)
        self.assertEqual(len(bd._party(day, True)), 6)

    def test_cake_is_told_from_an_ordinary_photo(self):
        cakes, plain = bd._vectors()
        self.assertEqual(len(cakes), len(bd.CAKES))
        self.assertTrue(all(bd.is_cake(bd.struct.pack("<1152e", *v)) for v in cakes))
        self.assertFalse(any(bd.is_cake(bd.struct.pack("<1152e", *v)) for v in plain))

    def test_next_birthday(self):
        d = datetime.date
        self.assertEqual(bd.coming(d(2016, 2, 29), d(2027, 1, 2)), (d(2027, 2, 28), 11))
        self.assertEqual(bd.coming(d(2016, 2, 29), d(2028, 2, 29)), (d(2028, 2, 29), 12))
        self.assertEqual(bd.coming(d(2016, 1, 1), d(2026, 1, 2)), (d(2027, 1, 1), 11))


class ServerTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        for p in (mock.patch.object(bd.ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai")),
                  mock.patch.object(ms, "LOOKS", {}), mock.patch.object(ms, "NO_LOOKS", {})):
            p.start()
            self.addCleanup(p.stop)
        self.dev.person(1, "Alena")
        self.dev.person(2, "Borek")
        self.dev.add("Tag", [{"id": 1, "name": "cake"}])
        n = 0
        for day in ("2019-06-15", "2020-06-20", "2021-06-12", "2021-06-18"):        # 15. 6. a soboty kolem; posledni je patek
            for k in range(4):
                n += 1
                self.dev.photo(n, "{} 15:{:02}:00".format(day, 5 * k), filename="a{}.jpg".format(n), width=4000, height=3000)
        self.dev.photo(20, "2020-06-20 15:02:00", filename="cizi.jpg", user_id=test_studio.OTHER)
        self.dev.photo(21, "2020-06-20 15:03:00", filename="Screenshot_1.png")
        self.dev.photo(22, "2020-06-20 15:04:00", filename="IMG_20150620_150400.jpg")       # datum kopirovani
        self.dev.face(101, range(1, 17), 1, 1)
        self.dev.add("TagContent", [{"id": 1, "content_id": 6, "tag_id": 1}])
        ms.sync()
        ms.people_births.put(ms, 1, "2015-06-15")
        self.dev.calls.clear()

    def ask(self, **p):
        return bd.post(ms, "/api/birthdays", dict({"do": "person", "person": 1}, **p))

    def year(self, y, d=None):
        return next(x for x in (d or self.ask())["years"] if x["year"] == y)

    def test_years(self):
        d = self.ask()
        self.assertEqual(min(x["year"] for x in d["years"]), 2019)
        y = self.year(2020, d)
        self.assertEqual((y["age"], y["date"], y["days"]), (5, "2020-06-15", [{"day": "2020-06-20", "why": ["cake"], "sure": True, "of": 5}]))
        self.assertEqual((sorted(y["ids"]), y["cover"]), ([5, 6, 7, 8, 20], 6))
        self.assertEqual([x["why"] for x in self.year(2021, d)["days"]], [["weekend"]])
        self.assertEqual(self.year(2022, d)["days"], [])
        self.assertEqual(self.dev.calls, [])        # zarizeni se na nic neptalo

    def test_changes_last(self):
        d = self.ask(do="days", year=2021, days=["2021-06-18"])
        self.assertEqual([(x["day"], x["why"]) for x in self.year(2021, d)["days"]], [("2021-06-18", ["own"])])
        self.assertEqual((self.year(2021)["ids"], self.year(2021)["edited"]), ([13, 14, 15, 16], True))
        self.assertEqual(self.year(2021, self.ask(do="days", year=2021, days=[]))["days"], [])
        self.assertFalse(self.year(2021, self.ask(do="days", year=2021, days=None))["edited"])
        for bad in ({"days": ["2021-06-19"]}, {"days": ["2020-06-20"]}, {"days": ["x"]}, {"days": 5}, {"days": [], "year": 2014}, {"do": "x"}, {"do": "person", "person": 9}):
            with self.assertRaises(bd.PartyError):
                self.ask(**dict({"do": "days", "year": 2021}, **bad))
        self.assertEqual(bd.load()["days"], {})

    def test_reminders_and_merge(self):
        with mock.patch.object(bd, "datetime", wraps=datetime) as fake:
            fake.date = mock.Mock(wraps=datetime.date)
            fake.date.today.return_value = datetime.date(2027, 6, 10)
            st = bd.state(ms)
            self.assertEqual(st["people"], [{"id": 1, "born": "2015-06-15", "next": "2027-06-15", "in": 5, "age": 12, "quiet": False}])
            self.assertEqual(st["none"], [])          # Borek nikde neni
            self.assertTrue(bd.change(ms, {"do": "quiet", "person": 1, "on": True})["people"][0]["quiet"])
        self.ask(do="days", year=2021, days=["2021-06-18"])
        bd.move(ms, [1, 2], 2)
        self.assertEqual(bd.load(), {"days": {"2": {"2021": ["2021-06-18"]}}, "quiet": [2]})

    def test_damaged_file_is_not_overwritten(self):
        with open(bd.FILE, "w") as f:
            f.write("{")
        with self.assertRaises(bd.PartyError):
            self.ask(do="days", year=2021, days=[])
        with open(bd.FILE) as f:
            self.assertEqual(f.read(), "{")

    def test_cake_and_wishes_from_the_index(self):
        ver = {i: v for i, _, v in ms.ai_items()[0]}
        db = bd.ai_search.open_index(bd.ai_search.db_file())
        with db:
            for i, name in ((14, b"cake"), (13, b"none")):
                db.execute("INSERT INTO vec(cid,kind,t,v) VALUES(?,?,?,?)", (i, "look", -1, name))
                db.execute("INSERT INTO done VALUES(?,?,?,1,1)", (i, "look", ver[i]))
            db.execute("INSERT INTO txt VALUES(1,3,'speech',0,'Hodně štěstí, zdraví')")
            db.execute("INSERT INTO fts(rowid,body) VALUES(1,'hodne stesti zdravi')")
        db.close()
        with mock.patch.object(bd, "is_cake", lambda v: v == b"cake"):
            d = self.ask()
        self.assertEqual(self.year(2021, d)["days"], [{"day": "2021-06-18", "why": ["cake"], "sure": True, "of": 4}])
        self.assertEqual(self.year(2019, d)["days"][0]["why"], ["day", "wish"])
        self.assertTrue(d["index"] and d["unread"])

    def test_phone_gets_the_same(self):
        link = mock.Mock(app=ms)
        with mock.patch.object(pl, "_same_device"):
            self.assertEqual(pl._birthdays(link, {"do": "person", "person": 1})["years"], self.ask()["years"])
            with self.assertRaises(pl.LinkError):
                pl._birthdays(link, {"do": "days", "person": 1, "year": 1800, "days": []})


if __name__ == "__main__":
    unittest.main()
