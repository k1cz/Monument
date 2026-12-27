# -*- coding: utf-8 -*-
"""
Setrne cteni originalu ze zarizeni.

Monument velky soubor v jednom kuse neunese: u videa se 4 GB se po 122 MB odmlcel a prestal odpovidat i na ostatni
dotazy, omezeni rychlosti nepomohlo. Original se proto cte po malych kouscich (HTTP Range), mezi kterymi si zarizeni
odpocine, a vzdy jen jeden kousek naraz pro celou aplikaci.
"""
import contextlib, re, threading, time, urllib.error

PART = 4 << 20          # velikost kousku
PAUSE = 1.0             # odpocinek po kousku (s); kdyz kousek trval dele, ceka se aspon stejne dlouho
PART_LIMIT = 30         # tak dlouho (s) smi trvat jeden kousek, i kdyz data po troskach chodi
WAITS = (30, 60, 120)   # jak dlouho se zarizeni nechava byt, nez se nepovedeny kousek zkusi znovu
TIMEOUT = 20            # cekani na odpoved (s); disk se muze teprve roztacet
_queue = []             # kdo ceka na kousek, prvni je na rade; obycejny zamek by pustil porad tehoz
_queue_change = threading.Condition()


class OriginalReader:
    """Chova se jako odpoved serveru: read(n), headers, close. open_range(hlavicky, timeout) otevre spojeni.

    stop() se zjistuje i behem cekani a cteni; kdyz vrati True, cteni skonci InterruptedError.
    failed() se zavola, kdyz kousek neprisel, i kdyz se zarizeni zprvu ozvalo.
    """

    def __init__(self, open_range, start=0, end=None, stop=lambda: False, failed=lambda: None, pause=None):
        self.pause = PAUSE if pause is None else pause
        self.open_range, self.stop, self.failed = open_range, stop, failed
        self.pos, self.end, self.total, self.headers = start, end, None, {}
        self.buffer = self._part()      # chyby jako 404 se ukazou hned pri otevreni

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def close(self):
        self.buffer, self.end = b"", self.pos - 1

    def read(self, n=-1):
        if n is None or n < 0:
            out = []
            while True:
                part = self.read(PART)
                if not part:
                    return b"".join(out)
                out.append(part)
        if not self.buffer and self.pos <= self.end:
            self.buffer = self._part()
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def _part(self):
        """Dalsi kousek. Vypadek uprostred souboru se preckava, nezdar hned na zacatku resi ten, kdo soubor otevira."""
        for wait in WAITS + (None,) if self.total is not None else (None,):
            try:
                return self._fetch()
            except urllib.error.HTTPError as e:
                e.close()
                if e.code < 500 or wait is None:
                    raise
            except InterruptedError:
                raise
            except OSError:
                self.failed()
                if wait is None:
                    raise
            self._sleep(wait)

    def _sleep(self, seconds):
        until = time.monotonic() + seconds
        while True:
            if self.stop():
                raise InterruptedError
            left = until - time.monotonic()
            if left <= 0:
                return
            time.sleep(min(left, 0.5))

    @contextlib.contextmanager
    def _turn(self):
        me = object()
        with _queue_change:
            _queue.append(me)
        try:
            with _queue_change:
                while _queue[0] is not me:
                    _queue_change.wait(0.5)
                    if self.stop():
                        raise InterruptedError
            yield
        finally:
            with _queue_change:
                _queue.remove(me)
                _queue_change.notify_all()

    def _fetch(self):
        with self._turn():
            begin = time.monotonic()
            last = self.pos + PART - 1 if self.end is None else min(self.pos + PART - 1, self.end)
            with self.open_range({"Range": "bytes={}-{}".format(self.pos, last)}, TIMEOUT) as r:
                m = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+)", r.headers.get("Content-Range") or "")
                if r.status == 206 and m and int(m[1]) == self.pos:
                    want, total = int(m[2]) - int(m[1]) + 1, int(m[3])
                elif r.status == 200 and self.pos == 0 and int(r.headers.get("Content-Length") or PART + 1) <= PART:
                    want = total = int(r.headers["Content-Length"])     # maly soubor muze prijit cely
                else:
                    raise ConnectionError("Zařízení neposlalo požadovanou část souboru")
                if self.total not in (None, total):
                    raise ConnectionError("Soubor se během čtení změnil")
                out = bytearray()
                while len(out) < want:
                    if self.stop():
                        raise InterruptedError
                    if time.monotonic() - begin > PART_LIMIT:
                        raise TimeoutError("Zařízení posílá data příliš pomalu")
                    piece = r.read1(min(65536, want - len(out)))
                    if not piece:
                        raise ConnectionError("Stahování se přerušilo")
                    out += piece
                if self.total is None:
                    self.total, self.headers = total, r.headers
                    self.end = total - 1 if self.end is None else min(self.end, total - 1)
            self.pos += want
            if self.pos <= self.end:
                self._sleep(max(self.pause, time.monotonic() - begin))
            return bytes(out)
