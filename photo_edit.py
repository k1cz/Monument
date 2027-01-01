# -*- coding: utf-8 -*-
"""
Uprava fotky: filtry, ladeni, orez, pozadi, guma, malovani, uprava textem a kolorovani. Vysledek je vzdy nova kopie, original se jen cte.

Obrazek pocita stranka (photo_edit.js), nahled i ulozeny soubor tedy vznikaji stejnym kodem. Tady je to ostatni:
open()    stahne original do pracovni slozky, HEIC prevede pomocny proces
cut()     necha v ai-env najit popredi (edit_worker.py), vysledkem je maska mask.png
erase()   necha v ai-env domalovat zacmarana mista; vysledkem je zaplata patch_<cislo>.png, kterou na fotku polozi stranka
stamps()  necha najit razitko telefonu nebo vypalene datum; vysledkem jsou tahy pro gumu (stamp_find.py)
redraw()  necha v ai-env fotku prekreslit podle zadani slovy; vysledkem je taky zaplata, jen pres celou fotku
color()   necha v ai-env obarvit cernobilou fotku; zaplata pres celou fotku, kresba zustava z originalu
layer()   prevezme od stranky preostrenou fotku, aby AI pocitala z ni; je to zaplata pres celou fotku
paint()   necha v ai-env z hrube malby udelat skutecnou vec; vysledkem je zaplata kolem malby
save()    k hotovemu obrazku prida datum, misto a fotoaparat originalu a ulozi ho do slozky nebo do Monumentu
Fotka pocitac neopusti. Filtry a orez zadnou AI nepotrebuji.
"""
import json, os, random, re, shutil, struct, subprocess, threading, time, secrets

import ai_env
import depth_photo
import exif_write
import pc_backup
import photo_dates
import qwen_edit
from photo_repair import free_path

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "edit_worker.py")
PAGES = [os.path.join(HERE, n) for n in ("photo_edit.js", "portrait.js", "refocus.js", "stamps.js")]
KEEP = 4                # tolik rozdelanych fotek muze byt otevrenych (stranka, dalsi okno, telefon)
RAW = (".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf")
AI = ("torch", "torchvision", "safetensors", "spandrel")
TEXT = 400              # nejdelsi zadani upravy slovy
THING = 200             # nejdelsi popis toho, co je namalovane
SENT = 150 << 20        # nejvetsi fotka poslana z telefonu
OVER = (None, "done", "error", "stopped")

LOCK = threading.Lock()
SAVING = threading.Lock()
JOBS = {}               # cislo -> rozdelana fotka, od nejstarsi


class EditError(ValueError):
    pass


def ai_ready():
    return ai_env.ai_ready(*AI)


def row(app, cid):
    with app.LOCK:
        c = app.CAT.tables["content"].get(cid) if app.CAT else None
        if not c or c.get("type") != 1 or c.get("deleted_at"):
            raise EditError("Upravit jde jen fotka z knihovny")
        return dict(c)


