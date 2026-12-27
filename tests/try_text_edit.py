"""Rucni zkouska upravy textem na skutecne karte: verejne fotky, cas a pamet. Neni to unittest, spousti se v ai-env.

    ai-env\\Scripts\\python.exe tests\\try_text_edit.py SLOZKA_VYSLEDKU [HLAVNI_SLOZKA_STUDIA]

Druhy parametr je Studio, jehoz zamek na kartu se ma pouzit, kdyz zkouska bezi z jine slozky.
"""
import os
import subprocess
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ai_env               # noqa: E402
import edit_worker          # noqa: E402
import qwen_edit            # noqa: E402
import repair_worker        # noqa: E402
import text_edit            # noqa: E402

PHOTOS = {"zeny": "b323df325fa99954", "turisti": "bf5d9fdef70c9334"}       # Open Images, CC BY
WINTER = "Udělej z toho zimu, všude leží sníh"
SIZES = text_edit.SIZES
# fotka, zadani (None = kolorovat), okoli, velikosti ke zkouseni, kolik MB karty nechat volnych (ostatni zabere druhy proces)
RUNS = (("turisti", WINTER, True, SIZES[:1], 0), ("turisti", WINTER, True, ((SIZES[1][0], 0),), 0), ("turisti", WINTER, True, ((SIZES[2][0], 0),), 0),
        ("zeny", None, False, SIZES, 0), ("zeny", "Převeď to na akvarel", False, SIZES, 0),
        ("turisti", WINTER, True, SIZES, 3000), ("turisti", WINTER, True, SIZES, 2300), ("zeny", None, False, SIZES, 1600))
# porovnani obou modelu: python tests\\try_text_edit.py SLOZKA STUDIO modely
PAIRS = (("turisti", WINTER, False), ("turisti", WINTER, True), ("zeny", "Převeď to na akvarel", False), ("zeny", "Obleč je jako piráty", False),
         ("turisti", "Přidej do pozadí jezero", False), ("turisti", "Odstraň muže vlevo", False), ("zeny", "Dej ženě vlevo červený klobouk", False))
BOTH = [(*p, SIZES, 0, m) for p in PAIRS for m in ("flux", "qwen")] + [("turisti", WINTER, False, SIZES, 2500, "qwen"),
                                                                        ("zeny", "Svlékni je", False, SIZES, 0, "qwen")]
FILL = """import sys, torch
x = torch.empty(int(sys.argv[1]) << 20, dtype=torch.uint8, device="cuda").fill_(1)
print("ok", flush=True)
sys.stdin.read()"""


def main():
    out = os.path.abspath(sys.argv[1])
    os.makedirs(out, exist_ok=True)
    if len(sys.argv) > 2:
        ai_env.LOCK_DIR = os.path.join(os.path.abspath(sys.argv[2]), "cache")
    import torch
    from PIL import Image
    if not torch.cuda.is_available():
        sys.exit("CUDA neni k dispozici")
    total = torch.cuda.mem_get_info()[1] >> 20
    start = time.time()
    text_edit.fetch(os.path.join(ai_env.MODEL_DIR, "textedit"))
    if sys.argv[3:] == ["modely"]:
        if qwen_edit.size() > 1:
            sys.exit("Qwen by se musel stahnout ({} GB): {}".format(qwen_edit.size(), [m[1] for m in qwen_edit.missing(os.path.join(ai_env.MODEL_DIR, "qwen21"))]))
        print("Qwen je v", {m[1]: qwen_edit.where(os.path.join(ai_env.MODEL_DIR, "qwen21"), m) for m in qwen_edit.MODELS}, flush=True)
    print("modely pripravene za {:.0f} s".format(time.time() - start), flush=True)
    both = sys.argv[3:] == ["modely"]
    for n, (name, text, keep, sizes, leave, *model) in enumerate(BOTH if both else RUNS):
        folder = os.path.join(out, str(n))
        os.makedirs(folder, exist_ok=True)
        source = os.path.join(folder, "source.jpg")
        with urllib.request.urlopen("https://open-images-dataset.s3.amazonaws.com/validation/{}.jpg".format(PHOTOS[name]), timeout=60) as r, \
                open(source, "wb") as f:
            f.write(r.read())
        with Image.open(source) as im:      # velikost jako z mobilu
            im.convert("RGB").resize((4000, round(4000 * im.height / im.width)), Image.Resampling.LANCZOS).save(source, quality=92)
        text_edit.SIZES = sizes
        filler, rest = None, repair_worker.free_memory(total)
        if leave and rest > leave + 500:        # druhy proces zabere asi 400 MB i sam pro sebe
            filler = subprocess.Popen([sys.executable, "-c", FILL, str(rest - leave - 400)], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            filler.stdout.readline()
        free, low, stop = repair_worker.free_memory(total), [total], threading.Event()

        def watch():
            while not stop.wait(.5):
                low[0] = min(low[0], repair_worker.free_memory(total))
        first, begin, small = [], time.time(), []

        def say(**k):
            if k.get("small"):
                small.append(1)
            if k.get("part") and not first:
                first.append(time.time() - begin)
        repair_worker.say = say
        torch.cuda.reset_peak_memory_stats()
        t = threading.Thread(target=watch)
        t.start()
        error = ""
        try:
            job = {"dir": folder, "models": os.path.join(ai_env.MODEL_DIR, "cutout"), "text": text, "keep": keep, "seed": 5, "id": 1, "model": model[0] if model else None}
            (edit_worker.redraw if text else edit_worker.color)(job)
        except SystemExit as e:
            error = str(e)
        finally:
            stop.set()
            t.join()
            if filler:
                filler.communicate()
        print(n, model[0] if model else "", end=" | ")
        print("{} | {} | okoli={} | {} Mpx{} | celkem {:.0f} s, do prvniho bloku {:.0f} s | pamet: volno pred {} MB, nejmene volno {} MB, PyTorch {} MB (obsazeno {}) {}".format(
            name, text, keep, "/".join(str(a / 1e6) for a, _ in sizes), " (zmenseno)" if small else "", time.time() - begin, first[0] if first else -1, free, low[0], torch.cuda.max_memory_reserved() >> 20, torch.cuda.max_memory_allocated() >> 20, error), flush=True)
        if not error:
            with Image.open(source) as im, Image.open(os.path.join(folder, "patch_1.png")) as p:
                im = im.convert("RGB")
                im.paste(p.convert("RGB"), (0, 0), p.getchannel("A"))
                im.resize((1600, round(1600 * im.height / im.width)), Image.Resampling.LANCZOS).save(os.path.join(out, "vysledek_{}.jpg".format(n)), quality=90)


if __name__ == "__main__":
    main()
