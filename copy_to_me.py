# -*- coding: utf-8 -*-
"""
Kopie fotek a videi druheho uzivatele Monumentu do vlastni knihovny.

Zarizeni zmenu vlastnika neumi (v Android appce pro ni neni zadne volani), novy soubor patri tomu, kdo ho nahral.
Kazda polozka proto projde tudy:
  1. original se stahne do cache/copies/<id> a porovna s otiskem v katalogu
  2. nahraje se pod vlastnim uctem
  3. kopie se stahne zpatky, porovna s originalem a doplni se datum a misto
Polozky druheho uzivatele se jen ctou. Nic z nich se nemeni ani nemaze.
"""
import hashlib, http.client, json, os, shutil, threading, time

import studio_log
from copy_to_me_page import JS
from pc_backup import MIME, BackupError, name_key, upload

QUEUED, WAITING, ERROR, DONE = "queued", "waiting", "error", "done"
MAX_WAITING = 5             # vic nahranych a nezarazenych souboru najednou zarizeni nedostane
PROCESSING_LIMIT = 3600     # tak dlouho (s) se ceka, nez zarizeni nahrany soubor zaradi
REST = 300                  # po vypadku se zarizeni nechava tak dlouho (s) byt
TRIES = 3                   # kolikrat se jedna polozka po vypadku zopakuje
DROPS = 3                   # kolikrat se nahraje znovu soubor, ktery zarizeni zahodilo
SHOWN = 200                 # tolik chyb nejvys se posila do prohlizece


class CopyError(ValueError):
    pass


class InTrash(CopyError):
    """Nahrany soubor uz na zarizeni je, ale v kosi."""


class Unavailable(Exception):
    """Zarizeni neodpovida, prace se odlozi."""


class Offline(Unavailable):
    """Neodpovida vubec, polozka za to nemuze."""


# ======================= co se bude dit =======================
def _live(row):
    return bool(row and row.get("type") and not row.get("deleted_at"))


def _keys(app, row):
    """Podle ceho se pozna stejny soubor. Datum, misto ani uprava na nich nic nemeni.

    Vetsina videi ma otisk jen z nazvu a velikosti, ale cast z obsahu; u videi se proto porovnava i nazev s velikosti.
    """
    size, value = row.get("filesize"), (row.get("checksum") or "").lower()
    keys = {(value, size)} if value else set()
    if row.get("type") == 2 and row.get("filename") and size:
        keys.add((name_key(app.safe_name(row["filename"], row["id"]), size), size))
    return keys


def owned(app, cat):
    """id polozek jinych uzivatelu, ktere uz mam ve vlastni knihovne. Kopie v kosi se nepocita."""
    me = app.my_user_id(cat)
    live = [c for c in cat.tables["content"].values() if _live(c)]
    if me is None:
        return set()
    mine = set().union(*(_keys(app, c) for c in live if c.get("user_id") == me))
    return {c["id"] for c in live if c.get("user_id") != me and not mine.isdisjoint(_keys(app, c))}


def choose(app, ids):
    """Rozdeli vyber na (co se zkopiruje, kolik toho uz mam); vlastni polozky a kos se vynechaji."""
    with app.LOCK:
        me, content = app.my_user_id(app.CAT), app.CAT.tables["content"]
        rows = [dict(content[i]) for i in dict.fromkeys(ids) if _live(content.get(i))]
        have = owned(app, app.CAT)
    if me is None:
        raise CopyError("Studio neví, který účet je tvůj")
    theirs = [r for r in rows if r.get("user_id") != me]
    todo = [r for r in theirs if r["id"] not in have]
    return todo, len(theirs) - len(todo)


def plan(app, ids):
    todo, have = choose(app, ids)
    return {"copy": len(todo), "have": have, "edited": sum(bool(r.get("edited")) for r in todo),
            "bytes": sum(r.get("filesize") or 0 for r in todo)}


