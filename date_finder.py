# -*- coding: utf-8 -*-
"""
Serie bez data: vadne fotky, ktere vznikly spolu, a cas pro ne podle fotek z teze akce.

Kazda fotka serie ukaze na podobne fotky s datem. Za oporu se bere jen to, co sedi i poradim: pozdejsi cislo souboru
= pozdejsi cas (serie bez casu), nebo vsude stejny posun hodin (serie s vynulovanymi hodinami). Zbytek je odhad a jako
odhad se i ukaze; bez opory se zadny cas nenavrhne. Zapis dela az okno Opravit datum serie (date_series_page.py).
"""
import bisect, contextlib, heapq, os, pathlib, sqlite3, struct

import photo_dates as pd
from date_finder_page import JS   # noqa: F401  posila ho photo_dates.get

LEAST = 3                   # od kolika ruznych fotek je to serie
ID_GAP = 300                # o kolik se smi lisit id sousednich fotek; jina davka nahravani = jina serie
CLOCK_GAP = 7 * pd.DAY      # delsi serii uz okno neumi posunout naraz
EVENT_GAP = 5 * 3600        # delsi pauza mezi fotkami s datem oddeluje dve akce
EVENT_SPAN = 10 * pd.DAY    # serie muze pokryt vic akci za sebou, treba dovolenou
ASK = 24                    # kolika fotek serie se zepta cele knihovny, z jake akce asi jsou
EVENTS, POOL = 6, 1500      # kolik akci a kolik jejich fotek se pak porovna presne
FLOOR = 0.75                # nejmensi podobnost obsahu, stejne jako v Oprave data
ENOUGH = 3                  # kolik opor staci, aby byl den jisty
SHIFT_SPREAD = 900          # o kolik sekund se smi lisit posun hodin zjisteny z ruznych fotek
CHANCE, CLEAR = 1.2, 1.5    # kolikrat silnejsi nez nahoda musi opory byt, aby se cas ukazal / aby byl jisty
VIEW = {"key": None, "data": None}
FOUND = {"key": None, "data": {}}


# ======================= serie =======================
def _same(app, a, b):
    """Stejny obrazek (treba zmenseny)? None = jedna z fotek jeste nema otisk."""
    if a not in app.LOOKS or b not in app.LOOKS:
        return None
    return app._Look(a, None, app.LOOKS[a]).differs(app._Look(b, None, app.LOOKS[b]), 16) <= app.COPY_BITS


def _runs(app, rows, ids, num):
    """Rozdeli fotky jednoho fotaku na useky [[(cislo, id)]], kde cisla souboru jdou za sebou."""
    batches, out = [], []
    for i in sorted(ids):
        if batches and i - batches[-1][-1] <= ID_GAP:
            batches[-1].append(i)
        else:
            batches.append([i])
    for batch in batches:
        open_ = []
        for n, i in sorted((num[i], i) for i in batch):
            open_ = [r for r in open_ if n - r[-1][0] <= pd.MATE_GAP]
            # dve ruzne fotky se stejnym cislem = pocitadlo zacalo znovu, kazda patri do jineho useku
            fits = [r for r in open_ if r[-1][0] < n or _same(app, r[-1][1], i)]
            best = min(fits, key=lambda r: (n - r[-1][0], abs(i - r[-1][1])), default=None)
            if best is None:
                best = []
                open_.append(best)
                out.append(best)
            best.append((n, i))
    return out


def _join_copies(app, runs):
    """Spoji useky, ktere jsou tataz serie podruhe, treba ve dvou velikostech."""
    runs = sorted(runs, key=lambda r: -len({n for n, _ in r}))
    out, by_number = [], {}
    for r in runs:
        shared = {}
        for n, i in r:
            for k, j in by_number.get(n, ()):
                shared.setdefault(k, []).append((n, _same(app, i, j)))
        home = None
        for k, pairs in shared.items():
            seen = [ok for _, ok in pairs if ok is not None]
            if len({n for n, _ in pairs}) >= 0.8 * len({n for n, _ in r}) and len(seen) >= 2 and sum(seen) >= 0.7 * len(seen):
                home = k
                break
        if home is None:
            home = len(out)
            out.append([])
        out[home] += r
        for n, i in r:
            by_number.setdefault(n, []).append((home, i))
    return out


