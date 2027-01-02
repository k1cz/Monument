# -*- coding: utf-8 -*-
"""
Doplneni nahledu: fotky s obliceji, jejichz nahled jeste neni v cache/thumbs, takze je poznavani lidi nema z ceho posoudit.

Nahledy jinak prichazeji jen samy, kdyz se fotka ukaze v mrizce. Tady je Studio na pokyn cloveka stahne samo: po jednom, s pauzou,
a uhne vsemu ostatnimu, co s Monumentem pracuje. Napred obliceje, ktere zatim nikdo nepojmenoval, potom potvrzeni lide.
Uz stazene se nestahuje znovu, takze pozastaveni ani restart nic neztrati. Stav je v cache/thumb_fill.json.
"""
import collections, json, os, shutil, threading, time

import night, people_match, studio_log
from thumb_fill_page import JS

PAUSE, REST = 0.5, 300          # s: mezi nahledy; kdyz zarizeni neodpovida
STOP_AFTER = 3
RENEW = 500                     # po kolika nahledech ma poznavani lidi zacit pocitat i s novymi
ROOM = 2 * 1024 ** 3            # tolik mista (B) musi na disku zustat
ALIVE = 30                      # s: pracuje, kdyz v teto dobe nejaky nahled stahlo


class Fill:
    def __init__(self, app):
        self.app, self.lock, self.wake = app, threading.RLock(), threading.Event()
        self.file = os.path.join(app.CACHE_DIR, "thumb_fill.json")
        self.on = self.night = self.asked = False       # night = jen v case nocniho rezimu
        self.queue, self.done, self.total = collections.deque(), 0, 0
        self.lost = set()       # fotky, ke kterym Monument nahled nema
        self.bad, self.resting, self.fresh, self.error = 0, 0, 0, None
        self.worked, self.pace = -1e9, None
        self.counted = None, 0, {"free": 0, "known": 0}
        try:
            with open(self.file, encoding="utf-8") as f:
                data = json.load(f)
            self.on, self.night = data["on"] is True, data["night"] is True
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("Could not load thumb_fill.json, filling in thumbnails is off:", e)

    def save(self):
        self.app.write_atomic(self.file, json.dumps({"on": self.on, "night": self.night}))

    # ---- co chybi ----
    def order(self):
        """(fotky s nepojmenovanym oblicejem, fotky s potvrzenymi lidmi), obe bez nahledu a v poradi, v jakem nejvic pomuzou."""
        m = people_match.matcher(self.app)
        have = m._have() | self.lost
        by, rows, _ = m.free()
        faces = collections.defaultdict(list)
        for r, *_ in rows.values():
            if r["content_id"] not in have:
                faces[r["face_id"]].append((-r["width"] * (r.get("height") or 0), r["content_id"]))
        # kazdy oblicej napred jednou, a to ten, ktery nema jeste zadny nahled; vic nez EACH jich poznavani nepouzije
        first = [(len(by.get(f, ())) + n, -len(v), cid) for f, v in faces.items() for n, (_, cid) in enumerate(sorted(v)) if len(by.get(f, ())) + n < people_match.EACH]
        free = list(dict.fromkeys(cid for _, _, cid in sorted(first)))
        with self.app.LOCK:
            named = {k for k, p in self.app.CAT.tables["person"].items() if p.get("name")}
            sure = m._rows(lambda r, pid, ok: ok and pid in named, None)
        groups, seen, each = collections.defaultdict(list), collections.Counter(), collections.Counter()
        for r, _, _, _, pid in sure.values():
            if r["content_id"] in have:
                seen[pid] += 1
                each[r["face_id"]] += 1
            else:
                groups[r["face_id"]].append((pid, r["content_id"]))
        # z kazdeho potvrzeneho obliceje napred jedna fotka, a mezi nimi napred lide, kterych je znamo nejmin
        turn = sorted((each[f] + n, seen[pid], cid) for f, ids in groups.items() for n, (pid, cid) in enumerate(sorted(set(ids))))
        skip = set(free)
        return free, [cid for cid in dict.fromkeys(cid for _, _, cid in turn) if cid not in skip]

    def count(self):
        """Kolik fotek nahled nema; prochazi katalog i slozku, proto nejvys jednou za minutu."""
        rev, at, out = self.counted
        if rev != self.app.REV or time.time() - at > 60:
            free, known = self.order()
            out = {"free": len(free), "known": len(known)}
            self.counted = self.app.REV, time.time(), out
        return out

    def status(self):
        app = self.app
        if app.CAT is None or app.NEEDS_FULL:
            return {"on": self.on, "free": 0, "known": 0}
        out = dict(self.count(), on=self.on, night=self.night, nights=bool(night.NIGHT and night.NIGHT.s["on"]), done=self.done, total=self.total,
                   left=len(self.queue), lost=len(self.lost), error=self.error, run=self.running())
        if self.on and self.pace and self.queue:
            out["eta"] = round(self.pace * len(self.queue))
        return out

    def running(self):
        return self.on and time.monotonic() - self.worked < ALIVE

    # ---- prace ----
    def switch(self, on, at_night=False):
        with self.lock:
            self.on, self.asked, self.night, self.bad, self.resting, self.error = on, on, on and at_night, 0, 0, None
            self.queue.clear()
            self.done = self.total = 0
            self.pace, self.counted = None, (None, 0, {})
            self.save()
        if not on:
            self.renew()
        self.wake.set()

    def renew(self):
        if self.fresh:
            self.fresh = 0
            people_match.matcher(self.app).renew()

    def stop(self, error=None):
        """Hotovo, nebo to dal nejde."""
        self.switch(False)
        self.error = error

    def free(self):
        """Smi se ted cist? Prednost ma vsechno ostatni, co se zarizenim pracuje."""
        app = self.app
        return time.time() >= self.resting and app.may_start(self.asked) and (not self.night or night.free()) and not night.working() \
            and not app.ai_search.running() and not app.get_compress().now and not app.get_backup().busy.locked()

    def work(self):
        """Stahne jeden nahled. Vrati False, kdyz ted neni co delat."""
        app = self.app
        if not self.on or app.CAT is None or app.NEEDS_FULL or not self.free():
            return False
        if not self.queue:
            free, known = self.order()
            if not free and not known:
                self.stop()
                return False
            with self.lock:
                self.queue.extend(free + known)
                self.total = self.done + len(self.queue)
        if shutil.disk_usage(app.THUMB_DIR).free < ROOM:
            self.stop("Na disku počítače dochází místo")
            return False
        try:
            cid = self.queue.popleft()
        except IndexError:          # mezitim to nekdo pozastavil
            return False
        start = time.monotonic()
        try:
            with app.DEVICE_TURN:
                raw = app.get_thumb(cid)
        except app.DeviceDown:
            self.queue.append(cid)
            self.bad += 1
            if self.bad >= STOP_AFTER:
                studio_log.note("queue", "Thumbnails: no answer, filling in rests for {} s".format(REST))
                self.bad, self.resting = 0, time.time() + REST
            return True
        if raw is None:
            self.lost.add(cid)
        elif not os.path.isfile(app.thumb_path(cid)):
            self.stop("Náhled se nepodařilo uložit na disk")
            return False
        else:
            self.fresh += 1
        self.bad, self.worked = 0, time.monotonic()
        self.done += 1
        took = self.worked - start + PAUSE
        self.pace = took if self.pace is None else .95 * self.pace + .05 * took
        if self.fresh >= RENEW:
            self.renew()
        return True

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            wait = 10
            try:
                if self.work():
                    wait = PAUSE
            except Exception as e:
                studio_log.note("error", "Thumbnails: {!r}".format(e), ("thumbs", type(e).__name__))
            self.wake.wait(wait)
            self.wake.clear()


FILL = None


def fill(app):
    global FILL
    with app.LOCK:
        if FILL is None or FILL.file != os.path.join(app.CACHE_DIR, "thumb_fill.json"):      # testy maji kazdy svou slozku
            FILL = Fill(app)
        return FILL


# ======================= HTTP =======================
def get(app, path):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/thumbs.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/thumbs":
        return "application/json", fill(app).status()
    return None


def post(app, path, p):
    if path != "/api/thumbs":
        return None
    f = fill(app)
    f.switch(p.get("on") is True, p.get("night") is True)
    return f.status()
