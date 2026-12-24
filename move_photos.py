# -*- coding: utf-8 -*-
"""
Presun fotek a videi z jednoho uzivatele Monumentu na druheho.

Zarizeni zmenu vlastnika neumi (v Android appce pro ni neni zadne volani), novy soubor patri tomu, kdo ho nahral.
Kazda polozka proto projde tudy:
  1. original se stahne do cache/move/<id> a porovna s otiskem v katalogu
  2. nahraje se pod prihlasenim noveho vlastnika (kdyz uz tentyz soubor ma, nenahrava se nic)
  3. kopie se stahne zpatky a porovna bajt po bajtu, doplni se datum a misto
  4. teprve potom jde original pod prihlasenim puvodniho vlastnika do kose
Kdyz cokoliv selze, original zustava, kde byl.

Prihlaseni druheho uzivatele (clid a Authorization) zada clovek v Nastaveni; je jen v config.json pod "others".
Bez nej jde z jeho fotek udelat jen kopie k sobe, original mu zustane.
"""
import hashlib, http.client, json, os, shutil, threading, time

from move_photos_page import JS
from pc_backup import MIME, BackupError, name_key, upload
from video_compress import paced

QUEUED, WAITING, ERROR, DONE = "queued", "waiting", "error", "done"
MAX_WAITING = 5             # vic nahranych a nezarazenych souboru najednou zarizeni nedostane
PROCESSING_LIMIT = 3600     # tak dlouho (s) se ceka, nez zarizeni nahrany soubor zaradi
REST = 300                  # po vypadku se zarizeni nechava tak dlouho (s) byt
TRIES = 3                   # kolikrat se jedna polozka po vypadku zopakuje
DROPS = 3                   # kolikrat se nahraje znovu soubor, ktery zarizeni zahodilo
SHOWN = 200                 # tolik chyb nejvys se posila do prohlizece


class MoveError(ValueError):
    pass


class Unavailable(Exception):
    """Zarizeni neodpovida, prace se odlozi."""


# ======================= prihlaseni =======================
def accounts(app):
    """id uzivatele -> hlavicky, se kterymi za nej Studio muze mluvit. Vlastni ucet nepotrebuje zadne navic."""
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
    out = {} if me is None else {me: {}}
    for uid, a in (app.CONFIG.get("others") or {}).items():
        if int(uid) != me:
            out[int(uid)] = {"clid": str(a["clid"]), "Authorization": a["auth"]}
    return out


def users(app):
    """Uzivatele pro Nastaveni a dialog. Klice se do prohlizece nikdy neposilaji."""
    have = accounts(app)
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
        rows = list(app.CAT.tables["user"].values()) if app.CAT else []
    return [{"id": u["id"], "name": u.get("name"), "me": u["id"] == me, "access": u["id"] in have} for u in rows]


def add_account(app, clid, auth):
    clid, auth = str(clid or "").strip(), str(auth or "").strip()
    if not clid or not auth:
        raise MoveError("Vyplň clid i Authorization")
    if not auth.isascii() or not auth.isprintable() or not clid.isdecimal():
        raise MoveError("Tohle nevypadá jako clid a Authorization")
    with app.LOCK:
        me = app.my_user_id(app.CAT) if app.CAT else None
        row = next((c for c in app.CAT.tables["client"].values() if str(c["id"]) == clid), None) if app.CAT else None
    uid = row.get("user_id") if row else None
    if me is None or uid is None:
        raise MoveError("Takový telefon Monument nezná")
    if uid == me:
        raise MoveError("Tohle je přihlášení k tvému vlastnímu účtu")
    st, _, _ = app.dev_request("v2/events", timeout=20, extra_headers={"clid": clid, "Authorization": auth})
    if st == 0:
        raise MoveError("Zařízení neodpovídá")
    if st != 200:
        raise MoveError("Monument tohle přihlášení odmítl")
    app.CONFIG["others"] = dict(app.CONFIG.get("others") or {}, **{str(uid): {"clid": clid, "auth": auth}})
    app.write_atomic(app.CONFIG_FILE, json.dumps(app.CONFIG))


def remove_account(app, uid):
    app.CONFIG["others"] = {k: v for k, v in (app.CONFIG.get("others") or {}).items() if k != str(uid)}
    app.write_atomic(app.CONFIG_FILE, json.dumps(app.CONFIG))


# ======================= co se bude dit =======================
def _live(row):
    return bool(row and row.get("type") and not row.get("deleted_at"))


