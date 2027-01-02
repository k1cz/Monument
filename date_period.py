# -*- coding: utf-8 -*-
"""
Priblizne obdobi serie bez data, kdyz se nenajde akce, ze ktere je.

Kazda stopa rekne, ve kterych tydnech byva castejsi nez zbytek knihovny: fotky s datem, na kterych jsou stejni lide,
fotky s podobnym obsahem, fotky z tehoz fotaku a fotky nahrane tesne pred serii a po ni. Dohromady daji pravdepodobnost
pro kazdy tyden a vysledek je nejkratsi obdobi, do ktereho se vejde SHARE z ni.

Zmereno na skutecne knihovne: 354 serii se znamym datem, ktere se odhadu skrylo i s fotkami z tychz dnu. Obdobi do
pul roku (SURE) bylo s presnosti na tyden spravne v 96 % (u fotek do roku 2009 v 91 %), delsi v 84 %.
Nejvic rika poradi nahrani, pak podobny obsah. Lide sami se trefi malo (stejni lide se foti cela leta), proto maji malou vahu.
"""
import calendar, math, re, time

import photo_dates as pd

WEEK = 7 * pd.DAY
START = calendar.timegm((2002, 1, 1, 0, 0, 0))
AWAY = 1.5 * pd.DAY         # nejdelsi pauza uvnitr jedne nahrane davky
BEFORE, BESIDE = 1500, 300  # jak daleko podle id se hledaji davky kolem serie a fotky hned vedle ni
GAP = 120 * pd.DAY          # davky pred serii a po ni musi byt blizko sebe, jinak nerikaji nic
SHARE = 0.9
SURE, WIDEST = 26, 520      # kolik tydnu je jeste presny odhad a kolik uz zadny
ALIKE, SHOWN = 15, 8
SHORT, LONG = ((.5, 20), (.5, 250)), ((.3, 60), (.7, 400))      # (podil, o kolik dni se stopa rozmaze)
WEIGHT = {"person": .05, "face": .05, "camera": 1.9, "beside": 1, "look": 1, "order": .75, "name": 1}


