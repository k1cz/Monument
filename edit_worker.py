# -*- coding: utf-8 -*-
"""
Pomocny proces upravy fotek, spousti ho photo_edit.py v prostredi ai-env. Fotka pocitac neopusti; ze site se jen jednou
stahnou vahy modelu.

    python edit_worker.py decode zadani.json     source.heic -> source.jpg
    python edit_worker.py cut    zadani.json     source.jpg -> mask.png (bila = popredi, cerna = pozadi)
    python edit_worker.py erase  zadani.json     source.jpg a tahy stetcem -> patch_<cislo>.png (domalovana mista, jinak pruhledno)
    python edit_worker.py stamps zadani.json     source.jpg -> tahy gumy pres razitko telefonu nebo vypalene datum
    python edit_worker.py redraw zadani.json     source.jpg a zadani slovy -> patch_<cislo>.png (cela fotka, pripadne bez popredi)
    python edit_worker.py color  zadani.json     cernobila source.jpg -> patch_<cislo>.png (cela fotka v barvach)
    python edit_worker.py paint  zadani.json     source.jpg a hruba malba -> patch_<cislo>.png (skutecna vec misto malby)

Model BiRefNet (MIT) urcuje jen, kde je popredi. Samotne body fotky nikdy nemeni, takze lide zustanou presne takovi, jaci jsou.
Guma (sit LaMa, Apache 2.0, vypocet v erase_fill.py) meni jen body, ktere clovek zacmaral.
Uprava textem (FLUX.2 klein 4B, Apache 2.0, text_edit.py) prekresluje celou fotku; popredi pri ni muze zustat z originalu.
Kolorovani (colorize.py) bere ze stejneho modelu jen barvy, jas kazdeho bodu zustava z originalu.
Malovani (paint_edit.py) necha stejny model nahradit hrubou malbu skutecnou veci; dal od malby zustavaji body originalu.
"""
import os, sys

import repair_worker as base

MODEL = {"cutout": ("https://huggingface.co/ZhengPeng7/BiRefNet/resolve/ee8863f3d5a45cee9a24359528309b5b8b8ced06/model.safetensors",
                    "9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154"),
         # tytez vahy jako big-lama od autoru (huggingface.co/smartywu/big-lama), jen v bezpecnem formatu bez pickle
         "lama": ("https://huggingface.co/AEmotionStudio/lama-inpainting/resolve/d194c0932b1b022f0e34b9e574dc25e24db27c27/big-lama.safetensors",
                  "12cb5eb5d515400f262b48d4e7c1994183e170aedb4b86699d9a55b770038e16")}
SIDE = 1024         # na teto velikosti se model ucil; jina dava horsi masky
MASK = 2048         # delsi strana ulozene masky
NEED_MB = 4000      # model v polovicni presnosti zabere asi 3,5 GB; s mensi volnou pameti pocita procesor


def decode(job):
    import pi_heif
    from PIL import Image, ImageOps
    pi_heif.register_heif_opener()
    Image.MAX_IMAGE_PIXELS = 200_000_000
    with Image.open(os.path.join(job["dir"], "source.heic")) as im:
        exif, icc = im.getexif(), im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im).convert("RGB")
    if 0x0112 in exif:
        exif[0x0112] = 1
    im.save(os.path.join(job["dir"], "source.jpg"), "JPEG", quality=97, subsampling=0, icc_profile=icc, exif=exif)
    base.say(phase="done")


def patched(job):
    """(fotka po predchozich mazanich, ICC profil)"""
    from PIL import Image
    im, _, icc = base.load(job)
    im, icc = im.convert("RGB"), icc if im.mode == "RGB" else None
    for p in job.get("after", ()):
        with Image.open(os.path.join(job["dir"], "patch_{}.png".format(p["id"]))) as patch:
            im.paste(patch.convert("RGB"), (p["x"], p["y"]), patch.getchannel("A"))
    return im, icc


def brushed(size, strokes):
    """Zacmarana mista jako pole True/False; tahy maji souradnice v podilech stran a polomer v podilu delsi strany."""
    import numpy as np
    from PIL import Image, ImageDraw
    w, h = size
    im = Image.new("L", size)
    d = ImageDraw.Draw(im)
    for s in strokes:
        r, pts = max(.75, s["r"] * max(size)), [(x * w - .5, y * h - .5) for x, y in s["p"]]
        if len(pts) > 1:
            d.line(pts, fill=255, width=max(1, round(2 * r)))
        for x, y in pts:
            d.ellipse((x - r, y - r, x + r, y + r), fill=255)
    return np.asarray(im) > 0


