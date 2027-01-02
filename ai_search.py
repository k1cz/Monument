# -*- coding: utf-8 -*-
"""Hledani podle obsahu: index na disku, dotazy a rizeni procesu ai_worker.py.

Bezi primo v Monument Studiu a staci mu standardni knihovna. Text a rec prohledava samo (SQLite), na dotazy
"co je na fotce" se pta procesu v prostredi ai-env/. Bez nainstalovane AI jen rekne, ze neni.
"""
import json
import os
import re
import sqlite3
import subprocess
import threading
import time
import unicodedata

import ai_env
import night

STUDIO_URL = ""
AI_CACHE = ""               # nastavi start()
ITEMS = None                # funkce, ktera vrati ([(id, je_video, verze)], [vsechna zname id])
LOOK_FLOOR = 2.5            # o kolik odchylek nad prumerem knihovny musi shoda byt (totez v ai_search.js)
LOOK_IDLE = 600             # po tolika sekundach bez dotazu model z pameti zmizi
RETRY = 300                 # za jak dlouho zkusit indexovani znovu po chybe
SETTLE = 600                # po startu Studia a po vypadku musi zarizeni tak dlouho v poradku odpovidat
HEALTH = None               # DeviceHealth ze Studia
_lock = threading.RLock()
_index = {"proc": None, "stages": {}, "error": None, "again": 0, "left": None, "key": None}
_look = {"proc": None, "n": 0, "used": 0.0, "answers": {}, "ready": False, "error": None}
_look_cond = threading.Condition()
_look_pipe = threading.Lock()       # dotazy modelu se nesmi promichat

SCHEMA = """
CREATE TABLE IF NOT EXISTS done(cid INTEGER, kind TEXT, ver TEXT, ok INTEGER, tries INTEGER, PRIMARY KEY(cid, kind));
CREATE TABLE IF NOT EXISTS vec(id INTEGER PRIMARY KEY AUTOINCREMENT, cid INTEGER, kind TEXT, t REAL, v BLOB);
CREATE INDEX IF NOT EXISTS vec_cid ON vec(cid);
CREATE TABLE IF NOT EXISTS txt(id INTEGER PRIMARY KEY AUTOINCREMENT, cid INTEGER, kind TEXT, t REAL, body TEXT);
CREATE INDEX IF NOT EXISTS txt_cid ON txt(cid);
CREATE VIRTUAL TABLE IF NOT EXISTS fts USING fts5(body);
CREATE TABLE IF NOT EXISTS turn(cid INTEGER PRIMARY KEY, ver TEXT, deg INTEGER, sure REAL);   -- viz photo_turns.py
CREATE TABLE IF NOT EXISTS kind(cid INTEGER PRIMARY KEY, ver TEXT, kind TEXT, sure REAL);   -- viz photo_kinds.py
CREATE TABLE IF NOT EXISTS meta(k TEXT PRIMARY KEY, v INTEGER);
INSERT OR IGNORE INTO meta VALUES('gen', 0);
"""


def db_file():
    return os.path.join(AI_CACHE, "index.db")


