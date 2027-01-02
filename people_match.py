# -*- coding: utf-8 -*-
"""
Kdo je nejspis na nepojmenovanych oblicejich: Studio je porovna s obliceji, ktere uz clovek potvrdil.

Pocita se jen v pocitaci (people_worker.py v ai-env/) a z nahledu. Potvrzene obliceje se berou jen z nahledu, ktere uz Studio na disku ma;
od Monumentu se ctou nejvys nahledy fotek, na ktere se clovek prave pta. Podoba obliceju je v cache/people/ (git ji ignoruje).
Nic se samo nikomu neprirazuje, vysledek je jen nabidka.
"""
import collections, contextlib, hashlib, http.client, json, os, sqlite3, subprocess, threading, time, urllib.request

import ai_env, people_births, people_hidden, studio_log

MODELS = {      # soubor: (adresa, sha256, velikost); AuraFace v1 a SFace Apache 2.0, YuNet MIT
    "auraface.onnx": ("https://huggingface.co/fal/AuraFace-v1/resolve/af6d057c9b0ec4071d4c49c80e3539258798b609/glintr100.onnx",
                      "a7933ea5330113b01c9b60351d8f4c33003f145d8470ac5f0e52ee2effe25c60", 260694151),
    "sface.onnx": ("https://huggingface.co/opencv/face_recognition_sface/resolve/3d7082438a6e4551e840c9b2bb60b71e8da4b524/face_recognition_sface_2021dec.onnx",
                   "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79", 38696353),
    "yunet.onnx": ("https://huggingface.co/opencv/face_detection_yunet/resolve/3cc26e7f1014a5ee5d74a42acee58bafc9d0a310/face_detection_yunet_2023mar.onnx",
                   "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4", 232589)}
MOST_FACES = 400            # v jednom dotazu
LOOK = 48                   # kolik fotek z vyberu se prohledne
PART = 8                    # po kolika se prubezne odpovida
CELL = 150                  # kolik potvrzenych obliceju jednoho cloveka z jednoho pulroku staci; s 20 se pletly deti
EACH = 5                    # kolik fotek volneho obliceje staci k tomu, aby se poznalo, ci je
STEP = 400                  # po kolika prectenych obliceji se nabidka u lidi prubezne prepocita
SMALL = 300                 # tolik obliceju se docte samo (asi minuta); delsi uceni spousti clovek
OFFERS = 200                # kolik obliceju se u cloveka nabidne najednou
FEW = 3                     # s mene potvrzenymi obliceji se nenabizi nic
REST = 60                   # s: po padu programu se nabidka hned nezkousi znovu
FIRST = 240                 # bez tolika potvrzenych obliceju se jeste neodpovida (prochazi se stridave vsichni lide a obdobi)
IDLE = 300                  # s: jak dlouho po posledni praci nechat program v pameti
KEEP = 20                   # odpovedi v pameti


class WhoError(ValueError):
    pass


def folder():
    return os.path.join(ai_env.MODEL_DIR, "faces")


def installed():
    return ai_env.ai_ready("numpy", "onnxruntime", "cv2")


def ready():
    return installed() and all(os.path.isfile(os.path.join(folder(), n)) for n in MODELS)


def spread(rows):
    """Z radku [(obdobi, den, plocha, ...)] nejdriv ruzne dny, v nich nejvetsi obliceje."""
    seen, ranked = collections.Counter(), []
    for r in sorted(rows, key=lambda r: -r[2]):
        ranked.append((seen[r[1]], -r[2], r))
        seen[r[1]] += 1
    ranked.sort(key=lambda x: x[:2])
    return [r for _, _, r in ranked]


