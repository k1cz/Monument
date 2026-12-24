# -*- coding: utf-8 -*-
"""
Oprava data: fotky bez data nebo s nesmyslnym datem dostanou datum (a misto) od podobnych fotek, ktere clovek potvrdi.

Monument meni jen udaje ve sve databazi, soubor s fotkou zustava, jaky byl. Spravne datum do EXIF proto dopise
az export (viz stamp). Puvodni hodnoty se ukladaji do dates.json, aby sla zmena vratit.
"""
import contextlib, json, math, operator, os, pathlib, re, sqlite3, struct, threading, time

import exif_write
from photo_dates_page import JS

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dates.json")    # git ho ignoruje
LOCK = threading.RLock()        # chrani STATE
WRITING = threading.Lock()      # vzdy nejvys jeden zapis do zarizeni
STATE = None                    # {"fixed": {id: zaznam}, "ok": {id: datum, ktere je v poradku}}
VIEW = {"key": None, "data": None}

NO_DATE = 86400                 # taken_at do tehle hodnoty znamena, ze zarizeni datum nezna (viz shot_time)
RESET_YEARS = {1970, 1980, 1990} | set(range(2000, 2006))   # 1. ledna techto let zacinaji hodiny po vybiti baterie
SIMILAR_BITS, FLAT_BITS = 26, 8     # kolik bitu otisku se smi lisit; u jednobarevnych fotek prisneji
SEQ_GAP, MATE_GAP = 5, 12           # o kolik se smi lisit cislo souboru u fotky s datem a u dalsi vadne fotky
MATE_TIME = 12 * 3600               # vadne fotky jednoho fotaku s podobne spatnym casem vznikly nejspis spolu
AI_FLOOR = 0.75
LIMIT = 24

_NUMBER = re.compile(r"^(.*?)(\d{3,6})(?:[ _-]?\(\d+\))?\.\w+$")
_dot = getattr(math, "sumprod", None) or (lambda a, b: sum(map(operator.mul, a, b)))


class DateError(ValueError):
    pass


# ======================= pamet =======================
def state():
    global STATE
    with LOCK:
        if STATE is None:
            data = {}
            try:
                with open(FILE, encoding="utf-8") as f:
                    data = json.load(f)
            except FileNotFoundError:
                pass
            except ValueError as e:     # poskozeny soubor neprepsat, jsou v nem puvodni data
                raise DateError("Soubor dates.json je poškozený, oprava data je vypnutá") from e
            STATE = {k: {int(i): v for i, v in (data.get(k) or {}).items()} for k in ("fixed", "ok")}
        return STATE


def save(app):
    with LOCK:
        app.write_atomic(FILE, json.dumps(STATE, separators=(",", ":")))
        VIEW["key"] = None


def record(c):
    """Zaznam o oprave teto fotky. Po resetu zarizeni muze stejne cislo patrit jine fotce, proto se overuje otisk."""
    r = state()["fixed"].get(c["id"])
    return r if r and r["sum"] == c.get("checksum") else None


# ======================= ktere fotky a podle ceho =======================
def suspect(app, c, now):
    """Proc je datum fotky podezrele: none, name (zna ho jen nazev souboru), future, reset, early; jinak None."""
    s = app.shot_time(c)
    if s is None:
        return "none"
    if (c.get("taken_at") or 0) <= NO_DATE:
        return "name"
    if s > now + 86400:
        return "future"
    t = time.gmtime(s)
    if (t.tm_mon, t.tm_mday) == (1, 1) and t.tm_year in RESET_YEARS:
        return "reset"
    if t.tm_year < 1995 and c.get("exposure_time"):     # expozici zapisuje jen digitalni fotak, sken ji nema
        return "early"
    return None


def number(app, name):
    """IMG_1234.JPG -> ('img_', 1234); nazvy s datem se neciti, tam cislo poradi neurcuje."""
    m = _NUMBER.match(name or "")
    return (m[1].lower(), int(m[2])) if m and app.date_from_name(name) is None else None


