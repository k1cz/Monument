"""Zaznam chyb: co se zapise, co se zapsat nesmi a ze najde zaseknuti."""
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import monument_studio as ms            # noqa: E402
import studio_log as log                # noqa: E402
import test_studio                      # noqa: E402


class WithLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for name, value in (("FILE", os.path.join(tmp.name, "logs", "studio.log")), ("_seen", {}), ("_active", {}),
                            ("_handler", None), ("SECRETS", log.SECRETS)):
            p = mock.patch.object(log, name, value)
            p.start()
            self.addCleanup(p.stop)
        out = sys.stdout, sys.stderr
        self.addCleanup(lambda: (setattr(sys, "stdout", out[0]), setattr(sys, "stderr", out[1])))
        with mock.patch.object(threading, "Thread"):
            log.start(lambda: ["tajny-klic", "", "12"], "Studio test")
        self.addCleanup(log._handler.close)


class LogTest(WithLog):
    def test_secrets_stay_out(self):
        log.note("x", "Authorization: tajny-klic, clid=98765 homephotos:{abc} /api/search?q=Jana&id=5 12")
        log.note("x", "Traceback " + os.path.join(os.path.expanduser("~"), "studio.py"))
        text = log.export()
        for bad in ("tajny-klic", "98765", "abc", "Jana", os.path.expanduser("~")):
            self.assertNotIn(bad, text)
        self.assertIn("id=5 12", text)

    def test_names_are_replaced_in_the_download(self):
        log.note("x", "Osoba Jana Nová má Janu a Jana")
        self.assertIn("Osoba [name] má Janu a [name]", log.export(["Jana", "Jana Nová", "", None, "má"]))

    def test_repeated_events_are_counted(self):
        for i in range(50):
            log.note("device", "failure {}".format(i), "k")
        self.assertEqual(log.export().count("failure"), 1)
        log._seen["device", "k"][0] -= log.REPEAT
        log.note("device", "failure 50", "k")
        self.assertIn("failure 50 (+49 similar before)", log.export())

    def test_printed_lines_and_thread_errors(self):
        with mock.patch.object(sys.stdout, "out", None), mock.patch.object(sys.stderr, "out", None):
            print("Sync: problem")
            t = threading.Thread(target=lambda: 1 / 0)
            t.start()
            t.join()
        self.assertIn("[out] Sync: problem", log.export())
        self.assertIn("ZeroDivisionError", log.export())

    def test_stuck_request_says_where_it_waits(self):
        lock, inside = log.Lock("catalog"), threading.Event()

        def wait():
            with log.watch("GET /api/dates_near?id=7", stuck=0.01):
                inside.set()
                with lock:
                    pass
        with mock.patch.object(log, "SLOW_LOCK", 0.05), log.watch("POST /api/dates"):
            with lock:
                t = threading.Thread(target=wait)
                t.start()
                inside.wait()
                time.sleep(0.1)
                log._stuck()
                log._stuck()
            t.join()
        text = log.export()
        self.assertEqual(text.count("has been running"), 1)
        self.assertRegex(text, r"GET /api/dates_near\?id=7 has been running .* studio_log.py:\d+ acquire")
        self.assertRegex(text, "waited .* for lock catalog, held by POST /api/dates")


class StudioLogTest(WithLog):
    """Spolu se Studiem a falesnym zarizenim."""

    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        super().setUp()

    def call(self, path, body=None):
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        port = srv.server_address[1]
        with mock.patch.object(ms, "UI_PORT", port):
            req = urllib.request.Request("http://127.0.0.1:{}{}".format(port, path), json.dumps(body).encode() if body else None)
            try:
                with urllib.request.urlopen(req, timeout=10) as r:
                    return r.status, r.read().decode()
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, e.read().decode()

    def test_device_errors(self):
        self.dev.fail_next = 1
        ms.dev_json("v2/events")
        self.srv.shutdown()
        self.srv.server_close()
        ms.dev_json("v2/content/5?size=fs")
        self.assertIn("Monument GET v2/events: HTTP 502", log.export())
        self.assertRegex(log.export(), r"Monument GET v2/content/5\?size=fs: no answer after")

    def test_page_reports_and_download(self):
        self.dev.person(3, "Alena")
        ms.sync()
        self.assertEqual(self.call("/api/log", {"items": [{"text": "page error: Alena", "ago": 3, "at": "dates"}, 5]})[0], 200)
        self.assertEqual(self.call("/api/item?id=abc")[0], 500)
        self.assertEqual(self.call("/api/op", {"op": "nic"})[0], 400)
        code, text = self.call("/api/log")
        self.assertEqual(code, 200)
        self.assertIn("page error: [name] (3 s ago, on #dates)", text)
        self.assertRegex(text, r"GET /api/item\?id=abc: 500[^\n]*\nTraceback")
        self.assertIn("POST /api/op: 400", text)


if __name__ == "__main__":
    unittest.main()
