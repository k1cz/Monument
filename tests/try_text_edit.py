"""Rucni zkouska upravy textem na skutecne karte: verejne fotky, cas a pamet. Neni to unittest, spousti se v ai-env.

    ai-env\\Scripts\\python.exe tests\\try_text_edit.py SLOZKA_VYSLEDKU [HLAVNI_SLOZKA_STUDIA]

Druhy parametr je Studio, jehoz zamek na kartu se ma pouzit, kdyz zkouska bezi z jine slozky.
"""
import os
import sys
import threading
import time
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ai_env               # noqa: E402
import edit_worker          # noqa: E402
import repair_worker        # noqa: E402
import text_edit            # noqa: E402

PHOTOS = {"zeny": "bf5d9fdef70c9334", "turisti": "b323df325fa99954"}       # Open Images, CC BY
RUNS = (("zeny", "Udělej z toho zimu, všude leží sníh", True, 1_000_000), ("zeny", "Udělej z toho zimu, všude leží sníh", True, 1_500_000),
        ("zeny", "Udělej z toho zimu, všude leží sníh", True, 2_000_000), ("turisti", "Převeď to na akvarel", False, 1_500_000),
        ("turisti", "Obleč je jako piráty", False, 1_500_000))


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
    print("modely pripravene za {:.0f} s".format(time.time() - start), flush=True)
    for n, (name, text, keep, area) in enumerate(RUNS):
        folder = os.path.join(out, str(n))
        os.makedirs(folder, exist_ok=True)
        source = os.path.join(folder, "source.jpg")
        with urllib.request.urlopen("https://open-images-dataset.s3.amazonaws.com/validation/{}.jpg".format(PHOTOS[name]), timeout=60) as r, \
                open(source, "wb") as f:
            f.write(r.read())
        with Image.open(source) as im:      # velikost jako z mobilu
            im.convert("RGB").resize((4000, round(4000 * im.height / im.width)), Image.Resampling.LANCZOS).save(source, quality=92)
        text_edit.AREA = area
        free, low, stop = repair_worker.free_memory(total), [total], threading.Event()

        def watch():
            while not stop.wait(.5):
                low[0] = min(low[0], repair_worker.free_memory(total))
        first, begin = [], time.time()

        def say(**k):
            if k.get("part") and not first:
                first.append(time.time() - begin)
        repair_worker.say = say
        torch.cuda.reset_peak_memory_stats()
        t = threading.Thread(target=watch)
        t.start()
        error = ""
        try:
            edit_worker.redraw({"dir": folder, "models": os.path.join(ai_env.MODEL_DIR, "cutout"), "text": text, "keep": keep, "seed": 5, "id": 1})
        except SystemExit as e:
            error = str(e)
        finally:
            stop.set()
            t.join()
        print("{} | {} | okoli={} | {:.1f} Mpx | celkem {:.0f} s, do prvniho bloku {:.0f} s | pamet: volno pred {} MB, nejmene volno {} MB, PyTorch {} MB {}".format(
            name, text, keep, area / 1e6, time.time() - begin, first[0] if first else -1, free, low[0], torch.cuda.max_memory_reserved() >> 20, error), flush=True)
        if not error:
            with Image.open(source) as im, Image.open(os.path.join(folder, "patch_1.png")) as p:
                im = im.convert("RGB")
                im.paste(p.convert("RGB"), (0, 0), p.getchannel("A"))
                im.resize((1600, round(1600 * im.height / im.width)), Image.Resampling.LANCZOS).save(os.path.join(out, "vysledek_{}.jpg".format(n)), quality=90)


if __name__ == "__main__":
    main()
