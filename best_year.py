# -*- coding: utf-8 -*-
"""
Nejlepsi fotky a videa roku.

Navrh sklada choose(): hodnoceni polozek je stejne jako u sestrihu (oblibene, lide, ostrost), navic se hlida, aby byly
zastoupene vsechny mesice, vylety i pojmenovani lide. Dokud clovek vyber nezmeni, pocita se navrh pokazde znovu. Od prvni
zmeny se pamatuje presny seznam v best.json, aby se pod rukama nemenil. Do zarizeni se odsud nic nezapisuje.
"""
import heapq, json, os, threading, time

import highlights
import photo_dates
import photo_kinds
from best_year_page import JS

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "best.json")     # git ho ignoruje
LOCK = threading.Lock()         # jedna zmena vyberu po druhe, muze prijit z pocitace i z mobilu
MOST, DEFAULT = 300, 60
VIDEO_SHARE = 0.15              # nejvys takova cast vyberu budou videa
NAME_APART = 2 * 86400          # o kolik smi datum fotky nesedet s datem v nazvu souboru


class BestError(ValueError):
    pass


# ======================= vyber =======================
def choose(shots, count, videos=True, people=None, trips=None, worse=(), fixed=(), blur=0.2):
    """Cisla nejvys count polozek podle casu. fixed = polozky (Shot), ktere ve vyberu uz jsou.

    people = {id: pojmenovani lide}, trips = {id: vylet}, worse = snimky serii, kde jsou jine povedenejsi.
    """
    people, trips, worse, chosen = people or {}, trips or {}, set(worse), list(fixed)
    have = {k.id for k in chosen}
    pool = [k for k in shots if k.id not in have and
            (videos and k.dur * highlights.FPS >= highlights.CLIP_MIN if k.video
             else k.fav or not k.look or k.look[4] >= blur)]
    if not pool:
        return [k.id for k in sorted(chosen, key=lambda k: (k.s, k.id))]
    both = highlights.timeline(pool + chosen)
    highlights.rate(both, blur)
    for k in pool:
        if k.id in worse and not k.fav:
            k.score *= 0.4
    per_month = count / len({k.month for k in both})
    used = {}

    def keys(k):
        out = [k.month, k.day, ("m", k.moment), ("s", k.s // 240)] + [("p", p) for p in people.get(k.id) or (None,)]
        return out + [("t", trips[k.id])] if k.id in trips else out

    def take(k):
        for key in keys(k):
            used[key] = used.get(key, 0) + 1

    def gain(k):
        """Cim vic uz je z tehoz mesice, dne, chvile a cloveka vybrano, tim mene dalsi polozka prida."""
        share = min(used.get(("p", p), 0) for p in people.get(k.id) or (None,)) / count
        new_trip = k.id in trips and not used.get(("t", trips[k.id]))
        return (k.score * (1.6 if new_trip else 1) /
                ((1 + used.get(k.month, 0) / per_month) * (1 + 0.5 * used.get(k.day, 0)) * (1 + 1.5 * share) *
                 (1 + used.get(("m", k.moment), 0)) * (1 + 2 * used.get(("s", k.s // 240), 0))))

    def fill(part, most):
        heap = [(-gain(k), k.id, k) for k in part]
        heapq.heapify(heap)
        while heap and most > 0:
            old, _, k = heapq.heappop(heap)
            now = -gain(k)
            if now > old + 1e-9:        # prinos mezitim klesl, zaradit znovu
                heapq.heappush(heap, (now, k.id, k))
            elif not any(highlights.repeats(k, o) for o in chosen):
                chosen.append(k)
                take(k)
                most -= 1

    for k in chosen:
        take(k)
    clips = sum(bool(k.video) for k in chosen)
    fill([k for k in pool if k.video], min(count - len(chosen), int(count * VIDEO_SHARE) - clips))
    fill([k for k in pool if not k.video], count - len(chosen))
    return [k.id for k in sorted(chosen, key=lambda k: (k.s, k.id))]


class Year:
    """Co je v katalogu za ten rok a co o tom vime."""

    def __init__(self, app, year):
        self.app, self.year = app, year
        self.shots = {k.id: k for k in app.film_shots({"year": year, "exact": True})}
        with app.LOCK:
            lib, rows = app.view_library(), app.CAT.tables["content"]
            self.me = lib["me"]
            self.mine = {i for i in self.shots if self.me is None or rows[i].get("user_id") == self.me}
            hidden = {i for a in lib["albums"] if a["hidden"] for i in a["ids"]}
            self.skip = {i for i, k in self.shots.items() if i in hidden or self._odd(rows[i], k)}
            self.people = {}
            for p in lib["people"]:
                for i in p["ids"]:
                    if i in self.shots:
                        self.people.setdefault(i, []).append(p["id"])
        junk, self.unsorted = photo_kinds.junk(app, set(self.shots))
        # co si clovek oznacil jako oblibene, neni zbytecnost, ani kdyz to prislo z WhatsAppu
        self.skip |= {i for i in junk if not self.shots[i].fav}

    def _odd(self, c, k):
        """Snimek obrazovky, nebo fotka, ktera podle nazvu ci opravy data patri do jineho roku."""
        named = self.app.date_from_name(c.get("filename"))
        for s in (named if named is not None and abs(named - k.s) > NAME_APART else None, photo_dates.true_time(self.app, c)):
            if s is not None and time.gmtime(s).tm_year != self.year:
                return True
        return self.app.is_screenshot(c)

    def pool(self, e):
        out = self.skip.union(e.get("out", ()))
        return [k for i, k in self.shots.items() if i not in out and (e["others"] or i in self.mine)]

    def choose(self, e, count, fixed=(), pool=None):
        pool = self.pool(e) if pool is None else pool
        trips = {i: t["id"] for t in self.app.view_trips(*([self.me] if self.me and not e["others"] else []))["items"]
                 for i in t["ids"] if i in self.shots}
        return choose(pool, count, e["videos"], self.people, trips, self.worse(pool), [self.shots[i] for i in fixed],
                      self.app.BLUR_LIMIT)

    def worse(self, pool):
        """Snimky ze serii, na kterych je vic zavrenych oci nebo rozmazanych obliceju nez na nejlepsim z nich."""
        app, out = self.app, set()
        photos = [app._Look(k.id, k.s, k.look) for k in pool if k.look]
        for g in app.similar_groups(photos, app.SERIES_BITS, 40):
            ids = [k.id for k in g]
            if len(ids) > 1 and all(i in app.FACES for i in ids):
                judged = app.judge_faces(ids, app.FACES, g[0].ratio)
                best = min(j[0] for j in judged.values())
                out.update(i for i, j in judged.items() if j[0] > best)
        return out


# ======================= pamet =======================
def load():
    """{rok: {count, videos, others} a po prvni zmene i ids, keep (pridane rucne), out (vyrazene)}"""
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        if not (isinstance(data, dict) and all(isinstance(e, dict) for e in data.values())):
            raise ValueError
        return data
    except FileNotFoundError:
        return {}
    except ValueError as e:         # poskozeny soubor neprepsat
        raise BestError("Soubor best.json je poškozený, výběr roku nejde upravit") from e


def _save(app, data):
    app.write_atomic(FILE, json.dumps(data, separators=(",", ":")))


def entry(data, year):
    return dict({"count": DEFAULT, "videos": True, "others": False}, **data.get(str(year), {}))


def replace(app, old, new):
    """Fotku nahradila jina (viz file_fix.py), ve vyberu zustane."""
    with LOCK:
        data, found = load(), False
        for e in data.values():
            for k in ("ids", "keep", "out"):
                if old in e.get(k, ()):
                    e[k], found = [new if i == old else i for i in e[k]], True
        if found:
            _save(app, data)


# ======================= stranka =======================
def _ids(p, key="ids"):
    v = p.get(key)
    if not isinstance(v, list) or not v or not all(type(i) is int for i in v):
        raise BestError("Nejsou vybrané žádné položky")
    return list(dict.fromkeys(v))


def _freeze(y, e, seen=None):
    """Od prvni zmeny plati seznam, ktery mel clovek pred sebou."""
    if "ids" not in e:
        seen = [i for i in seen if type(i) is int and i in y.shots] if isinstance(seen, list) else []
        e.update(ids=seen or y.choose(e, e["count"]), keep=[], out=[])


def _year(p):
    year = p.get("year")
    if type(year) is not int or not 1900 < year < 2200:
        raise BestError("Neplatný rok")
    return year


def change(app, p):
    """Provede zmenu a vrati vyber po ni."""
    do, year = p.get("do"), _year(p)
    with LOCK:
        data = load()
        y, e, before = Year(app, year), entry(data, year), None
        if do == "reset":
            e = {k: e[k] for k in ("count", "videos", "others")}
        elif do == "set":
            if type(p.get("count", 1)) is not int or not 1 <= p.get("count", 1) <= MOST:
                raise BestError("Neplatný počet")
            e.update({k: bool(p[k]) for k in ("videos", "others") if k in p}, count=p.get("count", e["count"]))
            if "ids" in e:
                keep = [i for i in e["keep"] if i in y.shots]
                stay = [i for i in e["ids"] if i in y.shots and (i in keep or (e["videos"] or not y.shots[i].video) and
                                                                 (e["others"] or i in y.mine))]
                pool = [y.shots[i] for i in stay] if len(stay) > e["count"] else None
                e["ids"] = y.choose(e, e["count"], stay if pool is None else keep, pool)
        elif do in ("remove", "swap"):
            ids = set(_ids(p))
            _freeze(y, e, p.get("seen"))
            ids &= set(e["ids"])
            e["out"] = list(dict.fromkeys(e["out"] + sorted(ids)))
            e["keep"] = [i for i in e["keep"] if i not in ids]
            e["ids"] = before = [i for i in e["ids"] if i not in ids]
            if do == "swap":
                live = [i for i in before if i in y.shots]
                e["ids"] = y.choose(e, len(live) + len(ids), live)
        elif do is not None:
            raise BestError("Neznámá akce")
        if do:
            data[str(year)] = e
            _save(app, data)
    return dict(_view(app, y, e), **({"fresh": len(set(e["ids"]) - set(before))} if do == "swap" else {}))


def add(app, p):
    """Prida polozky z knihovny, kazdou do jejiho roku."""
    ids, years = _ids(p), {}
    with app.LOCK:
        when = {i["id"]: i["s"] for i in app.view_library()["items"]} if app.CAT else {}
    for i in ids:
        if when.get(i) is not None:
            years.setdefault(time.gmtime(when[i]).tm_year, []).append(i)
    with LOCK:
        data, added = load(), {}
        for year, new in years.items():
            y, e = Year(app, year), entry(data, year)
            _freeze(y, e, p.get("seen") if p.get("year") == year else None)
            added[year] = len(set(new) - set(e["ids"]))
            e.update(ids=list(dict.fromkeys(e["ids"] + new)), keep=list(dict.fromkeys(e["keep"] + new)),
                     out=[i for i in e["out"] if i not in new])
            data[str(year)] = e
        if added:
            _save(app, data)
    return {"added": added, "nodate": sum(when.get(i) is None for i in ids)}


def _view(app, y, e):
    pool = y.pool(e)
    if "ids" in e:
        ids, check = [i for i in e["ids"] if i in y.shots], []
    else:
        # ostrost a podobnost fotek, ktere jeste neprosly Uklidem, spocita prohlizec z nahledu a navrh se zpresni
        ids = y.choose(e, e["count"])
        wide = y.choose(e, min(3 * e["count"], 2 * MOST), pool=pool)
        check = [i for i in dict.fromkeys(ids + wide) if not y.shots[i].video and not y.shots[i].look and i not in app.NO_LOOKS]
    return {"year": y.year, "ids": ids, "count": e["count"], "videos": e["videos"], "others": e["others"], "edited": "ids" in e,
            "of": len(pool), "check": check, "unsorted": y.unsorted}


def post(app, path, p):
    if path == "/api/best":
        return change(app, p)
    if path == "/api/best_add":
        return add(app, p)
    return None
