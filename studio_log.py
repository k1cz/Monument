# -*- coding: utf-8 -*-
"""Zaznam chyb a zdrzeni do logs/studio.log, aby slo i zpetne zjistit, proc se Studio zaseklo.

Zapisuje se az po start(), testy a pomocne procesy tedy na disk nic nepisou. Zaznam se muze dostat k nekomu cizimu, proto
v nem nejsou udaje k zarizeni, hledane texty ani jmena lidi (viz clean a export); nazvy souboru v nem byt mohou.
"""
import logging
import logging.handlers
import os
import re
import sys
import threading
import time
import traceback

APP_DIR = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(APP_DIR, "logs", "studio.log")      # git ho ignoruje
SIZE, COUNT = 2000000, 3
REPEAT = 60             # stejna udalost se za tolik sekund zapise jednou a pak uz jen pocet
SLOW_DEVICE, SLOW_PAGE, SLOW_LOCK, STUCK = 3, 2, 1, 10      # sekundy, od kterych stoji zdrzeni za zapis

SECRETS = lambda: ()    # hodnoty, ktere se v zaznamu nesmi objevit
_handler = None
_lock = threading.Lock()
_seen = {}              # klic udalosti -> [cas zapisu, kolik dalsich se vynechalo]
_active = {}            # vlakno -> [co dela, od kdy, uz je zapsane]

_SAFE = {"id", "size", "since", "format", "bulk", "nc", "light", "do", "person", "deg", "w", "h", "v"}
_QUERY = re.compile(r"([?&])([\w-]+)=([^&\s\"']*)")
_KEYS = re.compile(r"(?i)\b(authorization|auth|clid|serial|x-monument-serial|token)(\W{1,4})([^\s,;}\"']+)")
_CODES = re.compile(r"homephotos[\w-]*:\S*")


def clean(text):
    """Odstrani klice k zarizeni, hledane texty a jmeno uctu ve Windows."""
    text = str(text)
    for s in SECRETS():
        if len(str(s)) > 3:
            text = text.replace(str(s), "***")
    text = _QUERY.sub(lambda m: m[0] if m[2] in _SAFE else "{}{}=***".format(m[1], m[2]), text)
    text = _CODES.sub("***", _KEYS.sub(r"\1\2***", text))
    home = os.path.expanduser("~")
    if len(home) > 3:
        text = re.sub(re.escape(home), "~", text, flags=re.I)
    return text


def note(kind, text, key=None):
    """Zapise radek. Udalosti se stejnym klicem se pri opakovani jen pocitaji, vypadek zarizeni by jinak zaplnil disk."""
    if not _handler:
        return
    if key is not None:
        now = time.monotonic()
        with _lock:
            last = _seen.get((kind, key))
            if last and now - last[0] < REPEAT:
                last[1] += 1
                return
            if len(_seen) > 2000:
                _seen.clear()
            _seen[kind, key] = [now, 0]
        if last and last[1]:
            text = "{} (+{} similar before)".format(text, last[1])
    _handler.handle(logging.LogRecord(kind, logging.INFO, "", 0, clean(text), None, None))


def shape(path):
    """Adresa bez cisel a parametru, aby se dotazy na ruzne fotky pocitaly jako jeden druh."""
    return re.sub(r"\d+", "#", path.split("?")[0])


# ------- co se vypisuje do okna Studia -------
class _Tee:
    """Vypis do okna zustava, cele radky jdou i do zaznamu. Tim se zachyti i vypisy neosetrenych chyb."""

    def __init__(self, out, kind):
        self.out, self.kind, self.part, self.lock = out, kind, "", threading.Lock()

    def write(self, text):
        n = self.out.write(text) if self.out else len(text)
        with self.lock:
            *lines, self.part = (self.part + text).split("\n")
        for line in lines:
            if line.strip(" ="):
                note(self.kind, line)
        return n

    def flush(self):
        if self.out:
            self.out.flush()

    def __getattr__(self, name):
        return getattr(self.out, name)


