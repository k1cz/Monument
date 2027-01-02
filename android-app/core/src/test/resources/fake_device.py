"""Runs the fake device of Monument Studio and takes commands from the Kotlin tests on stdin, one JSON list per line."""
import json
import math
import os
import ssl
import struct
import subprocess
import sys
import tempfile
import time
import zlib

sys.path.insert(0, os.path.join(sys.argv[1], "tests"))
import fake_monument  # noqa: E402
from fake_monument import PLACES, FakeMonument, demo  # noqa: E402

SHAPES = ((128, 96), (96, 128), (128, 72), (128, 96), (96, 96))

marked = {}     # photos with a bright box where a face is, in ten-thousandths
alike = {}      # photos of one moment: which one they look like and how much the camera moved


def scenery(cid, size="tn"):
    """A made-up landscape, so that the screens look like with real photos."""
    cid, moved = alike.get(cid, (cid, 0))
    w, h = SHAPES[cid % len(SHAPES)]
    sky, low, hill = ([(cid * k + n) % 156 + 80 for k in (31, 57, 83)] for n in (0, 40, 90))
    ridge = [h * (0.55 + 0.12 * math.sin(x / 17 + cid) + 0.06 * math.sin(x / 5 + cid * 3)) for x in range(moved, w + moved)]
    sun = (cid * 29 % w - moved, h * 0.25, 7 + cid % 5)
    left, top, width, height = marked.get(cid, (0, 0, 0, 0))
    raw = bytearray()
    for y in range(h):
        raw.append(0)
        for x in range(w):
            if left <= (x + .5) / w * 1e4 < left + width and top <= (y + .5) / h * 1e4 < top + height:
                raw += b"\xff\0\xff"
            elif y > ridge[x]:
                raw += bytes(int(c * (0.7 - 0.45 * (y - ridge[x]) / h)) for c in hill)
            elif math.hypot(x - sun[0], y - sun[1]) < sun[2]:
                raw += b"\xff\xf2\xc8"
            else:
                raw += bytes(int(a + (b - a) * y / h) for a, b in zip(sky, low))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(bytes(raw))) + chunk(b"IEND", b""))


if len(sys.argv) > 3:
    fake_monument.image = scenery
    fake = demo(int(sys.argv[3]))
    for t in fake.log:
        if t["table"] == "Content":
            for row in t["rows"]:
                row["width"], row["height"] = SHAPES[row["id"] % len(SHAPES)]
                if row.get("taken_at"):     # a few trips with many photos and single ones in between
                    back = int(sys.argv[3]) - row["id"]
                    day = back // 25 * 9 + (0 if back % 25 < 14 else back % 25 - 12)
                    row["taken_at"] = 1790000000 - day * 86400 - back % 25 * 300
                    row["taken"] = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(row["taken_at"]))
                    if back % 25 < 14:          # taken together, so at one place
                        place = 0 if back // 25 % 3 else 1 + back // 75 % 5
                        row.update(location_id=place + 1, geo_lat=PLACES[place][2] + back % 7 / 900, geo_lon=PLACES[place][3] + back % 5 / 900)
else:
    fake = FakeMonument()


def write_person(method, path, body, write=fake.write_person):
    """The real device takes no name that somebody has, not even from the person who has it."""
    if isinstance(body, dict) and body.get("name") in [p["name"] for p in fake.persons.values()]:
        return 400
    return write(method, path, body)


fake.write_person = write_person
spoiled = set()     # edited and then dated: the real device hands out the edited copy in place of the original


def write(method, path, body, write=fake.write):
    if (method, path) == ("PUT", "content") and body.get("taken_at"):
        spoiled.update(c for c in body["cids"] if c in fake.edits)
    return write(method, path, body)


def picture(cid, size, picture=fake.picture):
    out, headers = picture(cid, size)
    return (fake.edits[cid][0] if size == "orig" and cid in spoiled and cid in fake.edits else out), headers


fake.write, fake.picture = write, picture
fake.drops_parts = False    # like the real device in December 2026: what came in parts is thrown away later


def photo(cid, taken="", photo=fake.photo, **kw):
    """A video sent in one piece is a video too."""
    if str(kw.get("filename")).lower().endswith(".mp4"):
        kw["type"] = 2
    if "raw_hex" in kw:         # its real content, when that will be compared
        fake.files[cid] = bytes.fromhex(kw.pop("raw_hex"))
    photo(cid, taken, **kw)


def store(name, raw, chunked, *rest, store=fake.store):
    if not (chunked and fake.drops_parts):
        return store(name, raw, chunked, *rest)
    hold, fake.hold = fake.hold, True
    try:
        return store(name, raw, chunked, *rest)
    finally:
        fake.hold = hold
        fake.release(True)


fake.no_volume = False
fake.refuse = False
fake.most = 1 << 40        # what does not fit in one piece is refused


