# -*- coding: utf-8 -*-
"""
Kontrola zaloh: porovna katalog Monumentu s jinou kopii fotek (slozka nebo disk) a rekne, co v ni chybi nebo je poskozene.

Nic nemaze, nekopiruje ani neopravuje. Monumentu se na nic nepta, otisky a velikosti originalu uz katalog ma; kopie se jen cte.

  - Fotka: katalog ma SHA-1 celeho souboru, stejny obsah se tedy pozna jiste a na nazvu nezalezi.
  - Video: vetsina ma v katalogu jen SHA-1 textu "nazev.velikost" (viz pc_backup.py). Kdyz Studio obsah videa odjinud nezna, da se rict
    jen to, ze sedi nazev a velikost (NAMED).
  - Poskozeni (DAMAGED) se hlasi, jen kdyz je videt na souboru samem: je prazdny, useknuty, bez hlavicky, nebo se od minula zmenil jeho
    obsah, ale ne cas. Jiny obsah sam o sobe je jen jina verze: Studio meni data, otaci fotky a zmensuje videa.
  - Stejny nazev nestaci, IMG_0001.JPG ma kazdy fotoaparat. Jina verze musi mit i stejny den porizeni, nebo ji Studio zna jako puvodni soubor.

Cteni celeho disku trva hodiny: prectene soubory se pamatuji podle cesty, velikosti a casu (cache/copies/), po restartu se navaze a se
zapnutym nocnim rezimem se cte jen v noci. Kde kopie lezi, vi jen trida Folder.
"""
import calendar, hashlib, json, os, re, socket, struct, threading, time, unicodedata

import night
import pc_backup
import safe_file
import studio_log
import updates
from pc_backup import CLOUD_ONLY, MIME, SKIP_DIRS, VIDEOS, is_video, name_key

# stavy polozky; poradi = ktera kopie ma prednost, kdyz jich je k jedne polozce vic
SAME, NAMED, PENDING, VERSION, DAMAGED, UNREAD, MISSING = STATES = ("same", "named", "pending", "version", "damaged", "unread", "missing")
PART = 1 << 20
RETRY = 60              # jak casto (s) zkusit, jestli uz je odpojeny disk zpatky
TICK = 5
SAVE_EVERY = 120        # seznam souboru ma i desitky MB, neuklada se po kazdem
RECOUNT = 15            # behem cteni se vysledek prepocita nejvys takhle casto
DAY = 26 * 3600         # cas ve videu je v UTC a ve fotce mistni, proto o neco vic nez den
RENAMED = 1 << 20       # od teto velikosti se stejne velke video povazuje za totez i pod jinym nazvem
SMALLER = "_komprese"   # viz video_compress.SUFFIX
JPEG, BOXES = ("jpg", "jpeg"), ("heic", "heif", "mp4", "m4v", "mov", "3gp")


class CheckError(ValueError):
    pass


class Gone(OSError):
    """Kopie ted neni dostupna (odpojeny disk, vypnute NAS)."""


# ======================= je soubor cely? =======================
def _jpeg(f, size):
    pos = 2
    while True:
        f.seek(pos)
        head = f.read(4)
        if len(head) < 4:
            return "cut"
        if head[0] != 0xFF:
            return None if any(head) else "cut"
        if head[1] == 0xFF:
            pos += 1
            continue
        if head[1] <= 1 or 0xD0 <= head[1] <= 0xD9:     # znacky bez delky sem nepatri, takovy soubor neposuzuji
            return None
        pos += 2 + struct.unpack(">H", head[2:])[0]
        if pos > size:
            return "cut"
        if head[1] == 0xDA:
            break
    # v obrazovych datech za FF nasleduje jen 00 nebo znacka, prvni FFD9 je proto skutecny konec; za nim smi byt cokoliv
    f.seek(pos)
    last = b""
    while True:
        part = f.read(PART)
        if not part:
            return "cut"
        if b"\xff\xd9" in last + part:
            return None
        last = part[-1:]


