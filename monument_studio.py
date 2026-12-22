#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Monument Studio - desktopovy klient pro Monument (Monument Labs) po smrti cloudu.
Komunikuje PRIMO s API zarizeni (https://<ip>:8201/v2/...), bez cloudu.

Jen standardni knihovna Pythonu 3.8+. Nic se neinstaluje.
Spusteni:   python monument_studio.py     (pak se otevre prohlizec)

!!! TENTO SOUBOR OBSAHUJE TVUJ KLIC K ZARIZENI (CONFIG nize) - NESDILEJ HO. !!!
Pri sdileni smaz hodnoty v CONFIG, at si je kazdy doplni svoje.
"""

import json, os, ssl, sys, time, gzip, threading, webbrowser, urllib.parse, urllib.request, urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# ======================= CONFIG (tvoje hodnoty) =======================
CONFIG = {
    # Doplnte svoje hodnoty (nebo pouzijte config.json / zalozku Nastaveni v UI).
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
os.makedirs(THUMB_DIR, exist_ok=True)

# config.json (vedle skriptu) ma prednost, aby sel skript sdilet bez klice
if os.path.exists(CONFIG_FILE):
    try:
        CONFIG.update(json.load(open(CONFIG_FILE, encoding="utf-8")))
    except Exception as e:
        print("config.json se nepodarilo nacist:", e)

SSL_CTX = ssl.create_default_context()
SSL_CTX.check_hostname = False
SSL_CTX.verify_mode = ssl.CERT_NONE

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
    path = path.lstrip("/")
    if not path.startswith("v2/"):
        path = "v2/" + path
    return "https://{}:{}/{}".format(CONFIG["host"], CONFIG["port"], path)

def dev_request(path, method="GET", body=None, extra_headers=None, timeout=30):
    """Vrati (status, headers_dict, bytes). Nevyhazuje vyjimku na HTTP chybu."""
    url = path if path.startswith("http") else dev_url(path)
    h = dev_headers()
    if extra_headers:
        h.update(extra_headers)
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        h["Content-Type"] = "application/json; charset=UTF-8"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            raw = r.read()
            hdrs = {k.lower(): v for k, v in r.headers.items()}
            if hdrs.get("content-encoding", "").lower() == "gzip":
                try: raw = gzip.decompress(raw)
                except Exception: pass
            return r.status, hdrs, raw
    except urllib.error.HTTPError as e:
        raw = e.read()
        hdrs = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
        if hdrs.get("content-encoding", "").lower() == "gzip":
            try: raw = gzip.decompress(raw)
            except Exception: pass
        return e.code, hdrs, raw
    except Exception as e:
        return 0, {}, json.dumps({"_client_error": str(e)}).encode()

def dev_json(path, method="GET", body=None):
    st, hd, raw = dev_request(path, method, body)
    try:
        return st, json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return st, {"_raw": raw.decode("utf-8", "replace")[:2000]}

# ======================= katalog (transactions -> stav DB) =======================
CATALOG_LOCK = threading.Lock()
SYNC_STATE = {"running": False, "since": 0, "count": 0, "done": False, "error": None, "started": 0}

def _get_rows(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("transactions", "rows", "data", "items"):
            if isinstance(data.get(k), list):
                return data[k]
        return [data]
    return []

def build_catalog(progress=None):
    """Projde vsechny transakce a slozi aktualni stav tabulek."""
    tables = {}  # table_lower -> {id: row}
    since = 0
    total = 0
    empty = 0
    guard = 0
    while guard < 2000:
        guard += 1
        st, data = dev_json("v2/transactions?since={}".format(since))
        if st != 200:
            if since == 0:
                raise RuntimeError("transactions HTTP {} : {}".format(st, str(data)[:200]))
            break
        txs = _get_rows(data)
        if not txs:
            empty += 1
            if empty >= 2:
                break
            since += 1000
            continue
        empty = 0
        maxt = since
        for tx in txs:
            if not isinstance(tx, dict):
                continue
            tid = tx.get("tid", tx.get("id", 0)) or 0
            if isinstance(tid, int):
                maxt = max(maxt, tid)
            tbl = (tx.get("table") or tx.get("t") or "").lower()
            rows = tx.get("rows", tx.get("row"))
            if rows is None:
                continue
            if isinstance(rows, dict):
                rows = [rows]
            d = tables.setdefault(tbl, {})
            for row in rows:
                if not isinstance(row, dict):
                    continue
                rid = row.get("id")
                if rid is None:
                    rid = "{}_{}".format(tbl, total)
                cur = d.get(rid, {})
                cur.update(row)
                d[rid] = cur
                total += 1
        if maxt <= since:
            since += 1000
        else:
            since = maxt
        SYNC_STATE["since"] = since
        SYNC_STATE["count"] = total
        if progress:
            progress(since, total)
    cat = {"built": int(time.time()), "tables": {t: list(v.values()) for t, v in tables.items()}}
    with CATALOG_LOCK:
        json.dump(cat, open(CATALOG_FILE, "w", encoding="utf-8"))
    return cat

def load_catalog():
    if os.path.exists(CATALOG_FILE):
        try:
            return json.load(open(CATALOG_FILE, encoding="utf-8"))
        except Exception:
            return None
    return None

def _sync_worker():
    SYNC_STATE.update({"running": True, "done": False, "error": None, "started": int(time.time())})
    try:
        build_catalog(progress=lambda s, t: SYNC_STATE.update({"since": s, "count": t}))
        SYNC_STATE["done"] = True
    except Exception as e:
        SYNC_STATE["error"] = str(e)
    finally:
        SYNC_STATE["running"] = False

# ------- odvozeni prehledne knihovny z katalogu -------
DATE_KEYS = ["taken_at", "date_taken", "capture_date", "created_at", "created",
             "datetime", "timestamp", "date", "mtime", "time", "modified"]
NAME_KEYS = ["name", "filename", "file_name", "title", "original_name"]

def _norm_ts(v):
    if v is None: return 0
    if isinstance(v, (int, float)):
        return float(v) / (1000.0 if v > 1e12 else 1.0)
    if isinstance(v, str):
        s = v.strip()
        for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S"):
            try: return time.mktime(time.strptime(s[:19], fmt))
            except Exception: pass
        try: return float(s)
        except Exception: return 0
    return 0

def _detect(row, keys):
    for k in keys:
        if k in row and row[k] not in (None, "", 0):
            return row[k]
    return None

def summarize_catalog(cat):
    tables = cat.get("tables", {})
    content = tables.get("content", [])
    # mapy vztahu
    album_name = {a.get("id"): (_detect(a, NAME_KEYS) or "Album {}".format(a.get("id"))) for a in tables.get("album", [])}
    person_name = {p.get("id"): (_detect(p, NAME_KEYS) or "?") for p in tables.get("person", [])}
    fav_ids = set()
    for f in tables.get("fave", []) + tables.get("fav", []):
        cid = f.get("content_id", f.get("contentId", f.get("content")))
        if cid is not None: fav_ids.add(cid)
    album_contents = {}
    for ac in tables.get("albumcontent", []):
        aid = ac.get("album_id", ac.get("albumId"))
        cid = ac.get("content_id", ac.get("contentId"))
        if aid is not None and cid is not None:
            album_contents.setdefault(aid, []).append(cid)
    items = []
    for c in content:
        cid = c.get("id")
        if cid is None: continue
        if c.get("visible") is False or c.get("deleted") is True or c.get("in_trash") is True:
            continue
        ts = _norm_ts(_detect(c, DATE_KEYS))
        nm = _detect(c, NAME_KEYS)
        items.append({
            "id": cid,
            "u": c.get("user_id", c.get("userId")),
            "t": c.get("type"),
            "ts": ts,
            "n": nm,
            "w": c.get("width", c.get("w")),
            "h": c.get("height", c.get("h")),
            "fav": cid in fav_ids,
            "dur": c.get("duration") or c.get("video_duration"),
        })
    items.sort(key=lambda x: x["ts"] or 0, reverse=True)
    stats = {t: len(v) for t, v in tables.items()}
    return {
        "built": cat.get("built"),
        "items": items,
        "albums": [{"id": a.get("id"), "name": album_name.get(a.get("id")), "ids": album_contents.get(a.get("id"), [])}
                   for a in tables.get("album", [])],
        "people": [{"id": p.get("id"), "name": person_name.get(p.get("id"))} for p in tables.get("person", [])],
        "users": [{"id": u.get("id"), "name": _detect(u, NAME_KEYS)} for u in tables.get("user", [])],
        "stats": stats,
    }

# ------- cache nahledu -------
def thumb_path(cid, size):
    return os.path.join(THUMB_DIR, "{}_{}.jpg".format(cid, size))

def fetch_image(cid, size="tn"):
    """Vrati (content_type, bytes) nebo (None, None). Thumbnaily cachuje na disk."""
    cache = thumb_path(cid, size)
    if size in ("tn", "sm") and os.path.exists(cache) and os.path.getsize(cache) > 0:
        return "image/jpeg", open(cache, "rb").read()
    tries = [
        "v2/content/{}?size={}&format=jpeg".format(cid, size),
    ]
    if size in ("original", "orig", "full"):
        tries = [
            "v2/content/{}?size=original&format=jpeg".format(cid),
            "v2/content/{}/original".format(cid),
            "v2/content/{}/download".format(cid),
            "v2/content/{}?size=xl&format=jpeg".format(cid),
            "v2/content/{}?size=lg&format=jpeg".format(cid),
        ]
    for url in tries:
        st, hd, raw = dev_request(url)
        ct = hd.get("content-type", "")
        if st == 200 and raw and ("image" in ct or "video" in ct or "octet" in ct):
            if size in ("tn", "sm"):
                try: open(cache, "wb").write(raw)
                except Exception: pass
            return ct or "image/jpeg", raw
    return None, None

# ======================= export / zaloha =======================
EXPORT_JOBS = {}
EXPORT_LOCK = threading.Lock()

def _export_worker(job_id, ids, out_dir, size):
    job = EXPORT_JOBS[job_id]
    os.makedirs(out_dir, exist_ok=True)
    for i, cid in enumerate(ids):
        if job.get("cancel"):
            break
        ct, raw = fetch_image(cid, size)
        if raw:
            ext = "jpg"
            if ct:
                if "png" in ct: ext = "png"
                elif "mp4" in ct or "video" in ct: ext = "mp4"
                elif "heic" in ct: ext = "heic"
            try:
                open(os.path.join(out_dir, "{}.{}".format(cid, ext)), "wb").write(raw)
                job["ok"] += 1
            except Exception as e:
                job["fail"] += 1
                job["errors"].append("{}: {}".format(cid, e))
        else:
            job["fail"] += 1
        job["done"] = i + 1
    job["finished"] = True

# ======================= HTTP server (UI + proxy) =======================
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        if extra:
            for k, v in extra.items(): self.send_header(k, v)
        self.end_headers()
        try: self.wfile.write(body)
        except Exception: pass

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path
        q = urllib.parse.parse_qs(u.query)
        try:
            if p == "/" or p == "/index.html":
                return self._send(200, INDEX_HTML, "text/html; charset=utf-8")
            if p == "/api/config":
                return self._send(200, {"host": CONFIG["host"], "port": CONFIG["port"],
                                        "serial": CONFIG["serial"], "ui_port": UI_PORT})
            if p == "/api/ping":
                st, data = dev_json("v2/device/version")
                return self._send(200, {"status": st, "data": data, "host": CONFIG["host"]})
            if p == "/api/settings":
                st, data = dev_json("v2/settings")
                return self._send(200, {"status": st, "data": data})
            if p == "/api/volumes":
                st, data = dev_json("v2/volumes")
                return self._send(200, {"status": st, "data": data})
            if p == "/api/users":
                st, data = dev_json("v2/users")
                return self._send(200, {"status": st, "data": data})
            if p == "/api/events":
                st, data = dev_json("v2/events")
                return self._send(200, {"status": st, "data": data})
            if p == "/api/sync_status":
                return self._send(200, SYNC_STATE)
            if p == "/api/catalog":
                cat = load_catalog()
                if not cat:
                    return self._send(200, {"ready": False})
                return self._send(200, {"ready": True, **summarize_catalog(cat)})
            if p == "/api/raw":
                path = (q.get("path", [""])[0]) or ""
                if not path:
                    return self._send(400, {"error": "chybi path"})
                st, hd, raw = dev_request(path)
                txt = raw.decode("utf-8", "replace")
                try: parsed = json.loads(txt)
                except Exception: parsed = None
                return self._send(200, {"status": st, "content_type": hd.get("content-type", ""),
                                        "json": parsed, "text": None if parsed is not None else txt[:20000]})
            if p == "/api/img":
                cid = q.get("id", [""])[0]
                size = q.get("size", ["tn"])[0]
                if not cid:
                    return self._send(400, {"error": "no id"})
                ct, raw = fetch_image(cid, size)
                if raw:
                    return self._send(200, raw, ct or "image/jpeg",
                                      extra={"Cache-Control": "max-age=86400"})
                return self._send(404, b"", "image/jpeg")
            if p == "/api/person_thumb":
                pid = q.get("id", [""])[0]
                st, hd, raw = dev_request("v2/person/{}/thumbnail".format(pid))
                if st == 200 and raw:
                    return self._send(200, raw, hd.get("content-type", "image/jpeg"),
                                      extra={"Cache-Control": "max-age=86400"})
                return self._send(404, b"", "image/jpeg")
            if p == "/api/export_status":
                jid = q.get("id", [""])[0]
                job = EXPORT_JOBS.get(jid)
                if not job:
                    return self._send(404, {"error": "no job"})
                return self._send(200, {k: v for k, v in job.items() if k != "cancel"})
            return self._send(404, {"error": "not found", "path": p})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        p = u.path
        ln = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(ln) if ln else b"{}"
        try: payload = json.loads(body.decode("utf-8") or "{}")
        except Exception: payload = {}
        try:
            if p == "/api/config":
                for k in ("host", "port", "clid", "auth", "serial", "lang"):
                    if k in payload and payload[k] != "":
                        CONFIG[k] = payload[k]
                try: json.dump(CONFIG, open(CONFIG_FILE, "w", encoding="utf-8"))
                except Exception: pass
                return self._send(200, {"ok": True, "config": {"host": CONFIG["host"]}})
            if p == "/api/sync":
                if not SYNC_STATE["running"]:
                    threading.Thread(target=_sync_worker, daemon=True).start()
                return self._send(200, {"started": True})
            if p == "/api/export":
                ids = payload.get("ids") or []
                out_dir = payload.get("dir") or os.path.join(APP_DIR, "export")
                size = payload.get("size", "original")
                jid = "job{}".format(int(time.time() * 1000))
                EXPORT_JOBS[jid] = {"total": len(ids), "done": 0, "ok": 0, "fail": 0,
                                    "errors": [], "finished": False, "dir": out_dir, "cancel": False}
                threading.Thread(target=_export_worker, args=(jid, ids, out_dir, size), daemon=True).start()
                return self._send(200, {"job": jid, "dir": out_dir})
            if p == "/api/export_cancel":
                jid = payload.get("id")
                if jid in EXPORT_JOBS:
                    EXPORT_JOBS[jid]["cancel"] = True
                return self._send(200, {"ok": True})
            if p == "/api/device_action":
                # bezpecnostni pojistka: jen whitelist akci
                action = payload.get("action")
                if action == "restart":
                    st, data = dev_json("v2/device/restart", method="POST", body={})
                    return self._send(200, {"status": st, "data": data})
                return self._send(400, {"error": "neznama akce"})
            return self._send(404, {"error": "not found"})
        except Exception as e:
            return self._send(500, {"error": str(e)})

    def do_DELETE(self):
        u = urllib.parse.urlparse(self.path)
        if u.path == "/api/content":
            ln = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(ln) if ln else b"[]"
            try: ids = json.loads(body.decode())
            except Exception: ids = []
            st, hd, raw = dev_request("v2/content", method="DELETE", body=json.dumps(ids).encode())
            return self._send(200, {"status": st, "body": raw.decode("utf-8", "replace")[:1000]})
        return self._send(404, {"error": "not found"})


INDEX_HTML = r"""<!doctype html>
<html lang="cs">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Monument Studio</title>
<style>
:root{
  --bg:#0e0f13; --panel:#15171d; --panel2:#1b1e26; --line:#262a35; --txt:#e7e9ee;
  --dim:#9aa1b1; --acc:#f5b301; --acc2:#5b8cff; --ok:#3ecf8e; --bad:#ff5c6c;
}
*{box-sizing:border-box}
html,body{margin:0;height:100%;background:var(--bg);color:var(--txt);
  font:14px/1.45 -apple-system,Segoe UI,Roboto,Arial,sans-serif;-webkit-font-smoothing:antialiased}
a{color:var(--acc2);text-decoration:none}
button{font:inherit;cursor:pointer;border:0;border-radius:8px;padding:8px 12px;background:var(--panel2);color:var(--txt);border:1px solid var(--line)}
button:hover{border-color:#39405200;background:#232733}
button.acc{background:var(--acc);color:#1a1300;border-color:transparent;font-weight:600}
button.acc:hover{filter:brightness(1.05)}
button.ghost{background:transparent}
input,select{font:inherit;background:var(--panel2);color:var(--txt);border:1px solid var(--line);border-radius:8px;padding:8px 10px;width:100%}
.app{display:flex;height:100%}
/* sidebar */
.side{width:210px;flex:0 0 210px;background:var(--panel);border-right:1px solid var(--line);display:flex;flex-direction:column}
.brand{padding:16px 16px 10px;font-weight:700;font-size:16px;letter-spacing:.3px;display:flex;align-items:center;gap:8px}
.brand .dot{width:10px;height:10px;border-radius:3px;background:var(--acc);box-shadow:0 0 10px var(--acc)}
.nav{padding:6px;overflow:auto;flex:1}
.nav a{display:flex;align-items:center;gap:10px;color:var(--dim);padding:9px 11px;border-radius:8px;cursor:pointer;font-weight:500}
.nav a .ic{width:18px;text-align:center}
.nav a:hover{background:var(--panel2);color:var(--txt)}
.nav a.on{background:var(--panel2);color:var(--txt)}
.nav a .badge{margin-left:auto;font-size:11px;color:var(--dim);background:var(--bg);padding:1px 7px;border-radius:10px}
.side .foot{padding:10px;border-top:1px solid var(--line);font-size:12px;color:var(--dim)}
.side .foot b{color:var(--txt)}
.dotc{display:inline-block;width:8px;height:8px;border-radius:50%;background:var(--bad);margin-right:6px}
.dotc.on{background:var(--ok)}
/* main */
.main{flex:1;display:flex;flex-direction:column;min-width:0}
.top{height:54px;flex:0 0 54px;border-bottom:1px solid var(--line);display:flex;align-items:center;gap:12px;padding:0 16px;background:var(--panel)}
.top h2{margin:0;font-size:16px;font-weight:600}
.top .sp{flex:1}
.top .muted{color:var(--dim);font-size:13px}
.content{flex:1;overflow:auto;padding:16px}
.view{display:none}
.view.on{display:block}
/* grid */
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}
.cell{position:relative;aspect-ratio:1/1;background:var(--panel2);border-radius:10px;overflow:hidden;cursor:pointer;border:2px solid transparent}
.cell img{width:100%;height:100%;object-fit:cover;display:block;opacity:0;transition:opacity .25s}
.cell img.ld{opacity:1}
.cell .vid{position:absolute;left:7px;top:7px;background:#000a;border-radius:6px;padding:1px 6px;font-size:11px}
.cell .fav{position:absolute;right:7px;top:7px;color:var(--acc);text-shadow:0 1px 3px #000}
.cell .chk{position:absolute;left:7px;bottom:7px;width:20px;height:20px;border-radius:5px;background:#000a;border:1px solid #fff6;display:none;align-items:center;justify-content:center;font-size:13px}
.cell.sel{border-color:var(--acc)}
.cell.sel .chk{display:flex;background:var(--acc);color:#000;border-color:var(--acc)}
body.selmode .cell .chk{display:flex}
.tile{background:var(--panel2);border:1px solid var(--line);border-radius:12px;overflow:hidden;cursor:pointer}
.tile .ph{aspect-ratio:1/1;background:#0b0c10;display:flex;align-items:center;justify-content:center;color:var(--dim)}
.tile .ph img{width:100%;height:100%;object-fit:cover}
.tile .lb{padding:9px 11px}
.tile .lb b{display:block;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tile .lb span{color:var(--dim);font-size:12px}
.pgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:12px}
/* cards / panels */
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:16px;margin-bottom:14px}
.card h3{margin:0 0 12px;font-size:14px;color:var(--dim);text-transform:uppercase;letter-spacing:.5px;font-weight:600}
.kv{display:grid;grid-template-columns:180px 1fr;gap:6px 14px}
.kv div:nth-child(odd){color:var(--dim)}
.bar{height:10px;background:var(--panel2);border-radius:6px;overflow:hidden;margin-top:6px}
.bar i{display:block;height:100%;background:linear-gradient(90deg,var(--acc),#ff8a3c)}
.row{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.pill{background:var(--panel2);border:1px solid var(--line);border-radius:20px;padding:4px 11px;font-size:12px;color:var(--dim)}
.toolbar{display:flex;gap:8px;align-items:center;margin-bottom:12px;flex-wrap:wrap}
pre{background:#0b0c10;border:1px solid var(--line);border-radius:10px;padding:12px;overflow:auto;max-height:60vh;font:12px/1.5 ui-monospace,Consolas,monospace;color:#cfe3ff}
/* modal */
.modal{position:fixed;inset:0;background:#000d;display:none;align-items:center;justify-content:center;z-index:50}
.modal.on{display:flex}
.sheet{background:var(--panel);border:1px solid var(--line);border-radius:16px;padding:18px;width:min(560px,92vw);max-height:88vh;overflow:auto}
.sheet h3{margin:0 0 14px}
.viewer{position:fixed;inset:0;background:#000e;display:none;z-index:60;flex-direction:column}
.viewer.on{display:flex}
.viewer .vtop{height:52px;display:flex;align-items:center;gap:12px;padding:0 16px;color:#fff}
.viewer .vtop .sp{flex:1}
.viewer .stage{flex:1;display:flex;align-items:center;justify-content:center;position:relative;overflow:hidden}
.viewer .stage img{max-width:96%;max-height:96%;object-fit:contain;border-radius:6px}
.viewer .nav2{position:absolute;top:50%;transform:translateY(-50%);font-size:34px;color:#fff9;cursor:pointer;padding:10px 18px;user-select:none}
.viewer .nav2:hover{color:#fff}
.viewer .l{left:6px}.viewer .r{right:6px}
.viewer .meta{position:absolute;right:14px;bottom:14px;background:#000b;border:1px solid #333;border-radius:10px;padding:10px 12px;font-size:12px;color:#cdd3df;max-width:320px;display:none}
.spin{width:18px;height:18px;border:2px solid #fff3;border-top-color:var(--acc);border-radius:50%;animation:sp .7s linear infinite;display:inline-block;vertical-align:middle}
@keyframes sp{to{transform:rotate(360deg)}}
.hint{color:var(--dim);font-size:12px;margin-top:6px}
.empty{color:var(--dim);text-align:center;padding:60px 20px}
.quick{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.quick button{font-size:12px;padding:5px 9px}
::-webkit-scrollbar{width:11px;height:11px}
::-webkit-scrollbar-thumb{background:#2b303c;border-radius:6px;border:3px solid var(--bg)}
</style>
</head>
<body>
<div class="app">
  <aside class="side">
    <div class="brand"><span class="dot"></span> Monument Studio</div>
    <nav class="nav" id="nav">
      <a data-v="library" class="on"><span class="ic">▦</span> Knihovna <span class="badge" id="b-lib">–</span></a>
      <a data-v="albums"><span class="ic">▣</span> Alba <span class="badge" id="b-alb">–</span></a>
      <a data-v="people"><span class="ic">☺</span> Lidé <span class="badge" id="b-ppl">–</span></a>
      <a data-v="favorites"><span class="ic">★</span> Oblíbené <span class="badge" id="b-fav">–</span></a>
      <a data-v="search"><span class="ic">⌕</span> Hledat</a>
      <a data-v="device"><span class="ic">▤</span> Zařízení</a>
      <a data-v="explorer"><span class="ic">{ }</span> API Explorer</a>
      <a data-v="settings"><span class="ic">⚙</span> Nastavení</a>
    </nav>
    <div class="foot">
      <div><span class="dotc" id="connDot"></span><span id="connTxt">připojuji…</span></div>
      <div style="margin-top:4px">Zařízení: <b id="hostLbl">–</b></div>
    </div>
  </aside>

  <main class="main">
    <div class="top">
      <h2 id="title">Knihovna</h2>
      <span class="muted" id="subtitle"></span>
      <span class="sp"></span>
      <span class="muted" id="syncInfo"></span>
      <button id="selToggle" class="ghost">Vybrat</button>
      <button id="exportBtn" class="acc" style="display:none">Export (0)</button>
      <button id="syncBtn">↻ Sync</button>
    </div>
    <div class="content" id="scroller">

      <!-- LIBRARY -->
      <section class="view on" data-view="library">
        <div class="toolbar">
          <input id="libSearch" placeholder="Filtrovat v knihovně (název, rok, id)…" style="max-width:360px">
          <select id="libSort" style="width:auto"><option value="new">Nejnovější</option><option value="old">Nejstarší</option><option value="id">Podle ID</option></select>
          <span class="muted" id="libCount"></span>
        </div>
        <div class="grid" id="libGrid"></div>
        <div id="libMore" style="text-align:center;padding:18px"></div>
      </section>

      <!-- ALBUMS -->
      <section class="view" data-view="albums">
        <div id="albList" class="pgrid"></div>
        <div id="albDetail" style="display:none">
          <div class="toolbar"><button class="ghost" onclick="backToAlbums()">← Alba</button><b id="albTitle"></b><span class="muted" id="albCount"></span></div>
          <div class="grid" id="albGrid"></div>
        </div>
      </section>

      <!-- PEOPLE -->
      <section class="view" data-view="people">
        <div id="pplList" class="pgrid"></div>
      </section>

      <!-- FAVORITES -->
      <section class="view" data-view="favorites">
        <div class="grid" id="favGrid"></div>
      </section>

      <!-- SEARCH -->
      <section class="view" data-view="search">
        <div class="card">
          <h3>Hledání v knihovně</h3>
          <div class="row">
            <input id="sQuery" placeholder="text / rok (2021) / id" style="max-width:320px">
            <label class="pill"><input type="checkbox" id="sFav" style="width:auto"> jen oblíbené</label>
            <label class="pill"><input type="checkbox" id="sVid" style="width:auto"> jen videa</label>
            <button class="acc" onclick="runSearch()">Hledat</button>
          </div>
          <div class="hint">Hledá v metadatech staženého katalogu (offline, rychlé).</div>
        </div>
        <div class="muted" id="sCount" style="margin:4px 0 10px"></div>
        <div class="grid" id="sGrid"></div>
      </section>

      <!-- DEVICE -->
      <section class="view" data-view="device">
        <div id="devWrap"></div>
      </section>

      <!-- EXPLORER -->
      <section class="view" data-view="explorer">
        <div class="card">
          <h3>API Explorer — libovolný GET na zařízení</h3>
          <div class="quick" id="quick"></div>
          <div class="row">
            <input id="exPath" value="v2/settings" placeholder="např. v2/settings, v2/volumes, v2/content/145129?size=tn" style="max-width:520px">
            <button class="acc" onclick="runExplorer()">GET</button>
          </div>
          <div class="hint">Vše jde přes lokální proxy, která přidá autentizaci a certifikát. Objevuj, co API umí.</div>
        </div>
        <div class="muted" id="exMeta" style="margin:6px 0"></div>
        <pre id="exOut">—</pre>
      </section>

      <!-- SETTINGS -->
      <section class="view" data-view="settings">
        <div class="card" style="max-width:560px">
          <h3>Připojení k zařízení</h3>
          <div class="kv" style="grid-template-columns:140px 1fr;align-items:center">
            <div>IP adresa</div><input id="cfgHost">
            <div>Port</div><input id="cfgPort">
            <div>clid</div><input id="cfgClid">
            <div>Serial</div><input id="cfgSerial">
            <div>Authorization</div><input id="cfgAuth">
          </div>
          <div class="row" style="margin-top:14px">
            <button class="acc" onclick="saveCfg()">Uložit</button>
            <button onclick="testConn()">Test připojení</button>
            <span id="cfgMsg" class="muted"></span>
          </div>
          <div class="hint">IP se mění podle sítě: LAN drát 192.168.1.10, WiFi 192.168.1.11, přes VPN dle tunelu. Authorization je klíč k zařízení — nesdílej.</div>
        </div>
        <div class="card" style="max-width:560px">
          <h3>O aplikaci</h3>
          <div class="muted">Monument Studio komunikuje přímo s API zařízení Monument, bez cloudu. Katalog (alba, fotky, lidé) se stáhne přes <code>/v2/transactions</code> a cachuje lokálně. Nahledy se cachují do složky <code>cache/</code>.</div>
        </div>
      </section>

    </div>
  </main>
</div>

<!-- VIEWER -->
<div class="viewer" id="viewer">
  <div class="vtop">
    <button class="ghost" onclick="closeViewer()">✕ Zavřít</button>
    <span class="sp"></span>
    <span class="muted" id="vIdx"></span>
    <button onclick="toggleMeta()">ℹ Info</button>
    <button onclick="dlCurrent()">⬇ Stáhnout originál</button>
  </div>
  <div class="stage">
    <span class="nav2 l" onclick="step(-1)">‹</span>
    <img id="vImg" src="">
    <span class="nav2 r" onclick="step(1)">›</span>
    <div class="meta" id="vMeta"></div>
  </div>
</div>

<!-- EXPORT MODAL -->
<div class="modal" id="expModal">
  <div class="sheet">
    <h3>Export / záloha</h3>
    <div id="expSetup">
      <div class="muted" id="expN"></div>
      <div style="margin:12px 0 4px">Cílová složka na tomhle PC:</div>
      <input id="expDir" placeholder="D:\\Zaloha\\Monument">
      <div style="margin:12px 0 4px">Velikost:</div>
      <select id="expSize">
        <option value="original">Originál (plná kvalita)</option>
        <option value="xl">Velké (xl)</option>
        <option value="lg">Střední (lg)</option>
        <option value="tn">Náhled (tn)</option>
      </select>
      <div class="hint">Originál zkouší několik variant endpointu, vybere první funkční. Videa se stáhnou taky.</div>
      <div class="row" style="margin-top:16px">
        <button class="acc" onclick="startExport()">Spustit</button>
        <button class="ghost" onclick="closeModal('expModal')">Zrušit</button>
      </div>
    </div>
    <div id="expProg" style="display:none">
      <div class="bar"><i id="expBar" style="width:0"></i></div>
      <div class="muted" id="expStat" style="margin-top:10px"></div>
      <div class="row" style="margin-top:14px">
        <button class="ghost" onclick="cancelExport()">Zastavit</button>
        <button onclick="closeModal('expModal')">Zavřít</button>
      </div>
      <pre id="expErr" style="display:none;max-height:160px;margin-top:10px"></pre>
    </div>
  </div>
</div>

<script>
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
let CAT=null, CFG=null, CUR=[], CURPAGE=0, PAGE=300, SEL=new Set(), SELMODE=false, VIEW='library';
let VLIST=[], VPOS=0, METAON=false, EXPIDS=[], EXPJOB=null, EXPTIMER=null;

function img(id,size){return '/api/img?id='+encodeURIComponent(id)+'&size='+(size||'tn');}
function fmtTs(ts){ if(!ts)return ''; const d=new Date(ts*1000); if(d.getFullYear()<1990)return ''; return d.toLocaleDateString('cs-CZ',{day:'2-digit',month:'2-digit',year:'numeric'}); }
function esc(s){return (s==null?'':(''+s)).replace(/[&<>]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));}
function isVideo(it){ return !!(it.dur) || (it.t!=null && [2,3,20,21,22].includes(+it.t)); }

/* ---- navigace ---- */
$('#nav').addEventListener('click',e=>{const a=e.target.closest('a');if(!a)return;go(a.dataset.v);});
function go(v){
  VIEW=v; $$('.nav a').forEach(a=>a.classList.toggle('on',a.dataset.v===v));
  $$('.view').forEach(s=>s.classList.toggle('on',s.dataset.view===v));
  const T={library:'Knihovna',albums:'Alba',people:'Lidé',favorites:'Oblíbené',search:'Hledat',device:'Zařízení',explorer:'API Explorer',settings:'Nastavení'};
  $('#title').textContent=T[v]||v; $('#subtitle').textContent='';
  if(v==='albums')renderAlbums();
  if(v==='people')renderPeople();
  if(v==='favorites')renderFav();
  if(v==='device')loadDevice();
}

/* ---- init ---- */
async function init(){
  CFG=await (await fetch('/api/config')).json();
  $('#hostLbl').textContent=CFG.host;
  buildQuick();
  pingLoop();
  await loadCatalog();
  pollSync();
}
function buildQuick(){
  const eps=['v2/device/version','v2/settings','v2/volumes','v2/users','v2/events','v2/transactions?since=0'];
  $('#quick').innerHTML=eps.map(e=>`<button onclick="exPath.value='${e}';runExplorer()">${e}</button>`).join('');
}
async function pingLoop(){
  try{const r=await (await fetch('/api/ping')).json();
    const ok=r.status===200;
    $('#connDot').classList.toggle('on',ok);
    $('#connTxt').textContent=ok?('online · fw '+((r.data&&r.data.version)||'?')):'offline ('+r.status+')';
  }catch(e){$('#connDot').classList.remove('on');$('#connTxt').textContent='offline';}
  setTimeout(pingLoop,8000);
}

/* ---- katalog ---- */
async function loadCatalog(){
  const r=await (await fetch('/api/catalog')).json();
  if(!r.ready){
    $('#libGrid').innerHTML='';
    $('#libMore').innerHTML='<div class="empty">Katalog ještě není stažený.<br><br><button class="acc" onclick="doSync()">Stáhnout katalog ze zařízení</button><div class="hint">Jednorázově projde /v2/transactions. U velké knihovny to chvíli trvá.</div></div>';
    return;
  }
  CAT=r;
  $('#b-lib').textContent=r.items.length;
  $('#b-alb').textContent=(r.albums||[]).length;
  $('#b-ppl').textContent=(r.people||[]).length;
  $('#b-fav').textContent=r.items.filter(i=>i.fav).length;
  applyLib();
}
function applyLib(){
  const q=($('#libSearch').value||'').toLowerCase().trim();
  const sort=$('#libSort').value;
  let a=CAT.items.slice();
  if(q)a=a.filter(i=>(''+i.id).includes(q)||(i.n&&i.n.toLowerCase().includes(q))||fmtTs(i.ts).includes(q));
  if(sort==='old')a.reverse();
  if(sort==='id')a.sort((x,y)=>x.id-y.id);
  CUR=a; CURPAGE=0; $('#libGrid').innerHTML='';
  $('#libCount').textContent=a.length+' položek';
  moreLib();
}
function moreLib(){
  const g=$('#libGrid'), slice=CUR.slice(CURPAGE*PAGE,(CURPAGE+1)*PAGE);
  slice.forEach(it=>g.appendChild(cell(it)));
  CURPAGE++;
  observeImgs();
  $('#libMore').innerHTML = (CURPAGE*PAGE<CUR.length)?('<button onclick="moreLib()">Načíst další ('+(CUR.length-CURPAGE*PAGE)+')</button>'):'';
}
$('#libSearch').addEventListener('input',()=>{clearTimeout(window._t);window._t=setTimeout(applyLib,250);});
$('#libSort').addEventListener('change',applyLib);

/* ---- bunka ---- */
function cell(it){
  const d=document.createElement('div'); d.className='cell'; d.dataset.id=it.id;
  if(SEL.has(it.id))d.classList.add('sel');
  d.innerHTML=`<img data-src="${img(it.id,'tn')}" loading="lazy">
    ${isVideo(it)?'<span class="vid">▶</span>':''}
    ${it.fav?'<span class="fav">★</span>':''}
    <span class="chk">✓</span>`;
  d.addEventListener('click',()=>{ if(SELMODE){toggleSel(it.id,d);} else {openViewer(it.id);} });
  return d;
}
let IO=null;
function observeImgs(){
  if(!IO)IO=new IntersectionObserver((es)=>{es.forEach(e=>{if(e.isIntersecting){const im=e.target;if(im.dataset.src){im.src=im.dataset.src;im.onload=()=>im.classList.add('ld');im.removeAttribute('data-src');}IO.unobserve(im);}});},{rootMargin:'400px'});
  $$('#libGrid img[data-src], #favGrid img[data-src], #albGrid img[data-src], #sGrid img[data-src]').forEach(im=>IO.observe(im));
}
$('#scroller').addEventListener('scroll',()=>{
  const s=$('#scroller'); if(VIEW==='library' && s.scrollTop+s.clientHeight>s.scrollHeight-600 && CURPAGE*PAGE<CUR.length)moreLib();
});

/* ---- výběr ---- */
$('#selToggle').addEventListener('click',()=>{SELMODE=!SELMODE;document.body.classList.toggle('selmode',SELMODE);$('#selToggle').textContent=SELMODE?'Hotovo':'Vybrat';$('#exportBtn').style.display=SELMODE?'':'none';});
function toggleSel(id,el){ if(SEL.has(id)){SEL.delete(id);el.classList.remove('sel');}else{SEL.add(id);el.classList.add('sel');} $('#exportBtn').textContent='Export ('+SEL.size+')'; }
$('#exportBtn').addEventListener('click',()=>{ if(!SEL.size)return; openExport([...SEL]); });

/* ---- viewer ---- */
function openViewer(id){ VLIST=CUR.length?CUR.map(i=>i.id):[id]; VPOS=Math.max(0,VLIST.indexOf(id)); showV(); $('#viewer').classList.add('on'); }
function showV(){
  const id=VLIST[VPOS];
  $('#vImg').src=img(id,'xl');
  $('#vIdx').textContent=(VPOS+1)+' / '+VLIST.length+'  ·  id '+id;
  const it=(CAT&&CAT.items||[]).find(i=>i.id===id)||{};
  $('#vMeta').innerHTML=`<b>ID ${id}</b><br>${it.n?esc(it.n)+'<br>':''}${fmtTs(it.ts)||''}${it.w?('<br>'+it.w+'×'+it.h):''}${isVideo(it)?'<br>video':''}`;
}
function step(d){ VPOS=(VPOS+d+VLIST.length)%VLIST.length; showV(); }
function closeViewer(){ $('#viewer').classList.remove('on'); }
function toggleMeta(){ METAON=!METAON; $('#vMeta').style.display=METAON?'block':'none'; }
function dlCurrent(){ const id=VLIST[VPOS]; window.open('/api/img?id='+id+'&size=original','_blank'); }
document.addEventListener('keydown',e=>{ if(!$('#viewer').classList.contains('on'))return; if(e.key==='ArrowRight')step(1); if(e.key==='ArrowLeft')step(-1); if(e.key==='Escape')closeViewer(); });

/* ---- alba ---- */
function renderAlbums(){
  $('#albList').style.display=''; $('#albDetail').style.display='none';
  const al=(CAT&&CAT.albums||[]).slice().sort((a,b)=>(b.ids.length)-(a.ids.length));
  $('#albList').innerHTML = al.length? al.map(a=>`
    <div class="tile" onclick="openAlbum(${a.id})">
      <div class="ph">${a.ids.length?`<img src="${img(a.ids[0],'tn')}">`:'▣'}</div>
      <div class="lb"><b>${esc(a.name)}</b><span>${a.ids.length} položek</span></div>
    </div>`).join('') : '<div class="empty">Žádná alba (nebo není stažený katalog).</div>';
}
function openAlbum(id){
  const a=(CAT.albums||[]).find(x=>x.id===id); if(!a)return;
  $('#albList').style.display='none'; $('#albDetail').style.display='';
  $('#albTitle').textContent=a.name; $('#albCount').textContent=a.ids.length+' položek';
  const byId=new Map(CAT.items.map(i=>[i.id,i]));
  CUR=a.ids.map(cid=>byId.get(cid)||{id:cid});
  const g=$('#albGrid'); g.innerHTML=''; CUR.forEach(it=>g.appendChild(cell(it))); observeImgs();
}
function backToAlbums(){ renderAlbums(); }

/* ---- lidé ---- */
function renderPeople(){
  const pp=(CAT&&CAT.people||[]).filter(p=>p.id!=null);
  $('#pplList').innerHTML = pp.length? pp.map(p=>`
    <div class="tile">
      <div class="ph"><img src="/api/person_thumb?id=${p.id}" onerror="this.style.display='none';this.parentNode.textContent='☺'"></div>
      <div class="lb"><b>${esc(p.name||'Beze jména')}</b><span>id ${p.id}</span></div>
    </div>`).join('') : '<div class="empty">Žádní lidé v katalogu.</div>';
}

/* ---- oblíbené ---- */
function renderFav(){
  CUR=(CAT&&CAT.items||[]).filter(i=>i.fav);
  const g=$('#favGrid'); g.innerHTML='';
  if(!CUR.length){g.innerHTML='<div class="empty">Žádné oblíbené.</div>';return;}
  CUR.forEach(it=>g.appendChild(cell(it))); observeImgs();
}

/* ---- hledání ---- */
function runSearch(){
  if(!CAT)return;
  const q=($('#sQuery').value||'').toLowerCase().trim();
  let a=CAT.items.slice();
  if($('#sFav').checked)a=a.filter(i=>i.fav);
  if($('#sVid').checked)a=a.filter(isVideo);
  if(q)a=a.filter(i=>(''+i.id).includes(q)||(i.n&&i.n.toLowerCase().includes(q))||fmtTs(i.ts).includes(q));
  CUR=a; $('#sCount').textContent=a.length+' výsledků';
  const g=$('#sGrid'); g.innerHTML=''; a.slice(0,600).forEach(it=>g.appendChild(cell(it))); observeImgs();
}

/* ---- zařízení ---- */
async function loadDevice(){
  $('#devWrap').innerHTML='<div class="card"><span class="spin"></span> Načítám…</div>';
  const [set,vol,usr]=await Promise.all([
    fetch('/api/settings').then(r=>r.json()),
    fetch('/api/volumes').then(r=>r.json()),
    fetch('/api/users').then(r=>r.json())
  ]);
  let h='';
  const s=set.data||{};
  const ni=s.networkInformation||{};
  h+=`<div class="card"><h3>Zařízení</h3><div class="kv">
    <div>Firmware</div><div>${esc((s.deviceFirmware&&s.deviceFirmware.version)||'?')} (build ${(s.deviceFirmware&&s.deviceFirmware.build)||'?'})</div>
    <div>Rozlišení výstupu</div><div>${esc(s.resolution||'–')}</div>
    <div>Vzdálený přístup</div><div>${s.remoteAccess?'zapnuto':'vypnuto'}</div>
    <div>Ethernet</div><div>${ni.ethernetConnected?('připojeno · '+esc(ni.ethernetIp||'')):'ne'}</div>
    <div>WiFi</div><div>${ni.wifiConnected?('připojeno · '+esc(ni.wifiIp||'')+' · '+esc(ni.wifiSsid||'')):'ne'}</div>
  </div></div>`;
  // volumes
  const vols=(vol.data&&(vol.data.volumes||vol.data))||[];
  if(Array.isArray(vols)&&vols.length){
    h+='<div class="card"><h3>Úložiště</h3>';
    vols.forEach(v=>{
      const tot=v.total||v.size||v.capacity, used=v.used||v.used_bytes;
      const pct=(tot&&used)?Math.round(used/tot*100):null;
      h+=`<div style="margin-bottom:12px"><div class="row"><b>${esc(v.name||v.label||('Disk '+(v.id||'')))}</b>
        <span class="pill">${v.type!=null?('typ '+v.type):''}</span>
        <span class="muted">${fmtBytes(used)} / ${fmtBytes(tot)}</span></div>
        ${pct!=null?`<div class="bar"><i style="width:${pct}%"></i></div>`:''}</div>`;
    });
    h+='</div>';
  }
  // users
  const us=(usr.data&&(usr.data.users||usr.data))||[];
  if(Array.isArray(us)&&us.length){
    h+='<div class="card"><h3>Uživatelé</h3><div class="pgrid">';
    us.forEach(u=>{h+=`<div class="tile"><div class="lb"><b>${esc(u.name||'?')}</b><span>id ${u.id} ${u.isOwner?'· vlastník':''}</span></div></div>`;});
    h+='</div></div>';
  }
  h+=`<div class="card"><h3>Akce</h3><div class="row">
    <button onclick="if(confirm('Opravdu restartovat zařízení?'))restartDev()">Restartovat zařízení</button>
    <span class="muted">Statistiky katalogu: ${CAT?Object.entries(CAT.stats||{}).map(([k,v])=>k+':'+v).join('  '):'–'}</span>
  </div></div>`;
  $('#devWrap').innerHTML=h;
}
function fmtBytes(b){ if(!b)return '–'; const u=['B','KB','MB','GB','TB']; let i=0,n=+b; while(n>=1024&&i<u.length-1){n/=1024;i++;} return n.toFixed(n<10?1:0)+' '+u[i]; }
async function restartDev(){ await fetch('/api/device_action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action:'restart'})}); alert('Příkaz k restartu odeslán.'); }

/* ---- explorer ---- */
async function runExplorer(){
  const path=$('#exPath').value.trim(); if(!path)return;
  $('#exOut').textContent='…'; $('#exMeta').textContent='';
  const r=await (await fetch('/api/raw?path='+encodeURIComponent(path))).json();
  $('#exMeta').textContent='HTTP '+r.status+'  ·  '+(r.content_type||'');
  $('#exOut').textContent = r.json!=null ? JSON.stringify(r.json,null,2) : (r.text||'(prázdné)');
}

/* ---- sync ---- */
async function doSync(){ await fetch('/api/sync',{method:'POST'}); pollSync(); }
$('#syncBtn').addEventListener('click',doSync);
async function pollSync(){
  const s=await (await fetch('/api/sync_status')).json();
  if(s.running){ $('#syncInfo').textContent='Sync… '+(s.count||0)+' záznamů'; setTimeout(pollSync,1200); }
  else if(s.error){ $('#syncInfo').textContent='Sync chyba'; alert('Sync selhal: '+s.error); }
  else { if(s.done){$('#syncInfo').textContent='Sync hotov'; loadCatalog(); setTimeout(()=>$('#syncInfo').textContent='',3000);} }
}

/* ---- export ---- */
function openExport(ids){ EXPIDS=ids; $('#expN').textContent='Vybráno '+ids.length+' položek.'; $('#expSetup').style.display=''; $('#expProg').style.display='none'; $('#expModal').classList.add('on'); }
function closeModal(id){ $('#'+id).classList.remove('on'); if(EXPTIMER)clearInterval(EXPTIMER); }
async function startExport(){
  const dir=$('#expDir').value.trim(); if(!dir){alert('Zadej cílovou složku.');return;}
  const r=await (await fetch('/api/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({ids:EXPIDS,dir:dir,size:$('#expSize').value})})).json();
  EXPJOB=r.job; $('#expSetup').style.display='none'; $('#expProg').style.display='';
  EXPTIMER=setInterval(pollExport,800);
}
async function pollExport(){
  if(!EXPJOB)return;
  const j=await (await fetch('/api/export_status?id='+EXPJOB)).json();
  const pct=j.total?Math.round(j.done/j.total*100):0;
  $('#expBar').style.width=pct+'%';
  $('#expStat').textContent=`${j.done}/${j.total}  ·  OK ${j.ok}  ·  chyb ${j.fail}  →  ${j.dir}`;
  if(j.errors&&j.errors.length){$('#expErr').style.display='';$('#expErr').textContent=j.errors.slice(-20).join('\n');}
  if(j.finished){clearInterval(EXPTIMER);$('#expStat').textContent+='  — hotovo';}
}
async function cancelExport(){ if(EXPJOB)await fetch('/api/export_cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:EXPJOB})}); }

/* ---- nastavení ---- */
async function loadCfgForm(){ $('#cfgHost').value=CFG.host;$('#cfgPort').value=CFG.port;$('#cfgSerial').value=CFG.serial;$('#cfgClid').value='';$('#cfgAuth').value=''; }
async function saveCfg(){
  const body={host:$('#cfgHost').value,port:+$('#cfgPort').value,serial:$('#cfgSerial').value};
  if($('#cfgClid').value)body.clid=$('#cfgClid').value;
  if($('#cfgAuth').value)body.auth=$('#cfgAuth').value;
  await fetch('/api/config',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
  CFG=await (await fetch('/api/config')).json(); $('#hostLbl').textContent=CFG.host;
  $('#cfgMsg').textContent='Uloženo.'; setTimeout(()=>$('#cfgMsg').textContent='',2500);
}
async function testConn(){ $('#cfgMsg').textContent='…'; const r=await (await fetch('/api/ping')).json(); $('#cfgMsg').textContent = r.status===200?('OK · fw '+((r.data&&r.data.version)||'?')):('chyba '+r.status); }

init().then(loadCfgForm);
</script>
</body>
</html>
"""


def main():
    print("=" * 60)
    print(" Monument Studio")
    print(" Zarizeni:", CONFIG["host"] + ":" + str(CONFIG["port"]))
    print(" Otevri v prohlizeci:  http://127.0.0.1:{}".format(UI_PORT))
    print("=" * 60)
    srv = ThreadingHTTPServer(("127.0.0.1", UI_PORT), Handler)
    try:
        webbrowser.open("http://127.0.0.1:{}".format(UI_PORT))
    except Exception:
        pass
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nKonec.")


if __name__ == "__main__":
    main()
