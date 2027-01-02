"""Measures how well people are suggested, on faces already confirmed: each tested group of faces is hidden together with everything that
belongs to it and then looked up among the rest. Not a unittest; it needs numpy and reads only local files.

    ai-env\\Scripts\\python.exe tests\\try_people.py FOLDER

FOLDER holds vectors.npz (id of the facecontent row, aura, sface, meta) and lies inside cache/. Prints counts and percentages only, people are
P1, P2... by the number of faces.
"""
import collections
import json
import os
import sys

import numpy as np

sys.path[:0] = [os.path.dirname(os.path.dirname(os.path.abspath(__file__))), os.path.dirname(os.path.abspath(__file__))]
import people_worker as pw          # noqa: E402

HERE = os.path.abspath(sys.argv[1])
YEAR = 365.25 * 86400
T = json.load(open(os.path.join(os.path.dirname(HERE), "catalog.json"), encoding="utf-8"))
T = T.get("tables", T)
C, F, FC, P = ({r["id"]: r for r in (T[t].values() if isinstance(T[t], dict) else T[t])} for t in ("content", "face", "facecontent", "person"))
Z = np.load(os.path.join(HERE, "vectors.npz"))


def unit(a):
    a = a.astype("float32")
    return a / np.linalg.norm(a, axis=1, keepdims=True)


rows = [FC.get(int(i)) for i in Z["id"]]
keep = np.array([r is not None and r["face_id"] in F for r in rows])
rows = [r for r, k in zip(rows, keep) if k]
V = {k: unit(Z[k][keep]) for k in ("aura", "sface")}
V["both"] = unit(np.hstack([V["aura"], V["sface"]]))
SCORE, PX = Z["meta"][keep].T
face = np.array([r["face_id"] for r in rows])
when = np.array([(C.get(r["content_id"], {}).get("taken_at") or 0) for r in rows], float)
when[when <= 86400] = np.nan
named = np.array([F[f]["status"] == 1 and bool(P.get(F[f]["person_id"], {}).get("name")) for f in face])
owner = np.array([F[f]["person_id"] or 0 for f in face])
order = [p for p, _ in collections.Counter(owner[named]).most_common()]
label = {p: "P{}".format(n + 1) for n, p in enumerate(order)}
born = {p: np.nanpercentile(when[named & (owner == p)], 2) for p in order}      # the first photos: a child's age is counted from them
CHILD = [p for p in order if (named & (owner == p)).sum() >= 300 and born[p] > 1420070400]        # first seen after 2015
print("faces", len(rows), "named", named.sum(), "no landmarks", round(float((SCORE == 0).mean()), 3), "px median", np.median(PX))
print("people", {label[p]: int((named & (owner == p)).sum()) for p in order}, "children", [label[p] for p in CHILD])