def _clocks(app, rows, ids):
    """Fotky s chybnymi hodinami: useky, ve kterych hodiny bezely vkuse, takze plati jejich rozestupy."""
    out, last = [], None
    for i in sorted(ids):
        s = app.shot_time(rows[i])
        # hodiny zpatky = dalsi vynulovani; nahravani po vice souborech poradi o par fotek zprehazi
        if last is None or i - last[0] > ID_GAP or s < last[1] - 600 or s - last[1] > pd.MATE_TIME or s - start > CLOCK_GAP:
            out.append([])
            start = s
        out[-1].append(i)
        last = (i, s)
    return out


def groups(app):
    """[{key, ids v poradi, clock, why, count}] od nejvetsi; ids obsahuji i druhe kopie stejnych fotek."""
    rows, bad, *_ = pd.view(app)
    with app.LOCK:
        key = (pd.VIEW["key"], app.LOOKS_REV)
        if VIEW["key"] == key:
            return VIEW["data"]
        plain, clocks, num = {}, {}, {}
        for i, why in bad.items():
            c = rows[i]
            if why == "none":
                n = pd.number(app, c.get("filename"))
                if n:
                    num[i] = n[1]
                    plain.setdefault(n[0], {}).setdefault(c.get("camera_id") or 0, []).append(i)
            elif why != "name":
                clocks.setdefault((why, c.get("camera_id") or 0), []).append(i)
        out = []
        for cameras in plain.values():
            for run in _join_copies(app, [r for ids in cameras.values() for r in _runs(app, rows, ids, num)]):
                out.append((False, "none", [i for _, i in sorted(run)], len({n for n, _ in run})))
        for (why, _), ids in clocks.items():
            for run in _clocks(app, rows, ids):
                run.sort(key=lambda i: (app.shot_time(rows[i]), i))
                out.append((True, why, run, len({app.shot_time(rows[i]) for i in run})))
        out = [{"key": min(ids), "ids": ids, "clock": clock, "why": why, "count": n} for clock, why, ids, n in out if n >= LEAST]
        out.sort(key=lambda g: (-g["count"], g["key"]))
        VIEW.update(key=key, data=out)
        return out


# ======================= opory =======================
def _events(app):
    """Akce v knihovne: [(cas, id)] fotek s duveryhodnym datem a zacatky akci v tomto seznamu."""
    rows, bad, *_ = pd.view(app)
    fixed = pd.state()["fixed"]
    line = []
    for i, c in rows.items():
        # datum z drivejsi opravy serie muze byt jen odhad, dalsi odhad se na nem nestavi
        if c["type"] == 1 and i not in bad and not (i in fixed and not fixed[i]["refs"] and pd.record(c)):
            line.append((app.shot_time(c), i))
    line.sort()
    starts = [n for n in range(len(line)) if not n or line[n][0] - line[n - 1][0] > EVENT_GAP]
    return line, starts


def chain(pairs):
    """Nejsilnejsi rada dvojic (poradi, cas, vaha, id, vzor), ve ktere s poradim roste i cas. Kazda fotka nejvys jednou."""
    pairs = sorted(pairs, key=lambda p: (p[0], p[1]))
    best, prev = [], []
    for n, p in enumerate(pairs):
        top, where = 0, None
        for k in range(n):
            q = pairs[k]
            if q[0] < p[0] and p[1] - q[1] >= p[0] - q[0] and best[k] > top:     # rychleji nez snimek za vterinu fotak nefoti
                top, where = best[k], k
        best.append(top + p[2])
        prev.append(where)
    out, at = [], max(range(len(pairs)), key=best.__getitem__, default=None)
    while at is not None:
        out.append(pairs[at])
        at = prev[at]
    return out[::-1]


def same_shift(pairs):
    """Nejvic dvojic se stejnym posunem hodin: (cas vzoru - vlastni cas)."""
    pairs = sorted(pairs, key=lambda p: p[1])
    best, a = [], 0
    for b in range(len(pairs)):
        while pairs[b][1] - pairs[a][1] > SHIFT_SPREAD:
            a += 1
        top = {}
        for p in pairs[a:b + 1]:            # od kazde fotky jen jeji nejpodobnejsi vzor
            if p[3] not in top or p[2] > top[p[3]][2]:
                top[p[3]] = p
        if sum(p[2] for p in top.values()) > sum(p[2] for p in best):
            best = list(top.values())
    return sorted(best)


