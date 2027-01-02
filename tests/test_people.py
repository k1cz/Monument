"""Navrhy, kdo je na nepojmenovanych oblicejich: co se porovnava, co se od Monumentu cte a ze se nic nenabidne bez modelu."""
import io
import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import people_hidden                    # noqa: E402
import people_match as pm               # noqa: E402
import phone_link                       # noqa: E402
import test_studio                      # noqa: E402
import work                             # noqa: E402

try:
    import numpy as np
    import people_worker as pw
except ImportError:     # samotne Studio ho nepotrebuje, je jen v ai-env/
    np = None


class MatchTest(unittest.TestCase):
    """Skutecny people_worker.py v tomhle procesu, jen misto modelu dava obliceji smer podle toho, kdo na fotce opravdu je."""
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        for obj, name, value in ((pm, "MATCHER", None), (pm, "ready", lambda: True), (pm, "FIRST", 4), (pm, "IDLE", 0.01)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.m = pm.matcher(ms)

    def library(self):
        """Alena (1) a Bara (2) jsou pojmenovane, obliceje 31 a 32 ve skupine 3 ne: 31 je Alena, 32 Bara."""
        self.truth = {}
        for pid, name in ((1, "Alena"), (2, "Bara"), (3, "")):
            self.dev.person(pid, name)
        for i in range(1, 13):
            self.dev.photo(i, "20{:02d}-05-01 10:00:00".format(10 + i))
            self.truth[i] = 1 + i % 2
        for i in range(1, 7):
            self.dev.face(10 + i, [i], self.truth[i], 1)
        self.dev.face(31, [8, 10], 3, 0)
        self.dev.face(32, [7], 3, 0)
        self.truth.update({8: 1, 10: 1, 7: 2})
        ms.sync()
        for i in range(1, 7):
            ms.get_thumb(i)

    def pretend(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        w = pw.Worker(d.name, os.path.join(d.name, "v.db"))
        w.db.close()        # tady program bezi ve vlaknech testu
        w.db = sqlite3.connect(os.path.join(d.name, "v.db"), check_same_thread=False)
        self.addCleanup(w.db.close)
        rng = np.random.default_rng(1)

        class Net:
            def vector(_, path, box):
                i = int(os.path.basename(path).split("_")[0])
                v = rng.normal(size=32) * 0.03
                v[self.truth[i]] += 1
                return pw.unit(v)
        w.net = Net()
        self.seen = []

        def tell(do, **kw):
            self.seen.append((do, kw))
            out = w.vectors(kw["rows"]) if do == "vectors" else w.forget(kw["keep"]) if do == "forget" else w.offers(
                *json.loads(json.dumps([kw["faces"], kw["refs"], kw["not"], kw["born"]]))) if do == "offers" else w.check(
                *json.loads(json.dumps([kw["ask"], kw["refs"], kw["born"]]))) if do == "check" else w.who(
                **json.loads(json.dumps({"ask": kw["ask"], "refs": kw["refs"], "no": kw["not"], "born": kw["born"]})))
            return json.loads(json.dumps(out))
        for name, value in (("_start", lambda: None), ("_tell", tell)):
            p = mock.patch.object(self.m, name, value)
            p.start()
            self.addCleanup(p.stop)

    def wait(self, faces):
        end = time.time() + 10
        while (d := self.m.ask(faces))["busy"]:
            self.assertLess(time.time(), end)
            time.sleep(0.01)
        return d

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_suggests_the_person_and_points_out_the_other_one(self):
        self.library()
        self.pretend()
        d = self.wait([31, 32])
        self.assertEqual((d["people"][0]["person"], d["odd"], d["other"], d["seen"], d["of"]), (1, [[32, 7, 2]], {32: 2}, 3, 3))
        d = self.wait([32])
        self.assertEqual((d["people"][0], d["odd"]), ({"person": 2, "level": "likely"}, []))
        # koho uz nekdo odmitl, toho znovu nenabidne
        people_hidden.put(ms, [32], 2)
        self.m.jobs.clear()
        self.assertNotIn(2, [p["person"] for p in self.wait([32])["people"]])

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_reads_from_the_monument_only_the_photos_asked_about(self):
        self.library()
        for i in (1, 2):
            os.remove(ms.thumb_path(i))
        self.pretend()
        with mock.patch.object(ms, "fetch_thumb", wraps=ms.fetch_thumb) as fetch:
            self.wait([31, 32])
        self.assertEqual(sorted(c.args[0] for c in fetch.call_args_list), [7, 8, 10])
        self.assertFalse({i for do, kw in self.seen if do == "vectors" for _, _, path, _ in kw["rows"]
                          for i in [int(os.path.basename(path).split("_")[0])]} & {1, 2})

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_silent_monument_gives_no_answer_but_no_error(self):
        self.library()
        self.pretend()
        with mock.patch.object(ms, "fetch_thumb", side_effect=ms.DeviceDown):
            d = self.wait([31])
        self.assertEqual((d["people"], d["seen"], d["of"]), ([], 0, 2))

    def settle(self, pid, **kw):
        end, out = time.time() + 10, self.m.person(pid, **kw)
        while out["busy"]:
            self.assertLess(time.time(), end)
            time.sleep(0.01)
            out = self.m.person(pid)
        return out

    def offered(self, pid):
        return [f["id"] for f in self.settle(pid)["faces"]]

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_person_gets_the_free_faces_that_look_like_them(self):
        self.library()
        self.dev.photo(20, "2020-05-02 10:00:00")
        self.dev.photo(21, "2020-05-03 10:00:00")
        self.truth.update({20: 1, 21: 1})
        self.dev.face(40, [20])                     # v zadne skupine
        self.dev.face(41, [21], 0, 100)             # uz ho nekdo odmitl
        ms.sync()
        for i in (7, 8, 20, 21):
            ms.get_thumb(i)
        self.pretend()
        with mock.patch.object(ms, "fetch_thumb") as fetch:
            self.assertEqual((sorted(self.offered(1)), self.offered(2)), ([31, 40], [32]))
            self.assertFalse(fetch.called)          # z Monumentu se kvuli tomu nic necte
        # odmitnuti plati jen pro toho cloveka a jde vratit; odlozeny oblicej se nenabizi nikomu
        self.m.refuse(1, [40], True)
        self.assertEqual(self.offered(1), [31])
        self.m.refuse(1, [40], False)
        self.assertEqual(sorted(self.offered(1)), [31, 40])
        people_hidden.put(ms, [40], people_hidden.NOBODY)
        self.assertEqual(self.offered(1), [31])
        # potvrzeny oblicej z nabidky zmizi a priste uz patri mezi zname
        self.assertEqual(ms.run_op({"op": "person_add", "person": 1, "accept": [31]}), {"ok": True})
        self.assertEqual((self.offered(1), ms.CAT.tables["face"][31]["person_id"]), ([], 1))
        self.assertEqual({r[0]["face_id"] for _, r in self.m.known()} & {31}, {31})

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_long_learning_waits_for_the_person(self):
        self.library()
        self.pretend()
        with mock.patch.object(pm, "SMALL", 2):
            d = self.m.person(1)
            self.assertEqual((d["busy"], d["why"], d["of"], self.m.thread), (False, "learn", 6, None))
            self.assertEqual(self.settle(1, start=True)["missing"], 2)          # 31 ani 32 nemaji nahled

    def test_few_photos_unknown_person_and_missing_model(self):
        self.library()
        with mock.patch.object(pm, "FEW", 4):
            self.assertEqual(self.m.person(1)["why"], "few")
        self.assertRaises(pm.WhoError, self.m.person, 3)        # skupina bez jmena
        self.assertRaises(pm.WhoError, self.m.person, None)
        with mock.patch.object(pm, "ready", return_value=False):
            self.assertEqual(self.m.person(1)["why"], "install")

    def test_offers_rest_after_a_crash(self):
        self.library()
        with mock.patch.object(self.m, "_start", side_effect=OSError("no program")) as start, mock.patch("sys.stdout", io.StringIO()):
            self.settle(1)
            self.assertEqual(self.settle(1)["why"], "down")
            self.assertEqual(start.call_count, 1)

    def test_phone_asks_for_a_person_and_refuses(self):
        self.library()
        link = mock.Mock(app=ms, serial=lambda: "")
        with mock.patch.object(self.m, "person", return_value={"ready": True}) as person:
            phone_link._person(link, {"person": 1, "do": "learn"})
            phone_link._person(link, {"person": 1, "do": "list"})
            phone_link._person(link, {"person": 1, "do": "no", "faces": [31]})
        self.assertEqual([c.args for c in person.call_args_list], [(1, True), (1, False), (1, False)])
        self.assertEqual(set(people_hidden.shown(ms)), {(31, 1)})
        for bad in ({"person": 1, "do": "drop"}, {"person": 1, "do": "no"}, {"person": 9}):
            self.assertRaises(phone_link.LinkError, phone_link._person, link, bad)
        self.assertRaises(phone_link.NotAllowed, phone_link._allowed, "/link/person", {})

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_only_a_clear_match_of_a_well_known_person_is_sure(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        w = pw.Worker(d.name, os.path.join(d.name, "v.db"))
        self.addCleanup(w.db.close)
        a, b = np.eye(4, dtype="float32")[:2]
        w.have = {i: ("", v) for i, v in enumerate([a] * 10 + [b] * 9 + [a, b, pw.unit(a + b), np.eye(4, dtype="float32")[3]])}
        refs = [[i, 1 if i < 10 else 2, 1e9] for i in range(19)]
        got = w.offers({"1": [[19, 1e9]], "2": [[20, 1e9]], "3": [[21, 1e9]], "4": [[22, 1e9]]}, refs, {})["offers"]
        self.assertEqual([o[:3] for o in got], [[1, 1, 1], [2, 2, 0]])       # 2 ma malo potvrzenych, 3 je pul na pul, 4 cizi

    def test_failed_program_ends_the_wait(self):
        self.library()
        with mock.patch.object(self.m, "_start", side_effect=OSError("no program")), mock.patch("sys.stdout", io.StringIO()):
            self.assertEqual(self.wait([31])["people"], [])
        self.assertIsNone(self.m.thread)

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_same_age_wins_over_a_slightly_closer_face_from_another_time(self):
        ask, refs = np.eye(3, dtype="float32")[:1], np.array([[.60, .8, 0], [.65, 0, .7599]], "float32")
        now, year = np.array([1.6e9]), pw.YEAR
        s = pw.similar(ask, now, refs, np.array([1, 2]), np.array([1.6e9, 1.6e9 - 9 * year]), [1, 2])
        self.assertEqual(int(s.argmax()), 0)
        self.assertEqual(int(pw.similar(ask, now, refs, np.array([1, 2]), np.array([1.6e9, 1.6e9]), [1, 2]).argmax()), 1)

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_nobody_is_offered_when_nobody_is_close(self):
        self.assertEqual(pw.judge(np.array([[pw.MAYBE - .05, .01]]), [1, 2]), ([], []))

    def test_spread_takes_different_days_first(self):
        rows = [(0, 1, 90, "a"), (0, 1, 80, "b"), (0, 2, 10, "c")]
        self.assertEqual([r[3] for r in pm.spread(rows)], ["a", "c", "b"])

    def test_known_faces_alternate_between_people_and_times(self):
        self.library()
        self.assertEqual(len(self.m.known()), 6)
        with mock.patch.object(pm, "CELL", 1):
            self.assertEqual(len(self.m.known()), 6)       # kazda je z jineho roku
        for i in range(1, 7):
            os.remove(ms.thumb_path(i))
        self.assertEqual(self.m.known(), [])

    def test_phone_gets_only_what_was_agreed(self):
        self.library()
        link = mock.Mock(app=ms, serial=lambda: "")
        job = {"busy": False, "people": [{"person": 1, "level": "maybe"}], "odd": [[32, 7, 0]], "other": {32: 0}, "seen": 3, "of": 3, "learn": None, "ready": True}
        with mock.patch.object(self.m, "ask", return_value=job):
            self.assertEqual(phone_link._who(link, {"faces": [31, 32]}), {k: job[k] for k in ("ready", "busy", "seen", "of", "people", "odd")})
        for bad in (None, [], ["1"], [True], list(range(1, 402))):
            self.assertRaises(phone_link.LinkError, phone_link._who, link, {"faces": bad})
        self.assertRaises(phone_link.NotAllowed, phone_link._allowed, "/link/who", {})      # telefon jen na upravy
        with mock.patch.object(pm, "ready", return_value=False):
            self.assertEqual(phone_link._who(link, {"faces": [31]}), {"ready": False})
            self.assertEqual(pm.post(ms, "/api/who", {"faces": [31]})["setup"]["busy"], False)

    def test_damaged_model_is_not_kept(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        with mock.patch.object(pm, "folder", lambda: d.name), mock.patch.object(pm.urllib.request, "urlopen", lambda *a, **k: io.BytesIO(b"nonsense")):
            self.m._fetch()
        self.assertEqual((os.listdir(d.name), self.m.setup["busy"]), ([], False))
        self.assertIn("poškozený", self.m.setup["error"])

    def test_work_bar_shows_the_learning(self):
        self.m.learn = 5, 10
        self.assertEqual([(j["k"], j["done"], j["total"]) for j in work.brief(ms) if j["k"] == "people"], [("people", 5, 10)])

    def test_faces_carry_the_years_they_are_from(self):
        self.library()
        self.assertEqual({f["f"]: f["y"] for f in ms.guessed_faces(3)}, {31: [2018, 2020], 32: [2017, 2017]})


if __name__ == "__main__":
    unittest.main()