# like people_match.known(): at most CELL faces of one person from half a year, from different days
CELL, cells, ref = 150, collections.defaultdict(list), []
for i in np.flatnonzero(named):
    cells[owner[i], -1 if np.isnan(when[i]) else int(when[i] // (YEAR / 2))].append(i)
for c in cells.values():
    day, left = collections.Counter(), []
    for i in sorted(c, key=lambda i: -PX[i]):
        d = None if np.isnan(when[i]) else when[i] // 86400
        left.append((day[d], -PX[i], i))
        day[d] += 1
    ref += [i for _, _, i in sorted(left)[:CELL]]
ref = np.array(sorted(ref))
print("compared with", len(ref), {label[p]: int((owner[ref] == p).sum()) for p in order})
rng = np.random.default_rng(0)
tests = []
for p in order:
    fs = np.unique(face[named & (owner == p)])
    tests += [np.flatnonzero(face == f)[:24] for f in rng.permutation(fs)[:150 if p in CHILD else 60]]


def table(q, r, v="both"):
    return np.nan_to_num(pw.similar(V[v][q], when[q], V[v][r], owner[r], when[r], order), nan=-1)        # nobody left to compare with


def without(q, days):
    """Nothing from the same group and the same days."""
    r = ref[face[ref] != face[q[0]]]
    d = np.abs(when[r][:, None] - when[q][None]) / 86400
    return r[~(np.nan_to_num(d, nan=1e9) < days).any(1)]


def age(q):
    p = owner[q[0]]
    if p not in CHILD:
        return "adults"
    if np.isnan(when[q]).all():
        return "child, no date"
    y = (np.nanmedian(when[q]) - born[p]) / YEAR
    return "child 0-3" if y < 3 else "child 3-6" if y < 6 else "child 6+"


def rate(res):
    return "top1 {:.1%} top3 {:.1%} n={}".format(np.mean([o == b[0] for o, b, _, _ in res]), np.mean([o in b[:3] for o, b, _, _ in res]), len(res))


def run(days=2):
    out = []
    for q in tests:
        s = table(q, without(q, days)).mean(0)
        out.append((owner[q[0]], [order[i] for i in np.argsort(-s)], np.sort(s)[::-1], q))
    return out


res, by = run(), collections.defaultdict(list)
for r in res:
    by[age(r[3])].append(r)
    by[label[r[0]]].append(r)
print("all", rate(res))
for k in sorted(by):
    print("  ", k, rate(by[k]), "mistaken for", dict(collections.Counter(label[x[1][0]] for x in by[k] if x[0] != x[1][0])))
# the same when the right person is not among the named: a stranger
strange = []
for q in tests:
    r = without(q, 2)
    s = np.sort(np.delete(table(q, r).mean(0), order.index(owner[q[0]])))[::-1]
    strange.append(s)
for lo in (.25, .3, .35, .4, .45, .5, .55, .6):
    for gap in (0, .05, .1):
        k = [x for x in res if x[2][0] >= lo and x[2][0] - x[2][1] >= gap]
        kids = [x for x in k if age(x[3]) == "child 0-3"]
        print("score>={} gap>={}: shown {:.0%} right {:.1%}, children 0-3 {} right {:.1%}; strangers shown {:.0%}".format(lo, gap, len(k) / len(res),
              np.mean([x[0] == x[1][0] for x in k]), len(kids), np.mean([x[0] == x[1][0] for x in kids]) if kids else 0,
              np.mean([s[0] >= lo and s[0] - s[1] >= gap for s in strange])))


def close(q):
    """How alike the photos of a group are to each other: median of the 3 nearest other photos."""
    s = V["both"][q] @ V["both"][q].T
    np.fill_diagonal(s, -1)
    return float(np.median(np.sort(s, 1)[:, -3:].mean(1)))


print("alike inside confirmed groups of 10 and more:", np.round(np.percentile([close(q) for q in tests if len(q) >= 10] or [0], (5, 25, 50, 75)), 2))
# groups nobody has named yet: how sure the answers would be, all of them
un = np.flatnonzero(~named & np.array([F[f]["status"] == 0 and not P.get(F[f]["person_id"], {}).get("name") for f in face]))
groups = [un[owner[un] == p] for p, n in collections.Counter(owner[un]).most_common() if n >= 3]
levels = collections.Counter()
size = collections.Counter(F[r["face_id"]]["person_id"] for r in FC.values() if r["face_id"] in F)
want = [int(x) for x in sys.argv[2:]]       # also show the unnamed groups with this many photos on the device
for n, q in enumerate(groups):
    names, odd = pw.judge(table(q[:48], ref), order)
    levels[names[0][1] if names else "nobody"] += 1
    if n < 15 or size[owner[q[0]]] in want:
        s = table(q[:48], ref).mean(0)
        y = when[q][~np.isnan(when[q])]
        print("unnamed group of", len(q), "from", size[owner[q[0]]], "years", 1970 + int(y.min() / YEAR) if len(y) else None, 1970 + int(y.max() / YEAR) if len(y) else None, "alike", round(close(q[:48]), 2),
              "px", int(np.median(PX[q])), [(label[order[i]], round(float(s[i]), 2)) for i in np.argsort(-s)[:3]], [v for _, v in names[:1]], "odd", len(odd))
print("unnamed groups of 3 and more:", len(groups), dict(levels))
# offers on a person's page: single photos and small faces, people with few confirmed faces, and the same faces as strangers
LEVELS = (pw.PERHAPS, (.5, .05), (.55, .1), pw.SURE, (.65, .1), (.7, .1))


def offers(photos, few=None):
    hit, lost = [], []
    for q in tests:
        p, q = owner[q[0]], q[:photos]
        r = without(q, 2)
        mine = r[owner[r] == p]
        if few and len(mine) > few:
            r = np.concatenate([r[owner[r] != p], rng.choice(mine, few, replace=False)])
        for out, refs in ((hit, r), (lost, r[owner[r] != p])):
            s = table(q, refs).mean(0)
            i = np.argsort(-s)
            out.append((s[i[0]], s[i[0]] - s[i[1]], order[i[0]] == p))
    for lo, gap in LEVELS:
        k, w = [x[2] for x in hit if x[0] >= lo and x[1] >= gap], [1 for x in lost if x[0] >= lo and x[1] >= gap]
        print("  offers, photos {} known {}: score>={} gap>={}: shown {:.1%}, wrong {} of {}; strangers shown {} of {}".format(
            photos, few or "all", lo, gap, len(k) / len(hit), len(k) - sum(k), len(k), len(w), len(lost)))


for args in ((5,), (1,), (1, 3), (1, 10), (5, 10), (5, 30)):
    offers(*args)
free, top = collections.defaultdict(list), collections.Counter()
for i in un:
    free[face[i]].append(i)
for q in free.values():
    s = np.sort(table(q[:5], ref).mean(0))[::-1]
    top.update(level for level in LEVELS if s[0] >= level[0] and s[0] - s[1] >= level[1])
print("free faces:", len(free), "offered:", {str(k): top[k] for k in LEVELS})
