"""Ukladani stavu Studia: kdyz Windows soubor na chvili nepusti, zkusi se to znovu a stary obsah zustane cely."""
import json
import os
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import safe_file                        # noqa: E402
import studio_launcher                  # noqa: E402
import test_studio                      # noqa: E402

REAL = os.replace


def busy(times):
    """os.replace, ktery nejdriv nekolikrat selze jako Windows u otevreneho souboru."""
    left = [times]

    def replace(a, b):
        if left[0]:
            left[0] -= 1
            raise PermissionError(13, "Access is denied", a, 5, b)
        return REAL(a, b)
    return mock.patch.object(os, "replace", side_effect=replace)


class SafeFileTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = os.path.join(tmp.name, "stav.json")
        p = mock.patch.object(safe_file, "WAITS", (0.001,) * 5)
        p.start()
        self.addCleanup(p.stop)

    def read(self):
        with open(self.path, encoding="utf-8") as f:
            return f.read()

    def test_file_busy_for_a_moment(self):
        safe_file.write(self.path, "stary")
        with busy(4) as r:
            safe_file.write(self.path, "nový")
        self.assertEqual((self.read(), r.call_count), ("nový", 5))

    def test_file_busy_for_long_keeps_the_old_content(self):
        safe_file.write(self.path, "stary")
        with busy(99), self.assertRaises(PermissionError):
            safe_file.write(self.path, "novy")
        self.assertEqual((self.read(), os.listdir(os.path.dirname(self.path))), ("stary", ["stav.json"]))
        safe_file.write(self.path, "novy")
        self.assertEqual(self.read(), "novy")

    def test_two_threads_do_not_mix_their_content(self):
        errors = []

        def work(c):
            try:
                for _ in range(20):
                    safe_file.write(self.path, c * 500000)
            except OSError as e:
                errors.append(e)
        threads = [threading.Thread(target=work, args=(c,)) for c in "abcd"]
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            if os.path.exists(self.path):
                text = self.read()
                self.assertEqual((len(text), len(set(text))), (500000, 1))
        self.assertEqual(errors, [])

    def test_launcher_tries_again_too(self):
        with mock.patch.object(studio_launcher, "STATE", self.path), mock.patch.object(studio_launcher.time, "sleep"), busy(2):
            studio_launcher.store(want="x")
        self.assertEqual(json.loads(self.read()), {"want": "x"})


class CatalogTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)

    def test_unsaved_catalog_is_saved_later(self):
        self.dev.photo(1, "2020-05-01 10:00:00")
        ms.sync()
        ms._save_timer.cancel()
        ms.save_catalog()
        self.dev.photo(2, "2020-05-01 10:00:00")
        ms.sync()
        with busy(99), mock.patch("builtins.print") as out:
            ms._save_catalog_timer()
        self.assertIn("trying again", out.call_args[0][0])
        ms.load_catalog()
        self.assertEqual(set(ms.CAT.tables["content"]), {1})        # na disku je cely predchozi stav
        ms.sync()
        self.assertEqual((ms._save_timer.interval, ms._save_timer.is_alive()), (3, True))
        with busy(99), mock.patch("builtins.print"):
            ms._save_catalog_timer()
        self.assertEqual((ms._save_timer.interval, ms._save_timer.is_alive()), (ms.SAVE_AGAIN, True))
        ms._save_timer.cancel()
        ms._save_timer.function()                                   # jako po uplynuti te doby
        ms.load_catalog()
        self.assertEqual(set(ms.CAT.tables["content"]), {1, 2})


if __name__ == "__main__":
    unittest.main()
