# -*- coding: utf-8 -*-
"""Zapis data porizeni, polohy a otoceni do EXIF v JPEG. Obrazova data se nemeni, prepisuje se jen hlavicka."""
import re, struct, time

import motion

DROP = {0x9010, 0x9011, 0x9012, 0x9290, 0x9291, 0x9292}     # casove pasmo a zlomky sekund patrily ke starym hodinam


# Orientace v EXIF po otoceni o 90 stupnu po smeru hodin; 2, 4, 5, 7 jsou zrcadlene
TURNED = {1: 6, 6: 3, 3: 8, 8: 1, 2: 7, 7: 4, 4: 5, 5: 2}


def _segments(raw):
    """[(znacka, zacatek, konec)] hlavicky JPEG az po obrazova data."""
    if raw[:2] != b"\xff\xd8":
        raise ValueError("neni JPEG")
    out, pos = [], 2
    while True:
        while raw[pos:pos + 2] == b"\xff\xff":
            pos += 1
        if raw[pos:pos + 1] != b"\xff" or pos + 4 > len(raw):
            raise ValueError("poskozena hlavicka JPEG")
        kind, size = raw[pos + 1], struct.unpack_from(">H", raw, pos + 2)[0]
        if kind == 0xDA:
            return out
        if size < 2 or pos + 2 + size > len(raw):
            raise ValueError("poskozena hlavicka JPEG")
        out.append((kind, pos, pos + 2 + size))
        pos += 2 + size


def _ifd(tiff, order, pos):
    """({tag: 12 bajtu zaznamu}, odkaz na dalsi IFD)"""
    n = struct.unpack_from(order + "H", tiff, pos)[0]
    if pos + 6 + 12 * n > len(tiff):
        raise ValueError("poskozeny EXIF")
    rows = [tiff[pos + 2 + 12 * i:pos + 14 + 12 * i] for i in range(n)]
    return {struct.unpack(order + "H", r[:2])[0]: r for r in rows}, struct.unpack_from(order + "I", tiff, pos + 2 + 12 * n)[0]