class _Vectors:
    """Vektory hledani v obsahu; bez nainstalovaneho hledani je prazdny."""
    CLOSE = 12          # kolik nejblizsich podle znamenek se porovna presne, viz photo_dates.Signs

    def __init__(self, app, ids):
        self.v = {}
        path = pd.ai_file(app)
        if not os.path.exists(path):
            return
        try:
            with contextlib.closing(sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
                ids = list(ids)
                for k in range(0, len(ids), 500):
                    part = ids[k:k + 500]
                    for i, v in db.execute("SELECT cid, v FROM vec WHERE kind='look' AND cid IN ({})".format(
                            ",".join("?" * len(part))), part):
                        self.v[i] = (int(v[1::2].translate(pd.Signs.BIT), 2), v)
        except (sqlite3.Error, ValueError, TypeError) as e:
            print("Dates: content index not used:", e)

    def best(self, i, pool):
        """[(podobnost, id)] fotek z pool, ktere se nejvic podobaji fotce i"""
        if i not in self.v:
            return []
        sign, raw = self.v[i]
        close = heapq.nsmallest(self.CLOSE, ((bin(self.v[j][0] ^ sign).count("1"), j) for j in pool
                                             if j in self.v and len(self.v[j][1]) == len(raw)))
        unpack = struct.Struct("{}e".format(len(raw) // 2)).unpack
        mine = unpack(raw)
        return [(pd._dot(mine, unpack(self.v[j][1])), j) for _, j in close]


class Gone(Exception):
    pass


def propose(app, key, gone=lambda: False):
    """Navrh pro jednu serii:

    pins  = [{id, s, ref, score}] opory; ostatni fotky dostanou cas odhadem mezi nimi, nebo stejnym posunem hodin
    sure  = opor je dost a shodnou se, day = den, ze ktereho serie nejspis je, i kdyz se cas urcit neda (nebo None)
    """
    group = next((g for g in groups(app) if g["key"] == key), None)
    if not group:
        raise pd.DateError("Tahle série se mezitím změnila, načti stránku znovu")
    stamp = VIEW["key"]
    if FOUND["key"] != stamp:
        FOUND.update(key=stamp, data={})
    if key not in FOUND["data"]:
        try:
            FOUND["data"][key] = _propose(app, group, gone)
        except Gone:
            return {}
    return FOUND["data"][key]


def _propose(app, group, gone):
    rows, *_ = pd.view(app)
    with app.LOCK:
        line, starts = _events(app)
        looks = {i: app.LOOKS[i] for i in group["ids"] if i in app.LOOKS}
        dated = {i: s for s, i in line}
        names = {i: pd.number(app, rows[i].get("filename")) for i in group["ids"]}
        own = {i: app.shot_time(rows[i]) for i in group["ids"]}

    def event(i):
        return bisect.bisect_right(starts, bisect.bisect_left(line, (dated[i], i))) - 1

    # 1. ze kterych akci serie nejspis je: hlasuje cast fotek serie a fotky nahrane hned vedle
    step = max(1, len(group["ids"]) / ASK)
    votes = {}
    for i in dict.fromkeys(group["ids"][int(k * step)] for k in range(min(ASK, len(group["ids"])))):
        with pd.NEAR:       # po jedne fotce, at se mezi ne vejde hledani, na ktere clovek ceka
            if gone():
                raise Gone
            found = pd.ai_similar(app, i)
        mine = {}
        for score, j in [x for x in found if x[1] in dated and x[0] >= FLOOR][:pd.LIMIT]:
            mine.setdefault(event(j), score - FLOOR + 0.01)
        for e, v in mine.items():
            votes[e] = votes.get(e, 0) + v
    copies = {}
    for x in pd.clear_cases(app):
        if x["src"] == "copy" and x["id"] in own and x["ref"] in dated:
            copies[x["id"]] = x["ref"]
            votes[event(x["ref"])] = votes.get(event(x["ref"]), 0) + 1
    ids, beside = sorted(group["ids"]), {}
    for j in dated:
        k = bisect.bisect_left(ids, j)
        if any(abs(j - ids[n]) <= ID_GAP // 3 for n in (k - 1, k) if 0 <= n < len(ids)):
            beside[event(j)] = beside.get(event(j), 0) + 1
    order = sorted(votes, key=lambda e: -votes[e])[:EVENTS]
    order += [e for e in sorted(beside, key=lambda e: -beside[e])[:2] if e not in order]
    if not order:
        return {"key": group["key"], "pins": [], "sure": False, "day": None, "shift": None}
    # 2. s jejich fotkami se presne porovna kazda fotka serie
    pools = {}
    for e in order:
        end = starts[e + 1] if e + 1 < len(starts) else len(line)
        pools[e] = [i for _, i in line[starts[e]:min(end, starts[e] + POOL)]]
    with pd.NEAR:
        if gone():
            raise Gone
        vec = _Vectors(app, set(group["ids"]).union(*pools.values()))
    with app.LOCK:
        near = {i: app._Look(i, None, app.LOOKS[i]) for p in pools.values() for i in p if i in app.LOOKS}
    place, pairs = {}, {e: [] for e in order}
    for i in group["ids"]:
        # kopie stejne fotky sdileji jedno misto v poradi
        place.setdefault(own[i] if group["clock"] else names[i][1], len(place))
        n, me = place[own[i] if group["clock"] else names[i][1]], app._Look(i, None, looks[i]) if i in looks else None
        with pd.NEAR:
            if gone():
                raise Gone
            for e in order:
                best = {j: score for score, j in vec.best(i, pools[e]) if score >= FLOOR}
                if copies.get(i) in pools[e]:
                    best[copies[i]] = 1
                if me and me.contrast >= app.FAR_CONTRAST:
                    best.update((j, 1) for j in pools[e] if j in near and me.differs(near[j], 16) <= app.FAR_BITS)
                for score, j in sorted(((s, j) for j, s in best.items()), reverse=True)[:3]:
                    pairs[e].append((n, dated[j] - (own[i] if group["clock"] else 0), score - FLOOR + 0.01, i, j, score))
    return _choose(group, order, pairs, beside, line, starts, own, dated)


def _choose(group, order, pairs, beside, line, starts, own, dated):
    """Z akci v order vybere tu, ktera k serii sedi nejlip; pairs[akce] viz chain()."""
    pick = same_shift if group["clock"] else chain
    found = sorted(((sum(p[2] for p in got), e, got) for e, got in ((e, pick(pairs[e])) for e in order)), key=lambda x: -x[0])
    _, e, got = found[0]
    # serie pres vic dni (dovolena): sousedni akce se pridaji, kdyz maji samy dost opor
    near = [x for x in found[1:] if len(x[2]) >= ENOUGH and abs(line[starts[x[1]]][0] - line[starts[e]][0]) <= EVENT_SPAN]
    if near:
        more = pick([p for x in [found[0]] + near for p in pairs[x[1]]])
        if len(more) >= len(got) + ENOUGH:
            got = more
    rest = [x for x in found[1:] if x not in near]
    second = rest[0][0] if rest else 0
    # Kolik by vyslo nahodou: totez s obracenym poradim serie. Podobne zabery z jednoho mista (podium) by jinak vzdycky
    # slozily nejakou radu, a cas by byl vymysleny.
    used = [p for x in ([found[0]] + near if len(got) > len(found[0][2]) else [found[0]]) for p in pairs[x[1]]]
    ends = min(own.values()) + max(own.values()) if group["clock"] else 0
    noise = sum(p[2] for p in pick([(-p[0], dated[p[4]] - ends + own[p[3]] if group["clock"] else p[1]) + p[2:] for p in used]))
    total = sum(p[2] for p in got)
    if len(got) >= ENOUGH and total < CHANCE * noise:
        got = []
    if not got:
        e = max(beside, key=beside.get, default=None)
        return {"key": group["key"], "pins": [], "sure": False, "day": line[starts[e]][0] if e is not None else None, "shift": None}
    out = {"key": group["key"], "sure": len(got) >= ENOUGH and total >= CLEAR * max(second, noise), "day": dated[got[0][4]], "shift": None}
    if group["clock"]:
        shift = sorted(p[1] for p in got)[len(got) // 2]
        out["shift"] = shift
        out["spread"] = max(p[1] for p in got) - min(p[1] for p in got)
    out["pins"] = [{"id": i, "s": own[i] + shift if group["clock"] else dated[j], "ref": j, "at": dated[j],
                    "score": round(score, 3)} for _, _, _, i, j, score in got]
    return out
