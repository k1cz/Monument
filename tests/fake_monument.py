"""Falesne zarizeni pro testy: drzi log transakci a umi stejne zapisy jako Monument.

Tvary odpovedi jsou opsane ze skutecneho zarizeni (firmware 3.3.5).
Samostatne spusteni pro rucni zkouseni UI:  python tests/fake_monument.py [pocet_fotek]
"""
import base64
import email
import gzip
import hashlib
import json
import os
import re
import struct
import sys
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ME, OTHER = 100, 200


def png(seed, size=64):
    rgb = bytes((seed * k) % 200 + 40 for k in (37, 91, 151))
    raw = (b"\0" + rgb * size) * size

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def image(cid, size="tn"):
    return png(cid)


class FakeMonument:
    def __init__(self):
        self.log, self.calls, self.fail_next = [], [], 0
        self.lock = threading.RLock()
        self.next_id = 1000000
        self.links = {}     # (album, content) -> id vazby
        self.faves, self.files = {}, {}
        self.parts, self.stored = {}, {}        # rozdelane a hotove nahrane soubory
        self.unsupported, self.chunk_fail = (), 0
        self.reads = []         # casti originalu, o ktere si nekdo rekl
        self.hold, self.held, self.gone = False, {}, set()        # prijate soubory, ktere se jeste zpracovavaji
        self.edits = {}     # content -> (upraveny obrazek, popis uprav)
        self.loses_original = False
        self.edit_lag, self.redraw = 0, {}  # kolik dotazu na nahled jeste vrati stary obrazek
        self.persons, self.faces, self.facecontent = {}, {}, {}
        self.covers = {}        # osoba -> fotka, ze ktere je jeji nahled
        self.fail_cover = self.fail_reject = self.fail_confirmed = False
        self.add("User", [{"id": ME, "name": "Alfa"}, {"id": OTHER, "name": "Beta"}])
        self.add("Client", [{"id": 1, "user_id": ME, "type": 1}])

    def add(self, table, rows, kind=10):
        with self.lock:
            self.log.append({"tid": len(self.log) + 1, "type": kind, "table": table, "rows": rows})

    def new_id(self):
        self.next_id += 1
        return self.next_id

    def photo(self, cid, taken="", **kw):
        at = int(time.mktime(time.strptime(taken, "%Y-%m-%d %H:%M:%S"))) if taken and "taken_at" not in kw else 0
        row = {"id": cid, "type": 1, "status": 7, "user_id": ME, "taken": taken, "taken_at": at,
               "filename": "p{}.jpg".format(cid), "filesize": len(png(cid)), "checksum": "c{}".format(cid),
               "deleted_at": None, "width": 64, "height": 64}
        row.update(kw)
        self.add("Content", [row])

    # ---- lide: skutecne zarizeni si pamatuje obliceje (face), jejich vyskyty (facecontent) a osoby ----
    def put(self, table, store, rid, **kw):
        store.setdefault(rid, {"id": rid}).update(kw)
        self.add(table, [dict(kw, id=rid)])

    def drop(self, table, store, rid):
        store.pop(rid, None)
        self.add(table, [{"id": rid}], 20)

    def person(self, pid, name=""):
        self.put("Person", self.persons, pid, name=name, verified=int(bool(name)))

    def face(self, fid, cids, pid=0, status=0):
        self.put("Face", self.faces, fid, person_id=pid, status=status)
        for c in cids:
            self.put("FaceContent", self.facecontent, self.new_id(), content_id=c, face_id=fid, posx=3000, posy=2000,
                     width=2500, height=3000, person_id=pid if status == 1 else None)
            self.covers.setdefault(pid, c)      # skupina ma fotku driv, nez ji nekdo pojmenuje

    def assign(self, fid, pid, status):
        self.put("Face", self.faces, fid, person_id=pid, status=status)
        for k, r in list(self.facecontent.items()):
            if r["face_id"] == fid:
                self.put("FaceContent", self.facecontent, k, person_id=pid if status == 1 else None)

    def write_person(self, method, path, body):
        m = re.fullmatch(r"person/(\d+)(/content)?", path)
        if (method, path) == ("POST", "person"):
            pid = self.new_id()
            self.person(pid, body["name"])
            self.assign(body["fid"], pid, 1)
            self.covers[pid] = next(r["content_id"] for r in self.facecontent.values() if r["face_id"] == body["fid"])
            return 200, {"personId": pid}
        elif (method, path) == ("POST", "person/merge"):
            keep = self.merge_keeps(body["pids"])
            for f in body["fids"]:
                self.assign(f, keep, 1)
            for p in body["pids"]:
                if p != keep:
                    self.drop("Person", self.persons, p)
        elif (method, path) == ("DELETE", "person"):
            for p in body:
                for f, row in list(self.faces.items()):
                    if row["person_id"] == p:
                        self.assign(f, 0, 0)
                self.drop("Person", self.persons, p)
        elif m and int(m[1]) not in self.persons:
            return 404
        elif m and m[2]:
            for k, row in list(self.facecontent.items()):
                if row["content_id"] in body and self.faces[row["face_id"]]["person_id"] == int(m[1]):
                    self.drop("FaceContent", self.facecontent, k)
        elif m:
            pid = int(m[1])
            if "profilePhotoContentId" in body and self.fail_cover:
                return 400
            if self.fail_reject and body.get("rejectFaceIds"):
                return 400
            if not (body.get("name") or body.get("acceptFaceIds") or self.fail_confirmed and "acceptFaceIds" in body
                    or "profilePhotoContentId" in body):
                return 400, {"message": "No name or no acceptFaceIds provided"}
            if body.get("name") in [r.get("name") for r in self.persons.values() if r.get("name")]:
                return 400, {"message": "Person names must be unique"}      # i kdyz je to jmeno te same osoby
            if self.fail_confirmed and any(self.faces[f]["status"] == 1 for f in body.get("acceptFaceIds", ())):
                return 400
            if body.get("name"):
                self.person(pid, body["name"])
            for f in body.get("acceptFaceIds", ()):
                self.assign(f, pid, 1)
            for f in body.get("rejectFaceIds", ()):
                self.assign(f, 0, 100)
            if "profilePhotoContentId" in body:
                self.covers[pid] = body["profilePhotoContentId"]
                self.add("Person", [{"id": pid}], 11)
        return 200

    merge_keeps = staticmethod(min)

    def link(self, album, cids):
        for c in cids:
            if (album, c) not in self.links:
                self.links[album, c] = self.new_id()
                self.add("AlbumContent", [{"id": self.links[album, c], "album_id": album, "content_id": c,
                                           "added_by": ME}])

    def picture(self, cid, size):
        """Vrati (obrazek, hlavicky): orig je vzdy puvodni soubor, nahledy ukazuji upravu."""
        edited, edits = self.edits.get(cid, (None, None))
        if size == "orig" and not (edited and self.loses_original):
            return image(cid, size), [("X-Monument-Edits", base64.b64encode(gzip.compress(edits)).decode())] if edits else []
        if cid in self.redraw:
            old, left = self.redraw[cid]
            if left:
                self.redraw[cid] = old, left - 1
                return old or image(cid, size), []
            del self.redraw[cid]
            self.add("Content", [{"id": cid}], 11)
        return edited or image(cid, size), []

    def drawn(self):
        """Hotove nahledy ohlasi zarizeni samo, i kdyz si o ne nikdo nerekl."""
        with self.lock:
            for cid in [c for c, (_, left) in self.redraw.items() if not left]:
                del self.redraw[cid]
                self.add("Content", [{"id": cid}], 11)

    def write_edit(self, method, cid, body):
        old = self.edits.get(cid, (None, None))[0]
        if method == "DELETE":
            self.edits.pop(cid, None)
        else:
            parts = {p.get_param("name", header="Content-Disposition"): p.get_payload(decode=True)
                     for p in body.get_payload()}
            if int(parts["filesize"]) != len(parts["file"]) or parts["editor_version"] != b"1":
                return 400
            self.edits[cid] = parts["file"], parts["edits"]
        self.add("Content", [{"id": cid, "edited": cid in self.edits}])
        self.redraw[cid] = old, self.edit_lag   # skutecne zarizeni kresli nahledy az po odpovedi
        return 200

    def owner(self, cid):
        return next((r["user_id"] for t in reversed(self.log) if t["table"] == "Content" and t["type"] == 10
                     for r in t["rows"] if r["id"] == cid and "user_id" in r), None)

    def write(self, method, path, body):
        if path == "content" and any(self.owner(c) == OTHER for c in (body["cids"] if method == "PUT" else body)):
            return 403
        if re.fullmatch(r"content/\d+/edit", path):
            return self.write_edit(method, int(path.split("/")[1]), body)
        if path.startswith("person"):
            return self.write_person(method, path, body)
        m = re.fullmatch(r"album/(\d+)(/content)?", path)
        if (method, path) == ("POST", "album"):
            aid = self.new_id()
            self.add("Album", [{"id": aid, "name": body["name"], "hidden": 0, "created_at": int(time.time()),
                                "cover_photo_id": None, "user_id": ME}])
            self.link(aid, body["cids"])
        elif m and m[2]:
            aid = int(m[1])
            if method == "POST":
                self.link(aid, body)
            else:
                for c in body:
                    self.add("AlbumContent", [{"id": self.links.pop((aid, c))}], 20)
        elif m and method == "PUT":
            # skutecne zarizeni odmita hodnotu, ktera se nemeni
            now = {}
            for t in self.log:
                if t["table"] == "Album" and t["type"] == 10 and t["rows"][0]["id"] == int(m[1]):
                    now.update(t["rows"][0])
            if any(now.get(k) == v for k, v in body.items()):
                return 400
            self.add("Album", [dict(body, id=int(m[1]))])
        elif m and method == "DELETE":
            self.add("Album", [{"id": int(m[1])}], 20)
        elif path == "faves":
            for c in body:
                if method == "POST":
                    self.faves[c] = self.new_id()
                    self.add("Fave", [{"id": self.faves[c], "content_id": c, "user_id": ME}])
                else:
                    self.add("Fave", [{"id": self.faves.pop(c)}], 20)
        elif (method, path) == ("PUT", "content"):
            # Android appka posila u nemeneneho udaje 0, prazdne datum tedy nejspis zapsat nejde
            for c in body["cids"]:
                if body.get("taken_at"):
                    self.add("Content", [{"id": c, "taken_at": body["taken_at"], "tzo": None, "taken": time.strftime(
                        "%Y-%m-%d %H:%M:%S", time.gmtime(body["taken_at"]))}])
                if body.get("location_id"):
                    self.add("Content", [{"id": c, "location_id": body["location_id"]}])
        elif (method, path) == ("DELETE", "content"):
            for c in body:
                self.add("Content", [{"id": c, "deleted_at": int(time.time())}])
        elif (method, path) == ("DELETE", "content/now"):       # maze hned a na kos se nepta
            self.add("Content", [{"id": c} for c in body], 20)
        elif (method, path) == ("POST", "content/recover"):
            for c in body:
                self.add("Content", [{"id": c, "deleted_at": None}])
        elif (method, path) == ("POST", "device/restart"):
            pass
        else:
            return 404
        return 200

    # ---- nahravani ----
    limit = 1 << 30     # vetsi soubor vcelku nevezme

    def store(self, name, raw, chunked, taken=0, tzo=0):
        """Ulozi soubor jako zarizeni; stejny otisk stejneho uzivatele je duplikat."""
        if name.rsplit(".", 1)[-1].lower() in self.unsupported:
            return 400, {"status": 6}
        video = name.lower().endswith((".mp4", ".mov"))
        value = hashlib.sha1("{}.{}".format(name.lower(), len(raw)).encode() if video and chunked else raw).hexdigest()
        if value in self.stored:
            return 409, {"status": 3, "contentId": self.stored[value]}
        cid = self.stored[value] = self.new_id()
        row = dict(filename=name, filesize=len(raw), checksum=value, type=2 if video else 1,
                   taken_at=taken, tzo=tzo, taken=time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(taken + 60 * tzo)) if taken else "")
        self.held[cid] = row, raw
        if not self.hold:
            self.release()
        return 200, {"status": 1, "contentId": cid}

    def release(self, drop=False):
        """Dokonci zpracovani: soubory se objevi v knihovne, nebo je zarizeni zahodi."""
        for cid, (row, raw) in list(self.held.items()):
            del self.held[cid]
            if drop:
                del self.stored[row["checksum"]]
                self.gone.add(cid)
            else:
                self.photo(cid, **row)
                self.files[cid] = raw

    def receive(self, path, headers, raw):
        form = {}
        mark = b"--" + headers["Content-Type"].split("boundary=")[1].encode()
        for part in raw.split(mark)[1:-1]:
            head, body = part[2:-2].split(b"\r\n\r\n", 1)
            form[re.search(rb'name="([^"]*)"', head)[1].decode()] = body
            m = re.search(rb'filename="([^"]*)"', head)
            if m:
                name = m[1].decode()
        mark = base64.b64decode(headers["Content-Fingerprint-Encoded"]).decode()
        size = int(mark.rsplit(".", 1)[1])
        if path == "content":
            if size > self.limit:
                return 413, {}
            assert int(form["filesize"]) == len(form["file"]) == size
            return self.store(name, form["file"], False, int(form["taken_at"]), int(form["tzo"]))
        have = self.parts.setdefault(mark, b"")
        assert int(headers["Content-Offset"]) == len(have)
        if self.chunk_fail:
            self.chunk_fail -= 1
            return 502, {}
        have = self.parts[mark] = have + form["file"]
        if len(have) < size:
            return 200, {"status": 2, "nextOffset": len(have)}
        return self.store(name, self.parts.pop(mark), True)

    def serve(self, port=0):
        fake = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def reply(self, code, body, ctype="application/json", extra=()):
                if not isinstance(body, bytes):
                    body = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                for k, v in extra:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                path = self.path.split("/v2/", 1)[1]
                if fake.fail_next:
                    fake.fail_next -= 1
                    return self.reply(502, b"", "text/html")
                if path == "events":
                    fake.drawn()
                    return self.reply(200, {"apiSpec": 12, "events": [], "lastTransactionId": len(fake.log)})
                if path.startswith("transactions?since="):
                    n = max(1, int(path.split("=")[1]))
                    return self.reply(200, fake.log[n - 1:n + 999], "text/html")
                if path == "content/upload-status":
                    mark = base64.b64decode(self.headers["Content-Fingerprint-Encoded"]).decode()
                    return self.reply(200, {"contentOffset": len(fake.parts.get(mark, b""))})
                if path == "device/version":
                    return self.reply(200, {"build": 6154, "version": "3.3.5"})
                if path == "settings":
                    return self.reply(200, {"deviceFirmware": {"build": 6154, "version": "3.3.5"},
                                            "networkInformation": {"ethernetConnected": True,
                                                                   "ethernetIp": "127.0.0.1"}})
                if path == "mss/volumes_content":
                    return self.reply(200, {"html": '<a class="row" href="#"><div class="icon ok">M.2</div><div class="type">Main</div>'
                                                    '<div class="title">Photos &amp; videos</div><div class="title">1.2 TB of 2 TB</div>'
                                                    '<div class="subtitle">Healthy</div></a>'})
                m = re.fullmatch(r"content/(\d+)\?size=(tn|fs|orig)(&format=jpeg)?", path)
                if m and int(m[1]) in fake.gone:
                    return self.reply(404, b"", "text/html")
                if m and int(m[1]) in fake.held:
                    return self.reply(400, {"message": "Please wait"})
                if m:
                    stored = fake.files.get(int(m[1])) if m[2] == "orig" else None
                    raw, extra = fake.picture(int(m[1]), m[2])
                    if stored is not None:
                        raw = stored
                    if m[2] == "orig" and not m[3]:
                        fake.reads.append(self.headers.get("Range"))
                    kind = "image/png" if raw.startswith(b"\x89PNG") else "video/mp4" if raw[4:8] == b"ftyp" else "image/jpeg"
                    r = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
                    if r:
                        a, b = int(r[1]), min(int(r[2] or len(raw)), len(raw) - 1)
                        return self.reply(206, raw[a:b + 1], kind,
                                          [("Content-Range", "bytes {}-{}/{}".format(a, b, len(raw))), ("Accept-Ranges", "bytes")])
                    return self.reply(200, raw, kind, extra)
                if path.startswith("person/"):
                    pid = int(re.search(r"\d+", path)[0])
                    return self.reply(200, png(fake.covers.get(pid, pid)), "image/png")
                self.reply(404, b"", "text/html")

            def mutate(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length)
                if len(raw) < length:
                    return      # spojeni preruseno uprostred odesilani
                path = self.path.split("/v2/", 1)[1]
                if path in ("content", "content/chunk") and self.command == "POST":
                    with fake.lock:
                        fake.calls.append(("UPLOAD", path, None))
                        code, out = fake.receive(path, self.headers, raw)
                    return self.reply(code, out)
                kind = self.headers.get("Content-Type", "")
                if kind.startswith("multipart/"):
                    body = email.message_from_bytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + raw)
                else:
                    body = json.loads(raw) if raw else None
                fake.calls.append((self.command, path, body))
                with fake.lock:
                    code = fake.write(self.command, path, body)
                code, out = code if isinstance(code, tuple) else (code, {})
                self.reply(code, out if code == 200 or out else {"ui": {"message": "Not changed"}})
            do_POST = do_PUT = do_DELETE = mutate

        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv


