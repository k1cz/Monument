"""Komprese videi proti falesnemu zarizeni. Prevod dela nahradni nastroj, skutecny ffmpeg jen v TestRealFfmpeg."""
import hashlib
import json
import os
import struct
import subprocess
import sys
import tempfile
import types
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ffmpeg_tool                      # noqa: E402
import monument_studio as ms            # noqa: E402
import original_read                    # noqa: E402
import pc_backup as pb                  # noqa: E402
import phone_link as pl                 # noqa: E402
import test_studio                      # noqa: E402
import video_compress as vc             # noqa: E402
from fake_monument import OTHER         # noqa: E402

PLACE = "+49.5940+017.2510/"


def box(kind, body):
    return struct.pack(">I4s", 8 + len(body), kind) + body


def mp4(size):
    """Nejmensi soubor se stavbou MP4 a moov na konci."""
    moov = box(b"moov", box(b"mvhd", b"\0" * 100) + box(b"udta", box(b"name", b"x")))
    head = box(b"ftyp", b"isom")
    return head + box(b"mdat", b"v" * (size - len(head) - len(moov) - 8)) + moov


class FakeTool:
    """Misto ffmpegu zapise soubor dane velikosti a tvrdi o nem to, co test potrebuje."""

    def __init__(self):
        self.new_size, self.runs = 3000, []
        self.source, self.result = self.info(), self.info(codec_name="hevc")
        self.during = lambda: None

    @staticmethod
    def info(length=10.0, place=PLACE, **video):
        return {"format": {"duration": str(length), "tags": {"location": place} if place else {}},
                "streams": [dict({"index": 0, "codec_type": "video", "codec_name": "h264", "width": 1920, "height": 1080,
                                  "pix_fmt": "yuv420p", "nb_frames": "300"}, **video), {"index": 1, "codec_type": "audio", "codec_name": "aac"}]}

    def find(self):
        return "ffmpeg", "ffprobe"

    def has_encoder(self, name):
        return True

    def probe(self, path):
        return self.source if os.path.basename(path).startswith("source") else self.result

    def packets(self, path, index):
        return []

    def run(self, args, on_progress=None, cancelled=None, cwd=None):
        self.runs.append(args)
        self.during()
        if cancelled and cancelled():
            raise InterruptedError
        if cwd:
            with open(os.path.join(cwd, "vmaf.json"), "w") as f:
                f.write('{"pooled_metrics": {"vmaf": {"mean": 95.44}}}')
        if args[-1] != "-":
            with open(args[-1], "wb") as f:
                f.write(mp4(self.new_size))
            if on_progress:
                on_progress(10)


