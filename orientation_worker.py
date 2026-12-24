#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pracuje v prostredi ai-env/ a spousti ho photo_turns.py, ne uzivatel.

  scan                      najde fotky, ktere jsou nejspis na boku nebo vzhuru nohama
  turn <odkud> <kam> <deg>  otoci JPEG po smeru hodin a vypise jeho puvodni rozmery

Hledani ma dve sita. Prvni necte vubec nic ze zarizeni: z popisu obrazu, ktery uz je v indexu hledani podle obsahu,
pozna par procent podezrelych fotek. Jen ty si pak vyzada jako nahledy a posoudi je model uceny primo na otoceni.
Bezi na procesoru, karta zustava volna.
"""
import json
import os
import sys
import threading

import ai_env
from ai_worker import PACE, STOP, Offline, fetch, open_db, pil, say, wait_for_stdin  # noqa: F401

HEAD_FILE = os.path.join(ai_env.APP_DIR, "orientation_head.bin")    # 4 x (1152 vah + posun), float16; uceno na Open Images
HEAD_MIN = 0.05             # od jake pravdepodobnosti prvniho sita, ze fotka rovne neni, se ma podivat i druhy model
SIDE = 384                  # strana vyrezu, na kterou je model uceny
THREADS = 3


def softmax(x):
    import numpy as np
    e = np.exp(x - x.max(-1, keepdims=True))
    return e / e.sum(-1, keepdims=True)


def suspicious(vectors):
    """Pravdepodobnost, ze fotka neni rovne, pro kazdy vektor z indexu."""
    import numpy as np
    w = np.fromfile(HEAD_FILE, "<f2").astype("float32").reshape(4, -1)
    return 1 - softmax(vectors @ w[:, :-1].T + w[:, -1])[:, 0]


class Judge:
    """deep-image-orientation-detection (EfficientNetV2-S, MIT). Trida c = fotku je potreba otocit c x 90 stupnu doprava.

    Fotka se posoudi ve vsech ctyrech natocenich a vysledky se zprumeruji; jednotlivy omyl se tim vyrusi.
    """

    def __init__(self, path):
        import onnxruntime
        opts = onnxruntime.SessionOptions()
        opts.intra_op_num_threads = THREADS
        self.net = onnxruntime.InferenceSession(path, opts, providers=["CPUExecutionProvider"])

    def __call__(self, pic):
        """(o kolik stupnu otocit doprava, jistota 0-1)"""
        import numpy as np
        edge = SIDE + 32
        a = np.asarray(pic.resize((edge, edge), 2).crop((16, 16, 16 + SIDE, 16 + SIDE)), dtype="float32") / 255
        a = (a - np.array([.485, .456, .406], "float32")) / np.array([.229, .224, .225], "float32")
        x = np.stack([np.rot90(a, k) for k in range(4)]).transpose(0, 3, 1, 2)
        return combine(self.net.run(None, {self.net.get_inputs()[0].name: x})[0])


def combine(logits):
    """Radek k je odpoved pro fotku otocenou k x 90 stupnu doleva, ta potrebuje o k dilku vic doprava."""
    p = softmax(logits)
    p = [float(sum(p[k][(c + k) % 4] for k in range(4)) / 4) for c in range(4)]
    best = max(range(4), key=p.__getitem__)
    return best * 90, p[best]


def scan():
    import numpy as np
    items = dict(map(tuple, json.loads(fetch("/api/turn_items"))["items"]))
    db = open_db()
    known = dict(db.execute("SELECT cid, ver FROM turn"))
    ready = [c for c, v in db.execute("SELECT cid, ver FROM done WHERE kind='look' AND ok=1")
             if items.get(c) == v and known.get(c) != v]
    ready.sort(reverse=True)
    look = []           # (podezreni, id)
    for i in range(0, len(ready), 900):
        if STOP.is_set():
            return
        part = ready[i:i + 900]
        rows = db.execute("SELECT cid, v FROM vec WHERE kind='look' AND cid IN ({})".format(",".join("?" * len(part))),
                          part).fetchall()
        if not rows:
            continue
        doubt = suspicious(np.stack([np.frombuffer(v, "float16") for _, v in rows]).astype("float32"))
        look += [(float(d), c) for (c, _), d in zip(rows, doubt) if d >= HEAD_MIN]
        with db:
            db.executemany("INSERT OR REPLACE INTO turn VALUES(?,?,0,?)",
                           [(c, items[c], float(1 - d)) for (c, _), d in zip(rows, doubt) if d < HEAD_MIN])
    look.sort(reverse=True)     # nejpodezrelejsi prvni, at je co potvrzovat hned
    judge = Judge(os.environ["TURN_MODEL"]) if look else None
    bad = 0
    say(done=0, total=len(look))
    for n, (_, cid) in enumerate(look, 1):
        if STOP.is_set():
            return
        try:
            deg, sure = judge(pil(fetch("/api/img?id={}&size=tn&nc=1".format(cid))))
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
        say(done=n, total=len(look))


def turn(source, target, deg):
    from PIL import Image, ImageOps
    Image.MAX_IMAGE_PIXELS = None
    with Image.open(source) as im:
        if im.format not in ("JPEG", "MPO"):
            raise ValueError("not a JPEG")
        profile = im.info.get("icc_profile")
        im = ImageOps.exif_transpose(im)
        if im.mode not in ("RGB", "L", "CMYK"):
            im = im.convert("RGB")
        size = im.size
        turned = im.transpose({90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180,
                               270: Image.Transpose.ROTATE_90}[deg])
        turned.info.clear()         # stare EXIF by neslo smer, ktery uz neplati
        turned.save(target, "JPEG", quality=95, subsampling=0, icc_profile=profile, exif=b"")
    say(w=size[0], h=size[1])


def main():
    if sys.argv[1] == "turn":
        return turn(sys.argv[2], sys.argv[3], int(sys.argv[4]))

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
