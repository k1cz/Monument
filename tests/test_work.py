"""Lista s prubehem: co se v ni ukaze, proc fronta stoji, a ze se kvuli ni nikdo nepta zarizeni ani neceka na zamek."""
import os
import re
import sys
import threading
import time
import types
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import backup_check                     # noqa: E402
import file_fix                         # noqa: E402
import monument_studio as ms            # noqa: E402
import motion_store                     # noqa: E402
import thumb_fill                       # noqa: E402
import night                            # noqa: E402
import pc_backup                        # noqa: E402
import phone_videos                     # noqa: E402
import photo_turns as pt                # noqa: E402
import test_turns                       # noqa: E402
import video_compress                   # noqa: E402
import work                             # noqa: E402


class WorkTest(test_turns.TurnsTest):
    def setUp(self):
        super().setUp()
        for obj, name, value in ((ms, "COMPRESS", None), (ms, "BACKUP", None), (ms, "FILMS", None), (ms, "EXPORT_JOBS", {}), (ms.copy_to_me, "COPIER", None),
                                 (file_fix, "FIXER", None), (motion_store, "STORE", None), (thumb_fill, "FILL", None), (backup_check, "CHECKER", None), (phone_videos, "_videos", None),
                                 (night, "NIGHT", None), (ms, "may_start", lambda asked: self.calm), (ms, "HEALTH", ms.DeviceHealth()),
                                 (ai_search, "_index", dict(ai_search._index, proc=None, stages={}))):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.calm = True

    def see(self):
        return {j["k"]: j for j in work.brief(ms)}

    def test_idle_studio_has_nothing_to_show(self):
        self.assertEqual(work.brief(ms), [])

    def test_queue_says_how_many_wait_and_why(self):
        self.m.confirm([{"id": i, "deg": 90} for i in (1, 2, 3)], [])
        self.assertEqual((self.see()["turn"]["wait"], self.see()["turn"]["why"]), (3, "next"))
        self.m.now = 1
        self.assertEqual((self.see()["turn"]["run"], self.see()["turn"]["wait"], "why" in self.see()["turn"]), (True, 2, False))
        self.m.now, self.calm = None, False
        self.assertEqual((self.see()["turn"]["why"], self.see()["turn"]["until"]), ("settle", ai_search.SETTLE))
        self.m.resting = time.time() + 120
        self.assertEqual(self.see()["turn"]["why"], "rest")
        hint = {"from": "23:00", "halted": None, "stage": None, "block": None, "ended": False, "active": False, "mine": False}
        self.m.resting = 0
        with mock.patch.object(night, "hint", lambda kind: hint):
            self.assertEqual((self.see()["turn"]["why"], self.see()["turn"]["until"]), ("night", "23:00"))
            hint["halted"] = "x"
            self.assertEqual(self.see()["turn"]["why"], "halted")
        with mock.patch.object(ms.WATCH, "holds", lambda: True):
            self.assertEqual(self.see()["turn"]["why"], "down")

    def test_compression_and_replacing_are_two_lines(self):
        c = video_compress.Compressor(os.path.join(self.tmp.name, "c"), types.SimpleNamespace(may_start=lambda asked: True), None)
        c.jobs = {i: {"id": i, "state": s} for i, s in ((1, "queued"), (2, "queued"), (3, "send"), (4, "ready"))}
        c.now = {"queued": {"id": 1, "phase": "encode", "part": .5}}
        with mock.patch.object(ms, "COMPRESS", c):
            got = self.see()
            self.assertEqual((got["compress"]["wait"], got["compress"]["part"], got["compress"]["off"]), (1, .5, True))
            self.assertEqual((got["replace"]["run"], got["replace"]["wait"]), (False, 1))
            with mock.patch.object(ms.WATCH, "holds", lambda: True):        # prevod na karte vypadek nezdrzi, stahovani ano
                self.assertNotIn("stuck", self.see()["compress"])
                c.now["queued"]["phase"] = "download"
                self.assertTrue(self.see()["compress"]["stuck"])

    def test_backup_phone_export_and_index(self):
        b = pc_backup.Backup(os.path.join(self.tmp.name, "b.json"), None, None, None, None)
        b.pending = {"a": 1, "b": 2}
        ms.EXPORT_JOBS["x"] = dict(ms.new_export_job("", 10, 0), done=4)
        v = phone_videos.Videos(ms, self.tmp.name)
        v.jobs = {"a": {"size": 100, "sent": 50}, "b": {"size": 100, "sent": 0}, "c": {"size": 1, "have": 0}, "d": {"size": 1, "sent": 1, "id": 7}}
        ai_search._index.update(proc=True, stages={"look": {"done": 30, "total": 100, "left": 60}, "text": {"done": 0, "total": 100, "left": None}})
        with mock.patch.object(ms, "BACKUP", b), mock.patch.object(phone_videos, "_videos", v):
            self.assertEqual((self.see()["backup"]["run"], self.see()["backup"]["filing"]), (False, 2))
            with b.busy:
                b.job.update(phase="send", done=1, total=5, bytes=25, all_bytes=100)
                got = self.see()
        self.assertEqual((got["backup"]["wait"], got["backup"]["part"], got["backup"]["total"]), (3, .25, 5))
        self.assertEqual((got["phone"]["wait"], got["phone"]["part"]), (1, .5))
        self.assertEqual((got["export"]["wait"], got["export"]["part"]), (5, .4))
        self.assertEqual((got["index"]["done"], got["index"]["total"], got["index"]["eta"], got["index"]["wait"]), (30, 200, 60, 0))

    def test_never_asks_the_device_nor_waits_for_a_lock(self):
        self.m.confirm([{"id": 1, "deg": 90}], [])
        fixer = file_fix.fixer(ms)
        fixer.jobs = {5: {"id": 5, "state": file_fix.QUEUED, "at": 0}}
        motion_store.store(ms).on, motion_store.store(ms).queue = True, [1, 2]
        calls, out = len(self.dev.calls), []
        with ms.LOCK, self.m.lock, fixer.lock:
            t = threading.Thread(target=lambda: out.append(work.brief(ms)), daemon=True)
            t.start()
            t.join(5)
        self.assertEqual([[j["k"] for j in x] for x in out], [["turn", "fix", "motion"]])
        self.assertEqual(len(self.dev.calls), calls)

    def test_one_broken_queue_does_not_stop_the_page(self):
        self.m.confirm([{"id": 1, "deg": 90}], [])
        with mock.patch.object(ms, "EXPORT_JOBS", {"x": {}}):
            self.assertEqual(list(self.see()), ["turn"])

    def test_page_knows_every_kind_and_has_english_texts(self):
        page = work.get("/work.js")[1]
        with open(work.__file__, encoding="utf-8") as f:
            source = f.read()
        kinds = set(re.findall(r'(?:line\(|queue\(app, )"(\w+)"', source)) | {"compress", "replace"}
        names = re.search(r"NAMES=\{(.*?)\};", page, re.S)[1]
        self.assertEqual(sorted(k for k in kinds if k + ":[" not in names), [])
        known = set(re.findall(r"'((?:[^'\\]|\\.)*)':'", page + ms.INDEX_HTML))
        used = set(re.findall(r"\btf?\('([^']+)'", page)) | set(re.findall(r":\['([^']+)'", names))
        used |= set(re.findall(r":'([^']+)'", re.search(r"PHASES=\{(.*?)\};", page, re.S)[1])) | {"Ukládám změnu", "Načítám data pro stránku"}
        self.assertEqual(sorted(used - known), [])


for name in dir(test_turns.TurnsTest):      # zdedit jen pripravu, ne cizi testy
    if name.startswith("test_"):
        setattr(WorkTest, name, None)
del name
