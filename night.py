# -*- coding: utf-8 -*-
"""
Nocni rezim: otaceni fotek, opravy do souboru a indexovani pro hledani podle obsahu bezi jen v nastavenem case a po sobe.

Sam nic nevybira ani nepotvrzuje, jen rika frontam, kdy smeji pracovat (allows). Fronty, jejich stridani na zarizeni a cekani
na 10 minut dobrych odpovedi zustavaji, kde byly. Co clovek prave potvrdil nebo vraci (allows s urgent), na noc neceka.
  - Prednost ma nahravani do Monumentu: kdyz v katalogu pribudou polozky, ktere neposlalo Studio, je chvili klid.
  - Fronta, ktera se zastavila kvuli opakovanym chybam, zustane stat, dokud ji clovek znovu nepusti (halt, again).
  - Kdyz Monument behem noci OUTAGES-krat vypadne, do dalsi noci uz se ho nic z toho nedotkne.
Stav je v night.json (git ho ignoruje), takze rezim i souhrn prezije restart Studia.
"""
import collections, datetime, json, os, re, threading, time

import studio_log

APP_DIR = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(APP_DIR, "night.json")
TICK = 10
GAP = 120               # delsi mezera mezi tiky = pocitac spal nebo Studio nebezelo
QUIET = 300             # tak dlouho (s) po poslednim cizim nahrani se nic nedela
OWN_LAG = 20            # nove cislo v katalogu muze byt videt driv, nez se ho dozvi vlakno, ktere soubor nahralo
OUTAGES = 3
INDEX_ERRORS = 3
RECOUNT = 60            # jak casto (s) znovu pocitat, co zbyva do indexu
KINDS = ("turn", "fix", "index")        # v tomhle poradi: nejdriv otocit, pak zapisovat, indexovani trva nejdele
OFFLINE = ("encode", "check", "compare", "wait")        # faze zmenseni videa, kdy se ze zarizeni nic necte
CLOCK = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class NightError(ValueError):
    pass


def window(now, start, end):
    """(zacatek, konec) posledniho okna, ktere uz zacalo."""
    a, b = (datetime.time(*map(int, x.split(":"))) for x in (start, end))
    day = datetime.datetime.fromtimestamp(now).date()

    def at(d, clock):
        return datetime.datetime.combine(d, clock).timestamp()
    if at(day, a) > now:
        day -= datetime.timedelta(days=1)
    return at(day, a), at(day + datetime.timedelta(days=b <= a), b)


def keep_awake(on):
    """Odlozi uspani pocitace z necinnosti, obrazovka zhasnout smi. Nastaveni napajeni se nemeni a po skonceni procesu
    to prestane platit samo. Plati pro vlakno, ktere to zavola."""
    if os.name == "nt":
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x1 if on else 0))


