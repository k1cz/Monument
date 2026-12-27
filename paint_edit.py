# -*- coding: utf-8 -*-
"""
AI malovani: co clovek na fotku nahrubo namaloval, to se nahradi skutecnou veci. Spousti ho edit_worker.py v ai-env,
fotka pocitac neopusti.

Maluje stejny model jako u upravy textem (FLUX.2 klein 4B, text_edit.py). Dostane jen vyrez kolem malby, aby vec vysla
ostre i na velke fotce. Prekresli ho ale cely, proto se z vysledku bere jen malba a jeji nejblizsi okoli, kde se neco
opravdu zmenilo (vec presahla malbu, vrhla stin). Vsechno ostatni jsou presne body puvodni fotky.
"""
import re

from PIL import Image, ImageChops, ImageDraw, ImageFilter

AROUND = .7         # kolik okoli malby model vidi, v nasobcich jeji delsi strany
LEAST = .45         # vyrez ma aspon takovy podil kratsi strany fotky, jinak by model nepoznal, na co se diva
CLEAR = 1_000_000   # mensi vyrez se modelu zvetsi, na malem obrazku kresli hur
WORK = 768          # delsi strana, na ktere se pocita prechod mezi malbou a fotkou
REACH = .16         # o kolik smi vec malbu presahnout, v podilu delsi strany malby
LOW = 14            # mensi rozdil jasu nebo barvy znamena tutez fotku
DARKEST = .35       # nejtmavsi stin, ktery vec vrhne na puvodni fotku
NAMES = (("white", 255, 255, 255), ("black", 17, 17, 17), ("gray", 138, 141, 149), ("red", 229, 57, 53), ("orange", 251, 140, 0),
         ("yellow", 253, 216, 53), ("green", 67, 160, 71), ("dark green", 20, 80, 30), ("blue", 30, 136, 229), ("dark blue", 20, 40, 120),
         ("purple", 142, 36, 170), ("pink", 244, 143, 177), ("brown", 109, 76, 65), ("beige", 224, 172, 132), ("turquoise", 40, 190, 190))

OTHER = re.compile(r"\b(beard|m(o?u)stache|whisker|hair|umbrella)")     # tohle neni obleceni, i kdyz to jazykovy model tvrdi
# holy popis tela namalovaneho na cloveka je svlekani, i kdyz v nem zadne sloveso neni
BODY = re.compile(r"\b(bradavk|nipple|genital|penis|vagin|zadek|zadnic|buttock)|^((hol[ayeo]|bare|naked) \w+|prsa|nadra|poprsi|breasts?|boobs|kuze|skin|telo|body)$")
ADD = "Přidej do fotky: {}"
ASK = ("{} Turn it into a real, photorealistic one: same place, same size and same shape as the painting, painted colors kept ({}), "
       "with correct perspective, light, shadows and reflections of this photo, sharp like the rest of the photo. "
       "No brush strokes or flat paint may remain. Everything else in the photo stays exactly the same.")
NAMED = "Someone roughly painted this over the photo with a brush: {}."
BLIND = "The crude childish drawing over the photo depicts some real object. Recognize it and replace the drawing with that object."


def color(text):
    return tuple(int(text[i:i + 2], 16) for i in (1, 3, 5))


def layer(size, strokes):
    """Malba jako pruhledny obrazek. Tah s barvou maluje, bez barvy predchozi malbu gumuje."""
    w, h = size
    out, cover = Image.new("RGB", size), Image.new("L", size)
    paint, where = ImageDraw.Draw(out), ImageDraw.Draw(cover)
    for s in strokes:
        r, pts = max(.75, s["r"] * max(size)), [(x * w - .5, y * h - .5) for x, y in s["p"]]
        for d, fill in ((paint, color(s["c"])), (where, 255)) if s["c"] else ((where, 0),):
            if len(pts) > 1:
                d.line(pts, fill=fill, width=max(1, round(2 * r)))
            for x, y in pts:
                d.ellipse((x - r, y - r, x + r, y + r), fill=fill)
    out.putalpha(cover)
    return out


