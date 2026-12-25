#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pracuje v prostredi ai-env/ a spousti ho photo_turns.py, ne uzivatel.

  scan                      najde fotky, ktere jsou nejspis na boku nebo vzhuru nohama
  turn <odkud> <kam> <deg>  otoci JPEG po smeru hodin a vypise jeho puvodni rozmery

Fotku posuzuji dva na sobe nezavisli znalci. Prvni necte ze zarizeni nic: vychazi z popisu obrazu, ktery uz je v indexu
hledani podle obsahu, a cast fotek rovnou vyradi. Ostatni si vyzada jako nahledy a posoudi je i model uceny primo na
otoceni. Kdyz se neshodnou, jistota navrhu klesne. Bezi na procesoru, karta zustava volna.
"""
import collections
import json
import os
import sys
import threading
import time

import ai_env
from ai_worker import PACE, STOP, Offline, fetch, open_db, pil, say, wait_for_stdin  # noqa: F401

HEAD_FILE = os.path.join(ai_env.APP_DIR, "orientation_head.bin")    # 4 x (1152 vah + posun), float16; uceno na Open Images
HEAD_MIN = 0.3              # od jake pravdepodobnosti podle popisu, ze fotka rovne neni, se ma podivat i model
HEAD_WEIGHT = 0.35          # popis je slabsi znalec nez model, tak ma i mensi vahu
UPRIGHT = 0.8               # kdyz je fotka rovne aspon s takovou jistotou, dalsi natoceni uz se nezkousi
SIDE = 384                  # strana vyrezu, na kterou je model uceny
THREADS = 3


def softmax(x):
    import numpy as np
    e = np.exp(x - x.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def first_look(vectors):
    """Podle popisu obrazu z indexu: pravdepodobnost, ze je fotku potreba otocit o 0, 90, 180 a 270 stupnu doprava."""
    import numpy as np
    w = np.fromfile(HEAD_FILE, "<f2").astype("float32").reshape(4, -1)
    return softmax(vectors @ w[:, :-1].T + w[:, -1])


class Judge:
    """deep-image-orientation-detection (EfficientNetV2-S, MIT). Trida c = fotku je potreba otocit c x 90 stupnu doprava.

    Fotka se posoudi ve vsech ctyrech natocenich a vysledky se zprumeruji; jednotlivy omyl se tim vyrusi.
    """

    def __init__(self, path):
        import onnxruntime
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = THREADS
        self.net = onnxruntime.InferenceSession(path, opts, providers=["CPUExecutionProvider"])

    def run(self, x):
        import numpy as np
        return self.net.run(None, {self.net.get_inputs()[0].name: np.stack(x).transpose(0, 3, 1, 2)})[0]

    def __call__(self, pic, first):
        """(o kolik stupnu otocit doprava, jistota 0-1); first = odpoved first_look pro tuhle fotku"""
        import numpy as np
        edge = SIDE + 32
        a = np.asarray(pic.resize((edge, edge), 2).crop((16, 16, 16 + SIDE, 16 + SIDE)), dtype="float32") / 255
        a = (a - np.array([.485, .456, .406], "float32")) / np.array([.229, .224, .225], "float32")
        plain = self.run([a])
        sure = float(softmax(plain)[0][0])
        if sure >= UPRIGHT:
            return 0, sure
        return combine(np.concatenate([plain, self.run([np.rot90(a, k) for k in (1, 2, 3)])]), first)


def combine(logits, first):
    """Radek k je odpoved modelu pro fotku otocenou k x 90 stupnu doleva, ta potrebuje o k dilku vic doprava."""
    import numpy as np
    p = softmax(logits)
    p = np.array([sum(p[k][(c + k) % 4] for k in range(4)) / 4 for c in range(4)])
    p = p * first ** HEAD_WEIGHT
    p /= p.sum()
    best = int(p.argmax())
    return best * 90, float(p[best])


def scan():
    import numpy as np
    items = dict(map(tuple, json.loads(fetch("/api/turn_items"))["items"]))
    db = open_db()
    known = dict(db.execute("SELECT cid, ver FROM turn"))
    ready = [c for c, v in db.execute("SELECT cid, ver FROM done WHERE kind='look' AND ok=1")
             if items.get(c) == v and known.get(c) != v]
    ready.sort(reverse=True)
    look = []           # (podezreni, id, odpoved podle popisu)
    for i in range(0, len(ready), 900):
        if STOP.is_set():
            return
        part = ready[i:i + 900]
        rows = db.execute("SELECT cid, v FROM vec WHERE kind='look' AND cid IN ({})".format(",".join("?" * len(part))),
                          part).fetchall()
        if not rows:
            continue
        first = first_look(np.stack([np.frombuffer(v, "float16") for _, v in rows]).astype("float32"))
        look += [(float(1 - p[0]), c, p) for (c, _), p in zip(rows, first) if 1 - p[0] >= HEAD_MIN]
        with db:
            db.executemany("INSERT OR REPLACE INTO turn VALUES(?,?,0,?)",
                           [(c, items[c], float(p[0])) for (c, _), p in zip(rows, first) if 1 - p[0] < HEAD_MIN])
    look.sort(key=lambda r: -r[0])     # nejpodezrelejsi prvni, at je co potvrzovat hned
    judge = Judge(os.environ["TURN_MODEL"]) if look else None
    bad, seen = 0, collections.deque(maxlen=300)        # (cas, kolikata fotka), z toho se odhadne konec
    say(done=0, total=len(look))
    for n, (_, cid, first) in enumerate(look, 1):
        if STOP.is_set():
            return
        if json.loads(fetch("/api/turn_busy"))["busy"]:     # prave se otaci: nezatezovat zarizeni obojim naraz
            say(paused=True)
            while json.loads(fetch("/api/turn_busy"))["busy"]:
                if STOP.wait(5):
                    return
            seen.clear()
            say(paused=False)
        try:
            deg, sure = judge(pil(fetch("/api/img?id={}&size=tn&nc=1".format(cid))), first)
            bad = 0
        except (Offline, InterruptedError):
            raise
        except Exception as e:      # nahled neni nebo je vadny: fotka se nenabidne
            print("turn", cid, repr(e), file=sys.stderr)
            bad += 1
            if bad >= 20:
                raise
            deg, sure = 0, 0.0
        with db:
            db.execute("INSERT OR REPLACE INTO turn VALUES(?,?,?,?)", (cid, items[cid], deg, sure))
        seen.append((time.monotonic(), n))
        left = (len(look) - n) * (seen[-1][0] - seen[0][0]) / (n - seen[0][1]) if len(seen) > 20 else None
        say(done=n, total=len(look), left=left)


def same_way(im, look, now):
    """Je fotka otocena o now natocena stejne jako nahled, ktery ukazuje zarizeni? Porovnaji se vsechna ctyri natoceni."""
    import numpy as np
    from PIL import Image, ImageOps

    def small(x):
        return np.asarray(x.convert("L").resize((32, 32), Image.Resampling.BOX), dtype=np.float32)
    with Image.open(look) as x:
        want = small(ImageOps.exif_transpose(x))
    pic = small(im)
    off = {d: float(((np.rot90(pic, -d // 90) - want) ** 2).mean()) for d in (0, 90, 180, 270)}
    return off[now] <= min(off.values()) + 20      # jednolita plocha vypada ve vsech natocenich skoro stejne


def turn(source, target, deg, look=None, now=0):
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = None
    try:
        import pi_heif
        pi_heif.register_heif_opener()
    except ImportError:
        pass
    with Image.open(source) as im:
        if im.format not in ("JPEG", "MPO", "HEIF", "PNG", "WEBP", "GIF", "BMP"):
            raise ValueError("cannot turn {}".format(im.format))
        profile = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L", "CMYK"):
            im = im.convert("RGB")
        if look and not same_way(im, look, now):
            return say(differs=True)
        size = im.size
        turned = im.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                               270: Image.Transpose.ROTATE_90}[deg])
        turned.info.clear()         # stare EXIF by neslo smer, ktery uz neplati
        turned.save(target, "JPEG", quality=95, subsampling=0, icc_profile=profile, exif=b"")
    say(w=size[0], h=size[1])


def main():
    if sys.argv[1] == "turn":
        return turn(*sys.argv[2:4], int(sys.argv[4]), *sys.argv[5:6], *map(int, sys.argv[6:7]))

    def listen():
        wait_for_stdin()
        STOP.set()
    threading.Thread(target=listen, daemon=True).start()
    try:
        scan()
        say(end="stopped" if STOP.is_set() else "done")
    except InterruptedError:
        say(end="stopped")
    except Offline as e:
        say(end="offline", error=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        say(end="error", error=str(e)[:300])
    sys.stdout.flush()
    os._exit(0)


if __name__ == "__main__":
    main()