# ======================= fronta =======================
class Copier:
    drops, dropped = DROPS, "Monument kopii opakovaně zahodil"

    def __init__(self, app, folder):
        self.app, self.folder = app, folder
        self.file = os.path.join(folder, "jobs.json")
        self.lock, self.wake = threading.RLock(), threading.Event()
        self.jobs, self.now, self.resting = {}, None, 0
        self.why = None         # proc se ceka
        self.asked = set()      # id, ktera uzivatel zadal od spusteni Studia; ostatni jen pokracuji sama
        try:
            with open(self.file, encoding="utf-8") as f:
                self.jobs = {j["id"]: j for j in json.load(f)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("Could not load the list of copies:", e)

    def save(self):
        with self.lock:
            os.makedirs(self.folder, exist_ok=True)
            self.app.write_atomic(self.file, json.dumps(list(self.jobs.values()), ensure_ascii=False))

    def update(self, job, **kw):
        with self.lock:
            job.update(kw)
            self.save()

    def row(self, cid):
        with self.app.LOCK:
            return dict(self.app.CAT.tables["content"].get(cid) or {})

    def home(self, cid):
        return os.path.join(self.folder, str(int(cid)))

    def clean(self, cid):
        shutil.rmtree(self.home(cid), ignore_errors=True)

    # ---- pokyny uzivatele ----
    def add(self, ids):
        todo, _ = choose(self.app, ids)
        with self.lock:
            n = 0
            for r in todo:
                self.asked.add(r["id"])
                old = self.jobs.get(r["id"])
                if old and old["state"] in (QUEUED, WAITING):
                    continue
                self.clean(r["id"])
                self.jobs[r["id"]] = {"id": r["id"], "name": r.get("filename") or "", "size": r.get("filesize") or 0,
                                      "state": QUEUED, "at": time.time()}
                n += 1
            if not n:
                raise CopyError("Ve výběru není nic nového ke zkopírování")
            self.save()
        self.wake.set()

    def retry(self):
        with self.lock:
            for j in self.jobs.values():
                if j["state"] == ERROR:
                    self.asked.add(j["id"])
                    j.update(state=QUEUED, error=None, tries=0, drops=0, since=None)
            self.save()
        self.resting = 0
        self.wake.set()

    def cancel(self):
        """Zrusi vse, s cim se jeste nezacalo; rozdelana polozka se dokonci."""
        with self.lock:
            now = self.now and self.now["id"]
            self.jobs = {k: j for k, j in self.jobs.items() if j["state"] != QUEUED or j.get("new_id") or k == now}
            self.save()

    def clear(self):
        with self.lock:
            for k in [k for k, j in self.jobs.items() if j["state"] in (DONE, ERROR)]:
                self.clean(k)
                del self.jobs[k]
            self.save()

    def allowed_now(self, job):
        return self.app.may_start(job["id"] in self.asked)

    def status(self):
        with self.lock:
            by = {s: [j for j in self.jobs.values() if j["state"] == s] for s in (QUEUED, WAITING, ERROR, DONE)}
            now = self.now and self.now["id"]
            return {"n": {s: len(v) for s, v in by.items()}, "noplace": sum(bool(j.get("noplace")) for j in by[DONE]), "errors": [{k: j.get(k) for k in ("id", "name", "error")} for j in by[ERROR][:SHOWN]],
                    "now": self.now and dict(self.now, name=self.jobs[self.now["id"]]["name"]),
                    "resting": self.resting > time.time(),
                    "settling": any(j["id"] != now and not self.allowed_now(j) for j in by[QUEUED] + by[WAITING])}

    # ---- prace na pozadi ----
    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            busy, begin = False, time.monotonic()
            try:
                busy = self.app.CAT is not None and not self.app.NEEDS_FULL and self.work()
            except Exception as e:
                print("Copying photos:", e)
            if busy:
                self.breathe(time.monotonic() - begin)
            else:
                self.wake.wait(10)
                self.wake.clear()

    def breathe(self, worked):
        """Odpocinek zarizeni po praci, ktera trvala worked s."""

    def _next(self):
        now, by = time.time(), sorted(self.jobs.values(), key=lambda j: j["at"])
        waiting = [j for j in by if j["state"] == WAITING]
        due = [j for j in waiting if j.get("next", 0) <= now and self.allowed_now(j)]
        fresh = [j for j in by if j["state"] == QUEUED and self.allowed_now(j)] if len(waiting) < MAX_WAITING else []
        return (due or fresh or [None])[0]

    def work(self):
        """Posune jednu polozku. Vrati False, kdyz ted neni co delat."""
        if time.time() < self.resting:
            return False
        with self.lock:
            if not self._next():
                return False
        with self.app.DEVICE_TURN:
            return self.work_one()

    def work_one(self):
        with self.lock:
            job = self._next()
            if not job:
                return False
            self.now = {"id": job["id"], "phase": "start", "part": 0}
        try:
            self.step(job)
        except (Unavailable, BackupError) as e:
            tries = job.get("tries", 0) + (not isinstance(e, Offline))
            if tries >= TRIES:
                self.fail(job, e)
            else:
                self.update(job, tries=tries)
                studio_log.note("queue", "{} {}: {}. The queue rests for {} s".format(type(self).__name__, job["id"], e, REST))
                self.resting, self.why = time.time() + REST, str(e)
        except Exception as e:
            self.fail(job, e)
        finally:
            with self.lock:
                self.now = None
        return True

    def fail(self, job, e):
        studio_log.note("queue", "{} {}: {!r}".format(type(self).__name__, job["id"], e))
        self.clean(job["id"])
        self.update(job, state=ERROR, error=str(e) or type(e).__name__, tries=0)

    def phase(self, name, total=0):
        self.now.update(phase=name, part=0)

        def progress(done):
            self.now["part"] = min(1, done / total) if total else 0
        return progress

    # ---- zarizeni ----
    def sync(self):
        try:
            self.app.sync()
        except Exception as e:
            raise Offline("Zařízení neodpovídá: {}".format(e)) from e

    def put(self, body):
        """Zapis udaje, vrati, jestli ho zarizeni prijalo."""
        st, _, data = self.app.backup_send("v2/content", {"Content-Type": "application/json; charset=UTF-8"},
                                           json.dumps(body).encode("ascii"), "PUT")
        if st != 200:
            print("Copying photos: HTTP {} {}".format(st, self.app.dev_message(data) or ""))
        return st == 200

    def read(self, cid, progress, out=None):
        """Stahne original, vrati (velikost, SHA-1) a pripadne ho zapise do out."""
        h, got = hashlib.sha1(), 0
        try:
            with self.app.open_original(cid) as r:
                for part in iter(lambda: r.read(1 << 20), b""):
                    h.update(part)
                    got += len(part)
                    progress(got)
                    if out:
                        out.write(part)
        except (OSError, http.client.HTTPException) as e:
            raise Unavailable("Soubor se nepodařilo stáhnout: {}".format(e)) from e
        return got, h.hexdigest()

    # ---- jedna polozka ----
    def original(self, job):
        row = self.row(job["id"])
        if not _live(row):
            raise CopyError("Originál už v knihovně není")
        return row

    def step(self, job):
        self.phase("sync")
        self.sync()
        row = self.original(job)
        if not job.get("new_id"):
            self.copy(job, row)
        new = self.arrived(job)
        if new is None:
            return
        if not job.get("verified"):
            if self.read(new["id"], self.phase("verify", job["size"])) != (job["size"], job["sha1"]):
                raise CopyError("Kopie se liší od originálu")
            self.update(job, verified=True)
        self.phase("details")
        self.details(job, row)
        self.finish(job)

    def finish(self, job):
        self.clean(job["id"])
        self.update(job, state=DONE, error=None, finished=time.time())

    def copy(self, job, row):
        cid, size = job["id"], row.get("filesize") or 0
        name = self.app.safe_name(row.get("filename"), cid)
        if name.rsplit(".", 1)[-1].lower() not in MIME:
            raise CopyError("Tenhle typ souboru Studio nahrát neumí")
        self.clean(cid)
        os.makedirs(self.home(cid))
        if shutil.disk_usage(self.home(cid)).free < size + (1 << 30):
            raise CopyError("Na disku není dost místa")
        path = os.path.join(self.home(cid), name)
        with open(path, "wb") as f:
            got, sha1 = self.read(cid, self.phase("download", size), f)
        if got != size:
            raise Unavailable("Stažený originál nemá správnou velikost")
        # vetsina videi ma v katalogu jen otisk nazvu a velikosti
        if (row.get("checksum") or "").lower() not in (sha1, name_key(row.get("filename") or "", size)):
            raise CopyError("Stažený originál neodpovídá údajům v Monumentu")
        self.update(job, size=size, sha1=sha1)
        when = max(0, int(row.get("taken_at") or 0))
        new_id, fresh = upload(path, size, when, self.app.backup_send, self.phase("upload", size))
        if type(new_id) is not int or new_id == cid:
            raise CopyError("Monument kopii nepřijal jako samostatný soubor")
        self.update(job, new_id=new_id, existing=not fresh, since=time.time(), verified=False)

    def limit(self, job):
        return self.drops

    def arrived(self, job):
        """Radek kopie, nebo None, kdyz ji zarizeni jeste zpracovava."""
        self.phase("wait")
        for delay in (0, 1, 2, 4):
            time.sleep(delay)
            self.sync()
            new = self.row(job["new_id"])
            if new.get("type"):
                with self.app.LOCK:
                    me = self.app.my_user_id(self.app.CAT)
                if new.get("user_id") != me:
                    raise CopyError("Monument kopii nepřiřadil tobě")
                if new.get("deleted_at"):
                    raise InTrash("Stejný soubor máš v koši, nejdřív ho tam obnov nebo smaž")
                return new
        path = "v2/content/{}?size=tn&format=jpeg".format(job["new_id"])
        if self.app.backup_send(path, {}, None)[0] == 404:
            drops = job.get("drops", 0) + 1
            self.update(job, new_id=None, drops=drops, state=QUEUED)
            if drops >= self.limit(job):
                raise CopyError(self.dropped)
        elif time.time() - (job.get("since") or 0) > PROCESSING_LIMIT:
            raise CopyError("Monument kopii ani po hodině nezařadil do knihovny")
        else:
            self.update(job, state=WAITING, next=time.time() + 20)
        return None

    def details(self, job, old):
        """Doplni datum a misto. Udaje polozky, kterou uz mam, se nemeni.

        Souradnice jsou v souboru, takze je kopie ma sama. Nazev mista (location_id) na skutecnem zarizeni
        chybel i po 15 minutach a jeho zapis zarizeni odmitlo (HTTP 400); proc, se nevi. Rucne se misto zapisuje jen fotce bez souradnic
        a kdyz to nejde, kopie je i tak v poradku a jen se to ohlasi.
        """
        if job.get("existing"):
            return
        app, cid = self.app, job["new_id"]
        when = app.shot_time(old) if (old.get("taken_at") or 0) > 86400 else None
        if not self.settle("taken_at", when, cid, lambda new: when is None or app.shot_time(new) == when):
            raise CopyError("Na kopii se nepodařilo přenést datum")
        place = old.get("location_id")
        placed = self.settle("location_id", place, cid, lambda new: app.gps(new) or not (place or app.gps(old))
                             or place and new.get("location_id") == place)
        self.update(job, noplace=not placed)

    def settle(self, key, value, cid, good):
        """Zapise jeden udaj, pokud uz na kopii neni, a pocka, az se objevi v katalogu. Vrati, jestli tam je."""
        if good(self.row(cid)):
            return True
        if not value or not self.put({"cids": [cid], key: value}):
            return False
        for delay in (0, 1, 2, 4):      # zmena se do logu transakci muze propsat se zpozdenim
            time.sleep(delay)
            self.sync()
            if good(self.row(cid)):
                return True
        return False


COPIER = None


def copier(app):
    global COPIER
    with app.LOCK:
        if COPIER is None:
            COPIER = Copier(app, os.path.join(app.CACHE_DIR, "copies"))
        return COPIER


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/copies.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/copy":
        return "application/json", copier(app).status()
    return None


def post(app, path, p):
    if path != "/api/copy":
        return None
    act, m = p.get("do"), copier(app)
    if act in ("plan", "add") and (app.CAT is None or app.NEEDS_FULL):
        raise CopyError("Počkej, až se dokončí stažení katalogu")
    if act == "plan":
        return plan(app, app._ids(p))
    if act == "add":
        m.add(app._ids(p))
    elif act in ("retry", "cancel", "clear"):
        getattr(m, act)()
    else:
        raise CopyError("Neznámá akce")
    return m.status()