def view(size, box):
    """Vyrez fotky, ktery model dostane: malba s okolim, posunuty dovnitr fotky."""
    long = max(box[2] - box[0], box[3] - box[1])
    out = []
    for a, b, n in ((box[0], box[2], size[0]), (box[1], box[3], size[1])):
        want = min(n, round(max(b - a + 2 * AROUND * long, LEAST * min(size))))
        start = min(max(0, (a + b - want) // 2), n - want)
        out.append((start, start + want))
    return out[0][0], out[1][0], out[0][1], out[1][1]


def shades(strokes):
    """Barvy malby slovy, od nejpouzivanejsi; bez toho si model barvu vymysli."""
    used = {}
    for s in strokes:
        if s["c"]:
            c = color(s["c"])
            name = min(NAMES, key=lambda n: sum((a - b) ** 2 for a, b in zip(n[1:], c)))[0]
            used[name] = used.get(name, 0) + s["r"] * (len(s["p"]) + 5)
    return ", ".join(sorted(used, key=used.get, reverse=True)[:4])


def grow(mask, r):
    """Rozsiri bile misto o r bodu do kruhu; MaxFilter dela ctverec, po malych krocich s rozmazanim to nevadi."""
    while r > 0:
        n = min(r, 4)
        mask, r = mask.filter(ImageFilter.MaxFilter(2 * n + 1)), r - n
    return mask


def filled(cover):
    """Malba i s vnitrkem: kdo nakresli jen obrys, mysli celou vec."""
    big = Image.new("L", (cover.width + 2, cover.height + 2))
    big.paste(cover.point(lambda v: 255 * (v > 127)), (1, 1))
    ImageDraw.floodfill(big, (0, 0), 128)
    return big.crop((1, 1, big.width - 1, big.height - 1)).point(lambda v: 255 * (v != 128))


def smooth(v, r):
    """Rozmaze pole klouzavym prumerem o polomeru r, dvakrat po sobe."""
    import numpy as np
    for _ in range(2):
        for _ in range(2):          # radky, pak sloupce
            c = np.cumsum(np.pad(v, ((r + 1, r), (0, 0)), mode="edge"), 0, dtype=np.float64)
            v = ((c[2 * r + 1:] - c[:-2 * r - 1]) / (2 * r + 1)).T
    return v


def match(old, new, cover):
    """Srovna barvy a kontrast, ktere model posunul v celem vyrezu, podle mist dal od malby (cover = pole, kde se neporovnava)."""
    import numpy as np
    size = max(1, old.width // 8), max(1, old.height // 8)     # jen hrube plochy, ostrost do toho nema mluvit
    a, b = (np.asarray(im.resize(size, Image.Resampling.BOX), np.float32) for im in (old, new))
    far = np.asarray(Image.fromarray(cover).resize(size, Image.Resampling.BOX)) == 0
    if far.sum() < 200:
        return new
    out = []
    for n, c in enumerate(new.split()):
        x, y = b[..., n][far], a[..., n][far]
        k = min(1.25, max(.7, float((((x - x.mean()) * (y - y.mean())).mean() + 25) / (x.var() + 25))))
        q = float(y.mean() - k * x.mean())
        out.append(c.point([max(0, min(255, round(k * v + q))) for v in range(256)]))
    return Image.merge("RGB", out)


def join(old, new, cover):
    """Slozi vysledek: (obrazek, kde se lisi od puvodni fotky). old = vyrez bez malby, new = co nakreslil model, cover = malba.

    Novy obrazek se bere v malbe a tam, kde z ni vec presahla. Stin kolem ni jen ztmavi puvodni body, takze oblicej pod
    namalovanym kloboukem zustane tim samym oblicejem."""
    import numpy as np
    k = min(1, WORK / max(old.size))
    size = max(1, round(old.width * k)), max(1, round(old.height * k))
    core = filled(cover.resize(size, Image.Resampling.BOX))
    box = core.getbbox()
    long = max(box[2] - box[0], box[3] - box[1])
    reach = max(4, round(REACH * long))
    wide = grow(core, 2 * reach)
    new = match(old, new, np.asarray(wide.resize(old.size, Image.Resampling.NEAREST)))
    a, b = (np.asarray(im.resize(size, Image.Resampling.BOX).filter(ImageFilter.GaussianBlur(2)), np.float32) for im in (old, new))
    diff = np.abs(a - b).max(-1)
    far = np.asarray(wide) == 0
    # kde model celou fotku doostril nebo prekreslil, je rozdil vsude; za novou vec se bere az to, co z toho vycniva
    low = max(LOW, 1.3 * float(np.quantile(diff[far], .95))) if far.sum() > 200 else LOW
    seen = Image.fromarray((np.clip((diff - low) / (1.5 * low), 0, 1) * 255).astype(np.uint8))
    # jen to, co s malbou souvisi; oko pod kloboukem model taky nakreslil jinak, ale s kloboukem nesouvisi
    part, solid = grow(core, 2), ImageChops.lighter(core, seen.point(lambda v: 255 * (v > 90)))
    for _ in range(reach // 2):
        part = ImageChops.lighter(part, ImageChops.darker(grow(part, 2), solid))
    seen = ImageChops.darker(grow(seen, 2), grow(part, 3))
    near = grow(core, reach).filter(ImageFilter.GaussianBlur(reach / 3))
    # u malby samotne se bere nova verze vzdy, jinak by po ni zustaly skvrny
    thing = ImageChops.lighter(ImageChops.darker(seen, near), grow(core, 3)).filter(ImageFilter.GaussianBlur(1.5))

    la, lb = (np.asarray(im.resize(size, Image.Resampling.BOX).convert("L"), np.float32) for im in (old, new))
    out = 1 - np.asarray(grow(thing, 3), np.float32) / 255 + 1e-3        # do stinu se nesmi zapocitat vec sama
    r = max(2, round(.02 * long))
    ratio = smooth(np.minimum(lb + 8, la + 8) * out, r) / smooth((la + 8) * out, r)
    ratio = np.clip((ratio - DARKEST) / (.92 - DARKEST), 0, 1) * (1 - DARKEST) + DARKEST       # drobne rozdily stin nejsou
    fade = np.asarray(wide.filter(ImageFilter.GaussianBlur(.7 * reach)), np.float32) / 255
    shade = Image.fromarray(((1 - (1 - ratio) * fade) * 255).round().astype(np.uint8))

    big = lambda im: im.resize(old.size, Image.Resampling.BICUBIC)
    thing, shade = big(thing), big(shade)
    dark = ImageChops.multiply(old, Image.merge("RGB", [shade] * 3))
    mask = ImageChops.lighter(thing, shade.point(lambda v: 255 * (v < 253))).point(lambda v: 255 * (v > 0))
    return Image.composite(new, dark, thing), mask


def draw(old, ink, colors, text, folder, seed, say, child):
    """Vyrez fotky, na kterem je misto malby skutecna vec; stejne velky jako old. child() rekne, jestli je na fotce dite."""
    import text_edit
    sketch = old.copy()
    sketch.paste(ink.convert("RGB"), (0, 0), ink.getchannel("A"))
    k = (CLEAR / (old.width * old.height)) ** .5
    if k > 1:
        sketch = sketch.resize((round(old.width * k), round(old.height * k)), Image.Resampling.BICUBIC)
    second = text_edit.english(text, folder) if text else ""

    def brief(reader):
        if not text:
            return ASK.format(BLIND, colors)
        if BODY.search(text_edit.plain(text)) or BODY.search(text_edit.plain(second)):
            raise SystemExit(text_edit.NO_NAKED)
        no, clothes = text_edit.refuse(ADD.format(text), "Add this to the photo: " + second, reader.yes)
        if no:
            raise SystemExit(no)
        said = text_edit.plain(second)
        if clothes and not (len(said.split()) < 4 and OTHER.search(said) and not re.search(text_edit.CLOTHES, said)) and child():
            raise SystemExit(text_edit.NO_CHILD)
        name = text if text_edit.plain(second) == text_edit.plain(text) else "{} ({})".format(second, text)
        return ASK.format(NAMED.format(name), colors)
    return text_edit.paint(sketch, brief, folder, seed, say).resize(old.size, Image.Resampling.LANCZOS)