class Weeks:
    """Tydny od roku 2002 a jak je v nich knihovna plna."""
    def __init__(self, times):
        self.size = int((max([START, *times]) - START) // WEEK) + 1
        usual, _ = self.smooth(times, ((.5, 60), (.5, 400)))
        self.usual = [x + 1e-5 for x in usual]

    def at(self, s):
        return min(self.size - 1, max(0, int((s - START) // WEEK)))

    def smooth(self, times, scales):
        """(podil kazdeho tydne, pocet dnu); den se pocita jednou, at ho neprevazi stovka fotek z jedne oslavy"""
        days = {(t - 6 * 3600) // pd.DAY for t in times}
        raw, out = [0.0] * self.size, [0.0] * self.size
        for d in days:
            raw[self.at(d * pd.DAY)] += 1
        for part, scale in scales:
            keep = math.exp(-7 / scale)
            gain, run = part * (1 - keep) / (1 + keep), 0.0
            for n in range(self.size):
                run = run * keep + raw[n]
                out[n] += gain * run
            run = 0.0
            for n in range(self.size - 1, -1, -1):
                out[n] += gain * run
                run = (run + raw[n]) * keep
        total = sum(out) or 1
        return [x / total for x in out], len(days)

    def clue(self, times, scales, trust=1):
        """O kolik je ktery tyden pravdepodobnejsi, nez by odpovidalo knihovne (logaritmus). Bez fotek None."""
        seen, n = self.smooth(times, scales)
        return [math.log((x * n + trust * u) / ((n + trust) * u)) for x, u in zip(seen, self.usual)] if n else None


def _batches(near):
    """[[prvni id, posledni id, od, do, pocet]] davek aspon tri fotek, ktere se nahraly i vyfotily vkuse"""
    out = []
    for i, s in near:
        b = out[-1] if out else None
        if b and i - b[1] <= BESIDE and -pd.DAY / 2 <= s - b[3] <= AWAY:
            b[1], b[3], b[4] = i, max(s, b[3]), b[4] + 1
        else:
            out.append([i, i, s, s, 1])
    return [b for b in out if b[4] >= 3]


def between(near, lo, hi):
    """(od, do, v poradi) mezi davkou nahranou pred serii a po ni. Plati, jen kdyz jdou za sebou i v case."""
    batches = _batches(near)
    row = [b for b in batches if b[1] < lo][-3:]
    after = [b for b in batches if b[0] > hi][:3]
    if len(row) < 2 or len(after) < 2 or not 0 <= after[0][2] - row[-1][3] <= GAP:
        return None
    a, z, row = row[-1][3], after[0][2], row + after
    return a, z, all(p[2] <= q[2] for p, q in zip(row, row[1:]))


def _shortest(p, share):
    """(prvni, posledni) tyden nejkratsiho obdobi, ktere ma dohromady aspon share"""
    best, a, total = (0, len(p) - 1), 0, 0.0
    for b, x in enumerate(p):
        total += x
        while total - p[a] >= share:
            total -= p[a]
            a += 1
        if total >= share and b - a < best[1] - best[0]:
            best = (a, b)
    return best


def _faces(app, ids, dated):
    """({(druh, id): pocet fotek serie}, {(druh, id): fotky s datem}) pro lidi a skupiny obliceju ze serie"""
    face, mine, seen, ids = app.CAT.tables["face"], {}, {}, set(ids)

    def keys(r):
        f = face.get(r.get("face_id")) or {}
        if f.get("status") != 100:          # 100 = zamitnuty oblicej
            yield "face", r.get("face_id")
            if f.get("person_id"):
                yield "person", f["person_id"]

    table = app.CAT.tables["facecontent"].values()
    for r in table:
        if r.get("content_id") in ids:
            for k in keys(r):
                mine.setdefault(k, set()).add(r["content_id"])
    if mine:
        for r in table:
            if r.get("content_id") in dated:
                for k in keys(r):
                    if k in mine:
                        seen.setdefault(k, set()).add(r["content_id"])
    return {k: len(v) for k, v in mine.items()}, seen


def _named_days(named, start, end):
    """Poledne dne z nazvu souboru v kazdem roce obdobi"""
    out = []
    for y in range(time.gmtime(start).tm_year, time.gmtime(end).tm_year + 1):
        s = calendar.timegm((y, *named, 12, 0, 0))
        if start <= s <= end and time.gmtime(s)[1:3] == tuple(named):       # 29. unor neni kazdy rok
            out.append(s)
    return out


def estimate(app, rows, ids, dated, alike, named):
    """{start, end, near, guess, days, sure, by, named, refs} nebo None, kdyz neni z ceho odhadovat.

    dated = {id: cas} fotek s duveryhodnym datem, alike = [[id podobnych fotek]] od nejpodobnejsi, named = (mesic, den).
    refs = [{id, s, why}] fotky s datem z toho obdobi, o ktere se odhad opira; near = cas, u ktereho ma clovek zacit hledat.
    guess = poledne dne, ktery se predvyplni; None, kdyz nazvy souboru rikaji den a rok se ma vybrat z days.
    """
    dated = {i: s for i, s in dated.items() if s >= START}      # starsi jsou skeny, serie z fotaku mezi ne nepatri
    lo, hi, own = min(ids), max(ids), set(ids)
    with app.LOCK:
        mine, seen = _faces(app, ids, dated)
        cameras = {rows[i].get("camera_id") for i in ids}
        camera = cameras.pop() if len(cameras) == 1 else None
        same = [s for i, s in dated.items() if camera and rows[i].get("camera_id") == camera]
    near = sorted((i, s) for i, s in dated.items() if lo - BEFORE <= i <= hi + BEFORE and i not in own)
    weeks = Weeks(dated.values())
    total, by = [.5 * math.log(u) for u in weeks.usual], set()

    def add(kind, clue, part=1.0):
        if clue:
            by.add(kind)
            for n, v in enumerate(clue):
                total[n] += WEIGHT[kind] * part * v

    for key, n in mine.items():
        add(key[0], weeks.clue([dated[i] for i in seen.get(key, ())], SHORT), min(1, .5 + n / 6))
    add("camera", weeks.clue(same, LONG, 2))
    add("beside", weeks.clue([s for i, s in near if lo - BESIDE < i < hi + BESIDE], SHORT))
    alike = [[j for j in row if j in dated][:ALIKE] for row in alike]
    for row in alike:
        add("look", weeks.clue([dated[j] for j in row], SHORT), 1 / max(4, len(alike)))
    gap = between(near, lo, hi)
    if gap:
        a, z, good = weeks.at(gap[0]) - 1, weeks.at(gap[1]) + 1, .9 if gap[2] else .75
        add("order", [math.log(good * (a <= n <= z) / (z - a + 1) / u + 1 - good) for n, u in enumerate(weeks.usual)])
    if not by:
        return None
    if named:
        # nektery fotak ma spatne i den, proto jen silna napoveda; 29. unor v beznem roce vyjde na 1. brezna
        fits = {weeks.at(calendar.timegm((y, *named, 12, 0, 0))) for y in range(2002, time.gmtime().tm_year + 1)}
        add("name", [math.log(.8 * (n in fits) * 52 + .2) for n in range(weeks.size)])
    top = max(total)
    p = [math.exp(v - top) for v in total]
    size = sum(p)
    a, z = _shortest([x / size for x in p], SHARE)
    if z - a >= WIDEST:
        return None
    start, end = START + a * WEEK, START + (z + 1) * WEEK - 1
    peak = START + (p.index(1.0) + .5) * WEEK
    refs, days = [], set()
    by_people = {i for k in seen for i in seen[k]}
    for why, found in (("person", by_people), ("look", {j for row in alike for j in row}), ("beside", {i for i, _ in near if lo - BESIDE < i < hi + BESIDE})):
        count = {i: sum(i in seen[k] for k in seen) for i in found} if why == "person" else {}
        for i in sorted(found, key=lambda i: (-count.get(i, 0), abs(dated[i] - peak), i)):
            day = (dated[i] - 6 * 3600) // pd.DAY
            if start <= dated[i] <= end and day not in days and len(refs) < SHOWN:      # z kazdeho dne jedna, at je videt cele obdobi
                days.add(day)
                refs.append({"id": i, "s": dated[i], "why": why})
    near = min((r["s"] for r in refs), key=lambda s: abs(s - peak), default=int(peak))
    days = _named_days(named, start, end) if named else []
    # den z nazvu plati, rok se ale nehada: predvyplni se, jen kdyz je v obdobi jediny
    guess = near // pd.DAY * pd.DAY + pd.DAY // 2 if not days else days[0] if len(days) == 1 else None
    return {"start": start, "end": end, "sure": z - a < SURE, "named": named, "refs": sorted(refs, key=lambda r: r["s"]),
            "near": near, "guess": guess, "days": days,
            "by": sorted({"person" if k == "face" else "beside" if k == "order" else k for k in by})}
