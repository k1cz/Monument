"""Oprava data: ktere fotky se nabidnou, podle ceho, co se zapise a jak se to vrati."""
import calendar
import io
import json
import os
import random
import struct
import sys
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import exif_write                       # noqa: E402
import fake_monument                    # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup                        # noqa: E402
import photo_dates as pd                # noqa: E402
import test_studio                      # noqa: E402

PLAIN = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xda\x00\x02obraz\xff\xd9"


def at(text):
    return calendar.timegm(time.strptime(text, "%Y-%m-%d %H:%M:%S"))


def look(bits, contrast=50):
    return ["{:032x}".format(bits), "808080", 1.5, contrast, 0.5]


class DatesTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        for p in (mock.patch.object(pd, "FILE", os.path.join(self.tmp.name, "dates.json")), mock.patch.object(pd, "STATE", None),
                  mock.patch.object(pd, "VIEW", {"key": None, "data": None}),
                  mock.patch.object(pd, "CLEAR", {"key": None, "data": None}), mock.patch.dict(ms.LOOKS, clear=True)):
            p.start()
            self.addCleanup(p.stop)

    def writes(self):
        return [(m, p, b) for m, p, b in self.dev.calls if m != "GET"]

    def shot(self, cid):
        return ms.shot_time(ms.CAT.tables["content"][cid])

    def test_which_photos_are_suspicious(self):
        self.dev.photo(1)
        self.dev.photo(2, "2000-01-01 00:14:00")
        self.dev.photo(3, "2090-06-01 10:00:00")
        self.dev.photo(4, "1984-06-01 10:00:00")                            # sken muze byt spravne
        self.dev.photo(5, "1984-06-01 10:00:00", exposure_time=0.01)
        self.dev.photo(6, filename="IMG_20220315_101112.jpg")
        self.dev.photo(7, "2020-01-01 00:14:00")                            # opravdovy Novy rok
        self.dev.photo(8, user_id=fake_monument.OTHER)
        self.dev.photo(9, type=2)
        ms.sync()
        self.assertEqual({i["id"]: i["why"] for i in pd.overview(ms)["items"]},
                         {1: "none", 2: "reset", 3: "future", 5: "early", 6: "name"})
        pd.keep(ms, {"ids": [1, 2]})
        pd.STATE = None                                                     # po restartu si to pamatuje
        self.assertEqual({i["id"] for i in pd.overview(ms)["items"]}, {3, 5, 6})
        pd.keep(ms, {"ids": [2], "on": False})
        self.assertIn(2, {i["id"] for i in pd.overview(ms)["items"]})

    def test_similar_photos_and_neighbours(self):
        self.dev.photo(1, filename="IMG_1234.JPG", camera_id=1)
        self.dev.photo(2, "2015-05-01 10:00:00", filename="IMG_1233.JPG", camera_id=1)
        self.dev.photo(3, "2016-05-01 10:00:00", filename="IMG_1235.JPG", camera_id=2)      # jiny fotak
        self.dev.photo(4, "2014-05-01 10:00:00")
        self.dev.photo(5, "2013-05-01 10:00:00")
        self.dev.photo(6, "2013-05-01 10:00:00")
        self.dev.photo(7, filename="IMG_1240.JPG", camera_id=1)
        self.dev.photo(8, "2013-05-01 10:00:00", filename="IMG_1250.JPG", camera_id=1)
        ms.sync()
        ms.LOOKS.update({1: look(0), 4: look(0b111), 5: look((1 << 20) - 1), 6: look((1 << 40) - 1)})
        d = pd.near(ms, 1)
        self.assertEqual([(r["id"], r["why"]) for r in d["refs"]], [(4, ["copy"]), (2, ["seq"]), (5, ["look"])])
        self.assertEqual([m["id"] for m in d["mates"]], [7])
        ms.LOOKS[1] = look(0, contrast=5)                                   # jednobarevna: jen temer stejne
        self.assertEqual([r["id"] for r in pd.near(ms, 1)["refs"]], [4, 2])

    def test_content_index_is_used_when_present(self):
        self.dev.photo(1)
        for i in (2, 3):
            self.dev.photo(i, "2015-05-01 10:00:00")
        ms.sync()
        self.assertEqual(pd.near(ms, 1)["refs"], [])
        db = ai_search.open_index(pd.ai_file(ms))
        for cid, v in ((1, (1, 0)), (2, (0.6, 0.8)), (3, (0.8, 0.6)), (99, (1, 0))):
            db.execute("INSERT INTO vec(cid,kind,t,v) VALUES(?,'look',-1,?)", (cid, struct.pack("2e", *v)))
        db.commit()
        self.assertEqual([(r["id"], r["why"]) for r in pd.near(ms, 1)["refs"]], [(3, ["ai"])])
        db.execute("INSERT INTO vec(cid,kind,t,v) VALUES(4,'look',-1,?)", (struct.pack("2e", 0.9, 0.1),))   # index prubezne roste
        self.dev.photo(4, "2015-05-01 10:00:00")
        db.commit()
        ms.sync()
        self.assertEqual([r["id"] for r in pd.near(ms, 1)["refs"]], [4, 3])
        db.execute("DELETE FROM vec WHERE cid=4")
        db.execute("UPDATE meta SET v=v+1 WHERE k='gen'")
        db.commit()
        db.close()
        self.assertEqual([r["id"] for r in pd.near(ms, 1)["refs"]], [3])
        with open(pd.ai_file(ms), "wb") as f:
            f.write(b"poskozeny index" * 100)
        self.assertEqual(pd.near(ms, 1)["refs"], [])

    def test_fast_search_finds_what_a_full_comparison_would(self):
        rnd = random.Random(1)
        self.dev.photo(1)
        db = ai_search.open_index(pd.ai_file(ms))
        base = [rnd.gauss(0, 1) for _ in range(128)]
        for i in range(1, 2501):
            near = 0.5 if i % 50 == 0 else 3
            v = base if i == 1 else [b + near * rnd.gauss(0, 1) for b in base]
            size = sum(x * x for x in v) ** 0.5
            db.execute("INSERT INTO vec(cid,kind,t,v) VALUES(?,'look',-1,?)", (i, struct.pack("128e", *[x / size for x in v])))
        db.commit()
        db.close()
        self.assertEqual({i for _, i in pd.ai_similar(ms, 1)[:50]}, set(range(50, 2501, 50)))

    def test_abandoned_search_is_skipped(self):
        self.dev.photo(1)
        ms.sync()
        with mock.patch.object(pd, "near", side_effect=AssertionError):
            self.assertEqual(pd.get(ms, "/api/dates_near", {"id": "1"}, lambda: True)[1], {})
        self.assertEqual(pd.get(ms, "/api/dates_near", {"id": "1"}, lambda: False)[1]["id"], 1)

    def test_fix_with_place_and_undo(self):
        self.dev.photo(1, "2000-01-01 00:10:00")
        self.dev.photo(2, "2000-01-01 00:25:30")
        self.dev.photo(3, "2018-07-14 15:00:00", location_id=7, geo_lat=49.5, geo_lon=18.25)
        ms.sync()
        when = at("2018-07-14 15:20:00")
        r = pd.fix(ms, {"id": 1, "mates": [2], "refs": [3], "s": when, "place": 3})
        self.assertEqual((r["done"], r["failed"], r["unplaced"], r["stale"]), ([1, 2], 0, 0, False))
        self.assertEqual((self.shot(1), self.shot(2)), (when, when + 930))              # rozestup zustal
        self.assertEqual(ms.CAT.tables["content"][2]["location_id"], 7)
        self.assertEqual(self.writes(), [("PUT", "content", {"cids": [1, 2], "location_id": 7}),
                                         ("PUT", "content", {"cids": [1], "taken_at": when}),
                                         ("PUT", "content", {"cids": [2], "taken_at": when + 930})])
        self.assertEqual(pd.overview(ms)["items"], [])
        pd.STATE = None
        self.assertEqual({f["id"] for f in pd.overview(ms)["fixed"]}, {1, 2})
        r = pd.undo(ms, {"ids": [1, 2]})
        self.assertEqual((sorted(r["done"]), r["unplaced"]), ([1, 2], 2))               # misto zpatky smazat nejde
        self.assertEqual((self.shot(1), self.shot(2)), (at("2000-01-01 00:10:00"), at("2000-01-01 00:25:30")))
        self.assertEqual(pd.overview(ms)["fixed"], [])

    def test_undated_photos_keep_their_order(self):
        for i, n in ((1, "DSC_0102.jpg"), (2, "DSC_0101.jpg"), (3, "DSC_0103.jpg")):
            self.dev.photo(i, filename=n)
        ms.sync()
        when = at("2010-03-04 05:06:07")
        pd.fix(ms, {"id": 1, "mates": [2, 3], "s": when})
        self.assertEqual([self.shot(i) for i in (2, 1, 3)], [when - 1, when, when + 1])
        # prazdne datum zarizeni zapsat neumi: rict to a nechat puvodni hodnoty ulozene
        with self.assertRaisesRegex(pd.DateError, "prázdné datum"):
            pd.undo(ms, {"ids": [1]})
        self.assertEqual(len(pd.overview(ms)["fixed"]), 3)

    def test_refused_change_leaves_no_trace(self):
        self.dev.photo(1)
        ms.sync()
        for code in (400, 0):
            with mock.patch.object(ms, "dev_json", side_effect=lambda path, method="GET", *a, _r=ms.dev_json, **kw:
                                   (code, {"message": "Ne"}) if method == "PUT" else _r(path, method, *a, **kw)):
                with self.assertRaisesRegex(pd.DateError, "Ne"):
                    pd.fix(ms, {"id": 1, "s": at("2010-03-04 05:06:07")})
            self.assertEqual(pd.overview(ms)["fixed"], [])
        for s in (None, 100, int(time.time()) + 10 * 86400, True):
            with self.assertRaises(pd.DateError):
                pd.fix(ms, {"id": 1, "s": s})
        self.assertEqual(self.writes(), [])

    def test_refused_place_does_not_cost_the_date(self):
        """Skutecne zarizeni (firmware 3.3.5) odmita location_id chybou 400 Validation error."""
        self.dev.photo(1)
        self.dev.photo(2, "2018-07-14 15:00:00", location_id=7, geo_lat=49.5, geo_lon=18.25)
        ms.sync()

        def refuse(path, method="GET", body=None, *a, _r=ms.dev_json, **kw):
            return (400, {"message": "Validation error"}) if method == "PUT" and "location_id" in body else \
                _r(path, method, body, *a, **kw)
        with mock.patch.object(ms, "dev_json", side_effect=refuse):
            r = pd.fix(ms, {"id": 1, "refs": [2], "s": at("2018-07-14 15:00:00"), "place": 2})
        self.assertEqual((r["done"], r["failed"], r["unplaced"], r["stale"]), ([1], 0, 1, False))
        self.assertEqual(self.shot(1), at("2018-07-14 15:00:00"))
        entry = pd.state()["fixed"][1]          # poloha zustane aspon pro EXIF pri exportu
        self.assertEqual((entry["loc"], tuple(entry["pos"])), (None, (49.5, 18.25)))

    def test_lost_answer_is_recognized(self):
        self.dev.photo(1)
        ms.sync()

        def lost(path, method="GET", *a, _r=ms.dev_json, **kw):
            out = _r(path, method, *a, **kw)
            return (0, {"message": "timeout"}) if method == "PUT" else out
        with mock.patch.object(ms, "dev_json", side_effect=lost):
            self.assertEqual(pd.fix(ms, {"id": 1, "s": at("2010-03-04 05:06:07")})["done"], [1])
        self.assertEqual(len(pd.overview(ms)["fixed"]), 1)

    def test_damaged_state_is_not_overwritten(self):
        self.dev.photo(1)
        ms.sync()
        with open(pd.FILE, "w") as f:
            f.write("{")
        with self.assertRaisesRegex(pd.DateError, "poškozený"):
            pd.fix(ms, {"id": 1, "s": at("2010-03-04 05:06:07")})
        with open(pd.FILE) as f:
            self.assertEqual(f.read(), "{")
        self.assertEqual(self.writes(), [])

    def test_export_writes_the_fixed_date_once(self):
        with mock.patch.object(fake_monument, "image", lambda cid, size="tn": PLAIN):
            for i in (1, 2):
                self.dev.photo(i, filesize=len(PLAIN))
            ms.sync()
            when = at("2010-03-04 05:06:07")
            pd.fix(ms, {"id": 1, "s": when})
            out = os.path.join(self.tmp.name, "out")

            def export():
                job = ms.new_export_job(out)
                ms.export_worker(job, [1, 2], False)
                self.assertEqual(job["errors"], [])
                return job["ok"], job["skip"]
            os.makedirs(out)
            with open(os.path.join(out, "p1.jpg"), "wb") as f:       # export z doby pred opravou
                f.write(PLAIN)
            self.assertEqual(export(), (2, 0))
            self.assertEqual(export(), (0, 2))
        self.assertEqual(sorted(os.listdir(out)), ["p1.jpg", "p1_1.jpg", "p2.jpg"])
        with open(os.path.join(out, "p1_1.jpg"), "rb") as f:
            self.assertEqual(pc_backup._exif_date(f.read()), "2010:03:04 05:06:07")
        with open(os.path.join(out, "p2.jpg"), "rb") as f:
            self.assertEqual(f.read(), PLAIN)

    def test_backwards_names_with_a_counter(self):
        """010520071917: den, mesic, rok a pocitadlo (Nokia); hodinu urci sousedi z tehoz dne."""
        self.dev.photo(1, filename="010520071917.jpg")
        self.dev.photo(2, "2007-05-01 18:34:00", filename="010520071916.jpg")
        self.dev.photo(3, "2007-05-01 18:38:00", filename="010520071920.jpg")
        self.dev.photo(4, filename="230620070815.jpg")
        self.dev.photo(5, filename="99992007.jpg")
        ms.sync()
        c = {x["id"]: x for x in pd.overview(ms)["clear"]}
        self.assertEqual((c[1]["s"], c[1]["src"], c[1]["ref"], c[1]["rough"]), (at("2007-05-01 18:35:00"), "name", 2, False))
        self.assertEqual((c[4]["s"], c[4]["rough"]), (at("2007-06-23 12:00:00"), True))     # pocitadlo neni cas
        self.assertNotIn(5, c)
        self.assertEqual(pd.near(ms, 1)["guess"]["s"], c[1]["s"])

    def test_backwards_names_with_a_time(self):
        self.dev.photo(1, filename="010520071917.jpg")
        self.dev.photo(2, "2007-05-20 08:15:30", filename="200520070815.jpg")
        self.dev.photo(3, "2007-05-02 09:20:00", filename="020520070920.jpg")
        self.dev.photo(4, "2007-05-03 09:20:00", filename="030520070920.jpg")
        ms.sync()
        c, = pd.overview(ms)["clear"]
        self.assertEqual((c["s"], c["rough"]), (at("2007-05-01 19:17:00"), False))

    def test_unsure_day_and_month_is_asked(self):
        self.dev.photo(1, filename="01052007.jpg")
        self.dev.photo(2, "2007-01-05 10:00:00")
        ms.sync()
        self.assertEqual(pd.overview(ms)["clear"], [])
        g = pd.near(ms, 1)["guess"]
        self.assertEqual((g["s"], g["alt"], g["sure"]), (at("2007-05-01 12:00:00"), [at("2007-01-05 12:00:00")], False))
        ms.LOOKS.update({1: look(0), 2: look(1)})                           # podobna fotka rozhodne
        ms.LOOKS_REV += 1
        self.assertEqual([x["s"] for x in pd.overview(ms)["clear"]], [at("2007-01-05 10:00:00")])

    def test_similar_photo_against_the_name(self):
        self.dev.photo(1, filename="23052007.jpg")
        self.dev.photo(2, "2011-01-05 10:00:00")
        ms.sync()
        ms.LOOKS.update({1: look(0), 2: look(1)})
        self.assertEqual(pd.overview(ms)["clear"], [])
        self.assertEqual(pd.near(ms, 1)["guess"]["sure"], False)

    def test_clear_cases_are_fixed_together(self):
        self.dev.photo(1, filename="IMG_0101.jpg")
        self.dev.photo(2, "2012-03-04 10:00:00", filename="IMG_0100.jpg")
        self.dev.photo(3, "2012-03-04 10:10:00", filename="IMG_0102.jpg")
        self.dev.photo(4, filename="a.jpg")
        self.dev.photo(5, "2015-06-07 08:00:00", filename="b.jpg", location_id=7)
        self.dev.add("Translation", [{"id": 1, "type": 1, "record_id": 1, "language": "en", "string": "Rovinj"}])
        self.dev.add("Location", [{"id": 7, "city_id": 1}])
        ms.sync()
        ms.LOOKS.update({4: look(0), 5: look(1)})
        c = pd.overview(ms)["clear"]
        self.assertEqual([(x["id"], x["s"], x["src"], x["from"]) for x in c],
                         [(1, at("2012-03-04 10:05:00"), "seq", None), (4, at("2015-06-07 08:00:00"), "copy", 5)])
        with self.assertRaisesRegex(pd.DateError, "změnily"):
            pd.fix_many(ms, {"items": [{"id": 1, "s": 5000000}]})
        self.assertEqual(self.writes(), [])
        r = pd.fix_many(ms, {"items": [{"id": x["id"], "s": x["s"]} for x in c]})
        self.assertEqual((sorted(r["done"]), r["failed"], r["unplaced"]), ([1, 4], 0, 0))
        self.assertEqual(ms.CAT.tables["content"][4]["location_id"], 7)
        self.assertEqual((pd.overview(ms)["clear"], len(pd.overview(ms)["fixed"])), ([], 2))

    def test_series_from_the_library(self):
        """Serie bez data i s datem, ktere samo podezrele neni; vrati se cela."""
        for i in (1, 2, 3):
            self.dev.photo(i, filename="P101000{}.JPG".format(i))
        self.dev.photo(4, "2015-05-01 10:00:00", filename="P1010004.JPG")
        self.dev.photo(5, "2015-05-01 10:10:00", filename="P1010006.JPG")
        self.dev.photo(6, filename="P1010005.JPG")
        self.dev.photo(9, user_id=fake_monument.OTHER)
        ms.sync()
        r = pd.hints(ms, {"ids": [1, 4, 6]})
        self.assertEqual((r["bad"], [(h["id"], h["s"], h["src"]) for h in r["hints"]]), ([1, 6], [(6, at("2015-05-01 10:05:00"), "seq")]))
        self.assertEqual(r["named"], [])
        start = at("2005-11-12 20:00:00")
        for items in ([], [{"id": 1, "s": None}], [{"id": 1, "s": 5}], [{"id": 1, "s": int(time.time()) + 200000}],
                      [{"id": 1, "s": start}, {"id": 9, "s": start}]):
            with self.assertRaises(pd.DateError):
                pd.set_dates(ms, {"items": items})
        self.assertEqual(self.writes(), [])
        want = {1: start, 2: start, 3: start + 60, 4: start + 120}
        r = pd.set_dates(ms, {"items": [{"id": i, "s": s} for i, s in want.items()]})
        self.assertEqual((sorted(r["done"]), r["failed"], r["stale"]), ([1, 2, 3, 4], 0, False))
        self.assertEqual({i: self.shot(i) for i in want}, want)
        self.assertEqual(len(self.writes()), 3)
        self.assertEqual(pd.record(ms.CAT.tables["content"][4])["old"]["s"], at("2015-05-01 10:00:00"))
        self.assertIn(4, pd.undo(ms, {"ids": [1, 2, 3, 4]})["done"])
        self.assertEqual(self.shot(4), at("2015-05-01 10:00:00"))

    def test_http(self):
        self.dev.photo(1)
        ms.sync()
        self.assertEqual(json.loads(json.dumps(pd.get(ms, "/api/dates", {})[1]))["items"][0]["id"], 1)
        self.assertIn("datesPage", pd.get(ms, "/dates.js", {})[1])
        self.assertIn("seriesDlg", pd.get(ms, "/series.js", {})[1])
        self.assertIsNone(pd.get(ms, "/api/jine", {}))
        self.assertIsNone(pd.post(ms, "/api/jine", {}))
        with self.assertRaises(pd.DateError):
            pd.post(ms, "/api/dates", {"do": "smazat"})


