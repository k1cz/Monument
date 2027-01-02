# -*- coding: utf-8 -*-
"""
Velka videa z telefonu, a kdyz se to v appce zapne, vsechny fotky a videa. Velke video Monument z telefonu nevezme (vcelku odmitne, po castech
vetsinou zahodi), a tak je appka po castech posle sem a Studio je ulozi do slozky QuickImport na sitovem disku (quick_import.py).

Video zustava v cache/phone jen do ulozeni. Dokud neni cele a nesouhlasi jeho SHA-1 s telefonem, na Monument se nic neposle.
Hotovo znamena, ze je v katalogu; jestli je opravdu cele, si telefon jeste overi sam.

Appka, ktera v nabidce posle small, rozumi tomu, ze se video muze ulozit rovnou zmensene (fresh_video.py). U hotoveho pak dostane
{"id", "new", "small": {"size", "sha1"}} a porovnava s tim; starsi appka by takove video mela za chybejici, proto jde jeji original.
"""
import hashlib, os, re, shutil, threading, time

import studio_log
import updates
import pc_backup
from pc_backup import IMAGES, VIDEOS, BackupError
from quick_import import NotFiled

MOST_PART = 8 << 20
MOST_SIZE = 64 << 30
RESERVE = 1 << 30           # tolik mista ma na disku pocitace zbyt
KEEP = 3 * 86400            # nedoposlane video se smaze po trech dnech
WAIT = 5                    # sekundy mezi dotazy, jestli uz smi zacit
SUM = re.compile(r"[0-9a-f]{40}")
BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]|^\.|[. ]$|^(con|prn|aux|nul|com\d|lpt\d)\.', re.I)


