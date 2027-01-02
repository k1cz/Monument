"""Spusteni:  python -m unittest discover tests   (modely nejsou potreba)"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_env           # noqa: E402
import ai_search as ai  # noqa: E402
import ai_worker as aw  # noqa: E402
import monument_studio as ms  # noqa: E402

try:
    import numpy as np
except ImportError:
    np = None


class AiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.items = [[1, 0, "a"], [2, 0, "a"], [3, 1, "a"]]
        for target, name, value in ((ai, "AI_CACHE", self.tmp.name), (ai, "ITEMS", lambda: (self.items, [1, 2, 3])),
                                    (aw, "DB_FILE", os.path.join(self.tmp.name, "index.db")),
                                    (ai_env, "LOCK_DIR", self.tmp.name)):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)

    def indexer(self):
        with mock.patch.object(aw, "fetch", lambda path: json.dumps({"items": self.items, "known": [r[0] for r in self.items]})):
            ix = aw.Indexer()
            self.addCleanup(ix.db.close)
            return ix

    def found(self, q, kind="text"):
        return [r["id"] for r in ai.find_text(q)[kind]]

    def test_text_ignores_accents_and_endings(self):
        ix = self.indexer()
        ix.save("text", self.items[0], texts=[(-1, "ZÁRUČNÍ LIST\nLednička Whirlpool")])
        ix.save("text", self.items[1], texts=[(-1, "Účtenka č. 12\nKáva 45 Kč")])
        self.assertEqual(self.found("účtenky"), [2])
        self.assertEqual(self.found("zarucni lednicka"), [1])
        self.assertEqual(self.found("lednička káva"), [])
        self.assertEqual(self.found('"* OR'), [])
        self.assertEqual(ai.find_text("kava")["text"][0]["x"], "Káva 45 Kč")

    def test_speech_across_segments_and_time(self):
        self.indexer().save("speech", self.items[2], texts=[(0, "dobrý den"), (4.5, "podívej se na"), (8, "velkého medvěda")])
        self.assertEqual(ai.find_text("medvěd")["speech"], [{"id": 3, "x": "velkého medvěda", "t": 8.0}])
        self.assertEqual(ai.find_text("podívej medvěd")["speech"][0]["t"], 4.5)
        self.assertEqual(ai.item_text(3)["speech"][2], [8.0, "velkého medvěda"])

    def test_changed_photo_is_done_again_and_replaces_old_text(self):
        ix = self.indexer()
        ix.save("text", self.items[0], texts=[(-1, "stary napis")])
        self.assertEqual([r[0] for r in ix.todo("text", lambda r: not r[1])], [2])
        self.assertEqual(ai.counts()[0]["text"], [1, 2])
        self.items[0][2] = "b"
        ix = self.indexer()
        self.assertEqual([r[0] for r in ix.todo("text", lambda r: not r[1])], [1, 2])
        ix.save("text", self.items[0], texts=[(-1, "novy napis")])
        self.assertEqual((self.found("stary"), self.found("novy")), ([], [1]))

    def test_question_what_is_left_waits_for_the_shared_connection(self):
        # dva dotazy najednou pres jedno spojeni daly obcas neuplny seznam nebo sqlite3.InterfaceError
        ix, got = self.indexer(), []
        th = threading.Thread(target=lambda: got.append(ix.todo("text", lambda r: not r[1])))
        with ix.dblock:
            th.start()
            th.join(0.2)
            self.assertEqual(got, [])
        th.join(5)
        self.assertEqual(len(got[0]), 2)

    def test_failed_text_stage_ends_the_run(self):
        ix = self.indexer()
        with mock.patch.object(aw, "STOP", threading.Event()), mock.patch.object(ix, "forget_deleted"), mock.patch.object(ix, "looks"), \
                mock.patch.object(ix, "reads", side_effect=RuntimeError("text")), \
                mock.patch.object(ix, "videos", lambda: self.assertTrue(aw.STOP.wait(5))):
            with self.assertRaisesRegex(RuntimeError, "text"):
                ix.run()

    def test_pause_after_pictures_does_not_start_the_next_stage(self):
        ix = self.indexer()
        with mock.patch.object(aw, "STOP", threading.Event()), mock.patch.object(ix, "forget_deleted"), \
                mock.patch.object(ix, "looks", lambda: aw.STOP.set()), mock.patch.object(ix, "reads") as reads, \
                mock.patch.object(ix, "videos") as videos:
            ix.run()
        self.assertFalse(reads.called or videos.called)

    def test_unreadable_photo_is_given_up_after_three_tries(self):
        ix = self.indexer()
        for left in ([1, 2], [1, 2], [2]):
            ix.save("text", self.items[0], ok=False)
            self.assertEqual([r[0] for r in ix.todo("text", lambda r: not r[1])], left)

    def test_same_error_on_every_video_is_not_blamed_on_the_videos(self):
        self.items[:] = [[n, 1, "a"] for n in range(1, 4)]
        ix = self.indexer()

        def fake(path, dest=None):
            open(dest, "w").close()
        with mock.patch.object(aw, "fetch", fake), mock.patch.object(aw, "video_frames", mock.Mock(side_effect=RuntimeError("dtype"))), \
                mock.patch.object(aw, "video_speech", lambda *a: [(1, "ahoj")]), mock.patch("sys.stderr"):
            ix.video(self.items[0], None, None, self.tmp.name)
            ix.video(self.items[1], None, None, self.tmp.name)
            with self.assertRaises(RuntimeError):
                ix.video(self.items[2], None, None, self.tmp.name)
        self.assertEqual(ai.counts(), ({"look": [0, 3], "text": [0, 0], "speech": [0, 3]}, 0))

    def test_deleted_photo_leaves_the_index(self):
        ix = self.indexer()
        ix.save("text", self.items[0], texts=[(-1, "tajne")])
        with mock.patch.object(aw, "fetch", lambda path: json.dumps({"known": [2, 3]})):
            ix.forget_deleted()
        self.assertEqual(self.found("tajne"), [])

    def test_years_are_split_from_the_query(self):
        self.assertEqual(ai.split_years("pes na pláži 2021"), ("pes na pláži", [2021]))
        self.assertEqual(ai.find_look("10/2021"), [])

    def test_gpu_lock_background_gives_way(self):
        log = []
        with ai_env.gpu(background=True):
            def other():
                with ai_env.gpu():
                    log.append("in")
            # jiny proces: vlastni pid v nazvu cekaciho souboru
            with mock.patch.object(ai_env, "_wait_file", lambda: os.path.join(self.tmp.name, "gpu.wait.x")):
                th = threading.Thread(target=other)
                th.start()
                time.sleep(0.3)
            self.assertTrue(ai_env.gpu_wanted())
            self.assertEqual(log, [])
        th.join(5)
        self.assertEqual(log, ["in"])

    def test_known_word_is_not_left_to_the_translator(self):
        cz = aw.Czech.__new__(aw.Czech)
        cz.known = {}
        for en, cs in aw.TAG_CS.items():
            cz.known.setdefault(aw.fold(cs), en)
        self.assertEqual((cz.english("Kolo"), cz.english("pláž")), ("bicycle", "beach"))

    def pace(self, up):
        """Pace s kratkym cekanim; vrati (pace, seznam dotazu na zarizeni)."""
        asked = []
        for name, value in (("device_settled", lambda: asked.append(1) or up), ("STOP", threading.Event()), ("say", lambda **kw: None)):
            p = mock.patch.object(aw, name, value)
            p.start()
            self.addCleanup(p.stop)
        pace = aw.Pace()
        pace.WAIT = 0.01
        return pace, asked

    @staticmethod
    def http(code):
        raise urllib.error.HTTPError("u", code, "x", {}, None)

    def test_one_bad_photo_is_not_an_outage(self):
        pace, asked = self.pace(True)
        with self.assertRaises(urllib.error.HTTPError):
            pace.read(lambda: self.http(404))
        self.assertEqual((pace.read(lambda: 5), asked), (5, []))

    def test_short_outage_is_waited_out(self):
        pace, asked = self.pace(True)
        answers = [lambda: self.http(503), lambda: 7]
        self.assertEqual((pace.read(lambda: answers.pop(0)()), len(asked)), (7, 1))

    def test_outage_stops_everything_after_one_question(self):
        pace, asked = self.pace(False)
        with self.assertRaises(aw.Offline):
            pace.read(lambda: self.http(503))
        self.assertEqual(len(asked), 1)
        with self.assertRaises(InterruptedError):       # nikdo dalsi uz se zarizeni ani nezepta
            pace.read(self.fail)

    def test_device_that_answers_but_sends_nothing(self):
        pace, asked = self.pace(True)
        with self.assertRaises(aw.Offline):
            pace.read(lambda: self.http(503))
        self.assertEqual(len(asked), pace.ROUNDS)

    def test_big_files_one_at_a_time_with_rest(self):
        pace, _ = self.pace(True)
        spans = []

        def work():
            a = time.monotonic()
            time.sleep(0.03)
            spans.append((a, time.monotonic()))
        ths = [threading.Thread(target=pace.read, args=(work, True)) for _ in range(3)]
        [t.start() for t in ths]
        [t.join() for t in ths]
        for (_, end), (start, _) in zip(spans, spans[1:]):
            self.assertGreaterEqual(start - end, 0.025)

    def test_index_waits_for_a_recovered_device(self):
        clock, state = [1000.0], []
        with mock.patch.object(ms.time, "monotonic", lambda: clock[0]), mock.patch.object(ai, "HEALTH", ms.DeviceHealth()), \
                mock.patch.object(ai, "index_start", lambda: state.append(1)):
            h = ai.HEALTH
            self.assertFalse(ai.settled())          # po startu se jeste nevi
            h.note(True)
            ai.control("start")                     # bez vypadku smi clovek zacit hned
            self.assertEqual(state, [1])
            clock[0] += 601
            self.assertTrue(ai.settled())
            h.note(False)
            clock[0] += 20
            h.note(True)                            # zadrhel nic nezdrzi
            self.assertTrue(ai.settled())
            h.note(False)
            clock[0] += 300
            self.assertFalse(ai.settled())
            h.note(True)
            clock[0] += 599
            ai.control("start")
            self.assertEqual((ai.settled(), state), (False, [1]))
            clock[0] += 2
            ai.control("start")
            self.assertEqual((ai.settled(), state), (True, [1, 1]))

    def test_not_installed(self):
        with mock.patch.object(ai_env, "READY_FILE", os.path.join(self.tmp.name, "none")):
            self.assertFalse(ai.status()["installed"])
            self.assertEqual(ai.find_look("pes"), [])

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_pictures_are_ranked_within_the_given_ones(self):
        ix = self.indexer()
        for item, v in zip(self.items, ((1, 0), (0.6, 0.8), (0, 1))):
            ix.save("look", item, vecs=[(-1, np.array(v))])
        vec = aw.Vectors()
        self.addCleanup(vec.db.close)
        q = np.array((1, 0), "float32")
        whole = vec.best(q)
        self.assertEqual([h[0] for h in whole], [1, 2, 3])
        self.assertEqual(vec.best(q, ids=[3, 2, 99]), whole[1:])        # the score stays comparable with the whole library
        self.assertEqual(vec.best(q, limit=1, ids=[3, 2]), whole[1:2])

    def test_long_list_and_long_answers_do_not_block_each_other(self):
        code = ("import json, sys\nprint(json.dumps({'ready': True}), flush=True)\n"
                "for line in sys.stdin:\n r = json.loads(line)\n print(json.dumps({'n': r['n'], 'hits': [[i, 1, 0] for i in r.get('ids') or []]}), flush=True)\n")
        open(ai.db_file(), "w").close()
        kids = []

        def spawn(mode):
            kids.append(subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE))
            return kids[-1]
        with mock.patch.object(ai, "_spawn", spawn), mock.patch.object(ai_env, "ai_ready", lambda: True):
            self.assertEqual(ai.find_look("pes", ids=set()), [])
            self.assertEqual(kids, [])
            out = {}
            ths = [threading.Thread(target=lambda k=k: out.update({k: ai.find_look("pes", timeout=20, ids=range(k, 60000))}), daemon=True) for k in range(4)]
            for th in ths:
                th.start()
            for th in ths:
                th.join(30)
            self.assertEqual({k: (v[0][0], len(v)) for k, v in out.items()}, {k: (k, 60000 - k) for k in range(4)})
            kids[0].stdin.close()
            kids[0].wait(10)
            end = time.time() + 5
            while ai._look["proc"] and time.time() < end:
                time.sleep(0.01)
            kids[0].stdout.close()

    def test_items_need_a_catalog(self):
        with mock.patch.object(ms, "CAT", None), self.assertRaises(ms.OpError):
            ms.ai_items()


if __name__ == "__main__":
    unittest.main()
