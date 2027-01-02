# -*- coding: utf-8 -*-
"""
Narozeniny jednoho cloveka rok po roku a ty, ktere se blizi.

Oslava byva jindy nez narozeniny, proto se kazdy rok projdou dny kolem nich a hleda se, co na oslavu ukazuje: dort na fotce (index
hledani podle obsahu, nebo stitek Monumentu), prani v reci ci v textu, album s narozeninami v nazvu a vikend, kdy se seslo vic znamych
lidi. Je to jen odhad, takze kazdy den rekne proc tu je a clovek ho muze vyradit nebo pridat jiny; to se pamatuje v parties.json.
Ze zarizeni se nic necte a nic se do nej nezapisuje.
"""
import datetime, json, math, operator, os, sqlite3, struct, threading, time

import ai_search
import best_year
import highlights
import people_births
import photo_dates
import photo_kinds
from birthdays_page import JS       # noqa: F401, bere si ho monument_studio.py

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "parties.json")       # git ho ignoruje, jsou to soukrome udaje
# Vety, podle kterych se pozna dort; proti nim stoji vety beznych fotek z photo_kinds.py. Vektory jsou v birthday_cake.bin, po zmene vet
# se prepocitaji prikazem  ai-env\\Scripts\\python kind_worker.py cakes
CAKES = ["a birthday cake with lit candles", "a child blowing out candles on a birthday cake", "people around a table with a birthday cake",
         "a decorated birthday cake", "a photo of a cake", "a birthday party", "a child with a birthday cake"]
CAKE_FILE = os.path.join(HERE, "birthday_cake.bin")     # radek pro kazdou vetu, 1152 x float16
SHARP, SURE = 110, 0.85         # jak prudce rozhoduje rozdil v podobnosti (jako v kind_worker.py) a od jake jistoty je to dort
BEFORE, AFTER = 10, 16          # o kolik dni driv a pozdeji se jeste slavi
NIGHT = 4 * 3600                # fotky do ctyr rano patri k predchozimu vecernu
AROUND = 2 * 3600               # co je tak blizko fotky s oslavencem nebo s dortem, patri k oslave
PARTY_ALBUM = 30 * 86400        # delsi album neni z jedne oslavy, treba to, ktere vzniklo z teto stranky
SHOW = 12                       # kolik fotek z jednoho roku se ukaze
CROWD = 4                       # tolik znamych lidi pohromade vypada na oslavu
OTHERS = 3                      # o tolik dni blizsi narozeniny nekoho jineho na tychz fotkach znamenaji, ze slavi on
WISHES = ("hodne stesti zdravi", "vsechno nejlepsi", "happy birthday", "k narozeninam")
NAMES = ("narozenin", "birthday", "oslava")
LOCK = threading.Lock()
_cakes = {}                     # radek indexu: je na obrazku narozeninovy dort?
_sentences = []
_sumprod = getattr(math, "sumprod", None) or (lambda a, b: sum(map(operator.mul, a, b)))


class PartyError(ValueError):
    pass


# ======================= narozeniny =======================
def birthday(born, year):
    """Kdy se slavi v tom roce; kdo se narodil 29. unora, ma je jinak 28."""
    try:
        return born.replace(year=year)
    except ValueError:
        return datetime.date(year, 2, 28)


def coming(born, today):
    """(pristi narozeniny vcetne dneska, kolik mu bude)"""
    day = birthday(born, today.year)
    if day < today:
        day = birthday(born, today.year + 1)
    return day, day.year - born.year


def _number(day):
    return day.toordinal() - 719163         # dny od 1. 1. 1970, stejne jako cas // 86400


def _date(number):
    return datetime.date.fromordinal(number + 719163).isoformat()