def view(app):
    """Vadne a dobre fotky; plati do dalsi zmeny katalogu."""
    with app.LOCK:
        if app.CAT is None or app.NEEDS_FULL:
            raise DateError("Počkej, až se dokončí stažení katalogu")
        with LOCK:
            ok, key = state()["ok"], (app.REV, int(time.time() // 3600))
            if VIEW["key"] == key:
                return VIEW["data"]
            now = time.time()
            rows, bad, seq = {}, {}, {}
            for c in app.own_items(app.CAT):
                rows[c["id"]] = c
                if c["type"] == 1:
                    why = suspect(app, c, now)
                    if why and ok.get(c["id"], 0) != app.shot_time(c):
                        bad[c["id"]] = why
                n = number(app, c.get("filename"))
                if n:
                    seq.setdefault(n[0], {}).setdefault(n[1], []).append(c["id"])
            VIEW.update(key=key, data=(rows, bad, seq))
            return VIEW["data"]


def overview(app):
    rows, bad, _ = view(app)
    with app.LOCK:
        photos = [i for i, c in rows.items() if c["type"] == 1]
        seen = sum(i in app.LOOKS for i in photos)
        fixed = []
        for i, r in state()["fixed"].items():
            if i in rows and record(rows[i]):
                fixed.append({"id": i, "n": rows[i].get("filename"), "old": r["old"]["s"], "s": r["s"], "at": r["at"],
                              "wait": app.shot_time(rows[i]) != r["s"]})
        order = sorted(bad, key=lambda i: (app.shot_time(rows[i]) or 0, rows[i].get("filename") or "", i))
        items = [{"id": i, "n": rows[i].get("filename"), "why": bad[i]} for i in order]
    fixed.sort(key=lambda f: (-f["at"], f["id"]))
    return {"items": items, "fixed": fixed, "seen": seen, "photos": len(photos), "ai": os.path.exists(ai_file(app))}


def ai_file(app):
    return os.path.join(app.CACHE_DIR, "ai", "index.db")


def ai_similar(app, cid):
    """[(podobnost, id)] podle hledani v obsahu, kdyz je nainstalovane a fotku uz zna. Index se jen cte."""
    if not os.path.exists(ai_file(app)):
        return []
    try:
        with contextlib.closing(sqlite3.connect(pathlib.Path(ai_file(app)).as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            me = db.execute("SELECT v FROM vec WHERE kind='look' AND cid=?", (cid,)).fetchone()
            if not me:
                return []
            unpack = struct.Struct("{}e".format(len(me[0]) // 2)).unpack
            mine = unpack(me[0])
            return sorted(((_dot(mine, unpack(v)), i) for i, v in db.execute("SELECT cid, v FROM vec WHERE kind='look'")
                           if i != cid and len(v) == len(me[0])), reverse=True)
    except (sqlite3.Error, struct.error) as e:
        print("Dates: content index not used:", e)
        return []


def near(app, cid):
    """Fotky s duveryhodnym datem, ktere se podobaji zadane, a dalsi vadne fotky, ktere k ni nejspis patri."""
    rows, bad, seq = view(app)
    if cid not in bad:
        raise DateError("Tahle fotka už opravu nepotřebuje")
    me, why = rows[cid], bad[cid]
    with app.LOCK:
        looks = {i: app.LOOKS[i] for i in rows if i in app.LOOKS and rows[i]["type"] == 1}
        times = {i: app.shot_time(c) for i, c in rows.items()}
        places, place_of = app.view_places()
    refs, mates = {}, {}        # id -> [poradi, {duvody}]

    def add(i, rank, reason):
        to = mates if i in bad else refs
        if i == cid or (i in bad and (why == "name" or bad[i] == "name")):
            return
        r = to.setdefault(i, [rank, set()])
        r[0] = min(r[0], rank)
        r[1].add(reason)

    if cid in looks:
        k = app._Look(cid, None, looks[cid])
        most = SIMILAR_BITS if k.contrast >= app.FAR_CONTRAST else FLAT_BITS
        found = sorted((d, i) for d, i in ((k.differs(app._Look(i, None, v), 40), i) for i, v in looks.items() if i != cid)
                       if d <= most)
        for d, i in found[:LIMIT * 2]:
            add(i, d / 100, "copy" if d <= app.COPY_BITS else "look")
    n = number(app, me.get("filename"))
    if n:
        line = [(abs(k - n[1]), abs(i - cid), i) for k, ids in seq[n[0]].items() if abs(k - n[1]) <= MATE_GAP for i in ids]
        used = 0
        for d, _, i in sorted(line):
            other = rows[i].get("camera_id")
            if other and me.get("camera_id") and other != me["camera_id"]:
                continue
            if i in bad:
                add(i, d / 100, "seq")
            elif d <= SEQ_GAP and used < 8:
                used += 1
                add(i, 0.09 + d / 100, "seq")
    for rank, (score, i) in enumerate(ai_similar(app, cid)[:LIMIT]):
        if score >= AI_FLOOR and i in rows and rows[i]["type"] == 1:
            add(i, 0.12 + rank / 100, "ai")
    if why not in ("none", "name"):
        for i, reason in bad.items():
            if reason == why and abs(times[i] - times[cid]) <= MATE_TIME and rows[i].get("camera_id") == me.get("camera_id"):
                add(i, 0.3 + abs(times[i] - times[cid]) / 1e6, "time")

    def out(found, limit):
        best = sorted(found.items(), key=lambda x: (x[1][0], x[0]))[:limit]
        return [{"id": i, "n": rows[i].get("filename"), "s": times[i], "why": sorted(r[1]), "v": rows[i]["type"] == 2,
                 "place": places[place_of[i]]["n"] if i in place_of else None,
                 "loc": bool(rows[i].get("location_id"))} for i, r in best]
    return {"id": cid, "n": me.get("filename"), "s": times[cid], "why": why, "look": cid in looks,
            "named": times[cid] if why == "name" else None,
            "placed": bool(me.get("location_id") or app.gps(me)), "refs": out(refs, LIMIT), "mates": out(mates, 60)}


# ======================= zapis =======================
def plan(app, rows, bad, cid, mates, when):
    """Nove datum pro kazdou fotku. Vadny fotak meril cas spravne, jen od spatneho zacatku: rozestupy zustanou."""
    base, out = app.shot_time(rows[cid]), {cid: when}
    known = bad[cid] not in ("none", "name")
    key = {i: (number(app, rows[i].get("filename")) or ("", 0), i) for i in [cid] + mates}
    line = sorted(key, key=key.get)
    for i in mates:
        gap = app.shot_time(rows[i]) - base if known and bad[i] == bad[cid] else None
        # bez casu aspon poradi podle cisla souboru, po sekunde
        out[i] = when + (gap if gap is not None and abs(gap) <= 3 * 86400 else line.index(i) - line.index(cid))
    return out


class Down(str):
    """Text chyby, po ktere nema smysl zkouset dalsi zapis."""


def put(app, body):
    """None = zapsano, jinak text chyby."""
    st, data = app.dev_json("v2/content", "PUT", body, timeout=120)
    if 200 <= st < 300:
        return None
    text = app.dev_message(data) or "HTTP {}".format(st)
    return Down(text) if st == 0 or st >= 500 else text


def put_dates(app, dates):
    """{id: taken_at} -> {id: chyba}. Kdyz zarizeni neodpovida, dal uz ho nezatezuje."""
    groups, errors, dead = {}, {}, None
    for i, at in dates.items():
        groups.setdefault(at, []).append(i)
    for at, ids in sorted(groups.items()):
        error = dead or put(app, {"cids": ids, "taken_at": at})
        if error:
            errors.update((i, error) for i in ids)
            dead = error if isinstance(error, Down) else None
    return errors


def wait_for(app, done):
    """Zmena se do logu transakci muze propsat se zpozdenim. Vrati (splneno, katalog je cerstvy)."""
    fresh = False
    for delay in (0, 0.4, 0.8, 1.5, 3):
        time.sleep(delay)
        try:
            app.sync()
            fresh = True
        except Exception:
            return False, False
        with app.LOCK:
            if done(app.CAT.tables["content"]):
                return True, True
    return False, fresh


@contextlib.contextmanager
def writing():
    if not WRITING.acquire(timeout=1):
        raise DateError("Ještě dobíhá předchozí změna.")
    try:
        yield
    finally:
        WRITING.release()


def _ids(v):
    if not isinstance(v, list) or not all(type(i) is int for i in v):
        raise DateError("Nejsou vybrané žádné položky")
    return list(dict.fromkeys(v))


def fix(app, p):
    cid, mates, refs, when = p.get("id"), _ids(p.get("mates") or []), _ids(p.get("refs") or []), p.get("s")
    if type(when) is not int:
        raise DateError("Zadej datum")
    if not NO_DATE < when < time.time() + 86400:
        raise DateError("Datum musí být od roku 1970 do dneška")
    with writing():
        rows, bad, _ = view(app)
        if cid not in bad or any(i not in bad or i == cid for i in mates):
            raise DateError("Tahle fotka už opravu nepotřebuje")
        dates = plan(app, rows, bad, cid, mates, when)
        if not all(NO_DATE < s < time.time() + 86400 for s in dates.values()):
            raise DateError("Některá z fotek by dostala datum mimo rozsah, oprav ji zvlášť")
        source = rows.get(p["place"]) if type(p.get("place")) is int else None
        loc = source.get("location_id") if source else None
        pos = app.gps(source) if source else None
        moved = [i for i in dates if loc and not rows[i].get("location_id") and not app.gps(rows[i])]
        with LOCK:
            fixed, before = state()["fixed"], {}
            for i, s in dates.items():
                c, last = rows[i], record(rows[i])
                before[i] = fixed.get(i)
                old = last["old"] if last else {"s": app.shot_time(c), "at": c.get("taken_at"), "loc": c.get("location_id")}
                fixed[i] = {"old": old, "s": s, "at": int(time.time()), "sum": c.get("checksum"), "refs": refs,
                            "loc": loc if i in moved else (last or {}).get("loc"),
                            "pos": pos if i in moved else (last or {}).get("pos")}
            save(app)       # puvodni hodnoty musi byt na disku driv, nez je zarizeni prepise
        # misto jde prvni: kdyby ho zarizeni bralo jako prepis celeho zaznamu, datum se zapise az po nem
        place_error = put(app, {"cids": moved, "location_id": loc}) if moved else None
        errors = put_dates(app, dates)
        done, fresh = wait_for(app, lambda t: all(app.shot_time(t.get(i, {})) == s for i, s in dates.items() if i not in errors)
                               and (place_error or all(t.get(i, {}).get("location_id") == loc for i in moved)))
        with app.LOCK, LOCK:
            now = app.CAT.tables["content"]
            for i in list(errors):
                if app.shot_time(now.get(i, {})) == dates[i]:      # odpoved se ztratila, zmena ne
                    del errors[i]
                elif fresh:
                    if before[i]:
                        fixed[i] = before[i]
                    else:
                        fixed.pop(i, None)
            unplaced = [i for i in moved if now.get(i, {}).get("location_id") != loc]
            if place_error and fresh:
                for i in unplaced:
                    if i in fixed:
                        fixed[i].update(loc=None)
            save(app)
        if len(errors) == len(dates):
            raise DateError("Zařízení změnu data nepřijalo: {}".format(errors[cid]))
        return {"done": [i for i in dates if i not in errors], "failed": len(errors), "unplaced": len(unplaced),
                "stale": not done}


def undo(app, p):
    ids = _ids(p.get("ids"))
    with writing():
        rows, _, _ = view(app)
        with LOCK:
            old = {i: dict(record(rows[i])) for i in ids if i in rows and record(rows[i])}
        if not old:
            raise DateError("Tahle změna už je vrácená")

        def value(r):
            at = r["old"]["at"] or 0
            return at if at <= NO_DATE else r["old"]["s"]

        def back(t, i):
            c, r = t.get(i, {}), old[i]
            if value(r) <= NO_DATE:
                return (c.get("taken_at") or 0) <= NO_DATE
            return app.shot_time(c) == r["old"]["s"]
        places = {}
        for i, r in old.items():
            if r.get("loc") and rows[i].get("location_id") == r["loc"]:
                places.setdefault(r["old"]["loc"] or 0, []).append(i)
        for loc, group in places.items():
            put(app, {"cids": group, "location_id": loc})
        errors = put_dates(app, {i: value(r) for i, r in old.items()})
        wait_for(app, lambda t: all(back(t, i) for i in old if i not in errors))
        with app.LOCK, LOCK:
            now = app.CAT.tables["content"]
            done = [i for i in old if back(now, i)]
            for i in done:
                state()["fixed"].pop(i, None)
            left = [i for i in sum(places.values(), []) if (now.get(i, {}).get("location_id") or 0) != (old[i]["old"]["loc"] or 0)]
            save(app)
        if not done:
            raise DateError("Monument původní stav nevrátil: {}".format(next(iter(errors.values())) if errors
                            else "prázdné datum nejspíš zapsat neumí"))
        return {"done": done, "failed": len(old) - len(done), "unplaced": len(left)}


def keep(app, p):
    """Datum je v poradku (treba u skenu), fotka se uz nebude nabizet; on=false to vrati."""
    rows, _, _ = view(app)
    with LOCK:
        for i in _ids(p.get("ids")):
            if p.get("on") is False:
                state()["ok"].pop(i, None)
            elif i in rows:
                state()["ok"][i] = app.shot_time(rows[i])
        save(app)
    return {"ok": True}


# ======================= export =======================
def export_size(c):
    """Jak velky je uz jednou vyexportovany soubor. None = opravena fotka se jeste neexportovala, starsi kopie neplati."""
    r = record(c)
    if not r or not is_jpeg(c):
        return c.get("filesize")
    return r.get("size")


def is_jpeg(c):
    return (c.get("filename") or "").lower().endswith((".jpg", ".jpeg"))


def stamp(app, c, path):
    """Do stazeneho JPEG opravene fotky dopise datum a polohu. Kdyz to nejde, soubor zustane, jaky byl."""
    r, when = record(c), app.shot_time(c)
    if not r or not is_jpeg(c) or when is None:
        return
    with open(path, "rb") as f:
        raw = f.read()
    try:
        new = exif_write.stamp(raw, when, r.get("pos"))
    except ValueError as e:
        print("Dates: EXIF of {} left as it was: {}".format(c.get("filename"), e))
        new = raw
    if new is not raw:
        with open(path, "wb") as f:
            f.write(new)
    with LOCK:
        r["size"] = len(new)      # delka data je vzdy stejna, dalsi oprava data velikost nezmeni
        save(app)


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/dates.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/dates":
        return "application/json", overview(app)
    if path == "/api/dates_near":
        return "application/json", near(app, int(q["id"]))
    return None


def post(app, path, p):
    if path != "/api/dates":
        return None
    act = {"fix": fix, "undo": undo, "keep": keep}.get(p.get("do"))
    if not act:
        raise DateError("Neznámá akce")
    return act(app, p)
