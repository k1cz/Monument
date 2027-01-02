# -*- coding: utf-8 -*-
"""
Jak jsme rostli: z kazdeho veku nejlepsi fotka cloveka a vic lidi vedle sebe ve stejnem veku.

Vek se pocita z narozenin (people_births.py), hodnoti se jen potvrzene obliceje na fotkach. Podezrely oblicej (people_ages.py)
nebo fotka s podezrelym datem se nabidne, jen kdyz z toho veku nic lepsiho neni, a je u ni poznamka.
Vybrane fotky se pamatuji v growing.json jako {osoba: [fotka, ...]}, posledni vybrana plati. Vek u nich ulozeny neni, takze plati
i po zmene deleni nebo opravenem datu. Do zarizeni se odsud nic nezapisuje ani se z nej nic necte.
"""
import collections, json, math, os, threading, time

import people_ages, people_births, people_marks, people_match, photo_dates, photo_kinds
from growing_page import JS     # noqa: F401, bere si ho monument_studio.py

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "growing.json")     # git ho ignoruje
LOCK = threading.Lock()         # jedna zmena po druhe, muze prijit z pocitace i z mobilu
STEPS = {"year": 12, "half": 6, "month": 1}     # po kolika mesicich
MONTHS = 36                     # po mesicich jen prvni tri roky
MOST_PEOPLE = 4
CHECK, CHECK_MOST = 3, 150      # u kolika nejlepsich fotek z kazdeho veku a celkem ma prohlizec zjistit ostrost
NAME_APART = 2 * 86400          # o kolik smi datum fotky nesedet s datem v nazvu souboru
GOOD_FACE, GOOD_PIXELS = 0.25, 300      # oblicej pres ctvrtinu strany fotky uz vic bodu nedostane; od kolika bodu je dost podrobny
FRESH = 300                     # s: jak dlouho plati priprava; rozpoznane doklady a malovanky katalog nemeni
_ready = {}                     # naposledy pripravene podklady


class GrowError(ValueError):
    pass


def months(born, s):
    """Kolik celych mesicu cloveku bylo; None pred narozenim. Stejne pocita stranka (age v people_ages_page.py)."""
    if s < born:
        return None
    a, b = time.gmtime(born), time.gmtime(s)
    m = (b.tm_year - a.tm_year) * 12 + b.tm_mon - a.tm_mon
    last = time.gmtime(s + 86400).tm_mon != b.tm_mon        # narozeni 31. maji v kratsim mesici narozeniny posledni den
    return m - (b.tm_mday < a.tm_mday and not last)


def slot(born, s, step):
    """Poradi veku v danem deleni, nebo None."""
    m = months(born, s)
    return None if m is None or step == "month" and m >= MONTHS else m // STEPS[step]


# ======================= hodnoceni =======================
def score(face, w, h, crowd=1, fav=False, look=None, eyes=-1, gap=None, blur=0.2, shut=0.4):
    """Jak se fotka hodi jako portret. face = (x, y, sirka, vyska) v podilech fotky, nebo None; gap = o kolik je podobnejsi nekdo jiny."""
    x = 0.6 * fav
    if face:
        size = math.sqrt(face[2] * face[3])
        x += 1.5 * min(1, size / GOOD_FACE)
        if w and h:
            x -= 0.8 * max(0, 1 - size * math.sqrt(w * h) / GOOD_PIXELS)
        x -= 0.4 * (min(face[0], face[1]) < 0.005 or face[0] + face[2] > 0.995 or face[1] + face[3] > 0.995)    # uriznuty okrajem
    else:
        x -= 2          # oblicej Monument nenasel, neni co ukazat zblizka
    x += 0.5 if crowd <= 1 else -0.1 * min(crowd - 2, 4)
    if look:
        x += 0.4 * min(1, look[4]) - 1.5 * (look[4] < blur) - 0.4 * (look[3] < 12)
    x -= 0.8 * (eyes >= shut)
    if gap is not None:     # overeny oblicej; cim jasneji je to on, tim lip je na nej obvykle videt
        x += 0.3 + max(-0.5, min(0.5, -gap))
    return x


def _eyes(faces, box):
    """Jak moc ma clovek zavrene oci podle Uklidu, -1 kdyz se to nevi."""
    x, y = box[0] + box[2] / 2, box[1] + box[3] / 2
    near = min(faces or (), key=lambda f: math.hypot(f[0] - x, f[1] - y), default=None)
    return near[4] if near and abs(near[0] - x) < box[2] / 2 and abs(near[1] - y) < box[3] / 2 else -1


