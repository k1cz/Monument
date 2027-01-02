"""Razitka ve fotkach: co je razitko, co ne, co chrani cizi praci, a cesta od knihovny po ulozenou kopii."""
import os
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import approve                          # noqa: E402
import exif_write                       # noqa: E402
import monument_studio as ms            # noqa: E402
import photo_dates                      # noqa: E402
import photo_edit                       # noqa: E402
import stamps                           # noqa: E402
import test_edit                        # noqa: E402

try:
    import cv2                          # noqa: F401
    import numpy as np
    from PIL import Image
except ImportError:                     # jsou jen v ai-env/
    np = None

NOW = 1798800000                        # 1. 1. 2027
WORKER = test_edit.WORKER.replace('if kind == "cut":', '''if kind == "stamps":
    print(json.dumps({"phase": "done", "strokes": [{"r": .02, "p": [[.1, .9], [.3, .9]]}], "texts": ["24.12.2004"],
                      "dates": [[1103889600, False]], "skip": None}), flush=True)
    sys.exit()
if kind == "cut":''')


def day(s):
    return [time.strftime("%Y-%m-%d %H:%M", time.gmtime(t)) for t, _ in stamps.read_dates(s, NOW)]


class WordsTest(unittest.TestCase):
    def test_what_a_line_means(self):
        for kind, lines in {"camera": ["AI QUAD CAMERA", "AÍ QUADCAMERA", "Shot on Galaxy S25", "SHOT ON MI 9T"],
                            "phone": ["REDMINOTE8 PRO", "O REDMI NOTE 8 PRO", "Galaxy S20+", "POCO X4 PRO 5G | JANA"],
                            "app": ["FaceApp", "PHOTOTAG", "Made with InShot"], "date": ["24122004", "'98 7 15"],
                            "foreign": ["*NÁHLED*NAHLED*NÁHI", "www.fotograf.cz", "© Jan Novák", "shutterstock", "Jan Novák Photography", "Foto: Novák", "@janafoti"],
                            "ai": ["Obsah generovaný pomocí Al"],
                            None: ["SAMSUNG", "GALAXY-BIMEQ", "20:36:22", "made with love", "CAMERA", "24.31.2019", "MOTOR", "shot five hostages"]}.items():
            for s in lines:
                with self.subTest(s):
                    self.assertEqual(stamps.line_kind(s), kind)

    def test_dates(self):
        self.assertEqual(day("24.12.2004"), ["2004-12-24 12:00"])
        self.assertEqual(day("12/24/04"), ["2004-12-24 12:00"])
        self.assertEqual(day("15.6.201311:06"), ["2013-06-15 11:06"])
        self.assertEqual(day("2004-03-05 9:07 PM"), ["2004-03-05 21:07"])
        self.assertEqual(day("5.7.2023")[:2], ["2023-07-05 12:00", "2023-05-07 12:00"])     # cesky poradek prvni
        self.assertEqual(day("'98 7 15"), ["1998-07-15 12:00"])
        self.assertEqual(day("24.12.2031") + day("198715") + day("120:36:271"), [])

    def test_photo(self):
        yes = lambda *lines, dated=True: stamps.has_stamp(list(lines), dated)
        self.assertTrue(yes("88", "REDMI NOTE 8 PRO", "AI QUAD CAMERA"))
        self.assertTrue(yes("Galaxy S20+"))
        self.assertFalse(yes("Galaxy S23 Ultra", "Galaxy S25 Ultra", "Galaxy S24+", "akce"))      # letak
        self.assertFalse(yes("16.09.2023"))             # dres; datum se bere jen u fotky bez fotaku nebo data
        self.assertTrue(yes("16.09.2023", dated=False))
        self.assertFalse(yes("Galaxy S20+", "www.fotograf.cz"))
        self.assertFalse(yes("Novakovi", "Galaxy S20+", "Novakovi", "Novakovi", "AI QUAD CAMERA"))  # dlazdice pres celou fotku


