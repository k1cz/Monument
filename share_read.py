# -*- coding: utf-8 -*-
"""
Cteni originalu ze sitove slozky Monumentu (Samba) a kopirovani novych videi do jeji slozky QuickImport.

Do Users s originaly nikdy nic nezapisuje. Originaly jsou v Users/<uzivatel>/<fotoaparat>/<rok>/<mesic>/<nazev>, rok a mesic
podle soucasneho data v Monumentu. Kousky, pauzy, fronta a pokracovani po vypadku jsou spolecne s original_read.

Heslo se uklada zasifrovane pro prihlaseni do Windows (DPAPI), jinam nez do Windows se neposila a stranka ho nikdy nedostane.
Bez jmena a hesla se pouzije prihlaseni, ktere uz Windows ke slozce maji.
"""
import base64, ctypes, io, ntpath, os, re, subprocess, threading, time

import original_read

FIND_LIMIT = 60         # tak dlouho (s) smi trvat prihlaseni nebo hledani souboru
WRITE, WRITE_LIMIT = 4 << 20, 60        # po tolika bajtech se kopiruje do slozky a tak dlouho (s) smi jeden kus trvat
# Odpocinek po 4 MB pri cteni ze slozky (s); kdyz kousek trval dele, ceka se stejne dlouho. Vterina plati pro prime stahovani, ktere
# Monument umi zahltit; soubor 1,3 GB zkopirovany ze slozky naraz (30 MB/s) mu nevadil.
PAUSE = 0.15
PROBE = 65536           # tolik bajtu z prostredka se porovna se zarizenim, nez se souboru uveri


class ShareError(OSError):
    """Slozka ted nejde pouzit; text je pro cloveka."""


def limited(work, seconds, stop=lambda: False):
    """Pocka na work() nejvys zadanou dobu. Cteni ze site nejde prerusit, zaseknute vlakno se proto necha dobehnout."""
    out, done = {}, threading.Event()

    def run():
        try:
            out["value"] = work()
        except BaseException as e:
            out["error"] = e
        done.set()
    threading.Thread(target=run, daemon=True).start()
    until = time.monotonic() + seconds
    while not done.wait(0.2):
        if stop():
            raise InterruptedError
        if time.monotonic() > until:
            raise TimeoutError("Síťová složka neodpovídá")
    if "error" in out:
        raise out["error"]
    return out["value"]


# ======================= Windows =======================
class _Blob(ctypes.Structure):
    _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.POINTER(ctypes.c_char))]


def _dpapi(name, raw):
    if os.name != "nt":
        raise ShareError("Heslo umím uložit jen ve Windows. Složku připoj v systému a jméno i heslo nech prázdné.")
    call = getattr(ctypes.WinDLL("crypt32", use_last_error=True), name)
    call.argtypes = [ctypes.POINTER(_Blob), ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                     ctypes.c_uint32, ctypes.POINTER(_Blob)]
    free = ctypes.WinDLL("kernel32").LocalFree
    free.argtypes = [ctypes.c_void_p]
    buf, out = ctypes.create_string_buffer(raw, len(raw)), _Blob()
    if not call(ctypes.byref(_Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))), None, None, None, None,
                1, ctypes.byref(out)):          # 1 = zadna okna
        raise ShareError("Uložené heslo se nepodařilo přečíst, zadej ho znovu")
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        free(out.data)


def protect(password):
    return base64.b64encode(_dpapi("CryptProtectData", password.encode("utf-8"))).decode("ascii")


def unprotect(secret):
    return _dpapi("CryptUnprotectData", base64.b64decode(secret)).decode("utf-8")


class _NetResource(ctypes.Structure):
    _fields_ = [("scope", ctypes.c_uint32), ("type", ctypes.c_uint32), ("display", ctypes.c_uint32), ("usage", ctypes.c_uint32),
                ("local", ctypes.c_wchar_p), ("remote", ctypes.c_wchar_p), ("comment", ctypes.c_wchar_p), ("provider", ctypes.c_wchar_p)]


def sign_in(share, user, password):
    """Prihlasi Windows ke sdileni bez pismene disku a jen do odhlaseni. Vrati cislo chyby Windows, 0 = v poradku."""
    call = ctypes.WinDLL("mpr").WNetAddConnection2W
    call.argtypes = [ctypes.POINTER(_NetResource), ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32]
    return call(ctypes.byref(_NetResource(type=1, remote=share)), password, user, 4)    # 4 = nepamatovat si


OTHER_LOGIN = 1219      # Windows uz jsou k serveru prihlasene pod jinym jmenem a druhe prihlaseni nedovoli
WRONG_LOGIN = {5, 86, 1326, 1327, 1330, 1331, 1385, 1907, 1909, 2202}


def suggest(host):
    """Adresa slozky na tomto zarizeni, kterou uz Windows maji pripojenou, nebo prazdny text."""
    if os.name != "nt" or not host:
        return ""
    try:
        out = subprocess.run(["net", "use"], capture_output=True, timeout=10, creationflags=0x08000000).stdout.decode("oem", "replace")
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"\\\\" + re.escape(host) + r"\\(?!IPC\$).+?(?=\s{2,}|\s*$)", out, re.M | re.I)
    return m[0] if m else ""


