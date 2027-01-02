#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Pracuje v prostredi ai-env/ a spousti ho ai_search.py, ne uzivatel.

  setup   stahne modely
  index   projde knihovnu a ulozi popis obrazu, text ve fotkach a rec z videi do cache/ai/index.db
  look    odpovida na dotazy "co je na fotce"; model bezi na procesoru, aby nebral pamet karty

Fotky cte jen pres bezici Monument Studio na tomhle pocitaci, pristupovy klic k zarizeni vubec nezna.
Se spoustejicim procesem mluvi radky JSON; kdyz se mu zavre stdin, skonci.
"""
import collections
import concurrent.futures
import contextlib
import io
import json
import locale
import os
import queue
import re
import shutil
import sqlite3
import sys
import threading
import time
import urllib.error
import urllib.request

import ai_env
from ai_search import fold, open_index
from tag_names import TAG_CS

LOOK_MODEL = ("google/siglip2-so400m-patch14-384", "e8e487298228002f3d8a82e0cd5c8ea9c567f57f")
SPEECH_MODEL = ("Systran/faster-whisper-large-v3", "edaa852ec7e145841d8ffdb056a99866b5f0a478")
CZECH_MODEL = ("Helsinki-NLP/opus-mt-cs-en", "577d2053d249b476aefec9524a37ec945ccbd331")
SIDE = 384                  # strana obrazku, na kterou je model uceny
BATCH = 32
FRAME_EVERY = 4             # sekund mezi snimky videa
FRAMES_MAX = 40
TRIES = 3                   # kolikrat zkusit polozku, ktera nejde precist
OCR_SCORE = 0.6
OCR_THREADS = 3
STOP = threading.Event()
LOADING = threading.Lock()   # nacitani modelu meni nastaveni spolecne celemu procesu, dva najednou by se pomichaly
STUDIO = os.environ.get("STUDIO_URL", "http://127.0.0.1:8787")
DB_FILE = os.environ.get("AI_DB", os.path.join(ai_env.APP_DIR, "cache", "ai", "index.db"))

# Whisper si v tichu vymysli titulky, na kterych se ucil.
MADE_UP = re.compile(r"titulky vytvo|johnyx|hradeckesluzby|www\.|děkuj\w* za (pozornost|sledování)|thanks? for watching"
                     r"|subtitles? by|amara\.org|odběr|subscribe", re.I)


def say(**kw):
    print(json.dumps(kw), flush=True)


def model_dir(model):
    return os.path.join(ai_env.MODEL_DIR, model[0].split("/")[1])


def setup():
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    from huggingface_hub import snapshot_download
    for model in (LOOK_MODEL, SPEECH_MODEL, CZECH_MODEL):
        print("Downloading", model[0], flush=True)
        snapshot_download(model[0], revision=model[1], local_dir=model_dir(model), ignore_patterns=["*.md", "tf_model.h5"])
    import torch
    print("Graphics card:", torch.cuda.get_device_name(0) if torch.cuda.is_available() else "not usable, the CPU will be slow")


# ======================= index =======================
def open_db():
    return open_index(DB_FILE)


class Offline(Exception):
    pass


class Pace:
    """Setrne cteni ze zarizeni. Monument je maly pocitac a pod soustavnym ctenim se umi odpojit od site.

    Kolik se cte najednou a kdy zarizeni potrebuje pauzu, hlida Studio spolecne pro vsechny ulohy; kdyz zarizeni
    mlci, odpovi 503. Tady se k tomu pridava: velke soubory (fs) jen po jednom a po kazdem odpocinek, a pri mlceni
    minuta klidu, jeden dotaz a kdyz to nebyl jen zadrhel, konec.
    """
    REST = 1.0                      # odpocinek po velkem souboru jako nasobek delky cteni
    WAIT = 60                       # vterin klidu pred jedinym dalsim dotazem
    ROUNDS = 5                      # kolik zadrhelu bez jedineho uspechu mezi nimi

    def __init__(self):
        self.big, self.lock, self.back, self.rounds = threading.Lock(), threading.Lock(), 0.0, 0

    def read(self, work, big=False, rest=0):
        with self.big if big else contextlib.nullcontext():
            while True:
                with self.lock:             # nekdo prave ceka na zarizeni: cekaji vsichni
                    pass
                if STOP.is_set():
                    raise InterruptedError
                start = time.monotonic()
                try:
                    out = work()
                    self.rounds = 0
                    if big:
                        STOP.wait(min(max((time.monotonic() - start) * self.REST, rest), 60))
                    return out
                except urllib.error.HTTPError as e:
                    if e.code != 503:
                        raise               # jen tahle polozka
                except OSError:
                    pass
                self.calm_down()

    def calm_down(self):
        failed = time.monotonic()
        with self.lock:
            if self.back > failed:          # mezitim to vyresilo jine vlakno
                return
            if STOP.is_set():
                raise InterruptedError
            self.rounds += 1
            say(waiting=True)
            if STOP.wait(self.WAIT):
                raise InterruptedError
            if self.rounds <= self.ROUNDS and device_settled():     # jen zadrhel
                self.back = time.monotonic()
                say(waiting=False)
                return
            STOP.set()      # vypadek: skoncit, znovu nas spusti Studio, az bude zarizeni 10 minut v poradku
            raise Offline("Zařízení neodpovídá")


PACE = Pace()


def fetch(path, dest=None):
    """Precte neco ze Studia. Chyba jedne polozky je HTTPError, vypadek zarizeni Offline."""
    def work():
        with urllib.request.urlopen(STUDIO + path, timeout=120) as r:
            if dest is None:
                return r.read()
            size = int(r.headers.get("Content-Length") or 0)
            if size + 2 ** 30 > shutil.disk_usage(os.path.dirname(dest)).free:
                raise RuntimeError("Na disku není dost místa")
            with open(dest, "wb") as f:
                shutil.copyfileobj(r, f, 1 << 20)
            if size and os.path.getsize(dest) != size:
                raise OSError("incomplete download")
            return dest
    return PACE.read(work, big="size=fs" in path, rest=5 if dest else 0)


def device_settled():
    """Jeden lehky dotaz na zarizeni; stav posledni doby si pamatuje Studio."""
    try:
        with urllib.request.urlopen(STUDIO + "/api/ping", timeout=30) as r:
            if json.loads(r.read())["status"] != 200:
                return False
        with urllib.request.urlopen(STUDIO + "/api/ai_settled", timeout=30) as r:
            return json.loads(r.read())["settled"]
    except Exception:
        return False


def pil(raw):
    from PIL import Image
    return Image.open(io.BytesIO(raw)).convert("RGB")


class Look:
    """SigLIP 2: obrazek i vetu (i cesky) prevede na vektor; cim blizsi vektory, tim lepsi shoda."""

    def __init__(self, part, device):
        import torch
        import transformers
        transformers.logging.set_verbosity_error()
        self.torch, self.device = torch, device
        self.dtype = torch.float16 if device == "cuda" else torch.float32
        cls = transformers.SiglipVisionModel if part == "image" else transformers.SiglipTextModel
        with LOADING:
            self.net = cls.from_pretrained(model_dir(LOOK_MODEL), dtype=self.dtype).to(device, self.dtype).eval()
        self.batch = BATCH
        if part == "text":
            from tokenizers import Tokenizer
            self.tok = Tokenizer.from_file(os.path.join(model_dir(LOOK_MODEL), "tokenizer.json"))
            self.tok.no_padding()       # soubor ma zapnute doplneni na 64, <eos> by pak skoncilo az za nim
            self.eos = self.tok.token_to_id("<eos>")

    def _norm(self, v):
        v = v.float()
        return (v / v.norm(dim=-1, keepdim=True)).cpu().numpy()

    def images(self, pics):
        import numpy as np
        a = np.stack([np.asarray(p.resize((SIDE, SIDE), 2), dtype=np.uint8) for p in pics])
        out, i = [], 0
        while i < len(a):
            try:
                with self.torch.inference_mode():
                    x = self.torch.from_numpy(a[i:i + self.batch]).to(self.device).permute(0, 3, 1, 2).to(self.dtype)
                    out.append(self._norm(self.net(pixel_values=x / 127.5 - 1).pooler_output))
                i += self.batch
            except self.torch.cuda.OutOfMemoryError:
                self.torch.cuda.empty_cache()
                if self.batch == 1:
                    raise
                self.batch //= 2
        return np.concatenate(out)

    def texts(self, texts):
        ids = []
        for t in texts:         # model je uceny na malych pismenech a presne 64 znackach
            row = self.tok.encode(t.lower(), add_special_tokens=False).ids[:63] + [self.eos]
            ids.append(row + [0] * (64 - len(row)))
        with self.torch.inference_mode():
            return self._norm(self.net(input_ids=self.torch.tensor(ids, device=self.device)).pooler_output)


def cuda():
    import torch
    return "cuda" if torch.cuda.is_available() else "cpu"


class Progress:
    def __init__(self):
        self.lock, self.stages = threading.Lock(), {}

    def start(self, stage, total):
        self.stages[stage] = [0, total, collections.deque(maxlen=200)]
        self.tell(stage)

    def step(self, stage, n=1):
        with self.lock:
            s = self.stages[stage]
            s[0] += n
            s[2].append((time.time(), s[0]))
        self.tell(stage)

    def tell(self, stage):
        done, total, seen = self.stages[stage]
        left = None
        if len(seen) > 5 and seen[-1][1] > seen[0][1]:
            left = round((total - done) * (seen[-1][0] - seen[0][0]) / (seen[-1][1] - seen[0][1]))
        say(stage=stage, done=done, total=total, left=left)


class Indexer:
    def __init__(self):
        self.db, self.dblock = open_db(), threading.Lock()
        self.prog = Progress()
        self.broken = collections.Counter()     # nezdary za sebou, podle druhu prace
        self.items = [tuple(r) for r in json.loads(fetch("/api/ai_items"))["items"]]     # (id, video, verze), nejnovejsi prvni

    def todo(self, kind, want):
        with self.dblock:       # text a videa se ptaji ze dvou vlaken pres jedno spojeni
            done = set(self.db.execute(
                "SELECT cid, ver FROM done WHERE kind=? AND (ok=1 OR tries>=?)", (kind, TRIES)).fetchall())
        return [r for r in self.items if want(r) and (r[0], r[2]) not in done]

    def save(self, kind, item, vecs=None, texts=None, ok=True):
        """Vysledek jedne polozky v jedne transakci; stary vysledek teze polozky nahradi."""
        cid, _, ver = item
        with self.dblock, self.db:
            if vecs is not None:
                if self.db.execute("DELETE FROM vec WHERE cid=? AND kind=?", (cid, kind)).rowcount:
                    self.db.execute("UPDATE meta SET v=v+1 WHERE k='gen'")
                self.db.executemany("INSERT INTO vec(cid,kind,t,v) VALUES(?,?,?,?)",
                                    [(cid, kind, t, v.astype("float16").tobytes()) for t, v in vecs])
            if texts is not None:
                self.db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM txt WHERE cid=? AND kind=?)", (cid, kind))
                self.db.execute("DELETE FROM txt WHERE cid=? AND kind=?", (cid, kind))
                for n, (t, s) in enumerate(texts):
                    # veta muze preteci do dalsiho useku, proto se hleda i v nem
                    more = texts[n + 1][1] if kind == "speech" and n + 1 < len(texts) else ""
                    rid = self.db.execute("INSERT INTO txt(cid,kind,t,body) VALUES(?,?,?,?)", (cid, kind, t, s)).lastrowid
                    self.db.execute("INSERT INTO fts(rowid,body) VALUES(?,?)", (rid, fold(s + " " + more)))
            self.db.execute("INSERT INTO done(cid,kind,ver,ok,tries) VALUES(?,?,?,?,1) ON CONFLICT(cid,kind) DO UPDATE SET "
                            "tries=CASE WHEN ver=excluded.ver THEN tries+1 ELSE 1 END, ver=excluded.ver, ok=excluded.ok",
                            (cid, kind, ver, int(ok)))

    def forget_deleted(self):
        """Co uz v zarizeni neni, nema co delat ani v indexu. Pri podezrele velkem ubytku radsi nic."""
        known = {r[0] for r in self.db.execute("SELECT DISTINCT cid FROM done")}
        alive = set(json.loads(fetch("/api/ai_items"))["known"])
        gone = known - alive
        if not gone or len(gone) > max(200, len(known) // 5):
            return
        with self.dblock, self.db:
            for c in gone:
                self.db.execute("DELETE FROM fts WHERE rowid IN (SELECT id FROM txt WHERE cid=?)", (c,))
                for t in ("txt", "vec", "done", "turn", "kind"):
                    self.db.execute("DELETE FROM {} WHERE cid=?".format(t), (c,))
            self.db.execute("UPDATE meta SET v=v+1 WHERE k='gen'")

    def ahead(self, todo, load, workers):
        """Stahuje dopredu ve vice vlaknech a vraci (polozka, vysledek | None) v poradi."""
        with concurrent.futures.ThreadPoolExecutor(workers) as ex:
            it, q = iter(todo), collections.deque()
            try:
                while not STOP.is_set():
                    while len(q) < workers * 4:
                        r = next(it, None)
                        if r is None:
                            break
                        q.append((r, ex.submit(load, r)))
                    if not q:
                        return
                    r, f = q.popleft()
                    try:
                        yield r, f.result()
                    except (Offline, InterruptedError):
                        raise
                    except Exception:
                        yield r, None
            finally:
                for _, f in q:
                    f.cancel()

    # ---- popis obrazu z nahledu ----
    def looks(self):
        todo = self.todo("look", lambda r: True)
        self.prog.start("look", len(todo))
        if not todo:
            return
        source = self.ahead(todo, lambda r: pil(fetch("/api/img?id={}&size=tn&nc=1".format(r[0]))).resize((SIDE, SIDE), 2), 2)
        pending = True
        while pending and not STOP.is_set():
            pending = False
            with ai_env.gpu(STOP.is_set, background=True):
                net = Look("image", cuda())
                rows = []
                for r, pic in source:
                    rows.append((r, pic))
                    if len(rows) == BATCH:
                        self.save_looks(net, rows)
                        rows = []
                        if ai_env.gpu_wanted():
                            pending = True
                            break
                if rows:
                    self.save_looks(net, rows)
                del net
                free_gpu()

    def save_looks(self, net, rows):
        good = [(r, p) for r, p in rows if p is not None]
        if good:
            for (r, _), v in zip(good, net.images([p for _, p in good])):
                self.save("look", r, vecs=[(-1, v)])
        for r, p in rows:
            if p is None:
                self.save("look", r, ok=False)
        self.prog.step("look", len(rows))

    # ---- text ve fotkach ----
    def reads(self):
        todo = self.todo("text", lambda r: not r[1])
        self.prog.start("text", len(todo))
        if not todo:
            return
        todo = self.texty_first(todo)
        import numpy as np
        from rapidocr import RapidOCR
        ocr = RapidOCR(params={"Global.log_level": "error", "EngineConfig.onnxruntime.intra_op_num_threads": OCR_THREADS})
        for r, pic in self.ahead(todo, lambda r: pil(fetch("/api/img?id={}&size=fs&bulk=1".format(r[0]))), 1):
            try:
                if pic is None:
                    raise ValueError("no image")
                res = ocr(np.asarray(pic)[:, :, ::-1])
                lines = [s for s, p in zip(res.txts or (), res.scores or ()) if p >= OCR_SCORE and re.search(r"\w\w", s)]
                self.save("text", r, texts=[(-1, "\n".join(lines))] if lines else [])
            except Exception as e:
                print("ocr", r[0], repr(e), file=sys.stderr)
                self.save("text", r, ok=False)
            self.prog.step("text")

    def texty_first(self, todo):
        """Nejdriv uctenky, dokumenty a snimky obrazovky, at je hledani v textu brzy k necemu."""
        import numpy as np
        try:
            net = Look("text", "cpu")
            t = net.texts(["a document with text", "a receipt", "a screenshot of a phone", "a sign with text"])
            del net
            db = open_db()
            score = {c: float((np.frombuffer(v, "float16").astype("float32") @ t.T).max())
                     for c, v in db.execute("SELECT cid, v FROM vec WHERE kind='look'")}
            db.close()
            return sorted(todo, key=lambda r: -score.get(r[0], -1))
        except Exception as e:
            print("order", repr(e), file=sys.stderr)
            return todo

    # ---- videa: snimky a rec ----
    def videos(self):
        frames = {r[0] for r in self.todo("frames", lambda r: r[1])}
        speech = {r[0] for r in self.todo("speech", lambda r: r[1])}
        todo = [r for r in self.items if r[0] in frames or r[0] in speech]
        self.prog.start("speech", len(todo))
        tmp = os.path.join(os.path.dirname(DB_FILE), "tmp")
        shutil.rmtree(tmp, ignore_errors=True)
        os.makedirs(tmp)
        todo = collections.deque(todo)
        while todo and not STOP.is_set():
            with ai_env.gpu(STOP.is_set, background=True):
                net, whisper = Look("image", cuda()), load_whisper()
                while todo and not STOP.is_set() and not ai_env.gpu_wanted():
                    self.video(todo.popleft(), net, whisper, tmp)
                    self.prog.step("speech")
                del net, whisper
                free_gpu()

    def video(self, r, net, whisper, tmp):
        path = os.path.join(tmp, "{}.mp4".format(r[0]))
        try:
            fetch("/api/img?id={}&size=fs&bulk=1".format(r[0]), path)
        except urllib.error.HTTPError:
            self.save("frames", r, ok=False)
            self.save("speech", r, ok=False)
            return
        try:
            for kind, work in (("frames", lambda: dict(vecs=video_frames(path, net))),
                               ("speech", lambda: dict(texts=video_speech(path, whisper)))):
                try:
                    self.save(kind, r, **work())
                    self.broken[kind] = 0
                except Exception as e:
                    self.broken[kind] += 1
                    # nekolik videi po sobe: chyba neni v nich, tak je neoznacovat za vadna a zkusit to cele znovu
                    if "out of memory" in str(e).lower() or self.broken[kind] >= 3:
                        raise
                    print(kind, r[0], repr(e), file=sys.stderr)
                    self.save(kind, r, ok=False)
        finally:
            os.remove(path)

    def run(self):
        self.forget_deleted()
        self.looks()
        if STOP.is_set():
            return
        errors = queue.Queue()

        def reading():
            try:
                self.reads()
            except BaseException as e:
                errors.put(e)
                STOP.set()          # nenechat hodiny bezet jen videa, Studio nas za chvili spusti znovu
        th = threading.Thread(target=reading, daemon=True)      # text cte procesor, videa karta, nezdrzuji se
        th.start()
        try:
            self.videos()
        except InterruptedError:
            pass                    # mohlo ho zastavit druhe vlakno, duvod je v errors
        th.join()
        if not errors.empty():
            raise errors.get()


def free_gpu():
    import gc
    import torch
    gc.collect()
    if torch.cuda.is_available():
        torch.cuda.empty_cache()


def load_whisper():
    import torch        # noqa: F401  na Windows zpristupni knihovny CUDA i pro CTranslate2
    if os.name == "nt":
        os.environ["PATH"] = os.path.join(os.path.dirname(torch.__file__), "lib") + os.pathsep + os.environ["PATH"]
    from faster_whisper import WhisperModel
    dev = cuda()
    with LOADING:
        return WhisperModel(model_dir(SPEECH_MODEL), device=dev, compute_type="int8_float16" if dev == "cuda" else "int8")


def video_frames(path, net):
    import av
    pics, times = [], []
    with av.open(path) as box:
        s = box.streams.video[0]
        s.thread_type = "AUTO"
        length = float(box.duration or 0) / av.time_base
        n = max(1, min(FRAMES_MAX, int(length / FRAME_EVERY)))
        for k in range(n):
            at = length * (k + 0.5) / n
            box.seek(int(at * av.time_base))        # nejblizsi klicovy snimek pred timto casem
            f = next(box.decode(s), None)
            if f is None:
                continue
            t = float(f.time or 0)
            if times and t <= times[-1]:
                continue
            pic = f.to_image()
            turn = getattr(f, "rotation", 0)
            pics.append((pic.rotate(turn, expand=True) if turn else pic).resize((SIDE, SIDE), 2))
            times.append(t)
    if not pics:
        raise ValueError("no frames")
    return list(zip(times, net.images(pics)))


def home_language():
    code = (locale.getlocale()[0] or "").lower()
    return "cs" if code.startswith(("cs", "czech")) else "sk" if code.startswith(("sk", "slovak")) else None


def sound(path):
    """Zvuk jako 16 kHz mono; decode_audio z faster-whisper s novym PyAV nefunguje."""
    import av
    import numpy as np
    parts = [np.empty(0, "int16")]
    with av.open(path) as box:
        if box.streams.audio:
            down = av.AudioResampler(format="s16", layout="mono", rate=16000)
            for f in box.decode(box.streams.audio[0]):
                parts += [x.to_ndarray().reshape(-1) for x in down.resample(f)]
            parts += [x.to_ndarray().reshape(-1) for x in down.resample(None)]
    return np.concatenate(parts).astype("float32") / 32768


def video_speech(path, whisper):
    audio = sound(path)
    if len(audio) < 8000:
        return []
    opts = dict(beam_size=5, vad_filter=True, condition_on_previous_text=False)
    segments, info = whisper.transcribe(audio, **opts)
    if info.language_probability < 0.7 and home_language() and info.language != home_language():
        segments, info = whisper.transcribe(audio, language=home_language(), **opts)     # nejiste: spis rodny jazyk
    out = []
    for s in segments:
        text = s.text.strip()
        if re.search(r"\w\w", text) and s.no_speech_prob < 0.6 and s.avg_logprob > -1 and not MADE_UP.search(text):
            if not out or out[-1][1] != text:       # zasekle opakovani
                out.append((round(s.start, 1), text))
    return out


# ======================= dotazy =======================
class Vectors:
    def __init__(self):
        import numpy as np
        self.np, self.db = np, open_db()
        self.gen, self.last = None, 0
        self.cid, self.t, self.m = np.empty(0, "int64"), np.empty(0, "float32"), None

    def refresh(self):
        np = self.np
        gen = self.db.execute("SELECT v FROM meta WHERE k='gen'").fetchone()[0]
        if gen != self.gen:
            self.gen, self.last, self.cid, self.t, self.m = gen, 0, self.cid[:0], self.t[:0], None
        rows = self.db.execute("SELECT id, cid, t, v FROM vec WHERE id>? ORDER BY id", (self.last,)).fetchall()
        if rows:
            self.last = rows[-1][0]
            m = np.frombuffer(b"".join(r[3] for r in rows), "float16").reshape(len(rows), -1).astype("float32")
            self.m = m if self.m is None else np.concatenate([self.m, m])
            self.cid = np.concatenate([self.cid, np.array([r[1] for r in rows], "int64")])
            self.t = np.concatenate([self.t, np.array([r[2] for r in rows], "float32")])

    def best(self, q, limit=3000, ids=None):
        """[[id, shoda, cas], ...] od nejlepsiho; z videa jen jeho nejlepsi snimek. S ids jen z techhle polozek.

        Shoda je pocet smerodatnych odchylek nad prumerem knihovny: samotna podobnost ma pro kazdy dotaz jiny
        zaklad a mezi dotazy se neda srovnavat.
        """
        self.refresh()
        if self.m is None:
            return []
        s = self.m @ q
        s = (s - s.mean()) / max(float(s.std()), 1e-6)
        if ids is None:
            order = self.np.argsort(-s)[:limit * 4]
        else:       # meritko shody zustava z cele knihovny
            mine = self.np.flatnonzero(self.np.isin(self.cid, self.np.array(ids, "int64")))
            order = mine[self.np.argsort(-s[mine])]
        seen, out = set(), []
        for i in order:
            c = int(self.cid[i])
            if c not in seen:
                seen.add(c)
                out.append([c, round(float(s[i]), 2), round(float(self.t[i]), 1)])
                if len(out) == limit:
                    break
        return out


class Czech:
    """Cestine rozumi model obrazu hur nez anglictine, proto se dotaz zkusi i v mistnim prekladu."""

    def __init__(self):
        import transformers
        path = model_dir(CZECH_MODEL)
        self.tok = transformers.MarianTokenizer.from_pretrained(path)
        self.net = transformers.MarianMTModel.from_pretrained(path).eval()
        self.known = {}         # samotna slova presne: "kolo" by jinak bylo "wheel"
        for en, cs in TAG_CS.items():
            self.known.setdefault(fold(cs), en)

    def english(self, q):
        if fold(q) in self.known:
            return self.known[fold(q)]
        import torch
        with torch.inference_mode():
            out = self.net.generate(**self.tok([q[:300]], return_tensors="pt"), num_beams=4, max_length=64)
        return self.tok.decode(out[0], skip_special_tokens=True)


def query_vector(net, czech, q):
    """Dotaz a jeho preklad dohromady; spatny preklad tak dotaz nepokazi uplne."""
    v = net.texts([q, czech.english(q)] if czech else [q]).sum(0)
    return v / float((v * v).sum()) ** 0.5


def look():
    vec, net, czech = Vectors(), Look("text", "cpu"), None
    vec.refresh()
    say(ready=True)
    for line in sys.stdin:
        req = json.loads(line)
        try:
            if req.get("lang") == "cs" and czech is None:
                czech = Czech()
            say(n=req["n"], hits=vec.best(query_vector(net, czech if req.get("lang") == "cs" else None, req["q"]), ids=req.get("ids")))
        except Exception as e:
            say(n=req["n"], error=str(e))


def wait_for_stdin():
    """Vrati se, az neco prijde na stdin nebo ho druha strana zavre.

    Na Windows se nesmi cekat primo ve cteni: dokud vlakno visi na roure, zasekne se v ostatnich vlaknech
    nacitani knihoven (numpy, torch).
    """
    if os.name != "nt":
        sys.stdin.readline()
        return
    import ctypes
    import msvcrt
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32")
    k.PeekNamedPipe.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                                ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    pipe, ready = msvcrt.get_osfhandle(0), wintypes.DWORD()
    while k.PeekNamedPipe(pipe, None, 0, None, ctypes.byref(ready), None) and not ready.value:
        time.sleep(0.5)


def index():
    def listen():
        wait_for_stdin()
        STOP.set()
    threading.Thread(target=listen, daemon=True).start()
    try:
        Indexer().run()
        say(end="stopped" if STOP.is_set() else "done")
    except InterruptedError:
        say(end="stopped")
    except Offline as e:
        say(end="offline", error=str(e))
    except Exception as e:
        import traceback
        traceback.print_exc()
        memory = "out of memory" in str(e).lower()
        say(end="error", error="Grafická karta nemá dost volné paměti" if memory else str(e)[:300])
    sys.stdout.flush()
    os._exit(0)         # vlakna s rozdelanym stahovanim uz nemaji co dokoncovat


if __name__ == "__main__":
    {"setup": setup, "index": index, "look": look}[sys.argv[1]]()
