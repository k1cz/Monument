# -*- coding: utf-8 -*-
"""
Opravy zapsane primo do souboru fotky, aby platily i mimo Monument.

Oprava data a otoceni meni na zarizeni jen katalog, ulozeny original zustava. Prepsat ho na miste nejde bezpecne
(katalog drzi jeho otisk), proto se opraveny soubor nahraje jako nova fotka:
  1. original se stahne a do jeho EXIF se zapise datum, poloha a otoceni; obrazova data se neprekoduji
     Zarizeni smaze nahranou fotku se stejnym obrazem, jaky uz ma, i kdyz je predloha v kosi (overeno 24. 12. 2026 na
     umelych obrazcich). Neotocene fotce se proto v hlavicce ubere posledni radek bodu.
  2. nahraje se pod novym nazvem, stahne zpatky a porovna, prenesou se alba a oblibene
  3. ceka se na cloveka; teprve po jeho potvrzeni jde puvodni fotka do kose
Co se neprenese (treba lide), to se ukaze a puvodni fotka zustane, dokud to clovek zvlast nepotvrdi.
"""
import hashlib, os, shutil, time

import exif_write, photo_dates
from copy_to_me import DONE, QUEUED, SHOWN, WAITING, CopyError, Copier, Unavailable, _live
from file_fix_page import JS
from pc_backup import upload

REVIEW = "review"           # nova fotka je v Monumentu a overena, ceka se na potvrzeni
STOP_AFTER = 2              # po tolika chybach za sebou se zbytek fronty zrusi; po smazani zarizenim hned
SUFFIX = "_exif"            # jiny nazev je nutny: soubor se stejnym zarizeni po nahrani jednou zahodilo. _opraveno dava photo_repair


class FixError(CopyError):
    pass


def candidates(app):
    """Vlastni JPEG z knihovny, ktere maji opravu jen v katalogu, od nejnovejsich."""
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
        if me is None:
            return []
        rows = [c for c in app.CAT.tables["content"].values()
                if _live(c) and c["type"] == 1 and c.get("user_id") == me and photo_dates.is_jpeg(c)]
        out = [{"id": c["id"], "n": c.get("filename"), "s": app.shot_time(c), "date": bool(photo_dates.record(c)),
                "edited": bool(c.get("edited"))} for c in rows if c.get("edited") or photo_dates.record(c)]
    return sorted(out, key=lambda x: (-(x["s"] or 0), x["id"]))


def state_of(row):
    """Na cem oprava zavisi. Kdyz se to do potvrzeni zmeni, nova fotka uz neodpovida."""
    return [row.get("checksum"), row.get("taken_at"), bool(row.get("edited"))]


