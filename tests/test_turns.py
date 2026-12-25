"""Otocene fotky: co se nabidne, jak se fronta chova k zarizeni a ze se nic neotoci dvakrat."""
import json
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import file_fix                         # noqa: E402
import fake_monument                    # noqa: E402
import monument_studio as ms            # noqa: E402
import orientation_worker as ow         # noqa: E402
import photo_turns as pt                # noqa: E402
import test_studio                      # noqa: E402

ORIG = b"\xff\xd8orig1"


class TurnsTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        self.sent = []

        def turned(jpeg, deg, base, shown=None, now=0):
            self.sent.append((jpeg, deg))
            return b"\xff\xd8turned%d" % deg, (64, 48)
        for p in (mock.patch.object(fake_monument, "image", lambda cid, size="tn": b"\xff\xd8%s%d" % (size.encode(), cid)),
                  mock.patch.object(pt, "FILE", os.path.join(self.tmp.name, "turns.json")),
                  mock.patch.object(pt, "TURNER", None), mock.patch.object(pt, "turned", turned),
                  mock.patch.object(pt, "REDRAW", (0, 0)), mock.patch.object(pt.time, "sleep", lambda s: None),
                  mock.patch.object(ms, "SAFE_DIR", os.path.join(self.tmp.name, "originals")),
                  mock.patch.object(ms, "may_start", lambda asked: asked),
                  mock.patch.object(ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai"))):
            p.start()
            self.addCleanup(p.stop)
        for i in (1, 2, 3):
            self.dev.photo(i, "2020-05-01 10:00:00", filesize=len(ORIG))
        self.dev.photo(4, "2020-05-01 10:00:00", user_id=test_studio.OTHER)
        ms.sync()
        self.m = pt.turner(ms)

    def judged(self, **verdicts):
        vers = dict((i, v) for i, _, v in ms.ai_items()[0])
        db = ai_search.open_index(ai_search.db_file())
        with db:
            for k, (deg, sure) in verdicts.items():
                i = int(k[1:])
                db.execute("INSERT OR REPLACE INTO turn VALUES(?,?,?,?)", (i, vers[i], deg, sure))
        db.close()

    def offers(self, tab="clear"):
        return [(x["id"], x["deg"]) for x in self.m.overview()[tab]]

    def test_speed_only_changes_the_rest_and_gives_way_when_the_device_slows_down(self):
        self.assertEqual((self.m.status()["speed"], self.m.pause(2), self.m.pause(12)), ("calm", 5, 12))
        pt.post(ms, "/api/turns", {"do": "speed", "speed": "fast"})
        self.assertEqual((self.m.pause(2), self.m.pause(12)), (1, 1))
        self.assertRaises(pt.TurnError, self.m.set_speed, "0")
        with mock.patch.object(pt, "TURNER", None):
            self.assertEqual(pt.turner(ms).speed, "fast")       # prezije restart
        for took in [.8] * 6 + [2.9]:       # o neco pomalejsi odpoved jeste nic neznamena
            self.m.answered(took)
        self.assertEqual(self.m.pause(12), 1)
        self.m.answered(4)
        self.assertEqual((self.m.pause(12), self.m.status()["careful"]), (12, True))
        for _ in range(pt.CAREFUL):
            self.m.answered(.8)
        self.assertEqual(self.m.pause(12), 1)
        with mock.patch.object(ms.HEALTH, "outages", ms.HEALTH.outages + 1):
            self.assertEqual(self.m.pause(12), 12)

    def test_unanswered_request_brings_the_calm_pace_back(self):
        self.m.set_speed("fast")
        self.m.confirm([{"id": 1, "deg": 90}, {"id": 2, "deg": 90}], [])
        self.assertTrue(self.m.work())
        self.assertEqual((self.m.pause(9), len(self.m.worked), self.m.each()["fast"]), (1, 1, 1))
        with mock.patch.object(ms, "open_original", side_effect=OSError("timed out")):
            self.assertTrue(self.m.work())
        self.assertEqual((self.m.pause(9), self.m.status()["resting"]), (9, True))

    def test_heic_is_turned_here_and_raw_is_left_out(self):
        self.dev.photo(5, "2020-05-01 10:00:00", filename="p5.HEIC")
        self.dev.photo(6, "2020-05-01 10:00:00", filename="p6.dng")
        ms.sync()
        self.judged(p5=(90, .99), p6=(90, .99))
        self.assertEqual((self.offers(), self.m.overview()["raw"]), ([(5, 90)], 1))
        heic = b"\0\0\0\x18ftypheic"
        with mock.patch.object(fake_monument, "image", lambda cid, size="tn": heic if size == "orig" else b"\xff\xd8look"):
            self.m.confirm([{"id": 5, "deg": 90}, {"id": 6, "deg": 90}], [])
            asked = len(self.dev.reads)
            with mock.patch.object(pt, "heif_ready", lambda: False):
                self.assertTrue(self.m.work() and self.m.work())
                state = self.m.status()
            # bez doplnku se zarizeni na nic neptame, nic se nezdrzi a RAW mezi chybami nestrasi
            self.assertEqual((len(self.dev.reads), state["resting"], state["heif"]["n"]), (asked, False, 1))
            self.assertEqual(state["errors"], [{"id": 5, "error": pt.NEED_HEIF}])
            with mock.patch.object(pt, "heif_ready", lambda: True), mock.patch.object(pt, "turned", side_effect=pt.turned) as go:
                self.m._heif()
                self.assertTrue(self.m.work())
                self.assertFalse(self.m.work())
            self.assertEqual(go.call_args.args[:2] + go.call_args.args[3:], (heic, 90, b"\xff\xd8look", 0))
        self.assertEqual((self.m.status()["n"]["done"], self.m.status()["n"]["error"]), (1, 0))

    def test_offers_only_own_undecided_photos_by_certainty(self):
        self.judged(p1=(180, .99), p2=(180, .9), p3=(270, .3))
        self.assertEqual((self.offers(), self.offers("flip")), ([], [(1, 180)]))      # vzhuru nohama se nepredvybira
        self.judged(p1=(90, .99), p2=(180, .9), p3=(270, .3), p4=(90, .99))
        self.assertEqual((self.offers(), self.offers("unsure")), ([(1, 90)], [(2, 180)]))
        self.m.confirm([], [1, 2])
        self.assertEqual((self.offers(), self.offers("unsure")), ([], []))
        self.assertEqual(self.dev.calls, [])
        pt.TURNER = None        # rozhodnuti prezije restart
        self.m = pt.turner(ms)
        self.assertEqual(self.offers(), [])
        self.m.undo([1])
        self.assertEqual(self.offers(), [(1, 90)])

    def test_changed_picture_is_not_offered_by_old_verdict(self):
        self.judged(p1=(90, .99))
        with ms.LOCK:
            ms.CAT.tables["content"][1]["rv"] = 999
            ms.VIEWS.clear()
        self.assertEqual(self.offers(), [])

    def test_turn_and_undo(self):
        self.judged(p1=(90, .99))
        self.m.confirm([{"id": 1, "deg": 90}], [])
        self.assertEqual(self.offers(), [])
        self.assertTrue(self.m.busy())
        self.assertTrue(self.m.work())
        self.assertFalse(self.m.busy())
        self.assertEqual(self.sent, [(ORIG, 90)])
        self.assertEqual(ms.rotation_source(1), (90, ORIG))
        self.assertEqual(os.listdir(ms.SAFE_DIR), [])
        self.assertEqual(self.m.overview()["fixed"], [{"id": 1, "jpeg": True}])
        self.assertEqual([c["id"] for c in file_fix.candidates(ms)], [1])      # nabidne ji i zapis do souboru
        self.assertFalse(self.m.work())
        self.m.undo([1])
        self.assertTrue(self.m.work())
        self.assertEqual((self.dev.edits, self.m.jobs), ({}, {}))
        self.judged(p1=(90, .99))
        self.assertEqual(self.offers(), [])     # vracena se uz sama nenabizi

    def test_adds_to_earlier_rotation(self):
        ms.save_rotation(1, 90, b"\xff\xd8first", (64, 48))
        self.m.confirm([{"id": 1, "deg": 180}], [])
        self.m.work()
        self.assertEqual((ms.rotation_source(1)[0], self.sent), (270, [(ORIG, 270)]))

    def test_lost_answer_does_not_turn_twice(self):
        real = ms.send_rotation

        def lost(*a):
            real(*a)
            return 0, {}, b""
        self.m.confirm([{"id": 1, "deg": 90}], [])
        with mock.patch.object(ms, "send_rotation", lost):
            self.m.work()
        self.assertEqual(self.m.jobs[1]["state"], pt.QUEUED)
        self.assertFalse(self.m.work())         # zarizeni ma pauzu
        pt.TURNER = None
        self.m = pt.turner(ms)
        self.assertFalse(self.m.work())         # po restartu se ceka, az bude zarizeni v poradku
        with mock.patch.object(ms, "may_start", lambda asked: True):
            self.assertTrue(self.m.work())
        self.assertEqual((self.m.jobs[1]["state"], len(self.sent), ms.rotation_source(1)[0]), (pt.DONE, 1, 90))
        self.assertEqual(os.listdir(ms.SAFE_DIR), [])

    def test_original_lost_by_device_is_reported_and_backed_up(self):
        self.dev.loses_original = True
        self.m.confirm([{"id": 1, "deg": 90}], [])
        self.m.work()
        self.assertIn("Záloha", self.m.jobs[1]["error"])
        self.assertEqual(self.dev.edits, {})
        with open(os.path.join(ms.SAFE_DIR, "1_p1.jpg"), "rb") as f:
            self.assertEqual(f.read(), ORIG)

    def test_phone_edit_is_left_alone(self):
        self.dev.add("Content", [{"id": 1, "edited": True}])
        ms.sync()
        self.dev.edits[1] = b"\xff\xd8x", json.dumps({"operations": [{"type": "filter", "options": {}}]}).encode()
        self.m.confirm([{"id": 1, "deg": 90}], [])
        self.m.work()
        self.assertIn("mobilu", self.m.jobs[1]["error"])
        self.assertEqual([c for c in self.dev.calls if c[0] != "GET"], [])
        self.m.undo([1])
        self.assertEqual(self.m.jobs, {})

    def test_photo_whose_original_the_device_replaced_is_left_alone(self):
        self.dev.add("Content", [{"id": 1, "edited": True, "filesize": len(ORIG) + 5}])
        ms.sync()
        self.dev.edits[1] = b"\xff\xd8x", json.dumps({"operations": [{"type": "orientation", "options": {"rotation": 90}}]}).encode()
        self.m.confirm([{"id": 1, "deg": 90}], [])
        self.m.work()
        self.assertEqual(self.m.jobs[1]["error"], pt.NOT_ORIGINAL)
        with self.assertRaises(ms.OpError):
            ms.rotation_source(1)
        self.assertEqual([c for c in self.dev.calls if c[0] != "GET"], [])

    def test_jpeg_goes_straight_into_a_new_file_other_formats_here(self):
        self.addCleanup(setattr, ms.file_fix, "FIXER", None)
        ms.file_fix.FIXER = None
        with mock.patch.object(ms, "CACHE_DIR", self.tmp.name):
            self.dev.photo(5, "2020-05-01 10:00:00", filename="p5.heic")
            ms.sync()
            self.judged(p1=(90, .99), p2=(90, .99), p5=(90, .99))
            out = pt.post(ms, "/api/turns", {"do": "confirm", "turn": [{"id": 1, "deg": 90}, {"id": 5, "deg": 90}], "keep": [3]})
            self.assertEqual((list(self.m.jobs), out["files"], ms.file_fix.fixer(ms).spinning()), ([5], {"queued": 1, "review": 0}, {1: 90}))
            self.assertEqual(self.offers(), [(2, 90)])
            self.m.cancel()
            self.assertTrue(self.m.busy())              # hledani ceka i na druhou frontu
            pt.post(ms, "/api/turns", {"do": "undo", "ids": [1, 3]})
            self.assertEqual((ms.file_fix.fixer(ms).jobs, self.m.ok, self.m.busy()), ({}, {}, False))

    def test_refuses_nonsense_and_foreign_photos(self):
        for turn, keep in (([{"id": 4, "deg": 90}], []), ([{"id": 1, "deg": 45}], []), ([], []), (None, [])):
            self.assertRaises(pt.TurnError, self.m.confirm, turn, keep)
        self.m.confirm([{"id": 1, "deg": 90}], [])
        self.assertRaises(pt.TurnError, self.m.confirm, [{"id": 1, "deg": 90}], [])
        self.m.cancel()
        self.assertEqual(self.m.jobs, {})


try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


@unittest.skipUnless(np, "numpy a Pillow jsou jen v ai-env")
class WorkerTest(unittest.TestCase):
    def test_directions_agree(self):
        """Co model oznaci za c x 90 stupnu, musi turn() opravdu narovnat."""
        up = np.zeros((40, 60, 3), "uint8")
        up[:10] = 255                                   # svetly pruh nahore
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            a, b = os.path.join(d, "a.jpg"), os.path.join(d, "b.jpg")
            for k in range(4):
                Image.fromarray(np.rot90(up, k).copy()).save(a, quality=95)    # k x 90 doleva
                logits = np.full((4, 4), -5.0)
                for j in range(4):
                    logits[j, (k + j) % 4] = 5          # dokonaly model
                deg, sure = ow.combine(logits, np.eye(4)[k] * .9 + .025)
                self.assertEqual((deg, sure > .99), (k * 90, True))
                if deg:
                    with mock.patch.object(ow, "say"):
                        ow.turn(a, b, deg)
                    with Image.open(b) as im:
                        out = np.asarray(im)
                    self.assertEqual(out.shape, up.shape)
                    self.assertGreater(out[:8].mean(), 200)
                    self.assertLess(out[14:].mean(), 50)

    def test_first_sieve_reads_shipped_weights(self):
        first = ow.first_look(np.random.default_rng(1).normal(size=(5, 1152)).astype("float32"))
        self.assertEqual(first.shape, (5, 4))
        self.assertTrue(np.allclose(first.sum(1), 1, atol=1e-4))


if __name__ == "__main__":
    unittest.main()
