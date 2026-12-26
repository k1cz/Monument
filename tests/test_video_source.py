"""Cim bylo video natoceno: podle zapisu, nazvu souboru a fotek ze stejne doby."""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import test_studio                      # noqa: E402
import video_source                     # noqa: E402

DAY = 86400


class SourceTest(unittest.TestCase):
    def of(self, name, at, photos, camera=None):
        items = [{"id": n, "type": 1, "filename": f, "at": t, "camera": cam} for n, (f, t, cam) in enumerate(photos, 10)]
        items.append({"id": 1, "type": 2, "filename": name, "at": at, "camera": camera})
        return video_source.sources(items, lambda c: c["camera"], lambda c: c["at"])[1]

    def test_phone_is_the_one_that_took_photos_around_that_time(self):
        old = [("20250101_1200{:02d}.jpg".format(n), n, "S24") for n in range(5)]
        new = [("20260601_1200{:02d}.jpg".format(n), 500 * DAY + n, "S25") for n in range(5)]
        other = [("IMG_20250101_1200{:02d}.jpg".format(n), n, "Vivo") for n in range(5)]
        photos = old + new + other
        self.assertEqual(self.of("20250102_100000.mp4", DAY, photos), "S24")
        self.assertEqual(self.of("20260602_100000(0).mp4", 501 * DAY, photos), "S25")
        self.assertEqual(self.of("VID_20250102_100000123.mp4", DAY, photos), "Vivo")
        self.assertEqual(self.of("20250702_100000.mp4", 200 * DAY, photos), "")     # v te dobe se nefotilo
        self.assertEqual(self.of("20250102_100000.mp4", None, photos), "")
        self.assertEqual(self.of("Danny.mp4", DAY, photos), "")
        mixed = old[:3] + [("20250101_13000{}.jpg".format(n), 10 + n, "A70") for n in range(2)]
        self.assertEqual(self.of("20250101_120001.mp4", 5, mixed), "")              # dva telefony zaroven

    def test_recorded_camera_and_telling_names_come_first(self):
        photos = [("20250101_1200{:02d}.jpg".format(n), n, "S24") for n in range(5)]
        self.assertEqual(self.of("20250101_120001.mp4", 1, photos, "HERO7 Black"), "HERO7 Black")
        for name, want in (("GX010217.MP4", "GoPro"), ("dji_fly_20260401_120000_1.mp4", "DJI"), ("VID-20170101-WA0001.mp4", "WhatsApp"),
                           ("20170101-WA0001.mp4", "WhatsApp")):
            self.assertEqual(self.of(name, 1, photos), want)

    def test_cleanup_has_every_video_with_its_device(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        self.dev.add("Camera", [{"id": 9, "model": "S24"}])
        for n in range(5):
            self.dev.photo(10 + n, "2025-01-01 12:00:0{}".format(n), filename="20250101_12000{}.jpg".format(n), camera_id=9)
        self.dev.photo(1, "2025-01-02 10:00:00", type=2, filename="20250102_100000.mp4", filesize=5)
        self.dev.photo(2, "2025-01-02 10:00:00", type=2, filename="Danny.mp4", filesize=9)
        ms.sync()
        out = ms.view_cleanup()
        self.assertEqual((out["videos"], out["from"]), ([2, 1], {1: "S24", 2: ""}))


if __name__ == "__main__":
    unittest.main()
