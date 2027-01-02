# -*- coding: utf-8 -*-
"""
Narozeniny, obliceje sloucene u cloveka a kontrola, jestli k nemu patri.

Podezrele jsou potvrzene obliceje, ktere
  - jsou na fotce z doby, kdy clovek jeste nebyl na svete (to rekne katalog sam),
  - jsou podobnejsi nekomu jinemu, typicky sourozenci ve stejnem veku,
  - se nepodobaji ostatnim fotkam sveho cloveka a nikomu jinemu znamemu taky ne,
  - vypadaji na jiny vek, nez jaky mel podle data fotky; pak byva spatne datum.
Podobu pocita people_match.py, jen z nahledu, ktere uz v pocitaci jsou. Kolik jich chybi, se jen rekne.
Sama kontrola nic nemeni, o kazdem obliceji rozhoduje clovek.
"""
import collections, time

import people_births, people_hidden, people_marks, people_match, studio_log
from people_ages_page import JS     # noqa: F401, bere si ho monument_studio.py

DAY = 86400
WHOLE, MOSTLY = 30, 0.8     # oblicej az v tolika fotkach se bere cely, i kdyz se prohledlo jen par z nich; kolik z nich musi nesedet
LATE = 1, 2, 3              # s: kdy se podivat, jestli uz Monument zmenu propsal
MOST = 2000                 # kolik obliceju nebo fotek v jednom pokynu


class AgeError(ValueError):
    pass


def _numbers(v):
    if not isinstance(v, list) or not 0 < len(v) <= MOST or not all(type(i) is int and i > 0 for i in v):
        raise AgeError("Nejsou vybrané žádné obličeje")
    return list(dict.fromkeys(v))


def _named(app, pid):
    p = app.CAT.tables["person"].get(pid) if app.CAT and type(pid) is int else None
    if not p or not p.get("name"):
        raise AgeError("Tenhle člověk už mezi lidmi není")
    return pid


def _rows(app, pid=None):
    """Potvrzene obliceje pojmenovanych lidi na fotkach, ktere nejsou v kosi: [(radek, osoba)]; volat pod app.LOCK."""
    live, people = {i["id"] for i in app.view_library()["items"]}, {k for k, p in app.CAT.tables["person"].items() if p.get("name")}
    return [(r, p) for r, p, ok in app.face_links(app.CAT) if ok and p in people and (pid is None or p == pid) and r.get("content_id") in live]


def _when(app, r):
    return app.shot_time(app.CAT.tables["content"][r["content_id"]])


def _sample(app, r):
    return dict(app.face_box(r), s=_when(app, r))


def _result(app):
    """Vysledek posledni kontroly ({id: radek}, {id: naskok jineho}) bez obliceju, ktere od te doby patri nekomu jinemu."""
    got = people_match.matcher(app).checked
    if not got or not app.CAT:
        return {}, {}
    now = {r["id"]: p for r, p in _rows(app) if got["whom"].get(r["id"]) == p}
    return {r[0]: r[1:] for r in got["rows"] if r[0] in now}, {int(i): g for i, g in got["gaps"].items() if int(i) in now}


