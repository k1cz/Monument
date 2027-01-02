# -*- coding: utf-8 -*-
"""
Serie bez data: vadne fotky, ktere vznikly spolu, a cas pro ne podle fotek z teze akce.

Kazda fotka serie ukaze na podobne fotky s datem. Za oporu se bere jen to, co sedi i poradim: pozdejsi cislo souboru
= pozdejsi cas (serie bez casu), nebo vsude stejny posun hodin (serie s vynulovanymi hodinami). Zbytek je odhad a jako
odhad se i ukaze; bez opory se zadny cas nenavrhne. Zapis dela az okno Opravit datum serie (date_series_page.py).
"""
import bisect, contextlib, os, pathlib, re, sqlite3, struct, time

import date_period
import photo_dates as pd
from date_finder_page import JS   # noqa: F401  posila ho photo_dates.get

LEAST = 3                   # od kolika ruznych fotek je to serie
ID_GAP = 300                # o kolik se smi lisit id sousednich fotek; jina davka nahravani = jina serie
CLOCK_GAP = 7 * pd.DAY      # delsi serii uz okno neumi posunout naraz
EVENT_GAP = 5 * 3600        # delsi pauza mezi fotkami s datem oddeluje dve akce
EVENT_SPAN = 7 * pd.DAY     # serie muze pokryt vic akci za sebou, treba dovolenou
ASK = 24                    # kolika fotek serie se zepta cele knihovny, z jake akce asi jsou
POOL = 600                  # s kolika fotkami akce se serie porovna presne
FLOOR = 0.75                # nejmensi podobnost obsahu, stejne jako v Oprave data
NEAREST = 10                # z kolika nejpodobnejsich se pocita, jak bezna fotka je
ENOUGH = 3                  # nejmene opor, ze kterych se da cist poradi
SHIFT_SPREAD = 900          # o kolik sekund se smi lisit posun hodin zjisteny z ruznych fotek
# Zmereno na skutecne knihovne: 23 useku fotek, kde akci fotil i jiny fotak, se skrytym datem. Nad CLEAR vysla vzdy
# spravna akce (nejvyssi pomer u spatne byl 1,32). Nad CHANCE byla polovina odhadnutych casu vedle nejvys o 4 az 50 minut,
# desetina i o 2 az 3 hodiny; pod CHANCE uz podoba fotek o case nic nerikala.
CLEAR, CHANCE = 1.5, 1.4
_OLYMPUS = re.compile(r"P([1-9A-C])(0[1-9]|[12]\d|3[01])\d{4}\.\w+$", re.I)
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
        key = (pd.VIEW["key"], app.LOOKS_REV, pd.HELD[0])
        if VIEW["key"] == key:
            return VIEW["data"]
        plain, clocks, num, clock = {}, {}, {}, {}
        for i, why in bad.items():
            at = (rows[i].get("camera_id"), app.shot_time(rows[i]))
            clock[at] = clock.get(at, 0) + 1
        for i, why in bad.items():
            c = rows[i]
            if pd.held(c):
                continue
            # fotak bez hodin da vsem fotkam tentyz cas, ten pak nerika nic o rozestupech ani o poradi
            if why == "none" or why != "name" and clock[c.get("camera_id"), app.shot_time(c)] >= LEAST:
                n = pd.number(app, c.get("filename"))
                if n:
                    num[i] = n[1]
                    plain.setdefault(n[0], {}).setdefault(c.get("camera_id") or 0, []).append(i)
            elif why != "name":
                clocks.setdefault((why, c.get("camera_id") or 0), []).append(i)
        out = []
        for cameras in plain.values():
            for run in _join_copies(app, [r for ids in cameras.values() for r in _runs(app, rows, ids, num)]):
                out.append((False, bad[run[0][1]], [i for _, i in sorted(run)], len({n for n, _ in run})))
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
    pairs = sorted(pairs, key=lambda p: (p[0], -p[1]))
    times = sorted({p[1] for p in pairs})
    tree = [(0, None)] * (len(times) + 1)       # Fenwickuv strom: nejlepsi rada koncici nejpozdeji v danem case
    top = (0, None)
    for p in pairs:                             # sestupny cas: dvojice stejne fotky na sebe nenavazou
        n = bisect.bisect_left(times, p[1]) + 1
        best, k = (0, None), n
        while k:
            best = max(best, tree[k], key=lambda x: x[0])
            k -= k & -k
        if best[1] and best[1][0][0] == p[0]:   # stejny cas u teze fotky
            continue
        mine = (best[0] + p[2], (p, best[1]))
        top = max(top, mine, key=lambda x: x[0])
        while n <= len(times):
            tree[n] = max(tree[n], mine, key=lambda x: x[0])
            n += n & -n
    out, at = [], top[1]
    while at:
        out.append(at[0])
        at = at[1]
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


