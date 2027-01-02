"""Hledani vetou: co z dotazu Studio pochopi, co podle toho najde a prezdivky.  python -m unittest discover tests"""
import datetime
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import find_people as fp                # noqa: E402
import find_query as fq                 # noqa: E402
import monument_studio as ms            # noqa: E402
import people_births as pb              # noqa: E402
import phone_link                       # noqa: E402
import test_studio                      # noqa: E402

PEOPLE = [{"id": 1, "name": "Anna", "n": 50}, {"id": 2, "name": "Petr Novák", "n": 40}, {"id": 3, "name": "Petra", "n": 30}, {"id": 4, "name": "Marek", "n": 20, "nicks": ["syn"]},
          {"id": 5, "name": "Babička Věra", "n": 10}, {"id": 6, "name": "Jan", "n": 9}, {"id": 7, "name": "Jana Nováková", "n": 9},
          {"id": 8, "name": "Jakub", "n": 2, "nicks": ["vnuk", "Malý Kuba"]}, {"id": 9, "name": "Květa", "n": 3, "nicks": ["vnuk"]}]
WORLD = fq.World(PEOPLE, {n: n for n in ("Chorvatsko", "Rovinj", "Praha", "Karlovy Vary", "Písek", "Brno", "Liberec")}, ["pláž", "pes", "dort", "kolo", "hora"])


def brief(q):
    """"Anna [36-47>1] | na plazi": lide cislem, vek v mesicich a komu patri, obdobi a misto; za carou obsah."""
    got = fq.understand(q, WORLD, datetime.date(2027, 1, 2))
    out = []
    for p in got["parts"]:
        whose = lambda: "" if p["of"] is None else ">" + ",".join(map(str, got["parts"][p["of"]]["ids"]))       # noqa: E731
        k = p["kind"]
        out.append(("-" if p.get("not") else "") + ",".join(map(str, p["ids"])) if k == "person" else
                   "{}-{}{}".format(p["from"], "" if p["to"] is None else p["to"], whose()) if k == "age" else "b{}{}".format(p["n"], whose()) if k == "birthday" else
                   "m" + ",".join(map(str, p["months"])) if "months" in p else "..".join(p["days"]) if "days" in p else
                   p.get("from", "") + ".." + p.get("to", "") if k == "date" else p.get("name") or p.get("value") or k)
    return " ".join(out) + " | " + got["content"]