# ======================= ktere dny to byly =======================
class Fact:
    """Co o polozce vime. me = je na ni oslavenec, cake, wish, album = co ukazuje na oslavu, people = vsichni znami lide na ni."""
    __slots__ = ("id", "s", "me", "cake", "wish", "album", "people", "day")

    def __init__(self, id, s, me=False, cake=False, wish=False, album=False, people=()):
        self.id, self.s, self.me, self.cake, self.wish, self.album, self.people = id, s, me, cake, wish, album, people
        # fotka s presnou pulnoci ma jen datum, treba sken
        self.day = (s - (NIGHT if s % 86400 else 0)) // 86400


def _theirs(facts, off, near):
    """Slavi ten den spis nekdo jiny? near = {osoba: o kolik dni jsou ten den jeji narozeniny vedle}"""
    here = {p for f in facts for p in f.people}
    return any(p in here and abs(d) + OTHERS <= abs(off) for p, d in near.items())


def days_of(day0, age, by_day, near=lambda day: {}):
    """[(den, proc, jiste)] oslavy jednech narozenin podle casu. by_day = {den: [Fact]}"""
    if age == 0:            # narozeni: prvni dny, oslava to jeste neni
        first = [d for d in range(day0, day0 + 4) if any(f.me for f in by_day.get(d, ()))]
        if first:
            return [(d, ["birth"], True) for d in first]
        return [(d, ["birth"], False) for d in range(day0, day0 + 3) if by_day.get(d)][:1]
    strong, weak, own = [], [], None
    for day in range(day0 - BEFORE, day0 + AFTER + 1):
        facts, off = by_day.get(day), day - day0
        if not facts:
            continue
        me, weekend = sum(f.me for f in facts), (day + 3) % 7 >= 5
        why = [k for k in ("cake", "wish", "album") if any(getattr(f, k) for f in facts)]
        crowd = weekend and me > 1 and len({p for f in facts for p in f.people}) >= CROWD
        score = (3 * len(why) + 0.5 * min(2, sum(f.cake for f in facts)) + 1.5 * bool(me) + weekend + 1.5 * crowd
                 + 0.3 * math.log2(1 + len(facts)) - abs(off) * (0.12 if off > 0 else 0.2))
        why += ["crowd"] * crowd
        if off == 0:
            if me or why:
                own = (day, ["day"] + why, True)
        elif _theirs(facts, off, near(day)):
            continue
        elif why and why != ["crowd"] and (me or -2 <= off <= 8):       # bez oslavence na fotce jen kdyz je to blizko
            strong.append((score, day, why, bool(me)))
        elif crowd or weekend and me > 2 and -3 <= off <= 9:
            weak.append((score + 5 * crowd, day, why or ["weekend"], False))
    # tri slaveni za rok staci: samotny den a dve oslavy, treba s rodinou a s kamarady
    got = [x[1:] for x in sorted(strong, key=lambda x: (-x[0], x[1]))[:2]]
    if not got and weak:
        best = max(weak, key=lambda x: (x[0], -x[1]))
        if best[2] == ["crowd"] or not own:
            got = [best[1:]]
    return sorted(got + ([own] if own else []))


def _party(facts, whole=False):
    """Polozky toho dne, ktere k oslave patri. Den vybrany clovekem se bere cely."""
    marks = [f.s for f in facts if f.me or f.cake or f.wish or f.album]
    return facts if whole or not marks else [f for f in facts if any(abs(f.s - s) <= AROUND for s in marks)]


# ======================= co je na fotkach =======================
def _vectors():
    """(vektory vet o dortu, vektory vet o beznych fotkach)"""
    if not _sentences:
        names = [(k, v) for k, part in photo_kinds.PROMPTS.items() for v in part]
        with open(CAKE_FILE, "rb") as f:
            cakes = list(struct.iter_unpack("<1152e", f.read()))
        with open(photo_kinds.FILE, "rb") as f:
            plain = [v for (k, text), v in zip(names, struct.iter_unpack("<1152e", f.read())) if k == "photo" and text not in CAKES]
        _sentences.append((cakes, plain))
    return _sentences[0]


