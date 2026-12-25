# -*- coding: utf-8 -*-
"""
Znacky "na fotce je i ...": lide na fotkach, kde zarizeni jejich oblicej nenaslo.

Zarizeni takove cloveka pridat neumi, kazde jeho volani chce cislo obliceje. Seznam je proto jen nas a oficialni appka ho nevidi. Lezi
v marks.json jako radky [osoba, fotka, plati (0/1), cas v ms]. Pro kazdou dvojici plati nejnovejsi radek, takze seznam z telefonu
(Android appka ma stejny) jde pripojit pouhym slozenim dohromady. Zrusena znacka zustava jako radek s nulou, jinak by se z telefonu vratila.
"""
import json, os, time

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "marks.json")     # git ho ignoruje
MOST_SHARED = 10000         # tolik nejnovejsich radku se vymenuje s telefonem
_read = {}                  # naposledy prectena podoba souboru


class MarkError(ValueError):
    pass


def _row(r):
    """Radek, jaky smi byt v souboru i prijit z telefonu."""
    return isinstance(r, list) and len(r) == 4 and all(type(v) is int for v in r) and r[2] in (0, 1) and all(0 < v < 1 << 53 for v in (r[0], r[1], r[3]))


def _all():
    """{(osoba, fotka): (cas, plati)}; vola se se zamcenym katalogem."""
    try:
        st = os.stat(FILE)
        key = FILE, st.st_mtime_ns, st.st_size
        if _read.get("key") != key:
            with open(FILE, encoding="utf-8") as f:
                rows = json.load(f)["marks"]
            if not all(map(_row, rows)):
                raise ValueError
            _read.update(key=key, rows={(r[0], r[1]): (r[3], r[2]) for r in rows})
        return dict(_read["rows"])
    except FileNotFoundError:
        return {}
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise MarkError("Soubor marks.json je poškozený, lidi teď nejde přidat") from e


def _save(app, rows):
    app.write_atomic(FILE, json.dumps({"marks": [[p, c, on, at] for (p, c), (at, on) in rows.items()]}, separators=(",", ":")))
    if app.CAT:
        app.set_catalog(app.CAT)        # stranka si nacte lidi znovu


def shown(app):
    """Platne dvojice (osoba, fotka). Poskozeny soubor nesmi shodit celou knihovnu."""
    with app.LOCK:
        try:
            return {pair for pair, (_, on) in _all().items() if on}
        except MarkError as e:
            print("People:", e)
            return set()


def put(app, pairs, on):
    """Prida (on) nebo zrusi znacky; vrati, kolika se to tykalo."""
    with app.LOCK:
        rows, now, n = _all(), int(time.time() * 1000), 0
        for pair in pairs:
            at, was = rows.get(pair, (0, 0))
            if bool(was) != bool(on):
                rows[pair] = max(now, at + 1), int(on)      # telefon muze mit hodiny napred
                n += 1
        if n:
            _save(app, rows)
        return n


def mark(app, p):
    """Pokyn ze stranky: {"person", "ids", "on"}."""
    person, ids = p.get("person"), p.get("ids")
    if not isinstance(ids, list) or not ids or not all(type(i) is int and i > 0 for i in ids):
        raise MarkError("Nejsou vybrané žádné položky")
    with app.LOCK:
        if not app.CAT or not app.CAT.tables["person"].get(person, {}).get("name"):
            raise MarkError("Tenhle člověk už mezi lidmi není")
        have = {r.get("content_id") for r, pid, ok in app.face_links(app.CAT) if ok and pid == person} if p.get("on") else ()
        return put(app, [(person, i) for i in dict.fromkeys(ids) if i not in have], bool(p.get("on")))


def move(app, old, new):
    """Lide se sloucili, znacky patri tomu, kdo zustal."""
    moved = [pair for pair in shown(app) if pair[0] in old and pair[0] != new]
    if moved:
        put(app, [(new, c) for _, c in moved], True)
        put(app, moved, False)


def copy(app, old, new):
    """Fotku nahradila jina, treba se spravnym datem nebo zmensene video."""
    pairs = [(p, new) for p, c in shown(app) if c == old]
    if pairs:
        put(app, pairs, True)


def share(app, rows):
    """Slozi znacky z telefonu s temi zdejsimi, novejsi plati, a vrati je."""
    with app.LOCK:
        mine, new = _all(), {}
        for r in filter(_row, rows[:MOST_SHARED]):
            pair, value = (r[0], r[1]), (r[3], r[2])
            if value > max(mine.get(pair, (0, 0)), new.get(pair, (0, 0))):
                new[pair] = value
        if new:
            mine.update(new)
            _save(app, mine)
        last = sorted(mine.items(), key=lambda x: x[1][0])[-MOST_SHARED:]
        return [[p, c, on, at] for (p, c), (at, on) in last]