def _vectors(app, ids):
    """{id: vektor} z indexu hledani v obsahu; bez nainstalovaneho hledani prazdne."""
    path, ids, out = pd.ai_file(app), list(ids), {}
    if not os.path.exists(path):
        return out
    try:
        with contextlib.closing(sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            for k in range(0, len(ids), 500):
                part = ids[k:k + 500]
                for i, v in db.execute("SELECT cid, v FROM vec WHERE kind='look' AND cid IN ({})".format(
                        ",".join("?" * len(part))), part):
                    out[i] = struct.unpack("{}e".format(len(v) // 2), v)
    except (sqlite3.Error, struct.error, ValueError, TypeError) as e:
        print("Dates: content index not used:", e)
    return out


def _named_day(rows, ids):
    """(mesic, den) z nazvu Olympusu: P5080012 = 8. kvetna. 1. leden znamena vynulovane hodiny, ten nic nerika."""
    found = {_OLYMPUS.match(rows[i].get("filename") or "") for i in ids}
    days = {(int(m[1], 16), int(m[2])) for m in found if m}
    day = days.pop() if len(days) == 1 and None not in found else None
    return day if day != (1, 1) else None


class Gone(Exception):
    pass


def propose(app, key, gone=lambda: False):
    """Navrh pro jednu serii:

    day, until = odkdy dokdy byla akce, ze ktere serie je, sure = zadna jina ji nekonkuruje; jinak je day None
    pins  = [{id, s, ref, at}] opory pro cas; ostatni fotky dostanou odhad mezi nimi, nebo stejny posun hodin (shift).
            Prazdne, kdyz podoba fotek nesedi s jejich poradim.
    period = jen kdyz se akce nepoznala: priblizne obdobi, viz date_period.estimate()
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
    votes, alike = {}, []
    for i in dict.fromkeys(group["ids"][int(k * step)] for k in range(min(ASK, len(group["ids"])))):
        with pd.NEAR:       # po jedne fotce, at se mezi ne vejde hledani, na ktere clovek ceka
            if gone():
                raise Gone
            found = pd.ai_similar(app, i)
        alike.append([j for _, j in found if j in dated][:date_period.ALIKE])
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

    def span(e):
        return line[starts[e]][0], line[(starts[e + 1] if e + 1 < len(starts) else len(line)) - 1][0]

    for e, n in beside.items():
        if n >= LEAST:
            votes[e] = votes.get(e, 0) * 1.15 + 0.01    # nahrane hned vedle; samo o sobe jen napoveda
    named = _named_day(rows, group["ids"])
    if named:
        votes = {e: v for e, v in votes.items()
                 if any(time.gmtime(s)[1:3] == named for s in {*range(span(e)[0], span(e)[1], pd.DAY), span(e)[1]})}
    order = sorted(votes, key=lambda e: -votes[e])
    out = {"key": group["key"], "pins": [], "sure": False, "day": None, "shift": None, "period": None}

    def roughly():
        with pd.NEAR:
            if gone():
                raise Gone
            out["period"] = date_period.estimate(app, rows, group["ids"], dated, alike, named)
        return out

    if not order:
        return roughly()
    # sousedni dny teze dovolene si nekonkuruji
    top = votes[order[0]]
    mine = [e for e in order if votes[e] >= top / 2 and abs(span(e)[0] - span(order[0])[0]) <= EVENT_SPAN]
    rest = max((votes[e] for e in order if e not in mine), default=0)
    if named and beside.get(order[0], 0) >= LEAST:
        out["sure"] = True      # den je v nazvu a fotky z toho dne jsou nahrane hned vedle
    else:
        out["sure"] = top >= 0.05 and top >= CLEAR * rest
    if not out["sure"] and not copies:
        return roughly()
    out["day"] = min(span(e)[0] for e in mine)
    out["until"] = max(span(e)[1] for e in mine)
    # 2. s fotkami nejlepsi akce se presne porovna cela serie; cas se cte, jen kdyz je jasna i mezi sousednimi dny
    e = order[0]
    trust = out["sure"] and top >= CLEAR * max((votes[x] for x in order[1:]), default=0)
    pool = [i for _, i in line[starts[e]:starts[e + 1] if e + 1 < len(starts) else len(line)]]
    if len(pool) > POOL:
        pool = sorted({*pool[::len(pool) // POOL + 1], *(j for j in copies.values() if j in set(pool))}, key=dated.get)
    with pd.NEAR:
        if gone():
            raise Gone
        vec = _vectors(app, {*group["ids"], *pool})
    with app.LOCK:
        near = {j: app._Look(j, None, app.LOOKS[j]) for j in pool if j in app.LOOKS}
    likeness, same = {}, set()
    for i in group["ids"]:
        with pd.NEAR:
            if gone():
                raise Gone
            a = vec.get(i)
            likeness[i] = {j: pd._dot(a, vec[j]) for j in pool if j in vec and len(vec[j]) == len(a)} if a else {}
        me = app._Look(i, None, looks[i]) if i in looks else None
        same |= {(i, j) for j in pool if copies.get(i) == j or me and me.contrast >= app.FAR_CONTRAST and j in near and
                 me.differs(near[j], 16) <= app.FAR_BITS}
    out.update(_times(group, likeness, same, own, dated, names, trust))
    return out


def _times(group, alike, same, own, dated, names, trust):
    """Opory pro cas. alike[id][vzor] = podobnost obsahu, same = dvojice temer stejnych fotek."""
    clock, back, pairs, place = group["clock"], {}, [], {}
    for row in alike.values():
        for j, v in row.items():
            back.setdefault(j, []).append(v)
    # Podobnost se meri proti tomu, jak je fotka podobna vsem: cele podium v jednom svetle si je podobne porad.
    usual = {j: sum(sorted(v)[-NEAREST:]) / len(v[-NEAREST:]) for j, v in back.items()}
    for i in group["ids"]:
        row = alike[i]
        mine = sum(sorted(row.values())[-NEAREST:]) / max(1, min(NEAREST, len(row)))
        weight = {j: 2 * v - mine - usual[j] for j, v in row.items() if v >= FLOOR}
        weight.update((j, 0.3) for k, j in same if k == i)
        n = place.setdefault(own[i] if clock else names[i][1], len(place))     # druha kopie ma stejne misto v poradi
        pairs += [(n, dated[j] - (own[i] if clock else 0), w, i, j) for j, w in weight.items() if w > 0]
    pick = same_shift if clock else chain
    got = pick(pairs)
    # kolik by vyslo nahodou: totez s obracenym poradim serie
    ends = min(own.values()) + max(own.values()) if clock else 0
    noise = pick([(-n, dated[j] - ends + own[i] if clock else at, w, i, j) for n, at, w, i, j in pairs])
    if not trust or len(got) < ENOUGH or sum(p[2] for p in got) < CHANCE * sum(p[2] for p in noise):
        got = [p for p in got if (p[3], p[4]) in same]      # temer stejna fotka staci i sama
    if not got:
        return {}
    shift = sorted(p[1] for p in got)[len(got) // 2] if clock else None
    return {"shift": shift, "pins": [{"id": i, "s": own[i] + shift if clock else dated[j], "ref": j, "at": dated[j]}
                                     for _, _, _, i, j in got]}
