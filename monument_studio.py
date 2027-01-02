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

if __name__ == "__main__":
    import sys
    import studio_launcher
    if studio_launcher.wanted():        # pred ostatnimi importy: spoustec musi prezit i verzi, ktera se ani nenacte
        sys.exit(studio_launcher.run())

import base64, calendar, collections, concurrent.futures, contextlib, gzip, hashlib, io, itertools, json, math, os, platform
import re, select, shutil, socket, ssl, string, subprocess, sys, tarfile, threading, time, traceback, unicodedata, webbrowser, zlib
import http.client, urllib.error, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import ai_search
import ffmpeg_tool
import collage
import copy_to_me
import file_fix
import find_people
import highlights
import motion_store
import night
import backup_check
import best_year
import pc_backup
from collage_page import PAGE as COLLAGE_PAGE
from compare_page import PAGE as COMPARE_PAGE
from trash_page import PAGE as TRASH_PAGE
import original_read
import quick_import
import share_read
from photo_kinds_page import JS as KINDS_JS
from share_page import JS as SHARE_JS
import fresh_video
import approve
import compress_checks
import video_compress
import video_source
import watchdog
import work
from highlights_page import PAGE as FILM_PAGE
from pc_backup import MIME, Backup, BackupError, FileBody, name_key
from tag_names import TAG_CS
from world_map import WORLD
import people_ages
import people_births
import people_hidden
import people_marks
import people_match
import people_match_page
import thumb_fill
import photo_dates
import photo_edit
import photo_repair
import photo_rule
import phone_link
import photo_kinds
import photo_turns
import stamps
import qr_code
import safe_file
import smart_albums
import studio_launcher
import studio_log
import trash_bin
import updates
import web_access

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
TILE_DIR = os.path.join(CACHE_DIR, "tiles")
SAFE_DIR = os.path.join(CACHE_DIR, "originals")     # pojistka po dobu, nez se overi ulozene otoceni
CONFIG_FILE = os.path.join(APP_DIR, "config.json")
CATALOG_FILE = os.path.join(CACHE_DIR, "catalog.json")
COVERS_FILE = os.path.join(APP_DIR, "covers.json")      # vybrane fotky a nazvy vyletu; git ho ignoruje

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, encoding="utf-8") as f:
                CONFIG.update(json.load(f))
        except Exception as e:
            print("Could not load config.json:", e)


write_atomic = safe_file.write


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


class DeviceHealth:
    """Jak dlouho uz zarizeni bez vypadku odpovida; bere se z kazdeho dotazu, zadny navic se neposila.

    Po vypadku se zarizeni teprve rozbiha, proto si dlouha prace na pozadi pocka, az bude chvili v poradku.
    """
    BLIP = 90           # kratsi mlceni je zadrhel, ne vypadek

    def __init__(self):
        self.lock, self.up, self.failing, self.outage = threading.Lock(), None, None, False
        self.outages, self.held = 0, False

    def hold(self, on):
        """Hlidac (watchdog.py) potvrdil vypadek, nebo jeho konec; mezi tim ojedinela odpoved nic neznamena."""
        self.held = False
        self.note(not on)
        self.held = on

    def note(self, ok):
        with self.lock:
            if self.held:
                return
            now = time.monotonic()
            if not ok:
                self.failing = self.failing or now
                return
            if self.failing and now - self.failing > self.BLIP:
                studio_log.note("device", "Monument answers again after {:.0f} s".format(now - self.failing))
                self.up, self.outage = now, True
                self.outages += 1
            self.up, self.failing = self.up or now, None

    def steady(self):
        """Sekundy od prvni odpovedi (po startu nebo po vypadku); 0, kdyz ted neodpovida."""
        with self.lock:
            return 0 if self.failing or self.up is None else time.monotonic() - self.up

    def forget(self):
        """Pocitac spal, takze o poslednich minutach zarizeni nikdo nic nevi."""
        with self.lock:
            if not self.held:
                self.up = self.failing = None

    def had_outage(self):
        """Neodpovida, nebo mela vypadek od spusteni Studia?"""
        with self.lock:
            return self.outage or bool(self.failing)


HEALTH = DeviceHealth()
WATCH = watchdog.Watchdog(sys.modules[__name__])


def dev_silent(why=""):
    """Zarizeni neodpovedelo, nebo odpoved nedosla cela."""
    HEALTH.note(False)
    WATCH.note(False, why)


class InTurn:
    """Dlouhe fronty (otaceni, opravy do souboru, kopie) se na zarizeni stridaji po jedne polozce, v poradi, jak prisly."""

    def __init__(self):
        self.cond, self.last, self.serving = threading.Condition(), 0, 0

    def __enter__(self):
        with self.cond:
            mine = self.last
            self.last += 1
            self.cond.wait_for(lambda: self.serving == mine)

    def __exit__(self, *_):
        with self.cond:
            self.serving += 1
            self.cond.notify_all()


DEVICE_TURN = InTurn()


def may_start(asked):
    """Smi dlouha prace zatizit zarizeni? Stejne cekani jako u hledani podle obsahu: samo se pokracuje, az kdyz je
    zarizeni chvili v poradku. Co clovek prave zadal (asked), zacne hned, pokud zarizeni nemelo vypadek.
    Pred restartem kvuli aktualizaci uz se nic noveho nezacina."""
    return not updates.held() and not WATCH.holds() and (ai_search.settled() or (asked and not HEALTH.had_outage()))


def dev_open(path, method="GET", body=None, extra_headers=None, timeout=30):
    """Otevre spojeni a vrati response; HTTP chyby vyhazuje jako HTTPError a kdyz zarizeni
    odpociva po vypadku, DevicePaused."""
    WATCH.gate()
    h = dev_headers()
    h.update(extra_headers or {})
    data = None
    if isinstance(body, bytes):
        data = body     # hotove telo, Content-Type je v extra_headers
    elif isinstance(body, FileBody):
        data = body
        h["Content-Length"] = str(body.length)      # bez delky by urllib poslal telo po kouscich a na to zarizeni vraci 500
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json; charset=UTF-8"
    elif method == "POST":
        data = b""
    req = urllib.request.Request(dev_url(path), data=data, headers=h, method=method)
    what, start = "Monument {} {}".format(method, path), time.monotonic()
    call = WATCH.begin("{} {}{}".format(method, studio_log.shape(re.sub(r"^/?v2/", "", path)), "".join(re.findall(r"[?&](size=\w+)", path)).replace("size=", " ")), method, body.length if isinstance(body, FileBody) else len(data or b""))
    try:
        with studio_log.watch(what, studio_log.SLOW_DEVICE):
            r = urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX)
    except urllib.error.HTTPError as e:
        studio_log.note("device", "{}: HTTP {}".format(what, e.code), (studio_log.shape(what), e.code))
        WATCH.end(call, e.code)
        if e.code in (502, 503, 504):
            dev_silent("HTTP {}".format(e.code))
            raise
        HEALTH.note(True)
        WATCH.note(True)
        if e.code == 401 or WATCH.mine():
            raise
        raise WATCH.http_error(e) from None
    except Exception as e:
        WATCH.end(call, 0)
        studio_log.note("device", "{}: no answer after {:.1f} s, {}".format(what, time.monotonic() - start, e),
                        studio_log.shape(what))
        dev_silent(e)
        raise
    WATCH.end(call, r.status, int(r.headers.get("Content-Length") or 0))
    HEALTH.note(True)
    WATCH.note(True)
    return r


def dev_request(path, method="GET", body=None, timeout=30, extra_headers=None):
    """Vrati (status, headers_dict, bytes). Status 0 = zarizeni neodpovedelo."""
    r = None
    try:
        try:
            r = dev_open(path, method, body, extra_headers, timeout)
        except urllib.error.HTTPError as e:
            r = e
        with r:
            raw = r.read()
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            if hdrs.get("content-encoding", "").lower() == "gzip":
                raw = gzip.decompress(raw)
            return r.status if hasattr(r, "status") else r.code, hdrs, raw
    except watchdog.DevicePaused as e:
        return 0, {}, json.dumps({"message": str(e)}).encode()
    except Exception as e:
        if not isinstance(e, urllib.error.URLError):    # odpoved zacala a nedosla cela; ostatni uz zapsal dev_open
            studio_log.note("device", "Monument {} {}: {!r}".format(method, path, e), (studio_log.shape(path), type(e)))
            if r is not None:
                WATCH.note(False, repr(e), True)
        return 0, {}, json.dumps({"message": "Zařízení neodpovídá: {}".format(e)}).encode()


def dev_json(path, method="GET", body=None, timeout=30):
    st, _, raw = dev_request(path, method, body, timeout)
    txt = raw.decode("utf-8", "replace")
    try:
        return st, json.loads(txt)
    except Exception:
        return st, {"_raw": txt[:2000]}


def phone_code():
    """QR kod s udaji pro Android appku (android-app/). Je v nem klic k zarizeni: nikam se neuklada ani nevypisuje."""
    if not (CONFIG["clid"] and CONFIG["auth"]):
        raise ValueError("Nejdřív ulož připojení k zařízení")
    text = "homephotos:" + json.dumps({k: str(CONFIG[k]) for k in ("host", "port", "clid", "auth", "serial")},
                                      separators=(",", ":"))
    return ["".join(map(str, row)) for row in qr_code.matrix(text.encode("utf-8"))]


# ======================= hledani zarizeni v mistni siti =======================
def local_ips(vpn=False):
    """Adresy tohoto pocitace v soukromych sitich, prvni je ta, pres kterou chodi ven. vpn prida i rozsah, ktery rozdava Tailscale."""
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("10.255.255.255", 1))   # nic se neposila, jen zjisti vychozi rozhrani
            ips.append(s.getsockname()[0])
        finally:
            s.close()
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.append(info[4][0])
    except OSError:
        pass
    out = []
    for ip in ips:
        o = ip.split(".")
        if len(o) != 4 or ip.startswith("127."):
            continue
        private = (o[0] == "10" or (o[0] == "192" and o[1] == "168") or
                   (o[0] == "172" and o[1].isdigit() and 16 <= int(o[1]) <= 31) or
                   (vpn and o[0] == "100" and o[1].isdigit() and 64 <= int(o[1]) <= 127))
        if private and ip not in out:
            out.append(ip)
    return out


def local_subnets():
    """Soukrome /24 site, na kterych je tento pocitac (kde ma smysl hledat zarizeni)."""
    return list(dict.fromkeys(ip.rpartition(".")[0] for ip in local_ips()))


def probe_monument(ip, port, timeout):
    """Vrati popis zarizeni, pokud na ip:port odpovida Monument, jinak None.

    Monument na zaznam /v2/device/version odpovi i bez prihlaseni (napr. {"version":"3.3.5"}).
    """
    try:
        req = urllib.request.Request("https://{}:{}/v2/device/version".format(ip, port),
                                     headers={"Connection": "close", "X-Monument-Client-Type": "android"})
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            data = json.loads(r.read(4096).decode("utf-8", "replace"))
        if isinstance(data, dict) and ("version" in data or "build" in data):
            return {"host": ip, "port": port, "version": str(data.get("version") or ""),
                    "build": data.get("build")}
    except Exception:
        pass
    return None


def scan_network(port=8201, timeout=1.0):
    """Projde soukrome /24 site tohoto pocitace a najde Monument na danem portu."""
    nets = local_subnets()
    targets = ["{}.{}".format(n, h) for n in nets for h in range(1, 255)]
    found = []
    if targets:
        with concurrent.futures.ThreadPoolExecutor(max_workers=100) as ex:
            for res in ex.map(lambda ip: probe_monument(ip, port, timeout), targets):
                if res:
                    found.append(res)
    return {"nets": [n + ".0/24" for n in nets], "found": found}


# ======================= katalog (transactions -> stav DB) =======================
# Zarizeni nevydava seznam fotek, ale log zmen. Typy transakci (overeno v Android appce):
TX_UPSERT, TX_RESOURCE, TX_DELETE, TX_DELETE_ALL = 10, 11, 20, 21
CATALOG_VERSION = 4

# Sloupce, ktere aplikace pouziva; zbytek by jen nafukoval cache. None = vsechny.
KEEP = {
    "content": {"location_id", "status", "type", "user_id", "camera_id", "stored_at", "taken_at",
                "taken", "tzo", "width", "height", "geo_lat", "geo_lon", "aperture", "exposure_time",
                "focal_length", "iso", "checksum", "filename", "filesize", "deleted_at", "edited", "duration"},
    "face": {"person_id", "status"},
    "facecontent": {"content_id", "person_id", "face_id", "posx", "posy", "width", "height"},
    "tagcontent": {"content_id", "tag_id"},
    "tag": None, "album": None, "albumcontent": None, "albumfolder": None, "albumfolderalbum": None,
    "camera": None, "client": None, "fave": None, "location": None, "person": None,
    "translation": None, "user": None, "usershare": None, "volume": None,
}


class Catalog:
    """Stav databaze zarizeni slozeny z logu transakci."""

    def __init__(self):
        self.tables = {t: {} for t in KEEP}
        self.deleted_albums = {}    # posledni znama podoba smazanych alb: id -> radek + "cids"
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
        if table == "album":
            if kind == TX_DELETE_ALL:
                self.deleted_albums.clear()     # reset zarizeni: fotky zmizely taky a cisla se muzou opakovat
            elif kind == TX_DELETE:
                self.remember_albums([row.get("id") for row in rows])
            elif kind == TX_UPSERT:
                for row in rows:
                    self.deleted_albums.pop(row.get("id"), None)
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
                if table == "face" and row.get("status") == FACE_REJECTED:
                    cur["rej"] = tid        # podle toho jsou naposledy zamitnute obliceje prvni
            elif kind == TX_DELETE:
                t.pop(rid, None)
                if table == "content":
                    forget_thumb(rid)
                elif table == "person":
                    forget_thumb(rid, "person")
            elif kind == TX_RESOURCE and table == "content":
                forget_thumb(rid)
                if rid in t:
                    t[rid]["rv"] = tid      # verze obrazku, aby prohlizec neukazoval stary z cache
            elif kind == TX_RESOURCE and table == "person":
                forget_person_photo(t, rid)

    def remember_albums(self, ids):
        """Ulozi si nazev a obsah alb tesne pred smazanim, aby sla v aplikaci obnovit."""
        for aid in ids:
            row = self.tables["album"].get(aid)
            if row:
                cids = {r.get("content_id") for r in self.tables["albumcontent"].values() if r.get("album_id") == aid}
                self.deleted_albums[aid] = dict(row, cids=sorted(cids - {None}))

    def prune(self):
        """Zahodi vazby na uz neexistujici fotky (po uplnem stazeni jich jsou desetitisice)."""
        content = self.tables["content"]
        for name in ("albumcontent", "facecontent", "tagcontent", "fave"):
            self.tables[name] = {k: v for k, v in self.tables[name].items() if v.get("content_id") in content}

    def dumps(self):
        return json.dumps({"version": CATALOG_VERSION, "built": self.built, "last_tid": self.last_tid,
                           "tables": {t: list(v.values()) for t, v in self.tables.items()},
                           "deleted_albums": list(self.deleted_albums.values())},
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
        c.deleted_albums = {r["id"]: r for r in data.get("deleted_albums", [])}
        current = data.get("version") == CATALOG_VERSION
        if current:
            c.last_tid = data.get("last_tid") or 0
        return c, current


LOCK = studio_log.Lock("catalog")        # chrani CAT, REV a VIEWS
SYNC_LOCK = threading.Lock()    # vzdy bezi nejvys jedna synchronizace
CAT = None
REV = 0                         # zvysi se pri kazde zmene katalogu
NEEDS_FULL = True
PENDING = None                  # rozdelane uplne stazeni; po vypadku se v nem pokracuje
VIEWS = {}                      # odvozena data platna pro aktualni REV
SYNC = {"running": False, "full": False, "tid": 0, "target": 0, "error": None}
_save_timer = None
SAVE_LOCK, SAVE_AGAIN = threading.Lock(), 30
LOOKS = {}                      # content_id -> otisk nahledu, viz Uklid
FACES = {}                      # content_id -> posouzene obliceje, viz Uklid
NO_LOOKS = {}                   # content_id -> [duvod, vynechana], fotky, ktere porovnat nejde


def forget_thumb(cid, kind="tn"):
    if kind == "tn":
        LOOKS.pop(cid, None)
        FACES.pop(cid, None)
        NO_LOOKS.pop(cid, None)
    try:
        os.remove(thumb_path(cid, kind))
    except OSError:
        pass


def forget_person_photo(persons, pid):
    """Fotka osoby se zmenila. Nova verze v adrese je nutna: prohlizec by jinak dal ukazoval starou."""
    forget_thumb(pid, "person")
    if pid in persons:
        persons[pid]["rv"] = int(time.time() * 1000)


def set_catalog(cat):
    global CAT, REV
    with LOCK:
        CAT = cat
        REV += 1
        VIEWS.clear()


def save_catalog():
    with SAVE_LOCK:         # pomalejsi zapis starsiho stavu nesmi prepsat novejsi
        with LOCK:
            text = CAT.dumps()
        write_atomic(CATALOG_FILE, text)


def _save_catalog_timer():
    try:
        save_catalog()
    except OSError as e:    # stary soubor zustal cely; bez dalsiho pokusu by se zmeny ulozily az s pristi zmenou v knihovne
        print("Could not save the catalog, trying again in {} s: {}".format(SAVE_AGAIN, e))
        save_catalog_soon(SAVE_AGAIN)


def save_catalog_soon(delay=3):
    global _save_timer
    with LOCK:
        if _save_timer:
            _save_timer.cancel()
        _save_timer = threading.Timer(delay, _save_catalog_timer)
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
        print("Could not load the catalog, it will be downloaded again:", e)
        return
    NEEDS_FULL = not current
    set_catalog(cat)


def dev_retry(path, attempts=5):
    """GET s opakovanim: zarizeni po startu na chvili vypadava (502, timeouty)."""
    for i in range(attempts):
        st, data = dev_json(path, timeout=60)
        if st == 200:
            return data
        if 400 <= st < 500 or WATCH.holds():
            break
        if i < attempts - 1:
            time.sleep(min(2 ** i, 10))
    raise RuntimeError("{} (HTTP {})".format(dev_message(data) or "Zařízení vrátilo chybu", st))


def sync(full=False, patient=True):
    """Dotahne nove transakce. Vrati True, kdyz se katalog zmenil.

    patient=False: pravidelna synchronizace na pozadi, ktera nedostupne zarizeni nezahrnuje opakovanim.
    """
    global NEEDS_FULL, PENDING
    with SYNC_LOCK:
        SYNC.update(running=True, error=None)
        changed = False
        try:
            target = int(dev_retry("v2/events", 5 if patient else 1).get("lastTransactionId") or 0)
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
                txs = dev_retry("v2/transactions?since={}".format(since), 5 if patient else 2)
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
    def wrapper(*args):
        with LOCK:
            key = (fn.__name__,) + args
            if key not in VIEWS:
                VIEWS[key] = fn(CAT, *args)
            return VIEWS[key]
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
    if c.get("rv"):
        it["r"] = c["rv"]
    return it


# ------- mista -------
COUNTRY_CS = {
    "Czechia": "Česko", "Czech Republic": "Česko", "Slovakia": "Slovensko", "Poland": "Polsko", "Germany": "Německo",
    "Austria": "Rakousko", "Hungary": "Maďarsko", "Slovenia": "Slovinsko", "Croatia": "Chorvatsko", "Italy": "Itálie",
    "France": "Francie", "Spain": "Španělsko", "Portugal": "Portugalsko", "Greece": "Řecko", "Switzerland": "Švýcarsko",
    "Belgium": "Belgie", "Netherlands": "Nizozemsko", "The Netherlands": "Nizozemsko", "Luxembourg": "Lucembursko",
    "Denmark": "Dánsko", "Sweden": "Švédsko", "Norway": "Norsko", "Finland": "Finsko", "Iceland": "Island",
    "United Kingdom": "Velká Británie", "Ireland": "Irsko", "Romania": "Rumunsko", "Bulgaria": "Bulharsko",
    "Serbia": "Srbsko", "Bosnia and Herzegovina": "Bosna a Hercegovina", "Montenegro": "Černá Hora",
    "Albania": "Albánie", "North Macedonia": "Severní Makedonie", "Turkey": "Turecko", "Türkiye": "Turecko",
    "Cyprus": "Kypr", "Ukraine": "Ukrajina", "Egypt": "Egypt", "Tunisia": "Tunisko", "Morocco": "Maroko",
    "United States": "USA", "United States of America": "USA", "Canada": "Kanada", "Mexico": "Mexiko",
    "Thailand": "Thajsko", "Japan": "Japonsko", "China": "Čína", "United Arab Emirates": "Spojené arabské emiráty",
    "San Marino": "San Marino", "Vatican City": "Vatikán", "Monaco": "Monako", "Liechtenstein": "Lichtenštejnsko",
    "Estonia": "Estonsko", "Latvia": "Lotyšsko", "Lithuania": "Litva", "Russia": "Rusko",
}


def distance_km(a, b):
    """Priblizna vzdalenost dvou bodu (sirka, delka); na stovky km staci."""
    dy = (a[0] - b[0]) * 111.2
    dx = ((a[1] - b[1] + 180) % 360 - 180) * 111.3 * math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot(dx, dy)


def gps(c):
    la, lo = c.get("geo_lat"), c.get("geo_lon")
    if not isinstance(la, (int, float)) or not isinstance(lo, (int, float)):
        return None
    if not (-85 <= la <= 85 and -180 <= lo <= 180) or (abs(la) < 0.01 and abs(lo) < 0.01):
        return None     # 0,0 zapisuji foaky bez signalu
    return round(la, 5), round(lo, 5)


@cached_view
def view_places(cat):
    """Mista pro filtry: ([{"c": zeme, "n": misto}], {content_id: index}).

    Fotka s GPS, ke ktere zarizeni nazev nedohledalo, dostane misto od nejblizsi pojmenovane do 3 km.
    """
    def pick(part):
        return next((n for lang, n in part if lang == "en" and n), None) or next((n for _, n in part if n), None)

    places, index, of_location = [], {}, {}
    for lid, (name, district, city, county, state, country) in place_names(cat).items():
        land = pick(country) or "Neznámá země"
        key = (COUNTRY_CS.get(land, land), pick(city) or pick(district) or pick(name) or pick(county) or pick(state) or "Jinde")
        if key not in index:
            index[key] = len(places)
            places.append({"c": key[0], "n": key[1]})
        of_location[lid] = index[key]
    out, unnamed, grid = {}, [], {}
    for c in cat.tables["content"].values():
        pos, p = gps(c), of_location.get(c.get("location_id"))
        if p is not None:
            out[c["id"]] = p
            if pos:
                # doma jsou tisice fotek na par metrech; staci jeden bod na setinu stupne
                pos = round(pos[0], 2), round(pos[1], 2)
                grid.setdefault((int(pos[0] // 0.03), int(pos[1] // 0.05)), {})[pos] = p
        elif pos:
            unnamed.append((c["id"], (round(pos[0], 3), round(pos[1], 3))))
    known = {}
    for cid, pos in unnamed:
        if pos not in known:
            y, x = int(pos[0] // 0.03), int(pos[1] // 0.05)
            near = [(distance_km(pos, q), p) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                    for q, p in grid.get((y + dy, x + dx), {}).items()]
            best = min(near, default=(9, None))
            known[pos] = best[1] if best[0] <= 3 else None
        if known[pos] is not None:
            out[cid] = known[pos]
    return places, out


def deleted_album_rows(cat, albums, in_album, order):
    """Smazana alba, ze kterych na zarizeni zbyly fotky.

    Zarizeni po smazani alba nemaze vazby na fotky. Album, ktere v logu zmen nema ani nazev, se pozna jen podle nich.
    Obnova zaklada nove album, proto se uz obnovene (stejny nazev a vsechny fotky) znovu nenabizi.
    """
    alive, out = {a["id"] for a in albums}, []
    for aid in (set(cat.deleted_albums) | set(in_album)) - alive - {None}:
        a = cat.deleted_albums.get(aid, {})
        found = (set(a.get("cids", ())) | in_album.get(aid, set())) & order.keys()
        name = a.get("name") or "Album {}".format(aid)
        if not found or any(b["name"] == name and found <= set(b["ids"]) for b in albums):
            continue
        ids = sorted(found, key=order.get)
        cover = a.get("cover_photo_id")
        out.append({"id": aid, "name": name, "ids": ids, "cover": cover if cover in found else ids[0],
                    "created": a.get("created_at") or 0})
    return out


@cached_view
def view_library(cat):
    T = cat.tables
    me = my_user_id(cat)
    favs = {f.get("content_id") for f in T["fave"].values() if me is None or f.get("user_id") == me}
    # radky bez typu jsou zbytky po smazanych polozkach, deleted_at = kos
    live = [c for c in T["content"].values() if c.get("type") and not c.get("deleted_at")]
    live.sort(key=lambda c: c["id"])
    items, seen = [], set()
    have = copy_to_me.owned(sys.modules[__name__], cat)
    places, place_of = view_places()
    # "bike" i "bicycle" je kolo: stitky se slucuji podle ceskeho nazvu
    tag_list = sorted({tag_name(t) for t in T["tag"].values()})
    tag_no = {n: k for k, n in enumerate(tag_list)}
    tag_no = {i: tag_no[tag_name(t)] for i, t in T["tag"].items()}
    tags_of = {}
    for r in T["tagcontent"].values():
        if r.get("tag_id") in tag_no:
            tags_of.setdefault(r.get("content_id"), set()).add(tag_no[r["tag_id"]])
    for c in live:
        it = _item(c, favs)
        if c["id"] in have:
            it["have"] = 1      # cizi polozka, kterou uz mam zkopirovanou
        pos = gps(c)
        if pos:
            it["la"], it["lo"] = pos
        if c["id"] in place_of:
            it["p"] = place_of[c["id"]]
        if c.get("camera_id") in T["camera"]:
            it["c"] = c["camera_id"]
        if c["id"] in tags_of:
            it["t"] = sorted(tags_of[c["id"]])
        if c.get("checksum"):
            key = (c.get("user_id"), c["checksum"])
            if key in seen:
                it["dup"] = 1
            seen.add(key)
        items.append(it)
    items.sort(key=lambda i: (i["s"] is not None, i["s"] or 0, i["id"]), reverse=True)
    order = {it["id"]: n for n, it in enumerate(items)}

    in_album = {}
    for r in T["albumcontent"].values():
        if r.get("content_id") in order:
            in_album.setdefault(r.get("album_id"), set()).add(r["content_id"])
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
    deleted_albums = deleted_album_rows(cat, albums, in_album, order)
    sure, maybe = {}, {}
    rejected = {r["face_id"] for r in T["facecontent"].values() if r.get("content_id") in order
                and T["face"].get(r.get("face_id"), {}).get("status") == FACE_REJECTED}
    away, faces_of = people_hidden.shown(sys.modules[__name__]), {}
    for r, pid, ok in face_links(cat):
        if pid and r.get("content_id") in order:
            if not ok and (r.get("face_id"), pid) in away:
                rejected.add(r["face_id"])
                continue
            faces_of.setdefault(pid, set()).add(r.get("face_id"))
            (sure if ok else maybe).setdefault(pid, set()).add(r["content_id"])
    for pid, cid in people_marks.shown(sys.modules[__name__]):
        if cid in order and T["person"].get(pid, {}).get("name"):
            sure.setdefault(pid, set()).add(cid)
    born = people_births.days(sys.modules[__name__])
    people, groups, unknown = [], [], []     # pojmenovani lide a skupiny obliceju, ktere jeste nikdo nepojmenoval
    for p in T["person"].values():
        a, b = sure.get(p["id"], set()), maybe.get(p["id"], set())
        if p.get("name") and (a or b):
            people.append({"id": p["id"], "name": p["name"], "ids": sorted(a, key=order.get), "ask": len(b - a),
                           "rv": p.get("rv"), "b": born.get(p["id"])})
        elif a or b:
            (unknown if people_hidden.is_hidden(away, faces_of.get(p["id"])) else groups).append({"id": p["id"], "ids": sorted(a | b, key=order.get), "rv": p.get("rv")})
    people.sort(key=lambda p: -len(p["ids"]))
    for found in (groups, unknown):
        found.sort(key=lambda p: (-len(p["ids"]), p["id"]))
    owners = {i["u"] for i in items}
    users = [{"id": u["id"], "name": u.get("name"), "me": u["id"] == me, "has": u["id"] in owners}
             for u in T["user"].values()]
    cameras = [{"id": k, "name": camera_name(v)} for k, v in T["camera"].items()]
    tags = [{"id": k, "name": n} for k, n in enumerate(tag_list)]
    return {"built": cat.built, "items": items, "albums": albums, "deleted_albums": deleted_albums,
            "people": people, "groups": groups, "unknown": unknown, "rejected": len(rejected), "users": users,
            "places": places, "cameras": cameras, "tags": tags,
            "me": me, "trash": len(trash_rows(cat, me))}


def tag_name(t):
    name = t.get("name") or str(t["id"])
    return TAG_CS.get(name.lower(), name)


def camera_name(v):
    return v.get("display_name") or v.get("model") or "Neznámý fotoaparát"


# ------- vylety -------
HOME_KM = 30        # co je dal od domova, je vylet
TRIP_MIN = 12       # min fotek, aby to stalo za zminku


@cached_view
def view_trips(cat, user=None):
    """Najde vylety: souvisle dny, kdy se fotilo daleko od obvykleho mista toho roku.

    S uzivatelem jen z jeho fotek: kdyz je jeden doma a druhy na ceste, spolecne se vylet nepozna."""
    lib = view_library()
    days = {}
    for it in lib["items"]:
        if it["s"] is not None and (user is None or it["u"] == user):
            days.setdefault(it["s"] // 86400, []).append(it)
    cells = {}
    for d, its in days.items():
        year = time.gmtime(d * 86400).tm_year
        for cell in {(round(i["la"] * 5), round(i["lo"] * 5)) for i in its if "la" in i}:
            cells.setdefault(year, collections.Counter())[cell] += 1
    if not cells:
        return {"items": []}
    total = sum(cells.values(), collections.Counter())
    home = {}
    for year, n in cells.items():       # rok s par dny fotek o domove nic nerika
        best = max((n if sum(n.values()) >= 20 else total).items(), key=lambda kv: (kv[1], kv[0]))[0]
        home[year] = (best[0] / 5, best[1] / 5)

    trips, cur = [], None
    for d in sorted(days):
        located = [i for i in days[d] if "la" in i]
        if not located:
            continue
        base = home[time.gmtime(d * 86400).tm_year]
        away = [i for i in located if distance_km((i["la"], i["lo"]), base) > HOME_KM]
        if 2 * len(away) < len(located) or not away:
            cur = None
            continue
        if cur is None or d - cur["b"] > 2:
            cur = {"a": d, "b": d, "away": []}
            trips.append(cur)
        cur["b"] = d
        cur["away"] += away
    out = []
    for t in trips:
        ids_away = {i["id"] for i in t["away"]}
        owners = {i["u"] for i in t["away"]}
        # fotky bez GPS ze stejnych dnu a od stejneho cloveka k vyletu nejspis patri
        its = [i for d in range(t["b"], t["a"] - 1, -1) for i in days.get(d, ())
               if i["id"] in ids_away or ("la" not in i and i["u"] in owners)]
        if len(its) < TRIP_MIN:
            continue
        names = collections.Counter(i["p"] for i in t["away"] if "p" in i).most_common()
        top = lib["places"][names[0][0]] if names else None
        photos = [i for i in its if not i.get("v")] or its
        cover = next((i for i in photos if i.get("fav")), photos[len(photos) // 2])
        out.append({"id": t["a"], "a": t["a"] * 86400, "b": t["b"] * 86400, "place": top["n"] if top else None,
                    "country": top["c"] if top else None, "cover": cover["id"], "ids": [i["id"] for i in its]})
    out.sort(key=lambda t: t["a"], reverse=True)
    return {"items": out}


# Vylety se pokazde pocitaji znovu a zarizeni o nich nevi. V covers.json je proto seznam voleb, kazda s cisly fotek,
# podle kterych se vylet pozna: {"photo": 112, "ids": [112], "at": ms} nebo {"name": "Rovinj", "ids": [az 20 fotek], "at": ms}.
# Pro fotku i pro nazev plati nejnovejsi volba, ktera ma s vyletem aspon jednu spolecnou fotku; prazdny nazev = zase sam.
# Volba tak prezije posun vyletu a dva seznamy (treba z telefonu) jde spojit pouhym slozenim dohromady.
TRIP_MARKS = 20
MOST_TRIP_CHOICES = 2000


def _choice_order(r):
    """Kdyz maji dve volby stejny cas, musi telefon i Studio vybrat stejnou."""
    return r["at"], r.get("photo", 0), r.get("name", "")


def trip_choices():
    """Volby od nejstarsi po nejnovejsi."""
    try:
        with open(COVERS_FILE, encoding="utf-8") as f:
            # driv tu byla jen cisla vybranych fotek
            rows = [{"photo": r, "ids": [r], "at": 0} if type(r) is int else r for r in json.load(f)["trips"]]
        for r in rows:
            if not (type(r["at"]) is int and all(type(i) is int for i in r["ids"]) and
                    (type(r["photo"]) is int if "photo" in r else isinstance(r["name"], str))):
                raise ValueError
        return sorted(rows, key=_choice_order)
    except FileNotFoundError:
        return []
    except (ValueError, KeyError, TypeError) as e:      # poskozeny soubor neprepsat
        raise OpError("Soubor covers.json je poškozený, výlety nejde upravit") from e


def trips_shown(user=None):
    """Vylety s fotkami a nazvy, ktere si clovek vybral."""
    items = view_trips(user)["items"] if user else view_trips()["items"]
    try:
        rows = trip_choices()
    except OpError as e:
        print("Trips:", e)
        rows = []
    out = []
    for t in items:
        t = dict(t)
        ids = set(t["ids"]) if rows else set()
        for r in rows:
            if not ids.isdisjoint(r["ids"]):
                if "photo" not in r:
                    t["name"] = r["name"]
                elif r["photo"] in ids:
                    t["cover"] = r["photo"]
        out.append(t)
    return {"items": out}


def set_trip(p, key):
    """Ulozi fotku (photo) nebo nazev (name) vyletu."""
    trip, user = _id(p, "trip"), p.get("user")
    with LOCK:
        items = trips_shown(_id(p, "user") if user else None)["items"] if CAT else []
        ids = next((t["ids"] for t in items if t["id"] == trip), [])
        if key == "photo":
            value = _id(p, "id")
            marks = [value]
            if value not in ids:
                raise OpError("Tahle fotka už ve výletu není")
        else:
            value = str(p.get("name") or "").strip()[:100]
            marks = ids[::-(-len(ids) // TRIP_MARKS) or 1]
            if not ids:
                raise OpError("Tenhle výlet už tu není, načti stránku znovu")
        rows = trip_choices()
        at = max([int(time.time() * 1000)] + [r["at"] + 1 for r in rows])
        known = set(ids)
        rows = [r for r in rows if key not in r or known.isdisjoint(r["ids"])]
        write_atomic(COVERS_FILE, json.dumps({"trips": rows + [{key: value, "ids": marks, "at": at}]}, ensure_ascii=False))


def replace_in_trips(old, new):
    """Fotku nahradila jina (viz file_fix.py); volby vyletu plati dal pro ni."""
    with LOCK:
        rows = trip_choices()
        out = [dict(r, ids=[new if i == old else i for i in r["ids"]], **({"photo": new} if r.get("photo") == old else {})) for r in rows]
        if out != rows:
            write_atomic(COVERS_FILE, json.dumps({"trips": out}, ensure_ascii=False))


def _phone_choice(r):
    """Volba, jakou smi poslat telefon, nebo None. Nic jineho se do souboru nedostane."""
    number = lambda v: type(v) is int and 0 < v < 1 << 53
    if not isinstance(r, dict) or not number(r.get("at")) or not isinstance(r.get("ids"), list):
        return None
    if not 1 <= len(r["ids"]) <= TRIP_MARKS or not all(number(i) for i in r["ids"]):
        return None
    if number(r.get("photo")) and "name" not in r:
        return {"photo": r["photo"], "ids": r["ids"], "at": r["at"]}
    name = r.get("name")
    if "photo" in r or not isinstance(name, str) or len(name) > 100 or any(ord(c) < 32 or 0xD800 <= ord(c) < 0xE000 for c in name):
        return None
    return {"name": name, "ids": r["ids"], "at": r["at"]}


def share_trips(rows):
    """Slozi volby z telefonu s temi zdejsimi a vrati vsechny. Prepsat jde jen nazev a fotku vyletu, a to jen novejsi volbou."""
    with LOCK:
        mine = trip_choices()
        known = {json.dumps(r, sort_keys=True) for r in mine}
        new = [r for r in map(_phone_choice, rows) if r and json.dumps(r, sort_keys=True) not in known]
        if new:
            out = []
            for r in sorted(mine + new, key=_choice_order, reverse=True):     # od nejnovejsi; co je cele prekryte, uz nic nerika
                key, ids = "photo" if "photo" in r else "name", set(r["ids"])
                if not any(key in n and ids <= set(n["ids"]) for n in out):
                    out.append(r)
            out = out[:MOST_TRIP_CHOICES][::-1]
            if out != mine:
                write_atomic(COVERS_FILE, json.dumps({"trips": out}, ensure_ascii=False))
            mine = out
        return mine


# ------- lide -------
# Zarizeni sklada podobne obliceje do "face", ty prirazuje osobam ("person"). Stav face: 0 = jen odhad
# zarizeni, 1 = potvrzeno clovekem, 100 = odmitnuto. Osoba beze jmena je skupina, kterou nikdo nepojmenoval.
FACE_GUESS, FACE_CONFIRMED, FACE_REJECTED = 0, 1, 100


def face_links(cat):
    """Vyda (radek facecontent, id osoby nebo None, je_potvrzeno)."""
    faces = cat.tables["face"]
    for r in cat.tables["facecontent"].values():
        f = faces.get(r.get("face_id"))
        if f is None:
            yield r, r.get("person_id") or None, True
        else:
            known = f.get("status") in (FACE_GUESS, FACE_CONFIRMED)
            yield r, (f.get("person_id") or None) if known else None, f.get("status") == FACE_CONFIRMED


def one_per_face(rows):
    """Kazdy oblicej s jednou ukazkovou fotkou, od nejcastejsich."""
    found = {}
    for r in rows:
        if r.get("face_id"):
            found.setdefault(r["face_id"], []).append(r)
    out = [dict(face_box(max(rs, key=face_area)), f=fid, n=len({r["content_id"] for r in rs}), y=years(rs)) for fid, rs in found.items()]
    out.sort(key=lambda f: (-f["n"], f["f"]))
    return out


def years(rows):
    """Prvni a posledni rok, ze ktereho fotky obliceje jsou, nebo None."""
    found = {time.gmtime(t).tm_year for t in (shot_time(CAT.tables["content"].get(r["content_id"]) or {}) for r in rows) if t is not None}
    return [min(found), max(found)] if found else None


def guessed_faces(pid):
    """Nepotvrzene obliceje osoby nebo skupiny."""
    with LOCK:
        live = {i["id"] for i in view_library()["items"]}
        away = people_hidden.shown(sys.modules[__name__])
        return one_per_face(r for r, p, ok in face_links(CAT) if p == pid and not ok and r.get("content_id") in live
                            and (r.get("face_id"), pid) not in away)


def rejected_faces():
    """Obliceje, o kterych nekdo rekl, ze k osobe nepatri; naposledy zamitnute prvni."""
    with LOCK:
        live, faces = {i["id"] for i in view_library()["items"]}, CAT.tables["face"]
        away = {f: at for (f, pid), at in people_hidden.shown(sys.modules[__name__]).items()        # zarizeni o nich nevi
                if pid and faces.get(f, {}).get("person_id") == pid and faces[f].get("status") == FACE_GUESS}
        out = one_per_face(r for r in CAT.tables["facecontent"].values() if r.get("content_id") in live
                           and (r.get("face_id") in away or faces.get(r.get("face_id"), {}).get("status") == FACE_REJECTED))
        out.sort(key=lambda f: -(away.get(f["f"]) or faces[f["f"]].get("rej") or 0))
        return out


def person_photos(mine):
    """Fotky (bez videi) vhodne jako fotka osoby: nejdriv ty, kde je sama, pak podle velikosti obliceje.

    Zarizeni dostane jen cislo fotky, ne oblicej, takze fotka s vic lidmi je az nahradni moznost.
    mine(radek facecontent, id osoby, je_potvrzeno) vybira obliceje te osoby."""
    with LOCK:
        live = {i["id"] for i in view_library()["items"] if not i.get("v")}
        crowd, best = collections.Counter(), {}
        for r, pid, ok in face_links(CAT):
            cid = r.get("content_id")
            if cid in live:
                crowd[cid] += 1
                if mine(r, pid, ok) and (cid not in best or face_area(r) > face_area(best[cid])):
                    best[cid] = r
        return [face_box(r) for r in sorted(best.values(), key=lambda r: (crowd[r["content_id"]] > 1, -face_area(r)))]


def face_area(r):
    return (r.get("width") or 0) * (r.get("height") or 0)


def face_box(r):
    # poloha obliceje v desetitisicinach sirky a vysky fotky
    return {"cid": r["content_id"], "box": [r.get(k) or 0 for k in ("posx", "posy", "width", "height")]}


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


# ------- uklid -------
# Shodne soubory pozna uz katalog (checksum = SHA-1 originalu). Podobne a rozmazane fotky pozna az obrazek:
# nahledy projde prohlizec (Python sam JPEG dekodovat neumi) a posle sem otisk kazde fotky:
#   [128bitovy dHash hex, prumerna barva rrggbb, pomer stran, kontrast, ostrost]
LOOK_BITS = 128
COPY_BITS, SERIES_BITS = 8, 26      # kolik bitu se smi lisit u temer stejnych fotek a u serie
FAR_BITS, FAR_CONTRAST = 4, 18      # prisneji pro fotky z ruzne doby; jednobarevne plochy si jsou podobne vsechny
NAME_CONTRAST = 8                   # pri stejnem nazvu staci mensi kontrast (tmave fotky z koncertu)
SERIES_GAP = 10                     # sekund mezi snimky jedne serie
TWIN_LENGTH = 0.3                   # o kolik sekund se smi lisit delka videa a jeho kopie
BLUR_LIMIT = 0.2                    # ostrost, pod kterou se fotka nabidne jako rozmazana
CLEANUP = {"key": None, "data": None, "faces": {}}
CLEANUP_LOCK = threading.Lock()
LOOKS_REV = 0
_looks_timer = None
_SHOT_NAME = re.compile(r"screen[ _-]?(shot|record|cap)|snimek[ _-]obrazovky|snímek[ _-]obrazovky|záznam[ _-]obrazovky", re.I)


def looks_file():
    return os.path.join(CACHE_DIR, "looks.json")


def faces_file():
    return os.path.join(CACHE_DIR, "faces.json")


def no_looks_file():
    return os.path.join(CACHE_DIR, "no_looks.json")


def load_looks():
    try:
        with open(looks_file(), encoding="utf-8") as f:
            LOOKS.update((int(k), v) for k, v in json.load(f).items())
    except FileNotFoundError:
        pass
    except Exception as e:
        print("Could not load looks.json, photos will be compared again:", e)
    try:
        with open(faces_file(), encoding="utf-8") as f:
            FACES.update((int(k), v) for k, v in json.load(f).items())
    except FileNotFoundError:
        pass
    except Exception as e:
        print("Could not load faces.json, faces will be judged again:", e)
    try:
        with open(no_looks_file(), encoding="utf-8") as f:
            NO_LOOKS.update((int(k), v) for k, v in json.load(f).items())
    except FileNotFoundError:
        pass
    except Exception as e:
        print("Could not load no_looks.json, those photos will be tried again:", e)


def save_looks():
    with LOCK:
        text, faces, bad = (json.dumps(d, separators=(",", ":")) for d in (LOOKS, FACES, NO_LOOKS))
    write_atomic(looks_file(), text)
    write_atomic(no_looks_file(), bad)
    write_atomic(faces_file(), faces)


def add_looks(rows):
    """Ulozi otisky spocitane v prohlizeci."""
    good = {}
    for k, v in rows.items():
        if not (isinstance(v, list) and len(v) == 5 and re.fullmatch(r"[0-9a-f]{32}", str(v[0])) and
                re.fullmatch(r"[0-9a-f]{6}", str(v[1])) and all(type(x) in (int, float) and x >= 0 for x in v[2:])):
            raise OpError("Neplatný otisk fotky")
        good[int(k)] = v
    _keep(LOOKS, good)


def add_faces(rows):
    """Ulozi obliceje posouzene v prohlizeci: [stred x, stred y, velikost, ostrost, zavrene oci] v podilech fotky.
    Oci -1 = oblicej zna jen zarizeni, model v nem oci nenasel (z profilu, moc rozmazany)."""
    good = {}
    for k, v in rows.items():
        if not (isinstance(v, list) and all(isinstance(f, list) and len(f) == 5 and
                all(type(x) in (int, float) and math.isfinite(x) for x in f) and f[2] > 0 for f in v)):
            raise OpError("Neplatný popis obličejů")
        good[int(k)] = v
    _keep(FACES, good)


def no_looks(do, ids, why=None):
    """Fotky, ktere porovnat nejde: bad = zapsat s duvodem (none = zarizeni nema nahled, broken = nahled nejde precist),
    again = zkusit znovu, skip = uz je neukazovat."""
    ids = [int(i) for i in ids]
    if do not in ("bad", "again", "skip") or do == "bad" and why not in ("none", "broken"):
        raise OpError("Neznámá operace")
    if do == "again":
        with LOCK:
            for i in ids:
                NO_LOOKS.pop(i, None)
        return _keep(NO_LOOKS, {})
    if do == "skip":
        return _keep(NO_LOOKS, {i: [NO_LOOKS[i][0], 1] for i in ids if i in NO_LOOKS})
    with LOCK:      # k prave nahrane fotce zarizeni nahled teprve dela, ta se zkusi zase priste
        rows, now = CAT.tables["content"] if CAT else {}, time.time()
        good = {i: [why, 0] for i in ids if i in rows and now - (rows[i].get("stored_at") or 0) > 86400}
    studio_log.note("cleanup", "{} photos cannot be compared ({}): {}".format(len(good), why, sorted(good)[:20]))
    _keep(NO_LOOKS, good)


def _keep(store, good):
    global LOOKS_REV, _looks_timer
    with LOCK:
        store.update((k, v) for k, v in good.items() if CAT and k in CAT.tables["content"])
        if store is LOOKS:
            for k in good:
                NO_LOOKS.pop(k, None)
        LOOKS_REV += 1
        if _looks_timer:
            _looks_timer.cancel()
        _looks_timer = threading.Timer(5, save_looks)
        _looks_timer.daemon = True
        _looks_timer.start()


def own_items(cat):
    """Platne polozky, ktere smi uzivatel smazat (cizi fotky zarizeni smazat nedovoli)."""
    me = my_user_id(cat)
    return [c for c in cat.tables["content"].values()
            if c.get("type") and not c.get("deleted_at") and (me is None or c.get("user_id") == me)]


def twin_videos(rows):
    """Dvojice videi, ktere mohou byt totez: stejne dlouha a stejneho tvaru. Jestli opravdu jsou, rekne az nahled."""
    def shape(c):       # otocene video ma v katalogu nekdy strany prohozene
        a, b = sorted((c.get("width") or 0, c.get("height") or 0))
        return b / a if a else 0
    rows = sorted((c["duration"], c["id"], shape(c)) for c in rows if c["type"] == 2 and (c.get("duration") or 0) > 0)
    out = []
    for n, (length, i, ratio) in enumerate(rows):
        for longer, j, other in rows[n + 1:]:
            if longer - length > TWIN_LENGTH:
                break
            if not ratio or not other or abs(ratio - other) <= 0.03 * ratio:
                out.append((i, j))
    return out


def same_file(a, b):
    """Shodny soubor. Kontrolni soucet videa je nekdy jen z nazvu a velikosti, rozhodne tedy i ta dvojice sama."""
    def sign(c):
        return c.get("filename"), c.get("filesize")
    return bool(a.get("checksum") and a.get("checksum") == b.get("checksum") or all(sign(a)) and sign(a) == sign(b))


def looks_todo():
    """Fotky a videa bez otisku. Napred videa, ktera mohou byt dvakrat (je jich malo), pak fotky, co vznikly par sekund
    po sobe: u nich je podobnost nejpravdepodobnejsi."""
    with LOCK:
        own = own_items(CAT)
        row = {c["id"]: c for c in own}
        twins = {i for pair in twin_videos(own) if not same_file(*map(row.get, pair)) for i in pair}
        videos = sorted((i for i in twins if i not in LOOKS and i not in NO_LOOKS), reverse=True)
        rows = sorted(((shot_time(c) or 0, c["id"]) for c in own if c["type"] == 1), reverse=True)
        near = {i for (a, i), (b, j) in zip(rows, rows[1:]) if a and a - b <= SERIES_GAP}
        near |= {j for (a, i), (b, j) in zip(rows, rows[1:]) if a and a - b <= SERIES_GAP}
        todo = [i for _, i in rows if i not in LOOKS and i not in NO_LOOKS]
    return videos + sorted(todo, key=lambda i: i not in near)


class _Look:
    __slots__ = ("id", "s", "bits", "rgb", "ratio", "contrast")

    def __init__(self, cid, s, look):
        self.id, self.s, self.bits = cid, s, int(look[0], 16)
        self.rgb = tuple(int(look[1][k:k + 2], 16) for k in (0, 2, 4))
        self.ratio, self.contrast = look[2], look[3]

    def differs(self, o, tint):
        """Pocet odlisnych bitu; LOOK_BITS, kdyz nesedi tvar nebo barva."""
        if abs(self.ratio - o.ratio) > 0.03 * self.ratio or max(abs(a - b) for a, b in zip(self.rgb, o.rgb)) > tint:
            return LOOK_BITS
        return bin(self.bits ^ o.bits).count("1")


def similar_groups(looks, bits, tint):
    """Skupiny fotek z jedne chvile, ktere se podobaji prvni z nich (ne jedna druhe, jinak by se serie retezily)."""
    open_, groups = [], []
    for k in sorted((k for k in looks if k.s is not None), key=lambda k: (k.s, k.id)):
        open_ = [g for g in open_ if k.s - g[-1].s <= SERIES_GAP]
        best = min(open_, key=lambda g: g[0].differs(k, tint), default=None)
        if best and best[0].differs(k, tint) <= bits:
            best.append(k)
        else:
            open_.append([k])
            groups.append(open_[-1])
    return groups


def join_far_copies(looks, groups, names):
    """Spoji temer stejne fotky z ruzne doby (preposlane a zmensene kopie s jinym nebo zadnym datem).
    names = {id: nazev bez pripony}"""
    of = {k.id: g for g in groups for k in g}
    for k in looks:
        of.setdefault(k.id, [k])
    bands = {}
    for k in looks:
        if NAME_CONTRAST <= k.contrast < FAR_CONTRAST and names.get(k.id):
            bands.setdefault(names[k.id], []).append(k)
        if k.contrast >= FAR_CONTRAST:
            # pri nejvys 4 odlisnych bitech z 8 dilu aspon 4 sedi presne, staci tedy hledat podle dilu
            for n in range(LOOK_BITS // 16):
                bands.setdefault((n, k.bits >> 16 * n & 0xffff), []).append(k)
    for near in bands.values():
        if len(near) > 300:     # prilis bezny vzor (obloha, papir), nic nerika
            continue
        for n, a in enumerate(near):
            for b in near[n + 1:]:
                if of[a.id] is not of[b.id] and a.differs(b, 16) <= FAR_BITS:
                    g, h = sorted((of[a.id], of[b.id]), key=len, reverse=True)
                    g.extend(h)
                    of.update((k.id, g) for k in h)
    return list({id(g): g for g in of.values()}.values())


def same_clip(x, y, a, b):
    """Jsou dve stejne dlouha videa kopie jednoho? x, y = radky katalogu, a, b = jejich _Look (nebo None).
    Videa natocena ve stejnou chvili se smi lisit vic, jinak plati totez co pro fotky z ruzne doby."""
    if not a or not b:
        return False
    if a.s is not None and b.s is not None and abs(a.s - b.s) <= min(SERIES_GAP, min(x["duration"], y["duration"]) / 2):
        return a.differs(b, 16) <= COPY_BITS
    named = stem(x) != "" and stem(x) == stem(y)
    return min(a.contrast, b.contrast) >= (NAME_CONTRAST if named else FAR_CONTRAST) and a.differs(b, 16) <= FAR_BITS


# Jista zmensena kopie: tentyz obrazek beze zmeny barev i orezu, nejvys polovina bodu a mensi soubor. Pri stejnem nazvu
# staci jakekoli mensi rozliseni; samotny nazev nic nedokazuje, fotaky cisla opakuji (P1010002 z ruznych let). Ve skutecne
# knihovne se ruzne fotky se stejnym nazvem lisi aspon o 40 bitu, zmenseniny nejvys o 4. Zmereno i na 150 verejnych fotkach: zmenseni a silna komprese posune prumernou barvu do 2,2 a kontrast do 2 %, orez o 4 % aspon 5 bitu.
COPY_TINT, COPY_CONTRAST = 4, 0.03
_REPAIRED = re.compile(r"_(opraveno|restored)\b", re.I)     # zvetsena oprava (photo_repair) neni lepsi nez jeji predloha


def stem(c):
    """Nazev bez pripony; zmensenina z HEIC byva JPG."""
    return os.path.splitext(unicodedata.normalize("NFC", c.get("filename") or ""))[0].strip().lower()


def is_reduced(big, small, a, b):
    """big, small = radky katalogu, a, b = jejich _Look."""
    w, h, x, y = (c.get(k) or 0 for c in (big, small) for k in ("width", "height"))
    if not (w and h and x and y) or x >= w or y >= h:
        return False
    named = stem(big) != "" and stem(big) == stem(small)
    if not named and (x * y * 2 > w * h or not (small.get("filesize") or 0) < (big.get("filesize") or 0)):
        return False
    if min(abs(x - y * w / h), abs(y - x * h / w)) > 1.5 or _REPAIRED.search(big.get("filename") or ""):
        return False
    return min(a.contrast, b.contrast) >= (NAME_CONTRAST if named else FAR_CONTRAST) and \
        abs(a.contrast - b.contrast) <= COPY_CONTRAST * a.contrast and a.differs(b, COPY_TINT) <= FAR_BITS


# ------- nejlepsi ze serie -------
# Oci a ostrost obliceju posoudi v prohlizeci model MediaPipe Face Landmarker. Hodnoti se jen rozdily mezi snimky
# jedne serie: kdo ma oci privrene vsude (smich, bryle, spici dite), nikde se neoznaci.
EYES_SHUT, EYES_GAP = 0.4, 0.2      # od kolika jsou oci zavrene a o kolik musi byt jinde otevrenejsi
FACE_BLUR = 0.35                    # oblicej je rozmazany, kdyz ma min nez tolik ostrosti tehoz obliceje jinde
FACE_MINOR = 0.4                    # mensi obliceje (vuci nejvetsimu ve skupine) jsou lide v pozadi
# Verze 0.10.14 schvalne: novejsi posilaji Googlu statistiky o pouziti.
MODEL_DIR = os.path.join(CACHE_DIR, "mediapipe")
MODEL_PACK = ("https://registry.npmjs.org/@mediapipe/tasks-vision/-/tasks-vision-0.10.14.tgz",
              "3122ba7a70d414ffbb3a1bd194c370594a1bf1c90e467c375a5b8bd25be2c004")
MODEL_TASK = ("https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task",
              "64184e229b263107bc2b804c6625db1341ff2bb731874b0bcc2fe6544e0bc9ff")
MODEL_FILES = {"vision_bundle.mjs": "text/javascript", "vision_wasm_internal.js": "text/javascript",
               "vision_wasm_internal.wasm": "application/wasm", "face_landmarker.task": "application/octet-stream"}
MODEL_LOCK = threading.Lock()


def fetch_checked(url, sha256):
    try:
        with urllib.request.urlopen(url, timeout=60) as r:
            raw = r.read()
    except OSError as e:
        raise OpError("Model pro obličeje se nepodařilo stáhnout. Zkontroluj připojení k internetu.") from e
    if hashlib.sha256(raw).hexdigest() != sha256:
        raise OpError("Stažený model pro obličeje je poškozený, zkus to znovu.")
    return raw


def get_face_model():
    """Jednou stahne model (10 MB) do cache. Fotky nikam neposila, model bezi v prohlizeci."""
    with MODEL_LOCK:
        if all(os.path.exists(os.path.join(MODEL_DIR, n)) for n in MODEL_FILES):
            return
        files = {"face_landmarker.task": fetch_checked(*MODEL_TASK)}
        with tarfile.open(fileobj=io.BytesIO(fetch_checked(*MODEL_PACK)), mode="r:gz") as tar:
            for m in tar:
                name = m.name.rsplit("/", 1)[-1]
                if m.isfile() and name in MODEL_FILES:
                    files[name] = tar.extractfile(m).read()
        os.makedirs(MODEL_DIR, exist_ok=True)
        for name, raw in files.items():
            tmp = os.path.join(MODEL_DIR, name + ".tmp")
            with open(tmp, "wb") as f:
                f.write(raw)
            os.replace(tmp, os.path.join(MODEL_DIR, name))


def face_apart(a, b, ratio):
    """Vzdalenost dvou obliceju v nasobcich jejich velikosti."""
    return math.hypot((a[0] - b[0]) * math.sqrt(ratio), (a[1] - b[1]) / math.sqrt(ratio)) / max(a[2], b[2])


def face_boxes(ids, boxes):
    """Kde na fotkach skupiny hledat obliceje. Zarizeni nektere prehledne, zkusi se proto i mista z ostatnich snimku."""
    def hits(a, b):     # 5. udaj = jen odhad mista, oblicej tu byt nemusi
        return abs(a[0] + a[2] / 2 - b[0] - b[2] / 2) < max(a[2], b[2]) / 2 and \
               abs(a[1] + a[3] / 2 - b[1] - b[3] / 2) < max(a[3], b[3]) / 2
    if not any(boxes.get(i) for i in ids):
        return {}
    out = {}
    for i in ids:
        out[i] = list(boxes.get(i, ()))
        for j in ids:
            for x, y, w, h in boxes.get(j, ()) if j != i else ():
                if len(out[i]) < 30 and not any(hits((x, y, w, h), o) for o in out[i]):
                    out[i].append([x - w / 4, y - h / 4, w * 1.5, h * 1.5, 1])  # vetsi okoli, clovek se mohl pohnout
    return out


def judge_faces(ids, faces, ratio):
    """Porovna obliceje ve skupine. Vrati {id: (vady, jakost, [zavrene oci, rozmazane, chybejici])}."""
    top = max((f[2] for i in ids for f in faces[i]), default=0)
    main = {i: [f for f in faces[i] if f[2] >= FACE_MINOR * top] for i in ids}
    most = max(map(len, main.values()))
    out = {}
    for i in ids:
        shut = blur = 0
        good = []
        for f in main[i]:
            same = [f]
            for j in ids:
                near = min(main[j], key=lambda o: face_apart(f, o, ratio), default=None) if j != i else None
                if near and max(f[2], near[2]) < 2 * min(f[2], near[2]) and \
                        (len(main[i]) == len(main[j]) == 1 or face_apart(f, near, ratio) < 0.6):
                    same.append(near)
            sharp = f[3] / (max(o[3] for o in same) or 1)
            # koho jinde nenasel, u toho neni s cim porovnavat a rozhoduji oci samy
            eyes = [o[4] for o in same if o[4] >= 0]
            shut += f[4] >= EYES_SHUT and (len(eyes) == 1 or f[4] - min(eyes) >= EYES_GAP)
            blur += sharp < FACE_BLUR
            good.append(sharp - max(f[4], 0))
        gone = most - len(main[i])
        # chybejici oblicej vazi min, model ho mohl jen prehlednout
        out[i] = (shut + blur + gone / 2, sum(good) / len(good) if good else 0, [shut, blur, gone])
    return out


def faces_todo():
    """Fotky ze skupin, kde jeste nejsou posouzene obliceje, a mista, kde je hledat."""
    view_cleanup()
    with CLEANUP_LOCK:
        todo = CLEANUP["faces"]
    return [[i, b] for i, b in todo.items() if i not in FACES]


def is_screenshot(c):
    name = unicodedata.normalize("NFC", c.get("filename") or "")
    if _SHOT_NAME.search(name):
        return True
    w, h = c.get("width") or 0, c.get("height") or 0
    # iPhone: IMG_1234.PNG na vysku displeje, bez fotoaparatu
    return name.lower().endswith(".png") and not c.get("camera_id") and w > 0 and h / w > 1.7


def view_cleanup():
    """Navrhy k uklidu. Pocita se mimo LOCK, u velke knihovny to trva par sekund."""
    with CLEANUP_LOCK:
        with LOCK:
            try:
                fine = dict(photo_dates.state()["ok"])      # podezrela data, ktera clovek potvrdil jako spravna
            except photo_dates.DateError:
                fine = {}
            videos = motion_store.store(sys.modules[__name__])
            key = (REV, LOOKS_REV, len(fine), videos.rev)
            if CLEANUP["key"] == key:
                return CLEANUP["data"]
            own = {c["id"]: dict(c) for c in own_items(CAT)}
            looks = {i: LOOKS[i] for i in own if i in LOOKS}
            bad = {i: v for i, v in NO_LOOKS.items() if i in own and i not in looks}
            lib = view_library()
            faces, boxes = dict(FACES), {}
            for r in CAT.tables["facecontent"].values():
                if r.get("content_id") in looks and r.get("width") and r.get("height"):
                    boxes.setdefault(r["content_id"], []).append([v / 10000 for v in face_box(r)["box"]])
            people = {}
            for r, pid, sure in face_links(CAT):
                if pid and sure:
                    people.setdefault(r.get("content_id"), set()).add(pid)
            cams = {k: camera_name(v) for k, v in CAT.tables["camera"].items() if v.get("display_name") or v.get("model")}
            moving = {i for i, c in own.items() if videos.known(c)}
        made_by = video_source.sources(own.values(), lambda c: cams.get(c.get("camera_id")), shot_time)
        CLEANUP["data"], CLEANUP["faces"] = build_cleanup(own, looks, lib, key, faces, boxes, fine, people, bad, moving)
        CLEANUP["data"]["from"] = made_by
        CLEANUP["key"] = key
        return CLEANUP["data"]


def build_cleanup(own, looks, lib, key, faces, boxes, fine, people, bad, moving=frozenset()):
    times = {i: shot_time(c) for i, c in own.items()}
    kept = {i["id"] for i in lib["items"] if i.get("fav")}.union(*(a["ids"] for a in lib["albums"]))
    photos = [_Look(i, times[i], v) for i, v in looks.items() if own[i]["type"] == 1]
    look_of, now = {k.id: k for k in photos}, time.time()

    def dated(i):
        """Ma fotka datum, kteremu se da verit?"""
        return fine.get(i, 0) == times[i] or photo_dates.suspect(sys.modules[__name__], own[i], now) in (None, "name")

    def size(i):
        return own[i].get("filesize") or 0

    look_at = {}

    def pixels(i):
        return (own[i].get("width") or 0) * (own[i].get("height") or 0)

    def reduced(ids):
        """{zmensenina: jeji nejvetsi predloha}; predloha sama zmenseninou neni, takze ve skupine zustane."""
        out, roots = {}, []
        for i in sorted((i for i in ids if i in look_of), key=lambda i: (-pixels(i), i)):
            big = next((j for j in roots if is_reduced(own[j], own[i], look_of[j], look_of[i])), None)
            if big:
                out[i] = big
            else:
                roots.append(i)
        return out

    def only_small(big, small):
        """Co by se smazanim zmenseniny ztratilo, protoze to jeji predloha nema."""
        a, b = own[big], own[small]
        lost = {"date": dated(small) and not dated(big),
                "place": bool(gps(b) or b.get("location_id")) and not (gps(a) or a.get("location_id")),
                "face": bool(people.get(small, set()) - people.get(big, set()))}
        return [k for k, v in lost.items() if v]

    def group(ids, copies=True):
        when = [times[i] for i in ids]
        same = len({own[i].get("checksum") or i for i in ids}) == 1
        # jista = shodny soubor nebo fotky z jedne chvile; jen ty jde vybrat hromadne
        sure = same or (None not in when and max(when) - min(when) <= SERIES_GAP)
        judged = {}
        if sure and not same:
            for i, b in face_boxes(ids, boxes).items():
                look_at.setdefault(i, b)
            if any(i in look_at for i in ids) and all(i in faces for i in ids):
                judged = judge_faces(ids, faces, looks[ids[0]][2] if ids[0] in looks else 1)
        # prvni je navrh, co nechat: v albu nebo oblibena, ne zmensenina, u kopii ta s videem (pohybliva fotka), vsichni ostri
        # a s otevrenyma ocima, pak vetsi a ostrejsi
        big, over = max(map(pixels, ids)), {} if same else reduced(ids)
        ids = sorted(ids, key=lambda i: (i not in kept, i in over or pixels(i) < big / 2, copies and i not in moving, judged[i][0] if judged else 0, -pixels(i),
                                         -judged[i][1] if judged else 0, -looks[i][4] if i in looks else 0, -size(i), i))
        out = {"ids": ids, "same": same, "sure": sure, "extra": [i for i in ids[1:] if i not in kept]}
        only = {i: lost for i, lost in ((i, only_small(b, i)) for i, b in over.items()) if lost}
        if ids[0] not in moving:        # video by s fotkou zmizelo, o tom rozhodne clovek
            for i in moving.intersection(out["extra"]):
                only.setdefault(i, []).append("motion")
        if only:
            out["only"] = only
        # zmensenina, ktera zustane, nesmi pripravit o misto svou predlohu
        stay = set(only).union(b for i, b in over.items() if i in kept or i in only)
        out["extra"] = [i for i in out["extra"] if i not in stay]
        if any(any(j[2]) for j in judged.values()):
            out["marks"] = {i: j[2] for i, j in judged.items() if any(j[2])}
        if not sure and ids[0] in look_of:
            # z ruzne doby se predvybiraji jen jiste zmensene kopie; kdyz ma dobre datum jen ta mensi, napred se prevezme
            better = [i for i, lost in only.items() if "date" in lost and over[i] == ids[0]]
            if better:
                out["date"] = max(better, key=lambda i: (pixels(i), i))
            out["small"] = {i: over[i] for i in out["extra"] if i in over}
        # podle ceho je navrh: posouzene obliceje, nebo zatim jen velikost a ostrost cele fotky
        if judged or any(i in look_at for i in ids):
            out["faces"] = bool(judged)
        return out

    def video_group(ids):
        """Kopie jednoho videa. Nechat se navrhuje nejlepsi obraz, pri stejnem rozliseni vetsi soubor."""
        best = max(map(pixels, ids))
        ids = sorted(ids, key=lambda i: (i not in kept, pixels(i) < best / 2, -pixels(i), -size(i), not dated(i), i))
        first, when = ids[0], [times[i] for i in ids]
        same = all(same_file(own[first], own[i]) for i in ids)
        # jista kopie zacina ve stejnou chvili; dve ruzna videa z jednoho mista se casem prekryvat nemohou
        sure = same or (None not in when and max(when) - min(when) <= min(SERIES_GAP, min(own[i].get("duration") or 0 for i in ids) / 2))
        only = {i: lost for i, lost in ((i, only_small(first, i)) for i in ids[1:]) if lost}
        out = {"ids": ids, "same": same, "sure": sure, "extra": [i for i in ids[1:] if i not in kept and i not in only]}
        if only:
            out["only"] = only
        if not sure:
            out["small"] = {}       # co z ruzne doby smazat, vybere u videi vzdycky clovek
        return out

    exact = {}
    for i, c in own.items():
        if c.get("checksum"):
            exact.setdefault(c["checksum"], []).append(i)
    exact = [ids for ids in exact.values() if len(ids) > 1]
    near = [[k.id for k in g] for g in join_far_copies(photos, similar_groups(photos, COPY_BITS, 16),
                                                     {k.id: stem(own[k.id]) for k in photos})]
    of = {i: g for g in near for i in g}
    for ids in exact:           # shodne soubory patri k sobe, i kdyz jeste nemaji otisk
        whole = list(dict.fromkeys(i for j in ids for i in of.get(j, [j])))
        of.update((i, whole) for i in whole)
    twins, clips = twin_videos(own.values()), {}
    for i, j in twins:
        for k in (i, j):
            if k in looks and k not in clips:
                clips[k] = _Look(k, times[k], looks[k])
        if of.get(i, i) is not of.get(j, j) and (same_file(own[i], own[j]) or same_clip(own[i], own[j], clips.get(i), clips.get(j))):
            whole = list(dict.fromkeys(of.get(i, [i]) + of.get(j, [j])))
            of.update((k, whole) for k in whole)
    watched = {i for i, j in twins if not same_file(own[i], own[j])}.union(j for i, j in twins if not same_file(own[i], own[j]))
    copies = [(video_group if own[g[0]]["type"] == 2 else group)(g) for g in {id(g): g for g in of.values()}.values() if len(g) > 1]
    inside = {i: n for n, g in enumerate(copies) for i in g["ids"]}
    series = [group([k.id for k in g], False) for g in similar_groups(photos, SERIES_BITS, 40) if len(g) > 1]
    # serie, ktera je cela mezi temer stejnymi, by se jen opakovala
    series = [g for g in series if len({inside.get(i, -i) for i in g["ids"]}) > 1]
    for part in (copies, series):
        part.sort(key=lambda g: (-sum(size(i) for i in g["ids"][1:]), g["ids"][0]))
    shots = sorted((i for i, c in own.items() if is_screenshot(c)), key=lambda i: (-(times[i] or 0), -i))
    skip = set(shots)
    blurry = sorted((i for i, v in looks.items() if v[4] < BLUR_LIMIT and i not in skip and own[i]["type"] == 1),
                    key=lambda i: (looks[i][4], i))
    videos = sorted((i for i, c in own.items() if c["type"] == 2), key=lambda i: (-size(i), i))
    broken = sorted((i for i, v in bad.items() if not v[1]), key=lambda i: (-(times[i] or 0), -i))
    used = {i for g in copies + series for i in g["ids"]}.union(shots, blurry, videos, broken)
    return {"rev": key[0], "copies": copies, "series": series, "blurry": blurry, "shots": shots, "videos": videos,
            "lean": [i for i in videos if video_compress.is_lean(dict(own[i], filesize=size(i)))],
            "bad": broken, "why": {i: bad[i][0] for i in broken},
            "info": {i: [size(i), own[i].get("width") or 0, own[i].get("height") or 0] for i in used},
            "seen": len(photos) + sum(i in looks for i in watched),
            "photos": sum(i not in bad and (c["type"] == 1 or i in watched) for i, c in own.items()),
            "faces": [sum(i in faces for i in look_at), len(look_at)]}, look_at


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
    known, place_of = view_places()
    near = [words(p["n"] + " " + p["c"]) for p in known]
    cams = {k: words(v.get("display_name") or v.get("model") or "") for k, v in T["camera"].items()}
    tags = {k: words((v.get("name") or "") + " " + tag_name(v)) for k, v in T["tag"].items()}
    extra = {}
    for r in T["tagcontent"].values():
        extra.setdefault(r.get("content_id"), set()).add(tags.get(r.get("tag_id"), ""))
    for p in view_library()["people"]:
        for cid in p["ids"]:
            extra.setdefault(cid, set()).add(words(p["name"]))
    index = []
    for it in view_library()["items"]:
        c = T["content"][it["id"]]
        bits = [words(c.get("filename") or ""), places.get(c.get("location_id"), ""),
                cams.get(c.get("camera_id"), "")]
        if it["id"] in place_of:
            bits.append(near[place_of[it["id"]]])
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


def ai_items():
    """Co ma prohledavat mistni AI: ([(id, je_video, verze obrazku)], [vsechna id i z kose])."""
    if CAT is None:
        raise OpError("Katalog ještě není stažený")
    with LOCK:
        content = CAT.tables["content"]
        return ([(i["id"], i.get("v", 0), "{}:{}".format(str(content[i["id"]].get("checksum"))[:12], i.get("r", 0)))
                 for i in view_library()["items"]], list(content))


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
        if not place and cid in view_places()[1]:
            p = view_places()[0][view_places()[1][cid]]
            place = ["poblíž: " + p["n"], p["c"]]
        cam = T["camera"].get(c.get("camera_id"), {})
        faces = [dict(face_box(r), f=r.get("face_id"), pid=pid, ok=ok, name=T["person"].get(pid, {}).get("name") or None)
                 for r, pid, ok in face_links(CAT) if r.get("content_id") == cid]
        faces.sort(key=lambda f: (f["name"] is None, f["box"][0]))
        surely = {f["pid"] for f in faces if f["ok"]}
        marks = [{"pid": pid, "name": T["person"][pid]["name"]} for pid, i in people_marks.shown(sys.modules[__name__])
                 if i == cid and pid not in surely and T["person"].get(pid, {}).get("name")]
        return {
            "id": cid, "name": c.get("filename"), "size": c.get("filesize"), "w": c.get("width"), "h": c.get("height"),
            "s": shot_time(c), "guessed": (c.get("taken_at") or 0) <= 86400, "stored": c.get("stored_at"),
            "place": ", ".join(place), "lat": c.get("geo_lat"), "lon": c.get("geo_lon"),
            "camera": cam.get("display_name") or cam.get("model"),
            "aperture": c.get("aperture"), "exposure": c.get("exposure_time"),
            "focal": c.get("focal_length"), "iso": c.get("iso"),
            "owner": T["user"].get(c.get("user_id"), {}).get("name"),
            "albums": [{"id": a["id"], "name": a["name"]} for a in view_library()["albums"] if cid in a["ids"]],
            "tags": sorted({tag_name(T["tag"][r["tag_id"]]) for r in T["tagcontent"].values()
                            if r.get("content_id") == cid and r.get("tag_id") in T["tag"]}),
            "faces": faces, "marks": sorted(marks, key=lambda m: m["name"].lower()),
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
        raise OpError("Zadej název")
    return name


def _person_name(p):
    """Pojmenuje obliceje. Kdyz uz clovek toho jmena existuje, prida je k nemu."""
    name, accept, reject = _name(p), _ids(p, "accept"), p.get("reject") or []
    if reject:
        _ids(p, "reject")
    pid = _id(p, "person") if p.get("person") else None
    with LOCK:
        same = [q["id"] for q in CAT.tables["person"].values()
                if q["id"] != pid and (q.get("name") or "").casefold() == name.casefold()]
    if same and pid:
        # Slouceni zamitnute obliceje neprijima, musi od skupiny pryc jeste pred nim. Zarizeni je bere jen spolu
        # s prijatymi (jako potvrzeni navrhu v Android appce). Kdyz to odmitne, pojmenovani tim neskonci.
        first = [("PUT", "v2/person/{}".format(pid), {"acceptFaceIds": accept, "rejectFaceIds": reject},
                  "Jméno je uložené, ale zamítnuté obličeje si zařízení nezapamatovalo")] if reject else []
        return first + [("POST", "v2/person/merge", {"pids": [same[0], pid], "fids": accept})]
    if same:
        return "PUT", "v2/person/{}".format(same[0]), {"acceptFaceIds": accept}
    if pid:
        return "PUT", "v2/person/{}".format(pid), {"name": name, "acceptFaceIds": accept, "rejectFaceIds": reject}
    return "POST", "v2/person", {"name": name, "fid": accept[0]}


def _person_name_rest(p, path, data):
    """Co po pojmenovani jeste chybi: [(metoda, cesta, telo, co se nepovedlo)]."""
    accept = p["accept"]
    if path == "v2/person" and len(accept) > 1:         # zalozit osobu jde jen z jednoho obliceje
        pid = data.get("personId") if isinstance(data, dict) else None
        if not pid:
            raise OpError("Osoba je založená jen s prvním obličejem, ostatní přidej znovu pod stejným jménem")
        return [("PUT", "v2/person/{}".format(pid), {"acceptFaceIds": accept[1:]},
                 "Osoba je založená jen s prvním obličejem, ostatní přidej znovu pod stejným jménem")]
    if p.get("reject") and path == "v2/person/{}".format(p.get("person")):
        # Skupina uz svou fotku mela a mohl na ni byt prave zamitnuty oblicej
        photos = person_photos(lambda r, pid, ok: r.get("face_id") in accept)
        if photos:
            return [("PUT", path, {"profilePhotoContentId": photos[0]["cid"]},
                     "Jméno je uložené, ale fotku osoby se nepodařilo nastavit. Vyber ji na stránce osoby přes Změnit fotku")]
    return []


def _person_review(p):
    lists = [p.get(k) or [] for k in ("accept", "reject")]
    if not any(lists):
        raise OpError("Nejsou vybrané žádné obličeje")
    for k in ("accept", "reject"):
        if p.get(k):
            _ids(p, k)
    pid, body = _id(p, "person"), {"acceptFaceIds": lists[0], "rejectFaceIds": lists[1]}
    if not lists[0]:
        # Bez jmena i prijatych obliceju zarizeni pozadavek odmitne a vlastni jmeno osoby bere jako uz obsazene.
        # Znovu potvrzeny oblicej, ktery k ni uz patri, nic nezmeni.
        with LOCK:
            body["acceptFaceIds"] = sorted(k for k, f in CAT.tables["face"].items() if f.get("person_id") == pid
                                           and f.get("status") == FACE_CONFIRMED and k not in lists[1])[:1]
    return "PUT", "v2/person/{}".format(pid), body


def _person_add(p):
    """Prida k znamemu cloveku volne obliceje, at uz jsou v nepojmenovane skupine, nebo v zadne."""
    pid, accept = _id(p, "person"), _ids(p, "accept")
    with LOCK:
        if not CAT.tables["person"].get(pid, {}).get("name"):
            raise OpError("Tenhle člověk už mezi lidmi není")
    return "PUT", "v2/person/{}".format(pid), {"acceptFaceIds": accept}


def _person_merge(p):
    ids = list(dict.fromkeys(_ids(p)))
    if len(ids) < 2:
        raise OpError("Vyber aspoň dvě osoby")
    with LOCK:
        if any(i not in CAT.tables["person"] for i in ids):
            raise OpError("Některá z osob už neexistuje")
        fids = sorted(k for k, f in CAT.tables["face"].items()
                      if f.get("person_id") in ids and f.get("status") in (FACE_GUESS, FACE_CONFIRMED))
    return "POST", "v2/person/merge", {"pids": ids, "fids": fids}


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
    "person_name": _person_name,
    "person_review": _person_review,
    "person_add": _person_add,
    "person_merge": _person_merge,      # prvni id = osoba, ktera ma zustat
    "person_rename": lambda p: ("PUT", "v2/person/{}".format(_id(p, "person")), {"name": _name(p)}),
    "person_cover": lambda p: ("PUT", "v2/person/{}".format(_id(p, "person")), {"profilePhotoContentId": _id(p, "id")}),
    "person_remove": lambda p: ("DELETE", "v2/person/{}/content".format(_id(p, "person")), _ids(p)),
    "person_delete": lambda p: ("DELETE", "v2/person", _ids(p)),
    "restart": lambda p: ("POST", "v2/device/restart", None),
}


def dev_message(data):
    """Text chyby ze zarizeni: bud {"message"}, nebo dialog pro mobilni appku {"ui": {"message"}}."""
    if not isinstance(data, dict):
        return None
    ui = data.get("ui")
    return data.get("message") or (ui.get("message") if isinstance(ui, dict) else None)


def _unmark(p):
    """Fotky, ktere k cloveku patri jen nasi znackou, zarizeni nezna. Vrati zbytek a to, jestli uz nic nezbylo."""
    pid, ids = _id(p, "person"), _ids(p)
    with LOCK:
        marked = {c for q, c in people_marks.shown(sys.modules[__name__]) if q == pid} & set(ids)
        if not marked:
            return p, False
        people_marks.put(sys.modules[__name__], [(pid, c) for c in marked], False)
        faces = {r.get("content_id") for r, q, _ in face_links(CAT) if q == pid}
    rest = [i for i in ids if i in faces or i not in marked]
    return dict(p, ids=rest), not rest


def run_op(p):
    if p.get("op") not in OPS and p.get("op") != "purge":
        raise OpError("Neznámá akce")
    if p["op"] != "restart" and (CAT is None or NEEDS_FULL):
        raise OpError("Počkej, až se dokončí stažení katalogu")
    if p["op"] == "purge":
        return trash_bin.purge(sys.modules[__name__], _ids(p))
    if p["op"] == "person_remove":
        p, done = _unmark(p)
        if done:
            return {"ok": True}
    steps = OPS[p["op"]](p)
    if isinstance(steps, tuple):
        steps = [steps]
    with LOCK:
        before, rev = set(CAT.tables["album"]) if CAT else set(), REV
        kept = CAT.tables["person"].get(p["ids"][0], {}).get("name") if p["op"] == "person_merge" else None
    out = {"ok": True}
    for method, path, body, *problem in steps:      # krok s popisem problemu je nepovinny
        st, data = dev_json(path, method, body, timeout=120)
        if st == 400 and p["op"] == "person_review" and not p.get("accept") and body["acceptFaceIds"]:
            again, _ = dev_json(path, method, dict(body, acceptFaceIds=[]), timeout=120)    # tak to posila Android appka
            st = again if 200 <= again < 300 else st
        if not 200 <= st < 300:
            if p["op"] == "person_review" and not p.get("accept"):
                problem = ["Zařízení odmítnutí nepřijalo, pamatuje si ho ale Studio"]
            if not problem:
                raise OpError("Zařízení akci odmítlo: {} (HTTP {})".format(dev_message(data) or "bez vysvětlení", st))
            out["warning"] = problem[0]
    if p["op"] == "restart":
        return out
    if p["op"] in ("person_name", "person_review") and p.get("reject") and p.get("person"):     # nabidka se nesmi vratit, at si zarizeni pamatuje cokoli
        merged = next((s[2]["pids"][0] for s in steps if s[1] == "v2/person/merge"), None)
        try:
            people_hidden.put(sys.modules[__name__], p["reject"], merged or p["person"])
        except people_hidden.HiddenError as e:
            out["warning"] = str(e)
        rev = REV
    if p["op"] == "person_name":
        try:
            for method, path, body, problem in _person_name_rest(p, path, data):
                st, _ = dev_json(path, method, body, timeout=120)
                if not 200 <= st < 300:
                    raise OpError(problem)
        except OpError as e:
            out["warning"] = str(e)     # jmeno uz je ulozene, takze to neni chyba cele akce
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
    for pids in (s[2]["pids"] for s in steps if s[1] == "v2/person/merge"):     # i pojmenovani skupiny jmenem, ktere uz existuje
        with LOCK:
            left = [i for i in pids if i in CAT.tables["person"]]
        try:
            if len(left) == 1:
                people_marks.move(sys.modules[__name__], pids, left[0])
                people_hidden.move(sys.modules[__name__], pids, left[0])
                people_births.move(sys.modules[__name__], pids, left[0])
                smart_albums.move(sys.modules[__name__], pids, left[0])
                find_people.move(sys.modules[__name__], pids, left[0])
        except (people_marks.MarkError, people_hidden.HiddenError, people_births.BirthError, find_people.FindError, smart_albums.SmartError) as e:
            out["warning"] = str(e)
    if p["op"] == "person_merge":
        # Kterou z osob zarizeni nechalo, neni zdokumentovane: pripadne vrat vybrane jmeno
        with LOCK:
            left = [i for i in p["ids"] if i in CAT.tables["person"]]
            now = CAT.tables["person"][left[0]].get("name") if left else None
        if len(left) == 1:
            out["person"] = left[0]
            if kept and now != kept:
                st, data = dev_json("v2/person/{}".format(left[0]), "PUT", {"name": kept}, timeout=120)
                if not 200 <= st < 300:
                    raise OpError("Osoby jsou sloučené, ale jméno {} se nepodařilo nastavit".format(kept))
                try:
                    sync()
                except Exception:
                    out["stale"] = True
    if p["op"] == "person_add" and not out.get("stale"):
        with LOCK:
            if any(CAT.tables["face"].get(f, {}).get("person_id") != p["person"] for f in p["accept"]):
                out["warning"] = "Monument některé obličeje nepřidal, zůstaly v nabídce"
    if p["op"] in ("person_name", "person_review", "person_add", "person_merge", "person_cover", "person_remove"):
        with LOCK:
            touched = set(re.findall(r"v2/person/(\d+)", " ".join(s[1] for s in steps)))
            for pid in {int(i) for i in touched} | {i for s in steps if isinstance(s[2], dict) for i in s[2].get("pids", ())}:
                forget_person_photo(CAT.tables["person"], pid)
            set_catalog(CAT)
    if p["op"] == "album_create":
        with LOCK:
            new = set(CAT.tables["album"]) - before
        out["album"] = max(new) if new else None
    return out


# ======================= otaceni fotek =======================
# Stejny postup jako editor v Android appce: na zarizeni se posle upravena kopie a popis uprav. Original
# zustava, vraci se jako size=orig a DELETE .../edit upravu zase zrusi.
SOURCES = {}    # id -> otisk originalu v JPEG, ze ktereho se otaci


def _edit_ops(header):
    raw = base64.b64decode(header)
    if raw.startswith(b"\x1f\x8b"):     # zarizeni popis uprav komprimuje
        raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8")).get("operations") or []


def edit_parts(header):
    """(otoceni ve stupnich nebo None, kdyz se nepozna; je v uprave jeste neco jineho?)"""
    try:
        ops = _edit_ops(header or "")
        deg, more = 0, not ops
        for o in ops:
            opt = o.get("options") or {}
            if o.get("type") == "orientation":
                deg += int(opt.get("rotation") or 0)
                more = more or bool(opt.get("flipHorizontally") or opt.get("flipVertically"))
            elif not (o.get("type") == "transform" and not opt.get("rotation") and opt.get("start") == {"x": 0, "y": 0}
                      and opt.get("end") == {"x": 1, "y": 1}):      # orez pres celou fotku nic nemeni
                more = True
        return (deg % 360 if ops and deg % 90 == 0 else None), more
    except (ValueError, AttributeError, TypeError, EOFError, OSError, zlib.error):
        return None, True


def edit_rotation(header):
    """Otoceni ve stupnich z hlavicky X-Monument-Edits; None, kdyz uprava obsahuje i neco jineho."""
    if not header:
        return 0
    try:
        ops = _edit_ops(header)
        deg = 0
        for o in ops:
            opt = o.get("options") or {}
            if o.get("type") != "orientation" or opt.get("flipHorizontally") or opt.get("flipVertically"):
                return None
            deg += int(opt.get("rotation") or 0)
        return deg % 360 if ops and deg % 90 == 0 else None
    except (ValueError, AttributeError, TypeError, EOFError, OSError, zlib.error):
        return None


def get_original(cid, jpeg=False):
    st, hd, raw = dev_request(image_path(cid, "orig") + ("&format=jpeg" if jpeg else ""), timeout=120)
    if st != 200 or not raw:
        raise OpError("Originál fotky se nepodařilo stáhnout ze zařízení")
    return hd, raw


def rotation_source(cid):
    """Vrati (soucasne otoceni, neupraveny original v JPEG)."""
    with LOCK:
        c = CAT.tables["content"].get(cid) if CAT else None
        me = my_user_id(CAT) if CAT else None
        if not c or c.get("type") != 1 or c.get("deleted_at"):
            raise OpError("Otočit jde jen fotka z knihovny")
        if me is not None and c.get("user_id") != me:
            raise OpError("Otočit jde jen vlastní fotky")
        edited, size = c.get("edited"), photo_dates.is_jpeg(c) and c.get("filesize")
    hd, raw = get_original(cid, True)
    header = hd.get("x-monument-edits")
    deg = edit_rotation(header)
    if deg is None or (edited and not header):
        raise OpError("Fotka je upravená v mobilu (ořez, filtr). Otočením by se ta úprava ztratila, otoč ji v mobilu.")
    if not raw.startswith(b"\xff\xd8"):
        raise OpError("Tenhle formát fotky neumím otočit")
    if edited and size and len(raw) != size:
        raise OpError(photo_turns.NOT_ORIGINAL)
    SOURCES[cid] = hashlib.sha256(raw).digest()
    return deg, raw


def send_rotation(cid, deg, jpeg, size):
    path = "v2/content/{}/edit".format(cid)
    if deg == 0:
        return dev_request(path, "DELETE", timeout=120)
    # Format editoru v appce (PhotoEditor SDK), aby mobil upravu umel otevrit a vratit
    edits = {"version": "3.10.0", "image": {"width": size[0], "height": size[1], "type": "image/jpeg"},
             "meta": {"platform": "android", "version": "3.10.0",
                      "createdAt": time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())},
             "operations": [{"type": "orientation", "options": {
                 "rotation": deg, "flipHorizontally": False, "flipVertically": False}}]}
    mark = "studio" + os.urandom(16).hex()
    out = ['--{}\r\nContent-Disposition: form-data; name="file"; filename="image_{}.jpg"\r\n'
           'Content-Type: image/jpg\r\n\r\n'.format(mark, cid).encode(), jpeg, b"\r\n"]
    for k, v in (("filesize", len(jpeg)), ("edits", json.dumps(edits)), ("editor_version", 1)):
        out.append('--{}\r\nContent-Disposition: form-data; name="{}"\r\n\r\n{}\r\n'.format(mark, k, v).encode())
    out.append("--{}--\r\n".format(mark).encode())
    return dev_request(path, "POST", b"".join(out), 120,
                       {"Content-Type": "multipart/form-data; boundary=" + mark})


def save_rotation(cid, deg, jpeg, size):
    """Ulozi na zarizeni fotku otocenou o deg stupnu proti originalu (0 = zpet original).

    Original se predem ulozi do cache a maze se, az kdyz ho zarizeni po zmene vrati beze zmeny.
    """
    if deg not in (0, 90, 180, 270) or (deg and not jpeg.startswith(b"\xff\xd8")):
        raise OpError("Neplatné otočení")
    rotation_source(cid)        # znovu overi, ze fotku mezitim nikdo neupravil
    before, source = get_original(cid)[1], SOURCES.pop(cid)
    os.makedirs(SAFE_DIR, exist_ok=True)
    with LOCK:
        name = safe_name(CAT.tables["content"].get(cid, {}).get("filename"), cid)
    backup = os.path.join(SAFE_DIR, "{}_{}".format(cid, name))
    with open(backup, "wb") as f:
        f.write(before)

    def untouched():
        return (get_original(cid)[1] == before or
                hashlib.sha256(get_original(cid, True)[1]).digest() == source)
    with LOCK:
        old_rv = CAT.tables["content"].get(cid, {}).get("rv")
    old_view = dev_request(image_path(cid, "fs"), timeout=60)[2]
    st, _, raw = send_rotation(cid, deg, jpeg, size)
    try:
        safe = untouched()
    except OpError:
        raise OpError("Zařízení přestalo odpovídat, otočení není ověřené. Záloha originálu je v {}".format(backup))
    if not safe:
        send_rotation(cid, 0, b"", size)
        raise OpError("Zařízení po otočení nevrátilo původní originál, změnu jsem zrušil. "
                      "Záloha originálu je v {}".format(backup))
    os.remove(backup)
    if not 200 <= st < 300 and edit_rotation(get_original(cid, True)[0].get("x-monument-edits")) != deg:
        try:
            msg = dev_message(json.loads(raw.decode("utf-8", "replace")))
        except ValueError:
            msg = None
        raise OpError("Zařízení otočení odmítlo: {} (HTTP {})".format(msg or "bez vysvětlení", st))
    # Zarizeni odpovi hned, ale obrazky prekresli az za par sekund a teprve pak zapise zmenu do logu.
    # Bez cekani by si prohlizec ulozil jeste neotoceny obrazek pod novou verzi.
    drawn, rv = False, old_rv
    for _ in range(40):
        try:
            if not drawn:
                now = dev_request(image_path(cid, "fs"), timeout=60)
                drawn = now[0] == 200 and now[2] != old_view
            if drawn:
                sync()
                with LOCK:
                    rv = CAT.tables["content"].get(cid, {}).get("rv")
                if rv != old_rv:
                    break
        except Exception as e:
            print("Sync:", e)       # zmena je ulozena, katalog se dotahne pozdeji
        time.sleep(0.5)
    forget_thumb(cid)
    global REV
    with LOCK:
        if rv == old_rv:
            rv = int(time.time() * 1000)
            if cid in CAT.tables["content"]:
                CAT.tables["content"][cid]["rv"] = rv
            REV += 1
            VIEWS.clear()
    save_catalog_soon()
    return {"ok": True, "r": rv, "stale": not drawn}


# ======================= obrazky =======================
# Velikosti, ktere zarizeni opravdu zna: tn (nahled), fs (obrazovka / prehratelne video), orig.
SIZES = ("tn", "fs", "orig")


def thumb_path(cid, kind="tn"):
    return os.path.join(THUMB_DIR, "{}_{}.jpg".format(cid, kind))


def image_path(cid, size):
    path = "v2/content/{}?size={}".format(cid, size)
    c = CAT.tables["content"].get(cid, {}) if CAT else {}
    if size == "tn" or (size == "fs" and c.get("type") != 2):
        path += "&format=jpeg"
    return path


# Zarizeni je slaby pocitac a mnoho soubeznych dotazu ho umi zahltit. Nahledu se proto stahuje jen par naraz,
# porovnavani v uklidu smi zabrat nejvys polovinu, a kdyz zarizeni prestane odpovidat, dostane pauzu.
THUMB_SLOTS = threading.BoundedSemaphore(4)
SCAN_SLOTS = threading.BoundedSemaphore(2)
FULL_SLOTS = threading.BoundedSemaphore(3)      # velke obrazky fotek; pri rychlem prohlizeni jich vetsinu uz nikdo neceka
REST_AFTER, REST_MAX = 3, 60        # po kolika nezdarech za sebou a na kolik sekund nejvys


class DeviceRest:
    """Pocita nezdary za sebou; po nekolika se zarizeni chvili nechava byt, pokazde dvakrat dele."""
    def __init__(self):
        self.lock, self.fails, self.until = threading.Lock(), 0, 0.0

    def resting(self):
        return time.monotonic() < self.until

    def note(self, ok):
        with self.lock:
            if ok:
                self.fails, self.until = 0, 0.0
            elif not self.resting():        # nezdary dotazu poslanych jeste pred pauzou ji neprodluzuji
                self.fails += 1
                if self.fails >= REST_AFTER:
                    pause = min(5 * 2 ** (self.fails - REST_AFTER), REST_MAX)
                    self.until = time.monotonic() + pause
                    studio_log.note("device", "{} failures in a row, thumbnails pause for {} s".format(self.fails, pause))


REST = DeviceRest()


class DeviceDown(Exception):
    """Zarizeni neodpovida, nahled pujde zkusit pozdeji."""


def fetch_thumb(cid, kind, scan, gone):
    with SCAN_SLOTS if scan else contextlib.nullcontext(), THUMB_SLOTS:
        if gone and gone():         # prohlizec mezitim odroloval jinam
            return 0, {}, b""
        if REST.resting() or WATCH.holds():
            raise DeviceDown()
        st, hd, raw = dev_request(image_path(cid, "tn") if kind == "tn" else "v2/{}/{}/thumbnail".format(kind, cid),
                                  timeout=15)       # bezne odpovi do 0,2 s, zahlcene vubec
        REST.note(st not in (0, 502, 503, 504))
    if st in (0, 502, 503, 504) or scan and st in (401, 403, 429):      # to neni vada fotky, porovnani ji nesmi vyradit
        raise DeviceDown()
    return st, hd, raw


def open_original(cid, start=0, end=None, stop=lambda: False):
    """Original po malych kouscich; velky soubor v jednom kuse zarizeni zahlti."""
    return original_read.OriginalReader(lambda headers, timeout: dev_open(
        image_path(cid, "orig"), extra_headers=headers, timeout=timeout), start, end, stop,
        dev_silent)


SHARE = share_read.Share(lambda: CONFIG.get("share") or {}, WATCH.gate)


def open_from_share(cid, start=0, stop=lambda: False):
    """Original ze sitove slozky. Kdyz slozka nebo soubor neni k dispozici, vyhodi OSError."""
    with LOCK:
        c = dict(CAT.tables["content"].get(cid) or {}) if CAT else {}
        user = CAT.tables["user"].get(c.get("user_id"), {}).get("name") if CAT else None
        camera = CAT.tables["camera"].get(c.get("camera_id")) if CAT else None

    def piece(a, size):
        with open_original(cid, a, a + size - 1, stop) as r:
            return r.read()
    when = shot_time(c)
    path = SHARE.find(c.get("filename"), c.get("filesize") or 0, user, camera and camera_name(camera),
                      when is not None and time.gmtime(when).tm_year, piece, stop)
    return SHARE.open(path, start, stop, dev_silent)


def own_rows(fresh):
    rows = backup_rows(fresh)
    with LOCK:
        me = my_user_id(CAT)
        return [r for r in rows if r.get("user_id") == me]


def original_piece(cid, start, size):
    with open_original(cid, start, start + size - 1) as r:
        return r.read()


QUICK = quick_import.QuickImport(os.path.join(CACHE_DIR, "quick_import.json"), SHARE, own_rows, original_piece,
                                 lambda cid: run_op({"op": "trash", "ids": [cid]}))
pc_backup.LARGE = QUICK.send
pc_backup.ALL = lambda: bool(CONFIG.get("share") and CONFIG["share"].get("on") and CONFIG["share"].get("all"))


def share_date(cid, when):
    """Soubor bez vlastniho data ma po zarazeni ze sitove slozky datum prazdne, nebo mozna cas zarazeni. Chyba data nahrani nezkazi."""
    with LOCK:
        row = dict(CAT.tables["content"].get(cid) or {}) if CAT else {}
    taken, stored = row.get("taken_at") or 0, row.get("stored_at") or 0
    if when <= 0 or not row or taken > 0 and not (stored and taken > stored - 86400 and when < stored - 2 * 86400):
        return
    try:        # bez casoveho pasma zarizeni bere taken_at jako mistni cas
        dev_json("v2/content", "PUT", {"cids": [cid], "taken_at": calendar.timegm(time.localtime(when))}, timeout=120)
        sync()
    except Exception as e:
        studio_log.note("share", "{}: date not set: {} {}".format(cid, type(e).__name__, e))


pc_backup.DATE = share_date
pc_backup.HOLD = WATCH.wait


def share_save(p):
    """Ulozi nastaveni sitove slozky a zapnutou hned vyzkousi."""
    with LOCK:
        share_read.save(CONFIG, p)
        write_atomic(CONFIG_FILE, json.dumps(CONFIG))
    out = {"error": None, "other": False}
    if CONFIG["share"]["on"]:
        try:
            out["other"] = SHARE.check()
        except share_read.ShareError as e:
            out["error"] = str(e)
    return dict(share_read.view(CONFIG), **out)


def get_thumb(cid, kind="tn", store=True, gone=None):
    """Nahled fotky (tn) nebo vyrez obliceje osoby (person). Kdyz zarizeni neodpovida, vyhodi DeviceDown."""
    cache = thumb_path(cid, kind)
    try:
        with open(cache, "rb") as f:
            raw = f.read()
        if raw:
            return raw
    except OSError:
        pass
    st, hd, raw = fetch_thumb(cid, kind, not store, gone)
    if st != 200 or not raw or not hd.get("content-type", "").startswith("image/"):
        if not store:
            studio_log.note("cleanup", "no thumbnail for photo {}: {} {}, {} B".format(cid, st, hd.get("content-type", ""), len(raw)))
        return None
    if not store:       # porovnani cele knihovny by na disk ulozilo pres gigabajt nahledu
        return raw
    tmp = "{}.{}.tmp".format(cache, threading.get_ident())
    try:
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, cache)
    except OSError:
        pass
    return raw


# ======================= mapove podklady =======================
# Podrobny podklad je volitelny (v mape se zapina). Stahuje ho tenhle server, ne prohlizec, a uklada na
# disk: OpenStreetMap se dozvi jen IP adresu a ktere ctverce mapy se poprve zobrazily, nikdy fotky ani body.
TILE_URL = "https://tile.openstreetmap.org/{}/{}/{}.png"
TILE_MAX_AGE = 30 * 86400
TILE_SLOTS = threading.BoundedSemaphore(2)      # pravidla OSM: nejvys par soubeznych stahovani


def get_tile(z, x, y):
    if not (0 <= z <= 19 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        return None
    path = os.path.join(TILE_DIR, "{}_{}_{}.png".format(z, x, y))
    old = None
    try:
        with open(path, "rb") as f:
            old = f.read()
        if time.time() - os.path.getmtime(path) < TILE_MAX_AGE:
            return old
    except OSError:
        pass
    req = urllib.request.Request(TILE_URL.format(z, x, y), headers={"User-Agent": "MonumentStudio/3 (local photo viewer)"})
    try:
        with TILE_SLOTS, urllib.request.urlopen(req, timeout=15) as r:     # tady se certifikat overuje
            raw = r.read()
        if not raw.startswith(b"\x89PNG"):
            return old
    except Exception:
        return old
    tmp = "{}.{}.tmp".format(path, threading.get_ident())
    try:
        os.makedirs(TILE_DIR, exist_ok=True)
        with open(tmp, "wb") as f:
            f.write(raw)
        os.replace(tmp, path)
    except OSError:
        pass
    return raw


# ======================= export / zaloha =======================
EXPORT_JOBS = {}
EXPORT_TRIES = 3                # zarizeni obcas na chvili vypadne
_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\.|$)")      # tak se soubor na Windows jmenovat nesmi


class ExportStop(Exception):
    """Dal nema smysl pokracovat: export nekdo zastavil, nebo do slozky nejde zapisovat."""


def safe_name(name, cid):
    name = _BAD_CHARS.sub("_", os.path.basename(name or "")).strip(" .")
    if _RESERVED.match(name):
        name = "_" + name
    return name or "{}.jpg".format(cid)


def safe_folder(name):
    """Nazev alba nebo vyletu jako jedna slozka (lomitka v nazvu nesmi vyrobit podslozky)."""
    name = _BAD_CHARS.sub("_", str(name or "")).strip(" .")[:80].rstrip(" .")
    return "_" + name if _RESERVED.match(name) else name


def export_folder(out_dir, ts, by_month):
    if not by_month:
        return out_dir
    return os.path.join(out_dir, time.strftime(os.path.join("%Y", "%m"), time.gmtime(ts)) if ts is not None
                        else "Bez data")


def export_target(folder, name, cid, size, used):
    """Vrati (cesta, uz_tam_je). Existujici soubor jine velikosti je jina fotka a nikdy se neprepise."""
    base, ext = os.path.splitext(name)
    more = ("{}_{}_{}{}".format(base, cid, n, ext) for n in itertools.count(2))
    for cand in itertools.chain((name, "{}_{}{}".format(base, cid, ext)), more):
        path = os.path.join(folder, cand)
        if path.lower() in used:
            continue
        try:
            have = os.path.getsize(path)
        except OSError:
            return path, False
        if size and have == size:
            return path, True


def existing_parent(path):
    """Nejblizsi slozka na ceste, ktera uz existuje; None = neexistuje ani disk."""
    while not os.path.isdir(path):
        up = os.path.dirname(path)
        if up == path:
            return None
        path = up
    return path


def export_plan(ids, out_dir, by_month):
    """Kolik toho zbyva stahnout a kolik je mista. Nic nezapisuje."""
    root = existing_parent(out_dir) if out_dir else None
    used, have, size = set(), 0, 0
    for cid in ids:
        c = CAT.tables["content"].get(cid) or {}
        here = False
        if root:
            path, here = export_target(export_folder(out_dir, shot_time(c), by_month),
                                       safe_name(c.get("filename"), cid), cid, photo_dates.export_size(c), used)
            used.add(path.lower())
        if here:
            have += 1
        else:
            size += c.get("filesize") or 0
    return {"total": len(ids), "have": have, "bytes": size, "free": shutil.disk_usage(root).free if root else None}


def export_one(cid, job, by_month, used):
    """Stahne original do slozky. Vrati 'ok' nebo 'skip' (uz tam je)."""
    c = CAT.tables["content"].get(cid)
    if not c:
        raise RuntimeError("položka už v katalogu není")
    ts = shot_time(c)
    folder, name, size = export_folder(job["dir"], ts, by_month), safe_name(c.get("filename"), cid), c.get("filesize")
    out_size = photo_dates.export_size(c)       # opravene datum se dopisuje do EXIF, soubor je pak jinak velky
    path, here = export_target(folder, name, cid, out_size, used)
    if not here:
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            raise ExportStop("Do složky nejde zapisovat") from e
        part = os.path.join(folder, "{}.part".format(cid))
        try:
            with open_original(cid, stop=lambda: job["cancel"]) as r:
                if not re.match(r"image/|video/|application/octet", r.headers.get("Content-Type", "")):
                    raise RuntimeError("zařízení nevrátilo soubor")
                expected = r.total
                if expected != size and out_size == size:  # velikost v katalogu nesedi, plati skutecna
                    path, here = export_target(folder, name, cid, expected, used)
                if not here:
                    got = export_save(r, part, job)
                    if got != expected:
                        raise ConnectionError("stahování se přerušilo")
                    if not here:
                        photo_dates.stamp(sys.modules[__name__], c, part)
                        try:
                            safe_file.replace(part, path)
                        except OSError as e:
                            raise RuntimeError("soubor nejde uložit pod tímto názvem") from e
        finally:
            if os.path.exists(part):
                os.remove(part)
    used.add(path.lower())
    if here:
        return "skip"
    if ts is not None:
        try:
            stamp = time.mktime(time.gmtime(ts)[:8] + (-1,))
            os.utime(path, (stamp, stamp))
        except (OverflowError, ValueError, OSError):
            pass
    return "ok"


def export_save(r, part, job):
    """Ulozi odpoved do souboru a vrati jeho velikost; pri nezdaru vrati pocitadlo bajtu zpet."""
    before = job["bytes"]
    try:
        f = open(part, "wb")
    except OSError as e:
        raise ExportStop("Do složky nejde zapisovat") from e
    try:
        with f:
            while True:
                chunk = r.read(262144)
                if not chunk:
                    return f.tell()
                if job["cancel"]:
                    raise ExportStop()
                try:
                    f.write(chunk)
                    f.flush()
                except OSError as e:    # plny nebo odpojeny disk
                    raise ExportStop("Do složky nejde zapisovat") from e
                job["bytes"] += len(chunk)
    except BaseException:
        job["bytes"] = before
        raise


def export_retry(cid, job, by_month, used):
    n = outages = 0
    while True:
        n += 1
        try:
            if WATCH.wait(lambda: job["cancel"]) and n > 1:
                n, outages = 1, outages + 1
            return export_one(cid, job, by_month, used)
        except InterruptedError as e:
            raise ExportStop() from e
        except (urllib.error.URLError, OSError, http.client.HTTPException) as e:
            gone = isinstance(e, urllib.error.HTTPError) and e.code < 500
            if gone or n >= EXPORT_TRIES and (outages or not WATCH.holds()) or job["cancel"]:
                raise
            time.sleep(2 * n)


def export_worker(job, ids, by_month):
    used, dead = set(), 0       # dead = kolik polozek za sebou se nepodarilo kvuli spojeni
    try:
        for cid in ids:
            if job["cancel"]:
                break
            if dead >= 5:
                job["stopped"] = "Zařízení neodpovídá"
                break
            try:
                job[export_retry(cid, job, by_month, used)] += 1
                dead = 0
            except ExportStop as e:
                if not job["cancel"]:
                    job["stopped"] = str(e)
                break
            except Exception as e:
                name = (CAT.tables["content"].get(cid) or {}).get("filename")
                job["fail"] += 1
                job["errors"].append([name or str(cid), str(e)])
                studio_log.note("queue", "Export of {}: {!r}".format(cid, e), ("export", str(e)))
                dead = dead + 1 if isinstance(e, OSError) and getattr(e, "code", 500) >= 500 else 0
            job["done"] += 1
    finally:
        job["finished"] = True


def export_params(payload):
    """(ids, cilova slozka nebo '', by_month) z pozadavku stranky."""
    ids, out_dir = _ids(payload), str(payload.get("dir") or "").strip()
    if CAT is None:
        raise OpError("Katalog ještě není stažený")
    if out_dir:
        if not os.path.isabs(out_dir):
            raise OpError("Zadej celou cestu ke složce, třeba D:\\Zaloha")
        out_dir = os.path.normpath(os.path.join(out_dir, safe_folder(payload.get("folder"))))
    return ids, out_dir, bool(payload.get("by_month"))


def export_start(payload):
    ids, out_dir, by_month = export_params(payload)
    if not out_dir:
        raise OpError("Zadej celou cestu ke složce, třeba D:\\Zaloha")
    plan = export_plan(ids, out_dir, by_month)
    if plan["free"] is None:
        raise OpError("Tenhle disk tu není")
    if plan["bytes"] > plan["free"]:
        raise OpError("Na disku není dost místa")
    with LOCK:
        if any(not j["finished"] for j in EXPORT_JOBS.values()):
            raise OpError("Ještě běží předchozí export")
        jid = "job{}".format(int(time.time() * 1000))
        job = EXPORT_JOBS[jid] = new_export_job(out_dir, len(ids), plan["bytes"])
    threading.Thread(target=export_worker, args=(job, ids, by_month), daemon=True).start()
    return {"job": jid}


def new_export_job(out_dir, total=0, size=0):
    return {"total": total, "done": 0, "ok": 0, "skip": 0, "fail": 0, "bytes": 0, "size": size, "errors": [],
            "started": time.time(), "finished": False, "cancel": False, "stopped": "", "dir": out_dir}


def open_folder(path):
    if os.name == "nt":
        os.startfile(path)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", path])


def list_folders(path):
    """Podslozky pro vyber slozky na strance; prazdna cesta = seznam disku."""
    if not path and os.name == "nt":
        drives = [d + ":\\" for d in string.ascii_uppercase if os.path.isdir(d + ":\\")]
        return {"path": "", "parent": None, "dirs": [{"name": d, "path": d} for d in drives]}
    path = existing_parent(os.path.normpath(path)) if os.path.isabs(path or "") else None
    if path is None:
        return list_folders("") if os.name == "nt" else list_folders("/")
    dirs = []
    try:
        with os.scandir(path) as entries:
            for e in entries:
                try:
                    if e.is_dir() and not e.name.startswith((".", "$")):
                        dirs.append({"name": e.name, "path": e.path})
                except OSError:
                    pass
    except OSError as e:
        raise OpError("Tuhle složku nejde otevřít") from e
    dirs.sort(key=lambda d: d["name"].lower())
    up = os.path.dirname(path)
    return {"path": path, "parent": up if up != path else ("" if os.name == "nt" else None), "dirs": dirs}


# ======================= sestrih =======================
FILMS = None


def get_films():
    global FILMS
    with LOCK:
        if FILMS is None:
            FILMS = highlights.Studio(os.path.join(CACHE_DIR, "films"))
        return FILMS


def film_shots(p):
    """Podklady pro vyber: polozky z pozadavku (ids, nebo cely rok) a co o nich vime."""
    with LOCK:
        if CAT is None:
            raise OpError("Katalog ještě není stažený")
        lib, content = view_library(), CAT.tables["content"]
        items = lib["items"]
        if p.get("year"):
            year = int(p["year"])
            a, b = _wall(year, 1, 1), _wall(year + 1, 1, 1)
            items = [i for i in items if i["s"] is not None and a <= i["s"] < b]
        else:
            ids = set(_ids(p))
            items = [i for i in items if i["id"] in ids]
        if not p.get("others", True) and lib["me"] is not None:
            items = [i for i in items if i["u"] == lib["me"]]
        want = {i["id"] for i in items}
        faces, known = collections.Counter(), {}
        names = {pid for pid, r in CAT.tables["person"].items() if r.get("name")}
        for r, pid, _ in face_links(CAT):
            if r.get("content_id") in want:
                faces[r["content_id"]] += 1
                if pid in names:
                    known.setdefault(r["content_id"], set()).add(pid)
        for pid, cid in people_marks.shown(sys.modules[__name__]):
            if cid in want and pid in names:
                known.setdefault(cid, set()).add(pid)
        albums = {i for a in lib["albums"] for i in a["ids"]}
        out = []
        for i in items:
            c = content[i["id"]]
            if p.get("exact") or not is_screenshot(c):    # exact = clovek vybral fotky sam
                out.append(highlights.Shot(
                    i["id"], i["s"], bool(i.get("v")), c.get("duration"), c.get("width"), c.get("height"), "fav" in i,
                    i["id"] in albums, faces[i["id"]], len(known.get(i["id"], ())), None if i.get("v") else LOOKS.get(i["id"]),
                    lib["places"][i["p"]]["n"] if "p" in i else None))
        return out


def film_plan(p):
    """Navrh vyberu. check = fotky, u kterych prohlizec jeste ma zjistit ostrost, nez je vyber konecny."""
    shots, seconds = film_shots(p), min(1200, max(20, int(p.get("seconds") or 120)))
    args = dict(clips=bool(p.get("clips", True)), skip=p.get("skip") or (), blur=BLUR_LIMIT)
    if p.get("exact") and not p.get("seconds"):       # cely vyber, ktery si clovek sestavil sam
        skip = set(args["skip"])
        chosen = wide = [k for k in highlights.timeline(k for k in shots if k.s is not None and k.id not in skip) if not k.video or
                         args["clips"] and k.dur * highlights.FPS >= highlights.CLIP_MIN]
    else:
        chosen = highlights.pick(shots, seconds, **args)
        wide = highlights.pick(shots, min(3 * seconds, 1800), **args)
    texts = highlights.captions(chosen, p.get("lang"))
    return {"picks": [{"id": k.id, "v": int(k.video), "text": texts.get(k.id, "")} for k in chosen], "of": len(shots),
            "seconds": round(highlights.film_seconds(chosen)),
            "check": [] if chosen is wide else [k.id for k in {k.id: k for k in chosen + wide}.values() if not k.video and k.look is None]}


def film_faces(cid):
    with LOCK:
        return [tuple((r.get(k) or 0) / 10000 for k in ("posx", "posy", "width", "height"))
                for r in CAT.tables["facecontent"].values() if r.get("content_id") == cid and r.get("width")]


def film_photo(cid):
    for n in range(EXPORT_TRIES):
        st, hd, raw = dev_request(image_path(cid, "fs"), timeout=60)
        # po zahlceni vraci zarizeni chvili 400 nebo stranku s chybou, i kdyz fotka v poradku je
        if st == 200 and raw and hd.get("content-type", "").startswith("image/"):
            return raw
        if st == 404:
            break
        time.sleep(2 * n + 1)
    return None


def film_start(p):
    if not ffmpeg_tool.find():
        raise OpError("Chybí program ffmpeg")
    out_dir = str(p.get("dir") or "").strip()
    if not os.path.isabs(out_dir):
        raise OpError("Zadej celou cestu ke složce, třeba D:\\Zaloha")
    if existing_parent(out_dir) is None:
        raise OpError("Tenhle disk tu není")
    shots = sorted((k for k in film_shots(p) if k.s is not None), key=lambda k: (k.s, k.id))
    if len(shots) < 2:
        raise OpError("Na sestřih je tu málo fotek")
    title, sub = (str(p.get(k) or "").strip()[:120] for k in ("title", "subtitle"))
    return {"job": get_films().start(
        shots, os.path.normpath(out_dir), safe_folder(" ".join(filter(None, (title, sub)))) or "Film",
        music=bool(p.get("music")), title=title, subtitle=sub,
        texts=highlights.captions(shots, p.get("lang")) if p.get("texts", True) else {},
        get_photo=film_photo, faces=film_faces,
        # ffmpeg cte video pres tenhle server: klic k zarizeni tak nejde na prikazovou radku a stahne se jen potrebny kus
        video_urls=lambda cid: ["http://127.0.0.1:{}/api/img?id={}&size={}".format(UI_PORT, cid, s) for s in FILM_SIZES])}


FILM_SIZES = ("orig", "fs")      # mala verze videa na vysku ma jen 406x720, proto se strihaji originaly


def film_status():
    f, pair = get_films(), ffmpeg_tool.find()
    return {"job": f.job, "now": time.time(), "ffmpeg": bool(pair), "can_install": ffmpeg_tool.can_install(),
            "setup": f.setup, "music": f.music(), "films": f.films(), "dir": os.path.join(os.path.expanduser("~"), "Videos")}


def film_open(p):
    """Otevre hotovy film nebo jeho slozku; jen soubory ze seznamu, ne libovolnou cestu z pozadavku."""
    path = next((r["path"] for r in get_films().films() if r["path"] == p.get("path")), None)
    if not path:
        raise OpError("Tenhle film už na disku není")
    open_folder(os.path.dirname(path) if p.get("folder") else path)
# ======================= zaloha slozek z pocitace =======================
BACKUP_FILE = os.path.join(APP_DIR, "backup.json")      # slozky a otisky souboru; git ho ignoruje
BACKUP = None


def backup_rows(fresh):
    if fresh:
        sync()
    with LOCK:
        if CAT is None or NEEDS_FULL:
            raise BackupError("Počkej, až se dokončí stažení katalogu")
        return list(CAT.tables["content"].values())


def backup_send(path, headers, body, method=None):
    try:
        try:
            r = dev_open(path, method or ("GET" if body is None else "POST"), body, headers, timeout=300)
        except urllib.error.HTTPError as e:
            r = e
        with r:
            raw, hdrs = r.read(), {k.lower(): v for k, v in r.headers.items()}
            st = r.code
        if path == "v2/content/chunk":
            time.sleep(1)       # velke soubory jdou po 10 MB, at si zarizeni mezi nimi odpocine
    except watchdog.DevicePaused as e:
        raise BackupError(str(e)) from e
    except (OSError, http.client.HTTPException) as e:
        raise BackupError("Zařízení neodpovídá: {}".format(e))
    if st < 400:
        WATCH.heard(raw[:4096].decode("utf-8", "replace"))
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        data = {}
    if isinstance(data, dict) and dev_message(data):
        data["message"] = dev_message(data)
    return st, hdrs, data


def get_backup():
    global BACKUP
    with LOCK:
        if BACKUP is None:
            BACKUP = Backup(BACKUP_FILE, backup_rows, backup_send,
                            open_original, date_from_name, get_fresh())
        return BACKUP


def backup_action(p):
    b, act = get_backup(), p.get("action")
    if act == "add":
        b.add(p.get("path"))
    elif act == "remove":
        b.remove(p.get("path"))
    elif act == "auto":
        b.set_auto(p.get("on"))
    elif act in ("check", "send"):
        if not b.folders:
            raise BackupError("Nejdřív přidej složku")
        b.ask(act == "send", bool(p.get("again")), may_start(True))
    elif act == "cancel":
        b.stop()
    else:
        raise BackupError("Neznámá akce")
    return backup_status()


def backup_status():
    """Stav zalohy; settling = neco by se delalo, ale ceka se, az bude zarizeni chvili v poradku."""
    b = get_backup()
    return dict(b.status(), wanted=bool(b.wanted), settling=bool(b.wanted) or
                bool(b.auto and b.folders and not may_start(False)) or (b.unsettled() and not may_start(b.asked)))


def backup_tick():
    b = get_backup()
    ready = CAT and not NEEDS_FULL
    if ready and may_start(b.asked):
        b.settle()
    if b.busy.locked() or not b.folders or not may_start(False):
        return
    if b.wanted:
        b.start(*b.wanted)
    elif b.auto and ready and time.time() - b.tried > 900:
        b.start(True, auto=True)


def auto_backup():
    """Dokoncuje rozdelane nahravani; se zapnutou automatickou zalohou kazdych 15 minut dohraje nove soubory."""
    while True:
        time.sleep(60)
        try:
            backup_tick()
        except Exception as e:
            print("Backup:", e)


# ======================= zmenseni videi =======================
COMPRESS = None
FFMPEG_JOB = {}         # prubeh stahovani ffmpegu


class CompressDevice:
    """Co potrebuje video_compress od zarizeni a katalogu."""
    send = staticmethod(backup_send)
    sync = staticmethod(sync)
    op = staticmethod(run_op)

    def ready(self):
        return CAT is not None and not NEEDS_FULL

    def may_start(self, asked):
        return may_start(asked)

    def row(self, cid):
        with LOCK:
            return dict(CAT.tables["content"].get(cid) or {}) if CAT else {}

    def mine(self, row):
        with LOCK:
            me = my_user_id(CAT)
        return me is not None and row.get("user_id") == me

    def checks(self):
        return compress_checks.view(CONFIG)

    def piece(self, cid, start, count):
        return original_piece(cid, start, count)

    def tail(self, cid, size, count):
        return original_piece(cid, max(0, size - count), min(size, count))

    def safe_name(self, row):
        return safe_name(row.get("filename"), row["id"])

    def open(self, cid, start=0, stop=lambda: False):
        """Original ze sitove slozky, je-li zapnuta, jinak ze zarizeni; via a why rikaji, odkud a proc."""
        why = None
        if (CONFIG.get("share") or {}).get("on"):
            try:
                r = open_from_share(cid, start, stop)
                r.via, r.why = "share", None
                return r
            except InterruptedError:
                raise
            except OSError as e:
                why = (str(e) if isinstance(e, share_read.ShareError) else
                       "Síťová složka neodpovídá" if isinstance(e, TimeoutError) else "Síťovou složku se nepodařilo přečíst")
                studio_log.note("share", "Video {}: {} {}".format(cid, type(e).__name__, why))
        r = open_original(cid, start, stop=stop)
        r.via, r.why = "direct", why
        return r

    def is_gone(self, cid):
        return dev_request("v2/content/{}?size=tn&format=jpeg".format(cid))[0] == 404

    def remember(self, row):
        """Aby zaloha z PC zmenseny original po vysypani kose nenahrala znovu."""
        b = get_backup()
        with b.lock:
            for key in {row.get("checksum"), name_key(row.get("filename") or "", row["filesize"])} - {None}:
                b.seen[key] = [row["id"], row["filesize"]]
            b.save()

    def people(self, cids):
        """Potvrzeni a pojmenovani lide na polozkach: {id polozky: mnozina osob}."""
        found = {i: set() for i in cids}
        with LOCK:
            for r, pid, ok in face_links(CAT):
                if ok and r.get("content_id") in found and CAT.tables["person"].get(pid, {}).get("name"):
                    found[r["content_id"]].add(pid)
        return found

    def links(self, cid):
        """Co je na polozku navazane: (alba, alba s ni jako obalem, je oblibena, pojmenovani lide)."""
        with LOCK:
            T, me = CAT.tables, my_user_id(CAT)
            albums = {r.get("album_id") for r in T["albumcontent"].values() if r.get("content_id") == cid} & set(T["album"])
            covers = {a["id"] for a in T["album"].values() if a.get("cover_photo_id") == cid}
            fav = any(f.get("content_id") == cid and f.get("user_id") == me for f in T["fave"].values())
        return albums, covers, fav, self.people([cid])[cid]

    def transfer(self, old, new, when=None):
        """Prenese datum, alba a oblibene na novou polozku. when = spravny cas, ktery stara polozka v katalogu nema. Vrati seznam toho, co se neprenslo."""
        try:
            people_marks.copy(sys.modules[__name__], old, new)
            people_births.copy(sys.modules[__name__], old, new)
        except (people_marks.MarkError, people_births.BirthError) as e:
            print("Compression:", e)
        albums, covers, fav, people = self.links(old)
        has = self.links(new)
        a, b = self.row(old), self.row(new)
        when, dated = (when, True) if when else (shot_time(a), (a.get("taken_at") or 0) > 86400)

        def try_op(**p):
            try:
                run_op(p)
            except OpError as e:
                print("Compression:", e)        # chybu ukaze zaverecne porovnani
        if dated and when != shot_time(b):
            dev_json("v2/content", "PUT", {"cids": [new], "taken_at": when}, timeout=120)
        for aid in sorted(albums - has[0]):
            try_op(op="album_add", album=aid, ids=[new])
        for aid in sorted(covers - has[1]):
            try_op(op="album_cover", album=aid, id=new)
        if fav and not has[2]:
            try_op(op="fav_add", ids=[new])
        for delay in (0, 1, 2, 4):      # zmena se do logu transakci muze propsat se zpozdenim
            time.sleep(delay)
            sync()
            b, has = self.row(new), self.links(new)
            lost = [k for k, bad in (("date", dated and shot_time(b) != when), ("place", gps(a) and not gps(b)),
                                     ("albums", albums - has[0]), ("cover", covers - has[1]), ("fav", fav and not has[2]),
                                     ("people", people - has[3])) if bad]
            if not set(lost) - {"people"}:      # lidi zarizeni rozpoznava minuty, na ty se tu neceka
                break
        return lost


def get_compress():
    global COMPRESS
    with LOCK:
        if COMPRESS is None:
            COMPRESS = video_compress.Compressor(os.path.join(CACHE_DIR, "compress"), CompressDevice(), ffmpeg_tool)
        return COMPRESS


FRESH_FILE = os.path.join(APP_DIR, "small_videos.json")     # ktery original je ulozeny jako ktera zmensena verze; git ho ignoruje
FRESH = None


def get_fresh():
    global FRESH
    with LOCK:
        if FRESH is None:
            FRESH = fresh_video.Fresh(FRESH_FILE, os.path.join(CACHE_DIR, "fresh"), ffmpeg_tool,
                                      lambda: CONFIG.get("fresh"), lambda cid, link: get_compress().stored(cid, link))
        return FRESH


def fresh_status():
    f = get_fresh()
    links = f.all().values()
    return dict(f.setting(), able=f.able(), count=len(links), saved=sum(v["was"] - v["size"] for v in links))


def fresh_save(p):
    if type(p.get("on")) is not bool or p.get("quality") not in video_compress.QUALITY:
        raise OpError("Neznámá akce")
    if p["on"] and not get_fresh().able():
        raise OpError("Grafická karta převod videa neumí, nebo potřebuje novější ovladač")
    with LOCK:
        CONFIG["fresh"] = {"on": p["on"], "quality": p["quality"]}
        write_atomic(CONFIG_FILE, json.dumps(CONFIG))
    return fresh_status()


def compress_checks_save(p):
    with LOCK:
        compress_checks.save(CONFIG, p)
        write_atomic(CONFIG_FILE, json.dumps(CONFIG))
    return compress_checks.view(CONFIG)


def compress_status():
    have = ffmpeg_tool.find() is not None
    return dict(get_compress().status(), share=bool((CONFIG.get("share") or {}).get("on")), ffmpeg=have, gpu=have and ffmpeg_tool.has_encoder("hevc_nvenc"),
                can_install=ffmpeg_tool.can_install(), install=dict(FFMPEG_JOB))


def ffmpeg_install():
    """Stahne ffmpeg na pozadi; vola se jen po kliknuti."""
    with LOCK:
        if FFMPEG_JOB.get("running"):
            return
        if not ffmpeg_tool.can_install():
            raise OpError("Na tomhle počítači nainstaluj ffmpeg ručně")
        FFMPEG_JOB.clear()
        FFMPEG_JOB.update(running=True, bytes=0, size=0, error=None)

    def run():
        try:
            ffmpeg_tool.install(FFMPEG_JOB)
        except Exception as e:
            FFMPEG_JOB["error"] = str(e)
        finally:
            FFMPEG_JOB["running"] = False
    threading.Thread(target=run, daemon=True).start()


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

    def _gone(self):
        """Zavrel uz prohlizec spojeni, takze o odpoved nikdo nestoji?"""
        try:
            return bool(select.select([self.connection], [], [], 0)[0]) and \
                not self.connection.recv(1, socket.MSG_PEEK)
        except (OSError, ValueError):
            return True

    def _stream_original(self, cid, rng, download):
        """Prohlizec si rekne o cely zbytek souboru, ze zarizeni se ale cte po kouscich."""
        m = re.fullmatch(r"bytes=(\d+)-(\d*)", rng or "")
        try:
            r = open_original(cid, int(m[1]) if m else 0, int(m[2]) if m and m[2] else None, self._gone)
        except urllib.error.HTTPError as e:
            return self._send(e.code, b"", "text/plain")
        except Exception:
            return self._send(502, b"", "text/plain")
        a = int(m[1]) if m else 0
        with r:
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", r.headers.get("Content-Type") or "application/octet-stream")
            self.send_header("Content-Length", str(r.end - a + 1))
            self.send_header("Accept-Ranges", "bytes")
            if m:
                self.send_header("Content-Range", "bytes {}-{}/{}".format(a, r.end, r.total))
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
            except (OSError, http.client.HTTPException):
                self.close_connection = True

    def _stream(self, cid, size, download, bulk=False):
        """Preposle soubor po castech; Range kvuli pretaceni videa. bulk = hromadne cteni na pozadi: deli se
        o omezeni s porovnavanim nahledu a kdyz zarizeni mlci, dostane 503."""
        if bulk and (REST.resting() or WATCH.holds()):
            return self._send(503, b"", "text/plain")
        rng = self.headers.get("Range")
        if size == "orig":
            return self._stream_original(cid, rng, download)
        photo = CAT is not None and CAT.tables["content"].get(cid, {}).get("type") != 2
        try:
            with FULL_SLOTS if photo and not bulk else contextlib.nullcontext():
                if self._gone():
                    self.close_connection = True
                    return
                r = dev_open(image_path(cid, size), extra_headers={"Range": rng} if rng else None, timeout=60)
        except urllib.error.HTTPError as e:
            e.close()
            silent = bulk and e.code in (502, 503, 504)
            if bulk:
                REST.note(not silent)
            return self._send(503 if silent else e.code, b"", "text/plain")
        except Exception:
            if bulk:
                REST.note(False)
            return self._send(503 if bulk else 502, b"", "text/plain")
        if bulk:
            REST.note(True)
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

    def _file(self, path):
        """Posle fotku nebo video z pocitace po castech; Range kvuli pretaceni videa."""
        with open(path, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            m = re.fullmatch(r"bytes=(\d+)-(\d*)", self.headers.get("Range") or "")
            a, b = (int(m[1]), min(int(m[2] or size), size - 1)) if m else (0, size - 1)
            if m and a > b:
                return self._send(416, b"", "text/plain", {"Content-Range": "bytes */{}".format(size)})
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", MIME[path.rsplit(".", 1)[-1].lower()])
            self.send_header("Content-Length", str(b - a + 1))
            self.send_header("Accept-Ranges", "bytes")
            if m:
                self.send_header("Content-Range", "bytes {}-{}/{}".format(a, b, size))
            self.end_headers()
            f.seek(a)
            left = b - a + 1
            try:
                while left > 0:
                    chunk = f.read(min(left, 262144))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    left -= len(chunk)
            except OSError:
                self.close_connection = True

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        if not self._trusted():
            return self._send(403, {"error": "Nepovolený přístup"})
        media = "file" in u.path or (u.path == "/api/img" and q.get("size", "tn") != "tn")      # video se posila, dokud se prehrava
        try:
            with studio_log.watch("GET " + self.path, *((None, None) if media else ())):
                self._get(u.path, q)
        except OpError as e:
            self._failed(400, e)
        except Exception as e:
            self._failed(500, e)

    def _failed(self, code, e):
        what = "{} {}: {} {}".format(self.command, self.path, code, e)
        if code == 500 and not isinstance(e, ConnectionError):
            what += "\n" + traceback.format_exc()
        studio_log.note("error", what, (studio_log.shape(self.path), str(e)))
        self._send(code, {"error": str(e)})

    def _get(self, p, q):
        if p in ("/", "/index.html"):
            return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
        if p == "/api/config":
            return self._send(200, {"host": CONFIG["host"], "port": CONFIG["port"], "serial": CONFIG["serial"],
                                    "configured": bool(CONFIG["clid"] and CONFIG["auth"])})
        if p == "/api/ping":
            st, data = dev_json("v2/device/version", timeout=10)
            return self._send(200, {"status": st, "data": data})
        if p == "/api/scan":
            port = int(q.get("port") or CONFIG["port"] or 8201)
            return self._send(200, scan_network(port))
        if p == "/api/log":
            return self._send(200, studio_log.export(known_names()), "text/plain; charset=utf-8",
                              {"Content-Disposition": 'attachment; filename="monument-studio-log.txt"', "Cache-Control": "no-store"})
        if p == "/api/device":
            return self._send(200, device_info())
        if p == "/api/status":
            return self._send(200, dict(SYNC, rev=REV, needs_full=NEEDS_FULL, build=BUILD, update=updates.brief(), night=night.brief(),
                                         guard=WATCH.brief(), work=work.brief(sys.modules[__name__])))
        if p == "/api/catalog":
            if CAT is None:
                return self._send(200, {"ready": False})
            return self._send(200, view_library_json())
        if p == "/api/trash":
            return self._send(200, view_trash() if CAT else {"items": []})
        if p == "/api/cleanup":
            if not CAT:
                return self._send(200, {})
            data, marked = view_cleanup(), stamps.lists(sys.modules[__name__])
            # klice v info jsou cisla, a ta pres dict(a, **b) neprojdou
            return self._send(200, dict(data, **dict(marked, info={**marked["info"], **data["info"]})))
        if p == "/api/looks_todo":
            return self._send(200, {"ids": looks_todo() if CAT else []})
        if p == "/api/faces_todo":
            return self._send(200, {"items": faces_todo() if CAT else []})
        if p.startswith("/api/face_model/") and p.rsplit("/", 1)[1] in MODEL_FILES:
            name = p.rsplit("/", 1)[1]
            with open(os.path.join(MODEL_DIR, name), "rb") as f:
                return self._send(200, f.read(), MODEL_FILES[name], {"Cache-Control": "private, max-age=86400"})
        if p == "/api/trips":
            user = q.get("user") or ""
            known = CAT is not None and user.isdecimal() and int(user) in CAT.tables["user"]
            if CAT is None or (user and not known):
                return self._send(200, {"items": []})
            return self._send(200, trips_shown(int(user) if user else None))
        if p == "/api/world":
            return self._send(200, WORLD, "text/plain", {"Cache-Control": "private, max-age=86400"})
        if p == "/api/tile":
            raw = get_tile(int(q["z"]), int(q["x"]), int(q["y"]))
            if raw is None:
                return self._send(404, b"", "text/plain")
            return self._send(200, raw, "image/png", {"Cache-Control": "private, max-age=86400"})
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
                with SCAN_SLOTS if "bulk" in q else contextlib.nullcontext():
                    if "bulk" in q and self._gone():        # prohlizec behem cekani na radu presel jinam
                        self.close_connection = True
                        return
                    return self._stream(cid, size, "dl" in q, "bulk" in q)
            try:
                raw = get_thumb(cid, store="nc" not in q, gone=self._gone)
            except DeviceDown:
                return self._send(503, b"", "text/plain")
            if raw is None:
                return self._send(404, b"", "text/plain")
            return self._send(200, raw, "image/jpeg", {"Cache-Control": "private, max-age=86400"})
        if p == "/api/rotate_source":
            try:
                deg, raw = rotation_source(int(q["id"]))
            except OpError as e:
                return self._send(400, {"error": str(e)})
            return self._send(200, raw, "image/jpeg", {"Cache-Control": "no-store", "X-Rotation": str(deg)})
        if p == "/api/person_thumb":
            try:
                raw = get_thumb(int(q["id"]), "person", gone=self._gone)
            except DeviceDown:
                return self._send(503, b"", "text/plain")
            if raw is None:
                return self._send(404, b"", "text/plain")
            return self._send(200, raw, "image/jpeg", {"Cache-Control": "no-cache"})
        if p == "/api/faces":
            if not CAT:
                return self._send(200, {"faces": []})
            if "rejected" in q:
                return self._send(200, {"faces": rejected_faces()})
            pid = int(q["person"])
            return self._send(200, {"faces": person_photos(lambda r, owner, ok: ok and owner == pid)
                                    if "photos" in q else guessed_faces(pid)})
        if p == "/api/share":
            return self._send(200, share_read.view(CONFIG))
        if p == "/best.js":
            return self._send(200, best_year.JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/smart.js":
            return self._send(200, smart_albums.JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/who.js":
            return self._send(200, people_match_page.JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/ages.js":
            return self._send(200, people_ages.JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/kinds.js":
            return self._send(200, KINDS_JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/share.js":
            return self._send(200, SHARE_JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/compress_checks.js":
            return self._send(200, compress_checks.JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/api/compress_checks":
            return self._send(200, compress_checks.view(CONFIG))
        if p == "/fresh.js":
            return self._send(200, fresh_video.JS.encode("utf-8"), "text/javascript; charset=utf-8")
        if p == "/api/fresh":
            return self._send(200, fresh_status())
        if p == "/api/compress":
            return self._send(200, compress_status())
        if p == "/api/compress_log":
            return self._send(200, get_compress().log_videos([int(i) for i in q["ids"].split(",")][:500]))
        if p == "/api/compress_file":
            path = get_compress().output(int(q["id"]))
            return self._file(path) if path else self._send(404, {"error": "Položka nenalezena"})
        if p == "/api/motion_video":
            return self._file(motion_store.store(sys.modules[__name__]).video(int(q["id"]), "plain" in q))
        if p == "/api/backup":
            return self._send(200, backup_status())
        if p == "/api/backup_files":
            return self._send(200, get_backup().listing(q.get("state", "missing")))
        if p == "/api/backup_file":
            path = q.get("path", "")
            if path not in get_backup().files:      # jen to, co nasla kontrola slozek
                return self._send(404, {"error": "Položka nenalezena"})
            return self._file(path)
        if p == "/api/export_status":
            job = EXPORT_JOBS.get(q.get("id"))
            return self._send(200 if job else 404, dict(job, errors=job["errors"][-20:], now=time.time()) if job
                              else {"error": "Export nenalezen"})
        if p == "/api/export_running":
            return self._send(200, {"job": next((k for k, j in list(EXPORT_JOBS.items()) if not j["finished"]), None)})
        if p == "/api/film":
            return self._send(200, film_status())
        if p == "/api/folders":
            return self._send(200, list_folders(q.get("path", "")))
        if p == "/ai.js":
            with open(os.path.join(APP_DIR, "ai_search.js"), encoding="utf-8") as f:
                return self._send(200, f.read(), "text/javascript; charset=utf-8")
        if p.startswith("/api/ai"):
            data = ai_search.get(p, q)
            if data is not None:
                return self._send(200, data)
        app = sys.modules[__name__]
        found = photo_repair.get(app, p, q) or photo_edit.get(app, p, q) or photo_dates.get(app, p, q, self._gone) or copy_to_me.get(app, p, q) \
            or file_fix.get(app, p, q) or photo_turns.get(app, p, q) or phone_link.get(app, p, q) or web_access.get(app, p, q) or updates.get(p) \
            or night.get(p) or work.get(p) or watchdog.get(app, p) or approve.get(app, p) or motion_store.get(app, p, q) \
            or backup_check.get(app, p, q) or thumb_fill.get(app, p) or find_people.get(app, p, q)
        if not found and p in ("/api/kinds", "/api/kinds_status"):
            return self._send(200, photo_kinds.get(app, p))
        if found:
            return self._send(200, found[1], found[0])
        return self._send(404, {"error": "Nenalezeno"})

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if not self._trusted():
            return self._send(403, {"error": "Nepovolený přístup"})
        try:
            with studio_log.watch("POST " + self.path):
                if self.path in ("/api/update", "/api/log"):
                    return self._post(self.path, json.loads(body.decode("utf-8") or "{}"))
                with updates.working():
                    self._do_post(body)
        except (OpError, BackupError, ValueError, video_compress.CompressError, collage.CollageError,
                highlights.FilmError, ffmpeg_tool.FfmpegError, share_read.ShareError) as e:
            self._failed(400, e)
        except Exception as e:
            self._failed(500, e)

    def _do_post(self, body):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/rotate":     # telo je primo otoceny JPEG
            q = {k: int(v[0]) for k, v in urllib.parse.parse_qs(u.query).items()}
            return self._send(200, save_rotation(q["id"], q["deg"], body, (q.get("w", 0), q.get("h", 0))))
        if u.path == "/api/film_music":     # telo je primo hudebni soubor; prazdne = bez hudby
            name = urllib.parse.parse_qs(u.query).get("name", [""])[0]
            return self._send(200, {"music": get_films().set_music(name, body)})
        if u.path == "/api/collage_save":   # telo je hotova kolaz, nebo snimky animace za sebou
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            return self._send(200, collage.save(sys.modules[__name__], q, body))
        if u.path == "/api/edit_save":      # telo je primo upravena fotka
            q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
            return self._send(200, photo_edit.save(sys.modules[__name__], q, body))
        if u.path == "/api/edit_layer":     # telo je primo preostrena fotka
            return self._send(200, photo_edit.layer(urllib.parse.parse_qs(u.query).get("job", [""])[0], body))
        self._post(self.path, json.loads(body.decode("utf-8") or "{}"))

    def _post(self, p, payload):
        if p == "/api/config":
            was = CONFIG["host"], CONFIG["port"]
            for k in ("host", "port", "clid", "auth", "serial", "lang"):
                if payload.get(k):
                    CONFIG[k] = payload[k].strip() if isinstance(payload[k], str) else payload[k]
            write_atomic(CONFIG_FILE, json.dumps(CONFIG))
            if was != (CONFIG["host"], CONFIG["port"]):
                WATCH.reset()
            return self._send(200, {"ok": True})
        if p == "/api/share":
            return self._send(200, share_save(payload))
        if p == "/api/fresh":
            return self._send(200, fresh_save(payload))
        if p == "/api/compress_checks":
            return self._send(200, compress_checks_save(payload))
        if p == "/api/phone_code":      # jen POST: zadny odkaz ani obrazek v cizi strance kod neziska
            return self._send(200, {"rows": phone_code()})
        if p == "/api/update":
            return self._send(200, updates.post(payload))
        if p == "/api/log":
            studio_log.from_page(payload)
            return self._send(200, {"ok": True})
        if p == "/api/sync":
            sync_background(bool(payload.get("full")))
            return self._send(200, {"ok": True})
        if p == "/api/op":
            return self._send(200, run_op(payload))
        if p == "/api/trash_info":
            return self._send(200, trash_bin.info(sys.modules[__name__], _ids(payload)))
        if p == "/api/group":
            people_hidden.group(sys.modules[__name__], payload)
            return self._send(200, {"ok": True})
        if p == "/api/mark":
            return self._send(200, {"ok": True, "n": people_marks.mark(sys.modules[__name__], payload)})
        if p == "/api/trip_cover":
            set_trip(payload, "photo")
            return self._send(200, {"ok": True})
        if p == "/api/trip_name":
            set_trip(payload, "name")
            return self._send(200, {"ok": True})
        if p == "/api/compress":
            if payload.get("action") == "install":
                ffmpeg_install()
            else:
                video_compress.action(get_compress(), payload)
            return self._send(200, compress_status())
        if p == "/api/ai":
            ai_search.control(payload.get("do"))
            return self._send(200, {"ok": True})
        if p == "/api/backup":
            return self._send(200, backup_action(payload))
        if p == "/api/looks":
            add_looks(payload.get("rows") or {})
            for why, ids in (payload.get("bad") or {}).items():
                no_looks("bad", ids, why)
            if payload.get("do"):
                no_looks(payload["do"], payload.get("ids") or [])
            return self._send(200, {"ok": True})
        if p == "/api/faces":
            add_faces(payload.get("rows") or {})
            return self._send(200, {"ok": True})
        if p == "/api/face_model":
            get_face_model()
            return self._send(200, {"ok": True})
        if p == "/api/export":
            return self._send(200, export_start(payload))
        if p == "/api/export_plan":
            return self._send(200, export_plan(*export_params(payload)))
        if p == "/api/export_open":
            job = EXPORT_JOBS.get(payload.get("id"))
            if not job or not os.path.isdir(job["dir"]):
                raise OpError("Tuhle složku nejde otevřít")
            open_folder(job["dir"])
            return self._send(200, {"ok": True})
        if p == "/api/film_plan":
            return self._send(200, film_plan(payload))
        if p == "/api/film":
            return self._send(200, film_start(payload))
        if p == "/api/film_cancel":
            if get_films().job:
                get_films().job["cancel"] = True
            return self._send(200, {"ok": True})
        if p == "/api/film_open":
            film_open(payload)
            return self._send(200, {"ok": True})
        if p == "/api/ffmpeg_install":
            get_films().install()
            return self._send(200, {"ok": True})
        if p == "/api/export_cancel":
            if payload.get("id") in EXPORT_JOBS:
                EXPORT_JOBS[payload["id"]]["cancel"] = True
            return self._send(200, {"ok": True})
        app = sys.modules[__name__]
        done = (photo_repair.post(app, p, payload) or photo_edit.post(app, p, payload) or photo_dates.post(app, p, payload) or collage.post(app, p, payload)
                or copy_to_me.post(app, p, payload) or file_fix.post(app, p, payload)
                or photo_turns.post(app, p, payload) or phone_link.post(app, p, payload) or web_access.post(app, p, payload)
                or night.post(p, payload) or watchdog.post(app, p, payload) or motion_store.post(app, p, payload) or photo_kinds.post(p)
                or backup_check.post(app, p, payload) or best_year.post(app, p, payload) or stamps.post(app, p, payload) or people_match.post(app, p, payload)
                or people_ages.post(app, p, payload) or photo_rule.post(app, p, payload) or smart_albums.post(app, p, payload)
                or thumb_fill.post(app, p, payload) or find_people.post(app, p, payload))
        if done:
            return self._send(200, done)
        return self._send(404, {"error": "Nenalezeno"})


def known_names():
    with LOCK:
        return [r.get("name") for t in ("person", "user") for r in CAT.tables[t].values()] if CAT else []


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
  color-scheme:dark;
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
.remote .tabs a[href="#explorer"]{display:none}
.side{width:210px;flex:none;background:var(--panel);border-right:1px solid var(--line);display:flex;flex-direction:column}
.brand{padding:17px 16px 11px;font-weight:700;font-size:16px;display:flex;align-items:center;gap:9px}
.brand i{width:11px;height:11px;border-radius:3px;background:var(--acc)}
.nav{padding:6px;overflow:auto;flex:1}
#user{margin:0 12px 8px}#user.on{border-color:var(--acc);color:var(--acc)}
.nav a{display:flex;align-items:center;gap:10px;color:var(--dim);padding:9px 11px;border-radius:8px;font-weight:500;text-decoration:none}
.nav a svg{width:18px;height:18px;flex:none}
.nav a:hover,.nav a.on{background:var(--panel2);color:var(--txt)}
.nav a.on svg{color:var(--acc)}
.nav .badge{margin-left:auto;font-style:normal;font-size:12px;font-variant-numeric:tabular-nums;color:var(--dim)}
.badge.wait:not(:empty){background:var(--acc);color:#1a1300;border-radius:99px;padding:0 7px;font-weight:600}
.tabs{flex:none;display:flex;flex-wrap:wrap;gap:0 4px;padding:0 10px;background:var(--panel);border-bottom:1px solid var(--line)}
.tabs a{display:flex;align-items:center;gap:7px;padding:10px 9px 8px;color:var(--dim);font-weight:500;text-decoration:none;white-space:nowrap;border-bottom:2px solid transparent}
.tabs a:hover{color:var(--txt)}.tabs a[aria-current]{color:var(--txt);border-color:var(--acc)}
.tabs .badge{font-style:normal;font-size:12px;font-variant-numeric:tabular-nums}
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
.cell[data-off]::before{content:attr(data-off);position:absolute;inset:0;padding:10px;display:grid;place-items:center;text-align:center;font-size:12px;color:var(--dim)}
.gh{position:absolute;left:0;right:0;height:44px;display:flex;align-items:flex-end;gap:10px;padding-bottom:8px;font-weight:600}
.gh span{color:var(--dim);font-weight:400;font-size:13px}
.gh button{margin-left:4px;padding:1px 8px;font-size:12px;font-weight:400;opacity:0;color:var(--dim)}
.gh:hover button,.gh button:focus-visible,body.sel .gh button{opacity:1}
.gr{position:absolute;left:0;right:0;display:grid;gap:6px}
.cell{position:relative;background:var(--panel2);border-radius:6px;overflow:hidden;cursor:pointer;user-select:none}
.cell img{width:100%;height:100%;object-fit:cover;display:block;opacity:0;transition:opacity .2s}
.cell img.ld{opacity:1}
.cell .tag{position:absolute;right:6px;bottom:6px;background:#000b;border-radius:5px;padding:1px 6px;font-size:11px;font-variant-numeric:tabular-nums}
.cell .hit{position:absolute;left:0;right:0;bottom:0;padding:14px 7px 5px;font-size:11px;line-height:1.3;max-height:52px;overflow:hidden;background:linear-gradient(transparent,#000c 45%);z-index:1}
.cell .hit~.tag{bottom:auto;top:6px}
.cell .fav{position:absolute;right:6px;top:4px;color:var(--acc);font-size:16px;text-shadow:0 1px 3px #000}
.cell .have{position:absolute;left:6px;bottom:6px;z-index:2;background:var(--ok);color:#06251a;border-radius:5px;padding:1px 6px;font-size:11px;font-weight:600}
.cell .cz{position:absolute;right:6px;bottom:28px;max-width:calc(100% - 12px);background:#000b;border:1px solid #fff5;border-radius:5px;padding:0 5px;font-size:11px}.cell .cz.ok{background:var(--ok);border-color:transparent;color:#06251a;font-weight:600}
.cell .noimg{position:absolute;inset:0;display:flex;align-items:center;justify-content:center;padding:8px;text-align:center;color:var(--dim);font-size:11px;overflow-wrap:anywhere}
.cell .chk{position:absolute;left:6px;top:6px;width:24px;height:24px;padding:0;border-radius:50%;background:#0008;border:2px solid #fffc;color:transparent;font-size:13px;line-height:1;opacity:0}
.cell:hover .chk,.cell .chk:focus-visible,body.sel .chk{opacity:1}
.cell .zoom{position:absolute;left:6px;bottom:6px;z-index:2;display:none;padding:4px;border:0;background:#000a}.cell .zoom svg{display:block;width:16px;height:16px}
.cell .have~.zoom{bottom:30px}.cell .hit~.zoom{bottom:56px}
body.sel .cell:hover .zoom,body.sel .cell .zoom:focus-visible{display:block}
.cleanup .cell .chk{opacity:1}.cleanup .cell .chk::before{content:"";position:absolute;inset:-8px}
.cell.on{outline:3px solid var(--acc);outline-offset:-3px}
.cell.on img{filter:brightness(.7)}
.cell.on .chk{background:var(--acc);border-color:var(--acc);color:#1a1300;opacity:1}
#years{position:absolute;right:14px;top:8px;bottom:8px;display:flex;flex-direction:column;justify-content:flex-start;overflow:hidden auto;overscroll-behavior:contain;scrollbar-width:none;z-index:2}
#years::-webkit-scrollbar{display:none}
#years button{background:none;border:0;padding:0 4px;font-size:11px;line-height:1;color:var(--dim);flex:0 1 24px;min-height:16px;font-variant-numeric:tabular-nums}
#years button:hover{color:var(--txt)}
#years button.on{color:var(--acc);font-weight:700}
#years .yms{display:contents}#years .yms button{font-size:10.5px;flex-basis:20px}
.selbar{position:absolute;left:50%;bottom:54px;transform:translateX(-50%);display:flex;flex-wrap:wrap;justify-content:center;gap:6px;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:8px 10px;box-shadow:0 8px 30px #000a;z-index:20;width:max-content;max-width:calc(100% - 24px)}
.selbar b{padding:0 8px;font-variant-numeric:tabular-nums}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:16px;align-items:start}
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
dialog.wide{width:min(1100px,94vw);max-height:94vh}
dialog input[type=range]{accent-color:var(--acc)}
.cwipe{position:relative;background:#000;border-radius:8px;overflow:hidden;height:min(60vh,600px)}
.cwipe video{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
#cOld{clip-path:inset(0 calc(100% - var(--cut)) 0 0)}
.cwipe i{position:absolute;top:0;bottom:0;left:var(--cut);width:2px;background:var(--acc)}
.cwipe span{position:absolute;top:8px;left:8px;background:#000a;padding:2px 8px;border-radius:6px;font-size:12px}
.cwipe span:last-child{left:auto;right:8px}
.cjob{padding:8px 0;border-top:1px solid var(--line)}
.clist+.clist{border-top:1px solid var(--line);margin-top:8px;padding-top:8px}
.chead{flex:1 1 260px;display:flex;gap:10px;align-items:center;text-align:left;padding-left:4px;min-width:0;white-space:normal}
.clist>.row:first-child:not(:last-child){margin-bottom:8px}
.chead>i{flex:none;width:7px;height:7px;border:solid currentColor;border-width:0 2px 2px 0;transform:rotate(-45deg);margin:0 4px}
.chead[aria-expanded=true]>i{transform:rotate(45deg)}
.cjob>img{width:72px;height:48px;object-fit:cover;border-radius:6px;background:var(--panel2)}
.cjob>div{flex:1 1 220px;min-width:0;overflow-wrap:anywhere}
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
#vPos{white-space:nowrap}
.vbody{flex:1;display:flex;flex-direction:column;min-height:0}
.stage{flex:1;position:relative;min-width:0;min-height:0;display:flex;align-items:center;justify-content:center}
.stage img,.stage video{max-width:100%;max-height:100%;object-fit:contain}
.stage .blur{position:absolute;inset:0;margin:auto;height:100%;filter:blur(8px);opacity:.6}
.stage>button{position:absolute;top:50%;transform:translateY(-50%);width:46px;height:46px;padding:0;border-radius:50%;font-size:24px;background:#0008;border-color:transparent;z-index:2}
#vPrev{left:12px}#vNext{right:12px}
/* informace pod fotkou: pevna vyska a pevna mista, aby pri listovani nic neskakalo a hodnoty sly porovnat */
#vInfo{height:186px;flex:none;overflow:auto;background:var(--panel);border-top:1px solid var(--line);padding:10px 16px;display:flex;gap:24px}
#vInfo[hidden]{display:none}
#vInfo dl{margin:0}#vInfo dt{color:var(--dim);font-size:12px}#vInfo dd{margin:1px 0 0;overflow-wrap:anywhere}
.vfacts{flex:3;min-width:0}.vfacts dl{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:8px 18px}
#vInfo .vfacts dd{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
#vInfo .vfacts dd.old{color:var(--dim);font-size:13px}#vInfo .vfacts dd.diff{color:var(--acc)}
.vfacts em{font-style:normal;font-weight:600;color:var(--ok)}
.vpin{margin-top:9px;display:flex;gap:8px;align-items:center;font-size:13px;color:var(--dim)}.vpin button{padding:2px 10px;font-size:13px;flex:none}
.vpin span{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.vmore{flex:2;min-width:0;overflow:auto}.vmore dt:not(:first-child){margin-top:9px}
a{color:var(--link)}
#toasts{position:fixed;right:18px;bottom:120px;z-index:100;display:flex;flex-direction:column;gap:8px;align-items:flex-end}
.toast{background:#262b36;border:1px solid var(--line);border-radius:10px;padding:10px 14px;box-shadow:0 6px 24px #0009;display:flex;gap:12px;align-items:center;max-width:90vw}
.toast.err{background:#4a1f27;border-color:#7d3440}
::-webkit-scrollbar{width:11px;height:11px}
::-webkit-scrollbar-thumb{background:#353b49;border-radius:6px;border:3px solid var(--bg)}
.cell .keep{position:absolute;left:36px;top:8px;background:var(--ok);color:#06251a;border-radius:5px;padding:1px 6px;font-size:11px;font-weight:600}
.cell .flaw{position:absolute;left:8px;top:34px;background:#000a;color:#ffc9ce;border-radius:5px;padding:1px 6px;font-size:11px}
.cell .when{color:var(--txt)}
.cleanup .gh button{opacity:1}
#cScanBox{margin-left:auto;display:flex;gap:9px;align-items:center;font-variant-numeric:tabular-nums}
#cScanBox .bar{width:110px;margin:0}
#cTabs{display:none}
.tools button.on{border-color:var(--acc);color:var(--acc)}
#chips{flex:none;display:flex;gap:6px;flex-wrap:wrap;padding:8px 16px;border-bottom:1px solid var(--line)}
#chips button,.opts button{border-radius:99px;padding:3px 11px;font-size:13px}
#chips button::after{content:" ✕";color:var(--dim)}
#chips button.clear{background:none;border-color:transparent;color:var(--link)}#chips button.clear::after{content:""}
.mid{flex:1;min-height:0;display:flex}
#filt{width:310px;flex:none;overflow:auto;background:var(--panel);border-left:1px solid var(--line);padding:4px 16px 24px}
#filt h2{font-size:13px;margin:18px 0 8px;display:flex;align-items:center;gap:8px}
#filt h2 button{margin-left:auto;padding:1px 9px;font-size:12px;font-weight:400}
#filt input:not([type=checkbox]),#filt select{width:100%;padding:5px 9px;margin-bottom:8px}
#filt .fbar{display:none}
#filt .two{display:grid;grid-template-columns:1fr 1fr;gap:8px}
#filt .two label{font-size:12px;color:var(--dim)}
.opts{display:flex;flex-wrap:wrap;gap:6px}
.opts button{white-space:normal;text-align:left}
.opts button.on{background:var(--acc);color:#1a1300;border-color:transparent}
.opts button span{opacity:.65;font-size:12px;margin-left:4px;font-variant-numeric:tabular-nums}
#map{position:absolute;inset:0;overflow:hidden;background:#0a1420;cursor:grab;touch-action:none}
#map.drag{cursor:grabbing}
#map canvas{position:absolute;inset:0;width:100%;height:100%}
#tiles{position:absolute;inset:0;filter:invert(1) hue-rotate(180deg) brightness(.92) contrast(.9)}
#tiles img{position:absolute;opacity:0;transition:opacity .2s}#tiles img.ld{opacity:1}
#pins{position:absolute;inset:0;pointer-events:none}
.pin{position:absolute;width:54px;height:54px;margin:-27px 0 0 -27px;padding:0;border:2px solid #fff;border-radius:10px;background:var(--panel2);pointer-events:auto;box-shadow:0 2px 10px #000a}
.pin:hover{z-index:3;border-color:var(--acc);background:var(--panel2)}
.pin img{width:100%;height:100%;object-fit:cover;border-radius:7px;display:block}
.pin b{position:absolute;right:-9px;top:-10px;background:var(--acc);color:#1a1300;border-radius:99px;font-size:11px;padding:1px 6px;font-variant-numeric:tabular-nums}
.pin span{position:absolute;left:50%;top:56px;transform:translateX(-50%);font-size:11px;color:#fff;text-shadow:0 0 3px #000,0 0 3px #000,0 0 5px #000;max-width:110px;overflow:hidden;text-overflow:ellipsis}
.mapui{position:absolute;z-index:5;display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.mapui.a{right:14px;top:14px;flex-direction:column}.mapui.a button{width:38px;height:38px;padding:0;font-size:19px}
.mapui.b{left:14px;bottom:14px}
#mapCredit{position:absolute;right:0;bottom:0;z-index:5;font-size:11px;background:#000a;padding:2px 8px;color:var(--dim)}
.sect{font-size:15px;margin:28px 0 6px}.sect+p{margin:0 0 14px}
.tile .q{color:var(--acc)}
.tile.on .ph{box-shadow:0 0 0 3px var(--acc)}
.tiles.wide{grid-template-columns:repeat(auto-fill,minmax(230px,1fr))}.tiles.wide .ph{aspect-ratio:3/2}
.faces{display:grid;grid-template-columns:repeat(auto-fill,minmax(84px,1fr));gap:8px;max-height:44vh;overflow:auto;margin-top:12px;padding:3px}
.faces button{padding:0;border:0;border-radius:10px;overflow:hidden;aspect-ratio:1;position:relative;opacity:.35}
.faces.pick button{opacity:1}
.faces.big{grid-template-columns:repeat(auto-fill,minmax(120px,1fr))}.faces.big img{display:block;width:100%;height:100%;object-fit:cover}
.faces button.on{opacity:1;box-shadow:0 0 0 2px var(--acc)}
.faces button .yr{width:auto;height:auto;position:absolute;left:4px;bottom:3px;font-style:normal;font-size:11px;background:#000b;border-radius:5px;padding:0 5px}
.faces button em{position:absolute;right:4px;bottom:3px;font-style:normal;font-size:11px;background:#000b;border-radius:5px;padding:0 5px}
.crop{display:block;position:relative;width:100%;height:100%;overflow:hidden;background:var(--panel2)}
.crop img{position:absolute;max-width:none}
.vfaces{display:flex;flex-wrap:wrap;gap:8px;margin-top:6px}
.vfaces button{width:76px;padding:0;background:none;border:0;font-size:12px;white-space:normal;overflow-wrap:anywhere}
.vmarks{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.vmarks span{display:inline-flex;align-items:center;gap:4px;padding-left:10px;border-radius:16px;background:#fff2}
.vmarks span button{background:none;border:0;padding:4px 9px}
.vfaces .crop{width:56px;height:56px;border-radius:50%;margin:0 auto 4px}
/* prohlizec: ikony, otaceni */
#title{flex-shrink:0;max-width:30vw}
.vtop button,#actions button:has(svg){display:inline-flex;align-items:center;gap:7px}.vtop button svg.i{flex:none}#actions svg.i{width:15px;height:15px}
.vtop button.on{color:var(--acc)}.vtop button.fill svg{fill:currentColor}
.stage{overflow:hidden}.stage img.hi{position:relative;transition:transform .25s}
@media(max-width:1500px){.vtop button span{display:none}}
/* promitani */
#show{position:fixed;inset:0;background:#000;z-index:80;overflow:hidden;cursor:none}
#show.ui{cursor:default}
.slide{position:absolute;inset:0;opacity:0;transition:opacity 1.1s}
.slide.in{opacity:1}
.slide .back{position:absolute;inset:-60px;width:calc(100% + 120px);height:calc(100% + 120px);object-fit:cover;filter:blur(36px) brightness(.38)}
.slide .pic{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
.slide img.pic{animation:drift var(--t,8s) linear forwards}
#show.pause .pic{animation-play-state:paused}
@keyframes drift{to{transform:scale(1.045)}}
#sCap{position:absolute;left:34px;bottom:30px;max-width:60%;text-shadow:0 1px 8px #000,0 0 2px #000;pointer-events:none}
#sCap b{display:block;font-size:22px;font-weight:600}#sCap span{color:#ffffffd0}
#sBar{position:absolute;right:26px;bottom:24px;display:flex;gap:6px;align-items:center;background:#15171dd9;border:1px solid var(--line);border-radius:12px;padding:7px;opacity:0;transition:opacity .3s}
#show.ui #sBar{opacity:1}
#sBar button{display:flex;padding:8px;background:none;border-color:transparent}#sBar button:hover{background:var(--panel2)}#sBar button.on{color:var(--acc)}
#sBar span{padding:0 6px;color:var(--dim);font-variant-numeric:tabular-nums}
/* doladeni vzhledu */
button{transition:background .15s,border-color .15s,color .15s}
select{appearance:none;padding-right:30px;background:var(--panel2) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='12' fill='none' stroke='%239aa1b1' stroke-width='1.8' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='M2.500 4.500L6 8l3.500-3.500'/%3E%3C/svg%3E") no-repeat right 10px center;cursor:pointer}
select:hover{border-color:#3d4354}
input::placeholder{color:#7f8798}
.nav a{transition:background .15s,color .15s;margin-bottom:1px}
.nav a.on{font-weight:600}
.nav a{position:relative}.nav a[href="#cleanup"]{margin-top:17px}
.nav a[href="#cleanup"]::before{content:"";position:absolute;left:11px;right:11px;top:-9px;border-top:1px solid var(--line)}
.cell img{transition:opacity .2s,transform .35s}
.cell:hover img.ld{transform:scale(1.035)}
.cell::after{content:"";position:absolute;inset:0;pointer-events:none;opacity:0;transition:opacity .2s;background:linear-gradient(#0007,transparent 38%)}
.cell:hover::after,body.sel .cell::after{opacity:1}
.cell .chk,.cell .fav,.cell .tag{z-index:1}
.tile .ph{transition:box-shadow .2s}.tile .ph img{transition:transform .35s}
.tile:hover .ph img{transform:scale(1.04)}
.tiles{gap:20px 16px}
.selbar,dialog{box-shadow:0 12px 44px #000b}
@media(prefers-reduced-motion:reduce){.slide img.pic{animation:none}.cell:hover img.ld,.tile:hover .ph img{transform:none}}
@media(max-width:760px){
  #filt{position:absolute;right:0;top:0;bottom:0;z-index:30;width:min(310px,100%)}
  /* panel tu zakryva i tlacitko, kterym se otevrel */
  #filt{padding-top:0}#filt .fbar{display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:2;margin:0 -16px;padding:10px 16px;background:var(--panel);border-bottom:1px solid var(--line)}
  #filt .fbar button{padding:8px 16px}
  .side{width:56px}.brand span,.nav a span,.nav .badge,.foot span:not(.dot){display:none}
  #user{margin:0 4px 6px;padding:5px 2px;font-size:11px;background-image:none}
  .brand{justify-content:center;padding-inline:0}
  #vInfo{height:42vh;flex-direction:column;gap:12px}.vfacts,.vmore{flex:none;overflow:visible}.vfacts dl{grid-template-columns:repeat(2,minmax(0,1fr))}
  .nav{padding-inline:4px}.foot{padding:9px 4px;text-align:center}
  .nav .badge.wait:not(:empty){display:block;position:absolute;right:1px;top:2px;padding:0 5px;font-size:10px}
  .tabs{padding:0 6px;gap:0}.tabs a{padding:9px 5px 7px;font-size:12.5px;gap:4px}.tabs .badge{font-size:11px}.tabs .badge.wait:not(:empty){padding:0 5px}
  /* tlacitka a filtry v jednom radku, ktery jde posouvat prstem, at na fotky zbyde misto */
  .top{flex-wrap:wrap;gap:6px 10px;padding:8px 12px}#title{flex:0 1 auto;max-width:none;min-width:0}#sub{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:0;flex:1 1 0}.top .sp{display:none}
  #syncBtn,#updBtn{padding:5px 9px;font-size:13px;margin-left:auto}#q{order:-2}#fBtn{order:-1}
  #actions{order:9;width:100%}#actions:empty{display:none}
  #actions,.tools,#chips,.selbar{flex-wrap:nowrap;justify-content:flex-start;overflow-x:auto;scrollbar-width:none}
  :is(#actions,.tools,#chips,.selbar)>*{flex:none}:is(#actions,.tools,#chips,.selbar)::-webkit-scrollbar{display:none}
  .tools{padding:8px 12px}.tools input[type=search]{width:210px}
  #tools,#actions{padding-right:30px;mask-image:linear-gradient(to left,transparent,#000 30px)}     /* naznak, ze radek pokracuje */
  /* v Uklidu musi byt videt vsechno, bez filtru se tam nic nenajde */
  #cleanBar>button{display:none}#cTabs{display:block;width:100%}#cleanBar,#cleanFilt{flex-wrap:wrap;gap:7px}
  #cleanFilt>select{flex:1 1 40%;min-width:0;text-overflow:ellipsis}#cleanFilt>.muted{flex:0 0 100%;font-size:12px}#cScanBox{margin-left:0;width:100%;flex-wrap:wrap}#cScanBox .bar{flex:1;width:auto;min-width:30px}#cScanBox:empty{display:none}
  .scroll{padding:12px}#photos{padding:0 46px 0 12px}#years{right:4px}
  .gh{white-space:nowrap;overflow:hidden;font-size:13px}.gh span{font-size:12px}.gh button{position:sticky;right:0;flex:none;margin-left:auto}
  .tiles,.tiles.wide,.tiles.round{grid-template-columns:repeat(auto-fill,minmax(125px,1fr));gap:16px 12px}
  .card{padding:14px}.kv{grid-template-columns:minmax(80px,2fr) 3fr}
  .selbar{bottom:48px;width:calc(100% - 16px);max-width:none}
  #viewer .vtop{flex-wrap:wrap;gap:0;padding:4px 6px}#viewer .vtop .sp{order:1;flex:0 0 100%}#viewer .vtop .sp~button{order:2;flex:1;justify-content:center;padding:9px 0}
  #vTitle{flex:1;min-width:0}#vPos{padding-right:8px}.stage>button{width:40px;height:40px}#vPrev{left:4px}#vNext{right:4px}
}
/* bez mysi neni jak na neco najet, proto je videt hned */
@media(hover:none){#years button,#years .yms button{flex-shrink:0;flex-basis:26px;padding:0 6px}.cell .chk,.gh button{opacity:1}.cell .chk::before{content:"";position:absolute;inset:-9px}.cell:hover img.ld,.tile:hover .ph img{transform:none}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<div class="app">
  <aside class="side">
    <div class="brand"><i></i><span>Monument Studio</span></div>
    <select id="user" aria-label="Čí fotky zobrazit" title="Čí fotky zobrazit" hidden></select>
    <nav class="nav" id="nav">
      <a href="#library" title="Knihovna"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="3" width="18" height="18" rx="3"/><path d="M3 16l5-5 5 5 3-3 5 5"/></svg><span>Knihovna</span><em class="badge" id="nLib"></em></a>
      <a href="#map" title="Mapa"><svg class="i" viewBox="0 0 24 24"><path d="M12 21s7-6.200 7-11.500A7 7 0 005 9.500C5 14.800 12 21 12 21z"/><circle cx="12" cy="9.500" r="2.500"/></svg><span>Mapa</span><em class="badge" id="nMap"></em></a>
      <a href="#trips" title="Výlety"><svg class="i" viewBox="0 0 24 24"><rect x="4" y="7" width="16" height="13" rx="2"/><path d="M9 7V4h6v3M4 13h16"/></svg><span>Výlety</span></a>
      <a href="#memories" title="Vzpomínky"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.500 2"/></svg><span>Vzpomínky</span></a>
      <a href="#albums" title="Alba"><svg class="i" viewBox="0 0 24 24"><rect x="3" y="7" width="18" height="14" rx="2"/><path d="M6 3.5h12"/></svg><span>Alba</span><em class="badge" id="nAlb"></em></a>
      <a href="#people" title="Lidé"><svg class="i" viewBox="0 0 24 24"><circle cx="12" cy="8" r="4"/><path d="M4 21c1-5 4-7 8-7s7 2 8 7"/></svg><span>Lidé</span><em class="badge" id="nPpl"></em></a>
      <a href="#favorites" title="Oblíbené"><svg class="i" viewBox="0 0 24 24"><path d="M12 3l2.8 5.8 6.2.9-4.500 4.400 1 6.300L12 17.500l-5.500 2.900 1-6.300L3 9.700l6.200-.9z"/></svg><span>Oblíbené</span><em class="badge" id="nFav"></em></a>
      <a href="#cleanup" title="Úklid"><svg class="i" viewBox="0 0 24 24"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M4 16a1 1 0 01-1-1V5a2 2 0 012-2h10a1 1 0 011 1"/></svg><span>Úklid</span><em class="badge wait" id="nClean"></em></a>
      <a href="#backup" title="Záloha a kopie"><svg class="i" viewBox="0 0 24 24"><path d="M7 18a4.500 4.500 0 01-.5-9A6 6 0 0118 9.500 4.300 4.300 0 0117.500 18"/><path d="M12 20v-8M9 14.500l3-3 3 3"/></svg><span>Záloha a kopie</span><em class="badge wait" id="nBack"></em></a>
      <a href="#settings" title="Nastavení"><svg class="i" viewBox="0 0 24 24"><path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/></svg><span>Nastavení</span></a>
    </nav>
    <div class="foot"><span class="dot" id="dot"></span><span id="conn">Připojuji</span><button class="ghost" id="langBtn" style="margin-left:auto;padding:2px 8px;font-size:12px"></button></div>
  </aside>

  <main class="main">
    <header class="top">
      <button class="ghost" id="back" hidden>← Zpět</button>
      <h1 id="title"></h1><span class="muted" id="sub"></span><span class="sp"></span>
      <span id="actions" class="row"></span>
      <button id="updBtn" class="acc" hidden>Nová verze</button>
      <button id="syncBtn">Synchronizovat</button>
    </header>
    <div class="note" id="note" hidden></div>
    <div class="note" id="guardNote" hidden></div>
    <div class="note" id="nightNote" hidden></div>
    <nav class="tabs" id="tabs" hidden></nav>
    <div class="tools" id="tools">
      <input type="search" id="q" placeholder="Hledat: místo, 10/2021, osoba, název" aria-label="Hledat">
      <select id="fSort" aria-label="Řazení"><option value="new">Nejnovější první</option><option value="old">Nejstarší první</option></select>
      <select id="fType" aria-label="Typ"><option value="">Fotky i videa</option><option value="p">Jen fotky</option><option value="v">Jen videa</option></select>
      <select id="fGroup" aria-label="Seskupení"><option value="d">Po dnech</option><option value="m">Po měsících</option></select>
      <select id="fSize" aria-label="Velikost náhledů"><option value="110">Malé náhledy</option><option value="160">Střední náhledy</option><option value="240">Velké náhledy</option></select>
      <button id="fBtn" aria-expanded="false">Filtry</button>
    </div>
    <div class="tools" id="cleanBar" hidden></div>
    <div class="tools" id="cleanFilt" hidden></div>
    <div id="chips" hidden></div>
    <div id="offers" hidden></div>
    <div class="mid"><div class="wrap">
      <div class="scroll" id="photos" tabindex="-1"><div id="canvas"></div></div>
      <div id="years"></div>
      <div class="scroll" id="page" hidden></div>
      <div id="map" hidden><canvas id="world"></canvas><div id="tiles"></div><div id="pins"></div>
        <div class="mapui a"><button id="mIn" aria-label="Přiblížit">+</button><button id="mOut" aria-label="Oddálit">−</button><button id="mFit" aria-label="Zobrazit všechny fotky" title="Zobrazit všechny fotky">⤢</button></div>
        <div class="mapui b"><button class="acc" id="mShow"></button><button id="mTiles"></button></div>
        <div id="mapCredit"></div></div>
    </div><aside id="filt" aria-label="Filtry" hidden></aside></div>
    <div class="selbar" id="selbar" hidden></div>
    <footer id="work"><div id="wkMore" hidden></div><button id="wkBar" aria-expanded="false" aria-controls="wkMore"><i id="wkDot"></i><span id="wkText">Připojuji</span><span id="wkProg" hidden><i></i></span><span id="wkWait"></span><span id="wkArrow" aria-hidden="true">▴</span></button></footer>
  </main>
</div>

<div id="viewer" hidden>
  <div class="vtop">
    <button class="ghost" id="vClose">✕ Zavřít</button><b id="vTitle"></b><span class="sp"></span>
    <span class="muted" id="vPos"></span>
    <button class="ghost" id="vSel"></button><button class="ghost" id="vRotL"></button><button class="ghost" id="vRotR"></button><button class="ghost" id="vEdit"></button><button class="ghost" id="vFix"></button><button class="ghost" id="vPlay"></button>
    <button class="ghost" id="vFav"></button><button class="ghost" id="vAlb"></button>
    <button class="ghost" id="vDl"></button><button class="ghost" id="vDel"></button><button class="ghost" id="vPurge"></button>
    <button class="ghost" id="vInf"></button>
  </div>
  <div class="vbody"><div class="stage"><button id="vPrev" aria-label="Předchozí">‹</button><div id="vMedia" style="display:contents"></div><button id="vNext" aria-label="Další">›</button></div><aside id="vInfo" hidden></aside></div>
</div>
<div id="show" hidden>
  <div id="sStage"></div>
  <div id="sCap"><b id="sTitle"></b><span id="sText"></span></div>
  <div id="sBar"><button id="sPrev"></button><button id="sPause"></button><button id="sNext"></button><span id="sPos"></span>
    <select id="sSec" aria-label="Délka snímku"><option value="3">3 s</option><option value="5">5 s</option><option value="8">8 s</option><option value="15">15 s</option></select>
    <button id="sMix"></button><button id="sEnd"></button></div>
</div>
<dialog id="dlg"></dialog>
<div id="toasts" role="status"></div>

<script>
"use strict";
const $=s=>document.querySelector(s);
const REMOTE=document.body.classList.contains('remote');      // stranka otevrena z jineho zarizeni, viz web_access.py
/* ---- zaznam chyb: stranka je posila Studiu, ktere je zapise do logs/studio.log ---- */
const PLOG=[],OPEN=new Map();let plogT=0;
function pageLog(text){if(PLOG.length<50)PLOG.push({text:String(text).slice(0,1500),at:location.hash.slice(1),t:Date.now()});plogT=plogT||setTimeout(plogSend,1500);}
async function plogSend(){
  const out=PLOG.splice(0,20);
  try{const r=await fetch('/api/log',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({items:out.map(x=>({text:x.text,at:x.at,ago:Math.round((Date.now()-x.t)/1000)}))})});if(!r.ok)throw 0;}
  catch(e){PLOG.unshift(...out);}
  plogT=PLOG.length?setTimeout(plogSend,15000):0;
}
const errText=e=>e&&e.stack?(e.stack.includes(e.message)?e.stack:e+' '+e.stack):String(e);
addEventListener('error',e=>{
  if(e.target.tagName==='SCRIPT')pageLog('script not loaded: '+e.target.getAttribute('src'));
  else if(e.message&&!e.message.includes('ResizeObserver'))pageLog('page error: '+(e.error?errText(e.error):e.message)+' '+e.lineno+':'+e.colno);
},true);
addEventListener('unhandledrejection',e=>pageLog('unhandled: '+errText(e.reason)));
try{new PerformanceObserver(l=>l.getEntries().forEach(x=>{if(x.duration>1000)pageLog('page was frozen for '+(x.duration/1000).toFixed(1)+' s');})).observe({type:'longtask'});}catch(e){}
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
/* ---- jazyk (cestina + anglictina) ---- */
const LANG=(()=>{try{const s=localStorage.getItem('lang');if(s==='cs'||s==='en')return s;}catch(e){}return (navigator.language||'').toLowerCase().startsWith('cs')?'cs':'en';})();
const LOC=LANG==='cs'?'cs-CZ':'en-US';
document.documentElement.lang=LANG;
/* EN = preklad; klicem je cesky zdrojovy text. V ceskem rezimu je mapa prazdna a vse zustava cesky. */
const EN={
'Knihovna':'Library','Mapa':'Map','Výlety':'Trips','Vzpomínky':'Memories','Alba':'Albums','Lidé':'People',
'Oblíbené':'Favorites','Koš':'Trash','Zařízení':'Device','Nastavení':'Settings','Připojuji':'Connecting',
'← Zpět':'← Back','Synchronizovat':'Sync','Synchronizuji':'Syncing…',
'Pozastavuji':'Pausing','Monument neodpovídá, zkouším to znovu':'The Monument is not responding, trying again',
'Čí fotky zobrazit':'Whose photos to show','Všichni uživatelé':'All users','Všichni':'All','Uživatel {0}':'User {0}','(ty)':'(you)',
'Od tohohle uživatele tu nic není.':'Nothing here from this user.',
'Studio ukazuje jen tvůj koš. Koš jiného uživatele je vidět jen z jeho účtu.':'Studio only shows your own trash. Another user\'s trash is visible only from their account.',
'Uklízet jde jen vlastní fotky. Přepni nahoře v menu na sebe.':'Only your own photos can be cleaned up. Switch to yourself at the top of the menu.',
'Hledat: místo, 10/2021, osoba, název':'Search: place, 10/2021, person, name','Hledat':'Search',
'Řazení':'Sorting','Typ':'Type','Seskupení':'Grouping','Velikost náhledů':'Thumbnail size',
'Nejnovější první':'Newest first','Nejstarší první':'Oldest first','Fotky i videa':'Photos and videos',
'Jen fotky':'Photos only','Jen videa':'Videos only','Po dnech':'By day','Po měsících':'By month',
'Malé náhledy':'Small thumbnails','Střední náhledy':'Medium thumbnails','Velké náhledy':'Large thumbnails',
'Filtry':'Filters','Přiblížit':'Zoom in','Oddálit':'Zoom out','Zobrazit všechny fotky':'Show all photos',
'✕ Zavřít':'✕ Close','Zvětšit':'Enlarge','Vybrat fotku':'Select photo','Vybraná':'Selected','Do alba':'To album','Stáhnout originál':'Download original','Do koše':'To trash',
'Informace':'Info','Otočit doleva':'Rotate left','Otočit doprava':'Rotate right','Otočení je uložené.':'Rotation saved.','Otočení se nepodařilo uložit.':'The rotation could not be saved.',
'Otočit jde jen vlastní fotky':'You can only rotate your own photos','Otočit jde jen fotka z knihovny':'Only photos in the library can be rotated','Tenhle formát fotky neumím otočit':'This photo format cannot be rotated',
'Monument místo původní fotky vydává její upravenou kopii. Otočila by se podruhé, proto jsem s ní nic neudělal.':'The Monument returns the edited copy instead of the original photo. It would be rotated twice, so I left it alone.',
'Fotka je upravená v mobilu (ořez, filtr). Otočením by se ta úprava ztratila, otoč ji v mobilu.':'This photo was edited on the phone (crop, filter). Rotating it here would lose that edit, so rotate it on the phone.',
'Originál fotky se nepodařilo stáhnout ze zařízení':'The original photo could not be downloaded from the device','Fotka je na otočení moc velká.':'The photo is too large to rotate.',
'Promítat':'Slideshow','Pozastavit':'Pause','Pokračovat':'Resume','Zamíchat':'Shuffle','Ukončit promítání':'End slideshow','Délka snímku':'Seconds per slide','Není co promítat.':'There is nothing to show.','Fotky se nepodařilo načíst.':'The photos could not be loaded.',
'Předchozí':'Previous','Další':'Next','Export':'Export',
'Monument Studio neodpovídá. Běží ještě jeho okno?':'Monument Studio is not responding. Is its window still open?',
'Vrátit':'Undo','Zrušit':'Cancel','Název alba':'Album name','Nepojmenovaný člověk':'Unnamed person',
'Stahuji seznam fotek ze zařízení. U velké knihovny to poprvé trvá několik minut.':'Downloading the photo list from the device. On a large library this takes a few minutes the first time.',
'Nejdřív vyplň připojení k zařízení.':'First fill in the connection to the device.','Appce v telefonu může Studio upravovat fotky i bez Monumentu, stačí ji v nastavení připojit.':'Studio can edit photos for the app on your phone without a Monument too, just connect it in the settings.','Otevřít nastavení':'Open settings',
'Bez data':'No date','Vybrat vše':'Select all','Vybrat nezkopírované':'Select not copied yet','Už mám':'Have it','Tuhle fotku už máš ve své knihovně':'You already have this photo in your library',
'Skrýt zkopírované ({0})':'Hide copied ({0})','Zobrazit i zkopírované ({0})':'Show copied too ({0})','Všechno, co tu je, už máš zkopírované.':'You have already copied everything here.',
'Zrušit výběr':'Clear selection','Zrušit filtry':'Clear filters',
'Nic takového v knihovně není. Zkus jiné slovo nebo jen rok.':'Nothing like that in the library. Try another word or just a year.',
'Album je prázdné. Vyber fotky v knihovně a dej „Do alba“.':'The album is empty. Select photos in the library and use “To album”.',
'Zatím žádné oblíbené.':'No favorites yet.','Koš je prázdný.':'Trash is empty.',
'V tyhle dny se v minulých letech nefotilo.':'Nothing was taken on these days in past years.','Filtru nic neodpovídá.':'Nothing matches the filter.',
'Jsou na ní známí lidé':'Has known people','Není v žádném albu':'Not in any album','Bez polohy':'No location','Skrýt duplicity':'Hide duplicates',
'Vlastník':'Owner','Výřez mapy':'Map area','Najít další':'Find more','Uložené filtry':'Saved filters','Uložit současný':'Save current',
'Uložit filtr':'Save filter','Uložit':'Save','Název filtru':'Filter name','Období':'Period','Kdokoli z nich':'Any of them','Všichni najednou':'All together',
'Od':'From','Do':'To','Místo':'Place','Všechny země':'All countries','Země':'Country','Obec nebo oblast':'Town or area',
'Co je na fotce':"What's in the photo",'Fotoaparát':'Camera','Všichni':'Everyone','Spolu s':'Together with','Nepojmenovaný':'Unnamed',
'Vypnout podrobnou mapu':'Turn off detailed map','Zapnout podrobnou mapu':'Turn on detailed map','Zapnout':'Turn on',
'přispěvatelé OpenStreetMap':'OpenStreetMap contributors','Obrysy států: Natural Earth. Mapa nic neposílá na internet.':'Country outlines: Natural Earth. The map sends nothing to the internet.',
'Zapnout podrobnou mapu?':'Turn on the detailed map?','Mapový podklad se stáhne ze serverů OpenStreetMap. Ty uvidí tvoji IP adresu a která místa mapy si prohlížíš. Fotky, jména ani přesné polohy fotek se neposílají. Stažené části zůstanou 30 dní na tomto počítači.':'The map background is downloaded from OpenStreetMap servers. They see your IP address and which map areas you view. No photos, names or photo locations are sent. Downloaded parts stay on this computer for 30 days.',
'Hledám výlety':'Finding trips','Výlety se nepodařilo načíst.':'Trips could not be loaded.','Výlet':'Trip','Neznámé místo':'Unknown place',
'Dny, kdy se fotilo víc než 30 km od místa, kde ten rok fotíte nejčastěji.':'Days spent more than 30 km from where you take most photos that year.',
'Z polohy fotek se žádný výlet poznat nedá.':'No trip can be detected from photo locations.',
'Na mapě':'On the map','Vytvořit album':'Create album','Nové album z výletu':'New album from trip','Vytvořit':'Create',
'Dnes':'Today','← Den zpět':'← Day back','Den dopředu →':'Day forward →',
'Obnovit':'Restore','Obnoveno':'Restored','Odebrat z alba':'Remove from album','Nastavit jako obal':'Set as cover','Obal alba je nastavený':'Album cover set',
'Tenhle člověk to není':'This is not this person','Odebrat fotky od člověka?':'Remove photos from this person?','Odebrat':'Remove','Odebráno od člověka':'Removed from person',
'Nastavit jako fotku osoby':'Set as profile photo','Fotka osoby je změněná':'Profile photo changed','Změnit fotku':'Change photo',
'Klikni na fotku, která má osobu zastupovat. Nahoře jsou ty, kde je sama.':'Click the photo that should represent this person. Photos where they are alone come first.','Žádná fotka s touhle osobou tu není.':'There is no photo of this person here.',
'Klikni na fotku, která má výlet zastupovat.':'Click the photo that should represent this trip.','Fotka':'Photo','Nahoře jsou oblíbené.':'Favorites come first.','Fotka výletu je změněná':'Trip photo changed',
'Na fotce je i…':'Also in the photo…','Na fotkách je i…':'Also in the photos…','Přidat':'Add','Pro lidi, jejichž obličej Monument nenašel. Uvidíš je ve Studiu a v appce Domácí fotky, v oficiální appce ne.':'For people whose face the Monument did not find. You see them in Studio and in the Home Photos app, not in the official app.','Tohle jméno mezi lidmi není. Nového člověka jde založit jen z obličeje.':'This name is not among people. A new person can only be made from a face.','Tenhle člověk už mezi lidmi není':'This person is no longer among people','Soubor marks.json je poškozený, lidi teď nejde přidat':'The file marks.json is damaged, people cannot be added now',
 'Nastavit jako fotku výletu':'Set as trip photo','Tahle fotka už ve výletu není':'This photo is no longer part of the trip','Soubor covers.json je poškozený, výlety nejde upravit':'The file covers.json is damaged, trips cannot be changed',
'Tenhle výlet už tu není, načti stránku znovu':'This trip is no longer here, reload the page','Přejmenovat výlet':'Rename trip','Název výletu':'Trip name','Výlet je přejmenovaný':'Trip renamed','Vrátit původní název':'Restore the original name','Výlet má zase původní název':'The trip has its original name again',
'Zamítnuté obličeje':'Rejected faces','Zamítnuté obličeje ({0})':'Rejected faces ({0})','Vyber obličeje, které patří jednomu člověku, a napiš jeho jméno.':'Select the faces that belong to one person and type their name.',
'Osoba je založená jen s prvním obličejem, ostatní přidej znovu pod stejným jménem':'The person was created with the first face only, add the others again under the same name',
'Jméno je uložené, ale fotku osoby se nepodařilo nastavit. Vyber ji na stránce osoby přes Změnit fotku':'The name is saved, but the profile photo could not be set. Pick it on the person page with Change photo',
'Jméno je uložené, ale zamítnuté obličeje si zařízení nezapamatovalo':'The name is saved, but the device did not remember the rejected faces',
'Vyber aspoň jeden obličej.':'Select at least one face.','Žádné zamítnuté obličeje tu nejsou.':'There are no rejected faces.','Zrušit oblíbené':'Remove from favorites',
'Odebráno z oblíbených':'Removed from favorites','Přidáno do oblíbených':'Added to favorites',
'Ještě dobíhá předchozí změna.':'The previous change is still finishing.','Zařízení změnu ještě zpracovává, objeví se za chvíli.':'The device is still processing the change, it will show up shortly.',
'Odebráno z alba':'Removed from album','Vráceno do alba':'Returned to album','Přesunout do koše?':'Move to trash?',
' Výběr obsahuje fotky jiného uživatele, ty zařízení nejspíš smazat nedovolí.':' The selection contains another user\'s photos, which the device probably will not let you delete.',
'Přesunuto do koše':'Moved to trash','Přidat do alba':'Add to album','Najít album nebo napsat název nového':'Find an album or type a new name',
'Album':'Album','Všechno už v albu je.':'Everything is already in the album.',
'Podle nejnovější fotky':'By newest photo','Podle názvu':'By name','Podle vytvoření':'By date created','Podle počtu fotek':'By photo count',
'Řazení alb':'Album sorting','Nezobrazovat skrytá':'Hide hidden','Nové album':'New album',
'Na zařízení není žádné album. Vyber fotky v knihovně a dej „Do alba“, nebo založ prázdné tlačítkem Nové album.':'There is no album on the device. Select photos in the library and use “To album”, or create an empty one with New album.',
'Přejmenovat':'Rename','Přejmenovat album':'Rename album','Album je přejmenované':'Album renamed','Smazat':'Delete',
'Album zmizí ze zařízení. Fotky z něj zůstanou v knihovně a album půjde obnovit přes Alba → Smazaná.':'The album is removed from the device. Its photos stay in the library and you can restore the album under Albums → Deleted.',
'Smazaná alba':'Deleted albums','Smazaná ({0})':'Deleted ({0})','Obnovit album':'Restore album','Album {0} je obnovené':'Album {0} restored',
'Žádné smazané album s fotkami tu není.':'There are no deleted albums with photos.',
'Alba, která už na zařízení nejsou. Obnovení založí nové album se stejným názvem a fotkami, které jsou pořád v knihovně.':'Albums that are no longer on the device. Restoring creates a new album with the same name and the photos that are still in the library.',
'Smazat album':'Delete album','Album je smazané':'Album deleted',
'Zrušit slučování':'Cancel merging','Sloučit osoby':'Merge people','Všechny jejich fotky budou patřit jednomu člověku. Zařízení neumí sloučení vrátit.':'All their photos will belong to one person. The device cannot undo a merge.',
'Zůstane jméno':'Keep the name','Sloučit':'Merge','Osoby jsou sloučené':'People merged','Aspoň jeden z vybraných musí mít jméno. Nejdřív někoho pojmenuj.':'At least one of the selected must have a name. Name someone first.',
'Klikni na všechny dlaždice, které patří jednomu člověku.':'Click all the tiles that belong to one person.','Kdo je to?':'Who is this?',
'Klikni a napiš jméno. Když napíšeš jméno, které už mezi lidmi je, fotky se přidají k té osobě.':'Click and type a name. If you type a name that already exists, the photos are added to that person.',
'Zařízení zatím nikoho nerozpoznalo.':'The device has not recognized anyone yet.','Tady už není co potvrzovat.':'There is nothing left to confirm here.',
'Jméno':'Name','Založí se nový člověk {0}.':'A new person {0} will be created.','Klikni na obličeje, které sem nepatří.':'Click the faces that do not belong here.','Obličej':'Face',
'Neznám, smazat skupinu':'Unknown, delete group','Zobrazit fotky':'Show photos','Pojmenovat':'Name','Potvrdit':'Confirm','Uloženo':'Saved',
'Nech vybraný aspoň jeden obličej, nebo dej Neznám.':'Keep at least one face selected, or choose Unknown.','Neznám, už nenabízet':'Unknown, stop offering','Znovu nabízet':'Offer again',
'Nikdo z nich to není':'None of them','Neznámí lidé':'Unknown people','Neznámí lidé ({0})':'Unknown people ({0})','Zpět na lidi':'Back to people','Skupina se už nebude nabízet':'The group will not be offered again','Skupina se zase nabízí':'The group is offered again',
'Skupiny, u kterých padlo „Neznám“. Když některou klikneš, můžeš ji pojmenovat nebo zase nabízet.':'Groups you marked as unknown. Click one to name it or to have it offered again.','Tahle skupina už neexistuje':'This group no longer exists',
'Zařízení odmítnutí nepřijalo, pamatuje si ho ale Studio':'The device did not accept the rejection, but Studio remembers it','Soubor hidden.json je poškozený, odmítnutí si teď nejde zapamatovat':'The file hidden.json is damaged, rejections cannot be remembered now',
'Smazat skupinu obličejů?':'Delete this group of faces?',
'Zrušit osobu':'Remove person','Smazat skupinu':'Delete group','Osoba je zrušená':'Person removed','Skupina je smazaná':'Group deleted',
'Společné fotky':'Together with','Přejmenovat osobu':'Rename person','Osoba je přejmenovaná':'Person renamed',
'Video nejde přehrát. Zkus stáhnout originál.':'The video cannot be played. Try downloading the original.','Velký náhled se nepodařilo načíst.':'The large preview could not be loaded.',
'Soubor':'File','Rozměry a velikost':'Dimensions and size','Datum':'Date','Neznámé':'Unknown',' (podle názvu souboru)':' (from file name)',
'Ukázat na mapě':'Show on map','Expozice':'Exposure','Na fotce je':'In the photo',
'Stáhne originály v plné kvalitě na tento počítač. Soubory, které už ve složce jsou, přeskočí.':'Downloads the originals in full quality to this computer. Files already in the folder are skipped.',
'Vybrat složku':'Choose a folder','Vybrat':'Choose','O úroveň výš':'Up one level','Žádné podsložky.':'No subfolders.','Tuhle složku nejde otevřít':'This folder cannot be opened',
'Podsložka':'Subfolder','Žádná':'None','Všechno už ve složce je.':'Everything is already in the folder.','Ke stažení {0}, {1}.':'To download: {0}, {1}.',
'Ve složce už je {0}.':'Already in the folder: {0}.','Volné místo {0}.':'Free space: {0}.','Otevřít složku':'Open folder','Export {0} %':'Export {0} %',
'{0} z {1}':'{0} of {1}','zbývá asi {0} min':'about {0} min left','Hotovo.':'Done.','Když export spustíš znovu, stáhne se jen to, co chybí.':'Run the export again to download only what is missing.',
'Do složky nejde zapisovat':'The folder cannot be written to','Až to bude v pořádku, spusť export znovu, stáhne se jen zbytek.':'Once that is fixed, run the export again, only the rest will be downloaded.','Zařízení neodpovídá':'The device is not responding','soubor nejde uložit pod tímto názvem':'the file cannot be saved under this name',
'Na disku není dost místa':'There is not enough space on the disk','Tenhle disk tu není':'This disk is not available','Ještě běží předchozí export':'The previous export is still running',
'Zadej celou cestu ke složce, třeba D:\\Zaloha':'Enter the full folder path, for example D:\\Backup','Katalog ještě není stažený':'The catalog has not been downloaded yet',
'stahování se přerušilo':'the download was interrupted','zařízení nevrátilo soubor':'the device did not return a file','položka už v katalogu není':'the item is no longer in the catalog',
'Cílová složka':'Target folder','Roztřídit do složek rok a měsíc':'Sort into year and month folders','Exportovat':'Export',
'Zastavit':'Stop','Zavřít okno':'Close window',
'Načítám údaje ze zařízení':'Loading device info','Zařízení teď neodpovídá. Po zapnutí mu trvá několik minut, než naběhne.':'The device is not responding now. After power-on it takes a few minutes to start.',
'Firmware':'Firmware','Kabel':'Cable','Aplikace používá':'App uses','Nepřipojeno':'Not connected','Úložiště':'Storage','Uživatelé':'Users',
'Údržba':'Maintenance','Stáhnout katalog znovu':'Re-download catalog','Restartovat zařízení':'Restart device','Stahuji celý katalog znovu.':'Re-downloading the whole catalog.',
'Restartovat zařízení?':'Restart the device?','Několik minut nebude dostupné.':'It will be unavailable for a few minutes.','Restartovat':'Restart','Zařízení se restartuje.':'The device is restarting.',
'Libovolný GET na zařízení':'Any GET to the device','Odeslat':'Send','Cesta':'Path','Odpověď se zobrazí tady.':'The response shows here.','Čekám na odpověď':'Waiting for a response','(prázdné)':'(empty)',
'Připojení k zařízení':'Connect to the device','IP adresa':'IP address','Port':'Port','Sériové číslo':'Serial number',
'Najít v síti':'Find on network','Uložit a vyzkoušet':'Save and test',
'Záznam chyb':'Error log','Stáhnout záznam':'Download the log',
'Studio si zapisuje chyby, pomalé odpovědi a zaseknutí. Zůstává to jen v tomhle počítači ve složce logs. Když se něco pokazí, stáhni záznam a pošli ho. Klíč k zařízení ani jména lidí v něm nejsou, názvy souborů tam ale být můžou.':'Studio writes down errors, slow answers and freezes. The log stays only on this computer in the logs folder. When something goes wrong, download it and send it. It does not contain the device key or names of people, but it may contain file names.',
'Připojit telefon':'Connect a phone','Zobrazit kód':'Show code','QR kód':'QR code','V appce klepni na Naskenovat kód a namiř na obrazovku.':'In the app, tap Scan code and point it at the screen.',
'Studio v prohlížeči mobilu':'Studio in a phone browser','Tuhle stránku pak otevřeš i v mobilu nebo na jiném počítači, doma nebo přes VPN. Každé zařízení se jednou přihlásí kódem z téhle obrazovky a může skoro všechno co ty tady, i mazat fotky. Klíče a přihlašování dalších zařízení zůstávají jen na tomto počítači. Port na routeru do internetu neotevírej.':'This page then opens on a phone or another computer too, at home or over a VPN. Each device signs in once with a code from this screen and can do almost everything you can here, including deleting photos. Keys and signing in more devices stay on this computer only. Do not open the port to the internet on your router.',
'Adresa':'Address','Povolit přístup z jiných zařízení':'Allow access from other devices','Povolit přístup z jiných zařízení?':'Allow access from other devices?','Přihlásit zařízení':'Sign in a device','přihlášené {0}':'signed in {0}','Odhlásit':'Sign out','Odhlásit zařízení?':'Sign out the device?',
'Studio začne odpovídat i mimo tenhle počítač, ale jen přihlášeným zařízením z domácí sítě a VPN. Windows se může zeptat na povolení, stačí soukromé sítě.':'Studio will also answer outside this computer, but only signed-in devices from the home network and VPN. Windows may ask for permission; private networks are enough.',
'Naskenuj kód fotoaparátem mobilu a otevři odkaz. Prohlížeč napřed varuje, že certifikát nezná: Studio si ho vyrobilo samo. Zvol Rozšířená nastavení a Pokračovat.':'Scan the code with the phone camera and open the link. The browser first warns that it does not know the certificate: Studio made it itself. Choose Advanced and Proceed.',
'Kód platí jen jednou a za 5 minut zmizí. Kdo ho naskenuje, dostane se do Studia.':'The code works once and disappears in 5 minutes. Whoever scans it gets into Studio.','Pro další použití ho bude potřeba znovu přihlásit kódem.':'To use it again you will need to sign it in with a code.',
'Studio z jiného zařízení':'Studio from another device','Připojení k Monumentu, síťová složka a přihlášená zařízení se nastavují jen přímo na počítači se Studiem.':'The connection to the Monument, the network folder and signed-in devices are set only on the computer that runs Studio.',
'Tohle jde jen přímo na počítači se Studiem':'This works only on the computer that runs Studio','Tohle zařízení není přihlášené':'This device is not signed in',
'Soubor web_access.json je poškozený, přístup z jiných zařízení je vypnutý':'The file web_access.json is damaged, access from other devices is off','Nejdřív přístup z jiných zařízení zapni':'Turn on access from other devices first','Přihlášených zařízení už je moc, nějaké nejdřív odhlas':'Too many devices are signed in, sign one out first',
'Studio v telefonu':'Studio on the phone','Appka se může ptát Studia na hledání podle obsahu, nechat si tu opravit fotku, jejíž kopii pak Studio uloží do Monumentu, složit sestřih, který zůstane v tomto počítači a jde stáhnout do telefonu, zmenšit velká videa a předat videa nad 50 MB, a když to v appce zapneš, všechny fotky a videa, která Studio předá Monumentu. Originál zmenšeného videa jde do koše, až když výměnu u toho videa v telefonu potvrdíš. Společné mají i názvy a hlavní fotky výletů a značky „na fotce je i…“, které může appka měnit. Bere si odsud i svou novou verzi. Studio odpovídá spárovaným telefonům v domácí síti, spojení je šifrované a na nic jiného se telefon nedostane. Funguje, jen když je Studio spuštěné.':'The app can ask Studio for content search and have a photo restored here, whose copy Studio then saves to the Monument, have a highlight video made, which stays on this computer and can be downloaded to the phone, have large videos made smaller and hand over videos over 50 MB, or all photos and videos if you turn that on in the app, which Studio passes on to the Monument. The original of a smaller video goes to the trash only after you confirm the replacement of that video on the phone. They also share the names and main photos of trips and the marks of who else is in a photo, which the app can change. The app also takes its new version from here. Studio answers paired phones in the home network, over an encrypted connection, and the phone cannot reach anything else. It works only while Studio is running.',
'Vypnout':'Turn off','Povolit telefonu přístup':'Allow access from a phone','Připojit telefon ke Studiu':'Connect a phone to Studio','Připojit jen pro úpravy fotek':'Connect for photo editing only','jen úpravy fotek':'photo editing only','Dát plný přístup':'Give full access','Omezit na úpravy':'Limit to editing','Dát telefonu plný přístup?':'Give this phone full access?',
'Telefon jen pro úpravy může přes Studio upravovat svoje vlastní fotky a stahovat novou verzi appky. K fotkám v Monumentu se nedostane. Hodí se třeba pro děti.':'A phone connected for editing only can use Studio to edit its own photos and to download new versions of the app. It cannot get to photos on the Monument. Useful for children, for example.',
'Přes Studio pak může hledat v tvých fotkách, stahovat sestřihy a po potvrzení v telefonu i vyměnit video za menší.':'Through Studio it can then search your photos, download highlights and, after a confirmation on the phone, replace a video with a smaller one.',
'naposledy {0}':'last used {0}','připojený {0}':'connected {0}','Odpojit':'Disconnect',
'Povolit telefonu přístup?':'Allow access from a phone?','Studio začne odpovídat spárovaným telefonům v domácí síti. Windows se nejspíš zeptá na povolení, stačí soukromé sítě.':'Studio will start answering paired phones in the home network. Windows will probably ask for permission, private networks are enough.','Povolit':'Allow',
'V appce otevři Záloha (bez Monumentu Více), Připojit Studio, klepni na Naskenovat kód a namiř na obrazovku.':'In the app, open Backup (More without a Monument), Connect Studio, tap Scan code and point it at the screen.','Kód platí jen pro jeden telefon a za 2 minuty zmizí.':'The code works for one phone only and disappears in 2 minutes.',
'Odpojit telefon?':'Disconnect the phone?','Pro další použití ho bude potřeba znovu připojit kódem.':'It will have to be connected with a code again.','Nejdřív připojení telefonu zapni':'Turn on phone access first','Tento počítač není v žádné místní síti':'This computer is not in any local network',
'Telefonů už je připojených moc, nějaký nejdřív odpoj':'Too many phones are connected, disconnect one first','Soubor phones.json je poškozený, připojení telefonu je vypnuté':'The file phones.json is damaged, phone access is off',
'Android appka naskenuje kód z téhle obrazovky a nemusíš nic opisovat.':'The Android app scans a code from this screen, so you do not have to type anything.',
'V kódu je klíč ke všem tvým fotkám. Nefoť ho a neposílej. Za 2 minuty zmizí.':'The code holds the key to all your photos. Do not photograph or share it. It disappears in 2 minutes.',
'Nejdřív ulož připojení k zařízení':'Save the connection to the device first',
'Authorization je klíč k zařízení. Zůstává jen v souboru config.json na tomto počítači.':'Authorization is the key to the device. It stays only in config.json on this computer.',
'Uloženo, vyplň jen při změně':'Saved, fill only to change','Uloženo, zařízení odpovídá.':'Saved, the device responds.','Uloženo, ale zařízení na této adrese neodpovídá.':'Saved, but the device does not respond at this address.',
'Úklid':'Clean-up','Záloha a kopie':'Backup and copies','V tento den':'On this day','Obecné':'General','Téměř stejné':'Near-identical','Série':'Bursts','Rozmazané':'Blurry','Snímky obrazovky':'Screenshots','Největší videa':'Largest videos',
'Nejrozmazanější první':'Blurriest first','Největší první':'Largest first','shodný soubor':'identical file','z různé doby':'different dates','nechat':'keep',
'Vybrat horší':'Select the worse ones','Předvybrat návrhy':'Preselect suggestions',
'Předvybráno: {0}. Zatím se nic nesmazalo, výběr můžeš upravit.':'Preselected: {0}. Nothing is deleted yet, you can adjust the selection.','Z výběru zmizelo, co teď není vidět: {0}.':'Dropped from the selection, because it is now hidden: {0}.',
'Rok':'Year','Měsíc':'Month','Druh skupin':'Kind of groups','Fotky i videa':'Photos and videos','Fotky, nebo videa':'Photos or videos','Všechny roky':'All years','Všechny měsíce':'All months','Co uklidit':'What to clean up','Všechny skupiny':'All groups','Jen se štítkem':'Labelled only','Obličeje posouzené':'Faces judged','Obličeje neposouzené':'Faces not judged',
'podle obličejů':'by faces','obličeje neposouzené':'faces not judged','Skupin: {0}':'Groups: {0}','návrh podle obličejů: {0}':'suggested by faces: {0}',
'obličeje neposouzené, návrh jen podle velikosti a ostrosti: {0}':'faces not judged, suggested only by size and sharpness: {0}','z různé doby, vyber ručně: {0}':'different dates, select by hand: {0}',
'Všechna zařízení':'All devices','Neznámé zařízení':'Unknown device','U většiny videí Monument zařízení nezná. Studio ho pozná podle názvu souboru a podle fotek ze stejné doby.':'The Monument does not know the device for most videos. Studio tells it from the file name and from photos taken around the same time.',
'V tomhle výběru nic není. Zkus jiné období nebo druh skupin.':'Nothing here. Try another period or kind of groups.',
'Označí horší fotky ve skupinách, které teď vidíš. Z různé doby bere jen jisté zmenšené kopie. Oblíbené a fotky v albech vynechá. Nic nesmaže.':'Marks the worse photos in the groups you see now. From different dates it takes only clear smaller copies. Skips favorites and album photos. Deletes nothing.',
'zmenšená kopie':'smaller copy','starší datum':'older date','datum jen tady':'only this one has a date','místo jen tady':'only this one has a place','potvrzený obličej jen tady':'confirmed face only here','Převzít datum':'Take over the date','Větší fotka má datum menší kopie.':'The larger photo now has the date of the smaller copy.',
'Větší fotka nemá správné datum. Dostane ho z menší kopie, a když jí chybí místo, tak i to.':'The larger photo has no correct date. It gets the one from the smaller copy, and the place too if it has none.',
'datum má jen menší kopie, napřed ho převezmi: {0}':'only the smaller copy has a date, take it over first: {0}',
'Označí vše, co teď vidíš, kromě oblíbených a fotek v albech. Nic nesmaže.':'Marks everything you see now except favorites and album photos. Deletes nothing.',
'Není co vybrat.':'There is nothing to select.',
'Nešlo porovnat':'Could not compare','Vynechat':'Leave out','Ukázat':'Show','Všechny fotky jde porovnat.':'All photos can be compared.',
'Vynecháno. Fotky zůstávají v knihovně, Úklid je jen nebude porovnávat.':'Left out. The photos stay in the library, Clean-up just will not compare them.',
'Fotky zůstávají v knihovně, jen je nejde porovnat s ostatními':'The photos stay in the library, they just cannot be compared with the others',
'Monument k ní nemá náhled':'the Monument has no thumbnail for it','náhled nejde přečíst':'the thumbnail cannot be read',
'Porovnání je hotové. Nešlo porovnat: {0}.':'Comparison finished. Could not compare: {0}.','Zařízení neodpovědělo, příště se to zkusí znovu.':'The device did not answer, they will be tried again next time.',
'Pozor, z některých skupin nezůstane žádná fotka (počet skupin: {0}).':'Careful: some groups will have no photo left (groups: {0}).',
'Hledám, co by šlo uklidit':'Looking for things to clean up','Hledání se nepovedlo.':'The search failed.','Žádné snímky obrazovky.':'No screenshots.','Žádná videa.':'No videos.','Žádné další video, které by se vyplatilo zmenšit.':'No other video worth compressing.','Nic k uklizení.':'Nothing to clean up.',
'Nejdřív je potřeba fotky porovnat. Spustíš to tlačítkem Porovnat fotky.':'The photos have to be compared first. Start it with the Compare photos button.',
'Porovnáno {0} z {1}':'Compared {0} of {1}','zbývá asi {0} min':'about {0} min left','Pozastavit':'Pause','Porovnat fotky':'Compare photos','Pokračovat':'Continue',
'Zařízení přestalo posílat náhledy. Porovnávání zkus spustit později.':'The device stopped sending thumbnails. Try comparing again later.',
'Porovnání je hotové, {0} se nepodařilo načíst.':'Comparison finished, {0} could not be loaded.','Porovnání je hotové.':'Comparison finished.',
'Obličeje: {0} z {1}':'Faces: {0} of {1}','Posoudit obličeje':'Judge faces','zavřené oči':'eyes closed','rozmazaný obličej':'blurry face','chybí obličej':'missing face',
'Najde snímky, kde jsou všichni ostří a mají otevřené oči. Při prvním spuštění stáhne model (10 MB), fotky zůstávají v počítači.':'Finds the shots where everyone is sharp and has open eyes. The first run downloads a model (10 MB); photos stay on this computer.',
'Zařízení přestalo posílat fotky. Posouzení zkus spustit později.':'The device stopped sending photos. Try judging again later.',
'Obličeje jsou posouzené, {0} se nepodařilo načíst.':'Faces are judged, {0} could not be loaded.','Obličeje jsou posouzené.':'Faces are judged.',
'Model pro obličeje se nepodařilo stáhnout. Zkontroluj připojení k internetu.':'The face model could not be downloaded. Check the internet connection.',
'Stažený model pro obličeje je poškozený, zkus to znovu.':'The downloaded face model is damaged, try again.',
'Studio neběží':'Studio not running','Prázdné':'Empty',
'Chyba {0}':'Error {0}',' · {0} nemá polohu':' · {0} without location',
'Náhled není k dispozici: {0}':'Preview not available: {0}',
'Filtry ({0})':'Filters ({0})','od {0}':'from {0}','do {0}':'to {0}','a dalších {0}':'and {0} more',
'Smazat filtr {0}':'Delete filter {0}','Zobrazit {0} z výřezu':'Show {0} in view','Bez názvu':'Untitled',
'Vzpomínky na {0}':'Memories of {0}','Album {0} je vytvořené':'Album {0} created','Přidáno do alba {0}':'Added to album {0}',
'Vybráno {0}':'Selected {0}','Není to {0}':'Not {0}',
'{0} už nebude patřit k {1}. Fotky v knihovně zůstanou. Zpátky je jde přidat jen po jedné.':'{0} will no longer belong to {1}. The photos stay in the library. They can be added back only one at a time.',
'téhle skupině':'this group','Přesune se {0}. Z koše je jde obnovit.':'{0} will be moved. You can restore them from the trash.',
'Skrytá ({0})':'Hidden ({0})','skryté':'hidden','Smazat album {0}?':'Delete album {0}?',
'Sloučit vybrané ({0})':'Merge selected ({0})','Sloučit {0}?':'Merge {0}?','{0} ke kontrole':'{0} to review',
'Zařízení našlo {0} podobných obličejů. Klikni a napiš jméno. Když napíšeš jméno, které už mezi lidmi je, fotky se přidají k té osobě.':'The device found {0} of similar faces. Click and type a name. If you type a name that already exists, the photos are added to that person.',
'Zobrazit další ({0})':'Show more ({0})','Je to {0}?':'Is this {0}?',
'Zobrazeno 60 nejčastějších z {0}, potvrdí se jen ty.':'Showing the 60 most frequent of {0}, only those are confirmed.',
'{0} už existuje ({1}), obličeje se přidají k této osobě. Vrátit to nejde.':'{0} already exists ({1}), the faces will be added to that person. This cannot be undone.',
'Přidáno k {0}':'Added to {0}','{0} je mezi lidmi':'{0} is now in People',
'Zrušit osobu {0}?':'Remove person {0}?','Zařízení zapomene, kdo je na {0}. Vrátit to nejde. Fotky v knihovně zůstanou.':'The device will forget who is in {0}. This cannot be undone. The photos stay in the library.',
'Zkontrolovat návrhy ({0})':'Review suggestions ({0})','{0} už existuje. Použij Sloučit osoby v přehledu lidí.':'{0} already exists. Use Merge people in the People view.',
'★ Oblíbené':'★ Favorite','☆ Oblíbené':'☆ Favorite',
'Soubor':'File','Rozměry a velikost':'Dimensions and size','Datum':'Date','Expozice':'Exposure','Na fotce je':'In the photo',
' (podle názvu souboru)':' (from file name)','Export {0}':'Export {0}',
'Export {0}: {1} staženo, {2} už tam bylo, {3} chyb.':'Export {0}: {1} downloaded, {2} already there, {3} errors.','zastaven':'stopped','hotov':'done',
'{0} z {1} · staženo {2}, přeskočeno {3}, chyb {4}':'{0} of {1} · {2} downloaded, {3} skipped, {4} errors',
' · tvůj účet':' · your account','(prázdné)':'(empty)',
'Hledám na portu {0}…':'Searching on port {0}…','Tento počítač není v žádné místní síti, zadej IP ručně.':'This computer is not on any local network, enter the IP manually.',
'Nic jsem nenašel v sítích {0}. Zkontroluj, že je Monument zapnutý a na stejné síti, nebo zadej IP ručně.':'Nothing found on {0}. Make sure the Monument is on and on the same network, or enter the IP manually.',
'Našel jsem zařízení v {0}. Klikni na adresu:':'Found a device on {0}. Click the address:','Našel jsem zařízení: {0} v {1}. Klikni na adresu:':'Found {0} devices on {1}. Click the address:',
' · firmware {0}':' · firmware {0}','Nastaveno {0}. Doplň clid a Authorization a ulož.':'Set {0}. Fill in clid and Authorization and save.','Hledání selhalo: {0}':'Search failed: {0}',
'Připojeno · {0}':'Connected · {0}','Nedostupné · {0}':'Unavailable · {0}',
'Synchronizace se nepovedla, později to zkusím znovu. {0}':'Sync failed, I will try again later. {0}',
'Studio je aktualizované, tahle stránka je ze starší verze.':'Studio has been updated, this page is from the older version.','Načíst znovu':'Reload','Stahuji celý katalog: {0} %.':'Downloading the whole catalog: {0} %.',' Do té doby vidíš starší stav a alba nejde měnit.':' Until then you see an older state and albums cannot be changed.',
'Oprava data':'Fix dates','Kopie ke mně':'Copies to me','Opravy do souborů':'Fixes into files','Otočené fotky':'Rotated photos',
'Záloha z PC':'PC backup','Kontrola záloh':'Backup check','Složky z tohoto počítače':'Folders on this computer','Přidat složku':'Add folder',
'Přidej složku s fotkami. Studio najde, co z ní v Monumentu chybí, a nahraje to. Soubory v počítači jen čte.':'Add a folder with photos. Studio finds what is missing on the Monument and uploads it. It only reads the files on this computer.',
'Zkontrolovat':'Check','Zálohovat':'Back up','Zálohovat {0} ({1})':'Back up {0} ({1})','Zálohovat nové soubory automaticky, dokud Studio běží':'Back up new files automatically while Studio is running',
'V Monumentu je {0} z {1}':'{0} of {1} are on the Monument','chybí {0} ({1})':'{0} missing ({1})',
'Složka teď není dostupná.':'The folder is not available now.','Žádné fotky ani videa.':'No photos or videos.','Ještě nezkontrolováno.':'Not checked yet.',
'Zkontrolováno {0}':'Checked {0}','Monument zpracovává':'Being processed','Monument teď odpovídá pomalu, čekám na něj.':'The Monument is responding slowly, waiting for it.','Zařízení soubor opakovaně zahodilo':'The device keeps dropping this file','Zařízení ho považuje za kopii jiného souboru':'The device considers it a copy of another file',
'Nahrané soubory, které Monument ještě nezařadil do knihovny. Může to trvat několik minut. Kdyby některý zahodil, nahraje se znovu.':'Uploaded files the Monument has not added to the library yet. This can take a few minutes. If it drops one, it will be uploaded again.','nahráno {0}':'uploaded {0}','bez data zůstalo {0}':'{0} left without a date','Všechno je v Monumentu.':'Everything is on the Monument.','Kontrola zálohy':'Backup check',
'Chybí v Monumentu':'Missing on the Monument','Nepovedlo se nahrát':'Upload failed','Smazané v Monumentu':'Deleted on the Monument','V koši Monumentu':'In the Monument trash','Jen v cloudu':'Cloud only','Monument je neumí':'Not supported',
'Tyhle soubory jsou jen v počítači.':'These files are only on this computer.','Zkusí se znovu při dalším zálohování.':'They will be tried again at the next backup.',
'V Monumentu už byly a někdo je tam smazal, proto se samy znovu nenahrají.':'They were on the Monument and someone deleted them there, so they are not uploaded again by themselves.',
'V Monumentu leží v koši. Obnovit je jde tam.':'They are in the Monument trash. You can restore them there.',
'OneDrive nebo jiná služba je má jen na internetu. Do zálohy se dostanou, až budou stažené v počítači.':'OneDrive or another service keeps them only online. They will be backed up once they are downloaded to this computer.',
'Zařízení tenhle typ souboru nepřijalo.':'The device did not accept this file type.',
'Zjišťuji, co je v Monumentu':'Checking what is on the Monument','Procházím složky':'Going through folders','Porovnávám obsah souborů':'Comparing file contents',
'Ověřuji přejmenovaná videa v Monumentu':'Checking renamed videos on the Monument','Nahrávám':'Uploading','Ověřuji, že všechno dorazilo':'Verifying that everything arrived',
'Přesto nahrát znovu':'Upload again anyway','Nahrát znovu?':'Upload again?','Nahrát':'Upload','Nahraje se všechno, co v Monumentu chybí, i soubory, které tam někdo smazal.':'Uploads everything missing on the Monument, including files someone deleted there.',
'Taková složka na tomto počítači není':'There is no such folder on this computer','Tahle složka už se zálohuje':'This folder is already backed up','Kontrola nebo zálohování už běží':'A check or backup is already running',
'Nejdřív přidej složku':'Add a folder first','Počkej, až se dokončí stažení katalogu':'Wait until the catalog download finishes',
'Zařízení soubor nepřijalo celý':'The device did not accept the whole file','Zařízení chce pokračovat od nesmyslného místa':'The device asked to continue from an invalid position','Nahrávání se neposouvá':'The upload is not progressing','Soubor se během nahrávání změnil':'The file changed during the upload',
'Komprese videí':'Video compression','Ke schválení':'To approve',
'Zkomprimovat':'Compress',
'Zkomprimovat {0}':'Compress {0}',
'Převod proběhne na grafické kartě tohoto počítače. V Monumentu se zatím nic nezmění. Výsledek si porovnáš a výměnu potvrdíš.':'The conversion runs on the graphics card of this computer. Nothing changes on the Monument yet. You compare the result and confirm the replacement.',
'Kvalita':'Quality',
'Vysoká':'High',
'Vyvážená':'Balanced',
'Nejmenší soubor':'Smallest file',
'Monument neodpovídal, komprese chvíli počká a pak zkusí pokračovat.':'The Monument did not respond. Compression will wait a while and then try to continue.',
'Porovnávám obraz s originálem':'Comparing the picture with the original','obraz {0} ze 100':'picture {0} out of 100','rozdíl může být vidět, porovnej':'a difference may be visible, please compare',
'HDR zůstane, případné úpravy HDR10+ po scénách se nepřenesou.':'HDR stays, but any HDR10+ scene adjustments are not carried over.','Nahradit ta bez viditelného rozdílu ({0})':'Replace those without a visible difference ({0})',
'Připravuji':'Preparing',
'Stahuji originál':'Downloading the original',
'Převádím na grafické kartě':'Converting on the graphics card',
'Kontroluji výsledek':'Checking the result',
'Nahrávám do Monumentu':'Uploading to the Monument',
'Čekám, až Monument video zařadí':'Waiting for the Monument to add the video',
'Ověřuji nahrané video':'Verifying the uploaded video',
'Přenáším datum a alba':'Transferring the date and albums',
'datum':'date',
'poloha':'location',
'zařazení do alba':'album membership',
'obal alba':'album cover',
'oblíbené':'favourite',
'označení lidé':'tagged people',
'Dolby Vision se převede na běžné HDR.':'Dolby Vision becomes regular HDR.',
'Údaje z kamery (GPS trasa, senzory) se nepřenesou.':'Camera data (GPS track, sensors) is not carried over.',
'Stahuji ffmpeg':'Downloading ffmpeg',
'Chybí program ffmpeg':'ffmpeg is missing',
'Převod videí dělá volně dostupný program ffmpeg.':'Videos are converted by the free program ffmpeg.',
'Studio ho stáhne z GitHubu (asi 200 MB) do své složky.':'Studio downloads it from GitHub (about 200 MB) into its own folder.',
'Stáhnout ffmpeg':'Download ffmpeg',
'Tenhle počítač nemá grafickou kartu NVIDIA, která umí převod videa, nebo potřebuje novější ovladač.':'This computer has no NVIDIA graphics card that can convert video, or it needs a newer driver.',
'Čeká na tvoje potvrzení':'Waiting for your confirmation',
'Porovnat':'Compare',
'Nahradit':'Replace',
'Zahodit':'Discard',
'Nahradit všechna ({0})':'Replace all ({0})','Zastavit všechna':'Stop all','Vyprázdnit frontu':'Empty the queue','Vyprázdnit frontu?':'Empty the queue?','Vyprázdnit':'Empty',
'Z fronty zmizí {0}. V Monumentu se nic nezmění.':'{0} will be removed from the queue. Nothing changes on the Monument.','Vyčistit seznam':'Clear the list','ušetří {0}':'saves {0}',
'Zkusit všechna znovu':'Try all again','Odebrat všechna':'Remove all','Dát originály do koše':'Move the originals to trash','Dát originály do koše?':'Move the originals to trash?','Nechat originály':'Keep the originals','Nechat originály?':'Keep the originals?',
'Týká se to {0}.':'This applies to {0}.','Údaje, které se nepřenesly, na nových videích chybět zůstanou.':'The data that was not carried over will stay missing on the new videos.','Zmenšené verze půjdou do koše.':'The smaller versions go to the trash.',

'Nahradit i ostatní ({0})':'Replace the others too ({0})','{0} z {1}:':'{0} of {1}:','podobnost obrazu se neměřila':'the picture was not scored','Podobnost obrazu se neměřila.':'The picture was not scored.','podobnost obrazu se nepodařilo změřit':'the picture could not be scored',
'Podobnost obrazu se nepodařilo změřit.':'The picture could not be scored.','Rozdíl v obraze může být vidět.':'The picture may look different.',
'Jedna výměna se nepovedla, další videa jsem proto nenahradil. Podívej se na chybu níž a pak můžeš pokračovat.':'One replacement failed, so the other videos were not replaced. Check the error below, then you can continue.',
'Půjde to po jednom a další začne, až bude předchozí ověřené. Když Monument jedno video nezařadí, pokračuje se dalším, při jiné chybě zbytek počká na tebe. Kde se nepřenesou alba nebo lidé, zůstanou obě verze.':'They go one at a time, and the next one starts when the previous one is verified. If the Monument does not add one video, the next one follows, after any other error the rest waits for you. Where albums or people are not carried over, both versions stay.',
'Nepřeneslo se všechno':'Not everything was carried over',
'Na novém videu chybí: {0}.':'Missing on the new video: {0}.',
'V Monumentu jsou teď obě verze.':'Both versions are on the Monument now.',
'Dát originál do koše':'Move the original to trash',
'Nechat originál':'Keep the original',
'Nepovedlo se':'Failed',
'Zkusit znovu':'Try again',
'Potvrzené, čeká na nahrání':'Confirmed, waiting for upload',
'Ve frontě':'In the queue',
'Zmenšit se nevyplatí':'Not worth compressing',
'Video už je úsporně uložené, originál zůstává.':'The video is already stored efficiently, the original stays.',
'Hotovo':'Done',
'Odebrat ze seznamu':'Remove from the list',
'Místo ({0}) se uvolní, až se originály smažou z koše Monumentu.':'The space ({0}) is freed once the originals are deleted from the Monument trash.',
'Zmenšení velkých videí':'Shrink large videos',
'Vyber videa a dej Zkomprimovat. Originál půjde do koše, až výsledek porovnáš a potvrdíš.':'Select videos and choose Compress. The original goes to the trash only after you compare the result and confirm.',
'Vybrat z největších videí':'Choose from the largest videos',
'Dát originál do koše?':'Move the original to trash?',
'Údaje, které se nepřenesly, na novém videu chybět zůstanou.':'The data that was not carried over will stay missing on the new video.',
'Nahradit originál?':'Replace the original?',
'Nahraje se {0} a originál půjde do koše Monumentu, odkud ho jde obnovit.':'{0} will be uploaded and the original goes to the Monument trash, where it can be restored.',
'Originál':'Original',
'Nové':'New',
'Rozdělení obrazu':'Split position',
'Místo ve videu':'Position in the video',
'Přehrát':'Play',
'Zavřít':'Close',
'Prohlížeč jednu z verzí neumí přehrát. Stáhni si obě a porovnej je v přehrávači:':'The browser cannot play one of the versions. Download both and compare them in a player:',
'Na tomhle počítači nainstaluj ffmpeg ručně':'Install ffmpeg manually on this computer',
'Soubor neobsahuje video':'The file contains no video',
'Zjišťuji, jestli není něco natočené v Logu.':'Checking whether anything was shot in Log.','Natočené v Logu: {0}. Nezmenším, zůstane originál.':'Shot in Log: {0}. Not compressed, the original stays.',
'a další ({0})':'and {0} more','Zkomprimovat ostatní ({0})':'Compress the others ({0})','Natočené v Logu, nezmenšeno':'Shot in Log, not compressed',
'Telefon ho ukazuje s barvami z LUTu, zmenšené by mohlo zůstat vybledlé. Uprav ho v telefonu, ulož jako kopii a zmenši tu kopii.':'The phone shows it with the colors of a LUT, compressed it could stay faded. Edit it on the phone, save it as a copy and compress that copy.',
'Video je natočené v Logu, zůstává v původní podobě':'The video was shot in Log and stays as it is',
'Prokládané video ze starší kamery neumím zmenšit bez ztráty kvality':'Interlaced video from an older camera cannot be compressed without losing quality',
'Převedené video je poškozené':'The converted video is damaged',
'Převedené video má jinou délku než originál':'The converted video has a different length than the original',
'Převedené video má jiné rozlišení než originál':'The converted video has a different resolution than the original',
'V převedeném videu chybí zvuk':'The converted video has no sound',
'Převedené video ztratilo HDR':'The converted video lost HDR',
'Převedené video ztratilo polohu':'The converted video lost its location',
'Zmenšit jde jen video z knihovny':'Only a video from the library can be compressed',
'Zmenšit jde jen vlastní videa':'You can only compress your own videos',
'Video je upravené v mobilu, úprava by se ztratila':'The video was edited on the phone and the edit would be lost',
'Zařízení neuvádí velikost videa':'The device does not report the size of the video',
'Video už je v jiném stavu, obnov stránku':'The video is already in another state, reload the page',
'Převedené video už na disku není, spusť převod znovu':'The converted video is no longer on the disk, start the conversion again',
'Na počítači chybí program ffmpeg':'ffmpeg is missing on this computer',
'Grafická karta převod videa neumí, nebo potřebuje novější ovladač':'The graphics card cannot convert video or needs a newer driver',
'Stažený originál nemá správnou velikost':'The downloaded original has a wrong size',
'Originál se mezitím změnil, spusť převod znovu':'The original has changed, start the conversion again',
'Zařízení nové video nepřijalo jako samostatný soubor':'The device did not accept the new video as a separate file',
'Stejné video už leží v koši Monumentu, nejdřív ho tam obnov nebo smaž':'The same video is already in the Monument trash, restore or delete it there first',
'Monument nové video po nahrání zahodil, originál zůstal':'The Monument dropped the new video after the upload, the original stayed',
'Monument velké video po nahrání zahodil, originál zůstal. V Nastavení zapni síťovou složku, přes ni projde.':'The Monument dropped the large video after the upload, the original stayed. Turn on the network folder in Settings, large videos get through that way.',
'Původní soubor je useknutý, část videa v něm chybí. Zůstává beze změny.':'The original file is cut off and part of the video is missing in it. It stays as it is.','Obraz se převodem pokazil, originál zůstává beze změny':'The conversion damaged the picture, the original stays as it is','Program ffmpeg na tomhle videu skončil chybou, originál zůstává':'ffmpeg ended with an error on this video, the original stays',
'V převedeném videu chybí snímky':'The converted video lacks some frames','Kopírování na síťový disk Monumentu se nepovedlo':'Copying to the network drive of the Monument failed','Monument video ze složky QuickImport nezařadil do knihovny':'The Monument did not add the video from the QuickImport folder to the library',
'Video už je zkomprimované':'The video is already compressed','Zkomprimováno':'Compressed','kvalita neznámá':'quality unknown','zkoušeno':'tried','Komprese':'Compression','obraz {0}':'picture {0}',
'Zobrazit i ta, kde se zmenšení nevyplatí ({0})':'Show those not worth compressing too ({0})','Skrýt ta, kde se zmenšení nevyplatí ({0})':'Hide those not worth compressing ({0})','už úsporné':'already efficient',
'Vybraná videa už jsou ve frontě nebo čekají na potvrzení':'The selected videos are already in the queue or waiting for confirmation','Videa ve frontě nebo čekající na potvrzení vynechám: {0}.':'Videos in the queue or waiting for confirmation are left out: {0}.','Videa, kde se zmenšení nevyplatí, vynechám: {0}.':'Videos not worth compressing are left out: {0}.',
'Už zkomprimovaná videa vynechám: {0}.':'Videos that are already compressed are left out: {0}.','Zobrazit i zkomprimovaná ({0})':'Show compressed ones too ({0})','Skrýt zkomprimovaná ({0})':'Hide compressed ones ({0})',
'Zařízení nové video ani po hodině nezařadilo do knihovny':'The device did not add the new video to the library within an hour',
'Video v Monumentu se liší od převedeného, originál zůstal na místě':'The video on the Monument differs from the converted one, the original stayed in place',
};
Object.assign(EN,{'Rozměry':'Dimensions','Velikost':'Size','Délka a datový tok':'Length and bitrate','Porovnat s ostatními':'Compare with others','Zrušit porovnání':'Stop comparing',
'Druhý řádek: {0}':'Second line: {0}','Teď přejdi na jinou fotku nebo video, údaje uvidíš pod sebou.':'Now move to another photo or video, the details will show one under the other.',
'Údaje téhle položky zůstanou vidět i u dalších.':'The details of this item stay visible next to the others.'});
const t=s=>LANG==='en'&&EN[s]?EN[s]:s;
const tf=(s,...a)=>t(s).replace(/\{(\d+)\}/g,(_,i)=>a[i]??'');
const num=n=>n.toLocaleString(LOC);
/* mnozna cisla: cestina ma tri tvary, anglictina dva. */
const UNITS={videos:[['video','videa','videí'],['video','videos']],files:[['soubor','soubory','souborů'],['file','files']],items:[['položka','položky','položek'],['item','items']],trips:[['výlet','výlety','výletů'],['trip','trips']],
  albums:[['album','alba','alb'],['album','albums']],people:[['osoba','osoby','osob'],['person','people']],
  merge:[['osobu','osoby','osob'],['person','people']],groups:[['nepojmenovanou skupinu','nepojmenované skupiny','nepojmenovaných skupin'],['unnamed group','unnamed groups']]};
const unit=(n,k)=>{const u=UNITS[k];return num(n)+' '+(LANG==='cs'?(n===1?u[0][0]:n>=2&&n<=4?u[0][1]:u[0][2]):(n===1?u[1][0]:u[1][1]));};
const items=n=>unit(n,'items');
let VER=new Map(); // id -> verze obrazku; po otoceni se zmeni a prohlizec nevezme stary z cache
const img=(id,size)=>`/api/img?id=${id}&size=${size||'tn'}${VER.has(id)?'&v='+VER.get(id):''}`;
async function api(path,body,signal){
  let r,d;const start=Date.now(),key={start,send:body!==undefined},took=()=>((Date.now()-start)/1000).toFixed(1)+' s';
  OPEN.set(key,path);const late=setTimeout(()=>pageLog(path+' still waiting after '+took()+', open requests: '+[...OPEN.values()].slice(0,10).join(' ')),15000);
  try{
    r=await fetch(path,body===undefined?{signal}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal});
    d=await r.json();
  }catch(e){if(!signal?.aborted)pageLog(path+' failed after '+took()+': '+e);throw new Error('Monument Studio neodpovídá. Běží ještě jeho okno?');}
  finally{clearTimeout(late);OPEN.delete(key);}
  if(Date.now()-start>5000)pageLog(path+' took '+took());
  if(REMOTE&&r.status===401)location.replace('/pair');
  if(!r.ok)throw new Error(d.error||tf('Chyba {0}',r.status));
  return d;
}
function toast(text,opt={}){
  const d=document.createElement('div');d.className='toast'+(opt.err?' err':'');
  d.append(t(text));
  if(opt.link){const a=document.createElement('a');a.href=opt.link[1];a.textContent=t(opt.link[0]);d.append(' ',a);}
  if(opt.action){const b=document.createElement('button');b.textContent=t(opt.action);b.onclick=()=>{d.remove();opt.run();};d.append(b);}
  while($('#toasts').children.length>2)$('#toasts').firstChild.remove();
  $('#toasts').append(d);setTimeout(()=>d.remove(),opt.err||opt.action?8000:3500);
}
const fail=e=>{if(e instanceof TypeError||e instanceof ReferenceError||e instanceof RangeError)pageLog('page error: '+errText(e));toast(t(e.message||String(e)),{err:true});};

/* ---- dialogy ---- */
const dlg=$('#dlg');
function openDlg(html){dlg.innerHTML=html;if(!dlg.open)dlg.showModal();dlg.querySelectorAll('[data-close]').forEach(b=>b.onclick=()=>dlg.close());}
function ask(title,text,ok,run,bad){
  openDlg(`<h2>${esc(title)}</h2><p>${esc(text)}</p><div class="btns"><button data-close>Zrušit</button><button class="${bad?'bad':'acc'}" id="dOk">${esc(ok)}</button></div>`);
  $('#dOk').onclick=()=>{dlg.close();run();};
}
function askName(title,value,ok,run,label='Název alba'){
  openDlg(`<form><h2>${esc(title)}</h2><input id="dName" maxlength="100" aria-label="${label}" placeholder="${label}" value="${esc(value)}"><div class="btns"><button type="button" data-close>Zrušit</button><button class="acc">${esc(ok)}</button></div></form>`);
  $('#dName').select();
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();const v=$('#dName').value.trim();if(v){dlg.close();run(v);}};
}

/* ---- stav ---- */
let CAT=null,BYID=new Map(),TRASH=[],REV=-1,ROUTE={v:'library'},LIST=[],SEL=new Set(),ANCHOR=null,HITS=null,FOUND=null,SECS=null,HIT=new Map(),SHOWHIDDEN=false,CFG={};
const PREF=Object.assign({fSort:'new',fType:'',tiles:false,panel:false,saved:[],fGroup:'d',fSize:'160',kSize:'240',info:false,albSort:'date',user:''},JSON.parse(localStorage.getItem('studio')||'{}'));
const savePref=()=>localStorage.setItem('studio',JSON.stringify(PREF));
const album=id=>CAT&&CAT.albums.find(a=>a.id===id);
const deletedAlbum=id=>CAT&&CAT.deleted_albums.find(a=>a.id===id);
const isPhotos=()=>['library','album','deletedalbum','person','favorites','trash','trip','memories','best','smartalbum','map','cleanup'].includes(ROUTE.v);
/* Prepinac uzivatele: CAT zustava cely (akce s albem ci osobou se tykaji vsech fotek), zuzuje se jen to, co je videt. */
const shown=i=>!PREF.user||i.u===+PREF.user;
const scoped=ids=>PREF.user?ids.filter(i=>{const x=BYID.get(i);return x&&shown(x);}):ids;
const who=id=>CAT.people.find(p=>p.id===id)||CAT.groups.find(p=>p.id===id)||CAT.unknown.find(p=>p.id===id);

/* ---- navigace ---- */
function route(){
  const [v,id]=(location.hash.slice(1)||'library').split('/');
  // filtr prezije prepnuti knihovna/mapa a cilene otevreni, jinak by mátl
  const both=['library','map'].includes(v)&&['library','map'].includes(ROUTE.v);
  if(!both&&!KEEPF)F=noFilter();
  if(!both){HITS=FOUND=null;$('#q').value='';qSeq++;}
  KEEPF=false;cvClose();ROUTE={v,id:id?+id:null};clearSel();PICKP=null;
  if(v==='cleanup'){CERR=false;if(CLEAN&&CLEAN.rev!==REV)cleanLoad();}
  if(v==='best')window.bestStale?.();
  render();$('#photos').scrollTop=0;$('#page').scrollTop=0;
}
addEventListener('hashchange',()=>{TOUCHED=false;if(!(STALE&&freshen()))route();});
$('#back').onclick=()=>{location.hash=ROUTE.v==='faces'?'person/'+ROUTE.id:{person:'people',trip:'trips',deletedalbum:'deletedalbums',smartalbum:'smart'}[ROUTE.v]||'albums';};
/* Stranky, ktere patri k sobe, maji v menu jednu polozku a prepinaji se zalozkami. Adresy stranek zustavaji. */
const SECTIONS={albums:[['albums','Alba'],['smart','Chytrá alba']],
  people:[['people','Lidé'],['facecheck','Kontrola obličejů']],
  memories:[['memories','V tento den'],['best','Nejlepší roku'],['films','Sestřihy']],
  cleanup:[['cleanup','Co uklidit'],['approve','Ke schválení'],['compress','Komprese videí'],['dates','Oprava data'],['turns','Otočené fotky'],['filefix','Opravy do souborů'],['trash','Koš']],
  backup:[['backup','Záloha z PC'],['copies','Kopie ke mně'],['copycheck','Kontrola záloh']],
  settings:[['settings','Obecné'],['device','Zařízení'],['explorer','API Explorer']]};
const sectionOf=v=>Object.keys(SECTIONS).find(g=>SECTIONS[g].some(([p])=>p===v));
const COUNTS={};      // stranka -> kolik veci na ni ceka; v kosi jen kolik toho je
function setCount(page,n){COUNTS[page]=n;drawCounts();}
function drawCounts(){
  window.apCount?.();
  const show=(e,n)=>{const x=n?num(n):'';if(e&&e.textContent!==x)e.textContent=x;};
  document.querySelectorAll('#tabs em').forEach(e=>show(e,COUNTS[e.dataset.page]));
  for(const [id,g] of [['#nClean','cleanup'],['#nBack','backup']])show($(id),SECTIONS[g].reduce((n,[p])=>n+(['trash','approve'].includes(p)?0:COUNTS[p]||0),g==='cleanup'?COUNTS.faces||0:0));
}
function sectionTabs(v){
  const g=sectionOf(v),box=$('#tabs');box.hidden=!g;
  if(g&&box.dataset.group!==g){       // jinak by prepnuti klavesnici ztratilo misto
    box.dataset.group=g;box.setAttribute('aria-label',t($(`#nav a[href="#${g}"]`).title));
    box.innerHTML=SECTIONS[g].map(([p,name])=>`<a href="#${p}"><span>${t(name)}</span><em class="badge${p==='trash'?'':' wait'}" data-page="${p}"></em></a>`).join('');drawCounts();
  }
  box.querySelectorAll('a').forEach(a=>a.hash==='#'+v?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));
}
function render(){
  const v=ROUTE.v,nav={album:'albums',smartalbum:'albums',deletedalbum:'albums',deletedalbums:'albums',person:'people',faces:'people',trip:'trips'}[v]||sectionOf(v)||v,map=v==='map';
  document.querySelectorAll('#nav a').forEach(a=>a.classList.toggle('on',a.hash==='#'+nav));sectionTabs(v);
  const ph=isPhotos()&&CAT;
  $('#photos').hidden=!ph||map;$('#page').hidden=!!ph;$('#tools').hidden=!ph;$('#years').hidden=!ph||map;$('#map').hidden=!ph||!map;
  $('#q').hidden=$('#fBtn').hidden=v==='trash';$('#fSort').hidden=$('#fGroup').hidden=map||v==='cleanup';if(v==='best')$('#fGroup').hidden=true;$('#fSize').hidden=map;$('#fType').hidden=v==='cleanup';
  $('#fSize').value=PREF[sizeKey()];$('#cleanBar').hidden=$('#cleanFilt').hidden=!ph||v!=='cleanup';$('#photos').classList.toggle('cleanup',v==='cleanup');
  if(!ph)$('#chips').hidden=$('#filt').hidden=true;window.findBar?.();
  window.offersPage?.();
  $('#back').hidden=!['faces','album','smartalbum','deletedalbum','deletedalbums','person','trip'].includes(v);
  $('#actions').innerHTML='';$('#sub').textContent='';
  const T={library:'Knihovna',map:'Mapa',trips:'Výlety',memories:'Vzpomínky',albums:'Alba',deletedalbums:'Smazaná alba',people:'Lidé',favorites:'Oblíbené',cleanup:'Úklid',backup:'Záloha a kopie',settings:'Nastavení'};
  $('#title').textContent=T[v]||T[nav]||'';
  if(isPhotos()||['albums','smart','deletedalbums','people','trips','films'].includes(v)){
    if(!CAT){firstRun();return;}
    if(v==='album'){const a=album(ROUTE.id);if(!a){location.hash='albums';return;}$('#title').textContent=a.name;albumActions(a);}
    if(v==='deletedalbum'){const a=deletedAlbum(ROUTE.id);if(!a){location.hash='deletedalbums';return;}$('#title').textContent=a.name;$('#actions').append(button('Obnovit album',()=>restoreAlbum(a),'acc'));}
    if(v==='person'){const p=who(ROUTE.id);if(!p){location.hash='people';return;}$('#title').textContent=p.name||'Nepojmenovaný člověk';personActions(p);}
    if(v==='trip'&&!TRIPS){loadTrips();return;}
    if(v==='trip'){const t=TRIPS.find(t=>t.id===ROUTE.id);if(!t){location.hash='trips';return;}$('#title').textContent=tripName(t);tripActions(t);}
    if(v==='memories')memoryActions();
    if(v==='best')window.bestPage?.();
    if(v==='smartalbum')window.smartOpen?.();
    if(v==='trash')trashActions();
    if(isPhotos()&&!['trash','map','cleanup'].includes(v))$('#actions').prepend(iconBtn(button('',()=>slideshow(0)),'play','Promítat'));
    if(isPhotos()&&!['trash','map','cleanup','library','best'].includes(v)){filmAction();collageAction();}
    if(v==='cleanup')cleanActions();
    if(isPhotos()&&!['trash','cleanup','deletedalbum'].includes(v))haveAction();
    if(v==='albums')albumsPage();else if(v==='smart')window.smartPage?.();else if(v==='deletedalbums')deletedAlbumsPage();else if(v==='people')peoplePage();else if(v==='trips')tripsPage();else if(v==='films')filmsPage();else buildList();
  }else({faces:()=>window.facesPage?.(),facecheck:()=>window.faceCheckPage?.(),approve:()=>window.approvePage?.(),dates:()=>window.datesPage?.(),copies:()=>window.copiesPage?.(),copycheck:()=>window.copyCheckPage?.(),filefix:()=>window.fileFixPage?.(),turns:()=>window.turnsPage?.(),backup:backupPage,compress:compressPage,device:devicePage,explorer:explorerPage,settings:settingsPage}[v]||(()=>{location.hash='library';}))();
}
function button(label,run,cls){const b=document.createElement('button');b.textContent=label;if(cls)b.className=cls;b.onclick=run;return b;}
/* ikona s popiskem; popisek je i v title, protoze v uzkem okne zmizi */
const ICON={left:'<path d="M4 4v5h5M4.600 9A8 8 0 1 1 4 13"/>',right:'<path d="M20 4v5h-5M19.400 9A8 8 0 1 0 20 13"/>',play:'<path d="M7 4.500v15l12-7.500z"/>',pause:'<path d="M8 5v14M16 5v14"/>',
  star:'<path d="M12 3l2.800 5.800 6.200.9-4.500 4.400 1 6.300L12 17.500l-5.500 2.900 1-6.300L3 9.700l6.200-.9z"/>',album:'<rect x="3" y="7" width="18" height="14" rx="2"/><path d="M6 3.500h12M12 11v6M9 14h6"/>',down:'<path d="M12 4v11M7 11l5 5 5-5M5 20h14"/>',
  bin:'<path d="M4 7h16M9 7V4h6v3M6 7l1 14h10l1-14"/>',back:'<path d="M4 9h10a6 6 0 0 1 0 12H8M8 5L4 9l4 4"/>',info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v5M12 8h.01"/>',prev:'<path d="M15 5l-7 7 7 7"/>',next:'<path d="M9 5l7 7-7 7"/>',mix:'<path d="M3 7h4l9 10h5M3 17h4l3-3.300M13.500 9.700L16 7h5M18 4l3 3-3 3M18 14l3 3-3 3"/>',end:'<path d="M6 6l12 12M18 6L6 18"/>',zoom:'<circle cx="10.500" cy="10.500" r="6.500"/><path d="M15.500 15.500L21 21M10.500 7.500v6M7.500 10.500h6"/>',check:'<circle cx="12" cy="12" r="9"/><path d="M8 12.300l3 3 5.500-6"/>'};
function iconBtn(b,icon,label,bare){b.innerHTML=`<svg class="i" viewBox="0 0 24 24" aria-hidden="true">${ICON[icon]}</svg>${bare?'':`<span>${esc(t(label))}</span>`}`;b.title=t(label);b.setAttribute('aria-label',t(label));return b;}
function firstRun(){
  $('#page').innerHTML=CFG.configured
    ?'<div class="empty">Stahuji seznam fotek ze zařízení. U velké knihovny to poprvé trvá několik minut.</div>'
    :'<div class="empty">Nejdřív vyplň připojení k zařízení.<br>Appce v telefonu může Studio upravovat fotky i bez Monumentu, stačí ji v nastavení připojit.<br><button class="acc" onclick="location.hash=\'settings\'">Otevřít nastavení</button></div>';
}

/* ---- vyber a razeni polozek ---- */
function buildList(){
  const v=ROUTE.v;let a;
  if(v==='trash')a=TRASH.slice();
  else if(v==='album')a=album(ROUTE.id).ids.map(i=>BYID.get(i));
  else if(v==='deletedalbum')a=deletedAlbum(ROUTE.id).ids.map(i=>BYID.get(i));
  else if(v==='person')a=who(ROUTE.id).ids.map(i=>BYID.get(i));
  else if(v==='trip')a=TRIPS.find(t=>t.id===ROUTE.id).ids.map(i=>BYID.get(i)).filter(Boolean);
  else if(v==='memories')a=memories();
  else if(v==='best')a=window.bestList?.()||[];
  else if(v==='smartalbum')a=window.smartList?.()||[];
  else if(v==='cleanup')a=cleanList();
  else if(v==='favorites')a=CAT.items.filter(i=>i.fav);
  else a=CAT.items;
  if(v!=='deletedalbum')a=a.filter(shown); // smazane album se obnovuje cele, tak je i cele videt
  const hid=a.length;if(hidingMine())a=a.filter(i=>!i.have);const allMine=hid>0&&!a.length;
  const ai=FOUND&&HITS&&v!=='trash'&&v!=='cleanup';SECS=null; // vysledky hledani podle obsahu, viz ai_search.js
  if(HITS&&v!=='trash'&&!ai)a=a.filter(i=>HITS.has(i.id));
  if(PREF.fType&&v!=='cleanup')a=a.filter(i=>!!i.v===(PREF.fType==='v'));
  if(v!=='trash'){const S=l=>aiSections(l,l.filter(i=>HITS.has(i.id)));BASE=ai?S(a).flatMap(x=>x.list):a;a=a.filter(i=>passes(i));if(ai){SECS=S(a);a=SECS.flatMap(x=>x.list);}filterUi();}
  if(v==='cleanup'){a=cleanWhole(a);cleanFilt(a);}
  if(v==='map'){const all=a.length;LIST=a.filter(i=>i.la!=null);$('#sub').textContent=items(LIST.length)+(all>LIST.length?tf(' · {0} nemá polohu',num(all-LIST.length)):'');mapData();return;}
  if(PREF.fSort==='old'&&v!=='cleanup'&&!SECS){ // fotky bez data zustavaji vzdy na konci
    const known=a.filter(i=>i.s!=null).reverse();a=known.concat(a.filter(i=>i.s==null));
  }
  LIST=a;$('#sub').textContent=items(a.length)+(ai&&FOUND.wait?t(' · hledám podle obrazu…'):'');if(v==='best')window.bestSub?.();if(v==='smartalbum')window.smartSub?.();
  layout();
  if(allMine)$('#canvas .empty').textContent=t('Všechno, co tu je, už máš zkopírované.');
}
for(const id of ['fSort','fType','fGroup','fSize'])$('#'+id).onchange=e=>{PREF[id==='fSize'?sizeKey():id]=e.target.value;savePref();$('#photos').scrollTop=0;buildList();};
let qTimer,qSeq=0;
$('#q').oninput=()=>{clearTimeout(qTimer);qTimer=setTimeout(async()=>{
  const q=$('#q').value.trim(),seq=++qSeq;
  try{const r=q?new Set((await api('/api/search?q='+encodeURIComponent(q))).ids):null;
    if(seq!==qSeq)return;HITS=r;FOUND=null;$('#photos').scrollTop=0;buildList();if(q&&window.aiFind)await aiFind(q,seq);}catch(e){fail(e);}
},250);};

/* ---- virtualni mrizka ---- */
let ROWS=[],LIVE=new Map(),COLS=1;
const DAY=new Intl.DateTimeFormat(LOC,{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'});
const MON=new Intl.DateTimeFormat(LOC,{month:'long',year:'numeric',timeZone:'UTC'});
const cap=s=>s[0].toUpperCase()+s.slice(1);
const fmt=(s,f)=>cap(f.format(new Date(s*1000)));
function layout(){
  LIVE.forEach(e=>e.remove());LIVE.clear();ROWS=[];
  const cv=$('#canvas');cv.querySelectorAll('.empty').forEach(e=>e.remove());
  const w=cv.clientWidth||800,gap=6;COLS=Math.max(2,Math.floor((w+gap)/(+PREF[sizeKey()]+gap)));
  const size=(w-gap*(COLS-1))/COLS;let y=0,i=0;
  const clean=ROUTE.v==='cleanup',months=PREF.fGroup==='m'||ROUTE.v==='best',key=clean?it=>CGROUP.get(it.id)??0:months?it=>it.s==null?null:new Date(it.s*1000).toISOString().slice(0,7):it=>it.s==null?null:Math.floor(it.s/86400);
  for(const x of SECS||[]){
    const j=i+x.list.length;ROWS.push({y,h:44,head:x.title,a:i,b:j,year:null});y+=44;
    for(;i<j;i+=COLS){ROWS.push({y,h:size,a:i,b:Math.min(j,i+COLS)});y+=size+gap;}
    i=j;
  }
  while(i<LIST.length){
    const k=key(LIST[i]);let j=i+1;while(j<LIST.length&&key(LIST[j])===k)j++;
    const s=LIST[i].s;
    ROWS.push({y,h:44,head:clean?cleanHead(k,i,j):s==null?t('Bez data'):fmt(s,months?MON:DAY),a:i,b:j,year:s==null||clean?null:new Date(s*1000).getUTCFullYear(),s});y+=44;
    for(let a=i;a<j;a+=COLS){ROWS.push({y,h:size,a,b:Math.min(j,a+COLS)});y+=size+gap;}
    i=j;
  }
  cv.style.height=y+90+'px';
  if(!LIST.length){const d=document.createElement('div');d.className='empty';d.textContent=t(HITS?'Nic takového v knihovně není. Zkus jiné slovo nebo jen rok.':{album:PREF.user&&album(ROUTE.id)?.ids.length?'Od tohohle uživatele tu nic není.':'Album je prázdné. Vyber fotky v knihovně a dej „Do alba“.',favorites:'Zatím žádné oblíbené.',trash:foreignView()?'Studio ukazuje jen tvůj koš. Koš jiného uživatele je vidět jen z jeho účtu.':'Koš je prázdný.',cleanup:foreignView()?'Uklízet jde jen vlastní fotky. Přepni nahoře v menu na sebe.':cleanEmpty(),memories:'V tyhle dny se v minulých letech nefotilo.',best:window.bestEmpty?.(),smartalbum:window.smartEmpty?.()}[filterCount()?'':ROUTE.v]||(PREF.user&&!filterCount()&&!PREF.fType?'Od tohohle uživatele tu nic není.':'Filtru nic neodpovídá.'));
    if(ROUTE.v==='cleanup'&&CERR&&!foreignView()){d.textContent=t('Hledání se nepovedlo.');d.append(document.createElement('br'),button('Zkusit znovu',()=>{CERR=false;render();}));}
    cv.append(d);}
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
    d.className='gh';d.innerHTML=`${esc(r.head)} <span>${num(r.b-r.a)}</span>${ROUTE.v==='person'?window.ageHtml?.(ROUTE.id,r.s)||'':window.findAge?.(r.s)||''}`;
    if(cleanPick(d,r))return d;
    const all0=LIST.slice(r.a,r.b),pick=inKinds()?all0.filter(i=>!i.fav&&!INALB.has(i.id)):notMine(all0);if(!pick.length)return d;
    d.append(button(!inKinds()&&pick.length<all0.length?'Vybrat nezkopírované':'Vybrat vše',()=>{const ids=pick.map(i=>i.id),all=ids.every(i=>SEL.has(i));ids.forEach(i=>all?SEL.delete(i):SEL.add(i));selChanged();}));
    return d;
  }
  d.className='gr';d.style.height=r.h+'px';d.style.gridTemplateColumns=`repeat(${COLS},1fr)`;
  for(let n=r.a;n<r.b;n++)d.append(cell(LIST[n],n));
  return d;
}
function dur(s){const h=Math.floor(s/3600),m=Math.floor(s/60)%60,x=String(s%60).padStart(2,'0');return h?`${h}:${String(m).padStart(2,'0')}:${x}`:`${m}:${x}`;}
const hitText=h=>h.x||h.t>0?`<span class="hit">${h.t>0?`<b>${dur(Math.floor(h.t))}</b> `:''}${esc(h.x||'')}</span>`:'';
function cell(it,n){
  const d=document.createElement('div');d.className='cell'+(SEL.has(it.id)?' on':'');d.dataset.id=it.id;d.dataset.n=n;d.title=it.n||'';
  d.innerHTML=`<img alt="" data-src="${img(it.id)}">${SECS&&HIT.has(it.id)?hitText(HIT.get(it.id)):''}${it.v?`<span class="tag">▶ ${dur(it.dur||0)}</span>`:''}${it.fav?'<span class="fav">★</span>':''}${it.have?`<span class="have" title="${t('Tuhle fotku už máš ve své knihovně')}">${t('Už mám')}</span>`:''}${cmpBadge(it)}<button class="chk" aria-label="Vybrat">✓</button><button class="zoom"></button>`;
  iconBtn(d.lastChild,'zoom','Zvětšit',true);
  if(ROUTE.v==='cleanup')cleanCell(d,it);
  const m=d.firstChild;m.onload=()=>m.classList.add('ld');
  m.onerror=async()=>{if(!m.getAttribute('src'))return;if(!await imgBack(m))return;const e=document.createElement('div');e.className='noimg';e.textContent=tf('Náhled není k dispozici: {0}',it.n||it.id);m.replaceWith(e);};
  return d;
}
/* Obrazek se nenacetl. Kdyz zarizeni jen neodpovida, zkousi se znovu cim dal rideji; true = nahled opravdu neni. */
async function imgBack(m){
  const src=m.getAttribute('src');
  for(let wait=1500;;wait=Math.min(wait*2,30000)){
    await new Promise(ok=>setTimeout(ok,wait));
    if(!m.isConnected)return false;
    let r;try{r=await fetch(src);}catch(e){continue;}
    if(r.status===503){const c=m.closest('.cell');if(c){c.dataset.off=t('Monument neodpovídá, zkouším to znovu');}continue;}
    delete m.closest('.cell')?.dataset.off;
    if(!r.ok)return true;
    const url=URL.createObjectURL(await r.blob());
    m.onload=()=>{m.classList.add('ld');URL.revokeObjectURL(url);};m.onerror=null;m.src=url;return false;
  }
}
$('#canvas').onclick=e=>{
  const c=e.target.closest('.cell');if(!c)return;
  const n=+c.dataset.n,id=+c.dataset.id;
  // v uklidu byva neco vybrane porad, proto se tam vybira krouzkem a klik na fotku ji vzdy zvetsi
  if(e.target.closest('.zoom')||(!SEL.size||ROUTE.v==='cleanup')&&!e.target.closest('.chk')&&!e.ctrlKey&&!e.shiftKey)return openViewer(n);
  if(e.shiftKey&&ANCHOR!=null&&LIST[ANCHOR])for(let i=Math.min(n,ANCHOR);i<=Math.max(n,ANCHOR);i++)SEL.add(LIST[i].id);
  else SEL.has(id)?SEL.delete(id):SEL.add(id);
  ANCHOR=n;selChanged();
};
$('#photos').addEventListener('scroll',()=>requestAnimationFrame(draw),{passive:true});
let rw=0;new ResizeObserver(()=>{const w=$('#canvas').clientWidth;if(w&&w!==rw&&CAT&&isPhotos()&&ROUTE.v!=='map'){const top=ROWS.length&&rw?ROWS[rowAt($('#photos').scrollTop)].a:0;rw=w;layout();if(top)scrollToItem(top);}else if(w)draw();}).observe($('#photos'));
function scrollToItem(n){const r=ROWS.find(r=>!r.head&&r.b>n);if(r){$('#photos').scrollTop=Math.max(0,r.y-50);draw();}}
/* Sloupec s roky. Klik na rok na nej skoci a rozbali jeho mesice, dalsi klik je sbali; rozbaleny je vzdy jen jeden. */
const MSHORT=new Intl.DateTimeFormat(LOC,{month:'short',timeZone:'UTC'});
let YOPEN={},YJUMP=null,YCUR=null;
function yearsBar(){
  const seen=new Map();
  for(const r of ROWS)if(r.head){
    const y=r.year??'?';if(!seen.has(y))seen.set(y,{y:r.y,ms:new Map()});
    if(r.year!=null){const ms=seen.get(y).ms,m=new Date(r.s*1000).getUTCMonth();if(!ms.has(m))ms.set(m,r);}
  }
  const box=$('#years');box.innerHTML='';YJUMP=YCUR=null;
  if(YOPEN.route!==ROUTE)YOPEN={route:ROUTE,year:null};
  if(seen.size<2)return;
  const jump=y=>{const p=$('#photos');p.scrollTop=y;YJUMP={y,top:p.scrollTop};markYear();};
  seen.forEach(({y,ms},k)=>{
    const b=button(k,()=>{YOPEN.year=ms.size&&YOPEN.year!==k?k:null;openYear();jump(y);});b.dataset.y=y;box.append(b);
    if(!ms.size){b.title='Bez data';return;}
    const d=document.createElement('div');d.className='yms';d.dataset.year=k;
    ms.forEach(r=>{const m=button(MSHORT.format(new Date(r.s*1000)),()=>jump(r.y));m.dataset.y=r.y;m.title=fmt(r.s,MON);m.setAttribute('aria-label',m.title);d.append(m);});
    box.append(d);
  });
  openYear();
}
function openYear(){
  for(const d of document.querySelectorAll('#years .yms')){
    const on=+d.dataset.year===YOPEN.year,b=d.previousElementSibling;d.hidden=!on;b.setAttribute('aria-expanded',on);
    d.querySelector('.on')?.classList.remove('on');
    if(on){yearSeen(d.lastChild);yearSeen(b);}
  }
}
/* kdyz se sloupec nevejde, posune se tak, aby bylo tlacitko videt */
function yearSeen(b){const x=$('#years'),B=b.getBoundingClientRect(),X=x.getBoundingClientRect();if(B.top<X.top)x.scrollTop-=X.top-B.top;else if(B.bottom>X.bottom)x.scrollTop+=B.bottom-X.bottom;}
function markYear(){
  const top=$('#photos').scrollTop;if(YJUMP&&YJUMP.top!==top)YJUMP=null;
  // na konci seznamu uz nejde dorolovat az k cili, zvyrazni se ale to, na co se kliklo
  const at=(YJUMP?YJUMP.y:top)+10,last=q=>{let cur=null;for(const b of document.querySelectorAll(q)){if(+b.dataset.y<=at)cur=b;b.classList.remove('on');}cur?.classList.add('on');return cur;};
  const y=last('#years>button'),m=last('#years .yms:not([hidden]) button');
  const mine=m&&m.parentNode.previousElementSibling===y;if(m&&!mine)m.classList.remove('on');
  const cur=mine?m:y;if(cur&&cur!==YCUR)yearSeen(cur);YCUR=cur;
}

/* ---- filtry ---- */
const noFilter=()=>({people:[],any:false,country:'',places:[],cams:[],tags:[],from:'',to:'',is:[],user:'',box:null});
let F=noFilter(),KEEPF=false,BASE=[],OF=new Map(),INALB=new Set(),TRIPS=null,PICKP=null;
const IS={fav:['Oblíbené',i=>i.fav],people:['Jsou na ní známí lidé',i=>OF.has(i.id)],noalbum:['Není v žádném albu',i=>!INALB.has(i.id)],noplace:['Bez polohy',i=>i.la==null&&i.p==null],nodate:['Bez data',i=>i.s==null],nodup:['Skrýt duplicity',i=>!i.dup],motion:['Pohyblivé fotky',i=>window.MO?.has(i.id)]};
const day=s=>Date.parse(s+'T00:00:00Z')/1000;
/* skip = skupina, ktera se nepocita; diky tomu ukazuji volby pocet, ktery po kliknuti opravdu pribude */
function passes(i,skip){
  if(F.is.length&&!F.is.every(k=>k===skip||IS[k][1](i)))return false;
  if(F.user&&i.u!==+F.user)return false;
  if(F.from&&!(i.s!=null&&i.s>=day(F.from)))return false;
  if(F.to&&!(i.s!=null&&i.s<day(F.to)+86400))return false;
  if(F.box&&!(i.la!=null&&i.la>=F.box[0]&&i.la<=F.box[2]&&i.lo>=F.box[1]&&i.lo<=F.box[3]))return false;
  if(skip!=='country'&&F.country&&(i.p==null||CAT.places[i.p].c!==F.country))return false;
  if(skip!=='places'&&F.places.length&&!F.places.includes(i.p))return false;
  if(skip!=='cams'&&F.cams.length&&!F.cams.includes(i.c))return false;
  if(F.tags.length&&!(i.t&&F.tags.every(t=>i.t.includes(t))))return false;
  if(F.people.length&&!(skip==='people'&&F.any)){const o=OF.get(i.id);if(!o||!(F.any?F.people.some(p=>o.includes(p)):F.people.every(p=>o.includes(p))))return false;}
  return true;
}
const filterCount=()=>F.people.length+F.places.length+F.cams.length+F.tags.length+F.is.length+['country','from','to','user','box'].filter(k=>F[k]).length;
function setF(ch){Object.assign(F,ch);$('#photos').scrollTop=0;buildList();}
function goFilter(ch,v){F=Object.assign(noFilter(),ch);KEEPF=true;if(ROUTE.v===v){KEEPF=false;buildList();}else location.hash=v;}
const dm=s=>s.split('-').reverse().map(Number).join('. ');
const nameOf={people:id=>who(id)?.name||'Nepojmenovaný',places:id=>CAT.places[id]?.n,cams:id=>CAT.cameras.find(c=>c.id===id)?.name,tags:id=>CAT.tags.find(t=>t.id===id)?.name,is:k=>IS[k][0]};
let FQ={};
function filterUi(){
  const n=filterCount(),box=$('#chips');box.innerHTML='';box.hidden=!n;
  const b=$('#fBtn');b.textContent=n?tf('Filtry ({0})',n):t('Filtry');b.classList.toggle('on',PREF.panel||n>0);b.setAttribute('aria-expanded',PREF.panel);
  for(const k in nameOf)F[k].forEach(x=>box.append(button(nameOf[k](x)||'?',()=>setF({[k]:F[k].filter(y=>y!==x)}))));
  if(F.country)box.append(button(F.country,()=>setF({country:'',places:[]})));
  if(F.from)box.append(button(tf('od {0}',dm(F.from)),()=>setF({from:''})));
  if(F.to)box.append(button(tf('do {0}',dm(F.to)),()=>setF({to:''})));
  if(F.user)box.append(button(CAT.users.find(u=>u.id===+F.user)?.name||'Vlastník',()=>setF({user:''})));
  if(F.box)box.append(button('Výřez mapy',()=>setF({box:null})));
  if(n)box.append(button('Zrušit filtry',()=>setF(noFilter()),'clear'));
  $('#filt').hidden=!PREF.panel;if(PREF.panel)panel();
}
const panelShow=on=>{PREF.panel=on;savePref();filterUi();if(ROUTE.v==='map')mapShow();};
$('#fBtn').onclick=()=>panelShow(!PREF.panel);
/* Na mobilu panel lezi pres fotky: zavre ho i klepnuti vedle a po otevreni stranky nezacina nad nimi. */
const NARROW=matchMedia('(max-width:760px)');
if(NARROW.matches)PREF.panel=false;
$('main').addEventListener('click',e=>{if(!NARROW.matches||$('#filt').hidden||!e.isTrusted||e.target.closest('#filt,#fBtn')||!e.target.isConnected)return;e.stopPropagation();e.preventDefault();panelShow(false);},true);
/* skupina voleb: vybrane, pak nejcastejsi, u dlouhych seznamu s hledanim */
function facet(root,k,title,opts,counts,extra){
  opts=opts.filter(o=>counts.get(o.id)||F[k].includes(o.id)).sort((a,b)=>(counts.get(b.id)||0)-(counts.get(a.id)||0));
  if(!opts.length)return;
  const h=document.createElement('h2');h.textContent=title;if(extra)h.append(extra);root.append(h);
  const list=document.createElement('div');list.className='opts';
  const fill=()=>{list.innerHTML='';const q=plain(FQ[k]||'');
    const on=opts.filter(o=>F[k].includes(o.id)),off=opts.filter(o=>!F[k].includes(o.id)&&plain(o.name).includes(q));
    on.concat(off.slice(0,q?40:10)).forEach(o=>{const sel=F[k].includes(o.id),b=button('',()=>setF({[k]:sel?F[k].filter(x=>x!==o.id):F[k].concat(o.id)}));
      b.innerHTML=`${esc(o.name)}<span>${num(counts.get(o.id)||0)}</span>`;b.classList.toggle('on',sel);b.setAttribute('aria-pressed',sel);list.append(b);});
    if(off.length>10&&!q){const m=document.createElement('span');m.className='muted';m.textContent=tf('a dalších {0}',num(off.length-10));list.append(m);}};
  if(opts.length>10){const i=document.createElement('input');i.placeholder='Najít další';i.setAttribute('aria-label',t(title));i.dataset.k=k;i.value=FQ[k]||'';i.oninput=()=>{FQ[k]=i.value;fill();};root.append(i);}
  root.append(list);fill();
}
const plain=s=>String(s).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();
function panel(){
  const P=$('#filt'),top=P.scrollTop,foc=document.activeElement?.dataset?.k;P.innerHTML='';
  const bar=document.createElement('div');bar.className='fbar';bar.innerHTML=`<b>${t('Filtry')}</b>`;bar.append(button('Zavřít',()=>{panelShow(false);$('#fBtn').focus();},'acc'));P.append(bar);
  const src=BASE.filter(i=>(!HITS||FOUND||HITS.has(i.id))&&(!PREF.fType||!!i.v===(PREF.fType==='v')));
  const count=(skip,get)=>{const m=new Map();for(const i of src)if(passes(i,skip)){const v=get(i);if(Array.isArray(v))for(const x of v)m.set(x,(m.get(x)||0)+1);else if(v!=null)m.set(v,(m.get(v)||0)+1);}return m;};
  const head=t=>{const h=document.createElement('h2');h.textContent=t;P.append(h);return h;};
  if(PREF.saved.length||filterCount()){
    const h=head('Uložené filtry');
    if(filterCount()&&!F.box)h.append(button('Uložit současný',()=>askName('Uložit filtr',[...document.querySelectorAll('#chips button:not(.clear)')].map(b=>b.textContent).join(', '),'Uložit',name=>{PREF.saved=PREF.saved.filter(x=>x.name!==name).concat({name,f:portable(F)});savePref();filterUi();},'Název filtru')));
    window.smartOffer?.(h);
    const o=document.createElement('div');o.className='opts';
    PREF.saved.forEach(x=>{const b=button(x.name,()=>{setF(unpack(x.f));});const d=button('✕',()=>{PREF.saved=PREF.saved.filter(y=>y!==x);savePref();filterUi();},'ghost');d.setAttribute('aria-label',tf('Smazat filtr {0}',x.name));o.append(b,d);});P.append(o);
  }
  const mode=F.people.length>1?button(F.any?'Kdokoli z nich':'Všichni najednou',()=>setF({any:!F.any})):null;
  facet(P,'people','Lidé',CAT.people,count('people',i=>OF.get(i.id)),mode);
  head('Období');
  const d=document.createElement('div');d.className='two';d.innerHTML=`<label>Od<input type="date" id="pFrom" value="${F.from}"></label><label>Do<input type="date" id="pTo" value="${F.to}"></label>`;P.append(d);
  for(const [id,k] of [['#pFrom','from'],['#pTo','to']])$(id).onchange=e=>{const v=e.target.value;if(!v||+v.slice(0,4)>1800)setF({[k]:v});};
  const lands=count('country',i=>i.p==null?null:CAT.places[i.p].c);
  if(lands.size){
    head('Místo');const s=document.createElement('select');s.setAttribute('aria-label','Země');
    s.innerHTML='<option value="">Všechny země</option>'+[...lands].sort((a,b)=>b[1]-a[1]).map(([c,n])=>`<option value="${esc(c)}">${esc(c)} (${num(n)})</option>`).join('');
    if(F.country&&!lands.has(F.country))s.insertAdjacentHTML('beforeend',`<option value="${esc(F.country)}">${esc(F.country)}</option>`);
    s.value=F.country;s.onchange=()=>setF({country:s.value,places:[]});P.append(s);
    facet(P,'places','Obec nebo oblast',CAT.places.map((p,id)=>({id,name:p.n})),count('places',i=>i.p));
  }
  facet(P,'tags','Co je na fotce',CAT.tags,count('tags',i=>i.t));
  facet(P,'cams','Fotoaparát',CAT.cameras,count('cams',i=>i.c));
  head('Další');const o=document.createElement('div');o.className='opts';
  for(const k in IS){const on=F.is.includes(k),b=button(IS[k][0],()=>setF({is:on?F.is.filter(x=>x!==k):F.is.concat(k)}));b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);o.append(b);}
  P.append(o);
  const us=CAT.users.filter(u=>u.has);
  if(us.length>1&&!PREF.user){head('Vlastník');const s=document.createElement('select');s.setAttribute('aria-label','Vlastník');s.innerHTML='<option value="">Všichni</option>'+us.map(u=>`<option value="${u.id}">${esc(u.name)}</option>`).join('');s.value=F.user;s.onchange=()=>setF({user:s.value});P.append(s);}
  P.scrollTop=top;if(foc)P.querySelector(`input[data-k="${foc}"]`)?.focus();
}
/* mista a stitky maji jen docasna cisla, ulozeny filtr si proto pamatuje nazvy */
const portable=f=>({...f,box:null,places:f.places.map(i=>CAT.places[i].c+'|'+CAT.places[i].n),tags:f.tags.map(nameOf.tags)});
const unpack=f=>({...noFilter(),...f,places:f.places.map(k=>CAT.places.findIndex(p=>p.c+'|'+p.n===k)).filter(i=>i>=0),tags:f.tags.map(n=>CAT.tags.find(t=>t.name===n)?.id).filter(i=>i!=null),people:f.people.filter(who),cams:f.cams.filter(nameOf.cams)});

/* ---- mapa ---- */
/* Souradnice sveta 0..1 v Mercatorove projekci, meritko 256*2^z pixelu. */
const MZ=18,merc=la=>.5-Math.log(Math.tan(Math.PI/4+la*Math.PI/360))/(2*Math.PI),unmerc=y=>Math.atan(Math.sinh(Math.PI*(1-2*y)))*180/Math.PI,mx=lo=>lo/360+.5;
let M=null,PTS=[],WORLD=null,MAPGO=null,PINS=[],mapT;
const scale=()=>256*2**M.z;
async function loadWorld(){
  const b=atob(await (await fetch('/api/world')).text());let p=0;
  const v=()=>{let n=0,s=0,c;do{c=b.charCodeAt(p++);n|=(c&127)<<s;s+=7;}while(c&128);return (n>>>1)^-(n&1);};
  const path=new Path2D();
  while(p<b.length){let n=v(),x=0,y=0;for(let i=0;i<n;i++){x+=v();y+=v();const X=mx(x/100),Y=merc(Math.max(-85,Math.min(85,y/100)));i?path.lineTo(X,Y):path.moveTo(X,Y);}path.closePath();}
  WORLD=path;if(ROUTE.v==='map')mapDraw();
}
function mapData(){
  if(!WORLD&&!loadWorld.on){loadWorld.on=true;loadWorld().catch(()=>{loadWorld.on=false;});}
  PTS=LIST.map((i,n)=>({x:mx(i.lo),y:merc(i.la),n}));
  if(MAPGO){M={x:mx(MAPGO.lo),y:merc(MAPGO.la),z:15};MAPGO=null;}
  else if(!M||KEEPM!==filterKey())fit(PTS,PTS.length>200?.03:0); // par dalekych cest nema oddalit mapu na cely svet
  KEEPM=filterKey();mapShow();
}
let KEEPM='';const filterKey=()=>JSON.stringify([F.people,F.country,F.places,F.from,F.to,F.box]);
function mapShow(){
  $('#mTiles').textContent=PREF.tiles?'Vypnout podrobnou mapu':'Zapnout podrobnou mapu';
  $('#mapCredit').innerHTML=PREF.tiles?'© <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener noreferrer">přispěvatelé OpenStreetMap</a>':'Obrysy států: Natural Earth. Mapa nic neposílá na internet.';
  mapDraw();pins();
}
function fit(pts,trim=0){
  const W=$('#map').clientWidth||900,H=$('#map').clientHeight||600;
  if(!pts.length){M=M||{x:mx(15.5),y:merc(49.8),z:6};return;}
  const xs=pts.map(p=>p.x).sort((a,b)=>a-b),ys=pts.map(p=>p.y).sort((a,b)=>a-b),q=Math.floor(xs.length*trim),e=xs.length-1-q,a=xs[q],b=xs[e],c=ys[q],d=ys[e];
  M={x:(a+b)/2,y:(c+d)/2,z:Math.max(1.5,Math.min(16,Math.log2(Math.min((W-140)/Math.max(b-a,1e-9),(H-140)/Math.max(d-c,1e-9))/256)))};
}
function mapDraw(){
  const m=$('#map'),W=m.clientWidth,H=m.clientHeight;if(!W||!M)return;
  M.z=Math.max(1,Math.min(MZ,M.z));M.y=Math.max(0,Math.min(1,M.y));M.x=Math.max(0,Math.min(1,M.x));
  const c=$('#world'),r=devicePixelRatio||1,s=scale();if(c.width!==Math.round(W*r)||c.height!==Math.round(H*r)){c.width=Math.round(W*r);c.height=Math.round(H*r);}
  const g=c.getContext('2d');g.setTransform(1,0,0,1,0,0);g.clearRect(0,0,c.width,c.height);
  if(WORLD){g.setTransform(s*r,0,0,s*r,(W/2-M.x*s)*r,(H/2-M.y*s)*r);g.fillStyle='#232a35';g.fill(WORLD,'evenodd');g.lineWidth=1/s;g.strokeStyle='#5a6780';g.stroke(WORLD);}
  tiles(W,H,s);
  PINS.forEach(p=>{p.el.style.left=(p.x-M.x)*s+W/2+'px';p.el.style.top=(p.y-M.y)*s+H/2+'px';});
}
const TILES=new Map();
function tiles(W,H,s){
  const box=$('#tiles');if(!PREF.tiles){box.innerHTML='';TILES.clear();return;}
  const z=Math.max(0,Math.min(MZ,Math.round(M.z))),n=2**z,t=s/n,x0=M.x*s-W/2,y0=M.y*s-H/2,want=new Set();
  for(let x=Math.max(0,Math.floor(x0/t));x<n&&x*t<x0+W;x++)for(let y=Math.max(0,Math.floor(y0/t));y<n&&y*t<y0+H;y++){
    const k=z+'/'+x+'/'+y;want.add(k);let i=TILES.get(k);
    if(!i){i=new Image();i.alt='';i.draggable=false;i.onload=()=>i.classList.add('ld');i.dataset.src=`/api/tile?z=${z}&x=${x}&y=${y}`;TILES.set(k,i);box.append(i);}
    const L=Math.round(x*t-x0),Tp=Math.round(y*t-y0);i.style.left=L+'px';i.style.top=Tp+'px';i.style.width=Math.round((x+1)*t-x0)-L+'px';i.style.height=Math.round((y+1)*t-y0)-Tp+'px';
  }
  TILES.forEach((i,k)=>{if(!want.has(k)){i.remove();if(!i.complete)i.src='';TILES.delete(k);}});
  clearTimeout(tiles.t);tiles.t=setTimeout(()=>TILES.forEach(i=>{if(i.dataset.src){i.src=i.dataset.src;delete i.dataset.src;}}),150); // jen podklad, u ktereho se clovek zastavi
}
const inView=(p,pad=0)=>{const s=scale(),m=$('#map');return Math.abs(p.x-M.x)*s<m.clientWidth/2+pad&&Math.abs(p.y-M.y)*s<m.clientHeight/2+pad;};
function pins(){
  if(!M||!$('#map').clientWidth)return;
  const s=scale(),cells=new Map(),g=84/s;let seen=0;
  for(const p of PTS){if(!inView(p,60))continue;if(inView(p))seen++;const k=Math.floor(p.x/g)+':'+Math.floor(p.y/g);const c=cells.get(k);if(c){c.push(p);}else cells.set(k,[p]);}
  let cl=[...cells.values()].map(a=>({a,x:a.reduce((t,p)=>t+p.x,0)/a.length,y:a.reduce((t,p)=>t+p.y,0)/a.length})).sort((a,b)=>b.a.length-a.a.length);
  const out=[]; // sousedni hromadky, ktere by se prekryvaly, se spoji
  for(const c of cl){const o=out.find(o=>Math.hypot(o.x-c.x,o.y-c.y)*s<62);if(o)o.a=o.a.concat(c.a);else out.push(c);}
  const box=$('#pins');box.innerHTML='';
  PINS=out.map(c=>{
    const el=document.createElement('button'),n=c.a.reduce((m,p)=>Math.min(m,p.n),Infinity),it=LIST[n];el.className='pin';
    const names=new Map();c.a.forEach(p=>{const q=LIST[p.n].p;if(q!=null)names.set(q,(names.get(q)||0)+1);});
    const name=names.size?CAT.places[[...names].sort((a,b)=>b[1]-a[1])[0][0]].n:'';
    el.innerHTML=`<img alt="" src="${img(it.id)}">${c.a.length>1?`<b>${num(c.a.length)}</b>`:''}${name?`<span>${esc(name)}</span>`:''}`;
    el.setAttribute('aria-label',`${name||'Bez názvu'}, ${items(c.a.length)}`);
    el.onclick=()=>{
      if(c.a.length===1)return openViewer(n);
      const xs=c.a.map(p=>p.x),ys=c.a.map(p=>p.y),w=span(xs),h=span(ys);
      if(M.z>=MZ-.5||Math.max(w,h)*256*2**MZ<84){const e=1e-6;return goArea(Math.min(...ys)-e,Math.min(...xs)-e,Math.max(...ys)+e,Math.max(...xs)+e);}
      const z=M.z;fit(c.a);M.z=Math.min(MZ,Math.max(M.z,z+1));mapDraw();pins();
    };
    box.append(el);return {el,x:c.x,y:c.y};
  });
  $('#mShow').textContent=tf('Zobrazit {0} z výřezu',items(seen));$('#mShow').disabled=!seen;mapDraw();
}
const span=a=>{let lo=Infinity,hi=-Infinity;for(const x of a){if(x<lo)lo=x;if(x>hi)hi=x;}return hi-lo;};
function goArea(y0,x0,y1,x1){KEEPF=true;F.box=[unmerc(y1),(x0-.5)*360,unmerc(y0),(x1-.5)*360];KEEPM=filterKey();location.hash='library';}
$('#mShow').onclick=()=>{const s=scale(),w=$('#map').clientWidth/2/s,h=$('#map').clientHeight/2/s;goArea(M.y-h,M.x-w,M.y+h,M.x+w);};
function zoomBy(d,px,py){
  const m=$('#map'),W=m.clientWidth,H=m.clientHeight;px=px??W/2;py=py??H/2;
  let s=scale();const x=M.x+(px-W/2)/s,y=M.y+(py-H/2)/s;M.z=Math.max(1,Math.min(MZ,M.z+d));s=scale();M.x=x-(px-W/2)/s;M.y=y-(py-H/2)/s;
  mapDraw();clearTimeout(mapT);mapT=setTimeout(pins,160);
}
$('#mIn').onclick=()=>zoomBy(1);$('#mOut').onclick=()=>zoomBy(-1);$('#mFit').onclick=()=>{fit(PTS);mapDraw();pins();};
$('#mTiles').onclick=()=>{
  if(PREF.tiles){PREF.tiles=false;savePref();return mapShow();}
  ask('Zapnout podrobnou mapu?','Mapový podklad se stáhne ze serverů OpenStreetMap. Ty uvidí tvoji IP adresu a která místa mapy si prohlížíš. Fotky, jména ani přesné polohy fotek se neposílají. Stažené části zůstanou 30 dní na tomto počítači.','Zapnout',()=>{PREF.tiles=true;savePref();mapShow();});
};
{
  const m=$('#map'),P=new Map();let moved=0,gap=0;
  m.addEventListener('wheel',e=>{e.preventDefault();const r=m.getBoundingClientRect();zoomBy(-Math.sign(e.deltaY)*Math.min(1,Math.abs(e.deltaY)/200+.15),e.clientX-r.left,e.clientY-r.top);},{passive:false});
  m.addEventListener('pointerdown',e=>{if(e.target.closest('.mapui,#mapCredit')||e.button)return;P.set(e.pointerId,[e.clientX,e.clientY]);moved=0;gap=0;});
  addEventListener('pointermove',e=>{
    const o=P.get(e.pointerId);if(!o)return;const s=scale(),dx=e.clientX-o[0],dy=e.clientY-o[1];
    if(!moved&&Math.hypot(dx,dy)<5&&P.size<2)return;
    moved=1;m.classList.add('drag');P.set(e.pointerId,[e.clientX,e.clientY]);
    if(P.size===2){const [a,b]=[...P.values()],d=Math.hypot(a[0]-b[0],a[1]-b[1]),r=m.getBoundingClientRect();if(gap)zoomBy(Math.log2(d/gap),(a[0]+b[0])/2-r.left,(a[1]+b[1])/2-r.top);gap=d;}
    else{M.x-=dx/s;M.y-=dy/s;mapDraw();}
  });
  const up=e=>{if(!P.delete(e.pointerId))return;gap=0;if(!P.size){m.classList.remove('drag');if(moved)pins();}};
  addEventListener('pointerup',up);addEventListener('pointercancel',up);
  m.addEventListener('click',e=>{if(moved&&!e.target.closest('.mapui')){e.stopPropagation();e.preventDefault();}moved=0;},true); // tazeni pres nahled neni kliknuti
  m.addEventListener('dblclick',e=>{if(e.target.closest('.pin,.mapui'))return;const r=m.getBoundingClientRect();zoomBy(1,e.clientX-r.left,e.clientY-r.top);});
  m.addEventListener('dragstart',e=>e.preventDefault());
  new ResizeObserver(()=>{if(CAT&&M&&ROUTE.v==='map'){mapDraw();clearTimeout(mapT);mapT=setTimeout(pins,100);}}).observe(m);
}

/* ---- vylety a vzpominky ---- */
async function loadTrips(){
  $('#photos').hidden=$('#tools').hidden=$('#years').hidden=true;$('#page').hidden=false;$('#page').innerHTML='<div class="empty">Hledám výlety</div>';
  const user=PREF.user;
  try{const t=(await api('/api/trips?user='+user)).items;if(user!==PREF.user)return;TRIPS=t;if(['trips','trip'].includes(ROUTE.v))render();}catch(e){$('#page').innerHTML='<div class="empty">Výlety se nepodařilo načíst.</div>';fail(e);}
}
function range(a,b){const f=(s,o)=>fmt(s,new Intl.DateTimeFormat(LOC,{timeZone:'UTC',...o})),A=new Date(a*1000),B=new Date(b*1000),D={day:'numeric',month:'numeric',year:'numeric'};
  if(a===b)return f(a,D);return f(a,A.getUTCFullYear()===B.getUTCFullYear()?{day:'numeric',month:'numeric'}:D)+' – '+f(b,D);}
/* vlastni nazev, jinak misto; tripName k mistu prida dny, vlastni nazev necha, jak je */
const tripPlace=(tp,none='Výlet')=>tp.name||(tp.place?tp.place+(tp.country&&tp.country!=='Česko'?', '+tp.country:''):t(none));
const tripName=tp=>tp.name||tripPlace(tp)+' '+range(tp.a,tp.b);
function tripsPage(){
  if(!TRIPS)return loadTrips();
  $('#sub').textContent=unit(TRIPS.length,'trips');
  let h='',year=null;
  for(const tp of TRIPS){const y=new Date(tp.a*1000).getUTCFullYear();if(y!==year){if(year!==null)h+='</div>';h+=`<h2 class="sect">${y}</h2><p></p><div class="tiles wide">`;year=y;}
    h+=`<button class="tile" onclick="location.hash='trip/${tp.id}'"><div class="ph"><img alt="" loading="lazy" src="${img(tp.cover)}"></div><b>${esc(tripPlace(tp,'Neznámé místo'))}</b><span>${range(tp.a,tp.b)} · ${items(tp.ids.length)}</span></button>`;}
  $('#page').innerHTML=TRIPS.length?`<p class="muted" style="margin:0">Dny, kdy se fotilo víc než 30 km od místa, kde ten rok fotíte nejčastěji.</p>${h}</div>`:'<div class="empty">Z polohy fotek se žádný výlet poznat nedá.</div>';
}
async function setTripCover(tp,id){
  try{await api('/api/trip_cover',{trip:tp.id,user:+PREF.user||null,id});}catch(e){return fail(e);}
  tp.cover=id;const now=TRIPS?.find(x=>x.id===tp.id);if(now)now.cover=id;
  clearSel();toast(t('Fotka výletu je změněná')+'.');
}
const tripPhotos=tp=>tp.ids.map(i=>BYID.get(i)).filter(i=>i&&!i.v);
function tripCoverDlg(tp){
  const all=tripPhotos(tp),photos=[...all.filter(i=>i.fav),...all.filter(i=>!i.fav)];
  openDlg(`<h2>${t('Změnit fotku')}</h2><p>${t('Klikni na fotku, která má výlet zastupovat.')}${all.some(i=>i.fav)?' '+t('Nahoře jsou oblíbené.'):''}</p><div class="faces pick big"></div><div class="btns"><button type="button" id="fMore"></button><button type="button" data-close>${t('Zrušit')}</button></div>`);
  faceGrid(photos.map(i=>({id:i.id,name:i.n})),i=>{dlg.close();setTripCover(tp,i.id);},(i,b)=>{b.setAttribute('aria-label',i.name||t('Fotka'));if(i.id===tp.cover){b.classList.add('on');b.setAttribute('aria-current','true');}return `<img alt="" loading="lazy" src="${img(i.id)}">`;});
}
async function setTripName(tp,name){
  try{await api('/api/trip_name',{trip:tp.id,user:+PREF.user||null,name});}catch(e){return fail(e);}
  const now=TRIPS?.find(x=>x.id===tp.id);if(now)now.name=name;
  if(['trips','trip'].includes(ROUTE.v))render();
  toast(t(name?'Výlet je přejmenovaný':'Výlet má zase původní název')+'.');
}
function tripNameDlg(tp){
  const old=tripPlace(tp);
  askName('Přejmenovat výlet',old,'Uložit',name=>{if(name!==old)setTripName(tp,name);},'Název výletu');
  if(tp.name){const b=button(t('Vrátit původní název'),()=>{dlg.close();setTripName(tp,'');},'ghost');b.type='button';dlg.querySelector('.btns').prepend(b);}
}
function tripActions(tp){
  const act=$('#actions');
  if(tripPhotos(tp).length>1)act.append(button('Změnit fotku',()=>tripCoverDlg(tp)));
  act.append(button('Přejmenovat',()=>tripNameDlg(tp)));
  act.append(button('Na mapě',()=>goFilter({from:iso(tp.a),to:iso(tp.b)},'map')),button('Export',()=>exportDlg(tp.ids,iso(tp.a)+' '+(tp.name||tp.place||t('Výlet')))));
  act.append(button('Vytvořit album',()=>askName('Nové album z výletu',tripName(tp),'Vytvořit',name=>op({op:'album_create',name,ids:tp.ids.filter(i=>BYID.has(i))},tf('Album {0} je vytvořené',name)).then(r=>{if(r.album&&album(r.album))location.hash='album/'+r.album;},quiet)),'acc'));
}
const iso=s=>new Date(s*1000).toISOString().slice(0,10);
let MEM=null; // den, ke kteremu se vzpomina
const today=()=>{const d=new Date();return Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/1000;};
function memories(){
  const d=new Date((MEM??today())*1000),y=d.getUTCFullYear(),near=new Set();
  for(let k=-1;k<=1;k++){const x=new Date(d.getTime()+k*864e5);near.add(x.getUTCMonth()*100+x.getUTCDate());}
  return CAT.items.filter(i=>{if(i.s==null)return false;const t=new Date(i.s*1000);return near.has(t.getUTCMonth()*100+t.getUTCDate())&&t.getUTCFullYear()<y;});
}
function memoryActions(){
  const m=MEM??today(),go=k=>()=>{MEM=m+k*86400;$('#photos').scrollTop=0;render();};
  $('#title').textContent=tf('Vzpomínky na {0}',fmt(m,new Intl.DateTimeFormat(LOC,{day:'numeric',month:'long',timeZone:'UTC'})));
  $('#actions').append(button('← Den zpět',go(-1)),button('Dnes',()=>{MEM=null;render();}),button('Den dopředu →',go(1)));
}

/* ---- hromadne akce ---- */
function clearSel(){SEL.clear();ANCHOR=null;selChanged();}
/* akce s jednou fotkou z prohlizece nesmi zahodit zbytek vyberu */
function unselect(ids){ids.forEach(i=>SEL.delete(i));ANCHOR=null;selChanged();}
function selChanged(){
  if(CV)cvMarks();
  if(!$('#viewer').hidden)selBtn();
  document.body.classList.toggle('sel',SEL.size>0);
  document.querySelectorAll('#canvas .cell').forEach(c=>c.classList.toggle('on',SEL.has(+c.dataset.id)));
  const bar=$('#selbar');bar.hidden=!SEL.size;if(!SEL.size)return;
  bar.innerHTML='<b>'+tf('Vybráno {0}',num(SEL.size))+'</b>';
  const ids=[...SEL];
  if(ROUTE.v==='trash')bar.append(button('Obnovit',()=>op({op:'recover',ids},'Obnoveno').then(clearSel,()=>{}),'acc'),button('Smazat natrvalo',()=>purgeAsk(ids),'bad'));
  else{
    if(ROUTE.v==='best')window.bestBar?.(bar,ids);
    if(ROUTE.v==='smartalbum')window.smartBar?.(bar,ids);
    bar.append(button('Do alba',()=>pickAlbum(ids),ROUTE.v==='best'?'':'acc'));
    if(ROUTE.v==='album'){
      bar.append(button('Odebrat z alba',()=>removeFromAlbum(ids)));
      if(ids.length===1&&ids[0]!==album(ROUTE.id).cover)bar.append(button('Nastavit jako obal',()=>op({op:'album_cover',album:ROUTE.id,id:ids[0]},'Obal alba je nastavený').then(clearSel,()=>{})));
    }
    if(ROUTE.v==='person'&&who(ROUTE.id)){
      const p=who(ROUTE.id);
      bar.append(button(p.name?tf('Není to {0}',p.name):'Tenhle člověk to není',()=>ask('Odebrat fotky od člověka?',tf('{0} už nebude patřit k {1}. Fotky v knihovně zůstanou. Zpátky je jde přidat jen po jedné.',items(ids.length),p.name||t('téhle skupině')),'Odebrat',()=>op({op:'person_remove',person:p.id,ids},'Odebráno od člověka').then(clearSel,quiet),true)));
      if(p.name&&ids.length===1)bar.append(button('Nastavit jako fotku osoby',()=>op({op:'person_cover',person:p.id,id:ids[0]},'Fotka osoby je změněná').then(clearSel,quiet)));
    }
    bar.append(button(ids.length>1?'Na fotkách je i…':'Na fotce je i…',()=>markDlg(ids)));
    if(ROUTE.v==='trip'&&ids.length===1&&!BYID.get(ids[0])?.v){
      const tp=TRIPS?.find(x=>x.id===ROUTE.id);
      if(tp&&tp.cover!==ids[0])bar.append(button('Nastavit jako fotku výletu',()=>setTripCover(tp,ids[0])));
    }
    const allFav=ids.every(i=>BYID.get(i)?.fav);
    bar.append(button(allFav?'Zrušit oblíbené':'Oblíbené',()=>op({op:allFav?'fav_remove':'fav_add',ids},allFav?'Odebráno z oblíbených':'Přidáno do oblíbených').then(clearSel,()=>{})));
    if(window.seriesDlg&&ids.some(i=>BYID.has(i)&&(CAT.me==null||BYID.get(i).u===CAT.me)))bar.append(button('Opravit datum',()=>seriesDlg(ids)));
    if(!['best','cleanup'].includes(ROUTE.v))window.bestBar?.(bar,ids);
    bar.append(button('Export',()=>exportDlg(ids)));
    if(ids.length>1)bar.append(button('Koláž / GIF',()=>collageDlg({ids,exact:true})));
    const pics=ids.filter(i=>BYID.has(i)&&!BYID.get(i).v);
    if(window.editMany&&pics.length)bar.append(button('Upravit',()=>editMany(pics)));
    const vids=ids.filter(i=>BYID.get(i)?.v&&BYID.get(i).u===CAT.me);
    if(vids.length)bar.append(button('Zkomprimovat',()=>compressDlg(vids)));
    if(ids.length>4)bar.append(button('Sestřih',()=>filmDlg({ids})));
    if(window.copyDlg&&CAT.me!=null&&ids.some(i=>BYID.has(i)&&BYID.get(i).u!==CAT.me))bar.append(button('Zkopírovat ke mně',()=>copyDlg(ids)));
    bar.append(button('Do koše',()=>toTrash(ids)));
  }
  const fresh=notMine(LIST);if(fresh.length<LIST.length&&!fresh.every(i=>SEL.has(i.id)))bar.append(button('Vybrat nezkopírované',()=>{fresh.forEach(i=>SEL.add(i.id));selChanged();},'ghost'));
  if(SEL.size<LIST.length)bar.append(button('Vybrat vše',()=>{LIST.forEach(i=>SEL.add(i.id));selChanged();},'ghost'));
  bar.append(button('Zrušit výběr',clearSel,'ghost'));
}
let BUSY=false;
async function op(body,done,undo){
  if(BUSY){toast('Ještě dobíhá předchozí změna.');throw new Error('busy');}
  BUSY=true;document.body.style.cursor='progress';
  try{
    const r=await api('/api/op',body);
    await refresh();
    toast(r.warning?t(r.warning)+'.':t(done)+'.'+(r.stale?' '+t('Zařízení změnu ještě zpracovává, objeví se za chvíli.'):''),undo?{action:'Vrátit',run:undo}:{});
    return r;
  }catch(e){fail(e);throw e;}
  finally{BUSY=false;document.body.style.cursor='';}
}
const quiet=()=>{};
function removeFromAlbum(ids){const id=ROUTE.id;op({op:'album_remove',album:id,ids},'Odebráno z alba',()=>op({op:'album_add',album:id,ids},'Vráceno do alba').catch(quiet)).then(clearSel,quiet);}
function toTrash(ids,then){
  const foreign=CAT.me!=null&&ids.some(i=>BYID.get(i)?.u!==CAT.me);
  ask('Přesunout do koše?',tf('Přesune se {0}. Z koše je jde obnovit.',items(ids.length))+cleanWarn(ids)+(window.moWarn?.(ids)||'')+(foreign?t(' Výběr obsahuje fotky jiného uživatele, ty zařízení nejspíš smazat nedovolí.'):''),'Do koše',
    ()=>op({op:'trash',ids},'Přesunuto do koše',()=>op({op:'recover',ids},'Obnoveno').catch(quiet)).then(()=>{unselect(ids);then?.();},quiet),true);
}
function pickAlbum(ids){
  openDlg(`<h2>Přidat do alba</h2><div class="row" style="flex-wrap:nowrap"><input id="pQ" placeholder="Najít album nebo napsat název nového" aria-label="Album"><button class="acc" id="pNew">Vytvořit</button></div><div class="pick" id="pList"></div><div class="btns"><button data-close>Zrušit</button></div>`);
  const add=a=>{dlg.close();const fresh=ids.filter(i=>!a.ids.includes(i));
    if(!fresh.length)return toast('Všechno už v albu je.');
    op({op:'album_add',album:a.id,ids:fresh},tf('Přidáno do alba {0}',a.name)).then(()=>unselect(ids),quiet);};
  const list=()=>{const q=$('#pQ').value.trim().toLowerCase(),box=$('#pList');box.innerHTML='';$('#pNew').disabled=!q;
    sortedAlbums(true).filter(a=>a.name.toLowerCase().includes(q)).forEach(a=>{const b=button('',()=>add(a));b.innerHTML=`${a.cover?`<img alt="" src="${img(a.cover)}">`:'<i></i>'}${esc(a.name)}<span>${num(a.ids.length)}</span>`;box.append(b);});};
  $('#pQ').oninput=list;list();$('#pQ').focus();
  $('#pNew').onclick=()=>{const name=$('#pQ').value.trim();dlg.close();op({op:'album_create',name,ids},tf('Album {0} je vytvořené',name)).then(()=>unselect(ids),quiet);};
}

/* ---- uklid ---- */
/* Vyuziva mrizku knihovny: skupina podobnych fotek je v ni misto dne, vybrane fotky jdou do kose. */
const CTABS=[['copies','Téměř stejné'],['kinds','Malůvky, WhatsApp, bez lidí'],['series','Série'],['blurry','Rozmazané'],['shots','Snímky obrazovky'],['videos','Největší videa'],['stamps','Razítka ve fotkách'],['bad','Nešlo porovnat']];
let CLEAN=null,CGROUP=new Map(),CSCAN=null,CLOAD=false,CERR=false;    // CERR: hledani spadlo, dalsi pokus spousti az clovek
const cleanTab=()=>CTABS[ROUTE.id||0]?.[0]||'copies';
const inKinds=()=>ROUTE.v==='cleanup'&&cleanTab()==='kinds',sizeKey=()=>inKinds()?'kSize':'fSize'; // o malovance rozhoduje clovek podle nahledu, tam jsou proto velke
const cleanGroups=()=>CLEAN&&['copies','series'].includes(cleanTab())?CLEAN[cleanTab()]:null;
const mb=n=>n>=1073741824?(n/1073741824).toLocaleString(LOC,{maximumFractionDigits:1})+' GB':(n/1048576).toLocaleString(LOC,{maximumFractionDigits:n<10485760?1:0})+' MB';
const cleanBytes=ids=>ids.reduce((sum,i)=>sum+(CLEAN.info[i]?.[0]||0),0);
async function cleanLoad(){
  if(CLOAD)return;CLOAD=true;CERR=false;
  try{CLEAN=await api('/api/cleanup');if(!CLEAN.copies)CLEAN=null;}catch(e){CERR=!CLEAN;fail(e);}
  CLOAD=false;if(ROUTE.v==='cleanup'&&(CLEAN||CERR)){render();cvSync();}
}
function cleanList(){
  if(!CLEAN){if(!CERR)cleanLoad();return [];}
  const g=cleanGroups();CGROUP=new Map();
  if(g)g.forEach((x,n)=>x.ids.forEach(i=>CGROUP.set(i,n)));
  // skupina patri cela do mesice navrzene fotky, takze ji obdobi nikdy nerozdeli
  CUNITS=(g||(inKinds()?window.kindsList?.()||[]:cleanTab()==='stamps'?window.stampList?.()||[]:CLEAN[cleanTab()]).filter(i=>cleanTab()!=='videos'||!BYID.has(i)||cmpShown(BYID.get(i))).map(i=>({ids:[i]}))).map(x=>{const list=x.ids.map(i=>BYID.get(i)).filter(Boolean),s=list[0]?.s;
    return {list,g:x,m:s==null?'none':new Date(s*1000).toISOString().slice(0,7)};}).filter(u=>u.list.length>(g?1:0)&&shown(u.list[0]));
  const out=CUNITS.filter(u=>inPeriod(u)&&inSource(u)&&(!g||CKINDS[CF.kind][1](u.g)));
  if(inKinds()&&out.length>KMONTHS)out.forEach(u=>CGROUP.set(u.list[0].id,u.m)); // dlouhy seznam po mesicich, at ma "Vybrat vse" rozumny rozsah
  return out.flatMap(u=>u.list);
}
/* Obdobi a druh skupin. Drzi se pri prepinani prehledu, aby slo mesic uklidit cely. */
const CKINDS={all:['Všechny skupiny',()=>true],marks:['Jen se štítkem',g=>!!g.marks],faces:['Obličeje posouzené',g=>g.faces===true],wait:['Obličeje neposouzené',g=>g.faces===false]};
const CTYPES={'':['Fotky i videa',()=>true],p:['Jen fotky',u=>!u.list[0].v],v:['Jen videa',u=>!!u.list[0].v]};
let CF={y:'',m:'',kind:'all',src:null,type:''},CUNITS=[];
const inPeriod=u=>!CF.y||(CF.m?u.m===CF.y+'-'+CF.m:u.m.startsWith(CF.y));
const KMONTHS=300;
/* Zarizeni, ktere video natocilo (prazdny nazev = nezname), u kopii fotky nebo videa. */
const inSource=u=>cleanTab()==='copies'?CTYPES[CF.type][1](u):cleanTab()!=='videos'||CF.src===null||CLEAN.from[u.list[0].id]===CF.src;
const cleanFiltered=()=>!!CF.y||(cleanTab()==='videos'&&CF.src!==null)||(cleanTab()==='copies'&&!!CF.type)||(!!cleanGroups()&&CF.kind!=='all');
/* Navrh se tyka jen toho, co je videt. Kdyz filtr skryl fotku, ktera ma zustat, skupina se vynecha. */
function cleanSuggest(g,seen){const keep=g.ids.find(i=>BYID.has(i));return seen.has(keep)?cleanExtra(g).filter(i=>seen.has(i)):[];}
const cleanFar=g=>new Set(Object.keys(g.small||{}).filter(i=>BYID.has(g.small[i])).map(Number)); // predloha musi v knihovne porad byt
const cleanTime=s=>s==null?t('Bez data'):new Date(s*1000).toLocaleString(LOC,{timeZone:'UTC',dateStyle:'medium',timeStyle:'short'});
/* Vetsi fotka datum nema nebo ma nesmyslne: prevezme ho z mensi kopie, jinak by se smazanim ztratilo. */
async function cleanDate(g,b){
  b.disabled=true;const id=g.ids[0],from=BYID.get(g.date),had=BYID.get(id).s!=null; // prazdne datum uz zarizeni zpatky zapsat neumi
  try{
    const r=await api('/api/dates',{do:'fix',id,mates:[],refs:[from.id],s:from.s,place:from.id});await refresh();cleanLoad();
    toast(t('Větší fotka má datum menší kopie.')+(r.stale?' '+t('Zařízení změnu ještě zpracovává, objeví se za chvíli.'):''),had?{action:'Vrátit',run:()=>api('/api/dates',{do:'undo',ids:[id]}).then(refresh).then(cleanLoad).catch(fail)}:{});
  }catch(e){fail(e);b.disabled=false;}
}
function cleanPreselect(){
  const seen=new Set(LIST.map(i=>i.id)),g=cleanGroups();
  const ids=g?[...new Set(LIST.map(i=>CGROUP.get(i.id)))].flatMap(k=>{const ids=cleanSuggest(g[k],seen);if(g[k].sure||cleanTab()==='series')return ids;const small=cleanFar(g[k]);return ids.filter(i=>small.has(i));})
    :LIST.filter(i=>!i.fav&&!INALB.has(i.id)).map(i=>i.id);
  ids.forEach(i=>SEL.add(i));selChanged();
  toast(ids.length?tf('Předvybráno: {0}. Zatím se nic nesmazalo, výběr můžeš upravit.',items(ids.length)):'Není co vybrat.');
}
function cleanFilt(list){
  const box=$('#cleanFilt');box.innerHTML='';
  if(!CLEAN)return;
  if(inKinds())window.kindsFilt?.(box);
  if(cleanTab()==='stamps')window.stampFilt?.(box,list);
  const seen=new Set(list.map(i=>i.id));const was=SEL.size;let gone=0; // co filtr skryl, nesmi zustat oznacene
  SEL.forEach(i=>{if(!seen.has(i)){SEL.delete(i);gone+=BYID.has(i);}});
  if(SEL.size<was)selChanged();
  if(gone)toast(tf('Z výběru zmizelo, co teď není vidět: {0}.',items(gone)));
  const g=cleanGroups(),kind=CUNITS.filter(u=>inSource(u)&&(!g||CKINDS[CF.kind][1](u.g))),count=f=>kind.filter(f).length;
  const pick=(label,value,opts,set)=>{const s=document.createElement('select');s.setAttribute('aria-label',t(label));
    opts.forEach(([v,name,n])=>s.add(new Option(name+(n==null?'':' ('+num(n)+')'),v,false,v===value)));
    s.onchange=()=>{set(s.value);ANCHOR=null;$('#photos').scrollTop=0;buildList();};box.append(s);};
  const years=[...new Set(CUNITS.map(u=>u.m.slice(0,4)))].filter(y=>y!=='none').concat(CF.y&&CF.y!=='none'?[CF.y]:[]);
  pick('Rok',CF.y,[['',t('Všechny roky'),kind.length],...[...new Set(years)].sort().reverse().map(y=>[y,y,count(u=>u.m.startsWith(y))]),
    ...(CF.y==='none'||CUNITS.some(u=>u.m==='none')?[['none',t('Bez data'),count(u=>u.m==='none')]]:[])],v=>{CF.y=v;CF.m='';});
  if(CF.y&&CF.y!=='none'){
    const name=new Intl.DateTimeFormat(LOC,{month:'long',timeZone:'UTC'}),all=[...Array(12).keys()].map(n=>String(n+1).padStart(2,'0'));
    pick('Měsíc',CF.m,[['',t('Všechny měsíce'),count(u=>u.m.startsWith(CF.y))],...all.map(m=>[m,cap(name.format(Date.UTC(2020,+m-1,1))),count(u=>u.m===CF.y+'-'+m)]).filter(o=>o[2]||o[0]===CF.m)],v=>{CF.m=v;});
  }
  if(cleanTab()==='videos'){
    const by=new Map(CF.src===null?[]:[[CF.src,[]]]),all=CUNITS.filter(inPeriod).map(u=>u.list[0].id),sum=ids=>' ('+num(ids.length)+' · '+mb(cleanBytes(ids))+')';
    all.forEach(i=>{const k=CLEAN.from[i]??'';by.has(k)?by.get(k).push(i):by.set(k,[i]);});
    pick('Zařízení',CF.src===null?'all':'='+CF.src,[['all',t('Všechna zařízení')+sum(all)],...[...by].sort((a,b)=>cleanBytes(b[1])-cleanBytes(a[1])).map(([k,ids])=>['='+k,(k||t('Neznámé zařízení'))+sum(ids)])],v=>{CF.src=v==='all'?null:v.slice(1);});
    box.lastChild.title=t('U většiny videí Monument zařízení nezná. Studio ho pozná podle názvu souboru a podle fotek ze stejné doby.');
  }
  if(cleanTab()==='copies'){const now=CUNITS.filter(u=>inPeriod(u)&&CKINDS[CF.kind][1](u.g));
    pick('Fotky, nebo videa',CF.type,Object.entries(CTYPES).map(([k,[n,f]])=>[k,t(n),now.filter(f).length]),v=>{CF.type=v;});}
  if(g){const now=CUNITS.filter(u=>inPeriod(u)&&inSource(u));pick('Druh skupin',CF.kind,Object.entries(CKINDS).map(([k,[n,f]])=>[k,t(n),now.filter(u=>f(u.g)).length]),v=>{CF.kind=v;});}
  if(!['videos','bad','kinds','stamps'].includes(cleanTab())&&list.length){const b=button('Předvybrat návrhy',cleanPreselect,'acc');
    b.title=t(g?'Označí horší fotky ve skupinách, které teď vidíš. Z různé doby bere jen jisté zmenšené kopie. Oblíbené a fotky v albech vynechá. Nic nesmaže.':'Označí vše, co teď vidíš, kromě oblíbených a fotek v albech. Nic nesmaže.');box.append(b);}
  if(cleanTab()==='videos')for(const [pref,is,show,hide] of [['cmpAll',cmpDone,'Zobrazit i zkomprimovaná ({0})','Skrýt zkomprimovaná ({0})'],['cmpPoor',cmpPoor,'Zobrazit i ta, kde se zmenšení nevyplatí ({0})','Skrýt ta, kde se zmenšení nevyplatí ({0})']]){
    const n=CLEAN.videos.filter(i=>BYID.has(i)&&is(BYID.get(i))).length;
    if(n)box.append(button(tf(PREF[pref]?hide:show,num(n)),()=>{PREF[pref]=!PREF[pref];savePref();buildList();}));
  }
  if(!list.length)return;
  if(cleanTab()==='bad'){ // nabizi se jen znovu, nebo vynechat; o smazani rozhoduje clovek sam
    const run=(d,msg)=>()=>api('/api/looks',{do:d,ids:list.map(i=>i.id)}).then(cleanLoad).then(()=>d==='again'?cleanScan():toast(msg)).catch(fail);
    box.append(Object.assign(button('Zkusit znovu',run('again')),{disabled:!!CSCAN}),button('Vynechat',run('skip','Vynecháno. Fotky zůstávají v knihovně, Úklid je jen nebude porovnávat.')));
  }
  const s=document.createElement('span');s.className='muted';s.textContent=mb(cleanBytes(list.map(i=>i.id)));
  if(g){const ks=[...new Set(list.map(i=>CGROUP.get(i.id)))].map(k=>g[k]),n=f=>ks.filter(f).length,wait=n(x=>x.faces===false),copies=cleanTab()==='copies',far=copies?n(x=>!x.sure&&!cleanFar(x).size&&!x.date):0,date=copies?n(x=>x.date):0;
    s.textContent=[tf('Skupin: {0}',num(ks.length)),mb(cleanBytes(list.map(i=>i.id))),tf('návrh podle obličejů: {0}',num(n(x=>x.faces===true))),
      wait?tf('obličeje neposouzené, návrh jen podle velikosti a ostrosti: {0}',num(wait)):'',date?tf('datum má jen menší kopie, napřed ho převezmi: {0}',num(date)):'',far?tf('z různé doby, vyber ručně: {0}',num(far)):''].filter(Boolean).join(' · ');}
  box.append(s);
}
/* z cele skupiny musi zbyt aspon dve fotky, jinak neni co porovnavat */
function cleanWhole(a){
  if(!cleanGroups())return a;
  const n=new Map();a.forEach(i=>{const k=CGROUP.get(i.id);n.set(k,(n.get(k)||0)+1);});
  return a.filter(i=>n.get(CGROUP.get(i.id))>1);
}
const cleanExtra=g=>{const live=g.ids.filter(i=>BYID.has(i));return g.extra.filter(i=>BYID.has(i)&&i!==live[0]&&!BYID.get(i).fav&&!INALB.has(i));};
function cleanHead(k,a,b){
  const ids=LIST.slice(a,b).map(i=>i.id),g=cleanGroups()?.[k];
  if(!g&&typeof k==='string')return (LIST[a].s==null?t('Bez data'):fmt(LIST[a].s,MON))+' · '+mb(cleanBytes(ids));
  if(!g)return {kinds:t('Nejnovější první'),blurry:t('Nejrozmazanější první'),shots:t('Nejnovější první'),stamps:t('Nejnovější první'),videos:t('Největší první'),bad:t('Fotky zůstávají v knihovně, jen je nejde porovnat s ostatními')}[cleanTab()]+' · '+mb(cleanBytes(ids));
  const d=LIST[a].s==null?t('Bez data'):fmt(LIST[a].s,DAY);
  return d+(g.same?' · '+t('shodný soubor'):g.sure?'':' · '+t('z různé doby'))+(g.faces==null?'':' · '+t(g.faces?'podle obličejů':'obličeje neposouzené'))+' · '+mb(cleanBytes(ids));
}
/* tlacitko u skupiny: vybere vse krome navrzene, oblibenych a fotek v albech */
function cleanPick(d,r){
  const g=ROUTE.v==='cleanup'&&cleanGroups()?.[CGROUP.get(LIST[r.a].id)];if(!g)return false;
  const ids=cleanSuggest(g,new Set(LIST.slice(r.a,r.b).map(i=>i.id)));
  const cmp=button('Porovnat',()=>cvOpen(LIST[r.a].id));cmp.title=t('Otevře celou skupinu velkou vedle sebe.');d.append(cmp);
  if(ids.length)d.append(button('Vybrat horší',()=>{const all=ids.every(i=>SEL.has(i));ids.forEach(i=>all?SEL.delete(i):SEL.add(i));selChanged();}));
  if(g.date&&LIST[r.a].id===g.ids[0]&&BYID.has(g.date)){const b=button('Převzít datum',()=>cleanDate(g,b));
    b.title=t('Větší fotka nemá správné datum. Dostane ho z menší kopie, a když jí chybí místo, tak i to.');d.append(b);}
  if(cleanTab()==='series')d.append(button('GIF',()=>collageDlg({ids:g.ids.filter(i=>BYID.has(i)),exact:true,gif:true})));
  return true;
}
function cleanCell(d,it){
  const f=CLEAN?.info[it.id],g=cleanGroups()?.[CGROUP.get(it.id)];
  d.querySelector('.tag')?.remove();
  if(f)d.insertAdjacentHTML('beforeend',`<span class="tag">${it.v?'▶ '+dur(it.dur||0)+' · ':f[1]&&g?f[1]+'×'+f[2]+' · ':''}${mb(f[0])}</span>`);
  if(g&&g.ids.find(i=>BYID.has(i))===it.id)d.insertAdjacentHTML('beforeend',`<span class="keep">${t('nechat')}</span>`);
  if(g&&!g.sure&&cleanTab()==='copies')d.insertAdjacentHTML('beforeend',`<span class="flaw when">${[cleanTime(it.s)].concat(cleanNotes(g,it)).join('<br>')}</span>`);
  const bad=cleanTab()==='bad'&&CLEAN?.why[it.id];if(bad)d.insertAdjacentHTML('beforeend',`<span class="flaw">${esc(it.n||'')}<br>${t(bad==='none'?'Monument k ní nemá náhled':'náhled nejde přečíst')}</span>`);
  const m=[cleanFlaw(g?.marks?.[it.id])].concat(g?.sure?cleanNotes(g,it):[]).filter(Boolean).join(', ');
  if(m)d.insertAdjacentHTML('beforeend',`<span class="flaw">${m}</span>`);
}
/* proc je fotka horsi: obliceje, a u fotek z ruzne doby datum a zmenseni */
const cleanFlaw=m=>m?['zavřené oči','rozmazaný obličej','chybí obličej'].map((n,k)=>m[k]?(m[k]>1?m[k]+'× ':'')+t(n):'').filter(Boolean).join(', '):'';
function cleanNotes(g,it){
  const only=(g.only?.[it.id]||[]).map(k=>t({date:'datum jen tady',place:'místo jen tady',face:'potvrzený obličej jen tady',motion:'pohyblivá, vybraná k ponechání není'}[k]));
  if(g.sure||cleanTab()!=='copies')return only;
  const small=cleanFar(g).has(it.id),main=BYID.get(g.small?.[it.id]||g.ids[0]),old=main?.s!=null&&it.s!=null&&it.s<main.s-86400;
  return [...only,old&&small?t('starší datum'):'',small||g.only?.[it.id]?.some(k=>k!=='motion')?t('zmenšená kopie'):''].filter(Boolean);
}
function cleanWarn(ids){
  if(ROUTE.v!=='cleanup'||!cleanGroups())return '';
  const gone=new Set(ids),n=new Set(ids.map(i=>CGROUP.get(i))),all=[...n].filter(k=>cleanGroups()[k]?.ids.every(i=>gone.has(i)||!BYID.has(i))).length;
  return all?' '+tf('Pozor, z některých skupin nezůstane žádná fotka (počet skupin: {0}).',num(all)):'';
}
function cleanEmpty(){
  if(!CLEAN)return 'Hledám, co by šlo uklidit';
  if(inKinds())return window.kindsEmpty?.()||'';
  if(cleanTab()==='stamps')return window.stampEmpty?.()||'';
  if(CUNITS.length&&cleanFiltered())return 'V tomhle výběru nic není. Zkus jiné období nebo druh skupin.';
  if(cleanTab()==='shots')return 'Žádné snímky obrazovky.';
  if(cleanTab()==='videos')return CLEAN.videos.length?'Žádné další video, které by se vyplatilo zmenšit.':'Žádná videa.';
  if(cleanTab()==='bad')return 'Všechny fotky jde porovnat.';
  return CLEAN.seen<CLEAN.photos?'Nejdřív je potřeba fotky porovnat. Spustíš to tlačítkem Porovnat fotky.':'Nic k uklizení.';
}
function cleanActions(){
  const box=$('#cleanBar');box.innerHTML='';
  CTABS.forEach(([k,name],n)=>{if(k==='bad'&&!CLEAN?.bad.length&&cleanTab()!==k)return;const b=button(name,()=>{location.hash=n?'cleanup/'+n:'cleanup';}),on=cleanTab()===k;b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);box.append(b);});
  const tabs=document.createElement('select');tabs.id='cTabs';tabs.setAttribute('aria-label',t('Co uklidit'));     // na mobilu misto tlacitek
  CTABS.forEach(([k,name],n)=>{if(k!=='bad'||CLEAN?.bad.length||cleanTab()===k)tabs.add(new Option(t(name),n,false,cleanTab()===k));});
  tabs.onchange=()=>{location.hash=+tabs.value?'cleanup/'+tabs.value:'cleanup';};box.append(tabs);
  const s=document.createElement('span');s.id='cScanBox';box.append(s);cleanStatus();
}
function cleanStatus(){
  const s=$('#cScanBox');if(!s||!CLEAN)return;
  s.hidden=inKinds()||cleanTab()==='stamps';if(s.hidden)return; // porovnavani s touhle zalozkou nesouvisi
  const wait=!CSCAN&&!!cleanGroups()&&CLEAN.faces[0]<CLEAN.faces[1],faces=CSCAN?CSCAN.faces:wait&&CLEAN.seen>=CLEAN.photos;
  const done=CSCAN?CSCAN.base+CSCAN.done:faces?CLEAN.faces[0]:CLEAN.seen,all=CSCAN?.all??(faces?CLEAN.faces[1]:CLEAN.photos),left=CSCAN?.rate?Math.ceil((all-done)/CSCAN.rate/60):0;
  s.innerHTML='';
  if(!CSCAN&&done>=all&&!wait)return;
  s.insertAdjacentHTML('beforeend',`<span class="muted">${tf(faces?'Obličeje: {0} z {1}':'Porovnáno {0} z {1}',num(done),num(all))}${left?' · '+tf('zbývá asi {0} min',num(left)):''}</span><span class="bar"><i style="width:${100*done/Math.max(1,all)}%"></i></span>`);
  s.append(CSCAN?CSCAN.stop?t('Pozastavuji'):button('Pozastavit',()=>{CSCAN.stop=true;CSCAN.ac.abort();cleanStatus();}):faces?button('Posoudit obličeje',faceScan,'acc'):button(done?'Pokračovat':'Porovnat fotky',cleanScan,'acc'));
  if(wait&&!faces)s.append(button('Posoudit obličeje',faceScan)); // porovnani jeste neskoncilo, hotove skupiny uz posoudit jde
  if(wait)s.lastChild.title=t('Najde snímky, kde jsou všichni ostří a mají otevřené oči. Při prvním spuštění stáhne model (10 MB), fotky zůstávají v počítači.');
}
/* Otisk nahledu: jas v mrizce 9x9 (rozdily sousedu = 128 bitu), prumerna barva, pomer stran, kontrast, ostrost. */
function lookOf(px,W,H){
  const N=9,G=new Float32Array(W*H),cell=new Float64Array(N*N),cnt=new Uint32Array(N*N);let R=0,Gr=0,B=0;
  for(let y=0,p=0;y<H;y++){const cy=Math.floor(y*N/H)*N;for(let x=0;x<W;x++,p++){
    const r=px[4*p],g=px[4*p+1],b=px[4*p+2],l=.299*r+.587*g+.114*b,c=cy+Math.floor(x*N/W);G[p]=l;cell[c]+=l;cnt[c]++;R+=r;Gr+=g;B+=b;}}
  for(let c=0;c<N*N;c++)cell[c]/=cnt[c]||1;
  let hex='',nib=0,k=0;const bit=v=>{nib=nib<<1|(v?1:0);if(++k%4===0){hex+=nib.toString(16);nib=0;}};
  for(let y=0;y<8;y++)for(let x=0;x<8;x++)bit(cell[y*N+x+1]>cell[y*N+x]);
  for(let y=0;y<8;y++)for(let x=0;x<8;x++)bit(cell[(y+1)*N+x]>cell[y*N+x]);
  const n=W*H,mean=cell.reduce((a,b)=>a+b,0)/81,con=Math.sqrt(cell.reduce((a,b)=>a+(b-mean)**2,0)/81);
  // ostrost po dilcich: staci, kdyz je ostra cast fotky (portret s rozmazanym pozadim je v poradku)
  const T=8,sharp=[];
  for(let ty=0;ty<T;ty++)for(let tx=0;tx<T;tx++){
    const x0=Math.max(1,Math.floor(tx*W/T)),x1=Math.min(W-1,Math.floor((tx+1)*W/T)),y0=Math.max(1,Math.floor(ty*H/T)),y1=Math.min(H-1,Math.floor((ty+1)*H/T));
    let L=0,S=0,Q=0,m=0;
    for(let y=y0;y<y1;y++)for(let x=x0,p=y*W+x0;x<x1;x++,p++){const g=G[p],l=4*g-G[p-1]-G[p+1]-G[p-W]-G[p+W];L+=l*l;S+=g;Q+=g*g;m++;}
    if(m)sharp.push(L/m/(Q/m-(S/m)**2+30));
  }
  sharp.sort((a,b)=>b-a);
  const h2=v=>Math.round(v/n).toString(16).padStart(2,'0'),r4=v=>Math.round(v*1e4)/1e4;
  return [hex,h2(R)+h2(Gr)+h2(B),r4(W/H),r4(con),r4(sharp[Math.floor(sharp.length*.1)]||0)];
}
async function lookAt(id,cv,signal){
  const r=await fetch(img(id)+'&nc=1',{signal});if(!r.ok)throw Object.assign(new Error(r.status),{why:r.status===404?'none':''});
  const blob=await r.blob(),bmp=await createImageBitmap(blob).catch(()=>{throw Object.assign(new Error('decode'),{why:'broken'});}),W=cv.width=bmp.width,H=cv.height=bmp.height,g=cv.getContext('2d',{willReadFrequently:true});
  g.drawImage(bmp,0,0);bmp.close();return lookOf(g.getImageData(0,0,W,H).data,W,H);
}
/* Prohlizec drzi k serveru jen 6 spojeni a zarizeni je pomale: nahledy, na ktere clovek ceka, maji prednost. */
const imgsWaiting=()=>cvBusy()||[...document.querySelectorAll('#canvas img,#vMedia img,#sStage img')].some(m=>m.getAttribute('src')&&!m.complete);
/* Bezi, i kdyz se clovek v aplikaci prepne jinam; hotove otisky zustavaji ulozene, takze jde kdykoli pokracovat. */
async function cleanScan(){
  if(CSCAN)return;const job=CSCAN={stop:false,ac:new AbortController(),done:0,base:CLEAN.seen,rate:0,bad:0},start=Date.now();cleanStatus();
  let rows={},n=0,last=0,down=0;const bad={none:[],broken:[]}; // bad = vada je ve fotce; kdyz jen mlci zarizeni, zkusi se to priste
  const send=async()=>{const out=rows;rows={};n=0;if(Object.keys(out).length)await api('/api/looks',{rows:out});};
  try{
    const todo=(await api('/api/looks_todo')).ids;let next=0;job.base=CLEAN.photos-todo.length;
    const worker=async()=>{const cv=document.createElement('canvas');
      while(next<todo.length&&!job.stop){
        if(imgsWaiting()){await new Promise(ok=>setTimeout(ok,150));continue;}
        const id=todo[next++];
        try{const look=await lookAt(id,cv,job.ac.signal);rows[id]=look;n++; // rows se behem cekani muze vymenit (send)
          job.done++;down=0;}
        catch(e){if(job.stop)break;job.bad++;if(e.why)bad[e.why].push(id);if(++down>=5){job.stop=true;job.down=true;}
          await new Promise(ok=>setTimeout(ok,2000));}
        if(n>=100)await send();
        if(job.done&&job.done%20===0){job.rate=job.done/((Date.now()-start)/1000);cleanStatus();}
        if(job.done-last>=2000){last=job.done;if(ROUTE.v==='cleanup'&&!SEL.size&&$('#photos').scrollTop<50&&$('#viewer').hidden&&!CV)cleanLoad();}
      }};
    await Promise.all([1,2].map(worker));await send();
    const known=bad.none.length+bad.broken.length;if(known&&!job.down)await api('/api/looks',{rows:{},bad});
    if(job.down)toast('Zařízení přestalo posílat náhledy. Porovnávání zkus spustit později.',{err:true});
    else if(!job.stop)toast(known?tf('Porovnání je hotové. Nešlo porovnat: {0}.',items(known)):job.bad?tf('Porovnání je hotové, {0} se nepodařilo načíst.',items(job.bad))+' '+t('Zařízení neodpovědělo, příště se to zkusí znovu.'):'Porovnání je hotové.',
      known?{action:'Ukázat',run:()=>{location.hash='cleanup/'+CTABS.findIndex(x=>x[0]==='bad');}}:{});
  }catch(e){fail(e);}
  CSCAN=null;
  if(ROUTE.v==='cleanup'&&!SEL.size)cleanLoad();else{CLEAN=ROUTE.v==='cleanup'?CLEAN:null;cleanStatus();}
}

/* Obliceje v serii: vyrez kolem kazdeho z plne fotky, model v nem najde oci. Vraci [stred x, stred y, velikost, ostrost, zavrene oci 0-1 nebo -1 = oci nenalezeny]. */
function facesAt(lm,bmp,boxes,cv,small){
  const W=bmp.width,H=bmp.height,out=[],g=cv.getContext('2d',{willReadFrequently:true}),s=small.getContext('2d',{willReadFrequently:true});
  for(const [x,y,w,h,guess] of boxes){
    const cx=(x+w/2)*W,cy=(y+h/2)*H,side=2*Math.max(w*W,h*H);if(side<40)continue;
    const n=cv.width=cv.height=Math.round(Math.min(512,Math.max(256,side)));
    g.drawImage(bmp,cx-side/2,cy-side/2,side,side,0,0,n,n);
    const r=lm.detect(cv);let best=null;
    r.faceLandmarks.forEach((p,k)=>{
      let x0=1,x1=0,y0=1,y1=0;for(const q of p){x0=Math.min(x0,q.x);x1=Math.max(x1,q.x);y0=Math.min(y0,q.y);y1=Math.max(y1,q.y);}
      const off=Math.hypot((x0+x1)/2-.5,(y0+y1)/2-.5);if(off<.25&&(!best||off<best.off))best={off,k,x0,x1,y0,y1};});
    if(!best&&guess)continue;
    best=best||{x0:.5-w*W/side/2,x1:.5+w*W/side/2,y0:.5-h*H/side/2,y1:.5+h*H/side/2};
    const c=best.k==null?null:Object.fromEntries(r.faceBlendshapes[best.k].categories.map(q=>[q.categoryName,q.score])),fx=cx-side/2+best.x0*side,fy=cy-side/2+best.y0*side,fw=(best.x1-best.x0)*side,fh=(best.y1-best.y0)*side;
    const N=96;small.width=small.height=N;s.imageSmoothingQuality='high';s.drawImage(bmp,fx,fy,fw,fh,0,0,N,N);
    const px=s.getImageData(0,0,N,N).data,G=new Float32Array(N*N);for(let i=0;i<N*N;i++)G[i]=.299*px[4*i]+.587*px[4*i+1]+.114*px[4*i+2];
    let L=0,S=0,Q=0,m=0;for(let j=1;j<N-1;j++)for(let i=1,p=j*N+1;i<N-1;i++,p++){const l=4*G[p]-G[p-1]-G[p+1]-G[p-N]-G[p+N];L+=l*l;S+=G[p];Q+=G[p]*G[p];m++;}
    const r4=v=>Math.round(v*1e4)/1e4;
    const mx=(fx+fw/2)/W,my=(fy+fh/2)/H,sz=Math.sqrt(fw*fh/(W*H));
    if(out.some(o=>Math.hypot((o[0]-mx)*Math.sqrt(W/H),(o[1]-my)/Math.sqrt(W/H))<sz/2))continue; // tentyz oblicej z jineho mista
    out.push([r4(mx),r4(my),r4(sz),r4(L/m/(Q/m-(S/m)**2+30)),c?r4((c.eyeBlinkLeft+c.eyeBlinkRight)/2):-1]);
  }
  return out;
}
async function faceScan(){
  if(CSCAN)return;const job=CSCAN={faces:true,stop:false,ac:new AbortController(),done:0,base:CLEAN.faces[0],all:CLEAN.faces[1],rate:0,bad:0},start=Date.now();cleanStatus();
  let rows={},n=0,down=0,lm=null;
  const send=async()=>{const out=rows;rows={};n=0;if(Object.keys(out).length)await api('/api/faces',{rows:out});};
  try{
    await api('/api/face_model',{});
    const at='/api/face_model/',mp=await import(at+'vision_bundle.mjs');
    lm=await mp.FaceLandmarker.createFromOptions({wasmLoaderPath:at+'vision_wasm_internal.js',wasmBinaryPath:at+'vision_wasm_internal.wasm'},{baseOptions:{modelAssetPath:at+'face_landmarker.task',delegate:'CPU'},numFaces:3,outputFaceBlendshapes:true});
    const todo=(await api('/api/faces_todo')).items,cv=document.createElement('canvas'),small=document.createElement('canvas');let next=0;job.base=job.all-todo.length;
    const worker=async()=>{
      while(next<todo.length&&!job.stop){
        if(imgsWaiting()){await new Promise(ok=>setTimeout(ok,150));continue;}
        const [id,boxes]=todo[next++];
        try{const r=await fetch(img(id,'fs'),{cache:'no-store',signal:job.ac.signal});if(!r.ok)throw new Error(r.status);
          const bmp=await createImageBitmap(await r.blob());try{rows[id]=facesAt(lm,bmp,boxes,cv,small);}finally{bmp.close();}
          n++;job.done++;down=0;}
        catch(e){if(job.stop)break;job.bad++;if(++down>=5){job.stop=true;job.down=true;}}
        if(n>=50)await send();
        if(job.done&&job.done%10===0){job.rate=job.done/((Date.now()-start)/1000);cleanStatus();}
      }};
    await worker();await send(); // schvalne po jedne: velke fotky ve ctyrech naraz zarizeni pretezuji
    if(job.down)toast('Zařízení přestalo posílat fotky. Posouzení zkus spustit později.',{err:true});
    else if(!job.stop)toast(job.bad?tf('Obličeje jsou posouzené, {0} se nepodařilo načíst.',items(job.bad)):'Obličeje jsou posouzené.');
  }catch(e){fail(e);}
  lm?.close();CSCAN=null;
  if(ROUTE.v==='cleanup'&&!SEL.size)cleanLoad();else{CLEAN=ROUTE.v==='cleanup'?CLEAN:null;cleanStatus();}
}

/* ---- alba ---- */
const newest=a=>a.ids.length?BYID.get(a.ids[0]).s||0:0;
function sortedAlbums(all){
  const f={date:(a,b)=>newest(b)-newest(a)||b.created-a.created,name:(a,b)=>a.name.localeCompare(b.name,'cs',{numeric:true}),created:(a,b)=>b.created-a.created,count:(a,b)=>b.ids.length-a.ids.length}[PREF.albSort];
  return CAT.albums.filter(a=>all||(SHOWHIDDEN||!a.hidden)&&albumShown(a)).sort(f);
}
const albumShown=a=>!PREF.user||a.u===+PREF.user||scoped(a.ids).length>0;
function albumsPage(){
  const act=$('#actions'),s=document.createElement('select');s.setAttribute('aria-label','Řazení alb');
  s.innerHTML='<option value="date">Podle nejnovější fotky</option><option value="name">Podle názvu</option><option value="created">Podle vytvoření</option><option value="count">Podle počtu fotek</option>';
  s.value=PREF.albSort;s.onchange=()=>{PREF.albSort=s.value;savePref();render();};act.append(s);
  const hid=CAT.albums.filter(a=>a.hidden&&albumShown(a)).length;
  if(hid)act.append(button(SHOWHIDDEN?'Nezobrazovat skrytá':tf('Skrytá ({0})',hid),()=>{SHOWHIDDEN=!SHOWHIDDEN;render();}));
  const del=CAT.deleted_albums.length;
  if(del)act.append(button(tf('Smazaná ({0})',num(del)),()=>{location.hash='deletedalbums';}));
  act.append(button('Nové album',()=>askName('Nové album','','Vytvořit',name=>op({op:'album_create',name},tf('Album {0} je vytvořené',name)).then(r=>{if(r.album&&album(r.album))location.hash='album/'+r.album;},quiet)),'acc'));
  const al=sortedAlbums();$('#sub').textContent=unit(al.length,'albums');
  $('#page').innerHTML=al.length?'<div class="tiles">'+al.map(a=>{const ids=scoped(a.ids),cover=scoped([a.cover])[0]||ids[0];return `<button class="tile" onclick="location.hash='album/${a.id}'"><div class="ph">${cover?`<img alt="" loading="lazy" src="${img(cover)}">`:'Prázdné'}</div><b>${esc(a.name)}</b><span>${items(ids.length)}${a.folder?' · '+esc(a.folder):''}${a.hidden?' · '+t('skryté'):''}</span></button>`;}).join('')+'</div>'
    :PREF.user&&CAT.albums.length?'<div class="empty">Od tohohle uživatele tu nic není.</div>':'<div class="empty">Na zařízení není žádné album. Vyber fotky v knihovně a dej „Do alba“, nebo založ prázdné tlačítkem Nové album.</div>';
}
function deletedAlbumsPage(){
  const al=CAT.deleted_albums.slice().sort((a,b)=>newest(b)-newest(a));$('#sub').textContent=unit(al.length,'albums');
  $('#page').innerHTML=al.length?`<p>${t('Alba, která už na zařízení nejsou. Obnovení založí nové album se stejným názvem a fotkami, které jsou pořád v knihovně.')}</p><div class="tiles">`+al.map(a=>`<button class="tile" onclick="location.hash='deletedalbum/${a.id}'"><div class="ph"><img alt="" loading="lazy" src="${img(a.cover)}"></div><b>${esc(a.name)}</b><span>${items(a.ids.length)}</span></button>`).join('')+'</div>'
    :`<div class="empty">${t('Žádné smazané album s fotkami tu není.')}</div>`;
}
function restoreAlbum(a){op({op:'album_create',name:a.name,ids:a.ids},tf('Album {0} je obnovené',a.name)).then(r=>{location.hash=r.album?'album/'+r.album:'albums';},quiet);}
function albumActions(a){
  const act=$('#actions');
  const ids=scoped(a.ids);if(ids.length)act.append(button('Export',()=>exportDlg(ids,a.name)));
  act.append(button('Přejmenovat',()=>askName('Přejmenovat album',a.name,'Uložit',name=>name!==a.name&&op({op:'album_rename',album:a.id,name},'Album je přejmenované').catch(quiet))));
  act.append(button('Smazat',()=>ask(tf('Smazat album {0}?',a.name),'Album zmizí ze zařízení. Fotky z něj zůstanou v knihovně a album půjde obnovit přes Alba → Smazaná.','Smazat album',()=>op({op:'album_delete',album:a.id},'Album je smazané').then(()=>{location.hash='albums';},quiet),true)));
}

/* ---- lide ---- */
const pthumb=p=>`<img alt="" loading="lazy" src="/api/person_thumb?id=${p.id}${p.rv?'&v='+p.rv:''}" onerror="this.remove()">`;
/* vyrez obliceje z nahledu fotky; maly oblicej si vezme vetsi obrazek */
const crop=f=>`<span class="crop" data-box="${f.box.join()}"><img alt="" loading="lazy" src="${img(f.cid,f.box[2]&&f.box[2]<1800?'fs':'tn')}"></span>`;
function placeCrops(root){root.querySelectorAll('.crop').forEach(c=>{const m=c.firstChild,go=()=>{
  const [x,y,w,h]=c.dataset.box.split(',').map(v=>v/1e4),W=m.naturalWidth,H=m.naturalHeight,S=c.clientWidth;if(!S||!W)return;
  if(!w||!h){m.style.cssText='width:100%;height:100%;object-fit:cover';return;}
  const side=Math.min(Math.max(w*W,h*H)*1.35,W,H),k=S/side,L=Math.max(0,Math.min(W-side,(x+w/2)*W-side/2)),T=Math.max(0,Math.min(H-side,(y+h/2)*H-side/2));
  m.style.width=W*k+'px';m.style.height=H*k+'px';m.style.left=-L*k+'px';m.style.top=-T*k+'px';};
  m.complete&&m.naturalWidth?go():m.onload=go;});}
let GROUPS=60,UNKNOWN=false; // UNKNOWN = ukazuji se odlozene skupiny
function peoplePage(){
  const vis=a=>PREF.user?a.map(p=>({...p,ids:scoped(p.ids)})).filter(p=>p.ids.length).sort((a,b)=>b.ids.length-a.ids.length):a;
  if(!CAT.unknown.length||PICKP)UNKNOWN=false;
  const pp=UNKNOWN?[]:vis(CAT.people),gr=vis(UNKNOWN?CAT.unknown:CAT.groups),act=$('#actions');$('#sub').textContent=UNKNOWN?'':unit(pp.length,'people');
  if(pp.length+gr.length>1)act.append(button(PICKP?'Zrušit slučování':'Sloučit osoby',()=>{PICKP=PICKP?null:[];render();}));
  if(PICKP)act.append(button(tf('Sloučit vybrané ({0})',PICKP.length),mergeDlg,'acc'));
  if(PICKP)act.lastChild.disabled=PICKP.length<2;
  if(CAT.rejected&&!PICKP)act.append(button(tf('Zamítnuté obličeje ({0})',num(CAT.rejected)),rejectedDlg));
  if(CAT.unknown.length&&!PICKP)act.append(button(UNKNOWN?t('Zpět na lidi'):tf('Neznámí lidé ({0})',num(CAT.unknown.length)),()=>{UNKNOWN=!UNKNOWN;render();}));
  const ptile=(p,sub)=>`<button class="tile${PICKP?.includes(p.id)?' on':''}" data-p="${p.id}"><div class="ph">${pthumb(p)}</div><b>${esc(p.name||t('Kdo je to?'))}</b><span>${items(p.ids.length)}</span>${p.ask?`<br><span class="q">${tf('{0} ke kontrole',num(p.ask))}</span>`:''}</button>`;
  const big=gr.slice(0,GROUPS);
  $('#page').innerHTML=(pp.length||gr.length)?`${PICKP?'<p class="muted" style="margin:0 0 14px">Klikni na všechny dlaždice, které patří jednomu člověku.</p>':''}<div class="tiles round">${pp.map(p=>ptile(p)).join('')}</div>${gr.length?`<h2 class="sect">${t(UNKNOWN?'Neznámí lidé':'Kdo je to?')}</h2><p class="muted">${UNKNOWN?t('Skupiny, u kterých padlo „Neznám“. Když některou klikneš, můžeš ji pojmenovat nebo zase nabízet.'):tf('Zařízení našlo {0} podobných obličejů. Klikni a napiš jméno. Když napíšeš jméno, které už mezi lidmi je, fotky se přidají k té osobě.',unit(gr.length,'groups'))}</p><div class="tiles round">${big.map(p=>ptile(p)).join('')}</div>${gr.length>GROUPS?`<div class="empty" style="padding:20px"><button id="gMore">${tf('Zobrazit další ({0})',num(gr.length-GROUPS))}</button></div>`:''}`:''}`:PREF.user?'<div class="empty">Od tohohle uživatele tu nic není.</div>':'<div class="empty">Zařízení zatím nikoho nerozpoznalo.</div>';
  $('#page').querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{const id=+b.dataset.p;
    if(PICKP){PICKP=PICKP.includes(id)?PICKP.filter(x=>x!==id):PICKP.concat(id);const y=$('#page').scrollTop;render();$('#page').scrollTop=y;}
    else if(who(id).name)location.hash='person/'+id;else nameGroup(id);});
  if($('#gMore'))$('#gMore').onclick=()=>{GROUPS+=120;const y=$('#page').scrollTop;render();$('#page').scrollTop=y;};
  window.thumbsCard?.();
}
function mergeDlg(){
  const ps=PICKP.map(who).filter(Boolean).sort((a,b)=>!!b.name-!!a.name||b.ids.length-a.ids.length),named=ps.filter(p=>p.name);
  if(!named.length)return toast('Aspoň jeden z vybraných musí mít jméno. Nejdřív někoho pojmenuj.');
  openDlg(`<h2>${tf('Sloučit {0}?',unit(ps.length,'merge'))}</h2><p>Všechny jejich fotky budou patřit jednomu člověku. Zařízení neumí sloučení vrátit.</p><label>Zůstane jméno <select id="mKeep" style="margin-top:6px">${named.map(p=>`<option value="${p.id}">${esc(p.name)} (${num(p.ids.length)})</option>`).join('')}</select></label><div class="btns"><button data-close>Zrušit</button><button class="bad" id="mGo">Sloučit</button></div>`);
  $('#mGo').onclick=()=>{const k=+$('#mKeep').value;dlg.close();op({op:'person_merge',ids:[k,...ps.map(p=>p.id).filter(i=>i!==k)]},'Osoby jsou sloučené').then(()=>{PICKP=null;render();},quiet);};
}
async function nameGroup(id,review){
  try{const f=(await api('/api/faces?person='+id)).faces;if(!f.length)return toast('Tady už není co potvrzovat.');nameDlg(id,f,review);}catch(e){fail(e);}
}
/* mrizka obliceju (nebo fotek, kdyz je face vykresli jinak) po 60; click(oblicej, tlacitko) */
function faceGrid(faces,click,face=crop){
  const grid=dlg.querySelector('.faces'),more=$('#fMore');let shown=0;
  const add=()=>{const part=faces.slice(shown,shown+60);shown+=part.length;
    part.forEach(f=>{const b=document.createElement('button');b.type='button';b.setAttribute('aria-label',t('Obličej'));b.innerHTML=face(f,b)+(f.n>1?`<em>${f.n}×</em>`:'')+yearTag(f);b.onclick=()=>click(f,b);grid.append(b);});
    placeCrops(grid);more.hidden=shown>=faces.length;more.textContent=tf('Zobrazit další ({0})',num(faces.length-shown));};
  more.onclick=add;add();
}
async function coverDlg(p){
  let faces;try{faces=(await api('/api/faces?photos=1&person='+p.id)).faces;}catch(e){return fail(e);}
  if(!faces.length)return toast('Žádná fotka s touhle osobou tu není.');
  openDlg(`<h2>${t('Změnit fotku')}</h2><p>${t('Klikni na fotku, která má osobu zastupovat. Nahoře jsou ty, kde je sama.')}</p><div class="faces pick"></div><div class="btns"><button type="button" id="fMore"></button><button type="button" data-close>${t('Zrušit')}</button></div>`);
  faceGrid(faces,f=>{dlg.close();op({op:'person_cover',person:p.id,id:f.cid},'Fotka osoby je změněná').catch(quiet);});
}
async function rejectedDlg(){
  let faces;try{faces=(await api('/api/faces?rejected=1')).faces;}catch(e){return fail(e);}
  if(!faces.length)return toast('Žádné zamítnuté obličeje tu nejsou.');
  const on=new Set();
  openDlg(`<form><h2>${t('Zamítnuté obličeje')}</h2><p>${t('Vyber obličeje, které patří jednomu člověku, a napiš jeho jméno.')}</p>${nameInput()}<div class="faces pick"></div><p id="nHint" style="margin:10px 0 0"></p><div class="btns"><button type="button" id="fMore"></button><button type="button" data-close>${t('Zrušit')}</button><button class="acc">${t('Uložit')}</button></div></form>`);
  faceGrid(faces,(f,b)=>{on.has(f.f)?on.delete(f.f):on.add(f.f);b.classList.toggle('on',on.has(f.f));b.setAttribute('aria-pressed',on.has(f.f));});
  $('#nName').oninput=nameHint;
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();const name=$('#nName').value.trim();if(!name)return;
    if(!on.size)return toast('Vyber aspoň jeden obličej.');
    saveName(null,name,[...on],[]);};
}
const yearTag=f=>f.y?`<i class="yr">${f.y[0]}${f.y[1]>f.y[0]?'–'+((f.y[0]/100|0)===(f.y[1]/100|0)?String(f.y[1]).slice(2):f.y[1]):''}</i>`:'';
const nameInput=()=>`<input id="nName" maxlength="100" placeholder="Jméno" aria-label="Jméno" list="nKnown" autocomplete="off"><datalist id="nKnown">${CAT.people.map(p=>`<option value="${esc(p.name)}">`).join('')}</datalist>`;
const knownName=()=>CAT.people.find(p=>p.name.toLowerCase()===$('#nName').value.trim().toLowerCase());
function nameHint(){const p=knownName();$('#nHint').textContent=p?tf('{0} už existuje ({1}), obličeje se přidají k této osobě. Vrátit to nejde.',p.name,items(p.ids.length)):$('#nName').value.trim()?tf('Založí se nový člověk {0}.',$('#nName').value.trim()):'';}
function saveName(person,name,accept,reject){const old=knownName();dlg.close();op({op:'person_name',person,name:old?old.name:name,accept,reject},old?tf('Přidáno k {0}',old.name):tf('{0} je mezi lidmi',name)).catch(quiet);}
/* review = jmeno uz znamého cloveka, kteremu se jen potvrzuji navrhy */
function nameDlg(pid,faces,review){
  const off=new Set(),many=faces.length>1,shown=faces.slice(0,60),again=CAT.unknown.some(g=>g.id===pid);
  openDlg(`<form><h2>${review?tf('Je to {0}?',esc(review)):t('Kdo je to?')}</h2>${review?'':nameInput()+'<div id="nWho" aria-live="polite"></div>'}
    ${many||review?'<p style="margin:12px 0 0">Klikni na obličeje, které sem nepatří.</p>':''}<div class="faces">${shown.map(f=>`<button type="button" class="on" data-f="${f.f}" aria-pressed="true" aria-label="Obličej">${crop(f)}${f.n>1?`<em>${f.n}×</em>`:''}${yearTag(f)}</button>`).join('')}</div>
    ${faces.length>60?`<p style="margin:10px 0 0">${tf('Zobrazeno 60 nejčastějších z {0}, potvrdí se jen ty.',num(faces.length))}</p>`:''}<p id="nHint" style="margin:10px 0 0"></p>
    <div class="btns">${pid&&!review?'<button type="button" class="ghost" id="nDrop">'+(again?'Znovu nabízet':'Neznám, už nenabízet')+'</button><button type="button" id="nAll">Zobrazit fotky</button>':''}${review?`<button type="button" class="ghost" id="nNone">${many?t('Nikdo z nich to není'):tf('Není to {0}',esc(review))}</button>`:''}<button type="button" data-close>Zrušit</button><button class="acc">${review?'Potvrdit':'Uložit'}</button></div></form>`);
  placeCrops(dlg);
  dlg.querySelectorAll('[data-f]').forEach(b=>b.onclick=()=>{if(!many&&!review)return;const f=+b.dataset.f;off.has(f)?off.delete(f):off.add(f);b.classList.toggle('on',!off.has(f));b.setAttribute('aria-pressed',!off.has(f));
    if(review)dlg.querySelector('.btns .acc').textContent=off.size===shown.length?tf('Není to {0}',review):t('Potvrdit');});
  if(!review){$('#nName').focus();$('#nName').oninput=nameHint;
    window.whoIsIt?.(shown.map(f=>f.f),f=>{const b=dlg.querySelector(`[data-f="${f}"]`);if(many&&b&&!off.has(f))b.click();});}
  if($('#nAll'))$('#nAll').onclick=()=>{dlg.close();if(!$('#viewer').hidden)closeViewer();location.hash='person/'+pid;};
  if($('#nDrop'))$('#nDrop').onclick=()=>{dlg.close();unknown(pid,!again);};
  if($('#nNone'))$('#nNone').onclick=()=>{dlg.close();op({op:'person_review',person:pid,accept:[],reject:faces.map(f=>f.f)},'Uloženo').catch(quiet);};
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();
    const accept=shown.map(f=>f.f).filter(f=>!off.has(f)),reject=[...off];
    if(review){dlg.close();return op({op:'person_review',person:pid,accept,reject},'Uloženo').catch(quiet);}
    const name=$('#nName').value.trim();if(!name)return;
    if(!accept.length)return toast('Nech vybraný aspoň jeden obličej, nebo dej Neznám.');
    saveName(pid,name,accept,reject);};
}
/* lide, jejichz oblicej zarizeni nenaslo; seznam je jen ve Studiu a v appce */
async function mark(person,ids,on,done){
  try{await api('/api/mark',{person,ids,on});await refresh();toast(t(done)+'.');}catch(e){fail(e);throw e;}
  if(!$('#viewer').hidden&&PREF.info)info(VID);
}
function markDlg(ids){
  openDlg(`<form><h2>${t(ids.length>1?'Na fotkách je i…':'Na fotce je i…')}</h2><p style="margin-top:0">Pro lidi, jejichž obličej Monument nenašel. Uvidíš je ve Studiu a v appce Domácí fotky, v oficiální appce ne.</p>${nameInput()}<p id="nHint" style="margin:10px 0 0"></p>
    <div class="btns"><button type="button" data-close>Zrušit</button><button class="acc">Přidat</button></div></form>`);
  $('#nName').focus();$('#nName').oninput=()=>{$('#nHint').textContent='';};
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();const p=knownName();
    if(!p){$('#nHint').textContent=t('Tohle jméno mezi lidmi není. Nového člověka jde založit jen z obličeje.');return;}
    dlg.close();mark(p.id,ids,true,tf('Přidáno k {0}',p.name)).then(()=>unselect(ids),quiet);};
}
async function unknown(person,on){
  try{await api('/api/group',{person,on});await refresh();toast(t(on?'Skupina se už nebude nabízet':'Skupina se zase nabízí')+'.',on?{action:'Vrátit',run:()=>unknown(person,false)}:{});}catch(e){fail(e);}
}
function dropPerson(p){if(!p)return;
  ask(p.name?tf('Zrušit osobu {0}?',p.name):'Smazat skupinu obličejů?',tf('Zařízení zapomene, kdo je na {0}. Vrátit to nejde. Fotky v knihovně zůstanou.',items(p.ids.length)),p.name?'Zrušit osobu':'Smazat skupinu',()=>op({op:'person_delete',ids:[p.id]},p.name?'Osoba je zrušená':'Skupina je smazaná').then(()=>{if(ROUTE.v==='person')location.hash='people';},quiet),true);}
function personActions(p){
  const act=$('#actions');
  if(p.ask)act.append(button(tf('Zkontrolovat návrhy ({0})',num(p.ask)),()=>nameGroup(p.id,p.name),'acc'));
  if(!p.name)act.append(button('Pojmenovat',()=>nameGroup(p.id),'acc'));
  if(p.name){
    window.agePerson?.(act,p);
    act.append(button('Změnit fotku',()=>coverDlg(p)));
    const n=new Map();scoped(p.ids).forEach(i=>(OF.get(i)||[]).forEach(o=>{if(o!==p.id)n.set(o,(n.get(o)||0)+1);}));
    if(n.size){const s=document.createElement('select');s.setAttribute('aria-label','Společné fotky');s.innerHTML='<option value="">Spolu s</option>'+[...n].sort((a,b)=>b[1]-a[1]).map(([o,c])=>`<option value="${o}">${esc(who(o).name)} (${num(c)})</option>`).join('');s.onchange=()=>goFilter({people:[p.id,+s.value]},'library');act.append(s);}
    act.append(button('Na mapě',()=>goFilter({people:[p.id]},'map')));
    act.append(button('Přejmenovat',()=>askName('Přejmenovat osobu',p.name,'Uložit',name=>{if(name===p.name)return;
      if(CAT.people.some(q=>q.id!==p.id&&q.name.toLowerCase()===name.toLowerCase()))return toast(tf('{0} už existuje. Použij Sloučit osoby v přehledu lidí.',name));
      op({op:'person_rename',person:p.id,name},'Osoba je přejmenovaná').catch(quiet);},'Jméno')));
  }
  act.append(button(p.name?'Zrušit osobu':'Smazat skupinu',()=>dropPerson(p)));
}

/* ---- prohlizec ---- */
let VP=-1,VID=null,VSHOWN; // VSHOWN = verze obrazku, ktera je prave videt
/* Pri rychlem listovani se velke nahledy, videa a obliceje nacitaji az po zastaveni, at Monument nedostane davku dotazu. */
const QUICK=350;let SETTLE=null,settleT,stepAt=0; // SETTLE = na co cekat, nez se neco velkeho nacte
function openViewer(n){VP=n;$('#viewer').hidden=false;$('#vClose').focus();show();}
function closeViewer(){$('#viewer').hidden=true;$('#vMedia').innerHTML='';if(ROUTE.v!=='map')scrollIfAway(VP);VP=-1;}
function scrollIfAway(n){const r=ROWS.find(r=>!r.head&&r.b>n),s=$('#photos');if(r&&(r.y<s.scrollTop||r.y+r.h>s.scrollTop+s.clientHeight))scrollToItem(n);}
function show(){
  const it=LIST[VP];if(!it)return closeViewer();VID=it.id;VSHOWN=VER.get(VID);
  const M=$('#vMedia'),now=Date.now();M.innerHTML='';
  clearTimeout(settleT);SETTLE=now-stepAt<QUICK?new Promise(ok=>settleT=setTimeout(ok,QUICK)):null;stepAt=now;
  const calm=(el,go)=>SETTLE?SETTLE.then(()=>{if(el.isConnected)go();}):go();
  if(it.v){const v=document.createElement('video');v.controls=true;v.autoplay=true;v.poster=img(it.id);v.onerror=()=>{if(v.isConnected)toast('Video nejde přehrát. Zkus stáhnout originál.',{err:true});};M.append(v);calm(v,()=>v.src=img(it.id,'fs'));}
  else{
    const lo=new Image();lo.className='blur';lo.alt='';lo.src=img(it.id);const hi=new Image();hi.alt=it.n||'';hi.className='hi';
    hi.onload=()=>{lo.remove();turn();};hi.onerror=()=>{if(hi.isConnected)toast('Velký náhled se nepodařilo načíst.',{err:true});};M.append(lo);
    calm(lo,()=>{hi.src=img(it.id,'fs');M.append(hi);const nx=LIST[VP+1];if(nx&&!nx.v)new Image().src=img(nx.id,'fs');});
  }
  $('#vTitle').textContent=it.s==null?(it.n||''):fmt(it.s,DAY)+' '+new Date(it.s*1000).toISOString().slice(11,16);
  $('#vPos').textContent=num(VP+1)+' / '+num(LIST.length);
  $('#vPrev').hidden=VP===0;$('#vNext').hidden=VP===LIST.length-1;
  const tr=ROUTE.v==='trash';$('#vFav').hidden=$('#vAlb').hidden=$('#vPlay').hidden=tr;
  $('#vRotL').hidden=$('#vRotR').hidden=$('#vFix').hidden=$('#vEdit').hidden=tr||!!it.v;
  selBtn();favBtn(it);iconBtn($('#vDel'),tr?'back':'bin',tr?'Obnovit':'Do koše');iconBtn($('#vPurge'),'bin','Smazat natrvalo').hidden=!tr;
  $('#vInfo').hidden=!PREF.info;$('#vInf').classList.toggle('on',PREF.info);if(PREF.info)info(it.id);
}
function selBtn(){const on=SEL.has(VID),b=iconBtn($('#vSel'),'check',on?'Vybraná':'Vybrat fotku');b.title+=' (X)';b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);}
function favBtn(it){iconBtn($('#vFav'),'star','Oblíbené').classList.toggle('on',!!it.fav);$('#vFav').classList.toggle('fill',!!it.fav);$('#vFav').setAttribute('aria-pressed',!!it.fav);}
const VDAY=new Intl.DateTimeFormat(LOC,{weekday:'short',day:'numeric',month:'numeric',year:'numeric',timeZone:'UTC'});
let PIN=null; // polozka, se kterou se ostatni porovnavaji: {id, d, facts}
function facts(d,it){
  const dec=(n,k=1)=>n.toLocaleString(LOC,{maximumFractionDigits:k}),len=it?.dur;
  const exp=[d.aperture&&'f/'+d.aperture,d.exposure&&(d.exposure<1?'1/'+Math.round(1/d.exposure):d.exposure)+' s',d.focal&&d.focal+' mm',d.iso&&'ISO '+d.iso].filter(Boolean).join(' · ');
  return [['Soubor',d.name],['Velikost',d.size?dec(d.size/1048576)+' MB':''],
    ['Rozměry',d.w?`${d.w} × ${d.h}`+(it?.v?'':' · '+dec(d.w*d.h/1e6)+' Mpx'):''],
    it?.v?['Délka a datový tok',[len&&dur(len),len&&d.size&&dec(d.size*8/len/1e6)+' Mb/s'].filter(Boolean).join(' · ')]:['Expozice',exp],
    ['Datum',d.s==null?t('Neznámé'):fmt(d.s,VDAY)+' '+new Date(d.s*1000).toISOString().slice(11,19)+(d.guessed?t(' (podle názvu souboru)'):'')],
    ['Místo',d.place],['Fotoaparát',d.camera],it?.v?['Komprese',cmpPast(it,true).replace(t('Zkomprimováno')+': ','')]:['Vlastník',d.owner]];
}
function factsHtml(id,d,own){
  const old=PIN&&PIN.id!==id?PIN:null,pct=old&&d.size&&old.d.size?Math.round(100*(d.size/old.d.size-1)):0;
  return '<dl>'+own.map(([k,v],n)=>{const o=old?.facts[n],same=o&&o[0]===k; // jiny druh udaje (video proti fotce) se neporovnava
    return `<div><dt>${t(k)}</dt><dd title="${esc(v||'')}">${esc(v||'–')}${n===1&&pct?` <em>${pct>0?'+':'−'}${num(Math.abs(pct))} %</em>`:''}</dd>${same?`<dd class="old${o[1]!==v?' diff':''}" title="${esc(o[1]||'')}">${esc(o[1]||'–')}</dd>`:''}</div>`;}).join('')+'</dl>'+
    `<div class="vpin">${PIN?`<button data-unpin>${t('Zrušit porovnání')}</button><span>${esc(old?tf('Druhý řádek: {0}',old.d.name||''):t('Teď přejdi na jinou fotku nebo video, údaje uvidíš pod sebou.'))}</span>`:`<button data-pin title="${esc(t('Údaje téhle položky zůstanou vidět i u dalších.'))} (P)">${t('Porovnat s ostatními')}</button>`}</div>`;
}
async function info(id){
  const box=$('#vInfo');
  try{
    const d=await api('/api/item?id='+id);if(id!==VID)return;
    const it=LIST[VP]?.id===id?LIST[VP]:BYID.get(id),own=facts(d,it),wait=SETTLE;
    let F=box.querySelector('.vfacts');
    if(!F){box.innerHTML='<div class="vfacts"></div><div class="vmore"></div>';F=box.querySelector('.vfacts');}
    const draw=()=>{F.innerHTML=factsHtml(id,d,own);
      const p=F.querySelector('[data-pin]'),u=F.querySelector('[data-unpin]');
      if(p)p.onclick=()=>{PIN={id,d,facts:own};draw();};if(u)u.onclick=()=>{PIN=null;draw();};};
    draw();
    const M=box.querySelector('.vmore');if(+M.dataset.id!==id)M.innerHTML='';
    if(wait){await wait;if(id!==VID)return;}
    const rows=[['Lidé','<div class="vfaces">'+d.faces.map((f,n)=>`<button data-face="${n}" title="${t(f.name?'Zobrazit fotky':'Pojmenovat')}">${crop(f)}${f.name?esc(f.name)+(f.ok&&window.ageHtml?.(f.pid,d.s)||''):`<span class="muted">${t('Kdo je to?')}</span>`}</button>`).join('')+'</div><div class="vmarks">'+d.marks.map(m=>`<span><a href="#person/${m.pid}">${esc(m.name)}${window.ageHtml?.(m.pid,d.s)||''}</a><button data-unmark="${m.pid}" aria-label="${esc(tf('Není to {0}',m.name))}" title="${esc(tf('Není to {0}',m.name))}">×</button></span>`).join('')+(ROUTE.v==='trash'?'':`<button data-mark>${t('Na fotce je i…')}</button>`)+'</div>'],
      ['Na mapě',d.lat?`<a href="#map" data-map>${t('Ukázat na mapě')}</a> · <a target="_blank" rel="noopener noreferrer" href="https://mapy.cz/zakladni?q=${+d.lat},${+d.lon}">Mapy.cz</a>`:''],
      ['Na fotce je',d.tags.map(t=>esc(t)).join(', ')],['Alba',d.albums.map(a=>`<a href="#album/${a.id}">${esc(a.name)}</a>`).join(', ')],['Vlastník',it?.v?esc(d.owner):'']];
    M.dataset.id=id;M.innerHTML='<dl>'+rows.filter(r=>r[1]).map(r=>`<dt>${r[0]}</dt><dd>${r[1]}</dd>`).join('')+'</dl>';
    placeCrops(box);
    box.querySelectorAll('a[href^="#"]').forEach(a=>a.onclick=()=>{if(a.dataset.map!=null)MAPGO=BYID.get(id);closeViewer();if(MAPGO&&ROUTE.v==='map')mapShow();});
    if(box.querySelector('[data-mark]'))box.querySelector('[data-mark]').onclick=()=>markDlg([id]);
    box.querySelectorAll('[data-unmark]').forEach(b=>b.onclick=()=>mark(+b.dataset.unmark,[id],false,'Odebráno od člověka').catch(quiet));
    box.querySelectorAll('[data-face]').forEach(b=>b.onclick=()=>{
      const f=d.faces[+b.dataset.face];
      if(f.name){closeViewer();location.hash='person/'+f.pid;}
      else if(f.pid)nameGroup(f.pid);
      else nameDlg(null,[{f:f.f,n:1,cid:f.cid,box:f.box}]);
    });
  }catch(e){box.textContent=e.message;}
}
const step=d=>{if(LIST[VP+d]){VP+=d;show();}};
$('#vClose').onclick=closeViewer;$('#vPrev').onclick=()=>step(-1);$('#vNext').onclick=()=>step(1);
{ // tahnuti prstem do strany listuje; priblizenou stranku a ovladani videa nechava byt
  const s=$('#viewer .stage');let from=null;
  s.addEventListener('touchstart',e=>{from=e.touches.length===1&&e.target.tagName!=='VIDEO'&&(window.visualViewport?.scale||1)<1.05?e.touches[0]:null;},{passive:true});
  s.addEventListener('touchend',e=>{
    if(!from)return;const p=e.changedTouches[0],x=p.clientX-from.clientX,y=p.clientY-from.clientY;from=null;
    if(Math.abs(x)>60&&Math.abs(x)>2*Math.abs(y)){const b=$(x<0?'#vNext':'#vPrev');if(!b.hidden)b.click();}
  });
}
$('#vInf').onclick=()=>{PREF.info=!PREF.info;savePref();$('#vInfo').hidden=!PREF.info;$('#vInf').classList.toggle('on',PREF.info);if(PREF.info)info(VID);};
$('#vDl').onclick=()=>{const a=document.createElement('a');a.href=img(VID,'orig')+'&dl=1';a.download='';a.click();};
$('#vSel').onclick=()=>{SEL.has(VID)?SEL.delete(VID):SEL.add(VID);selChanged();};
$('#vAlb').onclick=()=>pickAlbum([VID]);
$('#vFav').onclick=()=>{const f=LIST[VP].fav;op({op:f?'fav_remove':'fav_add',ids:[VID]},f?'Odebráno z oblíbených':'Přidáno do oblíbených').catch(quiet);};
$('#vPurge').onclick=()=>purgeAsk([VID]);
$('#vDel').onclick=()=>ROUTE.v==='trash'?op({op:'recover',ids:[VID]},'Obnoveno').catch(quiet):toTrash([VID]);
addEventListener('keydown',e=>{
  if(dlg.open||$('#fix')?.open||$('#ed')?.open)return;
  if(SHOW)return showKey(e);
  if(CV)return cvKey(e);
  if(window.apKey?.(e))return;
  if(!$('#viewer').hidden){if(e.key==='ArrowRight')step(1);else if(e.key==='ArrowLeft')step(-1);else if(e.key==='Escape')closeViewer();else if(e.key==='i')$('#vInf').click();else if(e.key.toLowerCase()==='p'&&!e.ctrlKey&&!e.metaKey&&PREF.info)$('#vInfo [data-pin],#vInfo [data-unpin]')?.click();else if(e.key.toLowerCase()==='x'&&!e.ctrlKey&&!e.metaKey)$('#vSel').click();else if(e.key.toLowerCase()==='r'&&!e.ctrlKey&&!e.metaKey&&!$('#vRotR').hidden)rotate(e.shiftKey?-90:90);else if(e.key.toLowerCase()==='e'&&!e.ctrlKey&&!e.metaKey&&!$('#vEdit').hidden)$('#vEdit').click();}
  else if(e.key==='Escape'&&SEL.size)clearSel();
  else if(ROUTE.v==='map'&&!$('#map').hidden&&!/INPUT|SELECT/.test(e.target.tagName)){if(e.key==='+')zoomBy(1);else if(e.key==='-')zoomBy(-1);}
});

/* ---- otaceni ---- */
/* Fotka se na obrazovce otoci hned; na zarizeni se ulozi az po chvili klidu, aby dve kliknuti byly jedna zmena. */
const ROT=new Map(); // id -> stupne, ktere jeste nejsou ulozene
let rotT;
iconBtn($('#vRotL'),'left','Otočit doleva',true).onclick=()=>rotate(-90);
iconBtn($('#vRotR'),'right','Otočit doprava',true).onclick=()=>rotate(90);
iconBtn($('#vPlay'),'play','Promítat').onclick=()=>slideshow(VP);
iconBtn($('#vAlb'),'album','Do alba');iconBtn($('#vDl'),'down','Stáhnout originál');iconBtn($('#vInf'),'info','Informace').title+=' (I)';
function rotate(d){
  const it=LIST[VP];if(!it||it.v)return;
  if(CAT.me!=null&&it.u!==CAT.me)return toast('Otočit jde jen vlastní fotky');
  ROT.set(it.id,(ROT.get(it.id)||0)+d);turn();
  clearTimeout(rotT);rotT=setTimeout(saveRotations,900);
}
function turn(){
  const m=$('#vMedia .hi'),deg=(ROT.get(VID)||0)+(window.ffSpin?.(VID)||0),s=$('.stage');if(!m||!m.naturalWidth)return;
  const w=m.offsetWidth,h=m.offsetHeight,k=deg%180?Math.min(s.clientWidth/h,s.clientHeight/w,Math.max(1,m.naturalWidth/w)):1;
  m.style.transform=deg?`rotate(${deg}deg) scale(${k})`:'';
}
new ResizeObserver(turn).observe($('.stage'));
async function saveRotations(){
  clearTimeout(rotT);
  if(BUSY){rotT=setTimeout(saveRotations,500);return;}
  const next=[...ROT].find(([id,d])=>{if(d%360===0&&id!==VID)ROT.delete(id);return d%360;});
  if(!next)return;
  const [id,deg]=next;BUSY=true;
  try{
    if(/\.jpe?g$/i.test(BYID.get(id)?.n||'')&&window.ffTurn){ // rovnou do noveho souboru, viz file_fix.py
      await ffTurn(id,(deg%360+360)%360);
      const left=ROT.get(id)-deg;left?ROT.set(id,left):ROT.delete(id);turn();
      return toast('Otočená fotka se nahraje jako nová. Až bude hotová, porovnej je a původní pošli do koše.',{link:['Opravy do souborů','#filefix']});
    }
    const r=await fetch('/api/rotate_source?id='+id);if(!r.ok)throw new Error((await r.json()).error);
    const to=((+r.headers.get('X-Rotation')+deg)%360+360)%360,src=await createImageBitmap(await r.blob());
    let body='';
    if(to){
      const c=document.createElement('canvas'),side=to%180;c.width=side?src.height:src.width;c.height=side?src.width:src.height;
      const g=c.getContext('2d');if(!g)throw new Error('Fotka je na otočení moc velká.');
      g.translate(c.width/2,c.height/2);g.rotate(to*Math.PI/180);g.drawImage(src,-src.width/2,-src.height/2);
      body=await new Promise(ok=>c.toBlob(ok,'image/jpeg',.95));if(!body)throw new Error('Fotka je na otočení moc velká.');
    }
    const s=await fetch(`/api/rotate?id=${id}&deg=${to}&w=${src.width}&h=${src.height}`,{method:'POST',body}),d=await s.json();
    if(!s.ok)throw new Error(d.error);
    const pre=new Image();pre.src=`/api/img?id=${id}&size=fs&v=${d.r}`;await pre.decode().catch(quiet); // at neprobliknou obe verze
    const left=ROT.get(id)-deg;left?ROT.set(id,left):ROT.delete(id);
    await refresh();
    toast(t('Otočení je uložené.')+(d.stale?' '+t('Zařízení změnu ještě zpracovává, objeví se za chvíli.'):''));
  }catch(e){ROT.delete(id);turn();fail(e instanceof TypeError||e.name==='InvalidStateError'?new Error('Otočení se nepodařilo uložit.'):e);}
  finally{BUSY=false;if(ROT.size)rotT=setTimeout(saveRotations,300);}
}
addEventListener('beforeunload',e=>{if([...ROT.values()].some(d=>d%360))e.preventDefault();});

/* ---- promitani ---- */
let SHOW=null;
function slideshow(from){
  if(!LIST.length)return toast('Není co promítat.');
  const viewer=!$('#viewer').hidden;
  SHOW={list:LIST.slice(),at:from,from,viewer,pause:false,seq:0,bad:0,el:null};
  $('#vMedia').innerHTML='';$('#sStage').innerHTML='';$('#show').hidden=false;$('#show').classList.remove('pause');
  $('#sTitle').textContent=viewer?'':$('#title').textContent;$('#sText').textContent='';
  $('#sSec').value=PREF.showSec||5;if(PREF.showMix)mix();
  document.documentElement.requestFullscreen?.().catch(quiet);
  navigator.wakeLock?.request('screen').then(l=>{SHOW?SHOW.lock=l:l.release();},quiet);
  document.activeElement?.blur();showUi();slide();
}
/* zamicha poradi, soucasny snimek zustane prvni */
function mix(){const S=SHOW,first=S.list.splice(S.at,1);for(let i=S.list.length-1;i>0;i--){const j=Math.floor(Math.random()*(i+1));[S.list[i],S.list[j]]=[S.list[j],S.list[i]];}S.list=first.concat(S.list);S.at=0;}
function slide(){
  const S=SHOW,it=S.list[S.at],seq=++S.seq,d=document.createElement('div');clearTimeout(S.t);
  d.className='slide';d.innerHTML=`<img class="back" alt="" src="${img(it.id)}">`;
  const m=document.createElement(it.v?'video':'img');m.className='pic';d.append(m);
  const ready=()=>{
    if(SHOW!==S||seq!==S.seq||d.isConnected)return;
    S.bad=0;const old=[...$('#sStage').children];$('#sStage').append(d);d.offsetWidth;d.classList.add('in');S.el=m;
    old.forEach(o=>{o.querySelector('video')?.pause();setTimeout(()=>o.remove(),1200);});
    $('#sTitle').textContent=it.s==null?(it.n||''):fmt(it.s,DAY);$('#sText').textContent=it.p!=null?CAT.places[it.p]?.n||'':'';
    $('#sPos').textContent=num(S.at+1)+' / '+num(S.list.length);
    if(it.v){if(!S.pause)m.play().catch(()=>{m.muted=true;m.play().catch(quiet);});}else arm();
    const nx=S.list[(S.at+1)%S.list.length];if(!nx.v)new Image().src=img(nx.id,'fs');
  };
  const bad=()=>{if(SHOW!==S||seq!==S.seq)return;if(++S.bad>=Math.min(S.list.length,10)){endShow();toast('Fotky se nepodařilo načíst.',{err:true});}else slideStep(1);};
  m.onerror=bad;
  if(it.v){m.playsInline=true;m.onloadeddata=ready;m.onended=()=>{if(SHOW===S&&seq===S.seq)S.list.length>1?slideStep(1):m.play();};}
  else{m.alt=it.n||'';m.style.setProperty('--t',(+$('#sSec').value+2)+'s');m.onload=ready;}
  m.src=img(it.id,'fs');
}
function arm(){const S=SHOW;clearTimeout(S.t);if(!S.pause&&S.list.length>1&&S.el?.tagName==='IMG')S.t=setTimeout(()=>slideStep(1),$('#sSec').value*1000);}
function slideStep(d){const S=SHOW;S.at=(S.at+d+S.list.length)%S.list.length;slide();}
function pauseShow(){
  const S=SHOW;S.pause=!S.pause;$('#show').classList.toggle('pause',S.pause);
  if(S.el?.tagName==='VIDEO')S.pause?S.el.pause():S.el.play().catch(quiet);
  arm();showUi();
}
let uiT;
function showUi(){
  const S=SHOW;if(!S)return;
  iconBtn($('#sPause'),S.pause?'play':'pause',S.pause?'Pokračovat':'Pozastavit',true);$('#sMix').classList.toggle('on',!!PREF.showMix);$('#sMix').setAttribute('aria-pressed',!!PREF.showMix);
  $('#show').classList.add('ui');clearTimeout(uiT);uiT=setTimeout(()=>{if(!SHOW?.pause)$('#show').classList.remove('ui');},2600);
}
function endShow(){
  const S=SHOW;if(!S)return;SHOW=null;clearTimeout(S.t);S.lock?.release().catch(quiet);
  $('#sStage').innerHTML='';$('#show').hidden=true;if(document.fullscreenElement)document.exitFullscreen().catch(quiet);
  if(S.viewer){const n=LIST.findIndex(i=>i.id===S.list[S.at].id);if(n>=0)VP=n;show();$('#vPlay').focus();}
}
function showKey(e){
  if(!e.key.startsWith('Arrow'))showUi();
  if(e.key==='Escape')endShow();
  else if(e.target.tagName==='SELECT')return;
  else if(e.key==='ArrowRight')slideStep(1);else if(e.key==='ArrowLeft')slideStep(-1);
  else if(e.key===' '&&e.target.tagName!=='BUTTON'){e.preventDefault();pauseShow();}
}
iconBtn($('#sPrev'),'prev','Předchozí',true).onclick=()=>slideStep(-1);iconBtn($('#sNext'),'next','Další',true).onclick=()=>slideStep(1);
iconBtn($('#sMix'),'mix','Zamíchat',true).onclick=()=>{PREF.showMix=!PREF.showMix;savePref();const S=SHOW,cur=S.list[S.at];if(PREF.showMix)mix();else{S.list=LIST.slice();S.at=Math.max(0,S.list.findIndex(i=>i.id===cur.id));}$('#sPos').textContent=num(S.at+1)+' / '+num(S.list.length);showUi();};
iconBtn($('#sEnd'),'end','Ukončit promítání',true).onclick=endShow;
$('#sPause').onclick=pauseShow;
$('#sSec').onchange=()=>{PREF.showSec=$('#sSec').value;savePref();arm();};
$('#show').addEventListener('pointermove',showUi);
$('#sStage').onclick=pauseShow;
document.addEventListener('fullscreenchange',()=>{if(!document.fullscreenElement)endShow();});

/* ---- vyber slozky na tomto pocitaci: done(cesta), pri zruseni done(null) ---- */
function pickFolder(start,done){
  openDlg('<h2>Vybrat složku</h2><div class="row" style="flex-wrap:nowrap"><button id="dUp" title="O úroveň výš" aria-label="O úroveň výš">↑</button><input id="dPath" readonly aria-label="Cílová složka"></div><div class="pick" id="dList" style="height:44vh"></div><div class="btns"><button id="dNo">Zrušit</button><button class="acc" id="dYes">Vybrat</button></div>');
  let cur=null;
  const go=async p=>{
    try{
      cur=await api('/api/folders?path='+encodeURIComponent(p));if(!$('#dList'))return;
      $('#dPath').value=cur.path;$('#dUp').disabled=cur.parent===null;$('#dYes').disabled=!cur.path;
      const l=$('#dList');l.innerHTML='';l.scrollTop=0;
      cur.dirs.forEach(d=>l.append(button('📁 '+d.name,()=>go(d.path))));   // ikona v textu: prekladac nesmi sahnout na nazev slozky
      if(!cur.dirs.length)l.innerHTML='<p style="padding:6px">Žádné podsložky.</p>';
    }catch(e){fail(e);}
  };
  $('#dUp').onclick=()=>cur&&go(cur.parent);$('#dNo').onclick=()=>done(null);$('#dYes').onclick=()=>done(cur.path);
  go(start||'');
}

/* ---- export ---- */
let expTimer,EXPJ=null;
const bytes=n=>{const u=['B','kB','MB','GB','TB'];let k=0;while(n>=1024&&k<4){n/=1024;k++;}return n.toLocaleString(LOC,{maximumFractionDigits:k>2?1:0})+' '+u[k];};
/* folder = nazev alba nebo vyletu; pak se nabidne vlastni podslozka misto trideni po mesicich */
function exportDlg(ids,folder,months=!folder){
  if(EXPJ)return exportRun(EXPJ);
  openDlg(`<h2>${tf('Export {0}',items(ids.length))}</h2><p>Stáhne originály v plné kvalitě na tento počítač. Soubory, které už ve složce jsou, přeskočí.</p>
    <label for="eDir">Cílová složka</label><div class="row" style="flex-wrap:nowrap;margin:4px 0 12px"><input id="eDir" placeholder="D:\\Zaloha\\Monument" value="${esc(PREF.dir||'')}"><button id="ePick">Vybrat</button></div>
    <label for="eSub">Podsložka</label><input id="eSub" style="margin:4px 0 12px" placeholder="Žádná" maxlength="80" value="${esc(folder||'')}">
    <label class="check"><input type="checkbox" id="eMon"${months?' checked':''}> Roztřídit do složek rok a měsíc</label>
    <p id="ePlan" role="status" style="margin:14px 0 0;min-height:1.45em"></p>
    <div class="btns"><button data-close>Zrušit</button><button class="acc" id="eGo">Exportovat</button></div>`);
  const body=()=>({ids,dir:$('#eDir').value.trim(),folder:$('#eSub').value.trim(),by_month:$('#eMon').checked});
  let timer,turn=0;
  const plan=async()=>{
    const my=++turn;let text;
    try{
      const p=await api('/api/export_plan',body()),left=p.total-p.have;
      text=!left?t('Všechno už ve složce je.'):tf('Ke stažení {0}, {1}.',items(left),bytes(p.bytes))+(p.have?' '+tf('Ve složce už je {0}.',num(p.have)):'')+(p.free!=null?' '+tf('Volné místo {0}.',bytes(p.free)):'');
    }catch(e){text=t(e.message);}
    if(my===turn&&$('#ePlan'))$('#ePlan').textContent=text;
  };
  const soon=()=>{clearTimeout(timer);timer=setTimeout(()=>$('#ePlan')&&plan(),350);};
  $('#eDir').oninput=$('#eSub').oninput=$('#eMon').onchange=soon;plan();
  $('#ePick').onclick=()=>{const b=body();pickFolder(b.dir,p=>{if(p){PREF.dir=p;savePref();}else PREF.dir=b.dir;exportDlg(ids,b.folder,b.by_month);});};
  $('#eGo').onclick=async()=>{
    $('#eGo').disabled=true;
    try{const b=body();PREF.dir=b.dir;savePref();exportRun((await api('/api/export',b)).job);}
    catch(e){fail(e);if($('#eGo'))$('#eGo').disabled=false;}
  };
}
function exportRun(job){
  EXPJ=job;
  openDlg('<h2>Export</h2><div class="bar"><i id="eBar"></i></div><div class="muted" id="eStat"></div><div class="muted" id="eSize"></div><p id="eEnd" style="margin:10px 0 0" hidden></p><pre id="eErr" hidden style="max-height:140px"></pre><div class="btns"><button id="eStop">Zastavit</button><button id="eOpen" hidden>Otevřít složku</button><button data-close>Zavřít okno</button></div>');
  $('#eStop').onclick=()=>api('/api/export_cancel',{id:job}).catch(fail);
  $('#eOpen').onclick=()=>api('/api/export_open',{id:job}).catch(fail);
  exportWatch(job);
}
/* bezi i se zavrenym oknem: prubeh je v postrannim panelu a klik okno zase otevre */
function exportWatch(job){
  EXPJ=job;clearInterval(expTimer);
  let link=$('#expNav');
  if(!link){link=button('',()=>EXPJ&&exportRun(EXPJ),'ghost');link.id='expNav';link.style.cssText='margin:0 6px 6px;text-align:left;font-variant-numeric:tabular-nums';$('.side .foot').before(link);}
  let lost=0;
  const tick=async()=>{
    let j;
    try{j=await api('/api/export_status?id='+job);lost=0;}
    catch(e){if(++lost>4){clearInterval(expTimer);EXPJ=null;$('#expNav')?.remove();fail(e);}return;}
    if(EXPJ!==job)return;
    const end=j.finished,part=end&&!j.cancel&&!j.stopped?1:Math.min(1,j.size?j.bytes/j.size:j.done/j.total);
    link.textContent=tf('Export {0} %',Math.floor(100*part));
    if(end){
      clearInterval(expTimer);EXPJ=null;link.remove();
      toast(tf('Export {0}: {1} staženo, {2} už tam bylo, {3} chyb.',t(j.cancel||j.stopped?'zastaven':'hotov'),num(j.ok),num(j.skip),num(j.fail)),{err:j.fail>0||!!j.stopped});
    }
    if(!$('#eBar'))return;
    $('#eBar').style.width=100*part+'%';
    $('#eStat').textContent=tf('{0} z {1} · staženo {2}, přeskočeno {3}, chyb {4}',num(j.done),num(j.total),num(j.ok),num(j.skip),num(j.fail));
    const sec=j.now-j.started,left=j.bytes&&sec>5?Math.ceil((j.size-j.bytes)/(j.bytes/sec)/60):0;
    $('#eSize').textContent=!j.size?'':tf('{0} z {1}',bytes(j.bytes),bytes(j.size))+(!end&&left>0?' · '+tf('zbývá asi {0} min',num(left)):'');
    if(j.errors.length){$('#eErr').hidden=false;$('#eErr').textContent=j.errors.map(([n,e])=>n+': '+t(e)).join('\n');}
    if(end){
      $('#eStop').hidden=true;$('#eOpen').hidden=false;$('#eEnd').hidden=false;
      $('#eEnd').textContent=j.stopped?t(j.stopped)+'. '+t('Až to bude v pořádku, spusť export znovu, stáhne se jen zbytek.'):j.cancel||j.fail?t('Když export spustíš znovu, stáhne se jen to, co chybí.'):t('Hotovo.');
    }
  };
  expTimer=setInterval(tick,700);tick();
}

/*@film*/
/* ---- zaloha slozek z pocitace ---- */
let BAK=null,BAKTAB='missing',bakT,bakAt=Date.now();
const BSTATE={missing:'Chybí v Monumentu',waiting:'Monument zpracovává',error:'Nepovedlo se nahrát',removed:'Smazané v Monumentu',trash:'V koši Monumentu',cloud:'Jen v cloudu',refused:'Monument je neumí'};
const BHELP={waiting:'Nahrané soubory, které Monument ještě nezařadil do knihovny. Může to trvat několik minut. Kdyby některý zahodil, nahraje se znovu.',missing:'Tyhle soubory jsou jen v počítači.',error:'Zkusí se znovu při dalším zálohování.',
  removed:'V Monumentu už byly a někdo je tam smazal, proto se samy znovu nenahrají.',trash:'V Monumentu leží v koši. Obnovit je jde tam.',
  cloud:'OneDrive nebo jiná služba je má jen na internetu. Do zálohy se dostanou, až budou stažené v počítači.',refused:'Zařízení tenhle typ souboru nepřijalo.'};
const BPHASE={sync:'Zjišťuji, co je v Monumentu',scan:'Procházím složky',read:'Porovnávám obsah souborů',compare:'Ověřuji přejmenovaná videa v Monumentu',send:'Nahrávám',verify:'Ověřuji, že všechno dorazilo'};
const bsum=k=>k==='error'?BAK.errors:BAK.folders.reduce((s,f)=>s+(f.n[k]||0),0);
async function bak(body){try{BAK=await api('/api/backup',body);backupDraw();backupPoll();}catch(e){fail(e);}}
function backupAdd(){pickFolder('',path=>{dlg.close();if(path)bak({action:'add',path}).then(()=>{if(BAK&&!BAK.running&&BAK.folders.some(f=>!Object.keys(f.n).length))bak({action:'check'});});});}
async function backupPage(){
  $('#page').innerHTML='<div id="bTop"></div><div id="bList"></div>';
  try{BAK=await api('/api/backup');}catch(e){return fail(e);}
  if(ROUTE.v!=='backup')return;
  backupDraw();backupPoll();
}
function backupPoll(){
  clearTimeout(bakT);
  if(ROUTE.v!=='backup'||!(BAK?.running||BAK?.settling||bsum('waiting')))return;
  bakT=setTimeout(async()=>{
    const was=JSON.stringify(BAK),run=BAK.running;
    try{BAK=await api('/api/backup');}catch(e){return fail(e);}
    if(ROUTE.v!=='backup')return;
    if(was!==JSON.stringify(BAK)){bakAt=Date.now();backupDraw();}
    if($('#bSlow'))$('#bSlow').hidden=Date.now()-bakAt<20000;
    if(!BAK.running&&run&&BAK.job.sent)refresh().catch(()=>{});
    backupPoll();
  },BAK.running?1000:10000);
}
function backupDraw(){
  if(ROUTE.v!=='backup'||!$('#bTop'))return;
  const b=BAK,j=b.job,miss=bsum('missing'),size=b.folders.reduce((s,f)=>s+f.missing_bytes,0);
  setCount('backup',miss);
  let h='<div class="card"><h2>Složky z tohoto počítače</h2>';
  h+=b.folders.length?'':'<p class="muted" style="margin:0 0 12px">Přidej složku s fotkami. Studio najde, co z ní v Monumentu chybí, a nahraje to. Soubory v počítači jen čte.</p>';
  for(const [i,f] of b.folders.entries()){
    const all=Object.values(f.n).reduce((a,x)=>a+x,0),ok=f.n.ok||0,m=f.n.missing||0;
    h+=`<div style="margin-bottom:14px"><div class="row"><b style="overflow-wrap:anywhere;flex:1">${esc(f.path)}</b><button class="ghost" data-rm="${i}" ${b.running?'disabled':''}>Odebrat</button></div>
      <div class="bar"><i style="width:${all?100*ok/all:0}%"></i></div><div class="muted">${!f.online?t('Složka teď není dostupná.')+' ':''}${all?tf('V Monumentu je {0} z {1}',num(ok),num(all))+(m?' · '+tf('chybí {0} ({1})',num(m),bytes(f.missing_bytes)):''):b.checked&&f.online&&!b.running?t('Žádné fotky ani videa.'):b.running?'':t('Ještě nezkontrolováno.')}</div></div>`;
  }
  h+='<div class="row"><button id="bAdd">Přidat složku</button>'+(b.folders.length?`<button id="bChk">Zkontrolovat</button><button class="acc" id="bGo">${b.checked&&miss?tf('Zálohovat {0} ({1})',unit(miss,'files'),bytes(size)):t('Zálohovat')}</button>`:'')+'</div>';
  if(b.folders.length)h+=`<div style="margin-top:14px"><label class="check"><input type="checkbox" id="bAuto" ${b.auto?'checked':''}> Zálohovat nové soubory automaticky, dokud Studio běží</label></div>`;
  h+='</div>';
  if(b.running){
    const p=j.all_bytes?100*j.bytes/j.all_bytes:0,cnt=j.phase==='scan'?unit(j.total,'files'):j.all_bytes?tf('{0} z {1}',num(j.done),num(j.total))+' · '+tf('{0} z {1}',bytes(j.bytes),bytes(j.all_bytes)):'';
    h+=`<div class="card"><h2>${t(BPHASE[j.phase]||BPHASE.sync)}</h2><div class="bar"><i style="width:${p}%"></i></div><div class="row"><span class="muted" style="flex:1">${cnt}${j.shrink!=null?' · '+tf('Zmenšuji video: {0} %',Math.round(100*j.shrink)):''}</span><button id="bStop">Zastavit</button></div><p class="muted" id="bSlow" hidden style="margin:10px 0 0">Monument teď odpovídá pomalu, čekám na něj.</p></div>`;
  }else if(b.settling)h+=`<div class="card"><div class="row"><span style="flex:1">${t('Začnu, až bude Monument 10 minut bez potíží odpovídat.')}</span>${b.wanted?'<button id="bStop">Zrušit</button>':''}</div></div>`;
  if(b.running);else if(j.error)h+=`<div class="card note err">${esc(t(j.error))}</div>`;
  else if(b.checked&&b.folders.length)h+=`<p class="muted">${tf('Zkontrolováno {0}',new Date(b.checked*1000).toLocaleString(LOC,{dateStyle:'medium',timeStyle:'short'}))}${j.sent?' · '+tf('nahráno {0}',unit(j.sent,'files')):''}${b.undated?' · '+tf('bez data zůstalo {0}',unit(b.undated,'files')):''}${miss||b.errors||bsum('waiting')||!bsum('ok')?'':' · '+t('Všechno je v Monumentu.')}</p>`;
  $('#bTop').innerHTML=h;
  $('#bAdd').disabled=b.running;$('#bAdd').onclick=backupAdd;
  $('#bTop').querySelectorAll('[data-rm]').forEach(x=>x.onclick=()=>bak({action:'remove',path:b.folders[+x.dataset.rm].path}));
  if(b.folders.length){
    $('#bChk').disabled=$('#bGo').disabled=b.running||b.wanted;
    $('#bChk').onclick=()=>bak({action:'check'});$('#bGo').onclick=()=>bak({action:'send'});
    $('#bAuto').onchange=e=>bak({action:'auto',on:e.target.checked});
  }
  if(b.wanted)$('#bStop').onclick=()=>bak({action:'cancel'});
  if(b.running){$('#bStop').onclick=e=>{e.target.disabled=true;api('/api/backup',{action:'cancel'}).catch(fail);};$('#bList').innerHTML='';}
  else backupFiles();
}
async function backupFiles(){
  const tabs=Object.keys(BSTATE).filter(bsum),box=$('#bList');
  if(!tabs.length){box.innerHTML='';return;}
  if(!tabs.includes(BAKTAB))BAKTAB=tabs[0];
  const tab=BAKTAB;let d;try{d=await api('/api/backup_files?state='+tab);}catch(e){return fail(e);}
  if(!$('#bList')||tab!==BAKTAB||BAK.running)return;
  const dirs=new Map();
  d.files.forEach(f=>{const n=Math.max(f.path.lastIndexOf('/'),f.path.lastIndexOf('\\')),k=f.path.slice(0,n);if(!dirs.has(k))dirs.set(k,[]);dirs.get(k).push({...f,name:f.path.slice(n+1)});});
  box.innerHTML=`<div class="card"><h2>Kontrola zálohy</h2><div class="opts">${tabs.map(k=>`<button data-tab="${k}" class="${k===tab?'on':''}">${t(BSTATE[k])}<span>${num(bsum(k))}</span></button>`).join('')}</div><p class="muted">${t(BHELP[tab])}</p>`
    +(tab==='removed'?'<div class="row" style="margin-bottom:12px"><button id="bAgain">Přesto nahrát znovu</button></div>':'')
    +[...dirs].map(([k,fs])=>`<details ${dirs.size<4?'open':''}><summary style="cursor:pointer;overflow-wrap:anywhere;padding:4px 0">${esc(k)} <span class="muted">${num(fs.length)}</span></summary>${fs.map(f=>`<div class="row" style="padding:2px 0 2px 16px;flex-wrap:nowrap"><a href="/api/backup_file?path=${encodeURIComponent(f.path)}" target="_blank" rel="noopener" style="flex:1;overflow-wrap:anywhere">${esc(f.name)}</a><span class="muted">${f.error?esc(t(f.error)):bytes(f.size)}</span></div>`).join('')}</details>`).join('')
    +(d.total>d.files.length?`<p class="muted">${tf('a dalších {0}',num(d.total-d.files.length))}</p>`:'')+'</div>';
  box.querySelectorAll('[data-tab]').forEach(x=>x.onclick=()=>{BAKTAB=x.dataset.tab;backupFiles();});
  if($('#bAgain'))$('#bAgain').onclick=()=>ask('Nahrát znovu?','Nahraje se všechno, co v Monumentu chybí, i soubory, které tam někdo smazal.','Nahrát',()=>bak({action:'send',again:true}));
}

/* ---- zarizeni, explorer, nastaveni ---- */
/* ---- komprese videi ---- */
let CMP=null,cmpT;const CFOLD={};       // ktere seznamy si clovek rozbalil nebo sbalil
const CPHASE={start:'Připravuji',sync:'Připravuji',download:'Stahuji originál',encode:'Převádím na grafické kartě',check:'Kontroluji výsledek',compare:'Porovnávám obraz s originálem',upload:'Nahrávám do Monumentu',wait:'Čekám, až Monument video zařadí',verify:'Ověřuji nahrané video',transfer:'Přenáším datum a alba'};
const CLOST={date:'datum',place:'poloha',albums:'zařazení do alba',cover:'obal alba',fav:'oblíbené',people:'označení lidé',shot:'údaje o snímku (clona, čas, ISO)'};
const CNOTE={hdr10:'HDR zůstane, případné úpravy HDR10+ po scénách se nepřenesou.',dolby:'Dolby Vision se převede na běžné HDR.',telemetry:'Údaje z kamery (GPS trasa, senzory) se nepřenesou.'};
const CQ=[['high','Vysoká'],['normal','Vyvážená'],['small','Nejmenší soubor']];
/* hromadne jen to, co je obrazem blizko originalu a o nic neprijde */
const SAFE=90,cmpSafe=j=>(j.score==null||j.score>=SAFE)&&!(j.losses||[]).includes('telemetry');
/* co uz se s videem zkusilo, aby se nenabizelo znovu */
const saving=([a,b])=>`−${Math.max(0,Math.round(100*(1-b/a)))} %`,cmpName=q=>t(CQ.find(x=>x[0]===q)?.[1]||q);
const cmpDone=it=>!!it.v&&(!!CMP?.past?.[it.id]?.replaced||/_komprese\.\w+$/i.test(it.n||''));
/* zkouska usetrila malo ve vsech zkousenych kvalitach, nebo je video uz podle katalogu uspornejsi, nez by vyslo zmensene */
const MINGAIN=.15,cmpLean=it=>!!CLEAN?.lean&&(CLEAN.leans??=new Set(CLEAN.lean)).has(it.id);
const cmpPoor=it=>{if(!it.v||cmpDone(it))return false;const p=Object.values(CMP?.past?.[it.id]?.tried||{});return p.length?p.every(([a,b])=>b>a*(1-MINGAIN)):cmpLean(it);};
const cmpShown=it=>cmpDone(it)?!!PREF.cmpAll:!!PREF.cmpPoor||!cmpPoor(it);
const cmpBusy=it=>!!CMP?.jobs.some(j=>j.id===it.id&&['queued','ready','send','review'].includes(j.state));
function cmpPast(it,long){
  const p=CMP?.past?.[it.id],one=q=>cmpName(q)+' '+saving(p.tried[q])+(long&&p.tried[q][2]!=null?', '+tf('obraz {0}',num(Math.round(p.tried[q][2]))):'');
  if(cmpDone(it))return t('Zkomprimováno')+': '+(p?.replaced?one(p.replaced):t('kvalita neznámá'));
  return p?.tried?t('zkoušeno')+': '+CQ.filter(x=>p.tried[x[0]]).map(x=>one(x[0])).join('; '):cmpLean(it)?t('už úsporné'):'';
}
function cmpBadge(it){
  if(!it.v)return '';
  const text=cmpPast(it,true);if(!text)return '';
  const p=CMP?.past?.[it.id];
  return `<span class="cz${cmpDone(it)?' ok':''}" title="${esc(text)}">${esc(p?.replaced?cmpName(p.replaced)+' '+saving(p.tried[p.replaced]):cmpDone(it)?t('Zkomprimováno'):cmpPast(it))}</span>`;
}
function cmpSet(r){
  const was=JSON.stringify(CMP?.past||{});CMP=r;
  if(JSON.stringify(r.past||{})===was)return;
  document.querySelectorAll('.cell').forEach(d=>{const it=BYID.get(+d.dataset.id);if(!it?.v)return;d.querySelector('.cz')?.remove();d.querySelector('.chk')?.insertAdjacentHTML('beforebegin',cmpBadge(it));});
  if(ROUTE.v==='cleanup'&&CLEAN&&cleanTab()==='videos')buildList();
}
const likeness=j=>j.score==null?' · '+t(j.unscored?'podobnost obrazu se neměřila':'podobnost obrazu se nepodařilo změřit'):' · '+tf('obraz {0} ze 100',num(Math.round(j.score)))+(j.score<SAFE?' · '+t('rozdíl může být vidět, porovnej'):'');
const gain=(a,b)=>`${bytes(a)} → ${bytes(b)} (−${Math.round(100*(1-b/a))} %)`;
async function cmp(body){try{cmpSet(await api('/api/compress',body));compressDraw();compressPoll();return true;}catch(e){fail(e);return false;}}
function compressDlg(ids){
  const all=ids.map(i=>BYID.get(i)),fresh=all.filter(i=>!cmpDone(i)),idle=fresh.length>1?fresh.filter(i=>!cmpBusy(i)):fresh;
  const good=idle.filter(i=>!cmpPoor(i)),list=good.length?good:idle;      // samotna nevyhodna videa si clovek vybral schvalne
  const q=PREF.cq||'normal',past=list.length===1&&CMP?.past?.[list[0].id]?.tried||{};
  if(!list.length)return toast(fresh.length?'Vybraná videa už jsou ve frontě nebo čekají na potvrzení':'Video už je zkomprimované');
  const left=(n,text)=>n?`<p>${tf(text,num(n))}</p>`:'';
  openDlg(`<h2>${tf('Zkomprimovat {0}',unit(list.length,'videos'))}</h2><p>Převod proběhne na grafické kartě tohoto počítače. V Monumentu se zatím nic nezmění. Výsledek si porovnáš a výměnu potvrdíš.</p>${left(all.length-fresh.length,'Už zkomprimovaná videa vynechám: {0}.')+left(fresh.length-idle.length,'Videa ve frontě nebo čekající na potvrzení vynechám: {0}.')+left(idle.length-list.length,'Videa, kde se zmenšení nevyplatí, vynechám: {0}.')}
    <div id="cLog" class="muted" role="status" style="margin-bottom:12px">${t('Zjišťuji, jestli není něco natočené v Logu.')}</div>
    <label for="cQ">Kvalita</label><select id="cQ" style="margin-top:4px">${CQ.map(([k,n])=>`<option value="${k}" ${k===q?'selected':''}>${t(n)}${past[k]?` (${t('zkoušeno')}, ${saving(past[k])})`:''}</option>`).join('')}</select>
    <div class="btns"><button data-close>Zrušit</button><button class="acc" id="cGo">Zkomprimovat</button></div>`);
  const box=$('#cLog'),go=$('#cGo');let goes=list;
  go.onclick=async()=>{PREF.cq=$('#cQ').value;savePref();dlg.close();if(await cmp({action:'add',ids:goes.map(i=>i.id),quality:PREF.cq})){clearSel();location.hash='compress';}};
  api('/api/compress_log?ids='+list.map(i=>i.id).slice(0,500).join(',')).then(r=>{
    if(!box.isConnected)return;
    const log=new Set(r.log),names=list.filter(i=>log.has(i.id)).map(i=>i.n);goes=list.filter(i=>!log.has(i.id));
    box.hidden=!names.length;
    if(!names.length)return;
    box.className='card note';
    box.innerHTML=`<b>${tf('Natočené v Logu: {0}. Nezmenším, zůstane originál.',num(names.length))}</b><p style="margin:6px 0;overflow-wrap:anywhere">${esc(names.slice(0,5).join(', '))}${names.length>5?' '+tf('a další ({0})',num(names.length-5)):''}</p>${t(LOGWHY)}`;
    go.disabled=!goes.length;go.textContent=goes.length?tf('Zkomprimovat ostatní ({0})',num(goes.length)):t('Zkomprimovat');
  }).catch(()=>{box.hidden=true;});      // pozna se to i pri prevodu
}
const LOGTEXT='Video je natočené v Logu, zůstává v původní podobě',LOGWHY='Telefon ho ukazuje s barvami z LUTu, zmenšené by mohlo zůstat vybledlé. Uprav ho v telefonu, ulož jako kopii a zmenši tu kopii.';
async function compressPage(){
  $('#page').innerHTML='<div id="cTop"></div>';
  try{cmpSet(await api('/api/compress'));}catch(e){return fail(e);}
  compressDraw();compressPoll();
}
function compressPoll(){
  clearTimeout(cmpT);
  if(!CMP)return;
  const busy=CMP.now.length||CMP.install.running||CMP.jobs.some(j=>['queued','send'].includes(j.state));
  if(!busy&&ROUTE.v!=='compress')return;
  cmpT=setTimeout(async()=>{
    const was=JSON.stringify(CMP);
    try{cmpSet(await api('/api/compress'));}catch(e){return ROUTE.v==='compress'&&fail(e);}
    if(was!==JSON.stringify(CMP))compressDraw();
    compressPoll();
  },busy&&ROUTE.v==='compress'?1000:10000);
}
function compressDraw(){
  const by=s=>CMP.jobs.filter(j=>j.state===s),ready=by('ready'),safe=ready.filter(cmpSafe),review=by('review');
  setCount('compress',ready.length+review.length);
  if(ROUTE.v!=='compress'||!$('#cTop'))return;
  const act=(id,a,label,cls)=>`<button data-act="${a}" data-id="${id}" class="${cls||''}">${t(label)}</button>`;
  const shot=j=>j.state==='done'&&j.new_id||j.id;       // po vysypani kose uz original nahled nema
  const line=(j,text,btns)=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(shot(j))}"${shot(j)!==j.id?` data-old="${j.id}"`:''}><div><b>${esc(j.name)}</b><div class="muted">${text}</div></div><span class="row">${btns}</span></div>`;
  const ids=js=>js.map(j=>j.id),bulk={},on=(key,label,run,cls)=>{bulk[key]=run;return `<button data-bulk="${key}" class="${cls||''}">${label}</button>`;};
  /* seznam = jeden radek se souctem; jednotliva videa az po rozbaleni */
  const list=(key,title,js,row,sum,btns,few)=>{
    if(!js.length)return '';
    const open=CFOLD[key]??(few&&js.length<=3);
    return `<div class="clist"><div class="row"><button class="ghost chead" data-fold="${key}" aria-expanded="${!!open}"><i></i><span><b>${t(title)}</b> <span class="muted">${num(js.length)}${sum?' · '+sum:''}</span></span></button>${btns||''}</div>${open?js.map(row).join(''):''}</div>`;};
  const total=js=>bytes(js.reduce((s,j)=>s+(j.size||0),0)),drop=(state,js)=>()=>cmp({action:'discard',state,ids:ids(js)});
  const I=CMP.install;
  let h=`<div class="card"><h2>${t('Zmenšení velkých videí')}</h2><p class="muted" style="margin-top:0">${t('Vyber videa a dej Zkomprimovat. Originál půjde do koše, až výsledek porovnáš a potvrdíš.')}</p><button id="cPick" class="acc">${t('Vybrat z největších videí')}</button></div>`;
  if(I.running)h+=`<div class="card"><h2>Stahuji ffmpeg</h2><div class="bar"><i style="width:${I.size?100*I.bytes/I.size:0}%"></i></div><div class="muted">${tf('{0} z {1}',bytes(I.bytes),bytes(I.size))}</div></div>`;
  else if(!CMP.ffmpeg)h+=`<div class="card"><h2>Chybí program ffmpeg</h2><p class="muted" style="margin-top:0">Převod videí dělá volně dostupný program ffmpeg.${CMP.can_install?' '+t('Studio ho stáhne z GitHubu (asi 200 MB) do své složky.'):''}</p>${I.error?`<p style="color:var(--bad)">${esc(t(I.error))}</p>`:''}${CMP.can_install?'<button class="acc" id="cInst">Stáhnout ffmpeg</button>':''}</div>`;
  else if(!CMP.gpu)h+='<div class="card">Tenhle počítač nemá grafickou kartu NVIDIA, která umí převod videa, nebo potřebuje novější ovladač.</div>';
  /* co ceka na cloveka */
  const working=new Set(CMP.now.map(n=>n.id)),idle=s=>by(s).filter(j=>!working.has(j.id)),errors=by('error'),inLog=errors.filter(j=>j.error===LOGTEXT),bad=errors.filter(j=>j.error!==LOGTEXT);
  const rest=ready.filter(j=>!cmpSafe(j)),many=n=>n>1;
  if(ready.some(j=>j.halted)&&errors.length)h+=`<div class="card">${t('Jedna výměna se nepovedla, další videa jsem proto nenahradil. Podívej se na chybu níž a pak můžeš pokračovat.')}</div>`;
  const wants=list('ready','Čeká na tvoje potvrzení',ready,j=>line(j,gain(j.size,j.new_size)+likeness(j)+(j.losses||[]).map(k=>'<br>'+t(CNOTE[k])).join('')+(j.via==='share'||j.via&&CMP.share?'<br>'+t(j.via==='share'?'Originál přečtený ze síťové složky':'Originál stažený přímo z Monumentu'):''),`<button data-cmp="${j.id}">${t('Porovnat')}</button>`+act(j.id,'replace','Nahradit','acc')+act(j.id,'discard','Zahodit','ghost')),'',
      many(ready.length)?(safe.length?on('safe',tf(rest.length?'Nahradit ta bez viditelného rozdílu ({0})':'Nahradit všechna ({0})',num(safe.length)),()=>compressReplace(safe),'acc'):'')+(rest.length?on('all',tf(safe.length?'Nahradit i ostatní ({0})':'Nahradit všechna ({0})',num(ready.length)),()=>compressReplace(ready)):''):'',true)
    +list('review','Nepřeneslo se všechno',review,j=>line(j,(j.lost?.length?tf('Na novém videu chybí: {0}.',j.lost.map(k=>t(CLOST[k])).join(', '))+' ':'')+t('V Monumentu jsou teď obě verze.'),act(j.id,'accept_loss','Dát originál do koše')+act(j.id,'undo','Nechat originál')),'',
      many(review.length)?on('accept',t('Dát originály do koše'),()=>ask('Dát originály do koše?',tf('Týká se to {0}.',unit(review.length,'videos'))+' '+t('Údaje, které se nepřenesly, na nových videích chybět zůstanou.'),'Do koše',()=>cmp({action:'accept_loss',state:'review',ids:ids(review)}),true))
        +on('undo',t('Nechat originály'),()=>ask('Nechat originály?',tf('Týká se to {0}.',unit(review.length,'videos'))+' '+t('Zmenšené verze půjdou do koše.'),'Nechat originály',()=>cmp({action:'undo',state:'review',ids:ids(review)}))):'',true)
    +list('error','Nepovedlo se',bad,j=>line(j,esc(t(j.error||'')),act(j.id,'retry','Zkusit znovu')+act(j.id,'discard','Odebrat','ghost')),'',
      many(bad.length)?on('retry',t('Zkusit všechna znovu'),()=>cmp({action:'retry',state:'error',ids:ids(bad)}))+on('errors',t('Odebrat všechna'),drop('error',bad),'ghost'):'',true);
  if(wants)h+=`<div class="card">${wants}</div>`;
  /* co se deje samo */
  for(const n of CMP.now){const j=CMP.jobs.find(j=>j.id===n.id);if(!j)continue;
    h+=`<div class="card"><h2>${t(CPHASE[n.phase])}</h2><b style="overflow-wrap:anywhere">${esc(j.name)}</b><div class="bar"><i style="width:${100*n.part}%"></i></div><div class="row"><span class="muted" style="flex:1">${bytes(j.size)}${n.via?'<br>'+t(n.via==='share'?'Čtu ze síťové složky.':'Stahuji přímo z Monumentu.')+(n.why?' '+esc(t(n.why))+'.':''):''}</span>${act(j.id,'discard','Zastavit')}</div></div>`;}
  if(CMP.resting)h+='<div class="card">Monument neodpovídal, komprese chvíli počká a pak zkusí pokračovat.</div>';
  else if(CMP.settling)h+=`<div class="card">${t('Začnu, až bude Monument 10 minut bez potíží odpovídat.')}</div>`;
  const next=idle('send'),queue=idle('queued'),nogain=by('nogain'),done=by('done'),saved=done.reduce((s,j)=>s+j.size-j.new_size,0);
  const log=list('send','Potvrzené, čeká na nahrání',next,j=>line(j,gain(j.size,j.new_size),act(j.id,'discard','Zastavit','ghost')),'',many(next.length)?on('stop',t('Zastavit všechna'),drop('send',next),'ghost'):'')
    +list('queued','Ve frontě',queue,j=>line(j,bytes(j.size),act(j.id,'discard','Odebrat','ghost')),total(queue),many(queue.length)?on('queue',t('Vyprázdnit frontu'),()=>ask('Vyprázdnit frontu?',tf('Z fronty zmizí {0}. V Monumentu se nic nezmění.',unit(queue.length,'videos')),'Vyprázdnit',drop('queued',queue)),'ghost'):'')
    +list('log','Natočené v Logu, nezmenšeno',inLog,j=>line(j,'',act(j.id,'discard','Odebrat','ghost')),'',on('logs',t('Vyčistit seznam'),drop('error',inLog),'ghost'))
    +(inLog.length&&CFOLD.log?`<p class="muted">${t(LOGWHY)}</p>`:'')
    +list('nogain','Zmenšit se nevyplatí',nogain,j=>line(j,t('Video už je úsporně uložené, originál zůstává.'),act(j.id,'discard','Odebrat','ghost')),'',on('nogains',t('Vyčistit seznam'),drop('nogain',nogain),'ghost'))
    +list('done','Hotovo',done,j=>line(j,gain(j.size,j.new_size),act(j.id,'discard','Odebrat ze seznamu','ghost')),tf('ušetří {0}',bytes(saved)),on('dones',t('Vyčistit seznam'),drop('done',done),'ghost'))
    +(done.length?`<p class="muted" style="margin-bottom:0">${tf('Místo ({0}) se uvolní, až se originály smažou z koše Monumentu.',bytes(saved))}</p>`:'');
  if(log)h+=`<div class="card">${log}</div>`;
  const held=document.activeElement?.dataset?.fold;
  $('#cTop').innerHTML=h;
  // nove video zase nemusi mit nahled hned, Monument ho teprve vyrabi
  $('#cTop').querySelectorAll('img[data-old]').forEach(i=>i.onerror=()=>{i.onerror=null;i.src=img(+i.dataset.old);});
  $('#cPick').onclick=()=>{location.hash='cleanup/'+CTABS.findIndex(x=>x[0]==='videos');};
  if($('#cInst'))$('#cInst').onclick=()=>cmp({action:'install'});
  $('#cTop').querySelectorAll('[data-bulk]').forEach(b=>b.onclick=()=>bulk[b.dataset.bulk]());
  $('#cTop').querySelectorAll('[data-fold]').forEach(b=>{b.onclick=()=>{CFOLD[b.dataset.fold]=b.getAttribute('aria-expanded')!=='true';compressDraw();};if(b.dataset.fold===held)b.focus({preventScroll:true});});
  $('#cTop').querySelectorAll('[data-cmp]').forEach(b=>b.onclick=()=>compressCompare(+b.dataset.cmp));
  $('#cTop').querySelectorAll('[data-act]').forEach(b=>b.onclick=()=>{
    const id=+b.dataset.id,a=b.dataset.act;
    if(a==='replace')compressReplace(ready.filter(j=>j.id===id));
    else if(a==='accept_loss')ask('Dát originál do koše?','Údaje, které se nepřenesly, na novém videu chybět zůstanou.','Do koše',()=>cmp({action:a,ids:[id]}),true);
    else{b.disabled=true;cmp({action:a,ids:[id]});}
  });
}
/* na co upozornit pred vymenou */
function cmpNotes(js){
  const count=(f,text)=>{const n=js.filter(f).length;return n?' '+(js.length>1?tf('{0} z {1}:',num(n),num(js.length))+' ':'')+t(text):'';},lacks=k=>j=>(j.losses||[]).includes(k);
  return count(j=>j.score==null&&!j.unscored,'Podobnost obrazu se nepodařilo změřit.')+count(j=>j.unscored,'Podobnost obrazu se neměřila.')+count(j=>j.score!=null&&j.score<SAFE,'Rozdíl v obraze může být vidět.')+Object.keys(CNOTE).map(k=>count(lacks(k),CNOTE[k])).join('');
}
function compressReplace(js){
  const notes=cmpNotes(js);
  ask('Nahradit originál?',tf('Nahraje se {0} a originál půjde do koše Monumentu, odkud ho jde obnovit.',unit(js.length,'videos'))+(js.length>1?' '+t('Půjde to po jednom a další začne, až bude předchozí ověřené. Když Monument jedno video nezařadí, pokračuje se dalším, při jiné chybě zbytek počká na tebe. Kde se nepřenesou alba nebo lidé, zůstanou obě verze.'):'')+notes,'Nahradit',()=>cmp({action:'replace',ids:js.map(j=>j.id)}));
}
/* obe verze pres sebe: vlevo od deliciho posuvniku original, vpravo nova */
function compressCompare(id,yes){
  const j=CMP.jobs.find(j=>j.id===id);if(!j)return;
  openDlg(`<h2>${esc(j.name)}</h2><p>${gain(j.size,j.new_size)+likeness(j)}</p><div class="cwipe"><video id="cNew" src="/api/compress_file?id=${id}" playsinline preload="auto"></video><video id="cOld" src="${img(id,'orig')}" muted playsinline preload="auto"></video><i></i><span>${t('Originál')}</span><span>${t('Nové')}</span></div>
    <input type="range" id="cCut" min="0" max="100" value="50" aria-label="Rozdělení obrazu"><div class="row" style="flex-wrap:nowrap"><button id="cPlay">Přehrát</button><input type="range" id="cSeek" min="0" max="1" step="any" value="0" aria-label="Místo ve videu"></div>
    <p id="cErr" hidden style="margin:10px 0 0"></p><div class="btns"><button data-close>Zavřít</button><button class="acc" id="cYes">Nahradit</button></div>`);
  dlg.classList.add('wide');
  const N=$('#cNew'),O=$('#cOld'),wipe=dlg.querySelector('.cwipe'),cut=()=>wipe.style.setProperty('--cut',$('#cCut').value+'%');
  const bad=()=>{if($('#cErr')){$('#cErr').hidden=false;$('#cErr').textContent=t('Prohlížeč jednu z verzí neumí přehrát. Stáhni si obě a porovnej je v přehrávači:')+' ';$('#cErr').insertAdjacentHTML('beforeend',`<a href="${img(id,'orig')}&dl=1">${t('Originál')}</a> · <a href="/api/compress_file?id=${id}" download="${esc(j.out)}">${t('Nové')}</a>`);}};
  N.onerror=O.onerror=bad;cut();$('#cCut').oninput=cut;
  N.onloadedmetadata=()=>{if($('#cSeek'))$('#cSeek').max=N.duration;if(!N.videoWidth)bad();};O.onloadedmetadata=()=>{if(!O.videoWidth)bad();};
  N.ontimeupdate=()=>{if(!$('#cSeek'))return;$('#cSeek').value=N.currentTime;if(!N.paused&&Math.abs(O.currentTime-N.currentTime)>.15)O.currentTime=N.currentTime;};
  $('#cSeek').oninput=e=>{N.currentTime=O.currentTime=+e.target.value;};
  $('#cPlay').onclick=()=>{if(N.paused){O.currentTime=N.currentTime;N.play().catch(bad);O.play().catch(bad);}else{N.pause();O.pause();O.currentTime=N.currentTime;}};
  N.onplay=N.onpause=()=>{if($('#cPlay'))$('#cPlay').textContent=t(N.paused?'Přehrát':'Pozastavit');if(N.paused)O.pause();};
  $('#cYes').onclick=()=>{dlg.close();yes?yes():compressReplace([j]);};
}
dlg.addEventListener('close',()=>{if(dlg.classList.contains('wide')){dlg.classList.remove('wide');dlg.innerHTML='';}});

async function devicePage(){
  $('#page').innerHTML='<div class="empty">Načítám údaje ze zařízení</div>';
  let d;try{d=await api('/api/device');}catch(e){return fail(e);}
  if(ROUTE.v!=='device')return;
  const s=d.settings,n=s.networkInformation||{},f=s.deviceFirmware||{},row=(a,b)=>`<div>${a}</div><div>${b}</div>`;
  let h=d.status===200?`<div class="card"><h2>Zařízení</h2><div class="kv">${row('Firmware',esc(f.version)+' (build '+esc(f.build)+')')}${row('Kabel',n.ethernetConnected?esc(n.ethernetIp):'Nepřipojeno')}${row('Wi-Fi',n.wifiConnected?esc(n.wifiIp)+' · '+esc(n.wifiSsid):'Nepřipojeno')}${row('Aplikace používá',esc(CFG.host))}</div></div>`
    :'<div class="card">Zařízení teď neodpovídá. Po zapnutí mu trvá několik minut, než naběhne.</div>';
  if(d.disks.length)h+=`<div class="card"><h2>Úložiště</h2><div class="kv">${d.disks.map(x=>row(esc(x.name||x.kind),esc([x.size,x.where,x.kind,x.state].filter(Boolean).join(' · ')))).join('')}</div></div>`;
  if(d.users.length)h+=`<div class="card"><h2>Uživatelé</h2><div class="kv">${d.users.map(u=>row(esc(u.name),items(CAT.items.filter(i=>i.u===u.id).length)+(u.me?t(' · tvůj účet'):''))).join('')}</div></div>`;
  $('#page').innerHTML=h+'<div class="card"><h2>Údržba</h2><div class="row"><button id="dFull">Stáhnout katalog znovu</button><button id="dRe">Restartovat zařízení</button></div></div>';
  $('#dFull').onclick=()=>api('/api/sync',{full:true}).then(()=>{toast('Stahuji celý katalog znovu.');poll();},fail);
  $('#dRe').onclick=()=>ask('Restartovat zařízení?','Několik minut nebude dostupné.','Restartovat',()=>api('/api/op',{op:'restart'}).then(()=>toast('Zařízení se restartuje.'),fail));
}
function explorerPage(){
  const eps=['v2/device/version','v2/settings','v2/events','v2/transactions?since=1'];
  $('#page').innerHTML=`<div class="card" style="max-width:none"><h2>Libovolný GET na zařízení</h2><form class="row" id="xF"><input id="xP" value="v2/settings" style="flex:1;min-width:200px" aria-label="Cesta"><button class="acc">Odeslat</button></form><div class="row" style="margin-top:10px">${eps.map(e=>`<button data-p="${e}">${e}</button>`).join('')}</div><pre id="xO">Odpověď se zobrazí tady.</pre></div>`;
  $('#xF').onsubmit=async e=>{e.preventDefault();$('#xO').textContent='Čekám na odpověď';try{const r=await api('/api/raw?path='+encodeURIComponent($('#xP').value.trim()));$('#xO').textContent=`HTTP ${r.status} · ${r.content_type}\n\n`+(r.json!=null?JSON.stringify(r.json,null,2):r.text||t('(prázdné)'));}catch(x){$('#xO').textContent=x.message;}};
  $('#page').querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{$('#xP').value=b.dataset.p;$('#xF').requestSubmit();});
}
async function phoneCode(url,where,warn,body={}){
  let got;try{got=await api(url,body);}catch(e){return fail(e);}
  const rows=got.rows;
  const n=rows.length+8;
  let path='';rows.forEach((r,y)=>[...r].forEach((v,x)=>{if(v==='1')path+=`M${x+4} ${y+4}h1v1h-1z`;}));
  openDlg(`<h2>Připojit telefon</h2><p>${t(where)}</p><svg viewBox="0 0 ${n} ${n}" role="img" aria-label="QR kód" shape-rendering="crispEdges" style="display:block;width:min(100%,340px);margin:0 auto;border-radius:8px"><path fill="#fff" d="M0 0h${n}v${n}H0z"/><path d="${path}"/></svg>${got.url?`<p style="margin:12px 0 0;overflow-wrap:anywhere;font-size:12px;user-select:all">${esc(got.url)}</p>`:''}<p style="margin:14px 0 0;color:var(--bad)">${t(warn)}</p><div class="btns"><button data-close>Zavřít</button></div>`);
  const timer=setTimeout(()=>dlg.close(),(got.life||120)*1000);
  dlg.addEventListener('close',()=>{clearTimeout(timer);dlg.innerHTML='';},{once:true});
}
let plTimer;
/* Vstup pro appku, viz phone_link.py */
async function phonesCard(){
  clearTimeout(plTimer);let s;try{s=await api('/api/phones');}catch(e){return;}
  const c=$('#plCard');if(!c)return;
  const day=x=>fmt(x,new Intl.DateTimeFormat(LANG,{dateStyle:'medium'}));
  c.innerHTML=`<h2>${t('Studio v telefonu')}</h2><p class="muted" style="margin:0 0 12px">${t('Appka se může ptát Studia na hledání podle obsahu, nechat si tu opravit fotku, jejíž kopii pak Studio uloží do Monumentu, složit sestřih, který zůstane v tomto počítači a jde stáhnout do telefonu, zmenšit velká videa a předat videa nad 50 MB, a když to v appce zapneš, všechny fotky a videa, která Studio předá Monumentu. Originál zmenšeného videa jde do koše, až když výměnu u toho videa v telefonu potvrdíš. Společné mají i názvy a hlavní fotky výletů a značky „na fotce je i…“, které může appka měnit. Bere si odsud i svou novou verzi. Studio odpovídá spárovaným telefonům v domácí síti, spojení je šifrované a na nic jiného se telefon nedostane. Funguje, jen když je Studio spuštěné.')}</p>`+
    (s.error?`<p style="color:var(--bad)">${esc(t(s.error))}</p>`:'')+
    `<div class="row"><button data-pl="switch" class="${s.on?'':'acc'}">${t(s.on?'Vypnout':'Povolit telefonu přístup')}</button>${s.on?`<button data-pl="code" class="acc">${t('Připojit telefon ke Studiu')}</button><button data-pl="edits">${t('Připojit jen pro úpravy fotek')}</button>`:''}</div>`+
    (s.on?`<p class="muted" style="margin:8px 0 0">${t('Telefon jen pro úpravy může přes Studio upravovat svoje vlastní fotky a stahovat novou verzi appky. K fotkám v Monumentu se nedostane. Hodí se třeba pro děti.')}</p>`:'')+
    (s.app?`<p class="muted" style="margin:12px 0 0">${esc(tf('Nejnovější appka na tomhle počítači: {0}. Spárovaný telefon si ji odsud může stáhnout.',s.app))}</p>`:'')+
    (s.phones.length?`<div class="kv" style="margin-top:14px">${s.phones.map(p=>`<div>${esc(p.name)}</div><div>${esc(p.seen?tf('naposledy {0}',day(p.seen)):tf('připojený {0}',day(p.added)))}${p.edits?' · '+t('jen úpravy fotek'):''} <button data-limit="${esc(p.id)}" data-on="${p.edits?'':1}">${t(p.edits?'Dát plný přístup':'Omezit na úpravy')}</button> <button data-drop="${esc(p.id)}">${t('Odpojit')}</button></div>`).join('')}</div>`:'');
  const act=b=>api('/api/phones',b).then(phonesCard,e=>{fail(e);phonesCard();});
  c.querySelector('[data-pl=switch]').onclick=()=>{
    if(s.on)return act({do:'switch',on:false});
    ask('Povolit telefonu přístup?','Studio začne odpovídat spárovaným telefonům v domácí síti. Windows se nejspíš zeptá na povolení, stačí soukromé sítě.','Povolit',()=>act({do:'switch',on:true}));
  };
  const code=c.querySelector('[data-pl=code]'),edits=c.querySelector('[data-pl=edits]');
  const pair=only=>phoneCode('/api/phones_code','V appce otevři Záloha (bez Monumentu Více), Připojit Studio, klepni na Naskenovat kód a namiř na obrazovku.','Kód platí jen pro jeden telefon a za 2 minuty zmizí.',{edits:only});
  if(code)code.onclick=()=>pair(false);
  if(edits)edits.onclick=()=>pair(true);
  c.querySelectorAll('[data-limit]').forEach(b=>b.onclick=()=>b.dataset.on?act({do:'limit',id:b.dataset.limit,on:true}):
    ask('Dát telefonu plný přístup?','Přes Studio pak může hledat v tvých fotkách, stahovat sestřihy a po potvrzení v telefonu i vyměnit video za menší.','Dát plný přístup',()=>act({do:'limit',id:b.dataset.limit,on:false})));
  c.querySelectorAll('[data-drop]').forEach(b=>b.onclick=()=>ask('Odpojit telefon?','Pro další použití ho bude potřeba znovu připojit kódem.','Odpojit',()=>act({do:'drop',id:b.dataset.drop})));
  plTimer=setTimeout(phonesCard,5000);
}
let waTimer,waHost='';
/* Studio v prohlizeci jineho zarizeni, viz web_access.py */
async function webCard(){
  clearTimeout(waTimer);let s;try{s=await api('/api/web');}catch(e){return;}
  const c=$('#waCard');if(!c)return;
  if(c.contains(document.activeElement)&&document.activeElement.tagName==='SELECT'){waTimer=setTimeout(webCard,5000);return;}
  const day=x=>fmt(x,new Intl.DateTimeFormat(LANG,{dateStyle:'medium'}));
  if(!s.hosts.includes(waHost))waHost=s.hosts[0]||'';
  c.innerHTML=`<h2>${t('Studio v prohlížeči mobilu')}</h2><p class="muted" style="margin:0 0 12px">${t('Tuhle stránku pak otevřeš i v mobilu nebo na jiném počítači, doma nebo přes VPN. Každé zařízení se jednou přihlásí kódem z téhle obrazovky a může skoro všechno co ty tady, i mazat fotky. Klíče a přihlašování dalších zařízení zůstávají jen na tomto počítači. Port na routeru do internetu neotevírej.')}</p>`+
    (s.error?`<p style="color:var(--bad)">${esc(t(s.error))}</p>`:'')+
    (s.on&&waHost?`<p>${t('Adresa')}: <b style="user-select:all">https://${esc(waHost)}:${s.port}</b></p>`:'')+
    `<div class="row"><button data-wa="switch" class="${s.on?'':'acc'}">${t(s.on?'Vypnout':'Povolit přístup z jiných zařízení')}</button>${s.on?`<button data-wa="code" class="acc">${t('Přihlásit zařízení')}</button>`:''}${s.on&&s.hosts.length>1?`<select aria-label="${t('Adresa')}">${s.hosts.map(h=>`<option${h===waHost?' selected':''}>${esc(h)}</option>`).join('')}</select>`:''}</div>`+
    (s.phones.length?`<div class="kv" style="margin-top:14px">${s.phones.map(p=>`<div>${esc(p.name)}</div><div>${esc(p.seen?tf('naposledy {0}',day(p.seen)):tf('přihlášené {0}',day(p.added)))} <button data-drop="${esc(p.id)}">${t('Odhlásit')}</button></div>`).join('')}</div>`:'');
  const act=b=>api('/api/web',b).then(webCard,e=>{fail(e);webCard();});
  c.querySelector('[data-wa=switch]').onclick=()=>{
    if(s.on)return act({do:'switch',on:false});
    ask('Povolit přístup z jiných zařízení?','Studio začne odpovídat i mimo tenhle počítač, ale jen přihlášeným zařízením z domácí sítě a VPN. Windows se může zeptat na povolení, stačí soukromé sítě.','Povolit',()=>act({do:'switch',on:true}));
  };
  const code=c.querySelector('[data-wa=code]'),pick=c.querySelector('select');
  if(code)code.onclick=()=>phoneCode('/api/web_code','Naskenuj kód fotoaparátem mobilu a otevři odkaz. Prohlížeč napřed varuje, že certifikát nezná: Studio si ho vyrobilo samo. Zvol Rozšířená nastavení a Pokračovat.','Kód platí jen jednou a za 5 minut zmizí. Kdo ho naskenuje, dostane se do Studia.',{host:waHost});
  if(pick)pick.onchange=()=>{waHost=pick.value;pick.blur();webCard();};
  c.querySelectorAll('[data-drop]').forEach(b=>b.onclick=()=>ask('Odhlásit zařízení?','Pro další použití ho bude potřeba znovu přihlásit kódem.','Odhlásit',()=>act({do:'drop',id:b.dataset.drop})));
  waTimer=setTimeout(webCard,5000);
}
function logCard(){
  $('#page').insertAdjacentHTML('beforeend','<div class="card"><h2>Záznam chyb</h2><p class="muted">Studio si zapisuje chyby, pomalé odpovědi a zaseknutí. Zůstává to jen v tomhle počítači ve složce logs. Když se něco pokazí, stáhni záznam a pošli ho. Klíč k zařízení ani jména lidí v něm nejsou, názvy souborů tam ale být můžou.</p><button id="cLog">Stáhnout záznam</button></div>');
  $('#cLog').onclick=()=>{location.href='/api/log';};
}
function settingsPage(){
  if(REMOTE){
    $('#page').innerHTML=`<div class="card"><h2>${t('Studio z jiného zařízení')}</h2><p class="muted" style="margin:0">${t('Připojení k Monumentu, síťová složka a přihlášená zařízení se nastavují jen přímo na počítači se Studiem.')}</p></div><div class="card" id="upCard"></div>`;window.updateCard?.();
    return logCard();
  }
  const f=(id,l,v,ph,t)=>`<label for="${id}">${l}</label><input id="${id}" type="${t||'text'}" value="${esc(v)}" placeholder="${ph||''}" autocomplete="off">`;
  const keep=CFG.configured?'Uloženo, vyplň jen při změně':'';
  $('#page').innerHTML=`<form class="card"><h2>Připojení k zařízení</h2><div class="kv">${f('cHost','IP adresa',CFG.host)}${f('cPort','Port',CFG.port)}${f('cSer','Sériové číslo',CFG.serial)}${f('cClid','clid','',keep)}${f('cAuth','Authorization','',keep,'password')}</div><div class="row" style="margin-top:12px"><button type="button" id="cScan">Najít v síti</button><span id="cScanMsg" class="muted"></span></div><div id="cScanRes" class="row" style="margin-top:8px"></div><div class="row" style="margin-top:16px"><button class="acc">Uložit a vyzkoušet</button></div><p class="muted" style="margin:14px 0 0">Authorization je klíč k zařízení. Zůstává jen v souboru config.json na tomto počítači.</p></form>`;
  if(CFG.configured){
    $('#page').insertAdjacentHTML('beforeend','<div class="card"><h2>Připojit telefon</h2><p class="muted">Android appka naskenuje kód z téhle obrazovky a nemusíš nic opisovat.</p><button id="cPhone">Zobrazit kód</button></div>');
    $('#cPhone').onclick=()=>phoneCode('/api/phone_code','V appce klepni na Naskenovat kód a namiř na obrazovku.','V kódu je klíč ke všem tvým fotkám. Nefoť ho a neposílej. Za 2 minuty zmizí.');
  }
  $('#page').insertAdjacentHTML('beforeend','<div class="card" id="plCard"></div>');phonesCard();     // upravy fotek z telefonu Monument nepotrebuji
  $('#page').insertAdjacentHTML('beforeend','<div class="card" id="waCard"></div>');webCard();
  $('#page').insertAdjacentHTML('beforeend','<div class="card" id="upCard"></div>');window.updateCard?.();
  logCard();
  $('#cScan').onclick=async()=>{
    const b=$('#cScan'),m=$('#cScanMsg'),r=$('#cScanRes');b.disabled=true;r.innerHTML='';
    m.textContent=tf('Hledám na portu {0}…',(+$('#cPort').value||8201));
    try{
      const s=await api('/api/scan?port='+(+$('#cPort').value||8201));
      if(!s.nets.length){m.textContent=t('Tento počítač není v žádné místní síti, zadej IP ručně.');}
      else if(!s.found.length){m.textContent=tf('Nic jsem nenašel v sítích {0}. Zkontroluj, že je Monument zapnutý a na stejné síti, nebo zadej IP ručně.',s.nets.join(', '));}
      else{
        m.textContent=s.found.length===1?tf('Našel jsem zařízení v {0}. Klikni na adresu:',s.nets.join(', ')):tf('Našel jsem zařízení: {0} v {1}. Klikni na adresu:',s.found.length,s.nets.join(', '));
        r.innerHTML=s.found.map(d=>`<button type="button" class="acc" data-h="${esc(d.host)}" data-p="${d.port}">${esc(d.host)}${d.version?tf(' · firmware {0}',esc(d.version)):''}</button>`).join('');
        r.querySelectorAll('[data-h]').forEach(x=>x.onclick=()=>{$('#cHost').value=x.dataset.h;$('#cPort').value=x.dataset.p;m.textContent=tf('Nastaveno {0}. Doplň clid a Authorization a ulož.',x.dataset.h);r.innerHTML='';});
      }
    }catch(x){m.textContent=tf('Hledání selhalo: {0}',t(x.message));}
    b.disabled=false;
  };
  $('#page form').onsubmit=async e=>{e.preventDefault();try{
    await api('/api/config',{host:$('#cHost').value.trim(),port:+$('#cPort').value,serial:$('#cSer').value.trim(),clid:$('#cClid').value.trim(),auth:$('#cAuth').value.trim()});
    CFG=await api('/api/config');const p=await api('/api/ping');
    p.status===200?toast('Uloženo, zařízení odpovídá.'):toast('Uloženo, ale zařízení na této adrese neodpovídá.',{err:true});
    if(CFG.configured){await api('/api/sync',{});poll();}settingsPage();
  }catch(x){fail(x);}};
}

/* ---- prepinac uzivatele ---- */
/* U druheho uzivatele hromadny vyber vynecha, co uz mam; kdyz mam vsechno, vybere vsechno. */
const notMine=l=>{const n=foreignView()&&ROUTE.v!=='trash'?l.filter(i=>!i.have):l;return n.length?n:l;};
const hidingMine=()=>PREF.newOnly&&foreignView()&&!['trash','cleanup','deletedalbum'].includes(ROUTE.v);
function haveAction(){
  const n=foreignView()?CAT.items.filter(i=>i.have&&shown(i)).length:0;if(!n)return;
  const b=button(PREF.newOnly?tf('Zobrazit i zkopírované ({0})',num(n)):tf('Skrýt zkopírované ({0})',num(n)),()=>{PREF.newOnly=!PREF.newOnly;savePref();clearSel();$('#photos').scrollTop=0;render();});
  b.setAttribute('aria-pressed',!!PREF.newOnly);$('#actions').prepend(b);
}
const foreignView=()=>PREF.user&&CAT.me!=null&&+PREF.user!==CAT.me;
function userSwitch(){
  const us=CAT.users.filter(u=>u.has).sort((a,b)=>b.me-a.me),s=$('#user');
  if(us.length<2||!us.some(u=>u.id===+PREF.user))PREF.user='';
  s.hidden=us.length<2;s.classList.toggle('on',!!PREF.user);
  const narrow=matchMedia('(max-width:760px)').matches;      // do uzkeho menu se vejde jen jmeno
  s.innerHTML=`<option value="">${t(narrow?'Všichni':'Všichni uživatelé')}</option>`+us.map(u=>`<option value="${u.id}">${esc(u.name||tf('Uživatel {0}',u.id))}${u.me&&!narrow?' '+t('(ty)'):''}</option>`).join('');
  s.value=PREF.user;
  const its=CAT.items.filter(shown),n=(id,x)=>{$(id).textContent=num(x);};
  n('#nLib',its.length);n('#nMap',its.filter(i=>i.la!=null).length);n('#nFav',its.filter(i=>i.fav).length);
  n('#nAlb',CAT.albums.filter(albumShown).length);n('#nPpl',CAT.people.filter(p=>scoped(p.ids).length).length);setCount('trash',foreignView()?0:CAT.trash);
}
$('#user').onchange=e=>{
  PREF.user=e.target.value;savePref();
  if(F.user)F.user='';
  TRIPS=null;PICKP=null;clearSel();userSwitch();
  if(isPhotos()||['albums','smart','people','trips'].includes(ROUTE.v)){render();$('#photos').scrollTop=0;$('#page').scrollTop=0;}
};

/* ---- synchronizace ---- */
async function refresh(){
  const [c,t]=await Promise.all([api('/api/catalog'),api('/api/trash')]);
  if(!c.ready)return;
  const first=!CAT;CAT=c;REV=c.rev;TRASH=t.items;BYID=new Map(c.items.map(i=>[i.id,i]));VER=new Map(c.items.concat(t.items).filter(i=>i.r).map(i=>[i.id,i.r]));
  userSwitch();
  TRIPS=null;OF=new Map();c.people.forEach(p=>p.ids.forEach(i=>OF.has(i)?OF.get(i).push(p.id):OF.set(i,[p.id])));
  INALB=new Set(c.albums.flatMap(a=>a.ids));
  if(HITS&&$('#q').value.trim()&&!window.findAgain?.())try{HITS=new Set((await api('/api/search?q='+encodeURIComponent($('#q').value.trim()))).ids);}catch(e){}
  SEL.forEach(i=>{if(!BYID.has(i)&&!TRASH.some(t=>t.id===i))SEL.delete(i);});
  if(first||isPhotos()||['albums','smart','deletedalbums','people','trips'].includes(ROUTE.v)){const sc=$('#photos').scrollTop,pg=$('#page').scrollTop;render();$('#photos').scrollTop=sc;$('#page').scrollTop=pg;selChanged();}
  cvSync();window.apSeen?.();window.agesSeen?.();
  if(!$('#viewer').hidden){ // zustat na stejne fotce, i kdyz se seznam posunul
    const n=LIST.findIndex(i=>i.id===VID);
    if(n>=0&&!LIST[n].v&&!SHOW&&VSHOWN!==VER.get(VID)){VP=n;show();} // obrazek se na zarizeni zmenil
    else if(n>=0){VP=n;$('#vPos').textContent=num(n+1)+' / '+num(LIST.length);favBtn(LIST[n]);if(PREF.info)info(VID);}
    else{VP=Math.min(VP,LIST.length-1);if(!SHOW)show();}
  }
}
let pollT,DOWN=false;
/* Po aktualizaci Studia je otevrena stranka od starsi verze. Sama se nacte, jen kdyz tim nikdo o nic neprijde. */
const BUILD='/*@build*/';let STALE=false,TOUCHED=false;
for(const e of ['pointerdown','keydown'])addEventListener(e,()=>{TOUCHED=true;},true);
function freshen(){if(TOUCHED||BUSY||SEL.size||dlg.open||CV||window.apOpen?.()||!$('#viewer').hidden)return false;location.reload();return true;}
/* Cast stranky se nenacetla, treba kdyz se Studio zrovna spoustelo. Opakuje se nejvys jednou za pul minuty. */
function mend(){
  try{if(Date.now()-(+sessionStorage.getItem('mended')||0)<30000)return false;sessionStorage.setItem('mended',Date.now());}catch(e){return false;}
  return freshen();
}
async function poll(){
  clearTimeout(pollT);let wait=5000;
  try{
    const s=await api('/api/status'),n=$('#note');
    if(s.build!==BUILD)STALE=true;
    window.updateSeen?.(s.update);window.nightSeen?.(s.night);window.guardSeen?.(s.guard);window.workSeen?.(s);
    if(s.guard&&s.guard.state!=='ok')s.error=null;
    if(STALE&&freshen()||window.LOST&&mend())return;
    if(DOWN){DOWN=false;if(!$('#page').hidden&&!$('#page').innerText.trim())render();}
    const pct=s.target?Math.floor(100*s.tid/s.target):0;
    $('#syncBtn').disabled=s.running;$('#syncBtn').textContent=s.running?'Synchronizuji':'Synchronizovat';
    n.hidden=!(s.error||(s.running&&s.full));n.classList.toggle('err',!!s.error);
    n.textContent=s.error?tf('Synchronizace se nepovedla, později to zkusím znovu. {0}',s.error):tf('Stahuji celý katalog: {0} %.',pct)+(CAT?t(' Do té doby vidíš starší stav a alba nejde měnit.'):'');
    if(STALE){n.hidden=false;n.className='note';n.textContent=t('Studio je aktualizované, tahle stránka je ze starší verze.')+' ';n.append(button(t('Načíst znovu'),()=>location.reload()));}
    if(!document.hidden&&s.work?.some(j=>j.run))wait=2500;
    if(s.running)wait=1200;
    if(s.rev!==REV&&s.rev>0&&!BUSY)await refresh();
  }catch(e){DOWN=true;window.workSeen?.(null);const n=$('#note');n.hidden=false;n.className='note err';n.textContent=e.message;}
  pollT=setTimeout(poll,wait);
}
$('#syncBtn').onclick=()=>api('/api/sync',{}).then(poll,fail);
async function ping(){
  let ok=false;
  try{const p=await api('/api/ping');ok=p.status===200;$('#dot').classList.toggle('on',ok);$('#conn').textContent=tf(ok?'Připojeno · {0}':'Nedostupné · {0}',CFG.host);}
  catch(e){$('#dot').classList.remove('on');$('#conn').textContent='Studio neběží';}
  setTimeout(ping,ok?15000:60000);
}
/* ---- prepinac jazyka + prekladac DOM (v anglickem rezimu) ---- */
$('#langBtn').textContent=LANG==='cs'?'EN':'CZ';
$('#langBtn').title=LANG==='cs'?'Switch to English':'Přepnout do češtiny';
$('#langBtn').onclick=()=>{try{localStorage.setItem('lang',LANG==='cs'?'en':'cs');}catch(e){}location.reload();};
const I18N_ATTR=['placeholder','title','aria-label'];
const I18N_SKIP={SCRIPT:1,STYLE:1,CANVAS:1,TEXTAREA:1};
function i18nNode(node){
  if(node.nodeType===3){const v=node.nodeValue,k=v.trim();if(k&&EN[k])node.nodeValue=v.replace(k,EN[k]);return;}
  if(node.nodeType!==1)return;
  for(const a of I18N_ATTR)if(node.hasAttribute(a)){const v=node.getAttribute(a),k=v.trim();if(k&&EN[k])node.setAttribute(a,v.replace(k,EN[k]));}
  if(I18N_SKIP[node.tagName])return;
  for(let c=node.firstChild;c;c=c.nextSibling)i18nNode(c);
}
if(LANG==='en'){
  // Translate in one batched pass per frame, with a busy guard so our own
  // edits never re-trigger the observer (that feedback + per-mutation
  // recursion is what froze the UI).
  let i18nBusy=false;
  const i18nRun=ns=>{if(i18nBusy)return;i18nBusy=true;try{ns.forEach(i18nNode);}finally{i18nBusy=false;}};
  i18nRun([document.body]);
  let pend=null,sched=0;
  const flush=()=>{sched=0;const ns=pend;pend=null;if(ns)i18nRun([...ns]);};
  new MutationObserver(ms=>{
    if(i18nBusy)return;
    for(const m of ms){
      if(m.type==='characterData'){const k=(m.target.nodeValue||'').trim();if(k&&EN[k])(pend||(pend=new Set())).add(m.target);}
      else for(const n of m.addedNodes)(pend||(pend=new Set())).add(n);
    }
    if(pend&&!sched)sched=requestAnimationFrame(flush);
  }).observe(document.body,{childList:true,subtree:true,characterData:true});
}
(async()=>{
  for(const id of ['fSort','fType','fGroup','fSize'])$('#'+id).value=PREF[id];
  try{CFG=await api('/api/config');}catch(e){fail(e);}
  route();ping();poll();
  filmWatch();
  api('/api/export_running').then(r=>r.job&&exportWatch(r.job),()=>{});
  if(!CMP)api('/api/compress').then(r=>{if(!CMP){cmpSet(r);compressDraw();compressPoll();}},()=>{});
})();
</script>
<script src="/ai.js" onerror="LOST=true"></script>
<script src="/repair.js" onerror="LOST=true"></script>
<script src="/edit.js" onerror="LOST=true"></script>
<script src="/dates.js" onerror="LOST=true"></script>
<script src="/series.js" onerror="LOST=true"></script>
<script src="/finder.js" onerror="LOST=true"></script>
<script src="/copies.js" onerror="LOST=true"></script>
<script src="/turns.js" onerror="LOST=true"></script>
<script src="/file_fix.js" onerror="LOST=true"></script>
<script src="/updates.js" onerror="LOST=true"></script>
<script src="/night.js" onerror="LOST=true"></script>
<script src="/guard.js" onerror="LOST=true"></script>
<script src="/work.js" onerror="LOST=true"></script>
<script src="/approve.js" onerror="LOST=true"></script>
<script src="/share.js" onerror="LOST=true"></script>
<script src="/fresh.js" onerror="LOST=true"></script>
<script src="/compress_checks.js" onerror="LOST=true"></script>
<script src="/motion.js" onerror="LOST=true"></script>
<script src="/kinds.js" onerror="LOST=true"></script>
<script src="/who.js" onerror="LOST=true"></script>
<script src="/ages.js" onerror="LOST=true"></script>
<script src="/find.js" onerror="LOST=true"></script>
<script src="/thumbs.js" onerror="LOST=true"></script>
<script src="/best.js" onerror="LOST=true"></script>
<script src="/smart.js" onerror="LOST=true"></script>
<script src="/backup_check.js" onerror="LOST=true"></script>
</body>
</html>"""


INDEX_HTML = INDEX_HTML.replace("/*@film*/", FILM_PAGE + COLLAGE_PAGE + COMPARE_PAGE + TRASH_PAGE)


def _build():
    """Otisk kodu Studia: podle nej otevrena stranka pozna, ze je od starsi verze."""
    h = hashlib.sha1()
    for name in sorted(n for n in os.listdir(APP_DIR) if n.endswith((".py", ".js"))):
        with open(os.path.join(APP_DIR, name), "rb") as f:
            h.update(name.encode() + f.read())
    return h.hexdigest()[:12]


BUILD = _build()
INDEX_HTML = INDEX_HTML.replace("/*@build*/", BUILD)


SYNC_EVERY, SYNC_SLOWEST = 60, 600     # vterin mezi synchronizacemi: bezne a pri vypadku nejvys


def auto_sync():
    """Prubezne dotahuje zmeny (nove fotky z telefonu apod.). Kdyz zarizeni neodpovida, zkousi to cim dal rideji."""
    wait = SYNC_EVERY
    while True:
        if WATCH.holds():       # hlidac se pta sam; jak zarizeni pusti, zmeny se dotahnou hned
            wait = SYNC_EVERY
            time.sleep(5)
            continue
        if CONFIG["clid"] and CONFIG["auth"] and not SYNC_LOCK.locked():
            try:
                sync(patient=False)
                wait = SYNC_EVERY
            except Exception as e:
                print("Sync:", e)
                wait = min(wait * 2, SYNC_SLOWEST)
        time.sleep(wait)


class Server(ThreadingHTTPServer):
    daemon_threads = True
    # na Windows by SO_REUSEADDR dovolil spustit dve instance na stejnem portu
    allow_reuse_address = os.name != "nt"

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], ConnectionError):      # prohlizec odesel jinam, to neni chyba
            super().handle_error(request, client_address)


def bind(tries):
    """Po restartu muze port chvili drzet jeste predchozi proces."""
    for n in range(tries):
        try:
            return Server(("127.0.0.1", UI_PORT), Handler)
        except OSError:
            if n == tries - 1:
                raise
            time.sleep(0.5)


def main():
    """Vrati navratovy kod: 0, kdyz Studio ukoncil clovek."""
    os.makedirs(THUMB_DIR, exist_ok=True)
    load_config()
    url, restarted = "http://127.0.0.1:{}".format(UI_PORT), bool(os.environ.get(studio_launcher.AFTER))
    try:
        srv = bind(20 if restarted else 1)
    except OSError as e:
        print("Port {} is busy - Monument Studio is probably already running. Close its window and start it again.\n({})"
              .format(UI_PORT, e))
        return 1
    studio_log.start(lambda: [CONFIG[k] for k in ("auth", "clid", "serial", "host")] +
                     [(CONFIG.get("share") or {}).get(k) or "" for k in ("path", "user", "secret")],
                     "Monument Studio {}, Python {}, {}".format(BUILD, sys.version.split()[0], platform.platform()))
    print("=" * 60)
    print(" Monument Studio")
    print(" Device: {}:{}".format(CONFIG["host"], CONFIG["port"]))
    print(" Open in your browser:  " + url)
    print("=" * 60)
    load_catalog()
    load_looks()
    web = web_access.access(sys.modules[__name__])
    web.start(20 if restarted else 1)
    if restarted and (studio_launcher.load().get("want") or {}).get("web") and not web.answers():
        print("Access from other devices does not answer in this version.")
        return 1            # spoustec vrati predchozi verzi; pri dalsim startu uz want neni a Studio nabehne i tak
    ai_search.start(url, CACHE_DIR, ai_items, HEALTH)
    WATCH.start()
    threading.Thread(target=auto_sync, daemon=True).start()
    threading.Thread(target=auto_backup, daemon=True).start()
    get_compress().start()
    threading.Thread(target=QUICK.recover, args=(lambda: CAT is not None and not NEEDS_FULL and may_start(False),), daemon=True).start()
    copy_to_me.copier(sys.modules[__name__]).start()
    photo_turns.start(sys.modules[__name__])
    file_fix.fixer(sys.modules[__name__]).start()
    phone_link.link(sys.modules[__name__]).start(20 if restarted else 1)
    updates.start(sys.modules[__name__])
    night.start(sys.modules[__name__])
    motion_store.store(sys.modules[__name__]).start()
    thumb_fill.fill(sys.modules[__name__]).start()
    backup_check.checker(sys.modules[__name__]).start()
    if not restarted:       # stranka uz otevrena je a sama se nacte znovu
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
