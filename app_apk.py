# -*- coding: utf-8 -*-
"""
Nova verze appky pro telefon. APK lezi ve slozce phone-app/ (git ho ignoruje) a sparovany telefon si ho odsud stahne.

Cislo verze se cte primo z APK, na nazvu souboru nezalezi. Pravost overi az Android: jako aktualizaci prijme jen soubor
podepsany stejnym klicem, jaky ma nainstalovana appka.
"""
import hashlib
import json
import os
import struct
import threading
import zipfile

DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phone-app")
PACKAGE = "app.homephotos"
MOST_MANIFEST = 1 << 20
NEWS, MOST_NEWS = "assets/news.json", 1 << 16       # co ktera verze prinesla, pise se do appky samotne
_known, _lock = {}, threading.Lock()        # (cesta, velikost, cas) -> udaje, nebo None u vadneho souboru


def _strings(b, at):
    """Tabulka textu binarniho XML (chunk 0x0001)."""
    count, _, flags, start = struct.unpack_from("<IIII", b, at + 8)
    out = []
    for i in range(count):
        p = at + start + struct.unpack_from("<I", b, at + 28 + 4 * i)[0]
        if flags & 0x100:       # UTF-8: delka ve znacich, pak v bajtech
            p += 2 if b[p] & 0x80 else 1
            n = b[p]
            p += 1
            if n & 0x80:
                n = (n & 0x7f) << 8 | b[p]
                p += 1
            out.append(b[p:p + n].decode("utf-8", "replace"))
        else:
            n = struct.unpack_from("<H", b, p)[0]
            p += 2
            if n & 0x8000:
                n = (n & 0x7fff) << 16 | struct.unpack_from("<H", b, p)[0]
                p += 2
            out.append(b[p:p + 2 * n].decode("utf-16-le", "replace"))
    return out


def manifest(b):
    """Atributy znacky <manifest> z binarniho AndroidManifest.xml."""
    kind, head, _ = struct.unpack_from("<HHI", b, 0)
    if kind != 3:
        raise ValueError("not a binary XML")
    at, texts = head, []
    while at + 8 <= len(b):
        kind, _, size = struct.unpack_from("<HHI", b, at)
        if size < 8:
            break
        if kind == 1:
            texts = _strings(b, at)
        elif kind == 0x102:     # prvni znacka
            _, name, first, width, count = struct.unpack_from("<IIHHH", b, at + 16)
            if texts[name] != "manifest":
                break
            out = {}
            for i in range(count):
                _, key, raw, _, _, what, value = struct.unpack_from("<IIIHBBI", b, at + 16 + first + i * width)
                out[texts[key]] = texts[value] if what == 3 else value
            return out
        at += size
    raise ValueError("no manifest tag")


def _news(z):
    """[{code, name, cs, en}] od nejnovejsi verze; starsi appka ani vadny seznam nabidku verze nezastavi."""
    try:
        if z.getinfo(NEWS).file_size > MOST_NEWS:
            return []
        return [{"code": v["code"], "name": str(v["name"]), "cs": [str(t) for t in v["cs"]], "en": [str(t) for t in v["en"]]}
                for v in json.loads(z.read(NEWS).decode("utf-8")) if type(v["code"]) is int]
    except (KeyError, TypeError, ValueError):
        return []


def read(path):
    """{code, name, size, sha256, news} nebo None, kdyz to neni cely APK teto appky."""
    try:
        with zipfile.ZipFile(path) as z:
            info = z.getinfo("AndroidManifest.xml")
            if info.file_size > MOST_MANIFEST:
                return None
            m, news = manifest(z.read(info)), _news(z)
        if m.get("package") != PACKAGE or type(m.get("versionCode")) is not int:
            return None
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for part in iter(lambda: f.read(1 << 20), b""):
                h.update(part)
            size = f.tell()
        return {"code": m["versionCode"], "name": str(m.get("versionName") or ""), "size": size, "sha256": h.hexdigest(), "news": news}
    except (OSError, ValueError, KeyError, IndexError, struct.error, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None


def newest():
    """(cesta, udaje) nejnovejsi verze ve slozce, nebo (None, None)."""
    with _lock:
        seen = {}
        try:
            files = [e for e in os.scandir(DIR) if e.name.lower().endswith(".apk") and e.is_file()]
        except OSError:
            files = []
        for e in files:
            try:
                st = os.stat(e.path)
            except OSError:
                continue
            key = (e.path, st.st_size, st.st_mtime_ns)
            seen[key] = _known[key] if key in _known else read(e.path)
        _known.clear()
        _known.update(seen)
        good = [(v["code"], k[2], k[0], v) for k, v in seen.items() if v]
        if not good:
            return None, None
        _, _, path, info = max(good, key=lambda x: x[:3])
        return path, dict(info)
