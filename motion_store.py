# -*- coding: utf-8 -*-
"""
Pohyblive fotky v knihovne: ktere to jsou a jejich video pro prehravac.

Katalog Monumentu je nijak neznaci (overeno 26. 12. 2026 v jeho protokolu zmen), pozna se to az ze souboru. Staci konec
originalu (64 kB), proto se fotka zkontroluje, kdyz ji nekdo otevre, a cela knihovna jen na pokyn: po jedne, s pauzami
a jen fotky z telefonu, od nejnovejsich. Napred ty, ktere Uklid nabizi do kose. Vysledek je v cache/motion.json.
"""
import http.client, json, os, re, threading, time, urllib.error

import ffmpeg_tool, motion, night, original_read, photo_turns, studio_log
from motion_page import JS

PAUSE, REST = 0.5, 300          # mezi fotkami; kdyz zarizeni neodpovida
STOP_AFTER = 3
SMALLEST = 500_000              # mensi soubor video nema kam schovat
KEEP = 60                       # tolik poslednich videi zustane v cache
SAVE_EVERY = 25
KINDS = (".jpg", ".jpeg", ".heic", ".heif")
PHONES = re.compile(r"samsung.*(galaxy|sm-)|google|pixel|xiaomi|redmi|poco|oneplus|oppo|realme|honor|huawei|vivo|motorola|moto|nothing", re.I)
SINCE = 1420070400              # 2015; starsi telefony takove fotky nedelaly


class MotionError(ValueError):
    pass


