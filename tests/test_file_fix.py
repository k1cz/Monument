"""Opravy zapsane do souboru fotky a vymena za puvodni, proti falesnemu zarizeni."""
import base64
import gzip
import hashlib
import io
import json
import os
import struct
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import copy_to_me as cm                 # noqa: E402
import exif_write                       # noqa: E402
import file_fix as ff                   # noqa: E402
import monument_studio as ms            # noqa: E402
import pc_backup as pb                  # noqa: E402
import photo_dates as pd                # noqa: E402
import test_studio                      # noqa: E402
from fake_monument import OTHER         # noqa: E402
from test_dates import PLAIN as BARE, at        # noqa: E402

try:
    from PIL import Image, ImageOps
except ImportError:
    Image = None

WHEN = at("2018-07-14 15:20:01")
PLAIN = BARE[:8] + b"\xff\xc0\x00\x0b\x08\x00\x40\x00\x40\x01\x01\x11\x00" + BARE[8:]     # hlavicka s rozmerem 64 x 64


class FileFixTest(unittest.TestCase):
    setUpDevice, tearDownDevice = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def setUp(self):
        self.setUpDevice()
        self.addCleanup(setattr, pd, "FILE", pd.FILE)
        self.addCleanup(setattr, pd, "STATE", None)
        self.addCleanup(setattr, ff, "FIXER", None)
        for k, v in (("FILE", os.path.join(ms.CACHE_DIR, "turns.json")), ("TURNER", None)):
            self.addCleanup(setattr, ff.photo_turns, k, getattr(ff.photo_turns, k))
            setattr(ff.photo_turns, k, v)
        pd.FILE, pd.STATE, ff.FIXER = os.path.join(ms.CACHE_DIR, "dates.json"), None, None
        self.addCleanup(setattr, ms, "BACKUP", ms.BACKUP)
        self.addCleanup(setattr, ms, "BACKUP_FILE", ms.BACKUP_FILE)
        ms.BACKUP, ms.BACKUP_FILE = None, os.path.join(ms.CACHE_DIR, "backup.json")
        self.file(1)
        self.file(2, PLAIN + b"2")
        ms.sync()

    def tearDown(self):
        self.tearDownDevice()

    def file(self, cid, raw=PLAIN, name=None, **kw):
        self.dev.files[cid] = raw
        self.dev.photo(cid, "2018-07-14 15:20:01", **dict(dict(filename=name or "p{}.jpg".format(cid), filesize=len(raw), taken_at=WHEN,
                                                               checksum=hashlib.sha1(raw).hexdigest()), **kw))

    def fixed(self, *ids, pos=None):
        """Jako po opraveni na strance Oprava data."""
        for i in ids:
            pd.state()["fixed"][i] = {"old": {"s": None, "at": 0, "loc": 0}, "s": WHEN, "at": 1, "pos": pos, "loc": 0,
                                      "refs": [], "sum": ms.CAT.tables["content"][i]["checksum"]}

    def turned(self, cid, ops):
        head = base64.b64encode(gzip.compress(json.dumps({"operations": ops}).encode())).decode()
        real = ms.get_original
        self.addCleanup(setattr, ms, "get_original", real)
        ms.get_original = lambda i, *a: ({"x-monument-edits": head}, b"") if i == cid else real(i, *a)
        self.dev.add("Content", [{"id": cid, "edited": 1}])
        ms.sync()

    def run_all(self):
        m = ff.fixer(ms)
        for _ in range(30):
            if not m.work():
                break
        return m

    def write(self, *ids):
        ff.fixer(ms).add(list(ids))
        return self.run_all()

    def confirm(self, *ids, **kw):
        ff.fixer(ms).confirm(list(ids), **kw)
        return self.run_all()

    def row(self, cid):
        return ms.CAT.tables["content"][cid]

    def trashed(self):
        return [c[2] for c in self.dev.calls if c[:2] == ("DELETE", "content")]

    def todo(self):
        return [c["id"] for c in ff.fixer(ms).status()["todo"]]

    def test_place_from_the_dates_page_gets_into_the_file(self):
        raw = self.dev.files[5] = PLAIN + b"5"
        self.dev.photo(5, filename="p5.jpg", filesize=len(raw), checksum=hashlib.sha1(raw).hexdigest())
        self.dev.photo(6, "2018-07-14 15:20:01", location_id=7, geo_lat=49.5, geo_lon=18.25)
        ms.sync()
        self.assertEqual(pd.fix(ms, {"id": 5, "s": WHEN, "place": 6})["placed"], 1)
        job = self.write(5).status()["review"][0]
        self.assertTrue(job["place"])
        self.assertEqual(self.dev.files[job["new_id"]], exif_write.trim(exif_write.stamp(raw, WHEN, (49.5, 18.25))))

    def test_offers_only_own_photos_with_a_fix(self):
        self.file(3, user_id=OTHER)
        self.file(4, name="p4.heic")
        self.file(5, deleted_at=5)
        ms.sync()
        self.fixed(1, 3, 4, 5)
        self.assertEqual(self.todo(), [1])
        with self.assertRaises(ff.FixError):
            ff.fixer(ms).add([2, 3, 4, 5])

    def test_original_goes_to_trash_only_after_confirmation(self):
        self.fixed(1, pos=(49.5, 17.25))
        ms.run_op({"op": "fav_add", "ids": [1]})
        ms.run_op({"op": "album_create", "name": "A", "ids": [1]})
        m = self.write(1)
        job = m.jobs[1]
        self.assertEqual((job["state"], job["lost"]), (ff.REVIEW, []), job)
        self.assertEqual((self.trashed(), self.todo()), ([], []))
        new = self.dev.files[job["new_id"]]
        self.assertEqual(pb._exif_date(new), "2018:07:14 15:20:01")
        self.assertEqual(exif_write.picture(new), exif_write.picture(PLAIN))
        self.assertEqual(self.dev.files[1], PLAIN)
        row = self.row(job["new_id"])
        self.assertEqual((row["filename"], ms.shot_time(row)), ("p1_exif.jpg", WHEN))
        self.assertEqual([len(x) if isinstance(x, set) else x for x in m.dev.links(job["new_id"])[::2]], [1, True])
        self.assertFalse(m.work())
        self.confirm(1)
        self.assertEqual((job["state"], self.trashed()), (ff.DONE, [[1]]))
        self.assertTrue(self.row(1)["deleted_at"])
        self.assertFalse(self.row(job["new_id"]).get("deleted_at"))
        self.assertIn(hashlib.sha1(PLAIN).hexdigest(), ms.get_backup().seen)

    def test_missing_people_need_a_separate_yes(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1)
        m = self.write(1)
        self.assertEqual(m.jobs[1]["lost"], ["people"])
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (ff.REVIEW, []))
        self.confirm(1, accepted=True)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (ff.DONE, [[1]]))

    def test_people_recognised_later_are_enough(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1)
        m = self.write(1)
        self.dev.face(10, [m.jobs[1]["new_id"]], 7, 1)
        self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], ff.DONE)

    def test_page_notices_recognised_people_by_itself(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1)
        m = self.write(1)
        self.assertTrue(m.status()["looking"])
        self.dev.face(10, [m.jobs[1]["new_id"]], 7, 0)      # jen odhad nestaci
        m.looked = 0
        m.work()
        self.assertEqual(m.jobs[1]["lost"], ["people"])
        self.dev.assign(10, 7, 1)
        m.work()
        self.assertEqual(m.jobs[1]["lost"], ["people"])     # dalsi dotaz az za minutu
        m.looked = 0
        m.work()
        self.assertEqual((m.jobs[1]["lost"], m.status()["looking"], self.trashed()), ([], False, []))
        self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], ff.DONE)

    def test_looking_for_people_ends_and_rests_after_an_outage(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1)
        m, calls = self.write(1), []

        def down():
            calls.append(1)
            raise cm.Unavailable("ticho")
        m.sync, m.looked = down, 0
        m.work()
        m.looked = 0
        m.work()
        self.assertEqual((len(calls), m.status()["resting"]), (1, True))
        m.resting, m.looked, m.jobs[1]["since"] = 0, 0, 1
        m.work()
        self.assertEqual((len(calls), m.status()["looking"]), (1, False))

    def test_yes_covers_only_what_was_listed(self):
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        self.fixed(1, 2)
        m = self.write(1, 2)
        real = m.dev.transfer
        m.dev.transfer = lambda old, new, *a: ["albums", "people"] if old == 1 else real(old, new, *a)
        self.confirm(1, 2, accepted=True)
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["lost"], m.jobs[2]["state"]), (ff.REVIEW, ["albums", "people"], ff.DONE))
        self.confirm(1, accepted=True)
        self.assertEqual(m.jobs[1]["state"], ff.DONE)

    def test_keeping_the_original_trashes_only_the_new_one(self):
        self.fixed(1)
        m = self.write(1)
        new = m.jobs[1]["new_id"]
        m.undo([1])
        self.assertEqual((self.trashed(), m.jobs, self.todo()), ([[new]], {}, [1]))

    def test_original_changed_before_confirmation(self):
        self.fixed(1)
        m = self.write(1)
        self.dev.add("Content", [{"id": 1, "taken_at": WHEN + 5, "taken": "2018-07-14 15:20:06"}])
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, []))
        self.assertIn("mezitím změnila", m.jobs[1]["error"])

    def test_new_version_lost_before_confirmation(self):
        self.fixed(1)
        m = self.write(1)
        ms.run_op({"op": "trash", "ids": [m.jobs[1]["new_id"]]})
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, [[m.jobs[1]["new_id"]]]))

    def test_refused_trash_asks_again(self):
        self.fixed(1)
        m = self.write(1)
        real, self.dev.write = self.dev.write, lambda method, path, body: 403 if method == "DELETE" else real(method, path, body)
        self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], cm.ERROR)
        self.dev.write = real
        m.retry()
        self.run_all()
        self.assertEqual((m.jobs[1]["state"], bool(self.row(1)["deleted_at"])), (ff.REVIEW, False))

    def test_damaged_upload_never_replaces_the_original(self):
        self.fixed(1)
        store = self.dev.store
        self.dev.store = lambda name, raw, *a, **kw: store(name, raw[:-1] + b"!", *a, **kw)
        m = self.write(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, []))
        with self.assertRaises(ff.FixError):
            m.confirm([1])

    def test_new_version_deleted_before_confirmation(self):
        self.fixed(1)
        m = self.write(1)
        new = m.jobs[1]["new_id"]
        self.dev.gone.add(new)
        self.dev.add("Content", [{"id": new}], 20)
        self.confirm(1)
        self.assertEqual((m.jobs[1]["state"], self.trashed()), (cm.ERROR, []))

    def uploads(self):
        return len([c for c in self.dev.calls if c[0] == "UPLOAD"])

    def picky(self):
        """Zarizeni, ktere jako to skutecne smaze fotku se stejnym obrazem, jaky uz ma, i kdyz je v kosi."""
        seen, release = set(), self.dev.release

        def look(raw):
            size = next(raw[a + 5:a + 9] for k, a, b in exif_write._segments(raw) if k == 0xC0)
            return exif_write.picture(raw), size, raw.count(b"\x01\x12\x00\x03")

        def picky(drop=False):
            for cid, (_, raw) in list(self.dev.held.items()):
                pic = look(raw)
                release(drop=pic in seen)
                seen.add(pic)
        self.dev.release = picky
        seen |= {look(raw) for raw in self.dev.files.values()}

    def test_one_failure_does_not_stop_the_queue(self):
        for i in range(3, 6):
            self.file(i, PLAIN + bytes([i]))
        ms.sync()
        self.fixed(1, 2, 3, 4, 5)
        store = self.dev.store
        self.dev.store = lambda name, raw, *a, **kw: store(name, raw[:-1] + b"!" if "p2" in name else raw, *a, **kw)
        m = self.write(1, 2, 3, 4, 5)
        self.assertEqual([j["state"] for j in m.jobs.values()], [ff.REVIEW, cm.ERROR] + [ff.REVIEW] * 3)
        self.assertFalse(m.status()["resting"])

    def test_other_file_than_listed_is_skipped_without_a_rest(self):
        """Fotka s datem i otocenim: zarizeni pro ni vydava jiny soubor, nez ma v katalogu."""
        self.fixed(1, 2)
        self.dev.files[1] = PLAIN + b"neco jineho"
        notes = []
        with mock.patch.object(ff.studio_log, "note", lambda kind, text, key=None: notes.append(text)):
            m = self.write(1, 2)
        self.assertEqual([(j["state"], j.get("error")) for j in m.jobs.values()], [(cm.ERROR, ff.OTHER), (ff.REVIEW, None)])
        self.assertEqual((m.status()["resting"], self.uploads()), (False, 1))
        self.assertIn("{} B instead of {} B".format(len(self.dev.files[1]), len(PLAIN)), notes[0])
        self.assertIn("64x64", notes[0])

    def test_saved_original_is_used_when_the_device_returns_another_file(self):
        self.addCleanup(setattr, ms, "SAFE_DIR", ms.SAFE_DIR)
        ms.SAFE_DIR = os.path.join(ms.CACHE_DIR, "originals")
        os.makedirs(ms.SAFE_DIR)
        for i in (1, 2):
            with open(os.path.join(ms.SAFE_DIR, "{}_p{}.jpg".format(i, i)), "wb") as f:
                f.write(PLAIN)              # u fotky 2 je to jiny soubor, nez ma v katalogu
        self.fixed(1, 2)
        self.dev.files[1] = self.dev.files[2] = PLAIN + b"otocena kopie"
        self.turned(1, [{"type": "orientation", "options": {"rotation": 90}}])
        m = self.write(1, 2)
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["turn"], m.jobs[2].get("error")), (ff.REVIEW, 90, ff.OTHER))
        self.assertEqual(self.dev.files[m.jobs[1]["new_id"]], exif_write.stamp(PLAIN, WHEN, None, 90))

    def test_date_of_a_rotated_photo_waits_for_the_file(self):
        """Po zmene data by zarizeni misto originalu vydavalo otocenou kopii, proto se v nem datum nemeni."""
        raw = self.dev.files[5] = PLAIN + b"5"
        self.dev.photo(5, "2000-01-01 00:10:00", filename="p5.jpg", filesize=len(raw), checksum=hashlib.sha1(raw).hexdigest())
        self.turned(5, [{"type": "orientation", "options": {"rotation": 90}}])
        ms.run_op({"op": "fav_add", "ids": [5]})
        r = pd.set_dates(ms, {"items": [{"id": 5, "s": WHEN}]})
        self.assertEqual((r["done"], r["held"], r["failed"], r["stale"]), ([5], 1, 0, False))
        self.assertFalse([c for c in self.dev.calls if c[:2] == ("PUT", "content")])
        self.assertEqual(pd.overview(ms)["items"], [])
        self.assertTrue(pd.overview(ms)["fixed"][0]["held"])
        self.assertEqual(ff.candidates(ms)[0]["s"], WHEN)
        job = self.write(5).jobs[5]
        self.assertEqual((job["state"], job["lost"], job["turn"]), (ff.REVIEW, [], 90), job)
        self.assertEqual(self.dev.files[job["new_id"]], exif_write.stamp(raw, WHEN, None, 90))
        self.assertEqual(ms.shot_time(self.row(job["new_id"])), WHEN)       # stare datum se na novou fotku neprenese
        self.assertFalse([c for c in self.dev.calls if c[:2] == ("PUT", "content") and 5 in c[2]["cids"]])
        self.assertEqual(self.confirm(5).jobs[5]["state"], ff.DONE)

    def test_waiting_date_can_be_changed_and_undone_without_the_device(self):
        self.turned(1, [{"type": "orientation", "options": {"rotation": 90}}])
        pd.set_dates(ms, {"items": [{"id": 1, "s": WHEN + 60}]})
        job = self.write(1).jobs[1]
        pd.set_dates(ms, {"items": [{"id": 1, "s": WHEN + 120}]})
        self.assertEqual(self.confirm(1).jobs[1]["state"], cm.ERROR)        # nova fotka ma jeste predchozi datum
        self.assertEqual(job["when"], WHEN + 60)
        self.assertEqual(pd.undo(ms, {"ids": [1]}), {"done": [1], "failed": 0})
        self.assertEqual(pd.overview(ms)["fixed"], [])
        self.assertFalse([c for c in self.dev.calls if c[:2] == ("PUT", "content") and 1 in c[2]["cids"]])

    def test_date_already_written_to_a_rotated_photo_is_not_taken_back(self):
        self.fixed(1)
        self.turned(1, [{"type": "orientation", "options": {"rotation": 90}}])
        with self.assertRaises(pd.DateError):
            pd.undo(ms, {"ids": [1]})
        self.assertFalse([c for c in self.dev.calls if c[0] != "GET"])

    def test_rotated_photo_that_is_not_jpeg_keeps_its_date(self):
        self.file(4, name="p4.heic", edited=1)
        ms.sync()
        with self.assertRaises(pd.DateError) as e:
            pd.set_dates(ms, {"items": [{"id": 4, "s": WHEN + 60}]})
        self.assertEqual(str(e.exception), pd.EDITED)
        r = pd.set_dates(ms, {"items": [{"id": 4, "s": WHEN + 60}, {"id": 2, "s": WHEN + 60}]})
        self.assertEqual((r["done"], r["failed"], r["held"]), ([2], 1, 0))
        self.assertNotIn(4, pd.state()["fixed"])

    def test_wrong_size_in_the_catalog_does_not_matter_when_the_content_fits(self):
        self.dev.add("Content", [{"id": 1, "filesize": len(PLAIN) + 7}])
        ms.sync()
        self.fixed(1)
        self.assertEqual(self.write(1).jobs[1]["state"], ff.REVIEW)

    def test_queue_pauses_after_several_failures_and_goes_on(self):
        for i in range(3, 7):
            self.file(i, PLAIN + bytes([i]))
        ms.sync()
        self.fixed(1, 2, 3, 4, 5, 6)
        release = self.dev.release
        self.dev.release = lambda drop=False: release(drop=True)
        m = self.write(1, 2, 3, 4, 5, 6)
        s = m.status()
        self.assertEqual((s["n"][cm.ERROR], s["n"][cm.QUEUED], s["resting"], s["why"]), (3, 3, True, m.dropped))
        self.assertEqual(self.trashed(), [])
        m.resting = 0
        self.run_all()
        s = m.status()
        self.assertEqual((s["n"][cm.ERROR], s["n"][cm.QUEUED], s["until"] - ff.time.time() > cm.REST), (4, 2, True))
        self.dev.release = release
        ff.post(ms, "/api/filefix", {"do": "resume"})
        self.run_all()
        self.assertEqual((m.status()["n"][cm.QUEUED], m.status()["resting"], m.rest), (0, False, cm.REST))
        m.retry()
        self.run_all()
        self.assertEqual({j["state"] for j in m.jobs.values()}, {ff.REVIEW})

    def test_same_picture_is_sent_again_one_row_shorter(self):
        self.fixed(1)
        self.picky()
        m = self.write(1)
        self.assertEqual((m.jobs[1]["state"], self.uploads()), (ff.REVIEW, 1))
        m.undo([1])
        m = self.write(1)       # stejny soubor uz je v kosi
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["cut"]), (ff.REVIEW, 1), m.jobs[1])
        self.assertEqual(exif_write.picture(self.dev.files[m.jobs[1]["new_id"]]), exif_write.picture(PLAIN))

    def test_dropped_picture_is_sent_again_one_row_shorter(self):
        self.fixed(1, 2)
        self.dev.files[9] = exif_write.trim(PLAIN)
        self.picky()
        m = self.write(1)
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["cut"], self.uploads()), (ff.REVIEW, 1, 2), m.jobs[1])

    def test_outage_is_never_blamed_on_a_photo(self):
        self.fixed(1)
        ff.fixer(ms).add([1])
        m, sync = ff.fixer(ms), ms.sync
        self.addCleanup(setattr, ms, "sync", sync)

        def down():
            raise RuntimeError("ticho")
        ms.sync = down
        for _ in range(5):
            m.resting = 0
            m.work()
        self.assertEqual((m.jobs[1]["state"], m.status()["resting"], "ticho" in m.status()["why"]), (cm.QUEUED, True, True))

    def test_wrong_rotation_can_be_taken_back(self):
        self.turned(2, [{"type": "orientation", "options": {"rotation": 90}}])
        m = self.write(2)
        self.assertFalse(m.status()["review"][0]["back"])
        with self.assertRaises(ff.FixError):
            m.turn_back([2])
        t = ff.photo_turns.turner(ms)
        t.jobs[2] = {"id": 2, "from": 0, "to": 90, "add": 90, "sum": self.row(2)["checksum"], "state": "done", "at": 1}
        self.assertTrue(m.status()["review"][0]["back"])
        new = m.jobs[2]["new_id"]
        ff.post(ms, "/api/filefix", {"do": "turn_back", "ids": [2]})
        self.assertEqual((self.trashed(), t.jobs[2]["to"], t.jobs[2]["state"], self.todo()), ([[new]], 0, "queued", []))

    def spin(self, *turns, **kw):
        ff.post(ms, "/api/filefix", dict(kw, do="spin", turns=[list(t) for t in turns]))
        return self.run_all()

    def test_photo_is_rotated_straight_into_a_new_file(self):
        self.addCleanup(setattr, ms, "COVERS_FILE", ms.COVERS_FILE)
        ms.COVERS_FILE = os.path.join(ms.CACHE_DIR, "covers.json")
        with open(ms.COVERS_FILE, "w") as f:
            json.dump({"trips": [{"photo": 1, "ids": [1], "at": 5}, {"name": "Tatry", "ids": [1, 2], "at": 6}]}, f)
        self.file(1, geo_lat=49.5, geo_lon=17.25)
        ms.sync()
        pd.state()["ok"][1] = WHEN
        ms.run_op({"op": "fav_add", "ids": [1]})
        ms.run_op({"op": "album_create", "name": "A", "ids": [1]})
        m = self.spin((1, 90))
        out = m.status()
        self.assertEqual([(j["id"], j["turn"], j["spin"], j["lost"], j["back"]) for j in out["review"]], [(1, 90, 90, ["place"], False)])     # falesne zarizeni polohu z EXIF necte
        self.assertEqual((out["spins"], self.trashed(), self.dev.edits), ({1: 90}, [], {}))        # v Monumentu se nic neupravuje
        new = m.jobs[1]["new_id"]
        self.assertEqual(self.dev.files[new], exif_write.stamp(PLAIN, None, (49.5, 17.25), 90))
        self.assertEqual(ms.shot_time(self.row(new)), WHEN)
        t = ff.photo_turns.turner(ms)
        self.assertEqual((t.ok[new], pd.state()["ok"][new]), (self.row(new)["checksum"], WHEN))
        self.confirm(1, accepted=True)
        self.assertEqual((self.trashed(), m.status()["spins"]), ([[1]], {}))
        self.assertEqual([(r.get("photo"), r["ids"]) for r in ms.trip_choices()], [(new, [new]), (None, [new, 2])])

    def test_wrong_new_rotation_is_refused(self):
        m = self.spin((1, 180))
        new = m.jobs[1]["new_id"]
        with self.assertRaises(ff.FixError):
            self.spin((1, 90))                          # nejdriv rozhodnout o te, ktera uz je hotova
        ff.post(ms, "/api/filefix", {"do": "refuse", "ids": [1]})
        self.assertEqual((self.trashed(), m.jobs, ff.photo_turns.turner(ms).ok[1]), ([[new]], {}, self.row(1)["checksum"]))
        self.fixed(2)
        self.write(2)
        with self.assertRaises(ff.FixError):
            m.refuse([2])                               # neotocena se odmita jinak

    def test_new_rotation_adds_to_the_one_on_the_monument(self):
        self.turned(1, [{"type": "orientation", "options": {"rotation": 180}}])
        m = self.spin((1, 270))
        self.assertEqual((m.jobs[1]["turn"], self.dev.files[m.jobs[1]["new_id"]]), (90, exif_write.stamp(PLAIN, None, None, 90)))
        m.refuse([1])
        m = self.spin((1, 180))                         # zpet do puvodni polohy; obraz stejny jako original by Monument smazal
        self.assertEqual((m.jobs[1]["state"], m.jobs[1]["turn"]), (ff.REVIEW, 0))
        self.assertEqual(self.dev.files[m.jobs[1]["new_id"]], exif_write.trim(exif_write.stamp(PLAIN, None)))

    def test_rotation_in_the_queue_can_be_changed_and_cancelled(self):
        m = ff.fixer(ms)
        self.fixed(2)
        m.add([2])
        m.spin({1: 90, 2: 90})
        m.spin({1: 90}, True)
        self.assertEqual((m.spinning(), m.jobs[1]["hand"]), ({1: 180, 2: 90}, True))
        m.unspin([2])
        m.spin({1: 180})
        self.assertEqual((m.spinning(), list(m.jobs)), ({}, [2]))       # datum u dvojky se zapise dal
        for wrong in ({}, {1: 0}, {99: 90}, {1: 45}):
            with self.assertRaises(ff.FixError):
                m.spin(wrong)
        ff.photo_turns.turner(ms).jobs[1] = {"id": 1, "add": 90, "sum": "x", "state": "queued", "at": 1}
        with self.assertRaises(ff.FixError):
            m.spin({1: 90})                             # dodela se po staru

    def test_person_the_monument_did_not_find_is_remembered(self):
        self.addCleanup(setattr, ff.people_marks, "FILE", ff.people_marks.FILE)
        ff.people_marks.FILE = os.path.join(ms.CACHE_DIR, "marks.json")
        self.dev.person(7, "Alena")
        self.dev.face(9, [1], 7, 1)
        ms.sync()
        m = self.spin((1, 90))
        self.assertEqual(m.jobs[1]["lost"], ["people"])
        self.confirm(1, accepted=True)
        self.assertEqual(ff.people_marks.shown(ms), {(7, m.jobs[1]["new_id"])})

    def test_lost_shot_details_are_reported(self):
        self.dev.add("Content", [{"id": 1, "iso": 200}])
        ms.sync()
        self.assertEqual(self.spin((1, 90)).jobs[1]["lost"], ["shot"])

    def test_only_rotated_photos_rest_at_the_chosen_speed(self):
        t, slept, now = ff.photo_turns.turner(ms), [], [0.0]
        self.fixed(2)
        m = self.write(2)
        with mock.patch.object(ff.time, "monotonic", lambda: now[0]), mock.patch.object(ff.time, "sleep", lambda s: (slept.append(s), now.__setitem__(0, now[0] + s))):
            m.breathe(8)
            self.assertEqual(slept, [])
            m.sent = True
            m.breathe(8)
            self.assertEqual(sum(slept), 8)
            t.set_speed("fast")
            m.sent = True
            m.breathe(8)
            self.assertEqual(sum(slept), 9)

    @unittest.skipUnless(Image, "bez Pillow")
    def test_rotation_keeps_every_other_detail_in_the_file(self):
        exif = Image.Exif()
        exif.update({0x010F: "Olympus", 0x0110: "C4100Z", 0x0112: 6, 0x0131: "Program"})
        exif.get_ifd(0x8769).update({0x9003: "2005:11:19 04:38:52", 0x829A: 0.004, 0x8827: 200, 0x9291: "55", 0x927C: b"MAKER\0\1\2"})
        exif.get_ifd(0x8825).update({1: "N", 2: (49.0, 30.0, 0.0), 3: "E", 4: (17.0, 15.0, 0.0)})
        buf = io.BytesIO()
        Image.new("RGB", (32, 16), "red").save(buf, "JPEG", exif=exif, icc_profile=b"barvy", comment=b"popis", xmp=b'<x tiff:Orientation="6" dc="popisek"/>')
        raw = buf.getvalue()
        new = exif_write.stamp(raw, None, None, 90)
        was, now = Image.open(io.BytesIO(raw)), Image.open(io.BytesIO(new))

        def details(im):
            e = im.getexif()
            return [{k: v for k, v in e.items() if k not in (0x0112, 0x8769, 0x8825)}, {k: v for k, v in e.get_ifd(0x8769).items() if k != 0x9000},
                    dict(e.get_ifd(0x8825)), im.info["icc_profile"], im.info["comment"]]
        self.assertEqual(details(was), details(now))
        self.assertEqual((now.getexif()[0x0112], now.info["xmp"]), (3, b'<x tiff:Orientation="3" dc="popisek"/>'))
        self.assertEqual(exif_write.picture(raw), exif_write.picture(new))

    def test_wrong_rotation_is_taken_back_before_writing(self):
        for i in (3, 4, 5):
            self.file(i, PLAIN + b"%d" % i, edited=1)
        ms.sync()
        t = ff.photo_turns.turner(ms)
        for i in (3, 4):
            t.jobs[i] = {"id": i, "from": 0, "to": 180, "add": 180, "sum": self.row(i)["checksum"], "state": "done", "at": 1}
        self.fixed(4)                                   # datum uz je zmenene primo v Monumentu
        m = ff.fixer(ms)
        self.assertEqual({c["id"]: (c["turn"], c["back"]) for c in m.status()["todo"]}, {3: (180, True), 4: (180, False), 5: (None, False)})
        for wrong in ([4], [5], [3, 4], [], [1]):
            with self.assertRaises(ff.FixError):
                m.straight_back(wrong)
        self.assertEqual(t.jobs[3]["state"], "done")
        out = ff.post(ms, "/api/filefix", {"do": "straight_back", "ids": [3]})
        self.assertEqual((sorted(c["id"] for c in out["todo"]), t.jobs[3]["state"], t.jobs[3]["to"], t.jobs[4]["state"]), ([4, 5], "queued", 0, "done"))
        pd.state()["fixed"][4]["held"] = True           # datum zna jen Studio, original je v poradku
        m.straight_back([4])
        self.assertEqual((t.jobs[4]["to"], self.todo()), (0, [4, 5]))       # datum se do souboru zapise i tak

    def test_queues_take_turns(self):
        order, turn = [], ms.InTurn()

        def work(name):
            for _ in range(3):
                with turn:
                    order.append(name)
                    ff.time.sleep(.02)
        ts = [threading.Thread(target=work, args=(n,)) for n in "ab"]
        [t.start() for t in ts]
        [t.join(5) for t in ts]
        self.assertEqual("".join(order), "ababab")

    def test_photo_that_cannot_be_written_does_not_stop_the_others(self):
        self.file(3, b"neni to JPEG")
        self.file(4, b"ani tohle")
        ms.sync()
        self.fixed(1, 3, 4)
        m = self.write(3, 4, 1)
        self.assertEqual([m.jobs[i]["state"] for i in (3, 4, 1)], [cm.ERROR, cm.ERROR, ff.REVIEW])

    def test_only_an_unrotated_photo_is_trimmed(self):
        size = lambda raw: next(raw[a + 5:a + 9] for k, a, b in exif_write._segments(raw) if k == 0xC0)
        self.fixed(1)
        self.turned(2, [{"type": "orientation", "options": {"rotation": 90}}])
        m = self.write(1, 2)
        self.assertNotEqual(size(self.dev.files[m.jobs[1]["new_id"]]), size(PLAIN))
        self.assertEqual(size(self.dev.files[m.jobs[2]["new_id"]]), size(PLAIN))

    def test_survives_a_restart(self):
        self.fixed(1)
        self.write(1)
        ff.FIXER = None
        m = self.confirm(1)
        self.assertEqual(m.jobs[1]["state"], ff.DONE)

    def test_rotation_alone_keeps_the_date_in_the_file(self):
        self.turned(2, [{"type": "orientation", "options": {"rotation": 90}}])
        m = self.write(2)
        self.assertEqual((m.jobs[2]["state"], m.jobs[2]["turn"], m.jobs[2]["when"]), (ff.REVIEW, 90, None), m.jobs[2])
        self.assertIsNone(pb._exif_date(self.dev.files[m.jobs[2]["new_id"]]))

    def test_other_edits_are_refused(self):
        self.turned(2, [{"type": "transform", "options": {}}])
        m = self.write(2)
        self.assertEqual((m.jobs[2]["state"], m.status()["n"][cm.ERROR], self.todo()), (ff.EDITED, 0, []))
        self.assertFalse([c for c in self.dev.calls if c[0] == "UPLOAD"])
        ff.post(ms, "/api/filefix", {"do": "leave"})
        self.assertEqual((m.jobs[2]["state"], self.todo()), (ff.LEFT, []))

    def test_photo_left_as_it_is_is_not_offered_again(self):
        self.fixed(1, 2)
        ff.post(ms, "/api/filefix", {"do": "leave", "ids": [1]})
        self.assertEqual(self.todo(), [2])
        ff.fixer(ms).clear()
        ff.FIXER = None
        self.assertEqual((self.todo(), ff.fixer(ms).status()["n"][ff.LEFT]), ([2], 1))
        self.dev.add("Content", [{"id": 1, "taken_at": WHEN + 5, "taken": "2018-07-14 15:20:06"}])
        ms.sync()
        self.assertEqual(sorted(self.todo()), [1, 2])      # od te doby se zmenila
        ff.post(ms, "/api/filefix", {"do": "leave", "ids": [1]})
        ff.post(ms, "/api/filefix", {"do": "offer"})
        self.assertEqual(sorted(self.todo()), [1, 2])

    def test_leaving_never_touches_a_photo_in_progress(self):
        self.fixed(1)
        m = self.write(1)
        m.leave([1])
        self.assertEqual(m.jobs[1]["state"], ff.REVIEW)

    def test_phone_edit_can_be_left_out(self):
        self.turned(2, [{"type": "orientation", "options": {"rotation": 90}}, {"type": "filter", "options": {"identifier": "bw"}}])
        m = self.write(2)
        self.assertEqual((m.jobs[2]["state"], m.jobs[2]["turn"]), (ff.EDITED, 90))
        ff.post(ms, "/api/filefix", {"do": "plain", "turns": [[2, None]]})
        self.run_all()
        job = m.jobs[2]
        self.assertEqual((job["state"], job["turn"], m.status()["review"][0]["plain"], self.trashed()), (ff.REVIEW, 90, True, []), job)
        self.assertEqual(exif_write.picture(self.dev.files[job["new_id"]]), exif_write.picture(PLAIN + b"2"))
        self.confirm(2)
        self.assertEqual((job["state"], self.trashed()), (ff.DONE, [[2]]))

    def test_unreadable_edit_uses_the_rotation_seen_on_the_page(self):
        self.turned(2, [])
        m = self.write(2)
        self.assertEqual((m.jobs[2]["state"], m.jobs[2]["turn"]), (ff.EDITED, None))
        m.plain({2: None})
        self.run_all()
        self.assertIn("Nepoznal", m.jobs[2]["error"])
        m.jobs[2]["state"] = ff.EDITED
        with self.assertRaises(ff.FixError):
            m.plain({2: 45})
        m.plain({2: 270})
        self.run_all()
        self.assertEqual((m.jobs[2]["state"], m.jobs[2]["turn"]), (ff.REVIEW, 270))

    def test_photo_with_a_crop_only_has_nothing_to_write(self):
        self.turned(2, [{"type": "orientation", "options": {"rotation": 0}}, {"type": "transform", "options": {"start": {"x": 0.1, "y": 0}}}])
        m = self.write(2)
        m.plain({2: None})
        self.run_all()
        self.assertEqual((m.jobs[2]["state"], m.status()["edited"][0]["nothing"]), (ff.EDITED, True))
        self.assertFalse([c for c in self.dev.calls if c[0] == "UPLOAD"])
        with self.assertRaises(ff.FixError):
            m.plain({2: None})

    def test_crop_over_the_whole_photo_is_no_edit(self):
        self.turned(2, [{"type": "orientation", "options": {"rotation": 90}},
                        {"type": "transform", "options": {"start": {"x": 0.0, "y": 0.0}, "end": {"x": 1.0, "y": 1.0}, "rotation": 0.0}}])
        self.assertEqual(self.write(2).jobs[2]["state"], ff.REVIEW)

    def test_refusals_from_the_older_version_move_to_their_group(self):
        self.fixed(1)
        m = self.write(1)
        m.update(m.jobs[1], state=cm.ERROR, error=ff.OLD_REFUSAL)
        ff.FIXER = None
        self.assertEqual(ff.fixer(ms).jobs[1]["state"], ff.EDITED)

    def test_http(self):
        self.assertIn("fileFixPage", ff.get(ms, "/file_fix.js", {})[1])
        self.assertIsNone(ff.get(ms, "/api/jine", {}))
        self.assertIsNone(ff.post(ms, "/api/jine", {}))
        self.fixed(1)
        self.assertEqual(ff.post(ms, "/api/filefix", {"do": "add", "ids": [1]})["n"]["queued"], 1)
        with self.assertRaises(ff.FixError):
            ff.post(ms, "/api/filefix", {"do": "smazat"})


