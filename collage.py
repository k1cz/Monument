# -*- coding: utf-8 -*-
"""
Kolaze a kratke animace (GIF, MP4) z fotek.

Fotky kresli prohlizec (collage_page.py), takze nahled i vysledek vznikaji stejnym kodem. Tady je to ostatni:
plan()    vybere fotky (stejne jako sestrih) a prida k nim ramecky obliceju
layouts() rozdeli plochu kolaze tak, aby se z fotek orezalo co nejmin a obliceje zustaly cele
save()    ulozi hotovou kolaz, nebo z poslanych snimku slozi animaci; do Monumentu nahrava, jen kdyz si to clovek zvoli
"""
import math, os, random, shutil, tempfile, threading, time

import ffmpeg_tool as ff
import highlights
import pc_backup

MOST = 60               # nejvic fotek v animaci; v kolazi jich stranka nabizi min
TREES = 500             # kolik nahodnych rozdeleni plochy se zkousi
LOOP = 6                # sekund; kratsi video se opakuje, aby v prehravaci jen neprobliklo
MADE = set()            # soubory vytvorene od spusteni, jen ty jde ze stranky otevrit
BUSY = threading.Lock()


class CollageError(Exception):
    pass


# ======================= vyber fotek =======================
def plan(app, p):
    """Fotky do kolaze podle casu. exact = clovek je vybral sam, takze se bez duvodu zadna nevynecha."""
    count, exact = min(MOST, max(2, int(p.get("count") or 6))), bool(p.get("exact"))
    skip = set(p.get("skip") or ())
    shots = [k for k in app.film_shots({"ids": p.get("ids"), "exact": exact}) if not k.video and k.id not in skip]
    shots.sort(key=lambda k: (k.s is None, k.s or 0, k.id))
    if exact and len(shots) <= count:
        chosen = shots
    else:
        # jedna fotka je v sestrihu na 3 sekundy
        seconds = count * (highlights.PHOTO - highlights.FADE) / highlights.FPS
        chosen = highlights.pick(shots, seconds, clips=False, blur=app.BLUR_LIMIT)[:count]
        count = min(count, len(shots))
        if len(chosen) < (count if exact else 2):       # serie: vyber podobne snimky vynechava, tady jsou zadouci
            chosen = [shots[round(n * (len(shots) - 1) / max(1, count - 1))] for n in range(count)]
    faces = {k.id: [] for k in chosen}
    with app.LOCK:
        for r in app.CAT.tables["facecontent"].values():
            if r.get("content_id") in faces and r.get("width"):
                faces[r["content_id"]].append(tuple((r.get(n) or 0) / 10000 for n in ("posx", "posy", "width", "height")))
    return {"photos": [{"id": k.id, "s": k.s, "box": highlights.face_box(faces[k.id])} for k in chosen], "of": len(shots),
            "dir": os.path.join(os.path.expanduser("~"), "Pictures"),
            "check": [] if exact else [k.id for k in chosen if k.look is None]}


# ======================= rozlozeni =======================
def _tree(rnd, first, last, wide):
    """Nahodne deleni fotek first..last-1: cislo fotky, nebo (vedle sebe?, casti). Poradi fotek zustava."""
    n = last - first
    if n == 1:
        return first
    parts = min(n, rnd.choice((2, 2, 2, 3, 3, 4)))
    cuts = [first] + sorted(rnd.sample(range(first + 1, last), parts - 1)) + [last]
    return wide, [_tree(rnd, a, b, not wide) for a, b in zip(cuts, cuts[1:])]


def _ratio(tree, ratios):
    """Pomer stran, pri kterem by se zadna fotka neorizla."""
    if isinstance(tree, int):
        return ratios[tree]
    parts = [_ratio(k, ratios) for k in tree[1]]
    return sum(parts) if tree[0] else 1 / sum(1 / r for r in parts)


def _place(tree, ratios, x, y, w, h, out):
    if isinstance(tree, int):
        out[tree] = (x, y, w, h)
        return
    parts = [_ratio(k, ratios) for k in tree[1]]
    sizes = parts if tree[0] else [1 / r for r in parts]
    for k, size in zip(tree[1], sizes):
        part = size / sum(sizes)
        if tree[0]:
            _place(k, ratios, x, y, w * part, h, out)
            x += w * part
        else:
            _place(k, ratios, x, y, w, h * part, out)
            y += h * part


def fits(ratio, box, cell):
    """Vejde se ramecek obliceju do policka s pomerem stran cell, kdyz fotka policko vyplni?"""
    return not box or (box[2] - box[0] <= min(1, cell / ratio) + 1e-6 and box[3] - box[1] <= min(1, ratio / cell) + 1e-6)


def layouts(photos, ratio, most=12):
    """Nejlepsi ruzna rozlozeni od nejlepsiho. photos = [(pomer stran, ramecek obliceju)], ratio = pomer stran plochy.

    Rozlozeni je seznam (x, y, sirka, vyska) v podilech plochy, ve stejnem poradi jako fotky.
    """
    n, ratios = len(photos), [min(4, max(0.25, r)) for r, _ in photos]
    if n == 1:
        return [[(0, 0, 1, 1)]]
    rnd, found = random.Random(n), {}       # stejne fotky daji vzdy stejna rozlozeni
    for k in range(TREES):
        tree = _tree(rnd, 0, n, k % 2 == 0)
        cells = [None] * n
        _place(tree, ratios, 0, 0, 1, 1, cells)
        key = tuple(round(v, 3) for c in cells for v in c)
        if key in found:
            continue
        # orez je u vsech fotek stejny: o kolik se plocha lisi od tvaru, ktery by fotkam sedel presne
        score = 3 * abs(math.log(ratio / _ratio(tree, ratios)))
        areas = [math.log(w * h * n) for _, _, w, h in cells]
        score += math.sqrt(sum(a * a for a in areas) / n) + 0.5 * max(0, -1.2 - min(areas))
        score += 1.5 * sum(not fits(r, box, ratio * w / h) for r, (_, box), (_, _, w, h) in zip(ratios, photos, cells))
        found[key] = score, cells
    return [cells for _, cells in sorted(found.values(), key=lambda v: v[0])[:most]]


