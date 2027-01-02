"""The real phone entry of Monument Studio (phone_link.py) with made-up search results.

Prints its port, then answers one line for each line on the input: code, drop, off, on, taken, trips, marks, hidden, old, saved, films, shrunk or a JSON object {"text": [...], "said": [...],
"look": [[id, score], ...], "years": [...], "device": serial}.
"""
import hashlib, json, os, shutil, sys, tempfile, threading, time, types

sys.path.insert(0, sys.argv[1])
import monument_studio as ms
import phone_link as pl

folder = tempfile.mkdtemp()
pl.FILE, pl.CERT = os.path.join(folder, "phones.json"), os.path.join(folder, "key.pem")
ms.COVERS_FILE = os.path.join(folder, "covers.json")
ms.people_marks.FILE = os.path.join(folder, "marks.json")
ms.people_hidden.FILE = os.path.join(folder, "hidden.json")
ms.people_births.FILE = os.path.join(folder, "births.json")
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
pl.motion_store.store = lambda app: types.SimpleNamespace(overview=lambda: (data.get("moving", []), []))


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


def edit_spawn(kind, job, **spec):
    """In place of the real computation: "mask" and "patch" are the files it ends with, "at" where the patch belongs, "editing" the error."""
    edits.append([kind, {k: [p["id"] for p in v] if k == "after" else v for k, v in spec.items() if k not in ("rotate", "seed")}])
    yield {"phase": "run", "part": 0.4}
    while data.get("hold") and not job["stop"] and not job["closed"]:
        time.sleep(0.02)
    if job["stop"] or data.get("editing"):
        raise pl.photo_edit.EditError(data.get("editing") or "x")
    if kind == "stamps":        # "stamp" is what was found
        yield dict({"phase": "done", "strokes": [], "texts": [], "dates": [], "skip": None}, **data.get("stamp", {}))
        return
    shutil.copyfile(data["mask" if kind == "cut" else "patch"], os.path.join(job["dir"], "mask.png" if kind == "cut" else f"patch_{spec['id']}.png"))
    yield dict({"phase": "done"}, **({} if kind == "cut" else dict(zip("xywhWH", data["at"]))))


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


class Compressor:
    """In place of video_compress.Compressor: videos get to the state "becomes", "pictures" and "film" are shown."""

    def __init__(self):
        self.jobs, self.now, self.told = {}, [], []

    def add(self, ids, quality):
        for i in ids:
            self.told.append(["add", i, quality])
            self.jobs[i] = {"id": i, "name": "VID_{}.mp4".format(i), "state": "queued", "size": 9000000, "at": len(self.jobs)}
        self.turn()

    def originals(self, row):
        return {}

    def log_videos(self, ids):
        return {"log": [i for i in ids if i in data.get("log", [])], "unknown": data.get("unknown", 0)}

    def turn(self):
        self.now = []
        for j in self.jobs.values():
            if j["state"] == "queued" and str(j["id"]) in data.get("errors", {}):
                j.update(state="error", error=data["errors"][str(j["id"])])
            elif j["state"] == "queued" and data.get("becomes"):
                j.update(state=data["becomes"], new_size=3000000, score=95.4, losses=["telemetry"], pictures=1, error=data.get("error"))
            elif j["state"] == "queued" and not self.now:
                self.now = [{"id": j["id"], "phase": "encode", "part": 0.4}]

    def output(self, cid):
        return data["film"] if self.jobs.get(cid, {}).get("state") == "ready" else None

    def picture(self, cid, n, new):
        return data["pictures"][new] if n == 0 and self.output(cid) else None

    def tell(what):
        def f(self, cid):
            self.told.append([what, cid])
            if self.jobs.get(cid, {}).get("state") in (None, "done") and not (what == "discard" and cid in self.jobs):
                raise pl.video_compress.CompressError("Video už je v jiném stavu, obnov stránku")
            if what == "replace" and cid in data.get("refuse", []):
                raise pl.video_compress.CompressError("Video už je v jiném stavu, obnov stránku")
            if what in ("discard", "undo"):
                del self.jobs[cid]
            elif what == "replace" and data.get("slow"):
                self.jobs[cid].update(state="send")
            else:
                self.jobs[cid].update(state="review", lost=["place"]) if what == "replace" and data.get("lose") else self.jobs[cid].update(state="done")
        return f

    discard, undo, retry, accept_loss = tell("discard"), tell("undo"), tell("retry"), tell("accept_loss")
    one = tell("replace")

    def replace(self, ids):
        for i in ids:
            self.one(i)


compressor = Compressor()


