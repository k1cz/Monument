# -*- coding: utf-8 -*-
"""
Pohyblive fotky: kde v souboru fotky lezi kratke video. Jen format, nic nestahuje ani neuklada.

  Samsung   na konci JPEG i HEIC je seznam zaznamu SEFH...SEFT (v HEIC v krabici sefd). Zaznam MotionPhoto_Data je bud cele
            video, nebo 12 bajtu "mpv2" + misto od zacatku souboru + delka. Overeno na fotkach ze S24 a S25 Ultra.
  Google    popis v XMP na zacatku JPEG, video konci s koncem souboru; Samsung ho v JPEG pise taky
  HEIC      video lezi v krabici mpvd

Mista v seznamu SEF i delky v XMP se pocitaji od konce, takze prepsani hlavicky jim neuskodi. Jedine "mpv2" je od zacatku.
read(od, kolik) vraci kousek souboru; staci jich par, cely soubor se cist nemusi.
"""
import re, struct

import video_tracks

TAIL = 65536                    # seznam SEF je vzdy na uplnem konci
HEAD = 131072                   # XMP lezi za EXIF, ktery ma nejvys 64 kB
DATA, AUTOPLAY = 0x0a30, 0x0a33         # cele video; kratky vyrez, ktery telefon prehrava sam
SHORTEST = 1024                 # kratsi zaznam video neni, jen odkaz na nej
_XMP = b"http://ns.adobe.com/xap/1.0/"


def reader(raw):
    return lambda at, size: raw[at:at + size]


def records(size, read, tail, kinds=(DATA, AUTOPLAY)):
    """[(druh, zacatek dat, delka dat)] ze seznamu na konci souboru, nebo None, kdyz tam zadny neni."""
    if tail[-4:] != b"SEFT" or len(tail) < 20:
        return None
    length = struct.unpack_from("<I", tail, len(tail) - 8)[0]
    top = len(tail) - 8 - length            # kde v tail zacina SEFH
    if top < 0 or length < 12 or tail[top:top + 4] != b"SEFH":
        return None
    count, first, out = struct.unpack_from("<I", tail, top + 8)[0], size - len(tail), []
    if 12 + 12 * count > length:
        return None
    for n in range(count):
        kind, back, long = struct.unpack_from("<2xHII", tail, top + 12 + 12 * n)
        if kind not in kinds:
            continue
        at = first + top - back
        if not 0 <= at <= size - 8 or long > back:
            continue
        head = tail[at - first:at - first + 8] if at >= first else read(at, 8)
        skip = 8 + struct.unpack_from("<I", head, 4)[0] if len(head) == 8 else long
        if skip < long:
            out.append((kind, at + skip, long - skip))
    return out


def _is_video(read, at):
    return read(at, 12)[4:8] == b"ftyp"


def _xmp(size, read):
    """(zacatek, delka) videa podle popisu Googlu, nebo None."""
    head = read(0, min(size, HEAD))
    at = head.find(_XMP)
    if at < 4:
        return None
    text = head[at:at - 2 + struct.unpack_from(">H", head, at - 2)[0]].decode("utf-8", "replace")

    def value(name, where):
        m = re.search(r"\b{}\s*(?:=\s*[\"']|>)\s*([^\"'<]*)".format(name), where)
        return m[1].strip() if m else ""

    def number(name, where):
        return int(value(name, where)) if value(name, where).isdecimal() else 0
    if value("GCamera:MotionPhoto", text) == "1":
        # polozky lezi za sebou az do konce souboru, vypln (Padding) je vzdy za svou polozkou
        left, found = 0, None
        for item in reversed(re.split(r"<rdf:li\b", text)[1:]):
            left += number("Item:Length", item) + number("Item:Padding", item)
            if value("Item:Semantic", item) == "MotionPhoto":
                found = left, number("Item:Length", item)
                break
        if found and 0 < found[1] <= found[0] < size:
            return size - found[0], found[1]
    left = number("GCamera:MicroVideoOffset", text)         # starsi zapis
    return (size - left, left) if value("GCamera:MicroVideo", text) == "1" and 0 < left < size else None


def _mpvd(size, read):
    """(zacatek, delka) obsahu krabice mpvd v HEIC, nebo None."""
    at = 0
    for _ in range(16):
        head = read(at, 16) if at + 16 <= size else b""
        if len(head) < 16:
            return None
        long, kind = struct.unpack_from(">I4s", head)
        skip = 8
        if long == 1:
            long, skip = struct.unpack_from(">Q", head, 8)[0], 16
        elif long == 0:
            long = size - at
        if kind == b"mpvd" and long > skip:
            return at + skip, min(long, size - at) - skip
        if long < 8:
            return None
        at += long
    return None


