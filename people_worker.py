#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pracuje v prostredi ai-env/ a spousti ho people_match.py, ne uzivatel.

Cte po radcich JSON ze stdin a na kazdy odpovi jednim radkem:
  {"do": "vectors", "rows": [[id, klic, cesta k nahledu, [x, y, sirka, vyska]], ...]}     spocita a ulozi, co jeste chybi
  {"do": "offers", "faces": {oblicej: [[id, cas], ...]}, "refs": [[id, osoba, cas], ...], "not": {oblicej: [osoba, ...]}}
  {"do": "who", "ask": [[id, oblicej, fotka, cas], ...], "refs": [[id, osoba, cas], ...], "not": {oblicej: [osoba, ...]}}
Obrazky cte jen z disku, graficka karta potreba neni.
"""
import contextlib
import json
import os
import sqlite3
import sys

import numpy as np

YEAR = 365.25 * 86400
TOP = 3                     # s kolika nejpodobnejsimi potvrzenymi obliceji se porovnava
AWAY, YEARS = 0.05, 2       # oblicej z jine doby dostane az o tolik mensi podobnost; kolik let na to staci
# Kdo ma MANY potvrzenych obliceju a zadny starsi, ten tehdy nejspis nebyl na svete (nebo ho rodina neznala). Par fotek muze mit spatne datum.
MANY, EARLY, TOO_SOON = 150, 2, 0.15
LIKELY = 0.5, 0.05          # podobnost a naskok pred dalsim clovekem, aby se dalo rict "nejspis"
MAYBE = 0.35                # tolik mivaji i cizi lide, proto jen "mozna"
SURE, PERHAPS = (0.6, 0.1), (0.42, 0.03)        # totez pro nabidku u cloveka: mezi volnymi obliceji je nejvic cizich, proto prisneji
FEW = 10                    # kdo ma min potvrzenych obliceju, u toho se nic neoznaci jako jiste
ODD = 0.1                   # o kolik musi byt fotka podobnejsi nekomu jinemu, aby vycnivala
SIDE = 320
# kde ma mit zarovnany oblicej 112 x 112 oci, nos a koutky (usporadani ArcFace)
POINTS = np.array([[38.2946, 51.6963], [73.5318, 51.5014], [56.0252, 71.7366], [41.5493, 92.3655], [70.7299, 92.2041]], "float32")


def unit(v):
    return v / max(float(np.linalg.norm(v)), 1e-9)


class Net:
    def __init__(self, folder):
        import cv2
        import onnxruntime as ort
        self.cv2, opt = cv2, ort.SessionOptions()
        opt.log_severity_level, opt.intra_op_num_threads = 3, max(1, (os.cpu_count() or 4) // 2)
        # dva modely dohromady byly pri mereni presnejsi nez kterykoli sam; kazdy chce jinak pripraveny obrazek
        self.nets = [(ort.InferenceSession(os.path.join(folder, n), opt, providers=["CPUExecutionProvider"]), off, by)
                     for n, off, by in (("auraface.onnx", 127.5, 127.5), ("sface.onnx", 0, 1))]
        # OpenCV na Windows neotevre cestu s diakritikou, proto model z pameti
        with open(os.path.join(folder, "yunet.onnx"), "rb") as f:
            self.find = cv2.FaceDetectorYN.create("onnx", np.frombuffer(f.read(), "uint8"), np.empty(0, "uint8"), (SIDE, SIDE), 0.3)

    def aligned(self, img, box):
        """Oblicej narovnany podle oci, nosu a ust; kdyz je model nenajde, jen vyrez podle Monumentu."""
        cv2, (H, W) = self.cv2, img.shape[:2]
        x, y, w, h = (v / 1e4 * s for v, s in zip(box, (W, H, W, H)))
        size, cx, cy = max(w, h, 4), x + w / 2, y + h / 2
        k = SIDE / size / 2
        M = np.array([[k, 0, SIDE / 2 - cx * k], [0, k, SIDE / 2 - cy * k]], "float32")
        _, found = self.find.detect(cv2.warpAffine(img, M, (SIDE, SIDE), flags=cv2.INTER_CUBIC))
        best, w, h, c = None, w * k, h * k, SIDE / 2
        for f in found if found is not None else ():
            i = max(0, min(f[0] + f[2], c + w / 2) - max(f[0], c - w / 2)) * max(0, min(f[1] + f[3], c + h / 2) - max(f[1], c - h / 2))
            u = i / max(f[2] * f[3] + w * h - i, 1e-6)
            if u > 0.2 and (best is None or u * f[14] > best[0]):
                best = u * f[14], f
        A = None
        if best:
            P, _ = cv2.estimateAffinePartial2D(best[1][4:14].reshape(5, 2).astype("float32"), POINTS, method=cv2.LMEDS)
            A = None if P is None else P @ np.vstack([M, [0, 0, 1]])
        if A is None:
            q = 112 / size / 1.1
            A = np.array([[q, 0, 56 - cx * q], [0, q, 56 - cy * q]])
        return cv2.warpAffine(img, A.astype("float32"), (112, 112), flags=cv2.INTER_CUBIC)

    def vector(self, path, box):
        img = self.cv2.imdecode(np.fromfile(path, "uint8"), 1)
        if img is None:
            return None
        x = self.aligned(img, box)[:, :, ::-1].astype("float32").transpose(2, 0, 1)
        return unit(np.concatenate([unit(sum(net.run(None, {net.get_inputs()[0].name: np.ascontiguousarray((v - off) / by)[None]})[0][0]
                                             for v in (x, x[:, :, ::-1]))) for net, off, by in self.nets]))


def open_db(path):
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS vec(id INTEGER PRIMARY KEY, key TEXT, v BLOB)")
    return db


def similar(ask, when, refs, whose, then, people):
    """Podobnost kazdeho z obliceju ask kazdemu cloveku: prumer nejpodobnejsich potvrzenych, jine obdobi se pocita min."""
    s = ask @ refs.T
    d = np.abs(when[:, None] - then[None]) / YEAR
    s = s - AWAY * np.minimum(np.where(np.isnan(d), YEARS, d) / YEARS, 1)
    out = np.stack([np.sort(s[:, whose == p], 1)[:, -TOP:].mean(1) for p in people], 1)
    for n, p in enumerate(people):
        t = then[whose == p]
        t = t[~np.isnan(t)]
        if len(t) >= MANY:
            out[when < np.percentile(t, EARLY) - YEAR, n] -= TOO_SOON
    return out


def judge(s, people, banned=()):
    """s = podobnost [oblicej, clovek]. Vrati ([(clovek, "likely" nebo "maybe")], [(poradi obliceje, clovek nebo 0)])."""
    whole = s.mean(0)
    order = [i for i in np.argsort(-whole) if people[i] not in banned]
    if not order or whole[order[0]] < MAYBE:
        return [], []
    first, gap = order[0], whole[order[0]] - (whole[order[1]] if len(order) > 1 else -1)
    sure = whole[first] >= LIKELY[0] and gap >= LIKELY[1]
    names = [(people[i], "likely" if sure and i == first else "maybe") for i in order[:3] if whole[i] >= MAYBE]
    odd = []
    for n, row in enumerate(s):
        other = row.argmax()
        if other != first and row[other] - row[first] >= ODD:
            odd.append((n, people[other] if row[other] >= MAYBE else 0))
    return names, odd


class Worker:
    def __init__(self, folder, path):
        self.folder, self.net, self.db = folder, None, open_db(path)
        self.have = {i: (k, None if v is None else np.frombuffer(v, "<f2").astype("float32")) for i, k, v in self.db.execute("SELECT id, key, v FROM vec")}

    def vectors(self, rows):
        new = []
        for i, key, path, box in rows:
            if self.have.get(i, (None,))[0] == key:
                continue
            self.net = self.net or Net(self.folder)
            v = None
            with contextlib.suppress(OSError):
                v = self.net.vector(path, box)
            self.have[i] = key, v
            new.append((i, key, None if v is None else v.astype("<f2").tobytes()))
        with self.db:
            self.db.executemany("INSERT OR REPLACE INTO vec VALUES(?,?,?)", new)
        return {"new": len(new)}

    def forget(self, keep):
        """Obliceje, ktere uz v katalogu nejsou, tu nezustanou."""
        gone = set(self.have) - set(keep)
        for i in gone:
            del self.have[i]
        with self.db:
            self.db.executemany("DELETE FROM vec WHERE id=?", [(i,) for i in gone])
        return {"gone": len(gone)}

    def who(self, ask, refs, no):
        ask, refs = ([r for r in rows if self.have.get(r[0], (0, None))[1] is not None] for rows in (ask, refs))
        if not ask or not refs:
            return {"people": [], "odd": [], "seen": len(ask)}
        whose = np.array([r[1] for r in refs])
        people = sorted({r[1] for r in refs})
        table = [np.stack([self.have[r[0]][1] for r in rows]) for rows in (ask, refs)]
        when, then = (np.array([np.nan if r[-1] is None else r[-1] for r in rows], float) for rows in (ask, refs))
        s = similar(table[0], when, table[1], whose, then, people)
        # koho clovek u vetsiny obliceju uz odmitl, toho znovu nenabizet
        banned = {p for p in people if 2 * sum(p in no.get(str(r[1]), ()) for r in ask) >= len(ask)}
        names, odd = judge(s, people, banned)
        return {"people": names, "odd": [[ask[n][1], ask[n][2], p] for n, p in odd], "seen": len(ask)}

    def offers(self, faces, refs, no):
        """Komu by mohly patrit volne obliceje: [[oblicej, osoba, jiste (0/1), podobnost]], kazdy jen tomu nejpodobnejsimu."""
        refs = [r for r in refs if self.have.get(r[0], (0, None))[1] is not None]
        rows = [(f, i, t) for f, photos in faces.items() for i, t in photos if self.have.get(i, (0, None))[1] is not None]
        if not refs or not rows:
            return {"offers": []}
        whose = np.array([r[1] for r in refs])
        people = sorted({r[1] for r in refs})
        table, then = np.stack([self.have[r[0]][1] for r in refs]), np.array([np.nan if r[2] is None else r[2] for r in refs], float)
        s = np.concatenate([similar(np.stack([self.have[i][1] for _, i, _ in part]), np.array([np.nan if t is None else t for _, _, t in part], float),
                                    table, whose, then, people) for part in (rows[n:n + 1000] for n in range(0, len(rows), 1000))])
        of, out = {}, []
        for n, (f, _, _) in enumerate(rows):
            of.setdefault(f, []).append(n)
        for f, at in of.items():
            whole = s[at].mean(0)
            order = np.argsort(-whole)
            # druhy nejpodobnejsi se pocita i kdyz ho clovek uz odmitl: kdo je podobny dvema, neni jisty
            best, gap = order[0], whole[order[0]] - (whole[order[1]] if len(order) > 1 else -1)
            if people[best] in no.get(f, ()):
                best = next((i for i in order if people[i] not in no[f]), None)
                gap = PERHAPS[1]
            if best is not None and whole[best] >= PERHAPS[0] and gap >= PERHAPS[1]:
                sure = whole[best] >= SURE[0] and gap >= SURE[1] and int((whose == people[best]).sum()) >= FEW
                out.append([int(f), people[best], int(sure), round(float(whole[best]), 3)])
        return {"offers": sorted(out, key=lambda o: (-o[2], -o[3]))}


def main():
    w = Worker(os.environ["FACE_MODELS"], os.environ["FACE_DB"])
    print(json.dumps({"ok": True}), flush=True)
    for line in sys.stdin:
        q = json.loads(line)
        do = q.pop("do")
        out = w.vectors(q["rows"]) if do == "vectors" else w.forget(q["keep"]) if do == "forget" else \
            w.offers(q["faces"], q["refs"], q["not"]) if do == "offers" else w.who(q["ask"], q["refs"], q["not"])
        print(json.dumps(out), flush=True)


if __name__ == "__main__":
    main()
