# -*- coding: utf-8 -*-
"""
Hledani vetou: kdo, v kolika letech, kdy, kde a co na fotce je. "Anicka ve 3 letech na plazi"

Dotaz cte find_query.py, fotky podle lidi, veku, doby a mista vybira photo_rule.py a obsah ai_search.py. Tady se to spoji a navic se tu drzi
prezdivky lidi (i "dcera" nebo "vnuk"). Monument prezdivky nezna, proto lezi jen v nicks.json jako radky [osoba, [prezdivky], cas v ms];
plati nejnovejsi radek, takze seznam z telefonu jde pripojit slozenim dohromady. Stejnou prezdivku smi mit vic lidi, pak se hleda kterykoli.
"""
import json, os, time

import ai_search, find_query, people_births, photo_rule
from find_page import JS

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nicks.json")       # git ho ignoruje, jsou to soukrome udaje
MOST_NICKS, LONGEST = 20, 60
WEAK_FLOOR, WEAK_MOST, STRONG_MOST = 1.0, 60, 300       # slabsi shody obrazu se ukazou zvlast; vybrane fotky uz zuzil clovek a vek
_read = {}                  # naposledy prectena podoba souboru
_world = {}                 # lide, mista a stitky pro aktualni stav knihovny


class FindError(ValueError):
    pass


# ======================= prezdivky =======================
def _names(v):
    """Uklizene prezdivky bez opakovani."""
    if not isinstance(v, list) or not all(isinstance(n, str) for n in v):
        raise FindError("Neplatná přezdívka")
    out = {}
    for n in (" ".join(n.split())[:LONGEST] for n in v):
        if find_query.words(n):
            out.setdefault(find_query.fold(n), n)
    return list(out.values())[:MOST_NICKS]


def _row(r):
    return (isinstance(r, list) and len(r) == 3 and type(r[0]) is int and r[0] > 0 and type(r[2]) is int and 0 < r[2] < 1 << 53 and
            isinstance(r[1], list) and len(r[1]) <= MOST_NICKS and all(isinstance(n, str) and 0 < len(n) <= LONGEST for n in r[1]))


def _all():
    """{osoba: (cas, [prezdivky])}; vola se se zamcenym katalogem."""
    try:
        st = os.stat(FILE)
        key = FILE, st.st_mtime_ns, st.st_size
        if _read.get("key") != key:
            with open(FILE, encoding="utf-8") as f:
                rows = json.load(f)["nicks"]
            if not all(map(_row, rows)):
                raise ValueError
            _read.update(key=key, nicks={p: (at, n) for p, n, at in rows})
        return dict(_read["nicks"])
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise FindError("Soubor nicks.json je poškozený, přezdívky teď nejde uložit") from e


def _save(app, rows):
    app.write_atomic(FILE, json.dumps({"nicks": [[p, n, at] for p, (at, n) in rows.items()]}, ensure_ascii=False, separators=(",", ":")))


def nicks(app):
    """{osoba: [prezdivky]}; poskozeny soubor nesmi hledani shodit."""
    with app.LOCK:
        try:
            return {p: n for p, (_, n) in _all().items() if n}
        except FindError as e:
            print("People:", e)
            return {}


def put(app, person, names, more=False):
    """Ulozi prezdivky cloveka; more = jen pridat k tem, ktere uz ma."""
    names = _names(names)
    with app.LOCK:
        if not app.CAT or type(person) is not int or not app.CAT.tables["person"].get(person, {}).get("name"):
            raise FindError("Tenhle člověk už mezi lidmi není")
        rows = _all()
        at, old = rows.get(person, (0, []))
        if more:
            names = _names(old + names)
        if names != old:
            rows[person] = max(int(time.time() * 1000), at + 1), names
            _save(app, rows)


def move(app, old, new):
    """Lide se sloucili; kdo zustal, dostane prezdivky vsech."""
    with app.LOCK:
        rows = _all()
        gone = [p for p in old if p != new and p in rows]
        if gone:
            at, names = rows.get(new, (0, []))
            for p in gone:
                was, more = rows[p]
                names, at = names + more, max(at, was)
                rows[p] = max(int(time.time() * 1000), was + 1), []       # prazdny radek, aby se z telefonu nevratily
            rows[new] = max(int(time.time() * 1000), at + 1), _names(names)
            _save(app, rows)


