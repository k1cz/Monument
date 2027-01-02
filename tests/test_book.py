"""Fotokniha: rozdeleni na stranky, cteni fotek pro tisk, PDF a co se nesmi stat.  python -m unittest discover tests"""
import io
import json
import os
import re
import struct
import sys
import threading
import unittest
import urllib.error
import zlib
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.dirname(HERE)]
import highlights as hl                 # noqa: E402
import monument_studio as ms            # noqa: E402
import original_read                    # noqa: E402
import pdf_write                        # noqa: E402
import people_births                    # noqa: E402
import phone_link as pl                 # noqa: E402
import photo_book as pb                 # noqa: E402
import test_studio                      # noqa: E402

DAY = 86400
Y2026 = 1767225600      # 1. 1. 2026
JPEG = b"\xff\xd8\xff\xe0\x00\x04ab\xff\xda" + b"x" * 50
ICC = b"\xff\xe2" + struct.pack(">H", 2 + 12 + 6) + b"ICC_PROFILE\0" + b"\1\1P3.."


def body(n_masks=1, **kw):
    head = {"bg": "#ffffff", "images": [{"x": 10, "y": 10, "w": 100, "h": 50, "pw": 20, "ph": 10, "len": len(JPEG)}],
            "masks": [{"x": 5, "y": 5, "w": 9, "h": 2, "pw": 9, "ph": 2, "c": "#1d1d1d", "len": 4}] * n_masks}
    head.update(kw)
    j = json.dumps(head).encode()
    return struct.pack(">I", len(j)) + j + JPEG + b"\xff\x80\0\0" * n_masks


