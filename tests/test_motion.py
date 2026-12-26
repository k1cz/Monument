"""Pohyblive fotky: rozpoznani, video po prepsani hlavicky, Uklid a hledani v knihovne, proti falesnemu zarizeni."""
import http.client
import os
import struct
import sys
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import exif_write                       # noqa: E402
import motion                           # noqa: E402
import motion_store                     # noqa: E402
import monument_studio as ms            # noqa: E402
import test_file_fix                    # noqa: E402
from test_file_fix import PLAIN, WHEN   # noqa: E402

W, H = 1920 << 16, 1080 << 16
FLAT = (65536, 0, 0, 0, 65536, 0, 0, 0, 1 << 30)
PHONE = "Samsung Galaxy S25 Ultra"


def box(kind, body):
    return struct.pack(">I4s", len(body) + 8, kind) + body


def mp4(fill=b"v", matrix=FLAT):
    """Male MP4 jako z telefonu: popis az za daty, obrazova stopa a zvuk bez rozmeru."""
    def trak(m, w, h):
        return box(b"trak", box(b"tkhd", bytes(40) + struct.pack(">9i", *m) + struct.pack(">II", w, h)))
    return box(b"ftyp", b"mp42\0\0\0\0isommp42") + box(b"mdat", fill * 3000) + box(b"moov", box(b"mvhd", bytes(100)) + trak(matrix, W, H) + trak(FLAT, 0, 0))


def sef(*rows):
    """Seznam Samsungu; rows = [(druh, nazev, data)]"""
    blocks, at, seen = b"", 0, []
    for kind, name, data in rows:
        b = struct.pack("<HHI", 0, kind, len(name)) + name + data
        seen.append((kind, len(blocks), len(b)))
        blocks += b
    head = b"SEFH" + struct.pack("<II", 107, len(rows))
    for kind, at, size in seen:
        head += struct.pack("<HHII", 0, kind, len(blocks) - at, size)
    return blocks + head + struct.pack("<I", len(head)) + b"SEFT"


UTC = (0x0a01, b"Image_UTC_Data", b"1754039250293")


def samsung(video, *more, base=PLAIN):
    return base + sef(UTC, *more, (0x0a30, b"MotionPhoto_Data", video))


def linked(video, base=PLAIN):
    """Video lezi pred seznamem a v nem je jen "mpv2" s mistem od zacatku souboru."""
    return base + video + sef(UTC, (0x0a30, b"MotionPhoto_Data", b"mpv2" + struct.pack(">II", len(base), len(video))),
                              (0x0a31, b"MotionPhoto_Version", b"mpv3"))


def google(video, text=None, after=b""):
    text = text or """<x:xmpmeta><rdf:Description GCamera:MotionPhoto="1"><Container:Directory><rdf:Seq>
      <rdf:li rdf:parseType="Resource"><Container:Item Item:Semantic="Primary" Item:Mime="image/jpeg" Item:Padding="0"/></rdf:li>
      <rdf:li rdf:parseType="Resource"><Container:Item Item:Semantic="MotionPhoto" Item:Mime="video/mp4" Item:Length="{}" Item:Padding="0"/></rdf:li>
      {}</rdf:Seq></Container:Directory>""".format(len(video), '<rdf:li><Container:Item Item:Semantic="X" Item:Length="{}"/></rdf:li>'.format(len(after)) if after else "")
    body = b"http://ns.adobe.com/xap/1.0/\0" + text.encode()
    return PLAIN[:2] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + PLAIN[2:] + video + after


def heic(video, seft=True):
    front = box(b"ftyp", b"heic\0\0\0\0mif1heic") + box(b"mdat", b"i" * 500) + box(b"meta", bytes(80))
    at = len(front) + 8
    tail = box(b"sefd", sef(UTC, (0x0a30, b"MotionPhoto_Data", b"mpv2" + struct.pack(">II", at, len(video))))) if seft else b""
    return front + box(b"mpvd", video) + tail