def share(app, rows):
    """Slozi prezdivky z telefonu s temi zdejsimi, novejsi plati, a vrati je."""
    with app.LOCK:
        mine = _all()
        was = dict(mine)
        for p, names, at in filter(_row, rows):
            if at > mine.get(p, (0, None))[0]:
                mine[p] = at, _names(names)
        if mine != was:
            _save(app, mine)
        return [[p, n, at] for p, (at, n) in mine.items()]


# ======================= co je v knihovne =======================
def _places(app):
    """{nazev v kterekoli reci: [{c, n}]} pro photo_rule; zeme je cela, n je None."""
    known, place_of = app.view_places()
    at = {}
    for c in app.CAT.tables["content"].values():        # ktere misto filtru patri ke ktere poloze zarizeni
        if c["id"] in place_of and c.get("location_id") not in at:
            at[c.get("location_id")] = place_of[c["id"]]
    out = {}
    for p in known:
        out.setdefault(p["c"], {})[p["c"], None] = 1
        out.setdefault(p["n"], {})[p["c"], p["n"]] = 1
    for lid, (_, _, city, county, state, country) in app.place_names(app.CAT).items():
        if lid in at:
            p = known[at[lid]]
            for part in (city, county, state, country):
                for _, name in part:
                    if name:
                        out.setdefault(name, {})[(p["c"], None) if part is country else (p["c"], p["n"])] = 1
    for odd in ("Jinde", "Neznámá země"):
        out.pop(odd, None)
    return {name: [{"c": c, "n": n} for c, n in list(v)[:photo_rule.MOST]] for name, v in out.items() if len(name) > 2}


def world(app):
    """(find_query.World, knihovna); pripravi se jednou pro kazdy stav knihovny a prezdivek."""
    with app.LOCK:
        lib, names = app.view_library(), nicks(app)
        if _world.get("lib") is not lib or _world.get("nicks") != names:
            tags = [t["name"] for t in lib["tags"]]
            made = find_query.World([{"id": p["id"], "name": p["name"], "n": len(p["ids"]), "nicks": names.get(p["id"])} for p in lib["people"]], _places(app), tags)
            by = {}
            for w in {w for t in tags for w in find_query.words(t)}:
                for f in find_query.forms(w):
                    by.setdefault(f, set()).add(w)
            _world.update(lib=lib, nicks=names, world=made, tags=by)
        return _world["world"], lib


# ======================= dotaz =======================
def _spans(parts):
    """Obdobi z casti dotazu: co se prekryva, plati najednou ("od 2015" a "do 2018"), jinak staci jedno ("2019 2021")."""
    out = []
    for p in parts:
        a, b = p.get("from") or "0001-01-01", p.get("to") or "9999-12-31"
        both = [(max(a, x), min(b, y)) for x, y in out if max(a, x) <= min(b, y)]
        out = both or out + [(a, b)]
    return [dict(({"from": a} if a > "0001-01-01" else {}), **({"to": b} if b < "9999-12-31" else {})) for a, b in out] or [{}]


def _rules(parts, born, lib):
    """Pravidla pro photo_rule, staci splnit jedno. Ke kazde casti s vekem doplni "people" a "unborn" (komu chybi narozeniny)."""
    rule = {"all": [], "not": [], "ages": [], "birthdays": [], "places": [], "months": []}
    dates, days = [], []
    for p in parts:
        kind = p["kind"]
        if kind == "person":
            ids = p["ids"][:photo_rule.MOST]
            if p.get("not"):
                rule["not"] += ids
            else:
                rule["all"].append(ids[0] if len(ids) == 1 else ids)
        elif kind in ("age", "birthday"):
            whose = [x["id"] for x in lib["people"]] if p["of"] is None else parts[p["of"]]["ids"]
            p["people"] = [i for i in whose if i in born][:photo_rule.MOST]
            p["unborn"] = [] if p["of"] is None else [i for i in whose if i not in born]
            if p["people"]:
                rule["ages" if kind == "age" else "birthdays"].append(dict({"people": p["people"]}, **({"from": p["from"], "to": p["to"]} if kind == "age" else {"n": p["n"]})))
        elif kind == "date":
            if "months" in p:
                rule["months"] += p["months"]
            elif "days" in p:
                days.append(p["days"])
            else:
                dates.append(p)
        elif kind == "place":
            mine, old = p.pop("value"), rule["places"]
            # "v Chorvatsku v Rovinji" je Rovinj, "v Praze a v Brne" obe mesta
            inside = [x for x in mine if x in old or {"c": x["c"], "n": None} in old] + [x for x in old if {"c": x["c"], "n": None} in mine and x not in mine]
            rule["places"] = (inside or old + mine)[:photo_rule.MOST]
        elif kind == "type":
            rule["kind"] = p["value"]
        elif kind == "fav":
            rule["fav"] = True
    rule = {k: v for k, v in rule.items() if v != []}
    return [dict(rule, **span, **({"days": d} if d else {})) for span in _spans(dates) for d in days or [None]]


