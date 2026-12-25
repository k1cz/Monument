"""The real phone entry of Monument Studio (phone_link.py) with made-up search results.

Prints its port, then answers one line for each line on the input: code, drop, off, on, trips, old, saved, films or a JSON object {"text": [...], "said": [...],
"look": [[id, score], ...], "years": [...], "device": serial}.
"""
import hashlib, json, os, shutil, sys, tempfile, threading, time, types

sys.path.insert(0, sys.argv[1])
import monument_studio as ms
import phone_link as pl

folder = tempfile.mkdtemp()
pl.FILE, pl.CERT = os.path.join(folder, "phones.json"), os.path.join(folder, "key.pem")
ms.COVERS_FILE = os.path.join(folder, "covers.json")
data = {"text": [], "said": [], "look": [], "describe": True}
asked = []


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def look(q, lang):
    asked.append([q, lang])
    if not data["describe"]:
        raise RuntimeError("off")
    return [[i, s, 0] for i, s in data["look"]]


pl.ai_search.status = lambda: {"installed": data["describe"], "done": {}}
pl.ai_search.find_text = lambda q: {"text": [{"id": i, "x": ""} for i in data["text"]],
                                    "speech": [{"id": i, "x": "", "t": 1.0} for i in data["said"]]}
pl.ai_search.find_look = look


def work(app, job, cid):
    """In place of the real computation: "pictures" are files to show before and after, "repair" is the error it ends with."""
    job["phase"] = "run"
    while data.get("hold") and not job["cancel"]:
        time.sleep(0.02)
    if job["cancel"]:
        job["phase"] = "cancelled"
    elif data.get("repair"):
        job.update(phase="error", error=data["repair"])
    else:
        for kind, path in zip(("before", "after"), data["pictures"]):
            shutil.copyfile(path, os.path.join(job["dir"], kind + ".jpg"))
        job.update(phase="done", w=1200, h=900)


def save(app, p):
    if p["to"] != "monument" or photo_repair.find(p["job"])["phase"] != "done":
        raise photo_repair.RepairError("?")
    saved.append(p["strength"])
    return {"cid": 1, "new": len(saved) == 1}


class Films:
    """In place of highlights.Studio: "film" is the file it ends with, "trouble" the error."""
    job, made = None, []

    def films(self):
        return self.made

    def music(self):
        return "Piseň.mp3"


def plan(p):
    asked_films.append(p)
    ids = [i for i in p.get("ids", range(700, 760)) if i not in p["skip"]]
    chosen = ids[:p["seconds"] // 5]
    return {"picks": [{"id": i, "v": 0, "text": "Rovinj" if n == 0 else ""} for n, i in enumerate(chosen)], "of": len(ids), "seconds": 5 * len(chosen)}


def start(p):
    asked_films.append(p)
    if films.job and not films.job["finished"]:
        raise ms.highlights.FilmError("Ještě se skládá předchozí sestřih")
    films.job = {"id": str(len(asked_films)), "phase": "load", "done": 1, "total": len(p["ids"]), "skipped": [], "finished": False, "cancel": False,
                 "error": "", "path": ""}

    def run(job):
        job["phase"] = "render"
        while data.get("hold") and not job["cancel"]:
            time.sleep(0.02)
        if data.get("trouble"):
            job["error"] = data["trouble"]
        elif not job["cancel"]:
            job["path"] = data["film"]
            films.made = [{"path": data["film"], "name": p["title"] + " " + p["subtitle"], "cover": p["ids"][0], "seconds": 5 * len(p["ids"]), "made": 1}]
        job["finished"] = True
    threading.Thread(target=run, args=(films.job,), daemon=True).start()
    return {"job": films.job["id"]}


films, asked_films = Films(), []
pl.ffmpeg_tool.find = lambda: ("ffmpeg", "ffprobe") if data["describe"] else None


def newest(link, p):
    if "app" not in data:
        return {"app": None}
    with open(data["app"], "rb") as f:
        raw = f.read()
    return {"app": {"code": data["code"], "name": "9.9", "size": len(raw), "sha256": data.get("sha256") or hashlib.sha256(raw).hexdigest()}}


def app_file(link, p):
    if p.get("sha256") != newest(link, p)["app"]["sha256"]:
        raise pl.OtherDevice("?")
    return pl.File(data["app"], p["from"], os.path.getsize(data["app"]), "application/vnd.android.package-archive")


pl.POSTS.update({"/link/app": newest, "/link/app_file": app_file})
saved = []
photo_repair = pl.photo_repair
photo_repair.ai = lambda: types.SimpleNamespace(MODEL_DIR=folder) if data["describe"] else None
photo_repair.row = lambda app, cid: {"width": 1200, "height": 900, "filename": "a.jpg"}
photo_repair.work, photo_repair.save = work, save
# nobody listens on the first address, like on a network card the phone cannot reach
app = types.SimpleNamespace(write_atomic=write, CONFIG={"serial": "serial"}, local_ips=lambda: ["127.0.0.2", "127.0.0.1"], share_trips=ms.share_trips, shot_time=lambda c: 0, CACHE_DIR=folder,
                            OpError=ms.OpError, get_films=lambda: films, film_status=lambda: {"dir": folder}, film_plan=plan, film_start=start)
link = pl.Link(app, 0, "127.0.0.1")
link.switch(True)
texts = []
matrix = pl.qr_code.matrix
pl.qr_code.matrix = lambda raw: texts.append(raw.decode()) or matrix(raw)
print(link.port, flush=True)
for line in sys.stdin:
    line, answer = line.strip(), "ok"
    if line == "code":
        link.new_code()
        answer = texts[-1]
    elif line == "drop":
        for phone in link.status()["phones"]:
            link.drop(phone["id"])
    elif line == "names":
        answer = json.dumps([p["name"] for p in link.phones])
    elif line == "trips":
        answer = json.dumps(ms.trip_choices())
    elif line == "old":         # a version that did not share trips
        del pl.POSTS["/link/trips"], pl.POSTS["/link/repair"], pl.POSTS["/link/film"], pl.POSTS["/link/app"]
    elif line == "saved":
        answer = json.dumps(saved)
    elif line == "films":
        answer = json.dumps(asked_films)
    elif line == "asked":
        answer = json.dumps(asked)
    elif line in ("on", "off"):
        link.switch(line == "on")
    else:
        new = json.loads(line)
        if "device" in new:
            app.CONFIG["serial"] = new["device"]
        if "trips" in new:      # chosen in Studio
            write(ms.COVERS_FILE, json.dumps({"trips": new.pop("trips")}))
        data.update(new)
    print(answer, flush=True)