def _ready_for(app):
    """Co je spolecne vsem lidem: podezrele obliceje, pocet lidi na fotkach a fotky, ktere se nehodi."""
    got = people_match.matcher(app).checked
    key = (id(app), app.REV, app.LOOKS_REV, len(app.FACES), got and got["at"], int(time.time() // FRESH))
    have = _ready.get("data")
    if have and have["key"] == key:
        return have
    with app.LOCK:
        lib, content = app.view_library(), app.CAT.tables["content"]
        hidden = {i for a in lib["albums"] if a["hidden"] for i in a["ids"]}
        photos = {i["id"]: i for i in lib["items"] if not i.get("v") and i["id"] not in hidden}
        crowd = collections.Counter(r.get("content_id") for r in app.CAT.tables["facecontent"].values())
        odd = {(x["person"], i) for x in people_ages.suspicious(app) for i in x["ids"]}
        gaps = people_ages._result(app)[1]
        rows = collections.defaultdict(list)
        for r, pid in people_ages._rows(app):
            if r["content_id"] in photos:
                rows[pid].append(r)
        marks = collections.defaultdict(set)
        for pid, cid in people_marks.shown(app):
            if cid in photos:
                marks[pid].add(cid)
        want = {r["content_id"] for rs in rows.values() for r in rs}.union(*marks.values())
        own = {i: content[i] for i in want}
    junk = {i for i in photo_kinds.junk(app, want)[0] if not photos[i].get("fav")} | {i for i, c in own.items() if app.is_screenshot(c)}
    try:
        fine = dict(photo_dates.state()["ok"])
    except photo_dates.DateError:
        fine = {}
    data = {"key": key, "photos": photos, "own": own, "crowd": crowd, "odd": odd, "gaps": gaps, "rows": rows, "marks": marks, "junk": junk, "fine": fine, "have": people_match.matcher(app)._have(), "people": {}}
    _ready["data"] = data
    return data


def _dated(app, c, fine):
    """(cas foceni, sedi datum?)"""
    try:
        s = photo_dates.true_time(app, c)
    except photo_dates.DateError:
        s = app.shot_time(c)
    if s is None:
        return None, False
    if s != app.shot_time(c) or fine.get(c["id"], 0) == s:
        return s, True          # opravil nebo potvrdil ho clovek
    named = app.date_from_name(c.get("filename"))
    return s, photo_dates.suspect(app, c, time.time()) in (None, "name") and (named is None or abs(named - s) <= NAME_APART)


def _candidates(app, pid):
    """Vsechny fotky cloveka s datem od nejlepsi: [{id, box, s, odd, score}]"""
    d = _ready_for(app)
    if pid in d["people"]:
        return d["people"][pid]
    best = {}
    for r in d["rows"].get(pid, ()):
        i = r["content_id"]
        if i not in best or app.face_area(r) > app.face_area(best[i]):
            best[i] = r
    out = []
    for i in set(best) | d["marks"].get(pid, set()):
        c, r = d["own"][i], best.get(i)
        s, dated = _dated(app, c, d["fine"])
        if s is None:
            continue
        box = app.face_box(r)["box"] if r and r.get("width") and r.get("height") else None
        face = box and [v / 1e4 for v in box]
        odd = "face" if (pid, i) in d["odd"] else None if dated else "date"
        x = score(face, c.get("width"), c.get("height"), d["crowd"][i], bool(d["photos"][i].get("fav")), app.LOOKS.get(i),
                  _eyes(app.FACES.get(i), face) if face else -1, d["gaps"].get(r["id"]) if r else None, app.BLUR_LIMIT, app.EYES_SHUT)
        out.append({"id": i, "box": box, "s": s, "odd": odd, "score": x - 10 * bool(odd) - 4 * (i in d["junk"])})
    out.sort(key=lambda k: (-k["score"], k["id"]))
    d["people"][pid] = out
    return out


# ======================= pamet =======================
def load():
    """{osoba: [vybrane fotky, posledni plati]}"""
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)["pick"]
        if not all(isinstance(v, list) and all(type(i) is int for i in v) for v in data.values()):
            raise ValueError
        return {int(p): v for p, v in data.items()}
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError, AttributeError) as e:      # poskozeny soubor neprepsat
        raise GrowError("Soubor growing.json je poškozený, vybrané fotky teď nejde změnit") from e


def _save(app, data):
    app.write_atomic(FILE, json.dumps({"pick": {str(p): v for p, v in data.items() if v}}, separators=(",", ":")))


def _picked():
    """Jako load, ale poskozeny soubor nesmi shodit stranku, jen se ukazou navrhy."""
    try:
        return load()
    except GrowError as e:
        print("Growing:", e)
        return {}