def layout(p):
    photos, ratio = p.get("photos"), float(p.get("ratio") or 1)
    if not isinstance(photos, list) or not 1 <= len(photos) <= MOST or not 0.1 <= ratio <= 10:
        raise CollageError("Neplatné rozložení")
    found = layouts([(float(r), box) for r, box in photos], ratio)
    return {"cells": found[int(p.get("variant") or 0) % len(found)], "of": len(found)}


# ======================= ulozeni =======================
def animate(raw, ms, kinds, work):
    """Z JPEG snimku za sebou udela soubory v pracovni slozce. Vrati {pripona: cesta}."""
    src, out = os.path.join(work, "frames.mjpg"), {}
    with open(src, "wb") as f:
        f.write(raw)
    args = ["-y", "-f", "image2pipe", "-framerate", "1000/{}".format(ms), "-c:v", "mjpeg", "-i", src]
    if "gif" in kinds:
        out[".gif"] = os.path.join(work, "a.gif")
        # ruzne fotky potrebuji kazda svych 256 barev; u rychle serie by ale menici se paleta blikala
        own = ms >= 400
        ff.run(args + ["-filter_complex", "split[a][b];[a]palettegen=stats_mode={}[p];[b][p]paletteuse=new={}:dither=sierra2_4a"
                       .format("single" if own else "full", int(own)), "-loop", "0", out[".gif"]])
    if "mp4" in kinds:
        out[".mp4"] = os.path.join(work, "a.mp4")
        frames = raw.count(b"\xff\xd8\xff")
        times = max(1, math.ceil(LOOP * 1000 / (frames * ms)))
        ff.run(args + ["-vf", "loop=loop={}:size={}:start=0,setpts=N*{}/1000/TB,fps=30,scale=in_range=pc:in_color_matrix=bt601:"
                       "out_range=tv:out_color_matrix=bt709,format=yuv420p,{}".format(times - 1, frames, ms, highlights.TAG_709),
                       "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-movflags", "+faststart",
                       "-metadata", "creation_time=" + time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), out[".mp4"]])
    return out


def save(app, q, raw):
    """Ulozi obrazek (kinds=jpg) nebo animaci (kinds=gif, mp4 nebo gif,mp4) do slozky, na prani i do Monumentu."""
    kinds, folder = set(q.get("kinds", "").split(",")), q.get("dir", "").strip()
    if not kinds or not kinds <= {"jpg", "gif", "mp4"} or ("jpg" in kinds and len(kinds) > 1) or raw[:3] != b"\xff\xd8\xff":
        raise CollageError("Neplatný obrázek")
    if not os.path.isabs(folder):
        raise CollageError("Zadej celou cestu ke složce, třeba D:\\Zaloha")
    if app.existing_parent(folder) is None:
        raise CollageError("Tenhle disk tu není")
    folder, name = os.path.normpath(folder), app.safe_folder(q.get("name")) or ("Koláž" if "jpg" in kinds else "Animace")
    if not BUSY.acquire(blocking=False):
        raise CollageError("Ještě se ukládá předchozí koláž")
    try:
        with tempfile.TemporaryDirectory() as work:
            if "jpg" in kinds:
                made = {".jpg": os.path.join(work, "a.jpg")}
                with open(made[".jpg"], "wb") as f:
                    f.write(raw)
            else:
                made = animate(raw, min(5000, max(20, int(q.get("ms") or 200))), kinds, work)
            files = []
            try:
                os.makedirs(folder, exist_ok=True)
                for ext, path in made.items():
                    files.append(highlights.free_name(folder, name, ext))
                    shutil.copyfile(path, files[-1])
            except OSError as e:
                raise CollageError("Do složky nejde zapisovat") from e
        MADE.update(files)
        out = {"files": [{"path": f, "name": os.path.basename(f), "size": os.path.getsize(f)} for f in files]}
        if q.get("upload") == "1":      # kopie v pocitaci uz je, chyba nahravani ji nesmi zahodit
            try:
                # z dvojice GIF a MP4 staci jeden a video prehraje kazdy
                out["uploaded"] = "new" if pc_backup.upload(files[-1], os.path.getsize(files[-1]), int(time.time()),
                                                            app.backup_send)[1] else "same"
            except pc_backup.Refused:
                out["upload_error"] = "Monument tenhle typ souboru nepřijímá"
            except (pc_backup.BackupError, OSError) as e:
                out["upload_error"] = str(e)
        return out
    finally:
        BUSY.release()


def post(app, path, p):
    if path == "/api/collage_plan":
        return plan(app, p)
    if path == "/api/collage_layout":
        return layout(p)
    if path == "/api/collage_open":
        if p.get("path") not in MADE or not os.path.isfile(p["path"]):
            raise CollageError("Tenhle soubor už na disku není")
        app.open_folder(os.path.dirname(p["path"]) if p.get("folder") else p["path"])
        return {"ok": True}
    return None
