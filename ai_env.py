# -*- coding: utf-8 -*-
"""Volitelna mistni AI: kde lezi, jestli je nainstalovana a kdo prave pouziva grafickou kartu.

Jen standardni knihovna, aby ji mohla importovat i samotna aplikace. Tezke knihovny (PyTorch a spol.) jsou
v oddelenem prostredi ai-env/, ktere vytvori install-ai.bat, a pracuji v nem samostatne procesy.

    if ai_env.ai_ready("torch"):
        subprocess.Popen([ai_env.ai_python(), "muj_skript.py"])

a ve skriptu, ktery potrebuje grafickou kartu:

    with ai_env.gpu():
        ...     # tady je karta jen nase; pred koncem bloku model z pameti uvolnit
"""
import contextlib
import glob
import os
import time

APP_DIR = os.path.dirname(os.path.abspath(__file__))
ENV_DIR = os.path.join(APP_DIR, "ai-env")
MODEL_DIR = os.path.join(APP_DIR, "ai-models")
LOCK_DIR = os.path.join(APP_DIR, "cache")
READY_FILE = os.path.join(ENV_DIR, "ready.txt")     # instalace ho zapise az nakonec


def ai_python():
    return os.path.join(ENV_DIR, *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")))


def ai_ready(*modules):
    """Je AI nainstalovana (a jsou v ni i tyhle baliky)?"""
    if not (os.path.isfile(READY_FILE) and os.path.isfile(ai_python())):
        return False
    site = os.path.join(ENV_DIR, "Lib", "site-packages") if os.name == "nt" else \
        next(iter(glob.glob(os.path.join(glob.escape(ENV_DIR), "lib", "python3*", "site-packages"))), "")
    return all(os.path.isdir(os.path.join(site, m)) or os.path.isfile(os.path.join(site, m + ".py")) for m in modules)


# ------- zamek na grafickou kartu -------
# Zamek drzi operacni system, takze po padu procesu nezustane viset. Kdo ceka, obnovuje svuj soubor
# gpu.wait.<pid>; dlouha prace na pozadi podle nej pozna, ze ma kartu na chvili pustit.
WAIT_FRESH = 5


def _try_lock(f):
    try:
        if os.name == "nt":
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock(f):
    if os.name == "nt":
        import msvcrt
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        import fcntl
        fcntl.flock(f, fcntl.LOCK_UN)


def _wait_file():
    return os.path.join(LOCK_DIR, "gpu.wait.{}".format(os.getpid()))


def gpu_wanted():
    """Ceka na kartu nekdo jiny?"""
    for p in glob.glob(os.path.join(glob.escape(LOCK_DIR), "gpu.wait.*")):
        try:
            if p != _wait_file() and time.time() - os.path.getmtime(p) < WAIT_FRESH:
                return True
        except OSError:
            pass
    return False


@contextlib.contextmanager
def gpu(cancel=None, background=False):
    """Pocka na volnou kartu a drzi ji po dobu bloku.

    cancel()    kdyz vrati True, cekani skonci vyjimkou InterruptedError
    background  dlouha prace: necha prednost vsem ostatnim a ma se prubezne ptat gpu_wanted()
    """
    os.makedirs(LOCK_DIR, exist_ok=True)
    with open(os.path.join(LOCK_DIR, "gpu.lock"), "a+b") as f:
        try:
            while (background and gpu_wanted()) or not _try_lock(f):
                if cancel and cancel():
                    raise InterruptedError("cancelled while waiting for the GPU")
                if not background:
                    with open(_wait_file(), "w"):
                        pass
                    os.utime(_wait_file())
                time.sleep(0.5)
        finally:
            with contextlib.suppress(OSError):
                os.remove(_wait_file())
        try:
            yield
        finally:
            _unlock(f)
