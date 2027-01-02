# -*- coding: utf-8 -*-
"""
Opravy zapsane primo do souboru fotky, aby platily i mimo Monument.

Oprava data a otoceni meni na zarizeni jen katalog, ulozeny original zustava. Prepsat ho na miste nejde bezpecne
(katalog drzi jeho otisk), proto se opraveny soubor nahraje jako nova fotka:
  1. original se stahne a do jeho EXIF se zapise datum, poloha a otoceni; obrazova data se neprekoduji
     Zarizeni smaze nahranou fotku se stejnym obrazem, jaky uz ma, i kdyz je predloha v kosi (overeno 24. 12. 2026 na
     umelych obrazcich). Neotocene fotce se proto v hlavicce ubere posledni radek bodu; kdyz zarizeni fotku
     presto smaze (stejna uz tam je, treba z drivejsiho pokusu), posle se znovu o radek kratsi.
  2. nahraje se pod novym nazvem, stahne zpatky a porovna, prenesou se alba a oblibene
  3. ceka se na cloveka; teprve po jeho potvrzeni jde puvodni fotka do kose
Stejnou cestou se fotka JPEG rovnou otoci (spin), v Monumentu se pak vubec neupravuje.
Co se neprenese, to se ukaze a puvodni fotka zustane, dokud to clovek zvlast nepotvrdi. Lidi zarizeni na nove fotce
rozpozna samo (24. 12. 2026 behem par minut, i kdyz uz byla puvodni v kosi), proto se na ne jen obcas podiva.
"""
import hashlib, os, shutil, time

import exif_write, motion_store, night, people_marks, photo_dates, photo_turns, studio_log
from copy_to_me import DONE, ERROR, QUEUED, REST, SHOWN, WAITING, CopyError, Copier, InTrash, Unavailable, _live
from file_fix_page import JS
from pc_backup import upload

REVIEW = "review"           # nova fotka je v Monumentu a overena, ceka se na potvrzeni
EDITED = "edited"           # fotka je upravena v mobilu, ceka se, jestli se ma ulozit bez te upravy
LEFT = "left"               # clovek ji chce nechat, jak je; znovu se nabidne, az kdyz se zmeni
OLD_REFUSAL = "Fotka je upravená v mobilu (ořez, filtr), taková úprava se do souboru zapsat nedá"     # tak to hlasila starsi verze
STOP_AFTER = 3              # po tolika ruznych fotkach za sebou, ktere se nepovedly az po nahrani, si fronta da prestavku
LONGEST_REST = 3600         # prestavky se prodluzuji nejvys na tolik (s)
LOOK = 60                   # jak casto (s) se zjistuje, jestli uz zarizeni na novych fotkach rozpoznalo lidi
LOOK_LIMIT = 3600           # jak dlouho (s) po nahrani se to zjistuje
SUFFIX = "_exif"            # jiny nazev je nutny: soubor se stejnym zarizeni po nahrani jednou zahodilo. _opraveno dava photo_repair


class FixError(CopyError):
    pass


# proc exif_write soubor odmitl
WHY = {"neni JPEG": "Soubor není JPEG, i když se tak jmenuje",
       "poskozena hlavicka JPEG": "Soubor má poškozenou hlavičku JPEG, opravu do něj zapsat nejde",
       "poskozeny EXIF": "Soubor má poškozené údaje EXIF, opravu do nich zapsat nejde",
       "EXIF je moc velky": "Údaje EXIF v souboru jsou plné, oprava se do nich nevejde",
       "rozmer JPEG nejde zmensit": "Z fotky nejde ubrat řádek bodů bez přepočítání obrazu, Monument by ji smazal jako stejnou"}


TAKEN = "Fotka se právě otáčí nebo čeká na potvrzení v Opravách do souborů"
SHOT = ("aperture", "exposure_time", "focal_length", "iso")     # tyhle udaje cte zarizeni ze souboru

OTHER = "Monument místo původní fotky vydává jiný soubor, než má v seznamu. Pro jistotu jsem do něj nic nezapsal."