# ------- co prave bezi a jak dlouho -------
class watch:
    """with watch("GET /api/dates"): dlouhe cekani zapise i s mistem v programu, kde vlakno stoji."""

    def __init__(self, what, slow=SLOW_PAGE, stuck=STUCK):
        self.what, self.slow, self.stuck = what, slow, stuck

    def __enter__(self):
        self.start = time.monotonic()
        self.before = _active.get(threading.get_ident())
        _active[threading.get_ident()] = [self.what, self.start, self.stuck]
        return self

    def __exit__(self, *_):
        if self.before:
            _active[threading.get_ident()] = self.before
        else:
            _active.pop(threading.get_ident(), None)
        took = time.monotonic() - self.start
        if self.slow and took >= self.slow:
            note("slow", "{} took {:.1f} s".format(self.what, took), shape(self.what))


def _stuck():
    now = time.monotonic()
    late = [(k, a) for k, a in list(_active.items()) if a[2] and now - a[1] >= a[2]]
    if not late:
        return
    frames = sys._current_frames()
    for k, a in late:
        a[2] = None         # kazde zaseknuti jednou
        where = ["{}:{} {}".format(os.path.basename(f.filename), f.lineno, f.name) for f in traceback.extract_stack(frames[k])
                 if f.filename.startswith(APP_DIR)] if k in frames else []
        note("stuck", "{} has been running for {:.0f} s, {} calls in progress, at: {}".format(
            a[0], now - a[1], len(_active), " > ".join(where[-6:])), shape(a[0]))


def _guard():
    while True:
        time.sleep(5)
        _stuck()


class Lock:
    """RLock, ktery zapise dlouhe cekani a kdo ho zavinil."""

    def __init__(self, name):
        self.name, self.lock, self.owner = name, threading.RLock(), None

    def acquire(self, blocking=True, timeout=-1):
        got = self.lock.acquire(False)
        if not got and blocking:
            start, holder = time.monotonic(), self.owner
            got = self.lock.acquire(True, timeout)
            took = time.monotonic() - start
            if took >= SLOW_LOCK:
                note("slow", "waited {:.1f} s for lock {}, held by {}".format(took, self.name, holder), "lock " + self.name)
        if got:
            busy = _active.get(threading.get_ident())
            self.owner = busy[0] if busy else threading.current_thread().name
        return got

    def release(self):
        self.lock.release()

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *_):
        self.release()


# ------- stranka -------
def from_page(p):
    """Chyby a pomale dotazy, ktere hlasi skript stranky."""
    for x in (p.get("items") or [])[:20]:
        if isinstance(x, dict):
            text = " ".join(str(x.get("text") or "").split())[:1500]
            note("page", "{} ({} s ago, on #{})".format(text, int(x.get("ago") or 0), str(x.get("at") or "")[:40]), shape(text)[:200])


def export(names=()):
    """Cely zaznam od nejstarsiho; jmena lidi z knihovny se nahradi."""
    out = []
    if _handler:
        with _handler.lock:         # behem cteni se soubor nesmi prejmenovat, na Windows by to selhalo
            for path in ["{}.{}".format(FILE, n) for n in range(COUNT, 0, -1)] + [FILE]:
                if os.path.exists(path):
                    with open(path, encoding="utf-8", errors="replace") as f:
                        out.append(f.read())
    text = clean("".join(out))
    names = sorted({n.strip() for n in names if n and len(n.strip()) > 2}, key=len, reverse=True)
    if names:
        text = re.sub(r"(?<!\w)(?:{})(?!\w)".format("|".join(map(re.escape, names))), "[name]", text)
    return text


def start(secrets, about):
    """Zacne zapisovat. Kdyz to nejde (plny disk, zamceny soubor), Studio bezi dal bez zaznamu."""
    global _handler, SECRETS
    SECRETS = secrets
    try:
        os.makedirs(os.path.dirname(FILE), exist_ok=True)
        handler = logging.handlers.RotatingFileHandler(FILE, maxBytes=SIZE, backupCount=COUNT, encoding="utf-8")
    except OSError as e:
        print("The log cannot be written:", e)
        return
    handler.setFormatter(logging.Formatter("%(asctime)s [%(name)s] %(message)s"))
    handler.handleError = lambda record: None       # vypis chyby by se pres _Tee vratil sem
    _handler = handler
    note("start", about)
    sys.stdout, sys.stderr = _Tee(sys.stdout, "out"), _Tee(sys.stderr, "err")
    threading.Thread(target=_guard, daemon=True).start()
