# -*- coding: utf-8 -*-
"""
Co Studio prave dela a co ceka na Monument: podklad pro listu dole na kazde strance (work_page.py).

Posila se s prubeznym dotazem stranky (/api/status), takze:
  - cte se jen pamet Studia, zarizeni, disk ani index hledani se na nic neptaji
  - nebere se app.LOCK ani zamky front; jinak by lista zamrzla zrovna ve chvili, kdy ma rict, na cem se ceka. list(d.values())
    je v Pythonu jeden nedelitelny krok, takze cteni bez zamku je bezpecne.
Nova fronta: pridat funkci do READ a popisek do work_page.py.
"""
import time

import ai_search, backup_check, copy_to_me, file_fix, motion_store, night, people_match, photo_book, phone_videos, photo_edit, photo_kinds, photo_repair, photo_turns
import studio_log, thumb_fill, updates
import video_compress as vc

ALIVE = 30              # hledani pohyblivych fotek nema rozdelanou polozku, pracuje, kdyz nejakou v teto dobe (s) dokoncilo


def why(app, kind, allowed, resting=0):
    """Proc fronta ted stoji: (duvod, za kolik sekund to skonci nebo v kolik hodin, None = nevi se)."""
    if app.WATCH.holds():
        return "down", None
    if updates.held():
        return "restart", None
    if resting > time.time():
        return "rest", round(resting - time.time())
    if allowed:
        return "next", None
    h = night.hint(kind) if kind in night.KINDS else None
    if h:
        if h["halted"] is not None:
            return "halted", None
        if h["ended"] or not h["active"]:
            return "night", h["from"]
        if not h["mine"] or h["block"]:
            return "phone" if h["mine"] and h["block"] == "phone" else "next", None
    return "settle", max(0, round(ai_search.SETTLE - app.HEALTH.steady()))


def line(k, run, wait=0, filing=0, phase=None, part=None, done=None, total=None, reason=(None, None), **kw):
    """wait = kolik polozek ceka, az na ne u Monumentu prijde rada; filing = kolik jich uz ma a jeste je nezaradil."""
    out = dict(kw, k=k, run=bool(run), wait=max(0, wait), filing=filing, phase=phase, part=part and round(part, 3), done=done, total=total)
    if not run and reason[0]:
        out.update(why=reason[0], until=reason[1])
    return {a: b for a, b in out.items() if b is not None}


def queue(app, k, q, kind, queued, waiting=None):
    """Fronty s praci po jedne polozce: otaceni, opravy do souboru, kopie."""
    if q is None:
        return
    now = q.now
    at = now["id"] if isinstance(now, dict) else now
    jobs = [j for j in list(q.jobs.values()) if j["id"] != at]
    todo, filing = [j for j in jobs if j["state"] == queued], [j for j in jobs if j["state"] == waiting] if waiting else []
    if now is not None or todo or filing:
        now = now if isinstance(now, dict) else {}
        # co uz Monument zpracovava, na radu neceka: duvod cekani patri jen polozkam ve fronte
        reason = why(app, kind, any(q.allowed_now(j) for j in todo), q.resting) if todo else why(app, kind, True, q.resting)
        yield line(k, at is not None, len(todo), len(filing), now.get("phase"), now.get("part"), reason=reason)


def turns(app):
    return queue(app, "turn", photo_turns.TURNER, "turn", photo_turns.QUEUED)


def fixes(app):
    return queue(app, "fix", file_fix.FIXER, "fix", file_fix.QUEUED, file_fix.WAITING)


def copies(app):
    return queue(app, "copy", copy_to_me.COPIER, "copy", copy_to_me.QUEUED, copy_to_me.WAITING)


def compress(app):
    c = app.COMPRESS
    if c is None:
        return
    now = {k: dict(v) for k, v in list(c.now.items())}
    busy = {v["id"] for v in now.values()}
    for k, state in (("compress", vc.QUEUED), ("replace", vc.SEND)):
        todo, n = [j for j in list(c.jobs.values()) if j["state"] == state and j["id"] not in busy], now.get(state)
        if n or todo:
            yield line(k, n, len(todo), phase=n and n["phase"], part=n and n["part"], off=bool(n) and n["phase"] in night.OFFLINE or None,
                       reason=why(app, k, any(c.allowed_now(j) for j in todo), c.resting))


def backup(app):
    b = app.BACKUP
    if b is None:
        return
    filing = len(b.pending)
    if b.busy.locked():
        j = dict(b.job)
        phase, whole = j["phase"] or "verify", j["all_bytes"]
        send = phase == "send"
        yield line("backup", True, j["total"] - j["done"] - 1 if send else 0, filing, phase,
                   j["bytes"] / whole if whole and phase in ("send", "read", "compare") else None,
                   *((j["done"], j["total"]) if phase in ("send", "read", "compare") else (None, None)), off=phase in ("scan", "read") or None)
    elif b.wanted or filing:
        yield line("backup", False, 0, filing, reason=why(app, "backup", not b.wanted or app.may_start(True)))