def suspicious(app):
    """Podezrele obliceje, nejjistejsi prvni. Co clovek mezitim potvrdil, opravil nebo presunul, tu uz neni."""
    with app.LOCK:
        judged, gaps = _result(app)
        rows, table, born, fine = _rows(app), app.CAT.tables["facecontent"], people_births.times(app), people_births.fine(app)
        count, seen, mine, found = collections.Counter(), collections.Counter(), {}, {}
        for r, pid in rows:
            key = pid, r.get("face_id") or -r["id"]
            count[key] += 1
            seen[key] += r["id"] in gaps
            mine[r["id"]] = r, pid, key
        for i, (r, pid, key) in mine.items():
            if (pid, r["content_id"]) in fine:
                continue
            gap, other, sure, looks, own, ref, odd = judged.get(i, (0, 0, 0, None, 0, 0, 0))
            t = _when(app, r)
            before = pid in born and t is not None and t < born[pid] - DAY
            if other and (not app.CAT.tables["person"].get(other, {}).get("name") or t is not None and other in born and t < born[other] - DAY):
                other = sure = 0
            if before or other or odd or looks is not None and pid in born:
                found.setdefault(key, []).append((r, before, other, sure, looks, gap, own, ref, odd))
        out = []
        for (pid, face), hits in found.items():
            others = collections.Counter(h[2] for h in hits if h[2])
            other = others.most_common(1)[0][0] if others else 0
            if len(others) > 1:         # v jednom obliceji je vic cizich lidi: po jednom, na zbytek prijde rada potom
                hits = [h for h in hits if h[2] == other]
            ids = list(dict.fromkeys(h[0]["content_id"] for h in hits))
            n, before = count[pid, face], [h for h in hits if h[1]]
            looked = n if len(before) == len(hits) else max(seen[pid, face], len(hits))
            best = max(hits, key=lambda h: (bool(h[3]), h[8], h[5], app.face_area(h[0])))
            looks = sorted(h[4] for h in hits if h[4] is not None)
            ref = next((h[7] for h in [best] + hits if h[2] == other and h[7]), 0) if other else 0
            own, ref = (table.get(i) if i in mine or i == ref else None for i in (best[6], ref))
            out.append({"person": pid, "face": face if face > 0 else None, "ids": ids, "n": n,
                        "whole": face > 0 and (len(ids) >= n or len(hits) >= MOSTLY * looked and (n <= WHOLE or 2 * looked >= n)),
                        "before": bool(before), "other": other, "odd": not other and any(h[8] for h in hits), "sure": bool(before) or any(h[3] or h[8] == 2 for h in hits), "gap": best[5],
                        "looks": looks[len(looks) // 2] if looks else None, "at": _sample(app, best[0]),
                        "own": own and _sample(app, own), "ref": ref and _sample(app, ref)})
        out.sort(key=lambda x: (not x["sure"], not x["before"], not x["other"], not x["odd"], -x["gap"], -x["n"]))
        return out


def faces(app, pid):
    """Vsechny obliceje sloucene u cloveka, kazdy s jednou ukazkou, pokud mozno takovou, jejiz nahled uz v pocitaci je."""
    m = people_match.matcher(app)
    with app.LOCK:
        by, gaps, have = collections.defaultdict(list), _result(app)[1], m._have()
        odd = {(x["person"], x["face"]) for x in suspicious(app)}
        for r, _ in _rows(app, _named(app, pid)):
            by[r.get("face_id") or -r["id"]].append(r)
        out = []
        for f, rs in by.items():
            g = [gaps[r["id"]] for r in rs if r["id"] in gaps]
            out.append(dict(_sample(app, max(rs, key=lambda r: (r["content_id"] in have, app.face_area(r)))), f=f if f > 0 else None,
                            n=len({r["content_id"] for r in rs}), y=app.years(rs), gap=round(sum(g) / len(g), 3) if g else None, odd=f > 0 and (pid, f) in odd))
        return sorted(out, key=lambda x: (x["s"] is None, -(x["s"] or 0)))


def photos(app, pid, face):
    """Vsechny fotky jednoho obliceje."""
    with app.LOCK:
        odd = {i for x in suspicious(app) if (x["person"], x["face"]) == (pid, face) for i in x["ids"]}
        out = {r["content_id"]: dict(_sample(app, r), odd=r["content_id"] in odd) for r, _ in _rows(app, _named(app, pid)) if r.get("face_id") == face}
        return sorted(out.values(), key=lambda x: (x["s"] is None, -(x["s"] or 0)))


def state(app, start=False):
    """Stav kontroly a podezrele obliceje."""
    m = people_match.matcher(app)
    out = m.check(start)
    if not out["ready"]:
        out["setup"] = dict(m.setup, can=people_match.installed())
    got = m.checked
    if not app.CAT:
        return dict(out, items=[], people={})
    with app.LOCK:
        n, seen, gaps = collections.Counter(), collections.Counter(), _result(app)[1]
        for r, pid in _rows(app):
            n[pid] += 1
            seen[pid] += r["id"] in gaps
    return dict(out, items=suspicious(app), at=got and got["at"], people={p: [seen[p], n[p]] for p in n})


# ======================= zmeny =======================
def _still(app, pid, faces):
    with app.LOCK:
        table = app.CAT.tables["face"]
        return [f for f in faces if table.get(f, {}).get("person_id") == pid and table[f].get("status") == app.FACE_CONFIRMED]


def _take_photos(app, pid, cids, to, whose):
    """Odebere fotky od cloveka a u toho praveho na nich udela nasi znacku: oblicej na jedne fotce Monument presunout neumi."""
    with app.LOCK:          # kdyz je na fotce jeste druhy oblicej tehoz cloveka, Monument odebere oba
        twice = {r["content_id"] for r, _ in _rows(app, pid) if r["content_id"] in cids and not whose(r)}
    out = app.run_op({"op": "person_remove", "person": pid, "ids": cids})
    if twice:
        people_marks.put(app, [(pid, c) for c in twice], True)
    if to:
        with app.LOCK:
            have = {r["content_id"] for r, _ in _rows(app, to)}
        people_marks.put(app, [(to, c) for c in cids if c not in have], True)
    return out


def change(app, p):
    """Oblicej k cloveku nepatri. {"person", "to": komu patri, nebo nic, "faces": cele obliceje} nebo {"person", "to", "face", "ids": jen tyhle fotky}.

    Vrati {"ok", "marked": u kolika fotek je noveho cloveka videt jen ve Studiu a v appce, "warning"}."""
    to = p.get("to") or None
    with app.LOCK:
        pid = _named(app, p.get("person"))
        if to is not None and _named(app, to) == pid:
            raise AgeError("Tenhle člověk už to je")
        rows = [r for r, _ in _rows(app, pid)]
        if "faces" in p:
            want, ids = set(_numbers(p["faces"])), None
            want &= {r.get("face_id") for r in rows}
        else:
            ids, face = set(_numbers(p.get("ids"))), p.get("face")
            hit = [r for r in rows if r["content_id"] in ids and (face is None or r.get("face_id") == face)]
            ids = {r["content_id"] for r in hit}
            # kdyz jde o vsechny fotky obliceje, presune se cely
            want = {face} if face and ids and ids >= {r["content_id"] for r in rows if r.get("face_id") == face} else set()
        if not want and not ids:
            raise AgeError("Tenhle obličej už k člověku nepatří")
        cids = {f: sorted({r["content_id"] for r in rows if r.get("face_id") == f}) for f in want}
    out, marked, want = {"ok": True}, 0, sorted(want)
    if not want:
        got = _take_photos(app, pid, sorted(ids), to, lambda r: face is None or r.get("face_id") == face)
        return dict(got, marked=len(ids) if to else 0)
    refused = False
    try:
        out.update(app.run_op({"op": "person_add", "person": to, "accept": want} if to else {"op": "person_review", "person": pid, "accept": [], "reject": want}))
    except app.OpError as e:        # potvrzeny oblicej Monument takhle presunout nemusi; zbyva odebrat jeho fotky
        studio_log.note("device", "Moving a confirmed face: {}".format(e), ("ages", "move"))
        refused = True
    refused = refused or bool(out.pop("warning", None))     # rika jen, ze to Monument neprijal, a to resi dalsi krok
    left = _still(app, pid, want)
    for delay in LATE if not refused else ():       # prijal to, jen se zmena jeste nemusela propsat
        if not left:
            break
        time.sleep(delay)
        try:
            app.sync()
        except Exception:       # jestli to plati, se ted nevi, tak nic dalsiho neposilat
            return dict(out, marked=0, warning="Monument změnu přijal, ale ještě ji nepotvrdil. Zkontroluj to za chvíli.")
        left = _still(app, pid, want)
    if left:
        photos = sorted({c for f in left for c in cids[f]})
        out.update(_take_photos(app, pid, photos, to, lambda r: r.get("face_id") in left))
        marked = len(photos) if to else 0
    if not to:
        people_hidden.put(app, want, pid)       # at se tentyz oblicej u cloveka hned zase nenabidne
    return dict(out, marked=marked)


def act(app, p):
    """Spolecne pro stranku Studia i telefon."""
    do = p.get("do")
    if do == "setup":
        people_match.matcher(app).fetch()
        do = "state"
    if do == "born":
        people_births.put(app, p.get("person"), p.get("date"))
        return {"ok": True}
    if do in ("state", "start"):
        return state(app, do == "start")
    if do == "faces":
        return {"faces": faces(app, p.get("person"))}
    if do == "photos":
        return {"photos": photos(app, p.get("person"), p.get("face"))}
    if do in ("fine", "back"):
        people_births.confirm(app, [(_named(app, p.get("person")), c) for c in _numbers(p.get("ids"))], do == "fine")
        return {"ok": True}
    if do == "change":
        return change(app, p)
    raise AgeError("Neznámá akce")


def post(app, path, p):
    return act(app, p) if path == "/api/ages" else None
