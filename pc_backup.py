# -*- coding: utf-8 -*-
"""
Zalohovani slozek z pocitace do Monumentu a kontrola, co z nich v Monumentu chybi.

Soubory v pocitaci se jen ctou, nikdy se nemeni ani nemazou. Mala fotka a video do WHOLE jde najednou na v2/content,
vetsi soubor po castech na v2/content/chunk jako z Android appky. Appka posila po castech i mala videa, ale z tech
Monument pri zkousce 26. 12. 2026 po minute zahodil 22 z 27; poslana vcelku zustala vsechna. Moc velke telo odmitne (413).

Co uz v Monumentu je, se pozna podle content.checksum. Overeno na knihovne se 77 tisici polozkami:
fotky maji SHA-1 celeho souboru, vetsina videi ale jen SHA-1 textu "nazev.velikost" malymi pismeny.
Prejmenovane video se proto pozna az porovnanim obsahu s videem stejne velikosti.
"""
import base64, calendar, hashlib, json, os, re, struct, threading, time

import safe_file

IMAGES = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "heic": "image/heic", "heif": "image/heif",
          "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp", "tif": "image/tiff", "tiff": "image/tiff",
          "dng": "image/x-adobe-dng", "cr2": "image/x-canon-cr2", "cr3": "image/x-canon-cr3",
          "nef": "image/x-nikon-nef", "arw": "image/x-sony-arw", "orf": "image/x-olympus-orf",
          "rw2": "image/x-panasonic-rw2", "raf": "image/x-fuji-raf", "pef": "image/x-pentax-pef",
          "srw": "image/x-samsung-srw"}
VIDEOS = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "3gp": "video/3gpp", "avi": "video/x-msvideo",
          "mkv": "video/x-matroska", "webm": "video/webm", "wmv": "video/x-ms-wmv", "mpg": "video/mpeg",
          "mpeg": "video/mpeg", "mts": "video/mp2t", "m2ts": "video/mp2t"}
MIME = dict(IMAGES, **VIDEOS)
CHUNK = 10 * 1024 * 1024        # stejne jako Android appka: vetsi soubory jdou po castech
WHOLE = 49950000                # nejvetsi video, ktere Monument pri zkousce vzal vcelku; 67 MB uz odmitl
PIECE = 512 * 1024              # po tolika se cte video, ktere jde na zarizeni vcelku
FRESH = 60                      # soubor zmeneny pred chvili se mozna jeste kopiruje, pocka na priste
SKIP_DIRS = {"$recycle.bin", "system volume information", "@eadir", "node_modules", "appdata"}
# OneDrive a spol.: soubor je jen v cloudu a cteni by ho cele stahlo
CLOUD_ONLY = 0x1000 | 0x40000 | 0x400000

# stavy souboru
OK, TRASH, REMOVED, MISSING, REFUSED, CLOUD, WAITING = ("ok", "trash", "removed", "missing", "refused", "cloud",
                                                        "waiting")
PROBE_AFTER = 600       # po teto dobe (s) se zarizeni zepta, jestli nezverejneny soubor nezahodilo
DROPS = 3               # tolikrat zahozeny soubor uz automaticka zaloha znovu neposila
DATE_TRIES = 5


class BackupError(Exception):
    pass


class Refused(Exception):
    """Zarizeni tenhle typ souboru neumi, nema cenu to zkouset znovu."""


# ======================= soubory v pocitaci =======================
def scan(root):
    """Vyda (cesta, velikost, mtime_ns, jen_v_cloudu) pro fotky a videa ve slozce a podslozkach."""
    stack = [root]
    while stack:
        try:
            entries = sorted(os.scandir(stack.pop()), key=lambda e: e.name.lower())
        except OSError:
            continue        # slozka bez pristupu
        for e in entries:
            try:
                if e.is_dir(follow_symlinks=False):
                    if not e.name.startswith(".") and e.name.lower() not in SKIP_DIRS:
                        stack.append(e.path)
                    continue
                ext = e.name.rsplit(".", 1)[-1].lower()
                if ext not in MIME or e.name.startswith(".") or not e.is_file(follow_symlinks=False):
                    continue
                st = e.stat(follow_symlinks=False)
            except OSError:
                continue
            if st.st_size and time.time() - st.st_mtime > FRESH:
                yield e.path, st.st_size, st.st_mtime_ns, bool(getattr(st, "st_file_attributes", 0) & CLOUD_ONLY)