def is_cake(blob):
    """Podoba se obrazek z indexu dortu nebo narozeninove oslave vic nez cemukoli beznemu?"""
    v = struct.unpack("<1152e", blob)
    cakes, plain = ([SHARP * _sumprod(v, w) for w in part] for part in _vectors())
    top = max(cakes + plain)
    a, b = (sum(math.exp(x - top) for x in part) for part in (cakes, plain))
    return a >= SURE * (a + b)


def _index(ids):
    """({polozky s dortem}, {polozky s pranim}, {polozky, ktere uz popis obrazu maji}) z indexu hledani podle obsahu"""
    cakes, wishes, seen = set(), set(), set()
    if not ids or not os.path.isfile(ai_search.db_file()):
        return cakes, wishes, seen
    db, ids = ai_search.open_index(ai_search.db_file()), sorted(ids)
    try:
        for i in range(0, len(ids), 500):
            part = ids[i:i + 500]
            for row, cid, v in db.execute("SELECT id, cid, v FROM vec WHERE cid IN ({})".format(",".join("?" * len(part))), part):
                seen.add(cid)
                key = row, cid
                if key not in _cakes:
                    _cakes[key] = is_cake(v)
                if _cakes[key]:
                    cakes.add(cid)
        found = {r[0] for r in db.execute("SELECT t.cid FROM fts JOIN txt t ON t.id = fts.rowid WHERE fts MATCH ?",
                                          (" OR ".join('"{}"'.format(w) for w in WISHES),))}
        wishes = found.intersection(ids)
    except sqlite3.Error as e:          # bez indexu se jen hur pozna oslava
        print("Birthdays:", e)
    finally:
        db.close()
    return cakes, wishes, seen


# ======================= pamet =======================
def load():
    """{"days": {osoba: {rok: [dny, ktere vybral clovek]}}, "quiet": [osoby, ktere se nemaji pripominat]}"""
    try:
        with open(FILE, encoding="utf-8") as f:
            data = json.load(f)
        for years in data["days"].values():
            for days in years.values():
                for d in days:
                    datetime.date.fromisoformat(d)
        if not all(type(p) is int for p in data["quiet"]):
            raise ValueError
        return data
    except FileNotFoundError:
        return {"days": {}, "quiet": []}
    except (ValueError, KeyError, TypeError, AttributeError) as e:      # poskozeny soubor neprepsat
        raise PartyError("Soubor parties.json je poškozený, oslavy teď nejde upravit") from e


def _save(app, data):
    app.write_atomic(FILE, json.dumps(data, separators=(",", ":")))


def move(app, old, new):
    """Lide se sloucili. Co clovek vybral u toho, kdo zustal, plati."""
    with LOCK:
        data = load()
        was = json.dumps(data)
        for p in old:
            if p != new:
                for year, days in data["days"].pop(str(p), {}).items():
                    data["days"].setdefault(str(new), {}).setdefault(year, days)
                if p in data["quiet"]:
                    data["quiet"] = [q for q in data["quiet"] if q not in (p, new)] + [new]
        if json.dumps(data) != was:
            _save(app, data)


# ======================= jeden clovek =======================
def _person(app, pid):
    """(datum narozeni, jmeno) pojmenovaneho cloveka"""
    with app.LOCK:
        known = {p["id"]: p for p in app.view_library()["people"]} if app.CAT else {}
    p = known.get(pid) if type(pid) is int else None
    if not p:
        raise PartyError("Tenhle člověk už mezi lidmi není")
    return datetime.date.fromisoformat(p["b"]) if p["b"] else None, p["name"]


