# -*- coding: utf-8 -*-
"""
Razitka ve fotkach: nazev telefonu, vypalene datum a popisky aplikaci, ktere na fotku pridal vlastni fotak nebo telefon.

V knihovne se hledaji podle textu, ktery uz precetlo hledani podle obsahu (tabulka txt), ze zarizeni se tedy necte nic.
Kde presne na fotce razitko je, najde az stamp_find.py po otevreni fotky v editoru, a maze ho guma.
Bere se jen to, co je na seznamu nize. Vodoznaky, ktere chrani cizi praci (nahled od fotografa, fotobanka, podpis, adresa webu),
fotku vyradi a popisek, ze obrazek delala AI, zustava. Co je na fotce napsane jinak (dresy, cedule), neni razitko.
"""
import datetime
import json
import os
import re
import sqlite3
import threading
import time

import ai_search
import photo_dates
from ai_search import fold

FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "stamps.json")     # git ho ignoruje
LOCK = threading.Lock()
STATE = None                # {id: [otisk souboru, "done" | "no"]}
FOUND = {"key": None, "data": None}

# Radky se porovnavaji po fold() a bez mezer, cteni textu mezery casto vynecha.
_CAMERA = re.compile(r"(dual|triple|quad|penta|matrix)camera$|^shoton\w*\d|^(shot|captured|taken)(on|with|by)(mi|redmi|poco|xiaomi|huawei|honor|"
                     r"oneplus|realme|oppo|vivo|galaxy|samsung|iphone|pixel|moto|nokia|nothing|xperia)")
# pred nazvem muze byt zbytek ikony (88, O), za nim jmeno majitele
_PHONE = re.compile(r"^\w{0,2}?(galaxy(s|a|m|z|f|j|note|xcover)\w*\d|(redmi|poco|xiaomi|huawei|honor|oneplus|realme|oppo|vivo|pixel|iphone)\w*\d)\w*$")
_APP = re.compile(r"^(faceapp|phototag|windowsphoneapp|picsart|inshot|photogrid|piccollage|retrica|camera360|youcam\w*|b612|kinemaster|"
                  r"(made|created|edited)with(faceapp|picsart|inshot|photogrid|piccollage|retrica|vsco|snapseed|canva|capcut))$")
_FOREIGN = re.compile(r"nahled|preview|watermark|vodoznak|shutterstock|gettyimages|istock|alamy|adobestock|dreamstime|depositphotos|123rf|"
                      r"profimedia|fotobanka|copyright|allrightsreserved|photoby|photography|fotograf|^(proof|sample|vzorek)$")
_SIGNED = re.compile(r"©|\(c\)\s*\w|(^|\s)@\w{3}|www\.|https?:|\w\.(cz|sk|com|net|org|eu|de|pl)\b|^\W*foto\s*:", re.I)
_AI_MADE = re.compile(r"^(obsahgenerovany|aigenerated|generatedby?ai|generatedwithai)")
_DATE = re.compile(r"^\W*(\d{4}|['’`´]?\s?\d{1,2})\s*[.\-/:, ]\s*(\d{1,2})\s*[.\-/:, ]\s*(\d{4}|['’`´]?\d{2})(?:\D{0,3}(\d{1,2})[:.](\d\d)(?:[:.]\d\d)?\s*([ap]m)?)?\W*$", re.I)
_PLAIN = re.compile(r"^\D?(\d{8})$")
MOST = 9                    # vic textu na fotce znamena letak, obal nebo dokument
ALONE = 3


def line_kind(s):
    """camera, phone, app, date, foreign, ai, nebo None."""
    w = fold(s).replace(" ", "")
    if _SIGNED.search(s) or _FOREIGN.search(w):
        return "foreign"
    if _AI_MADE.search(w):
        return "ai"
    if _CAMERA.search(w):
        return "camera"
    if _PHONE.match(w):
        return "phone"
    if _APP.match(w):
        return "app"
    return "date" if read_dates(s) else None


def foreign(lines):
    """Chrani fotku vodoznak nekoho jineho? I nezname slovo, ktere se opakuje pres celou fotku."""
    words = [fold(x).replace(" ", "") for x in lines]
    return any(line_kind(x) == "foreign" for x in lines) or any(len(w) > 4 and words.count(w) > 2 for w in words)


