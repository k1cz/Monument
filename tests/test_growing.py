"""Jak jsme rostli: z ktereho veku fotka je, co se vybere, co se pamatuje a ze se Monumentu nikdo na nic nepta."""
import calendar
import json
import os
import sys
import time
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import growing as gr                    # noqa: E402
import monument_studio as ms            # noqa: E402
import people_births as pb              # noqa: E402
import people_match as pm               # noqa: E402
import phone_link                       # noqa: E402
import test_studio                      # noqa: E402


def at(day):
    return calendar.timegm(time.strptime(day, "%Y-%m-%d"))


class AgeTest(unittest.TestCase):
    def test_months(self):
        for born, day, want in (("2015-03-10", "2015-03-09", None), ("2015-03-10", "2015-03-10", 0), ("2015-03-10", "2016-03-09", 11),
                                ("2015-03-10", "2016-03-10", 12), ("2015-01-31", "2015-02-27", 0), ("2015-01-31", "2015-02-28", 1),
                                ("2016-02-29", "2017-02-28", 12)):
            self.assertEqual(gr.months(at(born), at(day)), want, (born, day))

    def test_slots(self):
        b = at("2015-03-10")
        self.assertEqual([gr.slot(b, at("2018-02-01"), s) for s in ("year", "half", "month")], [2, 5, 34])
        self.assertEqual([gr.slot(b, at("2018-03-10"), s) for s in ("year", "half", "month")], [3, 6, None])

    def test_score(self):
        big, small = (0.3, 0.2, 0.3, 0.3), (0.3, 0.2, 0.05, 0.05)
        best = gr.score(big, 4000, 3000, look=["0", "0", 1, 40, 0.8])
        for worse in (gr.score(small, 4000, 3000, look=["0", "0", 1, 40, 0.8]), gr.score(big, 300, 200, look=["0", "0", 1, 40, 0.8]), gr.score(big, 4000, 3000, crowd=5, look=["0", "0", 1, 40, 0.8]),
                      gr.score(big, 4000, 3000, look=["0", "0", 1, 40, 0.05]), gr.score(big, 4000, 3000, look=["0", "0", 1, 40, 0.8], eyes=0.7),
                      gr.score((0, 0.2, 0.3, 0.3), 4000, 3000, look=["0", "0", 1, 40, 0.8]), gr.score(None, 4000, 3000)):
            self.assertLess(worse, best)
        self.assertEqual(gr._eyes([[0.45, 0.35, 0.2, 1, 0.9], [0.9, 0.9, 0.2, 1, 0.1]], big), 0.9)
        self.assertEqual((gr._eyes([[0.9, 0.9, 0.2, 1, 0.9]], big), gr._eyes(None, big)), (-1, -1))


