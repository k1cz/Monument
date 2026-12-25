# -*- coding: utf-8 -*-
"""
Otocene fotky: Studio samo najde ty, co lezi na boku nebo vzhuru nohama, clovek je potvrdi a fronta je pomalu otoci.

Hleda orientation_worker.py v prostredi ai-env/, vysledky jsou v indexu hledani podle obsahu (tabulka turn). Otoceni se
uklada stejne jako z prohlizece fotek: na zarizeni jde otocena kopie, original zustava. Co je hotove, co ceka a co ma
zustat, jak je, se pamatuje v turns.json, aby slo vsechno vratit.
JPEG se tak uz neotaci: jde rovnou do noveho souboru (file_fix.spin). Tahle fronta dodela, co v ni bylo, vraci drivejsi
otoceni a otaci ostatni formaty.
"""
import collections, hashlib, http.client, json, os, statistics, subprocess, threading, time, urllib.error, urllib.request

import ai_env, ai_search, night, original_read, photo_dates, studio_log
from photo_turns_page import JS

FILE = os.path.join(ai_env.APP_DIR, "turns.json")       # git ho ignoruje
MODEL = ("https://huggingface.co/DuarteBarbosa/deep-image-orientation-detection/resolve/"
         "9bc7687b9fd5152e220084ca23e13e7fa1daec38/orientation_model_v2_0.9882.onnx",
         "cffe911c1dff47fbfbbd90110aaab9c07134645c460d35b3ae8832079bea91ba")
# Od jake jistoty se navrh predvybere a od jake se vubec ukaze. Zmereno na 1000 verejnych fotkach (Open Images): jako jasnych
# se najde 60 % opravdu otocenych fotek, omylem se tam dostane 0,6 % rovnych, hlavne detaily a fotky shora.
# Navrhy "vzhuru nohama" se nepredvybiraji nikdy: z nich byla i pri nejvyssi jistote spatne asi ctvrtina.
CLEAR, UNSURE = 0.915, 0.6
QUEUED, ERROR, DONE = "queued", "error", "done"
# Odpocinek zarizeni mezi fotkami: (nejmene sekund, nasobek toho, jak dlouho trvala prace). Vybira se v Nastaveni.
SPEEDS = {"calm": (5, 1), "faster": (2, 0.5), "fast": (1, 0)}
CAREFUL = 20                    # po zpomaleni nebo vypadku zarizeni jede tolik dalsich fotek klidnym tempem
SLOW, SLOWER, SLOWEST = 3, 3, 10        # pomala odpoved: aspon SLOW s a SLOWERkrat vic nez obvykle, nebo vic nez SLOWEST s
REST = 300                      # po vypadku se zarizeni nechava tak dlouho (s) byt
TRIES = 3
STOP_AFTER = 3          # po tolika fotkach za sebou, ktere se nepovedly, nocni rezim frontu zastavi
REDRAW = (2, 3, 5, 10, 15)      # kdy se po ulozeni ptat, jestli uz zarizeni prekreslilo nahled
# HEIC cte na tomhle pocitaci knihovna pi-heif (jen dekoder), Monument ho na JPEG v plne velikosti nevydal. Surova data
# z DNG Studio na obrazek neprevede, takove fotky se vubec nenabizeji.
HEIF, HEIF_PACKAGE = (".heic", ".heif", ".hif"), "pi-heif==1.4.0"
RAW = (".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf")
NEED_HEIF = "Pro otáčení fotek HEIC je potřeba stáhnout doplněk"
NO_RAW = "Surová data (DNG) Studio neumí převést na obrázek, který Monument k otočení potřebuje"


# po zmene data upravene fotky, viz photo_dates.held
NOT_ORIGINAL = "Monument místo původní fotky vydává její upravenou kopii. Otočila by se podruhé, proto jsem s ní nic neudělal."


class TurnError(ValueError):
    pass


class Unfit(TurnError):
    """Nejde otocit zrovna tahle fotka, s ostatnimi to nesouvisi."""


class Unavailable(Exception):
    """Zarizeni neodpovida, polozka se zkusi pozdeji."""


def returning(job):
    """Vraci se do puvodniho natoceni? To clovek prave chce videt, na noc to neceka."""
    return "to" in job and job["to"] == job["from"]


def model_path():
    return os.path.join(ai_env.MODEL_DIR, "orientation", "orientation_model_v2.onnx")