def name_key(path, size):
    return hashlib.sha1("{}.{}".format(os.path.basename(path).lower(), size).encode("utf-8")).hexdigest()


def is_video(path):
    return path.rsplit(".", 1)[-1].lower() in VIDEOS


def checksum(source, stop=lambda: False):
    """SHA-1 obsahu souboru (cesta) nebo otevreneho proudu."""
    h = hashlib.sha1()
    with (open(source, "rb") if isinstance(source, str) else source) as f:
        while True:
            part = f.read(1 << 20)
            if not part:
                return h.hexdigest()
            if stop():
                raise InterruptedError
            h.update(part)


def _exif_date(buf):
    """Datum porizeni z EXIF jako text 'RRRR:MM:DD HH:MM:SS', nebo None."""
    at = buf.find(b"Exif\0\0")
    tiff = buf[at + 6:] if at >= 0 else buf
    order = {b"II*\0": "<", b"MM\0*": ">"}.get(tiff[:4])
    if not order:
        return None

    def ifd(pos):
        n = struct.unpack_from(order + "H", tiff, pos)[0]
        return {struct.unpack_from(order + "H", tiff, pos + 2 + 12 * i)[0]: pos + 2 + 12 * i for i in range(min(n, 500))}

    def value(entry):
        return struct.unpack_from(order + "I", tiff, entry + 8)[0]
    try:
        main = ifd(value(-4))
        sub = ifd(value(main[0x8769])) if 0x8769 in main else {}
        for table, tag in ((sub, 0x9003), (sub, 0x9004), (main, 0x0132)):
            if tag in table:
                pos = value(table[tag])
                return tiff[pos:pos + 19].decode("ascii", "replace")
    except struct.error:
        pass
    return None


def _video_date(f, size):
    """Cas porizeni z hlavicky MP4/MOV (UTC), nebo None."""
    def boxes(pos, end):
        while pos + 8 <= end:
            f.seek(pos)
            head = f.read(16)
            if len(head) < 8:
                return
            n, kind, body = struct.unpack(">I", head[:4])[0], head[4:8], pos + 8
            if n == 1 and len(head) == 16:
                n, body = struct.unpack(">Q", head[8:])[0], pos + 16
            elif n == 0:
                n = end - pos
            if n < 8:
                return
            yield kind, body, pos + n
            pos += n
    for kind, a, b in boxes(0, size):
        if kind == b"moov":
            for kind2, c, _ in boxes(a, b):
                if kind2 == b"mvhd":
                    f.seek(c)
                    raw = f.read(12)
                    ts = struct.unpack(">Q", raw[4:12])[0] if raw[0] else struct.unpack(">I", raw[4:8])[0]
                    return ts - 2082844800      # MP4 pocita od roku 1904
    return None


def taken_at(path, from_name=lambda name: None):
    """Kdy fotka vznikla (unixovy cas): udaje v souboru, pak nazev, nakonec datum souboru."""
    st = os.stat(path)
    ts = None
    try:
        with open(path, "rb") as f:
            if path.rsplit(".", 1)[-1].lower() in ("mp4", "m4v", "mov", "3gp"):
                ts = _video_date(f, st.st_size)
            else:
                m = re.match(r"(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d):(\d\d)", _exif_date(f.read(512 * 1024)) or "")
                if m:
                    ts = time.mktime(tuple(map(int, m.groups())) + (0, 0, -1))
    except (OSError, ValueError, OverflowError, struct.error, IndexError):
        pass
    if ts is None or not 0 < ts < time.time() + 86400:
        wall = from_name(os.path.basename(path))        # mistni cas zapsany jako UTC
        ts = time.mktime(time.gmtime(wall)[:8] + (-1,)) if wall else st.st_mtime
    return max(0, int(ts))


# ======================= nahrani jednoho souboru =======================
def fingerprint(name, size):
    return base64.b64encode("{}.{}".format(name, size).encode("utf-8")).decode("ascii")