class PhoneEdit(FixError):
    """Orez nebo filtr z mobilu, do souboru se zapsat neda. O dalsim rozhodne clovek."""


def candidates(app):
    """Vlastni JPEG z knihovny, ktere maji opravu jen v katalogu, od nejnovejsich."""
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
        if me is None:
            return []
        rows = [c for c in app.CAT.tables["content"].values()
                if _live(c) and c["type"] == 1 and c.get("user_id") == me and photo_dates.is_jpeg(c)]
        out = [{"id": c["id"], "n": c.get("filename"), "s": photo_dates.true_time(app, c), "date": bool(photo_dates.record(c)),
                "edited": bool(c.get("edited"))} for c in rows if c.get("edited") or photo_dates.record(c)]
    return sorted(out, key=lambda x: (-(x["s"] or 0), x["id"]))


def state_of(row):
    """Na cem oprava zavisi. Kdyz se to do potvrzeni zmeni, nova fotka uz neodpovida."""
    return [row.get("checksum"), photo_dates.record(row)["s"] if photo_dates.held(row) else row.get("taken_at"), bool(row.get("edited"))]


class Fixer(Copier):
    # Zarizeni smaze i fotku stejnou jako nektera v kosi, treba drivejsi pokus. Dalsi pokus je proto vzdy o radek kratsi.
    drops, dropped = 3, "Monument novou verzi hned po nahrání smazal. Původní fotka zůstala."

    def __init__(self, app, folder):
        super().__init__(app, folder)
        self.bad, self.rest = 0, REST       # chyby za sebou; jak dlouha bude pristi prestavka
        self.looked = 0                     # kdy se naposledy zjistovali lide
        self.sent = False                   # nahrala se prave otocena fotka?
        self.dev = app.CompressDevice()
        for j in self.jobs.values():
            if j["state"] == ERROR and j.get("error") == OLD_REFUSAL:
                j.update(state=EDITED, error=None)

    # ---- pokyny uzivatele ----
    def add(self, ids):
        can = {c["id"]: c for c in candidates(self.app)}
        with self.lock:
            n = 0
            for i in ids:
                old = self.jobs.get(i)
                if i not in can or old and old["state"] in (QUEUED, WAITING, REVIEW, EDITED):
                    continue
                self.asked.add(i)
                self.jobs[i] = {"id": i, "name": can[i]["n"] or "", "size": 0, "state": QUEUED, "at": time.time()}
                n += 1
            if not n:
                raise FixError("Ve výběru není žádná fotka s opravou k zapsání")
            self.resume()

    # ---- otoceni rovnou do noveho souboru ----
    def spin(self, turns, hand=False):
        """turns = {id: o kolik stupnu po smeru hodin otocit proti tomu, jak fotka v Monumentu lezi ted}.

        hand = clovek otocil jednu fotku v detailu a ceka na ni, na nocni rezim se neodklada.
        """
        app = self.app
        with app.LOCK:
            own = {c["id"]: c for c in app.own_items(app.CAT) if c["type"] == 1 and photo_dates.is_jpeg(c)}
        old_way = {i for i, j in list(photo_turns.turner(app).jobs.items()) if j["state"] == photo_turns.QUEUED}
        fixes = {c["id"] for c in candidates(app)}
        with self.lock:
            if not turns or any(i not in own or d not in (90, 180, 270) for i, d in turns.items()):
                raise FixError("Otočit jde jen vlastní fotka JPEG z knihovny")
            if old_way & set(turns) or any(self.begun(self.jobs.get(i)) for i in turns):
                raise FixError(TAKEN)
            for i, d in turns.items():
                old = self.jobs.get(i)
                if old and old["state"] in (QUEUED, EDITED):
                    self.respin(old, (old.get("spin", 0) + d) % 360, i in fixes)
                    old.update(state=QUEUED, hand=hand)
                else:
                    self.jobs[i] = {"id": i, "name": own[i].get("filename") or "", "size": 0, "state": QUEUED, "at": time.time(),
                                    "spin": d, "hand": hand}
            self.resume()

    def begun(self, job):
        return bool(job) and (job["state"] in (WAITING, REVIEW) or
                              job["state"] == QUEUED and bool(job.get("new_id") or self.now and self.now["id"] == job["id"]))

    def respin(self, job, deg, fix):
        """Zmeni otoceni cekajici fotky. Kdyz na ni bez nej neni co opravit (fix), z fronty zmizi."""
        if deg:
            job["spin"] = deg
        elif fix:
            job.pop("spin", None)
        else:
            self.jobs.pop(job["id"], None)

    def unspin(self, ids):
        """Otoceni, se kterym se jeste nezacalo, zase zrusi."""
        fixes = {c["id"] for c in candidates(self.app)}
        with self.lock:
            for i in ids:
                j = self.jobs.get(i)
                if j and j.get("spin") and j["state"] in (QUEUED, ERROR, EDITED) and not self.begun(j):
                    self.respin(j, 0, i in fixes)
            self.save()

    def spinning(self):
        """{id: o kolik} fotek, ktere se otaceji do noveho souboru a puvodni jeste neni v kosi."""
        with self.lock:
            return {i: j["spin"] for i, j in self.jobs.items() if j.get("spin") and j["state"] not in (DONE, LEFT)}

    def refuse(self, ids):
        """Nove otoceni je spatne: nova fotka jde do kose, puvodni zustane a Otocene fotky ji uz nenabidnou."""
        with self.lock:
            sums = {j["id"]: self.row(j["id"]).get("checksum") for j in self.reviewed(ids) if j.get("spin")}
        if len(sums) != len(ids):
            raise FixError("Fotka už je v jiném stavu, obnov stránku")
        self.undo(ids)
        self.settled(sums)

    def settled(self, sums):
        try:
            photo_turns.turner(self.app).settled(sums)
        except photo_turns.TurnError as e:      # poskozeny turns.json opravu nezastavi
            studio_log.note("queue", "Fixes into files: {}".format(e))

    def breathe(self, worked):
        """Otocene fotky jedou tempem, ktere si clovek vybral v Nastaveni."""
        if not self.sent:
            return
        self.sent, t, end = False, photo_turns.turner(self.app), time.monotonic()
        while time.monotonic() - end < t.pause(worked):
            time.sleep(0.5)

    def resume(self):
        """Clovek nechce cekat, az prestavka skonci."""
        with self.lock:
            self.asked |= {k for k, j in self.jobs.items() if j["state"] in (QUEUED, WAITING)}
            self.bad, self.rest, self.resting, self.why = 0, REST, 0, None
            self.save()
        self.wake.set()

    def retry(self):
        night.again("fix")
        super().retry()
        self.resume()

    def plain(self, turns):
        """Ulozi fotky bez uprav z mobilu, jen se spravnym datem a otocenim. turns = {id: otoceni, ktere poznala stranka, nebo None}"""
        with self.lock:
            jobs = [self.jobs.get(i) for i in turns]
            if not jobs or any(not j or j["state"] != EDITED or j.get("nothing") for j in jobs):
                raise FixError("Fotka už je v jiném stavu, obnov stránku")
            if any(t not in (None, 0, 90, 180, 270) for t in turns.values()):
                raise FixError("Neplatné otočení")
            for j in jobs:
                self.asked.add(j["id"])
                j.update(state=QUEUED, plain=True, seen=turns[j["id"]], tries=0, next=0)
            self.resume()

    def leave(self, ids):
        """Fotky necha, jak jsou, a prestane je nabizet. Bez vyberu jde o vsechny upravene v mobilu."""
        can = {c["id"]: c["n"] for c in candidates(self.app)}
        with self.lock:
            for i in ids or [k for k, j in self.jobs.items() if j["state"] == EDITED]:
                old = self.jobs.get(i)
                if i in can and not (old and old["state"] in (QUEUED, WAITING, REVIEW)):
                    self.jobs[i] = {"id": i, "name": can[i] or "", "state": LEFT, "at": time.time(), "was": state_of(self.row(i))}
                elif old and old["state"] == EDITED:
                    del self.jobs[i]
            self.save()

    def offer(self):
        """Ponechane fotky zacne znovu nabizet."""
        with self.lock:
            self.jobs = {k: j for k, j in self.jobs.items() if j["state"] != LEFT}
            self.save()

    def fail(self, job, e):
        if isinstance(e, PhoneEdit):
            self.clean(job["id"])
            return self.update(job, state=EDITED, error=None, tries=0)
        super().fail(job, e)
        with self.lock:
            if not job.get("since"):    # k nahrani nedoslo, vada je v te jedne fotce
                return
            self.bad += 1
            stop = self.bad >= STOP_AFTER
            if stop:
                self.bad = STOP_AFTER - 1       # po prestavce staci jedna dalsi chyba a prijde delsi
                studio_log.note("queue", "Fixes into files: several photos failed, the queue rests for {} s".format(self.rest))
                self.resting, self.why = time.time() + self.rest, str(e)
                self.rest = min(2 * self.rest, LONGEST_REST)
        if stop:            # v noci se dal samo nezkousi; uz bez zamku, nocni rezim si bere zamky opacne
            night.halt("fix", str(e))

    def allowed_now(self, job):
        # potvrzenou vymenu a uz nahranou fotku dokonci hned, na noc cekaji jen nove zapisy
        return night.allows(self.app, "fix", job["id"] in self.asked, bool(job.get("confirmed") or job.get("new_id") or job.get("hand")))

    def reviewed(self, ids):
        jobs = [self.jobs.get(i) for i in ids]
        if not jobs or any(not j or j["state"] != REVIEW for j in jobs):
            raise FixError("Fotka už je v jiném stavu, obnov stránku")
        return jobs

    def confirm(self, ids, accepted=False):
        """Clovek videl obe verze a chce puvodni do kose. accepted = i bez toho, co se podle seznamu neprenslo."""
        with self.lock:
            for j in self.reviewed(ids):
                self.asked.add(j["id"])
                j.update(state=QUEUED, confirmed=True, accepted=list(j["lost"]) if accepted else [], tries=0, next=0)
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

    def turned_here(self):
        """{id: o kolik} fotek otocenych na strance Otocene fotky; jen u nich jde otoceni odsud vratit."""
        try:
            jobs = photo_turns.turner(self.app).jobs
        except photo_turns.TurnError:
            return {}
        return {i: (j["to"] - j["from"]) % 360 for i, j in list(jobs.items()) if j["state"] == photo_turns.DONE}

    def turn_back(self, ids):
        """Otoceni samo je spatne: nova fotka jde do kose a puvodni se v Monumentu vrati do puvodniho natoceni."""
        if set(ids) - set(self.turned_here()):
            raise FixError("Tuhle fotku otoč zpátky v jejím detailu")
        self.undo(ids)
        photo_turns.turner(self.app).undo(ids)
        self.leave(ids)         # nez na ni v otaceni prijde rada, aby se tu znovu nenabizela

    def returnable(self, here, c):
        """Kdyz se otocene fotce zmenilo datum primo v Monumentu, uz nevydava original a otoceni se na ni sahat nema."""
        return c["id"] in here and (not c["date"] or photo_dates.held(self.row(c["id"])))

    def straight_back(self, ids):
        """Fotkam, ktere se jeste nezapsaly, vrati v Monumentu puvodni natoceni. Do souboru pak neni co psat, ze seznamu zmizi."""
        here = self.turned_here()
        todo = {c["id"]: c for c in self.status()["todo"]}
        if not ids or any(i not in todo or not self.returnable(here, todo[i]) for i in ids):
            raise FixError("Fotka už je v jiném stavu, obnov stránku")
        photo_turns.turner(self.app).undo(ids)
        self.leave([i for i in ids if not todo[i]["date"]])     # nez na ne prijde rada, aby se tu znovu nenabizely

    def status(self):
        here = self.turned_here()
        with self.lock:
            out = super().status()
            jobs = sorted((j for j in self.jobs.values() if j["state"] == REVIEW), key=lambda j: j["at"])
            busy = {j["id"] for j in self.jobs.values() if j["state"] in (QUEUED, WAITING, REVIEW, EDITED)}
            out["n"][REVIEW], out["looking"] = len(jobs), bool(self.awaited(jobs))
            out["until"], out["why"], out["night"] = self.resting, self.why, night.hint("fix")
            out["outage"] = self.app.HEALTH.had_outage()
            out["review"] = [{k: j.get(k) for k in ("id", "new_id", "name", "when", "turn", "place", "lost", "plain", "spin")} | {"back": bool(j.get("turn")) and not j.get("spin") and j["id"] in here}
                             for j in jobs[:SHOWN]]
            edited = sorted((j for j in self.jobs.values() if j["state"] == EDITED), key=lambda j: j["at"])
            left = {j["id"] for j in self.jobs.values() if j["state"] == LEFT and j["was"] == state_of(self.row(j["id"]))}
            out["n"][EDITED], out["n"][LEFT] = len(edited), len(left)
            out["edited"] = [{k: j.get(k) for k in ("id", "name", "turn", "nothing")} for j in edited[:SHOWN]]
            out["spins"] = self.spinning()
        out["todo"] = [dict(c, turn=here.get(c["id"]), back=self.returnable(here, c)) for c in candidates(self.app) if c["id"] not in busy | left]
        return out

    # ---- lide ----
    @staticmethod
    def awaited(jobs):
        """Fotky, na kterych zarizeni lidi nejspis jeste rozpozna."""
        return [j for j in jobs if "people" in j["lost"] and time.time() - (j.get("since") or 0) < LOOK_LIMIT]

    def work(self):
        self.look()
        return super().work()

    def look(self):
        """Jednou za LOOK zjisti, na kterych fotkach k potvrzeni uz lide nechybi."""
        now = time.time()
        with self.lock:
            jobs = [j for j in self.jobs.values() if j["state"] == REVIEW and "people" in j["lost"]]
            if not jobs or 0 <= now - self.looked < LOOK:
                return
            self.looked = now
            wanted = self.awaited(jobs)
        if wanted and now >= self.resting and self.app.may_start(True):
            try:
                self.sync()
            except Unavailable:
                studio_log.note("queue", "Fixes into files: no answer, the queue rests for {} s".format(REST))
                self.resting, self.why = time.time() + REST, "Zařízení neodpovídá"
        there = self.dev.people([i for j in jobs for i in (j["id"], j["new_id"])])
        with self.lock:
            for j in jobs:
                if j["state"] == REVIEW and "people" in j["lost"] and not there[j["id"]] - there[j["new_id"]]:
                    j["lost"] = [k for k in j["lost"] if k != "people"]
            self.save()

    # ---- jedna fotka ----
    def original(self, job):
        row = super().original(job)
        if not self.dev.mine(row):
            raise FixError("Opravit jde jen vlastní fotky")
        if job.get("new_id") and job["was"] != state_of(row):
            raise FixError("Fotka se mezitím změnila, nová verze už neodpovídá. Dej ji do koše a zapiš opravu znovu.")
        return row

    def limit(self, job):
        return 1 if job.get("verified") else self.drops     # hotova nova fotka zmizela, znovu ji posle jen clovek

    def arrived(self, job):
        try:
            new = super().arrived(job)
        except InTrash:
            if job.get("verified") or not job.get("existing"):
                raise
            drops = job.get("drops", 0) + 1     # drivejsi pokus je v kosi
            self.update(job, new_id=None, drops=drops, cut=job.get("cut", 0) + 1, state=QUEUED)
            if drops >= self.drops:
                raise
            return None
        except CopyError:
            if not job.get("new_id"):
                self.update(job, cut=job.get("cut", 0) + 1)
            raise
        if new is None and not job.get("new_id"):
            self.update(job, cut=job.get("cut", 0) + 1)
        return new

    def details(self, job, row):
        try:
            lost = self.dev.transfer(job["id"], job["new_id"], job["when"] if photo_dates.held(row) else None)
        except (RuntimeError, OSError) as e:
            raise Unavailable("Zařízení neodpovídá: {}".format(e)) from e
        new = self.row(job["new_id"])
        a, b = self.app.gps(row), self.app.gps(new)
        if "place" not in lost and (row.get("location_id") and not new.get("location_id") and not b or
                                    a and b and max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 0.01):
            lost.append("place")
        if any(row.get(k) and row[k] != new.get(k) for k in SHOT):
            lost.append("shot")
        if job.get("spin") or job.get("turn"):          # jak ma lezet, uz clovek rozhodl
            self.settled({new["id"]: new.get("checksum")})
        photo_dates.keep_too(self.app, row, new)
        motion_store.store(self.app).carry(row, new)
        self.update(job, lost=lost)

    def finish(self, job):
        """Nova fotka je overena. Bez potvrzeni, nebo kdyz se neco neprenslo, se dal nic nedela."""
        yes = job.get("accepted") or []     # True = potvrzeno ve starsi verzi, pro cokoli
        go = job.get("confirmed") and (yes is True or not set(job["lost"]) - set(yes))
        self.bad, self.rest = 0, REST
        self.clean(job["id"])
        if not go:
            return self.update(job, state=REVIEW, confirmed=False, accepted=[], error=None, tries=0)
        self.update(job, confirmed=False, accepted=[])      # po chybe se clovek rozhodne znovu
        self.swap(job)
        self.update(job, state=DONE, error=None, finished=time.time())

    def swap(self, job):
        """Puvodni fotku da do kose. Nova uz je overena; tesne predtim se jeste zjisti, ze v knihovne opravdu je."""
        old, new = self.row(job["id"]), self.row(job["new_id"])
        if not _live(new) or not self.dev.mine(new) or new.get("checksum") != job["sha1"] or job["new_id"] == job["id"]:
            raise FixError("Nová verze v knihovně není v pořádku, původní fotka zůstala")
        self.dev.remember(old)      # aby ji zaloha z PC po vysypani kose nenahrala znovu
        self.dev.op({"op": "trash", "ids": [job["id"]]})
        # koho Monument na nove fotce nenasel, toho si u ni Studio pamatuje samo
        there = self.dev.people([job["id"], job["new_id"]])
        for go in (lambda: people_marks.put(self.app, [(p, job["new_id"]) for p in there[job["id"]] - there[job["new_id"]]], True),
                   lambda: self.app.replace_in_trips(job["id"], job["new_id"]),
                   lambda: self.app.best_year.replace(self.app, job["id"], job["new_id"]),
                   lambda: self.app.smart_albums.replace(self.app, job["id"], job["new_id"])):
            try:
                go()
            except ValueError as e:     # poskozeny marks.json, covers.json, best.json nebo smart.json; fotka uz je vymenena
                studio_log.note("queue", "Fixes into files {}: {}".format(job["id"], e))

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
            got, sha1 = self.read(cid, self.timed(self.phase("download", size), job), f)
        # Nedotazeny soubor ohlasi uz cteni po castech. Co dorazilo cele, posoudi otisk: kdyz nesedi, zarizeni vydava neco
        # jineho nez ulozeny original. Opakovani nepomuze a ostatni fotky na to necekaji.
        if (row.get("checksum") or "").lower() != sha1:
            with open(path, "rb") as f:
                studio_log.note("queue", "Fixes into files {}: got another file, {} B instead of {} B, SHA-1 {} instead of {}, {}".format(
                    cid, got, size, sha1, row.get("checksum"), exif_write.describe(f.read())))
            if not self.saved(row, path):
                raise FixError(OTHER)
        fix = photo_dates.record(row)
        when, pos = (photo_dates.true_time(app, row), fix.get("pos")) if fix else (None, None)
        spin = job.get("spin", 0)
        turn = (self.turn(job, row) + spin) % 360
        if when is None and not turn and not spin and job.get("plain"):
            self.update(job, plain=False, nothing=True)
            raise PhoneEdit()
        if when is None and not turn and not spin:
            raise FixError("Na téhle fotce už není co opravit")
        with open(path, "rb") as f:
            raw = f.read()
        try:
            new = exif_write.stamp(raw, when, pos or app.gps(row), turn)       # polohu dopise, jen kdyz v souboru zadna neni
            for _ in range(job.get("cut", 0) + (not turn)):
                new = exif_write.trim(new)
            same = exif_write.same(raw, new)
        except ValueError as e:
            print("Fixes into files: {}: {}".format(cid, e))
            raise FixError(WHY.get(str(e), "Do tohohle souboru opravu zapsat nejde")) from e
        if not same:
            raise FixError("Do tohohle souboru opravu zapsat nejde")
        with open(path, "wb") as f:
            f.write(new)
        self.update(job, size=len(new), sha1=hashlib.sha1(new).hexdigest(), was=state_of(row), when=when, turn=turn, place=bool(pos),
                    confirmed=False, accepted=[])
        new_id, fresh = upload(path, len(new), max(0, int((when if photo_dates.held(row) else row.get("taken_at")) or 0)), app.backup_send,
                               self.phase("upload", len(new)), share=False)      # original se nahrazuje jen pri sedicim otisku, a jaky dava sitova slozka fotkam, se nevi
        if type(new_id) is not int or new_id == cid:
            raise FixError("Monument novou verzi nepřijal jako samostatný soubor")
        self.update(job, new_id=new_id, existing=not fresh, since=time.time(), verified=False)
        self.sent = bool(spin)

    def timed(self, progress, job):
        """U otacenych fotek zmeri prvni cteni, podle nej se pozna, ze Monument nestiha."""
        begin, t = time.monotonic(), photo_turns.turner(self.app) if job.get("spin") else None

        def step(done):
            nonlocal t
            if t:
                t.answered(time.monotonic() - begin)
                t = None
            progress(done)
        return step

    def saved(self, row, path):
        """Kdyz original nevyda zarizeni, muze byt jeho zaloha v cache/originals (nazev jako pri otaceni). Musi sedet otisk."""
        app = self.app
        try:
            with open(os.path.join(app.SAFE_DIR, "{}_{}".format(row["id"], app.safe_name(row.get("filename"), row["id"]))), "rb") as f:
                raw = f.read()
        except OSError:
            return False
        if hashlib.sha1(raw).hexdigest() != (row.get("checksum") or "").lower():
            return False
        with open(path, "wb") as f:
            f.write(raw)
        studio_log.note("queue", "Fixes into files {}: the saved original is used instead".format(row["id"]))
        return True

    def turn(self, job, row):
        """O kolik stupnu je fotka v Monumentu otocena; jinou upravu do souboru zapsat neumime, jen vynechat."""
        if not row.get("edited"):
            return 0
        deg, more = self.app.edit_parts(self.app.get_original(job["id"])[0].get("x-monument-edits"))
        self.update(job, turn=deg)
        if not job.get("plain"):
            if more or deg is None:
                raise PhoneEdit()
            return deg
        deg = job.get("seen") if deg is None else deg
        if deg is None:
            raise FixError("Nepoznal jsem, jak je fotka v Monumentu otočená")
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
    elif act == "turn_back":
        m.turn_back(list(dict.fromkeys(app._ids(p))))
    elif act == "spin":
        rows = p.get("turns")
        if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 2 and all(type(v) is int for v in r) for r in rows):
            raise FixError("Nejsou vybrané žádné položky")
        m.spin(dict(rows), p.get("hand") is True)
    elif act == "refuse":
        m.refuse(list(dict.fromkeys(app._ids(p))))
    elif act == "straight_back":
        m.straight_back(list(dict.fromkeys(app._ids(p))))
    elif act == "plain":
        rows = p.get("turns")
        if not isinstance(rows, list) or not all(isinstance(r, list) and len(r) == 2 and type(r[0]) is int for r in rows):
            raise FixError("Nejsou vybrané žádné položky")
        m.plain(dict(rows))
    elif act == "leave":
        m.leave(app._ids(p) if p.get("ids") else [])
    elif act == "resume":
        night.again("fix")
        m.resume()
    elif act in ("retry", "cancel", "clear", "offer"):
        getattr(m, act)()
    else:
        raise FixError("Neznámá akce")
    return m.status()