class UnderstandTest(unittest.TestCase):
    def same(self, rows):
        for q, want in rows.items():
            with self.subTest(q):
                self.assertEqual(brief(q), want)

    def test_person_age_and_content(self):
        self.same({
            "Anička ve 3 letech na pláži": "1 36-47>1 | na pláži", "anicka ve trech letech na plazi": "1 36-47>1 | na plazi",
            "ANIČKA VE TŘECH LETECH": "1 36-47>1 | ", "Anna ve 3 letch": "1 36-47>1 | ", "Aničce 3 roky dort": "1 36-47>1 | dort",
            "Anna od 3 do 5 let": "1 36-71>1 | ", "Anna 3-5 let u moře": "1 36-71>1 | u moře", "Anna do 2 let": "1 0-23>1 | ",
            "Anna starší než 10 let na kole": "1 120->1 | na kole", "Marek v 6 měsících": "4 6-6>4 | ", "Marek rok a půl": "4 17-19>4 | ",
            "Anna v 1,5 roku": "1 17-19>1 | ", "Anna jako miminko": "1 0-11>1 | ", "když Anně byly 3": "1 36-47>1 | ",
            "když byla Anna malá na pláži": "1 0-71>1 | na pláži", "malá Anna na pláži": "0-71>1 1 | na pláži", "fotky Anny": "1 | ",
            "ve 3 letech na pláži": "36-47 | na pláži"})

    def test_age_belongs_to_the_right_person(self):
        self.same({"Petr a 3letá Anna": "2 36-47>1 1 | ", "tříletá Anna a Petr": "36-47>1 1 2 | ", "Anna ve 3 letech s babičkou": "1 36-47>1 5 | ",
                   "babička s Annou ve 3 letech": "5 1 36-47>1 | ", "3. narozeniny Anny": "b3>1 1 | ", "třetí narozeniny Marka": "b3>4 4 | "})

    def test_names_as_people_write_them(self):
        self.same({"s Petrem a Petrou": "2 3 | ", "Petra": "3 | ", "bez Petra": "-2 | ", "Novák": "2 | ", "s Janou Novákovou": "7 | ", "Honza": "6 | ",
                   "malý Kuba s dortem": "8 | s dortem", "se synem": "4 | ", "s vnukem": "9,8 | ", "Anna nebo Marek": "1,4 | ", "Anan ve 3 letech": "1 36-47>1 | "})

    def test_time_and_place(self):
        self.same({
            "Anna před 3 lety v Rovinji": "1 2024-01-01..2024-12-31 Rovinj | ", "Marek v roce 2019": "4 2019-01-01..2019-12-31 | ",
            "Petr 10/2021 s dortem": "2 2021-10-01..2021-10-31 | s dortem", "Petr 24.12.2020": "2 2020-12-24..2020-12-24 | ",
            "videa Marka z kola loni v létě": "video 4 2026-01-01..2026-12-31 m6,7,8 | z kola", "v 90. letech babička": "1990-01-01..1999-12-31 5 | ",
            "Anna na Vánoce": "1 12-22..12-27 | ", "s babičkou v Karlových Varech 2019": "5 Karlovy Vary 2019-01-01..2019-12-31 | ",
            "syn v 5 letech v praze v zimě": "4 60-71>4 Praha m12,1,2 | ", "v říjnu 2020 v Brně": "2020-10-01..2020-10-31 Brno | ", "z Liberce": "Liberec | "})

    def test_plain_descriptions_stay_plain(self):
        for q in ("pes na pláži", "účtenka", "tříleté dítě na hřišti", "3 roky záruka", "v písku", "květy na louce", '"Anna"', "a", "- -", '"', "\U0001F600"):
            with self.subTest(q):
                got = fq.understand(q, WORLD, datetime.date(2027, 1, 2))
                self.assertEqual((got["parts"], got["content"]), ([], q))
        self.assertEqual(brief("Petr v Písku"), "2 Písek | ")
        self.assertEqual(brief('"Anna" účtenka 2020'), "2020-01-01..2020-12-31 | Anna účtenka")

    def test_what_is_unsure_is_only_asked(self):
        hints = lambda q: [(h["kind"], h.get("ids") or h["word"]) for h in fq.understand(q, WORLD)["hints"]]     # noqa: E731
        self.assertEqual(hints("květy na louce"), [("person", [9])])
        self.assertEqual(hints("mareek na kole"), [("person", [4])])
        self.assertEqual(hints("s dcerou na pláži"), [("role", "dcera")])
        self.assertEqual(hints("Lucka na pláži"), [("role", "Lucka")])
        self.assertEqual(hints("Anna na pláži"), [])
        self.assertEqual(fq.understand("Petra", WORLD)["parts"][0]["alts"], [2])

    def test_places_of_parts_count_characters(self):
        q = "\U0001F600 Anička s Petrem ve 3 letech"
        got = fq.understand(q, WORLD)["parts"]
        self.assertEqual([q[slice(*p["at"])] for p in got], ["Anička", "s Petrem", "ve 3 letech"])
        self.assertEqual(q[slice(*got[1]["word"])], "Petrem")


class FindTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        for where, name, value in ((fp, "FILE", os.path.join(self.tmp.name, "nicks.json")), (fp.ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai"))):
            p = mock.patch.object(where, name, value)
            p.start()
            self.addCleanup(p.stop)
        d = self.dev
        d.add("Translation", [{"id": 1, "type": 4, "record_id": 1, "language": "en", "string": "Croatia"}, {"id": 2, "type": 1, "record_id": 1, "language": "en", "string": "Rovinj"},
                              {"id": 3, "type": 1, "record_id": 2, "language": "en", "string": "Pula"}])
        d.add("Location", [{"id": 1, "city_id": 1, "country_id": 1}, {"id": 2, "city_id": 2, "country_id": 1}])
        d.add("Tag", [{"id": 1, "name": "beach"}])
        d.person(1, "Anna")
        d.person(2, "Marek")
        d.photo(1, "2013-06-01 10:00:00", filename="a.jpg", location_id=1)      # Anna 3, plaz
        d.photo(2, "2013-07-01 10:00:00", filename="b.jpg", location_id=2)      # Anna 3
        d.photo(3, "2019-07-01 10:00:00", filename="c.jpg", location_id=1)      # Anna 9, plaz
        d.photo(4, "2013-07-02 10:00:00", filename="d.jpg")                     # Marek, plaz
        d.photo(5, "2013-07-03 10:00:00", filename="e.jpg")                     # oba
        d.add("TagContent", [{"id": i, "content_id": i, "tag_id": 1} for i in (1, 3, 4)])
        d.face(10, [1, 2, 3, 5], 1, 1)
        d.face(20, [4, 5], 2, 1)
        ms.sync()
        pb.put(ms, 1, "2010-05-10")
        d.calls.clear()

    def test_everything_together(self):
        got = fp.find(ms, "Anička ve 3 letech na pláži")
        self.assertEqual((got["ids"], got["named"]), ([5, 2, 1], [1]))
        self.assertEqual(got["rule"], {"all": [1], "ages": [{"people": [1], "from": 36, "to": 47}], "text": "na pláži"})
        self.assertEqual(fp.find(ms, "Anna v Chorvatsku")["ids"], [3, 2, 1])
        self.assertEqual(fp.find(ms, "Anna v Chorvatsku v Rovinji 2013")["ids"], [1])
        self.assertEqual(fp.find(ms, "Anna bez Marka")["ids"], [3, 2, 1])
        self.assertEqual(fp.find(ms, "Anna s Markem")["ids"], [5])
        both = fp.find(ms, "Anna 2013 2019")
        self.assertEqual((both["ids"], both["rule"]), ([3, 5, 2, 1], None))
        self.assertEqual(fp.find(ms, "Anna od 2014 do 2018")["ids"], [])
        self.assertEqual(self.dev.calls, [])                        # Monument se nicim neobtezuje

    def test_missing_birthday_does_not_hide_the_person(self):
        got = fp.find(ms, "Marek ve 3 letech")
        self.assertEqual((got["ids"], got["parts"][1]["people"], got["parts"][1]["unborn"]), ([5, 4], [], [2]))
        pb.put(ms, 1, None)
        got = fp.find(ms, "ve 3 letech na pláži")
        self.assertEqual((got["rule"], got["named"]), (None, [3, 4, 1]))

    def test_old_search_stays_for_plain_queries(self):
        got = fp.find(ms, "pes")
        self.assertEqual((got["parts"], "ids" in got), ([], False))
        self.assertEqual(fp.find(ms, "  ")["parts"], [])
        with mock.patch.object(ms, "CAT", None):
            self.assertEqual((fp.find(ms, "Anna")["parts"], fp.look(ms, "Anna pláž")), ([], {"hits": [], "weak": []}))

    def test_pictures_are_ranked_only_within_the_person(self):
        seen = []

        def look(q, lang="", timeout=90, ids=None):
            seen.append((q, lang, ids))
            return [[1, 4.0, 0], [2, 1.5, 0], [5, 0.2, 0]]
        with mock.patch.object(fp.ai_search, "find_look", look):
            self.assertEqual(fp.look(ms, "Anna ve 3 letech na pláži", "cs"), {"hits": [[1, 4.0, 0]], "weak": [[2, 1.5, 0]]})
            self.assertEqual(seen, [("na pláži", "cs", [5, 2, 1])])
            self.assertEqual(fp.look(ms, "Anna"), {"hits": [], "weak": []})
            self.assertEqual(len(seen), 1)

    def test_nicknames(self):
        fp.post(ms, "/api/nicks", {"person": 1, "nicks": ["dcera", " Dcera ", "Áňa  malá", "-"]})
        self.assertEqual(fp.nicks(ms), {1: ["dcera", "Áňa malá"]})
        self.assertEqual(fp.find(ms, "s dcerou")["parts"][0]["ids"], [1])
        fp.put(ms, 2, ["dcera"], more=True)
        self.assertEqual(sorted(fp.find(ms, "dcera")["ids"]), [1, 2, 3, 4, 5])
        fp.move(ms, [1, 2], 2)
        self.assertEqual(fp.nicks(ms), {2: ["dcera", "Áňa malá"]})
        for bad in ({"person": 9, "nicks": ["x"]}, {"person": 1, "nicks": "x"}, {"person": 1, "nicks": [3]}):
            self.assertRaises(fp.FindError, fp.post, ms, "/api/nicks", bad)
        with open(fp.FILE, "w") as f:
            f.write("{")
        self.assertRaises(fp.FindError, fp.put, ms, 1, ["x"])
        self.assertEqual(fp.find(ms, "Anna")["ids"], [3, 5, 2, 1])      # poskozeny soubor hledani nezastavi

    def test_phone(self):
        link = mock.Mock(app=ms, serial=lambda: "")
        got = phone_link._ask(link, {"do": "find", "q": "Anna ve 3 letech v Rovinji na pláži"})
        self.assertEqual((got["ids"], got["named"], [p["kind"] for p in got["parts"]]), ([1], [1], ["person", "age", "place"]))
        json.dumps(got)
        self.assertEqual(phone_link._ask(link, {"do": "find", "q": "pes"}), {"q": "pes", "content": "pes", "hints": [], "rule": None, "parts": []})
        self.assertEqual(phone_link._nicks(link, {"nicks": [[1, ["dcera"], 7], [2, "x", 8]]})["nicks"], [[1, ["dcera"], 7]])
        self.assertEqual(phone_link._nicks(link, {"nicks": [[1, ["stara"], 6]]})["nicks"], [[1, ["dcera"], 7]])
        for bad in ({"do": "x", "q": "a"}, {"do": "find"}):
            self.assertRaises(phone_link.LinkError, phone_link._ask, link, bad)
        self.assertRaises(phone_link.NotAllowed, phone_link._allowed, "/link/ask", {})


if __name__ == "__main__":
    unittest.main()