def newest(link, p):
    if "app" not in data:
        return {"app": None}
    with open(data["app"], "rb") as f:
        raw = f.read()
    return {"app": {"code": data["code"], "name": "9.9", "size": len(raw), "sha256": data.get("sha256") or hashlib.sha256(raw).hexdigest(), "news": data.get("news", [])}}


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
taken, edits = [], []
pl.qwen_edit.size = lambda: data.get("qwen", 0)
pl.photo_edit.ai_ready = lambda: data["describe"]
pl.photo_edit.spawn = edit_spawn
pl.photo_edit.row = lambda app, cid: {"id": cid, "filename": "a.jpg"}
pl.photo_edit.fetch = lambda app, job, c: job.update(load={"phase": "done"})
pl.photo_edit.adopt = lambda job, raw: (edits.append(["sent", hashlib.sha1(raw).hexdigest()]), job.update(load={"phase": "done"}))
pl.photo_edit.ai_env.ai_ready = lambda *a: data["describe"]
pl.photo_edit.photo_dates.view = lambda app: ({i: {} for i in data.get("undated", [])}, data.get("undated", []))
pl.photo_edit.photo_dates.held = lambda row: False
# "stamps" are photos with one, "stamped" those that were said to have a copy without it
pl.stamps.lists = lambda app: {"stamps": [i for i in data.get("stamps", []) if i not in said], "stamped": [i for i, w in said.items() if w == "done"], "unread": 4, "info": {}}
pl.stamps.mark = lambda app, cid, what: said.update({cid: what}) or {"ok": True}
said = {}
pl.phone_videos.WAIT = 0.05
pl.phone_videos.pc_backup.ALL = lambda: True


def share():
    if data.get("share") is False:
        raise OSError("off")


def quick(path, size, progress, sha1):
    """In place of the network drive: "filed" is the number that the device gives to the video, without it the device takes nothing."""
    if "filed" not in data:
        raise pl.phone_videos.NotFiled("?")
    with open(path, "rb") as f:
        raw = f.read()
    progress(size)
    taken.append([os.path.basename(path), hashlib.sha1(raw).hexdigest()])
    return data["filed"], True


class Fresh:
    """In place of fresh_videos.py: "smaller" is what is stored instead of a video, "making" how long that takes."""
    links = {}

    def known(self, sha1, row):
        return self.links.get(sha1)

    def shrink(self, path, sha1, stop, progress):
        if "smaller" not in data:
            return None
        for n in range(data.get("making", 0)):
            progress(n / 100)
            time.sleep(0.02)
        small = os.path.join(folder, "small.mp4")
        with open(small, "wb") as f:
            f.write(data["smaller"].encode())
        return types.SimpleNamespace(path=small, size=len(data["smaller"]), sha1=hashlib.sha1(data["smaller"].encode()).hexdigest(), drop=lambda: None)

    def link(self, sha1, was, cid, small):
        self.links[sha1] = {"id": cid, "size": small.size, "sha1": small.sha1, "was": was}
        app.CAT.tables["content"][cid] = {"user_id": 100, "checksum": "sum"}


fresh = Fresh()
# nobody listens on the first address, like on a network card the phone cannot reach
app = types.SimpleNamespace(write_atomic=write, CONFIG={"serial": "serial"}, local_ips=lambda: ["127.0.0.2", "127.0.0.1"], share_trips=ms.share_trips, LOCK=threading.RLock(), CAT=None, shot_time=lambda c: 0, CACHE_DIR=folder,
                            my_user_id=lambda cat: 100, may_start=lambda asked: True, SHARE=types.SimpleNamespace(import_dir=lambda: share()), QUICK=types.SimpleNamespace(send=quick),
                            OpError=ms.OpError, get_fresh=lambda: fresh, get_films=lambda: films, film_status=lambda: {"dir": folder}, film_plan=plan, film_start=start,
                            get_compress=lambda: compressor, compress_status=lambda: {"ffmpeg": True, "gpu": data["describe"], "resting": False,
                                                                                      "settling": False, "now": compressor.now, "jobs": list(compressor.jobs.values()), "past": data.get("past", {})})


def compress(link, p, real=pl.POSTS["/link/compress"]):
    """Studio before PR 91 does not send what it has done before."""
    out = real(link, p)
    return dict(out, past=data["past"]) if p.get("do") == "state" and "past" in data else out


pl.POSTS["/link/compress"] = compress
sorting = []


def kinds(app):
    """"kinds" is what is known already, "later" what comes once the sorting was started and asked about."""
    if sorting and sorting[-1] == "busy":
        sorting[-1] = "done"
        data["kinds"] = data.pop("later")
        busy = True
    else:
        busy = False
    return {"ready": True, "busy": busy, "error": None, "unread": 3, "todo": "later" in data, "kinds": dict({k: [] for k in pl.photo_kinds.KINDS}, **data.get("kinds", {}))}


