# -*- coding: utf-8 -*-
"""
Maly zapisovac PDF pro tisk: stranky z fotek (JPEG, jak prisly) a z textu.

Text prichazi uz vykresleny jako jednobitova maska ve vysokem rozliseni. Vypada tak presne jako v nahledu, v tiskarne
nemuze chybet pismo a na rozdil od polopruhledneho textu ho prijme i stary tiskovy stroj. Rozmery jsou v mm od leveho
horniho rohu ciste strany, spadavka je presah kolem dokola, ktery se po tisku orizne.
"""
import time, zlib

PT = 72 / 25.4


def _text(s):
    return "<FEFF" + s.encode("utf-16-be", "replace").hex() + ">"


class Pdf:
    def __init__(self, out, size, bleed=0.0, title=""):
        """out = soubor otevreny pro zapis, size = (sirka, vyska) ciste strany."""
        self.out, (self.w, self.h), self.bleed, self.title = out, size, bleed, title
        self.at, self.pages, self.pos = {}, [], 0
        self.last = 3               # 1 katalog, 2 seznam stranek, 3 popis
        self._put(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")

    def _put(self, raw):
        self.out.write(raw)
        self.pos += len(raw)

    def _object(self, head, data=None, n=None):
        if n is None:
            self.last += 1
            n = self.last
        self.at[n] = self.pos
        if data is None:
            self._put("{} 0 obj\n{}\nendobj\n".format(n, head).encode("ascii"))
        else:
            self._put("{} 0 obj\n<<{}/Length {}>>\nstream\n".format(n, head, len(data)).encode("ascii"))
            self._put(data)
            self._put(b"\nendstream\nendobj\n")
        return n

    def page(self, color, images=(), masks=()):
        """color = pozadi (r, g, b) 0..255; images = [(x, y, w, h, px, py, jpeg)]; masks = [(x, y, w, h, px, py, color, bity)]."""
        b, names, draw = self.bleed, [], []
        rgb = lambda c: "{:.3f} {:.3f} {:.3f} rg".format(*(v / 255 for v in c))
        box = lambda x, y, w, h: "{:.3f} 0 0 {:.3f} {:.3f} {:.3f} cm".format(w * PT, h * PT, (x + b) * PT, (self.h + b - y - h) * PT)
        full = (self.w + 2 * b) * PT, (self.h + 2 * b) * PT
        draw.append("{} 0 0 {:.3f} {:.3f} re f".format(rgb(color), *full))
        kinds = "/Type/XObject/Subtype/Image/Width {}/Height {}"
        for x, y, w, h, px, py, raw in images:
            n = self._object(kinds.format(px, py) + "/ColorSpace/DeviceRGB/BitsPerComponent 8/Filter/DCTDecode", raw)
            names.append(n)
            draw.append("q {} /X{} Do Q".format(box(x, y, w, h), n))
        for x, y, w, h, px, py, c, bits in masks:
            if len(bits) != (px + 7) // 8 * py:
                raise ValueError("Neplatný text stránky")
            n = self._object(kinds.format(px, py) + "/ImageMask true/BitsPerComponent 1/Decode[1 0]/Filter/FlateDecode", zlib.compress(bits, 9))
            names.append(n)
            draw.append("q {} {} /X{} Do Q".format(rgb(c), box(x, y, w, h), n))
        content = self._object("/Filter/FlateDecode", zlib.compress("\n".join(draw).encode("ascii")))
        whole = "[0 0 {:.3f} {:.3f}]".format(*full)
        trim = "[{:.3f} {:.3f} {:.3f} {:.3f}]".format(b * PT, b * PT, (self.w + b) * PT, (self.h + b) * PT)
        self.pages.append(self._object("<</Type/Page/Parent 2 0 R/MediaBox{0}/BleedBox{0}/TrimBox{1}/Resources<</XObject<<{2}>>>>/Contents {3} 0 R>>".format(
            whole, trim, "".join("/X{0} {0} 0 R".format(n) for n in names), content)))

    def finish(self):
        self._object("<</Type/Catalog/Pages 2 0 R>>", n=1)
        self._object("<</Type/Pages/Count {}/Kids[{}]>>".format(len(self.pages), " ".join("{} 0 R".format(n) for n in self.pages)), n=2)
        self._object("<</Title{}/Producer(Monument Studio)/CreationDate(D:{})>>".format(_text(self.title), time.strftime("%Y%m%d%H%M%S")), n=3)
        start = self.pos
        rows = "".join("{:010} 00000 n \n".format(self.at[n]) for n in range(1, self.last + 1))
        self._put("xref\n0 {0}\n0000000000 65535 f \n{1}trailer\n<</Size {0}/Root 1 0 R/Info 3 0 R>>\nstartxref\n{2}\n%%EOF\n".format(
            self.last + 1, rows, start).encode("ascii"))