class FormatTest(unittest.TestCase):
    def test_every_known_form(self):
        v = mp4()
        for name, raw in (("samsung", samsung(v)), ("mpv2", linked(v)), ("google", google(v)), ("more after it", google(v, after=b"gainmap")),
                          ("micro", google(v, '<x GCamera:MicroVideo="1" GCamera:MicroVideoOffset="{}">'.format(len(v)))),
                          ("elements", google(v, "<GCamera:MicroVideo>1</GCamera:MicroVideo><GCamera:MicroVideoOffset>{}</GCamera:MicroVideoOffset>".format(len(v)))),
                          ("heic", heic(v)), ("heic without SEF", heic(v, False))):
            self.assertEqual(motion.video(raw), v, name)

    def test_what_is_not_a_motion_photo(self):
        v = mp4()
        for name, raw in (("plain", PLAIN), ("SEF only", PLAIN + sef(UTC)), ("no video there", samsung(b"x" * 5000)), ("cut", samsung(v)[:-3000]),
                          ("bad place", linked(v)[len(v):]), ("description only", google(v)[:-len(v)]), ("heic", heic(v)[:500]), ("empty", b""),
                          ("damaged list", PLAIN + b"SEFH" + b"\xff" * 40 + struct.pack("<I", 44) + b"SEFT"), ("just the end", bytes(80) + b"SEFT")):
            self.assertIsNone(motion.video(raw), name)

    def test_reads_only_small_parts(self):
        big = b"\xff\xd8" + b"p" * 900000
        for raw, most in ((samsung(mp4(b"v" * 300), base=big), 4), (big + b"\xff\xd9", 1), (big + sef(UTC), 3)):
            seen = []
            motion.find(len(raw), lambda a, n: seen.append(n) or raw[a:a + n])
            self.assertLessEqual(len(seen), most)
            self.assertLessEqual(sum(seen), motion.TAIL + motion.HEAD + 100)

    def test_new_header_keeps_the_video(self):
        v, short = mp4(), mp4(b"s")
        for raw in (samsung(v), samsung(v, (0x0a33, b"MotionPhoto_AutoPlay", short)), linked(v), google(v)):
            new = exif_write.trim(exif_write.stamp(raw, WHEN, (49.5, 18.2)))
            self.assertGreater(len(new), len(raw))
            self.assertEqual(motion.video(new), v)
            self.assertTrue(exif_write.same(raw, new))
            self.assertFalse(exif_write.same(raw, new[:-10]))
            self.assertFalse(exif_write.same(raw, new.replace(b"vvvv", b"vvvx", 1)))

    def test_video_turns_with_the_photo(self):
        v, short = mp4(), mp4(b"s")
        raw = samsung(v, (0x0a33, b"MotionPhoto_AutoPlay", short))
        for turn in (90, 180, 270):
            new = exif_write.stamp(raw, None, None, turn)
            self.assertEqual((motion.angle(motion.video(new)), motion.photo_angle(new)), (turn, turn))
            self.assertTrue(exif_write.same(raw, new))
            self.assertEqual({motion.angle(new[a:a + n]) for a, n in motion._videos(new)}, {turn})
            self.assertEqual(len(motion._videos(new)), 2)
        turned = mp4(matrix=struct.unpack(">9i", motion.video(exif_write.stamp(raw, None, None, 90))[motion._pictures(v, 0, len(v))[0][0]:][:36]))
        self.assertEqual(motion.angle(motion.video(exif_write.stamp(samsung(turned), None, None, 270))), 0)
        self.assertEqual(motion.video(exif_write.stamp(samsung(turned), None, None, 270)), v)     # i s posunem zpatky

    def test_ffmpeg_reads_the_turned_video(self):
        import ffmpeg_tool
        import tempfile
        if not ffmpeg_tool.find():
            self.skipTest("ffmpeg")
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "a.mp4")
            ffmpeg_tool.run(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=10:d=0.5", "-pix_fmt", "yuv420p", path])
            with open(path, "rb") as f:
                new = motion.video(exif_write.stamp(samsung(f.read()), None, None, 90))
            with open(path, "wb") as f:
                f.write(new)
            s, = ffmpeg_tool.probe(path)["streams"]
            self.assertEqual([int(x["rotation"]) % 360 for x in s["side_data_list"] if "rotation" in x], [270])      # ffmpeg pocita proti smeru


class LibraryTest(test_file_fix.FileFixTest):
    def setUp(self):
        super().setUp()
        self.addCleanup(setattr, motion_store, "STORE", None)
        for name, value in (("SMALLEST", 50), ("REST", 300)):
            p = mock.patch.object(motion_store, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(ms, "may_start", lambda asked: True)
        p.start()
        self.addCleanup(p.stop)
        self.dev.add("Camera", [{"id": 5, "display_name": PHONE}, {"id": 6, "display_name": "Canon EOS 80D"}])
        self.v = mp4()
        self.file(11, samsung(self.v), camera_id=5)
        self.file(12, PLAIN + sef(UTC), camera_id=5)
        self.file(13, samsung(self.v) + b"", "p13.jpg", camera_id=6, checksum="x")
        ms.sync()
        self.m = motion_store.store(ms)

    def scan(self):
        self.m.switch(True)
        for _ in range(20):
            if not self.m.work():
                return self.m.status()

    def test_scan_reads_only_phone_photos_and_remembers(self):
        self.assertEqual(sorted(self.m.status()["left"]), [11, 12])
        self.assertFalse(self.m.work())             # bez pokynu nic necte
        self.dev.reads.clear()
        out = self.scan()
        self.assertEqual((out["ids"], out["left"]), ([11], []))
        reads = len(self.dev.reads)
        motion_store.STORE = None
        m = motion_store.store(ms)
        self.assertTrue(m.on)
        self.assertEqual((m.status()["ids"], m.status()["left"], len(self.dev.reads)), ([11], [], reads))
        self.file(14, samsung(self.v), camera_id=5)     # nova fotka se dokontroluje sama
        ms.sync()
        while m.work():
            pass
        self.assertEqual(sorted(m.status()["ids"]), [11, 14])

    def test_scan_rests_when_the_device_is_silent(self):
        self.m.switch(True)
        with mock.patch.object(self.m, "check", side_effect=ConnectionError):
            for _ in range(motion_store.STOP_AFTER):
                self.assertTrue(self.m.work())
            self.assertFalse(self.m.work())
        self.assertTrue(self.m.status()["resting"])
        self.m.resting = 0
        while self.m.work():
            pass
        self.assertEqual(self.m.status()["left"], [])   # nic se nepreskocilo

    def test_scan_waits_for_other_work(self):
        self.m.switch(True)
        with mock.patch.object(ms.ai_search, "running", lambda: True):
            self.assertFalse(self.m.work())
            self.assertTrue(self.m.status()["waiting"])

    def test_replaced_photo_keeps_the_video(self):
        self.scan()
        self.fixed(11)
        m = self.write(11)
        new = m.jobs[11]["new_id"]
        self.assertEqual(motion.video(self.dev.files[new]), self.v)
        self.assertIn(new, self.m.status()["ids"])

    def test_rewrite_that_would_lose_the_video_is_refused(self):
        self.fixed(11)
        real = exif_write.stamp
        with mock.patch.object(exif_write, "stamp", lambda raw, *a: real(raw, *a)[:-len(self.v)]):
            m = self.write(11)
        self.assertEqual(m.jobs[11]["state"], "error")
        self.assertEqual(self.trashed(), [])

    def test_cleanup_does_not_offer_the_only_one_with_video(self):
        look = ["0" * 32, "808080", 1.5, 40, 1.0]
        self.addCleanup(ms.LOOKS.clear)
        self.addCleanup(ms.CLEANUP.update, key=None, data=None)
        for i, sharp in ((11, 1.0), (12, 9.0)):
            ms.LOOKS[i] = look[:4] + [sharp]
        ms.LOOKS.pop(1, None)
        g, = ms.view_cleanup()["copies"]
        self.assertEqual((g["ids"], g["extra"]), ([12, 11], [11]))
        self.scan()
        g, = ms.view_cleanup()["copies"]
        self.assertEqual((g["ids"], g["extra"]), ([11, 12], [12]))
        ms.run_op({"op": "fav_add", "ids": [12]})
        g, = ms.view_cleanup()["copies"]
        self.assertEqual((g["ids"], g["extra"], g["only"]), ([12, 11], [], {11: ["motion"]}))

    def test_page_gets_the_video(self):
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def ask(path, **headers):
            c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1])
            c.request("GET", path, headers=dict(headers, Host="127.0.0.1:{}".format(ms.UI_PORT)))
            r = c.getresponse()
            out = r.status, r.getheader("Content-Type"), r.read()
            c.close()
            return out
        self.assertEqual(ask("/api/motion_check?id=11")[2], b'{"motion": true}')
        self.assertEqual(ask("/api/motion_check?id=12")[2], b'{"motion": false}')
        self.assertEqual(ask("/api/motion_video?id=11"), (200, "video/mp4", self.v))
        reads = len(self.dev.reads)
        self.assertEqual(ask("/api/motion_video?id=11", Range="bytes=4-7"), (206, "video/mp4", b"ftyp"))
        self.assertEqual(len(self.dev.reads), reads)            # podruhe uz z cache
        self.assertEqual(ask("/api/motion_video?id=12")[0], 500)


# zdedene testy uz bezi v test_file_fix
for _name in [n for n in dir(test_file_fix.FileFixTest) if n.startswith("test_")]:
    setattr(LibraryTest, _name, None)

if __name__ == "__main__":
    unittest.main()
