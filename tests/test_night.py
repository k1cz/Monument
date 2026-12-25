"""Nocni rezim: kdy smi ktera fronta pracovat, co ji zastavi a co je rano v souhrnu."""
import datetime
import json
import os
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import ai_search                        # noqa: E402
import file_fix as ff                   # noqa: E402
import monument_studio as ms            # noqa: E402
import night                            # noqa: E402
import pc_backup                        # noqa: E402
import photo_turns as pt                # noqa: E402
import test_file_fix                    # noqa: E402
import test_studio                      # noqa: E402


def at(text):
    return datetime.datetime.strptime(text, "%Y-%m-%d %H:%M:%S" if text.count(":") > 1 else "%Y-%m-%d %H:%M").timestamp()


class WindowTest(unittest.TestCase):
    def test_last_started_window(self):
        for now, a, b, want in (("2026-03-10 23:30", "23:00", "06:00", ("2026-03-10 23:00", "2026-03-11 06:00")),
                                ("2026-03-11 05:59", "23:00", "06:00", ("2026-03-10 23:00", "2026-03-11 06:00")),
                                ("2026-03-11 12:00", "23:00", "06:00", ("2026-03-10 23:00", "2026-03-11 06:00")),
                                ("2026-03-11 02:00", "01:00", "05:00", ("2026-03-11 01:00", "2026-03-11 05:00")),
                                ("2026-03-11 00:30", "01:00", "05:00", ("2026-03-10 01:00", "2026-03-10 05:00"))):
            self.assertEqual(night.window(at(now), a, b), tuple(map(at, want)), now)