class PagesTest(unittest.TestCase):
    def test_every_photo_is_there_once_in_order(self):
        for step in (60, 5000, 3 * DAY):
            shots = [hl.Shot(n, Y2026 + n * step, w=4, h=3, fav=n % 7 == 0) for n in range(61)]
            for density, (want, most) in pb.DENSITY.items():
                pages = pb.paginate(shots, density)
                self.assertEqual([k.id for g in pages for k in g], list(range(61)))
                self.assertLessEqual(max(map(len, pages)), most)
                self.assertLess(abs(61 / len(pages) - want), 1.3)

    def test_page_ends_where_the_time_jumps(self):
        shots = [hl.Shot(n, Y2026 + n * 60 + (n >= 3) * 10 * DAY) for n in range(6)]
        self.assertIn(3, [sum(map(len, pb.paginate(shots)[:k])) for k in range(1, 6)])
        self.assertEqual(pb.paginate([]), [])

    def test_chapters_by_day_month_or_year(self):
        names = lambda step, n: [x for x, _ in pb.chapters([hl.Shot(k, Y2026 + k * step) for k in range(n)])]
        self.assertEqual(names(DAY // 6, 18), ["1. ledna", "2. ledna", "3. ledna"])
        self.assertEqual(names(6 * DAY, 30)[:3], ["Leden", "Únor", "Březen"])
        self.assertEqual(names(60 * DAY, 18), ["2026", "2027", "2028"])
        self.assertEqual(names(60, 9), [""])
        last = pb.chapters([hl.Shot(1, Y2026), hl.Shot(2, None)])[-1]
        self.assertEqual((last[0], [k.id for k in last[1]]), ("", [2]))

    def test_dates_and_ages_in_words(self):
        d = lambda a, b, lang="cs": pb.date_text(Y2026 + a * DAY, Y2026 + b * DAY, lang)
        self.assertEqual([d(0, 0), d(0, 2), d(0, 40), d(0, 400)],
                         ["1. ledna 2026", "1.–3. ledna 2026", "1. ledna – 10. února 2026", "1. ledna 2026 – 5. února 2027"])
        self.assertEqual([d(0, 0, "en"), d(0, 2, "en")], ["1 January 2026", "1–3 January 2026"])
        born = people_births._seconds("2020-01-31")
        at = lambda day, lang="cs": pb.age_text(born, people_births._seconds(day) + 3600, lang)
        self.assertEqual([at("2020-01-30"), at("2020-01-31"), at("2020-02-02"), at("2020-02-29"), at("2021-01-31"), at("2021-07-31"), at("2023-01-30"), at("2023-01-31"), at("2026-02-01")],
                         [None, "v den narození", "2 dny", "1 měsíc", "1 rok", "18 měsíců", "2 roky", "3 roky", "6 let"])
        self.assertEqual(at("2023-01-31", "en"), "3 years")

    def test_photos_do_not_overlap_and_stay_inside(self):
        b = {"format": "a4l", "bg": "#ffffff", "title": "T", "sub": "", "notes": True, "ages": False, "lang": "cs", "person": None}
        facts = mock.Mock(live={n: {} for n in range(9)}, box={}, size={n: (4000, 3000) for n in range(9)}, note=lambda *_: "text", ratio=lambda k: (1.33, 0.75, 1.78)[k["id"] % 3])
        for fmt, (W, H) in pb.FORMATS.items():
            for n in range(2, 9):
                got = pb._place(dict(b, format=fmt), facts, {"ph": [{"id": k} for k in range(n)], "head": "Leden"}, False)
                cells = got["cells"]
                for x, y, w, h in cells:
                    self.assertTrue(min(w, h) > 8 and x >= pb.MARGIN - .1 and y >= pb.MARGIN + pb.HEAD - .1 and x + w <= W - pb.MARGIN + .1 and y + h <= H - pb.MARGIN + .1, (fmt, n, cells))
                for i, a in enumerate(cells):
                    for c in cells[:i]:
                        self.assertTrue(a[0] + a[2] <= c[0] + .1 or c[0] + c[2] <= a[0] + .1 or a[1] + a[3] <= c[1] + .1 or c[1] + c[3] <= a[1] + .1)


class PdfTest(unittest.TestCase):
    def test_file_is_consistent(self):
        out = io.BytesIO()
        p = pdf_write.Pdf(out, (297, 210), 3, "Kůň (1)")
        p.page((255, 255, 255), [(0, 0, 100, 50, 20, 10, JPEG)], [(5, 5, 9, 2, 9, 2, (0, 0, 0), b"\xff\x80\0\0")])
        p.page((0, 0, 0))
        p.finish()
        raw = out.getvalue()
        at = int(re.search(rb"startxref\n(\d+)", raw)[1])
        self.assertTrue(raw[at:].startswith(b"xref"))
        for n, pos in enumerate(re.findall(rb"(\d{10}) 00000 n", raw), 1):
            self.assertTrue(raw[int(pos):].startswith(b"%d 0 obj" % n))
        self.assertIn(b"/Count 2", raw)
        self.assertIn(b"/MediaBox[0 0 858.898 612.283]", raw)       # 303 x 216 mm
        self.assertIn(JPEG, raw)                                    # fotka se podruhe nekomprimuje
        with self.assertRaises(ValueError):
            p.page((0, 0, 0), masks=[(5, 5, 9, 2, 9, 2, (0, 0, 0), b"\xff")])


class BookTest(unittest.TestCase):
    def setUp(self):
        test_studio.StudioTest.setUp(self)
        self.addCleanup(test_studio.StudioTest.tearDown, self)
        for where, name, value in ((pb, "FILE", os.path.join(self.tmp.name, "books.json")), (people_births, "FILE", os.path.join(self.tmp.name, "births.json")), (ms, "CACHE_DIR", self.tmp.name),
                                   (pb, "PAUSE", 0), (original_read, "PAUSE", 0), (ms, "LOOKS", {}), (pb, "JOB", None)):
            p = mock.patch.object(where, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(pb._drop)
        for n in range(1, 31):
            self.dev.photo(n, "2026-{:02}-{:02} 10:00:00".format(1 + n % 6, n % 28 + 1), filename="a{}.jpg".format(n), width=4000, height=3000)
        self.dev.photo(40, "2026-03-03 11:00:00", filename="v.mp4", type=2, duration=9)
        self.dev.photo(41, "2026-03-04 11:00:00", filename="late.jpg", width=4000, height=3000)
        self.dev.person(7, "Alfa")
        self.dev.face(70, [1, 2, 3], 7, 1)
        ms.sync()
        self.dev.calls.clear()
        self.out = os.path.join(self.tmp.name, "out")

    def ask(self, do, **p):
        return pb.post(ms, "/api/book", dict(p, do=do))

    def book(self, **p):
        v = self.ask("open", id=self.ask("new", **dict({"ids": list(range(1, 31)) + [40], "title": "Rok"}, **p))["id"])
        return v["book"], v

    def photos(self, b):
        return [k["id"] for p in b["pages"][1:] for k in p["ph"]]

    def test_new_book_has_a_title_page_and_photos_by_time(self):
        b, v = self.book()
        ids = self.photos(b)
        self.assertEqual(sorted(ids), list(range(1, 31)))           # video do knihy nejde
        when = {i["id"]: i["s"] for i in ms.view_library()["items"]}
        self.assertEqual([when[i] for i in ids], sorted(when[i] for i in ids))
        self.assertEqual((b["sub"], len(b["pages"][0]["ph"]), b["pages"][1]["head"]), ("2026", 1, "Leden"))
        self.assertEqual([len(x["cells"]) for x in v["looks"]], [len(p["ph"]) for p in b["pages"]])
        self.assertEqual(len(self.photos(self.book(count=12)[0])), 12)
        self.assertEqual(self.dev.calls, [])                        # do Monumentu se nic nezapsalo
        for bad in ({"ids": []}, {"ids": [40]}, {"ids": [1], "count": 0}, {"ids": [1], "format": "x"}):
            self.assertRaises(ValueError, self.ask, "new", **bad)

    def test_caption_says_the_age_until_somebody_rewrites_it(self):
        people_births.put(ms, 7, "2023-01-01")
        b, v = self.book(ids=[1, 20])
        n = next(n for n, p in enumerate(b["pages"]) if n and p["ph"][0]["id"] == 1)
        self.assertIn("Alfa 3 roky", v["looks"][n]["auto"])
        mine, w = self.book(ids=[1, 20], person=7)
        self.assertTrue(w["looks"][1]["auto"].endswith(" · 3 roky"))
        page = dict(b["pages"][n], text="Moje")
        got = self.ask("look", id=b["id"], pages=[page, dict(page, text="")], at=[n, n])["looks"]
        self.assertEqual([[t["t"] for t in x["texts"] if t["k"] == "note"] for x in got], [["Moje"], []])

    def test_changes_are_kept_and_two_windows_do_not_overwrite_each_other(self):
        b, _ = self.book()
        pages = b["pages"][:2]
        pages[1]["ph"] = [{"id": 5, "px": 0.25, "evil": 1}]
        rev = self.ask("save", id=b["id"], rev=b["rev"], pages=pages, out=[9], title="Jiný")["rev"]
        again = self.ask("open", id=b["id"])["book"]
        self.assertEqual((again["pages"][1]["ph"], again["title"], again["rev"], again["out"]), ([{"id": 5, "px": 0.25}], "Jiný", rev, [9]))
        with self.assertRaisesRegex(pb.BookError, "mezitím"):
            self.ask("save", id=b["id"], rev=b["rev"], pages=[])
        self.assertRaises(pb.BookError, self.ask, "save", id=b["id"], rev=rev, pages=[{"ph": [{"id": "x"}]}])
        with open(pb.FILE, "w") as f:
            f.write("{")
        self.assertRaises(pb.BookError, self.ask, "new", ids=[1])
        with open(pb.FILE) as f:
            self.assertEqual(f.read(), "{")

    def test_deleted_and_replaced_photos(self):
        b, _ = self.book(ids=[1, 2, 3])
        pb.replace(ms, 2, 41)
        ms.run_op({"op": "trash", "ids": [3]})
        v = self.ask("open", id=b["id"])
        self.assertEqual((sorted(self.photos(v["book"])), v["lost"] >= 1), ([1, 41], True))

    def test_offer_and_add(self):
        b, _ = self.book(ids=[1, 2, 3, 4], count=4)
        ids = self.photos(b)
        d = self.ask("offer", id=b["id"], s=None, used=ids[:3])
        self.assertEqual(d["ids"], [ids[3]])
        when = {i["id"]: i["s"] for i in ms.view_library()["items"]}
        d = self.ask("offer", id=b["id"], s=when[41], used=ids)
        self.assertEqual((d["ids"], d["near"][0]), ([], 41))
        self.assertNotIn(40, d["near"])
        self.assertEqual(self.ask("add", book=b["id"], ids=[41, 1, 40])["added"], 1)
        got = self.photos(self.ask("open", id=b["id"])["book"])
        self.assertEqual(got, ids + [41])                           # na vlastni strance za tou, ktera zacina driv
        self.dev.photo(42, "2025-03-04 11:00:00", filename="old.jpg")
        ms.sync()
        self.ask("add", book=b["id"], ids=[42])
        self.assertEqual(self.photos(self.ask("open", id=b["id"])["book"])[0], 42)

    # ---- cteni fotek ----
    def photo(self, cid, px, gone=lambda: False):
        st, raw, mime, hd = pb.photo(ms, {"id": str(cid), "px": str(px)}, gone)
        return st, raw, hd

    def test_small_photo_is_enough_for_small_cells_and_gets_its_colors_back(self):
        self.dev.files[1] = JPEG[:2] + ICC + JPEG[2:] + b"o" * 500000
        sizes = []
        with mock.patch.object(self.dev, "picture", lambda cid, size: (sizes.append(size), (JPEG, []))[1]):
            st, raw, hd = self.photo(1, 1200)
            self.assertEqual((st, raw, hd["X-Full"]), (200, JPEG[:2] + ICC + JPEG[2:], "0"))
            self.assertEqual(self.dev.reads, ["bytes=0-{}".format(pb.HEADER - 1)])      # z originalu jen zacatek
            self.photo(1, 1200)
            self.assertEqual(sizes, ["fs", "orig"])                 # podruhe uz nic nectl
            self.dev.reads.clear()
            st, raw, hd = self.photo(1, 3500)
            self.assertEqual((raw, hd["X-Full"]), (self.dev.files[1], "1"))
            self.assertEqual(self.photo(1, 100)[1], self.dev.files[1])      # original staci i na male policko
        self.assertTrue(all(self.dev.reads))                        # original vzdy po kouscich

    def test_unusable_original_falls_back_and_is_read_once(self):
        self.dev.files[2] = b"neznamy format" * 9
        with mock.patch.object(self.dev, "picture", lambda cid, size: (JPEG, [])):
            self.assertEqual(self.photo(2, 3500)[2]["X-Full"], "0")
            self.dev.reads.clear()
            self.assertEqual(self.photo(2, 3500)[:2], (200, JPEG))
            self.assertEqual(self.dev.reads, [])

    def test_silent_monument_means_later_not_broken(self):
        with mock.patch.object(ms, "dev_request", lambda *a, **k: (0, {}, b"")):
            self.assertEqual(self.photo(1, 100)[0], 503)
        with mock.patch.object(ms, "dev_request", lambda *a, **k: (200, {"content-type": "text/html"}, b"<html>")):
            self.assertEqual(self.photo(1, 100)[0], 503)
        with mock.patch.object(ms.WATCH, "holds", lambda: True), mock.patch.object(ms, "dev_request", side_effect=AssertionError):
            self.assertEqual(self.photo(1, 100)[0], 503)
        with mock.patch.object(ms, "open_original", side_effect=urllib.error.URLError("x")):
            self.assertEqual(self.photo(1, 3500)[0], 503)
        self.assertEqual(self.photo(999, 100)[0], 404)
        self.assertEqual(self.photo(1, 100, lambda: True)[0], 503)
        self.assertEqual([f for f in os.listdir(pb._folder(ms)) if f.startswith("p")], [])

    # ---- PDF ----
    def test_pdf_is_written_page_by_page_and_never_over_another_file(self):
        b, _ = self.book(ids=[1, 2])
        for turn, name in ((1, "Rok.pdf"), (2, "Rok (2).pdf")):
            job = self.ask("pdf", id=b["id"], rev=b["rev"], dir=self.out, bleed=True)["job"]
            self.assertRaises(pb.BookError, self.ask, "pdf", id=b["id"], rev=b["rev"], dir=self.out)
            self.assertRaises(pb.BookError, self.ask, "pdf_done", job=job)
            self.assertRaises(pb.BookError, pb.page, {"job": job, "n": "1"}, body())
            for bad in (b"", body()[:40], body(bg="red"), body(images=[{"x": 0}])):
                self.assertRaises(pb.BookError, pb.page, {"job": job, "n": "0"}, bad)
            for n in range(len(b["pages"])):
                pb.page({"job": job, "n": str(n)}, body())
                self.assertEqual(pb.page({"job": job, "n": str(n)}, body()), {"done": n + 1})      # opakovane poslana se nezdvoji
            self.assertEqual(ms.work.brief(ms)[0]["k"], "book")
            d = self.ask("pdf_done", job=job)
            self.assertEqual((d["name"], d["pages"]), (name, len(b["pages"])))
            with open(d["path"], "rb") as f:
                raw = f.read()
            self.assertEqual(raw.count(JPEG), len(b["pages"]))
            self.assertIsNone(pb.making())
        self.assertEqual(pb.pdf_of(b["id"]), d["path"])
        made = self.ask("list")["books"][0]["made"]
        self.assertEqual((made["here"], made["old"]), (True, False))
        self.ask("save", id=b["id"], rev=b["rev"], title="Nový")
        self.assertTrue(self.ask("list")["books"][0]["made"]["old"])
        self.ask("delete", id=b["id"])
        self.assertTrue(os.path.isfile(d["path"]))

    def test_stopped_pdf_leaves_nothing_behind(self):
        b, _ = self.book(ids=[1, 2])
        job = self.ask("pdf", id=b["id"], rev=b["rev"], dir=self.out)["job"]
        self.ask("pdf_stop", job=job)
        self.assertRaises(pb.BookError, pb.page, {"job": job, "n": "0"}, body())
        self.assertEqual((os.listdir(pb._folder(ms)), os.path.exists(self.out)), ([], False))
        self.assertRaises(pb.BookError, self.ask, "pdf", id=b["id"], rev=b["rev"], dir="relativni")

    def test_old_prints_are_cleaned_up(self):
        folder = pb._folder(ms)
        for n in range(4):
            with open(os.path.join(folder, "p{}_0_0_f0".format(n)), "wb") as f:
                f.write(b"x" * 100)
            os.utime(f.name, (n, n))
        with mock.patch.object(pb, "CACHE_MOST", 250):
            pb._tidy(folder)
        self.assertEqual(sorted(os.listdir(folder)), ["p2_0_0_f0", "p3_0_0_f0"])

    def test_phone_makes_a_book_and_gets_its_pdf(self):
        link = mock.Mock(app=ms)
        ask = lambda **p: pl.POSTS["/link/books"](link, p)
        with mock.patch.object(pl, "_same_device"), mock.patch.object(ms, "NEEDS_FULL", False):
            bid = ask(do="new", ids=[1, 2], title="Rok")["id"]
            self.assertEqual(ask(do="add", id=bid, ids=[2, 3]), {"added": 1})
            book = ask(do="list")["books"][0]
            self.assertEqual((book["id"], book["title"], book["photos"], book["pdf"]), (bid, "Rok", 3, None))
            with self.assertRaises(pl.LinkError):
                ask(do="pdf", id=bid, size=3)
            b = pb.load()["books"][0]
            job = self.ask("pdf", id=bid, rev=b["rev"], dir=self.out)["job"]
            for n in range(len(b["pages"])):
                pb.page({"job": job, "n": str(n)}, body())
            size = self.ask("pdf_done", job=job)["size"]
            book = ask(do="list")["books"][0]
            self.assertEqual((book["pdf"], str(book).count(self.tmp.name)), (size, 0))      # cestu v pocitaci telefon nevidi
            self.assertEqual(ask(do="pdf", id=bid, size=size + 1), {"failed": "changed"})
            got = ask(do="pdf", id=bid, size=size, **{"from": 5})
            self.assertEqual((got.start, got.size, got.kind), (5, size, "application/pdf"))
            for bad in ({"do": "pdf", "id": bid, "size": size, "from": size}, {"do": "x"}, {"do": "new", "ids": ["1"]}):
                with self.assertRaises(pl.LinkError):
                    ask(**bad)

    def test_page_through_the_server(self):
        b, _ = self.book(ids=[1, 2])
        srv = ms.Server(("127.0.0.1", 0), ms.Handler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)

        def send(path, data=None):
            r = urllib.request.Request("http://127.0.0.1:{}{}".format(srv.server_address[1], path), data, {"Host": "127.0.0.1:{}".format(ms.UI_PORT)})
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=10) as a:
                return a.headers, a.read()
        job = self.ask("pdf", id=b["id"], rev=b["rev"], dir=self.out)["job"]
        for n in range(len(b["pages"])):
            send("/api/book_page?job={}&n={}".format(job, n), body())
        send("/api/book", json.dumps({"do": "pdf_done", "job": job}).encode())
        head, raw = send("/api/book_file?id={}".format(b["id"]))
        self.assertEqual((head["Content-Type"], raw[:5]), ("application/pdf", b"%PDF-"))
        self.assertEqual(send("/api/book_photofile?id=1&px=50")[0]["X-Full"], "0")
        with self.assertRaises(urllib.error.HTTPError):
            send("/api/book_file?id=77")


class TextsTest(unittest.TestCase):
    def test_everything_has_an_english_text(self):
        with open(pb.__file__, encoding="utf-8") as f:
            source = f.read()
        known = set(re.findall(r"'((?:[^'\\]|\\.)*)':'", pb.JS + ms.INDEX_HTML + ms.best_year.JS + ms.work.get("/work.js")[1]))
        used = set(re.findall(r"\b(?:tf?|toast|part)\('([^']+)'", pb.JS)) | set(re.findall(r"new Error\('([^']+)'\)", pb.JS))
        used |= set(re.findall(r'BookError\("([^"]+)"\)', source)) | set(re.findall(r"\bb\('.',\s*'([^']+)'", pb.JS))
        self.assertEqual(sorted(x for x in used - known if "\\" not in x), [])


if __name__ == "__main__":
    unittest.main()