def plan(app, ids):
    """Co se s vyberem stane u kazdeho mozneho prijemce a co se s fotkami neprenese."""
    have = accounts(app)
    with app.LOCK:
        T = app.CAT.tables
        rows = [dict(T["content"][i]) for i in dict.fromkeys(ids) if _live(T["content"].get(i))]
        picked = {r["id"] for r in rows}
        albums = {r.get("content_id") for r in T["albumcontent"].values() if r.get("album_id") in T["album"]} & picked
        favs = {r.get("content_id") for r in T["fave"].values()} & picked
        people = {r.get("content_id") for r, pid, ok in app.face_links(app.CAT)
                  if ok and T["person"].get(pid, {}).get("name")} & picked
    out = []
    for u in users(app):
        if not u["access"]:
            continue
        todo = [r for r in rows if r.get("user_id") != u["id"] and not r.get("edited")]
        go = {r["id"] for r in todo}
        out.append(dict(u, move=sum(r.get("user_id") in have for r in todo),
                        copy=sum(r.get("user_id") not in have for r in todo),
                        edited=sum(bool(r.get("edited")) and r.get("user_id") != u["id"] for r in rows),
                        bytes=sum(r.get("filesize") or 0 for r in todo),
                        albums=len(albums & go), favs=len(favs & go), people=len(people & go)))
    return {"to": out, "locked": [u for u in users(app) if not u["access"]]}


