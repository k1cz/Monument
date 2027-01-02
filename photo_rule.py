# -*- coding: utf-8 -*-
"""
Vyber fotek podle pravidla. Pouzivaji ho chytra alba (smart_albums.py) i hledani vetou, aby oboji nachazelo totez.

Pravidlo je slovnik, kazdy klic je nepovinny a plati vsechny najednou:
  all        [osoba nebo [osoby, staci jedna z nich]]  vsichni musi byt na fotce
  any, not   [osoby]                           aspon jeden z nich / nikdo z nich
  only       True                              nikdo jiny pojmenovany na fotce neni
  ages       [{people: [osoby], from, to}]     nekdo z nich na fotce je a je mu tolik dokoncenych mesicu, vcetne obou mezi; null = bez meze
  birthdays  [{people: [osoby], n}]            kolem n-tych narozenin nekoho z nich, n null = kterychkoli
  from, to   "RRRR-MM-DD"                      vcetne obou dni
  months     [1 az 12]                         v kterymkoli roce
  days       ["MM-DD", "MM-DD"]                od do v kterymkoli roce, smi pres Novy rok
  places     [{c: zeme, n: misto nebo null}]   aspon jedno z nich
  tags       [nazev]                           vsechny
  cams       [id]                              aspon jeden fotoaparat
  kind       "photo" / "video"
  fav, album True / False                      oblibene; je v nejakem albu
  user       id vlastnika
  text, lang, strict                           co na fotce je, hleda se v indexu obsahu; strict 1 volne az 3 prisne

Cist obsah znamena chvili pocitat na karte. Delane je to proto v pozadi a vysledek se pamatuje, do te doby je ve "waiting" proc neni hotovo.
"""
import bisect, datetime, hashlib, json, os, re, threading, time

import ai_env, ai_search, people_births, safe_file

DAY = 86400
BEFORE, AFTER = 3, 10       # dny kolem narozenin, kdy se jeste slavi
FLOORS = {1: ai_search.LOOK_FLOOR, 2: 3.0, 3: 3.5}     # strict -> o kolik odchylek nad prumerem knihovny musi shoda byt
REDO = 600                  # s: behem indexovani se obsah znovu nehleda casteji
RETRY = 120                 # s: po chybe
REMEMBER = 200              # kolik vysledku obsahu si pamatovat
MOST = 200                  # polozek v jednom seznamu pravidla

_cond = threading.Condition()
_state = {"file": None, "known": {}, "queue": {}, "failed": {}, "thread": None}
_views = {}                 # vysledky pro aktualni stav katalogu


class RuleError(ValueError):
    pass


# ======================= pravidlo =======================
def _people(v, least=1):
    if not isinstance(v, list) or not least <= len(v) <= MOST or not all(type(i) is int and i > 0 for i in v):
        raise RuleError("Pravidlo není v pořádku: lidé")
    return list(dict.fromkeys(v))


def _day(v):
    try:
        if len(v) != 10:
            raise ValueError
        return datetime.date.fromisoformat(v).isoformat()
    except (TypeError, ValueError):
        raise RuleError("Pravidlo není v pořádku: datum") from None


def _month_day(v):
    _day("2000-{}".format(v))
    return v


def _number(v, lo, hi, what):
    if type(v) is not int or not lo <= v <= hi:
        raise RuleError("Pravidlo není v pořádku: " + what)
    return v


def _list(v, what):
    if not isinstance(v, list) or len(v) > MOST:
        raise RuleError("Pravidlo není v pořádku: " + what)
    return v


def _age(a):
    if not isinstance(a, dict):
        raise RuleError("Pravidlo není v pořádku: věk")
    lo, hi = (None if a.get(k) is None else _number(a[k], 0, 2400, "věk") for k in ("from", "to"))
    if lo is not None and hi is not None and lo > hi:
        raise RuleError("Věk od je vyšší než věk do")
    return {"people": _whose(a), "from": lo, "to": hi}


def _whose(a):
    return _people([a["person"]] if "person" in a else a.get("people"))


def _birthday(b):
    if not isinstance(b, dict):
        raise RuleError("Pravidlo není v pořádku: narozeniny")
    return {"people": _whose(b), "n": None if b.get("n") is None else _number(b["n"], 0, 150, "narozeniny")}


def _place(p):
    if not isinstance(p, dict) or not isinstance(p.get("c"), str) or not p["c"] or not isinstance(p.get("n"), (str, type(None))):
        raise RuleError("Pravidlo není v pořádku: místo")
    return {"c": p["c"][:200], "n": (p.get("n") or None) and p["n"][:200]}


def _words(v, most=300):
    if not isinstance(v, str) or len(v) > most:
        raise RuleError("Pravidlo není v pořádku: text")
    return " ".join(v.split())