class CompressTest(unittest.TestCase):
    ids, setUpDevice, tearDownDevice = (test_studio.StudioTest.ids, test_studio.StudioTest.setUp,
                                        test_studio.StudioTest.tearDown)

    def setUp(self):
        self.setUpDevice()
        ms.BACKUP, ms.BACKUP_FILE, ms.COMPRESS = None, os.path.join(self.tmp.name, "backup.json"), None
        self.addCleanup(setattr, pb, "CHUNK", pb.CHUNK)
        pb.CHUNK = 1000
        self.video(1)
        ms.sync()
        self.c = ms.get_compress()
        self.tool = self.c.tool = FakeTool()

    def tearDown(self):
        ms.COMPRESS = None
        self.tearDownDevice()

    def video(self, cid, size=9000, **kw):
        raw = mp4(size)
        self.dev.files[cid] = raw
        self.dev.photo(cid, "2024-05-01 10:00:00", **dict(dict(type=2, filename="VID_{}.mp4".format(cid), filesize=size,
                                                               checksum="v{}".format(cid), duration=1.0), **kw))

    def make(self, *ids):
        self.c.add(list(ids or (1,)), "normal")
        while self.c.work(vc.QUEUED, self.c.make):
            pass

    def send(self):
        return self.c.work(vc.SEND, self.c.send)

    def state(self, cid=1):
        return self.c.jobs[cid]["state"]

    def trashed(self):
        return [i["id"] for i in ms.view_trash()["items"]]

    def writes(self):
        return [c for c in self.dev.calls]

    def test_conversion_changes_nothing_on_the_device(self):
        self.make()
        job = self.c.jobs[1]
        self.assertEqual((job["state"], job["size"], job["score"]), (vc.READY, 9000, 95.4))
        self.assertLess(job["new_size"], 4000)
        self.assertEqual(self.writes(), [])
        self.assertFalse(self.send())
        # stazeny original uz nezabira misto, zustaly z nej jen obrazky pro porovnani
        pictures = [k + "_{}.jpg".format(n) for k in ("after", "before") for n in range(3)]
        self.assertEqual(sorted(os.listdir(self.c.home(1))), ["VID_1_komprese.mp4"] + pictures)
        self.assertEqual((job["pictures"], self.c.picture(1, 2, True)), (3, os.path.join(self.c.home(1), "after_2.jpg")))
        self.assertIsNone(self.c.picture(1, 3, True))
        starts = [a[1] for a in self.tool.runs if a[0] == "-ss"]
        self.assertEqual(starts, ["2.000", "2.000", "5.000", "5.000", "8.000", "8.000"])    # stejne okamziky

    def test_phone_replaces_only_one_confirmed_video(self):
        self.video(2)
        ms.sync()
        link = types.SimpleNamespace(app=ms, serial=lambda: "")
        def ask(do, **kw):
            return pl._compress(link, dict(kw, do=do))
        self.assertEqual(ask("add", ids=[1, 2], quality="normal"), {})
        self.assertEqual(ask("add", ids=[99], quality="normal"), {"failed": "library"})
        while self.c.work(vc.QUEUED, self.c.make):
            pass
        state = ask("state")
        self.assertEqual([(j["id"], j["state"], j["score"], j["pictures"], j["error"]) for j in state["jobs"]], [(1, "ready", 95.4, 3, None), (2, "ready", 95.4, 3, None)])
        self.assertNotIn(self.tmp.name, str(state))
        with open(self.c.output(1), "rb") as f:
            whole = f.read()
        piece = ask("file", id=1, **{"from": 100})
        self.assertEqual((piece.path, piece.start, piece.size), (self.c.output(1), 100, len(whole)))
        self.assertTrue(ask("picture", id=1, n=0, after=True))
        self.assertEqual((ask("picture", id=1, n=9), ask("file", id=5)), ({"failed": "gone"}, {"failed": "gone"}))
        for bad in (dict(do="replace", ids=[1, 2]), dict(do="replace", id="1"), dict(do="replace"), dict(do="add", ids=[], quality="normal"),
                    dict(do="add", ids=[1] * 101, quality="normal"), dict(do="install", id=1), dict(do="file", id=1, **{"from": len(whole)})):
            with self.assertRaises(pl.LinkError):
                pl._compress(link, bad)
        self.assertEqual(self.writes(), [])
        self.assertEqual(ask("replace", id=1), {})
        self.send()
        self.assertEqual((self.state(1), self.state(2), self.trashed()), (vc.DONE, vc.READY, [1]))
        self.assertEqual(ask("replace", id=1), {"failed": "state"})
        self.assertEqual(pl._compress_trouble("Originál se nepodařilo stáhnout: C:/tajna"), "silent")

    def test_confirmed_video_replaces_original_with_date_album_and_favourite(self):
        album = ms.run_op({"op": "album_create", "name": "A", "ids": [1]})["album"]
        ms.run_op({"op": "album_cover", "album": album, "id": 1})
        ms.run_op({"op": "fav_add", "ids": [1]})
        self.make()
        self.c.replace([1])
        self.send()
        self.assertEqual((self.state(), self.c.jobs[1].get("error")), (vc.DONE, None))
        new = self.c.jobs[1]["new_id"]
        self.assertEqual((self.ids(), self.trashed()), ([new], [1]))
        rows = ms.CAT.tables["content"]
        self.assertEqual(ms.shot_time(rows[new]), ms.shot_time(rows[1]))
        a = next(a for a in ms.view_library()["albums"] if a["id"] == album)
        self.assertEqual((a["ids"], a["cover"]), ([new], new))
        self.assertTrue(ms.view_library()["items"][0]["fav"])
        self.assertFalse(os.path.exists(self.c.home(1)))

    def test_order_original_goes_last(self):
        self.make()
        self.c.replace([1])
        self.send()
        calls = [(m, p) for m, p, _ in self.dev.calls]
        self.assertEqual(calls[-1], ("DELETE", "content"))
        self.assertEqual(calls.count(("DELETE", "content")), 1)

    def test_damaged_upload_keeps_original(self):
        self.make()
        self.c.replace([1])
        store = self.dev.store
        self.dev.store = lambda name, raw, *a, **k: store(name, raw[:-1] + b"?", *a, **k)
        self.send()
        self.assertEqual(self.state(), vc.ERROR)
        self.assertIn("liší", self.c.jobs[1]["error"])
        self.assertEqual(self.trashed(), [])

    def test_slow_checks_can_be_turned_off(self):
        self.addCleanup(ms.CONFIG.pop, "checks", None)
        for cid, readback, damage, state in ((2, False, False, vc.DONE), (3, False, True, vc.ERROR), (4, True, False, vc.DONE), (5, True, True, vc.ERROR)):
            ms.CONFIG["checks"] = {"readback": readback, "play": False, "score": False}
            self.video(cid, 9000 + cid)
            ms.sync()
            self.tool.new_size, self.tool.runs = 3000 + cid, []
            self.make(cid)
            self.assertFalse([a for a in self.tool.runs if a[-1] == "-"])
            self.assertEqual((self.c.jobs[cid]["score"], self.c.jobs[cid]["unscored"]), (None, True))
            store = self.dev.store

            def keep(name, raw, *a, **k):       # zarizeni zna jen otisk nazvu jako u velkych videi
                got = store(name, raw[:-1] + b"?" if damage else raw, *a, **k)
                self.dev.add("Content", [{"id": max(self.dev.files), "checksum": "nazev"}])
                return got
            with mock.patch.object(self.dev, "store", keep), \
                    mock.patch.object(self.c.dev, "open", wraps=self.c.dev.open) as whole:
                self.c.replace([cid])
                self.send()
            self.assertEqual((self.state(cid), cid in self.trashed(), whole.called), (state, not damage, readback))
        self.assertIn("liší", self.c.jobs[3]["error"])

    def test_which_checks_run_can_be_set(self):
        self.addCleanup(ms.CONFIG.pop, "checks", None)
        self.addCleanup(setattr, ms, "CONFIG_FILE", ms.CONFIG_FILE)
        ms.CONFIG_FILE = os.path.join(self.tmp.name, "config.json")
        self.assertEqual(ms.compress_checks.view(ms.CONFIG), {"readback": False, "play": True, "score": True})
        want = {"readback": True, "play": True, "score": True}
        self.assertEqual(ms.compress_checks_save(want), want)
        self.assertRaises(ValueError, ms.compress_checks_save, {"readback": False})

    def test_missing_place_or_people_waits_for_user(self):
        self.dev.add("Content", [{"id": 1, "geo_lat": 49.5, "geo_lon": 17.2}])
        self.dev.person(5, "Alena")
        self.dev.face(9, [1], 5, 1)
        ms.sync()
        self.make()
        self.c.replace([1])
        self.send()
        self.assertEqual((self.state(), self.c.jobs[1]["lost"]), (vc.REVIEW, ["place", "people"]))
        self.assertEqual(self.trashed(), [])
        self.c.accept_loss(1)
        self.send()
        self.assertEqual((self.state(), self.trashed()), (vc.DONE, [1]))

    def test_undo_keeps_original(self):
        self.dev.add("Content", [{"id": 1, "geo_lat": 49.5, "geo_lon": 17.2}])
        ms.sync()
        self.make()
        self.c.replace([1])
        self.send()
        new = self.c.jobs[1]["new_id"]
        self.c.undo(1)
        self.assertEqual((self.ids(), self.trashed(), self.c.jobs), ([1], [new], {}))

    def test_undo_never_trashes_item_that_was_there_before(self):
        self.dev.add("Content", [{"id": 1, "geo_lat": 49.5, "geo_lon": 17.2}])
        ms.sync()
        self.make()
        with open(self.c.output(1), "rb") as f:
            self.dev.store("VID_1_komprese.mp4", f.read(), False)        # stejny obsah uz v Monumentu je
        self.c.replace([1])
        self.send()
        job = self.c.jobs[1]
        self.assertEqual((job["state"], job["existing"]), (vc.REVIEW, True))
        self.c.undo(1)
        self.assertEqual((sorted(self.ids()), self.trashed()), ([1, job["new_id"]], []))

    def test_device_still_processing_then_drops_file(self):
        self.dev.hold = True
        self.make()
        self.c.replace([1])
        self.send()
        job = self.c.jobs[1]
        self.assertEqual((job["state"], self.trashed()), (vc.SEND, []))
        self.assertFalse(self.send())           # dalsi pokus az za chvili
        self.dev.release(drop=True)
        job["next"] = 0
        self.send()
        self.assertEqual((job["new_id"], job["state"], self.trashed()), (None, vc.ERROR, []))    # znovu ho posle jen clovek
        self.dev.hold, job["next"] = False, 0
        self.c.retry(1)
        self.send()
        self.assertEqual((job["state"], self.trashed()), (vc.DONE, [1]))

    def test_result_made_before_the_frame_fix_is_converted_again(self):
        self.make()
        for score, frames, state in ((95.4, None, vc.READY), (None, True, vc.READY), (None, None, vc.QUEUED)):
            self.c.jobs[1].update(state=vc.READY, score=score, frames=frames)
            self.c.save()
            self.assertEqual(vc.Compressor(self.c.folder, self.c.dev, self.c.tool).jobs[1]["state"], state)

    def test_ruined_picture_is_never_offered(self):
        self.make()
        for state, score, want in ((vc.READY, 16.4, vc.QUEUED), (vc.SEND, 43.2, vc.QUEUED), (vc.SEND, 77.4, vc.SEND), (vc.DONE, 16.4, vc.DONE)):
            self.c.jobs[1].update(state=state, score=score, frames=True, confirmed_upload=True)
            self.c.save()
            job = vc.Compressor(self.c.folder, self.c.dev, self.c.tool).jobs[1]
            self.assertEqual(job["state"], want)
            if want == vc.QUEUED:
                self.assertFalse(job["confirmed_upload"])
        self.c.discard(1)
        with mock.patch.object(vc, "read_score", lambda path: 43.2):
            self.make()
        self.assertEqual((self.state(), self.c.jobs[1]["error"], self.c.output(1)), (vc.ERROR, vc.RUIN, None))

    def test_log_video_is_left_alone(self):
        self.tool.source["streams"][0].update(color_primaries="bt2020", color_transfer="unknown")
        self.make()
        self.assertEqual((self.c.jobs[1]["state"], self.c.jobs[1]["error"]), (vc.ERROR, "Video je natočené v Logu, zůstává v původní podobě"))
        for transfer, marks, log in (("smpte2084", {}, False), ("arib-std-b67", {}, False), ("bt709", {"com.samsung.android.logvideo": "V1.0"}, True)):
            info = self.tool.info(color_primaries="bt2020", color_transfer=transfer)
            info["format"]["tags"].update(marks)
            self.assertEqual(vc.is_log(info), log)
        self.assertFalse(vc.is_log(self.tool.info()))

    def test_log_is_known_before_anything_is_read_whole(self):
        self.video(2)
        self.dev.files[2] = self.dev.files[2][:-60] + b"sefd..Log_Video_Version_InfoV1.0SEFT".rjust(60, b"x")
        ms.sync()
        self.assertEqual(self.c.log_videos([1, 2]), {"log": [2], "unknown": 0})
        self.make(1, 2)
        self.assertEqual((self.state(1), self.state(2), self.c.jobs[2]["error"]), (vc.READY, vc.ERROR, vc.LOG))
        self.assertFalse(os.path.exists(self.c.home(2)))
        self.c.logs.clear()
        with mock.patch.object(self.c.dev, "tail", side_effect=OSError):
            self.assertEqual(self.c.log_videos([1, 2]), {"log": [], "unknown": 2})
        with mock.patch.object(self.c.dev, "may_start", return_value=False):
            self.assertEqual(self.c.log_videos([1, 2]), {"log": [], "unknown": 2})

    def test_hdr_pictures_get_plain_colors(self):
        self.tool.source["streams"][0]["color_transfer"] = self.tool.result["streams"][0]["color_transfer"] = "smpte2084"
        self.make()
        shots = [a for a in self.tool.runs if a[-1].endswith(".jpg")]
        self.assertEqual((len(shots), all("tonemap" in a[a.index("-vf") + 1] for a in shots)), (6, True))

    def test_failed_replacement_stops_the_others(self):
        for i in (2, 3):
            self.video(i, 9000 + i)
        ms.sync()
        self.make(1, 2, 3)
        self.c.replace([1, 2, 3])
        order, real = [], self.c.upload

        def upload(path, job, *a):
            order.append((job["id"], sorted(self.trashed())))
            if job["id"] == 2:
                raise vc.CompressError("nejde to")
            return real(path, job, *a)
        with mock.patch.object(self.c, "upload", upload):
            while self.c.work(vc.SEND, self.c.send):
                pass
        self.assertEqual(order, [(1, []), (2, [1])])            # druhe az po dokonceni prvniho, treti uz ne
        self.assertEqual([self.c.jobs[i]["state"] for i in (1, 2, 3)], [vc.DONE, vc.ERROR, vc.READY])
        self.assertTrue(self.c.jobs[3]["halted"])
        self.c.replace([3])
        self.send()
        self.assertEqual((self.c.jobs[3]["state"], self.c.jobs[3]["halted"]), (vc.DONE, False))

    def test_one_video_the_monument_does_not_file_does_not_stop_the_others(self):
        for i in (2, 3, 4, 5, 6):
            self.video(i, 9000 + i)
        ms.sync()
        self.make(1, 2, 3, 4, 5, 6)
        self.c.replace([1, 2, 3, 4, 5, 6])
        real = self.c.upload

        def upload(path, job, *a):
            if job["id"] in (1, 3, 4):
                raise vc.NotFiled("nezařadil")
            return real(path, job, *a)
        with mock.patch.object(self.c, "upload", upload):
            while self.c.work(vc.SEND, self.c.send):
                pass
        self.assertEqual([self.state(i) for i in range(1, 7)], [vc.ERROR, vc.DONE, vc.ERROR, vc.ERROR, vc.READY, vc.READY])   # az dve za sebou
        self.assertEqual(self.trashed(), [2])

    def test_output_of_ffmpeg_is_not_shown(self):
        self.tool.during = mock.Mock(side_effect=ffmpeg_tool.FfmpegOutput("[aac @ 0001] Input buffer exhausted"))
        with mock.patch.object(vc.studio_log, "note") as note:
            self.make()
        self.assertEqual(self.c.jobs[1]["error"], vc.BROKEN)
        self.assertIn("Input buffer", str(note.call_args_list))

    def test_phone_learns_which_originals_are_replaced(self):
        """Podle SHA-1 obsahu i podle otisku z katalogu, i kdyz uz original v kosi neni."""
        self.make()
        row, made = dict(ms.CAT.tables["content"][1]), hashlib.sha1(self.dev.files[1]).hexdigest()
        self.assertEqual(self.c.jobs[1]["source_sha1"], made)
        rows = lambda: ms.CAT.tables["content"].get
        self.assertEqual(self.c.originals(rows()), {})
        self.c.replace([1])
        self.send()
        new, out = self.c.jobs[1]["new_id"], self.c.jobs[1]
        link = {"id": new, "size": out["new_size"], "sha1": out["sha1"], "was": row["filesize"]}
        self.assertEqual(self.c.originals(rows()), {made: link, row["checksum"]: link})
        # vymena z doby, kdy se otisky nepsaly: vezme se z katalogu a zapise
        del self.c.past[1]["sums"]
        self.c.discard(1)
        self.assertEqual(self.c.originals(rows()), {row["checksum"]: dict(link, sha1="")})
        ms.COMPRESS = None
        c = ms.get_compress()
        gone = {k: v for k, v in ms.CAT.tables["content"].items() if k != 1}
        self.assertEqual(list(c.originals(gone.get)), [row["checksum"]])
        ask = {"user": ms.my_user_id(ms.CAT), "files": [{"sha1": hashlib.sha1(b"x").hexdigest(), "size": 9000}]}
        with mock.patch.object(pl, "_same_device"):
            link = types.SimpleNamespace(app=ms)
            self.assertEqual(pl._small(link, ask), {"found": []})
            c.past[1]["sums"] = [ask["files"][0]["sha1"]]
            self.assertEqual([(f["original"], f["id"], f["checksum"]) for f in pl._small(link, ask)["found"]],
                             [(ask["files"][0]["sha1"], new, ms.CAT.tables["content"][new]["checksum"])])
            ask["files"][0]["size"] = 9001
            self.assertEqual(pl._small(link, ask), {"found": []})
        ms.run_op({"op": "trash", "ids": [new]})
        self.assertEqual(c.originals(rows()), {})

    def test_clearing_a_list_leaves_videos_that_moved_on(self):
        self.make()                             # video 1 je mezitim hotove a ceka na potvrzeni
        self.video(2)
        ms.sync()
        self.c.add([2], "normal")
        vc.action(self.c, {"action": "discard", "state": "queued", "ids": [1, 2, 99]})
        self.assertEqual({k: j["state"] for k, j in self.c.jobs.items()}, {1: "ready"})

    def test_history_survives_and_replaced_video_is_not_offered_again(self):
        self.make()
        self.c.discard(1)
        self.c.add([1], "small")
        while self.c.work(vc.QUEUED, self.c.make):
            pass
        tried = self.c.status()["past"][1]["tried"]
        self.assertEqual((tried["normal"], tried["small"][0]), ([9000, 3030, 95.4], 9000))
        self.c.replace([1])
        self.send()
        new = self.c.jobs[1]["new_id"]
        self.c.discard(1)
        ms.COMPRESS = None
        c = ms.get_compress()                   # po novem spusteni
        self.assertEqual((c.jobs, c.past[new]["replaced"], c.past[new]["tried"]), ({}, "small", {"small": tried["small"]}))
        with self.assertRaisesRegex(vc.CompressError, "zkomprimované"):
            c.add([new], "high")
        self.video(5, filename="stare_komprese.mp4")
        self.video(6)
        ms.sync()
        c.add([5, 6, new], "high")
        self.assertEqual(list(c.jobs), [6])

    def test_small_gain_and_bad_results_are_refused(self):
        self.tool.new_size = 8500
        self.make()
        self.assertEqual(self.state(), vc.NOGAIN)
        self.tool.new_size = 3000
        for bad, text in ((dict(length=5.0), "délku"), (dict(width=1280, height=720), "rozlišení"), (dict(place=None), "polohu")):
            self.tool.result = FakeTool.info(**bad)
            self.make()
            self.assertEqual(self.state(), vc.ERROR)
            self.assertIn(text, self.c.jobs[1]["error"])
            self.assertFalse(os.path.exists(self.c.home(1)))
        self.assertEqual(self.writes(), [])

    def test_lean_video_is_not_even_downloaded(self):
        self.video(2, width=3840, height=2160, duration=202.0, filesize=573 * 10 ** 6)     # 2,7 Mbit/s na milion bodu
        ms.sync()
        self.c.dev.open = lambda *a, **kw: self.fail("downloaded")
        self.make(2)
        self.assertEqual(self.state(2), vc.NOGAIN)

    def test_no_score_when_frames_cannot_be_paired(self):
        self.tool.result = FakeTool.info(nb_frames="299")
        self.make()
        self.assertEqual((self.state(), self.c.jobs[1]["score"]), (vc.READY, None))

    def test_only_own_unedited_library_videos(self):
        self.video(2, user_id=OTHER)
        self.video(3, edited=1)
        self.video(4, deleted_at=5)
        self.dev.photo(5, "2024-05-01 10:00:00")
        ms.sync()
        for cid in (2, 3, 4, 5, 99):
            with self.assertRaises(vc.CompressError):
                self.c.add([1, cid], "normal")
        self.assertEqual(self.c.jobs, {})

    def test_original_changed_or_deleted_meanwhile(self):
        self.make()
        self.dev.add("Content", [{"id": 1, "filesize": 9001}])
        self.c.replace([1])
        self.send()
        self.assertIn("změnil", self.c.jobs[1]["error"])
        self.assertEqual(self.writes(), [])

    def test_unresponsive_device_gets_a_rest(self):
        self.video(2)
        ms.sync()
        opened = []

        def fail(cid, *a, **kw):
            opened.append(cid)
            raise TimeoutError("timed out")
        self.c.dev.open = fail
        self.make(1, 2)
        self.assertEqual((opened, self.state(1), self.state(2)), ([1], vc.QUEUED, vc.QUEUED))
        self.assertTrue(self.c.status()["resting"])
        del self.c.dev.open
        self.c.resting = 0
        while self.c.work(vc.QUEUED, self.c.make):
            pass
        self.assertEqual((self.state(1), self.state(2)), (vc.READY, vc.READY))

    def test_interrupted_download_continues_where_it_stopped(self):
        self.addCleanup(setattr, original_read, "PART", original_read.PART)
        self.addCleanup(setattr, original_read, "PAUSE", original_read.PAUSE)
        self.addCleanup(setattr, original_read, "WAITS", original_read.WAITS)
        original_read.PART, original_read.PAUSE, original_read.WAITS = 2000, 0, ()
        real = ms.dev_open

        def broken(path, *a, **kw):
            if "size=orig" in path and "bytes=4000-" in kw["extra_headers"]["Range"]:
                raise TimeoutError("timed out")
            return real(path, *a, **kw)
        self.addCleanup(setattr, ms, "dev_open", real)
        ms.dev_open = broken
        self.make()
        self.assertEqual((self.state(), os.path.getsize(os.path.join(self.c.home(1), "source.mp4"))), (vc.QUEUED, 4000))
        ms.dev_open, self.c.resting, self.dev.reads = real, 0, []
        seen = []

        def look():
            with open(os.path.join(self.c.home(1), "source.mp4"), "rb") as f:
                seen.append(f.read())
        self.tool.during = look
        self.make_rest()
        self.assertEqual(self.state(), vc.READY)
        self.assertEqual(self.dev.reads, ["bytes=4000-5999", "bytes=6000-7999", "bytes=8000-8999"])
        self.assertEqual(seen[0], self.dev.files[1])

    def make_rest(self):
        while self.c.work(vc.QUEUED, self.c.make):
            pass

    def test_queue_waits_for_a_recovered_device(self):
        clock, health = test_studio.health_clock(self)
        self.video(2)
        ms.sync()
        self.c.add([1], "normal")
        self.assertFalse(self.c.status()["settling"])       # co clovek prave zadal, zacne hned
        self.c.asked.clear()                                # jako po novem spusteni Studia
        self.dev.reads = []
        self.assertFalse(self.c.work(vc.QUEUED, self.c.make))
        self.assertTrue(self.c.status()["settling"])
        self.c.add([2], "normal")                           # nove video nespusti i to stare
        self.make_rest()
        self.assertEqual((self.state(1), self.state(2)), (vc.QUEUED, vc.READY))
        clock[0] += 601
        self.assertFalse(self.c.status()["settling"])
        health.note(False)
        clock[0] += 300
        health.note(True)
        self.c.replace([2])                                 # po vypadku pocka i to, co clovek potvrdil
        self.assertFalse(self.c.work(vc.SEND, self.c.send) or self.c.work(vc.QUEUED, self.c.make))
        self.assertTrue(self.c.status()["settling"])
        clock[0] += 601
        self.make_rest()
        self.assertEqual(self.state(1), vc.READY)

    def test_stop_and_restart(self):
        self.tool.during = lambda: self.c.discard(1)
        self.make()
        self.assertEqual((self.c.jobs, os.path.exists(self.c.home(1))), ({}, False))
        self.tool.during = lambda: None
        self.make()
        again = vc.Compressor(self.c.folder, self.c.dev, self.tool)     # Studio se restartovalo
        self.assertEqual(again.jobs[1]["state"], vc.READY)
        self.assertTrue(again.output(1))

    def test_compressed_original_does_not_come_back_from_pc_backup(self):
        self.make()
        self.c.replace([1])
        self.send()
        self.dev.add("Content", [{"id": 1}], 20)        # kos se vysypal
        ms.sync()
        pc = os.path.join(self.tmp.name, "pc")
        os.makedirs(pc)
        path = os.path.join(pc, "VID_1.mp4")
        with open(path, "wb") as f:
            f.write(mp4(9000))
        os.utime(path, (1, 1))
        b = ms.get_backup()
        b.add(pc)
        b.check()
        self.assertEqual(b.files[path][0], pb.REMOVED)

    def test_interlaced_hdr_and_exotic_audio(self):
        with self.assertRaises(vc.CompressError):
            vc.encode_args(FakeTool.info(field_order="tt"), "a", "b.mp4", 28)
        args = vc.encode_args(FakeTool.info(pix_fmt="yuv420p10le", color_transfer="arib-std-b67"), "a", "b.mov", 28)
        self.assertEqual(args[args.index("-pix_fmt") + 1], "p010le")
        self.assertEqual(args[args.index("-color_trc") + 1], "arib-std-b67")
        self.assertEqual(args[args.index("-f") + 1], "mov")
        for fmt in ("yuv420p", "yuvj420p", "nv12"):
            self.assertIn("yuv420p", vc.encode_args(FakeTool.info(pix_fmt=fmt), "a", "b.mp4", 28))
        info = FakeTool.info()
        info["streams"][1]["codec_name"] = "amr_nb"
        self.assertIn("192k", vc.encode_args(info, "a", "b.mp4", 28))

    def test_ranges_for_seeking(self):
        self.make()
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(setattr, ms, "UI_PORT", ms.UI_PORT)
        ms.UI_PORT = srv.server_address[1]
        ms.threading.Thread(target=srv.serve_forever, daemon=True).start()
        with open(self.c.output(1), "rb") as f:
            raw = f.read()
        for rng, code, body in ((None, 200, raw), ("bytes=100-", 206, raw[100:]), ("bytes=5-9", 206, raw[5:10]),
                                ("bytes=99999-", 416, b"")):
            c = ms.http.client.HTTPConnection("127.0.0.1", ms.UI_PORT)
            c.request("GET", "/api/compress_file?id=1", headers={"Range": rng} if rng else {})
            r = c.getresponse()
            self.assertEqual((r.status, r.read()), (code, body))
            c.close()


