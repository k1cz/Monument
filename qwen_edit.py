# -*- coding: utf-8 -*-
"""
Druhy model pro upravu textem: Qwen-Image 2.1 Turbo, tentyz, ktery pouziva program Kokon. Spousti ho edit_worker.py v ai-env.

Pocita ho samostatny program stable-diffusion.cpp (MIT) z vah zmensenych na 4 bity, Studio mu jen preda fotku a zadani.
Zadani predtim projde stejnou kontrolou jako u FLUXu (text_edit.draw), hotovy obrazek take (edit_worker.redraw).
Licence vah (Qwen Research License) dovoluje jen vyzkum a zkouseni, nic komercniho; Studio je proto jen stahuje od autoru.
Kdyz uz je ma v pocitaci Kokon, pouziji se jeho soubory a nic se nestahuje.
"""
import collections
import os
import re
import shutil
import subprocess
import sys
import zipfile

import ai_env
import repair_worker as base
import text_edit

HF = "https://huggingface.co/"
TEXTS = HF + "Qwen/Qwen3-VL-8B-Instruct-GGUF/resolve/f982a07559d4a2f6c8744d840bf6fccab30eea96/"
# nazvy jsou stejne, jako je ma Kokon
MODELS = (
    ("--diffusion-model", "qwen-image-2.1-turbo-Q4_K_M.gguf",
     HF + "unsloth/Qwen-Image-2.1-Turbo-GGUF/resolve/bd53e520a64472adaff780da0b2f2d7eb1605e30/qwen-image-2.1-turbo-Q4_K_M.gguf",
     4199565120, "8940e8b522af886e0c0f5afddf720e82dd223cb9a43580b5f61c4d740452ac20"),
    ("--llm", "Qwen3VL-8B-Instruct-Q4_K_M.gguf", TEXTS + "Qwen3VL-8B-Instruct-Q4_K_M.gguf",
     5027784800, "67d1659bfe71b89d50b45a4ad1a9e5b997e5bb16ce5da66a6a6167abd569e9e2"),
    ("--llm_vision", "mmproj-Qwen3VL-8B-Instruct-F16.gguf", TEXTS + "mmproj-Qwen3VL-8B-Instruct-F16.gguf",
     1159029824, "ca524100ebf825c9a870db1c580d03879e0da0ab2541697e2458e64891cf9d38"),
    ("--vae", "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors",
     HF + "madebyollin/texture-fix-vae-for-qwen-image-2.1/resolve/9a10df811f183323e4e94d255c18add1924ce340/"
     "texture_fix_vae_for_qwen_image_2.1_bf16.safetensors",
     675509688, "36f56608b02077a50a08ea3dbcdb88351298ceba49948f41f9f87186378e6908"),
)
ENGINE = ("sd-master-1d0a58a-bin-win-cuda12-x64.zip",
          "https://github.com/leejet/stable-diffusion.cpp/releases/download/master-964-1d0a58a/sd-master-1d0a58a-bin-win-cuda12-x64.zip",
          338016915, "2f08572e143f0b15a764197ea937d219dd70f0cc7eefb30eb84c9dae6a7cba6d")
STEPS = 8
STEP = re.compile(r"\b(\d+)/{} - [\d.]+(?:s/it|it/s)".format(STEPS))       # stejne radky s MB/s hlasi nahravani vah
CELL = 32                       # model bere jen strany delitelne 32
SIZES = 1_050_000, 600_000      # tolik bodu ma obrazek, ktery model kresli; druha velikost, kdyz se prvni nevejde do pameti
SPARE = .6                      # tolik GB karty nechat ostatnim programum; na RTX 5060 pak zbylo nejmene 0,5 GB


def kokon():
    """Slozka, kam si modely stahuje Kokon, kdyz si clovek nevybral jinou."""
    home = os.environ.get("LOCALAPPDATA")
    return os.path.join(home, "KokonData", "sdcpp", "models", "qwen21") if home else ""


def missing(folder):
    """Modely, ktere jeste nejsou v pocitaci."""
    return [m for m in MODELS if not where(folder, m)]


def where(folder, model):
    """Slozka, ve ktere model uz lezi, nebo None. Kokon i Studio soubor pod konecnym nazvem ukladaji az po overeni otisku."""
    for home in (folder, kokon()):
        path = os.path.join(home, model[1])
        if home and os.path.isfile(path) and os.path.getsize(path) == model[3]:
            return home
    return None


def size(folder=None):
    """Kolik GB se jeste musi stahnout, nez pujde tenhle model pouzit."""
    home = os.path.join(folder or ai_env.MODEL_DIR, "qwen21")
    engine = 0 if os.path.isdir(os.path.join(home, "engine-" + ENGINE[3][:8])) else ENGINE[2]
    return round((sum(m[3] for m in missing(home)) + engine) / 1e9, 1)


