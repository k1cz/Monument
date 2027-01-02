"""Chytra alba: co se pamatuje, co pribylo, slouceni lidi a ze se do Monumentu nic nezapise.  python -m unittest discover tests"""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import smart_albums as sa               # noqa: E402
import test_studio                      # noqa: E402


class SmartTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        p = mock.patch.object(sa, "FILE", os.path.join(self.tmp.name, "smart.json"))
        p.start()
        self.addCleanup(p.stop)
        self.dev.person(1, "Alena")
        self.dev.person(2, "Bara")
        for i in range(1, 7):
            self.dev.photo(i, "2026-07-0{} 10:00:00".format(i))
        self.dev.face(11, [1, 2, 3, 4], 1, 1)
        self.dev.face(12, [3, 4, 5], 2, 1)
        ms.sync()

    def act(self, do, **p):
        return sa.act(ms, dict(p, do=do))

    def test_album_fills_itself_and_nothing_goes_to_the_monument(self):
        a = self.act("save", name=" Spolu ", rule={"all": [1, 2]})
        self.assertEqual((a["name"], a["ids"], a["new"], a["cover"]), ("Spolu", [4, 3], 0, 4))
        self.dev.photo(7, "2026-08-01 10:00:00")
        self.dev.face(13, [7], 1, 1)
        self.dev.face(14, [7], 2, 1)
        ms.sync()
        a = self.act("list")["albums"][0]
        self.assertEqual((a["ids"], a["new"]), ([7, 4, 3], 1))
        self.assertEqual((self.act("open", id=a["id"])["new"], self.act("list")["albums"][0]["new"]), (1, 0))
        brief = self.act("list", brief=True)["albums"][0]
        self.assertEqual((brief["n"], "ids" in brief), (3, False))
        self.assertEqual([c for c in self.dev.calls if c[0] != "GET"], [])

    def test_remove_by_hand_and_put_back(self):
        i = self.act("save", name="A", rule={"all": [1]})["id"]
        self.act("cover", id=i, photo=2)
        a = self.act("out", id=i, ids=[2, 4])
        self.assertEqual((a["ids"], a["out"], a["cover"]), ([3, 1], 2, 3))
        a = self.act("save", id=i, name="A", rule={"all": [1], "to": "2026-07-02"})        # vyrazene zustane i po zmene pravidla
        self.assertEqual((a["ids"], a["out"]), ([1], 1))
        self.assertEqual(self.act("back", id=i, ids=[2])["ids"], [2, 1])
        sa.replace(ms, 4, 5)
        self.assertEqual(sa._load()["albums"][0]["out"], [5])

    def test_people_merged_on_the_monument(self):
        i = self.act("save", name="A", rule={"all": [1, 2]})["id"]
        ms.run_op({"op": "person_merge", "ids": [1, 2]})
        a = self.act("open", id=i)
        self.assertEqual((a["rule"], a["ids"], a["gone"]), ({"all": [1]}, [5, 4, 3, 2, 1], []))

    def test_refusals(self):
        self.act("save", name="A", rule={"all": [1]})
        for p in ({"do": "save", "name": "a", "rule": {"all": [2]}}, {"do": "save", "name": "B", "rule": {}}, {"do": "save", "name": " ", "rule": {"all": [1]}},
                  {"do": "save", "name": "B", "rule": {"all": "x"}}, {"do": "open", "id": 9}, {"do": "out", "id": 1, "ids": ["1"]}, {"do": "jine"}):
            with self.subTest(p), self.assertRaises(ValueError):
                sa.act(ms, p)
        self.assertEqual(len(self.act("list")["albums"]), 1)
        self.act("remove", id=1)
        self.assertEqual(self.act("save", name="A", rule={"all": [1]})["id"], 2)       # cislo smazaneho se znovu nepouzije

    def test_damaged_file_is_left_alone_and_an_unknown_rule_does_not_hide_the_rest(self):
        self.act("save", name="A", rule={"all": [1]})
        data = sa._load()
        data["albums"].append(dict(data["albums"][0], id=2, name="B", rule={"future": 1}))
        with open(sa.FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertEqual([(a["n"], a["waiting"]) for a in self.act("list")["albums"]], [(4, None), (0, "rule")])
        with open(sa.FILE, "w") as f:
            f.write("{")
        with self.assertRaises(sa.SmartError):
            self.act("save", name="C", rule={"all": [1]})
        with open(sa.FILE) as f:
            self.assertEqual(f.read(), "{")


if __name__ == "__main__":
    unittest.main()
