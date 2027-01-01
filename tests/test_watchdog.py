"""Hlidac Monumentu: kdy Studio prestane zarizeni zatezovat, jak ho zkousi a kdy se vrati."""
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import pc_backup                        # noqa: E402
import test_studio                      # noqa: E402
import watchdog                         # noqa: E402


class Front:
    """Predsin pred falesnym zarizenim: umi prijmout spojeni a mlcet jako zaseknuty Monument a pocita spojeni."""

    def __init__(self, port):
        self.to, self.mode, self.count, self.held = port, "pass", 0, []
        self.sock = socket.create_server(("127.0.0.1", 0))
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        while True:
            try:
                c, _ = self.sock.accept()
            except OSError:
                return
            self.count += 1
            if self.mode == "silent":
                self.held.append(c)
                continue
            s = socket.create_connection(("127.0.0.1", self.to))
            threading.Thread(target=self._pass, args=(c, s), daemon=True).start()

    def _pass(self, c, s):
        with c, s:
            t = threading.Thread(target=self._copy, args=(c, s), daemon=True)
            t.start()
            self._copy(s, c)
            t.join()

    @staticmethod
    def _copy(a, b):
        try:
            while True:
                part = a.recv(65536)
                if not part:
                    break
                b.sendall(part)
            b.shutdown(socket.SHUT_WR)
        except OSError:
            pass