def _png(f, size):
    pos = 8
    while pos + 12 <= size:
        f.seek(pos)
        n, kind = struct.unpack(">I4s", f.read(8))
        if kind == b"IEND":
            return None
        if not kind.isalpha():
            return None if any(kind) else "cut"
        pos += 12 + n
    return "cut"


def _boxes(f, size, need):
    pos, seen = 0, False
    while pos + 8 <= size:
        f.seek(pos)
        head = f.read(16)
        n, kind = struct.unpack(">I4s", head[:8])
        if n == 1 and len(head) == 16:
            n = struct.unpack(">Q", head[8:])[0]
        elif n == 0 and any(kind):
            n = size - pos
        if n < 8:
            break
        if pos + n > size:
            return "cut" if kind in (b"mdat", need) or not seen else None
        seen = seen or kind == need
        pos += n
    return None if seen else "cut"


def broken(f, size, name):
    """Co je na souboru videt spatneho: empty, zeros, cut; None = nic, nebo se to u tohoto typu nepozna."""
    if not size:
        return "empty"
    f.seek(0)
    head = f.read(4096)
    if not any(head):
        return "zeros"
    ext = name.rsplit(".", 1)[-1].lower()
    if ext in JPEG and head[:2] == b"\xff\xd8":
        return _jpeg(f, size)
    if head[:8] == b"\x89PNG\r\n\x1a\n":
        return _png(f, size)
    if ext in BOXES and head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"):
        return _boxes(f, size, b"meta" if ext in ("heic", "heif") else b"moov")
    return None


def shot_in(f, size, name):
    """Cas porizeni zapsany v souboru jako cislo, nebo None."""
    try:
        f.seek(0)
        if is_video(name):
            return pc_backup._video_date(f, size) if name.rsplit(".", 1)[-1].lower() in BOXES else None
        m = re.match(r"(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d):(\d\d)", pc_backup._exif_date(f.read(512 * 1024)) or "")
        return calendar.timegm(tuple(map(int, m.groups())) + (0, 0, 0)) if m and m.group(1) != "0000" else None
    except (ValueError, OverflowError, struct.error, IndexError):
        return None


# ======================= kde kopie lezi =======================
class Folder:
    """Slozka nebo disk videt z pocitace. Cesty ven jsou relativni s lomitkem, jen pro cteni."""

    def __init__(self, path):
        self.path = path

    def online(self):
        return os.path.isdir(self.path)

    def scan(self, wanted, blind):
        """Vyda (cesta, velikost, mtime_ns, jen_v_cloudu). wanted = nazvy, ktere zajimaji i s neznamou priponou;
        do blind prijdou podslozky, kam se nedalo podivat."""
        stack = [""]
        while stack:
            rel = stack.pop()
            try:
                with os.scandir(os.path.join(self.path, rel) if rel else self.path) as it:
                    entries = sorted(it, key=lambda e: e.name.lower())
            except OSError as e:
                if not rel or not self.online():
                    raise Gone(str(e)) from e
                blind.append(rel)
                continue
            dirs = []
            for e in entries:
                sub = rel + "/" + e.name if rel else e.name
                try:
                    if e.name.startswith("."):
                        continue
                    if e.is_dir(follow_symlinks=False):
                        if e.name.lower() not in SKIP_DIRS:
                            dirs.append(sub)
                        continue
                    if not e.is_file(follow_symlinks=False) or e.name.rsplit(".", 1)[-1].lower() not in MIME and plain(e.name) not in wanted:
                        continue
                    st = e.stat(follow_symlinks=False)
                except OSError:
                    if not self.online():
                        raise Gone("") from None
                    blind.append(sub)
                    continue
                yield sub, st.st_size, st.st_mtime_ns, bool(getattr(st, "st_file_attributes", 0) & CLOUD_ONLY)
            stack.extend(reversed(dirs))

    def open(self, rel):
        return open(os.path.join(self.path, *rel.split("/")), "rb")


