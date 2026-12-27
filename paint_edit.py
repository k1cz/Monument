# -*- coding: utf-8 -*-
"""
AI malovani: co clovek na fotku nahrubo namaloval, to se nahradi skutecnou veci. Spousti ho edit_worker.py v ai-env,
fotka pocitac neopusti.

Maluje stejny model jako u upravy textem (FLUX.2 klein 4B, text_edit.py). Dostane jen vyrez kolem malby, aby vec vysla
ostre i na velke fotce. Prekresli ho ale cely, proto se z vysledku bere jen malba a jeji nejblizsi okoli, kde se neco
opravdu zmenilo (vec presahla malbu, vrhla stin). Vsechno ostatni jsou presne body puvodni fotky.
"""
from PIL import Image, ImageChops, ImageDraw, ImageFilter

AROUND = .7         # kolik okoli malby model vidi, v nasobcich jeji delsi strany
LEAST = .45         # vyrez ma aspon takovy podil kratsi strany fotky, jinak by model nepoznal, na co se diva
CLEAR = 1_000_000   # mensi vyrez se modelu zvetsi, na malem obrazku kresli hur
WORK = 768          # delsi strana, na ktere se pocita prechod mezi malbou a fotkou
REACH = .16         # o kolik smi vec malbu presahnout, v podilu delsi strany malby
SAME = 14, 40       # rozdil jasu nebo barvy: do prvniho cisla jde o tutez fotku, od druheho o novou vec

ADD = "Přidej do fotky: {}"
ASK = ("{} Turn it into a real, photorealistic one: same place, same size, same shape and similar colors as the painting, "
       "with correct perspective, light, shadows and reflections of this photo, sharp like the rest of the photo. "
       "No brush strokes or flat paint may remain. Everything else in the photo stays exactly the same.")
NAMED = "Someone roughly painted this over the photo with a brush: {}."
BLIND = "Someone roughly painted a thing over the photo with a brush in flat colors."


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


def blend(old, new, cover):
    """Kde se ma vzit nova vec (bila) a kde zustat fotka; old = fotka bez malby, vsechny tri obrazky stejne velke."""
    k = min(1, WORK / max(old.size))
    size = max(1, round(old.width * k)), max(1, round(old.height * k))
    old, new, cover = (im.resize(size, Image.Resampling.BOX) for im in (old, new, cover))
    core = filled(cover)
    box = core.getbbox()
    reach = max(4, round(REACH * max(box[2] - box[0], box[3] - box[1])))
    soft = ImageFilter.GaussianBlur(3)
    diff = ImageChops.difference(old.filter(soft), new.filter(soft))
    r, g, b = diff.split()
    low, high = SAME
    changed = ImageChops.lighter(ImageChops.lighter(r, g), b).point(lambda v: max(0, min(255, round(255 * (v - low) / (high - low)))))
    near = grow(core, reach).filter(ImageFilter.GaussianBlur(reach / 3))
    # u malby samotne se bere nova verze vzdy, jinak by po ni zustaly skvrny
    return ImageChops.lighter(ImageChops.darker(grow(changed, 2), near), grow(core, 3)).filter(ImageFilter.GaussianBlur(1.5))


def match(old, new, mask):
    """Srovna drobny posun barev, ktery model udela v celem obrazku, podle mist, kde se nic nemenilo."""
    from PIL import ImageStat
    same = mask.point(lambda v: 255 * (v < 8)).resize(old.size, Image.Resampling.NEAREST)
    if ImageStat.Stat(same).mean[0] < 25:
        return new
    a, b = ImageStat.Stat(old, same).mean, ImageStat.Stat(new, same).mean
    shift = [max(-12, min(12, x - y)) for x, y in zip(a, b)]
    return Image.merge("RGB", [c.point(lambda v, s=s: max(0, min(255, round(v + s)))) for c, s in zip(new.split(), shift)])


def draw(old, ink, text, folder, seed, say, child):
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
            return ASK.format(BLIND)
        no, clothes = text_edit.refuse(ADD.format(text), "Add this to the photo: " + second, reader.yes)
        if no:
            raise SystemExit(no)
        if clothes and child():
            raise SystemExit(text_edit.NO_CHILD)
        name = text if text_edit.plain(second) == text_edit.plain(text) else "{} ({})".format(second, text)
        return ASK.format(NAMED.format(name))
    return text_edit.paint(sketch, brief, folder, seed, say).resize(old.size, Image.Resampling.LANCZOS)