class SoftTool:
    """Skutecny ffmpeg, jen misto graficke karty koduje procesor."""
    find, probe, packets = staticmethod(ffmpeg_tool.find), staticmethod(ffmpeg_tool.probe), staticmethod(ffmpeg_tool.packets)

    def has_encoder(self, name):
        return True

    def run(self, args, on_progress=None, cancelled=None, cwd=None):
        if "hevc_nvenc" in args:
            a, b = args.index("-c:v"), args.index("-tag:v")
            args = args[:a] + ["-c:v", "libx265", "-preset", "ultrafast", "-crf", "32", "-x265-params", "log-level=none"] + args[b:]
            args = ["yuv420p10le" if x == "p010le" else x for x in args]
        ffmpeg_tool.run(args, on_progress, cancelled, cwd)


@unittest.skipUnless(ffmpeg_tool.find() and ffmpeg_tool.has_encoder("libx265"), "chybi ffmpeg s libx265")
class TestRealFfmpeg(unittest.TestCase):
    def convert(self, name, *args):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "source" + os.path.splitext(name)[1]), os.path.join(d, name)
            subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", "-f",
                            "lavfi", "-i", "sine=d=2", "-c:v", "libx264", "-preset", "ultrafast", "-c:a", "aac",
                            "-metadata", "creation_time=2024-05-01T08:00:00Z", *args, src], check=True)
            info = ffmpeg_tool.probe(src)
            SoftTool().run(vc.encode_args(info, src, out, 28), lambda s: None)
            if vc.location(info):
                vc.add_location(out, vc.location(info))
            after = ffmpeg_tool.probe(out)
            vc.check(info, after)
            SoftTool().run(["-xerror", "-i", out, "-f", "null", "-"])
            with open(out, "rb") as f:
                return info, after, f.read()

    def whole(self, src, tool=None):
        """Cely prevod vcetne kontrol, jen bez srovnani obrazu."""
        out = os.path.join(os.path.dirname(src), "a.mp4")
        with mock.patch.object(vc, "MIN_GAIN", -9):
            return vc.convert(tool or SoftTool(), src, out, "small", lambda *a: None, lambda: False, 1, True, False)

    def camera(self, folder):
        """AVI ze stareho fotaku: kazdy desaty snimek je prazdny."""
        src = os.path.join(folder, "source.avi")
        ffmpeg_tool.run(["-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=4", "-c:v", "mjpeg", "-q:v", "5", src])
        with open(src, "rb") as f:
            raw = bytearray(f.read())
        begin, end, chunks, places = raw.index(b"movi") + 4, raw.rindex(b"idx1"), bytearray(), []
        at = begin
        while at < end:
            size = struct.unpack_from("<I", raw, at + 4)[0]
            body = b"" if len(places) % 10 == 5 else bytes(raw[at + 8:at + 8 + size + size % 2])
            places.append(struct.pack("<4sIII", b"00dc", 16, len(chunks) + 4, len(body)))
            chunks += b"00dc" + struct.pack("<I", len(body)) + body
            at += 8 + size + size % 2
        struct.pack_into("<I", raw, begin - 8, len(chunks) + 4)
        new = raw[:begin] + chunks + b"idx1" + struct.pack("<I", 16 * len(places)) + b"".join(places)
        struct.pack_into("<I", new, 4, len(new) - 8)
        with open(src, "wb") as f:
            f.write(new)
        return src

    def test_empty_frames_of_an_old_camera_are_not_missing(self):
        with tempfile.TemporaryDirectory() as d:
            before, after, *_ = self.whole(self.camera(d))
            self.assertEqual([vc.video_stream(i)["nb_frames"] for i in (before, after)], ["120", "108"])

    def test_cut_off_file_is_left_alone(self):
        with tempfile.TemporaryDirectory() as d:
            src = self.camera(d)
            os.truncate(src, os.path.getsize(src) // 3)
            with self.assertRaisesRegex(vc.CompressError, "useknutý"):
                self.whole(src)

    def test_uneven_video_above_70_frames_a_second(self):
        """ffmpeg u nej hlasi 90000 snimku za sekundu; karta by z toho udelala kostky."""
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "source.mp4")
            ffmpeg_tool.run(["-f", "lavfi", "-i", "testsrc2=s=320x240:r=90:d=3", "-f", "lavfi", "-i", "sine=d=3", "-vf", "settb=1/90000,setpts=N*1000+40*mod(N*37\\,11)",
                             "-fps_mode", "passthrough", "-enc_time_base:v", "demux", "-video_track_timescale", "90000", "-c:v", "libx264", "-bf", "0", "-c:a", "aac", src])

            class Tool(SoftTool):
                asked = []

                def probe(self, path):
                    """Starsi ffmpeg frekvenci odhadne rozumne, ten na PC s kartou u videi z mobilu ne."""
                    info = ffmpeg_tool.probe(path)
                    if path == src:
                        vc.video_stream(info).update(r_frame_rate="90000/1", avg_frame_rate="27720000/307997")
                    return info

                def run(self, args, *a, **kw):
                    self.asked.append(args)
                    super().run(args, *a, **kw)
            before, after, *_ = self.whole(src, Tool())
            self.assertEqual((vc.slowing(before), Tool.asked[0][:2], "setpts=PTS/2" in Tool.asked[1]), (2, ["-itsscale", "2"], True))
            self.assertLess(vc.duration(after) - vc.duration(before), 0.05)
            times = [[t for t, _ in ffmpeg_tool.packets(os.path.join(d, f), 0)] for f in ("source.mp4", "a.mp4")]
            self.assertEqual(sorted(times[0]), sorted(times[1]))
            self.assertEqual(sorted(os.listdir(d)), ["a.mp4", "source.mp4"])
        for rate, mean, want in (("120/1", "119/1", 1), ("90000/1", "60/1", 1), ("90000/1", "240/1", 4), ("0/0", "0/0", 1)):
            self.assertEqual(vc.slowing(FakeTool.info(r_frame_rate=rate, avg_frame_rate=mean)), want)

    def test_really_missing_frames_are_found(self):
        with tempfile.TemporaryDirectory() as d:
            src, real = self.camera(d), vc.encode_args
            with mock.patch.object(vc, "encode_args", lambda *a: real(*a)[:-1] + ["-vf", "select=not(eq(mod(n\\,9)\\,4))", real(*a)[-1]]):
                with self.assertRaisesRegex(vc.CompressError, "chybí snímky"):
                    self.whole(src)

    def test_frames_before_the_start_of_a_trimmed_video(self):
        with tempfile.TemporaryDirectory() as d:
            full, src = os.path.join(d, "full.mp4"), os.path.join(d, "source.mp4")
            ffmpeg_tool.run(["-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=4", "-f", "lavfi", "-i", "sine=d=4", "-c:v", "libx264", "-g", "60", "-bf", "0", "-c:a", "aac", full])
            ffmpeg_tool.run(["-ss", "2.5", "-i", full, "-c", "copy", src])
            before, after, *_ = self.whole(src)
            self.assertEqual([int(vc.video_stream(i)["nb_frames"]) for i in (before, after)], [60, 45])

    def test_damaged_sound_of_the_original(self):
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "source.mp4")
            ffmpeg_tool.run(["-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=2", "-f", "lavfi", "-i", "anoisesrc=d=2", "-c:v", "libx264", "-c:a", "aac", src])
            found = json.loads(subprocess.run([ffmpeg_tool.find()[1], "-v", "error", "-select_streams", "a", "-show_entries", "packet=pos,size", "-of", "json", src],
                                              stdout=subprocess.PIPE, check=True).stdout)["packets"][-2]
            with open(src, "r+b") as f:
                f.seek(int(found["pos"]))
                f.write(b"\xff" * int(found["size"]))

            class Strict(SoftTool):
                def run(self, args, *a, **kw):
                    """ffmpeg 9 s -xerror kvuli vadnemu zvuku skonci chybou, starsi ji jen vypise."""
                    if "-xerror" in args:
                        said = subprocess.run([ffmpeg_tool.find()[0], "-v", "error", *(x for x in args if x not in ("-hwaccel", "auto"))], stdout=subprocess.DEVNULL,
                                              stderr=subprocess.PIPE).stderr
                        if said:
                            raise ffmpeg_tool.FfmpegOutput(said.decode())
                    else:
                        super().run(args, *a, **kw)
            with self.assertRaises(ffmpeg_tool.FfmpegOutput):
                Strict().run(["-xerror", "-i", src, "-f", "null", "-"])
            self.whole(src, Strict())
            other = os.path.join(d, "other.mp4")
            ffmpeg_tool.run(["-f", "lavfi", "-i", "sine=d=2", "-c:a", "aac", other])
            with self.assertRaises(ffmpeg_tool.FfmpegOutput):       # jiny zvuk nez v originalu uz chyba prevodu je
                vc.play_through(Strict(), other, os.path.join(d, "a.mp4"), None, None)

    def test_pictures_for_comparison(self):
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "source.mp4"), os.path.join(d, "a.mp4")
            for path, extra in ((src, ["-c:v", "libx264"]), (out, ["-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-x265-params", "log-level=none"])):
                subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=2", *extra, path], check=True)
            infos = ffmpeg_tool.probe(src), ffmpeg_tool.probe(out)
            made = vc.Compressor(d, None, SoftTool()).pictures(*infos, src, out, 2)
            sizes = [vc.video_stream(ffmpeg_tool.probe(vc.Compressor.picture_path(d, n, new)))["width"] for n in range(made) for new in (False, True)]
            self.assertEqual(sizes, [640] * 6)

    def test_phone_video_keeps_place_and_time(self):
        before, after, raw = self.convert("a.mov", "-metadata", "location=" + PLACE, "-pix_fmt", "yuv420p")
        self.assertEqual(vc.location(before), PLACE)
        self.assertEqual(vc.location(after), PLACE)
        self.assertIn("2024-05-01T08:00:00", vc.tags(after)["creation_time"])
        self.assertEqual(vc.video_stream(after)["codec_name"], "hevc")
        self.assertEqual(vc.video_stream(after)["codec_tag_string"], "hvc1")

    def test_mp4_gets_android_style_place(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.mp4")
            subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=1",
                            "-c:v", "libx264", path], check=True)
            self.assertIsNone(vc.location(ffmpeg_tool.probe(path)))
            vc.add_location(path, PLACE)
            vc.add_location(path, PLACE)            # podruhe uz nic neprida
            self.assertEqual(vc.location(ffmpeg_tool.probe(path)), PLACE)
            with open(path, "rb") as f:
                self.assertEqual(f.read().count(b"\xa9xyz"), 1)
            SoftTool().run(["-xerror", "-i", path, "-f", "null", "-"])

    def test_hdr_stays_hdr(self):
        _, after, _ = self.convert("a.mp4", "-pix_fmt", "yuv420p10le", "-vf",
                                   "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc")
        v = vc.video_stream(after)
        self.assertEqual((v["pix_fmt"], v["color_transfer"], v["color_primaries"]), ("yuv420p10le", "arib-std-b67", "bt2020"))


    def test_frames_are_paired_by_order(self):
        """Filtr se zkusi se SSIM, libvmaf vsechna sestaveni ffmpegu nemaji. Zdroj ma nerovnomerne casy snimku."""
        with tempfile.TemporaryDirectory() as d:
            src, out = os.path.join(d, "source.mp4"), os.path.join(d, "a.mp4")
            subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x240:r=30:d=2", "-vf",
                            "setpts=PTS+0.4*mod(N\\,3)/30/TB", "-fps_mode", "passthrough", "-c:v", "libx264", src], check=True)
            before = ffmpeg_tool.probe(src)
            SoftTool().run(vc.encode_args(before, src, out, 28))
            after = ffmpeg_tool.probe(out)
            self.assertEqual(vc.video_stream(before)["nb_frames"], vc.video_stream(after)["nb_frames"])
            args = vc.compare_args(before, after, src, out)
            args = [a.split("libvmaf")[0] + "ssim=stats_file=ssim.txt" if "libvmaf" in a else a for a in args]
            SoftTool().run(args, cwd=d)
            with open(os.path.join(d, "ssim.txt")) as f:
                lines = f.read().splitlines()
            self.assertEqual(len(lines), 60)
            self.assertGreater(min(float(x.split("All:")[1].split()[0]) for x in lines), 0.9)

    def test_full_range_keeps_brightness(self):
        """GoPro uklada plny rozsah jasu; spatne oznaceni by video zesedlo nebo ztmavilo."""
        with tempfile.TemporaryDirectory() as d:
            src, out, seen = os.path.join(d, "source.mp4"), os.path.join(d, "a.mp4"), []
            subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-f", "lavfi", "-i", "color=0xF0F0F0:s=320x240:r=30:d=1",
                            "-vf", "scale=out_range=pc", "-c:v", "libx264", "-pix_fmt", "yuvj420p", src], check=True)
            SoftTool().run(vc.encode_args(ffmpeg_tool.probe(src), src, out, 28))
            for path in (src, out):
                seen.append(subprocess.run([ffmpeg_tool.find()[0], "-v", "error", "-i", path, "-frames:v", "1", "-pix_fmt",
                                            "rgb24", "-f", "rawvideo", "-"], check=True, stdout=subprocess.PIPE).stdout[0])
            self.assertAlmostEqual(seen[0], seen[1], delta=3)


if __name__ == "__main__":
    unittest.main()
