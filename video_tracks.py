# -*- coding: utf-8 -*-
"""
Prenese do zmenseneho videa to, co prevod neumi: stopy se senzory a GPS (GoPro, DJI), titulky a udaje kamery.

ffmpeg umi zapsat jen nektere takove stopy. Tady se proto kopiruji primo casti souboru MP4/MOV: popis stopy zustane,
jak ho zapsala kamera, a data bajt po bajtu; meni se jen cisla stop a mista, kde data v souboru lezi. Originalu se nic nestane.
"""
import hashlib, struct

HERE = {b"moov", b"trak", b"mdia", b"minf", b"stbl", b"edts"}       # krabice, ve kterych jsou jen dalsi krabice
# casova znacka se hlida zvlast; fdsc je zachranny popis puvodniho kodovani GoPro, k novemu videu nepatri
USELESS = {b"fdsc"}
LIMIT = 512 << 20       # vetsi moov uz neni rozumny soubor


class TrackError(Exception):
    pass


def boxes(buf, at=0, end=None):
    """(druh, zacatek obsahu, konec) pro krabice za sebou."""
    end = len(buf) if end is None else end
    while at + 8 <= end:
        size, kind = struct.unpack_from(">I4s", buf, at)
        head = 8
        if size == 1:
            size, head = struct.unpack_from(">Q", buf, at + 8)[0], 16
        elif size == 0:
            if kind == b"\0\0\0\0":
                return                  # QuickTime konci udta nulou
            size = end - at
        if size < head or at + size > end:
            raise TrackError("damaged box {!r}".format(kind))
        yield kind, at + head, at + size
        at += size


def box(kind, body):
    if len(body) + 8 >= 1 << 32:
        raise TrackError("box too large")
    return struct.pack(">I4s", len(body) + 8, kind) + body


def child(buf, *path):
    """Obsah vnorene krabice, nebo None."""
    for kind in path:
        buf = next((buf[a:b] for k, a, b in boxes(buf) if k == kind), None)
        if buf is None:
            return None
    return buf


def rebuild(buf, change):
    """Prepise obsah krabice; change(druh, obsah) vrati novy obsah, None = vynechat."""
    out = b""
    for kind, a, b in boxes(buf):
        body = rebuild(buf[a:b], change) if kind in HERE else change(kind, buf[a:b])
        if body is not None:
            out += box(kind, body)
    return out


def find_moov(f):
    """(zacatek krabice, zacatek obsahu, konec) krabice moov v souboru."""
    end, at = f.seek(0, 2), 0
    while at + 8 <= end:
        f.seek(at)
        size, kind = struct.unpack(">I4s", f.read(8))
        head = 8
        if size == 1:
            size, head = struct.unpack(">Q", f.read(8))[0], 16
        size = size or end - at
        if size < head or at + size > end:
            break
        if kind == b"moov":
            if size > LIMIT:
                break
            return at, at + head, at + size
        at += size
    raise TrackError("no moov")


def read_moov(f):
    _, a, b = find_moov(f)
    f.seek(a)
    return f.read(b - a)


class Track:
    def __init__(self, raw):
        self.raw = raw
        tkhd, self.kind = child(raw, b"tkhd"), (child(raw, b"mdia", b"hdlr") or b"")[8:12]
        self.stbl = child(raw, b"mdia", b"minf", b"stbl")
        if not tkhd or self.stbl is None:
            raise TrackError("incomplete track")
        self.id = struct.unpack_from(">I", tkhd, 20 if tkhd[0] else 12)[0]
        self.format = (child(self.stbl, b"stsd") or b"")[12:16]

    def chunks(self):
        """[(misto v souboru, delka)] vsech dat stopy."""
        size, count = struct.unpack_from(">II", child(self.stbl, b"stsz") or b"\0" * 12, 4)
        sizes = [size] * count if size else struct.unpack_from(">{}I".format(count), child(self.stbl, b"stsz") or b"", 12) if count else ()
        wide = child(self.stbl, b"co64")
        table = wide if wide is not None else child(self.stbl, b"stco")
        if table is None or child(self.stbl, b"stsz") is None:
            raise TrackError("unsupported sample table")
        n = struct.unpack_from(">I", table, 4)[0]
        places = struct.unpack_from(">{}{}".format(n, "Q" if wide is not None else "I"), table, 8)
        stsc = child(self.stbl, b"stsc") or b"\0" * 8
        runs = [struct.unpack_from(">III", stsc, 8 + 12 * i)[:2] for i in range(struct.unpack_from(">I", stsc, 4)[0])]
        out, at, run = [], 0, -1
        for i, place in enumerate(places, 1):
            while run + 1 < len(runs) and runs[run + 1][0] <= i:
                run += 1
            if run < 0:
                raise TrackError("unsupported sample table")
            part = sizes[at:at + runs[run][1]]
            at += len(part)
            out.append((place, sum(part)))
        if at != len(sizes):
            raise TrackError("unsupported sample table")
        return out