def clean(app, rule):
    """Zkontrolovane pravidlo bez prazdnych klicu, vzdy ve stejnem tvaru."""
    if not isinstance(rule, dict):
        raise RuleError("Chybí pravidlo")
    known = {
        "all": lambda v: [_people(e) if isinstance(e, list) else _people([e])[0] for e in _list(v, "lidé")],
        "any": _people, "not": _people, "only": lambda v: bool(v),
        "ages": lambda v: [_age(a) for a in _list(v, "věk")], "birthdays": lambda v: [_birthday(b) for b in _list(v, "narozeniny")],
        "from": _day, "to": _day, "months": lambda v: sorted({_number(m, 1, 12, "měsíce") for m in _list(v, "měsíce")}),
        "days": lambda v: [_month_day(d) for d in _list(v, "datum")],
        "places": lambda v: [_place(p) for p in _list(v, "místo")], "tags": lambda v: [_words(x) for x in _list(v, "text")],
        "cams": _people, "kind": lambda v: v, "fav": bool, "album": bool, "user": lambda v: _people([v])[0],
        "text": _words, "lang": lambda v: _words(v, 5), "strict": lambda v: _number(v, 1, 3, "přísnost")}
    odd = set(rule) - set(known)
    if odd:
        raise RuleError("Pravidlo není v pořádku: " + ", ".join(sorted(map(str, odd))))
    out = {k: known[k](rule[k]) for k in known if rule.get(k) is not None and rule[k] != [] and rule[k] != ""}
    if out.get("kind", "photo") not in ("photo", "video") or len(out.get("days", "ab")) != 2:
        raise RuleError("Pravidlo není v pořádku")
    if "from" in out and "to" in out and out["from"] > out["to"]:
        raise RuleError("Datum od je pozdější než datum do")
    if "only" in out and (not out["only"] or not {"all", "any", "ages"} & set(out)):
        del out["only"]         # "nikdo jiny" bez "kdo" by znamenalo fotky bez lidi
    if not out.get("text"):
        for k in ("text", "lang", "strict"):
            out.pop(k, None)
    return out


def people(rule):
    """Vsechny osoby, ktere pravidlo jmenuje (pravidlo po clean())."""
    out = [i for e in rule.get("all", ()) for i in (e if isinstance(e, list) else [e])] + rule.get("any", []) + rule.get("not", [])
    return list(dict.fromkeys(out + [i for a in rule.get("ages", []) + rule.get("birthdays", []) for i in a["people"]]))


def move_people(rule, old, new):
    """Totez pravidlo po slouceni osob old do new."""
    def one(i):
        return new if i in old else i

    def many(v):
        return list(dict.fromkeys(map(one, v)))
    out = dict(rule)
    if "all" in rule:
        out["all"] = []
        for e in rule["all"]:
            e = many(e) if isinstance(e, list) else one(e)
            e = e[0] if isinstance(e, list) and len(e) == 1 else e
            if e not in out["all"]:
                out["all"].append(e)
    for k in ("any", "not"):
        if k in rule:
            out[k] = many(rule[k])
    for k in ("ages", "birthdays"):
        if k in rule:
            out[k] = [dict(a, people=many(a["people"])) for a in rule[k]]
    return out


# ======================= cas =======================
def _seconds(d):
    return people_births._seconds(d.isoformat())


def _later(born, months):
    """Den, kdy je nekomu tolik mesicu; kdo se narodil 29. 2., ma v beznem roce narozeniny 1. 3."""
    y, m = divmod(born.year * 12 + born.month - 1 + months, 12)
    try:
        return datetime.date(y, m + 1, born.day)
    except ValueError:
        return datetime.date(y + (m == 11), (m + 1) % 12 + 1, 1)


def _span(born, a):
    """Od kdy do kdy (bez konce) je cloveku tolik, kolik rika pravidlo."""
    return _seconds(_later(born, a["from"] or 0)), float("inf") if a["to"] is None else _seconds(_later(born, a["to"] + 1))


def _parties(born, n, until):
    out = []
    for k in range(1, 151) if n is None else (n,):
        at = _seconds(_later(born, 12 * k))
        if at > until:
            break
        out.append((at - BEFORE * DAY, at + (AFTER + 1) * DAY))
    return out


def _within(spans, s):
    k = bisect.bisect_right(spans, (s, float("inf"))) - 1
    return k >= 0 and s < spans[k][1]