def find(size, read):
    """(zacatek, delka) videa ve fotce, nebo None, kdyz fotka pohybliva neni."""
    if size < 64:
        return None
    tail = read(max(0, size - TAIL), min(size, TAIL))
    sef = records(size, read, tail)
    for kind, at, long in sef or ():
        if kind != DATA:
            continue
        if long >= SHORTEST:
            if _is_video(read, at):
                return at, long
            continue
        link = tail[at - size + len(tail):][:long] if at >= size - len(tail) else read(at, long)
        if long == 12 and link[:4] == b"mpv2":
            at, long = struct.unpack(">II", link[4:])
            if at + long <= size and _is_video(read, at):
                return at, long
    # bezny JPEG konci znackou FFD9, za ni uz nic neni a hlavicka se cist nemusi
    if tail.rstrip(b"\0")[-2:] == b"\xff\xd9" and sef is None:
        return None
    start = read(0, 12)
    place = _xmp(size, read) if start[:2] == b"\xff\xd8" else _mpvd(size, read) if start[4:8] == b"ftyp" else None
    return place if place and _is_video(read, place[0]) else None


# ======================= prepsana hlavicka fotky =======================
def _links(raw):
    """Mista osmi bajtu (zacatek, delka videa) za znackou mpv2."""
    return [at + 4 for kind, at, long in records(len(raw), reader(raw), raw[-TAIL:]) or () if kind == DATA and long == 12 and
            raw[at:at + 4] == b"mpv2"]


def _videos(raw):
    """[(zacatek, delka)] vsech videi v souboru, tedy i kratkeho vyrezu."""
    out = [(at, long) for kind, at, long in records(len(raw), reader(raw), raw[-TAIL:]) or () if long >= SHORTEST and raw[at + 4:at + 8] == b"ftyp"]
    main = find(len(raw), reader(raw))
    return out + [main] if main and main not in out else out


def _pictures(raw, at, size):
    """[(misto matice natoceni, (sirka, vyska))] obrazovych stop videa."""
    video, out = raw[at:at + size], []

    def walk(a, b, path):
        try:
            for kind, x, y in video_tracks.boxes(video, a, b):
                if path + (kind,) in ((b"moov",), (b"moov", b"trak")):
                    walk(x, y, path + (kind,))
                elif path == (b"moov", b"trak") and kind == b"tkhd":
                    m = x + (52 if video[x] == 1 else 40)
                    if m + 44 <= y:
                        w, h = struct.unpack_from(">II", video, m + 36)
                        if w and h:         # zvuk a udaje ze senzoru rozmer nemaji
                            out.append((at + m, (w, h)))
        except video_tracks.TrackError:     # za videem muze byt seznam SEF, to uz krabice neni
            pass
    walk(0, len(video), ())
    return out


def moved(raw, by, turn=0):
    """Opravi soubor, kteremu se hlavicka prodlouzila o by bajtu, aby video slo dal najit, a otoci ho stejne jako fotku.

    Delka souboru se nemeni. Obraz ani zvuk videa se neprekoduji, prepise se jen matice natoceni v jeho hlavicce.
    """
    out = bytearray(raw)
    for at in _links(raw):
        start, size = struct.unpack_from(">II", raw, at)
        if raw[start + by + 4:start + by + 8] == b"ftyp":
            struct.pack_into(">II", out, at, start + by, size)
    if turn % 360:
        for at, size in _videos(bytes(out)):
            for m, (w, h) in _pictures(raw, at, size):
                a, b, u, c, d, v, _, _, one = struct.unpack_from(">9i", raw, m)
                for _ in range(turn // 90 % 4):         # o 90 po smeru hodin: bod (x, y) prejde na (-y, x)
                    a, b, c, d = -b, a, -d, c
                # posun, aby otoceny obraz zacinal v nule
                x, y = (-(min(0, p * w >> 16) + min(0, q * h >> 16)) for p, q in ((a, c), (b, d)))
                struct.pack_into(">9i", out, m, a, b, u, c, d, v, x, y, one)
    return bytes(out)


def bare(raw):
    """Soubor s vynulovanymi misty, ktera smi moved() zmenit; podle nej se pozna, ze ostatni zustalo."""
    out = bytearray(raw)
    for at in _links(raw):
        out[at:at + 8] = bytes(8)
    for at, size in _videos(raw):
        for m, _ in _pictures(raw, at, size):
            out[m:m + 36] = bytes(36)
    return bytes(out)


def video(raw):
    """Video z fotky, nebo None."""
    place = find(len(raw), reader(raw))
    return raw[place[0]:place[0] + place[1]] if place else None


def angle(raw):
    """O kolik stupnu po smeru hodin prehravac video otaci."""
    for m, _ in _pictures(raw, 0, len(raw)):
        a, b = struct.unpack_from(">2i", raw, m)
        return 0 if a > 0 else 90 if b > 0 else 180 if a < 0 else 270
    return 0


def photo_angle(head):
    """O kolik stupnu po smeru hodin se podle EXIF otaci fotka JPEG; staci zacatek souboru."""
    at = head.find(b"Exif\0\0")
    tiff = head[at + 6:]
    order = {b"II*\0": "<", b"MM\0*": ">"}.get(tiff[:4])
    if at < 0 or not order:
        return 0
    try:
        first = struct.unpack_from(order + "I", tiff, 4)[0]
        for n in range(struct.unpack_from(order + "H", tiff, first)[0]):
            tag, _, _, value = struct.unpack_from(order + "HHIH", tiff, first + 2 + 12 * n)
            if tag == 0x0112:
                return {3: 180, 4: 180, 5: 90, 6: 90, 7: 270, 8: 270}.get(value, 0)
    except struct.error:
        pass
    return 0
