"""Cteni originalu po kouscich."""
import io
import os
import re
import sys
import threading
import unittest
import urllib.error

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import original_read as o               # noqa: E402
import monument_studio as ms            # noqa: E402
import test_studio                      # noqa: E402

DATA = bytes(range(256)) * 40           # 10 240 B


class Answer(io.BytesIO):
    def __init__(self, body, status, headers):
        super().__init__(body)
        self.status, self.headers = status, headers


class ReaderTest(unittest.TestCase):
    def setUp(self):
        for k, v in (("PART", 4096), ("PAUSE", 0), ("WAITS", (0, 0))):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        self.asked, self.fail = [], []

    def open(self, headers, timeout):
        a, b = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", headers["Range"]).groups())
        self.asked.append((a, b))
        if self.fail:
            raise self.fail.pop()
        b = min(b, len(DATA) - 1)
        return Answer(DATA[a:b + 1], 206, {"Content-Range": "bytes {}-{}/{}".format(a, b, len(DATA))})

    def test_whole_file_and_middle(self):
        with o.OriginalReader(self.open) as r:
            self.assertEqual((r.total, r.read()), (len(DATA), DATA))
        self.assertEqual(self.asked, [(0, 4095), (4096, 8191), (8192, 10239)])
        self.assertEqual(o.OriginalReader(self.open, 100, 5000).read(), DATA[100:5001])
        self.assertEqual(o.OriginalReader(self.open, 9000).read(), DATA[9000:])

    def test_failed_part_is_repeated_then_given_up(self):
        r = o.OriginalReader(self.open)
        self.fail = [TimeoutError()]
        self.assertEqual(r.read(), DATA)
        r = o.OriginalReader(self.open)
        self.fail, bad = [TimeoutError() for _ in range(9)], []
        r.failed = lambda: bad.append(1)
        with self.assertRaises(TimeoutError):
            r.read()
        self.assertEqual(len(bad), 3)
        self.assertEqual(len(self.fail), 6)
        with self.assertRaises(TimeoutError):       # na zacatku se neceka
            o.OriginalReader(self.open)
        self.assertEqual(len(self.fail), 5)
        self.fail = [urllib.error.HTTPError("", 404, "", {}, None)]
        with self.assertRaises(urllib.error.HTTPError):
            o.OriginalReader(self.open)

    def test_stop_works_while_waiting(self):
        o.WAITS, stop, wanted = (3600,), [], []

        def stopped():
            stop.extend(wanted)
            return len(stop) > 2
        r = o.OriginalReader(self.open, stop=stopped)
        self.fail = [TimeoutError()]
        wanted.append(1)
        with self.assertRaises(InterruptedError):
            r.read()
        self.assertEqual(o._queue, [])

    def test_two_readers_take_turns(self):
        o.PAUSE, order = 0.05, []
        first, second = o.OriginalReader(self.open), o.OriginalReader(self.open)

        def run(name, r):
            for _ in iter(lambda: r.read(4096), b""):
                order.append(name)
        ts = [threading.Thread(target=run, args=x) for x in (("a", first), ("b", second))]
        for t in ts:
            t.start()
        for t in ts:
            t.join()
        self.assertLessEqual(max(len(x) for x in re.findall("a+|b+", "".join(order))), 2)
        self.assertEqual(sorted(order), list("aaabbb"))

    def test_big_file_is_never_read_whole(self):
        whole = lambda h, t: Answer(DATA, 200, {"Content-Length": str(len(DATA))})      # noqa: E731
        o.WAITS = ()
        with self.assertRaises(ConnectionError):
            o.OriginalReader(whole)

    def test_trickling_answer_ends(self):
        self.addCleanup(setattr, o, "PART_LIMIT", o.PART_LIMIT)
        o.PART_LIMIT, o.WAITS = -1, ()
        with self.assertRaises(TimeoutError):
            o.OriginalReader(self.open)


class StreamTest(unittest.TestCase):
    setUpDevice, tearDown = test_studio.StudioTest.setUp, test_studio.StudioTest.tearDown

    def test_browser_gets_open_range_but_device_only_small_parts(self):
        self.setUpDevice()
        for k, v in (("PART", 4096), ("PAUSE", 0)):
            self.addCleanup(setattr, o, k, getattr(o, k))
            setattr(o, k, v)
        self.dev.files[1] = DATA
        self.dev.photo(1, "2024-05-01 10:00:00", type=2, filesize=len(DATA))
        ms.sync()
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        self.addCleanup(setattr, ms, "UI_PORT", ms.UI_PORT)
        ms.UI_PORT = srv.server_address[1]
        ms.threading.Thread(target=srv.serve_forever, daemon=True).start()
        for rng, code, want in ((None, 200, DATA), ("bytes=1000-", 206, DATA[1000:]), ("bytes=5-9", 206, DATA[5:10])):
            c = ms.http.client.HTTPConnection("127.0.0.1", ms.UI_PORT)
            c.request("GET", "/api/img?id=1&size=orig", headers={"Range": rng} if rng else {})
            r = c.getresponse()
            self.assertEqual((r.status, r.read()), (code, want))
            c.close()
        self.assertTrue(all(b - a < 4096 for a, b in (map(int, x[6:].split("-")) for x in self.dev.reads)))


if __name__ == "__main__":
    unittest.main()
