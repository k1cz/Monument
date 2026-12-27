# -*- coding: utf-8 -*-
"""Trvale mazani z kose. Zarizeni dostane vzdy jen konkretni cisla, ktera clovek videl a potvrdil.

Android appka umi i DELETE v2/trash (cely kos najednou). To se tu schvalne nepouziva: smazalo by i to, co do kose
pribylo az po potvrzeni, treba original videa, ktere se zrovna vymenilo."""
import os
import time

import file_fix
import studio_log
import video_compress

PART = 200      # polozek v jednom pozadavku
PAUSE = 1       # sekund mezi pozadavky
NAMES = 5


def _mine(app, ids):
    """Radky z vybranych, ktere jsou prave ted v kosi prihlaseneho uzivatele."""
    with app.LOCK:
        me = app.my_user_id(app.CAT)
        if me is None:
            raise app.OpError("Nevím, čí koš to je, zkontroluj připojení v Nastavení")
        rows = {r["id"]: dict(r) for r in app.trash_rows(app.CAT, me)}
    return [rows[i] for i in dict.fromkeys(ids) if i in rows]


def _replaced(app, rows):
    """({id: nova polozka} pro originaly zkomprimovanych videi, totez pro fotky s opravou zapsanou do souboru)."""
    comp, fix = app.get_compress(), file_fix.fixer(app)
    videos, photos = {}, {}
    named = {}      # starsi vymeny odebrane ze seznamu komprese jdou poznat uz jen podle nazvu
    with app.LOCK:
        for c in app.CAT.tables["content"].values():
            stem = os.path.splitext(c.get("filename") or "")[0]
            if c.get("type") == 2 and stem.endswith(video_compress.SUFFIX) and not c.get("deleted_at"):
                named.setdefault(stem[:-len(video_compress.SUFFIX)], []).append(c)
    for r in rows:
        i = r["id"]
        job, old = comp.jobs.get(i), comp.past.get(i) or {}
        if job and job["state"] == video_compress.DONE and job.get("new_id"):
            videos[i] = job["new_id"]
        elif old.get("into"):
            videos[i] = old["into"]
        elif r.get("type") == 2 and old.get("tried"):
            same = [c for c in named.get(os.path.splitext(r.get("filename") or "")[0], ())
                    if c.get("user_id") == r.get("user_id") and abs((c.get("duration") or 0) - (r.get("duration") or 0)) <= 1]
            if same:
                videos[i] = same[0]["id"]
        job = fix.jobs.get(i)
        if job and job["state"] == file_fix.DONE and job.get("new_id"):
            photos[i] = job["new_id"]
    return videos, photos


def info(app, ids):
    """Co se smazanim ztrati: podklad pro potvrzeni."""
    if app.CAT is None:
        raise app.OpError("Počkej, až se dokončí stažení katalogu")
    rows = _mine(app, ids)
    videos, photos = _replaced(app, rows)
    with app.LOCK:
        table = app.CAT.tables["content"]
        gone = {i for i, new in (videos | photos).items() if not table.get(new) or table[new].get("deleted_at")}
    names = {r["id"]: r.get("filename") or str(r["id"]) for r in rows}
    return {"ids": list(names), "size": sum(r.get("filesize") or 0 for r in rows),
            "videos": len(videos), "photos": len(photos), "names": [names[i] for i in videos][:NAMES],
            "last": len(gone), "last_names": [names[i] for i in names if i in gone][:NAMES]}


def purge(app, ids):
    """Smaze vybrane polozky z kose nadobro. Co mezitim nekdo z kose vratil, necha byt."""
    app.sync()      # polozku mohl mezitim obnovit telefon
    todo = [r["id"] for r in _mine(app, ids)]
    if not todo:
        raise app.OpError("V koši už nic z toho není")
    error = None
    for n in range(0, len(todo), PART):
        if n:
            time.sleep(PAUSE)
        part = todo[n:n + PART]
        try:
            st, data = app.dev_json("v2/content/now", "DELETE", part, timeout=120)
            if not 200 <= st < 300:
                error = "{} (HTTP {})".format(app.dev_message(data) or "bez vysvětlení", st)
        except Exception as e:
            error = str(e) or type(e).__name__      # neopakuje se, zarizeni mohlo mazat i bez odpovedi
        if error:
            break
    left, stale = todo, False
    for delay in (0, 0.4, 0.8, 1.5, 3):     # zmena se do logu transakci propise se zpozdenim
        time.sleep(delay)
        try:
            app.sync()
        except Exception:
            stale = True
            break
        with app.LOCK:
            left = [i for i in todo if i in app.CAT.tables["content"]]
        if not left:
            break
    studio_log.note("trash", "Deleted for good: {} of {}{}".format(len(todo) - len(left), len(todo), ", " + error if error else ""))
    if error and left:
        if len(left) == len(todo):
            raise app.OpError("Zařízení smazání odmítlo nebo neodpovědělo: {}".format(error))
        return {"ok": True, "warning": "Smazala se jen část, zbytek zůstal v koši"}
    return {"ok": True, "stale": True} if left or stale else {"ok": True}
