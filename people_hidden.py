# -*- coding: utf-8 -*-
"""
Nabidky lidi, na ktere uz clovek rekl ne: "tenhle oblicej neni Alena" a "tuhle skupinu neznam".

Zarizeni si odmitnuti jednoho obliceje pamatuje, ale ne vzdy ho prijme, a neznamou skupinu umi jen nevratne smazat. Studio si proto
oboji pise i samo do hidden.json jako radky [oblicej, osoba, cas v ms]; osoba 0 znamena "nikdo, koho znam". Plati pro oblicej, ne pro
cislo skupiny, aby se nabidka nevratila, kdyz zarizeni skupiny znovu posklada.
"""
import json, os, time

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hidden.json")     # git ho ignoruje
NOBODY = 0
_read = {}                  # naposledy prectena podoba souboru


class HiddenError(ValueError):
    pass


def _all():
    """{(oblicej, osoba): cas}; vola se se zamcenym katalogem."""
    try:
        st = os.stat(FILE)
        key = FILE, st.st_mtime_ns, st.st_size
        if _read.get("key") != key:
            with open(FILE, encoding="utf-8") as f:
                rows = {(int(a), int(b)): int(at) for a, b, at in json.load(f)["faces"]}
            _read.update(key=key, rows=rows)
        return dict(_read["rows"])
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise HiddenError("Soubor hidden.json je poškozený, odmítnutí si teď nejde zapamatovat") from e


def shown(app):
    """Jako _all, ale poskozeny soubor nesmi shodit celou knihovnu."""
    with app.LOCK:
        try:
            return _all()
        except HiddenError as e:
            print("People:", e)
            return {}


def put(app, faces, person, on=True):
    with app.LOCK:
        rows, now = _all(), int(time.time() * 1000)
        old = dict(rows)
        for f in faces:
            if on:
                rows.setdefault((f, person), now)
            else:
                rows.pop((f, person), None)
        if rows != old:
            app.write_atomic(FILE, json.dumps({"faces": [[f, p, at] for (f, p), at in rows.items()]}, separators=(",", ":")))
            if app.CAT:
                app.set_catalog(app.CAT)        # stranka si nacte lidi znovu


def move(app, old, new):
    """Lide se sloucili: kdo nebyl jeden z nich, neni ani ten, kdo zustal."""
    for p in old:
        faces = [f for f, q in shown(app) if q == p]
        if p != new and faces:
            put(app, faces, new)
            put(app, faces, p, False)


def is_hidden(rows, faces):
    """Skupina je schovana, kdyz na vetsinu jejich obliceju uz padlo "neznam"; par novych fotek ji nevrati."""
    return bool(faces) and 2 * sum((f, NOBODY) in rows for f in faces) >= len(faces)


def group(app, p):
    """Pokyn ze stranky: {"person", "on"}."""
    person = p.get("person")
    with app.LOCK:
        if not app.CAT or person not in app.CAT.tables["person"] or app.CAT.tables["person"][person].get("name"):
            raise HiddenError("Tahle skupina už neexistuje")
        put(app, [k for k, f in app.CAT.tables["face"].items() if f.get("person_id") == person], NOBODY, bool(p.get("on")))