def _facts(app, pid, want):
    """({id: Fact} z techto dnu, jen polozky, kterym sedi datum; kolik jich jeste neni v indexu)"""
    with app.LOCK:
        lib, rows = app.view_library(), app.CAT.tables["content"]
        hidden = {i for a in lib["albums"] if a["hidden"] for i in a["ids"]}
        when = {i["id"]: i["s"] for i in lib["items"] if i["s"] is not None}
        found = {}
        for i, s in when.items():
            f = Fact(i, s)
            if f.day in want and i not in hidden and _dated(app, rows[i], s):
                found[i] = f
        for p in lib["people"]:
            for i in p["ids"]:
                if i in found:
                    found[i].people += (p["id"],)
                    found[i].me |= p["id"] == pid
        for a in lib["albums"]:
            if any(n in ai_search.fold(a["name"]) for n in NAMES):
                times = [when[i] for i in a["ids"] if i in when]
                if times and max(times) - min(times) <= PARTY_ALBUM:
                    for i in a["ids"]:
                        if i in found:
                            found[i].album = True
        cake = {k for k, t in app.CAT.tables["tag"].items() if (t.get("name") or "").lower() == "cake"}
        tagged = {r.get("content_id") for r in app.CAT.tables["tagcontent"].values() if r.get("tag_id") in cake}
    junk, _ = photo_kinds.junk(app, set(found))
    for i in junk:
        if not found[i].me:
            del found[i]
    cakes, wishes, seen = _index(found)
    for i, f in found.items():
        f.cake, f.wish = i in cakes or i not in seen and i in tagged, i in wishes
    return found, sum(i not in seen for i in found)


def _dated(app, c, s):
    """Nesedi-li datum s nazvem souboru nebo s opravou data, neni jasne, kdy fotka vznikla."""
    named, true = app.date_from_name(c.get("filename")), photo_dates.true_time(app, c)
    return all(x is None or abs(x - s) <= best_year.NAME_APART for x in (named, true))