def who(link, p):
    """Who the faces could be: {"who": [answers, one for each time it is asked, the last one stays]}."""
    pl._same_device(link, p)
    data.setdefault("asked", []).append(p["faces"])
    return data["who"].pop(0) if len(data["who"]) > 1 else data["who"][0]


pl.POSTS["/link/who"] = lambda link, p: who(link, p) if data.get("who") else {"ready": False, "busy": False, "seen": 0, "of": 0, "people": [], "odd": []}


def work(link, p):
    """"work" is what is going on, as Studio tells it."""
    pl._same_device(link, p)
    return data.get("work", {"down": False, "jobs": []})


def best(link, p):
    """"best" are photos of any year, those that do not fit in "count" come when something is swapped."""
    pl._same_device(link, p)
    if "best" not in data:
        return {"failed": "empty"}
    b, do = chosen.setdefault(p["year"], {"ids": None, "out": [], "count": 3, "videos": True}), p.get("do")
    ids = b["ids"] if b["ids"] is not None else data["best"][:b["count"]]
    if do == "set":
        b.update(count=p["count"], videos=p["videos"])
        ids = data["best"][:b["count"]]
    elif do in ("remove", "swap"):
        b["out"] += p["ids"]
        more = [i for i in data["best"] if i not in b["out"] and i not in ids]
        b["ids"] = ids = [i for i in p["seen"] if i not in p["ids"]] + (more[:len(p["ids"])] if do == "swap" else [])
    elif do == "reset":
        b.update(ids=None, out=[])
        ids = data["best"][:b["count"]]
    return {"year": p["year"], "ids": ids, "count": b["count"], "videos": b["videos"], "edited": b["ids"] is not None, "of": len(data["best"])}


def approve(link, p):
    """"approve" is the list; the answers are written down, those in "refuse" fail once."""
    pl._same_device(link, p)
    if p["do"] == "list":
        return data.get("approve", {"failed": "empty"})
    if p["id"] in data.get("refuse", []):
        data["refuse"].remove(p["id"])
        return {"failed": "refused"}
    answers.append([p["do"], p["id"], p.get("s", p.get("deg", p.get("kept")))])
    return {}


def series(link, p):
    """"series" is the list, "guess" the proposal for any of them. Dates are written down, photos in "stuck" are not accepted."""
    pl._same_device(link, p)
    if p["do"] == "list":
        gone = set()
        for what, ids in [a for a in answers if a[0] in ("set", "keep", "back")]:
            ids = frozenset(i[0] if what == "set" else i for i in ids)
            gone = gone - {ids} if what == "back" else gone | {ids}
        return {"series": [g for g in data["series"] if frozenset(g["ids"]) not in gone]} if "series" in data else {"failed": "empty"}
    if p["do"] == "look":
        return data["guess"]
    answers.append([p["do"], [[i["id"], i["s"]] for i in p["items"]] if p["do"] == "set" else p["ids"]])
    return {"left": len([i for i in p["items"] if i["id"] in data.get("stuck", [])])} if p["do"] == "set" else {}


def check(link, p):
    """"copies" are as Studio tells them, "copied" is {state: {month: [photos]}}."""
    pl._same_device(link, p)
    if "id" not in p:
        return {"ready": True, "mine": 1234, "copies": data.get("copies", [])}
    if p["id"] not in [c["id"] for c in data["copies"]]:
        return {"failed": "gone"}
    months = data["copied"].get(p["state"], {})
    return {"ids": months[p["month"]]} if "month" in p else {"months": [[m, len(ids)] for m, ids in sorted(months.items(), reverse=True)]}


def person(link, p):
    """"offers" are the answers, one for each time it is asked, the last one stays. What is refused is remembered as in Studio."""
    pl._same_device(link, p)
    if p["do"] in ("no", "back"):
        ms.people_hidden.put(app, p["faces"], p["person"], p["do"] == "no")
        answers.append([p["do"], p["person"], p["faces"]])
        return {}
    if p["do"] == "learn":
        answers.append(["learn", p["person"]])
    left = data.get("offers", [{"ready": False, "busy": False, "why": "install"}])
    return left.pop(0) if len(left) > 1 else left[0]