class Videos:
    """Odpoved je {"from": kolik uz tu je}, {"sent": kolik je zkopirovano, pri zmensovani jeste "making": 0-1}, {"id", "new"} nebo {"failed": slovo pro appku}."""

    def __init__(self, app, folder):
        self.app, self.folder, self.lock, self.jobs = app, folder, threading.Lock(), {}

    def direct(self, kind, size):
        """Pujde primo do Monumentu? Cestu urcuje Nastaveni Studia, jen vetsi videa vede vzdy pres sitovou slozku."""
        return not pc_backup.ALL() and (kind in IMAGES or size < pc_backup.WHOLE)

    def offer(self, name, size, sha1, small=None, taken=0):
        """Telefon nabizi video; stejnym dotazem se pak pta, jak je na tom. small = uzivatel, kteremu se smi ulozit zmensene."""
        kind = name.rpartition(".")[2].lower()
        if BAD_NAME.search(name) or len(name) > 200 or kind not in VIDEOS and kind not in IMAGES:
            return {"failed": "name", "photos": True}       # starsi Studio fotky nebralo, podle photos to appka pozna
        if kind in IMAGES:
            small = None
        key = hashlib.sha256("{}|{}|{}".format(sha1, size, name).encode("utf-8", "replace")).hexdigest()[:32]
        with self.lock:
            job = self.jobs.get(key)
            if job and "failed" in job:         # rekne se to jednou, dalsi nabidka to zkusi znovu
                del self.jobs[key]
                return {"failed": job["failed"]}
            if job:
                return self._tell(key, job)
        link = self.small(sha1, size, small) if small is not None else None
        if link:
            return {"id": link["id"], "new": False, "small": {k: link[k] for k in ("size", "sha1")}}
        if not self.direct(kind, size):
            try:
                self.app.SHARE.import_dir()         # nez telefon posle stovky megabajtu
            except OSError as e:
                studio_log.note("phone", "file from the phone not taken, network folder: {}".format(e))
                return {"failed": "share"}
        with self.lock:
            if key not in self.jobs:
                self._tidy()
                path = os.path.join(self.folder, key, name)
                have = os.path.getsize(path) if os.path.exists(path) else 0
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if shutil.disk_usage(self.folder).free < size - have + RESERVE:
                    return {"failed": "space"}
                self.jobs[key] = {"path": path, "size": size, "sha1": sha1, "have": have, "shrink": small is not None, "taken": taken}
                self._go_on(key)
            return self._tell(key, self.jobs[key])

    def part(self, key, start, raw):
        with self.lock:
            job = self.jobs.get(key)
            if not job:
                return {"failed": "gone"}       # Studio mezitim zacalo znovu, telefon video nabidne jeste jednou
            if "sent" not in job and start == job["have"] and 0 < len(raw) <= job["size"] - start:
                try:
                    with open(job["path"], "ab") as f:
                        f.write(raw)
                except OSError:
                    del self.jobs[key]          # kolik se zapsalo, se zjisti z disku pri dalsi nabidce
                    return {"failed": "space"}
                job["have"] += len(raw)
                self._go_on(key)
            return self._tell(key, job)

    def small(self, sha1, size, user):
        """{id, size, sha1, checksum z katalogu} zmensene verze, ktera je v knihovne tohoto uzivatele, nebo None."""
        return self.swapped(self.app.get_fresh().known(sha1, self._row), size, user)

    def swapped(self, link, size, user):
        """Totez pro zaznam, ktery uz se nasel."""
        if not link or link["was"] != size or self._row(link["id"]).get("user_id") != user:
            return None
        return dict({k: link[k] for k in ("id", "size", "sha1")}, checksum=self._row(link["id"]).get("checksum"))

    def _row(self, cid):
        with self.app.LOCK:
            return self.app.CAT.tables["content"].get(cid) or {}

    def _tell(self, key, job):
        out = {k: job[k] for k in ("id", "new", "small", "failed") if k in job}
        return out or ({k: job[k] for k in ("sent", "making") if k in job} if "sent" in job else {"key": key, "from": job["have"]})

    def _go_on(self, key):
        job = self.jobs[key]
        if job["have"] >= job["size"]:
            job["sent"] = 0
            threading.Thread(target=self._save, args=(job,), daemon=True).start()

    def _tidy(self):
        """Co telefon nedoposlal nebo zbylo po padu."""
        for key in os.listdir(self.folder) if os.path.isdir(self.folder) else ():
            path = os.path.join(self.folder, key)
            try:
                newest = max([os.path.getmtime(path)] + [os.path.getmtime(os.path.join(path, n)) for n in os.listdir(path)])
            except OSError:
                continue
            if time.time() - newest > KEEP and "sent" not in self.jobs.get(key, {}):
                self.jobs.pop(key, None)
                shutil.rmtree(path, ignore_errors=True)

    def _save(self, job):
        try:
            result = self._copy(job)
        except NotFiled:
            result = {"failed": "refused"}
        except Exception as e:
            studio_log.note("phone", "file from the phone: {} {}".format(type(e).__name__, e if isinstance(e, BackupError) else ""))
            result = {"failed": "copy"}
        if result.get("failed") not in ("copy", "share"):       # ty se zkusi znovu, telefon uz nic neposila
            shutil.rmtree(os.path.dirname(job["path"]), ignore_errors=True)
        studio_log.note("phone", "file from the phone, {} of {} B: {}".format(job["path"].rpartition(".")[2].lower()[:5], job["size"], result.get("failed") or "saved"))
        with self.lock:
            job.update(result)

    def _copy(self, job):
        digest = hashlib.sha1()
        with open(job["path"], "rb") as f:
            for piece in iter(lambda: f.read(1 << 20), b""):
                digest.update(piece)
        if os.path.getsize(job["path"]) != job["size"] or digest.hexdigest() != job["sha1"]:
            return {"failed": "damaged"}
        small = self._shrink(job) if job["shrink"] else None
        try:
            path, size = (small.path, small.size) if small else (job["path"], job["size"])
            while True:
                if self.app.may_start(True):
                    try:
                        with updates.working():
                            got = self._send(path, size, job, None if small else job["sha1"])
                            if not got:
                                return {"failed": "share"}
                            out = {"id": got[0], "new": got[1]}
                            if small:
                                self.app.get_fresh().link(job["sha1"], job["size"], got[0], small)
                                out["small"] = {"size": small.size, "sha1": small.sha1}
                        return out
                    except updates.Held:
                        pass
                time.sleep(WAIT)
        finally:
            if small:
                small.drop()

    def _send(self, path, size, job, sha1):
        def progress(sent):
            job.update(sent=sent)
        if self.direct(path.rpartition(".")[2].lower(), size):
            try:
                return pc_backup.upload(path, size, job["taken"], self.app.backup_send, progress, whole=True)
            except pc_backup.Refused as e:
                raise NotFiled(str(e)) from e
        return self.app.QUICK.send(path, size, progress, sha1=sha1)

    def _shrink(self, job):
        """Prevod jde pred restartem Studia prerusit; telefon pak video nabidne znovu a zacne se od zacatku."""
        try:
            while True:
                try:
                    with updates.working():
                        return self.app.get_fresh().shrink(job["path"], job["sha1"], updates.held, lambda part: job.update(making=part))
                except (updates.Held, InterruptedError):
                    time.sleep(WAIT)
        finally:
            job.pop("making", None)


_videos, _lock = None, threading.Lock()


def videos(app):
    global _videos
    with _lock:
        if _videos is None:
            _videos = Videos(app, os.path.join(app.CACHE_DIR, "phone"))
        return _videos


def size_ok(size):
    return type(size) is int and 0 < size <= MOST_SIZE


def sum_ok(text):
    return isinstance(text, str) and SUM.fullmatch(text) is not None