def _degrees(order, value):
    unit = round(abs(value) * 3600 * 10000)
    return struct.pack(order + "6I", unit // 36000000, 1, unit // 600000 % 60, 1, unit % 600000, 10000)


def _new_tiff(tiff, when, pos, turn, tight=False):
    """tight = co jde, prepise se na puvodnim miste; pro EXIF, za ktery se uz nic nevejde (mobily tam davaji velky nahled)."""
    order = {b"II*\0": "<", b"MM\0*": ">"}.get(tiff[:4])
    if not order:
        raise ValueError("poskozeny EXIF")
    # Vse nove se pripoji na konec. Puvodni bajty se nehnou, takze plati i odkazy vyrobcu fotaku (MakerNote).
    out = bytearray(tiff)

    def put(data):
        if len(out) % 2:
            out.append(0)
        at = len(out)
        out.extend(data)
        return at

    def entry(tag, kind, count, data):
        value = data.ljust(4, b"\0") if len(data) <= 4 else struct.pack(order + "I", put(data))
        return struct.pack(order + "HHI", tag, kind, count) + value

    def text_entry(tag, data, was):
        row = was.get(tag)
        if tight and row and struct.unpack(order + "HI", row[2:8]) == (2, len(data)):
            at = struct.unpack(order + "I", row[8:])[0]
            if at + len(data) <= len(tiff):
                out[at:at + len(data)] = data
                return row
        return entry(tag, 2, len(data), data)

    def put_ifd(rows, after=0, at=0, room=0):
        """at, room = kde lezi puvodni IFD a kolik ma radku"""
        data = struct.pack(order + "H", len(rows)) + b"".join(rows[t] for t in sorted(rows)) + struct.pack(order + "I", after)
        if tight and at and len(rows) <= room:
            out[at:at + len(data)] = data
            return at
        return put(data)

    def link(tag, at):
        return struct.pack(order + "HHII", tag, 4, 1, at)

    first = struct.unpack_from(order + "I", tiff, 4)[0]
    main, after = _ifd(tiff, order, first) if first else ({}, 0)
    second = struct.unpack(order + "I", main[0x8769][8:])[0] if 0x8769 in main else 0
    sub = _ifd(tiff, order, second)[0] if second else {}
    room = len(main), len(sub)
    if turn:
        was = struct.unpack(order + "H", main[0x0112][8:10])[0] if 0x0112 in main else 1
        for _ in range(turn // 90 % 4):
            was = TURNED.get(was, 6)
        main[0x0112] = entry(0x0112, 3, 1, struct.pack(order + "H", was))
    if when is not None:
        sub = {t: r for t, r in sub.items() if t not in DROP}
        text = time.strftime("%Y:%m:%d %H:%M:%S", time.gmtime(when)).encode("ascii") + b"\0"
        main[0x0132] = text_entry(0x0132, text, main)
        for tag in (0x9003, 0x9004):
            sub[tag] = text_entry(tag, text, sub)
    if not tight:
        sub.setdefault(0x9000, struct.pack(order + "HHI", 0x9000, 7, 4) + b"0230")
    main[0x8769] = link(0x8769, put_ifd(sub, 0, second, room[1]))
    if pos and 0x8825 not in main:
        lat, lon = pos
        main[0x8825] = link(0x8825, put_ifd({
            0: struct.pack(order + "HHI", 0, 1, 4) + b"\2\3\0\0",
            1: entry(1, 2, 2, b"N\0" if lat >= 0 else b"S\0"), 2: entry(2, 5, 3, _degrees(order, lat)),
            3: entry(3, 2, 2, b"E\0" if lon >= 0 else b"W\0"), 4: entry(4, 5, 3, _degrees(order, lon))}))
    struct.pack_into(order + "I", out, 4, put_ifd(main, after, first, room[0]))
    return bytes(out)


def describe(raw):
    """Kratky popis JPEG do zaznamu chyb: rozmery, orientace, program a data z EXIF. Polohu nevypisuje."""
    try:
        segs, out = _segments(raw), []
        for kind, a, b in segs:
            if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
                out.append("{1}x{0}".format(*struct.unpack_from(">HH", raw, a + 5)))
            elif kind == 0xE1 and raw[a + 4:a + 10] == b"Exif\0\0":
                tiff = raw[a + 10:b]
                order = {b"II*\0": "<", b"MM\0*": ">"}[tiff[:4]]
                rows = _ifd(tiff, order, struct.unpack_from(order + "I", tiff, 4)[0])[0]
                if 0x8769 in rows:
                    rows.update(_ifd(tiff, order, struct.unpack(order + "I", rows[0x8769][8:])[0])[0])
                for tag, name in ((0x0112, "orientation"), (0x0131, "software"), (0x0132, "changed"), (0x9003, "taken")):
                    if tag in rows:
                        kind, n = struct.unpack(order + "HI", rows[tag][2:8])
                        at = struct.unpack(order + "I", rows[tag][8:])[0]
                        value = struct.unpack(order + "H", rows[tag][8:10])[0] if kind == 3 else \
                            (rows[tag][8:8 + n] if n <= 4 else tiff[at:at + min(n, 60)]).rstrip(b"\0").decode("ascii", "replace")
                        out.append("{} {}".format(name, value))
        return "header {}, {}".format(" ".join("{:02x}:{}".format(k, b - a) for k, a, b in segs), ", ".join(out))
    except (ValueError, KeyError, struct.error) as e:
        return "not a readable JPEG ({})".format(e)


def picture(raw):
    """Obrazova data JPEG bez hlavicky."""
    segs = _segments(raw)
    return raw[segs[-1][2] if segs else 2:]


def same(old, new):
    """Zustal po prepsani hlavicky stejny obraz, a u pohyblive fotky i jeji video? Jeho natoceni a odkaz na nej se zmenit smi."""
    a, b = motion.video(old), motion.video(new)
    return picture(motion.bare(old)) == picture(motion.bare(new)) and (a is None) == (b is None)


def trim(raw):
    """JPEG bez posledniho radku bodu (nebo sloupce): zmensi se jen rozmer v hlavicce, zadny bod se neprepocitava.

    Pocet bloku musi u vsech slozek zustat stejny, jinak by dekoder data precetl spatne.
    """
    for kind, a, b in _segments(raw):
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            sampling = [raw[k] for k in range(a + 11, b, 3)]
            for at, sizes in ((a + 5, [v & 15 for v in sampling]), (a + 7, [v >> 4 for v in sampling])):
                size = struct.unpack_from(">H", raw, at)[0]

                def blocks(n):
                    return [-(-(-(-n * v // max(sizes))) // 8) for v in sizes]
                if size > 1 and 0 not in sizes and blocks(size) == blocks(size - 1):
                    return raw[:at] + struct.pack(">H", size - 1) + raw[at + 2:]
    raise ValueError("rozmer JPEG nejde zmensit")


def _exif(raw):
    """(zacatek, konec) segmentu s EXIF, nebo None."""
    return next(((a, b) for kind, a, b in _segments(raw) if kind == 0xE1 and raw[a + 4:a + 10] == b"Exif\0\0"), None)


def taken(raw):
    """Datum porizeni z EXIF jako text, nebo None."""
    try:
        a, b = _exif(raw) or (0, 0)
        tiff = raw[a + 10:b]
        order = {b"II*\0": "<", b"MM\0*": ">"}[tiff[:4]]
        main = _ifd(tiff, order, struct.unpack_from(order + "I", tiff, 4)[0])[0]
        sub = _ifd(tiff, order, struct.unpack(order + "I", main[0x8769][8:])[0])[0]
        at = struct.unpack(order + "I", sub[0x9003][8:])[0]
        return tiff[at:at + 19].decode("ascii")
    except (ValueError, KeyError, struct.error):
        return None


def wide_gamut(raw):
    """Ma JPEG barevny profil Display P3 (bezny u mobilu)?"""
    try:
        return any(kind == 0xE2 and raw[a + 4:a + 16] == b"ICC_PROFILE\0" and
                   (b"Display P3" in raw[a:b] or "Display P3".encode("utf-16-be") in raw[a:b]) for kind, a, b in _segments(raw))
    except ValueError:
        return False


def carry(raw, source):
    """Hotovy JPEG raw s EXIF ze souboru source. Obrazek uz je natoceny a muze mit jiny rozmer, proto se orientace srovna,
    rozmery prepisou a stary maly nahled odpoji. Ostatni bajty zustanou na miste, plati tak i poznamky vyrobce (MakerNote)."""
    try:
        old = _exif(source)
        if not old:
            return raw
        tiff = bytearray(source[old[0] + 10:old[1]])
        order = {b"II*\0": "<", b"MM\0*": ">"}[bytes(tiff[:4])]
        first = struct.unpack_from(order + "I", tiff, 4)[0]
        main, _ = _ifd(tiff, order, first)
        size = next(struct.unpack_from(">HH", raw, a + 5) for kind, a, _ in _segments(raw)
                    if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC))

        def put(at, rows, values):
            for n, tag in enumerate(rows):
                if tag in values:
                    struct.pack_into(order + "HHII", tiff, at + 2 + 12 * n, tag, 4, 1, values[tag])
        place = lambda at: [struct.unpack_from(order + "H", tiff, at + 2 + 12 * n)[0] for n in range(struct.unpack_from(order + "H", tiff, at)[0])]
        rows = place(first)
        put(first, rows, {0x0100: size[1], 0x0101: size[0]})
        if 0x0112 in rows:
            struct.pack_into(order + "HHIHH", tiff, first + 2 + 12 * rows.index(0x0112), 0x0112, 3, 1, 1, 0)
        struct.pack_into(order + "I", tiff, first + 2 + 12 * len(rows), 0)
        if 0x8769 in main:
            sub = struct.unpack(order + "I", main[0x8769][8:])[0]
            put(sub, place(sub), {0xA002: size[1], 0xA003: size[0]})
    except (ValueError, KeyError, StopIteration, struct.error):
        return raw          # poskozeny EXIF se neprenasi, datum a misto doplni katalog
    segs, mine = _segments(raw), _exif(raw)
    if mine:
        raw = raw[:mine[0]] + raw[mine[1]:]
    at = segs[0][2] if segs and segs[0][0] == 0xE0 else 2
    body = b"Exif\0\0" + bytes(tiff)
    return raw[:at] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + raw[at:]


def stamp(raw, when, pos=None, turn=0):
    """Vrati JPEG s novym datem (mistni cas v sekundach, jako by slo o UTC; None = datum nechat) a s polohou, pokud
    zadnou nema. turn = o kolik stupnu po smeru hodin se ma fotka proti dosavadnimu zobrazeni otocit."""
    segs = _segments(raw)
    old = next(((a, b) for kind, a, b in segs if kind == 0xE1 and raw[a + 4:a + 10] == b"Exif\0\0"), None)
    if old:
        a, b = old
        tiff = raw[a + 10:b]
    else:
        a = b = segs[0][2] if segs and segs[0][0] == 0xE0 else 2
        tiff = b"MM\0*\0\0\0\0"
    try:
        body = b"Exif\0\0" + _new_tiff(tiff, when, pos, turn)
        if len(body) > 65533:
            body = b"Exif\0\0" + _new_tiff(tiff, when, pos, turn, True)
    except struct.error as e:
        raise ValueError("poskozeny EXIF") from e
    if len(body) > 65533:
        raise ValueError("EXIF je moc velky")
    out = raw[:a] + b"\xff\xe1" + struct.pack(">H", len(body) + 2) + body + raw[b:]
    out = motion.moved(out, len(out) - len(raw), turn)
    return _xmp_turned(out, turn) if turn else out


def _xmp_turned(raw, turn):
    """Nektere programy (Lightroom) maji orientaci jeste jednou v XMP; musi rikat totez. Je to jedna cislice, delka se nemeni."""
    for kind, a, b in _segments(raw):
        if kind == 0xE1 and raw[a + 4:a + 32] == b"http://ns.adobe.com/xap/1.0/":
            def go(m):
                was = int(m[2])
                for _ in range(turn // 90 % 4):
                    was = TURNED[was]
                return m[1] + b"%d" % was
            raw = raw[:a] + re.sub(rb"(tiff:Orientation(?:=[\"']|>))([1-8])(?=[\"'<])", go, raw[a:b]) + raw[b:]
    return raw