@unittest.skipUnless(Image, "Pillow neni nainstalovany")
class OrientationTest(unittest.TestCase):
    def test_every_orientation_and_turn(self):
        """Prohlizec, ktery EXIF respektuje, musi videt totez co puvodni fotka otocena po smeru hodin."""
        pic = Image.new("RGB", (32, 16), "blue")
        pic.paste("red", (0, 0, 16, 8))
        for first in [None] + list(range(1, 9)):
            exif = Image.Exif()
            exif[0x010F] = "Vyrobce"
            if first:
                exif[0x0112] = first
            buf = io.BytesIO()
            pic.save(buf, "JPEG", exif=exif, quality=100, subsampling=0)
            seen = ImageOps.exif_transpose(Image.open(io.BytesIO(buf.getvalue())))
            for turn in (90, 180, 270):
                out = ImageOps.exif_transpose(Image.open(io.BytesIO(exif_write.stamp(buf.getvalue(), None, None, turn))))
                self.assertEqual((out.size, out.tobytes()), ((want := seen.rotate(-turn, expand=True)).size, want.tobytes()), (first, turn))

    def test_trim_drops_one_line_and_moves_nothing(self):
        import random
        rnd = random.Random(1)
        pic = Image.frombytes("RGB", (80, 64), bytes(rnd.randrange(256) for _ in range(80 * 64 * 3))).resize((120, 100))
        for mode in ("RGB", "L"):
            for sub in (0, 1, 2):
                for prog in (False, True):
                    for size in ((120, 100), (112, 96), (113, 97), (105, 90), (106, 89)):
                        buf = io.BytesIO()
                        pic.convert(mode).crop((0, 0) + size).save(buf, "JPEG", quality=90, subsampling=sub, progressive=prog)
                        raw = buf.getvalue()
                        try:
                            new = exif_write.trim(raw)
                        except ValueError:
                            self.assertEqual(size, (113, 97))
                            continue
                        a, b = Image.open(io.BytesIO(raw)), Image.open(io.BytesIO(new))
                        self.assertEqual((a.width - b.width) + (a.height - b.height), 1, size)
                        self.assertEqual(exif_write.picture(raw), exif_write.picture(new))
                        box = (0, 0, b.width - 2, b.height - 2)     # u okraje se barva dopocitava ze sousedu
                        self.assertEqual(a.crop(box).tobytes(), b.crop(box).tobytes(), (mode, sub, prog, size))

    def test_full_exif_is_rewritten_in_place(self):
        """Mobily davaji do EXIF velky nahled, takze se za nej uz nic nevejde."""
        for order in ("<", ">"):
            text = b"2000:01:01 00:00:00\0"
            row = lambda tag, kind, n, value: struct.pack(order + "HHI", tag, kind, n) + value
            num = lambda v: struct.pack(order + "I", v)
            main = [row(0x0112, 3, 1, struct.pack(order + "HH", 6, 0)), row(0x0132, 2, 20, num(200)), row(0x8769, 4, 1, num(100))]
            sub = [row(0x9003, 2, 20, num(220)), row(0x9004, 2, 20, num(240)), row(0x9011, 2, 7, num(260)), row(0x927C, 7, 4, b"MAKE")]
            tiff = bytearray(65533 - 6 - 40)
            tiff[:8] = (b"II*\0" if order == "<" else b"MM\0*") + num(8)
            tiff[8:8 + 42] = struct.pack(order + "H", 3) + b"".join(main) + num(300)
            tiff[100:100 + 54] = struct.pack(order + "H", 4) + b"".join(sub) + num(0)
            tiff[200:260] = text * 3
            tiff[300:306] = struct.pack(order + "H", 0) + num(0)
            tiff[400:] = b"n" * (len(tiff) - 400)      # nahled
            buf = io.BytesIO()
            Image.new("RGB", (32, 16)).save(buf, "JPEG")
            plain = buf.getvalue()
            raw = plain[:2] + b"\xff\xe1" + struct.pack(">H", len(tiff) + 8) + b"Exif\0\0" + bytes(tiff) + plain[2:]
            for when, turn in ((None, 90), (WHEN, 0), (WHEN, 180)):
                out = exif_write.stamp(raw, when, None, turn)
                self.assertEqual((len(out), exif_write.picture(out)), (len(raw), exif_write.picture(raw)))
                exif = Image.open(io.BytesIO(out)).getexif()
                ifd = exif.get_ifd(0x8769)
                self.assertEqual(exif[0x0112], {90: 3, 0: 6, 180: 8}[turn])
                self.assertEqual({exif[0x0132], ifd[0x9003], ifd[0x9004]}, {"2018:07:14 15:20:01" if when else "2000:01:01 00:00:00"})
                self.assertEqual((0x9011 in ifd, ifd[0x927C]), (when is None, b"MAKE"))
                self.assertEqual(out[out.index(b"n" * 50):][:60000], b"n" * 60000)

    def test_describe_reads_the_header_and_survives_anything(self):
        exif = Image.Exif()
        exif.update({0x0112: 6, 0x0131: "Program"})
        exif.get_ifd(0x8769)[0x9003] = "2000:01:01 00:00:00"
        buf = io.BytesIO()
        Image.new("RGB", (8, 4)).save(buf, "JPEG", exif=exif)
        raw = buf.getvalue()
        for part in ("8x4", "orientation 6", "software Program", "taken 2000:01:01 00:00:00"):
            self.assertIn(part, exif_write.describe(raw))
        for n in range(0, len(raw), 7):
            exif_write.describe(raw[:n])

    def test_time_zone_stays_when_the_date_does(self):
        exif = Image.Exif()
        exif.get_ifd(0x8769).update({0x9003: "2000:01:01 00:00:00", 0x9011: "+05:00"})
        buf = io.BytesIO()
        Image.new("RGB", (8, 8)).save(buf, "JPEG", exif=exif)
        sub = Image.open(io.BytesIO(exif_write.stamp(buf.getvalue(), None, None, 90))).getexif().get_ifd(0x8769)
        self.assertEqual((sub[0x9003], sub[0x9011]), ("2000:01:01 00:00:00", "+05:00"))


if __name__ == "__main__":
    unittest.main()
