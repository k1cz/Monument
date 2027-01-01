# -*- coding: utf-8 -*-
"""
Oprava data: fotky bez data nebo s nesmyslnym datem dostanou datum (a misto) od podobnych fotek, ktere clovek potvrdi.

Monument meni jen udaje ve sve databazi, soubor s fotkou zustava, jaky byl. Spravne datum do EXIF proto dopise
az export (viz stamp). Puvodni hodnoty se ukladaji do dates.json, aby sla zmena vratit.
"""
import contextlib, heapq, json, math, operator, os, pathlib, re, sqlite3, struct, threading, time

import exif_write
import studio_log
from date_series_page import JS as SERIES_JS
from photo_dates_page import JS

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dates.json")    # git ho ignoruje
LOCK = studio_log.Lock("dates")     # chrani STATE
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
DAY = 86400

_NUMBER = re.compile(r"^(.*?)(\d{3,6})(?:[ _-]?\(\d+\))?\.\w+$")
# 01052007.jpg, 01-05-2007 1917.jpg, 010520071917.jpg: datum pozpatku a za nim cas, nebo pocitadlo fotek (Nokia)
_BACKWARDS = re.compile(r"(?<!\d)(\d\d)([-_ ]?)(\d\d)\2((?:19|20)\d\d)(?:[-_ ]*(\d{6}|\d{3,4}))?(?!\d)")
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


def held(c):
    """Datum ceka jen tady ve Studiu, do Monumentu se nezapsalo.

    Upravene fotce (otoceni, orez) se datum v Monumentu menit nesmi: zarizeni pak misto ulozeneho originalu vydava
    upravenou kopii bez EXIF (zmereno 25. 12. 2026) a do souboru uz neni z ceho zapisovat. Dostane ho az novy soubor.
    """
    r = record(c)
    return bool(r and r.get("held"))


def true_time(app, c):
    """Spravny cas fotky, i kdyz ho Monument jeste nezna."""
    return record(c)["s"] if held(c) else app.shot_time(c)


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
            rows, bad, seq, series = {}, {}, {}, Series(app)
            for c in app.own_items(app.CAT):
                rows[c["id"]] = c
                if c["type"] == 1:
                    why = suspect(app, c, now)
                    if why and ok.get(c["id"], 0) != app.shot_time(c):
                        bad[c["id"]] = why
                    if c["id"] not in bad:
                        series.learn(c)
                n = number(app, c.get("filename"))
                if n:
                    seq.setdefault(n[0], {}).setdefault(n[1], []).append(c["id"])
            VIEW.update(key=key, data=(rows, bad, seq, series))
            return VIEW["data"]


# ======================= navrh data =======================
class Series:
    """Datum z nazvu typu 010520071917. Jestli je prvni den, nebo mesic a jestli je konec cas, nebo pocitadlo,
    se pozna podle nazvu fotek z te doby, ktere datum maji."""

    def __init__(self, app):
        self.app, self.order, self.clock, self.days = app, [], [], {}

    def parse(self, name):
        """([den.mesic, mesic.den] jako zacatek dne nebo None, konec nazvu, cas z konce, osm cislic data)"""
        m = _BACKWARDS.search(name or "")
        if not m:
            return None
        a, b, y, tail = int(m[1]), int(m[3]), int(m[4]), m[5]
        days = [self.app._wall(y, b, a), self.app._wall(y, a, b)]
        if days[0] == days[1]:
            days[1] = None
        clock = None
        if tail and len(tail) > 3 and int(tail[:2]) < 24 and int(tail[2:4]) < 60 and int(tail[4:] or 0) < 60:
            clock = int(tail[:2]) * 3600 + int(tail[2:4]) * 60 + int(tail[4:] or 0)
        return (days, tail, clock, m[1] + m[3] + m[4]) if any(d is not None for d in days) else None

    def learn(self, c):
        found, s = self.parse(c.get("filename")), self.app.shot_time(c)
        if not found:
            return
        days, tail, clock, key = found
        hit = [d is not None and d <= s < d + DAY for d in days]
        if not any(hit):
            return
        self.order.append((s, hit[1]))
        if tail and len(tail) > 3:
            self.clock.append((s, clock is not None and abs(s % DAY - clock) <= 120))
        if tail:
            self.days.setdefault(key, []).append((int(tail), s, c["id"]))

    @staticmethod
    def vote(seen, s, least=1):
        """Co plati u patnacti casove nejblizsich fotek; None = nevi se, nebo je jich min nez least."""
        close = [v for _, v in sorted(seen, key=lambda x: abs(x[0] - s))[:15]]
        part = sum(close) / len(close) if len(close) >= least else 0.5
        return True if part >= 0.8 else False if part <= 0.2 else None

    def read(self, name):
        """{"days": [nejspis, jinak], "sure", "sec": cas nebo None, "guess": mozny cas, ...} nebo None"""
        s = self.app.date_from_name(name)
        if s is not None:
            return {"days": [s - s % DAY], "sure": True, "sec": s % DAY or None, "guess": None, "near": []}
        found = self.parse(name)
        if not found:
            return None
        days, tail, clock, key = found
        sure, swap = None in days, days[0] is None
        if not sure:
            swap = self.vote(self.order, days[0], 3)
            sure, swap = swap is not None, bool(swap)
        days = [d for d in (days[::-1] if swap else days) if d is not None]
        timed = self.vote(self.clock, days[0]) if tail and len(tail) == 4 else bool(tail and len(tail) == 6)
        near = sorted((abs(n - int(tail)), n - int(tail), t, i) for n, t, i in self.days.get(key, ())) if tail else []
        return {"days": days, "sure": sure, "sec": clock if timed else None, "near": [] if timed else near,
                "guess": clock if timed is None else None}