class Night:
    def __init__(self, app):
        self.app, self.lock, self.wake = app, threading.RLock(), threading.Event()
        self.s = {"on": False, "from": "23:00", "to": "06:00", "awake": True, "since": 0, "manual": False, "halted": {},
                  "night": None, "last": None, "seen": 0, "fresh": False}
        try:
            with open(FILE, encoding="utf-8") as f:
                self.s.update(json.load(f))
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            print("Could not load night.json, night mode is off:", e)
        self.stage = self.block = None
        self.ran = False                    # probehl uz od startu Studia aspon jeden tik?
        self.top, self.new, self.quiet = None, {}, 0
        self.index_bad, self.counted, self.todo_index = 0, 0, False
        self.outages, self.held_awake = app.HEALTH.outages, False

    def save(self):
        with self.lock:
            self.app.write_atomic(FILE, json.dumps(self.s, ensure_ascii=False))

    # ---- co smi fronty ----
    def allows(self, kind, asked):
        if not self.s["on"]:
            return self.app.may_start(asked)
        # v noci u toho nikdo neni, proto se vzdy ceka na 10 minut dobrych odpovedi
        return self.runs(kind) and self.app.may_start(self.s["manual"])

    def runs(self, kind):
        return self.stage == kind and not self.block and kind not in self.s["halted"]

    def halt(self, kind, why):
        with self.lock:
            if self.s["on"] and kind not in self.s["halted"]:
                studio_log.note("night", "{} stopped after repeated errors: {}".format(kind, why))
                self.s["halted"][kind] = why
                self.save()

    def again(self, kind):
        with self.lock:
            if self.s["halted"].pop(kind, None) is not None:
                self.save()
            self.index_bad, self.counted = 0, 0
        self.wake.set()

    def retry(self, kind):
        """Clovek chce zastavenou frontu pustit dal."""
        turner = self.turner()
        if kind == "turn" and turner:
            turner.resting = turner.bad = 0
        elif kind == "fix":
            self.fixer().resume()
        self.again(kind)

    def index_ended(self, error):
        self.index_bad = self.index_bad + 1 if error else 0
        if self.index_bad >= INDEX_ERRORS:
            self.halt("index", error)

    # ---- fronty ----
    def turner(self):
        try:
            return self.app.photo_turns.turner(self.app)
        except self.app.photo_turns.TurnError:      # poskozeny turns.json, otaceni nebezi
            return None

    def fixer(self):
        return self.app.file_fix.fixer(self.app)

    @staticmethod
    def jobs(queue, *states):
        if queue is None:
            return []
        with queue.lock:
            return [dict(j) for j in queue.jobs.values() if j["state"] in states]

    def left(self):
        turner, pt, ff = self.turner(), self.app.photo_turns, self.app.file_fix
        return {"turn": sum(not pt.returning(j) for j in self.jobs(turner, pt.QUEUED)),
                "fix": len(self.jobs(self.fixer(), ff.QUEUED, ff.WAITING))}

    def index_todo(self):
        """Zbyva neco do indexu? Pocita se pres celou knihovnu, proto jen obcas."""
        if time.time() - self.counted > RECOUNT:
            self.todo_index, self.counted = any(a < b for a, b in self.index_counts()["done"].values()), time.time()
        return self.todo_index and self.app.ai_search.wanted()

    def pending(self):
        n, halted = self.left(), self.s["halted"]
        work = [k for k in KINDS[:2] if n[k] and k not in halted]
        if not work and "index" not in halted and self.index_todo():
            work.append("index")
        return work

    def uploads(self, now):
        """Pribylo v Monumentu neco, co neposlalo Studio (zaloha z telefonu)? Pozna se to z bezne synchronizace katalogu."""
        app = self.app
        with app.LOCK:
            if app.CAT is None or app.NEEDS_FULL:
                return
            ids = app.CAT.tables["content"]
            top = max(ids, default=0)
            if self.top is None or top < self.top:      # start Studia, nebo zarizeni po resetu
                self.top, self.new = top, {}
                return
            if top > self.top:
                self.new.update((i, now) for i in ids if i > self.top)
                self.top = top
        for i, at in list(self.new.items()):
            if now - at >= OWN_LAG:
                del self.new[i]
                if i not in app.pc_backup.MINE:
                    self.quiet = max(self.quiet, at + QUIET)

    def blocked(self, stage, now):
        """Proc se ted neda pracovat, i kdyz je co delat."""
        app, ai = self.app, self.app.ai_search
        if now < self.quiet:
            return "phone"
        copier, compress, turner = app.copy_to_me.copier(app), app.get_compress(), self.turner()
        with compress.lock:
            busy = [n["phase"] for n in compress.now.values()]
        if app.updates.long_jobs() or app.get_backup().busy.locked() or any(p not in OFFLINE for p in busy):
            return "other"
        if stage != "index":
            return "switch" if ai.running() else None       # indexovani dobiha
        # index cte porad, u ostatnich front se zarizeni strida po jedne polozce
        if busy or any(copier.allowed_now(j) for j in self.jobs(copier, app.copy_to_me.QUEUED, app.copy_to_me.WAITING)) or \
                any(compress.allowed_now(j) for j in self.jobs(compress, app.video_compress.QUEUED, app.video_compress.SEND)):
            return "other"
        return "switch" if self.fixer().now or turner and turner.now is not None else None

    # ---- noc ----
    def begin(self, key, start, end):
        pt, ff = self.app.photo_turns, self.app.file_fix
        self.s["night"] = {"key": key, "start": start, "end": end, "gaps": [], "waits": {}, "outages": 0, "ended": False, "base": {
            "turn": [j["id"] for j in self.jobs(self.turner(), pt.ERROR)],
            "fix": [j["id"] for j in self.jobs(self.fixer(), ff.ERROR, ff.EDITED)], "index": self.index_counts()}}

    def index_counts(self):
        ai = self.app.ai_search
        try:
            done, bad = ai.counts() if ai.wanted() else ({}, 0)
        except Exception as e:          # katalog se teprve stahuje
            print("Night mode:", e)
            done, bad = {}, 0
        return {"done": done, "bad": bad}

    def results(self, night):
        """Co se od zacatku noci udelalo, co neproslo a kolik zbyva."""
        pt, ff, base = self.app.photo_turns, self.app.file_fix, night["base"]

        def fresh(kind, jobs):
            old = set(base[kind])
            return [j for j in jobs if j["id"] not in old]

        def reasons(jobs):
            return collections.Counter(j.get("error") or "" for j in jobs).most_common(5)
        turner, fixer, left = self.turner(), self.fixer(), self.left()
        bad = {"turn": fresh("turn", self.jobs(turner, pt.ERROR)), "fix": fresh("fix", self.jobs(fixer, ff.ERROR))}
        out = {"turn": {"done": sum(j["at"] >= night["start"] for j in self.jobs(turner, pt.DONE))},
               "fix": {"done": sum((j.get("since") or 0) >= night["start"] for j in self.jobs(fixer, ff.REVIEW)),
                       "edited": len(fresh("fix", self.jobs(fixer, ff.EDITED)))}}
        for k in bad:
            out[k].update(failed=len(bad[k]), why=reasons(bad[k]), left=left[k])
        now = self.index_counts()
        was = base["index"]["done"] or now["done"]
        out["index"] = {"done": {k: max(0, v[0] - was.get(k, v)[0]) for k, v in now["done"].items()},
                        "left": {k: v[1] - v[0] for k, v in now["done"].items()},
                        "failed": max(0, now["bad"] - base["index"]["bad"]) if base["index"]["done"] else 0}
        out["check"] = self.app.backup_check.checker(self.app).read_since(night["start"])
        return out

    def finish(self):
        night, self.s["night"] = self.s["night"], None
        r = self.results(night)
        some = r["check"]["done"] or any(r[k][x] for k in ("turn", "fix") for x in ("done", "failed", "left")) or r["fix"]["edited"] or \
            any(r["index"]["done"].values()) or any(r["index"]["left"].values())
        if some:
            night.pop("base")
            self.s.update(last=dict(night, results=r, halted=dict(self.s["halted"])), fresh=True)
            studio_log.note("night", "Finished: {}".format(json.dumps(dict(r, waits=night["waits"], gaps=night["gaps"]))))

    def tick(self):
        now, s = time.time(), self.s
        with self.lock:
            seen, slept = s["seen"], self.ran and now - s["seen"] > GAP
            gap = seen and now - seen > GAP
            s["seen"], self.ran = now, True
            if not s["on"]:
                self.stage = self.block = None
                return self.awake(False)
            if slept:
                self.app.HEALTH.forget()        # po probuzeni se sit i zarizeni teprve rozbiha
            self.uploads(now)
            before = json.dumps(s, ensure_ascii=False)

            key, end = window(now, s["from"], s["to"])
            if s["night"] and s["night"]["key"] < key:
                self.missed(seen, now, slept, gap)
                self.finish()
            if not s["night"] and end > s["since"] and key > (s.get("key") or 0):
                s["key"] = key
                self.begin(key, max(key, s["since"]), end)
            night = s["night"]
            if night:
                self.missed(seen, now, slept, gap)
                night["outages"] += max(0, self.app.HEALTH.outages - self.outages)
                if night["outages"] >= OUTAGES:
                    night["ended"] = True
                if now >= night["end"]:
                    self.finish()
                    night = None
            self.outages = self.app.HEALTH.outages

            active = s["manual"] or night and not night["ended"]
            work = self.pending() if active else []
            reading = self.app.backup_check.checker(self.app).wants()       # na zarizeni nesaha, bezi vedle ostatnich
            if s["manual"] and not work and not reading:
                s["manual"] = False
            stage = work[0] if work else None
            block = self.blocked(stage, now) if stage else None
            self.stage, self.block = stage, block
            if night and stage and seen and not gap:
                why = block or (None if self.app.ai_search.settled() else "device")
                if why and why != "switch":
                    night["waits"][why] = round(night["waits"].get(why, 0) + now - seen)
            if self.app.ai_search.running() and (stage != "index" or block):
                self.app.ai_search.index_stop()
            self.awake(bool(s["awake"] and (stage or reading and (s["manual"] or night))))
            if night or json.dumps(s, ensure_ascii=False) != before:        # v noci i kvuli "seen": odkdy Studio nebezelo
                self.save()

    def missed(self, seen, now, slept, gap):
        """Cast noci, kdy pocitac spal nebo Studio nebezelo."""
        night = self.s["night"]
        a, b = max(seen, night["start"]), min(now, night["end"])
        if gap and b - a > GAP:
            night["gaps"].append([round(a), round(b), "sleep" if slept else "off"])

    def awake(self, on):
        if on != self.held_awake:
            self.held_awake = on
            keep_awake(on)

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            try:
                self.tick()
            except Exception as e:
                self.stage = None
                studio_log.note("night", "Failed: {!r}".format(e), "tick")
                print("Night mode:", e)
            self.wake.wait(TICK)
            self.wake.clear()

    # ---- pokyny ----
    def set(self, p):
        on, a, b, awake = (p.get(k) for k in ("on", "from", "to", "awake"))
        if type(on) is not bool or type(awake) is not bool or not all(isinstance(x, str) and CLOCK.fullmatch(x) for x in (a, b)):
            raise NightError("Neplatné nastavení")
        if a == b:
            raise NightError("Začátek a konec musí být v jiný čas")
        with self.lock:
            s, now = self.s, time.time()
            turned, moved = on != s["on"], (a, b) != (s["from"], s["to"])
            if s["on"] and s["night"] and (turned or moved):
                key, end = window(now, a, b)
                if on and now < end:                # noc bezi dal, jen konci jindy
                    s["night"].update(key=key, end=end)
                    s["key"] = key
                else:
                    self.finish()
            if turned or moved:
                s.update(since=now, key=s.get("key") if s["night"] else 0)
            s.update({"on": on, "from": a, "to": b, "awake": awake})
            if turned:
                s.update(manual=False, halted={})
                fixer = self.fixer()
                if on and fixer.why and fixer.rest > self.app.copy_to_me.REST:      # uz ted stoji kvuli chybam za sebou
                    self.halt("fix", fixer.why)
            self.save()
        self.wake.set()

    def manual(self, on):
        with self.lock:
            if not self.s["on"]:
                raise NightError("Noční režim je vypnutý, úlohy běží samy")
            self.s["manual"], self.counted = on, 0
            self.save()
        self.wake.set()

    # ---- stranka ----
    def hint(self, kind):
        """Pro stranku ulohy: proc ted nepracuje. None = nocni rezim do toho nemluvi."""
        s = self.s
        if not s["on"]:
            return None
        night = s["night"]
        return {"from": s["from"], "halted": s["halted"].get(kind), "stage": self.stage, "block": self.block,
                "ended": bool(night and night["ended"] and not s["manual"]),
                "active": bool(s["manual"] or night), "mine": self.stage == kind}

    def status(self):
        with self.lock:
            s, night = self.s, self.s["night"]
            out = {k: s[k] for k in ("on", "from", "to", "awake", "manual", "halted", "last", "fresh")}
            out.update(stage=self.stage, block=self.block, inside=bool(night), ended=bool(night and night["ended"]),
                       settling=not self.app.ai_search.settled(), left=dict(self.left(), index=self.index_todo(), check=self.app.backup_check.checker(self.app).wants()), windows=os.name == "nt")
            return out


