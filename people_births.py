# -*- coding: utf-8 -*-
"""
Narozeniny lidi a fotky, u kterych clovek rekl, ze oznaceni sedi.

Monument datum narozeni nezna, proto lezi jen tady v births.json: "born" jsou radky [osoba, "RRRR-MM-DD" nebo null, cas v ms] a "ok" radky
[osoba, fotka, cas v ms]. U narozenin plati nejnovejsi radek, takze seznam z telefonu jde pripojit slozenim dohromady; smazane datum zustava
jako radek s null, jinak by se z telefonu vratilo.
"""
import calendar, datetime, json, os, time

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "births.json")      # git ho ignoruje, jsou to soukrome udaje
_read = {}                  # naposledy prectena podoba souboru


class BirthError(ValueError):
    pass


def _seconds(day):
    return calendar.timegm(datetime.date.fromisoformat(day).timetuple())


def _day(v):
    """Platne datum narozeni, nebo None."""
    try:
        d = datetime.date.fromisoformat(v)
        return v if len(v) == 10 and d.year >= 1850 and d <= datetime.date.today() + datetime.timedelta(1) else None
    except (TypeError, ValueError):
        return None


def _row(r):
    return isinstance(r, list) and len(r) == 3 and type(r[0]) is int and r[0] > 0 and type(r[2]) is int and 0 < r[2] < 1 << 53 and (r[1] is None or _day(r[1]))


def _all():
    """(narozeniny {osoba: (cas, datum)}, potvrzene {(osoba, fotka): cas}); vola se se zamcenym katalogem."""
    try:
        st = os.stat(FILE)
        key = FILE, st.st_mtime_ns, st.st_size
        if _read.get("key") != key:
            with open(FILE, encoding="utf-8") as f:
                data = json.load(f)
            if not all(map(_row, data["born"])):
                raise ValueError
            _read.update(key=key, born={p: (at, d) for p, d, at in data["born"]}, ok={(int(p), int(c)): int(at) for p, c, at in data["ok"]})
        return dict(_read["born"]), dict(_read["ok"])
    except FileNotFoundError:
        return {}, {}
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise BirthError("Soubor births.json je poškozený, narozeniny teď nejde uložit") from e


def _save(app, born, ok):
    app.write_atomic(FILE, json.dumps({"born": [[p, d, at] for p, (at, d) in born.items()], "ok": [[p, c, at] for (p, c), at in ok.items()]}, separators=(",", ":")))
    if app.CAT:
        app.set_catalog(app.CAT)        # stranka si nacte lidi znovu


def _shown(app):
    """Jako _all, ale poskozeny soubor nesmi shodit celou knihovnu."""
    with app.LOCK:
        try:
            return _all()
        except BirthError as e:
            print("People:", e)
            return {}, {}


def days(app):
    """{osoba: "RRRR-MM-DD"}"""
    return {p: d for p, (_, d) in _shown(app)[0].items() if d}


def times(app):
    """{osoba: pulnoc dne narozeni ve stejnem pocitani jako shot_time}"""
    return {p: _seconds(d) for p, d in days(app).items()}


def fine(app):
    """Dvojice (osoba, fotka), na ktere uz clovek rekl, ze sedi."""
    return set(_shown(app)[1])


def put(app, person, day):
    """Ulozi datum narozeni, prazdne ho smaze."""
    if day and not _day(day):
        raise BirthError("Tohle datum narození není platné")
    with app.LOCK:
        if not app.CAT or type(person) is not int or not app.CAT.tables["person"].get(person, {}).get("name"):
            raise BirthError("Tenhle člověk už mezi lidmi není")
        born, ok = _all()
        at, old = born.get(person, (0, None))
        if (day or None) != old:
            born[person] = max(int(time.time() * 1000), at + 1), day or None
            _save(app, born, ok)


def confirm(app, pairs, on):
    with app.LOCK:
        born, ok = _all()
        old = dict(ok)
        for pair in pairs:
            if on:
                ok.setdefault(pair, int(time.time() * 1000))
            else:
                ok.pop(pair, None)
        if ok != old:
            _save(app, born, ok)


def move(app, old, new):
    """Lide se sloucili. Kdo zustal, si necha svoje datum, a kdyz zadne nema, prevezme ho."""
    with app.LOCK:
        born, ok = _all()
        was = dict(born), dict(ok)
        for p in old:
            if p == new:
                continue
            if p in born:
                at, d = born.pop(p)
                if d and not born.get(new, (0, None))[1]:
                    born[new] = at, d
            for q, c in [k for k in ok if k[0] == p]:
                ok.setdefault((new, c), ok.pop((q, c)))
        if (born, ok) != was:
            _save(app, born, ok)


def copy(app, old, new):
    """Fotku nahradila jina, treba otocena."""
    confirm(app, [(p, new) for p, c in fine(app) if c == old], True)


def share(app, rows):
    """Slozi narozeniny z telefonu s temi zdejsimi, novejsi plati, a vrati je."""
    with app.LOCK:
        born, ok = _all()
        was = dict(born)
        for p, d, at in filter(_row, rows):
            if at > born.get(p, (0, None))[0]:
                born[p] = at, d
        if born != was:
            _save(app, born, ok)
        return [[p, d, at] for p, (at, d) in born.items()]
