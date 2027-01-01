# -*- coding: utf-8 -*-
"""
Kde presne je na fotce razitko (nazev telefonu, vypalene datum, popisek aplikace). Spousti ho edit_worker.py v ai-env.

Text najde tentyz model, ktery cte fotky pro hledani podle obsahu (PP-OCR v balicku rapidocr), co z nej je razitko, rozhodne stamps.py.
Vysledkem jsou tahy pro gumu, takze je clovek vidi, muze je opravit a maze se stejne jako rucne zacmarana mista.
"""
import re

import stamps

SCORE = .6
EDGE = .2               # razitka jsou u kraje; text uprostred patri ke scene
ZOOM = 60               # na tuhle vysku pisma se okoli razitka zvetsi pri druhem cteni
TALL = .12              # vyssi pismo nez tahle cast fotky uz razitko neni


class Line:
    def __init__(self, text, quad):
        self.text, self.quad = text, quad
        (a, b, c, d) = quad
        wide, tall = ((b - a) + (c - d)) / 2, ((d - a) + (c - b)) / 2
        self.along = abs(wide) if (wide ** 2).sum() >= (tall ** 2).sum() else abs(tall)
        self.long, self.h = max((wide ** 2).sum(), (tall ** 2).sum()) ** .5, min((wide ** 2).sum(), (tall ** 2).sum()) ** .5
        self.flat = self.along[0] >= self.along[1]
        self.x0, self.y0 = quad.min(0)
        self.x1, self.y1 = quad.max(0)
        self.kind = stamps.line_kind(text)


_reader = []


def read(im, x=0, y=0, k=1):
    """[Line] vseho, co je na fotce napsane. Kdyz je im vyrez od bodu x, y zvetseny k-krat, souradnice se prevedou zpatky na fotku."""
    import numpy as np
    from rapidocr import RapidOCR
    if not _reader:
        _reader.append(RapidOCR(params={"Global.log_level": "error"}))
    got = _reader[0](np.asarray(im)[:, :, ::-1])
    if got.boxes is None:
        return []
    return [Line(s, np.asarray(q, float) / k + (x, y)) for s, q, p in zip(got.txts, got.boxes, got.scores) if p >= SCORE and s.strip()]


def near_edge(x, size):
    w, h = size
    cx, cy = (x.x0 + x.x1) / 2 / w, (x.y0 + x.y1) / 2 / h
    return min(cx, 1 - cx, cy, 1 - cy) < EDGE and x.h < TALL * max(size)


def glows(im, x):
    """Sviti cislice oranzove nebo cervene jako datum vypalene fotakem? Samotna cislice by jinak mohla byt cokoli."""
    import numpy as np
    a = np.asarray(im.crop((int(x.x0), int(x.y0), int(x.x1) + 1, int(x.y1) + 1)).convert("HSV")).astype(int)
    hot = ((a[..., 0] < 45) | (a[..., 0] > 245)) & (a[..., 1] > 130) & (a[..., 2] > 170)
    return .06 < hot.mean() < .7


def together(a, b):
    """Patri dva radky k sobe (nad sebou, nebo vedle sebe)?"""
    if a.flat != b.flat or not .55 < a.h / b.h < 1.8:
        return False
    h, k = max(a.h, b.h), 0 if a.flat else 1
    lo, hi = lambda q, i: q.quad[:, i].min(), lambda q, i: q.quad[:, i].max()
    gap = lambda i: max(lo(a, i), lo(b, i)) - min(hi(a, i), hi(b, i))      # zaporna = prekryvaji se
    side = min(abs(lo(a, k) - lo(b, k)), abs(hi(a, k) - hi(b, k)), abs(lo(a, k) + hi(a, k) - lo(b, k) - hi(b, k)) / 2)
    return gap(1 - k) < .8 * h and side < h or gap(k) < 1.5 * h and gap(1 - k) < -.5 * h


def icon(im, block):
    """Znacka vlevo od textu (krouzky objektivu, logo): svetla kresba oddelena od okoli. Vraci (x0, x1), nebo None."""
    import cv2
    import numpy as np
    x0, y0, y1 = min(b.x0 for b in block), min(b.y0 for b in block), max(b.y1 for b in block)
    h = y1 - y0
    left, top, bottom = int(max(0, x0 - 2.4 * h)), int(max(0, y0 - .3 * h)), int(min(im.height, y1 + .3 * h))
    if x0 - left < .3 * h:
        return None
    gray = np.asarray(im.crop((left, top, int(x0), bottom)).convert("RGB")).min(2)
    for part in (.3, .7):       # tenka kresba, a kdyz zadna neni, plna znacka
        k = max(3, int(h * part)) | 1
        ink = ((cv2.morphologyEx(gray, cv2.MORPH_TOPHAT, np.ones((k, k), np.uint8)) > 25) & (gray > 150)).astype(np.uint8)
        n, _, stats, _ = cv2.connectedComponentsWithStats(cv2.dilate(ink, np.ones((3, 3), np.uint8)))
        good = [s for s in stats[1:] if s[3] > .3 * h and s[1] > 0 and s[1] + s[3] < len(gray) and s[0] > 0 and s[2] < 1.4 * h]
        if good:
            return left + min(s[0] for s in good), left + max(s[0] + s[2] for s in good)
    # bila znacka na svetle obloze nejde poznat; dvouradkove razitko (Xiaomi) ji ale ma vzdycky a text je kvuli ni dal od kraje
    if len({round(b.y0 / b.h) for b in block}) > 1 and any(b.kind == "camera" for b in block) and x0 > 1.05 * h:
        return x0 - 1.1 * h, x0 - .2 * h
    return None