# ======================= fronta =======================
class Mover:
    def __init__(self, app, folder):
        self.app, self.folder = app, folder
        self.file = os.path.join(folder, "jobs.json")
        self.lock, self.wake = threading.RLock(), threading.Event()
        self.jobs, self.now, self.resting = {}, None, 0
        try:
            with open(self.file, encoding="utf-8") as f:
                self.jobs = {j["id"]: j for j in json.load(f)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("Could not load the list of moves:", e)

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
    def add(self, ids, to):
        have = accounts(self.app)
        if to not in have:
            raise MoveError("Za tohohle uživatele se Studio neumí přihlásit")
        with self.lock:
            n = 0
            for cid in dict.fromkeys(ids):
                r, old = self.row(cid), self.jobs.get(cid)
                if not _live(r) or r.get("user_id") == to or r.get("edited") or old and old["state"] in (QUEUED, WAITING):
                    continue
                if old and old.get("new_id") and old["to"] == to and old["state"] == ERROR:
                    old.update(state=QUEUED, error=None)        # kopie uz existuje, staci dokoncit
                else:
                    self.jobs[cid] = {"id": cid, "to": to, "owner": r["user_id"], "keep": r["user_id"] not in have,
                                      "name": r.get("filename") or "", "size": r.get("filesize") or 0,
                                      "state": QUEUED, "at": time.time()}
                n += 1
            if not n:
                raise MoveError("Ve výběru není nic, co by šlo přesunout")
            self.save()
        self.wake.set()

    def retry(self):
        with self.lock:
            for j in self.jobs.values():
                if j["state"] == ERROR:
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

    def status(self):
        with self.lock:
            by = {s: [j for j in self.jobs.values() if j["state"] == s] for s in (QUEUED, WAITING, ERROR, DONE)}
            return {"n": {s: len(v) for s, v in by.items()}, "kept": sum(bool(j["keep"]) for j in by[DONE]),
                    "errors": [{k: j.get(k) for k in ("id", "name", "error", "new_id", "keep")} for j in by[ERROR][:SHOWN]],
                    "now": self.now and dict(self.now, name=self.jobs[self.now["id"]]["name"]),
                    "resting": self.resting > time.time(), "users": users(self.app)}

    # ---- prace na pozadi ----
    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            busy = False
            try:
                busy = self.app.CAT is not None and not self.app.NEEDS_FULL and self.work()
            except Exception as e:
                print("Moving photos:", e)
            if not busy:
                self.wake.wait(10)
                self.wake.clear()

    def _next(self):
        now, by = time.time(), sorted(self.jobs.values(), key=lambda j: j["at"])
        waiting = [j for j in by if j["state"] == WAITING]
        due = [j for j in waiting if j.get("next", 0) <= now]
        fresh = [j for j in by if j["state"] == QUEUED] if len(waiting) < MAX_WAITING else []
        return (due or fresh or [None])[0]

    def work(self):
        """Posune jednu polozku. Vrati False, kdyz ted neni co delat."""
        if time.time() < self.resting:
            return False
        with self.lock:
            job = self._next()
            if not job:
                return False
            self.now = {"id": job["id"], "phase": "start", "part": 0}
        try:
            self.step(job)
        except (Unavailable, BackupError) as e:
            tries = job.get("tries", 0) + 1
            if tries >= TRIES:
                self.fail(job, e)
            else:
                self.update(job, tries=tries)
                self.resting = time.time() + REST
        except Exception as e:
            self.fail(job, e)
        finally:
            with self.lock:
                self.now = None
        return True

    def fail(self, job, e):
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
            raise Unavailable("Zařízení neodpovídá: {}".format(e)) from e

    def send_as(self, uid):
        """Funkce pro zapis pod prihlasenim daneho uzivatele."""
        have = accounts(self.app)
        if uid not in have:
            raise MoveError("Chybí přihlášení uživatele, doplň ho v Nastavení")
        return lambda path, headers, body, method=None: self.app.backup_send(path, dict(headers, **have[uid]), body, method)

    def read(self, cid, uid, progress, out=None):
        """Stahne original, vrati (velikost, SHA-1) a pripadne ho zapise do out."""
        h, got = hashlib.sha1(), 0
        try:
            with self.app.dev_open(self.app.image_path(cid, "orig"), extra_headers=accounts(self.app).get(uid), timeout=120) as r:
                for part in paced(r.read):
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
        if not _live(row) or row.get("user_id") != job["owner"]:
            raise MoveError("Originál už v knihovně není")
        if row.get("edited"):
            raise MoveError("Fotka je upravená nebo otočená, úprava by se ztratila")
        if job.get("sha1") and (row.get("filesize"), row.get("checksum")) != (job["size"], job["checksum"]):
            raise MoveError("Originál se mezitím změnil")
        return row

    def step(self, job):
        self.phase("sync")
        self.sync()
        if job.get("trashing") and not _live(self.row(job["id"])):     # spojeni spadlo az po smazani originalu
            return self.finish(job)
        row = self.original(job)
        if not job["keep"]:
            self.send_as(job["owner"])      # bez prihlaseni puvodniho vlastnika se ani nezacne
        if not job.get("new_id"):
            self.copy(job, row)
        new = self.arrived(job)
        if new is None:
            return
        if not job.get("verified"):
            got = self.read(new["id"], job["to"], self.phase("verify", job["size"]))
            if got != (job["size"], job["sha1"]):
                raise MoveError("Kopie se liší od originálu, originál zůstal na místě")
            self.update(job, verified=True)
        self.phase("details")
        self.details(job, row)
        if not job["keep"]:
            self.trash(job)
        self.finish(job)

    def finish(self, job):
        self.clean(job["id"])
        self.update(job, state=DONE, error=None, finished=time.time())

    def copy(self, job, row):
        cid, size = job["id"], row.get("filesize") or 0
        name = self.app.safe_name(row.get("filename"), cid)
        if name.rsplit(".", 1)[-1].lower() not in MIME:
            raise MoveError("Tenhle typ souboru Studio nahrát neumí")
        self.clean(cid)
        os.makedirs(self.home(cid))
        if shutil.disk_usage(self.home(cid)).free < size + (1 << 30):
            raise MoveError("Na disku není dost místa")
        path = os.path.join(self.home(cid), name)
        with open(path, "wb") as f:
            got, sha1 = self.read(cid, job["owner"], self.phase("download", size), f)
        if got != size:
            raise Unavailable("Stažený originál nemá správnou velikost")
        # vetsina videi ma v katalogu jen otisk nazvu a velikosti
        if (row.get("checksum") or "").lower() not in (sha1, name_key(row.get("filename") or "", size)):
            raise MoveError("Stažený originál neodpovídá údajům v Monumentu")
        self.update(job, size=size, sha1=sha1, checksum=row.get("checksum"))
        twin = self.twin(job, row)
        if twin:
            new_id = twin
        else:
            when = max(0, int(row.get("taken_at") or 0))
            new_id, fresh = upload(path, size, when, self.send_as(job["to"]), self.phase("upload", size))
            if type(new_id) is not int or new_id == cid:
                raise MoveError("Monument kopii nepřijal jako samostatný soubor, originál zůstal na místě")
        self.update(job, new_id=new_id, existing=bool(twin) or not fresh, since=time.time(), verified=False)

    def twin(self, job, row):
        """Stejny soubor, ktery uz novy vlastnik ma mimo kos."""
        with self.app.LOCK:
            return next((c["id"] for c in self.app.CAT.tables["content"].values()
                         if _live(c) and c.get("user_id") == job["to"] and c.get("filesize") == row["filesize"]
                         and c.get("checksum") in (row["checksum"], job["sha1"])), None)

    def arrived(self, job):
        """Radek kopie, nebo None, kdyz ji zarizeni jeste zpracovava."""
        self.phase("wait")
        for delay in (0, 1, 2, 4):
            time.sleep(delay)
            self.sync()
            new = self.row(job["new_id"])
            if new.get("type"):
                if new.get("user_id") != job["to"]:
                    raise MoveError("Monument kopii nepřiřadil novému vlastníkovi, originál zůstal na místě")
                if new.get("deleted_at"):
                    raise MoveError("Stejný soubor má nový vlastník v koši, nejdřív ho tam obnov nebo smaž")
                return new
        path = "v2/content/{}?size=tn&format=jpeg".format(job["new_id"])
        if self.send_as(job["to"])(path, {}, None)[0] == 404:
            drops = job.get("drops", 0) + 1
            self.update(job, new_id=None, drops=drops, state=QUEUED)
            if drops >= DROPS:
                raise MoveError("Monument kopii opakovaně zahodil, originál zůstal na místě")
        elif time.time() - (job.get("since") or 0) > PROCESSING_LIMIT:
            raise MoveError("Monument kopii ani po hodině nezařadil do knihovny, originál zůstal na místě")
        else:
            self.update(job, state=WAITING, next=time.time() + 20)
        return None

    def details(self, job, old):
        """Datum a misto kopie musi sedet s originalem. Udaje polozky, kterou uz novy vlastnik mel, se nemeni."""
        if job.get("existing"):
            return
        app, cid, send = self.app, job["new_id"], self.send_as(job["to"])
        when = app.shot_time(old) if (old.get("taken_at") or 0) > 86400 else None

        def missing():
            new, out = self.row(cid), {}
            if when is not None and app.shot_time(new) != when:
                out["taken_at"] = when
            if old.get("location_id") and new.get("location_id") != old["location_id"]:
                out["location_id"] = old["location_id"]
            return out
        for delay in (0, 1, 2, 4):
            left = missing()
            if not left:
                return
            for key, value in left.items():     # Android appka meni vzdy jen jeden udaj
                send("v2/content", {"Content-Type": "application/json; charset=UTF-8"},
                     json.dumps({"cids": [cid], key: value}).encode("ascii"), "PUT")
            time.sleep(delay)
            self.sync()
        if missing():
            raise MoveError("Na kopii se nepodařilo přenést datum nebo místo, originál zůstal na místě")

    def trash(self, job):
        self.phase("trash")
        self.sync()
        self.original(job)
        if not _live(self.row(job["new_id"])):
            raise MoveError("Kopie mezitím zmizela, originál zůstal na místě")
        self.update(job, trashing=True)
        self.send_as(job["owner"])("v2/content", {"Content-Type": "application/json; charset=UTF-8"},
                                   json.dumps([job["id"]]).encode("ascii"), "DELETE")
        for delay in (0, 1, 2, 4):
            time.sleep(delay)
            self.sync()
            if not _live(self.row(job["id"])):
                return
        raise MoveError("Originál se nepodařilo dát do koše, soubor je teď u obou uživatelů")


MOVER = None


def mover(app):
    global MOVER
    with app.LOCK:
        if MOVER is None:
            MOVER = Mover(app, os.path.join(app.CACHE_DIR, "move"))
        return MOVER


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/moves.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/move":
        return "application/json", mover(app).status()
    return None


def post(app, path, p):
    if path != "/api/move":
        return None
    act, m = p.get("do"), mover(app)
    if act in ("plan", "add") and (app.CAT is None or app.NEEDS_FULL):
        raise MoveError("Počkej, až se dokončí stažení katalogu")
    if act == "plan":
        return plan(app, app._ids(p))
    if act == "add":
        m.add(app._ids(p), app._id(p, "to"))
    elif act == "login":
        add_account(app, p.get("clid"), p.get("auth"))
    elif act == "logout":
        remove_account(app, app._id(p, "user"))
    elif act in ("retry", "cancel", "clear"):
        getattr(m, act)()
    else:
        raise MoveError("Neznámá akce")
    return m.status()
