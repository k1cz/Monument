# -*- coding: utf-8 -*-
"""
Uklid podle obsahu a lidi: malovanky, obrazky s textem, obrazovky, doklady, prazdne snimky a vsechno z WhatsAppu.

Co na obrazku je, pozna kind_worker.py v prostredi ai-env/ z popisu obrazu, ktere uz ma index hledani podle obsahu. Ze zarizeni
pritom necte nic a trva to par sekund. Kategorie je jen odhad, proto se nic nepredvybira a maze jen clovek, do kose.
"Bez pojmenovanych lidi" neznamena smeti: patri tam i krajiny, vylety a obliceje, ktere jeste nikdo nepojmenoval.
"""
import json
import os
import subprocess
import threading
import zlib

import ai_env
import ai_search
import video_source

# Cemu se obrazek podoba nejvic. "photo" jsou obycejne fotky a jejich vety jsou tu hlavne proto, aby se do ostatnich skupin
# nedostalo, co se jim jen podoba (dite, ktere kresli, clovek u pocitace). Vektory vet jsou v photo_kinds.bin; po zmene vet
# se prepocitaji prikazem  ai-env\Scripts\python kind_worker.py prompts
PROMPTS = {
    "draw": [
        "a child's drawing", "a digital drawing made in a drawing app", "a colouring page",
        "line art on a white background", "a drawing made with crayons or felt-tip pens", "a cartoon illustration",
        "anime art", "a scribble on a white background", "a coloured-in picture of a mermaid", "a pencil sketch",
        "a painting", "a silhouette drawing", "a digital illustration of a hand holding fruit"],
    "graphic": [
        "a greeting card with text", "a meme with text", "a poster or flyer", "a logo", "an infographic", "clip art",
        "a christmas wishes card", "an advertisement", "a sticker"],
    "blank": [
        "a blank white image", "a plain solid color image", "a black image"],
    "screen": [
        "a screenshot of a phone", "a screenshot of a computer", "a screenshot of a chat conversation",
        "a screenshot of a web page", "a photo of a computer screen", "a photo of a television screen",
        "a photo of a monitor showing text"],
    "doc": [
        "a document with text", "a receipt", "a page of a book", "handwritten notes", "an identity card",
        "a school worksheet", "a price tag or product label", "a whiteboard with writing", "a menu", "a qr code",
        "a paper map"],
    "photo": [
        "a photo of a person", "a family photo", "a photo of a child", "a photo of a group of people",
        "a landscape photo", "a photo of a city street", "a photo of food", "a photo of an animal",
        "a photo of a room", "a photo of a building", "a photo of a car", "a night photo",
        "a photo of plants and flowers", "a photo of the sky", "a blurry photo", "a photo of an object on a table",
        "a photo of water", "a photo of snow and mountains", "a photo of a concert", "a black and white photograph",
        "a photo of a cake", "a photo of a toy", "a photo of a christmas tree", "a photo of a wall",
        "a photo of a sculpture in a museum", "a photo of a mural or graffiti", "a photo of a street sign",
        "a close-up photo of skin", "a photo of a costume or face painting", "a photo of a sports event",
        "a photo of the ground", "a dark photo", "a photo of children drawing at a table",
        "a photo of a person using a computer", "a photo of a laptop on a desk",
        "a photo of a room with a television", "a photo of an electronic device", "a photo of a product box",
        "a photo of a billboard", "a photo of a person holding a book", "a photo of a car emblem",
        "a photo of a wristwatch", "a medical scan", "a photo of a restaurant",
        "a photo portrait with a plain background", "a photo of a medal", "a photo of a t-shirt",
        "a photo of a shop", "a photo of fireworks", "a photo of a jigsaw puzzle or board game",
        "a photo of an airport", "a photo of a car dashboard", "a photo of a museum exhibit",
        "a photo of a decorated easter egg"],
}
FILE = os.path.join(ai_env.APP_DIR, "photo_kinds.bin")      # radek pro kazdou vetu, 1152 x float16
KINDS = [k for k in PROMPTS if k != "photo"]
SURE = 0.5                  # od jake pravdepodobnosti se obrazek do skupiny zaradi
_lock = threading.Lock()
_job = {"proc": None, "error": None}