def receive(path, headers, raw, receive=fake.receive):
    if path == "content" and len(raw) > fake.most:
        return 413, {}
    if path == "content" and fake.refuse:
        return 400, {"message": "No"}
    if path == "content" and fake.no_volume:        # as the real device said on 2027-01-01, its status is a guess
        return 400, {"message": "No volume available for storage"}
    if path == "content" and fake.chunk_fail:
        fake.chunk_fail -= 1
        return 502, {}
    return receive(path, headers, raw)


fake.photo, fake.store, fake.receive = photo, store, receive
fake.slow, fake.lag, fake.write_fails = 0, 0, False       # how many seconds a change takes, and whether it ends with an error
server = fake.serve()


class Trickle:
    """Reads what is being sent slowly, like over a weak Wi-Fi."""

    def __init__(self, source):
        self.source = source

    def read(self, size):
        out = bytearray()
        while len(out) < size:
            time.sleep(fake.slow)
            out += self.source.read(min(1 << 20, size - len(out)))
        return bytes(out)

    def __getattr__(self, name):
        return getattr(self.source, name)


class Slow(server.RequestHandlerClass):
    def do_POST(self):
        if fake.slow:
            self.rfile = Trickle(self.rfile)
        super().do_POST()

    def do_PUT(self):
        time.sleep(fake.lag)
        if fake.write_fails:
            return self.reply(502, b"", "text/html")
        super().do_PUT()


server.RequestHandlerClass = Slow
if "tls" in sys.argv[2:3]:      # a certificate signed by itself, like on the real device
    with tempfile.TemporaryDirectory() as d:
        key, cert = os.path.join(d, "key.pem"), os.path.join(d, "cert.pem")
        subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-subj", "/CN=fake", "-keyout", key,
                        "-out", cert], check=True, stderr=subprocess.DEVNULL)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
print(server.server_address[1], flush=True)
for line in sys.stdin:
    name, args, kw = json.loads(line)
    if name == "set":
        for k, v in kw.items():
            setattr(fake, k, v)
        out = None
    elif name == "jpegs":       # originals that look like JPEG files
        fake_monument.image = lambda cid, size="tn": b"\xff\xd8" + "{} {}".format(cid, size).encode()
        out = None
    elif name == "mark":
        marked[args[0]] = args[1:]
        out = None
    elif name == "alike":
        alike[args[0]] = args[1:]
        out = None
    elif name == "crop":        # edited in the device's own app
        fake.edits[args[0]] = b"\xff\xd8cropped", b'{"operations": [{"type": "transform", "options": {}}]}'
        out = None
    elif name == "turned":      # turned and drawn already
        edits = {"operations": [{"type": "orientation", "options": {"rotation": args[1], "flipHorizontally": False, "flipVertically": False}}]}
        fake.edits[args[0]] = scenery(args[0]) if len(sys.argv) > 3 else b"\xff\xd8turned", json.dumps(edits).encode()
        fake.add("Content", [{"id": args[0], "edited": True}])
        out = None
    elif name == "place":       # where in the photo a face is
        for k in [k for k, r in fake.facecontent.items() if r["face_id"] == args[0]]:
            fake.put("FaceContent", fake.facecontent, k, **dict(zip(("posx", "posy", "width", "height"), args[1:])))
        out = None
    elif name == "moved":       # the device has looked for faces again
        for k, r in list(fake.facecontent.items()):
            if r["content_id"] == args[0]:
                x, y, w, h = (r[c] for c in ("posx", "posy", "width", "height"))
                x, y, w, h = {90: (10000 - y - h, x, h, w), 180: (10000 - x - w, 10000 - y - h, w, h), 270: (y, 10000 - x - w, h, w)}[args[1]]
                fake.put("FaceContent", fake.facecontent, k, posx=x, posy=y, width=w, height=h)
        out = None
    elif name == "rotation":    # how the photo is turned on the device
        out = json.loads(fake.edits[args[0]][1])["operations"][0]["options"]["rotation"] if args[0] in fake.edits else 0
    elif name == "spoiled":
        out = len(spoiled)
    elif name == "spoil":
        spoiled.add(args[0])
        out = None
    elif name == "uploads":
        out = sum(c[0] == "UPLOAD" for c in fake.calls)
    elif name == "reset":       # factory reset: empty library, numbering from the start
        first = fake.log[:2]
        fake.log.clear()
        fake.log.extend(first)
        fake.stored.clear()
        fake.files.clear()
        out = None
    elif name == "file":        # what the device really holds
        out = fake.files[args[0]].hex()
    elif name == "hold_file":  # what the device gives as the original
        fake.files[args[0]] = bytes.fromhex(args[1])
        out = None
    elif name == "reads":       # how many pieces of originals were read
        out = len(fake.reads)
    elif name == "calls":
        out = len(fake.calls)
    elif name == "damage":      # the device kept something else than it was sent
        fake.files[args[0]] = b"\0" * len(fake.files[args[0]])
        out = None
    else:
        out = getattr(fake, name)(*args, **kw)
    print(json.dumps(out if isinstance(out, (int, str, type(None))) else None), flush=True)