class Store:
    def __init__(self, app):
        self.app, self.lock, self.wake = app, threading.RLock(), threading.Event()
        self.file, self.folder = os.path.join(app.CACHE_DIR, "motion.json"), os.path.join(app.CACHE_DIR, "motion")
        self.on, self.seen, self.rev = False, {}, 0         # seen = {id: [otisk souboru, 1 = pohybliva, 0 = ne]}
        self.asked, self.bad, self.resting, self.unsaved = False, 0, 0, 0
        self.queue, self.queued = [], None
        self.worked = -1e9      # kdy (monotonic) se naposledy zkontrolovala fotka, pro listu s prubehem
        self.fetching = threading.Lock()
        try:
            with open(self.file, encoding="utf-8") as f:
                data = json.load(f)
            self.on, self.seen = bool(data["on"]), {int(k): v for k, v in data["seen"].items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            print("Could not load motion.json, photos will be checked again:", e)

    def save(self):
        with self.lock:
            self.unsaved = 0
            self.app.write_atomic(self.file, json.dumps({"on": self.on, "seen": self.seen}, separators=(",", ":")))

    # ---- co se vi ----
    def row(self, cid):
        with self.app.LOCK:
            return dict((self.app.CAT.tables["content"] if self.app.CAT else {}).get(cid) or {})

    def known(self, row):
        """True, False, nebo None, kdyz se to jeste nevi."""
        hit = self.seen.get(row.get("id"))
        return bool(hit[1]) if hit and hit[0] == row.get("checksum") else None

    def learn(self, row, found):
        with self.lock:
            if self.known(row) is not found:
                self.seen[row["id"]] = [row.get("checksum"), int(found)]
                self.rev += found       # podle toho se prepocitava Uklid
                self.unsaved += 1

    @staticmethod
    def able(row, camera):
        """Muze to byt pohybliva fotka?"""
        return row.get("type") == 1 and (row.get("filesize") or 0) >= SMALLEST and (row.get("filename") or "").lower().endswith(KINDS) \
            and (row.get("taken_at") or SINCE) >= SINCE and bool(PHONES.search(camera or ""))

    def candidates(self):
        app = self.app
        with app.LOCK:
            if app.CAT is None:
                return []
            cams = {k: app.camera_name(v) for k, v in app.CAT.tables["camera"].items()}
            return [dict(c) for c in app.own_items(app.CAT) if self.able(c, cams.get(c.get("camera_id")))]

    def overview(self):
        """(id pohyblivych, id jeste nezkontrolovanych); cizi pohyblive fotky, ktere uz nekdo otevrel, jsou mezi prvnimi."""
        app = self.app
        with app.LOCK:
            rows = dict(app.CAT.tables["content"]) if app.CAT else {}
            found = [i for i, hit in list(self.seen.items()) if hit[1] and i in rows and self.known(rows[i])]
        return found, [r["id"] for r in self.candidates() if self.known(r) is None]

    def status(self):
        found, left = self.overview()
        return {"on": self.on, "ids": found, "left": left, "resting": self.resting > time.time(),
                "waiting": self.on and bool(left) and not self.free()}

    # ---- cteni ----
    def reader(self, cid):
        def read(at, size):
            with self.app.open_original(cid, at, at + size - 1) as r:
                return r.read()
        return read

    def check(self, cid):
        """Zjisti, jestli je fotka pohybliva, a zapamatuje si to."""
        row = self.row(cid)
        known = self.known(row)
        if known is None and row.get("type") == 1:
            with self.app.LOCK:
                cam = self.app.CAT.tables["camera"].get(row.get("camera_id"))
                cam = cam and self.app.camera_name(cam)
            if not self.able(row, cam):
                return False
            known = motion.find(row["filesize"], self.reader(cid)) is not None
            self.learn(row, known)
            if self.unsaved >= SAVE_EVERY or not self.on:
                self.save()
        return bool(known)

    def video(self, cid, plain=False):
        """Cesta k videu z fotky. plain = H.264, kdyz prohlizec puvodni video (HEVC) prehrat neumi."""
        row = self.row(cid)
        if row.get("type") != 1:
            raise MotionError("Fotka už v knihovně není")
        base = os.path.join(self.folder, "{}_{}".format(cid, (row.get("checksum") or "")[:12]))
        path, easy = base + ".mp4", base + "_h264.mp4"
        with self.fetching:
            if not os.path.isfile(path):
                read = self.reader(cid)
                place = motion.find(row.get("filesize") or 0, read)
                self.learn(row, place is not None)
                if not place:
                    raise MotionError("Tahle fotka žádné video neobsahuje")
                raw = read(*place)
                if len(raw) != place[1]:
                    raise MotionError("Video se nepodařilo načíst celé")
                os.makedirs(self.folder, exist_ok=True)
                with open(path + ".tmp", "wb") as f:
                    f.write(raw)
                os.replace(path + ".tmp", path)
                self.tidy()
            if plain and not os.path.isfile(easy):
                ffmpeg_tool.run(["-y", "-i", path, "-map", "0:v:0", "-map", "0:a:0?", "-c:v", "libx264", "-crf", "20", "-preset", "fast",
                                 "-pix_fmt", "yuv420p", "-c:a", "aac", "-movflags", "+faststart", "-f", "mp4", easy + ".tmp"])
                os.replace(easy + ".tmp", easy)
        return easy if plain else path

    def tidy(self):
        files = sorted((os.path.join(self.folder, n) for n in os.listdir(self.folder)), key=os.path.getmtime, reverse=True)
        for path in files[KEEP:]:
            try:
                os.remove(path)
            except OSError:         # zrovna se prehrava
                pass

    def turn(self, cid):
        """O kolik stupnu po smeru hodin otocit video, aby lezelo jako fotka. Pta se jen prohlizec, kteremu nesedi tvar."""
        row, path = self.row(cid), self.video(cid)
        with open(path, "rb") as f:
            lies = motion.angle(f.read())
        deg = 0
        if row.get("edited"):
            job = photo_turns.turner(self.app).jobs.get(cid) or {}
            deg = job.get("to", 90)
        elif (row.get("filename") or "").lower().endswith((".jpg", ".jpeg")):
            deg = motion.photo_angle(self.reader(cid)(0, min(row["filesize"], original_read.PART, 65536))) - lies
        return deg % 360 or 90

    def carry(self, old, new):
        """Fotku nahradila jeji opravena verze, video v ni zustalo."""
        known = self.known(old)
        if known is not None:
            self.learn(new, known)
            self.save()

    # ---- hledani v cele knihovne ----
    def switch(self, on):
        with self.lock:
            self.on, self.asked, self.bad, self.resting = on, on, 0, 0
            self.save()
        self.wake.set()

    def free(self):
        """Smi se ted cist? Prednost ma vsechno ostatni, co se zarizenim pracuje."""
        app = self.app
        return time.time() >= self.resting and app.may_start(self.asked) and not night.working() and not app.ai_search.running() \
            and not app.get_compress().now and not app.get_backup().busy.locked()

    def order(self):
        """Fotky ke kontrole; napred ty, ktere Uklid nabizi k vyrazeni."""
        rows = [r for r in self.candidates() if self.known(r) is None]
        data = self.app.CLEANUP["data"] or {}
        first = {i for part in ("copies", "series") for g in data.get(part, ()) for i in g["extra"]}
        rows.sort(key=lambda r: (r["id"] in first, r.get("taken_at") or 0, r["id"]))
        return [r["id"] for r in rows]          # bere se od konce

    def work(self):
        """Zkontroluje jednu fotku. Vrati False, kdyz ted neni co delat."""
        if not self.on or self.app.CAT is None or self.app.NEEDS_FULL or not self.free():
            return False
        if not self.queue and self.queued != self.app.REV:
            self.queued, self.queue = self.app.REV, self.order()
        if not self.queue:
            if self.unsaved:
                self.save()
            return False
        cid = self.queue.pop()
        try:
            with self.app.DEVICE_TURN:
                self.check(cid)
            self.bad, self.worked = 0, time.monotonic()
        except (OSError, http.client.HTTPException) as e:
            gone = isinstance(e, urllib.error.HTTPError) and e.code < 500
            self.bad += 0 if gone else 1
            if not gone:
                self.queue.insert(0, cid)
            if self.bad >= STOP_AFTER:
                studio_log.note("queue", "Motion photos: no answer, the search rests for {} s".format(REST))
                self.bad, self.resting = 0, time.time() + REST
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
                print("Motion photos:", e)
            self.wake.wait(wait)
            self.wake.clear()


STORE = None


def store(app):
    global STORE
    with app.LOCK:
        if STORE is None or STORE.file != os.path.join(app.CACHE_DIR, "motion.json"):      # testy maji kazdy svou slozku
            STORE = Store(app)
        return STORE


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/motion.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/motion":
        return "application/json", store(app).status()
    if path == "/api/motion_check":
        return "application/json", {"motion": store(app).check(int(q["id"]))}
    if path == "/api/motion_turn":
        return "application/json", {"deg": store(app).turn(int(q["id"]))}
    return None


def post(app, path, p):
    if path != "/api/motion":
        return None
    m = store(app)
    m.switch(p.get("on") is True)
    return m.status()