class Matcher:
    def __init__(self, app):
        self.app, self.cond, self.proc, self.thread, self.now = app, threading.Condition(), None, None, None
        self.jobs, self.todo = collections.OrderedDict(), collections.deque()
        self.read, self.keys = {}, None         # {id: klic} uz spocitanych; stav souboru, ze ktereho jsou
        self.offered, self.want = None, False   # nabidky pro vsechny lidi; ma se volne obliceje ucit cely cas?
        self.counted, self.broken = (None, 0), 0
        self.look, self.checked = False, None   # ma se zkontrolovat, jestli potvrzene obliceje sedi? a jak to naposledy dopadlo
        self.more = 0               # zvysi se, kdyz na disku pribyly nahledy, ktere katalog nijak nezmenily
        self.learn = None           # kolik potvrzenych obliceju uz je prectenych a kolik jich ma byt
        self.setup = {"busy": False, "done": 0, "size": sum(m[2] for m in MODELS.values()), "error": None}

    # ------- co se ma cist -------
    def _rows(self, mine, have):
        """{id radku: (radek, klic obrazku, cas)} pro obliceje, ktere vybere mine(radek, osoba, potvrzeno); volat pod app.LOCK."""
        app, out = self.app, {}
        content, live = app.CAT.tables["content"], {i["id"]: i for i in app.view_library()["items"]}
        for r, pid, ok in app.face_links(app.CAT):
            cid = r.get("content_id")
            if cid in live and r.get("width") and (have is None or cid in have) and mine(r, pid, ok):
                box = [r.get(k) or 0 for k in ("posx", "posy", "width", "height")]
                key = "{}:{}:{}".format(str(content[cid].get("checksum"))[:12], live[cid].get("r", 0), ",".join(map(str, box)))
                out[r["id"]] = r, key, app.shot_time(content[cid]), box, pid
        return out

    def _task(self, i, row):
        return [i, row[1], self.app.thumb_path(row[0]["content_id"]), row[3]]

    def _have(self):
        """Cisla fotek, jejichz nahled uz je na disku."""
        try:
            return {int(n[:-7]) for n in os.listdir(self.app.THUMB_DIR) if n.endswith("_tn.jpg") and n[:-7].isdigit()}
        except OSError:
            return set()

    def free(self):
        """({oblicej: [id, ...]}, radky, kolik obliceju zadny nahled nema): obliceje, ktere nikdo nepotvrdil, neodmitl ani neodlozil."""
        app, have = self.app, self._have()
        with app.LOCK:
            faces, people = app.CAT.tables["face"], app.CAT.tables["person"]
            away = {f for f, p in people_hidden.shown(app) if p == people_hidden.NOBODY}
            rows = self._rows(lambda r, pid, ok: not ok and r.get("face_id") not in away and faces.get(r.get("face_id"), {}).get("status") == app.FACE_GUESS
                              and not (people.get(pid) or {}).get("name"), None)
        by, all_faces = collections.defaultdict(list), set()
        for i, row in rows.items():
            f = row[0]["face_id"]
            all_faces.add(f)
            if row[0]["content_id"] in have:
                by[f].append((0, row[2] and int(row[2] // 86400), row[3][2] * row[3][3], i))
        return {f: [r[3] for r in spread(v)[:EACH]] for f, v in by.items()}, rows, len(all_faces) - len(by)

    def known(self):
        """Potvrzene obliceje pojmenovanych lidi, stridave z ruznych lidi a obdobi, aby i nedokonceny seznam byl vyvazeny."""
        have = self._have()
        with self.app.LOCK:
            people = {k for k, p in self.app.CAT.tables["person"].items() if p.get("name")}
            rows = self._rows(lambda r, pid, ok: ok and pid in people, have)
        cells = collections.defaultdict(list)
        for i, row in rows.items():
            t = row[2]
            cells[row[4], None if t is None else int(t // (365.25 * 43200))].append((0, t and int(t // 86400), row[3][2] * row[3][3], i))
        lists = [[r[3] for r in spread(c)[:CELL]] for _, c in sorted(cells.items(), key=lambda c: (c[0][0], c[0][1] or 0))]
        order = [l[n] for n in range(CELL) for l in lists if n < len(l)]
        return [(i, rows[i]) for i in order]

    def confirmed(self):
        """Vsechny potvrzene obliceje pojmenovanych lidi, jejichz nahled je na disku."""
        have = self._have()
        with self.app.LOCK:
            people = {k for k, p in self.app.CAT.tables["person"].items() if p.get("name")}
            return list(self._rows(lambda r, pid, ok: ok and pid in people, have).items())

    def asked(self, faces):
        """Fotky vyberu v poradi, v jakem se prohlednou: stridave jednotlive obliceje a v nich ruzne dny."""
        with self.app.LOCK:
            rows = self._rows(lambda r, pid, ok: r.get("face_id") in faces, None)
        by = collections.defaultdict(list)
        for i, row in rows.items():
            by[row[0]["face_id"]].append((0, row[2] and int(row[2] // 86400), row[3][2] * row[3][3], i))
        lists = [[r[3] for r in spread(v)] for _, v in sorted(by.items(), key=lambda v: -len(v[1]))]
        order = [l[n] for n in range(max(map(len, lists), default=0)) for l in lists if n < len(l)]
        return [(i, rows[i]) for i in order[:LOOK]]

    # ------- dotaz -------
    def ask(self, faces):
        if not isinstance(faces, list) or not 0 < len(faces) <= MOST_FACES or not all(type(f) is int and f > 0 for f in faces):
            raise WhoError("Nejsou vybrané žádné obličeje")
        if not self.app.CAT or not ready():
            return {"ready": False}
        key = frozenset(faces)
        with self.cond:
            job = self.jobs.get(key)
            # po potvrzeni dalsich obliceju nebo zmene katalogu plati nova odpoved
            if job is None or not job["busy"] and (job["rev"] != self.app.REV or job["failed"]) and time.time() - job["at"] > 5:
                job = self.jobs[key] = {"busy": True, "rev": self.app.REV, "at": time.time(), "people": [], "odd": [], "other": {}, "seen": 0, "of": 0, "failed": False}
                self.todo.append((key, job))
                while len(self.jobs) > KEEP and not next(iter(self.jobs.values()))["busy"]:
                    self.jobs.popitem(last=False)
                if self.thread is None:
                    self.thread = threading.Thread(target=self._run, daemon=True)
                    self.thread.start()
                self.cond.notify_all()
            self.jobs.move_to_end(key)
            return dict({k: v for k, v in job.items() if k not in ("rev", "at", "failed")}, ready=True, learn=self.learn)

    # ------- prace -------
    def _start(self):
        os.makedirs(os.path.join(self.app.CACHE_DIR, "people"), exist_ok=True)
        flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS if os.name == "nt" else 0
        with open(os.path.join(self.app.CACHE_DIR, "people", "worker.log"), "wb") as log:
            self.proc = subprocess.Popen([ai_env.ai_python(), "-u", os.path.join(ai_env.APP_DIR, "people_worker.py")], stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=log, cwd=ai_env.APP_DIR, creationflags=flags,
                                         env=dict(os.environ, FACE_MODELS=folder(), FACE_DB=self._file(),
                                                  PYTHONIOENCODING="utf-8", PYTHONUTF8="1"))
        self._read()

    def _read(self):
        line = self.proc.stdout.readline()
        if not line:
            raise OSError("people_worker.py ended, see cache/people/worker.log")
        return json.loads(line)

    def _tell(self, do, **kw):
        self.proc.stdin.write(json.dumps(dict(kw, do=do)).encode() + b"\n")
        self.proc.stdin.flush()
        return self._read()

    def _run(self):
        while True:
            self.now, failed = None, False
            try:
                self._start()
                self._work()
            except Exception as e:
                failed, self.broken = True, time.time()
                studio_log.note("error", "People: {!r}".format(e), ("people", type(e).__name__))
                with self.cond:
                    for j in [self.now] + [j for _, j in self.todo]:
                        if j:
                            j.update(busy=False, failed=True)
                    self.todo.clear()
            self.learn = None
            p, self.proc = self.proc, None
            if p:
                for pipe in (p.stdin, p.stdout):
                    with contextlib.suppress(OSError):
                        pipe.close()
                try:
                    p.wait(10)
                except subprocess.TimeoutExpired:
                    p.kill()
            with self.cond:
                if failed or not self.todo and not self.want and not self.look:
                    self.want = self.look = False
                    self.thread = None
                    return

    def _vectors(self, rows):
        """Spocita, co z radku [(id, radek)] jeste chybi."""
        rows = [(i, r) for i, r in rows if self.read.get(i) != r[1]]
        if rows:
            self._tell("vectors", rows=[self._task(i, r) for i, r in rows])
            self.read.update((i, r[1]) for i, r in rows)

    def _left(self, rows):
        return [(i, r) for i, r in rows if self.read.get(i) != r[1]]

    def _refs(self, known, without=(), face=False):
        with self.app.LOCK:
            names = {k for k, p in self.app.CAT.tables["person"].items() if p.get("name")}
        return [[i, r[4], r[2]] + [r[0].get("face_id")] * face for i, r in known if r[4] in names and r[0]["face_id"] not in without]

    def _work(self):
        with self.app.LOCK:
            keep = list(self.app.CAT.tables["facecontent"])
        self._tell("forget", keep=keep)
        self._load()
        rev, free, fresh, full, rest = None, None, 0, None, []
        while True:
            with self.cond:
                want, look = self.want, self.look
                ask = self.todo[0] if self.todo else None
                idle = rev == self._state() and not ask and not left and not look and (not want or free is not None and not more and not fresh)
                if idle:
                    self.learn = None
                    self.want = False
                    if not self.cond.wait_for(lambda: self.todo or self.want or self.look, IDLE):
                        return
                    continue
            if rev != self._state():        # mezitim nekdo neco potvrdil; co uz je spocitane, se neopakuje
                rev, known = self._state(), self.known()
                left, free, more, fresh, full, rest = self._left(known), None, [], 0, None, []
                whole = len(left)
            if ask and len(known) - len(left) >= min(FIRST, len(known)):
                with self.cond:
                    self.now = self.todo.popleft()[1]
                self._answer(self.now, ask[0], known)
                self.now = None
                continue
            if want and free is None:
                free, rows, missing = self.free()
                order = sorted(free, key=lambda f: -len(free[f]))
                more = self._left([(free[f][n], rows[free[f][n]]) for n in range(EACH) for f in order if n < len(free[f])])
                whole, fresh = len(left) + len(more), 1
            if look and full is None:
                full = self.confirmed()
                rest = self._left(full)
                whole = len(left) + len(rest) + len(more)
            if left or rest or more:
                part = left or rest or more
                self.learn = whole - len(left) - len(rest) - len(more), whole
                self._vectors(part[:PART])
                del part[:PART]
                fresh += PART
            if look and not left and not rest:
                born, at = people_births.times(self.app), time.time()
                got = self._tell("check", ask=[[i, r[4], r[0].get("face_id"), r[2]] for i, r in full], refs=self._refs(known, face=True), born=born)
                with self.cond:
                    self.checked, self.look, full = dict(got, rev=rev, born=born, at=at, whom={i: r[4] for i, r in full}), False, None
                continue
            if want and not left and free is not None and fresh and (not more or fresh > STEP):
                no = collections.defaultdict(list)
                for f, p in people_hidden.shown(self.app):
                    if f in free and p:
                        no[f].append(p)
                got = self._tell("offers", faces={f: [[i, rows[i][2]] for i in ids] for f, ids in free.items()}, refs=self._refs(known), born=people_births.times(self.app), **{"not": no})
                self.offered = {"rev": rev, "rows": got["offers"], "seen": len(free), "missing": missing, "whole": not more}
                fresh = 0

    # ------- kontrola potvrzenych -------
    def check(self, start=False):
        """Stav kontroly, jestli potvrzene obliceje sedi; vysledek je v self.checked. Dlouhe uceni spousti clovek."""
        out = {"ready": bool(self.app.CAT) and ready(), "busy": False, "why": None, "done": 0, "of": 0}
        if not out["ready"]:
            return dict(out, why="install")
        got, broken = self.checked, self.broken and time.time() - self.broken < REST and not start and not self.look
        if broken:
            return dict(out, why="down")
        if not self.look and (start or got is None or got["born"] != people_births.times(self.app)):
            if not start:
                self._load()
                left = len(self._left(self.confirmed()))
                if left > SMALL:
                    return dict(out, why="learn", of=left)
            with self.cond:
                self.look = True
                if self.thread is None:
                    self.thread = threading.Thread(target=self._run, daemon=True)
                    self.thread.start()
                self.cond.notify_all()
        if self.look:
            at, of = self.learn or (0, 0)
            out.update(busy=True, done=at, of=of)
        return out

    # ------- nabidka u cloveka -------
    def _state(self):
        return self.app.REV, self.more

    def renew(self):
        """Pribyly nahledy: nabidka se priste spocita znovu i s nimi."""
        self.more += 1

    def _file(self):
        return os.path.join(self.app.CACHE_DIR, "people", "vectors.db")

    def _load(self):
        """Ktere obliceje uz jsou spocitane, aby slo rict, kolik jich zbyva, i kdyz program nebezi."""
        try:
            st = os.stat(self._file())
            if self.keys != (st.st_mtime_ns, st.st_size):
                db = sqlite3.connect(self._file())
                try:
                    self.read = dict(db.execute("SELECT id, key FROM vec"))
                finally:
                    db.close()
                self.keys = st.st_mtime_ns, st.st_size
        except (OSError, sqlite3.Error):
            self.read = {}

    def _count(self):
        """Kolik obliceju se jeste musi spocitat; pocita se jednou pro kazdou podobu katalogu."""
        if self.counted[0] != self._state():
            rev = self._state()
            self._load()
            free, rows, _ = self.free()
            self.counted = rev, len(self._left(self.known())) + len(self._left([(i, rows[i]) for ids in free.values() for i in ids]))
        return self.counted[1]

    def person(self, pid, start=False):
        """Volne obliceje, ktere jsou nejspis tenhle clovek."""
        app = self.app
        out = {"ready": bool(app.CAT) and ready(), "busy": False, "why": None, "seen": 0, "of": 0, "missing": 0, "faces": []}
        if not out["ready"]:
            return dict(out, why="install")
        with app.LOCK:
            p = app.CAT.tables["person"].get(pid) if type(pid) is int else None
            if not p or not p.get("name"):
                raise WhoError("Tenhle člověk už mezi lidmi není")
            mine = sum(1 for _, q, ok in app.face_links(app.CAT) if ok and q == pid)
            rev = self._state()
        if mine < FEW:
            return dict(out, why="few")
        o = self.offered
        done = o is not None and o["rev"] == rev and o["whole"]
        broken = self.broken and time.time() - self.broken < REST and not start and not self.want
        if not done and not broken and not self.want:
            left = self._count()
            if left > SMALL and not start:
                return dict(out, why="learn", of=left)
            with self.cond:
                self.want = True
                if self.thread is None:
                    self.thread = threading.Thread(target=self._run, daemon=True)
                    self.thread.start()
                self.cond.notify_all()
        if o:       # po potvrzeni nebo odmitnuti plati zbytek stare nabidky, nez se spocita nova
            out.update(seen=o["seen"], of=o["seen"], missing=o["missing"], faces=self._still([r for r in o["rows"] if r[1] == pid], pid))
        if broken and not done:
            out.update(why="down")
        elif not done:
            at, of = self.learn or (0, 0)
            out.update(busy=True, why="learn", seen=at, of=of)
        return out

    def _still(self, rows, pid):
        """Co je porad volne; katalog se od vypoctu mohl zmenit."""
        app, out = self.app, []
        with app.LOCK:
            faces, people, away = app.CAT.tables["face"], app.CAT.tables["person"], people_hidden.shown(app)
            for f, _, sure, _ in rows:
                face = faces.get(f) or {}
                if face.get("status") == app.FACE_GUESS and not (people.get(face.get("person_id")) or {}).get("name") and \
                        (f, pid) not in away and (f, people_hidden.NOBODY) not in away:
                    out.append({"id": f, "sure": bool(sure)})
        return out[:OFFERS]

    def refuse(self, pid, faces, on):
        if not isinstance(faces, list) or not 0 < len(faces) <= MOST_FACES or not all(type(f) is int and f > 0 for f in faces) or type(pid) is not int or pid <= 0:
            raise WhoError("Nejsou vybrané žádné obličeje")
        try:
            people_hidden.put(self.app, faces, pid, on)
        except people_hidden.HiddenError as e:
            raise WhoError(str(e)) from e

    def _answer(self, job, faces, refs):
        rows, seen = self.asked(faces), []
        refs = self._refs(refs, faces)
        no = collections.defaultdict(list)
        for f, p in people_hidden.shown(self.app):
            if f in faces and p:
                no[f].append(p)
        job["of"] = len(rows)
        for n in range(0, len(rows), PART):
            part = []
            for i, row in rows[n:n + PART]:
                try:
                    if self.app.get_thumb(row[0]["content_id"]):
                        part.append((i, row))
                except self.app.DeviceDown:         # bez Monumentu staci nahledy, ktere uz tu jsou
                    pass
            self._vectors(part)
            seen += [[i, r[0]["face_id"], r[0]["content_id"], r[2]] for i, r in part]
            if seen:
                got = self._tell("who", ask=seen, refs=refs, born=people_births.times(self.app), **{"not": no})
                job.update(people=[{"person": p, "level": v} for p, v in got["people"]], odd=got["odd"], seen=got["seen"])
                # cely oblicej (v Monumentu az 128 fotek) je odlisny, kdyz je odlisna aspon polovina jeho prohlednutych fotek
                n, other = collections.Counter(r[1] for r in seen), collections.defaultdict(list)
                for f, _, p in got["odd"]:
                    other[f].append(p)
                job["other"] = {f: collections.Counter(ps).most_common(1)[0][0] for f, ps in other.items() if 2 * len(ps) >= n[f]}
        job["busy"] = False

    # ------- model -------
    def fetch(self):
        if not installed():
            raise WhoError("Lokální AI není nainstalovaná")
        with self.cond:
            if self.setup["busy"] or ready():
                return
            self.setup.update(busy=True, done=0, error=None)
        threading.Thread(target=self._fetch, daemon=True).start()

    def _fetch(self):
        error = None
        try:
            os.makedirs(folder(), exist_ok=True)
            for name, (url, sha, size) in MODELS.items():
                path, h = os.path.join(folder(), name), hashlib.sha256()
                if os.path.isfile(path):
                    self.setup["done"] += size
                    continue
                with urllib.request.urlopen(url, timeout=60) as r, open(path + ".tmp", "wb") as f:
                    while piece := r.read(1 << 20):
                        f.write(piece)
                        h.update(piece)
                        self.setup["done"] += len(piece)
                if h.hexdigest() != sha:
                    os.remove(path + ".tmp")
                    raise WhoError("Stažený model je poškozený, zkus to znovu.")
                os.replace(path + ".tmp", path)
        except WhoError as e:
            error = str(e)
        except (OSError, http.client.HTTPException) as e:
            studio_log.note("error", "Face model: {!r}".format(e), ("people", "model"))
            error = "Model se nepodařilo stáhnout. Zkontroluj připojení k internetu."
        self.setup.update(busy=False, error=error)


MATCHER = None


def matcher(app):
    global MATCHER
    with app.LOCK:
        if MATCHER is None:
            MATCHER = Matcher(app)
        return MATCHER


def pictures(app, faces):
    """Totez co one_per_face, ale s ukazkou, jejiz nahled uz na disku je, aby stranka nic necetla z Monumentu."""
    have, wanted = matcher(app)._have(), {f["id"] for f in faces}
    with app.LOCK:
        live, by = {i["id"] for i in app.view_library()["items"]}, collections.defaultdict(list)
        for r in app.CAT.tables["facecontent"].values():
            if r.get("face_id") in wanted and r.get("content_id") in live:
                by[r["face_id"]].append(r)
        return [dict(app.face_box(max((r for r in by[f["id"]] if r["content_id"] in have), key=app.face_area)), f=f["id"], sure=f["sure"],
                     n=len({r["content_id"] for r in by[f["id"]]}), y=app.years(by[f["id"]]))
                for f in faces if any(r["content_id"] in have for r in by[f["id"]])]


def post(app, path, p):
    if path not in ("/api/who", "/api/person_offers"):
        return None
    m, do = matcher(app), p.get("do")
    if do == "setup":
        m.fetch()
    if path == "/api/who":
        out = m.ask(p["faces"]) if "faces" in p else {"ready": ready()}
    else:
        if do in ("no", "back"):
            m.refuse(p.get("person"), p.get("faces"), do == "no")
        out = m.person(p.get("person"), do == "learn")
        out["faces"] = pictures(app, out["faces"])
    return out if out["ready"] else dict(out, setup=dict(m.setup, can=installed()))