def plain(name):
    """Nazev k porovnani: bez rozdilu velikosti pismen a zpusobu, jakym system uklada hacky a carky."""
    return unicodedata.normalize("NFC", name or "").lower()


def on_device(path, config):
    """Lezi slozka na samotnem Monumentu? I kdyz je ve Windows pripojena jako disk."""
    share = (config.get("share") or {}).get("path") or ""
    hosts = {str(config.get("host") or "").lower(), re.split(r"[\\/]+", share.strip("\\/"))[0].lower() if share else ""} - {""}
    for p in (path, os.path.realpath(path)):
        m = re.match(r"(?:\\\\\?\\UNC\\|\\\\|//)([^\\/?]+)", p, re.I)
        if not m:
            continue
        host = m.group(1).lower()
        if host in hosts or host.split(".")[0] == "monument":
            return True
        try:
            if socket.gethostbyname(host) in hosts:
                return True
        except OSError:
            pass
    return False


# ======================= porovnani =======================
class Known:
    """Co Studio vi o polozkach navic ke katalogu: skutecny otisk obsahu videi a otisky drivejsich verzi."""

    def __init__(self, sums=None, before=None):
        self.sums = sums or {}          # id -> SHA-1 obsahu videa
        self.before = before or {}      # otisk souboru, ktery Studio nahradilo novym -> ids polozek, ktere ho nahradily


def old_name(name):
    """Zmensene video ma k nazvu pridanou priponu; original se jmenoval bez ni."""
    stem, dot, _ = name.rpartition(".")
    return stem[:-len(SMALLER)] if dot and stem.endswith(SMALLER) else None


def judge(rows, files, known, shot, named_date, scanned):
    """{id: (stav, duvod, cesta v kopii)} pro polozky katalogu; files = {cesta: zaznam}. Na disk se nediva."""
    by_hash, by_name, by_stem, by_size = {}, {}, {}, {}
    for rel, f in files.items():
        name = plain(rel.rsplit("/", 1)[-1])
        if f.get("h"):
            by_hash.setdefault(f["h"], rel)
        by_name.setdefault(name, []).append(rel)
        if is_video(name):
            by_size.setdefault(f["s"], []).append(rel)
            by_stem.setdefault(name.rpartition(".")[0], []).append(rel)
    mine = {(r.get("checksum") or "").lower() for r in rows} | set(known.sums.values())
    names, sizes = {}, {}
    for r in rows:
        n = plain(r.get("filename"))
        names[n] = names.get(n, 0) + 1
        if r.get("type") == 2:
            sizes[r.get("filesize")] = sizes.get(r.get("filesize"), 0) + 1
    rank = {s: i for i, s in enumerate(STATES)}
    out = {}
    for r in rows:
        name, size, video = plain(r.get("filename")), r.get("filesize"), r.get("type") == 2
        value = (r.get("checksum") or "").lower()
        # otisk videa muze byt jen z nazvu a velikosti, pak o obsahu nic nerika
        loose = video and value == name_key(r.get("filename") or "", size or 0) and r["id"] not in known.sums
        value = known.sums.get(r["id"], value)
        if value in by_hash:
            out[r["id"]] = (SAME, None, by_hash[value])
            continue
        best = (MISSING, "new" if scanned and (r.get("stored_at") or 0) > scanned else None, None)

        def offer(state, why, rel):
            nonlocal best
            if rank[state] < rank[best[0]]:
                best = (state, why, rel)
        when = shot(r)
        cands = [(rel, False) for rel in by_name.get(name, ())]
        stem = old_name(name) if video else None
        if stem:
            cands += [(rel, True) for rel in by_stem.get(stem, ())]
        for rel, original in cands:
            f = files[rel]
            if f.get("h") in mine:          # patri jine polozce
                continue
            if f["s"] == size:
                if f.get("err"):
                    offer(UNREAD, None, rel)
                elif f.get("was") or f.get("bad"):
                    offer(DAMAGED, f.get("bad") or "changed", rel)
                elif f.get("cloud"):
                    offer(NAMED, "cloud", rel)
                elif not f.get("h"):
                    offer(PENDING, None, rel)
                elif loose:
                    offer(NAMED, None, rel)
                else:
                    offer(VERSION, "before" if r["id"] in known.before.get(f["h"], ()) else "same_size", rel)
                continue
            if r["id"] in known.before.get(f.get("h"), ()) or original:
                offer(VERSION, "before", rel)
                continue
            if f.get("err"):
                offer(UNREAD if names[name] == 1 else MISSING, None, rel)
                continue
            if not f.get("look") and not f.get("cloud"):
                offer(PENDING, None, rel)
                continue
            at = f.get("t")
            related = at is not None and when is not None and abs(at - when) < DAY or named_date(name) is not None
            if f.get("bad"):        # z poskozeneho souboru se datum nemusi dat precist
                if related or at is None and names[name] == 1:
                    offer(DAMAGED, f["bad"], rel)
            elif related:
                offer(VERSION, "smaller" if f["s"] < (size or 0) else "larger", rel)
            if best[0] == MISSING:
                best = (MISSING, "other", rel)
        if best[0] == MISSING and loose and (size or 0) >= RENAMED and sizes[size] == 1:
            same = [x for x in by_size.get(size, ()) if files[x].get("h") not in mine]
            if len(same) == 1:
                f = files[same[0]]
                offer(UNREAD if f.get("err") else DAMAGED if f.get("bad") or f.get("was") else NAMED if f.get("h") or f.get("cloud") else PENDING,
                      f.get("bad") or ("changed" if f.get("was") else "cloud" if f.get("cloud") else "renamed"), same[0])
        out[r["id"]] = best
    return out