def erase(job):
    import numpy as np
    from PIL import Image
    im, icc = patched(job)
    hole = brushed(im.size, job["strokes"])
    if not hole.any():
        raise SystemExit("Nejdřív začmárej, co má zmizet")
    if hole.mean() > .6:
        raise SystemExit("Začmárané je skoro všechno, není podle čeho domalovat zbytek")
    path = base.weights("lama", job["models"], MODEL)
    import ai_env
    base.say(phase="wait", part=0)
    with ai_env.gpu():
        import torch
        from safetensors.torch import load_file
        from spandrel import ModelLoader
        import erase_fill
        base.say(phase="run", part=0)
        torch.set_grad_enabled(False)
        # sit ma ve jmenech vah o jednu uroven vic, nez ceka spandrel
        weights = {k.removeprefix("model."): v for k, v in load_file(path).items()}
        photo = np.asarray(im)

        def run(device):
            model = ModelLoader(device=device).load_from_state_dict(weights).eval()
            return erase_fill.fill(photo, hole, model, lambda p: base.say(phase="run", part=p))
        out = None
        if torch.cuda.is_available() and base.free_memory(torch.cuda.mem_get_info()[0] >> 20) >= erase_fill.memory(hole):
            try:
                out = run("cuda")
            except torch.cuda.OutOfMemoryError:
                pass
            torch.cuda.empty_cache()
        if out is None:
            out = run("cpu")
    ys, xs = np.nonzero(hole.any(1))[0], np.nonzero(hole.any(0))[0]
    x, y, x1, y1 = int(xs[0]), int(ys[0]), int(xs[-1]) + 1, int(ys[-1]) + 1
    patch = np.dstack((out, hole * np.uint8(255)))[y:y1, x:x1] * hole[y:y1, x:x1, None]
    Image.fromarray(patch).save(os.path.join(job["dir"], "patch_{}.png".format(job["id"])), compress_level=1, icc_profile=icc)
    base.say(phase="done", x=x, y=y, w=x1 - x, h=y1 - y, W=im.width, H=im.height)


def stamps(job):
    """Cte procesor, na kartu se neceka."""
    import stamp_find
    im, _ = patched(job)
    base.say(phase="run", part=0)
    base.say(phase="done", **stamp_find.find(im))


def foreground(im, path):
    """Maska popredi (bila = popredi, delsi strana nejvys MASK). Vola se uvnitr ai_env.gpu()."""
    import numpy as np
    import torch
    from PIL import Image
    from safetensors.torch import load_file
    from cutout_model import BiRefNet
    small = np.asarray(im.resize((SIDE, SIDE), Image.Resampling.LANCZOS), np.float32) / 255
    torch.set_grad_enabled(False)
    fast = torch.cuda.is_available() and base.free_memory(torch.cuda.mem_get_info()[0] >> 20) >= NEED_MB
    x = torch.from_numpy((small - np.float32([.485, .456, .406])) / np.float32([.229, .224, .225])).permute(2, 0, 1)[None]

    def run(device, kind):
        model = BiRefNet().load(load_file(path)).eval().to(device, kind)
        return model(x.to(device, kind))[0, 0].float().cpu().numpy()
    out = None
    if fast:
        try:
            out = run("cuda", torch.float16)
        except torch.cuda.OutOfMemoryError:
            pass
        torch.cuda.empty_cache()
    if out is None or not np.isfinite(out).all():
        out = run("cpu", torch.float32)
    k = min(1, MASK / max(im.size))
    size = max(1, round(im.width * k)), max(1, round(im.height * k))
    return Image.fromarray((out * 255).round().astype(np.uint8)).resize(size, Image.Resampling.LANCZOS)


def cut(job):
    im, _ = patched(job)
    path = base.weights("cutout", job["models"], MODEL)
    import ai_env
    base.say(phase="wait", part=0)
    with ai_env.gpu():
        base.say(phase="run", part=0)
        mask = foreground(im, path)
    mask.save(os.path.join(job["dir"], "mask.png"), compress_level=1)
    base.say(phase="done")