def heif_ready():
    return ai_env.ai_ready("pi_heif")


class Turner:
    def __init__(self, app):
        self.app, self.lock, self.wake = app, threading.RLock(), threading.Event()
        self.resting, self.now, self.asked, self.bad = 0, None, set(), 0
        self.scan = {"proc": None, "phase": None, "done": 0, "total": 0, "left": None, "waiting": False, "paused": False,
                     "error": None}
        self.heif = {"busy": False, "error": None}
        data = {}
        try:
            with open(FILE, encoding="utf-8") as f:
                data = json.load(f)
        except FileNotFoundError:
            pass
        except ValueError as e:         # poskozeny soubor neprepsat
            raise TurnError("Soubor turns.json je poškozený, otáčení je vypnuté") from e
        self.ok = {int(k): v for k, v in (data.get("ok") or {}).items()}           # id -> otisk, ma zustat, jak je
        self.jobs = {int(k): v for k, v in (data.get("jobs") or {}).items()}
        self.speed = data.get("speed") if data.get("speed") in SPEEDS else "calm"
        self.careful, self.outages = 0, app.HEALTH.outages
        self.answers = collections.deque(maxlen=30)     # jak dlouho (s) trvalo prvni cteni fotky
        self.worked = collections.deque(maxlen=20)      # jak dlouho (s) trvala cela fotka bez odpocinku

    def save(self):
        with self.lock:
            self.app.write_atomic(FILE, json.dumps({"ok": self.ok, "jobs": self.jobs, "speed": self.speed}, separators=(",", ":")))

    def update(self, job, **kw):
        with self.lock:
            job.update(kw)
            self.save()
        if kw.get("state") == ERROR:
            studio_log.note("queue", "Turning {}: {}".format(job["id"], kw.get("error")))

    # ---- hledani ----
    def items(self):
        """[(id, verze obrazku)] vlastnich fotek; stejne verze pouziva index hledani podle obsahu."""
        app = self.app
        with app.LOCK:
            own = {c["id"] for c in app.own_items(app.CAT) if c["type"] == 1}
            return [(i, ver) for i, _, ver in app.ai_items()[0] if i in own]

    def verdicts(self):
        """({id: (o kolik otocit, jistota)}, kolik fotek je posouzenych, kolik jich na posouzeni ceka, kolik jich je)"""
        items = dict(self.items())
        if not os.path.isfile(ai_search.db_file()):
            return {}, 0, 0, len(items)
        db = ai_search.open_index(ai_search.db_file())
        try:
            seen = {c: (deg, sure) for c, ver, deg, sure in db.execute("SELECT cid, ver, deg, sure FROM turn")
                    if items.get(c) == ver}
            todo = sum(1 for c, ver in db.execute("SELECT cid, ver FROM done WHERE kind='look' AND ok=1")
                       if items.get(c) == ver and c not in seen)
        finally:
            db.close()
        return {c: v for c, v in seen.items() if v[0]}, len(seen), todo, len(items)

    def scan_start(self):
        with self.lock:
            if self.scan["phase"] or not ai_env.ai_ready("onnxruntime"):
                return
            if not self.app.may_start(True):
                raise TurnError("Monument měl výpadek. Hledat půjde, až bude 10 minut bez potíží odpovídat.")
            self.scan.update(phase="model", done=0, total=0, left=None, waiting=False, paused=False, error=None, stop=False)
        threading.Thread(target=self._scan, daemon=True).start()

    def _scan(self):
        s = self.scan
        try:
            fetch_model()
            if s["stop"]:
                return
            env = dict(os.environ, STUDIO_URL=ai_search.STUDIO_URL, AI_DB=ai_search.db_file(), TURN_MODEL=model_path(),
                       PYTHONIOENCODING="utf-8", PYTHONUTF8="1", NO_PROXY="127.0.0.1")
            with open(os.path.join(ai_search.AI_CACHE, "turn.log"), "wb") as log:
                proc = worker(["scan"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log, env=env)
            s.update(proc=proc, phase="scan")
            if s["stop"]:
                self.scan_stop()
            end = None
            for m in ai_search._messages(proc):
                if "end" in m:
                    end = m
                else:
                    s.update(m)
            proc.wait()
            if end is None or end["end"] in ("error", "offline"):
                s["error"] = (end or {}).get("error") or "Hledání nečekaně skončilo"
        except Exception as e:
            s["error"] = str(e)
        finally:
            s.update(proc=None, phase=None, waiting=False)

    def scan_stop(self):
        self.scan["stop"] = True
        if self.scan["proc"]:
            ai_search._tell(self.scan["proc"], "stop")

    # ---- HEIC a RAW ----
    def named(self, cid, kinds):
        rows = self.app.CAT.tables["content"] if self.app.CAT else {}
        return ((rows.get(cid) or {}).get("filename") or "").lower().endswith(kinds)

    def heif_start(self):
        """Doplni do ai-env dekoder HEIC a zkusi znovu fotky, ktere na nem skoncily."""
        with self.lock:
            if self.heif["busy"] or not ai_env.ai_ready("onnxruntime"):
                return
            self.heif.update(busy=True, error=None)
        threading.Thread(target=self._heif, daemon=True).start()

    def _heif(self):
        error = None
        try:
            if not heif_ready():
                fetch_heif()
            self.retry(HEIF)
        except Exception as e:
            error = str(e)
        self.heif.update(busy=False, error=error)

    # ---- prehled ----
    def status(self):
        with self.app.LOCK, self.lock:
            by = {s: [j for j in self.jobs.values() if j["state"] == s] for s in (QUEUED, ERROR, DONE)}
            by[ERROR] = [j for j in by[ERROR] if not self.named(j["id"], RAW)]      # RAW ma na strance vlastni vysvetleni
            now = self.now
            return {"installed": ai_env.ai_ready("onnxruntime"), "model": os.path.isfile(model_path()),
                    "scan": {k: self.scan[k] for k in ("phase", "done", "total", "left", "waiting", "paused", "error")},
                    "heif": dict(self.heif, ready=heif_ready(), n=sum(self.named(j["id"], HEIF) for j in by[ERROR])),
                    "n": {s: len(v) for s, v in by.items()}, "now": now, "night": night.hint("turn"), "resting": self.resting > time.time(),
                    "settling": any(j["id"] != now and not self.allowed_now(j) for j in by[QUEUED]),
                    "speed": self.speed, "careful": self.careful > 0, "each": self.each(),
                    "errors": [{"id": j["id"], "error": j["error"]} for j in by[ERROR][:50]]}

    def overview(self):
        app = self.app
        if app.CAT is None or app.NEEDS_FULL:
            raise TurnError("Počkej, až se dokončí stažení katalogu")
        found, seen, todo, total = self.verdicts()
        spinning = set(app.file_fix.fixer(app).spinning())
        with app.LOCK, self.lock:
            rows = app.CAT.tables["content"]
            same = {i for i, s in self.ok.items() if rows.get(i, {}).get("checksum") == s}
            same |= {i for i, j in self.jobs.items() if rows.get(i, {}).get("checksum") == j["sum"]}
            raw = {i for i, (deg, sure) in found.items() if sure >= UNSURE and self.named(i, RAW)}
            same |= raw | spinning
            offer = sorted(((sure, i, deg) for i, (deg, sure) in found.items() if sure >= UNSURE and i not in same), reverse=True)
            done = sorted((j for j in self.jobs.values() if j["state"] == DONE
                           and rows.get(j["id"], {}).get("type") and not rows[j["id"]].get("deleted_at")),
                          key=lambda j: -j["at"])
            return dict(self.status(), seen=seen, todo=todo, photos=total, raw=len(raw),
                        clear=[{"id": i, "deg": d} for s, i, d in offer if s >= CLEAR and d != 180],
                        flip=[{"id": i, "deg": d} for s, i, d in offer if s >= CLEAR and d == 180],
                        unsure=[{"id": i, "deg": d} for s, i, d in offer if s < CLEAR],
                        fixed=[{"id": j["id"], "jpeg": photo_dates.is_jpeg(rows[j["id"]])} for j in done])

    # ---- co clovek rozhodl ----
    def confirm(self, turns, keep):
        """turns = [{id, deg}] otocit, keep = [id] nechat, jak jsou, a uz nenabizet."""
        if not isinstance(turns, list) or not isinstance(keep, list) or not 0 < len(turns) + len(keep) <= 500:
            raise TurnError("Nejsou vybrané žádné položky")
        with self.app.LOCK, self.lock:
            own = {c["id"]: c for c in self.app.own_items(self.app.CAT) if c["type"] == 1}
            for x in turns:
                if not isinstance(x, dict) or x.get("id") not in own or x.get("deg") not in (90, 180, 270):
                    raise TurnError("Návrhy se mezitím změnily, zkontroluj je znovu")
                if self.jobs.get(x["id"], {}).get("state") == QUEUED:
                    raise TurnError("Tahle fotka už na otočení čeká")
            for x in turns:
                self.ok.pop(x["id"], None)
                self.jobs[x["id"]] = {"id": x["id"], "add": x["deg"], "sum": own[x["id"]].get("checksum"),
                                      "state": QUEUED, "at": time.time()}
                self.asked.add(x["id"])
            for i in keep:
                if i in own:
                    self.ok[i] = own[i].get("checksum")
            self.save()
        self.wake.set()

    def undo(self, ids):
        """Cekajici fotku vyradi, hotovou vrati do puvodniho natoceni, "nechat byt" zrusi."""
        with self.lock:
            for i in ids:
                job = self.jobs.get(i)
                if job is None or i in self.ok:
                    self.ok.pop(i, None)
                elif job["state"] == DONE:
                    self.jobs[i] = {"id": i, "to": job["from"], "from": job["from"], "sum": job["sum"], "state": QUEUED,
                                    "at": time.time()}
                    self.asked.add(i)
                elif job["state"] == ERROR or (self.now != i and "to" not in job):     # rozdelana se musi dokoncit
                    del self.jobs[i]
            self.save()
        self.wake.set()

    def retry(self, kinds=""):
        with self.app.LOCK, self.lock:
            for j in self.jobs.values():
                if j["state"] == ERROR and self.named(j["id"], kinds) and not self.named(j["id"], RAW):
                    j.update(state=QUEUED, tries=0)
                    self.asked.add(j["id"])
            self.resting = self.bad = 0
            self.save()
        night.again("turn")
        self.wake.set()

    def cancel(self):
        with self.lock:
            for i in [i for i, j in self.jobs.items() if j["state"] == QUEUED and "to" not in j and i != self.now]:
                del self.jobs[i]
            self.save()

    # ---- fronta ----
    def busy(self):
        """Hledani mezitim ceka, zarizeni ma delat jen jednu vec naraz."""
        with self.lock:
            if self.now is not None or night.working() or \
                    not night.holds("turn") and any(j["state"] == QUEUED for j in self.jobs.values()):
                return True
        return not night.holds("fix") and self.files()["queued"] > 0

    def files(self):
        """Kolik fotek se otaci rovnou do noveho souboru (viz file_fix.spin) a kolik jich ceka na potvrzeni."""
        f = self.app.file_fix
        jobs = [f.fixer(self.app).jobs.get(i, {}) for i in f.fixer(self.app).spinning()]
        return {"queued": sum(j.get("state") in (f.QUEUED, f.WAITING) for j in jobs), "review": sum(j.get("state") == f.REVIEW for j in jobs)}

    def settled(self, sums):
        """sums = {id: otisk} fotek, u kterych uz clovek rozhodl, jak maji lezet; znovu se nenabidnou."""
        with self.lock:
            self.ok.update(sums)
            self.save()

    # ---- tempo ----
    def set_speed(self, speed):
        if speed not in SPEEDS:
            raise TurnError("Neplatné nastavení")
        with self.lock:
            self.speed = speed
            self.save()

    def pause(self, worked):
        """Jak dlouho (s) ma zarizeni po fotce odpocivat. Vybrana rychlost plati, jen dokud zarizeni odpovida jako obvykle."""
        if self.app.HEALTH.outages != self.outages:
            self.outages = self.app.HEALTH.outages
            self.slow_down("the Monument had an outage")
        least, share = SPEEDS["calm" if self.careful else self.speed]
        return max(least, share * worked)

    def slow_down(self, why):
        if not self.careful and self.speed != "calm":
            studio_log.note("queue", "Turning goes calmly for the next {} photos: {}".format(CAREFUL, why))
        self.careful = CAREFUL

    def answered(self, took):
        """Prvni cteni fotky je vzdy podobne velke, proto se na nem pozna, ze zarizeni nestiha."""
        usual = statistics.median(self.answers) if len(self.answers) >= 5 else None
        if took > SLOWEST or usual is not None and took > max(SLOW, SLOWER * usual):
            self.slow_down("the first read took {:.1f} s".format(took))
        else:
            self.careful = max(0, self.careful - 1)
        self.answers.append(took)

    def each(self):
        """{rychlost: kolik sekund by podle poslednich fotek trvala jedna}, None, dokud se nic neotocilo"""
        if not self.worked:
            return None
        work = statistics.median(self.worked)
        return {k: round(work + max(least, share * work)) for k, (least, share) in SPEEDS.items()}

    def allowed_now(self, job):
        return night.allows(self.app, "turn", job["id"] in self.asked, returning(job))

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            wait = 10
            try:
                begin = time.monotonic()
                if self.app.CAT is not None and not self.app.NEEDS_FULL and self.work():
                    worked, end = time.monotonic() - begin, time.monotonic()
                    while time.monotonic() - end < self.pause(worked):      # nova prace odpocinek nezkrati, zmena rychlosti ano
                        time.sleep(0.5)
                    continue
            except Exception as e:
                print("Turning photos:", e)
            self.wake.wait(wait)
            self.wake.clear()

    def work(self):
        """Otoci jednu fotku. Vrati False, kdyz ted neni co delat."""
        if time.time() < self.resting:
            return False
        with self.lock:
            if not any(j["state"] == QUEUED and self.allowed_now(j) for j in self.jobs.values()):
                return False
        with self.app.DEVICE_TURN:
            return self.turn_one()

    def turn_one(self):
        with self.lock:
            job = next((j for j in sorted(self.jobs.values(), key=lambda j: j["at"])
                        if j["state"] == QUEUED and self.allowed_now(j)), None)
            if not job:
                return False
            self.now = job["id"]
        failed, begin = None, time.monotonic()
        try:
            try:
                self.step(job)
                self.bad = 0
                self.worked.append(time.monotonic() - begin)
            except urllib.error.HTTPError as e:
                e.close()
                if e.code < 500:
                    raise TurnError("Zařízení fotku nevydalo (HTTP {})".format(e.code)) from e
                raise Unavailable("Zařízení neodpovídá") from e
        except (Unavailable, OSError, http.client.HTTPException) as e:
            self.slow_down("no answer")
            tries = job.get("tries", 0) + 1
            if tries >= TRIES:
                failed = str(e)
                self.update(job, state=ERROR, error=failed)
            else:
                self.update(job, tries=tries)
                studio_log.note("queue", "Turning {}: {}. The queue rests for {} s".format(job["id"], e, REST))
                self.resting = time.time() + REST
        except Unfit as e:
            self.update(job, state=ERROR, error=str(e))
        except Exception as e:
            failed = str(e) or type(e).__name__
            self.update(job, state=ERROR, error=failed)
        finally:
            with self.lock:
                self.now = None
        if failed:
            self.bad += 1
            if self.bad >= STOP_AFTER:
                night.halt("turn", failed)
        return True

    def first_part(self, cid, edited):
        """(zacatek originalu, jeho delka, popis uprav). Porovnanim se pozna, ze original zustal, jaky byl.

        Popis uprav nemusi prijit s casti souboru; kdyz fotka uprava ma mit (edited), rekne si o nej zvlast a soubor necte.
        """
        with self.app.open_original(cid, 0, original_read.PART - 1) as r:
            head, total, header = r.read(), r.total, r.headers.get("X-Monument-Edits")
        if edited and not header:
            with self.app.dev_open(self.app.image_path(cid, "orig")) as r:
                header = r.headers.get("X-Monument-Edits")
        return head, total, header

    def step(self, job):
        app, cid = self.app, job["id"]
        with app.LOCK:
            c = dict(app.CAT.tables["content"].get(cid) or {})
        if not c.get("type") or c.get("deleted_at") or c.get("checksum") != job["sum"]:
            raise Unfit("Fotka už v knihovně není")
        if job.get("to") != 0:          # vratit puvodni natoceni jde i bez prevodu
            if self.named(cid, RAW):
                raise Unfit(NO_RAW)
            if self.named(cid, HEIF) and not heif_ready():
                raise Unfit(NEED_HEIF)
        begin, again = time.monotonic(), c.get("edited") or "to" in job
        head, total, header = self.first_part(cid, again)
        if not again:
            self.answered(time.monotonic() - begin)
        if c.get("edited") and photo_dates.is_jpeg(c) and c.get("filesize") and total != c["filesize"]:
            raise Unfit(NOT_ORIGINAL)
        now = app.edit_rotation(header)
        if now is None or (c.get("edited") and not header):
            raise Unfit("Fotka je upravená v mobilu (ořez, filtr). Otočením by se ta úprava ztratila, otoč ji v mobilu.")
        if "to" not in job:             # cil se uklada pred zapisem, po preruseni se tak neotoci podruhe
            self.update(job, **{"from": now, "to": (now + job["add"]) % 360})
        os.makedirs(app.SAFE_DIR, exist_ok=True)
        backup = os.path.join(app.SAFE_DIR, "{}_{}".format(cid, app.safe_name(c.get("filename"), cid)))
        if now != job["to"]:
            self.write(job, c, backup, head, total)
        self.verify(job, backup, head, total)
        self.redrawn(cid, c.get("rv"))
        with self.lock:
            job.update(state=DONE, error=None, at=time.time())
            if job["to"] == job["from"]:        # vraceno: uz ji znovu nenabizet
                self.ok[cid] = job["sum"]
                self.jobs.pop(cid, None)
            self.save()

    def write(self, job, c, backup, head, total):
        app, cid, size, jpeg = self.app, job["id"], (0, 0), b""
        if job["to"]:
            with app.open_original(cid) as r:
                raw = r.read()
            if os.path.exists(backup):          # zustala po preruseni; novejsim ctenim se neprepisuje
                with open(backup, "rb") as f:
                    if f.read() != raw:
                        raise TurnError("Originál v Monumentu se liší od zálohy {}".format(backup))
            if len(raw) != total or not raw.startswith(head):
                raise TurnError("Originál se mezitím změnil")
            with open(backup, "wb") as f:
                f.write(raw)
            shown = None
            if not raw.startswith(b"\xff\xd8"):     # HEIC, PNG: overi se, ze je Monument ukazuje stejne natocene
                try:
                    shown = app.get_thumb(cid)
                except app.DeviceDown as e:
                    raise Unavailable("Zařízení neodpovídá") from e
                if not shown:
                    raise TurnError("Monument nevydal náhled fotky")
            jpeg, size = turned(raw, job["to"], backup, shown, job["from"])
        st, _, raw = app.send_rotation(cid, job["to"], jpeg, size)
        if st == 0 or st >= 500:
            raise Unavailable("Zařízení neodpovídá")
        if not 200 <= st < 300:
            try:
                text = app.dev_message(json.loads(raw.decode("utf-8", "replace")))
            except ValueError:
                text = None
            raise TurnError("Zařízení otočení odmítlo: {} (HTTP {})".format(text or "bez vysvětlení", st))

    def verify(self, job, backup, head, total):
        """Original musi po zapisu zustat stejny a uprava musi byt ta nase; teprve pak se zaloha smaze."""
        app, cid = self.app, job["id"]
        if os.path.exists(backup):
            total = os.path.getsize(backup)
            with open(backup, "rb") as f:
                head = f.read(original_read.PART)
        after, length, header = self.first_part(cid, job["to"])
        if (after, length) != (head, total):
            app.send_rotation(cid, 0, b"", (0, 0))
            raise TurnError("Zařízení po otočení nevrátilo původní originál, změnu jsem zrušil."
                            + (" Záloha originálu je v {}".format(backup) if os.path.exists(backup) else ""))
        for delay in (3, 6, None):          # popis upravy se muze objevit az za chvili
            if app.edit_rotation(header) == job["to"]:
                break
            if delay is None:
                raise TurnError("Zařízení otočení neuložilo")
            time.sleep(delay)
            header = self.first_part(cid, job["to"])[2]
        if os.path.exists(backup):
            os.remove(backup)

    def redrawn(self, cid, old):
        """Pocka, az zarizeni ohlasi novy nahled. Kdyz to trva, doplni ho pozdeji bezna synchronizace."""
        for delay in REDRAW:
            time.sleep(delay)
            try:
                self.app.sync(patient=False)
            except Exception as e:
                print("Sync:", e)
                return
            with self.app.LOCK:
                if self.app.CAT.tables["content"].get(cid, {}).get("rv") != old:
                    return


def worker(args, **kw):
    flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0
    return subprocess.Popen([ai_env.ai_python(), "-u", os.path.join(ai_env.APP_DIR, "orientation_worker.py")] + args,
                            cwd=ai_env.APP_DIR, creationflags=flags, **kw)


def turned(photo, deg, base, shown=None, now=0):
    """Otoci fotku po smeru hodin; vrati (novy JPEG, rozmery puvodni).

    shown = nahled ze zarizeni, na kterem je fotka uz otocena o now. Nesedi-li s ni, nic se neotoci.
    """
    source, target, look = base + ".in.tmp", base + ".out.tmp", base + ".look.tmp"
    try:
        with open(source, "wb") as f:
            f.write(photo)
        if shown:
            with open(look, "wb") as f:
                f.write(shown)
        proc = worker(["turn", source, target, str(deg)] + ([look, str(now)] if shown else []), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                      stderr=subprocess.PIPE)
        try:
            out, err = proc.communicate(timeout=300)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            raise TurnError("Fotku se nepodařilo otočit") from None
        if proc.returncode:
            print("Turning photos:", err.decode("utf-8", "replace")[-500:])
            raise TurnError("Fotku se nepodařilo otočit")
        size = json.loads(out)
        if size.get("differs"):
            raise Unfit("Soubor je natočený jinak, než jak fotku ukazuje Monument. Radši ji nechávám být.")
        with open(target, "rb") as f:
            return f.read(), (size["w"], size["h"])
    finally:
        for p in (source, target, look):
            if os.path.exists(p):
                os.remove(p)


def fetch_heif():
    """Prida do ai-env dekoder HEIC (2 MB z pypi.org). Fotky nikam neposila."""
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        done = subprocess.run([ai_env.ai_python(), "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir",
                               "--no-deps", "--only-binary", ":all:", HEIF_PACKAGE], stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=flags, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise TurnError("Doplněk se nepodařilo stáhnout. Zkontroluj připojení k internetu.") from e
    if done.returncode or not heif_ready():
        print("HEIC decoder:", done.stdout.decode("utf-8", "replace")[-800:])
        raise TurnError("Doplněk se nepodařilo stáhnout. Zkontroluj připojení k internetu.")


def fetch_model():
    """Jednou stahne model (80 MB). Fotky nikam neposila."""
    path = model_path()
    if os.path.isfile(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        with urllib.request.urlopen(MODEL[0], timeout=60) as r:
            raw = r.read()
    except (OSError, http.client.HTTPException) as e:
        raise TurnError("Model se nepodařilo stáhnout. Zkontroluj připojení k internetu.") from e
    if hashlib.sha256(raw).hexdigest() != MODEL[1]:
        raise TurnError("Stažený model je poškozený, zkus to znovu.")
    with open(path + ".tmp", "wb") as f:
        f.write(raw)
    os.replace(path + ".tmp", path)


TURNER = None


def turner(app):
    global TURNER
    with app.LOCK:
        if TURNER is None:
            TURNER = Turner(app)
        return TURNER


def start(app):
    try:
        turner(app).start()
    except TurnError as e:
        print("Turning photos:", e)


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/turns.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/turns":
        m = turner(app)
        return "application/json", dict(m.status() if "light" in q else m.overview(), files=m.files())
    if path == "/api/turn_busy":
        return "application/json", {"busy": turner(app).busy()}
    if path == "/api/turn_items":
        return "application/json", {"items": turner(app).items()}
    return None


def post(app, path, p):
    if path != "/api/turns":
        return None
    act, m = p.get("do"), turner(app)
    if act == "speed":
        m.set_speed(p.get("speed"))
        return m.status()
    if app.CAT is None or app.NEEDS_FULL:
        raise TurnError("Počkej, až se dokončí stažení katalogu")
    if act == "confirm":
        turn, keep = p.get("turn"), p.get("keep")
        if not isinstance(turn, list) or not all(isinstance(x, dict) and type(x.get("id")) is int for x in turn):
            raise TurnError("Nejsou vybrané žádné položky")
        # JPEG se otoci rovnou do noveho souboru, ostatni formaty jen v Monumentu
        with app.LOCK:
            files = {x["id"]: x.get("deg") for x in turn if photo_dates.is_jpeg(app.CAT.tables["content"].get(x["id"], {}))}
        if files:
            app.file_fix.fixer(app).spin(files)
        rest = [x for x in turn if x["id"] not in files]
        if rest or keep or not files:
            m.confirm(rest, keep)
    elif act == "undo":
        ids = app._ids(p)
        app.file_fix.fixer(app).unspin(ids)
        m.undo(ids)
    elif act in ("retry", "cancel", "scan_start", "scan_stop", "heif_start"):
        getattr(m, act)()
    else:
        raise TurnError("Neznámá akce")
    return dict(m.status(), files=m.files())