def _frame(name, mime, fields=()):
    """(content_type, zacatek tela, konec tela); mezi ne patri obsah souboru."""
    mark = "----MonumentStudio" + os.urandom(12).hex()
    safe = name.replace('"', "%22").replace("\r", "%0D").replace("\n", "%0A")
    head = '--{}\r\nContent-Disposition: form-data; name="file"; filename="{}"\r\nContent-Type: {}\r\n\r\n'.format(
        mark, safe, mime)
    tail = "".join('\r\n--{}\r\nContent-Disposition: form-data; name="{}"\r\n\r\n{}'.format(mark, k, v) for k, v in fields)
    return "multipart/form-data; boundary=" + mark, head.encode("utf-8"), (tail + "\r\n--" + mark + "--\r\n").encode("utf-8")


def multipart(name, mime, data, fields=()):
    """(content_type, telo) se souborem a pripadnymi poli."""
    ctype, head, tail = _frame(name, mime, fields)
    return ctype, head + data + tail


class FileBody:
    """Telo pozadavku se souborem, ktery se cte az behem odesilani; velke video se tak nemusi vejit do pameti."""

    def __init__(self, f, size, head, tail, progress, stop):
        self.f, self.size, self.head, self.tail, self.progress, self.stop = f, size, head, tail, progress, stop
        self.length = len(head) + size + len(tail)

    def __iter__(self):
        yield self.head
        self.f.seek(0)
        sent = 0
        while sent < self.size:
            if self.stop():
                raise InterruptedError
            part = self.f.read(min(PIECE, self.size - sent))
            if not part:
                raise BackupError("Soubor se během nahrávání změnil")
            yield part
            sent += len(part)
            self.progress(sent)
        yield self.tail


def _reply(status, data):
    """Vysledek nahrani: (hotovo, id obsahu, dalsi pozice). Starsi firmware neposila 'status'."""
    data = data if isinstance(data, dict) else {}
    kind = data.get("status")
    if type(kind) is not int:
        kind = (3 if data.get("duplicateContentId") is not None else
                2 if data.get("next_offset") is not None or data.get("nextOffset") is not None else
                1 if data.get("id") is not None else None)
    if status == 400 and kind == 6:
        raise Refused()
    content = data.get("content") if isinstance(data.get("content"), dict) else {}
    cid = next((v for v in (data.get("contentId"), data.get("duplicateContentId"), data.get("id"), content.get("id"))
                if type(v) is int), None)
    if status == 409 and kind != 2:
        return True, cid, None
    if status == 200 and kind == 2 or status == 409:
        pos = data.get("nextOffset")
        return False, None, data.get("next_offset") if pos is None else pos
    if status == 200:
        return True, cid, None
    raise BackupError(data.get("message") or "HTTP {}".format(status))


LARGE = None            # LARGE(cesta, velikost, progress, stop) -> (id, je_novy): jina cesta pro video, ktere vcelku neprojde; None = nejde
ALL = lambda: False     # maji pres ni jit vsechny soubory? (volba v Nastaveni)
DATE = lambda cid, when: None      # doplni datum tomu, co prislo jinou cestou nez primo; zarizeni ho tam nedostalo
HOLD = lambda stop: False       # pri vypadku zarizeni pocka, az bude v poradku (watchdog.py), a vrati True
MINE = set()            # co od spusteni nahralo Studio samo; ostatni nove polozky v katalogu prisly odjinud


def upload(path, size, when, send, progress=lambda sent: None, stop=lambda: False, whole=False, share=True):
    """Nahraje soubor a vrati (id obsahu, je_novy). send(cesta, hlavicky, telo, metoda=None) -> (status, hlavicky, json).
    whole = i velkou fotku poslat vcelku; po castech Monument zahazoval videa a u fotek se to nevi.
    share = smi jit pres sitovou slozku, kdyz jsou tam zapnute vsechny soubory. Jinudy se pak potichu neposila."""
    if share and ALL() and LARGE:
        got = LARGE(path, size, progress, stop, checksum(path, stop))
        if not got:
            raise BackupError("Síťová složka Monumentu není dostupná, soubor se neposlal")
        cid, fresh = got
        if fresh:
            DATE(cid, when)
    else:
        cid, fresh = _upload(path, size, when, send, progress, stop, whole)
    MINE.add(cid)
    return cid, fresh