def _best(app, shots, facts, count=SHOW):
    """(nejlepsi polozky, obal); aspon polovina s oslavencem nebo s dortem, kdyz takove jsou"""
    shots = [k for k in shots if not k.video or k.dur * highlights.FPS >= highlights.CLIP_MIN] or shots
    main = [k for k in shots if facts[k.id].me or facts[k.id].cake]
    people = {k.id: facts[k.id].people for k in shots}
    first = set(best_year.choose(main, count * 2 // 3, people=people, blur=app.BLUR_LIMIT))
    ids = best_year.choose(shots, count, people=people, fixed=[k for k in main if k.id in first], blur=app.BLUR_LIMIT)
    ids = ids or [k.id for k in sorted(shots, key=lambda k: (k.s, k.id))[:count]]      # same rozmazane jsou porad lepsi nez nic
    by = {k.id: k for k in shots}

    def rank(i):
        f, k = facts[i], by[i]
        return not k.video, f.me and f.cake, f.me, f.cake, k.fav, getattr(k, "score", 0), -i
    return ids, max(ids, key=rank) if ids else None


def view(app, pid, today=None):
    """Vsechny narozeniny cloveka, od nejnovejsich."""
    born, name = _person(app, pid)
    today = today or datetime.date.today()
    out = {"person": pid, "born": born and born.isoformat(), "years": [], "unread": 0, "index": os.path.isfile(ai_search.db_file())}
    if not born or born > today:
        return out
    chosen = {int(y): [_number(datetime.date.fromisoformat(d)) for d in days] for y, days in load()["days"].get(str(pid), {}).items()}
    days = {y: birthday(born, y) for y in range(born.year, today.year + 1)}
    days = {y: _number(d) for y, d in days.items() if d <= today}
    want = {d + k for d in days.values() for k in range(-BEFORE, AFTER + 1)}.union(*chosen.values())
    facts, out["unread"] = _facts(app, pid, want)
    by_day = {}
    for f in facts.values():
        by_day.setdefault(f.day, []).append(f)
    others = {p: datetime.date.fromisoformat(d) for p, d in people_births.days(app).items() if p != pid}

    def near(day):
        """O kolik dni vedle maji ten den narozeniny ostatni."""
        d, got = datetime.date.fromordinal(day + 719163), {}
        for p, b in others.items():
            got[p] = min((day - _number(birthday(b, y)) for y in (d.year - 1, d.year, d.year + 1) if 1 <= y <= 9999), key=abs)
        return got

    years = {}
    for y, day0 in days.items():
        found = days_of(day0, y - born.year, by_day, near)
        if y in chosen:
            why = {d: w for d, w, _ in found}
            found = [(d, why.get(d, ["own"]), True) for d in sorted(chosen[y])]
        years[y] = [(d, why, sure, _party(by_day.get(d, ()), y in chosen)) for d, why, sure in found]
    ids = [f.id for parts in years.values() for p in parts for f in p[3]]
    shots = {k.id: k for k in app.film_shots({"ids": ids})} if ids else {}
    for y in sorted(years, reverse=True):
        parts = [(d, why, sure, [f.id for f in fs if f.id in shots]) for d, why, sure, fs in years[y]]
        parts = [p for p in parts if p[3]]
        every = sorted({i for p in parts for i in p[3]}, key=lambda i: (shots[i].s, i))
        best, cover = _best(app, [shots[i] for i in every], facts) if every else ([], None)
        out["years"].append({"year": y, "age": y - born.year, "date": _date(days[y]), "ids": best, "all": every, "cover": cover, "edited": y in chosen,
                             "days": [{"day": _date(d), "why": why, "sure": sure, "of": len(i)} for d, why, sure, i in parts]})
    while out["years"] and not out["years"][-1]["days"] and not out["years"][-1]["edited"]:
        out["years"].pop()              # roky, nez se zacalo fotit
    return out


def state(app, today=None):
    """Kdo ma kdy narozeniny, nejblizsi prvni."""
    today, quiet = today or datetime.date.today(), load()["quiet"]
    with app.LOCK:
        people = app.view_library()["people"] if app.CAT else []
    out = []
    for p in people:
        born = p["b"] and datetime.date.fromisoformat(p["b"])
        if born and born <= today:
            day, age = coming(born, today)
            out.append({"id": p["id"], "born": p["b"], "next": day.isoformat(), "in": (day - today).days, "age": age, "quiet": p["id"] in quiet})
    return {"today": today.isoformat(), "people": sorted(out, key=lambda p: (p["in"], p["id"])), "none": [p["id"] for p in people if not p["b"]]}


def change(app, p):
    """Vsechno, co umi stranka i telefon."""
    do, pid = p.get("do"), p.get("person")
    if do == "state":
        return state(app)
    if do == "person":
        return view(app, pid)
    if do not in ("days", "quiet"):
        raise PartyError("Neznámá akce")
    born, _ = _person(app, pid)
    with LOCK:
        data = load()
        if do == "quiet":
            data["quiet"] = [q for q in data["quiet"] if q != pid] + [pid] * bool(p.get("on"))
        else:
            year, days = p.get("year"), p.get("days")
            if not born or type(year) is not int or not born.year <= year <= datetime.date.today().year:
                raise PartyError("Neplatný rok")
            mine = data["days"].setdefault(str(pid), {})
            if days is None:                # zase podle navrhu
                mine.pop(str(year), None)
            else:
                mine[str(year)] = _days(app, born, year, days)
            if not mine:
                del data["days"][str(pid)]
        _save(app, data)
    return state(app) if do == "quiet" else view(app, pid)


def _days(app, born, year, days):
    try:
        days = sorted({datetime.date.fromisoformat(d) for d in days})
    except (TypeError, ValueError):
        raise PartyError("Neplatné datum") from None
    if any(abs((d - birthday(born, year)).days) > 183 for d in days) or len(days) > 10:
        raise PartyError("Tenhle den je od narozenin moc daleko")
    with app.LOCK:
        have = {Fact(i["id"], i["s"]).day for i in app.view_library()["items"] if i["s"] is not None}
    if any(_number(d) not in have for d in days):
        raise PartyError("Z toho dne tu nejsou žádné fotky")
    return [d.isoformat() for d in days]


def post(app, path, p):
    return change(app, p) if path == "/api/birthdays" else None