def suggest(app, c, copies, sides, series):
    """Datum k potvrzeni, nebo None.

    copies = [(rozdil, id, cas)] temer stejnych fotek, sides = [(rozdil cisel, id, cas)] sousedu podle cisla souboru.
    sure = jde potvrdit hromadne, rough = den je znamy, ale hodina jen odhadnuta.
    """
    hint, out = series.read(c.get("filename")), None
    shown = {t // DAY * DAY for _, _, t in copies}
    if hint:
        days, sure = hint["days"], hint["sure"]
        # den a mesic rozhodne podobna fotka nebo fotka se stejnym datem v nazvu
        for known in (shown, {t // DAY * DAY for _, _, t, _ in hint["near"]}):
            if not sure and len(known & set(days)) == 1:
                days, sure = sorted(days, key=lambda d: d not in known), True
        day, ref, rough = days[0], None, False
        if shown and day not in shown:
            sure = False
        near = [(n, t, i) for _, n, t, i in hint["near"] if day <= t < day + DAY]
        same = [(t, i) for _, i, t in copies if day <= t < day + DAY]
        if hint["sec"] is not None:
            s = day + hint["sec"]
            ref = same[0][1] if same else None
        elif near:
            n, t, ref = near[0]
            other = next((x for x in near if x[0] * n < 0), None)
            s = t + (other[1] - t) * n // (n - other[0]) if other else t - n        # mezi sousedy, nebo o vterinu vedle
            s = min(max(s, day), day + DAY - 1)
        elif same:
            s, ref = same[0]
        else:
            s, rough = day + (12 * 3600 if hint["guess"] is None else hint["guess"]), True
        out = {"s": s, "src": "name", "ref": ref, "sure": sure, "rough": rough,
               "timed": hint["sec"] is not None, "alt": [d + s - day for d in days[1:]] if not hint["sure"] else []}
    elif copies:
        out = {"s": copies[0][2], "src": "copy", "ref": copies[0][1], "sure": len(shown) == 1}
    elif sides and len({t // DAY for _, _, t in sides}) == 1:
        sides = sorted(sides, key=lambda x: abs(x[0]))
        other = next((x for x in sides if x[0] * sides[0][0] < 0), None)
        s = (sides[0][2] + other[2]) // 2 if other else sides[0][2]
        out = {"s": s, "src": "seq", "ref": sides[0][1], "sure": other is not None}
    if out and not NO_DATE < out["s"] < time.time() + DAY:
        return None
    return out


def neighbours(app, rows, bad, seq, c):
    """[(rozdil cisel, id, cas)] fotek s datem a skoro stejnym cislem souboru."""
    n = number(app, c.get("filename"))
    # vic ruznych fotek se stejnym cislem = pocitadlo uz bezelo znovu a soused nic nedokazuje
    return [(k - n[1], i, app.shot_time(rows[i])) for k in range(n[1] - SEQ_GAP, n[1] + SEQ_GAP + 1) if k != n[1]
            for i in seq[n[0]].get(k, ()) if i not in bad and app.shot_time(rows[i]) is not None
            and not (c.get("camera_id") and rows[i].get("camera_id") and c["camera_id"] != rows[i]["camera_id"])] if n else []


CLEAR = {"key": None, "data": None}
HELD = [0]      # kolikrat se zmenila cekajici data; katalog se pri tom nemeni


def clear_cases(app):
    """Fotky, u kterych je datum jasne a staci ho potvrdit: [{id, s, src, ref, rough, place}]."""
    with app.LOCK:
        rows, bad, seq, series = view(app)
        key = (VIEW["key"], app.LOOKS_REV, HELD[0])
        if CLEAR["key"] == key:
            return CLEAR["data"]
        looks = {i: app.LOOKS[i] for i in rows if i in app.LOOKS and rows[i]["type"] == 1}
        places, place_of = app.view_places()
    # temer stejne fotky se hledaji pres shodne dilky otisku, jako v join_far_copies
    bands, mine, copies = {}, {}, {}
    for i in bad:
        if i in looks and looks[i][3] >= app.FAR_CONTRAST:
            mine[i] = k = app._Look(i, None, looks[i])
            for n in range(app.LOOK_BITS // 16):
                bands.setdefault((n, k.bits >> 16 * n & 0xffff), []).append(i)
    for i, v in looks.items() if mine else ():
        if i in bad or v[3] < app.FAR_CONTRAST:
            continue
        bits = int(v[0], 16)
        for j in {j for n in range(app.LOOK_BITS // 16) for j in bands.get((n, bits >> 16 * n & 0xffff), ())}:
            d = mine[j].differs(app._Look(i, None, v), 16)
            if d <= app.FAR_BITS:
                copies.setdefault(j, []).append((d, i, app.shot_time(rows[i])))
    out = []
    for i in bad:
        if held(rows[i]):
            continue
        near = sorted(copies.get(i, ()))
        got = suggest(app, rows[i], near, neighbours(app, rows, bad, seq, rows[i]), series)
        if not got or not got["sure"]:
            continue
        ref = got["ref"]
        # misto jen od temer stejne fotky, soused v cisle mohl vzniknout jinde
        place = ref if ref in {x[1] for x in near} and app.gps(rows[ref]) and ref in place_of and \
            can_place(app, rows[i]) else None
        out.append({"id": i, "n": rows[i].get("filename"), "old": app.shot_time(rows[i]), "s": got["s"], "src": got["src"],
                    "ref": ref, "rough": got.get("rough", False), "timed": got.get("timed", True), "from": place,
                    "place": places[place_of[place]]["n"] if place else None})
    out.sort(key=lambda x: (x["s"], x["id"]))
    with app.LOCK:
        CLEAR.update(key=key, data=out)
    return out


def overview(app):
    clear = clear_cases(app)
    rows, bad, *_ = view(app)
    with app.LOCK:
        photos = [i for i, c in rows.items() if c["type"] == 1]
        seen = sum(i in app.LOOKS for i in photos)
        fixed = []
        for i, r in state()["fixed"].items():
            if i in rows and record(rows[i]):
                fixed.append({"id": i, "n": rows[i].get("filename"), "old": r["old"]["s"], "s": r["s"], "at": r["at"],
                              "held": held(rows[i]), "wait": app.shot_time(rows[i]) != r["s"]})
        order = sorted((i for i in bad if not held(rows[i])), key=lambda i: (app.shot_time(rows[i]) or 0, rows[i].get("filename") or "", i))
        items = [{"id": i, "n": rows[i].get("filename"), "why": bad[i]} for i in order]
    fixed.sort(key=lambda f: (-f["at"], f["id"]))
    return {"items": items, "fixed": fixed, "seen": seen, "photos": len(photos), "clear": clear, "series": date_finder.groups(app), "ai": os.path.exists(ai_file(app))}


def ai_file(app):
    return os.path.join(app.CACHE_DIR, "ai", "index.db")


class Signs:
    """Znamenka vektoru z indexu hledani v obsahu, jedno cislo na fotku.

    Presne porovnat vsechny vektory trva u 77 tisic fotek pres 5 sekund. Pocet stejnych znamenek je za par setin a presne
    se pak porovna jen CLOSE nejblizsich. Zmereno na skutecne knihovne: v nich bylo vsech 252 hledanych fotek z 252.
    """
    CLOSE = 1000
    BIT = bytes(b"01"[i >> 7] for i in range(256))      # znamenko je nejvyssi bit druheho bajtu cisla float16

    def __init__(self):
        self.lock, self.key, self.last, self.rows = threading.Lock(), None, 0, []

    def load(self, db, path):
        """Docte, co v indexu pribylo; po smazani radku se cte cely znovu (cislo gen zvedne ai_worker.py)."""
        key = (path, db.execute("SELECT v FROM meta WHERE k='gen'").fetchone()[0])
        if key != self.key:
            self.key, self.last, self.rows = key, 0, []
        for n, cid, v in db.execute("SELECT id, cid, v FROM vec WHERE id>? AND kind='look' ORDER BY id", (self.last,)):
            self.rows.append((n, cid, len(v), int(v[1::2].translate(self.BIT), 2)))
            self.last = n

    def similar(self, db, path, cid):
        """[(podobnost, id)] od nejpodobnejsi"""
        me = db.execute("SELECT v FROM vec WHERE kind='look' AND cid=?", (cid,)).fetchone()
        if not me:
            return []
        with self.lock:
            self.load(db, path)
            rows = self.rows[:]
        size, sign = len(me[0]), int(me[0][1::2].translate(self.BIT), 2)
        close = heapq.nsmallest(self.CLOSE, ((bin(s ^ sign).count("1"), n) for n, i, z, s in rows if i != cid and z == size))
        unpack = struct.Struct("{}e".format(size // 2)).unpack
        mine, out = unpack(me[0]), []
        for k in range(0, len(close), 500):     # SQLite nebere libovolne mnoho parametru
            ids = [n for _, n in close[k:k + 500]]
            out += [(_dot(mine, unpack(v)), i) for i, v in db.execute(
                "SELECT cid, v FROM vec WHERE id IN ({})".format(",".join("?" * len(ids))), ids)]
        return sorted(out, reverse=True)


SIGNS = Signs()


def ai_similar(app, cid):
    """[(podobnost, id)] podle hledani v obsahu, kdyz je nainstalovane a fotku uz zna. Index se jen cte."""
    path = ai_file(app)
    if not os.path.exists(path):
        return []
    try:
        with contextlib.closing(sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=5)) as db:
            return SIGNS.similar(db, path, cid)
    except (sqlite3.Error, struct.error, ValueError, TypeError) as e:
        print("Dates: content index not used:", e)
        return []


NEAR = threading.Lock()         # hledani podobnych zabere cely procesor, vic naraz by jen brzdilo zbytek Studia


def near_one(app, cid, gone):
    """near() po jednom; hledani pro fotku, ze ktere uz clovek odesel (gone), se vynecha."""
    with NEAR:
        return {} if gone() else near(app, cid)


def near(app, cid):
    """Fotky s duveryhodnym datem, ktere se podobaji zadane, a dalsi vadne fotky, ktere k ni nejspis patri."""
    rows, bad, seq, series = view(app)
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
                 "loc": bool(app.gps(rows[i]))} for i, r in best]
    copies = sorted((r[0], i, times[i]) for i, r in refs.items() if "copy" in r[1])
    guess = suggest(app, me, copies, neighbours(app, rows, bad, seq, me), series)
    if guess and guess["ref"] and guess["ref"] not in refs:     # soused z tehoz dne muze mit cislo dal nez SEQ_GAP
        refs[guess["ref"]] = [-1, {"seq"}]
    return {"id": cid, "guess": guess, "n": me.get("filename"), "s": times[cid], "why": why, "look": cid in looks,
            "placed": not can_place(app, me), "refs": out(refs, LIMIT), "mates": out(mates, 60)}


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


EDITED = "Fotka je v Monumentu otočená nebo upravená a není to JPEG. Změna data by jí v Monumentu poškodila originál, proto zůstalo původní."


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
        rows, bad, *_ = view(app)
        if cid not in bad or any(i not in bad or i == cid for i in mates):
            raise DateError("Tahle fotka už opravu nepotřebuje")
        dates = plan(app, rows, bad, cid, mates, when)
        if not all(NO_DATE < s < time.time() + 86400 for s in dates.values()):
            raise DateError("Některá z fotek by dostala datum mimo rozsah, oprav ji zvlášť")
        source = rows.get(p["place"]) if type(p.get("place")) is int else None
        return write(app, rows, dates, {i: source for i in dates} if source else {}, {i: refs for i in dates})


def fix_many(app, p):
    """Potvrzeny seznam jasnych pripadu. Bere jen to, co server sam nabidl a clovek videl."""
    with writing():
        rows, *_ = view(app)
        offer = {x["id"]: x for x in clear_cases(app)}
        items = p.get("items")
        if not isinstance(items, list) or not 0 < len(items) <= 200:
            raise DateError("Nejsou vybrané žádné položky")
        dates = {}
        for x in items:
            if not isinstance(x, dict) or x.get("id") not in offer or offer[x["id"]]["s"] != x.get("s"):
                raise DateError("Návrhy se mezitím změnily, zkontroluj je znovu")
            dates[x["id"]] = x["s"]
        return write(app, rows, dates, {i: rows[offer[i]["from"]] for i in dates if offer[i]["from"]},
                     {i: [offer[i]["ref"]] if offer[i]["ref"] else [] for i in dates})


def can_place(app, c):
    """Lze fotce doplnit misto? Jen kdyz zadne nema a jde do ni zapsat poloha (viz file_fix.py)."""
    return is_jpeg(c) and not c.get("location_id") and not app.gps(c)


def write(app, rows, dates, sources, refs):
    """Zapise data {id: cas}, overi je a puvodni hodnoty ulozi pro vraceni.

    Polohu podle fotek sources {id: radek} si jen zapamatuje a doplni ji zapis do souboru (file_fix.py) nebo export:
    udaj o miste (location_id) Monument vzdycky odmitl (firmware 3.3.5, chyba 400), proto se mu neposila.
    """
    keep = {i for i in dates if rows[i].get("edited")}       # viz held()
    errors = {i: EDITED for i in keep if not is_jpeg(rows[i])}
    where = {i: app.gps(c) for i, c in sources.items() if app.gps(c) and can_place(app, rows[i])}
    with LOCK:
        fixed, before = state()["fixed"], {}
        for i, s in dates.items():
            if i in errors:
                continue
            c, last = rows[i], record(rows[i])
            before[i] = fixed.get(i)
            old = last["old"] if last else {"s": app.shot_time(c), "at": c.get("taken_at")}
            fixed[i] = {"old": old, "s": s, "at": int(time.time()), "sum": c.get("checksum"), "refs": refs[i], "held": i in keep,
                        "pos": where.get(i) or (last or {}).get("pos")}
        save(app)       # puvodni hodnoty musi byt na disku driv, nez je zarizeni prepise
        HELD[0] += 1
    sent = {i: s for i, s in dates.items() if i not in keep}
    errors.update(put_dates(app, sent))
    done, fresh = wait_for(app, lambda t: all(app.shot_time(t.get(i, {})) == s for i, s in sent.items() if i not in errors)) \
        if sent else (True, False)
    with app.LOCK, LOCK:
        now = app.CAT.tables["content"]
        first = next(iter(errors.values()), None)
        for i in set(errors) - keep:
            if app.shot_time(now.get(i, {})) == dates[i]:      # odpoved se ztratila, zmena ne
                del errors[i]
            elif fresh:
                if before[i]:
                    fixed[i] = before[i]
                else:
                    fixed.pop(i, None)
        save(app)
    if len(errors) == len(dates):
        if first == EDITED:
            raise DateError(EDITED)
        raise DateError("Zařízení změnu data nepřijalo: {}".format(first))
    return {"done": [i for i in dates if i not in errors], "failed": len(errors), "held": len(keep - set(errors)),
            "placed": sum(i not in errors for i in where), "stale": not done}


NO_UNDO = "Fotka je v Monumentu otočená nebo upravená, vrácení data by jí v Monumentu poškodilo originál. Můžeš jí dát jiné datum, zapíše se do souboru."


def undo(app, p):
    ids = _ids(p.get("ids"))
    with writing():
        rows, *_ = view(app)
        with LOCK:
            old = {i: dict(record(rows[i])) for i in ids if i in rows and record(rows[i])}
        if not old:
            raise DateError("Tahle změna už je vrácená")
        # cekajici datum Monument nikdy nedostal; upravene fotce se zadne posilat nesmi, viz held()
        home = {i for i in old if held(rows[i]) and rows[i].get("taken_at") == old[i]["old"]["at"]}
        stuck = {i for i in old if rows[i].get("edited")} - home
        if stuck == set(old):
            raise DateError(NO_UNDO)

        def value(r):
            at = r["old"]["at"] or 0
            return at if at <= NO_DATE else r["old"]["s"]

        def back(t, i):
            c, r = t.get(i, {}), old[i]
            if value(r) <= NO_DATE:
                return (c.get("taken_at") or 0) <= NO_DATE
            return app.shot_time(c) == r["old"]["s"]
        errors = put_dates(app, {i: value(r) for i, r in old.items() if i not in home | stuck})
        if set(old) - home - stuck:
            wait_for(app, lambda t: all(back(t, i) for i in old if i not in errors and i not in home | stuck))
        with app.LOCK, LOCK:
            now = app.CAT.tables["content"]
            done = [i for i in old if i in home or i not in stuck and back(now, i)]
            HELD[0] += 1
            for i in done:
                state()["fixed"].pop(i, None)
            save(app)
        if not done:
            raise DateError("Monument původní stav nevrátil: {}".format(next(iter(errors.values())) if errors
                            else "prázdné datum nejspíš zapsat neumí"))
        return {"done": done, "failed": len(old) - len(done)}


def keep(app, p):
    """Datum je v poradku (treba u skenu), fotka se uz nebude nabizet; on=false to vrati."""
    rows, *_ = view(app)
    with LOCK:
        for i in _ids(p.get("ids")):
            if p.get("on") is False:
                state()["ok"].pop(i, None)
            elif i in rows:
                state()["ok"][i] = app.shot_time(rows[i])
        HELD[0] += 1        # jinak by se dal nabizela mezi jasnymi pripady
        save(app)
    return {"ok": True}


def keep_too(app, old, new):
    """Kdyz clovek u puvodni fotky potvrdil, ze podezrele datum je spravne, plati to i pro tu, ktera ji nahrazuje."""
    with LOCK:
        ok = state()["ok"]
        if old["id"] in ok and ok[old["id"]] == app.shot_time(old) == app.shot_time(new):
            ok[new["id"]] = ok[old["id"]]
            save(app)


def hints(app, p):
    """Co se vi o vybrane serii: ktere fotky maji podezrele datum a u kterych je datum jasne, nejjistejsi napred."""
    ids = set(_ids(p.get("ids")))
    clear = [x for x in clear_cases(app) if x["id"] in ids]
    rows, bad, *_ = view(app)
    bad = {i: why for i, why in bad.items() if not held(rows[i])}
    clear.sort(key=lambda x: x["rough"])
    return {"bad": sorted(ids & set(bad)), "named": sorted(i for i in ids if bad.get(i) == "name"),
            "hints": [{k: x[k] for k in ("id", "s", "src", "rough", "timed")} for x in clear]}


def set_dates(app, p):
    """Data serie vybrane v Knihovne, jak je clovek videl a potvrdil. Na rozdil od fix() nemusi byt puvodni datum podezrele."""
    items = p.get("items")
    if not isinstance(items, list) or not 0 < len(items) <= 200:
        raise DateError("Nejsou vybrané žádné položky")
    dates = {}
    for x in items:
        if not isinstance(x, dict) or type(x.get("id")) is not int or type(x.get("s")) is not int:
            raise DateError("Zadej datum")
        if not NO_DATE < x["s"] < time.time() + DAY:
            raise DateError("Datum musí být od roku 1970 do dneška")
        dates[x["id"]] = x["s"]
    with writing():
        rows, *_ = view(app)
        if any(i not in rows for i in dates):
            raise DateError("Opravovat jde jen vlastní fotky")
        return write(app, rows, dates, {}, {i: [] for i in dates})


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
    r, when = record(c), true_time(app, c)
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
def get(app, path, q, gone=lambda: False):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/dates.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/series.js":
        return "text/javascript; charset=utf-8", SERIES_JS
    if path == "/finder.js":
        return "text/javascript; charset=utf-8", date_finder.JS
    if path == "/api/dates":
        return "application/json", overview(app)
    if path == "/api/dates_near":
        return "application/json", near_one(app, int(q["id"]), gone)
    if path == "/api/dates_series":
        return "application/json", date_finder.propose(app, int(q["key"]), gone)
    return None


def post(app, path, p):
    if path != "/api/dates":
        return None
    act = {"fix": fix, "fix_many": fix_many, "undo": undo, "keep": keep, "hints": hints, "set": set_dates}.get(p.get("do"))
    if not act:
        raise DateError("Neznámá akce")
    return act(app, p)


import date_finder      # noqa: E402  az na konci, sam pouziva tenhle modul