def phone(app):
    """Soubory, ktere uz telefon poslal cele a Studio je predava Monumentu."""
    v = phone_videos._videos
    todo = [dict(j) for j in list(v.jobs.values()) if "sent" in j and "id" not in j and "failed" not in j] if v else []
    on = [j for j in todo if j["sent"] or "making" in j]
    if todo:
        j = on[0] if on else {}
        small = "making" in j
        yield line("phone", on, len(todo) - len(on), phase="making" if small else "upload" if on else None, off=small or None,
                   part=j["making"] if small else min(1, j["sent"] / j["size"]) if on else None, reason=why(app, "phone", app.may_start(True)))


def index(app):
    if ai_search.running():
        # kazdy druh zpracovani jde vlastnim tempem; ukazuje se soucet a nejdelsi odhad
        stages = [s for s in list(ai_search._index["stages"].values()) if s["total"]]
        done, total = (sum(s[x] for s in stages) for x in ("done", "total"))
        eta = [s["left"] for s in stages if s["left"] and s["done"] < s["total"]]
        yield line("index", True, part=done / total if total else None, done=done if total else None, total=total or None, eta=max(eta, default=None),
                   stuck=bool(ai_search._index.get("waiting")) or None)


def scan(app):
    t = photo_turns.TURNER
    if t and t.scan["phase"]:
        s = dict(t.scan)
        yield line("scan", not s["paused"], phase=s["phase"], part=s["done"] / s["total"] if s["total"] else None,
                   done=s["done"] if s["total"] else None, total=s["total"] or None, eta=s["left"], stuck=s["waiting"] or None, reason=("next", None))


def motions(app):
    m = motion_store.STORE
    if m and m.on and m.queue:
        run = time.monotonic() - m.worked < ALIVE
        yield line("motion", run, left=len(m.queue), reason=why(app, "motion", app.may_start(m.asked), m.resting))


def thumbs(app):
    f = thumb_fill.FILL
    if f and f.on:
        run = f.running()
        sleeps = f.night and not night.free()
        yield line("thumbs", run, part=f.done / f.total if f.total else None, done=f.done if f.total else None, total=f.total or None, left=len(f.queue) or None,
                   eta=f.pace and f.pace * len(f.queue) or None, reason=("night", night.NIGHT.s["from"]) if sleeps else why(app, "thumbs", app.may_start(f.asked), f.resting))


def check(app):
    c = backup_check.CHECKER
    for one in list(c.copies) if c else ():
        if one.want:
            j, waits = dict(one.job), one.waiting
            hint = night.hint("check") if waits == "night" else None
            yield line("check", one.phase and not waits, phase=one.phase, off=True, part=j["bytes"] / j["all_bytes"] if j["all_bytes"] and one.phase == "read" else None,
                       done=j["done"] if j["total"] else None, total=j["total"] or None,
                       reason=("night", hint and hint["from"]) if waits == "night" else ("offline", None) if waits else ("next", None))


def once(app):
    """Jednorazove prace, na ktere clovek obvykle ceka primo na strance."""
    for j in list(app.EXPORT_JOBS.values()):
        if not j["finished"]:
            yield line("export", True, j["total"] - j["done"] - 1, part=j["done"] / j["total"] if j["total"] else None, done=j["done"], total=j["total"])
    f = app.FILMS
    if f and f.running():
        j = dict(f.job)
        yield line("film", True, part=j["done"] / j["total"] if j["total"] else None, done=j["done"], total=j["total"], phase=j["phase"],
                   off=j["phase"] == "join" or None)
    r = photo_repair.JOB
    if r and r["phase"] not in ("done", "error", "cancelled"):
        yield line("repair", True, part=r["part"] or None, off=r["phase"] != "load" or None)
    if photo_edit.cutting():
        yield line("edit", True, off=True)
    b = photo_book.making()
    if b:
        yield line("book", True, part=b["done"] / b["total"], done=b["done"], total=b["total"])
    if photo_kinds._job["proc"]:
        yield line("kinds", True, off=True)
    who = people_match.MATCHER
    if who and who.learn:
        at, of = who.learn
        yield line("people", True, part=at / of if of else None, done=at, total=of or None, off=True)
    t = photo_turns.TURNER
    for job in (app.FFMPEG_JOB, f.setup if f else {}, dict(who.setup, running=who.setup["busy"], bytes=who.setup["done"]) if who else {}):
        if job.get("running"):
            yield line("install", True, part=job["bytes"] / job["size"] if job.get("size") else None, off=True)
    if t and t.heif["busy"]:
        yield line("install", True, off=True)


READ = (once, phone, compress, turns, fixes, copies, backup, scan, index, check, motions, thumbs)


def brief(app):
    out = []
    for read in READ:
        try:
            for j in read(app):
                if j["run"] and not j.get("off") and app.WATCH.holds():
                    j["stuck"] = True
                out.append(j)
        except Exception as e:          # kvuli liste nesmi prestat fungovat prubezny dotaz stranky
            studio_log.note("error", "Work bar, {}: {!r}".format(read.__name__, e), ("work", read.__name__))
    return out


def get(path):
    if path == "/work.js":
        from work_page import JS
        return "text/javascript; charset=utf-8", JS
    return None