def ages(link, p):
    """Birthdays are put together as in Studio. "check" are the answers about suspicious faces, one for each time it is asked, "merged" {person: [faces]},
    "places" {face: [photos]}. What is confirmed or moved is written down and no longer told; "stays" is why a move fails once."""
    pl._same_device(link, p)
    do = p["do"]
    if do == "born":
        for who, day, at in p["born"] + data.pop("born", []):
            if at > births.get(who, (None, 0))[1]:
                births[who] = day, at
        return {"born": [[who, day, at] for who, (day, at) in births.items()]}
    if do in ("state", "start"):
        if do == "start":
            answers.append(["start"])
        left = data.get("check", [{"ready": False, "busy": False, "why": "install", "done": 0, "of": 0, "at": None, "people": {}, "items": []}])
        now = left.pop(0) if len(left) > 1 else left[0]
        return dict(now, items=[x for x in now["items"] if (x["person"], x["at"]["cid"]) not in settled])
    if do == "faces":
        return {"faces": [f for f in data["merged"][str(p["person"])] if (p["person"], f["cid"]) not in settled]}
    if do == "photos":
        return {"photos": data["places"][str(p["face"])]}
    if do == "change" and "stays" in data:
        return {"failed": data.pop("stays")}
    answers.append([do, p["person"]] + ([p["to"], p["faces"]] if "faces" in p else [p["to"], p.get("face"), p["ids"]] if do == "change" else [p["ids"]]))
    hit = {(p["person"], i) for i in p.get("ids", [])} | {(p["person"], f["cid"]) for f in data.get("merged", {}).get(str(p["person"]), []) if f["f"] in p.get("faces", [])}
    hit |= {(x["person"], x["at"]["cid"]) for c in data.get("check", []) for x in c["items"] if x["person"] == p["person"] and x["face"] in p.get("faces", [])}
    settled.difference_update(hit) if do == "back" else settled.update(hit)
    return dict({"marked": 0, "late": False}, **data.get("moved", {})) if do == "change" else {"ok": True}


births, settled = {}, set()
chosen, answers = {}, []
pl.POSTS.update({"/link/ages": ages, "/link/work": work, "/link/best": best, "/link/approve": approve, "/link/series": series, "/link/check": check, "/link/person": person})
pl.photo_kinds.view = kinds
pl.photo_kinds.start = lambda: sorting.append("busy")
app.WATCH = types.SimpleNamespace(phone=lambda: data.get("monument", {"state": "ok"}),
                                  told=lambda: data.update(monument={"state": "down", "kind": "storage", "since": 1}))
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
    elif line == "marks":
        answer = json.dumps(ms.people_marks.share(app, []))
    elif line == "hidden":
        answer = json.dumps(sorted(ms.people_hidden.shown(app)))
    elif line == "old":         # a version that did not share trips
        del pl.POSTS["/link/trips"], pl.POSTS["/link/repair"], pl.POSTS["/link/film"], pl.POSTS["/link/app"], pl.POSTS["/link/compress"], pl.POSTS["/link/marks"], pl.POSTS["/link/hidden"], pl.POSTS["/link/video"], pl.POSTS["/link/small"], pl.POSTS["/link/motion"], pl.POSTS["/link/cutout"], pl.POSTS["/link/edit"], pl.POSTS["/link/kinds"], pl.POSTS["/link/who"], pl.POSTS["/link/stamps"], pl.POSTS["/link/work"], pl.POSTS["/link/best"], pl.POSTS["/link/approve"], pl.POSTS["/link/series"], pl.POSTS["/link/check"], pl.POSTS["/link/ages"], pl.POSTS["/link/person"]
    elif line == "taken":
        answer = json.dumps(taken)
    elif line == "edits":
        answer = json.dumps(edits)
    elif line == "answers":
        answer = json.dumps(answers)
    elif line == "said":
        answer = json.dumps(said)
    elif line == "open":
        answer = json.dumps(len(pl.photo_edit.JOBS))
    elif line == "saved":
        answer = json.dumps(saved)
    elif line == "films":
        answer = json.dumps(asked_films)
    elif line == "shrunk":
        answer = json.dumps(compressor.told)
    elif line == "asked":
        answer = json.dumps(asked)
    elif line in ("on", "off"):
        link.switch(line == "on")
    else:
        new = json.loads(line)
        if "device" in new:
            app.CONFIG["serial"] = new["device"]
        ms.people_marks.share(app, new.pop("marks", []))
        for face, person, on in new.pop("hidden", []):      # said in Studio
            ms.people_hidden.put(app, [face], person, on)
        if "trips" in new:      # chosen in Studio
            write(ms.COVERS_FILE, json.dumps({"trips": new.pop("trips")}))
        if "share" in new or ("kinds" in new or "stamps" in new) and not app.CAT:
            app.CAT = types.SimpleNamespace(tables={"content": {}})
        begin = new.pop("begin", [])     # on the page of Studio
        data.update(new)
        compressor.add(begin, "normal")
        compressor.turn()
    print(answer, flush=True)