def _upload(path, size, when, send, progress, stop, whole):
    name = os.path.basename(path)
    ext = name.rsplit(".", 1)[-1].lower()
    mime, mark = MIME[ext], {"Content-Fingerprint-Encoded": fingerprint(name, size)}
    with open(path, "rb") as f:
        whole = whole or ext in VIDEOS
        if size < (WHOLE if whole else CHUNK):
            tzo = calendar.timegm(time.localtime(when)) // 60 - when // 60     # vcetne letniho casu
            ctype, head, tail = _frame(name, mime, (("taken_at", when), ("filesize", size), ("tzo", tzo)))
            body = FileBody(f, size, head, tail, progress, stop) if whole else head + f.read() + tail
            try:
                st, _, data = send("v2/content", dict(mark, **{"Content-Type": ctype}), body)
            except BackupError:
                if stop():          # preruseni uprostred odesilani hlasi sit jako vypadek spojeni
                    raise InterruptedError
                raise
            if st != 413:
                done, cid, _ = _reply(st, data)
                if not done:
                    raise BackupError("Zařízení soubor nepřijalo celý")
                return cid, st == 200
        got = LARGE(path, size, progress, stop) if ext in VIDEOS and LARGE else None
        if got:
            return got
        # kolik uz zarizeni ma z minuleho pokusu
        st, hdrs, data = send("v2/content/upload-status", dict(mark, taken_at=str(when)), None)
        if st == 200:
            pos = int(hdrs.get("content-offset") or (data.get("contentOffset") if isinstance(data, dict) else 0) or 0)
        else:
            done, cid, pos = _reply(st, data)
            if done:
                return cid, False
        while True:
            if stop():
                raise InterruptedError
            if type(pos) is not int or not 0 <= pos < size:
                raise BackupError("Zařízení chce pokračovat od nesmyslného místa")
            progress(pos)
            f.seek(pos)
            ctype, body = multipart(name, mime, f.read(CHUNK))
            st, _, data = send("v2/content/chunk", dict(mark, **{"Content-Type": ctype, "Content-Offset": str(pos)}), body)
            done, cid, nxt = _reply(st, data)
            if done:
                return cid, st == 200
            if type(nxt) is not int or nxt <= pos:
                raise BackupError("Nahrávání se neposouvá")
            pos = nxt