def redraw(job):
    import gc
    import torch
    from PIL import Image, ImageFilter
    import ai_env
    import text_edit
    im, icc = patched(job)
    keep, seed = bool(job["keep"]), int(job["seed"])
    path = base.weights("cutout", job["models"], MODEL) if keep else None
    other = None
    if job.get("model") == "qwen":
        import qwen_edit
        qwen_edit.fetch(ai_env.MODEL_DIR)
        text_edit.fetch(os.path.join(ai_env.MODEL_DIR, "textedit"), text_edit.checks())
        other = lambda ask: qwen_edit.paint(im, ask, ai_env.MODEL_DIR, seed, base.say, job["dir"])
    else:
        text_edit.fetch(os.path.join(ai_env.MODEL_DIR, "textedit"))
    base.say(phase="wait", part=0)

    def wear():         # kdyz lide zustavaji z originalu, obleceni se zmenit nemuze
        if not keep and text_edit.child(im, ai_env.MODEL_DIR):
            raise SystemExit(text_edit.NO_CHILD)
    with ai_env.gpu():
        base.say(phase="run", part=0)
        bare = text_edit.naked(im, ai_env.MODEL_DIR) >= text_edit.NAKED
        if bare and not keep:
            raise SystemExit("Lidé na fotce jsou málo oblečení, překreslit je neumím. Zapni Nechat lidi a popředí, jak jsou.")
        out = text_edit.draw(im, job["text"], ai_env.MODEL_DIR, seed, base.say, wear, other).resize(im.size, Image.Resampling.LANCZOS)
        gc.collect()
        torch.cuda.empty_cache()        # jinak by na popredi nezbyla pamet a pocital by ho procesor
        if keep:
            # o par bodu uzsi popredi: okraj a vlasy se vezmou z noveho obrazku, jinak by na nich zustal lem puvodniho pozadi
            mask = foreground(im, path)
            r = max(1, round(max(mask.size) / 340))
            mask = mask.filter(ImageFilter.MinFilter(2 * r + 1)).filter(ImageFilter.GaussianBlur(r)).resize(im.size, Image.Resampling.BILINEAR)
            look = Image.composite(im, out, mask)
            out.putalpha(mask.point(lambda v: 255 - v))
        else:
            look = out
        if not bare and text_edit.naked(look, ai_env.MODEL_DIR) >= text_edit.NAKED:
            raise SystemExit(text_edit.NO_NAKED)
    whole(job, out, icc)


def whole(job, out, icc):
    """Ulozi zaplatu pres celou fotku."""
    out.convert("RGBA").save(os.path.join(job["dir"], "patch_{}.png".format(job["id"])), compress_level=1, icc_profile=icc)
    base.say(phase="done", x=0, y=0, w=out.width, h=out.height, W=out.width, H=out.height, **({"small": True} if out.info.get("small") else {}))


def color(job):
    """Kontroly z upravy textem tu nejsou potreba: zadani je pevne a kresba (tela, obleceni) zustava z originalu."""
    import ai_env
    import colorize
    import text_edit
    im, icc = patched(job)
    text_edit.fetch(os.path.join(ai_env.MODEL_DIR, "textedit"))
    base.say(phase="wait", part=0)
    with ai_env.gpu():
        base.say(phase="run", part=0)
        out = colorize.draw(im, ai_env.MODEL_DIR, int(job["seed"]), base.say)
    whole(job, out, icc)


def paint(job):
    """Kontroly jsou stejne jako u upravy textem, jen se tykaji mista kolem malby."""
    import torch
    import ai_env
    import paint_edit
    import text_edit
    im, icc = patched(job)
    ink = paint_edit.layer(im.size, job["strokes"])
    where = ink.getchannel("A").getbbox()
    if not where:
        raise SystemExit("Nejdřív něco namaluj")
    text, box = job["text"], paint_edit.view(im.size, where)
    old, ink = im.crop(box), ink.crop(box)
    text_edit.fetch(os.path.join(ai_env.MODEL_DIR, "textedit"))
    base.say(phase="wait", part=0)

    def child():        # dite nemusi byt ve vyrezu poznat, proto i cela fotka
        return any(text_edit.child(p, ai_env.MODEL_DIR) for p in (im, old))
    with ai_env.gpu():
        base.say(phase="run", part=0)
        if text_edit.naked(old, ai_env.MODEL_DIR) >= text_edit.NAKED:
            raise SystemExit("Lidé v místě malby jsou málo oblečení, tady to proměnit neumím.")
        if not text and child():        # beze slov neni jak poznat, jestli malba neni obleceni
            raise SystemExit("Napiš, co jsi namaloval. Na fotce je nejspíš dítě a bez popisu to neudělám.")
        new = paint_edit.draw(old, ink, paint_edit.shades(job["strokes"]), text, ai_env.MODEL_DIR, int(job["seed"]), base.say, child)
        small = new.info.get("small")      # kvuli pameti karty kreslil model mensi obrazek
        torch.cuda.empty_cache()
        new, mask = paint_edit.join(old, new, ink.getchannel("A"))
        if text_edit.naked(new, ai_env.MODEL_DIR) >= text_edit.NAKED:
            raise SystemExit(text_edit.NO_NAKED)
    x, y, x1, y1 = mask.getbbox()
    new.putalpha(mask)
    new.crop((x, y, x1, y1)).save(os.path.join(job["dir"], "patch_{}.png".format(job["id"])), compress_level=1, icc_profile=icc)
    base.say(phase="done", x=box[0] + x, y=box[1] + y, w=x1 - x, h=y1 - y, W=im.width, H=im.height, **({"small": True} if small else {}))


if __name__ == "__main__":
    base.main({"decode": decode, "cut": cut, "erase": erase, "stamps": stamps, "redraw": redraw, "color": color, "paint": paint}, "Výpočet se nepovedl: {}")