def edition():
    """Otisk vet a vektoru. Kdyz se zmeni, zaradi se vsechno znovu."""
    with open(FILE, "rb") as f:
        return zlib.crc32(json.dumps([PROMPTS, SURE]).encode() + f.read())


def _sorted(items):
    """({druh: [id]}, kolik fotek ceka na zarazeni, kolik jich jeste neni v indexu); items = {id: verze}"""
    kinds = {k: [] for k in KINDS}
    if not os.path.isfile(ai_search.db_file()):
        return kinds, 0, len(items)
    db = ai_search.open_index(ai_search.db_file())
    try:
        known = {}
        if db.execute("SELECT v FROM meta WHERE k='kinds'").fetchone() == (edition(),):
            known = {c: (ver, kind) for c, ver, kind in db.execute("SELECT cid, ver, kind FROM kind")}
        ready = {c for c, ver in db.execute("SELECT cid, ver FROM done WHERE kind='look' AND ok=1") if items.get(c) == ver}
    finally:
        db.close()
    todo = 0
    for c in ready:
        ver, kind = known.get(c, (None, ""))
        if ver != items[c]:
            todo += 1
        elif kind in kinds:
            kinds[kind].append(c)
    return kinds, todo, len(items) - len(ready)


def view(app):
    """Vlastni polozky podle obsahu, puvodu a lidi. U videi zarizeni obliceje nehleda, takze v seznamech lidi nejsou."""
    with app.LOCK:
        lib = app.view_library()
        own = {c["id"]: c for c in app.own_items(app.CAT)}
        items = {i: ver for i, _, ver in app.ai_items()[0] if i in own}
        faces = {r.get("content_id") for r in app.CAT.tables["facecontent"].values()}
        rev = app.REV
        names = {i: c.get("filename") or "" for i, c in own.items()}
        size = {i: c.get("filesize") or 0 for i, c in own.items()}
        photos = {i for i, c in own.items() if c["type"] == 1}
        plain = [i for i in photos if not own[i].get("camera_id")]
    known = {i for p in lib["people"] for i in p["ids"]} & photos
    kinds, todo, unread = _sorted(items)
    kinds.update(wa=[i for i, n in names.items() if video_source.WHATSAPP.search(n)], plain=plain)
    nobody = photos - known
    return dict(status(), rev=rev, kinds=kinds, todo=todo, unread=unread, stranger=sorted(nobody & faces),
                noface=sorted(nobody - faces), size={i: size[i] for i in nobody.union(*kinds.values())})


def junk(app, ids):
    """Z techto polozek: ({id malovanek, obrazku s textem, obrazovek, dokladu, prazdnych a z WhatsAppu}, kolik fotek jeste neni zarazenych)"""
    with app.LOCK:
        content = app.CAT.tables["content"]
        items = {i: ver for i, video, ver in app.ai_items()[0] if not video and i in ids}
        found = {i for i in ids if video_source.WHATSAPP.search(content[i].get("filename") or "")}
    kinds, todo, unread = _sorted(items)
    if todo and not _job["error"]:       # priste uz budou zarazene; ze zarizeni se pritom nic necte
        start()
    return found.union(*kinds.values()), todo + unread


def status():
    return {"ready": ai_env.ai_ready("numpy"), "busy": bool(_job["proc"]), "error": _job["error"]}


def start():
    with _lock:
        if _job["proc"] or not ai_env.ai_ready("numpy") or not os.path.isfile(ai_search.db_file()):
            return
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0
        with open(os.path.join(ai_search.AI_CACHE, "kind.log"), "wb") as log:
            proc = subprocess.Popen([ai_env.ai_python(), os.path.join(ai_env.APP_DIR, "kind_worker.py"), "sort"],
                                    stdin=subprocess.DEVNULL, stdout=log, stderr=log, cwd=ai_env.APP_DIR, creationflags=flags,
                                    env=dict(os.environ, AI_DB=ai_search.db_file(), PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
        _job.update(proc=proc, error=None)

    def follow():
        code = proc.wait()
        _job.update(proc=None, error="Rozpoznávání nečekaně skončilo" if code else None)
    threading.Thread(target=follow, daemon=True).start()


def get(app, path):
    if path == "/api/kinds":
        return view(app) if app.CAT else {}
    if path == "/api/kinds_status":
        return status()
    return None


def post(path):
    if path != "/api/kinds":
        return None
    start()
    return status()