def ask(app, q):
    """(vysledek porozumeni, [id odpovidajicich polozek od nejnovejsich] nebo None, kdyz dotaz nikoho a nic neurcuje)"""
    made, lib = world(app)
    got = find_query.understand(q, made)
    got.update(q=q, rule=None)
    if not got["parts"]:
        return got, None
    rules = _rules(got["parts"], people_births.days(app), lib)
    if not any(rules):          # treba jen vek bez narozenin: zuzit neni cim
        return got, None
    hits = [photo_rule.find(app, r)["ids"] for r in rules]
    if len(rules) == 1:
        got["rule"] = dict(rules[0], **({"text": got["content"]} if got["content"] else {}))
        return got, hits[0]
    some = set().union(*hits)
    return got, [i["id"] for i in lib["items"] if i["id"] in some]


def _named(app, content, ids):
    """Polozky, u kterych jsou vsechna slova obsahu v nazvu, miste, stitku nebo jmene."""
    tags, need = _world.get("tags", {}), []
    for w in find_query.words(content):
        if w not in find_query.PREP | find_query.JOIN:
            need.append([" " + x for x in {w, ai_search.stem(w)} | tags.get(w, set())])
    if not need:
        return []
    return [cid for cid, blob in app.view_search_index() if cid in ids and all(any(x in blob for x in some) for some in need)]


def find(app, q):
    """Vse krome podoby obrazu, na tu se ceka zvlast (look). Bez casti v dotazu ma stranka hledat postaru."""
    q = q.strip()[:300]
    if not app.CAT or not q:
        return {"q": q, "parts": [], "content": q, "hints": [], "rule": None}
    got, ids = ask(app, q)
    if not got["parts"]:
        return got
    if ids is None:
        ids = [i["id"] for i in app.view_library()["items"]]
    got["ids"] = ids
    if got["content"]:
        mine = set(ids)
        text = ai_search.find_text(got["content"])
        got.update(named=_named(app, got["content"], mine), text=[r for r in text["text"] if r["id"] in mine], speech=[r for r in text["speech"] if r["id"] in mine])
    return got


def look(app, q, lang=""):
    """Polozky, ktere splni zbytek dotazu a vypadaji jako obsah: {"hits": [[id, shoda, cas]], "weak": [...]}"""
    if not app.CAT:
        return {"hits": [], "weak": []}
    got, ids = ask(app, q.strip()[:300])
    if not got["parts"] or not got["content"]:
        return {"hits": [], "weak": []}
    hits = ai_search.find_look(got["content"], lang, ids=ids)
    return {"hits": [h for h in hits if h[1] >= ai_search.LOOK_FLOOR][:STRONG_MOST], "weak": [h for h in hits if WEAK_FLOOR <= h[1] < ai_search.LOOK_FLOOR][:WEAK_MOST]}


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/find.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/find":
        return "application/json", find(app, q.get("q", ""))
    if path == "/api/find_look":
        return "application/json", look(app, q.get("q", ""), q.get("lang", "")[:5])
    if path == "/api/nicks":
        return "application/json", {"nicks": nicks(app)}
    return None


def post(app, path, p):
    if path != "/api/nicks":
        return None
    put(app, p.get("person"), p.get("nicks"), p.get("more") is True)
    return {"ok": True}
