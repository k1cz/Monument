"""Vyber fotek podle pravidla (photo_rule.py).  python -m unittest discover tests"""
import calendar
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import photo_rule as pr                 # noqa: E402

ANNA, BEN, CYRIL = 1, 2, 3


def at(day):
    y, m, d = map(int, day.split("-"))
    return calendar.timegm((y, m, d, 12, 0, 0))


class App:
    """Jen to, co z monument_studio vyber potrebuje."""
    LOCK, CAT = threading.RLock(), True

    def __init__(self, items, people, born=()):
        self.born = dict(born)
        rows = [dict({"id": i, "u": 100, "s": s and at(s)}, **kw) for i, s, kw in items]
        self.lib = {"items": rows, "people": [{"id": p, "ids": ids} for p, ids in people.items()],
                    "places": [{"c": "Česko", "n": "Brno"}, {"c": "Česko", "n": "Praha"}, {"c": "Itálie", "n": "Řím"}],
                    "tags": [{"id": 0, "name": "pes"}, {"id": 1, "name": "pláž"}], "albums": [{"ids": [1]}]}

    def view_library(self):
        return self.lib


class RuleTest(unittest.TestCase):
    def setUp(self):
        for p in (mock.patch.object(pr.people_births, "days", lambda app: app.born),):
            p.start()
            self.addCleanup(p.stop)
        self.app = App([(1, "2026-07-10", {"p": 0, "fav": 1}), (2, "2026-07-20", {"p": 1, "v": 1, "c": 5}), (3, "2026-12-30", {"p": 2, "t": [0, 1]}),
                        (4, "2025-07-01", {"u": 200}), (5, None, {}), (6, "2024-02-29", {})],
                       {ANNA: [1, 2, 3, 4], BEN: [1, 2, 4, 5], CYRIL: [2]}, {ANNA: "2020-02-29", BEN: "2023-07-15"})

    def ids(self, **rule):
        return pr.find(self.app, {k.rstrip("_"): v for k, v in rule.items()})["ids"]

    def test_people_together_alone_and_either_of_them(self):
        self.assertEqual(self.ids(all=[ANNA, BEN]), [1, 2, 4])
        self.assertEqual(self.ids(all=[ANNA, BEN], only=True), [1, 4])
        self.assertEqual(self.ids(all=[ANNA], not_=[BEN]), [3])
        self.assertEqual(self.ids(any=[BEN, CYRIL]), [1, 2, 4, 5])
        self.assertEqual(self.ids(all=[ANNA, [BEN, CYRIL]]), [1, 2, 4])

    def test_time(self):
        self.assertEqual(self.ids(all=[ANNA, BEN], from_="2026-07-01", to="2026-07-20"), [1, 2])       # posledni den se pocita
        self.assertEqual(self.ids(months=[7]), [1, 2, 4])
        self.assertEqual(self.ids(days=["12-25", "01-05"]), [3])
        self.assertEqual(self.ids(text="2025"), [4])

    def test_place_kind_and_the_rest(self):
        self.assertEqual(self.ids(places=[{"c": "Česko", "n": None}]), [1, 2])
        self.assertEqual(self.ids(places=[{"c": "Česko", "n": "Brno"}, {"c": "Itálie"}]), [1, 3])
        self.assertEqual((self.ids(kind="video"), self.ids(fav=True), self.ids(user=200), self.ids(cams=[5])), ([2], [1], [4], [2]))
        self.assertEqual((self.ids(tags=["pes", "pláž"]), self.ids(tags=["kočka"]), self.ids(album=True)), ([3], [], [1]))

    def test_age_counts_completed_months_and_needs_the_person_there(self):
        self.assertEqual(self.ids(ages=[{"person": BEN, "from": 36, "to": 47}]), [2])       # 3 roky mu byly 15. 7. 2026
        self.assertEqual(self.ids(ages=[{"person": BEN, "from": None, "to": 35}]), [1, 4])
        self.assertEqual(self.ids(ages=[{"person": ANNA, "from": 72, "to": None}]), [1, 2, 3])
        self.assertEqual(self.ids(ages=[{"people": [ANNA, BEN], "from": 36, "to": 47}]), [2])

    def test_leap_day_birthday(self):
        anna = pr.datetime.date(2020, 2, 29)
        self.assertEqual((pr._later(anna, 12), pr._later(anna, 48)), (pr.datetime.date(2021, 2, 28), pr.datetime.date(2024, 2, 29)))

    def test_birthdays(self):
        self.assertEqual(self.ids(birthdays=[{"people": [BEN], "n": 3}]), [2])
        self.assertEqual(self.ids(birthdays=[{"people": [ANNA], "n": None}]), [6])

    def test_says_who_has_no_birthday_and_who_is_gone(self):
        got = pr.find(self.app, {"ages": [{"person": CYRIL, "from": 0, "to": 12}]})
        self.assertEqual((got["ids"], got["waiting"], got["unborn"]), ([], "birth", [CYRIL]))
        got = pr.find(self.app, {"all": [99]})
        self.assertEqual((got["ids"], got["waiting"], got["gone"]), ([], "person", [99]))

    def test_bad_rules_are_refused(self):
        for bad in (None, {"all": ["x"]}, {"from": "2026-7-1"}, {"from": "2026-02-02", "to": "2026-02-01"}, {"kind": "gif"}, {"months": [13]}, {"foo": 1},
                    {"ages": [{"person": 1, "from": 20, "to": 10}]}, {"days": ["02-30", "03-01"]}, {"days": ["02-01"]}, {"any": [True]}, {"places": ["Brno"]}):
            with self.subTest(bad), self.assertRaises(pr.RuleError):
                pr.clean(self.app, bad)
        self.assertEqual(pr.clean(self.app, {"all": [], "text": " ", "strict": 3, "fav": None, "only": True}), {})

    def test_merged_people(self):
        rule = pr.clean(self.app, {"all": [1, [2, 3]], "any": [1, 2], "ages": [{"person": 2, "from": 1, "to": 2}]})
        self.assertEqual(pr.move_people(rule, [2, 3], 3), {"all": [1, 3], "any": [1, 3], "ages": [{"people": [3], "from": 1, "to": 2}]})


