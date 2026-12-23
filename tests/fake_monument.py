"""Falesne zarizeni pro testy: drzi log transakci a umi stejne zapisy jako Monument.

Tvary odpovedi jsou opsane ze skutecneho zarizeni (firmware 3.3.5).
Samostatne spusteni pro rucni zkouseni UI:  python tests/fake_monument.py [pocet_fotek]
"""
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


class FakeMonument:
    def __init__(self):
        self.log, self.calls, self.fail_next = [], [], 0
        self.lock = threading.RLock()
        self.next_id = 1000000
        self.links = {}     # (album, content) -> id vazby
        self.faves = {}
        self.add("User", [{"id": ME, "name": "Alfa"}, {"id": OTHER, "name": "Beta"}])
        self.add("Client", [{"id": 1, "user_id": ME, "type": 1}])

    def add(self, table, rows, kind=10):
        with self.lock:
            self.log.append({"tid": len(self.log) + 1, "type": kind, "table": table, "rows": rows})

    def new_id(self):
        self.next_id += 1
        return self.next_id

    def photo(self, cid, taken="", **kw):
        at = int(time.mktime(time.strptime(taken, "%Y-%m-%d %H:%M:%S"))) if taken else 0
        row = {"id": cid, "type": 1, "status": 7, "user_id": ME, "taken": taken, "taken_at": at,
               "filename": "p{}.jpg".format(cid), "filesize": len(png(cid)), "checksum": "c{}".format(cid),
               "deleted_at": None, "width": 64, "height": 64}
        row.update(kw)
        self.add("Content", [row])

    def link(self, album, cids):
        for c in cids:
            if (album, c) not in self.links:
                self.links[album, c] = self.new_id()
                self.add("AlbumContent", [{"id": self.links[album, c], "album_id": album, "content_id": c,
                                           "added_by": ME}])

    def write(self, method, path, body):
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
        elif (method, path) == ("DELETE", "content"):
            for c in body:
                self.add("Content", [{"id": c, "deleted_at": int(time.time())}])
        elif (method, path) == ("POST", "content/recover"):
            for c in body:
                self.add("Content", [{"id": c, "deleted_at": None}])
        else:
            return 404
        return 200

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
                    return self.reply(200, {"apiSpec": 12, "events": [], "lastTransactionId": len(fake.log)})
                if path.startswith("transactions?since="):
                    n = max(1, int(path.split("=")[1]))
                    return self.reply(200, fake.log[n - 1:n + 999], "text/html")
                if path == "device/version":
                    return self.reply(200, {"build": 6154, "version": "3.3.5"})
                if path == "settings":
                    return self.reply(200, {"deviceFirmware": {"build": 6154, "version": "3.3.5"},
                                            "networkInformation": {"ethernetConnected": True,
                                                                   "ethernetIp": "127.0.0.1"}})
                m = re.fullmatch(r"content/(\d+)\?size=(tn|fs|orig)(&format=jpeg)?", path)
                if m or path.startswith("person/"):
                    return self.reply(200, png(int(re.search(r"\d+", path)[0])), "image/png")
                self.reply(404, b"", "text/html")

            def mutate(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body, path = json.loads(raw) if raw else None, self.path.split("/v2/", 1)[1]
                fake.calls.append((self.command, path, body))
                with fake.lock:
                    code = fake.write(self.command, path, body)
                self.reply(code, {} if code == 200 else {"ui": {"message": "Not changed"}})
            do_POST = do_PUT = do_DELETE = mutate

        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv


def demo(count):
    """Velka vymyslena knihovna pro zkouseni rychlosti UI."""
    f, rows, start = FakeMonument(), [], 1009836000
    for i in range(1, count + 1):
        at = start + int(i * (780000000 / count)) // 7200 * 7200 + i % 600
        t = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(at))
        rows.append({"id": i, "type": 2 if i % 17 == 0 else 1, "status": 7, "user_id": OTHER if i % 3 == 0 else ME,
                     "taken": t, "taken_at": at, "filename": "IMG_{}.jpg".format(i), "duration": 75.4 if i % 17 == 0
                     else None, "checksum": "c{}".format(i - (i % 10 == 0)), "deleted_at": 5 if i % 50 == 0 else None})
        if i % 200 == 0:
            f.add("Content", rows)
            rows = []
    f.add("Content", rows)
    for i, cid in enumerate((7, 8, 9)):
        f.photo(count + 1 + i, filename="bez data {}.jpg".format(cid))
    f.add("Person", [{"id": 1, "name": "Jana"}, {"id": 2, "name": None}])
    f.add("FaceContent", [{"id": i, "content_id": i * 11, "person_id": 1 + i % 2} for i in range(1, 60)])
    for name, a in (("Beskydy", 100), ("Vánoce", 4000), ("Kola", 900)):
        f.write("POST", "album", {"name": name, "cids": list(range(a, a + 45))})
    return f


if __name__ == "__main__":
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    import tempfile
    import monument_studio as ms
    port = demo(int(sys.argv[1]) if len(sys.argv) > 1 else 3000).serve().server_address[1]
    tmp = tempfile.mkdtemp()
    ms.CACHE_DIR, ms.THUMB_DIR = tmp, os.path.join(tmp, "thumbs")
    ms.CATALOG_FILE, ms.CONFIG_FILE = os.path.join(tmp, "catalog.json"), os.path.join(tmp, "config.json")
    ms.CONFIG.update(host="demo", clid="1", auth="x")
    ms.dev_url = lambda p: "http://127.0.0.1:{}/v2/{}".format(port, p.lstrip("/").split("v2/", 1)[-1])
    ms.webbrowser.open = lambda *_: None
    ms.main()
