# -*- coding: utf-8 -*-
"""
Velka videa z telefonu. Monument je z telefonu nevezme (vcelku odmitne, po castech vetsinou zahodi), a tak je appka po castech posle
sem a Studio je ulozi do slozky QuickImport na sitovem disku (quick_import.py).

Video zustava v cache/phone jen do ulozeni. Dokud neni cele a nesouhlasi jeho SHA-1 s telefonem, na Monument se nic neposle.
Hotovo znamena, ze je v katalogu; jestli je opravdu cele, si telefon jeste overi sam.
"""
import hashlib, os, re, shutil, threading, time

import studio_log
import updates
from pc_backup import VIDEOS, BackupError
from quick_import import NotFiled

MOST_PART = 8 << 20
MOST_SIZE = 64 << 30
RESERVE = 1 << 30           # tolik mista ma na disku pocitace zbyt
KEEP = 3 * 86400            # nedoposlane video se smaze po trech dnech
WAIT = 5                    # sekundy mezi dotazy, jestli uz smi zacit
SUM = re.compile(r"[0-9a-f]{40}")
BAD_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f\x7f-\x9f]|^\.|[. ]$|^(con|prn|aux|nul|com\d|lpt\d)\.', re.I)


class Videos:
    """Odpoved je {"from": kolik uz tu je}, {"sent": kolik je zkopirovano}, {"id", "new"} nebo {"failed": slovo pro appku}."""

    def __init__(self, app, folder):
        self.app, self.folder, self.lock, self.jobs = app, folder, threading.Lock(), {}

    def offer(self, name, size, sha1):
        """Telefon nabizi video; stejnym dotazem se pak pta, jak je na tom."""
        if BAD_NAME.search(name) or len(name) > 200 or name.rpartition(".")[2].lower() not in VIDEOS:
            return {"failed": "name"}
        key = hashlib.sha256("{}|{}|{}".format(sha1, size, name).encode("utf-8", "replace")).hexdigest()[:32]
        with self.lock:
            job = self.jobs.get(key)
            if job and "failed" in job:         # rekne se to jednou, dalsi nabidka to zkusi znovu
                del self.jobs[key]
                return {"failed": job["failed"]}
            if job:
                return self._tell(key, job)
        try:
            self.app.SHARE.import_dir()         # nez telefon posle stovky megabajtu
        except OSError as e:
            studio_log.note("phone", "large video not taken, network folder: {}".format(e))
            return {"failed": "share"}
        with self.lock:
            if key not in self.jobs:
                self._tidy()
                path = os.path.join(self.folder, key, name)
                have = os.path.getsize(path) if os.path.exists(path) else 0
                os.makedirs(os.path.dirname(path), exist_ok=True)
                if shutil.disk_usage(self.folder).free < size - have + RESERVE:
                    return {"failed": "space"}
                self.jobs[key] = {"path": path, "size": size, "sha1": sha1, "have": have}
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

    def _tell(self, key, job):
        out = {k: job[k] for k in ("id", "new", "failed") if k in job}
        return out or ({"sent": job["sent"]} if "sent" in job else {"key": key, "from": job["have"]})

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
            studio_log.note("phone", "large video: {} {}".format(type(e).__name__, e if isinstance(e, BackupError) else ""))
            result = {"failed": "copy"}
        if result.get("failed") not in ("copy", "share"):       # ty se zkusi znovu, telefon uz nic neposila
            shutil.rmtree(os.path.dirname(job["path"]), ignore_errors=True)
        studio_log.note("phone", "large video of {} B: {}".format(job["size"], result.get("failed") or "saved"))
        with self.lock:
            job.update(result)

    def _copy(self, job):
        digest = hashlib.sha1()
        with open(job["path"], "rb") as f:
            for piece in iter(lambda: f.read(1 << 20), b""):
                digest.update(piece)
        if os.path.getsize(job["path"]) != job["size"] or digest.hexdigest() != job["sha1"]:
            return {"failed": "damaged"}
        while True:
            if self.app.may_start(True):
                try:
                    with updates.working():
                        got = self.app.QUICK.send(job["path"], job["size"], lambda sent: job.update(sent=sent))
                    return {"id": got[0], "new": got[1]} if got else {"failed": "share"}
                except updates.Held:
                    pass
            time.sleep(WAIT)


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