# ======================= rozdelana fotka =======================
def spawn(kind, job, **spec):
    """Spusti pomocny proces v ai-env a vydava jeho zpravy; chybu vyhodi jako EditError."""
    path = os.path.join(job["dir"], kind + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(spec, dir=job["dir"], models=os.path.join(ai_env.MODEL_DIR, "cutout"), parent=os.getpid()), f)
    with open(os.path.join(job["dir"], "worker.log"), "ab") as log:
        proc = subprocess.Popen([ai_env.ai_python(), WORKER, kind, path], cwd=HERE, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=log, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    job["proc"] = proc
    error, done = None, False
    try:
        if job["closed"] or job["stop"]:
            proc.kill()
        for line in proc.stdout:
            try:
                msg = json.loads(line.decode("utf-8"))
            except ValueError:
                continue            # knihovny si obcas neco vypisou samy
            error, done = msg.get("error") or error, done or msg.get("phase") == "done"
            yield msg
    finally:
        proc.stdout.close()
        proc.wait()
        job["proc"] = None
    if proc.returncode or not done:
        raise EditError(error or "Výpočet skončil předčasně")


def drop(job):
    job["closed"] = True
    proc = job["proc"]
    if proc:
        proc.kill()
    if not job["busy"]:         # jinak po sobe slozku uklidi prace, ktera v ni bezi
        shutil.rmtree(job["dir"], ignore_errors=True)


def background(job, work, state):
    """Pusti work() ve vlakne; state = klic, pod kterym stranka vidi prubeh nebo chybu."""
    def go():
        try:
            work()
        except Exception as e:
            job[state] = {"phase": "stopped" if job["stop"] else "error", "error": str(e)}
        with LOCK:
            job["busy"] -= 1
            gone = job["closed"] and not job["busy"]
        if gone:
            shutil.rmtree(job["dir"], ignore_errors=True)
    with LOCK:
        job["busy"] += 1
    threading.Thread(target=go, daemon=True).start()


def fetch(app, job, c):
    """Original po castech a stejne natoceny, jak ho ukazuje Monument."""
    cid = c["id"]
    with app.open_original(cid, stop=lambda: job["closed"]) as r:
        raw, header = r.read(), r.headers.get("X-Monument-Edits")
    if c.get("edited") and not header:      # s casti souboru popis uprav prijit nemusi
        with app.dev_open(app.image_path(cid, "orig")) as r:
            header = r.headers.get("X-Monument-Edits")
    turn = app.edit_rotation(header)
    job["edited"] = turn is None            # orez nebo filtr z mobilu, upravuje se original bez nich
    if c.get("edited") and c.get("checksum") and c.get("filesize") and len(raw) != c["filesize"]:
        turn = 0                            # misto originalu prisla kopie, ktera uz otocena je
    job["rotate"] = turn or 0
    adopt(job, raw)


def adopt(job, raw):
    """Prevezme soubor fotky; dal uz se nepozna, odkud prisel."""
    kind = "jpeg" if raw[:3] == b"\xff\xd8\xff" else "png" if raw[:4] == b"\x89PNG" else \
        "webp" if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP" else "heif" if raw[4:8] == b"ftyp" else None
    if kind is None:
        raise EditError("Tenhle formát fotky neumím upravit")
    name = os.path.join(job["dir"], "source.heic" if kind == "heif" else "source.jpg")     # pripona nerozhoduje, pozna se podle obsahu
    with open(name, "wb") as f:
        f.write(raw)
    if kind == "heif":
        if not ai_env.ai_ready("pi_heif"):
            raise EditError("Fotky HEIC umí Studio upravit, až když je nainstalovaná místní AI")
        for _ in spawn("decode", job):
            pass
        kind = "jpeg"
        with open(os.path.join(job["dir"], "source.jpg"), "rb") as f:
            raw = f.read()
    job["mime"] = "image/" + kind
    job["wide"] = kind == "jpeg" and exif_write.wide_gamut(raw)
    portrait = depth_photo.find(raw)            # portret z telefonu: snimek bez rozmazani a hloubka
    for name, data in zip(("plain.jpg", "depth.png"), portrait or ()):
        with open(os.path.join(job["dir"], name), "wb") as f:
            f.write(data)
    job["depth"] = portrait is not None
    job["load"] = {"phase": "done"}


def start(app, p, phone=False, people=False):
    """Otevre fotku; people = rovnou na ni najde popredi. Z telefonu je rozdelana vzdy jen jedna, aby nevytlacila upravy otevrene v pocitaci."""
    c = row(app, int(p["id"]))
    if (c.get("filename") or "").lower().endswith(RAW):
        raise EditError("Surová data (DNG) Studio upravit neumí")
    job = place(app, c, phone)

    def work():
        fetch(app, job, c)
        if people:
            cut(job)
    background(job, work, "load")
    return {"job": job["id"], "ai": ai_ready(), "installer": os.path.isfile(os.path.join(HERE, "install-ai.bat")),
            "qwen": qwen_edit.size()}


def receive(app, name, size):
    """Otevre fotku, ktera v Monumentu neni a kterou telefon posle po castech; Monument k tomu netreba."""
    if name.lower().endswith(RAW):
        raise EditError("Surová data (DNG) Studio upravit neumí")
    if not 0 < size <= SENT:
        raise EditError("Fotka je moc velká")
    job = place(app, {}, True)
    job["size"], job["load"] = size, {"phase": "send", "part": 0}
    return {"job": job["id"]}


def part(job, start, raw):
    """Dalsi kus poslane fotky. Vraci, odkud pokracovat; po poslednim kusu se fotka otevre."""
    path = os.path.join(job["dir"], "sent")
    with LOCK:
        have = os.path.getsize(path) if os.path.isfile(path) else 0
        if job["load"]["phase"] != "send" or job["closed"] or start != have or have + len(raw) > job["size"]:
            return {"from": have}
        with open(path, "ab") as f:
            f.write(raw)
        have += len(raw)
        whole = have == job["size"]
        job["load"] = {"phase": "load"} if whole else {"phase": "send", "part": have / job["size"]}

    def work():
        with open(path, "rb") as f:
            data = f.read()
        os.remove(path)
        adopt(job, data)
    if whole:
        background(job, work, "load")
    return {"from": have}


def place(app, c, phone):
    """Nova rozdelana fotka a jeji slozka."""
    root = os.path.join(app.CACHE_DIR, "edit")
    with LOCK:
        if not JOBS:
            shutil.rmtree(root, ignore_errors=True)     # co zbylo po minulem spusteni
        old = [JOBS.pop(k) for k in [k for k, j in JOBS.items() if phone and j["phone"]]]
        old += [JOBS.pop(k) for k in list(JOBS)[:max(0, len(JOBS) - KEEP + 1)]]
        jid = secrets.token_hex(8)     # cizi telefon ho nema jak uhodnout
        job = JOBS[jid] = {"id": jid, "row": c, "dir": os.path.join(root, jid), "load": {"phase": "load"}, "cut": None, "erase": None, "stamps": None, "redraw": None, "color": None, "paint": None,
                           "patches": {}, "cut_after": [], "stop": False,
                           "busy": 0, "closed": False, "proc": None, "phone": phone, "edited": False, "rotate": 0, "wide": False, "depth": False, "mime": ""}
        os.makedirs(job["dir"])
    for j in old:
        drop(j)
    return job


def find(jid, phone=False):
    job = JOBS.get(jid)
    if not job or job["phone"] != phone:
        raise EditError("Tahle úprava už tu není, otevři fotku znovu")
    return job


def close(jid):
    with LOCK:
        job = JOBS.pop(jid, None)
    if job:
        drop(job)
    return {"ok": True}


def working(job):
    return any((job[k] or {}).get("phase") not in OVER for k in ("cut", "erase", "stamps", "redraw", "color", "paint"))


def ready(job, after):
    """Overi, ze jde pocitat, a vrati zaplaty (vysledky gumy), ktere uz na fotce jsou."""
    if job["load"]["phase"] != "done":
        raise EditError("Fotka se ještě stahuje")
    if not ai_ready():
        raise EditError("Lokální AI není nainstalovaná")
    try:
        return [job["patches"][int(n)] for n in after or ()]
    except (KeyError, TypeError, ValueError):
        raise EditError("Tahle úprava už tu není, otevři fotku znovu") from None


def cut(job, after=None):
    after = ready(job, after)
    with LOCK:
        if job["cut"] and job["cut"]["phase"] not in ("error", "stopped") and job["cut_after"] == after:
            return {"ok": True}         # uz bezi nebo je hotovo
        if working(job):
            raise EditError("Počkej, až doběhne předchozí výpočet")
        job["cut"], job["cut_after"], job["stop"] = {"phase": "wait", "part": 0}, after, False

    def work():
        for msg in spawn("cut", job, rotate=job["rotate"], after=after):
            if msg.get("phase") not in (None, "done"):
                job["cut"] = {"phase": msg["phase"], "part": msg.get("part", 0)}
        job["cut"] = {"phase": "done"}
    background(job, work, "cut")
    return {"ok": True}


def strokes(raw, paint=False):
    """Tahy stetcem ze stranky: [{r: polomer, p: [[x, y], ...]}] v podilech rozmeru fotky. Malba ma navic c = barva "#rrggbb",
    prazdna gumuje, co je namalovane pred ni."""
    try:
        out = [{"r": float(s["r"]), "p": [[float(x), float(y)] for x, y in s["p"]]} for s in raw]
        if not out or not all(s["p"] and 0 < s["r"] < 1 and all(-1 < v < 2 for xy in s["p"] for v in xy) for s in out):
            raise ValueError
        if paint:
            for s, q in zip(out, raw):
                if not re.fullmatch(r"(#[0-9a-fA-F]{6})?", q["c"]):
                    raise ValueError
                s["c"] = q["c"]
            if not any(s["c"] for s in out):
                raise ValueError
    except (KeyError, TypeError, ValueError):
        raise EditError("Nejdřív něco namaluj" if paint else "Nejdřív začmárej, co má zmizet") from None
    return out


def patch(kind, job, after, **spec):
    """Spusti vypocet, jehoz vysledkem je zaplata na fotku. Po dokonceni je v job[kind] jeji cislo a poloha."""
    after = ready(job, after)
    with LOCK:
        if working(job):
            raise EditError("Počkej, až doběhne předchozí výpočet")
        job[kind], job["stop"] = {"phase": "wait", "part": 0}, False

    def work():
        n, got = len(job["patches"]) + 1, {}
        for msg in spawn(kind, job, rotate=job["rotate"], after=after, id=n, **spec):
            if msg.get("phase") == "done":
                got = {k: msg[k] for k in (*"xywhWH", "small") if k in msg}       # small = kvuli pameti v mensim rozliseni
            elif msg.get("phase"):
                job[kind] = {"phase": msg["phase"], "part": msg.get("part", 0)}
        job["patches"][n] = dict(got, id=n)
        job[kind] = dict(job["patches"][n], phase="done")
    background(job, work, kind)
    return {"ok": True}


def erase(job, raw, after=None):
    """Necha domalovat zacmarana mista."""
    return patch("erase", job, after, strokes=strokes(raw))


def stamps(app, job, after=None):
    """Necha na fotce najit razitko. K vypalenemu datu prida, jestli ho fotka v Monumentu potrebuje (chybi ji, nebo je podezrele)."""
    after = ready(job, after)
    if not ai_env.ai_ready("rapidocr"):
        raise EditError("Lokální AI není nainstalovaná")
    with LOCK:
        if working(job):
            raise EditError("Počkej, až doběhne předchozí výpočet")
        job["stamps"], job["stop"] = {"phase": "wait", "part": 0}, False

    def work():
        got = {}
        for msg in spawn("stamps", job, rotate=job["rotate"], after=after):
            if msg.get("phase") == "done":
                got = msg
            elif msg.get("phase"):
                job["stamps"] = {"phase": msg["phase"], "part": msg.get("part", 0)}
        undated = False
        if got.get("dates") and job["row"]:
            try:
                rows, bad, *_ = photo_dates.view(app)
                undated = job["row"]["id"] in bad and not photo_dates.held(rows[job["row"]["id"]])
            except photo_dates.DateError:
                pass
        job["stamps"] = dict(got, undated=undated)
    background(job, work, "stamps")
    return {"ok": True}


def redraw(job, text, keep=True, after=None, model=None):
    """Necha fotku prekreslit podle zadani. keep = popredi zustane z puvodni fotky; kazdy pokus vyjde trochu jinak."""
    text = re.sub(r"\s+", " ", text).strip() if isinstance(text, str) else ""
    if not text:
        raise EditError("Nejdřív napiš, co se má na fotce změnit")
    if len(text) > TEXT:
        raise EditError("Zadání je moc dlouhé, zkus ho zkrátit")
    return patch("redraw", job, after, text=text, keep=keep is not False, seed=random.randrange(1 << 31),
                 **({"model": "qwen"} if model == "qwen" else {}))


def color(job, after=None):
    """Necha obarvit cernobilou fotku; kazdy pokus vyjde trochu jinak."""
    return patch("color", job, after, seed=random.randrange(1 << 31))


def paint(job, raw, text="", after=None):
    """Necha z hrube malby udelat skutecnou vec. text = co to je, muze chybet; kazdy pokus vyjde trochu jinak."""
    text = re.sub(r"\s+", " ", text).strip() if isinstance(text, str) else ""
    if len(text) > THING:
        raise EditError("Zadání je moc dlouhé, zkus ho zkrátit")
    return patch("paint", job, after, strokes=strokes(raw, paint=True), text=text, seed=random.randrange(1 << 31))


def layer(jid, raw):
    """Preostrena fotka ze stranky jako zaplata pres celou fotku. Vraci jeji cislo a polohu."""
    job = find(jid)
    if job["load"]["phase"] != "done" or not job["depth"] or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR" or raw[25] != 6:
        raise EditError("Neplatný obrázek")
    w, h = struct.unpack_from(">II", raw, 16)
    with LOCK:
        if working(job):
            raise EditError("Počkej, až doběhne předchozí výpočet")
        n = len(job["patches"]) + 1
        with open(os.path.join(job["dir"], "patch_{}.png".format(n)), "wb") as f:
            f.write(raw)
        job["patches"][n] = {"x": 0, "y": 0, "w": w, "h": h, "W": w, "H": h, "id": n}
    return job["patches"][n]


def stop(job):
    job["stop"] = True
    proc = job["proc"]
    if proc:
        proc.kill()
    return {"ok": True}


def cutting():
    """Pocita prave AI na nejake fotce? Aktualizace Studia na ni pocka."""
    return any(working(j) for j in list(JOBS.values()))


def picture(job, kind, n=None):
    if kind == "source" and job["load"]["phase"] == "done":
        name, mime = "source.jpg", job["mime"]
    elif kind == "mask" and job["cut"] and job["cut"]["phase"] == "done":
        name, mime = "mask.png", "image/png"
    elif kind in ("plain", "depth") and job["depth"] and job["load"]["phase"] == "done":
        name, mime = ("plain.jpg", "image/jpeg") if kind == "plain" else ("depth.png", "image/png")
    elif kind == "patch" and str(n).isdigit() and int(n) in job["patches"]:
        name, mime = "patch_{}.png".format(int(n)), "image/png"
    else:
        raise EditError("Obrázek ještě není hotový")
    with open(os.path.join(job["dir"], name), "rb") as f:
        return mime, f.read()


# ======================= ulozeni kopie =======================
def taken(app, c):
    """Kdy fotka vznikla. Datum mohl clovek opravit, az kdyz byla otevrena, nebo ceka jen ve Studiu."""
    with app.LOCK:
        now = app.CAT.tables["content"].get(c.get("id")) if app.CAT else None
        c = dict(now) if now and now.get("checksum") == c.get("checksum") else c
    try:
        return photo_dates.true_time(app, c)
    except photo_dates.DateError:       # dates.json je poskozeny
        return app.shot_time(c)


def dress(app, job, raw):
    """Hotovy JPEG s EXIF originalu; datum a misto doplni nebo opravi katalog Monumentu."""
    c = job["row"]
    if job["mime"] == "image/jpeg":
        with open(os.path.join(job["dir"], "source.jpg"), "rb") as f:
            raw = exif_write.carry(raw, f.read())
    when, pos = taken(app, c), (c["geo_lat"], c["geo_lon"]) if c.get("geo_lat") and c.get("geo_lon") else None
    if when is not None and exif_write.taken(raw) == time.strftime("%Y:%m:%d %H:%M:%S", time.gmtime(when)):
        when = None         # datum uz sedi, at zustanou i zlomky sekund a pasmo
    return raw if when is None and pos is None else exif_write.stamp(raw, when, pos)


def save(app, q, raw):
    job, to = find(q.get("job")), q.get("to")
    ext = ".jpg" if raw[:3] == b"\xff\xd8\xff" else ".png" if raw[:4] == b"\x89PNG" else None
    folder = (q.get("dir") or "").strip()
    if job["load"]["phase"] != "done" or ext is None or to not in ("folder", "monument") or (to == "monument" and ext != ".jpg"):
        raise EditError("Neplatný obrázek")
    if to == "folder" and (not os.path.isabs(folder) or not os.path.isdir(folder)):
        raise EditError("Taková složka na tomto počítači není")
    c = job["row"]
    if ext == ".jpg":
        raw = dress(app, job, raw)
    base = re.sub(r"_(upraveno|edited)$", "", os.path.splitext(app.safe_name(c.get("filename"), c["id"]))[0])
    name = base + ("_edited" if q.get("lang") == "en" else "_upraveno") + ext
    shot = taken(app, c)
    wall = None if shot is None else time.mktime(time.gmtime(shot)[:8] + (-1,))
    if to == "folder":
        path = free_path(folder, name)
        try:
            with open(path, "wb") as f:
                f.write(raw)
            if wall is not None and wall >= 0:
                os.utime(path, (wall, wall))
        except OSError as e:
            os.remove(path)
            raise EditError("Do složky nejde zapisovat") from e
        return {"path": path}
    if not SAVING.acquire(timeout=60):
        raise EditError("Kopie se už ukládá")
    try:
        path = os.path.join(job["dir"], name)
        with open(path, "wb") as f:
            f.write(raw)
        try:
            cid, new = pc_backup.upload(path, len(raw), max(0, int(wall or 0)), app.backup_send, whole=True)
        except pc_backup.Refused as e:
            raise EditError("Zařízení kopii nepřijalo") from e
        except pc_backup.BackupError as e:
            raise EditError(str(e)) from e
        return {"cid": cid, "new": new}
    finally:
        SAVING.release()


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/edit.js":
        parts = []
        for page in PAGES:
            with open(page, encoding="utf-8") as f:
                parts.append(f.read())
        return "text/javascript; charset=utf-8", "\n".join(parts)
    if path == "/api/edit_status":
        job = find(q.get("job"))
        return "application/json", {k: job[k] for k in ("load", "cut", "erase", "stamps", "redraw", "color", "paint", "edited", "rotate", "wide", "depth")}
    if path == "/api/edit_image":
        return picture(find(q.get("job")), q.get("kind"), q.get("n"))
    return None


def post(app, path, p):
    if path != "/api/edit":
        return None
    act = p.get("do")
    if act == "open":
        return start(app, p)
    if act == "close":
        return close(p.get("job"))
    if act == "cut":
        return cut(find(p.get("job")), p.get("after"))
    if act == "erase":
        return erase(find(p.get("job")), p.get("strokes"), p.get("after"))
    if act == "stamps":
        return stamps(app, find(p.get("job")), p.get("after"))
    if act == "redraw":
        return redraw(find(p.get("job")), p.get("text"), p.get("keep"), p.get("after"), p.get("model"))
    if act == "color":
        return color(find(p.get("job")), p.get("after"))
    if act == "paint":
        return paint(find(p.get("job")), p.get("strokes"), p.get("text"), p.get("after"))
    if act == "stop":
        return stop(find(p.get("job")))
    raise EditError("Neznámá akce")
