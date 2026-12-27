# -*- coding: utf-8 -*-
"""
Kolorovani stare cernobile fotky. Spousti ho edit_worker.py v ai-env, fotka pocitac neopusti.

Barvy vymysli stejny model jako u upravy textem (FLUX.2 klein 4B, text_edit.py), zadani je ale pevne. Model fotku kresli
celou znovu, z jeho obrazku se proto berou JEN barvy. Jas kazdeho bodu zustane z puvodni fotky, takze obliceje, obleceni,
zrno i drobne detaily jsou presne ty puvodni. Zazloutly nebo hnedy skan se nejdriv prevede na sedou, jinak by zavoj
zustal pod barvami.
"""
ASK = ("Colorize this old black and white photograph. Realistic, muted, natural colors like a real color photo of that time, "
       "natural skin tones. Change only the color: every person, face, object, the light, scratches, stains and the composition "
       "stay exactly the same. Color the picture up to its edges, do not add any border or frame.")
ROWS = 512          # po tolika radcich se fotka sklada, at velky skan nezabere gigabajty

WHITE = .950456, 1, 1.088754
XYZ = (.412453, .357580, .180423), (.212671, .715160, .072169), (.019334, .119193, .950227)


def gray(im):
    return im if im.mode == "L" else im.convert("L")


def light(v):
    """Svetlost L prostoru Lab pro sedou 0 az 255."""
    import numpy as np
    c = np.arange(256, dtype=np.float32) / 255
    y = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    return np.where(y > .008856, 116 * np.cbrt(y) - 16, 903.3 * y).astype(np.float32)[v]


def lab(im):
    """Obrazek jako slozky L, a, b prostoru Lab."""
    import numpy as np
    c = np.asarray(im.convert("RGB"), np.float32) / 255
    c = np.where(c <= .04045, c / 12.92, ((c + .055) / 1.055) ** 2.4)
    x = c @ (np.float32(XYZ).T / np.float32(WHITE))
    f = np.where(x > .008856, np.cbrt(x), 7.787 * x + 16 / 116)
    return 116 * f[..., 1] - 16, 500 * (f[..., 0] - f[..., 1]), 200 * (f[..., 1] - f[..., 2])


def join(old, new):
    """Jas z puvodni fotky old, barvy z obrazku new, ktery muze byt mensi. Kde je puvodni fotka tmavsi, nez jak ji model
    nakreslil, barva ve stejnem pomeru zeslabne; jinak by stiny a obliceje ve stinu krive svitily."""
    import numpy as np
    from PIL import Image
    old = gray(old)
    bright, a, b = (np.asarray(Image.fromarray(v.astype(np.float32)).resize(old.size, Image.Resampling.BICUBIC)) for v in lab(new))
    v, out = np.asarray(old), np.empty((old.height, old.width, 3), np.uint8)
    back = np.linalg.inv(np.float32(XYZ)).T.astype(np.float32)
    for n in range(0, old.height, ROWS):
        s = slice(n, n + ROWS)
        now = light(v[s])
        k, y = np.clip(now / np.maximum(bright[s], 1), 0, 1), (now + 16) / 116
        f = np.stack((y + k * a[s] / 500, y, y - k * b[s] / 200), -1)
        x = np.where(f > .206893, f ** 3, (f - 16 / 116) / 7.787) * np.float32(WHITE)
        c = np.clip(x @ back, 0, 1)
        out[s] = (np.where(c <= .0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - .055) * 255).round()
    return Image.fromarray(out)


def draw(im, folder, seed, say):
    """Fotka v barvach, stejne velka jako puvodni."""
    from PIL import ImageOps
    import text_edit
    old = gray(im)
    # vybledly skan dostane model s plnym kontrastem, jinak barvy sotva naznaci; do vysledku jde puvodni jas
    clear = ImageOps.autocontrast(old, cutoff=.5).convert("RGB")
    new = text_edit.paint(clear, lambda reader: ASK, folder, seed, say)
    out = join(old, new)
    out.info.update(new.info)
    return out