class ServerTest(unittest.TestCase):
    """Alena (1, narozena 2010) a Bara (2, narozena 2013), Cyril (3) narozeniny nema."""
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        gr._ready.clear()
        for p in (mock.patch.object(pm, "MATCHER", None), mock.patch.object(gr.photo_kinds.ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai")),
                  mock.patch.object(ms, "LOOKS", {}), mock.patch.object(ms, "NO_LOOKS", {}), mock.patch.object(ms, "FACES", {}),
                  mock.patch.object(gr.photo_dates, "STATE", {"fixed": {}, "ok": {}})):
            p.start()
            self.addCleanup(p.stop)
        for pid, name in ((1, "Alena"), (2, "Bara"), (3, "Cyril")):
            self.dev.person(pid, name)
        self.n = 100
        self.pic(1, "2012-06-01", 1)            # Alene jsou 2
        self.pic(2, "2012-08-01", 1, size=3000)
        self.pic(3, "2013-02-01", 1)            # porad 2
        self.pic(4, "2015-06-01", 1)            # 5
        self.pic(5, "2015-07-01", 2)            # Bare 2
        self.pic(6, "2009-07-01", 1)            # pred narozenim
        self.pic(7, "2012-09-01", 1, size=4000, type=2, duration=9)
        self.pic(8, "2012-09-02", 1, size=4000, status=0)       # jen odhad Monumentu
        ms.sync()
        pb.put(ms, 1, "2010-05-05")
        pb.put(ms, 2, "2013-05-05")
        self.dev.calls.clear()

    def pic(self, cid, day, pid, size=1500, status=1, **kw):
        self.n += 1
        self.dev.photo(cid, day + " 10:00:00", **dict({"filename": "a{}.jpg".format(cid), "width": 4000, "height": 3000}, **kw))
        self.dev.face(self.n, [cid], pid, status)
        for r in self.dev.log[-1]["rows"] if self.dev.log[-1]["table"] == "FaceContent" else ():
            r.update(posx=3000, posy=3000, width=size, height=size)

    def ask(self, **p):
        return gr.post(ms, "/api/growing", json.loads(json.dumps(p)))

    def shown(self, *people, **p):
        d = self.ask(people=list(people), **p)
        return {a["n"]: [c and c["id"] for c in a["cells"]] for a in d["ages"]}

    def test_best_of_each_age_side_by_side(self):
        d = self.ask(people=[1, 2])
        self.assertEqual({a["n"]: [c and c["id"] for c in a["cells"]] for a in d["ages"]}, {2: [2, 5], 5: [4, None]})
        cell = d["ages"][0]["cells"][0]
        self.assertEqual((cell["box"], cell["of"], cell["hand"], cell["odd"]), ([3000, 3000, 3000, 3000], 3, False, None))
        self.assertGreaterEqual(d["now"][0], 16)
        self.assertEqual(self.shown(1, step="half"), {4: [2], 5: [3], 10: [4]})
        self.assertEqual(self.shown(1, step="month"), {24: [1], 26: [2], 32: [3]})
        self.assertEqual(self.dev.calls, [])

    def test_suspicious_only_when_there_is_nothing_better(self):
        with mock.patch.object(gr.people_ages, "suspicious", lambda app: [{"person": 1, "ids": [2, 4]}]):
            d = self.ask(people=[1])
            self.assertEqual([(a["cells"][0]["id"], a["cells"][0]["odd"]) for a in d["ages"]], [(1, None), (4, "face")])
            self.assertEqual([k["id"] for k in self.ask(do="more", person=1, step="year", n=2)["photos"]], [1, 3, 2])

    def test_wrong_date_and_whatsapp_come_last(self):
        self.pic(20, "2012-10-01", 1, size=4000, filename="IMG_20190507_120000.jpg")
        self.pic(21, "2012-10-02", 1, size=4000, filename="IMG-20121002-WA0001.jpg")
        ms.sync()
        ids = [(k["id"], k["odd"]) for k in self.ask(do="more", person=1, n=2)["photos"]]
        self.assertEqual(ids[0], (2, None))
        self.assertEqual(ids[-2:], [(21, None), (20, "date")])

    def test_choice_lasts_through_other_steps_and_can_be_taken_back(self):
        self.assertEqual(self.ask(do="pick", person=1, step="year", n=2, id=3)["cell"]["id"], 3)
        self.assertEqual(self.shown(1), {2: [3], 5: [4]})
        self.ask(do="pick", person=1, step="half", n=4, id=1)
        self.assertEqual(self.shown(1, step="half"), {4: [1], 5: [3], 10: [4]})
        self.assertEqual(self.shown(1)[2], [1])            # posledni vybrana plati
        ms.run_op({"op": "trash", "ids": [1]})
        self.assertEqual(self.shown(1)[2], [3])
        gr.replace(ms, 3, 2)
        self.assertEqual(self.shown(1)[2], [2])
        cell = self.ask(do="reset", person=1, n=2)["cell"]
        self.assertEqual((cell["id"], cell["hand"]), (2, False))

    def test_merged_people(self):
        self.ask(do="pick", person=1, n=2, id=3)
        self.ask(do="pick", person=2, n=2, id=5)
        gr.move(ms, [1, 2], 2)
        self.assertEqual(gr.load(), {2: [3, 5]})

    def test_browser_checks_only_thumbnails_already_here(self):
        self.assertEqual(self.ask(people=[1])["check"], [])
        ms.get_thumb(2)
        ms.get_thumb(3)
        gr._ready.clear()
        self.assertEqual(self.ask(people=[1])["check"], [2, 3])
        ms.add_looks({"2": ["0" * 32, "808080", 1.3, 40, 0.01]})
        d = self.ask(people=[1])
        self.assertEqual(d["check"], [3])

    def test_bad_input_and_damaged_file(self):
        for p in ({"people": []}, {"people": "1"}, {"people": [1, 2, 1, 2, 1]}, {"people": [3]}, {"people": [99]}, {"people": ["1"]}, {"people": [[1]]}, {"people": [1], "step": "den"}, {"people": [1], "step": []},
                  {"do": "neco"}, {"do": "more", "person": 1, "n": 77}, {"do": "more", "person": 1, "n": [2]}, {"do": "pick", "person": 1, "n": 2, "id": 4}, {"do": "pick", "person": 1, "n": 2, "id": [2]},
                  {"do": "pick", "person": 1, "n": 2}):
            with self.assertRaises(gr.GrowError, msg=p):
                self.ask(**p)
        self.assertFalse(os.path.exists(gr.FILE))
        for text in ("{", "[1]", '{"pick":{"1":"x"}}'):
            with open(gr.FILE, "w") as f:
                f.write(text)
            self.assertEqual(self.shown(1)[2], [2])
            with self.assertRaisesRegex(ValueError, "poškozený"):
                self.ask(do="pick", person=1, n=2, id=3)
            with open(gr.FILE) as f:
                self.assertEqual(f.read(), text)

    def test_phone(self):
        link = types.SimpleNamespace(app=ms, serial=lambda: "S")
        d = phone_link.POSTS["/link/growing"](link, {"device": "S", "people": [1, 2], "step": "year"})
        self.assertEqual((sorted(d), d["ages"][0]["cells"][1]["id"]), (["ages", "now", "people", "step"], 5))
        with self.assertRaises(phone_link.LinkError):
            phone_link.POSTS["/link/growing"](link, {"device": "S", "people": [3]})
        with self.assertRaises(phone_link.OtherDevice):
            phone_link.POSTS["/link/growing"](link, {"device": "X", "people": [1]})
        self.assertNotIn("/link/growing", phone_link.EDITS)


if __name__ == "__main__":
    unittest.main()
