"""Narozeniny, vsechny obliceje cloveka a kontrola, jestli k nemu patri: co se oznaci, co se posle Monumentu a co jen zapamatuje."""
import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import people_ages as pa                # noqa: E402
import people_births as pb              # noqa: E402
import people_marks                     # noqa: E402
import people_match as pm               # noqa: E402
import phone_link                       # noqa: E402
import test_people                      # noqa: E402

np, pw = test_people.np, getattr(test_people, "pw", None)


class AgesTest(unittest.TestCase):
    """Dva sourozenci, Alena (1) a Bara (2); oblicej 30 a fotka 40 jsou ve skutecnosti Bara, ale patri k Alene."""
    setUp, pretend = test_people.MatchTest.setUp, test_people.MatchTest.pretend

    def library(self):
        self.truth = {}
        self.dev.person(1, "Alena")
        self.dev.person(2, "Bara")
        for i in range(1, 25):
            self.dev.photo(i, "20{:02d}-0{}-01 10:00:00".format(10 + i // 4, 1 + 2 * (i % 4)))
            self.truth[i] = 1 + i % 2
            self.dev.face(100 + i, [i], self.truth[i], 1)
        for i in (30, 31, 40, 41, 42):
            self.dev.photo(i, "2013-06-{} 10:00:00".format(i - 20))
            self.truth[i] = 1 if i > 40 else 2
        self.dev.face(130, [30, 31], 1, 1)
        self.dev.face(140, [40, 41, 42], 1, 1)
        ms.sync()
        for i in self.truth:
            ms.get_thumb(i)

    def check(self, start=False):
        end, out = time.time() + 10, pa.state(ms, start)
        while out["busy"]:
            self.assertLess(time.time(), end)
            time.sleep(0.01)
            out = pa.state(ms)
        return out

    def writes(self):
        return [c for c in self.dev.calls if c[0] != "GET"]

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_sibling_is_found_and_moved(self):
        self.library()
        self.pretend()
        out = self.check()
        got = {(x["person"], x["face"]): x for x in out["items"]}
        self.assertEqual({k: (x["ids"], x["whole"], x["other"], x["sure"]) for k, x in got.items()},
                         {(1, 130): ([30, 31], True, 2, True), (1, 140): ([40], False, 2, True)})
        self.assertEqual(out["people"], {1: [17, 17], 2: [12, 12]})
        self.assertEqual(self.truth[got[1, 130]["own"]["cid"]], 1)
        self.assertEqual(self.truth[got[1, 130]["ref"]["cid"]], 2)
        rows = pa.faces(ms, 1)
        self.assertEqual(({f["f"] for f in rows if f["odd"]}, max(rows, key=lambda f: f["gap"])["f"]), ({130, 140}, 130))
        self.assertEqual({p["cid"] for p in pa.photos(ms, 1, 140) if p["odd"]}, {40})
        # cely oblicej jde presunout v Monumentu, jednu fotku jen odebrat a oznacit u nas
        self.assertEqual(pa.change(ms, {"person": 1, "to": 2, "faces": [130]})["marked"], 0)
        self.assertEqual(ms.CAT.tables["face"][130]["person_id"], 2)
        self.assertEqual(pa.change(ms, {"person": 1, "to": 2, "face": 140, "ids": [40]})["marked"], 1)
        self.assertEqual(people_marks.shown(ms), {(2, 40)})
        people = {p["id"]: set(p["ids"]) for p in ms.view_library()["people"]}
        self.assertTrue({30, 31, 40} <= people[2] and {41, 42} <= people[1] and not {30, 31, 40} & people[1])
        out = pa.state(ms)
        self.assertEqual(out["items"], [])
        self.assertEqual(self.check(True)["items"], [])

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_what_was_called_right_stays_quiet_and_can_come_back(self):
        self.library()
        self.pretend()
        self.check()
        calls = len(self.writes())
        pa.act(ms, {"do": "fine", "person": 1, "ids": [30, 31]})
        self.assertEqual([x["face"] for x in pa.state(ms)["items"]], [140])
        pa.act(ms, {"do": "back", "person": 1, "ids": [30, 31]})
        self.assertEqual(len(pa.state(ms)["items"]), 2)
        self.assertEqual(len(self.writes()), calls)

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_nobody_is_moved_to_someone_not_born_yet(self):
        self.library()
        self.pretend()
        pb.put(ms, 2, "2014-01-01")
        items = self.check()["items"]
        self.assertEqual([x for x in items if x["other"] == 2], [])
        self.assertTrue(all(x["before"] for x in items if x["person"] == 2))
        self.assertIn(7, [i for x in items if x["person"] == 2 for i in x["ids"]])      # 2011, tri roky pred narozenim

    def test_photo_from_before_birth_needs_no_model(self):
        self.library()
        pb.put(ms, 1, "2010-06-01")
        with mock.patch.object(pm, "ready", return_value=False):
            out = pa.state(ms)
        self.assertEqual((out["ready"], {(x["person"], x["before"]) for x in out["items"]}), (False, {(1, True)}))
        early = [i for i in range(2, 25, 2) if ms.shot_time(ms.CAT.tables["content"][i]) < 1275350400 - 86400]
        self.assertEqual([i for x in out["items"] for i in x["ids"]], early)

    def test_removed_face_is_rejected_with_another_confirmed_one(self):
        self.library()
        self.assertTrue(pa.change(ms, {"person": 1, "to": None, "faces": [102, 130]})["ok"])
        method, path, body = [c for c in self.writes() if "person" in c[1]][-1][:3]
        self.assertEqual((method, body["rejectFaceIds"]), ("PUT", [102, 130]))
        self.assertNotIn(body["acceptFaceIds"][0], (102, 130))
        self.assertEqual(ms.CAT.tables["face"][130]["status"], ms.FACE_REJECTED)
        self.assertRaises(pa.AgeError, pa.change, ms, {"person": 1, "faces": [130]})

    def test_refused_change_falls_back_to_the_photos(self):
        self.library()
        self.dev.fail_reject = True
        self.assertTrue(pa.change(ms, {"person": 1, "faces": [130]})["ok"])
        self.assertFalse({30, 31} & set(ms.view_library()["people"][0]["ids"] + ms.view_library()["people"][1]["ids"]))
        real = ms.run_op
        with mock.patch.object(ms, "run_op", side_effect=lambda p: (_ for _ in ()).throw(ms.OpError("x")) if p["op"] == "person_add" else real(p)):
            self.assertEqual(pa.change(ms, {"person": 1, "to": 2, "faces": [140]})["marked"], 3)
        self.assertEqual(people_marks.shown(ms), {(2, 40), (2, 41), (2, 42)})

    def test_second_face_of_the_same_person_in_the_photo_is_kept(self):
        self.library()
        self.dev.face(150, [40], 1, 1)
        ms.sync()
        pa.change(ms, {"person": 1, "to": 2, "face": 140, "ids": [40]})
        self.assertEqual(people_marks.shown(ms), {(1, 40), (2, 40)})

    def test_bad_requests(self):
        self.library()
        for bad in ({"person": 1, "to": 1, "faces": [130]}, {"person": 9, "faces": [130]}, {"person": 1, "faces": []}, {"person": 1, "ids": ["x"]},
                    {"person": 1, "to": 9, "faces": [130]}, {"person": 2, "faces": [130]}, {"person": 1}):
            self.assertRaises(pa.AgeError, pa.change, ms, bad)
        self.assertEqual([c for c in self.writes() if "person" in c[1]], [])

    def test_birthday_is_kept_shared_and_moved(self):
        self.library()
        self.assertRaises(pb.BirthError, pb.put, ms, 1, "2015-02-30")
        self.assertRaises(pb.BirthError, pb.put, ms, 1, "2999-01-01")
        self.assertRaises(pb.BirthError, pb.put, ms, 9, "2015-02-03")
        pb.put(ms, 1, "2015-02-03")
        self.assertEqual({p["id"]: p["b"] for p in ms.view_library()["people"]}, {1: "2015-02-03", 2: None})
        at = pb.share(ms, [])[0][2]
        self.assertEqual(pb.share(ms, [[1, "2001-01-01", at - 1], [2, "2016-01-01", 5], [3, "nonsense", 5], "x"]), [[1, "2015-02-03", at], [2, "2016-01-01", 5]])
        pb.confirm(ms, [(2, 7)], True)
        pb.move(ms, [1, 2], 1)
        self.assertEqual((pb.days(ms), pb.fine(ms)), ({1: "2015-02-03"}, {(1, 7)}))
        pb.copy(ms, 7, 70)
        self.assertIn((1, 70), pb.fine(ms))
        pb.put(ms, 1, None)
        self.assertEqual((pb.days(ms), pb.share(ms, [[1, "2001-01-01", at]])[0][1]), ({}, None))     # stary udaj z telefonu se nevrati
        with open(pb.FILE, "w") as f:
            f.write("{")
        self.assertEqual(len(ms.view_library()["people"]), 2)
        self.assertRaises(pb.BirthError, pb.put, ms, 1, "2015-02-03")

    def test_phone(self):
        self.library()
        link = mock.Mock(app=ms, serial=lambda: "")
        ask = lambda do, **p: phone_link._ages(link, dict(p, do=do))
        self.assertEqual(ask("born", born=[[1, "2012-03-01", 7]]), {"born": [[1, "2012-03-01", 7]]})
        self.assertEqual(ask("change", person=1, to=2, faces=[130]), {"marked": 0, "late": False})
        with mock.patch.object(ms.WATCH, "holds", lambda: True):
            self.assertEqual(ask("change", person=1, faces=[140]), {"failed": "down"})
        with mock.patch.object(pm, "ready", return_value=False):
            out = ask("state")
        self.assertEqual((out["ready"], {x["person"] for x in out["items"]}), (False, {1}))
        json.dumps([out, ask("faces", person=1), ask("photos", person=1, face=140)])
        for bad in ({"do": "setup"}, {"do": "change", "person": 9, "faces": [1]}, {"do": "born", "born": 3}):
            self.assertRaises(phone_link.LinkError, phone_link._ages, link, bad)
        self.assertRaises(phone_link.NotAllowed, phone_link._allowed, "/link/ages", {})


@unittest.skipUnless(np, "numpy is only in ai-env")
class WorkerTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.w = pw.Worker(d.name, os.path.join(d.name, "v.db"))
        self.addCleanup(self.w.db.close)
        self.w.have, self.ask = {}, []

    def child(self, pid, axis, born, years, bend=1.2):
        """Oblicej se s vekem postupne meni: kazdy rok se smer o kus otoci."""
        for k in range(8 * years):
            i, a = len(self.ask) + 1, bend * k / 8 / years
            v = np.zeros(6, "float32")
            v[axis], v[axis + 1] = np.cos(a), np.sin(a)
            self.w.have[i] = "", v
            self.ask.append([i, pid, i, born + (k + .5) / 8 * pw.YEAR])

    def run_check(self, born):
        return self.w.check(json.loads(json.dumps(self.ask)), [[i, p, t, f] for i, p, f, t in self.ask], {str(k): v for k, v in born.items()})

    def test_wrong_date_is_told_by_the_age(self):
        t0 = 1.3e9
        self.child(1, 0, t0, 10)
        self.child(2, 3, t0, 10)
        self.assertEqual(self.run_check({1: t0})["rows"], [])
        self.ask[2][3] = t0 + 8.1 * pw.YEAR             # fotka z prvniho roku s datem o osm let pozdejsim
        rows = self.run_check({1: t0})["rows"]
        self.assertEqual([r[0] for r in rows], [3])
        self.assertLess(rows[0][4], 2)
        self.assertEqual(self.run_check({})["rows"], [])        # bez narozenin se vek neposuzuje

    def test_face_like_nobody_is_strange(self):
        self.child(1, 0, 1.3e9, 5)
        self.child(2, 2, 1.3e9, 5)
        self.w.have[3] = "", np.eye(6, dtype="float32")[5]
        rows = self.run_check({})["rows"]
        self.assertEqual([(r[0], r[2], r[7]) for r in rows], [(3, 0, 2)])


if __name__ == "__main__":
    unittest.main()
