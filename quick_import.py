# -*- coding: utf-8 -*-
"""
Nahrani souboru pres slozku QuickImport na sitovem disku Monumentu: velkych videi, a kdyz si to tak telefon zvoli, vsech fotek a videi.

Video nad 50 MB zarizeni vcelku nevezme a poslane po castech ho vetsinou po minute zahodi. Ze slozky QuickImport si ho
zaradi samo. Overeno 26. 12. 2026 na umelych videich do 311 MB:
- zarazuje, jakmile se soubor zavre, a hned ho ze slozky odebere; i soubor, ktery se nestihl dokopirovat,
- soubor s nazvem a velikosti jako uz ulozene video beze slova zahodi,
- docasny nazev s teckou na zacatku zmizi bez zarazeni, proto se pise rovnou pod konecnym nazvem.
Ze soubor ze slozky zmizel, tedy nic neznamena; plati jen nova polozka v katalogu se stejnym nazvem a velikosti.
"""
import json, os, threading, time

import safe_file, studio_log
from pc_backup import BackupError

WAITS = (2, 3, 5, 5, 10, 10, 15, 20, 20, 30, 60, 60, 60)    # sekundy mezi pohledy do katalogu
SAMPLE = 65536
PAUSE = 60              # sekundy mezi pokusy o uklid po padu


class NotFiled(BackupError):
    """Soubor se dokopiroval, ale v knihovne neni; poslat ho hned znovu by nepomohlo."""


class QuickImport:
    """share.drop(...) kopiruje; rows(cerstve) vrati nase polozky katalogu; piece(id, od, kolik) kousek polozky; trash(id)."""

    def __init__(self, file, share, rows, piece, trash):
        self.file, self.share, self.rows, self.piece, self.trash = file, share, rows, piece, trash
        self.lock = threading.Lock()

    def send(self, path, size, progress=lambda sent: None, stop=lambda: False, sha1=None):
        """Vrati (id, je_nova), nebo None, kdyz slozka nejde pouzit a nic se do ni nezapsalo.

        Podle sha1 pozna i soubor, ktery uz v knihovne je pod jinym nazvem nebo ho tam mezitim poslal telefon sam."""
        while not self.lock.acquire(timeout=0.5):
            if stop():
                raise InterruptedError
        try:
            return self._send(path, size, progress, stop, sha1)
        finally:
            self.lock.release()

    def _send(self, path, size, progress, stop, sha1):
        name = os.path.basename(path)
        try:
            folder = self.share.import_dir()
        except OSError as e:        # i ShareError a TimeoutError
            studio_log.note("share", "QuickImport not usable: {}".format(e))
            return None
        self.clean()
        rows = self.rows(True)
        same = next((r for r in rows if sha1 and r.get("checksum") == sha1 and not r.get("deleted_at")), None) or next((r for r in rows if self._named(r, name) and r.get("filesize") == size), None)
        if same:
            return same["id"], False
        # zapis vydrzi i pad Studia; podle nej se pak najde nedokopirovane video
        note = {"name": name, "size": size, "path": os.path.abspath(path), "after": max((r["id"] for r in rows), default=0)}
        os.makedirs(os.path.dirname(self.file), exist_ok=True)
        safe_file.write(self.file, json.dumps(note))
        begin = time.monotonic()
        try:
            self.share.drop(folder, path, size, progress, stop)
        except BaseException as e:
            studio_log.note("share", "QuickImport: copying {} B failed after {:.0f} s: {} {}".format(
                size, time.monotonic() - begin, type(e).__name__, getattr(e, "strerror", None) or e))
            try:
                self.clean()
            except Exception as x:      # zarizeni neodpovida; zapis zustal a uklidi se pred dalsim kopirovanim
                studio_log.note("share", "QuickImport: clean-up postponed, {}".format(x))
            if isinstance(e, OSError) and not isinstance(e, InterruptedError):
                raise BackupError("Kopírování na síťový disk Monumentu se nepovedlo") from e
            raise
        new = self._wait(lambda r: r["id"] > note["after"] and self._named(r, name) and r.get("filesize") == size)
        os.remove(self.file)
        studio_log.note("share", "QuickImport: {} B copied in {:.0f} s, {}".format(size, time.monotonic() - begin, "filed" if new else "not filed"))
        if not new:
            raise NotFiled("Monument video ze složky QuickImport nezařadil do knihovny")
        return new["id"], True

    def recover(self, ready):
        """Po startu Studia uklidi video, u ktereho kopirovani prerusil pad; bezi ve vlastnim vlakne."""
        while os.path.exists(self.file):
            if ready():
                try:
                    with self.lock:
                        return self.clean()
                except Exception as e:      # zarizeni neodpovida, zkusi se to pozdeji
                    studio_log.note("share", "QuickImport: clean-up postponed, {}".format(e))
            time.sleep(PAUSE)

    @staticmethod
    def _named(row, name):
        return (row.get("filename") or "").lower() == name.lower()

    def _wait(self, fits, waits=None):
        for delay in waits or WAITS:
            time.sleep(delay)
            row = next((r for r in self.rows(True) if fits(r)), None)
            if row:
                return row
        return None

    def clean(self):
        """Nedokopirovane video, ktere si Monument stihl zaradit, da do kose. V katalogu vypada jako cele, jen je mensi."""
        try:
            with open(self.file, encoding="utf-8") as f:
                note = json.load(f)
        except (OSError, ValueError):
            return
        row = self._wait(lambda r: r["id"] > note["after"] and self._named(r, note["name"]) and not r.get("deleted_at"), WAITS[:5])
        if row and row["filesize"] < note["size"]:
            ours = self._ours(row, note)
            if ours:
                self.trash(row["id"])
            studio_log.note("share", "QuickImport: {} has {} of {} B, {}".format(
                row["id"], row["filesize"], note["size"], "incomplete copy moved to the trash" if ours else "not proven to be ours, left alone"))
        os.remove(self.file)

    def _ours(self, row, note):
        """Je to opravdu zacatek naseho souboru? Stejny nazev muze mit i video, ktere mezitim prislo z telefonu."""
        start = max(0, row["filesize"] - SAMPLE)
        want = row["filesize"] - start
        try:
            with open(note["path"], "rb") as f:
                f.seek(start)
                mine = f.read(want)
        except OSError:
            return False
        return len(mine) == want and self.piece(row["id"], start, want) == mine