# ======================= slozka =======================
def clean_path(text):
    """Adresa, jak ji clovek napise nebo vlozi (i smb://server/slozka), jako cesta."""
    text = (text or "").strip().strip('"')
    text = re.sub(r"^(smb:)?//", r"\\\\", text, flags=re.I)
    if text.startswith("\\\\"):
        text = text.replace("/", "\\")
    return text.rstrip("\\") if len(text) > 3 else text


def server(path):
    m = re.match(r"\\\\([^\\]+)\\[^\\]+", path)
    return m[1].lower() if m else None


class _Piece(io.BytesIO):
    """Kousek souboru, jak ho ceka original_read."""
    status = 206

    def __init__(self, raw, start, total):
        super().__init__(raw)
        self.headers = {"Content-Type": "application/octet-stream",
                        "Content-Range": "bytes {}-{}/{}".format(start, start + len(raw) - 1, total)}


def read_range(path, start, size):
    """(data, velikost celeho souboru). Soubor se pokazde znovu otevre, aby prezil preruseni spojeni."""
    with open(path, "rb", buffering=0) as f:
        total, out = f.seek(0, 2), bytearray()
        f.seek(start)
        while len(out) < size:
            part = f.read(min(1 << 20, size - len(out)))
            if not part:
                break
            out += part
    return bytes(out), total


def names(path):
    with os.scandir(path) as d:
        return [e.name for e in d if e.is_dir()]