class WatchdogTest(unittest.TestCase):
    def setUp(self):
        self.base = test_studio.StudioTest()
        self.base.setUp()
        self.addCleanup(self.base.tearDown)
        self.addCleanup(self.base.doCleanups)
        self.dev = self.base.dev
        for i in range(1, 9):
            self.dev.photo(i, "2024-01-0{} 10:00:00".format(i))
        ms.sync()
        self.front = Front(self.base.srv.server_address[1])
        self.addCleanup(self.front.sock.close)
        ms.dev_url = lambda p: "http://127.0.0.1:{}/v2/{}".format(self.front.port, p.lstrip("/").split("v2/", 1)[-1])
        self.shift, mono, wall = [0], time.monotonic, time.time
        self.told = []
        health = ms.DeviceHealth()
        for obj, name, value in ((time, "monotonic", lambda: mono() + self.shift[0]), (time, "time", lambda: wall() + self.shift[0]),
                                 (ms, "HEALTH", health), (ms.ai_search, "HEALTH", health),
                                 (watchdog, "FILE", os.path.join(self.base.tmp.name, "guard.json")), (watchdog, "ANSWER", 0.3),
                                 (watchdog, "notify", self.told.append), (watchdog.Watchdog, "_loop", lambda w: None)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.w = self.boot()

    def boot(self):
        w = watchdog.Watchdog(ms)
        p = mock.patch.object(ms, "WATCH", w)
        p.start()
        self.addCleanup(p.stop)
        w.start()
        w.storage_at = time.monotonic()
        return w

    def tick(self, seconds=0):
        """Posune hodiny a necha hlidace jednou pracovat, jako by to bylo jeho vlakno."""
        while seconds > 0:          # po krocich, aby to nevypadalo jako uspany pocitac
            step = min(seconds, 100)
            self.shift[0] += step
            seconds -= step
            if seconds > 0:
                self.w.ticked = time.time()
        self.w.me = threading.current_thread()
        try:
            self.w.tick()
        finally:
            self.w.me = None

    def ask(self):
        return ms.dev_request("v2/events", timeout=0.2)[0]

    def hang(self):
        self.assertEqual(self.ask(), 200)
        self.front.mode = "silent"
        for _ in range(3):
            self.assertEqual(self.ask(), 0)
        self.assertEqual(self.w.state, "suspect")
        self.tick()
        self.assertEqual(self.w.state, "down")

    def well(self):
        """Nechá zařízení projít celým ověřením."""
        self.front.mode = "pass"
        for _ in range(20):
            self.tick(watchdog.CHECK if self.w.state == "check" else watchdog.WAITS[-1])
            if self.w.state == "ok":
                return
        self.fail("not released")

    def test_hung_device_gets_nothing_but_rare_light_checks(self):
        self.hang()
        before = self.front.count
        for path in ("v2/events", "v2/content/1?size=tn&format=jpeg", "v2/content/1?size=orig"):
            st, _, raw = ms.dev_request(path)
            self.assertEqual((st, json.loads(raw)["message"]), (0, watchdog.TEXT["silent"]))
        with self.assertRaises(ms.DeviceDown):
            ms.get_thumb(1)
        with self.assertRaises(RuntimeError):
            ms.sync()
        self.assertFalse(ms.may_start(True))
        self.assertEqual(self.front.count, before)
        for _ in range(200):            # 10 minut po trech sekundach: 30, 30, 60, 120 a 300 s mezi zkouskami
            self.tick(3)
        self.assertEqual(self.front.count - before, 5)
        self.assertEqual(self.told, ["silent"])

    def test_one_good_answer_is_not_enough(self):
        self.hang()
        self.front.mode = "pass"
        self.tick(40)
        self.assertEqual((self.w.state, self.ask()), ("check", 0))
        self.front.mode = "silent"
        self.tick(watchdog.CHECK)
        self.assertEqual((self.w.state, self.w.event["relapses"]), ("down", 1))
        began = self.shift[0]
        self.well()
        self.assertGreaterEqual(self.shift[0] - began, watchdog.GOOD)
        self.assertEqual(self.ask(), 200)
        self.assertEqual((ms.HEALTH.outages, ms.may_start(True)), (1, False))       # dlouha prace ceka jeste 10 minut
        self.shift[0] += 601
        self.assertTrue(ms.may_start(False))
        self.assertEqual(self.told, ["silent", "well"])
        self.assertEqual(self.w.need(), 2 * watchdog.GOOD)          # po dalsim vypadku se overuje dele
        e = self.w.status()["events"][0]
        self.assertEqual([s[1] for s in e["stages"]], ["http", "ok", "http", "ok", "well"])

    def test_short_trouble_is_not_an_outage(self):
        self.dev.fail_next = 3
        self.assertEqual([self.ask() for _ in range(3)], [502] * 3)
        self.assertEqual(self.w.state, "suspect")
        got = []
        t = threading.Thread(target=lambda: got.append(self.ask()))     # dotaz behem overovani pocka a projde
        t.start()
        self.tick()
        t.join(5)
        self.assertEqual((got, self.w.state, self.w.s["events"]), ([200], "ok", []))

    def test_repeated_trouble_is_an_outage_even_when_the_light_request_passes(self):
        for want in ("ok", "ok", "down"):
            self.dev.fail_next = 3
            for _ in range(3):
                self.ask()
            self.tick(5)
            self.assertEqual(self.w.state, want)

    def test_slow_read_is_checked_before_it_times_out(self):
        self.front.mode = "silent"
        t = threading.Thread(target=lambda: ms.dev_request("v2/events", timeout=3))
        t.start()
        while not self.w.open:
            time.sleep(0.001)
        self.tick(5)
        self.assertEqual(self.w.state, "ok")
        self.tick(12)
        self.assertEqual(self.w.state, "down")
        self.assertEqual(self.w.event["before"]["open"][0][0], "GET events")
        t.join()

    def test_refused_for_missing_disk(self):
        body = {"message": "No volume available for storage"}
        with mock.patch.object(self.dev, "write", lambda *a: (400, body)):
            st, data = ms.dev_json("v2/album", "POST", {"name": "x", "cids": []})
        self.assertEqual((st, data), (400, body))           # volajici si chybu precte jako driv
        self.assertEqual((self.w.state, self.w.event["kind"], self.told), ("down", "storage", ["storage"]))
        self.assertEqual(ms.dev_json("v2/events")[1]["message"], watchdog.TEXT["storage"])

    def test_phone_was_refused_for_missing_disk(self):
        self.w.told()
        self.assertEqual((self.w.phone()["state"], self.w.phone()["kind"]), ("down", "storage"))
        self.assertEqual(len(self.w.s["events"]), 1)
        self.w.told()
        self.w.state = "check"
        self.w.told()
        self.assertEqual((self.w.state, len(self.w.s["events"]), self.w.event["relapses"]), ("down", 1, 1))

    def test_disk_missing_while_the_device_answers(self):
        self.assertEqual(self.ask(), 200)
        self.dev.gone = set(range(1, 9))
        self.tick(60)
        self.assertEqual(self.w.state, "ok")
        self.shift[0] += 560
        self.w.ticked = time.time()
        self.tick()
        self.assertEqual((self.w.state, self.w.event["kind"]), ("down", "storage"))
        self.tick(40)
        self.assertEqual((self.w.state, self.w.event["stages"][-1][1]), ("down", "storage"))
        self.dev.gone = set()
        self.well()

    def test_go_on_anyway_does_not_ask_for_the_disk_again(self):
        self.dev.gone = set(range(1, 9))
        self.w.heard("No volume available for storage")
        watchdog.post(ms, "/api/guard", {"do": "force"})
        self.assertEqual((self.w.state, self.ask(), self.w.disk(), self.w.brief()), ("ok", 200, None, None))

    def test_deleted_or_forbidden_originals_are_not_a_missing_disk(self):
        with mock.patch.object(self.w, "sample", lambda: [1, 2, 3]):
            self.dev.gone = {1, 2}
            self.assertTrue(self.w.disk())
        with mock.patch.object(self.w, "sample", lambda: [1, 2]):
            self.assertIsNone(self.w.disk())

    def test_jump_of_the_clock_starts_the_check_again(self):
        self.hang()
        self.front.mode = "pass"
        clock = [-1000000]
        with mock.patch.object(self.w, "light", lambda: ("ok", clock[0])):
            self.tick(40)
            self.tick(watchdog.CHECK)
            clock[0] = 0
            self.tick(watchdog.CHECK)
            self.assertLess(time.monotonic() - self.w.good_since, 1)
            self.assertEqual(self.w.event["clock"], -1000000)

    def test_restart_of_studio_keeps_the_outage(self):
        self.hang()
        self.w = self.boot()
        self.assertEqual((self.w.state, self.ask(), ms.may_start(True)), ("down", 0, False))
        self.well()
        self.assertEqual([bool(e["end"]) for e in self.w.s["events"]], [True])
        self.assertEqual(self.w.brief()["state"], "ok")
        self.assertIsNone(watchdog.post(ms, "/api/guard", {"do": "seen"})["now"])

    def test_history_says_what_ran_before(self):
        ms.SYNC["running"] = True
        self.addCleanup(ms.SYNC.update, running=False)
        self.tick()
        now = int(time.time())
        self.dev.photo(50, "2024-02-01 10:00:00", stored_at=now - 60, filesize=5000)
        ms.SYNC["running"] = False
        ms.sync()
        self.hang()
        e = self.w.status()["events"][0]
        self.assertEqual((e["before"]["works"], e["arrived"]), (["sync"], [1, 5000]))
        kinds = {c[0]: c[1:3] for c in e["before"]["calls"]}
        self.assertEqual(kinds["GET events"][1], 3)

    def test_sleeping_computer_is_not_an_outage(self):
        self.front.mode = "silent"
        self.ask()
        self.shift[0] += 5000
        self.tick()
        self.assertEqual((self.w.fails, self.w.state), (0, "ok"))

    def test_other_address_starts_clean(self):
        self.hang()
        self.w.reset()
        self.assertEqual((self.w.state, self.w.s["events"][0]["forced"]), ("ok", True))

    def test_running_backup_waits_and_goes_on(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for i in range(8):
            with open(os.path.join(folder.name, "n{}.jpg".format(i)), "wb") as f:
                f.write(b"photo%d" % i)
            os.utime(f.name, (time.time() - 3600,) * 2)
        b = pc_backup.Backup(os.path.join(self.base.tmp.name, "backup.json"), ms.backup_rows, ms.backup_send, ms.open_original, ms.date_from_name)
        b.add(folder.name)
        waits = []

        def hold(stop):
            if not self.w.holds():
                return False
            waits.append(1)
            self.well()
            return True
        real = ms.backup_send

        def send(path, *a, **kw):           # treti soubor zarizeni odmitne, protoze ztratilo disk
            if path == "v2/content" and len(self.dev.stored) == 2 and not waits:
                self.w.heard("No volume available for storage")
            return real(path, *a, **kw)
        b.send = send
        with mock.patch.object(pc_backup, "HOLD", hold):
            b.start(True)
            end = time.time() + 20000
            while b.busy.locked() and time.time() < end:
                time.sleep(0.01)
        self.assertEqual((b.job["error"], b.errors, len(self.dev.stored), waits), (None, {}, 8, [1]))


if __name__ == "__main__":
    unittest.main()