# ======================= vyber =======================
def _pick(lib, born, rule):
    """(polozky, ktere splni vsechno krome obsahu, {osoby bez data narozeni})"""
    persons = {p["id"]: set(p["ids"]) for p in lib["people"]}
    on = lambda ids: set().union(*(persons.get(i, ()) for i in ids))    # noqa: E731
    need, tests, unborn = [], [], set()
    for e in rule.get("all", ()):
        need.append(on(e if isinstance(e, list) else [e]))
    if "any" in rule:
        need.append(on(rule["any"]))
    for key, spans_of in (("ages", lambda d, a: [_span(d, a)]), ("birthdays", lambda d, b: _parties(d, b["n"], time.time() + 366 * DAY))):
        for a in rule.get(key, ()):
            spans = {i: spans_of(datetime.date.fromisoformat(born[i]), a) for i in a["people"] if i in born}
            unborn |= {i for i in a["people"] if i not in born}
            if key == "ages":
                tests.append(lambda it, spans=spans: it["s"] is not None and any(it["id"] in persons.get(i, ()) and _within(v, it["s"]) for i, v in spans.items()))
            else:
                tests.append(lambda it, spans=spans: it["s"] is not None and any(_within(v, it["s"]) for v in spans.values()))
    bad = on(rule.get("not", ()))
    if rule.get("only"):
        mine = set(people({k: v for k, v in rule.items() if k != "not"}))
        bad = bad | on([i for i in persons if i not in mine])
    if bad:
        tests.append(lambda it: it["id"] not in bad)
    if "from" in rule or "to" in rule:
        lo = people_births._seconds(rule["from"]) if "from" in rule else float("-inf")
        hi = people_births._seconds(rule["to"]) + DAY if "to" in rule else float("inf")
        tests.append(lambda it: it["s"] is not None and lo <= it["s"] < hi)
    if "months" in rule or "days" in rule:
        months, (a, b) = set(rule.get("months", range(1, 13))), rule.get("days", ("01-01", "12-31"))

        def season(it):
            if it["s"] is None:
                return False
            t = time.gmtime(it["s"])
            d = "{:02d}-{:02d}".format(t.tm_mon, t.tm_mday)
            return t.tm_mon in months and (a <= d <= b if a <= b else d >= a or d <= b)
        tests.append(season)
    if "places" in rule:
        want = {(p["c"], p["n"]) for p in rule["places"]}
        ok = {k for k, p in enumerate(lib["places"]) if (p["c"], None) in want or (p["c"], p["n"]) in want}
        tests.append(lambda it: it.get("p") in ok)
    if "tags" in rule:
        number = {x["name"]: x["id"] for x in lib["tags"]}
        tags = {number.get(x, -1) for x in rule["tags"]}
        tests.append(lambda it: tags <= set(it.get("t", ())))
    if "cams" in rule:
        cams = set(rule["cams"])
        tests.append(lambda it: it.get("c") in cams)
    if "kind" in rule:
        tests.append(lambda it: bool(it.get("v")) == (rule["kind"] == "video"))
    if "fav" in rule:
        tests.append(lambda it: bool(it.get("fav")) == rule["fav"])
    if "album" in rule:
        inside = {i for a in lib["albums"] for i in a["ids"]}
        tests.append(lambda it: (it["id"] in inside) == rule["album"])
    if "user" in rule:
        tests.append(lambda it: it["u"] == rule["user"])
    need = set.intersection(*need) if need else None
    return [it["id"] for it in lib["items"] if (need is None or it["id"] in need) and all(f(it) for f in tests)], unborn


def find(app, rule, wait=0):
    """{"ids": od nejnovejsich, "waiting": None nebo proc vysledek neni uplny, "unborn": osoby bez data narozeni, "gone": osoby, ktere uz mezi lidmi nejsou}

    waiting: "catalog" | "person" (nekdo z pravidla uz mezi lidmi neni) | "birth" (chybi datum narozeni) | "ai" (obsah neni cim hledat) |
    "content" (obsah se prave hleda) | "failed" (hledani obsahu se nepovedlo, zkusi se znovu). wait = kolik sekund smi na obsah pockat."""
    rule = clean(app, rule)
    with app.LOCK:
        if not app.CAT:
            return {"ids": [], "waiting": "catalog", "unborn": [], "gone": []}
        lib, born = app.view_library(), people_births.days(app)
    text, years = ai_search.split_years(rule.get("text", ""))       # letopocet v textu znamena rok fotky, stejne jako v hledani
    plain = {k: v for k, v in rule.items() if k not in ("text", "lang", "strict")}
    key = json.dumps([plain, years], sort_keys=True)
    with _cond:
        if _views.get("lib") is not lib or _views.get("born") != born:
            _views.clear()
            _views.update(lib=lib, born=born, out={})
        got = _views["out"].get(key)
        cache = _views["out"]
    if not got:
        ids, unborn = _pick(lib, born, plain)
        if years:
            when = {it["id"]: it["s"] for it in lib["items"]}
            ids = [i for i in ids if when[i] is not None and time.gmtime(when[i]).tm_year in years]
        got = cache[key] = ids, sorted(unborn)
    ids, unborn = got
    gone = sorted(set(people(rule)) - {p["id"] for p in lib["people"]})
    out = {"ids": list(ids), "waiting": "person" if gone else "birth" if unborn else None, "unborn": unborn, "gone": gone}
    if text and ids:
        hits, why = _content(text, rule.get("lang", ""), FLOORS[rule.get("strict", 2)], ids, key, wait)
        out["ids"] = [i for i in ids if i in hits]
        out["waiting"] = out["waiting"] or why
    return out