def tracks(moov):
    return [Track(moov[a:b]) for kind, a, b in boxes(moov) if kind == b"trak"]


def copied(f, chunks, write):
    for place, size in chunks:
        f.seek(place)
        while size:
            part = f.read(min(size, 1 << 20))
            if not part:
                raise TrackError("track data missing")
            write(part)
            size -= len(part)


def digest(f, track):
    h = hashlib.sha1()
    copied(f, track.chunks(), h.update)
    return h.digest()


def tail(src, out):
    """Prida na konec out krabici sefd, do ktere si telefon Samsung pise, jak video vzniklo (treba ze je v Logu).

    Mista v ni se pocitaji od konce, staci ji tedy zkopirovat; musi zustat uplne posledni.
    """
    with open(src, "rb") as f:
        end, at, raw = f.seek(0, 2), 0, b""
        while at + 8 <= end:
            f.seek(at)
            size, kind = struct.unpack(">I4s", f.read(8))
            if size == 1:
                size = struct.unpack(">Q", f.read(8).ljust(8, b"\0"))[0]
            size = size or end - at
            if size < 8 or at + size > end:
                break                   # za videem muze byt i neco, co krabice neni
            if kind == b"sefd" and at + size == end and size <= LIMIT:
                f.seek(at)
                raw = f.read(size)
            at += size
    if raw:
        with open(out, "ab") as f:
            f.write(raw)
    return len(raw)


def movie_scale(moov):
    mvhd = child(moov, b"mvhd")
    return struct.unpack_from(">I", mvhd, 20 if mvhd[0] else 12)[0]