class ExifTest(unittest.TestCase):
    WHEN = at("2018-07-14 15:20:01")

    def test_plain_jpeg(self):
        out = exif_write.stamp(PLAIN, self.WHEN, (-49.5, 18.25))
        self.assertEqual(pc_backup._exif_date(out), "2018:07:14 15:20:01")
        self.assertTrue(out.endswith(PLAIN[8:]))
        for bad in (b"", b"\x89PNG", b"\xff\xd8\xff\xe1\xff\xff"):
            with self.assertRaises(ValueError):
                exif_write.stamp(bad, self.WHEN)

    def test_other_values_survive(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow neni nainstalovany")
        for order in ("<", ">"):
            exif = Image.Exif()
            exif.endian = order
            exif[0x010F], exif[0x0132] = "Vyrobce", "2000:01:01 00:00:00"
            exif.get_ifd(0x8769).update({0x9003: "2000:01:01 00:00:00", 0x9011: "+05:00", 0x829A: 0.01, 0x927C: b"tajne" * 9})
            buf = io.BytesIO()
            Image.new("RGB", (40, 30), "red").save(buf, "JPEG", exif=exif)
            out = exif_write.stamp(exif_write.stamp(buf.getvalue(), 0, (49.5, -18.25)), self.WHEN, (1, 1))
            new = Image.open(io.BytesIO(out)).getexif()
            sub, gps = new.get_ifd(0x8769), new.get_ifd(0x8825)
            self.assertEqual((new[0x010F], new[0x0132]), ("Vyrobce", "2018:07:14 15:20:01"))
            self.assertEqual((sub[0x9003], sub[0x9004]), ("2018:07:14 15:20:01",) * 2)
            self.assertEqual((float(sub[0x829A]), sub[0x927C], 0x9011 in sub), (0.01, b"tajne" * 9, False))
            self.assertEqual((gps[1], gps[2], gps[3], gps[4]), ("N", (49, 30, 0), "W", (18, 15, 0)))    # prvni poloha zustala
            self.assertEqual(Image.open(io.BytesIO(out)).tobytes(), Image.open(buf).tobytes())


if __name__ == "__main__":
    unittest.main()