def replace(app, old, new):
    """Fotku nahradila jina, treba otocena."""
    with LOCK:
        data, found = load(), False
        for p, v in data.items():
            if old in v and new not in v:
                at = v.index(old) + 1
                data[p], found = v[:at] + [new] + v[at:], True
        if found:
            _save(app, data)


def move(app, old, new):
    """Lide se sloucili; co mel vybrane ten, kdo zustal, ma prednost."""
    with LOCK:
        data = load()
        add = [i for p in old if p != new for i in data.pop(p, ())]
        if add:
            stay = data.get(new, [])
            data[new] = [i for i in dict.fromkeys(add) if i not in stay] + stay
            _save(app, data)


# ======================= stranka a telefon =======================
def _step(p):
    step = p.get("step", "year")
    if not isinstance(step, str) or step not in STEPS:
        raise GrowError("Neznámé dělení věku")
    return step


def _person(app, pid, born):
    if type(pid) is not int or not app.CAT or not app.CAT.tables["person"].get(pid, {}).get("name"):
        raise GrowError("Tenhle člověk už mezi lidmi není")
    if pid not in born:
        raise GrowError("Nejdřív doplň datum narození")
    return born[pid]


def _slots(app, pid, born, step):
    """{vek: fotky od nejlepsi}"""
    out = collections.defaultdict(list)
    for k in _candidates(app, pid):
        n = slot(born, k["s"], step)
        if n is not None:
            out[n].append(k)
    return out


def _cell(ks, picked):
    """Fotka, ktera tenhle vek zastupuje. of = z kolika se da vybirat."""
    by = {k["id"]: k for k in ks}
    hand = next((i for i in reversed(picked) if i in by), None)
    k = by[hand] if hand is not None else ks[0]
    return dict({x: k[x] for x in ("id", "box", "s", "odd")}, hand=hand is not None, of=len(ks))


def view(app, p):
    """Kazdy vek, ze ktereho ma aspon jeden z lidi fotku. now = ve kterem veku je clovek dnes, check = fotky, u kterych
    prohlizec zjisti ostrost, nez je navrh konecny; jen ty, ktere maji nahled v pocitaci, zarizeni se kvuli tomu nic neptame."""
    step, people, born, have = _step(p), p.get("people"), people_births.times(app), _ready_for(app)["have"]
    if not isinstance(people, list) or not 0 < len(people) <= MOST_PEOPLE or not all(type(i) is int for i in people):
        raise GrowError("Vyber jednoho až čtyři lidi")
    people = list(dict.fromkeys(people))
    picked, rows, now, check = _picked(), {}, [], []
    for at, pid in enumerate(people):
        b = _person(app, pid, born)
        found = _slots(app, pid, b, step)
        now.append(months(b, time.time()) // STEPS[step] if b <= time.time() else -1)
        for n, ks in found.items():
            cell = rows.setdefault(n, [None] * len(people))[at] = _cell(ks, picked.get(pid, ()))
            if not cell["hand"]:
                check += [(rank, k["id"]) for rank, k in enumerate(ks[:CHECK]) if k["id"] in have and k["id"] not in app.LOOKS and k["id"] not in app.NO_LOOKS]
    check = list(dict.fromkeys(i for _, i in sorted(check)))[:CHECK_MOST]
    return {"step": step, "people": people, "now": now, "ages": [{"n": n, "cells": rows[n]} for n in sorted(rows)], "check": check}


def act(app, p):
    """Spolecne pro stranku Studia i telefon."""
    do = p.get("do", "view")
    if do == "view":
        return view(app, p)
    if not isinstance(do, str) or do not in ("more", "pick", "reset"):
        raise GrowError("Neznámá akce")
    step, pid, n = _step(p), p.get("person"), p.get("n")
    ks = _slots(app, pid, _person(app, pid, people_births.times(app)), step).get(n if type(n) is int else None)
    if not ks:
        raise GrowError("Z tohohle věku tu žádná fotka není")
    if do == "more":
        return {"photos": [{x: k[x] for x in ("id", "box", "s", "odd")} for k in ks], "on": _cell(ks, _picked().get(pid, ()))["id"]}
    ids = {k["id"] for k in ks}
    if do == "pick" and (type(p.get("id")) is not int or p["id"] not in ids):
        raise GrowError("Tahle fotka do tohohle věku nepatří")
    with LOCK:
        data = load()
        if do == "pick":
            data[pid] = [i for i in data.get(pid, ()) if i != p["id"]] + [p["id"]]
        else:
            data[pid] = [i for i in data.get(pid, ()) if i not in ids]
        _save(app, data)
    return {"cell": _cell(ks, data[pid])}


def post(app, path, p):
    if path != "/api/growing":
        return None
    if not app.CAT:
        raise GrowError("Katalog ještě není stažený")
    return act(app, p)