class Fixer(Copier):
    # Co zarizeni jednou smazalo, smaze znovu: podruhe se to neposila a fronta se zastavi.
    drops, dropped = 1, "Monument novou verzi hned po nahrání smazal. Původní fotka zůstala."

    def __init__(self, app, folder):
        super().__init__(app, folder)
        self.bad, self.halted = 0, 0        # chyby za sebou; kolik fotek se kvuli nim z fronty vyradilo
        self.dev = app.CompressDevice()

    # ---- pokyny uzivatele ----
    def add(self, ids):
        can = {c["id"]: c for c in candidates(self.app)}
        with self.lock:
            n = 0
            for i in ids:
                old = self.jobs.get(i)
                if i not in can or old and old["state"] in (QUEUED, WAITING, REVIEW):
                    continue
                self.asked.add(i)
                self.jobs[i] = {"id": i, "name": can[i]["n"] or "", "size": 0, "state": QUEUED, "at": time.time()}
                n += 1
            self.bad = self.halted = 0
            if not n:
                raise FixError("Ve výběru není žádná fotka s opravou k zapsání")
            self.save()
        self.wake.set()

    def retry(self):
        self.bad = self.halted = 0
        super().retry()

    def fail(self, job, e):
        super().fail(job, e)
        with self.lock:
            if not job.get("since"):    # k nahrani nedoslo, vada je v te jedne fotce
                return
            self.bad += STOP_AFTER if str(e) == self.dropped else 1
            if self.bad >= STOP_AFTER:
                rest = [k for k, j in self.jobs.items() if j["state"] == QUEUED and not j.get("new_id")]
                for k in rest:
                    del self.jobs[k]
                self.halted += len(rest)
                self.save()

    def reviewed(self, ids):
        jobs = [self.jobs.get(i) for i in ids]
        if not jobs or any(not j or j["state"] != REVIEW for j in jobs):
            raise FixError("Fotka už je v jiném stavu, obnov stránku")
        return jobs

    def confirm(self, ids, accepted=False):
        """Clovek videl obe verze a chce puvodni do kose. accepted = i kdyz se neco neprenslo."""
        with self.lock:
            for j in self.reviewed(ids):
                self.asked.add(j["id"])
                j.update(state=QUEUED, confirmed=True, accepted=accepted, tries=0, next=0)
            self.save()
        self.wake.set()

    def undo(self, ids):
        """Necha puvodni fotku a novou da do kose, pokud tam nebyla uz predtim."""
        with self.lock:
            jobs = self.reviewed(ids)
        new = [j["new_id"] for j in jobs if not j.get("existing") and _live(self.row(j["new_id"]))]
        if new:
            self.dev.op({"op": "trash", "ids": new})
        with self.lock:
            for j in jobs:
                self.jobs.pop(j["id"], None)
            self.save()

    def status(self):
        with self.lock:
            out = super().status()
            jobs = sorted((j for j in self.jobs.values() if j["state"] == REVIEW), key=lambda j: j["at"])
            busy = {j["id"] for j in self.jobs.values() if j["state"] in (QUEUED, WAITING, REVIEW)}
            out["n"][REVIEW], out["halted"] = len(jobs), self.halted
            out["review"] = [{k: j.get(k) for k in ("id", "new_id", "name", "when", "turn", "place", "lost")} for j in jobs[:SHOWN]]
        out["todo"] = [c for c in candidates(self.app) if c["id"] not in busy]
        return out

    # ---- jedna fotka ----
    def original(self, job):
        row = super().original(job)
        if not self.dev.mine(row):
            raise FixError("Opravit jde jen vlastní fotky")
        if job.get("new_id") and job["was"] != state_of(row):
            raise FixError("Fotka se mezitím změnila, nová verze už neodpovídá. Dej ji do koše a zapiš opravu znovu.")
        return row

    def details(self, job, row):
        try:
            lost = self.dev.transfer(job["id"], job["new_id"])
        except (RuntimeError, OSError) as e:
            raise Unavailable("Zařízení neodpovídá: {}".format(e)) from e
        new = self.row(job["new_id"])
        if row.get("location_id") and not new.get("location_id") and not self.app.gps(new) and "place" not in lost:
            lost.append("place")
        self.update(job, lost=lost)

    def finish(self, job):
        """Nova fotka je overena. Bez potvrzeni, nebo kdyz se neco neprenslo, se dal nic nedela."""
        go = job.get("confirmed") and (not job["lost"] or job.get("accepted"))
        self.bad = 0
        self.clean(job["id"])
        if not go:
            return self.update(job, state=REVIEW, confirmed=False, accepted=False, error=None, tries=0)
        self.update(job, confirmed=False, accepted=False)      # po chybe se clovek rozhodne znovu
        self.swap(job)
        self.update(job, state=DONE, error=None, finished=time.time())

    def swap(self, job):
        """Puvodni fotku da do kose. Nova uz je overena; tesne predtim se jeste zjisti, ze v knihovne opravdu je."""
        old, new = self.row(job["id"]), self.row(job["new_id"])
        if not _live(new) or not self.dev.mine(new) or new.get("checksum") != job["sha1"] or job["new_id"] == job["id"]:
            raise FixError("Nová verze v knihovně není v pořádku, původní fotka zůstala")
        self.dev.remember(old)      # aby ji zaloha z PC po vysypani kose nenahrala znovu
        self.dev.op({"op": "trash", "ids": [job["id"]]})

    def copy(self, job, row):
        """Pripravi opraveny soubor a nahraje ho."""
        app, cid, size = self.app, job["id"], row.get("filesize") or 0
        self.clean(cid)
        os.makedirs(self.home(cid))
        if shutil.disk_usage(self.home(cid)).free < 2 * size + (1 << 30):
            raise FixError("Na disku není dost místa")
        stem, ext = os.path.splitext(app.safe_name(row.get("filename"), cid))
        path = os.path.join(self.home(cid), stem + SUFFIX + ext)
        with open(path, "wb") as f:
            got, sha1 = self.read(cid, self.phase("download", size), f)
        if got != size:
            raise Unavailable("Stažený originál nemá správnou velikost")
        if (row.get("checksum") or "").lower() != sha1:
            raise FixError("Stažený originál neodpovídá údajům v Monumentu")
        fix = photo_dates.record(row)
        when, pos = (app.shot_time(row), fix.get("pos")) if fix else (None, None)
        turn = self.turn(cid, row)
        if when is None and not turn:
            raise FixError("Na téhle fotce už není co opravit")
        with open(path, "rb") as f:
            raw = f.read()
        try:
            new = exif_write.stamp(raw, when, pos, turn)
            if not turn:
                new = exif_write.trim(new)
            same = exif_write.picture(raw) == exif_write.picture(new)
        except ValueError as e:
            raise FixError("Do tohohle souboru opravu zapsat nejde") from e
        if not same:
            raise FixError("Do tohohle souboru opravu zapsat nejde")
        with open(path, "wb") as f:
            f.write(new)
        self.update(job, size=len(new), sha1=hashlib.sha1(new).hexdigest(), was=state_of(row), when=when, turn=turn, place=bool(pos),
                    confirmed=False, accepted=False)
        new_id, fresh = upload(path, len(new), max(0, int(row.get("taken_at") or 0)), app.backup_send,
                               self.phase("upload", len(new)))
        if type(new_id) is not int or new_id == cid:
            raise FixError("Monument novou verzi nepřijal jako samostatný soubor")
        self.update(job, new_id=new_id, existing=not fresh, since=time.time(), verified=False)

    def turn(self, cid, row):
        """O kolik stupnu je fotka v Monumentu otocena; jinou upravu do souboru zapsat neumime."""
        if not row.get("edited"):
            return 0
        header = self.app.get_original(cid)[0].get("x-monument-edits")
        deg = self.app.edit_rotation(header)
        if not header or deg is None:
            raise FixError("Fotka je upravená v mobilu (ořez, filtr), taková úprava se do souboru zapsat nedá")
        return deg


FIXER = None


def fixer(app):
    global FIXER
    with app.LOCK:
        if FIXER is None:
            FIXER = Fixer(app, os.path.join(app.CACHE_DIR, "filefix"))
        return FIXER


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/file_fix.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/filefix":
        return "application/json", fixer(app).status()
    return None


def post(app, path, p):
    if path != "/api/filefix":
        return None
    act, m = p.get("do"), fixer(app)
    if app.CAT is None or app.NEEDS_FULL:
        raise FixError("Počkej, až se dokončí stažení katalogu")
    if act == "add":
        m.add(list(dict.fromkeys(app._ids(p))))
    elif act == "confirm":
        m.confirm(list(dict.fromkeys(app._ids(p))), p.get("accepted") is True)
    elif act == "undo":
        m.undo(list(dict.fromkeys(app._ids(p))))
    elif act in ("retry", "cancel", "clear"):
        getattr(m, act)()
    else:
        raise FixError("Neznámá akce")
    return m.status()