class LibraryTest(test_edit.EditTest):
    """Dedi pripravu z test_edit; jeho testy se tu znovu nepousteji."""

    def setUp(self):
        super().setUp()
        with open(photo_edit.WORKER, "w", encoding="utf-8") as f:
            f.write(WORKER)
        for p in (mock.patch.object(ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai")),
                  mock.patch.object(stamps, "FILE", os.path.join(self.tmp.name, "stamps.json")), mock.patch.object(stamps, "STATE", None),
                  mock.patch.object(stamps, "FOUND", {"key": None, "data": None}),
                  mock.patch.object(photo_dates, "FILE", os.path.join(self.tmp.name, "stamp-dates.json")), mock.patch.object(photo_dates, "STATE", None)):
            p.start()
            self.addCleanup(p.stop)

    def read(self, texts):
        vers = {i: v for i, _, v in ms.ai_items()[0]}
        db = ai_search.open_index(ai_search.db_file())
        with db:
            for i, lines in texts.items():
                db.execute("INSERT OR REPLACE INTO done VALUES(?,'text',?,1,1)", (i, vers[i]))
                db.execute("INSERT INTO txt(cid,kind,t,body) VALUES(?,'text',-1,?)", (i, "\n".join(lines)))
        db.close()

    def test_list_decisions_and_changed_file(self):
        for i in range(10, 15):
            self.dev.photo(i, "2020-05-{} 10:00:00".format(i), camera_id=9)
        ms.sync()
        self.assertEqual((stamps.lists(ms)["stamps"], stamps.lists(ms)["unread"]), ([], 7))
        self.read({10: ["Galaxy S20+"], 11: ["REDMI NOTE 8 PRO", "AI QUAD CAMERA"], 12: ["NÁHLED"], 13: ["16.09.2023"]})
        calls = len(self.dev.calls)
        d = stamps.lists(ms)
        self.assertEqual((d["stamps"], d["stamped"], d["unread"]), ([11, 10], [], 3))
        self.assertEqual(approve.overview(ms)["stamps"], 2)
        stamps.post(ms, "/api/stamps", {"id": 10, "do": "no"})
        stamps.post(ms, "/api/stamps", {"id": 11, "do": "done"})
        stamps.STATE = None                     # po restartu Studia
        self.assertEqual((stamps.lists(ms)["stamps"], stamps.lists(ms)["stamped"]), ([], [11]))
        self.assertRaises(ValueError, stamps.post, ms, "/api/stamps", {"id": 11, "do": "smazat"})
        self.assertEqual(len(self.dev.calls), calls)        # zarizeni se na nic neptalo
        ms.CAT.tables["content"][10]["checksum"] = "jina"   # pod stejnym cislem je jina fotka
        self.assertEqual(stamps.lists(ms)["stamps"], [10])

    def test_cleanup_page_gets_sizes_from_both_lists(self):
        for i in (20, 21, 22):
            self.dev.photo(i, "2020-05-{} 10:00:00".format(i), camera_id=9, checksum="jina" if i == 22 else "stejna")
        ms.sync()
        self.read({22: ["Galaxy S20+"]})
        page = mock.Mock()
        ms.Handler._get(page, "/api/cleanup", {})
        code, d = page._send.call_args[0]
        self.assertEqual((code, d["stamps"], [sorted(g["ids"]) for g in d["copies"]]), (200, [22], [[20, 21]]))
        self.assertLessEqual({20, 21, 22}, set(d["info"]))

    def test_strokes_and_a_date_fixed_in_the_open_editor_reaches_the_copy(self):
        self.dev.photo(20, filename="sken.jpg")
        ms.sync()
        out = os.path.join(self.tmp.name, "out")
        os.makedirs(out)
        for cid, undated in ((1, False), (20, True)):
            jid = self.open(cid)
            photo_edit.post(ms, "/api/edit", {"do": "stamps", "job": jid})
            got = self.wait(jid, "stamps", ("done", "error"))
            self.assertEqual((got["texts"], len(got["strokes"]), got["undated"]), (["24.12.2004"], 1, undated))
        photo_dates.fix(ms, {"id": 20, "mates": [], "refs": [], "s": got["dates"][0][0]})
        path = photo_edit.save(ms, {"job": jid, "to": "folder", "dir": out}, test_edit.jpeg(20, 10))["path"]
        with open(path, "rb") as f:
            self.assertEqual(exif_write.taken(f.read()), "2004:12:24 12:00:00")


for name in dir(test_edit.EditTest):
    if name.startswith("test_"):
        setattr(LibraryTest, name, None)


@unittest.skipUnless(np, "numpy and OpenCV are only in ai-env")
class PlaceTest(unittest.TestCase):
    def find(self, *lines, icon=False, size=(1600, 1200), glow=None):
        """lines = (text, x0, y0, x1, y1); cteni textu se nahradi, poloha a tahy se pocitaji doopravdy."""
        import stamp_find
        a = np.full((size[1], size[0], 3), 90, np.uint8)
        if icon:
            a[1095:1150, 40:70] = 240
        if glow:
            x0, y0, x1, y1 = glow
            a[y0 + 8:y1 - 8:4, x0:x1] = (255, 130, 20)
        rows = [stamp_find.Line(s, np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]], float)) for s, x0, y0, x1, y1 in lines]
        with mock.patch.object(stamp_find, "read", lambda *a: rows):
            return stamp_find.find(Image.fromarray(a))

    def test_whole_stamp_with_its_icon_and_nothing_from_the_scene(self):
        import edit_worker
        got = self.find(("REDMI NOTE 8 PRO", 92, 1086, 384, 1120), ("AI QUAD CAMERA", 92, 1124, 350, 1158), ("KELLYS", 700, 560, 900, 620),
                        ("HOTEL", 1300, 1100, 1400, 1130), icon=True)
        self.assertEqual(got["texts"], ["REDMI NOTE 8 PRO", "AI QUAD CAMERA"])
        m = edit_worker.brushed((1600, 1200), got["strokes"])
        self.assertTrue(m[1095:1150, 40:70].all() and m[1090:1155, 95:345].all())
        self.assertFalse(m[:1000].any() or m[:, 500:].any())
        got = self.find(("REDMI NOTE 8 PRO", 132, 1086, 424, 1120), ("AI QUAD CAMERA", 132, 1124, 390, 1158))      # znacka splyva s oblohou
        self.assertTrue(edit_worker.brushed((1600, 1200), got["strokes"])[1100:1145, 50:110].all())

    def test_what_is_left_alone(self):
        box = (60, 1100, 300, 1140)
        self.assertEqual(self.find(("Galaxy S20+", *box), ("NÁHLED", 500, 500, 900, 560))["skip"], "foreign")
        self.assertEqual(self.find(("Obsah generovaný pomocí AI", *box))["skip"], "ai")
        for line in (("Galaxy S20+", 700, 560, 900, 620), ("Jana Nováková", *box), ("198715", *box)):
            self.assertEqual((self.find(line)["strokes"], self.find(line)["skip"]), ([], None))

    def test_bare_digits_count_only_when_they_glow(self):
        box = (1200, 1100, 1400, 1140)
        self.assertEqual(len(self.find(("198715", *box), glow=box)["strokes"]), 2)      # precetlo se dvakrat


if __name__ == "__main__":
    unittest.main()