NIGHT = None


def start(app):
    global NIGHT
    NIGHT = Night(app)
    NIGHT.start()


def allows(app, kind, asked, urgent=False):
    return app.may_start(asked) if NIGHT is None or urgent else NIGHT.allows(kind, asked)


def holds(kind):
    """Drzi uloha kvuli nocnimu rezimu? (bez ohledu na to, jestli je zarizeni v poradku)"""
    return NIGHT is not None and NIGHT.s["on"] and not NIGHT.runs(kind)


def free():
    """Smi ted bezet dlouha prace, ktera se Monumentu vubec netyka (kontrola zaloh)? Na zarizeni ani na ostatni fronty neceka."""
    return NIGHT is None or not NIGHT.s["on"] or bool(NIGHT.s["manual"] or NIGHT.s["night"])


def working():
    """Nektera z nocnich uloh ma prave zarizeni pro sebe."""
    return NIGHT is not None and NIGHT.stage is not None


def halt(kind, why):
    if NIGHT:
        NIGHT.halt(kind, why)


def again(kind):
    if NIGHT:
        NIGHT.again(kind)


def index_ended(error):
    if NIGHT:
        NIGHT.index_ended(error)


def hint(kind):
    return NIGHT.hint(kind) if NIGHT else None


def brief():
    """Do prubezneho dotazu stranky: ceka na cloveka novy souhrn?"""
    return bool(NIGHT and NIGHT.s["fresh"])


# ======================= HTTP =======================
def get(path):
    if path == "/night.js":
        from night_page import JS
        return "text/javascript; charset=utf-8", JS
    if path == "/api/night" and NIGHT:
        return "application/json", NIGHT.status()
    return None


def post(path, p):
    if path != "/api/night" or not NIGHT:
        return None
    do = p.get("do")
    if do == "set":
        NIGHT.set(p)
    elif do in ("now", "stop"):
        NIGHT.manual(do == "now")
    elif do == "again" and p.get("kind") in KINDS:
        NIGHT.retry(p["kind"])
    elif do == "seen":
        with NIGHT.lock:
            NIGHT.s["fresh"] = False
            NIGHT.save()
    else:
        raise NightError("Neznámá akce")
    return NIGHT.status()