class NightTest(test_file_fix.FileFixTest):
    """Skutecne fronty proti falesnemu zarizeni, hodiny a indexovani jsou rizene."""

    def setUp(self):
        super().setUp()
        self.clock = [at("2026-03-10 15:00")]
        self.index = {"on": False, "left": 0, "running": False, "stops": 0}
        self.steady, self.awake = [True], []

        def stop():
            self.index["stops"] += 1
            self.index["running"] = False
        for obj, name, value in (
                (night, "FILE", os.path.join(ms.CACHE_DIR, "night.json")), (night, "NIGHT", None),
                (night.time, "time", lambda: self.clock[0]), (night, "keep_awake", self.awake.append),
                (ms.updates, "_app", ms), (ms, "HEALTH", ms.DeviceHealth()), (ms, "COMPRESS", None), (ms.copy_to_me, "COPIER", None),
                (ms, "may_start", lambda asked: self.steady[0] or asked), (ai_search, "settled", lambda: self.steady[0]),
                (ai_search, "wanted", lambda: self.index["on"]), (ai_search, "running", lambda: self.index["running"]),
                (ai_search, "index_stop", stop),
                (ai_search, "counts", lambda: ({"look": [100 - self.index["left"], 100]}, 0)),
                (pt, "turned", lambda raw, deg, *a: (b"\xff\xd8turned", (64, 48))), (pt, "REDRAW", (0,)),
                (ms, "SAFE_DIR", os.path.join(self.tmp.name, "originals"))):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.n = night.NIGHT = night.Night(ms)
        self.turner = pt.turner(ms)
        self.n.tick()

    def turn_on(self, a="23:00", b="06:00"):
        self.n.set({"on": True, "from": a, "to": b, "awake": True})
        self.n.tick()

    def go(self, when, step=100):
        """Posune hodiny po krocich, jako kdyz Studio porad bezi."""
        end = at(when)
        while self.clock[0] < end:
            self.clock[0] = min(end, self.clock[0] + step)
            self.n.tick()

    def confirm_turn(self, *ids):
        self.turner.confirm([{"id": i, "deg": 90} for i in ids], [])

    def test_off_changes_nothing(self):
        self.confirm_turn(1)
        self.assertTrue(self.turner.work())
        self.assertEqual(self.turner.status()["night"], None)

    def test_order_and_summary(self):
        self.index.update(on=True, left=10)
        self.turn_on()
        self.fixed(2)
        ff.fixer(ms).add([2])
        self.confirm_turn(1)
        self.assertFalse(self.turner.work() or ff.fixer(ms).work() or not night.holds("index"))
        self.assertFalse(self.turner.busy())            # hledani otocenych fotek na noc necekaji
        self.go("2026-03-10 22:59")
        self.assertEqual((self.n.stage, self.awake), (None, []))
        self.go("2026-03-10 23:01")
        self.assertEqual((self.n.stage, self.awake), ("turn", [True]))
        self.assertFalse(ff.fixer(ms).work())
        self.assertTrue(self.turner.busy() and self.turner.work())
        self.go("2026-03-10 23:05")
        self.assertEqual(self.n.stage, "fix")
        self.assertTrue(night.holds("index"))
        self.run_all()
        self.assertEqual(ff.fixer(ms).status()["n"]["review"], 1)       # bez cloveka se dal nejde
        self.go("2026-03-10 23:10")
        self.assertEqual((self.n.stage, night.holds("index")), ("index", False))
        self.index.update(running=True, left=4)
        self.go("2026-03-11 05:59")
        self.assertEqual((self.index["stops"], self.n.s["fresh"]), (0, False))
        self.go("2026-03-11 06:00")
        self.assertEqual((self.index["stops"], self.n.stage, self.awake), (1, None, [True, False]))
        r = self.n.status()["last"]["results"]
        self.assertEqual((r["turn"]["done"], r["fix"]["done"], r["index"]["done"], r["index"]["left"]), (1, 1, {"look": 6}, {"look": 4}))
        self.assertEqual((r["turn"]["left"], r["fix"]["failed"], self.n.s["fresh"]), (0, 0, True))
        self.go("2026-03-11 12:00")
        self.assertEqual(self.n.status()["last"]["results"], r)

    def test_what_a_person_just_did_does_not_wait(self):
        self.fixed(2)
        self.confirm_turn(1)
        self.turner.work()
        self.write(2)
        self.turn_on()
        self.turner.undo([1])
        self.assertTrue(self.turner.work())
        self.assertNotIn(1, self.turner.jobs)
        self.confirm(2)
        self.assertEqual(ff.fixer(ms).jobs[2]["state"], "done")

    def test_phone_backup_goes_first_but_own_upload_does_not_count(self):
        self.confirm_turn(1)
        self.turn_on()
        self.go("2026-03-10 23:01")
        pc_backup.MINE.add(500)
        self.addCleanup(pc_backup.MINE.discard, 500)
        self.dev.photo(500)
        ms.sync()
        self.go("2026-03-10 23:03", 10)
        self.assertEqual(self.n.block, None)
        self.dev.photo(501)
        ms.sync()
        self.go("2026-03-10 23:04", 10)
        self.assertEqual((self.n.block, self.turner.work()), ("phone", False))
        self.go("2026-03-10 23:09", 10)
        self.assertEqual((self.n.block, self.turner.work()), (None, True))
        self.go("2026-03-11 06:00")
        self.assertGreater(self.n.s["last"]["waits"]["phone"], 200)

    def test_backup_from_pc_stops_indexing(self):
        self.index.update(on=True, left=5, running=True)
        self.turn_on("14:00", "20:00")
        self.assertEqual((self.n.stage, self.n.block), ("index", None))
        with ms.get_backup().busy:
            self.n.tick()
            self.assertEqual((self.n.block, self.index["stops"], night.holds("index")), ("other", 1, True))
        self.n.tick()
        self.assertFalse(night.holds("index"))

    def test_repeated_errors_stop_the_queue_until_a_person_lets_it_go(self):
        for i in (3, 4, 5):
            self.file(i, test_file_fix.PLAIN + bytes([i]))
        ms.sync()
        self.confirm_turn(1, 2, 3, 4, 5)
        self.turn_on()
        self.go("2026-03-10 23:01")
        with mock.patch.object(self.turner, "step", side_effect=pt.TurnError("Zařízení otočení neuložilo")):
            while self.turner.work():
                pass
        self.assertEqual(self.turner.status()["n"], {"queued": 2, "error": 3, "done": 0})
        self.go("2026-03-11 06:00")
        last = self.n.s["last"]
        self.assertEqual((last["results"]["turn"]["why"], last["results"]["turn"]["left"]), ([("Zařízení otočení neuložilo", 3)], 2))
        self.assertEqual(last["halted"], {"turn": "Zařízení otočení neuložilo"})
        night.NIGHT = self.n = night.Night(ms)          # ani restart ji nepusti
        self.go("2026-03-11 23:30")
        self.assertFalse(self.turner.work())
        self.n.retry("turn")
        self.n.tick()
        self.assertTrue(self.turner.work())

    def test_photos_that_cannot_be_turned_do_not_stop_the_queue(self):
        self.file(3, name="a.dng")
        self.file(4, name="b.dng")
        self.file(5, name="c.dng")
        ms.sync()
        self.confirm_turn(3, 4, 5, 1)
        self.turn_on("14:00", "20:00")
        while self.turner.work():
            pass
        self.assertEqual((self.turner.status()["n"]["done"], self.n.s["halted"]), (1, {}))

    def test_failing_writes_and_indexing_are_stopped_too(self):
        self.turn_on()
        m = ff.fixer(ms)
        for i in (1, 2, 3):
            job = {"id": i, "name": "", "state": "queued", "since": 1, "at": 1}
            m.jobs[i] = job
            t = threading.Thread(target=m.fail, args=(job, ff.FixError("chyba")))
            t.start()
            t.join(10)
        for error in ("x", "x", None, "x", "x", "y"):
            self.assertNotIn("index", self.n.s["halted"])
            night.index_ended(error)
        self.assertEqual(self.n.s["halted"], {"fix": "chyba", "index": "y"})

    def test_three_outages_end_the_night(self):
        self.confirm_turn(1)
        self.turn_on()
        self.go("2026-03-10 23:10")
        for _ in range(3):
            ms.HEALTH.outages += 1
            self.go(datetime.datetime.fromtimestamp(self.clock[0] + 600).strftime("%Y-%m-%d %H:%M"))
        self.assertEqual((self.n.stage, self.turner.work(), self.awake[-1]), (None, False, False))
        self.go("2026-03-11 06:00")
        self.assertTrue(self.n.s["last"]["ended"])
        self.go("2026-03-11 23:01")
        self.assertEqual(self.n.stage, "turn")

    def test_sleeping_computer_is_reported(self):
        self.confirm_turn(1)
        self.turn_on()
        self.go("2026-03-10 22:00")
        self.clock[0] = at("2026-03-11 07:30")
        with mock.patch.object(ms.HEALTH, "forget") as forget:
            self.n.tick()
        self.assertTrue(forget.called)
        last = self.n.s["last"]
        self.assertEqual(last["gaps"], [[at("2026-03-10 23:00"), at("2026-03-11 06:00"), "sleep"]])
        self.assertEqual((last["results"]["turn"]["done"], last["results"]["turn"]["left"], self.n.s["fresh"]), (0, 1, True))
        self.assertFalse(self.turner.work())

    def test_restart_in_the_night_goes_on(self):
        self.confirm_turn(1, 2)
        self.turn_on()
        self.go("2026-03-10 23:10")
        self.turner.work()
        night.NIGHT = self.n = night.Night(ms)
        self.assertFalse(self.turner.work())            # nez se rezim rozkouka, nic nezacne
        self.clock[0] += 30
        self.n.tick()
        self.assertTrue(self.turner.work())
        self.go("2026-03-11 01:00")
        night.NIGHT = self.n = night.Night(ms)
        self.go("2026-03-11 01:00")
        self.clock[0] = at("2026-03-11 04:00")
        self.n.tick()
        self.go("2026-03-11 06:00")
        last = self.n.s["last"]
        self.assertEqual((last["results"]["turn"]["done"], [g[2] for g in last["gaps"]]), (2, ["off"]))

    def test_run_now_and_nothing_to_report(self):
        self.turn_on()
        self.go("2026-03-11 07:00")
        self.assertEqual((self.n.s["last"], self.n.s["fresh"]), (None, False))      # prazdna noc nikoho neotravuje
        self.confirm_turn(1)
        self.assertFalse(self.turner.work())
        self.n.manual(True)
        self.n.tick()
        self.assertTrue(self.turner.work())
        self.n.tick()
        self.assertEqual((self.n.s["manual"], self.n.stage), (False, None))

    def test_settings(self):
        for bad in ({}, {"on": True, "from": "25:00", "to": "06:00", "awake": True}, {"on": True, "from": "6:00", "to": "06:00", "awake": True},
                    {"on": True, "from": "06:00", "to": "06:00", "awake": True}):
            self.assertRaises(night.NightError, self.n.set, bad)
        self.assertRaises(night.NightError, self.n.manual, True)
        self.confirm_turn(1)
        self.turn_on("14:00", "20:00")
        self.turner.work()
        self.turn_on("14:30", "15:30")                  # posunuty konec noc nezahodi
        self.go("2026-03-10 15:30")
        self.assertEqual(self.n.s["last"]["results"]["turn"]["done"], 1)
        self.n.set({"on": False, "from": "14:30", "to": "15:30", "awake": True})
        self.confirm_turn(2)
        self.assertTrue(self.turner.work())
        with open(night.FILE, encoding="utf-8") as f:
            self.assertFalse(json.load(f)["on"])


# prevzate jsou jen pripravy, ne testy samotnych oprav
for name in dir(test_file_fix.FileFixTest):
    if name.startswith("test_"):
        setattr(NightTest, name, None)
del name


if __name__ == "__main__":
    unittest.main()