class Share:
    """settings() vrati {"path", "user", "secret"} z nastaveni Studia."""

    def __init__(self, settings, gate=lambda: None):
        self.gate = gate        # vyhodi chybu, kdyz ma mit zarizeni klid
        self.settings, self.signed, self.lock = settings, None, threading.Lock()

    def connect(self):
        """Prihlasi se, je-li vyplnene jmeno. Vrati True, kdyz uz Windows byly prihlasene pod jinym."""
        s = self.settings()
        path, user = s.get("path") or "", s.get("user") or ""
        if not path:
            raise ShareError("Vyplň adresu síťové složky")
        key = path, user, s.get("secret")
        with self.lock:
            if not user or self.signed == key:
                return False
            if not s.get("secret"):
                raise ShareError("K uživatelskému jménu vyplň i heslo")
            if not server(path):
                raise ShareError("Jméno a heslo jdou použít jen s adresou ve tvaru \\\\server\\složka")
            err = sign_in("\\".join(path.split("\\")[:4]), user, unprotect(s["secret"]))
            if err == 0:
                self.signed = key
            elif err in WRONG_LOGIN:
                raise ShareError("Monument jméno nebo heslo k síťové složce nepřijal")
            elif err != OTHER_LOGIN:
                raise ShareError("Síťová složka není dostupná. Zkontroluj adresu a že je Monument zapnutý.")
            return err == OTHER_LOGIN

    def top_dir(self, wanted, missing):
        """Slozka Users nebo QuickImport. Adresa muze ukazovat na cele sdileni i primo na Users."""
        path = self.settings()["path"]
        if ntpath.basename(path).lower() == "users":
            if wanted == "users":
                return path
            path = path[:-len("users")].rstrip("\\/")
        try:
            tops = names(path)
        except PermissionError as e:
            raise ShareError("K síťové složce nemám přístup, vyplň jméno a heslo") from e
        except OSError as e:
            raise ShareError("Síťová složka není dostupná. Zkontroluj adresu a že je Monument zapnutý.") from e
        top = next((n for n in tops if n.lower() == wanted), None)
        if not top:
            raise ShareError(missing)
        return os.path.join(path, top)

    def users_dir(self):
        return self.top_dir("users", "Ve složce chybí Users s originály, zkontroluj adresu")

    def import_dir(self):
        """Slozka, ze ktere si Monument sam zarazuje nove soubory."""
        if not self.settings().get("on"):
            raise ShareError("Síťová složka je vypnutá")
        self.gate()

        def work():
            self.connect()
            return self.top_dir("quickimport", "V síťové složce chybí QuickImport")
        return limited(work, FIND_LIMIT)

    def drop(self, folder, source, size, progress=lambda sent: None, stop=lambda: False):
        """Zkopiruje soubor do slozky pod stejnym nazvem. Jen jednim otevrenim: zavreny soubor si Monument hned zaradi."""
        target = os.path.join(folder, os.path.basename(source))
        with open(source, "rb") as src:
            out = limited(lambda: open(target, "xb", buffering=0), FIND_LIMIT)
            sent = 0
            try:
                while sent < size:
                    self.gate()
                    if stop():
                        raise InterruptedError
                    part = memoryview(src.read(min(WRITE, size - sent)))
                    if not part:
                        raise ShareError("Soubor je kratší, než má být")
                    while part:
                        n = limited(lambda: out.write(part), WRITE_LIMIT, stop)
                        part, sent = part[n:], sent + n
                    progress(sent)
                limited(out.close, WRITE_LIMIT)
            except BaseException:
                try:        # nedopsany soubor pryc; kdyz si ho Monument uz vzal, najde ho quick_import podle katalogu
                    limited(lambda: (out.close(), os.remove(target)), WRITE_LIMIT)
                except OSError:
                    pass
                raise

    def check(self):
        """Vyzkousi pripojeni. Vrati True, kdyz se cte pod jinym prihlasenim, nez je vyplnene."""
        def work():
            other = self.connect()
            names(self.users_dir())
            return other
        try:
            return limited(work, FIND_LIMIT)
        except ShareError:
            raise
        except TimeoutError as e:
            raise ShareError("Síťová složka neodpovídá") from e
        except OSError as e:
            raise ShareError("Síťovou složku se nepodařilo přečíst: {}".format(e.strerror or e)) from e

    def candidates(self, name, size, user, camera, year):
        """Soubory toho jmena a velikosti; nejdriv tam, kde by podle katalogu mely byt.

        Slozky mesicu se nevypisuji, jsou v nich stovky souboru a vypis trva vteriny; na soubor se pta rovnou cestou.
        Rok z katalogu se zkusi u vsech fotoaparatu driv nez ostatni roky, jeden fotoaparat muze mit slozek vic.
        """
        users = self.users_dir()

        def first(items, wanted):
            return sorted(items, key=lambda n: (n.lower() != (wanted or "").lower(), n))
        for u in first(names(users), user):
            later = []
            for c in first(names(os.path.join(users, u)), camera):
                for y in names(os.path.join(users, u, c)):
                    folder = os.path.join(users, u, c, y)
                    if year and y == str(year):
                        yield from self.in_year(folder, name, size)
                    else:
                        later.append(folder)
            for folder in later:
                yield from self.in_year(folder, name, size)

    @staticmethod
    def in_year(folder, name, size):
        for m in names(folder):
            path = os.path.join(folder, m, name)
            try:
                if os.path.getsize(path) == size:
                    yield path
            except OSError:
                pass

    def find(self, name, size, user, camera, year, piece, stop=lambda: False):
        """Cesta k originalu. piece(od, kolik) vrati kousek tehoz originalu primo ze zarizeni: jmeno a velikost
        muzou mit i dva ruzne soubory a podle prectene kopie se pak original vyhazuje do kose."""
        if not name or name != ntpath.basename(name) or name in (".", ".."):
            raise ShareError("Soubor v síťové složce není")
        self.gate()
        gone = threading.Event()

        def work():
            self.connect()
            start, want, sample = max(0, size // 2 - PROBE // 2), min(PROBE, size), None
            for path in self.candidates(name, size, user, camera, year):
                if gone.is_set():
                    break
                sample = piece(start, want) if sample is None else sample
                if read_range(path, start, want) == (sample, size):
                    return path
            raise ShareError("Soubor v síťové složce není")
        try:
            return limited(work, FIND_LIMIT, stop)
        finally:
            gone.set()

    def open(self, path, start=0, stop=lambda: False, failed=lambda: None):
        def part(headers, timeout):
            self.gate()
            a, b = map(int, re.fullmatch(r"bytes=(\d+)-(\d+)", headers["Range"]).groups())
            raw, total = limited(lambda: read_range(path, a, b - a + 1), timeout, stop)
            if not raw:
                raise ShareError("Soubor v síťové složce je kratší, než má být")
            return _Piece(raw, a, total)
        return original_read.OriginalReader(part, start, stop=stop, failed=failed, pause=PAUSE)


def save(config, p):
    """Ulozi nastaveni z formulare do config["share"]. Prazdne heslo znamena nechat ulozene."""
    old = config.get("share") or {}
    new = {"on": bool(p.get("on")), "all": bool(p.get("on") and p.get("all")), "path": clean_path(p.get("path")), "user": str(p.get("user") or "").strip()}
    if new["on"] and not new["path"]:
        raise ShareError("Vyplň adresu síťové složky")
    if new["path"] and not server(new["path"]) and (os.name == "nt" or not os.path.isabs(new["path"])):
        raise ShareError("Adresu napiš ve tvaru \\\\server\\složka")
    if new["user"] and p.get("password"):
        new["secret"] = protect(str(p["password"]))
    elif new["user"] and old.get("secret") and (old.get("user"), server(old.get("path") or "")) == (new["user"], server(new["path"])):
        new["secret"] = old["secret"]       # jinemu serveru ani pod jinym jmenem se stare heslo neposle
    elif new["user"]:
        raise ShareError("K uživatelskému jménu vyplň i heslo")
    config["share"] = new


def view(config):
    """Nastaveni pro stranku, bez hesla."""
    s = config.get("share") or {}
    return {"on": bool(s.get("on")), "all": bool(s.get("on") and s.get("all")), "path": s.get("path") or suggest(config.get("host")), "user": s.get("user") or "",
            "password": bool(s.get("secret")), "host": config.get("host") or ""}