# ======================= zaloha =======================
class Backup:
    """Seznam slozek, kontrola proti katalogu a nahravani chybejicich souboru.

    rows()  -> radky content z katalogu (sync=True je predtim dotahne ze zarizeni)
    send    -> viz upload()
    fetch(id) -> otevreny proud s originalem ze zarizeni
    """

    def __init__(self, state_file, rows, send, fetch, from_name=lambda name: None, fresh=None):
        self.fresh = fresh      # fresh_video.Fresh: nova videa se mohou ulozit rovnou zmensena
        self.file, self.rows, self.send, self.fetch, self.from_name = state_file, rows, send, fetch, from_name
        self.lock = threading.RLock()
        self.busy = threading.Lock()
        self.cancel, self.pausing, self.args, self.auto_run = False, False, None, False
        self.resume = None      # co ma zaloha po restartu Studia dodelat
        self.asked = False      # zadal uzivatel od spusteni Studia zalohu nebo kontrolu sam?
        self.wanted = None      # (send_missing, again), co uzivatel zadal a ceka, az se zarizeni vzpamatuje
        self.folders, self.auto = [], False
        self.sums = {}          # cesta -> [velikost, mtime_ns, otisk]; at se vse necte pokazde znovu
        self.remote = {}        # id videa v Monumentu -> SHA-1 jeho obsahu, kdyz ho bylo potreba zjistit
        self.seen = {}          # otisk -> [id, velikost] souboru, ktere uz v Monumentu jednou byly
        # Prijeti souboru jeste neni zaloha: zarizeni ho zpracovava i nekolik minut a obcas ho zahodi.
        self.pending = {}       # otisk -> [id, velikost, nazev, kdy vznikl, je_novy, kdy se nahral]
        self.dropped = {}       # otisk -> kolikrat ho zarizeni po prijeti zahodilo
        self.undated = {}       # id nahrane fotky bez data -> [kdy vznikla, pocet pokusu o doplneni]
        self.refused = {}       # otisk -> 1, typ souboru zarizeni neumi
        self.files = {}         # vysledek posledni kontroly: cesta -> (stav, velikost)
        self.errors = {}        # cesta -> text chyby z posledniho behu
        self.checked = self.saved = self.tried = 0
        self.summary = (0, [])
        self.job = {"phase": None, "done": 0, "total": 0, "bytes": 0, "all_bytes": 0, "sent": 0, "error": None}
        self.load()

    # ---- ulozeny stav ----
    def load(self):
        try:
            with open(self.file, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        self.folders, self.auto = list(d.get("folders") or []), bool(d.get("auto"))
        self.sums, self.seen, self.refused = d.get("sums") or {}, d.get("seen") or {}, d.get("refused") or {}
        self.remote, self.pending = d.get("remote") or {}, d.get("pending") or {}
        self.dropped, self.undated = d.get("dropped") or {}, d.get("undated") or {}
        if isinstance(d.get("resume"), list) and len(d["resume"]) == 2:
            self.wanted = tuple(map(bool, d["resume"]))

    def save(self):
        with self.lock:
            text = json.dumps({"folders": self.folders, "auto": self.auto, "sums": self.sums, "seen": self.seen,
                               "refused": self.refused, "remote": self.remote, "pending": self.pending,
                               "dropped": self.dropped, "undated": self.undated,
                               "resume": self.resume}, ensure_ascii=False, separators=(",", ":"))
            safe_file.write(self.file, text)
            self.saved = time.time()

    # ---- slozky ----
    def _idle(self):
        if self.busy.locked():
            raise BackupError("Kontrola nebo zálohování už běží")

    def add(self, path):
        self._idle()
        path = os.path.normpath(str(path or "").strip())
        if not os.path.isabs(path) or not os.path.isdir(path):
            raise BackupError("Taková složka na tomto počítači není")
        with self.lock:
            for f in self.folders:
                if _inside(path, f):
                    raise BackupError("Tahle složka už se zálohuje")
            # nadrazena slozka uz podslozky zahrnuje
            self.folders = sorted([f for f in self.folders if not _inside(f, path)] + [path], key=str.lower)
            self.save()

    def remove(self, path):
        self._idle()
        with self.lock:
            self.folders = [f for f in self.folders if f != path]
            self.wanted = self.wanted if self.folders else None
            self.files = {p: v for p, v in self.files.items() if any(_inside(p, f) for f in self.folders)}
            self.errors = {p: v for p, v in self.errors.items() if p in self.files}
            self.save()

    def set_auto(self, on):
        with self.lock:
            self.auto = bool(on)
            self.save()

    # ---- prehled pro UI ----
    def status(self):
        with self.lock:
            if time.time() - self.summary[0] > 2 or not self.busy.locked():
                self.summary = (time.time(), self._summary())
            return {"folders": self.summary[1], "auto": self.auto, "checked": self.checked, "running": self.busy.locked(),
                    "job": dict(self.job), "errors": len(self.errors),
                    "undated": sum(n >= DATE_TRIES for _, n in self.undated.values())}

    def _summary(self):
        with self.lock:
            out = []
            for f in self.folders:
                n, size = {}, 0
                for p, (state, s) in self.files.items():
                    if _inside(p, f):
                        n[state] = n.get(state, 0) + 1
                        size += s if state == MISSING else 0
                out.append({"path": f, "online": os.path.isdir(f), "n": n, "missing_bytes": size})
            return out

    def listing(self, state, limit=2000):
        with self.lock:
            hit = sorted(p for p, v in self.files.items() if (p in self.errors if state == "error" else v[0] == state))
            return {"total": len(hit), "files": [{"path": p, "size": self.files[p][1], "error": self.errors.get(p)}
                                                 for p in hit[:limit]]}

    # ---- prace na pozadi ----
    def start(self, send_missing, again=False, auto=False):
        """Spusti kontrolu (a pripadne nahrani) na pozadi. again = nahrat i to, co bylo v Monumentu smazano."""
        if not self.busy.acquire(False):
            raise BackupError("Kontrola nebo zálohování už běží")
        self.cancel, self.tried, self.wanted = False, time.time(), None
        self.args, self.auto_run = (send_missing, again), auto
        self.job = {"phase": "sync", "done": 0, "total": 0, "bytes": 0, "all_bytes": 0, "sent": 0, "error": None}
        threading.Thread(target=self._work, args=(send_missing, again, auto), daemon=True).start()

    def ask(self, send_missing, again, now):
        """Pokyn uzivatele: zacne hned, nebo (now=False) pocka, az to spusti Studio."""
        self.asked = True
        if now:
            return self.start(send_missing, again)
        self._idle()
        self.wanted = (send_missing, again)

    def stop(self):
        had, self.cancel, self.wanted = self.wanted, True, None
        if had:
            self.save()     # odlozena zaloha po restartu Studia je i na disku, tak at se neozve znovu

    def pause(self):
        """Pred restartem Studia: dokonci rozdelany soubor a zbytek zalohy si zapamatuje i na disk."""
        with self.lock:
            if not self.busy.locked():
                self.resume = self.wanted
            elif not self.cancel and not self.auto_run:
                self.resume = self.args
            self.wanted, self.pausing = None, True
            self.save()

    def unpause(self):
        """Restart se nekona, zaloha muze pokracovat."""
        with self.lock:
            self.wanted, self.resume, self.pausing = self.resume, None, False
            self.save()

    def unsettled(self):
        """Zbyva neco, co zarizeni po nahrani jeste zpracovavalo?"""
        with self.lock:
            return bool(self.pending) or any(n < DATE_TRIES for _, n in self.undated.values())

    def settle(self):
        """Bez prochazeni slozek dokonci to, co zarizeni po nahrani jeste zpracovavalo."""
        if not self.unsettled() or not self.busy.acquire(False):
            return
        try:
            self._confirm(self._device())
            self.save()
        finally:
            self.busy.release()

    def _work(self, send_missing, again, auto):
        try:
            self.check()
            if send_missing:
                self.send_all((MISSING, REMOVED) if again else (MISSING,), auto)
        except InterruptedError:
            pass
        except Exception as e:
            self.job["error"] = str(e)
        finally:
            self.job["phase"] = None
            try:
                self.save()
            except OSError as e:
                self.job["error"] = str(e)
            self.busy.release()

    def _stop(self):
        return self.cancel

    def _stop_reading(self):
        """Pri cteni se na zarizeni nic nemeni, pred restartem ho tedy jde prerusit hned."""
        return self.cancel or self.pausing

    def check(self):
        """Porovna slozky s katalogem. Obsah cte jen u souboru, jejichz velikost v Monumentu existuje."""
        on = self._device()
        on = self._confirm(on)
        self.job["phase"] = "scan"
        found, gone = {}, [f for f in self.folders if not os.path.isdir(f)]
        for folder in self.folders:
            for path, size, mtime, cloud in scan(folder):
                if self._stop_reading():
                    raise InterruptedError
                found[path] = (size, mtime, cloud)
                self.job["total"] = len(found)
        with self.lock:
            # odpojeny disk neznamena smazane soubory
            self.sums = {p: v for p, v in self.sums.items() if p in found or any(_inside(p, f) for f in gone)}
            sizes = set(on.by_size) | {v[1] for v in self.seen.values()} | {v["was"] for v in self._links().values()}
            todo = [p for p, (size, mtime, cloud) in found.items() if not cloud and size in sizes
                    and self._sum(p, size, mtime) is None and name_key(p, size) not in on.by_sum]
        self.job.update(phase="read", done=0, total=len(todo), bytes=0, all_bytes=sum(found[p][0] for p in todo))
        for path in todo:
            size, mtime, _ = found[path]
            try:
                value = checksum(path, self._stop_reading)
                with self.lock:
                    self.sums[path] = [size, mtime, value]
            except InterruptedError:
                raise
            except OSError:
                pass        # zamceny soubor zustane mezi chybejicimi, duvod ukaze pokus o nahrani
            self.job["done"] += 1
            self.job["bytes"] += size
            self._save_sometimes()
        self._compare_videos(on, found)
        with self.lock:
            files = {}
            for path, (size, mtime, cloud) in found.items():
                state = self._state(on, path, size, self._sum(path, size, mtime))
                files[path] = (CLOUD if cloud and state == MISSING else state, size)
            self.files, self.checked = files, int(time.time())
            self.errors = {p: e for p, e in self.errors.items() if files.get(p, (None,))[0] == MISSING}

    def _links(self):
        return self.fresh.all() if self.fresh else {}

    def _device(self):
        """Cerstvy katalog; original, ktery je v Monumentu zmenseny, se v nem najde podle sveho otisku."""
        on = _Device(self.rows(True))
        for value, link in self._links().items():
            row = on.by_id.get(link["id"])
            if row and row.get("filesize") == link["size"]:
                on.learn(value, row)
        return on

    def _smaller(self, path, value):
        """Zmensena verze noveho videa, nebo None. Kdyz ji Monument uz jednou zahodil, jde original."""
        if not self.fresh or not is_video(path) or value in self.dropped:
            return None
        self.job["shrink"] = 0
        try:
            return self.fresh.shrink(path, value, self._stop_reading, lambda part: self.job.update(shrink=part))
        finally:
            self.job["shrink"] = None

    def _sum(self, path, size, mtime):
        known = self.sums.get(path)
        return known[2] if known and known[:2] == [size, mtime] else None

    def _compare_videos(self, on, found):
        """Video s jinym nazvem: stahne ze zarizeni videa stejne velikosti a porovna obsah."""
        need = {}
        for path, (size, mtime, _) in found.items():
            value = self._sum(path, size, mtime)
            if is_video(path) and value and value not in on.by_sum and name_key(path, size) not in on.by_sum:
                need.update((r["id"], r) for r in on.by_size.get(size, ()) if r.get("type") == 2)
        todo = [r for cid, r in need.items() if str(cid) not in self.remote]
        self.job.update(phase="compare", done=0, total=len(todo), bytes=0, all_bytes=sum(r["filesize"] for r in todo))
        for r in todo:
            value = checksum(self.fetch(r["id"]), self._stop_reading)
            with self.lock:
                self.remote[str(r["id"])] = value
            self.job["done"] += 1
            self.job["bytes"] += r["filesize"]
        for cid, r in need.items():
            on.learn(self.remote[str(cid)], r)

    def _state(self, on, path, size, value):
        keys = [k for k in (value, name_key(path, size)) if k]
        row = next((on.by_sum[k] for k in keys if k in on.by_sum), None)
        if row:
            self.seen[keys[0]] = [row["id"], size]
            return TRASH if row.get("deleted_at") else OK
        if value in self.pending:
            return WAITING
        if any(k in self.refused for k in keys):
            return REFUSED
        return REMOVED if any(k in self.seen for k in keys) else MISSING

    def _save_sometimes(self):
        if time.time() - self.saved > 30:
            self.save()

    def send_all(self, states, auto=False):
        with self.lock:
            todo = sorted(p for p, v in self.files.items() if v[0] in states)
            self.errors = {}
            if auto:
                for p in todo:
                    if self.dropped.get(self.sums.get(p, [0, 0, None])[2], 0) >= DROPS:
                        self.errors[p] = "Zařízení soubor opakovaně zahodilo"
                todo = [p for p in todo if p not in self.errors]
            self.job.update(phase="send", done=0, total=len(todo), bytes=0, all_bytes=sum(self.files[p][1] for p in todo))
        sent, bad_row = set(), 0
        for path in todo:
            if self.cancel or self.pausing:
                break
            size = self.files[path][1]
            base = self.job["bytes"]
            try:
                HOLD(lambda: self.cancel or self.pausing)
                self._send_one(path, sent, lambda pos: self.job.update(bytes=base + pos))
                bad_row = 0
            except InterruptedError:
                break
            except Refused:
                pass
            except Exception as e:
                with self.lock:
                    self.errors[path] = str(e)
                bad_row += 1
                if bad_row >= 5:
                    self.job["error"] = "Zálohování se zastavilo po opakovaných chybách: {}".format(e)
                    break
            self.job["bytes"] = base + size
            self.job["done"] += 1
            self._save_sometimes()
        if sent:
            self.job["phase"] = "verify"
            self._verify(sent)

    def _send_one(self, path, sent, progress):
        st = os.stat(path)
        size, mtime = st.st_size, st.st_mtime_ns
        value = self._sum(path, size, mtime) or checksum(path, self._stop)
        with self.lock:
            self.sums[path] = [size, mtime, value]
        if value not in sent:       # tataz fotka ve dvou slozkach se posle jednou
            when = taken_at(path, self.from_name)
            small = self._smaller(path, value)
            goes = (small.path, small.size) if small else (path, size)
            try:
                attempt = tries = outages = 0
                while True:
                    try:
                        cid, fresh = upload(*goes, when, self.send, progress, self._stop)
                        break
                    except Refused:
                        with self.lock:
                            self.refused[value] = 1
                            self.files[path] = (REFUSED, size)
                        raise
                    except BackupError:
                        attempt += 1
                        if HOLD(lambda: self.cancel or self.pausing):
                            outages += 1
                            if outages == 2:        # co kdyz zarizeni shazuje prave tenhle soubor
                                raise
                            tries = 0
                            continue
                        if tries == 2:
                            raise
                        tries += 1
                        time.sleep(2 * tries)
            finally:
                if small:
                    small.drop()
            if os.stat(path).st_mtime_ns != mtime:
                raise BackupError("Soubor se během nahrávání změnil")
            if small and cid is not None:
                self.fresh.link(value, size, cid, small)
            sent.add(value)
            with self.lock:
                self.pending[value] = [cid, size, os.path.basename(path), when, fresh or attempt > 0, int(time.time())]
            self.job["sent"] += 1
        with self.lock:
            self.files[path] = (WAITING, size)

    def _verify(self, sent):
        """Za zalohovane se pocita jen to, co zarizeni opravdu ma. Co nestihne hned, dokonci settle()."""
        for delay in (0, 1, 2, 4, 8, 15, 30):
            time.sleep(delay)
            self._confirm(self._device())
            if self.cancel or self.pausing or not any(v in self.pending for v in sent):
                break

    def _confirm(self, on):
        """Porovna nahrane soubory s katalogem, doplni chybejici data a vrati aktualni katalog."""
        conflict = set()
        for value, (cid, size, name, when, fresh, at) in list(self.pending.items()):
            row = on.by_sum.get(value) or on.by_sum.get(name_key(name, size))
            if row:
                self.dropped.pop(value, None)
                if fresh and row["id"] == cid and not row.get("taken_at"):
                    self.undated[str(cid)] = [when, 0]
            elif cid is None or cid in on.by_id:
                conflict.add(value)
            elif time.time() - at > PROBE_AFTER and self._is_gone(cid):
                self.dropped[value] = self.dropped.get(value, 0) + 1
            else:
                continue
            del self.pending[value]
        on = self._fix_dates(on)
        with self.lock:
            for path, (state, size) in list(self.files.items()):
                value = self.sums.get(path, [0, 0, None])[2]
                if state == WAITING and value not in self.pending:
                    self.files[path] = (self._state(on, path, size, value), size)
                    if value in conflict:
                        self.errors[path] = "Zařízení ho považuje za kopii jiného souboru"
        return on

    def _is_gone(self, cid):
        """Zpracovavany soubor vraci 400 'Please wait', zahozeny 404."""
        return self.send("v2/content/{}?size=tn&format=jpeg".format(cid), {}, None)[0] == 404

    def _fix_dates(self, on):
        """Po nahrani po castech zarizeni datum nepouzije; u souboru bez vlastniho data ho proto doplni."""
        def left():
            for cid in list(self.undated):
                row = on.by_id.get(int(cid))
                if not row or row.get("taken_at") or row.get("deleted_at"):
                    del self.undated[cid]
            return [c for c, (_, n) in self.undated.items() if n < DATE_TRIES]
        todo = left()
        for cid in todo:
            self.undated[cid][1] += 1
            # bez casoveho pasma zarizeni bere taken_at jako mistni cas
            wall = calendar.timegm(time.localtime(self.undated[cid][0]))
            self.send("v2/content", {"Content-Type": "application/json; charset=UTF-8"},
                      json.dumps({"cids": [int(cid)], "taken_at": wall}).encode("ascii"), "PUT")
        if todo:
            on = self._device()
            left()
        return on


class _Device:
    """Co je v Monumentu: radky podle otisku (prednost ma fotka mimo kos) a podle velikosti."""

    def __init__(self, rows):
        self.by_sum, self.by_size, self.by_id = {}, {}, {}
        for r in rows:
            if r.get("type"):
                self.by_id[r["id"]] = r
            if r.get("type") and r.get("checksum"):
                self.by_size.setdefault(r.get("filesize"), []).append(r)
                self.learn(r["checksum"].lower(), r)

    def learn(self, value, row):
        old = self.by_sum.get(value)
        if old is None or (old.get("deleted_at") and not row.get("deleted_at")):
            self.by_sum[value] = row


def _inside(path, folder):
    a, b = os.path.normcase(path), os.path.normcase(folder)
    return a == b or a.startswith(b.rstrip("\\/") + os.sep)