class ContentTest(RuleTest):
    def setUp(self):
        super().setUp()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.asked, self.version, self.scores = [], [1, 1, 1], {1: 4.0, 2: 3.1, 3: 2.6}

        def look(q, lang="", timeout=90, ids=None):
            self.asked.append((q, sorted(ids)))
            if not self.scores:
                raise RuntimeError("nejde")
            return [[i, s, 0] for i, s in self.scores.items() if i in ids]
        for target, name, value in ((pr.ai_search, "AI_CACHE", tmp.name), (pr, "_version", lambda: self.version), (pr.ai_env, "ai_ready", lambda: True),
                                    (pr.ai_search, "find_look", look), (pr.ai_search, "find_text", lambda q: {"text": [{"id": 4}, {"id": 99}], "speech": []})):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def see(self, **rule):
        got = pr.find(self.app, rule, wait=5)
        return got["ids"], got["waiting"]

    def test_content_within_the_rest_of_the_rule(self):
        self.assertEqual(self.see(text="pes", all=[ANNA]), ([1, 2, 4], None))
        self.assertEqual(self.see(text="pes", all=[ANNA], strict=1), ([1, 2, 3, 4], None))
        self.assertEqual(self.see(text="pes", all=[ANNA], strict=3), ([1, 4], None))
        self.assertEqual(self.asked, [("pes", [1, 2, 3, 4])])       # prisnost model znovu nepotrebuje

    def test_remembered_over_a_restart_and_searched_again_for_new_photos(self):
        self.see(text="pes", all=[ANNA])
        pr._state["file"] = None
        self.version = [1, 2, 1]
        self.assertEqual(self.see(text="pes", all=[ANNA]), ([1, 2, 4], None))
        self.assertEqual(len(self.asked), 1)                        # cerstve, behem indexovani se porad dokola nehleda
        with mock.patch.object(pr, "REDO", 0):
            self.see(text="pes", all=[ANNA])
        self.app.lib = dict(self.app.lib, people=[{"id": ANNA, "ids": [1]}])
        self.assertEqual(self.see(text="pes", all=[ANNA]), ([1], None))
        self.assertEqual(len(self.asked), 3)

    def test_failure_keeps_what_is_known_and_rests(self):
        self.see(text="pes")
        self.version, self.scores = [2, 2, 2], {}
        with mock.patch.object(pr, "REDO", 0):
            self.assertEqual(self.see(text="pes"), ([1, 2, 4], "failed"))
            self.assertEqual(self.see(text="pes"), ([1, 2, 4], "failed"))
        self.assertEqual(len(self.asked), 2)

    def test_without_an_index_or_a_model(self):
        with mock.patch.object(pr, "_version", lambda: None):
            self.assertEqual(self.see(text="pes"), ([], "ai"))
        with mock.patch.object(pr.ai_env, "ai_ready", lambda: False):
            self.assertEqual(self.see(text="pes"), ([4], "ai"))


if __name__ == "__main__":
    unittest.main()
