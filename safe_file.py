# -*- coding: utf-8 -*-
"""Bezpecne ukladani souboru se stavem Studia: na disku je vzdy cely stary, nebo cely novy obsah."""
import os
import threading
import time

WAITS = (0.05, 0.1, 0.2, 0.4, 0.8)      # sekundy mezi pokusy; volajici muze drzet zamek, proto dohromady jen 1,5 s
_locks, _guard = {}, threading.Lock()


def replace(source, target):
    """os.replace, ktery to zkusi znovu: na Windows selze, kdyz ma cilovy soubor zrovna otevreny nekdo jiny."""
    for wait in WAITS:
        try:
            return os.replace(source, target)
        except PermissionError:
            time.sleep(wait)
    os.replace(source, target)


def write(path, text):
    """Zapis pres docasny soubor. Kdyz se nepovede, stary soubor zustane, jaky byl, a chyba jde volajicimu.

    Docasny soubor je pro kazdy cil jeden, dve vlakna by si ho prepsala navzajem; zapisuji proto po jednom.
    """
    with _guard:
        lock = _locks.setdefault(os.path.abspath(path), threading.Lock())
    with lock:
        tmp = path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            replace(tmp, path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