# ======================= obsah =======================
def _version():
    """Zmeni se, kdykoli v indexu neco pribude nebo se v nem neco predela; None = index neni."""
    if not ai_search.AI_CACHE or not os.path.isfile(ai_search.db_file()):
        return None
    db = ai_search.open_index(ai_search.db_file())
    try:
        return list(db.execute("SELECT (SELECT v FROM meta WHERE k='gen'), (SELECT max(id) FROM vec), (SELECT max(id) FROM txt)").fetchone())
    finally:
        db.close()


def _load():
    """Zapamatovane vysledky obsahu prezivaji restart, aby se kvuli otevreni alba nemusel nacitat model."""
    path = os.path.join(ai_search.AI_CACHE, "rules.json")
    if _state["file"] != path:
        known = {}
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            if all({"v", "of", "at", "look", "text"} <= set(e) for e in data.values()):
                known = data
        except (OSError, ValueError, AttributeError, TypeError):
            pass            # je to jen cache
        _state.update(file=path, known=known, queue={}, failed={})
    return _state["known"]


def _content(text, lang, floor, ids, key, wait):
    """({polozky odpovidajici textu}, proc to neni uplne)"""
    version = _version()
    if version is None:
        return set(), "ai"
    of = hashlib.sha1(json.dumps(sorted(ids)).encode()).hexdigest()
    key = hashlib.sha1(json.dumps([text, lang, key]).encode()).hexdigest()
    with _cond:
        e = _load().get(key)
        # jine fotky v zadani znamenaji hledat hned, nove zaindexovane az po chvili
        fresh = e and e["of"] == of and (e["v"] == version or 0 <= time.time() - e["at"] < REDO)
        if not fresh and time.time() - _state["failed"].get(key, -RETRY) >= RETRY:
            _state["queue"][key] = text, lang, list(ids), of, version
            if not _state["thread"]:
                _state["thread"] = threading.Thread(target=_work, daemon=True)
                _state["thread"].start()
            _cond.notify_all()
            end = time.time() + wait
            while key in _state["queue"] and time.time() < end:
                _cond.wait(max(0.01, end - time.time()))
            e = _state["known"].get(key)
            fresh = e and key not in _state["queue"] and key not in _state["failed"]
        why = None if fresh else "failed" if key in _state["failed"] and key not in _state["queue"] else "content"
        if e:
            e["used"] = time.time()
        if not why and not ai_env.ai_ready():
            why = "ai"          # text a rec se najdou i bez modelu obrazu
        return ({i for i, s in e["look"] if s >= floor} | set(e["text"]) if e else set()), why


def _work():
    """Jediny hleda obsah, jeden dotaz po druhem."""
    while True:
        with _cond:
            if not _state["queue"] and not _cond.wait_for(lambda: _state["queue"], 60):
                _state["thread"] = None
                return
            key, job = next(iter(_state["queue"].items()))
        text, lang, ids, of, version = job
        try:
            want = set(ids)
            found = ai_search.find_text(text)
            look = ai_search.find_look(text, lang, ids=ids) if ai_env.ai_ready() else []
            e = {"v": version, "of": of, "at": time.time(), "used": time.time(), "look": [[h[0], h[1]] for h in look if h[1] >= ai_search.LOOK_FLOOR],
                 "text": sorted({r["id"] for k in ("text", "speech") for r in found[k]} & want)}
        except Exception as x:      # noqa: BLE001, vlakno musi prezit cokoli
            print("Smart albums:", x)
            e = None
        with _cond:
            if _state["queue"].get(key) is job:     # mezitim se mohlo zacit ptat na jine fotky
                del _state["queue"][key]
            if e:
                known = _state["known"]
                known[key] = e
                _state["failed"].pop(key, None)
                for k in sorted(known, key=lambda k: -known[k].get("used", 0))[REMEMBER:]:
                    del known[k]
                _save()
            else:
                _state["failed"][key] = time.time()
            _cond.notify_all()


def _save():
    try:
        safe_file.write(_state["file"], json.dumps(_state["known"], separators=(",", ":")))
    except OSError as e:
        print("Smart albums:", e)


def post(app, path, p):
    if path == "/api/rule":
        return find(app, p.get("rule"))
    return None
