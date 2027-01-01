"""Ke schvaleni: co se do seznamu dostane a ze porucha jednoho druhu neskryje ostatni."""
import os
import re
import sys
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import approve                          # noqa: E402
import monument_studio as ms            # noqa: E402
import photo_dates as pd                # noqa: E402
import photo_turns as pt                # noqa: E402
import test_turns                       # noqa: E402


class ApproveTest(test_turns.TurnsTest):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(pd, "FILE", os.path.join(self.tmp.name, "dates.json")), mock.patch.object(pd, "STATE", None),
                  mock.patch.object(pd, "VIEW", {"key": None, "data": None}), mock.patch.object(ms.file_fix, "FIXER", None),
                  mock.patch.object(pd, "CLEAR", {"key": None, "data": None})):
            p.start()
            self.addCleanup(p.stop)

    def test_only_clear_suggestions_wait_for_approval(self):
        self.dev.photo(5, filename="IMG_20220315_101112.jpg")
        self.dev.photo(6, filename="scan.jpg")
        ms.sync()
        self.judged(_1=(90, .99), _2=(180, .99), _3=(90, .8))
        calls = len(self.dev.calls)
        got = approve.overview(ms)
        self.assertEqual(([x["id"] for x in got["dates"]["clear"]], got["dates"]["other"]), ([5], 1))
        self.assertEqual((got["turns"]["clear"], got["turns"]["other"]), ([{"id": 1, "deg": 90}], 2))
        self.assertEqual(len(self.dev.calls), calls)
        pt.post(ms, "/api/turns", {"do": "confirm", "turn": [], "keep": [1]})
        pd.keep(ms, {"ids": [5]})
        got = approve.overview(ms)
        self.assertEqual((got["dates"]["clear"], got["turns"]["clear"]), ([], []))

    def test_one_broken_kind_does_not_hide_the_others(self):
        self.judged(_1=(90, .99))
        with open(pd.FILE, "w", encoding="utf-8") as f:
            f.write("{")
        got = approve.overview(ms)
        self.assertIn("dates.json", got["dates"]["error"])
        self.assertEqual(len(got["turns"]["clear"]), 1)

    def test_page_has_english_texts(self):
        page = approve.get(ms, "/approve.js")[1]
        known = set(re.findall(r"'((?:[^'\\]|\\.)*)':'", page + ms.INDEX_HTML + ms.file_fix.JS + pd.JS + pt.JS))
        used = set(re.findall(r"\b(?:tf?|say|act|ask)\('([^']+)'", page))
        self.assertGreater(len(used), 30)
        self.assertEqual(sorted(used - known), [])


for name in dir(test_turns.TurnsTest):      # zdedit jen pripravu, ne cizi testy
    if name.startswith("test_"):
        setattr(ApproveTest, name, None)
del name