def renumber(track, ids, scale, places):
    """Popis stopy pro novy soubor: jine cislo, odkazy na jine stopy, delky v jeho jednotkach a mista dat."""
    def change(kind, body):
        if kind == b"tkhd":
            at, fmt, dur = (20, ">Q", 28) if body[0] else (12, ">I", 20)
            body = bytearray(body)
            struct.pack_into(">I", body, at, ids[track.id])
            length = struct.unpack_from(fmt, body, dur)[0]
            if length != (1 << 8 * struct.calcsize(fmt)) - 1:       # same jednicky = neznama delka
                struct.pack_into(fmt, body, dur, round(length * scale))
            return bytes(body)
        if kind == b"elst":
            body, fmt = bytearray(body), ">Q" if body[0] else ">I"
            for i in range(struct.unpack_from(">I", body, 4)[0]):
                at = 8 + i * (20 if body[0] else 12)
                struct.pack_into(fmt, body, at, round(struct.unpack_from(fmt, body, at)[0] * scale))
            return bytes(body)
        if kind == b"tref":
            out = b""
            for k, a, b in boxes(body):
                refs = struct.unpack(">{}I".format((b - a) // 4), body[a:b])
                if all(r in ids for r in refs):
                    out += box(k, struct.pack(">{}I".format(len(refs)), *(ids[r] for r in refs)))
            return out or None
        return None if kind in (b"stco", b"co64") else body

    raw = rebuild(track.raw, change)
    table = box(b"co64", struct.pack(">II", 0, len(places)) + struct.pack(">{}Q".format(len(places)), *places))

    def add(buf, path):
        out = b""
        for kind, a, b in boxes(buf):
            body = buf[a:b]
            if path and kind == path[0]:
                body = add(body, path[1:]) if path[1:] else body + table
            out += box(kind, body)
        return out
    return add(raw, [b"mdia", b"minf", b"stbl"])


def carry(src, out):
    """Doplni do prevedeneho videa out stopy a udaje kamery ze souboru src. Vrati, kolik stop preneslo.

    Kdyz to nejde, vyhodi TrackError a out zustane, jak byl.
    """
    try:
        with open(src, "rb") as a, open(out, "r+b") as b:
            return _carry(a, b)
    except (struct.error, IndexError, MemoryError, ValueError, ZeroDivisionError) as e:
        raise TrackError("unexpected file structure: {}".format(e)) from e


def _carry(a, b):
    old, (start, body, end) = read_moov(a), find_moov(b)
    if end != b.seek(0, 2):
        raise TrackError("moov is not at the end")
    b.seek(start)
    before = b.read()
    new = before[body - start:]
    have, theirs = tracks(new), tracks(old)
    there = {(t.kind, t.format) for t in have}
    move = [t for t in theirs if t.kind not in (b"vide", b"soun") and t.format not in USELESS and (t.kind, t.format) not in there]
    if move and child(old, b"mvex") is not None:
        raise TrackError("fragmented file")
    ids, top = {}, max(t.id for t in have)
    for kind in (b"vide", b"soun"):
        ids.update(zip([t.id for t in theirs if t.kind == kind], [t.id for t in have if t.kind == kind]))
    for t in move:
        top += 1
        ids[t.id] = top
    scale, plan = movie_scale(new) / movie_scale(old), [(t, t.chunks()) for t in move]
    size = sum(n for _, chunks in plan for _, n in chunks)
    try:
        b.seek(start)
        b.truncate()
        at, traks = start, b""
        if size:
            b.write(struct.pack(">I4sQ", 1, b"mdat", size + 16))
            at += 16
        for t, chunks in plan:
            places = []
            for _, n in chunks:
                places.append(at)
                at += n
            copied(a, chunks, b.write)
            traks += box(b"trak", renumber(t, ids, scale, places))
        moov = b""
        for kind, x, y in boxes(new):
            part = new[x:y]
            if kind == b"mvhd":
                part = part[:-4] + struct.pack(">I", top + 1)       # dalsi volne cislo stopy
            elif kind == b"udta":
                part = settings(old, part)
            if kind != b"trak" and traks and b"trak" in [k for k, _, _ in boxes(moov)]:
                moov, traks = moov + traks, b""     # stopy patri k ostatnim stopam
            moov += box(kind, part)
        moov += traks
        kinds = {k for k, _, _ in boxes(new)}
        if b"udta" not in kinds and settings(old, b""):
            moov += box(b"udta", settings(old, b""))
        if b"meta" not in kinds and child(old, b"meta") is not None:
            moov += box(b"meta", child(old, b"meta"))
        b.write(box(b"moov", moov))
        b.flush()
        result = {t.id: t for t in tracks(read_moov(b))}
        for t in move:
            if digest(a, t) != digest(b, result[ids[t.id]]):
                raise TrackError("track data differ")
    except BaseException:
        b.seek(start)
        b.truncate()
        b.write(before)
        raise
    return len(move)


def settings(old, udta):
    """Doplni do udta udaje kamery (nastaveni a znacky GoPro, rezim telefonu), ktere tam ffmpeg nezapsal."""
    have = {k for k, _, _ in boxes(udta)}
    keep = b"".join(udta[a - 8:b] for k, a, b in boxes(udta))
    theirs = child(old, b"udta") or b""
    # meta si pise ffmpeg sam a polohu doplnuje add_location
    return keep + b"".join(box(k, theirs[a:b]) for k, a, b in boxes(theirs) if k not in have | {b"meta", b"\xa9xyz", b"free", b"skip"})
