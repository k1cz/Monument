# -*- coding: utf-8 -*-
"""
Cim bylo video natoceno.

Monument zna zarizeni skoro jen u videi z GoPro. U ostatnich pomuze nazev souboru: GoPro, dron a WhatsApp maji vlastni, telefony
pojmenovavaji videa stejne jako fotky, a u fotek je zarizeni zapsane. Video proto dostane telefon, ktery ve stejne dobe poridil
fotky s nazvem stejneho druhu. Na skutecne knihovne tak vyslo spravne 99 % fotek, u kterych se to da overit; u videi samotnych to overit nejde.
"""
import bisect
import collections
import re

NEAR, AGREE = 5, 4          # z kolika casove nejblizsich fotek se telefon urcuje a kolik se jich musi shodnout
FAR = 30 * 86400            # vterin; kdyz v te dobe nikdo nefotil, radsi nic
UNKNOWN = ""                # stranka ukaze "Nezname zarizeni"
WHATSAPP = re.compile(r"\d-WA\d+|whatsapp", re.I)       # i s predponou nebo priponou od jinych programu
_OWN = ((re.compile(r"(GH|GX|GP)\d|GOPR", re.I), "GoPro"), (re.compile(r"DJI_", re.I), "DJI"))
_PHONE = re.compile(r"(IMG_|VID_|WP_|)20\d{6}_\d\d|(CIMG)\d", re.I)


def _style(name):
    """Jak zarizeni pojmenovava soubory; None = podle nazvu nic poznat nejde."""
    m = _PHONE.match(name)
    if not m:
        return None
    start = (m[1] or m[2] or "").upper()
    return "IMG_" if start == "VID_" else start


def sources(items, camera, when):
    """{id videa: nazev zarizeni}; camera(c) = zapsane zarizeni nebo None, when(c) = cas porizeni nebo None"""
    taken, out = collections.defaultdict(list), {}
    for c in items:
        at = when(c) if c["type"] == 1 else None
        if at is not None and camera(c):
            style = _style(c.get("filename") or "")
            if style is not None:
                taken[style].append((at, camera(c)))
    for rows in taken.values():
        rows.sort()
    for c in items:
        if c["type"] == 2:
            out[c["id"]] = camera(c) or _guess(c.get("filename") or "", when(c), taken)
    return out


def _guess(name, at, taken):
    if WHATSAPP.search(name):
        return "WhatsApp"
    for pattern, device in _OWN:
        if pattern.match(name):
            return device
    rows = taken.get(_style(name))
    if at is None or not rows:
        return UNKNOWN
    i = bisect.bisect(rows, (at, ""))
    near = sorted(rows[max(0, i - NEAR):i + NEAR], key=lambda r: abs(r[0] - at))[:NEAR]
    device, n = collections.Counter(d for _, d in near).most_common(1)[0]
    return device if n >= AGREE and abs(near[0][0] - at) <= FAR else UNKNOWN