# ======================= prace na pozadi =======================
class Copy:
    def __init__(self, folder, d):
        self.id, self.path = d["id"], d["path"]
        self.file = os.path.join(folder, "{}.json".format(self.id))
        self.source = Folder(self.path)
        self.want, self.again = bool(d.get("want")), d.get("again") or 0     # again = precist znovu vsechno, co se cetlo pred timto casem
        self.now = False        # cist hned, i kdyz je den a zapnuty nocni rezim
        self.files, self.blind, self.scanned, self.finished = {}, [], 0, 0
        self.error = self.phase = self.waiting = None
        self.job = {"done": 0, "total": 0, "bytes": 0, "all_bytes": 0}
        self.changes, self.saved, self.view = 0, time.time(), (None, 0, {})
        try:
            with open(self.file, encoding="utf-8") as f:
                kept = json.load(f)
            self.files, self.blind, self.scanned, self.finished = (kept[k] for k in ("files", "blind", "scanned", "finished"))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:     # jen mezivysledek, precte se znovu
            print("Could not load a backup check:", e)

    def brief(self):
        return {"id": self.id, "path": self.path, "want": self.want, "again": self.again}


class Checker:
    def __init__(self, app, folder):
        self.app, self.folder = app, folder
        self.lock, self.wake, self.thread = threading.RLock(), threading.Event(), None
        self.file = os.path.join(folder, "list.json")
        self.copies, self.moved = [], {}        # moved: id -> [id noveho souboru, otisk puvodniho]; z katalogu i ze seznamu oprav original casem zmizi
        try:
            with open(self.file, encoding="utf-8") as f:
                d = json.load(f)
            self.copies, self.moved = [Copy(folder, c) for c in d["copies"]], d.get("moved") or {}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("Could not load the list of copies:", e)

    def save(self):
        with self.lock:
            os.makedirs(self.folder, exist_ok=True)
            safe_file.write(self.file, json.dumps({"copies": [c.brief() for c in self.copies], "moved": self.moved}, ensure_ascii=False))

    def save_files(self, c):
        with self.lock:
            if c in self.copies:
                os.makedirs(self.folder, exist_ok=True)
                safe_file.write(c.file, json.dumps({"files": c.files, "blind": c.blind, "scanned": c.scanned, "finished": c.finished},
                                                   ensure_ascii=False, separators=(",", ":")))
            c.saved = time.time()

    def get(self, cid):
        c = next((c for c in self.copies if c.id == cid), None)
        if c is None:
            raise CheckError("Tahle kopie už v seznamu není")
        return c

    # ---- katalog ----
    def rows(self):
        """Vlastni polozky, nebo None, dokud se katalog stahuje."""
        app = self.app
        with app.LOCK:
            return None if app.CAT is None or app.NEEDS_FULL else app.own_items(app.CAT)

    def replaced(self):
        """{otisk puvodniho souboru: ids fotek, ktere ho nahradily} podle Oprav do souboru, i kdyz je jich po sobe vic."""
        fixer = self.app.file_fix.fixer(self.app)
        with fixer.lock:
            now = {str(j["id"]): [j["new_id"], j["was"][0]] for j in fixer.jobs.values() if j.get("new_id") and j.get("was")}
        with self.lock:
            if self.copies and any(self.moved.get(k) != v for k, v in now.items()):
                self.moved.update(now)
                self.save()
            moved, out = dict(self.moved, **now), {}
        for new, value in moved.values():
            ids = out.setdefault((value or "").lower(), set())
            while new not in ids:
                ids.add(new)
                new = moved.get(str(new), [new])[0]
        return out

    def known(self, rows):
        """Otisky obsahu videi, ktere Studio uz nekdy precetlo nebo samo nahralo, a otisky originalu pred zmensenim."""
        app, sums = self.app, {}
        backup, compress, fresh = app.get_backup(), app.get_compress(), app.get_fresh()
        size = {r["id"]: r for r in rows if r.get("type") == 2}
        with backup.lock:
            sums.update((int(i), s) for i, s in backup.remote.items() if int(i) in size)
        before = self.replaced()
        links = dict(compress.originals(lambda i: size.get(i)))
        links.update(fresh.all())
        for value, link in links.items():
            row = size.get(link["id"])
            if row and row.get("filesize") == link["size"]:
                before.setdefault(value, set()).add(row["id"])
                if link.get("sha1"):
                    sums[row["id"]] = link["sha1"]
        return Known(sums, before)

    def result(self, c, fresh=False):
        """Vysledek porovnani s dnesnim katalogem; co do Monumentu pribylo po kontrole, v kopii chybi."""
        with self.lock:
            key = (self.app.REV, c.changes)
            if c.view[0] == key or c.phase and not fresh and c.view[0] and time.time() - c.view[1] < RECOUNT:
                return c.view[2]
            files = dict(c.files)
        rows = self.rows()
        if rows is None or not c.scanned:
            return {}
        out = judge(rows, files, self.known(rows), self.app.shot_time, self.app.date_from_name, c.scanned)
        with self.lock:
            c.view = (key, time.time(), out)
        return out

    # ---- pokyny ----
    def add(self, path):
        path = os.path.normpath(str(path or "").strip())
        if not os.path.isabs(path) or not os.path.isdir(path):
            raise CheckError("Taková složka na tomto počítači není")
        if on_device(path, self.app.CONFIG):
            raise CheckError("Tahle složka je přímo na Monumentu, není to další kopie")
        with self.lock:
            if any(os.path.normcase(c.path) == os.path.normcase(path) for c in self.copies):
                raise CheckError("Tahle složka už v seznamu je")
            n = 1 + max([c.id for c in self.copies], default=0)
            c = Copy(self.folder, {"id": n, "path": path})
            c.files, c.blind, c.scanned, c.finished = {}, [], 0, 0      # soubor mohl zbyt po odebrane kopii
            self.copies.append(c)
        self.begin(c)

    def begin(self, c, again=False):
        with self.lock:
            if not c.want:
                c.now, c.error = False, None
            c.want = True
            if again:
                c.again = time.time()
            self.save()
        self.start()

    def read_now(self, c):
        c.now = True
        self.wake.set()

    def stop(self, c):
        with self.lock:
            c.want = c.now = False
            self.save()
        self.wake.set()

    def remove(self, c):
        with self.lock:
            c.want = False
            self.copies.remove(c)
            self.save()
            try:
                os.remove(c.file)
            except OSError:
                pass
        self.wake.set()

    def start(self):
        """Spusti praci, kdyz na nejakou kopii ceka."""
        with self.lock:
            if any(c.want for c in self.copies) and not (self.thread and self.thread.is_alive()):
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
        self.wake.set()

    def wants(self):
        return any(c.want for c in self.copies)

    # ---- prace ----
    def _loop(self):
        quiet_thread()
        rest = {}           # kopie, ktera neni dostupna -> kdy ji zkusit znovu
        while True:
            with self.lock:
                todo = [c for c in self.copies if c.want]
                if not todo:
                    self.thread = None
                    return
            c = next((c for c in todo if rest.get(c.id, 0) <= time.monotonic()), None)
            if c is None or updates.held() or self.rows() is None:
                self.pause(TICK)
                continue
            try:
                self.check(c)
            except InterruptedError:
                pass
            except Gone:
                c.waiting, rest[c.id] = "offline", time.monotonic() + RETRY
            except Exception as e:
                studio_log.note("check", "Backup check failed: {!r}".format(e), "check")
                with self.lock:
                    c.want, c.error = False, str(e) if isinstance(e, CheckError) else "Kontrola se nepovedla, podrobnosti jsou v záznamu chyb"
            finally:
                c.phase = None
                try:
                    self.save_files(c)
                    self.save()
                except OSError as e:
                    c.error = "Výsledek kontroly se nepodařilo uložit"
                    studio_log.note("check", "Could not save: {!r}".format(e), "save")

    def pause(self, seconds):
        self.wake.wait(seconds)
        self.wake.clear()

    def halt(self, c):
        """Ma se prestat cist? Pred restartem Studia ano, navaze se po nem."""
        if not c.want or updates.held():
            raise InterruptedError

    def turn(self, c):
        """Pocka, az se smi cist; s nocnim rezimem to byva az v noci."""
        while True:
            self.halt(c)
            if c.now or night.free():
                c.waiting = None
                return
            if c.waiting != "night":
                c.waiting = "night"
                self.save_files(c)
            self.pause(TICK)

    def check(self, c):
        c.phase, c.waiting, c.error = "scan", None, None
        c.job = {"done": 0, "total": 0, "bytes": 0, "all_bytes": 0}
        rows = self.rows()
        if not c.source.online():
            raise Gone()
        found, blind, began = {}, [], time.time()
        for rel, size, mtime, cloud in c.source.scan({plain(r.get("filename")) for r in rows}, blind):
            self.halt(c)
            old = c.files.get(rel)
            if not old or (old["s"], old["m"], bool(old.get("cloud"))) != (size, mtime, cloud):
                old = dict({"s": size, "m": mtime}, **({"cloud": 1} if cloud else {}))
            elif old.get("bad"):        # mohl byt mezitim opraveny i se stejnym datem, posoudi se znovu
                old = {k: old[k] for k in ("s", "m", "was") if k in old}
            found[rel] = old
            c.job["done"] = len(found)
        if not found and c.files:
            raise CheckError("Ve složce teď nejsou žádné fotky, i když minule byly. Je připojený správný disk? Minulý výsledek zůstal.")
        with self.lock:
            c.files, c.blind, c.scanned = found, blind[:100], began
            c.changes += 1
        self.save_files(c)
        self.read(c, rows)
        self.look(c)
        with self.lock:
            c.want = c.now = False
            c.again, c.finished = 0, time.time()
            c.changes += 1

    def read(self, c, rows):
        """Precte soubory, ktere muzou byt tim, co je v Monumentu: podle velikosti. Nejdriv fotky, jsou hned a je jich nejvic."""
        ids = {i for v in self.replaced().values() for i in v}
        names = {plain(r.get("filename")) for r in rows if r["id"] in ids}      # original pred opravou ma jinou velikost
        sizes = {r.get("filesize") for r in rows}
        todo = [rel for rel, f in c.files.items() if f["s"] and not f.get("cloud") and (not f.get("h") or f.get("was") or f.get("at", 0) < c.again) and
                (f["s"] in sizes or plain(rel.rsplit("/", 1)[-1]) in names)]
        todo.sort(key=lambda rel: (is_video(rel), rel))
        c.phase = "read"
        c.job = {"done": 0, "total": len(todo), "bytes": 0, "all_bytes": sum(c.files[x]["s"] for x in todo)}
        for rel in todo:
            self.turn(c)
            base = c.job["bytes"]
            self.read_one(c, rel, lambda n: c.job.update(bytes=base + n))
            c.job.update(done=c.job["done"] + 1, bytes=base + c.files[rel]["s"])
            if time.time() - c.saved > SAVE_EVERY:
                self.save_files(c)

    def read_one(self, c, rel, progress):
        f = dict(c.files[rel])
        try:
            with c.source.open(rel) as src:
                h, n = hashlib.sha1(), 0
                while True:
                    self.halt(c)
                    part = src.read(PART)
                    if not part:
                        break
                    h.update(part)
                    n += len(part)
                    progress(n)
                st = os.fstat(src.fileno())
                if (n, st.st_mtime_ns) != (f["s"], f["m"]):     # nekdo do nej prave pise, pocka na priste
                    return
                value = h.hexdigest()
                if f.get("was") == value:       # je zase v poradku
                    del f["was"]
                elif f.get("h") and f["h"] != value:
                    f.setdefault("was", f["h"])
                f.update(h=value, at=time.time())
                f.pop("err", None)
                if is_video(rel) and not f.get("look"):
                    self.inspect(f, src, rel)
        except InterruptedError:
            raise
        except OSError as e:
            if not c.source.online():
                raise Gone(str(e)) from e
            f["err"] = 1
            f.pop("h", None)
        with self.lock:
            c.files[rel] = f
            c.changes += 1

    def inspect(self, f, src, rel):
        bad = broken(src, f["s"], rel)
        if bad:
            f["bad"] = bad
        at = shot_in(src, f["s"], rel)
        if at is not None:
            f["t"] = at
        f["look"] = 1

    def look(self, c):
        """U polozek, ktere v kopii nejsou beze zmeny, se podiva na soubory stejneho nazvu: jsou cele a ze stejneho dne?"""
        rows = self.rows() or []
        out = self.result(c, True)
        names = {plain(r.get("filename")) for r in rows if out.get(r["id"], (SAME,))[0] not in (SAME, NAMED)}
        taken = {rel for state, _, rel in out.values() if state == SAME}
        todo = sorted(rel for rel, f in c.files.items() if rel not in taken and not f.get("look") and not f.get("cloud") and not f.get("err") and
                      plain(rel.rsplit("/", 1)[-1]) in names)
        c.phase, c.job = "look", {"done": 0, "total": len(todo), "bytes": 0, "all_bytes": 0}
        for rel in todo:
            self.turn(c)
            f = dict(c.files[rel])
            try:
                if f["s"]:
                    with c.source.open(rel) as src:
                        self.inspect(f, src, rel)
                else:
                    f.update(bad="empty", look=1)
            except OSError as e:
                if not c.source.online():
                    raise Gone(str(e)) from e
                f["err"] = 1
            with self.lock:
                c.files[rel] = f
                c.changes += 1
            c.job["done"] += 1

    # ---- stranka ----
    def status(self):
        rows, out = self.rows(), []
        for c in list(self.copies):
            n, why = {}, {}
            for state, reason, _ in self.result(c).values():
                n[state] = n.get(state, 0) + 1
                if reason:
                    why[reason] = why.get(reason, 0) + 1
            out.append({"id": c.id, "path": c.path, "want": c.want, "phase": c.phase, "waiting": c.waiting if c.want else None, "job": dict(c.job),
                        "n": n, "why": why, "files": len(c.files), "blind": c.blind, "scanned": c.scanned, "finished": c.finished,
                        "error": c.error, "again": bool(c.again and c.want)})
        hint = night.hint("check")
        return {"ready": rows is not None, "mine": len(rows or ()), "copies": out, "night": hint and hint["from"]}

    def listing(self, c, state, month=None):
        """Polozky v jednom stavu: pocty po mesicich, nebo jeden mesic."""
        out, rows = self.result(c), {r["id"]: r for r in self.rows() or ()}
        hit = []
        for i, (s, why, rel) in out.items():
            if s == state and i in rows:
                at = self.app.shot_time(rows[i])
                hit.append((time.strftime("%Y-%m", time.gmtime(at)) if at is not None and at > -2e9 else "none", at or 0, i, why, rel))
        if month is None:
            n = {}
            for h in hit:
                n[h[0]] = n.get(h[0], 0) + 1
            return {"months": sorted(n.items(), reverse=True)}
        hit = sorted((h for h in hit if h[0] == month), key=lambda h: (h[1], h[2]))
        return {"items": [{"id": i, "name": rows[i].get("filename"), "why": why, "path": rel, "size": rows[i].get("filesize"),
                           "copy": c.files.get(rel, {}).get("s")} for _, _, i, why, rel in hit]}

    def read_since(self, start):
        """Pro nocni souhrn: kolik souboru se od te doby precetlo a kolik jeste zbyva."""
        with self.lock:
            return {"done": sum(f.get("at", 0) >= start for c in self.copies for f in c.files.values()),
                    "left": sum(c.job["total"] - c.job["done"] for c in self.copies if c.want and c.phase == "read")}


