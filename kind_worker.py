#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pracuje v prostredi ai-env/ a spousti ho photo_kinds.py, ne uzivatel.

  sort      zaradi fotky z indexu hledani podle obsahu do skupin (malovanky, obrazovky, doklady...)
  prompts   prepocita photo_kinds.bin po zmene vet v photo_kinds.py; k tomu je potreba model hledani
  cakes     totez pro birthday_cake.bin a vety v birthdays.py

Zarazuje jen podle vektoru v indexu, ze zarizeni necte nic a kartu nepotrebuje.
"""
import os
import sys

import numpy as np

import ai_search
import photo_kinds as pk

SHARP = 110                 # jak prudce rozhoduje rozdil v podobnosti; priblizne meritko, se kterym se model ucil
PART = 500


def judge(vectors):
    """[(druh, jistota)]; druh "" je obycejna fotka nebo neco, co se zadne skupine nepodoba dost."""
    names = [k for k, v in pk.PROMPTS.items() for _ in v]
    w = np.fromfile(pk.FILE, "<f2").astype("float32").reshape(len(names), -1)
    p = vectors @ w.T * SHARP
    p = np.exp(p - p.max(1, keepdims=True))
    p /= p.sum(1, keepdims=True)
    kinds = list(pk.PROMPTS)
    p = np.stack([p[:, [n == k for n in names]].sum(1) for k in kinds], 1)
    best = p.argmax(1)
    return [(kinds[b] if kinds[b] != "photo" and s >= pk.SURE else "", float(s)) for b, s in zip(best, p.max(1))]


def sort(path):
    db = ai_search.open_index(path)
    now = pk.edition()
    if db.execute("SELECT v FROM meta WHERE k='kinds'").fetchone() != (now,):
        with db:
            db.execute("DELETE FROM kind")
            db.execute("INSERT OR REPLACE INTO meta VALUES('kinds', ?)", (now,))
    todo = db.execute("SELECT d.cid, d.ver FROM done d LEFT JOIN kind k ON k.cid=d.cid AND k.ver=d.ver "
                      "WHERE d.kind='look' AND d.ok=1 AND k.cid IS NULL").fetchall()
    for i in range(0, len(todo), PART):
        part = dict(todo[i:i + PART])
        rows = db.execute("SELECT cid, v FROM vec WHERE kind='look' AND cid IN ({})".format(",".join("?" * len(part))),
                          list(part)).fetchall()
        found = {c: ("", 0.0) for c in part}        # i bez vektoru je polozka vyrizena, jinak by se zkousela porad
        if rows:
            found.update(zip([c for c, _ in rows], judge(np.stack([np.frombuffer(v, "<f2") for _, v in rows]).astype("float32"))))
        with db:        # po castech, at index mezitim muze doplnovat i hledani
            db.executemany("INSERT OR REPLACE INTO kind VALUES(?,?,?,?)", [(c, part[c], k, s) for c, (k, s) in found.items()])
    db.close()
    return len(todo)


def prompts(parts, path):
    from ai_worker import Look
    net = Look("text", "cpu")
    np.concatenate([net.texts(v) for v in parts]).astype("<f2").tofile(path)


if __name__ == "__main__":
    if sys.argv[1] == "prompts":
        prompts(pk.PROMPTS.values(), pk.FILE)
    elif sys.argv[1] == "cakes":
        import birthdays
        prompts([birthdays.CAKES], birthdays.CAKE_FILE)
    else:
        print("sorted", sort(os.environ["AI_DB"]))
