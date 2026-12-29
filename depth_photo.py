# -*- coding: utf-8 -*-
"""
Portretni fotky ze Samsungu: hloubkova mapa a snimek bez rozmazani, ktere telefon uklada za fotku. Jen format, nic nestahuje.

Oboji lezi v seznamu SEFH...SEFT na konci souboru (viz motion.py):
  DualShot_1            cely puvodni JPEG pred rozmazanim, stejne velky jako fotka
  DualShot_DepthMap_1   bajt na bod, mensi cislo = bliz; rozmer v zaznamu neni, pozna se podle souvislosti radku
Overeno na fotce z Galaxy S25 Ultra drzenem nalezato. Kdyz neco nesedi, fotka se bere jako obycejna: spatne prilozena mapa by
rozmazala nesmyslna mista.
"""
import struct, zlib

import motion

PICTURE, DEPTH = 0x0001, 0x0ab1


def _size(raw):
    """(sirka, vyska) JPEG tak, jak lezi v souboru, nebo None."""
    at = 2
    while at + 9 <= len(raw) and raw[at] == 0xFF:
        kind = raw[at + 1]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack_from(">HH", raw, at + 5)
            return (w, h) if w and h else None
        at += 2 + struct.unpack_from(">H", raw, at + 2)[0]
    return None


def _shape(depth, w, h):
    """Rozmer mapy k fotce w x h, nebo None. Naležato i nastojato vyjde stejny pocet bodu, spravna sirka je ta, pri ktere na sebe
    radky navazuji."""
    n, fits = len(depth), []
    for a in range(16, 8193):
        if n % a or n // a < 16:
            continue
        ratio = a / (n // a)
        for turned, want in ((False, w / h), (True, h / w)):
            if abs(ratio / want - 1) < 0.02:
                step = max(1, (n - a) // 20000) | 1
                jump = sum(abs(depth[i] - depth[i + a]) for i in range(0, n - a, step))
                fits.append((jump, turned, abs(ratio / want - 1), a))
    if not fits:
        return None
    _, turned, _, a = min(fits)
    return None if turned else (a, n // a)          # mapa polozena jinak nez fotka: nevi se, na kterou stranu ji otocit


def _turned(data, w, h, angle):
    """Otoci bajty w x h o nasobek 90 stupnu po smeru hodin."""
    if angle == 180:
        return data[::-1], w, h
    if angle in (90, 270):
        rows = b"".join(data[x::w][::-1] for x in range(w))
        return (rows, h, w) if angle == 90 else (rows[::-1], h, w)
    return data, w, h


def _png(data, w, h):
    def box(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    rows = b"".join(b"\0" + data[y * w:y * w + w] for y in range(h))
    return b"\x89PNG\r\n\x1a\n" + box(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) + box(b"IDAT", zlib.compress(rows, 1)) + box(b"IEND", b"")


def find(raw):
    """(JPEG bez rozmazani, hloubkova mapa jako PNG otocena uz podle EXIF), nebo None."""
    if raw[:2] != b"\xff\xd8" or len(raw) < 64:
        return None
    try:
        plain = depth = None
        for kind, at, long in motion.records(len(raw), motion.reader(raw), raw[-motion.TAIL:], (PICTURE, DEPTH)) or ():
            data = raw[at:at + long]
            if kind == PICTURE and plain is None and data[:3] == b"\xff\xd8\xff" and not raw[:at].endswith(b"DualShot_2"):
                plain = data            # DualShot_2 je zaber z druheho objektivu
            elif kind == DEPTH and depth is None:
                depth = data
        size = plain and _size(plain)
        if not size or not depth or size != _size(raw) or motion.photo_angle(plain[:motion.HEAD]) != motion.photo_angle(raw[:motion.HEAD]):
            return None
        shape = _shape(depth, *size)
        if not shape or min(depth) == max(depth):
            return None
        return plain, _png(*_turned(depth, *shape, motion.photo_angle(plain[:motion.HEAD])))
    except struct.error:
        return None