def stroke(x, size, left=None):
    """Tah gumy pres radek, v podilech fotky jako tahy ze stranky; left = odkud zacina cely blok, kdyz se zacatek radku neprecetl."""
    (a, b, c, d), (w, h) = x.quad, size
    p, q = ((a + d) / 2, (b + c) / 2) if ((b - a) ** 2).sum() >= ((d - a) ** 2).sum() else ((a + b) / 2, (c + d) / 2)
    if left is not None and x.flat and 0 < x.x0 - left < 1.5 * x.h:
        (p if p[0] < q[0] else q)[0] -= x.x0 - left
    return {"r": x.h * .56 / max(size), "p": [[float(p[0] / w), float(p[1] / h)], [float(q[0] / w), float(q[1] / h)]]}


def gather(im, lines):
    """Radky razitka: ty, ktere se poznaly, a ty, ktere k nim patri."""
    edge = [x for x in lines if near_edge(x, im.size) and x.kind != "ai"]
    block = [x for x in edge if x.kind in ("camera", "phone", "app", "date")
             or re.fullmatch(r"\D{0,2}\d[\d\s.\-/:]{4,11}", x.text.strip()) and glows(im, x)]
    for x in block:             # seznam se pri prochazeni prodluzuje
        block += [y for y in edge if y not in block and together(x, y)]
    return block


def closer(im, block):
    """Precte okoli razitka jeste jednou zvetsene: na clenitem pozadi se z cele fotky precte jen kus radku."""
    h = max(x.h for x in block)
    x0, y0 = int(max(0, min(x.x0 for x in block) - 6 * h)), int(max(0, min(x.y0 for x in block) - 1.5 * h))
    x1, y1 = int(min(im.width, max(x.x1 for x in block) + 6 * h)), int(min(im.height, max(x.y1 for x in block) + 1.5 * h))
    k = min(4, max(1, ZOOM / h), 1900 / max(x1 - x0, y1 - y0))
    part = im.crop((x0, y0, x1, y1))
    return read(part.resize((round(part.width * k), round(part.height * k)), 3), x0, y0, k)


def find(im):
    """{strokes, texts, dates, skip}; skip = foreign (vodoznak nekoho jineho, nic se nenabidne), ai (popisek, ze obrazek delala AI)."""
    size = im.size
    lines = read(im)
    out = {"strokes": [], "texts": [], "dates": [], "skip": None}
    if stamps.foreign([x.text for x in lines]):
        return dict(out, skip="foreign")
    label = any(x.kind == "ai" for x in lines)
    first = gather(im, lines)
    if not first:
        return dict(out, skip="ai" if label else None)
    again = closer(im, first)
    if stamps.foreign([x.text for x in again]):
        return dict(out, skip="foreign")
    again = gather(im, again)
    block = first + again       # co se precetlo dvakrat, se dvakrat zacmara, to nevadi
    out["strokes"] = [stroke(x, size) for x in block if not x.flat]
    flat = [x for x in block if x.flat]
    while flat:                 # znacka patri k celemu bloku, ne k jednotlivym radkum
        part = [flat.pop()]
        for x in part:
            more = [y for y in flat if together(x, y)]
            part += more
            flat = [y for y in flat if y not in more]
        out["strokes"] += [stroke(x, size, min(y.x0 for y in part)) for x in part]
        where = icon(im, part) if any(x.kind in ("camera", "phone", "app") for x in part) else None
        if where:
            y0, y1 = min(x.y0 for x in part), max(x.y1 for x in part)
            r, y, (a, b) = (y1 - y0) * .55, float(y0 + y1) / 2 / size[1], where
            a, b = min(a + .7 * r, (a + b) / 2), max(b - .7 * r, (a + b) / 2)
            out["strokes"].append({"r": float(r / max(size)), "p": [[float(a / size[0]), y], [float(b / size[0]), y]]})
    out["texts"] = [x.text.strip() for x in sorted(again or first, key=lambda x: (x.y0, x.x0))]
    dates = [d for x in again or first for d in stamps.read_dates(x.text)]
    out["dates"] = [list(d) for d in dict.fromkeys(dates)][:3]
    return out
