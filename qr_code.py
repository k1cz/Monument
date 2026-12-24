# -*- coding: utf-8 -*-
"""
QR kod bez dalsich knihoven: binarni data, oprava chyb M, verze 1 az 14 (do 362 bajtu).

matrix(data) vrati ctvercovy seznam radku s 0/1, bez okraje. Podle ISO/IEC 18004.
"""
# verze -> (opravnych bajtu na blok, pocet bloku)
EC_M = [None, (10, 1), (16, 1), (26, 1), (18, 2), (24, 2), (16, 4), (18, 4), (22, 4), (22, 5), (26, 5), (30, 5), (22, 8),
        (22, 9), (24, 9)]       # do sem overeno ctenim
MASKS = [lambda y, x: (y + x) % 2, lambda y, x: y % 2, lambda y, x: x % 3, lambda y, x: (y + x) % 3,
         lambda y, x: (y // 2 + x // 3) % 2, lambda y, x: y * x % 2 + y * x % 3,
         lambda y, x: (y * x % 2 + y * x % 3) % 2, lambda y, x: ((y + x) % 2 + y * x % 3) % 2]

EXP, LOG = [0] * 512, [0] * 256
_x = 1
for _i in range(255):
    EXP[_i] = EXP[_i + 255] = _x
    LOG[_x] = _i
    _x = _x << 1 ^ (0x11D if _x & 128 else 0)


def _ecc(data, n):
    """Opravne bajty bloku (Reeduv-Solomonuv kod)."""
    gen = [1]
    for i in range(n):
        gen = [a ^ (EXP[LOG[b] + i] if b else 0) for a, b in zip(gen + [0], [0] + gen)]
    rest = list(data) + [0] * n
    for i in range(len(data)):
        k = rest[i]
        if k:
            for j, g in enumerate(gen):
                rest[i + j] ^= EXP[LOG[g] + LOG[k]]
    return rest[len(data):]


def _align(v):
    """Souradnice zarovnavacich znacek."""
    if v == 1:
        return []
    n = v // 7 + 2
    step = (v * 8 + n * 3 + 5) // (n * 4 - 4) * 2
    return [6] + [v * 4 + 10 - i * step for i in range(n - 1)][::-1]


def _bch(value, poly, bits):
    rest = value << bits
    while rest.bit_length() > bits:
        rest ^= poly << (rest.bit_length() - poly.bit_length())
    return value << bits | rest


def _frame(v):
    """Pevne casti: (mrizka, ktera pole jsou obsazena)."""
    n = v * 4 + 17
    m, used = [[0] * n for _ in range(n)], [[False] * n for _ in range(n)]

    def put(y, x, on):
        if 0 <= y < n and 0 <= x < n:
            m[y][x], used[y][x] = int(on), True
    for i in range(n):
        put(6, i, i % 2 == 0)
        put(i, 6, i % 2 == 0)
    at = _align(v)
    for cy in at:
        for cx in at:
            if (cy, cx) not in ((6, 6), (6, n - 7), (n - 7, 6)):
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        put(cy + dy, cx + dx, max(abs(dy), abs(dx)) != 1)
    for cy, cx in ((3, 3), (3, n - 4), (n - 4, 3)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                put(cy + dy, cx + dx, max(abs(dy), abs(dx)) not in (2, 4))
    if v >= 7:
        bits = _bch(v, 0x1F25, 12)
        for i in range(18):
            put(i // 3, n - 11 + i % 3, bits >> i & 1)
            put(n - 11 + i % 3, i // 3, bits >> i & 1)
    _format(m, used, 0)
    return m, used


def _format(m, used, mask):
    n = len(m)
    bits = _bch(mask, 0x537, 10) ^ 0x5412       # uroven M ma kod 00
    first = [(i, 8) for i in range(6)] + [(7, 8), (8, 8), (8, 7)] + [(8, 14 - i) for i in range(9, 15)]
    second = [(8, n - 1 - i) for i in range(8)] + [(n - 15 + i, 8) for i in range(8, 15)]
    for cells in (first, second):
        for i, (y, x) in enumerate(cells):
            m[y][x], used[y][x] = bits >> i & 1, True
    m[n - 8][8], used[n - 8][8] = 1, True


def _penalty(m):
    """Cim nizsi, tim lepe se kod cte."""
    n, total = len(m), 0
    for lines in (m, list(zip(*m))):
        for line in lines:
            run = 1
            for a, b in zip(line, list(line[1:]) + [None]):
                if a == b:
                    run += 1
                else:
                    total += run - 2 if run >= 5 else 0
                    run = 1
            s = "".join(map(str, line))
            for find in ("10111010000", "00001011101"):
                total += 40 * sum(s.startswith(find, i) for i in range(n - 10))
    total += 3 * sum(m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1] for y in range(n - 1) for x in range(n - 1))
    dark = sum(map(sum, m))
    return total + 10 * (abs(dark * 20 - n * n * 10) // (n * n))


def matrix(data):
    for v in range(1, len(EC_M)):
        size = v * 4 + 17
        free = sum(not u for row in _frame(v)[1] for u in row)
        total, (ec, blocks) = free // 8, EC_M[v]
        room = total - ec * blocks
        width = 8 if v < 10 else 16
        if len(data) * 8 + 4 + width <= room * 8:
            break
    else:
        raise ValueError("Data se do QR kódu nevejdou")
    bits = "0100" + format(len(data), "0{}b".format(width)) + "".join(format(b, "08b") for b in data)
    bits += "0" * min(4, room * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    words = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    words += [(0xEC, 0x11)[i % 2] for i in range(room - len(words))]

    short, longer = room // blocks, room % blocks       # poslednich par bloku je o bajt delsich
    parts, at = [], 0
    for i in range(blocks):
        k = short + (i >= blocks - longer)
        parts.append(words[at:at + k])
        at += k
    checks = [_ecc(p, ec) for p in parts]
    stream = [p[i] for i in range(short + 1) for p in parts if i < len(p)] + [c[i] for i in range(ec) for c in checks]
    flow = "".join(format(w, "08b") for w in stream)

    base, used = _frame(v)
    path, up = [], True
    for right in range(size - 1, 0, -2):
        right -= right <= 6     # svisla casovaci cara se preskakuje
        for y in (range(size - 1, -1, -1) if up else range(size)):
            path += [(y, x) for x in (right, right - 1) if not used[y][x]]
        up = not up
    best = None
    for k, rule in enumerate(MASKS):
        m = [row[:] for row in base]
        for i, (y, x) in enumerate(path):
            m[y][x] = (int(flow[i]) if i < len(flow) else 0) ^ (rule(y, x) == 0)
        _format(m, used, k)
        score = _penalty(m)
        if best is None or score < best[0]:
            best = score, m
    return best[1]