def open_index(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    db = sqlite3.connect(path, timeout=30, check_same_thread=False)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=NORMAL")
    db.executescript(SCHEMA)
    return db


# ------- text a rec -------
def fold(s):
    """Mala pismena bez hacku a carek, slova oddelena mezerou."""
    s = unicodedata.normalize("NFKD", s).lower()
    return " ".join(re.findall(r"[^\W_]+", "".join(c for c in s if not unicodedata.combining(c))))


_ENDING = re.compile(r"(ami|emi|ovi|ach|ich|ech|eho|emu|ou|em|um|am|ym|[aeiouy])$")


def stem(w):
    """Odrizne ceskou koncovku, at "uctenky" najdou i "uctenka"; hleda se pak podle zacatku slova."""
    s = _ENDING.sub("", w)
    return s if len(s) >= 4 else w


def split_years(q):
    """(dotaz bez letopoctu, [roky]): "plaz 2021" hleda plaz jen v roce 2021."""
    years = [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", q)]
    return " ".join(re.sub(r"\b(?:19|20)\d\d\b", " ", q).split()), years


def snippet(body, stems, width=90):
    line = next((x for x in body.split("\n") if any(w.startswith(s) for w in fold(x).split() for s in stems)), body)
    line = " ".join(line.split())
    return line if len(line) <= width else line[:width - 1] + "…"


def find_text(q):
    """{"text": [{id, x}], "speech": [{id, x, t}]}; bez indexu prazdne."""
    out = {"text": [], "speech": []}
    stems = [stem(w) for w in fold(q).split()]
    stems = [s for s in stems if len(s) > 2] or stems
    if not stems or not os.path.isfile(db_file()):
        return out
    db = open_index(db_file())
    try:
        rows = db.execute("SELECT t.cid, t.kind, t.t, t.body FROM fts JOIN txt t ON t.id = fts.rowid WHERE fts MATCH ? "
                          "ORDER BY rank LIMIT 3000", (" ".join('"{}"*'.format(s) for s in stems),))
        seen = set()
        for cid, kind, t, body in rows:
            if (cid, kind) not in seen:
                seen.add((cid, kind))
                out[kind].append(dict({"id": cid, "x": snippet(body, stems)}, **({"t": t} if kind == "speech" else {})))
    finally:
        db.close()
    return out


def item_text(cid):
    """Co je na fotce napsane a co ve videu zaznelo."""
    if not os.path.isfile(db_file()):
        return {"text": "", "speech": []}
    db = open_index(db_file())
    try:
        rows = db.execute("SELECT kind, t, body FROM txt WHERE cid=? ORDER BY t, id", (cid,)).fetchall()
    finally:
        db.close()
    return {"text": "\n".join(b for k, _, b in rows if k == "text"), "speech": [[t, b] for k, t, b in rows if k == "speech"]}


# ------- procesy -------
def _spawn(mode):
    env = dict(os.environ, STUDIO_URL=STUDIO_URL, AI_DB=db_file(), PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", NO_PROXY="127.0.0.1")     # po instalaci uz na internet nesaha
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0
    with open(os.path.join(AI_CACHE, mode + ".log"), "wb") as log:
        return subprocess.Popen([ai_env.ai_python(), "-u", os.path.join(ai_env.APP_DIR, "ai_worker.py"), mode],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, env=env, cwd=ai_env.APP_DIR,
                                creationflags=flags)


def _messages(proc):
    for line in proc.stdout:
        try:
            yield json.loads(line.decode("utf-8", "replace"))
        except ValueError:
            pass        # knihovny si obcas neco vypisi


def _tell(proc, text):
    try:
        proc.stdin.write(text.encode("utf-8") + b"\n")
        proc.stdin.flush()
    except OSError:
        pass


def _state(**change):
    path = os.path.join(AI_CACHE, "state.json")
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
    except (OSError, ValueError):
        st = {}
    if change:
        st.update(change)
        os.makedirs(AI_CACHE, exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(st, f)
    return st


def counts():
    """({druh: [kolik polozek uz je hotovo, kolik jich ma byt]}, kolik jich precist neslo)."""
    items, _ = ITEMS()
    done, bad = {}, set()
    if os.path.isfile(db_file()):
        db = open_index(db_file())
        try:
            for cid, kind, ver, ok in db.execute("SELECT cid, kind, ver, ok FROM done WHERE ok=1 OR tries>=3"):
                done.setdefault(kind, set()).add((cid, ver))
                if not ok:
                    bad.add((cid, ver))
        finally:
            db.close()
    out = {}
    for kind, video in (("look", None), ("text", False), ("speech", True)):
        want = {(c, ver) for c, v, ver in items if video is None or bool(v) == video}
        ready = done.get(kind, set())
        if kind == "speech":        # video je hotove, az kdyz jsou i jeho snimky
            ready = ready & done.get("frames", set())
        out[kind] = [len(want & ready), len(want)]
    return out, len(bad & {(c, ver) for c, _, ver in items})


def settled():
    """Odpovida zarizeni dost dlouho na to, aby se z nej zase smelo hromadne cist?"""
    return HEALTH is None or HEALTH.steady() >= SETTLE


def wanted():
    """Zapnul clovek indexovani a je cim?"""
    return bool(_state().get("enabled")) and ai_env.ai_ready()


def running():
    return bool(_index["proc"])


def index_start():
    with _lock:
        if _index["proc"] or not ai_env.ai_ready() or _index["again"] == float("inf"):
            return
        os.makedirs(AI_CACHE, exist_ok=True)
        proc = _index["proc"] = _spawn("index")
        _index.update(stages={}, error=None, waiting=False)

    def follow():
        end = None
        for m in _messages(proc):
            if "waiting" in m:
                _index["waiting"] = m["waiting"]
            elif "stage" in m:
                _index["stages"][m["stage"]] = m
            elif "end" in m:
                end = m
        proc.wait()
        # vypadek zarizeni neni chyba indexovani, na jeho konec se ceka zvlast
        night.index_ended(None if end and end["end"] != "error" else (end or {}).get("error") or "Zpracování nečekaně skončilo")
        with _lock:
            _index["proc"] = None
            if end is None or end["end"] in ("error", "offline"):
                _index["error"] = (end or {}).get("error") or "Zpracování nečekaně skončilo"
                _index["again"] = max(_index["again"], time.time() + RETRY)
    threading.Thread(target=follow, daemon=True).start()


def index_stop():
    proc = _index["proc"]
    if proc:
        _tell(proc, "stop")


def hold(on):
    """Pred restartem Studia se indexovani zastavi a samo nezacne; po zruseni zas pokracuje."""
    _index["again"] = float("inf") if on else 0
    if on:
        index_stop()


def look_start():
    with _look_cond:
        _look["used"] = time.time()
        if _look["proc"] or not ai_env.ai_ready() or not os.path.isfile(db_file()):
            return
        proc = _look["proc"] = _spawn("look")
        _look.update(ready=False, error=None)
        _look["answers"].clear()

    def follow():
        for m in _messages(proc):
            with _look_cond:
                if m.get("ready"):
                    _look["ready"] = True
                elif "n" in m:
                    _look["answers"][m["n"]] = m
                _look_cond.notify_all()
        proc.wait()
        with _look_cond:
            if not _look["ready"]:
                _look["error"] = "Hledání popisem se nepodařilo spustit"
            _look.update(proc=None, ready=False)
            _look_cond.notify_all()
    threading.Thread(target=follow, daemon=True).start()


def find_look(q, lang="", timeout=90, ids=None):
    """[[id, shoda, cas], ...] od nejlepsi shody; poprve chvili trva, nez se model nacte. S ids jen z techhle polozek."""
    q = split_years(q)[0]
    if not re.search(r"[^\W\d_]{2}", q) or ids is not None and not ids:
        return []
    look_start()
    end = time.time() + timeout
    with _look_cond:
        proc = _look["proc"]
        if not proc:
            return []
        while not _look["ready"] and _look["proc"] is proc and time.time() < end:
            _look_cond.wait(1)
        if not _look["ready"]:
            raise RuntimeError(_look["error"] or "Hledání popisem neodpovědělo")
        _look["n"] += 1
        n = _look["n"]
    ask = {"n": n, "q": q, "lang": lang}
    if ids is not None:
        ask["ids"] = sorted(ids)
    with _look_pipe:        # mimo _look_cond: dlouhy seznam muze v roure cekat a odpovedi by nemel kdo cist
        _tell(proc, json.dumps(ask))
    with _look_cond:
        while n not in _look["answers"] and _look["proc"] is proc and time.time() < end:
            _look_cond.wait(1)
        m = _look["answers"].pop(n, None)
    if m is None or "error" in m:
        raise RuntimeError(_look["error"] or "Hledání popisem neodpovědělo")
    return m["hits"]


def install():
    """Otevre instalaci ve vlastnim okne, at je videt, co se stahuje."""
    if os.name != "nt":
        raise RuntimeError("Instalace jedním kliknutím je jen pro Windows, postup je v README")
    subprocess.Popen(["cmd", "/c", os.path.join(ai_env.APP_DIR, "install-ai.bat")], cwd=ai_env.APP_DIR,
                     creationflags=subprocess.CREATE_NEW_CONSOLE)


def status():
    st = {"installed": ai_env.ai_ready(), "enabled": bool(_state().get("enabled")), "running": bool(_index["proc"]),
          "error": _index["error"], "done": {}, "left": None,
          "waiting": bool(_index["proc"] and _index.get("waiting")) or bool(HEALTH and HEALTH.failing),
          "settling": not settled(), "night": night.hint("index")}
    if ITEMS and (st["installed"] or os.path.isfile(db_file())):
        try:
            st["done"], st["failed"] = counts()
        except Exception as e:      # katalog se teprve stahuje
            st["error"] = str(e)
        left = [s["left"] for s in list(_index["stages"].values()) if s["left"] and s["done"] < s["total"]]
        st["left"] = max(left) if left and st["running"] else None
    return st


def control(what):
    if what == "install":
        install()
    elif what == "start":
        _state(enabled=True)
        _index["again"] = 0
        night.again("index")
        if not night.holds("index") and (HEALTH is None or not HEALTH.had_outage() or settled()):
            index_start()           # jinak zacne _tick, az se zarizeni vzpamatuje
    elif what == "pause":
        _state(enabled=False)
        index_stop()
    elif what == "warm":
        look_start()


def _tick():
    """Nove fotky doindexuje samo a nepouzivany model hledani uklidi z pameti."""
    while True:
        time.sleep(30)
        try:
            with _look_cond:
                if _look["proc"] and time.time() - _look["used"] > LOOK_IDLE:
                    _look["proc"].stdin.close()
                    _look["used"] = time.time()
            if _index["proc"] or time.time() < _index["again"] or not settled() or night.holds("index") or not wanted():
                continue
            if any(a < b for a, b in counts()[0].values()):
                index_start()
        except Exception as e:
            print("AI:", e)


def start(url, cache, items, health=None):
    global STUDIO_URL, AI_CACHE, ITEMS, HEALTH
    HEALTH = health
    STUDIO_URL, AI_CACHE, ITEMS = url, os.path.join(cache, "ai"), items
    threading.Thread(target=_tick, daemon=True).start()


# ------- HTTP -------
def get(path, q):
    """Odpoved na GET /api/ai..., nebo None."""
    if path == "/api/ai":
        return status()
    if path == "/api/ai_settled":
        return {"settled": settled()}
    if path == "/api/ai_items":
        items, known = ITEMS()
        return {"items": items, "known": known}
    if path == "/api/ai_find":
        text, years = split_years(q.get("q", ""))
        return dict(find_text(text), years=years)
    if path == "/api/ai_look":
        return {"hits": find_look(q.get("q", ""), q.get("lang", ""))}
    if path == "/api/ai_item":
        return item_text(int(q["id"]))
    return None