def quiet_thread():
    """Cteni ustupuje vsemu ostatnimu, co pocitac dela (jen Windows, plati pro tohle vlakno)."""
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.SetThreadPriority(ctypes.c_void_p(k.GetCurrentThread()), 0x10000)     # THREAD_MODE_BACKGROUND_BEGIN


CHECKER = None


def checker(app):
    global CHECKER
    folder = os.path.join(app.CACHE_DIR, "copies")
    with app.LOCK:
        if CHECKER is None or CHECKER.folder != folder:
            CHECKER = Checker(app, folder)
        return CHECKER


# ======================= HTTP =======================
def get(app, path, q):
    if path == "/backup_check.js":
        from backup_check_page import JS
        return "text/javascript; charset=utf-8", JS
    if path == "/api/backup_check":
        return "application/json", checker(app).status()
    if path == "/api/backup_check_list":
        k = checker(app)
        return "application/json", k.listing(k.get(int(q["id"])), q.get("state"), q.get("month"))
    return None


def post(app, path, p):
    if path != "/api/backup_check":
        return None
    k, do = checker(app), p.get("do")
    if do == "add":
        k.add(p.get("path"))
    elif do in ("start", "again", "now", "stop", "remove"):
        c = k.get(p.get("id"))
        if do in ("start", "again"):
            k.begin(c, do == "again")
        else:
            {"now": k.read_now, "stop": k.stop, "remove": k.remove}[do](c)
    else:
        raise CheckError("Neznámá akce")
    return k.status()
