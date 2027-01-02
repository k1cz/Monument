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

HERE = os.path.abspath(sys.argv[1])
YEAR = 365.25 * 86400
T = json.load(open(os.path.join(os.path.dirname(HERE), "catalog.json"), encoding="utf-8"))
T = T.get("tables", T)
C, F, FC, P = ({r["id"]: r for r in (T[t].values() if isinstance(T[t], dict) else T[t])} for t in ("content", "face", "facecontent", "person"))
Z = np.load(os.path.join(HERE, "vectors.npz"))
TOP = 3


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
born = {p: np.nanpercentile(when[named & (owner == p)], 2) for p in order}      # first photos: a child's age is counted from them
CHILD = [p for p in order if (named & (owner == p)).sum() >= 300 and born[p] > 1420070400]        # first seen after 2015
print("faces", len(rows), "named", named.sum(), "no landmarks", round(float((SCORE == 0).mean()), 3), "px median", np.median(PX))
print("people", {label[p]: int((named & (owner == p)).sum()) for p in order}, "children", [label[p] for p in CHILD])

rng = np.random.default_rng(0)
ref = np.flatnonzero(named)


def scores(q, refs, v, a, b):
    """{person: score of the whole group q}"""
    s = V[v][q] @ V[v][refs].T
    if a:
        d = np.abs(when[q][:, None] - when[refs][None]) / YEAR
        s = s - a * np.minimum(np.where(np.isnan(d), b, d) / b, 1)
    out = {}
    for p in order:
        m = s[:, owner[refs] == p]
        if m.shape[1]:
            k = min(TOP, m.shape[1])
            out[p] = float(np.sort(m, 1)[:, -k:].mean())
    return out


def refs_for(q, strict):
    r = ref[face[ref] != face[q[0]]]
    if strict:          # nothing from the same days either
        d = np.abs(when[r][:, None] - when[q][None]) / 86400
        r = r[~(np.nan_to_num(d, nan=1e9) < strict).any(1)]
    return r


# tested groups: every person equally, so that the most photographed ones do not hide the others
tests = []
for p in order:
    fs = np.unique(face[named & (owner == p)])
    tests += [np.flatnonzero(face == f)[:24] for f in rng.permutation(fs)[:150 if p in CHILD else 60]]
half = rng.random(len(tests)) < .5


def age(q):
    p = owner[q[0]]
    if p not in CHILD or np.isnan(when[q]).all():
        return "adults" if p not in CHILD else "child, no date"
    y = (np.nanmedian(when[q]) - born[p]) / YEAR
    return "child 0-1" if y < 1 else "child 1-3" if y < 3 else "child 3-6" if y < 6 else "child 6+"


def run(which, v, a, b, strict):
    out = []
    for q in which:
        s = scores(q, refs_for(q, strict), v, a, b)
        best = sorted(s, key=s.get, reverse=True)
        out.append((owner[q[0]], best, s, q))
    return out


def rate(res):
    return "top1 {:.1%} top3 {:.1%} n={}".format(np.mean([o == b[0] for o, b, _, _ in res]), np.mean([o in b[:3] for o, b, _, _ in res]), len(res))


tune, last = [t for t, h in zip(tests, half) if h], [t for t, h in zip(tests, half) if not h]
best = None
for v in V:
    for a, b in ((0, 1), (.05, 2), (.1, 2), (.1, 4), (.2, 4)):
        r = run(tune, v, a, b, 2)
        x = np.mean([o == c[0] for o, c, _, _ in r])
        print("tune", v, a, b, rate(r))
        if best is None or x > best[0]:
            best = x, v, a, b
_, v, a, b = best
print("chosen", v, a, b)
for strict in (0, 2, 30):
    res = run(last, v, a, b, strict)
    print("== hidden days around:", strict, rate(res))
    by, per = collections.defaultdict(list), collections.defaultdict(list)
    for r in res:
        by[age(r[3])].append(r)
        per[label[r[0]]].append(r)
    for k in sorted(by):
        print("  ", k, rate(by[k]))
    for k in sorted(per):
        print("  ", k, rate(per[k]), "mistaken for", dict(collections.Counter(label[x[1][0]] for x in per[k] if x[0] != x[1][0])))
# how sure: margin and score, and the same when the right person is not among the named (a stranger)
res = run(tests, v, a, b, 2)
known = [(s[c[0]], s[c[0]] - s[c[1]], o == c[0], age(q)) for o, c, s, q in res]
strange = []
for o, c, s, q in res:
    c = [x for x in c if x != o]
    strange.append((s[c[0]], s[c[0]] - s[c[1]]))
for lo in np.arange(.1, .75, .05):
    for gap in (0, .05, .1, .15):
        k = [x for x in known if x[0] >= lo and x[1] >= gap]
        if k:
            kids = [x for x in k if x[3].startswith("child 0") or x[3].startswith("child 1")]
            print("score>={:.2f} gap>={:.2f}: shown {:.0%} right {:.1%} small children {} right {:.1%}; strangers shown {:.0%}".format(
                lo, gap, len(k) / len(known), np.mean([x[2] for x in k]), len(kids), np.mean([x[2] for x in kids]) if kids else 0,
                np.mean([x[0] >= lo and x[1] >= gap for x in strange])))
# groups nobody has named yet: only how sure the answers would be
un = np.flatnonzero(~named & np.array([F[f]["status"] == 0 and not P.get(F[f]["person_id"], {}).get("name") for f in face]))
for p, n in collections.Counter(owner[un]).most_common(12):
    q = un[owner[un] == p]
    s = scores(q[:40], ref, v, a, b)
    c = sorted(s, key=s.get, reverse=True)[:3]
    one = collections.Counter(label[max(t, key=t.get)] for t in (scores(q[i:i + 1], ref, v, a, b) for i in range(min(40, len(q)))))
    y = when[q][~np.isnan(when[q])]
    print("unnamed group of", n, "years", sorted({1970 + int(x / YEAR) for x in y}), [(label[x], round(s[x], 2)) for x in c], "single photos", dict(one))
