# -*- coding: utf-8 -*-
"""
Oprava a zvetseni jedne fotky na graficke karte tohoto pocitace. Spousti to photo_repair.py v prostredi ai-env,
samotna aplikace zadne knihovny nepotrebuje. Fotka pocitac neopusti; ze site se jen jednou stahnou vahy modelu.

    python repair_worker.py run  zadani.json     source.jpg -> before.jpg, after.png, after.jpg
    python repair_worker.py save zadani.json     smicha original s opravou podle sily a ulozi JPEG s datem a mistem

Modely (vsechny dovoluji i komercni pouziti):
    verna oprava      SwinIR (Apache 2.0) a SCUNet (Apache 2.0, vahy z KAIR, MIT), obe ve variante PSNR
    ostrejsi vzhled   Real-ESRGAN general-x4v3 (BSD 3-Clause)
Varianta PSNR je ucena na co nejmensi odchylku od skutecnosti. Neostre misto necha neostre, kdezto modely ucene na
"hezky vzhled" (GAN) nebo primo na obliceje si rysy domysli a z babicky udelaji nekoho jineho.
"""
import hashlib, json, os, subprocess, sys, threading, time, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = {
    "swinir": ("https://github.com/JingyunLiang/SwinIR/releases/download/v0.0/"
               "003_realSR_BSRGAN_DFO_s64w8_SwinIR-M_x4_PSNR.pth",
               "1fd8fed99684bd271db55563e4906d36459cf535446820053f7a1081d4781dc5"),
    "scunet": ("https://github.com/cszn/KAIR/releases/download/v1.0/scunet_color_real_psnr.pth",
               "fa78899ba2caec9d235a900e91d96c689da71c42029230c2028b00f09f809c2e"),
    "general": ("https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.5.0/realesr-general-x4v3.pth",
                "8dc7edb9ac80ccdc30c3a5dca6616509367f05fbc184ad95b731f05bece96292"),
}
PAD = 32        # okraj dlazdice, ktery se zahodi, aby nebyly videt svy


def say(**kw):
    print(json.dumps(kw), flush=True)


def pick_model(mode, scale):
    return "general" if mode == "sharp" else "scunet" if scale == 1 else "swinir"


def weights(name, folder, models=MODELS):
    """Cesta k vaham modelu. Poprve je stahne a overi otisk, jinak by je slo podvrhnout."""
    url, want = models[name]
    path = os.path.join(folder, os.path.basename(url))
    if os.path.exists(path):
        with open(path, "rb") as f:
            if hashlib.sha256(f.read()).hexdigest() == want:
                return path
    os.makedirs(folder, exist_ok=True)
    part, h, got = "{}.{}.part".format(path, os.getpid()), hashlib.sha256(), 0
    say(phase="download", part=0)
    try:
        with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
            total = int(r.headers.get("Content-Length") or 0)
            while True:
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                h.update(chunk)
                got += len(chunk)
                say(phase="download", part=got / total if total else 0)
        if h.hexdigest() != want:
            raise SystemExit("Stažený model nemá správný otisk")
        os.replace(part, path)
    except OSError:
        raise SystemExit("Model se nepodařilo stáhnout z internetu")
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path


# ======================= obrazek =======================
def load(job):
    """(fotka natocena spravne, puvodni EXIF, ICC profil). Fotka je v rezimu RGB, cernobila v L."""
    import io
    from PIL import Image, ImageCms, ImageOps
    Image.MAX_IMAGE_PIXELS = 200_000_000
    im = Image.open(os.path.join(job["dir"], "source.jpg"))
    exif, icc = im.getexif(), im.info.get("icc_profile")
    im = ImageOps.exif_transpose(im)
    if im.mode not in ("RGB", "L"):
        if icc and im.mode == "CMYK":
            try:
                im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)),
                                               ImageCms.createProfile("sRGB"), outputMode="RGB")
            except ImageCms.PyCMSError:
                pass
        im, icc = im.convert("RGB"), None
    turn = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}
    if job.get("rotate") in turn:       # Pillow toci proti smeru hodin, Studio po smeru
        im = im.transpose(turn[job["rotate"]])
    return im, exif, icc


def is_gray(im):
    import numpy as np
    if im.mode == "L":
        return True
    a = np.asarray(im.resize((min(256, im.width), min(256, im.height)))).astype(int)
    return bool((a.max(2) - a.min(2)).mean() < 3)