def read_dates(s, now=None):
    """Mozna data z radku jako [(cas, zna se i hodina)], nejpravdepodobnejsi prvni. Cas je mistni cas cteny jako UTC, stejne jako v Monumentu."""
    m, clock = _DATE.match(s), None
    if m:
        a, b, c = (re.sub(r"\D", "", x) for x in m.groups()[:3])
        if m[4]:
            clock = int(m[4]) % 12 + (12 if m[6].lower() == "pm" else 0) if m[6] else int(m[4]), int(m[5])
        quoted = bool(re.match(r"\W*['’`´]", s))
    else:
        m = _PLAIN.match(s.strip())
        if not m:
            return []
        a, b, c = (m[1][:2], m[1][2:4], m[1][4:]) if m[1][4:6] in ("19", "20") else (m[1][:4], m[1][4:6], m[1][6:])
        quoted = False
    first = len(a) == 4 or quoted
    orders = [(a, b, c)] if first else [(c, b, a), (c, a, b)] + ([(a, b, c)] if len(c) == 2 else [])
    now, out = time.time() if now is None else now, []
    for y, mo, d in orders:
        if len(y) not in (2, 4) or len(d) > 2:
            continue
        y = int(y)
        if y < 100:
            y += 2000 if 2000 + y <= time.gmtime(now).tm_year else 1900
        try:
            h, mi = clock or (12, 0)
            t = int(datetime.datetime(y, int(mo), int(d), h, mi, tzinfo=datetime.timezone.utc).timestamp())
        except ValueError:
            continue
        if photo_dates.NO_DATE < t < now + 86400 and (t, bool(clock)) not in out:
            out.append((t, bool(clock)))
    return out


def has_stamp(lines, dated):
    """Je podle prectenych radku na fotce razitko? dated = fotku vyfotil znamy fotak a datum ma v poradku,
    datum na ni je pak skoro vzdycky dres, cedule nebo obal."""
    if len(lines) > MOST or foreign(lines):
        return False
    kinds = [line_kind(x) for x in lines]
    return "camera" in kinds or "app" in kinds or len(lines) <= ALONE and ("phone" in kinds or "date" in kinds and not dated)


# ======================= rozhodnuti cloveka =======================
def state():
    """Volat se zamcenym LOCK."""
    global STATE
    if STATE is None:
        try:
            with open(FILE, encoding="utf-8") as f:
                STATE = {int(k): v for k, v in json.load(f).items()}
        except FileNotFoundError:
            STATE = {}
    return STATE


def mark(app, cid, what):
    """done = uz je vymazane v nove kopii, no = razitko to neni; None vrati fotku mezi cekajici."""
    if what not in ("done", "no", None):
        raise ValueError("Neznámá akce")
    with app.LOCK:
        c = app.CAT.tables["content"].get(cid) if app.CAT else None
        if not c:
            raise ValueError("Položka neexistuje")
        sum_ = c.get("checksum")
    with LOCK:
        new = dict(state())
        new.pop(cid, None)
        if what:
            new[cid] = [sum_, what]
        app.write_atomic(FILE, json.dumps(new, separators=(",", ":")))
        STATE.clear()
        STATE.update(new)
    return {"ok": True}


# ======================= knihovna =======================
def found(app):
    """({id fotek s razitkem}, kolika fotkam se text jeste necetl). Pocita se znovu jen po zmene knihovny nebo indexu."""
    path = ai_search.db_file()
    stamp = [os.path.getmtime(p) if os.path.isfile(p) else 0 for p in (path, path + "-wal")]
    with app.LOCK:
        key = (app.REV, stamp)
        if FOUND["key"] == key:
            return FOUND["data"]
        own = {c["id"]: dict(c) for c in app.own_items(app.CAT) if c["type"] == 1}
        items = {i: ver for i, video, ver in app.ai_items()[0] if i in own}
    hit, seen, now = set(), set(), time.time()
    if stamp[0]:
        db = ai_search.open_index(path)
        try:
            seen = {c for c, ver in db.execute("SELECT cid, ver FROM done WHERE kind='text' AND (ok=1 OR tries>=3)") if items.get(c) == ver}
            for cid, body in db.execute("SELECT cid, body FROM txt WHERE kind='text'"):
                if cid in seen and has_stamp(body.split("\n"), bool(own[cid].get("camera_id")) and photo_dates.suspect(app, own[cid], now) is None):
                    hit.add(cid)
        except sqlite3.Error:       # index se zrovna opravuje nebo je z novejsi verze
            pass
        finally:
            db.close()
    FOUND.update(key=key, data=(hit, len(items) - len(seen)))
    return FOUND["data"]


def lists(app):
    """Pro Uklid: co ceka, co uz je vymazane a kolika fotkam se text jeste necetl."""
    hit, unread = found(app)
    with app.LOCK, LOCK:
        content, known = app.CAT.tables["content"], state()
        said = {i: v[1] for i, v in known.items() if i in content and content[i].get("checksum") == v[0] and not content[i].get("deleted_at")}
        when = {i: app.shot_time(content[i]) or 0 for i in hit.union(said) if i in content}
        size = {i: [content[i].get("filesize") or 0, content[i].get("width") or 0, content[i].get("height") or 0] for i in when}
    newest = lambda ids: sorted(ids, key=lambda i: (-when[i], -i))
    return {"stamps": newest(i for i in hit if i in when and i not in said), "stamped": newest(i for i, w in said.items() if w == "done"),
            "unread": unread, "info": size}


def post(app, path, p):
    if path != "/api/stamps":
        return None
    return mark(app, p.get("id"), p.get("do"))