# vymyslena mista: (nazev, zeme, sirka, delka)
PLACES = [("Olomouc", "Czechia", 49.594, 17.251), ("Praha", "Czechia", 50.087, 14.421),
          ("Brno", "Czechia", 49.195, 16.607), ("Rovinj", "Croatia", 45.081, 13.640),
          ("Hallstatt", "Austria", 47.562, 13.649), ("Zakopane", "Poland", 49.299, 19.949)]
PEOPLE = ["Alena", "Bořek", "Cyril", "Dana", "Emil"]


def demo(count):
    """Velka vymyslena knihovna pro zkouseni rychlosti UI."""
    f, rows, start = FakeMonument(), [], 1009836000
    countries = sorted({p[1] for p in PLACES})
    f.add("Translation", [{"id": i + 1, "type": 4, "record_id": i + 1, "language": "en", "string": c}
                          for i, c in enumerate(countries)] +
          [{"id": 50 + i, "type": 1, "record_id": i + 1, "language": "en", "string": p[0]} for i, p in enumerate(PLACES)])
    f.add("Location", [{"id": i + 1, "city_id": i + 1, "country_id": countries.index(p[1]) + 1}
                       for i, p in enumerate(PLACES)])
    f.add("Camera", [{"id": 1, "display_name": "Pixel 8"}, {"id": 2, "display_name": "Canon EOS 80D"}])
    f.add("Tag", [{"id": i + 1, "name": n} for i, n in enumerate(("dog", "beach", "mountain", "bike", "bicycle", "cake"))])
    tags = []
    for i in range(1, count + 1):
        at = start + int(i * (780000000 / count)) // 7200 * 7200 + i % 600
        t = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(at))
        week = at // 604800
        place = 0 if week % 9 else 1 + week // 9 % (len(PLACES) - 1)
        row = {"id": i, "type": 2 if i % 17 == 0 else 1, "status": 7, "user_id": OTHER if i % 3 == 0 else ME,
               "taken": t, "taken_at": at, "filename": "IMG_{}.jpg".format(i), "duration": 75.4 if i % 17 == 0
               else None, "checksum": "c{}".format(i - (i % 10 == 0)), "deleted_at": 5 if i % 50 == 0 else None,
               "camera_id": 1 + (i % 4 == 0), "width": 64, "height": 64, "stored_at": at, "filesize": len(png(i))}
        if i % 5 < 3:
            row.update(geo_lat=PLACES[place][2] + (i * 37 % 100 - 50) / 2500,
                       geo_lon=PLACES[place][3] + (i * 53 % 100 - 50) / 2000)
            if i % 5 < 2:
                row["location_id"] = place + 1
        rows.append(row)
        if i % 4 == 0:
            tags.append({"id": i, "content_id": i, "tag_id": 1 + i // 4 % 6})
        if i % 200 == 0:
            f.add("Content", rows)
            rows = []
    f.add("Content", rows)
    f.add("TagContent", tags)
    for i, cid in enumerate((7, 8, 9)):
        f.photo(count + 1 + i, filename="bez data {}.jpg".format(cid))
    for n in range(30):
        f.person(n + 1, PEOPLE[n] if n < len(PEOPLE) else "")
    fid = 0
    for n in range(30):
        for k in range(4 if n < 5 else 3):
            fid += 1
            guess = n >= len(PEOPLE) or (n == 0 and k == 3)
            f.face(fid, range(1 + n + k, count, count // 30 + n // 3), n + 1, 0 if guess else 1)
    f.face(999, [5, 6])
    for name, a in (("Beskydy", 100), ("Vánoce", 400), ("Kola", 900)):
        f.write("POST", "album", {"name": name, "cids": list(range(a, a + 45))})
    f.write("POST", "album", {"name": "Hory", "cids": list(range(600, 630))})
    f.write("DELETE", "album/{}".format(next(t["rows"][0]["id"] for t in reversed(f.log) if t["table"] == "Album")), None)
    return f


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import tempfile
    import monument_studio as ms
    port = demo(int(sys.argv[1]) if len(sys.argv) > 1 else 3000).serve().server_address[1]
    tmp = tempfile.mkdtemp()
    ms.CACHE_DIR, ms.THUMB_DIR, ms.TILE_DIR = tmp, os.path.join(tmp, "thumbs"), os.path.join(tmp, "tiles")
    ms.people_marks.FILE = os.path.join(tmp, "marks.json")
    ms.people_hidden.FILE = os.path.join(tmp, "hidden.json")
    ms.people_births.FILE = os.path.join(tmp, "births.json")
    ms.find_people.FILE = os.path.join(tmp, "nicks.json")
    ms.phone_link.FILE, ms.phone_link.CERT = os.path.join(tmp, "phones.json"), os.path.join(tmp, "phone_link.pem")
    ms.web_access.FILE = os.path.join(tmp, "web_access.json")
    ms.best_year.FILE = os.path.join(tmp, "best.json")
    ms.smart_albums.FILE = os.path.join(tmp, "smart.json")
    ms.watchdog.FILE = os.path.join(tmp, "guard.json")
    ms.BACKUP_FILE, ms.COVERS_FILE = os.path.join(tmp, "backup.json"), os.path.join(tmp, "covers.json")
    ms.CATALOG_FILE, ms.CONFIG_FILE = os.path.join(tmp, "catalog.json"), os.path.join(tmp, "config.json")
    ms.CONFIG.update(host="demo", clid="1", auth="x")
    ms.dev_url = lambda p: "http://127.0.0.1:{}/v2/{}".format(port, p.lstrip("/").split("v2/", 1)[-1])
    ms.webbrowser.open = lambda *_: None
    ms.main()
