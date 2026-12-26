# -*- coding: utf-8 -*-
"""
Pomocny proces upravy fotek, spousti ho photo_edit.py v prostredi ai-env. Fotka pocitac neopusti; ze site se jen jednou
stahnou vahy modelu.

    python edit_worker.py decode zadani.json     source.heic -> source.jpg
    python edit_worker.py cut    zadani.json     source.jpg -> mask.png (bila = popredi, cerna = pozadi)

Model BiRefNet (MIT) urcuje jen, kde je popredi. Samotne body fotky nikdy nemeni, takze lide zustanou presne takovi, jaci jsou.
"""
import os, sys

import repair_worker as base

MODEL = {"cutout": ("https://huggingface.co/ZhengPeng7/BiRefNet/resolve/ee8863f3d5a45cee9a24359528309b5b8b8ced06/model.safetensors",
                    "9ab37426bf4de0567af6b5d21b16151357149139362e6e8992021b8ce356a154")}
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


def cut(job):
    import numpy as np
    from PIL import Image
    im, _, _ = base.load(job)
    small = np.asarray(im.convert("RGB").resize((SIDE, SIDE), Image.Resampling.LANCZOS), np.float32) / 255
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
    base.main({"decode": decode, "cut": cut}, "Výpočet se nepovedl: {}")
