#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Monument Studio - desktopovy klient pro Monument (Monument Labs) po smrti cloudu.
Komunikuje PRIMO s API zarizeni (https://<ip>:8201/v2/...), bez cloudu.

Jen standardni knihovna Pythonu 3.8+. Nic se neinstaluje.
Spusteni:   python monument_studio.py     (pak se otevre prohlizec)

Pristupove udaje patri do config.json (zalozka Nastaveni), ne do tohoto souboru.
Authorization je klic k zarizeni - nesdilej ho.
"""

import calendar, gzip, json, os, re, ssl, threading, time, unicodedata, webbrowser
import urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ======================= CONFIG (vychozi hodnoty) =======================
CONFIG = {
    # Doplnte v zalozce Nastaveni v UI (ulozi se do config.json).
    # clid a Authorization vytahnete z parovaneho telefonu pres mitmproxy (viz README).
    "host": "192.168.1.50",   # IP vaseho Monumentu v LAN (nebo pres VPN)
    "port": 8201,
    "clid": "",
    "auth": "",               # Authorization hlavicka = klic k zarizeni
    "serial": "",             # napr. 312A12-00000000
    "lang": "en",
}
UI_PORT = 8787
APP_DIR = os.path.dirname(os.path.abspath(__file__))
CACHE_DIR = os.path.join(APP_DIR, "cache")
THUMB_DIR = os.path.join(CACHE_DIR, "thumbs")
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
CATALOG_FILE = os.path.join(CACHE_DIR, "catalog.json")

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                CONFIG.update(json.load(f))
        except Exception as e:
            print("config.json se nepodarilo nacist:", e)


def write_atomic(path, text):
    """Zapis pres docasny soubor, aby pad uprostred nenechal poskozeny soubor."""
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


# ======================= nizkourovnove volani API =======================
def dev_headers():
    return {
        "clid": str(CONFIG["clid"]),
        "Authorization": CONFIG["auth"],
        "X-Monument-Serial": CONFIG["serial"],
        "X-Monument-Client-Type": "android",
        "X-Monument-Lang": CONFIG.get("lang", "en"),
        "X-Monument-Client-Screen-Size": "1440x3120",
        "X-Monument-Client-Timezone": "Europe/Prague",
        "mduid": "1",
        "Connection": "close",
    }


def dev_url(path):
    # Vzdy jen relativni cesta: hlavicky nesou klic, na cizi adresu nesmi odejit.
    path = path.lstrip("/")
    if not path.startswith("v2/"):
        path = "v2/" + path
    return "https://{}:{}/{}".format(CONFIG["host"], CONFIG["port"], path)


def dev_open(path, method="GET", body=None, extra_headers=None, timeout=30):
    """Otevre spojeni a vrati response; HTTP chyby vyhazuje jako HTTPError."""
    h = dev_headers()
    h.update(extra_headers or {})
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json; charset=UTF-8"
    elif method == "POST":
        data = b""
    req = urllib.request.Request(dev_url(path), data=data, headers=h, method=method)
    return urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX)


def dev_request(path, method="GET", body=None, timeout=30):
    """Vrati (status, headers_dict, bytes). Status 0 = zarizeni neodpovedelo."""
    try:
        try:
            r = dev_open(path, method, body, timeout=timeout)
        except urllib.error.HTTPError as e:
            r = e
        with r:
            raw = r.read()
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            if hdrs.get("content-encoding", "").lower() == "gzip":
                raw = gzip.decompress(raw)
            return r.status if hasattr(r, "status") else r.code, hdrs, raw
    except Exception as e:
        return 0, {}, json.dumps({"message": "Zařízení neodpovídá: {}".format(e)}).encode()


def dev_json(path, method="GET", body=None, timeout=30):
    st, _, raw = dev_request(path, method, body, timeout)
    txt = raw.decode("utf-8", "replace")
    try:
        return st, json.loads(txt)
    except Exception:
        return st, {"_raw": txt[:2000]}


# ======================= katalog (transactions -> stav DB) =======================
# Zarizeni nevydava seznam fotek, ale log zmen. Typy transakci (overeno v Android appce):
TX_UPSERT, TX_RESOURCE, TX_DELETE, TX_DELETE_ALL = 10, 11, 20, 21
CATALOG_VERSION = 2

# Sloupce, ktere aplikace pouziva; zbytek by jen nafukoval cache. None = vsechny.
KEEP = {
    "content": {"location_id", "status", "type", "user_id", "camera_id", "stored_at", "taken_at",
                "taken", "tzo", "width", "height", "geo_lat", "geo_lon", "aperture", "exposure_time",
                "focal_length", "iso", "checksum", "filename", "filesize", "deleted_at", "edited", "duration"},
    "facecontent": {"content_id", "person_id"},
    "tagcontent": {"content_id", "tag_id"},
    "tag": None, "album": None, "albumcontent": None, "albumfolder": None, "albumfolderalbum": None,
    "camera": None, "client": None, "fave": None, "location": None, "person": None,
    "translation": None, "user": None, "usershare": None, "volume": None,
}


class Catalog:
    """Stav databaze zarizeni slozeny z logu transakci."""

    def __init__(self):
        self.tables = {t: {} for t in KEEP}
        self.last_tid = 0
        self.built = 0

    def apply(self, tx):
        tid = tx.get("tid") or 0
        table = (tx.get("table") or "").lower()
        rows = tx.get("rows") or []
        kind = tx.get("type", TX_UPSERT)
        self.last_tid = max(self.last_tid, tid)
        if table not in KEEP:
            return
        t = self.tables[table]
        if kind == TX_DELETE_ALL:
            t.clear()
            return
        keep = KEEP[table]
        for row in rows:
            rid = row.get("id")
            if rid is None:
                continue
            if kind == TX_UPSERT:
                cur = t.setdefault(rid, {"id": rid})
                cur.update(row if keep is None else {k: v for k, v in row.items() if k in keep})
            elif kind == TX_DELETE:
                t.pop(rid, None)
                if table == "content":
                    forget_thumb(rid)
            elif kind == TX_RESOURCE and table == "content":
                forget_thumb(rid)

    def prune(self):
        """Zahodi vazby na uz neexistujici fotky (po uplnem stazeni jich jsou desetitisice)."""
        content = self.tables["content"]
        for name in ("albumcontent", "facecontent", "tagcontent", "fave"):
            self.tables[name] = {k: v for k, v in self.tables[name].items() if v.get("content_id") in content}

    def dumps(self):
        return json.dumps({"version": CATALOG_VERSION, "built": self.built, "last_tid": self.last_tid,
                           "tables": {t: list(v.values()) for t, v in self.tables.items()}},
                          separators=(",", ":"))

    @classmethod
    def loads(cls, text):
        """Vrati (katalog, je_aktualni_format)."""
        data = json.loads(text)
        c = cls()
        c.built = data.get("built") or 0
        for t, rows in data.get("tables", {}).items():
            if t in KEEP:
                c.tables[t] = {r["id"]: r for r in rows if r.get("id") is not None}
        current = data.get("version") == CATALOG_VERSION
        if current:
            c.last_tid = data.get("last_tid") or 0
        return c, current


LOCK = threading.RLock()        # chrani CAT, REV a VIEWS
SYNC_LOCK = threading.Lock()    # vzdy bezi nejvys jedna synchronizace
CAT = None
REV = 0                         # zvysi se pri kazde zmene katalogu
NEEDS_FULL = True
PENDING = None                  # rozdelane uplne stazeni; po vypadku se v nem pokracuje
VIEWS = {}                      # odvozena data platna pro aktualni REV
SYNC = {"running": False, "full": False, "tid": 0, "target": 0, "error": None}
_save_timer = None


def forget_thumb(cid):
    try:
        os.remove(thumb_path(cid))
    except OSError:
        pass


def set_catalog(cat):
    global CAT, REV
    with LOCK:
        CAT = cat
        REV += 1
        VIEWS.clear()


def save_catalog():
    with LOCK:
        text = CAT.dumps()
    write_atomic(CATALOG_FILE, text)


def save_catalog_soon():
    global _save_timer
    with LOCK:
        if _save_timer:
            _save_timer.cancel()
        _save_timer = threading.Timer(3, save_catalog)
        _save_timer.daemon = True
        _save_timer.start()


def load_catalog():
    global NEEDS_FULL
    if not os.path.exists(CATALOG_FILE):
        return
    try:
        with open(CATALOG_FILE, encoding="utf-8") as f:
            cat, current = Catalog.loads(f.read())
    except Exception as e:
        print("Katalog se nepodarilo nacist, stahne se znovu:", e)
        return
    NEEDS_FULL = not current
    set_catalog(cat)


def dev_retry(path, attempts=5):
    """GET s opakovanim: zarizeni po startu na chvili vypadava (502, timeouty)."""
    for i in range(attempts):
        st, data = dev_json(path, timeout=60)
        if st == 200:
            return data
        if 400 <= st < 500:
            break
        if i < attempts - 1:
            time.sleep(min(2 ** i, 10))
    raise RuntimeError("{} (HTTP {})".format(dev_message(data) or "Zařízení vrátilo chybu", st))


def sync(full=False):
    """Dotahne nove transakce. Vrati True, kdyz se katalog zmenil."""
    global NEEDS_FULL, PENDING
    with SYNC_LOCK:
        SYNC.update(running=True, error=None)
        changed = False
        try:
            target = int(dev_retry("v2/events").get("lastTransactionId") or 0)
            with LOCK:
                # nizsi cislo nez u nas = zarizeni bylo resetovane
                full = full or NEEDS_FULL or CAT is None or CAT.last_tid > target
                if full:
                    if PENDING is None or PENDING.last_tid > target:
                        PENDING = Catalog()
                    cat = PENDING
                else:
                    cat = CAT
            SYNC.update(full=full, tid=cat.last_tid, target=target)
            while cat.last_tid < target:
                since = cat.last_tid + 1
                txs = dev_retry("v2/transactions?since={}".format(since))
                if not isinstance(txs, list):
                    raise RuntimeError("Zařízení vrátilo neočekávaný seznam změn")
                if not txs:
                    cat.last_tid = target
                    break
                with LOCK:
                    for tx in txs:
                        cat.apply(tx)
                    if cat.last_tid < since:
                        raise RuntimeError("Seznam změn ze zařízení se neposouvá")
                changed = True
                SYNC["tid"] = cat.last_tid
            if full or changed:
                if full:
                    cat.prune()
                    PENDING, NEEDS_FULL = None, False
            cat.built = int(time.time())
            if full or changed:
                set_catalog(cat)
                save_catalog_soon()
            return full or changed
        except Exception as e:
            SYNC["error"] = str(e)
            if not full and changed:
                set_catalog(cat)    # cast zmen uz je zapracovana, at je videt
            raise
        finally:
            SYNC["running"] = False


def sync_background(full=False):
    def run():
        try:
            sync(full)
        except Exception as e:
            print("Sync:", e)
    if not SYNC_LOCK.locked():
        SYNC["running"] = True
        threading.Thread(target=run, daemon=True).start()


# ======================= odvozeni prehledne knihovny =======================
_FN_DATE = [
    # 20211024_162822, IMG-20210101-WA0001, 2020-03-15
    re.compile(r"(?<!\d)(?P<y>(?:19|20)\d\d)[-_.]?(?P<m>0[1-9]|1[0-2])[-_.]?(?P<d>0[1-9]|[12]\d|3[01])"
               r"(?:[-_. T]*(?P<H>[01]\d|2[0-3])[-_.:]?(?P<M>[0-5]\d)[-_.:]?(?P<S>[0-5]\d))?(?!\d)"),
    # 26. 06. 2025
    re.compile(r"(?<!\d)(?P<d>0?[1-9]|[12]\d|3[01])\. ?(?P<m>0?[1-9]|1[0-2])\. ?(?P<y>(?:19|20)\d\d)(?!\d)"),
]
_FN_EPOCH = re.compile(r"(?<!\d)(1\d{9})\d{3}(?!\d)")


def _wall(y, mo, d, h=0, mi=0, s=0):
    """Mistni cas jako cislo (sekundy, jako by slo o UTC); None pro neplatne datum."""
    try:
        if not 1 <= d <= calendar.monthrange(y, mo)[1]:
            return None
        return calendar.timegm((y, mo, d, h, mi, s, 0, 0, 0))
    except Exception:
        return None


def date_from_name(name):
    for rx in _FN_DATE:
        m = rx.search(name or "")
        if m:
            g = m.groupdict()
            ts = _wall(*(int(g.get(k) or 0) for k in "ymdHMS"))
            if ts is not None and ts < time.time() + 86400:
                return ts
    m = _FN_EPOCH.search(name or "")
    if m and int(m.group(1)) < time.time():
        t = time.localtime(int(m.group(1)))
        return calendar.timegm(t)
    return None


def shot_time(c):
    """Cas porizeni v miste porizeni, nebo None kdyz ho nezname.

    Fotky bez EXIF maji na zarizeni taken_at 0 nebo rok 1905; u nich se zkusi nazev souboru.
    """
    at = c.get("taken_at") or 0
    if at <= 86400:
        return date_from_name(c.get("filename"))
    s = c.get("taken") or ""
    try:
        ts = _wall(int(s[0:4]), int(s[5:7]), int(s[8:10]), int(s[11:13]), int(s[14:16]), int(s[17:19]))
        if ts is not None:
            return ts
    except ValueError:
        pass
    return int(at) + 60 * (c.get("tzo") or 0)


def cached_view(fn):
    def wrapper():
        with LOCK:
            if fn.__name__ not in VIEWS:
                VIEWS[fn.__name__] = fn(CAT)
            return VIEWS[fn.__name__]
    return wrapper


def my_user_id(cat):
    for c in cat.tables["client"].values():
        if str(c["id"]) == str(CONFIG["clid"]):
            return c.get("user_id")
    return None


def _item(c, favs):
    it = {"id": c["id"], "u": c.get("user_id"), "s": shot_time(c), "n": c.get("filename")}
    if c.get("type") == 2:
        it["v"] = 1
        it["dur"] = round(c.get("duration") or 0)
    if c["id"] in favs:
        it["fav"] = 1
    return it


@cached_view
def view_library(cat):
    T = cat.tables
    me = my_user_id(cat)
    favs = {f.get("content_id") for f in T["fave"].values() if me is None or f.get("user_id") == me}
    # radky bez typu jsou zbytky po smazanych polozkach, deleted_at = kos
    live = [c for c in T["content"].values() if c.get("type") and not c.get("deleted_at")]
    live.sort(key=lambda c: c["id"])
    items, seen = [], set()
    for c in live:
        it = _item(c, favs)
        if c.get("checksum"):
            key = (c.get("user_id"), c["checksum"])
            if key in seen:
                it["dup"] = 1
            seen.add(key)
        items.append(it)
    items.sort(key=lambda i: (i["s"] is not None, i["s"] or 0, i["id"]), reverse=True)
    order = {it["id"]: n for n, it in enumerate(items)}

    in_album, in_person = {}, {}
    for r in T["albumcontent"].values():
        if r.get("content_id") in order:
            in_album.setdefault(r.get("album_id"), set()).add(r["content_id"])
    for r in T["facecontent"].values():
        if r.get("person_id") and r.get("content_id") in order:
            in_person.setdefault(r["person_id"], set()).add(r["content_id"])
    folder_of = {r.get("album_id"): r.get("folder_id") for r in T["albumfolderalbum"].values()}
    albums = []
    for a in T["album"].values():
        ids = sorted(in_album.get(a["id"], ()), key=order.get)
        cover = a.get("cover_photo_id")
        folder = T["albumfolder"].get(folder_of.get(a["id"]), {})
        albums.append({"id": a["id"], "name": a.get("name") or "Album {}".format(a["id"]), "ids": ids,
                       "cover": cover if cover in order else (ids[0] if ids else None),
                       "hidden": bool(a.get("hidden")), "created": a.get("created_at") or 0,
                       "u": a.get("user_id"), "folder": folder.get("name")})
    people = []
    for p in T["person"].values():
        ids = in_person.get(p["id"])
        if ids:
            people.append({"id": p["id"], "name": p.get("name") or None, "ids": sorted(ids, key=order.get)})
    people.sort(key=lambda p: (p["name"] is None, -len(p["ids"])))
    owners = {i["u"] for i in items}
    users = [{"id": u["id"], "name": u.get("name"), "me": u["id"] == me, "has": u["id"] in owners}
             for u in T["user"].values()]
    return {"built": cat.built, "items": items, "albums": albums, "people": people, "users": users,
            "me": me, "trash": len(trash_rows(cat, me))}


def trash_rows(cat, me):
    return [c for c in cat.tables["content"].values()
            if c.get("type") and c.get("deleted_at") and (me is None or c.get("user_id") == me)]


@cached_view
def view_trash(cat):
    rows = trash_rows(cat, my_user_id(cat))
    rows.sort(key=lambda c: (c["deleted_at"], c["id"]), reverse=True)
    out = []
    for c in rows:
        it = _item(c, ())
        it["del"] = c["deleted_at"]
        out.append(it)
    return {"items": out}


@cached_view
def view_library_json(cat):
    return json.dumps(dict(view_library(), ready=True, rev=REV), separators=(",", ":")).encode("utf-8")


# ------- hledani -------
MONTHS = ["leden", "unor", "brezen", "duben", "kveten", "cerven", "cervenec", "srpen",
          "zari", "rijen", "listopad", "prosinec"]


def words(s):
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode().lower()
    return " ".join(re.findall(r"[a-z0-9]+", s))


def place_names(cat):
    """location_id -> seznam nazvu (misto, ctvrt, mesto, kraj, zeme) ve vsech jazycich."""
    tr = {}
    for t in cat.tables["translation"].values():
        tr.setdefault((t.get("type"), t.get("record_id")), []).append((t.get("language"), t.get("string")))
    out = {}
    for l in cat.tables["location"].values():
        parts = [[("en", l.get("name"))], [("en", l.get("district"))]]
        for kind, col in ((1, "city_id"), (2, "county_id"), (3, "state_id"), (4, "country_id")):
            parts.append(tr.get((kind, l.get(col)), []))
        out[l["id"]] = parts
    return out


@cached_view
def view_search_index(cat):
    T = cat.tables
    places = {k: words(" ".join(n for p in v for _, n in p if n)) for k, v in place_names(cat).items()}
    cams = {k: words(v.get("display_name") or v.get("model") or "") for k, v in T["camera"].items()}
    tags = {k: words(v.get("name") or "") for k, v in T["tag"].items()}
    names = {k: words(v["name"]) for k, v in T["person"].items() if v.get("name")}
    extra = {}
    for r in T["tagcontent"].values():
        extra.setdefault(r.get("content_id"), set()).add(tags.get(r.get("tag_id"), ""))
    for r in T["facecontent"].values():
        if r.get("person_id") in names:
            extra.setdefault(r.get("content_id"), set()).add(names[r["person_id"]])
    index = []
    for it in view_library()["items"]:
        c = T["content"][it["id"]]
        bits = [words(c.get("filename") or ""), places.get(c.get("location_id"), ""),
                cams.get(c.get("camera_id"), "")]
        bits.extend(extra.get(it["id"], ()))
        if it["s"] is not None:
            t = time.gmtime(it["s"])
            bits.append("{:04d}{:02d}{:02d} {}".format(t.tm_year, t.tm_mon, t.tm_mday, MONTHS[t.tm_mon - 1]))
        index.append((it["id"], " " + " ".join(bits)))
    return index


def search(q):
    q = re.sub(r"\b(\d{1,2})\. ?(\d{1,2})\. ?(\d{4})\b",
               lambda m: "{}{:02d}{:02d}".format(m[3], int(m[2]), int(m[1])), q)
    q = re.sub(r"\b(\d{1,2})[./] ?(\d{4})\b", lambda m: "{}{:02d}".format(m[2], int(m[1])), q)
    q = re.sub(r"\b(\d{4})-(\d{2})(?:-(\d{2}))?\b", lambda m: m[1] + m[2] + (m[3] or ""), q)
    tokens = [" " + w for w in words(q).split()]
    if not tokens:
        return []
    return [cid for cid, blob in view_search_index() if all(t in blob for t in tokens)]


def item_detail(cid):
    with LOCK:
        T = CAT.tables
        c = T["content"].get(cid)
        if not c:
            return None
        place = []
        for part in place_names(CAT).get(c.get("location_id"), []):
            name = next((n for lang, n in part if lang == "en" and n), None)
            if name and name not in place:
                place.append(name)
        cam = T["camera"].get(c.get("camera_id"), {})
        people = {r.get("person_id") for r in T["facecontent"].values() if r.get("content_id") == cid}
        return {
            "id": cid, "name": c.get("filename"), "size": c.get("filesize"), "w": c.get("width"), "h": c.get("height"),
            "s": shot_time(c), "guessed": (c.get("taken_at") or 0) <= 86400, "stored": c.get("stored_at"),
            "place": ", ".join(place), "lat": c.get("geo_lat"), "lon": c.get("geo_lon"),
            "camera": cam.get("display_name") or cam.get("model"),
            "aperture": c.get("aperture"), "exposure": c.get("exposure_time"),
            "focal": c.get("focal_length"), "iso": c.get("iso"),
            "owner": T["user"].get(c.get("user_id"), {}).get("name"),
            "albums": [{"id": a["id"], "name": a["name"]} for a in view_library()["albums"] if cid in a["ids"]],
            "people": [{"id": p, "name": T["person"][p]["name"]} for p in people
                       if p in T["person"] and T["person"][p].get("name")],
        }


# ======================= zmeny na zarizeni =======================
class OpError(Exception):
    pass


def _ids(p, key="ids"):
    v = p.get(key)
    if not isinstance(v, list) or not v or not all(type(i) is int for i in v):
        raise OpError("Nejsou vybrané žádné položky")
    return v


def _id(p, key):
    if type(p.get(key)) is not int:
        raise OpError("Chybí {}".format(key))
    return p[key]


def _name(p):
    name = str(p.get("name") or "").strip()
    if not name:
        raise OpError("Zadej název alba")
    return name


# nazev -> (metoda, cesta, telo); tvary pozadavku odpovidaji Android appce
OPS = {
    "album_create": lambda p: ("POST", "v2/album", {"name": _name(p), "cids": _ids(p) if p.get("ids") else [],
                                                    "folder_id": 0}),
    "album_rename": lambda p: ("PUT", "v2/album/{}".format(_id(p, "album")), {"name": _name(p)}),
    "album_cover": lambda p: ("PUT", "v2/album/{}".format(_id(p, "album")), {"cover_photo_id": _id(p, "id")}),
    "album_delete": lambda p: ("DELETE", "v2/album/{}".format(_id(p, "album")), None),
    "album_add": lambda p: ("POST", "v2/album/{}/content".format(_id(p, "album")), _ids(p)),
    "album_remove": lambda p: ("DELETE", "v2/album/{}/content".format(_id(p, "album")), _ids(p)),
    "fav_add": lambda p: ("POST", "v2/faves", _ids(p)),
    "fav_remove": lambda p: ("DELETE", "v2/faves", _ids(p)),
    "trash": lambda p: ("DELETE", "v2/content", _ids(p)),
    "recover": lambda p: ("POST", "v2/content/recover", _ids(p)),
    "restart": lambda p: ("POST", "v2/device/restart", None),
}


def dev_message(data):
    """Text chyby ze zarizeni: bud {"message"}, nebo dialog pro mobilni appku {"ui": {"message"}}."""
    if not isinstance(data, dict):
        return None
    ui = data.get("ui")
    return data.get("message") or (ui.get("message") if isinstance(ui, dict) else None)


def run_op(p):
    if p.get("op") not in OPS:
        raise OpError("Neznámá akce")
    if p["op"] != "restart" and (CAT is None or NEEDS_FULL):
        raise OpError("Počkej, až se dokončí stažení katalogu")
    method, path, body = OPS[p["op"]](p)
    with LOCK:
        before, rev = set(CAT.tables["album"]) if CAT else set(), REV
    st, data = dev_json(path, method, body, timeout=120)
    if not 200 <= st < 300:
        raise OpError("Zařízení akci odmítlo: {} (HTTP {})".format(dev_message(data) or "bez vysvětlení", st))
    out = {"ok": True}
    if p["op"] == "restart":
        return out
    # zmena se do logu transakci muze propsat se zpozdenim
    for delay in (0, 0.4, 0.8, 1.5):
        time.sleep(delay)
        try:
            if sync() or REV != rev:
                break
        except Exception:
            out["stale"] = True
            break
    else:
        out["stale"] = True
    if p["op"] == "album_create":
        with LOCK:
            new = set(CAT.tables["album"]) - before
        out["album"] = max(new) if new else None
    return out


# ======================= obrazky =======================
# Velikosti, ktere zarizeni opravdu zna: tn (nahled), fs (obrazovka / prehratelne video), orig.
SIZES = ("tn", "fs", "orig")


def thumb_path(cid):
    return os.path.join(THUMB_DIR, "{}_tn.jpg".format(cid))


def image_path(cid, size):
    path = "v2/content/{}?size={}".format(cid, size)
    c = CAT.tables["content"].get(cid, {}) if CAT else {}
    if size == "tn" or (size == "fs" and c.get("type") != 2):
        path += "&format=jpeg"
    return path


def get_thumb(cid):
    cache = thumb_path(cid)
    try:
        with open(cache, "rb") as f:
            raw = f.read()
        if raw:
            return raw
    except OSError:
        pass
    st, hd, raw = dev_request(image_path(cid, "tn"))
    if st != 200 or not raw or not hd.get("content-type", "").startswith("image/"):
        return None
    tmp = "{}.{}.tmp".format(cache, threading.get_ident())
    try:
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, cache)
    except OSError:
        pass
    return raw


# ======================= export / zaloha =======================
EXPORT_JOBS = {}


def safe_name(name, cid):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", os.path.basename(name or "")).strip(" .")
    return name or "{}.jpg".format(cid)


def export_one(cid, out_dir, by_month, used):
    """Stahne original do slozky. Vrati 'ok' nebo 'skip' (uz tam je)."""
    c = CAT.tables["content"].get(cid)
    if not c:
        raise RuntimeError("položka už v katalogu není")
    ts = shot_time(c)
    if by_month:
        out_dir = os.path.join(out_dir, time.strftime(os.path.join("%Y", "%m"), time.gmtime(ts)) if ts is not None
                               else "Bez data")
    os.makedirs(out_dir, exist_ok=True)
    name = safe_name(c.get("filename"), cid)
    path = os.path.join(out_dir, name)
    size = c.get("filesize")

    def taken(p):
        return p.lower() in used or (os.path.exists(p) and os.path.getsize(p) != size)
    if taken(path):     # jina fotka se stejnym nazvem
        base, ext = os.path.splitext(name)
        path = os.path.join(out_dir, "{}_{}{}".format(base, cid, ext))
    used.add(path.lower())
    if os.path.exists(path) and os.path.getsize(path) == size:
        return "skip"
    part = path + ".part"
    try:
        with dev_open(image_path(cid, "orig"), timeout=120) as r, open(part, "wb") as f:
            if not re.match(r"image/|video/|application/octet", r.headers.get("Content-Type", "")):
                raise RuntimeError("zařízení nevrátilo soubor")
            expected = int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
            if expected and f.tell() != expected:
                raise RuntimeError("stahování se přerušilo")
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    if ts is not None:
        try:
            stamp = time.mktime(time.gmtime(ts)[:8] + (-1,))
            os.utime(path, (stamp, stamp))
        except (OverflowError, ValueError, OSError):
            pass
    return "ok"


def export_worker(job, ids, by_month):
    used = set()
    for cid in ids:
        if job["cancel"]:
            break
        try:
            job[export_one(cid, job["dir"], by_month, used)] += 1
        except Exception as e:
            job["fail"] += 1
            job["errors"].append("{}: {}".format(cid, e))
        job["done"] += 1
    job["finished"] = True


# ======================= HTTP server (UI + proxy) =======================
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {"Cache-Control": "no-store"}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except OSError:
            pass

    def _trusted(self):
        """Server jen pro tenhle pocitac a tuhle stranku: cizi web nesmi pres prohlizec
        sahat na zarizeni (kontrola Host brani DNS rebindingu, Origin cizim strankam)."""
        allowed = {"127.0.0.1:{}".format(UI_PORT), "localhost:{}".format(UI_PORT)}
        if self.headers.get("Host") not in allowed:
            return False
        origin = self.headers.get("Origin")
        return origin is None or origin in {"http://" + a for a in allowed}

    def _stream(self, cid, size, download):
        """Preposle soubor po castech; Range kvuli pretaceni videa."""
        rng = self.headers.get("Range")
        try:
            r = dev_open(image_path(cid, size), extra_headers={"Range": rng} if rng else None, timeout=60)
        except urllib.error.HTTPError as e:
            e.close()
            return self._send(e.code, b"", "text/plain")
        except Exception:
            return self._send(502, b"", "text/plain")
        with r:
            self.send_response(r.status)
            for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
                if r.headers.get(h):
                    self.send_header(h, r.headers[h])
            if download:
                c = CAT.tables["content"].get(cid, {}) if CAT else {}
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" +
                                 urllib.parse.quote(safe_name(c.get("filename"), cid)))
            else:
                self.send_header("Cache-Control", "private, max-age=3600")
            self.end_headers()
            try:
                while True:
                    chunk = r.read(65536)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
            except OSError:
                self.close_connection = True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if not self._trusted():
            return self._send(403, {"error": "Nepovolený přístup"})
        try:
            self._get(u.path, q)
        except Exception as e:
            self._send(500, {"error": str(e)})

    def _get(self, p, q):
        if p in ("/", "/index.html"):
            return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
        if p == "/api/config":
            return self._send(200, {"host": CONFIG["host"], "port": CONFIG["port"], "serial": CONFIG["serial"],
                                    "configured": bool(CONFIG["clid"] and CONFIG["auth"])})
        if p == "/api/ping":
            st, data = dev_json("v2/device/version", timeout=10)
            return self._send(200, {"status": st, "data": data})
        if p == "/api/device":
            return self._send(200, device_info())
        if p == "/api/status":
            return self._send(200, dict(SYNC, rev=REV, needs_full=NEEDS_FULL))
        if p == "/api/catalog":
            if CAT is None:
                return self._send(200, {"ready": False})
            return self._send(200, view_library_json())
        if p == "/api/trash":
            return self._send(200, view_trash() if CAT else {"items": []})
        if p == "/api/search":
            return self._send(200, {"ids": search(q.get("q", "")) if CAT else []})
        if p == "/api/item":
            d = item_detail(int(q["id"])) if CAT else None
            return self._send(200 if d else 404, d or {"error": "Položka nenalezena"})
        if p == "/api/raw":
            st, hd, raw = dev_request(q.get("path", ""))
            txt = raw.decode("utf-8", "replace")
            try:
                parsed = json.loads(txt)
            except Exception:
                parsed = None
            return self._send(200, {"status": st, "content_type": hd.get("content-type", ""), "json": parsed,
                                    "text": None if parsed is not None else txt[:20000]})
        if p == "/api/img":
            cid, size = int(q["id"]), q.get("size", "tn")
            if size not in SIZES:
                return self._send(400, {"error": "Neznámá velikost"})
            if size != "tn":
                return self._stream(cid, size, "dl" in q)
            raw = get_thumb(cid)
            if raw is None:
                return self._send(404, b"", "text/plain")
            return self._send(200, raw, "image/jpeg", {"Cache-Control": "private, max-age=86400"})
        if p == "/api/person_thumb":
            st, hd, raw = dev_request("v2/person/{}/thumbnail".format(int(q["id"])))
            if st != 200 or not raw:
                return self._send(404, b"", "text/plain")
            return self._send(200, raw, hd.get("content-type", "image/jpeg"),
                              {"Cache-Control": "private, max-age=86400"})
        if p == "/api/export_status":
            job = EXPORT_JOBS.get(q.get("id"))
            return self._send(200 if job else 404, dict(job, errors=job["errors"][-20:]) if job
                              else {"error": "Export nenalezen"})
        return self._send(404, {"error": "Nenalezeno"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self._trusted():
            return self._send(403, {"error": "Nepovolený přístup"})
        try:
            self._post(self.path, json.loads(body.decode("utf-8") or "{}"))
        except (OpError, ValueError) as e:
            self._send(400, {"error": str(e)})
        except Exception as e:
            self._send(500, {"error": str(e)})

    def _post(self, p, payload):
        if p == "/api/config":
            for k in ("host", "port", "clid", "auth", "serial", "lang"):
                if payload.get(k):
                    CONFIG[k] = payload[k].strip() if isinstance(payload[k], str) else payload[k]
            write_atomic(CONFIG_FILE, json.dumps(CONFIG))
            return self._send(200, {"ok": True})
        if p == "/api/sync":
            sync_background(bool(payload.get("full")))
            return self._send(200, {"ok": True})
        if p == "/api/op":
            return self._send(200, run_op(payload))
        if p == "/api/export":
            ids, out_dir = _ids(payload), str(payload.get("dir") or "").strip()
            if not os.path.isabs(out_dir):
                raise OpError("Zadej celou cestu ke složce, třeba D:\\Zaloha")
            if CAT is None:
                raise OpError("Katalog ještě není stažený")
            os.makedirs(out_dir, exist_ok=True)
            jid = "job{}".format(int(time.time() * 1000))
            job = EXPORT_JOBS[jid] = {"total": len(ids), "done": 0, "ok": 0, "skip": 0, "fail": 0, "errors": [],
                                      "finished": False, "cancel": False, "dir": out_dir}
            threading.Thread(target=export_worker, args=(job, ids, bool(payload.get("by_month"))),
                             daemon=True).start()
            return self._send(200, {"job": jid})
        if p == "/api/export_cancel":
            if payload.get("id") in EXPORT_JOBS:
                EXPORT_JOBS[payload["id"]]["cancel"] = True
            return self._send(200, {"ok": True})
        return self._send(404, {"error": "Nenalezeno"})


def device_info():
    st, settings = dev_json("v2/settings", timeout=15)
    # Prehled disku zarizeni vydava jen jako kus HTML pro mobilni appku
    _, vols = dev_json("v2/mss/volumes_content", timeout=15)
    disks = []
    for block in (vols.get("html") or "").split('<a class="row"')[1:]:
        kind = re.search(r'class="type">([^<]*)', block)
        icon = re.search(r'class="icon [^"]*">([^<]*)', block)
        titles = re.findall(r'class="title">([^<]*)', block)
        state = re.search(r'class="subtitle">([^<]+)', block)
        disks.append({"kind": kind.group(1) if kind else "", "where": icon.group(1) if icon else "",
                      "name": titles[0] if titles else "", "size": titles[1] if len(titles) > 1 else "",
                      "state": state.group(1) if state else ""})
    return {"status": st, "settings": settings if st == 200 else {}, "disks": disks,
            "users": view_library()["users"] if CAT else []}


INDEX_HTML = r"""<!doctype html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monument Studio</title>
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'%3E%3Crect x='2' y='2' width='12' height='12' rx='3' fill='%23f5b301'/%3E%3C/svg%3E">
<style>
:root{
  --bg:#0e0f13; --panel:#15171d; --panel2:#1f222b; --line:#2b2f3b; --txt:#e7e9ee;
  --dim:#9aa1b1; --acc:#f5b301; --link:#8aadff; --ok:#3ecf8e; --bad:#ff6b79;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--txt);
  font:14px/1.45 -apple-system,"Segoe UI",Roboto,Arial,sans-serif;-webkit-font-smoothing:antialiased}
[hidden]{display:none!important}
button{font:inherit;cursor:pointer;border-radius:8px;padding:7px 12px;background:var(--panel2);color:var(--txt);border:1px solid var(--line);white-space:nowrap}
button:hover{background:#2a2e3a}
button:disabled{opacity:.5;cursor:default}
button.acc{background:var(--acc);color:#1a1300;border-color:transparent;font-weight:600}
button.acc:hover{background:#ffc53a}
button.bad{background:#b3303d;border-color:transparent;color:#fff}
button.bad:hover{background:#c93a48}
button.ghost{background:transparent;border-color:transparent}
button.ghost:hover{background:var(--panel2)}
:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
input,select{font:inherit;background:var(--panel2);color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:7px 10px}
input[type=checkbox]{accent-color:var(--acc);width:16px;height:16px;margin:0}
label.check{display:inline-flex;gap:7px;align-items:center;color:var(--dim);cursor:pointer;white-space:nowrap}
.muted{color:var(--dim)}
.app{display:flex;height:100%}
.side{width:210px;flex:none;background:var(--panel);border-right:1px solid var(--line);display:flex;flex-direction:column}
.brand{padding:17px 16px 11px;font-weight:700;font-size:16px;display:flex;align-items:center;gap:9px}
.brand i{width:11px;height:11px;border-radius:3px;background:var(--acc)}
.nav{padding:6px;overflow:auto;flex:1}
.nav a{display:flex;align-items:center;gap:10px;color:var(--dim);padding:9px 11px;border-radius:8px;font-weight:500;text-decoration:none}
.nav a svg{width:18px;height:18px;flex:none}
.nav a:hover,.nav a.on{background:var(--panel2);color:var(--txt)}
.nav a.on svg{color:var(--acc)}
.nav .badge{margin-left:auto;font-style:normal;font-size:12px;font-variant-numeric:tabular-nums;color:var(--dim)}
.foot{padding:11px 14px;border-top:1px solid var(--line);font-size:12px;color:var(--dim)}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--bad);margin-right:6px}
.dot.on{background:var(--ok)}
svg.i{width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round}
.main{flex:1;display:flex;flex-direction:column;min-width:0;position:relative}
.top{min-height:56px;flex:none;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:10px;padding:8px 16px;background:var(--panel)}
.top h1{margin:0;font-size:17px;font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sp{flex:1}
.tools{flex:none;display:flex;gap:9px;align-items:center;flex-wrap:wrap;padding:10px 16px;border-bottom:1px solid var(--line)}
.tools input[type=search]{width:min(320px,100%)}
.note{flex:none;padding:8px 16px;background:#2b2410;color:#ffe2a0;border-bottom:1px solid #4a3d15}
.note.err{background:#331a1f;color:#ffc4ca;border-color:#5a2a32}
.wrap{flex:1;min-height:0;position:relative}
.scroll{position:absolute;inset:0;overflow:auto;padding:16px}
#photos{padding:0 58px 0 16px}
/* fotomrizka: v DOM jsou jen viditelne radky */
#canvas{position:relative}
.gh{position:absolute;left:0;right:0;height:44px;display:flex;align-items:flex-end;gap:10px;padding-bottom:8px;font-weight:600}
.gh span{color:var(--dim);font-weight:400;font-size:13px}
.gh button{margin-left:4px;padding:1px 8px;font-size:12px;font-weight:400;opacity:0;color:var(--dim)}
.gh:hover button,.gh button:focus-visible,body.sel .gh button{opacity:1}
.gr{position:absolute;left:0;right:0;display:grid;gap:6px}
.cell{position:relative;background:var(--panel2);border-radius:6px;overflow:hidden;cursor:pointer;user-select:none}
.cell img{width:100%;height:100%;object-fit:cover;display:block;opacity:0;transition:opacity .2s}
.cell img.ld{opacity:1}
.cell .tag{position:absolute;right:6px;bottom:6px;background:#000b;border-radius:5px;padding:1px 6px;font-size:11px;font-variant-numeric:tabular-nums}
.cell .fav{position:absolute;right:6px;top:4px;color:var(--acc);font-size:16px;text-shadow:0 1px 3px #000}
.cell .noimg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:8px;text-align:center;color:var(--dim);font-size:11px;overflow-wrap:anywhere}
.cell .chk{position:absolute;left:6px;top:6px;width:24px;height:24px;padding:0;border-radius:50%;background:#0008;border:2px solid #fffc;color:transparent;font-size:13px;line-height:1;opacity:0}
.cell:hover .chk,.cell .chk:focus-visible,body.sel .chk{opacity:1}
.cell.on{outline:3px solid var(--acc);outline-offset:-3px}
.cell.on img{filter:brightness(.7)}
.cell.on .chk{background:var(--acc);border-color:var(--acc);color:#1a1300;opacity:1}
#years{position:absolute;right:14px;top:8px;bottom:8px;display:flex;flex-direction:column;justify-content:flex-start;overflow:hidden;z-index:2}
#years button{background:none;border:0;padding:0 4px;font-size:11px;line-height:1;color:var(--dim);flex:0 1 24px;min-height:0;font-variant-numeric:tabular-nums}
#years button:hover{color:var(--txt)}
#years button.on{color:var(--acc);font-weight:700}
.selbar{position:absolute;left:50%;bottom:18px;transform:translateX(-50%);display:flex;flex-wrap:wrap;justify-content:center;gap:6px;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:8px 10px;box-shadow:0 8px 30px #000a;z-index:20;width:max-content;max-width:calc(100% - 24px)}
.selbar b{padding:0 8px;font-variant-numeric:tabular-nums}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:16px}
.tile{background:none;border:0;padding:0;text-align:left;border-radius:10px;min-width:0;white-space:normal}
.tile:hover{background:none}
.tile .ph{aspect-ratio:1;background:var(--panel2);border-radius:10px;overflow:hidden;display:flex;align-items:center;justify-content:center;color:var(--dim)}
.tile:hover .ph{box-shadow:0 0 0 2px var(--line)}
.tile img{width:100%;height:100%;object-fit:cover}
.tile b{display:block;margin-top:8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-weight:600}
.tile span{color:var(--dim);font-size:12px}
.tiles.round .ph{border-radius:50%}.tiles.round{grid-template-columns:repeat(auto-fill,minmax(130px,1fr));text-align:center}.tiles.round .tile{text-align:center}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:14px;max-width:760px}
.card h2{margin:0 0 12px;font-size:15px}
.kv{display:grid;grid-template-columns:150px 1fr;gap:8px 14px;align-items:center}
.kv>:nth-child(odd){color:var(--dim)}
.kv input{width:100%}
.row{display:flex;gap:9px;align-items:center;flex-wrap:wrap}
pre{background:#0b0c10;border:1px solid var(--line);border-radius:10px;padding:12px;overflow:auto;max-height:60vh;font:12px/1.5 ui-monospace,Consolas,monospace;margin:12px 0 0}
.empty{color:var(--dim);text-align:center;padding:70px 20px}
.empty button{margin-top:16px}
dialog{background:var(--panel);color:var(--txt);border:1px solid var(--line);border-radius:14px;padding:18px;width:min(480px,92vw);max-height:86vh}
dialog::backdrop{background:#000b}
dialog h2{margin:0 0 12px;font-size:16px}
dialog .btns{display:flex;justify-content:flex-end;gap:8px;margin-top:18px}
dialog input:not([type=checkbox]),dialog select{width:100%}
dialog p{margin:0 0 12px;color:var(--dim)}
.pick{max-height:44vh;overflow:auto;margin-top:10px}
.pick button{display:flex;width:100%;gap:10px;align-items:center;background:none;border-color:transparent;padding:6px;text-align:left}
.pick button:hover{background:var(--panel2)}
.pick img,.pick i{width:40px;height:40px;border-radius:6px;object-fit:cover;background:var(--panel2);flex:none}
.pick span{color:var(--dim);margin-left:auto}
.bar{height:8px;background:var(--panel2);border-radius:6px;overflow:hidden;margin:8px 0}
.bar i{display:block;height:100%;background:var(--acc);width:0}
#viewer{position:fixed;inset:0;background:#08090c;z-index:60;display:flex;flex-direction:column}
.vtop{min-height:54px;display:flex;align-items:center;gap:4px;padding:6px 12px}
.vtop b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.vbody{flex:1;display:flex;min-height:0}
.stage{flex:1;position:relative;min-width:0;display:flex;align-items:center;justify-content:center}
.stage img,.stage video{max-width:100%;max-height:100%;object-fit:contain}
.stage .blur{position:absolute;inset:0;margin:auto;height:100%;filter:blur(8px);opacity:.6}
.stage>button{position:absolute;top:50%;transform:translateY(-50%);width:46px;height:46px;padding:0;border-radius:50%;font-size:24px;background:#0008;border-color:transparent;z-index:2}
#vPrev{left:12px}#vNext{right:12px}
#vInfo{width:310px;flex:none;overflow:auto;background:var(--panel);border-left:1px solid var(--line);padding:16px}
#vInfo dt{color:var(--dim);font-size:12px;margin-top:13px}#vInfo dd{margin:1px 0 0;overflow-wrap:anywhere}
a{color:var(--link)}
#toasts{position:fixed;right:18px;bottom:84px;z-index:100;display:flex;flex-direction:column;gap:8px;align-items:flex-end}
.toast{background:#262b36;border:1px solid var(--line);border-radius:10px;padding:10px 14px;box-shadow:0 6px 24px #0009;display:flex;gap:12px;align-items:center;max-width:90vw}
.toast.err{background:#4a1f27;border-color:#7d3440}
::-webkit-scrollbar{width:11px;height:11px}
::-webkit-scrollbar-thumb{background:#353b49;border-radius:6px;border:3px solid var(--bg)}
@media(max-width:760px){
  .side{width:56px}.brand span,.nav a span,.nav .badge,.foot span:not(.dot){display:none}
  .brand{justify-content:center;padding-inline:0}#vInfo{position:absolute;right:0;top:54px;bottom:0}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<div class="app">
  <aside class="side">
    <div class="brand"><i></i><span>Monument Studio</span></div>
    <nav class="nav" id="nav">
      <a href="#library" title="Knihovna"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 16l5-5 5 5 3-3 5 5"/></svg><span>Knihovna</span><em class="badge" id="nLib"></em></a>
      <a href="#albums" title="Alba"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="14" rx="2"/><path d="M6 3.5h12"/></svg><span>Alba</span><em class="badge" id="nAlb"></em></a>
      <a href="#people" title="Lidé"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 4-7 8-7s7 2 8 7"/></svg><span>Lidé</span><em class="badge" id="nPpl"></em></a>
      <a href="#favorites" title="Oblíbené"><svg class="i" viewBox="0 0 24 24"><path d="M12 3l2.8 5.8 6.2.9-4.500 4.400 1 6.300L12 17.500l-5.500 2.900 1-6.300L3 9.700l6.200-.9z"/></svg><span>Oblíbené</span><em class="badge" id="nFav"></em></a>
      <a href="#trash" title="Koš"><svg class="i" viewBox="0 0 24 24"><path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14"/></svg><span>Koš</span><em class="badge" id="nTrash"></em></a>
      <a href="#device" title="Zařízení"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.500h.01M7 16.500h.01"/></svg><span>Zařízení</span></a>
      <a href="#explorer" title="API Explorer"><svg class="i" viewBox="0 0 24 24"><path d="M8 6l-5 6 5 6M16 6l5 6-5 6"/></svg><span>API Explorer</span></a>
      <a href="#settings" title="Nastavení"><svg class="i" viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg><span>Nastavení</span></a>
    </nav>
    <div class="foot"><span class="dot" id="dot"></span><span id="conn">Připojuji</span></div>
  </aside>

  <main class="main">
    <header class="top">
      <button class="ghost" id="back" hidden>← Zpět</button>
      <h1 id="title"></h1><span class="muted" id="sub"></span><span class="sp"></span>
      <span id="actions" class="row"></span>
      <button id="syncBtn">Synchronizovat</button>
    </header>
    <div class="note" id="note" hidden></div>
    <div class="tools" id="tools">
      <input type="search" id="q" placeholder="Hledat: místo, 10/2021, osoba, název" aria-label="Hledat">
      <select id="fSort" aria-label="Řazení"><option value="new">Nejnovější první</option><option value="old">Nejstarší první</option></select>
      <select id="fType" aria-label="Typ"><option value="">Fotky i videa</option><option value="p">Jen fotky</option><option value="v">Jen videa</option></select>
      <select id="fUser" aria-label="Vlastník"></select>
      <select id="fGroup" aria-label="Seskupení"><option value="d">Po dnech</option><option value="m">Po měsících</option></select>
      <select id="fSize" aria-label="Velikost náhledů"><option value="110">Malé náhledy</option><option value="160">Střední náhledy</option><option value="240">Velké náhledy</option></select>
      <label class="check"><input type="checkbox" id="fDup"> Skrýt duplicity</label>
    </div>
    <div class="wrap">
      <div class="scroll" id="photos" tabindex="-1"><div id="canvas"></div></div>
      <div id="years"></div>
      <div class="scroll" id="page" hidden></div>
    </div>
    <div class="selbar" id="selbar" hidden></div>
  </main>
</div>

<div id="viewer" hidden>
  <div class="vtop">
    <button class="ghost" id="vClose">✕ Zavřít</button><b id="vTitle"></b><span class="sp"></span>
    <span class="muted" id="vPos"></span>
    <button class="ghost" id="vFav"></button><button class="ghost" id="vAlb">Do alba</button>
    <button class="ghost" id="vDl">Stáhnout originál</button><button class="ghost" id="vDel">Do koše</button>
    <button class="ghost" id="vInf">Informace</button>
  </div>
  <div class="vbody"><div class="stage"><button id="vPrev" aria-label="Předchozí">‹</button><div id="vMedia" style="display:contents"></div><button id="vNext" aria-label="Další">›</button></div><aside id="vInfo" hidden></aside></div>
</div>
<dialog id="dlg"></dialog>
<div id="toasts" role="status"></div>

<script>
"use strict";
const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num=n=>n.toLocaleString('cs-CZ');
const plural=(n,a,b,c)=>num(n)+' '+(n===1?a:n>=2&&n<=4?b:c);
const items=n=>plural(n,'položka','položky','položek');
const img=(id,size)=>`/api/img?id=${id}&size=${size||'tn'}`;
async function api(path,body){
  let r,d;
  try{
    r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    d=await r.json();
  }catch(e){throw new Error('Monument Studio neodpovídá. Běží ještě jeho okno?');}
  if(!r.ok)throw new Error(d.error||'Chyba '+r.status);
  return d;
}
function toast(text,opt={}){
  const d=document.createElement('div');d.className='toast'+(opt.err?' err':'');
  d.append(text);
  if(opt.action){const b=document.createElement('button');b.textContent=opt.action;b.onclick=()=>{d.remove();opt.run();};d.append(b);}
  while($('#toasts').children.length>2)$('#toasts').firstChild.remove();
  $('#toasts').append(d);setTimeout(()=>d.remove(),opt.err||opt.action?8000:3500);
}
const fail=e=>toast(e.message||String(e),{err:true});

/* ---- dialogy ---- */
const dlg=$('#dlg');
function openDlg(html){dlg.innerHTML=html;if(!dlg.open)dlg.showModal();dlg.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>dlg.close());}
function ask(title,text,ok,run,bad){
  openDlg(`<h2>${esc(title)}</h2><p>${esc(text)}</p><div class="btns"><button data-close>Zrušit</button><button class="${bad?'bad':'acc'}" id="dOk">${esc(ok)}</button></div>`);
  $('#dOk').onclick=()=>{dlg.close();run();};
}
function askName(title,value,ok,run){
  openDlg(`<form><h2>${esc(title)}</h2><input id="dName" maxlength="100" aria-label="Název alba" placeholder="Název alba" value="${esc(value)}"><div class="btns"><button type="button" data-close>Zrušit</button><button class="acc">${esc(ok)}</button></div></form>`);
  $('#dName').select();
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();const v=$('#dName').value.trim();if(v){dlg.close();run(v);}};
}

/* ---- stav ---- */
let CAT=null,BYID=new Map(),TRASH=[],REV=-1,ROUTE={v:'library'},LIST=[],SEL=new Set(),ANCHOR=null,HITS=null,SHOWHIDDEN=false,CFG={};
const PREF=Object.assign({fSort:'new',fType:'',fUser:'',fGroup:'d',fSize:'160',fDup:false,info:false,albSort:'date'},JSON.parse(localStorage.getItem('studio')||'{}'));
const savePref=()=>localStorage.setItem('studio',JSON.stringify(PREF));
const album=id=>CAT&&CAT.albums.find(a=>a.id===id);
const isPhotos=()=>['library','album','person','favorites','trash'].includes(ROUTE.v);

/* ---- navigace ---- */
function route(){
  const [v,id]=(location.hash.slice(1)||'library').split('/');
  ROUTE={v,id:id?+id:null};clearSel();HITS=null;$('#q').value='';
  render();$('#photos').scrollTop=0;$('#page').scrollTop=0;
}
addEventListener('hashchange',route);
$('#back').onclick=()=>{location.hash=ROUTE.v==='person'?'people':'albums';};
function render(){
  const v=ROUTE.v,nav={album:'albums',person:'people'}[v]||v;
  document.querySelectorAll('#nav a').forEach(a=>a.classList.toggle('on',a.hash==='#'+nav));
  const ph=isPhotos()&&CAT;
  $('#photos').hidden=!ph;$('#page').hidden=!!ph;$('#tools').hidden=!ph;$('#years').hidden=!ph;
  $('#q').hidden=$('#fDup').parentNode.hidden=v==='trash';
  $('#back').hidden=v!=='album'&&v!=='person';
  $('#actions').innerHTML='';$('#sub').textContent='';
  const T={library:'Knihovna',albums:'Alba',people:'Lidé',favorites:'Oblíbené',trash:'Koš',device:'Zařízení',explorer:'API Explorer',settings:'Nastavení'};
  $('#title').textContent=T[v]||'';
  if(isPhotos()||v==='albums'||v==='people'){
    if(!CAT){firstRun();return;}
    if(v==='album'){const a=album(ROUTE.id);if(!a){location.hash='albums';return;}$('#title').textContent=a.name;albumActions(a);}
    if(v==='person'){const p=CAT.people.find(p=>p.id===ROUTE.id);if(!p){location.hash='people';return;}$('#title').textContent=p.name||'Beze jména';}
    if(v==='albums')albumsPage();else if(v==='people')peoplePage();else buildList();
  }else({device:devicePage,explorer:explorerPage,settings:settingsPage}[v]||(()=>{location.hash='library';}))();
}
function button(label,run,cls){const b=document.createElement('button');b.textContent=label;if(cls)b.className=cls;b.onclick=run;return b;}
function firstRun(){
  $('#page').innerHTML=CFG.configured
    ?'<div class="empty">Stahuji seznam fotek ze zařízení. U velké knihovny to poprvé trvá několik minut.</div>'
    :'<div class="empty">Nejdřív vyplň připojení k zařízení.<br><button class="acc" onclick="location.hash=\'settings\'">Otevřít nastavení</button></div>';
}

/* ---- vyber a razeni polozek ---- */
function buildList(){
  const v=ROUTE.v;let a;
  if(v==='trash')a=TRASH.slice();
  else if(v==='album')a=album(ROUTE.id).ids.map(i=>BYID.get(i));
  else if(v==='person')a=CAT.people.find(p=>p.id===ROUTE.id).ids.map(i=>BYID.get(i));
  else if(v==='favorites')a=CAT.items.filter(i=>i.fav);
  else a=CAT.items;
  if(HITS&&v!=='trash')a=a.filter(i=>HITS.has(i.id));
  if(PREF.fType)a=a.filter(i=>!!i.v===(PREF.fType==='v'));
  if(PREF.fUser&&v!=='trash')a=a.filter(i=>i.u===+PREF.fUser);
  if(PREF.fDup&&v==='library')a=a.filter(i=>!i.dup);
  if(PREF.fSort==='old'){ // fotky bez data zustavaji vzdy na konci
    const known=a.filter(i=>i.s!=null).reverse();a=known.concat(a.filter(i=>i.s==null));
  }
  LIST=a;$('#sub').textContent=items(a.length);
  $('#fDup').parentNode.hidden=v!=='library';
  layout();
}
for(const id of ['fSort','fType','fUser','fGroup','fSize'])$('#'+id).onchange=e=>{PREF[id]=e.target.value;savePref();$('#photos').scrollTop=0;buildList();};
$('#fDup').onchange=e=>{PREF.fDup=e.target.checked;savePref();buildList();};
let qTimer,qSeq=0;
$('#q').oninput=()=>{clearTimeout(qTimer);qTimer=setTimeout(async()=>{
  const q=$('#q').value.trim(),seq=++qSeq;
  try{const r=q?new Set((await api('/api/search?q='+encodeURIComponent(q))).ids):null;
    if(seq!==qSeq)return;HITS=r;$('#photos').scrollTop=0;buildList();}catch(e){fail(e);}
},250);};

/* ---- virtualni mrizka ---- */
let ROWS=[],LIVE=new Map(),COLS=1;
const DAY=new Intl.DateTimeFormat('cs-CZ',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
const MON=new Intl.DateTimeFormat('cs-CZ',{month:'long',year:'numeric',timeZone:'UTC'});
const cap=s=>s[0].toUpperCase()+s.slice(1);
const fmt=(s,f)=>cap(f.format(new Date(s*1000)));
function layout(){
  LIVE.forEach(e=>e.remove());LIVE.clear();ROWS=[];
  const cv=$('#canvas');cv.querySelectorAll('.empty').forEach(e=>e.remove());
  const w=cv.clientWidth||800,gap=6;COLS=Math.max(2,Math.floor((w+gap)/(+PREF.fSize+gap)));
  const size=(w-gap*(COLS-1))/COLS;let y=0,i=0;
  const key=PREF.fGroup==='m'?it=>it.s==null?null:new Date(it.s*1000).toISOString().slice(0,7):it=>it.s==null?null:Math.floor(it.s/86400);
  while(i<LIST.length){
    const k=key(LIST[i]);let j=i+1;while(j<LIST.length&&key(LIST[j])===k)j++;
    const s=LIST[i].s;
    ROWS.push({y,h:44,head:s==null?'Bez data':fmt(s,PREF.fGroup==='m'?MON:DAY),a:i,b:j,year:s==null?null:new Date(s*1000).getUTCFullYear()});y+=44;
    for(let a=i;a<j;a+=COLS){ROWS.push({y,h:size,a,b:Math.min(j,a+COLS)});y+=size+gap;}
    i=j;
  }
  cv.style.height=y+90+'px';
  if(!LIST.length){const d=document.createElement('div');d.className='empty';d.textContent=HITS?'Nic takového v knihovně není. Zkus jiné slovo nebo jen rok.':{album:'Album je prázdné. Vyber fotky v knihovně a dej „Do alba“.',favorites:'Zatím žádné oblíbené.',trash:'Koš je prázdný.'}[ROUTE.v]||'Filtru nic neodpovídá.';cv.append(d);}
  yearsBar();draw();
}
function rowAt(y){let lo=0,hi=ROWS.length-1;while(lo<hi){const m=(lo+hi+1)>>1;if(ROWS[m].y<=y)lo=m;else hi=m-1;}return lo;}
function draw(){
  if(!ROWS.length)return;
  const sc=$('#photos'),from=rowAt(Math.max(0,sc.scrollTop-500)),to=rowAt(sc.scrollTop+sc.clientHeight+500);
  LIVE.forEach((el,i)=>{if(i<from||i>to){el.querySelectorAll('img').forEach(m=>{if(!m.complete)m.src='';});el.remove();LIVE.delete(i);}});
  for(let i=from;i<=to;i++)if(!LIVE.has(i)){const el=rowEl(ROWS[i]);LIVE.set(i,el);$('#canvas').append(el);}
  clearTimeout(draw.t);draw.t=setTimeout(loadImgs,70); // pri rychlem rolovani nezatezovat zarizeni
  markYear();
}
function loadImgs(){document.querySelectorAll('#canvas img[data-src]').forEach(m=>{m.src=m.dataset.src;m.removeAttribute('data-src');});}
function rowEl(r){
  const d=document.createElement('div');d.style.top=r.y+'px';
  if(r.head){
    d.className='gh';d.innerHTML=`${esc(r.head)} <span>${num(r.b-r.a)}</span>`;
    d.append(button('Vybrat vše',()=>{const ids=LIST.slice(r.a,r.b).map(i=>i.id),all=ids.every(i=>SEL.has(i));ids.forEach(i=>all?SEL.delete(i):SEL.add(i));selChanged();}));
    return d;
  }
  d.className='gr';d.style.height=r.h+'px';d.style.gridTemplateColumns=`repeat(${COLS},1fr)`;
  for(let n=r.a;n<r.b;n++)d.append(cell(LIST[n],n));
  return d;
}
function dur(s){const h=Math.floor(s/3600),m=Math.floor(s/60)%60,x=String(s%60).padStart(2,'0');return h?`${h}:${String(m).padStart(2,'0')}:${x}`:`${m}:${x}`;}
function cell(it,n){
  const d=document.createElement('div');d.className='cell'+(SEL.has(it.id)?' on':'');d.dataset.id=it.id;d.dataset.n=n;d.title=it.n||'';
  d.innerHTML=`<img alt="" data-src="${img(it.id)}">${it.v?`<span class="tag">▶ ${dur(it.dur||0)}</span>`:''}${it.fav?'<span class="fav">★</span>':''}<button class="chk" aria-label="Vybrat">✓</button>`;
  const m=d.firstChild;m.onload=()=>m.classList.add('ld');
  m.onerror=()=>{if(m.getAttribute('src')){const e=document.createElement('div');e.className='noimg';e.textContent='Náhled není k dispozici: '+(it.n||it.id);m.replaceWith(e);}};
  return d;
}
$('#canvas').onclick=e=>{
  const c=e.target.closest('.cell');if(!c)return;
  const n=+c.dataset.n,id=+c.dataset.id;
  if(!SEL.size&&!e.target.closest('.chk')&&!e.ctrlKey&&!e.shiftKey)return openViewer(n);
  if(e.shiftKey&&ANCHOR!=null&&LIST[ANCHOR])for(let i=Math.min(n,ANCHOR);i<=Math.max(n,ANCHOR);i++)SEL.add(LIST[i].id);
  else SEL.has(id)?SEL.delete(id):SEL.add(id);
  ANCHOR=n;selChanged();
};
$('#photos').addEventListener('scroll',()=>requestAnimationFrame(draw),{passive:true});
let rw=0;new ResizeObserver(()=>{const w=$('#canvas').clientWidth;if(w&&w!==rw&&CAT&&isPhotos()){const top=ROWS.length&&rw?ROWS[rowAt($('#photos').scrollTop)].a:0;rw=w;layout();if(top)scrollToItem(top);}else if(w)draw();}).observe($('#photos'));
function scrollToItem(n){const r=ROWS.find(r=>!r.head&&r.b>n);if(r){$('#photos').scrollTop=Math.max(0,r.y-50);draw();}}
function yearsBar(){
  const seen=new Map();ROWS.forEach(r=>{if(r.head){const y=r.year??'?';if(!seen.has(y))seen.set(y,r.y);}});
  const box=$('#years');box.innerHTML='';
  if(seen.size>1)seen.forEach((y,k)=>{const b=button(k,()=>{$('#photos').scrollTop=y;});b.dataset.y=y;if(k==='?')b.title='Bez data';box.append(b);});
}
function markYear(){let cur=null;const t=$('#photos').scrollTop+10;for(const b of $('#years').children){if(+b.dataset.y<=t)cur=b;b.classList.remove('on');}cur?.classList.add('on');}

/* ---- hromadne akce ---- */
function clearSel(){SEL.clear();ANCHOR=null;selChanged();}
function selChanged(){
  document.body.classList.toggle('sel',SEL.size>0);
  document.querySelectorAll('#canvas .cell').forEach(c=>c.classList.toggle('on',SEL.has(+c.dataset.id)));
  const bar=$('#selbar');bar.hidden=!SEL.size;if(!SEL.size)return;
  bar.innerHTML=`<b>Vybráno ${num(SEL.size)}</b>`;
  const ids=[...SEL];
  if(ROUTE.v==='trash')bar.append(button('Obnovit',()=>op({op:'recover',ids},'Obnoveno').then(clearSel,()=>{}),'acc'));
  else{
    bar.append(button('Do alba',()=>pickAlbum(ids),'acc'));
    if(ROUTE.v==='album'){
      bar.append(button('Odebrat z alba',()=>removeFromAlbum(ids)));
      if(ids.length===1&&ids[0]!==album(ROUTE.id).cover)bar.append(button('Nastavit jako obal',()=>op({op:'album_cover',album:ROUTE.id,id:ids[0]},'Obal alba je nastavený').then(clearSel,()=>{})));
    }
    const allFav=ids.every(i=>BYID.get(i)?.fav);
    bar.append(button(allFav?'Zrušit oblíbené':'Oblíbené',()=>op({op:allFav?'fav_remove':'fav_add',ids},allFav?'Odebráno z oblíbených':'Přidáno do oblíbených').then(clearSel,()=>{})));
    bar.append(button('Export',()=>exportDlg(ids)));
    bar.append(button('Do koše',()=>toTrash(ids)));
  }
  bar.append(button('Zrušit výběr',clearSel,'ghost'));
}
let BUSY=false;
async function op(body,done,undo){
  if(BUSY){toast('Ještě dobíhá předchozí změna.');throw new Error('busy');}
  BUSY=true;document.body.style.cursor='progress';
  try{
    const r=await api('/api/op',body);
    await refresh();
    toast(r.stale?done+'. Zařízení změnu ještě zpracovává, objeví se za chvíli.':done+'.',undo?{action:'Vrátit',run:undo}:{});
    return r;
  }catch(e){fail(e);throw e;}
  finally{BUSY=false;document.body.style.cursor='';}
}
const quiet=()=>{};
function removeFromAlbum(ids){const id=ROUTE.id;op({op:'album_remove',album:id,ids},'Odebráno z alba',()=>op({op:'album_add',album:id,ids},'Vráceno do alba').catch(quiet)).then(clearSel,quiet);}
function toTrash(ids,then){
  const foreign=CAT.me!=null&&ids.some(i=>BYID.get(i)?.u!==CAT.me);
  ask('Přesunout do koše?',`Přesune se ${items(ids.length)}. Z koše je jde obnovit.`+(foreign?' Výběr obsahuje fotky jiného uživatele, ty zařízení nejspíš smazat nedovolí.':''),'Do koše',
    ()=>op({op:'trash',ids},'Přesunuto do koše',()=>op({op:'recover',ids},'Obnoveno').catch(quiet)).then(()=>{clearSel();then?.();},quiet),true);
}
function pickAlbum(ids){
  openDlg(`<h2>Přidat do alba</h2><div class="row" style="flex-wrap:nowrap"><input id="pQ" placeholder="Najít album nebo napsat název nového" aria-label="Album"><button class="acc" id="pNew">Vytvořit</button></div><div class="pick" id="pList"></div><div class="btns"><button data-close>Zrušit</button></div>`);
  const add=a=>{dlg.close();const fresh=ids.filter(i=>!a.ids.includes(i));
    if(!fresh.length)return toast('Všechno už v albu je.');
    op({op:'album_add',album:a.id,ids:fresh},`Přidáno do alba ${a.name}`).then(clearSel,quiet);};
  const list=()=>{const q=$('#pQ').value.trim().toLowerCase(),box=$('#pList');box.innerHTML='';$('#pNew').disabled=!q;
    sortedAlbums(true).filter(a=>a.name.toLowerCase().includes(q)).forEach(a=>{const b=button('',()=>add(a));b.innerHTML=`${a.cover?`<img alt="" src="${img(a.cover)}">`:'<i></i>'}${esc(a.name)}<span>${num(a.ids.length)}</span>`;box.append(b);});};
  $('#pQ').oninput=list;list();$('#pQ').focus();
  $('#pNew').onclick=()=>{const name=$('#pQ').value.trim();dlg.close();op({op:'album_create',name,ids},`Album ${name} je vytvořené`).then(clearSel,quiet);};
}

/* ---- alba ---- */
const newest=a=>a.ids.length?BYID.get(a.ids[0]).s||0:0;
function sortedAlbums(all){
  const f={date:(a,b)=>newest(b)-newest(a)||b.created-a.created,name:(a,b)=>a.name.localeCompare(b.name,'cs',{numeric:true}),created:(a,b)=>b.created-a.created,count:(a,b)=>b.ids.length-a.ids.length}[PREF.albSort];
  return CAT.albums.filter(a=>all||SHOWHIDDEN||!a.hidden).sort(f);
}
function albumsPage(){
  const act=$('#actions'),s=document.createElement('select');s.setAttribute('aria-label','Řazení alb');
  s.innerHTML='<option value="date">Podle nejnovější fotky</option><option value="name">Podle názvu</option><option value="created">Podle vytvoření</option><option value="count">Podle počtu fotek</option>';
  s.value=PREF.albSort;s.onchange=()=>{PREF.albSort=s.value;savePref();render();};act.append(s);
  const hid=CAT.albums.filter(a=>a.hidden).length;
  if(hid)act.append(button(SHOWHIDDEN?'Nezobrazovat skrytá':`Skrytá (${hid})`,()=>{SHOWHIDDEN=!SHOWHIDDEN;render();}));
  act.append(button('Nové album',()=>askName('Nové album','','Vytvořit',name=>op({op:'album_create',name},`Album ${name} je vytvořené`).then(r=>{if(r.album&&album(r.album))location.hash='album/'+r.album;},quiet)),'acc'));
  const al=sortedAlbums();$('#sub').textContent=plural(al.length,'album','alba','alb');
  $('#page').innerHTML=al.length?'<div class="tiles">'+al.map(a=>`<button class="tile" onclick="location.hash='album/${a.id}'"><div class="ph">${a.cover?`<img alt="" loading="lazy" src="${img(a.cover)}">`:'Prázdné'}</div><b>${esc(a.name)}</b><span>${items(a.ids.length)}${a.folder?' · '+esc(a.folder):''}${a.hidden?' · skryté':''}</span></button>`).join('')+'</div>'
    :'<div class="empty">Na zařízení není žádné album. Vyber fotky v knihovně a dej „Do alba“, nebo založ prázdné tlačítkem Nové album.</div>';
}
function albumActions(a){
  const act=$('#actions');
  if(a.ids.length)act.append(button('Export',()=>exportDlg(a.ids)));
  act.append(button('Přejmenovat',()=>askName('Přejmenovat album',a.name,'Uložit',name=>name!==a.name&&op({op:'album_rename',album:a.id,name},'Album je přejmenované').catch(quiet))));
  act.append(button('Smazat',()=>ask('Smazat album '+a.name+'?','Album zmizí ze zařízení a nejde vrátit. Fotky z něj zůstanou v knihovně.','Smazat album',()=>op({op:'album_delete',album:a.id},'Album je smazané').then(()=>{location.hash='albums';},quiet),true)));
}

/* ---- lide ---- */
function peoplePage(){
  const pp=CAT.people,named=pp.filter(p=>p.name),rest=pp.filter(p=>!p.name);$('#sub').textContent=plural(pp.length,'osoba','osoby','osob');
  const t=p=>`<button class="tile" onclick="location.hash='person/${p.id}'"><div class="ph"><img alt="" loading="lazy" src="/api/person_thumb?id=${p.id}" onerror="this.remove()"></div><b>${esc(p.name||'Beze jména')}</b><span>${items(p.ids.length)}</span></button>`;
  $('#page').innerHTML=pp.length?`<div class="tiles round">${named.map(t).join('')}</div>${rest.length?`<h2 style="font-size:15px;margin:28px 0 14px">Beze jména</h2><div class="tiles round">${rest.map(t).join('')}</div>`:''}`:'<div class="empty">Zařízení zatím nikoho nerozpoznalo.</div>';
}

/* ---- prohlizec ---- */
let VP=-1,VID=null;
function openViewer(n){VP=n;$('#viewer').hidden=false;$('#vClose').focus();show();}
function closeViewer(){$('#viewer').hidden=true;$('#vMedia').innerHTML='';scrollIfAway(VP);VP=-1;}
function scrollIfAway(n){const r=ROWS.find(r=>!r.head&&r.b>n),s=$('#photos');if(r&&(r.y<s.scrollTop||r.y+r.h>s.scrollTop+s.clientHeight))scrollToItem(n);}
function show(){
  const it=LIST[VP];if(!it)return closeViewer();VID=it.id;
  const M=$('#vMedia');M.innerHTML='';
  if(it.v){const v=document.createElement('video');v.controls=true;v.autoplay=true;v.poster=img(it.id);v.src=img(it.id,'fs');v.onerror=()=>{if(v.isConnected)toast('Video nejde přehrát. Zkus stáhnout originál.',{err:true});};M.append(v);}
  else{
    const lo=new Image();lo.className='blur';lo.alt='';lo.src=img(it.id);const hi=new Image();hi.alt=it.n||'';hi.style.position='relative';
    hi.onload=()=>lo.remove();hi.onerror=()=>{if(hi.isConnected)toast('Velký náhled se nepodařilo načíst.',{err:true});};hi.src=img(it.id,'fs');M.append(lo,hi);
    const nx=LIST[VP+1];if(nx&&!nx.v)new Image().src=img(nx.id,'fs');
  }
  $('#vTitle').textContent=it.s==null?(it.n||''):fmt(it.s,DAY)+' '+new Date(it.s*1000).toISOString().slice(11,16);
  $('#vPos').textContent=num(VP+1)+' / '+num(LIST.length);
  $('#vPrev').hidden=VP===0;$('#vNext').hidden=VP===LIST.length-1;
  const tr=ROUTE.v==='trash';$('#vFav').hidden=$('#vAlb').hidden=tr;
  $('#vFav').textContent=it.fav?'★ Oblíbené':'☆ Oblíbené';$('#vDel').textContent=tr?'Obnovit':'Do koše';
  $('#vInfo').hidden=!PREF.info;if(PREF.info)info(it.id);
}
async function info(id){
  const box=$('#vInfo');
  try{
    const d=await api('/api/item?id='+id);if(id!==VID)return;
    const mb=d.size?(d.size/1048576).toLocaleString('cs-CZ',{maximumFractionDigits:1})+' MB':'';
    const exp=[d.aperture&&'f/'+d.aperture,d.exposure&&(d.exposure<1?'1/'+Math.round(1/d.exposure):d.exposure)+' s',d.focal&&d.focal+' mm',d.iso&&'ISO '+d.iso].filter(Boolean).join(' · ');
    const rows=[['Soubor',esc(d.name)],['Rozměry a velikost',[d.w&&`${d.w} × ${d.h}`,mb].filter(Boolean).join(' · ')],
      ['Datum',d.s==null?'Neznámé':esc(fmt(d.s,DAY)+' '+new Date(d.s*1000).toISOString().slice(11,16))+(d.guessed?' (podle názvu souboru)':'')],
      ['Místo',esc(d.place)+(d.lat?` <a target="_blank" rel="noopener noreferrer" href="https://mapy.cz/zakladni?q=${+d.lat},${+d.lon}">Otevřít mapu</a>`:'')],
      ['Fotoaparát',esc(d.camera)],['Expozice',esc(exp)],['Vlastník',esc(d.owner)],
      ['Lidé',d.people.map(p=>`<a href="#person/${p.id}">${esc(p.name)}</a>`).join(', ')],['Alba',d.albums.map(a=>`<a href="#album/${a.id}">${esc(a.name)}</a>`).join(', ')]];
    box.innerHTML='<dl style="margin:0">'+rows.filter(r=>r[1]).map(r=>`<dt>${r[0]}</dt><dd>${r[1]}</dd>`).join('')+'</dl>';
    box.querySelectorAll('a[href^="#"]').forEach(a=>a.onclick=closeViewer);
  }catch(e){box.textContent=e.message;}
}
const step=d=>{if(LIST[VP+d]){VP+=d;show();}};
$('#vClose').onclick=closeViewer;$('#vPrev').onclick=()=>step(-1);$('#vNext').onclick=()=>step(1);
$('#vInf').onclick=()=>{PREF.info=!PREF.info;savePref();$('#vInfo').hidden=!PREF.info;if(PREF.info)info(VID);};
$('#vDl').onclick=()=>{const a=document.createElement('a');a.href=img(VID,'orig')+'&dl=1';a.download='';a.click();};
$('#vAlb').onclick=()=>pickAlbum([VID]);
$('#vFav').onclick=()=>{const f=LIST[VP].fav;op({op:f?'fav_remove':'fav_add',ids:[VID]},f?'Odebráno z oblíbených':'Přidáno do oblíbených').catch(quiet);};
$('#vDel').onclick=()=>ROUTE.v==='trash'?op({op:'recover',ids:[VID]},'Obnoveno').catch(quiet):toTrash([VID]);
addEventListener('keydown',e=>{
  if(dlg.open)return;
  if(!$('#viewer').hidden){if(e.key==='ArrowRight')step(1);else if(e.key==='ArrowLeft')step(-1);else if(e.key==='Escape')closeViewer();else if(e.key==='i')$('#vInf').click();}
  else if(e.key==='Escape'&&SEL.size)clearSel();
});

/* ---- export ---- */
let expTimer;
function exportDlg(ids){
  openDlg(`<h2>Export ${items(ids.length)}</h2><p>Stáhne originály na tento počítač. Soubory, které už ve složce jsou, přeskočí.</p>
    <input id="eDir" placeholder="D:\\Zaloha\\Monument" aria-label="Cílová složka" value="${esc(PREF.dir||'')}"><div style="margin-top:12px"><label class="check"><input type="checkbox" id="eMon" checked> Roztřídit do složek rok a měsíc</label></div>
    <div class="btns"><button data-close>Zrušit</button><button class="acc" id="eGo">Exportovat</button></div>`);
  $('#eGo').onclick=async()=>{
    try{PREF.dir=$('#eDir').value.trim();savePref();const r=await api('/api/export',{ids,dir:PREF.dir,by_month:$('#eMon').checked});exportRun(r.job);}catch(e){fail(e);}
  };
}
function exportRun(job){
  openDlg('<h2>Export</h2><div class="bar"><i id="eBar"></i></div><div class="muted" id="eStat"></div><pre id="eErr" hidden style="max-height:140px"></pre><div class="btns"><button id="eStop">Zastavit</button><button data-close>Zavřít okno</button></div>');
  $('#eStop').onclick=()=>api('/api/export_cancel',{id:job}).catch(fail);
  clearInterval(expTimer);
  expTimer=setInterval(async()=>{
    try{
      const j=await api('/api/export_status?id='+job),end=j.finished;
      if(end){clearInterval(expTimer);toast(`Export ${j.cancel?'zastaven':'hotov'}: ${num(j.ok)} staženo, ${num(j.skip)} už tam bylo, ${num(j.fail)} chyb.`,{err:j.fail>0});}
      if(!$('#eBar'))return;
      $('#eBar').style.width=100*j.done/j.total+'%';$('#eStat').textContent=`${num(j.done)} z ${num(j.total)} · staženo ${num(j.ok)}, přeskočeno ${num(j.skip)}, chyb ${num(j.fail)}`;
      if(j.errors.length){$('#eErr').hidden=false;$('#eErr').textContent=j.errors.join('\n');}
      if(end)$('#eStop').hidden=true;
    }catch(e){clearInterval(expTimer);fail(e);}
  },700);
}

/* ---- zarizeni, explorer, nastaveni ---- */
async function devicePage(){
  $('#page').innerHTML='<div class="empty">Načítám údaje ze zařízení</div>';
  let d;try{d=await api('/api/device');}catch(e){return fail(e);}
  if(ROUTE.v!=='device')return;
  const s=d.settings,n=s.networkInformation||{},f=s.deviceFirmware||{},row=(a,b)=>`<div>${a}</div><div>${b}</div>`;
  let h=d.status===200?`<div class="card"><h2>Zařízení</h2><div class="kv">${row('Firmware',esc(f.version)+' (build '+esc(f.build)+')')}${row('Kabel',n.ethernetConnected?esc(n.ethernetIp):'Nepřipojeno')}${row('Wi-Fi',n.wifiConnected?esc(n.wifiIp)+' · '+esc(n.wifiSsid):'Nepřipojeno')}${row('Aplikace používá',esc(CFG.host))}</div></div>`
    :'<div class="card">Zařízení teď neodpovídá. Po zapnutí mu trvá několik minut, než naběhne.</div>';
  if(d.disks.length)h+=`<div class="card"><h2>Úložiště</h2><div class="kv">${d.disks.map(x=>row(esc(x.name||x.kind),esc([x.size,x.where,x.kind,x.state].filter(Boolean).join(' · ')))).join('')}</div></div>`;
  if(d.users.length)h+=`<div class="card"><h2>Uživatelé</h2><div class="kv">${d.users.map(u=>row(esc(u.name),items(CAT.items.filter(i=>i.u===u.id).length)+(u.me?' · tvůj účet':''))).join('')}</div></div>`;
  $('#page').innerHTML=h+'<div class="card"><h2>Údržba</h2><div class="row"><button id="dFull">Stáhnout katalog znovu</button><button id="dRe">Restartovat zařízení</button></div></div>';
  $('#dFull').onclick=()=>api('/api/sync',{full:true}).then(()=>{toast('Stahuji celý katalog znovu.');poll();},fail);
  $('#dRe').onclick=()=>ask('Restartovat zařízení?','Několik minut nebude dostupné.','Restartovat',()=>api('/api/op',{op:'restart'}).then(()=>toast('Zařízení se restartuje.'),fail));
}
function explorerPage(){
  const eps=['v2/device/version','v2/settings','v2/events','v2/transactions?since=1'];
  $('#page').innerHTML=`<div class="card" style="max-width:none"><h2>Libovolný GET na zařízení</h2><form class="row" id="xF"><input id="xP" value="v2/settings" style="flex:1;min-width:200px" aria-label="Cesta"><button class="acc">Odeslat</button></form><div class="row" style="margin-top:10px">${eps.map(e=>`<button data-p="${e}">${e}</button>`).join('')}</div><pre id="xO">Odpověď se zobrazí tady.</pre></div>`;
  $('#xF').onsubmit=async e=>{e.preventDefault();$('#xO').textContent='Čekám na odpověď';try{const r=await api('/api/raw?path='+encodeURIComponent($('#xP').value.trim()));$('#xO').textContent=`HTTP ${r.status} · ${r.content_type}\n\n`+(r.json!=null?JSON.stringify(r.json,null,2):r.text||'(prázdné)');}catch(x){$('#xO').textContent=x.message;}};
  $('#page').querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{$('#xP').value=b.dataset.p;$('#xF').requestSubmit();});
}
function settingsPage(){
  const f=(id,l,v,ph,t)=>`<label for="${id}">${l}</label><input id="${id}" type="${t||'text'}" value="${esc(v)}" placeholder="${ph||''}" autocomplete="off">`;
  const keep=CFG.configured?'Uloženo, vyplň jen při změně':'';
  $('#page').innerHTML=`<form class="card"><h2>Připojení k zařízení</h2><div class="kv">${f('cHost','IP adresa',CFG.host)}${f('cPort','Port',CFG.port)}${f('cSer','Sériové číslo',CFG.serial)}${f('cClid','clid','',keep)}${f('cAuth','Authorization','',keep,'password')}</div><div class="row" style="margin-top:16px"><button class="acc">Uložit a vyzkoušet</button></div><p class="muted" style="margin:14px 0 0">Authorization je klíč k zařízení. Zůstává jen v souboru config.json na tomto počítači.</p></form>`;
  $('#page form').onsubmit=async e=>{e.preventDefault();try{
    await api('/api/config',{host:$('#cHost').value.trim(),port:+$('#cPort').value,serial:$('#cSer').value.trim(),clid:$('#cClid').value.trim(),auth:$('#cAuth').value.trim()});
    CFG=await api('/api/config');const p=await api('/api/ping');
    p.status===200?toast('Uloženo, zařízení odpovídá.'):toast('Uloženo, ale zařízení na této adrese neodpovídá.',{err:true});
    if(CFG.configured){await api('/api/sync',{});poll();}settingsPage();
  }catch(x){fail(x);}};
}

/* ---- synchronizace ---- */
async function refresh(){
  const [c,t]=await Promise.all([api('/api/catalog'),api('/api/trash')]);
  if(!c.ready)return;
  const first=!CAT;CAT=c;REV=c.rev;TRASH=t.items;BYID=new Map(c.items.map(i=>[i.id,i]));
  $('#nLib').textContent=num(c.items.length);$('#nAlb').textContent=num(c.albums.length);$('#nPpl').textContent=num(c.people.length);
  $('#nFav').textContent=num(c.items.filter(i=>i.fav).length);$('#nTrash').textContent=num(c.trash);
  const us=c.users.filter(u=>u.has);
  if(!us.some(u=>String(u.id)===PREF.fUser))PREF.fUser='';
  $('#fUser').innerHTML='<option value="">Všichni</option>'+us.map(u=>`<option value="${u.id}">${esc(u.name)}</option>`).join('');$('#fUser').hidden=us.length<2;$('#fUser').value=PREF.fUser;
  if(HITS&&$('#q').value.trim())try{HITS=new Set((await api('/api/search?q='+encodeURIComponent($('#q').value.trim()))).ids);}catch(e){}
  SEL.forEach(i=>{if(!BYID.has(i)&&!TRASH.some(t=>t.id===i))SEL.delete(i);});
  if(first||isPhotos()||['albums','people'].includes(ROUTE.v)){const sc=$('#photos').scrollTop,pg=$('#page').scrollTop;render();$('#photos').scrollTop=sc;$('#page').scrollTop=pg;selChanged();}
  if(!$('#viewer').hidden){ // zustat na stejne fotce, i kdyz se seznam posunul
    const n=LIST.findIndex(i=>i.id===VID);
    if(n>=0){VP=n;$('#vPos').textContent=num(n+1)+' / '+num(LIST.length);$('#vFav').textContent=LIST[n].fav?'★ Oblíbené':'☆ Oblíbené';if(PREF.info)info(VID);}
    else{VP=Math.min(VP,LIST.length-1);show();}
  }
}
let pollT;
async function poll(){
  clearTimeout(pollT);let wait=5000;
  try{
    const s=await api('/api/status'),n=$('#note');
    const pct=s.target?Math.floor(100*s.tid/s.target):0;
    $('#syncBtn').disabled=s.running;$('#syncBtn').textContent=s.running?'Synchronizuji':'Synchronizovat';
    n.hidden=!(s.error||(s.running&&s.full));n.classList.toggle('err',!!s.error);
    n.textContent=s.error?'Synchronizace se nepovedla, za minutu to zkusím znovu. '+s.error:`Stahuji celý katalog: ${pct} %.`+(CAT?' Do té doby vidíš starší stav a alba nejde měnit.':'');
    if(s.running)wait=1200;
    if(s.rev!==REV&&s.rev>0&&!BUSY)await refresh();
  }catch(e){const n=$('#note');n.hidden=false;n.className='note err';n.textContent=e.message;}
  pollT=setTimeout(poll,wait);
}
$('#syncBtn').onclick=()=>api('/api/sync',{}).then(poll,fail);
async function ping(){
  try{const p=await api('/api/ping'),ok=p.status===200;$('#dot').classList.toggle('on',ok);$('#conn').textContent=(ok?'Připojeno · ':'Nedostupné · ')+CFG.host;}
  catch(e){$('#dot').classList.remove('on');$('#conn').textContent='Studio neběží';}
  setTimeout(ping,15000);
}
(async()=>{
  for(const id of ['fSort','fType','fGroup','fSize'])$('#'+id).value=PREF[id];$('#fDup').checked=PREF.fDup;
  try{CFG=await api('/api/config');}catch(e){fail(e);}
  route();ping();poll();
})();
</script>
</body>
</html>"""


def auto_sync():
    """Prubezne dotahuje zmeny (nove fotky z telefonu apod.)."""
    while True:
        if CONFIG["clid"] and CONFIG["auth"] and not SYNC_LOCK.locked():
            try:
                sync()
            except Exception as e:
                print("Sync:", e)
        time.sleep(60)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # na Windows by SO_REUSEADDR dovolil spustit dve instance na stejnem portu
    allow_reuse_address = os.name != "nt"


def main():
    os.makedirs(THUMB_DIR, exist_ok=True)
    load_config()
    url = "http://127.0.0.1:{}".format(UI_PORT)
    try:
        srv = Server(("127.0.0.1", UI_PORT), Handler)
    except OSError as e:
        print("Port {} je obsazeny - Monument Studio uz nejspis bezi. Zavri jeho okno a spust ho znovu.\n({})"
              .format(UI_PORT, e))
        return
    print("=" * 60)
    print(" Monument Studio")
    print(" Zarizeni: {}:{}".format(CONFIG["host"], CONFIG["port"]))
    print(" Otevri v prohlizeci:  " + url)
    print("=" * 60)
    load_catalog()
    threading.Thread(target=auto_sync, daemon=True).start()
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nKonec.")


if __name__ == "__main__":
    main()
