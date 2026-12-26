# -*- coding: utf-8 -*-
"""
Pomocny proces upravy fotek, spousti ho photo_edit.py v prostredi ai-env. Fotka pocitac neopusti; ze site se jen jednou
stahnou vahy modelu.

    python edit_worker.py decode zadani.json     source.heic -> source.jpg
    python edit_worker.py cut    zadani.json     source.jpg -> mask.png (bila = popredi, cerna = pozadi)
    python edit_worker.py erase  zadani.json     source.jpg a tahy stetcem -> patch_<cislo>.png (domalovana mista, jinak pruhledno)

Model BiRefNet (MIT) urcuje jen, kde je popredi. Samotne body fotky nikdy nemeni, takze lide zustanou presne takovi, jaci jsou.
Guma (sit LaMa, Apache 2.0, vypocet v erase_fill.py) meni jen body, ktere clovek zacmaral.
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


def cut(job):
    import numpy as np
    from PIL import Image
    im, _ = patched(job)
    small = np.asarray(im.resize((SIDE, SIDE), Image.Resampling.LANCZOS), np.float32) / 255
    path = base.weights("cutout", job["models"], MODEL)
    import ai_env
    base.say(phase="wait", part=0)
    with ai_env.gpu():
        import torch
        from safetensors.torch import load_file
        from cutout_model import BiRefNet
        base.say(phase="run", part=0)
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
    mask = Image.fromarray((out * 255).round().astype(np.uint8)).resize(size, Image.Resampling.LANCZOS)
    mask.save(os.path.join(job["dir"], "mask.png"), compress_level=1)
    base.say(phase="done")


if __name__ == "__main__":
    base.main({"decode": decode, "cut": cut, "erase": erase}, "Výpočet se nepovedl: {}")
