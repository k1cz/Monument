"""Uklid podle obsahu a lidi: co se kam zaradi a ze se nic nezaradi podle stareho obrazku."""
import os
import sys
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import monument_studio as ms            # noqa: E402
import photo_kinds as pk                # noqa: E402
import test_studio                      # noqa: E402

try:
    import numpy as np
except ImportError:     # samotne Studio ho nepotrebuje, je jen v ai-env/
    np = None


class KindsTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        p = mock.patch.object(ai_search, "AI_CACHE", os.path.join(self.tmp.name, "ai"))
        p.start()
        self.addCleanup(p.stop)

    def index(self, vectors, ver=None):
        """Zapise popis obrazu, jako to dela ai_worker.py."""
        vers = {i: v for i, _, v in ms.ai_items()[0]}
        db = ai_search.open_index(ai_search.db_file())
        with db:
            for i, v in vectors.items():
                db.execute("INSERT OR REPLACE INTO done VALUES(?,'look',?,1,1)", (i, ver or vers[i]))
                db.execute("DELETE FROM vec WHERE cid=?", (i,))
                db.execute("INSERT INTO vec(cid,kind,t,v) VALUES(?,'look',-1,?)", (i, v.astype("float16").tobytes()))
        db.close()

    def test_people_whatsapp_and_missing_camera_work_without_ai(self):
        for i, kw in {1: {}, 2: {}, 3: {}, 4: {}, 5: {"filename": "phm,IMG-20161030-WA0008_exif.jpg", "filesize": 7},
                      6: {"filename": "VID-20170101-WA0001.mp4", "type": 2}, 7: {"filename": "WAGON12.jpg", "camera_id": 9},
                      8: {"user_id": test_studio.OTHER, "filename": "IMG-20161030-WA0009.jpg"},
                      9: {"filename": "WhatsApp Image 2021-01-01.jpeg", "deleted_at": 5}}.items():
            self.dev.photo(i, "2020-05-01 10:00:00", **kw)
        self.dev.add("Camera", [{"id": 9, "model": "X"}])
        self.dev.person(1, "Alena")
        self.dev.person(2, "")
        self.dev.face(11, [1], 1, 1)        # potvrzena
        self.dev.face(12, [2], 1, 0)        # zatim jen odhad zarizeni
        self.dev.face(13, [3], 2, 0)        # nepojmenovana skupina
        ms.sync()
        d = pk.view(ms)
        self.assertEqual((d["stranger"], d["noface"]), ([2, 3], [4, 5, 7]))
        self.assertEqual((sorted(d["kinds"]["wa"]), sorted(d["kinds"]["plain"])), ([5, 6], [1, 2, 3, 4, 5]))
        self.assertEqual((d["todo"], d["unread"], d["size"][5], d["kinds"]["draw"]), (0, 7, 7, []))

    @unittest.skipUnless(np, "numpy is only in ai-env")
    def test_sorted_from_the_index_and_again_when_the_picture_changes(self):
        import kind_worker as kw
        words = [k for k, v in pk.PROMPTS.items() for _ in v]
        rows = np.fromfile(pk.FILE, "<f2").reshape(len(words), -1)
        like = {k: rows[words.index(k)] for k in pk.PROMPTS}
        for i in range(1, 6):
            self.dev.photo(i, "2020-05-01 10:00:00")
        ms.sync()
        self.index({1: like["draw"], 2: like["photo"], 3: like["screen"]})
        self.index({4: like["doc"]}, ver="stara")
        self.assertEqual((pk.view(ms)["todo"], pk.view(ms)["unread"]), (3, 2))
        self.assertEqual(kw.sort(ai_search.db_file()), 4)
        d = pk.view(ms)
        self.assertEqual((d["kinds"]["draw"], d["kinds"]["screen"], d["kinds"]["doc"], d["todo"], d["unread"]), ([1], [3], [], 0, 2))
        self.assertEqual(kw.sort(ai_search.db_file()), 0)
        self.index({4: like["doc"]})        # index dohnal novy obrazek
        self.assertEqual((pk.view(ms)["todo"], kw.sort(ai_search.db_file()), pk.view(ms)["kinds"]["doc"]), (1, 1, [4]))
        with mock.patch.object(pk, "SURE", 0.6):        # jina pravidla: vsechno znovu
            self.assertEqual((pk.view(ms)["todo"], pk.view(ms)["kinds"]["draw"]), (4, []))
            self.assertEqual(kw.sort(ai_search.db_file()), 4)


if __name__ == "__main__":
    unittest.main()