def revive(a):
    """Vrati vybledle fotce kontrast a zmirni barevny zavoj. Jen posun urovni, nic se nedokresluje."""
    import numpy as np
    small = a[::max(1, a.shape[0] // 600), ::max(1, a.shape[1] // 600)].reshape(-1, 3).astype(np.float32)
    lo, hi = np.percentile(small, 0.5, axis=0), np.percentile(small, 99.5, axis=0)
    lo, hi = .3 * lo.min() + .7 * lo, .3 * hi.max() + .7 * hi
    gain = np.clip(250 / np.maximum(hi - lo, 1), 1, 2.2)
    mid = (lo + hi) / 2         # pri omezenem zesileni zustane stred tam, kde byl
    base = np.where(gain < 2.2, 3 - lo * gain, mid - mid * gain)
    lut = np.clip(np.arange(256)[:, None] * gain + base, 0, 255).round().astype(np.uint8)
    return np.stack([lut[:, c][a[..., c]] for c in range(3)], 2)


def lighten(a):
    """Zesvetli tmava mista a svetla necha byt. Jas se nasobi podle okoli, ne po jednotlivych bodech, takze zustane
    kresba i ostre hrany (guided filter). Nic se nedokresluje."""
    import numpy as np
    from PIL import Image
    small = Image.fromarray(a).convert("L")
    k = max(1, max(small.size) / 800)
    small = small.resize((max(1, round(small.width / k)), max(1, round(small.height / k))), Image.Resampling.BOX)
    y = np.asarray(small, np.float32) / 255
    r = max(2, max(y.shape) // 25)

    def mean(v):        # prumer okoli po radcich a pak po sloupcich
        for _ in range(2):
            c = np.cumsum(np.pad(v, ((r + 1, r), (0, 0)), "edge"), 0, np.float64)
            v = ((c[2 * r + 1:] - c[:-2 * r - 1]) / (2 * r + 1)).T
        return v
    m = mean(y)
    var = mean(y * y) - m * m
    p = var / (var + .004)
    q = mean(m - p * m)
    p = mean(p)
    grow = lambda v: np.asarray(Image.fromarray(v.astype(np.float32)).resize((a.shape[1], a.shape[0]), Image.Resampling.BILINEAR))
    p, q, out = grow(p), grow(q), np.empty_like(a)
    for n in range(0, len(a), 512):         # po pruzich, at velka fotka nezabere gigabajty
        part = a[n:n + 512].astype(np.float32)
        b = np.clip(p[n:n + 512] * (part @ np.float32([.299, .587, .114])) / 255 + q[n:n + 512], 0, 1)
        w = (1 - b) ** 1.5
        gain = (w * b ** .4 + (1 - w) * b + .1) / (b + .1)      # skoro cerna zustane tmava
        out[n:n + 512] = np.clip(part * gain[..., None], 0, 255).round()
    return out


# ======================= vypocet =======================
def enlarge(model, src, scale, tile, progress):
    """Prozene obrazek modelem po dlazdicich; src i vysledek jsou uint8 pole HxWx3."""
    import numpy as np
    import torch
    H, W = src.shape[:2]
    out = np.empty((H * scale, W * scale, 3), np.uint8)
    todo = [(y, x) for y in range(0, H, tile) for x in range(0, W, tile)]
    for n, (y, x) in enumerate(todo):
        y0, x0, y1, x1 = max(0, y - PAD), max(0, x - PAD), min(H, y + tile + PAD), min(W, x + tile + PAD)
        t = torch.from_numpy(src[y0:y1, x0:x1].copy()).to(model.device).permute(2, 0, 1)[None].float() / 255
        r = model(t)
        size = ((y1 - y0) * scale, (x1 - x0) * scale)
        if r.shape[-2:] != size:
            r = torch.nn.functional.interpolate(r, size=size, mode="bicubic", antialias=True, align_corners=False)
        r = (r[0].clamp(0, 1) * 255).round().byte().permute(1, 2, 0).cpu().numpy()
        h, w = min(tile, H - y) * scale, min(tile, W - x) * scale
        a, b = (y - y0) * scale, (x - x0) * scale
        out[y * scale:y * scale + h, x * scale:x * scale + w] = r[a:a + h, b:b + w]
        progress((n + 1) / len(todo))
    return out


# Kolik pameti karty (MB) model potrebuje pro dlazdici, zmereno na RTX 5060 a zaokrouhleno nahoru. Spolehnout se
# na chybu "malo pameti" nejde: Windows misto ni presunou zbytek do RAM a vypocet je i desetkrat pomalejsi.
SWINIR_MB = ((256, 4900), (192, 3000), (128, 1700))


def free_memory(torch_mb):
    """Volna pamet karty v MB. PyTorch na Windows nevidi, co zabraly jine programy, proto se pta i ovladace."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], timeout=10,
                             stdin=subprocess.DEVNULL, capture_output=True, check=True,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        return max(1, min(torch_mb, int(out.split()[0])))
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return torch_mb


def tile_size(name, free):
    """Velikost dlazdice podle modelu a volne pameti karty v MB (0 = pocita procesor)."""
    if not free:
        return 192
    if name != "swinir":
        return 384 if free > 1500 else 192
    return next((tile for tile, need in SWINIR_MB if free >= need), 96)


def compute(job, src):
    name = pick_model(job["mode"], job["scale"])
    path = weights(name, job["models"])
    import ai_env
    say(phase="wait", part=0)
    with ai_env.gpu():
        import torch
        from spandrel import ModelLoader
        torch.set_grad_enabled(False)
        cuda = torch.cuda.is_available()
        model = ModelLoader(device="cuda" if cuda else "cpu").load_from_file(path).eval()
        tile = tile_size(name, free_memory(torch.cuda.mem_get_info()[0] >> 20) if cuda else 0)
        while True:
            try:
                out = enlarge(model, src, job["scale"], tile, lambda p: say(phase="run", part=p))
                del model               # nez kartu dostane nekdo dalsi
                torch.cuda.empty_cache()
                return out
            except torch.cuda.OutOfMemoryError:
                if tile <= 96:
                    raise SystemExit("Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.")
            torch.cuda.empty_cache()
            tile //= 2


def run(job):
    import numpy as np
    from PIL import Image
    im, _, icc = load(job)
    gray = is_gray(im)
    out = compute(job, np.asarray(im.convert("RGB")))
    if gray:
        out = np.repeat(np.asarray(Image.fromarray(out).convert("L"))[..., None], 3, 2)
    plain = False
    if job.get("revive"):
        vivid = revive(out)
        plain = bool(np.abs(vivid[::4, ::4].astype(int) - out[::4, ::4]).mean() < 2)      # nebylo co ozivovat
        out = vivid
    if job.get("lighten"):
        out = lighten(out)
    say(phase="finish", part=1)
    after = Image.fromarray(out)
    if im.mode == "L":
        after = after.convert("L")
    path = lambda n: os.path.join(job["dir"], n)
    im.save(path("before.jpg"), quality=95, subsampling=0, icc_profile=icc)
    after.save(path("after.jpg"), quality=92, icc_profile=icc)
    after.save(path("after.png"), compress_level=1)
    say(phase="done", w=after.width, h=after.height, plain=plain)


# ======================= ulozeni =======================
def tags(exif, job, size):
    """EXIF originalu pro novou kopii; co v nem chybi, doplni katalog Monumentu."""
    from PIL import Image
    new = Image.Exif()
    for k, v in exif.items():
        if k not in (0x0112, 0x8769, 0x8825, 0xA005, 0x0201, 0x0202, 0x0100, 0x0101):
            new[k] = v
    sub, gps = dict(exif.get_ifd(0x8769)), dict(exif.get_ifd(0x8825))
    sub.pop(0x927C, None)       # poznamky vyrobce maji odkazy na misto v puvodnim souboru
    sub.pop(0xA005, None)
    sub[0xA002], sub[0xA003] = size
    if job.get("taken") is not None:
        when = time.strftime("%Y:%m:%d %H:%M:%S", time.gmtime(job["taken"]))    # mistni cas zapsany jako UTC
        if sub.get(0x9003) != when:
            for k in (0x9290, 0x9291, 0x9292, 0x9010, 0x9011, 0x9012):          # zlomky a pasmo jineho casu
                sub.pop(k, None)
            sub[0x9003] = sub[0x9004] = when
    lat, lon = job.get("lat"), job.get("lon")
    if 2 not in gps and lat and lon:
        dms = lambda v: (float(int(v)), float(int(v * 60 % 60)), round(v * 3600 % 60, 3))
        gps = {0: b"\2\3\0\0", 1: "N" if lat >= 0 else "S", 2: dms(abs(lat)), 3: "E" if lon >= 0 else "W", 4: dms(abs(lon))}
    new[0x0112], new[0x0131] = 1, "Monument Studio (AI restored copy)"
    new[0x8769] = sub
    if gps:
        new[0x8825] = gps
    return new


def save(job):
    from PIL import Image
    im, exif, icc = load(job)
    after = Image.open(os.path.join(job["dir"], "after.png")).convert(im.mode)
    k = min(100, max(0, job["strength"])) / 100
    if k < 1:
        after = Image.blend(im.resize(after.size, Image.Resampling.LANCZOS), after, k)
    after.save(job["out"], "JPEG", quality=95, subsampling=0, icc_profile=icc, exif=tags(exif, job, after.size))
    say(phase="done", w=after.width, h=after.height)


def wait_for_exit(pid):
    """Vrati se, az proces s timto cislem skonci."""
    if os.name == "nt":
        import ctypes
        k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.OpenProcess.restype = ctypes.c_void_p
        k.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        handle = k.OpenProcess(0x00100000, False, pid)      # SYNCHRONIZE
        if handle:
            k.WaitForSingleObject(handle, 0xFFFFFFFF)
        return
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        except PermissionError:
            pass
        time.sleep(1)


def work(kinds):
    with open(sys.argv[2], encoding="utf-8") as f:
        job = json.load(f)

    # Kdyz aplikace skonci, nesmi vypocet zustat viset na karte. Cekat se musi na proces: vlakno, ktere by
    # cetlo stdin, na Windows navzdy zablokuje import numpy.
    def parent_gone():
        wait_for_exit(job["parent"])
        os._exit(1)
    if job.get("parent"):
        threading.Thread(target=parent_gone, daemon=True).start()
    kinds[sys.argv[1]](job)


def main(kinds=None, failed="Oprava se nepovedla: {}"):
    """Spusti ukol podle prikazove radky; chybu preda aplikaci jako zpravu."""
    try:
        work(kinds or {"run": run, "save": save})
    except SystemExit as e:
        if isinstance(e.code, str):
            say(error=e.code)
            sys.exit(1)
        raise
    except Exception as e:
        say(error=failed.format(e))
        raise


if __name__ == "__main__":
    main()