def fetch(folder):
    """Stahne, co chybi, a rozbali program."""
    home = os.path.join(folder, "qwen21")
    engine = os.path.join(home, "engine-" + ENGINE[3][:8])
    need = [m[1:] for m in missing(home)]
    text_edit.fetch(home, need + ([] if os.path.isdir(engine) else [ENGINE]))
    if not os.path.isdir(engine):
        part, pack = engine + ".part", os.path.join(home, ENGINE[0])
        shutil.rmtree(part, ignore_errors=True)
        with zipfile.ZipFile(pack) as z:        # otisk uz je overeny
            z.extractall(part)
        os.rename(part, engine)
        os.remove(pack)
    return home, engine


def command(home, engine, place, size, seed, budget):
    """Prikaz a slozka, ve ktere bezi. Modely z Kokonu maji cestu relativni k ni: program neumi v parametrech diakritiku."""
    cwd, args = engine, [os.path.join(engine, "sd-cli.exe" if os.name == "nt" else "sd-cli")]
    for m in MODELS:
        at = where(home, m)
        if at and at != home:
            cwd = at
        args += [m[0], m[1] if at and at != home else os.path.join(home, m[1])]
    return args + ["--backend", "cuda0", "--params-backend", "te=cpu", "--max-vram", "{:.1f}".format(budget), "--flash-attn", "on",
                   "--vae-tiling", "--vae-tile-size", "384", "--vae-tile-overlap", "0.125",
                   "--sigmas", "qwen-image-2.1-turbo", "--steps", str(STEPS), "--cfg-scale", "1", "--sampling-method", "euler",
                   "-s", str(seed), "-W", str(size[0]), "-H", str(size[1]), "-r", os.path.join(place, "qwen_in.png"),
                   "--prompt-file", os.path.join(place, "qwen.txt"), "-o", os.path.join(place, "qwen_out.png")], cwd


def leash(proc):
    """Kdyz Studio tenhle proces ukonci, Windows ukonci i program, ktery spustil; jinak by na karte pocital dal."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):     # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("sets", ctypes.c_size_t * 2), ("active", wintypes.DWORD),
                    ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD * 2), ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.SetInformationJobObject.argtypes = wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD
    k.AssignProcessToJobObject.argtypes = wintypes.HANDLE, wintypes.HANDLE
    job, limits = k.CreateJobObjectW(None, None), Limits(flags=0x2000)      # KILL_ON_JOB_CLOSE
    if not (job and k.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
            and k.AssignProcessToJobObject(job, int(proc._handle))):
        proc.kill()
        raise OSError(ctypes.get_last_error(), "job object")
    return job      # zavre se s koncem procesu


def run(args, cwd, say):
    """Spusti vypocet a hlasi prubeh. Vraci poslednich par radku vypisu, kdyz se nepovedl, jinak None."""
    import torch        # jeho slozka ma knihovny CUDA, ktere program potrebuje
    env = dict(os.environ, PATH=os.path.join(os.path.dirname(torch.__file__), "lib") + os.pathsep + os.environ.get("PATH", ""))
    proc = subprocess.Popen(args, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    held = leash(proc)      # noqa: F841  drzet, dokud program bezi
    last, line, drawing = collections.deque(maxlen=60), b"", False
    try:
        while c := proc.stdout.read1(4096):
            *lines, line = re.split(rb"[\r\n]", line + c)
            for s in (x.decode("utf-8", "replace").strip() for x in lines):
                if not s:
                    continue
                last.append(s)
                drawing = drawing or "get_learned_condition completed" in s
                step = STEP.search(s)
                if drawing and step:
                    say(phase="run", part=int(step[1]) / (STEPS + 1))
    finally:
        if proc.poll() is None and sys.exc_info()[0]:
            proc.kill()
        proc.stdout.close()
        proc.wait()
    return None if proc.returncode == 0 else "\n".join(last)


def paint(im, ask, folder, seed, say, place):
    """Nakresli obrazek podle hotoveho zadani. Kontroly zadani jsou v text_edit.draw(), tady uz zadne nejsou."""
    import torch
    from PIL import Image
    home, engine = fetch(folder)
    with open(os.path.join(place, "qwen.txt"), "w", encoding="utf-8") as f:
        f.write(ask)
    out, best = os.path.join(place, "qwen_out.png"), text_edit.grid(im.size, SIZES[0], CELL)
    for area in SIZES:
        size = text_edit.grid(im.size, area, CELL)
        im.convert("RGB").resize(size, Image.Resampling.LANCZOS).save(os.path.join(place, "qwen_in.png"), compress_level=1)
        with torch.inference_mode():
            free = base.free_memory(torch.cuda.mem_get_info()[0] >> 20) if torch.cuda.is_available() else 0
        args, cwd = command(home, engine, place, size, seed, max(1, free / 1024 - SPARE))
        trouble = run(args, cwd, say)
        if trouble is None and os.path.isfile(out):
            with Image.open(out) as made:
                new = made.convert("RGB")
            if size != best:
                new.info["small"] = True
            return new
        print(trouble, file=sys.stderr)
        if not re.search(r"out of memory|alloc|budget", trouble or "", re.I):
            raise SystemExit("Výpočet se nepovedl, zkus to znovu")
    raise SystemExit("Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.")
