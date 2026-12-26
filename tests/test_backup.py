"""Zaloha slozek z pocitace proti falesnemu zarizeni."""
import hashlib
import os
import struct
import sys
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import pc_backup as pb                  # noqa: E402
import test_studio                      # noqa: E402


def exif_jpeg(date):
    """Nejmensi JPEG hlavicka s DateTimeOriginal."""
    tiff = (b"II*\0" + struct.pack("<I", 8) + struct.pack("<HHHII", 1, 0x8769, 4, 1, 26) + b"\0" * 4 +
            struct.pack("<HHHII", 1, 0x9003, 2, 20, 44) + b"\0" * 4 + date.encode() + b"\0")
    return b"\xff\xd8\xff\xe1\0\0Exif\0\0" + tiff


class BackupTest(unittest.TestCase):
    ids, setUpDevice, tearDownDevice = (test_studio.StudioTest.ids, test_studio.StudioTest.setUp,
                                        test_studio.StudioTest.tearDown)

    def setUp(self):
        self.setUpDevice()
        self.pc = os.path.join(self.tmp.name, "pc")
        ms.BACKUP, ms.BACKUP_FILE = None, os.path.join(self.tmp.name, "backup.json")
        self.addCleanup(setattr, pb, "CHUNK", pb.CHUNK)
        pb.CHUNK = 1000
        os.makedirs(self.pc)
        ms.sync()
        self.b = ms.get_backup()
        self.b.add(self.pc)

    def tearDown(self):
        self.tearDownDevice()

    def write(self, name, data, age=3600):
        path = os.path.join(self.pc, *name.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        os.utime(path, (time.time() - age,) * 2)
        return path

    def content(self, paths):
        out = []
        for p in paths:
            with open(p, "rb") as f:
                out.append((os.stat(p).st_mtime_ns, f.read()))
        return out

    def run_job(self, send=True, again=False):
        self.b.start(send, again)
        for _ in range(1000):
            if not self.b.busy.locked():
                return self.b.job
            time.sleep(0.01)
        self.fail("backup did not finish")

    def states(self):
        return {os.path.relpath(p, self.pc).replace(os.sep, "/"): v[0] for p, v in self.b.files.items()}

    def uploads(self):
        return [p for m, p, _ in self.dev.calls if m == "UPLOAD"]

    def test_uploads_missing_once_and_leaves_files_alone(self):
        small, big, video = b"a" * 500, b"b" * 2500, b"v" * 700
        paths = [self.write("2020/a.jpg", small), self.write("big.JPG", big), self.write("clip.mp4", video),
                 self.write("copy/of a.jpg", small)]
        self.write("notes.txt", b"x")
        before = self.content(paths)
        job = self.run_job(send=False)
        self.assertEqual((set(self.states().values()), self.uploads()), ({"missing"}, []))
        job = self.run_job()
        self.assertEqual((job["error"], job["sent"], self.b.errors), (None, 3, {}))
        self.assertEqual(set(self.states().values()), {"ok"})
        self.assertEqual(sorted(self.dev.files.values()), sorted([small, big, video]))
        self.assertEqual(self.uploads().count("content/chunk"), 3)
        self.dev.calls.clear()
        self.b = ms.BACKUP = None
        self.b = ms.get_backup()        # po restartu
        self.assertEqual(self.run_job()["sent"], 0)
        self.assertEqual(self.uploads(), [])
        self.assertEqual(self.content(paths), before)

    def test_video_goes_in_one_piece_and_is_read_gradually(self):
        old, pb.PIECE = pb.PIECE, 100
        self.addCleanup(setattr, pb, "PIECE", old)
        raw, seen = bytes(range(256)) * 10, []
        path = self.write("clip.mp4", raw)
        cid, fresh = pb.upload(path, len(raw), 1000, ms.backup_send, seen.append)
        self.assertEqual((fresh, self.dev.files[cid], self.uploads()), (True, raw, ["content"]))
        self.assertEqual((seen[0], seen[-1], len(seen)), (100, len(raw), 26))
        self.assertEqual(pb.upload(path, len(raw), 1000, ms.backup_send), (cid, False))

        with self.assertRaises(InterruptedError):       # preruseni uprostred nic neulozi
            pb.upload(self.write("b.mp4", raw[::-1]), len(raw), 1000, ms.backup_send, seen.append, lambda: len(seen) > 30)
        self.assertEqual(list(self.dev.files), [cid])

    def test_large_video_goes_in_parts(self):
        old, pb.WHOLE = pb.WHOLE, 2000
        self.addCleanup(setattr, pb, "WHOLE", old)
        self.dev.limit = 1500
        for size, ways in ((1400, ["content"]), (1800, ["content"] + 2 * ["content/chunk"]), (2500, 3 * ["content/chunk"])):
            raw = os.urandom(size)
            cid, _ = pb.upload(self.write("{}.mp4".format(size), raw), size, 1000, ms.backup_send)
            self.assertEqual((self.uploads(), self.dev.files[cid]), (ways, raw))
            self.dev.calls.clear()

    def test_finds_photo_already_on_device_under_other_name(self):
        self.dev.photo(5, filename="IMG_1.jpg", filesize=4, checksum=hashlib.sha1(b"same").hexdigest())
        self.write("prejmenovana.jpg", b"same")
        self.write("jina.jpg", b"diff")         # stejna velikost, jiny obsah
        self.run_job(send=False)
        self.assertEqual(self.states(), {"prejmenovana.jpg": "ok", "jina.jpg": "missing"})

    def test_video_by_name_and_renamed_video_by_content(self):
        self.dev.store("VID_1.mp4", b"w" * 90, True)
        self.write("vid_1.MP4", b"w" * 90)
        self.write("dovolena.mp4", b"w" * 90)
        self.write("jine.mp4", b"z" * 90)
        self.run_job(send=False)
        self.assertEqual(self.states(), {"vid_1.MP4": "ok", "dovolena.mp4": "ok", "jine.mp4": "missing"})

    def test_deleted_on_device_is_not_sent_again(self):
        self.write("a.jpg", b"a" * 50)
        self.run_job()
        cid = self.ids()[0]
        self.dev.write("DELETE", "content", [cid])
        self.assertEqual(self.run_job()["sent"], 0)
        self.assertEqual(self.states(), {"a.jpg": "trash"})
        self.dev.add("Content", [{"id": cid}], 20)
        self.dev.stored.clear()
        self.assertEqual(self.run_job()["sent"], 0)
        self.assertEqual(self.states(), {"a.jpg": "removed"})
        self.assertEqual(self.run_job(again=True)["sent"], 1)
        self.assertEqual(self.states(), {"a.jpg": "ok"})

    def test_resumes_after_failed_chunk(self):
        self.write("clip.mp4", bytes(range(250)) * 10)
        self.dev.chunk_fail = 1
        self.assertEqual((self.run_job()["error"], self.b.errors), (None, {}))
        self.assertEqual(list(self.dev.files.values()), [bytes(range(250)) * 10])

    def test_chunked_photo_gets_its_date(self):
        path = self.write("velka.jpg", b"b" * 2500, age=86400 * 200)
        self.run_job()
        self.assertEqual(self.b.undated, {})
        wall = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(int(os.stat(path).st_mtime)))
        self.assertEqual(next(iter(ms.CAT.tables["content"].values()))["taken"], wall)

    def test_waits_for_device_and_resends_dropped_file(self):
        self.addCleanup(setattr, pb, "PROBE_AFTER", pb.PROBE_AFTER)
        self.write("velka.jpg", b"b" * 2500)
        self.dev.hold = True
        self.run_job()
        self.assertEqual((self.states(), self.b.errors), ({"velka.jpg": "waiting"}, {}))
        self.b = ms.BACKUP = None
        self.b = ms.get_backup()                    # rozdelana prace prezije restart
        pb.PROBE_AFTER = -1
        self.assertEqual(self.run_job()["sent"], 0)
        self.assertEqual(self.states(), {"velka.jpg": "waiting"})
        self.dev.release(drop=True)
        self.b.settle()
        self.assertEqual(self.states(), {"velka.jpg": "missing"})
        self.assertEqual(self.run_job()["sent"], 1)
        self.dev.release()
        self.b.settle()                             # objevi se az po skonceni behu, i tak dostane datum
        self.assertEqual((self.states(), self.b.pending, self.b.undated), ({"velka.jpg": "ok"}, {}, {}))
        self.assertTrue([c for c in ms.CAT.tables["content"].values() if c.get("type")][0]["taken"])

    def test_backup_waits_for_a_recovered_device(self):
        clock, health = test_studio.health_clock(self)
        self.write("a.jpg", exif_jpeg("2024:05:01 10:00:00"))
        started, real = [], self.b.start
        self.b.start = lambda *a, **kw: started.append((a, kw)) or setattr(self.b, "wanted", None)
        settled, self.b.settle = [], lambda: settled.append(1)
        self.b.set_auto(True)
        ms.backup_tick()
        self.assertEqual((started, settled, ms.backup_status()["settling"]), ([], [], True))
        ms.backup_action({"action": "send"})            # bez vypadku smi clovek zacit hned
        self.assertEqual(len(started), 1)
        ms.backup_tick()
        self.assertEqual((len(started), len(settled)), (1, 1))      # rucni zaloha se dokonci, automaticka jeste ceka
        health.note(False)
        clock[0] += 300
        health.note(True)
        st = ms.backup_action({"action": "send", "again": True})
        self.assertEqual((len(started), st["wanted"], st["settling"]), (1, True, True))
        self.assertFalse(ms.backup_action({"action": "cancel"})["wanted"])
        ms.backup_action({"action": "send", "again": True})
        ms.backup_tick()
        self.assertEqual((len(started), len(settled)), (1, 1))
        clock[0] += 601
        ms.backup_tick()
        self.assertEqual((started[1:], ms.backup_status()["settling"]), ([((True, True), {})], False))
        ms.backup_tick()
        self.assertEqual(started[2:], [((True,), {"auto": True})])
        self.b.start = real

    def test_auto_stops_resending_file_the_device_keeps_dropping(self):
        path = self.write("a.jpg", b"a" * 50)
        self.run_job(send=False)
        value = hashlib.sha1(b"a" * 50).hexdigest()
        self.b.sums[path] = [50, os.stat(path).st_mtime_ns, value]
        self.b.dropped[value] = pb.DROPS
        self.b.send_all((pb.MISSING,), auto=True)
        self.assertEqual((self.uploads(), list(self.b.errors)), ([], [path]))
        self.b.send_all((pb.MISSING,))              # rucne to zkusit jde
        self.assertEqual(self.states(), {"a.jpg": "ok"})

    def test_existing_undated_photo_keeps_its_date(self):
        # soubor uz v zarizeni byl, jen o nem katalog v pocitaci nevedel; cizi datum se nemeni
        self.write("a.jpg", b"a" * 50)
        self.b.check()
        self.dev.store("a.jpg", b"a" * 50, False)
        self.b.send_all((pb.MISSING,))
        self.assertEqual(self.states(), {"a.jpg": "ok"})
        self.assertFalse([c for c in self.dev.calls if c[0] == "PUT"])

    def test_unsupported_is_tried_once(self):
        self.dev.unsupported = ("webp",)
        self.write("a.webp", b"a")
        self.run_job()
        self.run_job()
        self.assertEqual((self.states(), len(self.uploads())), ({"a.webp": "refused"}, 1))

    def test_false_duplicate_is_reported_not_trusted(self):
        # zarizeni tvrdi, ze soubor ma, ale v katalogu je neco jineho
        self.dev.photo(5, filename="x.jpg", filesize=9)
        self.dev.stored[hashlib.sha1(b"a" * 50).hexdigest()] = 5
        path = self.write("a.jpg", b"a" * 50)
        self.run_job()
        self.assertEqual(self.states(), {"a.jpg": "missing"})
        self.assertIn(path, self.b.errors)

    def test_stops_when_device_is_gone(self):
        for i in range(9):
            self.write("{}.jpg".format(i), b"a" * (50 + i))
        self.b.send = lambda *a: (_ for _ in ()).throw(pb.BackupError("nic"))
        self.assertIn("nic", self.run_job()["error"])
        self.assertEqual(len(self.b.errors), 5)

    def test_skips_fresh_and_hidden_and_cloud_files(self):
        self.write("kopiruje.jpg", b"a", age=1)
        self.write(".skryte/a.jpg", b"a")
        self.run_job()
        self.assertEqual(self.states(), {})

    def test_folders(self):
        sub = os.path.dirname(self.write("sub/a.jpg", b"a"))
        with self.assertRaises(pb.BackupError):
            self.b.add(sub)                     # uz je soucasti
        with self.assertRaises(pb.BackupError):
            self.b.add("relativni")
        self.b.remove(self.pc)
        self.b.add(sub)
        self.b.add(self.pc)                     # nadrazena nahradi podslozku
        self.assertEqual(self.b.folders, [self.pc])

    def test_taken_at(self):
        want = int(time.mktime((2019, 7, 6, 5, 4, 3, 0, 0, -1)))
        self.assertEqual(pb.taken_at(self.write("a.jpg", exif_jpeg("2019:07:06 05:04:03"))), want)
        named = self.write("IMG_20190706_050403.jpg", b"nic")
        self.assertEqual(pb.taken_at(named, ms.date_from_name), want)
        mvhd = struct.pack(">I4sII", 20, b"mvhd", 0, want + 2082844800) + b"\0" * 4
        clip = struct.pack(">I4s", 8, b"ftyp") + struct.pack(">I4s", 8 + len(mvhd), b"moov") + mvhd
        self.assertEqual(pb.taken_at(self.write("a.mp4", clip)), want)
        plain = self.write("bez.jpg", b"nic", age=5000)
        self.assertEqual(pb.taken_at(plain), int(os.stat(plain).st_mtime))


if __name__ == "__main__":
    unittest.main()
