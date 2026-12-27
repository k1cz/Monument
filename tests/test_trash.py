"""Trvale mazani z kose proti falesnemu zarizeni."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import file_fix as ff                   # noqa: E402
import monument_studio as ms            # noqa: E402
import test_studio                      # noqa: E402
import trash_bin                        # noqa: E402
import video_compress as vc             # noqa: E402
from fake_monument import OTHER         # noqa: E402

NOW = ("DELETE", "content/now")


class TrashTest(unittest.TestCase):
    setUpDevice, tearDown = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def setUp(self):
        self.setUpDevice()
        for obj, name in ((ms, "COMPRESS"), (ff, "FIXER")):
            self.addCleanup(setattr, obj, name, getattr(obj, name))
            setattr(obj, name, None)
        for i in (1, 2, 3):
            self.dev.photo(i, "2020-05-01 10:00:00", filesize=1000 * i, deleted_at=5 if i < 3 else None)
        ms.sync()

    def purge(self, *ids):
        return ms.run_op({"op": "purge", "ids": list(ids)})

    def trash(self):
        return sorted(i["id"] for i in ms.view_trash()["items"])

    def deleted(self):
        return [c[2] for c in self.dev.calls if c[:2] == NOW]

    def test_only_the_chosen_items_go(self):
        self.assertEqual(self.purge(1), {"ok": True})
        self.assertEqual((self.trash(), self.deleted()), ([2], [[1]]))
        self.assertNotIn(1, ms.CAT.tables["content"])

    def test_items_outside_the_trash_are_never_sent(self):
        self.dev.photo(4, user_id=OTHER, deleted_at=5)
        self.purge(1, 3, 4, 99)
        self.assertEqual(self.deleted(), [[1]])
        self.assertRaises(ms.OpError, self.purge, 3)
        self.assertEqual(self.deleted(), [[1]])

    def test_item_restored_meanwhile_elsewhere_stays(self):
        self.dev.write("POST", "content/recover", [2])      # Studio o tom jeste nevi
        self.assertEqual(self.trash(), [1, 2])
        self.purge(1, 2)
        self.assertEqual(self.deleted(), [[1]])
        self.assertIn(2, ms.CAT.tables["content"])

    def test_item_trashed_after_the_confirmation_stays(self):
        shown = self.trash()
        self.dev.write("DELETE", "content", [3])
        self.purge(*shown)
        self.assertEqual(self.trash(), [3])

    def test_large_trash_goes_in_parts_and_stops_after_an_error(self):
        ids = list(range(1000, 1450))
        for i in ids:
            self.dev.photo(i, deleted_at=5)
        ms.sync()
        real, seen = self.dev.write, []

        def write(method, path, body):
            if (method, path) == NOW:
                seen.append(len(body))
                if len(seen) == 2:
                    return 500
            return real(method, path, body)
        self.dev.write = write
        self.assertIn("warning", self.purge(*ids))
        self.assertEqual((seen, len(self.trash())), ([200, 200], 252))
        self.dev.write = real
        self.assertEqual(self.purge(*self.trash()), {"ok": True})
        self.assertEqual(self.trash(), [])

    def test_refusal_is_an_error(self):
        self.dev.write = lambda *a: 403
        self.assertRaisesRegex(ms.OpError, "HTTP 403", self.purge, 1)
        self.assertEqual(self.trash(), [1, 2])

    def test_info_names_replaced_originals(self):
        for cid, name, dead in ((10, "a.mp4", 5), (11, "a_komprese.mp4", None), (12, "b.mp4", 5), (13, "c.mp4", 5), (14, "c_komprese.mp4", 5),
                                (15, "d.mp4", 5)):
            self.dev.photo(cid, type=2, filename=name, filesize=100, duration=8, deleted_at=dead)
        ms.sync()
        c = ms.get_compress()
        c.past[10] = {"tried": {"normal": [100, 50, 98]}}               # stara vymena, jen podle nazvu
        c.jobs[13] = {"id": 13, "state": vc.DONE, "new_id": 14}         # nova verze je taky v kosi
        c.jobs[15] = {"id": 15, "state": vc.READY}
        ff.fixer(ms).jobs[1] = {"id": 1, "state": ff.DONE, "new_id": 3}
        self.assertEqual(trash_bin.info(ms, [1, 10, 12, 13, 15, 3]),
                         {"ids": [1, 10, 12, 13, 15], "size": 1400, "videos": 2, "photos": 1, "names": ["a.mp4", "c.mp4"],
                          "last": 1, "last_names": ["c.mp4"]})
        self.assertEqual(self.dev.calls, [])

    def test_history_keeps_the_new_version_after_leaving_the_list(self):
        c = ms.get_compress()
        c.remember({"id": 1, "new_id": 3, "quality": "normal", "size": 9, "new_size": 4}, True)
        self.assertEqual(trash_bin.info(ms, [1])["videos"], 1)


if __name__ == "__main__":
    unittest.main()
