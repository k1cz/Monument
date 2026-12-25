# -*- coding: utf-8 -*-
"""
Oprava starych fotek: vycisteni, zvetseni a oziveni barev, vzdy jako nova kopie. Original se jen cte.

Tady je rizeni a stranka; vypocet dela repair_worker.py jako samostatny proces v ai-env. Bez nainstalovane
lokalni AI se jen ukaze, jak ji nainstalovat, zbytek aplikace na ni nezavisi.
"""
import json, os, shutil, struct, subprocess, sys, threading, time

import ai_env
import pc_backup

HERE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(HERE, "repair_worker.py")
MAX_PIXELS = 50_000_000     # vetsi vysledek uz prohlizec neukaze a zadna stara fotka ho nepotrebuje
SMALL = 1600                # mensi fotky se nabidnou rovnou zvetsene

LOCK = threading.Lock()
JOB = None                  # vzdy nejvys jedna oprava; dalsi nahradi hotovou


class RepairError(ValueError):
    pass


def ai():
    """Modul ai_env, kdyz je lokalni AI nainstalovana; jinak None."""
    return ai_env if ai_env.ai_ready("torch", "spandrel") else None


def jpeg_size(raw):
    """(sirka, vyska) z hlavicky JPEG bez ohledu na otoceni v EXIF."""
    pos = 2
    while pos + 9 < len(raw) and raw[pos] == 0xFF:
        kind, size = raw[pos + 1], struct.unpack_from(">H", raw, pos + 2)[0]
        if 0xC0 <= kind <= 0xCF and kind not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack_from(">HH", raw, pos + 5)
            return w, h
        pos += 2 + size
    raise RepairError("Tenhle formát fotky neumím opravit")


def row(app, cid):
    with app.LOCK:
        c = app.CAT.tables["content"].get(cid) if app.CAT else None
        if not c or c.get("type") != 1 or c.get("deleted_at"):
            raise RepairError("Opravit jde jen fotka z knihovny")
        return dict(c)


def scales(w, h):
    return [s for s in (1, 2, 4) if w * h * s * s <= MAX_PIXELS]


def info(app, cid):
    c = row(app, cid)
    w, h = c.get("width") or 0, c.get("height") or 0
    return {"ready": ai() is not None, "installer": os.path.isfile(os.path.join(HERE, "install-ai.bat")),
            "w": w, "h": h, "scales": scales(w, h),
            "scale": 2 if 0 < max(w, h) <= SMALL else 1, "lighten": True}      # starsi Studio zesvetlit neumi, appka se podle toho ridi


# ======================= vypocet na pozadi =======================
def spawn(kind, job, spec):
    """Spusti pracovni proces a vydava jeho zpravy; chybu vyhodi jako RepairError."""
    env = ai()
    if env is None:
        raise RepairError("Lokální AI není nainstalovaná")
    path = os.path.join(job["dir"], kind + ".json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(spec, parent=os.getpid()), f)
    with open(os.path.join(job["dir"], "worker.log"), "ab") as log:
        proc = subprocess.Popen([env.ai_python(), WORKER, kind, path], cwd=HERE, stdin=subprocess.DEVNULL,
                                stdout=subprocess.PIPE, stderr=log, env=dict(os.environ, PYTHONIOENCODING="utf-8"),
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    job["proc"] = proc
    error, done = None, False
    try:
        if job["cancel"]:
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
        raise RepairError(error or "Oprava skončila předčasně")


def work(app, job, cid):
    try:
        hd, raw = app.get_original(cid, True)
        if not raw.startswith(b"\xff\xd8"):
            raise RepairError("Tenhle formát fotky neumím opravit")
        w, h = jpeg_size(raw)
        if w * h * job["scale"] ** 2 > MAX_PIXELS:
            raise RepairError("Výsledek by byl moc velký, zvol menší zvětšení")
        turn = app.edit_rotation(hd.get("x-monument-edits"))
        job["edited"] = turn is None        # orez nebo filtr z mobilu, opravuje se neupraveny original
        job["turned"] = bool(turn)
        with open(os.path.join(job["dir"], "source.jpg"), "wb") as f:
            f.write(raw)
        job["spec"].update(rotate=turn or 0)
        for msg in spawn("run", job, job["spec"]):
            if msg.get("phase") == "done":
                job.update(w=msg["w"], h=msg["h"], plain=bool(msg.get("plain")))
            elif msg.get("phase"):
                job.update(phase=msg["phase"], part=msg.get("part", 0))
        job["phase"] = "done"
    except Exception as e:
        job.update(phase="error", error=str(e))
    if job["cancel"]:
        job["phase"] = "cancelled"
        shutil.rmtree(job["dir"], ignore_errors=True)


def start(app, p):
    global JOB
    cid, mode, scale = int(p["id"]), p.get("mode"), p.get("scale")
    if mode not in ("faithful", "sharp") or scale not in (1, 2, 4):
        raise RepairError("Neplatné nastavení opravy")
    c, env = row(app, cid), ai()
    if env is None:
        raise RepairError("Lokální AI není nainstalovaná")
    root = os.path.join(app.CACHE_DIR, "repair")
    with LOCK:
        if JOB and JOB["phase"] not in ("done", "error", "cancelled") and not JOB["cancel"]:
            raise RepairError("Ještě se opravuje jiná fotka")
        shutil.rmtree(root, ignore_errors=True)     # predchozi vysledek; ulozene kopie jsou jinde
        jid = str(time.time_ns())
        folder = os.path.join(root, jid)
        os.makedirs(folder)
        job = JOB = {"id": jid, "cid": cid, "name": c.get("filename"), "dir": folder, "phase": "load", "part": 0,
                     "error": None, "cancel": False, "proc": None, "scale": scale, "edited": False, "turned": False, "plain": False,
                     "spec": {"dir": folder, "models": os.path.join(env.MODEL_DIR, "repair"), "mode": mode, "scale": scale,
                              "revive": bool(p.get("revive")), "lighten": bool(p.get("lighten")), "taken": app.shot_time(c),
                              "lat": c.get("geo_lat"), "lon": c.get("geo_lon")}}
    threading.Thread(target=work, args=(app, job, cid), daemon=True).start()
    return {"job": jid}


def find(jid):
    job = JOB
    if not job or job["id"] != jid:
        raise RepairError("Tahle oprava už tu není, spusť ji znovu")
    return job


def cancel(jid):
    job = find(jid)
    if job["phase"] not in ("done", "error"):
        job["cancel"] = True
        proc = job["proc"]
        if proc:
            proc.kill()
    return {"ok": True}


# ======================= ulozeni kopie =======================
def free_path(folder, name):
    base, ext = os.path.splitext(name)
    n = 1
    while True:
        path = os.path.join(folder, name if n == 1 else "{}_{}{}".format(base, n, ext))
        try:
            os.close(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY))      # misto si hned zabere, nic neprepise
            return path
        except FileExistsError:
            n += 1
        except OSError as e:
            raise RepairError("Do složky nejde zapisovat") from e


def save(app, p):
    job = find(p.get("job"))
    if job["phase"] != "done":
        raise RepairError("Oprava ještě není hotová")
    to, folder = p.get("to"), str(p.get("dir") or "").strip()
    if to == "folder":
        if not os.path.isabs(folder) or not os.path.isdir(folder):
            raise RepairError("Taková složka na tomto počítači není")
    elif to != "monument":
        raise RepairError("Neplatné nastavení opravy")
    base = os.path.splitext(app.safe_name(job["name"], job["cid"]))[0]
    name = base + ("_restored.jpg" if p.get("lang") == "en" else "_opraveno.jpg")
    out = os.path.join(job["dir"], name)
    if not LOCK.acquire(timeout=1):
        raise RepairError("Kopie se už ukládá")
    try:
        for _ in spawn("save", job, dict(job["spec"], strength=int(p.get("strength", 100)), out=out)):
            pass
        taken = job["spec"]["taken"]
        wall = None if taken is None else time.mktime(time.gmtime(taken)[:8] + (-1,))
        if to == "folder":
            path = free_path(folder, name)
            try:
                shutil.copyfile(out, path)
                if wall is not None and wall >= 0:
                    os.utime(path, (wall, wall))
            except OSError as e:
                os.remove(path)
                raise RepairError("Do složky nejde zapisovat") from e
            return {"path": path}
        try:
            cid, new = pc_backup.upload(out, os.path.getsize(out), max(0, int(wall or 0)), app.backup_send)
        except pc_backup.Refused as e:
            raise RepairError("Zařízení kopii nepřijalo") from e
        except pc_backup.BackupError as e:
            raise RepairError(str(e)) from e
        return {"cid": cid, "new": new}
    finally:
        LOCK.release()


# ======================= HTTP =======================
def get(app, path, q):
    """(typ, telo) pro GET, nebo None, kdyz adresa patri jinam."""
    if path == "/repair.js":
        return "text/javascript; charset=utf-8", JS
    if path == "/api/repair":
        return "application/json", info(app, int(q["id"]))
    if path == "/api/repair_status":
        job = find(q.get("job"))
        return "application/json", {k: job.get(k) for k in ("phase", "part", "error", "w", "h", "edited", "turned", "plain")}
    if path == "/api/repair_image":
        job, kind = find(q.get("job")), q.get("kind")
        if job["phase"] != "done" or kind not in ("before", "after"):
            raise RepairError("Oprava ještě není hotová")
        with open(os.path.join(job["dir"], kind + ".jpg"), "rb") as f:
            return "image/jpeg", f.read()
    return None


def post(app, path, p):
    if path == "/api/repair":
        return start(app, p)
    if path == "/api/repair_cancel":
        return cancel(p.get("job"))
    if path == "/api/repair_save":
        return save(app, p)
    return None


# ======================= stranka =======================
# Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, iconBtn, pickFolder...).
JS = r"""'use strict';
Object.assign(EN,{
'Opravit fotku':'Restore photo','Oprava fotky':'Restore photo','Původní':'Original','Opravená':'Restored',
'Postup':'Method','Věrná':'Faithful','Ostřejší':'Sharper',
'Odstraní šum a zrno a drží se předlohy. Co je na fotce hodně neostré, zůstane neostré.':'Removes noise and grain and stays close to the source. What is very blurry in the photo stays blurry.',
'Dokreslí chybějící detaily. Obličeje se mohou změnit, zkontroluj je zblízka. Hrubé zrno nočních fotek často nechá, na to je lepší Věrná.':'Draws in missing detail. Faces may change, check them up close. It often leaves the coarse grain of night photos, Faithful is better for that.',
'Velikost':'Size','Beze změny':'Unchanged','Oživit vybledlé barvy a kontrast':'Revive faded colors and contrast','Zesvětlit tmavá místa':'Brighten dark areas',
'Barvy nebylo co oživit, fotka už má celý rozsah od černé po bílou.':'There was nothing to revive, the photo already spans from black to white.',
'Opravit':'Restore','Opravit znovu':'Restore again','Zastavit':'Stop','Síla opravy':'Strength',
'Uložit novou kopii':'Save a new copy','Do složky':'To a folder','Do Monumentu':'To the Monument','Originál zůstane beze změny.':'The original stays unchanged.',
'Stahuji fotku ze zařízení':'Downloading the photo from the device','Stahuji model (jen poprvé)':'Downloading the model (first time only)',
'Čekám na grafickou kartu':'Waiting for the graphics card','Opravuji':'Restoring','Dokončuji':'Finishing','Ukládám':'Saving',
'Celá fotka':'Whole photo','Skutečná velikost':'Actual size','Obličej {0}':'Face {0}','Hranice porovnání':'Comparison divider',
'Uloženo: {0}':'Saved: {0}','Kopie je nahraná. V knihovně se objeví, až ji Monument zpracuje, může to trvat několik minut.':'The copy is uploaded. It appears in the library once the Monument has processed it, which can take a few minutes.',
'Úplně stejná kopie už v Monumentu je.':'An identical copy is already on the Monument.',
'Fotka je upravená v mobilu (ořez, filtr). Oprava vychází z neupraveného originálu.':'The photo was edited on the phone (crop, filter). The restoration starts from the unedited original.',
'Oprava běží na grafické kartě tohoto počítače, fotky ho neopustí. Potřebuje lokální AI, která tu zatím není nainstalovaná.':'Restoring runs on this computer\'s graphics card and photos never leave it. It needs the local AI, which is not installed here yet.',
'Spusť install-ai.bat ve složce Monument Studia (stáhne několik GB) a pak tohle okno otevři znovu.':'Run install-ai.bat in the Monument Studio folder (it downloads several GB), then open this window again.',
'Její instalace v téhle verzi Monument Studia ještě není, přibude s aktualizací.':'This version of Monument Studio does not include its installer yet, an update will add it.',
'Fotka je na opravu moc velká.':'The photo is too large to restore.',
'Opravit jde jen fotka z knihovny':'Only photos in the library can be restored','Lokální AI není nainstalovaná':'The local AI is not installed',
'Tenhle formát fotky neumím opravit':'This photo format cannot be restored','Výsledek by byl moc velký, zvol menší zvětšení':'The result would be too large, choose a smaller size',
'Ještě se opravuje jiná fotka':'Another photo is still being restored','Tahle oprava už tu není, spusť ji znovu':'This result is gone, run it again',
'Oprava skončila předčasně':'The restoration ended unexpectedly','Kopie se už ukládá':'The copy is already being saved','Zařízení kopii nepřijalo':'The device did not accept the copy',
'Oprava ještě není hotová':'The restoration is not finished yet','Neplatné nastavení opravy':'Invalid settings','Do složky nejde zapisovat':'The folder is not writable','Taková složka na tomto počítači není':'There is no such folder on this computer',
'Stažený model nemá správný otisk':'The downloaded model has a wrong checksum','Model se nepodařilo stáhnout z internetu':'The model could not be downloaded from the internet',
'Na grafické kartě není dost volné paměti. Zavři hru nebo jiný náročný program.':'Not enough free memory on the graphics card. Close a game or another demanding program.',
});
ICON.wand='<path d="M4 20L15 9M13 7l4 4M18 3v4M16 5h4M6 4v3M4.500 5.500h3M19 14v3M17.500 15.500h3"/>';
document.head.insertAdjacentHTML('beforeend',`<style>
#fix{width:100vw;height:100dvh;max-width:none;max-height:none;border:0;border-radius:0;padding:0;background:#08090c}
#fix[open]{display:flex;flex-direction:column}
#fix .vbody{overflow:hidden}
.fixs{flex:1;position:relative;min-width:0;overflow:hidden;touch-action:none;cursor:grab;user-select:none}
.fixs.drag{cursor:grabbing}
.fixs .lay{position:absolute;inset:0;overflow:hidden;pointer-events:none}
.fixs .lay img{position:absolute;left:0;top:0;max-width:none;transform-origin:0 0}
.fixs .only{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
#xBar{position:absolute;top:0;bottom:0;width:32px;margin-left:-16px;cursor:ew-resize;touch-action:none}
#xBar::before{content:"";position:absolute;left:15px;top:0;bottom:0;width:2px;background:#fff;box-shadow:0 0 4px #000}
#xBar::after{content:"↔";position:absolute;left:0;top:50%;width:32px;height:32px;margin-top:-16px;border-radius:50%;background:#fff;color:#111;display:flex;align-items:center;justify-content:center;font-size:17px}
.fixs .cap{position:absolute;top:12px;background:#000a;border-radius:6px;padding:2px 9px;font-size:12px;pointer-events:none}
.fixp{width:320px;flex:none;overflow:auto;background:var(--panel);border-left:1px solid var(--line);padding:16px}
.fixp h3{margin:18px 0 8px;font-size:13px}.fixp h3:first-child{margin-top:0}
.fixp p{margin:8px 0;color:var(--dim)}
.fixp input[type=range]{width:100%;padding:0;accent-color:var(--acc)}
.fixp .warn{color:#ffe2a0}
#xZoom{display:flex;flex-wrap:wrap;gap:6px;padding:8px 12px;border-top:1px solid var(--line);background:var(--panel)}
#xZoom button{padding:3px 11px;border-radius:99px;font-size:13px}
#xMsg.bad{color:#ffc4ca}#xMsg.ok{color:var(--ok)}
@media(max-width:760px){#fix .vbody{flex-direction:column}.fixp{width:auto;max-height:48%;border-left:0;border-top:1px solid var(--line)}}
</style>`);
document.body.insertAdjacentHTML('beforeend',`<dialog id="fix" aria-label="Oprava fotky">
<div class="vtop"><button class="ghost" id="xClose">✕ Zavřít</button><b>Oprava fotky</b></div>
<div class="vbody"><div style="flex:1;display:flex;flex-direction:column;min-width:0;min-height:0"><div class="fixs" id="xStage"></div><div id="xZoom" hidden></div></div>
<div class="fixp"><div id="xOpts"></div><div id="xRun" hidden><p id="xPhase" role="status"></p><div class="bar"><i></i></div><button id="xStop">Zastavit</button></div><p id="xMsg" role="status"></p><div id="xSave" hidden></div></div></div></dialog>`);
const PHASES={load:'Stahuji fotku ze zařízení',download:'Stahuji model (jen poprvé)',wait:'Čekám na grafickou kartu',run:'Opravuji',finish:'Dokončuji'};
let FIX=null; // otevrena oprava: volby, uloha, vysledek a priblizeni
iconBtn($('#vFix'),'wand','Opravit fotku').onclick=()=>fixOpen(LIST[VP]);
$('#xClose').onclick=()=>$('#fix').close();
$('#fix').addEventListener('close',()=>{const X=FIX;FIX=null;$('#xStage').innerHTML='';if(X?.job&&X.busy)api('/api/repair_cancel',{job:X.job}).catch(quiet);$('#vFix').focus();});
const fixSay=(text,cls='')=>{$('#xMsg').textContent=text;$('#xMsg').className=cls;};
async function fixOpen(it){
  const X=FIX={it,mode:'faithful',revive:false,lighten:false,strength:PREF.fixK??80,wipe:.5,z:1,cx:.5,cy:.5,faces:[]};
  $('#xStage').innerHTML='';$('#xOpts').innerHTML='';$('#xZoom').hidden=$('#xRun').hidden=$('#xSave').hidden=true;fixSay('');
  const m=new Image();m.className='only';m.alt='';m.src=img(it.id,'fs');$('#xStage').append(m);
  $('#fix').showModal();
  try{
    const d=await api('/api/repair?id='+it.id);if(FIX!==X)return;
    Object.assign(X,d);
    if(!d.ready){$('#xOpts').innerHTML='<p>Oprava běží na grafické kartě tohoto počítače, fotky ho neopustí. Potřebuje lokální AI, která tu zatím není nainstalovaná.</p><p>'+(d.installer?'Spusť install-ai.bat ve složce Monument Studia (stáhne několik GB) a pak tohle okno otevři znovu.':'Její instalace v téhle verzi Monument Studia ještě není, přibude s aktualizací.')+'</p>';return;}
    if(!d.scales.length){fixSay(t('Fotka je na opravu moc velká.'),'bad');return;}
    if(!d.scales.includes(X.scale))X.scale=d.scales[0];
    fixOpts();
  }catch(e){if(FIX===X)fixSay(t(e.message),'bad');return;}
  api('/api/item?id='+it.id).then(d=>{if(FIX===X){X.faces=d.faces||[];if(X.w1)fixZooms();}},quiet);
}
function fixOpts(){
  const X=FIX,b=(on,data,text)=>`<button ${data} class="${on?'on':''}" aria-pressed="${!!on}" ${X.busy?'disabled':''}>${text}</button>`;
  const size=s=>(s===1?t('Beze změny'):s+'×')+(X.w?`<span>${num(X.w*s)} × ${num(X.h*s)}</span>`:'');
  $('#xOpts').innerHTML=`<h3>Postup</h3><div class="opts">${b(X.mode==='faithful','data-m="faithful"','Věrná')}${b(X.mode==='sharp','data-m="sharp"','Ostřejší')}</div>
    <p class="${X.mode==='sharp'?'warn':''}">${X.mode==='sharp'?'Dokreslí chybějící detaily. Obličeje se mohou změnit, zkontroluj je zblízka. Hrubé zrno nočních fotek často nechá, na to je lepší Věrná.':'Odstraní šum a zrno a drží se předlohy. Co je na fotce hodně neostré, zůstane neostré.'}</p>
    <h3>Velikost</h3><div class="opts">${X.scales.map(s=>b(X.scale===s,`data-s="${s}"`,size(s))).join('')}</div>
    <p><label class="check" style="white-space:normal"><input type="checkbox" id="xRev" ${X.revive?'checked':''} ${X.busy?'disabled':''}><span>Oživit vybledlé barvy a kontrast</span></label></p>
    <p><label class="check" style="white-space:normal"><input type="checkbox" id="xLight" ${X.lighten?'checked':''} ${X.busy?'disabled':''}><span>Zesvětlit tmavá místa</span></label></p>
    <button class="${X.w1?'':'acc'}" id="xGo" ${X.busy?'disabled':''}>${X.w1?'Opravit znovu':'Opravit'}</button>`;
  $('#xOpts').querySelectorAll('[data-m]').forEach(e=>e.onclick=()=>{X.mode=e.dataset.m;fixOpts();});
  $('#xOpts').querySelectorAll('[data-s]').forEach(e=>e.onclick=()=>{X.scale=+e.dataset.s;fixOpts();});
  $('#xRev').onchange=e=>{X.revive=e.target.checked;};
  $('#xLight').onchange=e=>{X.lighten=e.target.checked;};
  $('#xGo').onclick=fixRun;
}
async function fixRun(){
  const X=FIX;X.busy=true;X.job=null;fixOpts();fixSay('');$('#xSave').hidden=true;$('#xRun').hidden=false;$('#xStop').disabled=true;
  const over=()=>{X.busy=false;if(FIX!==X)return;$('#xRun').hidden=true;fixOpts();if(X.w1&&X.shown===X.job)$('#xSave').hidden=false;};
  const paint=(phase,part)=>{$('#xPhase').textContent=t(PHASES[phase]||PHASES.load)+(part&&part<1?' '+Math.floor(100*part)+' %':'');$('#xRun .bar i').style.width=100*(part||0)+'%';};
  paint('load');
  $('#xStop').onclick=()=>{$('#xStop').disabled=true;api('/api/repair_cancel',{job:X.job}).catch(quiet);};
  try{
    X.job=(await api('/api/repair',{id:X.it.id,mode:X.mode,scale:X.scale,revive:X.revive,lighten:X.lighten})).job;
    if(FIX!==X){api('/api/repair_cancel',{job:X.job}).catch(quiet);return;}
    $('#xStop').disabled=false;
    for(;;){
      const j=await api('/api/repair_status?job='+X.job);if(FIX!==X)return;
      if(j.phase==='error')throw new Error(j.error);
      if(j.phase==='cancelled')break;
      if(j.phase==='done'){await fixShow(j);break;}
      paint(j.phase,j.part);await new Promise(r=>setTimeout(r,400));
    }
  }catch(e){if(FIX===X)fixSay(t(e.message),'bad');}
  over();
}
async function fixShow(j){
  const X=FIX,load=async k=>{const m=new Image();m.alt=t(k==='after'?'Opravená':'Původní');m.draggable=false;m.src=`/api/repair_image?job=${X.job}&kind=${k}`;await m.decode();return m;};
  const [a,b]=await Promise.all([load('after'),load('before')]);if(FIX!==X)return;
  X.shown=X.job;X.w1=j.w;X.h1=j.h;X.turned=j.turned;
  const s=$('#xStage'),lay=(...m)=>{const d=document.createElement('div');d.className='lay';d.append(...m);return d;};
  const base=b.cloneNode();for(const m of [a,b,base]){m.style.width=j.w+'px';m.style.height=j.h+'px';}
  X.after=a;X.top=lay(b);X.imgs=[a,b,base];s.innerHTML='';s.append(lay(base,a),X.top);
  s.insertAdjacentHTML('beforeend','<div class="cap" style="left:12px">Původní</div><div class="cap" style="right:12px">Opravená</div><div id="xBar" role="slider" tabindex="0" aria-label="Hranice porovnání" aria-valuemin="0" aria-valuemax="100"></div>');
  const bar=$('#xBar');
  bar.onpointerdown=e=>{e.stopPropagation();bar.setPointerCapture(e.pointerId);bar.onpointermove=m=>{const r=s.getBoundingClientRect();X.wipe=Math.min(1,Math.max(0,(m.clientX-r.left)/r.width));fixDraw();};};
  bar.onpointerup=bar.onpointercancel=()=>{bar.onpointermove=null;};
  bar.onkeydown=e=>{const d={ArrowLeft:-.02,ArrowRight:.02}[e.key];if(d){e.preventDefault();X.wipe=Math.min(1,Math.max(0,X.wipe+d));fixDraw();}};
  fixSave();fixZooms();fixDraw();
  if(j.edited)fixSay(t('Fotka je upravená v mobilu (ořez, filtr). Oprava vychází z neupraveného originálu.'));
  else if(j.plain)fixSay(t('Barvy nebylo co oživit, fotka už má celý rozsah od černé po bílou.'));
}
const fixFit=()=>Math.min($('#xStage').clientWidth/FIX.w1,$('#xStage').clientHeight/FIX.h1);
function fixDraw(){
  const X=FIX,s=$('#xStage');if(!X?.w1||!X.imgs)return;
  const W=s.clientWidth,H=s.clientHeight,k=fixFit()*X.z,w=X.w1*k,h=X.h1*k;
  const at=(c,size,box)=>size<=box?(box-size)/2:Math.min(0,Math.max(box-size,box/2-c*size)); // fotka neodjede z okna
  const x=at(X.cx,w,W),y=at(X.cy,h,H);if(w>W)X.cx=(W/2-x)/w;if(h>H)X.cy=(H/2-y)/h;
  X.x=x;X.y=y;X.k=k;
  for(const m of X.imgs)m.style.transform=`translate(${x}px,${y}px) scale(${k})`;
  X.after.style.opacity=X.strength/100;
  X.top.style.clipPath=`inset(0 ${100-100*X.wipe}% 0 0)`;
  $('#xBar').style.left=100*X.wipe+'%';$('#xBar').setAttribute('aria-valuenow',Math.round(100*X.wipe));
}
new ResizeObserver(fixDraw).observe($('#xStage'));
function fixTo(z,cx=.5,cy=.5){Object.assign(FIX,{z:Math.min(Math.max(1,z),Math.max(1,8/fixFit())),cx,cy});fixDraw();}
function fixZooms(){
  const X=FIX,box=$('#xZoom');box.innerHTML='';box.hidden=false;
  box.append(button('Celá fotka',()=>fixTo(1)),button('Skutečná velikost',()=>fixTo(1/fixFit(),X.cx,X.cy)));
  if(X.turned)return; // po otoceni ramecky obliceju nemusi sedet
  X.faces.slice(0,12).forEach((f,n)=>{
    const [x,y,w,h]=f.box.map(v=>v/10000);if(!w||!h)return;
    box.append(button(f.name||tf('Obličej {0}',n+1),()=>{const s=$('#xStage');fixTo(Math.min(s.clientWidth/(w*X.w1),s.clientHeight/(h*X.h1))*.6/fixFit(),x+w/2,y+h/2);}));
  });
}
$('#xStage').onwheel=e=>{
  const X=FIX;if(!X?.w1||!X.imgs)return;e.preventDefault();
  const r=$('#xStage').getBoundingClientRect(),px=e.clientX-r.left,py=e.clientY-r.top,ix=(px-X.x)/X.k,iy=(py-X.y)/X.k;
  const z=Math.min(Math.max(1,X.z*2**(-e.deltaY/400)),Math.max(1,8/fixFit())),k=fixFit()*z;
  fixTo(z,(ix+(r.width/2-px)/k)/X.w1,(iy+(r.height/2-py)/k)/X.h1); // bod pod kurzorem zustane na miste
};
$('#xStage').onpointerdown=e=>{
  const X=FIX,s=$('#xStage');if(!X?.w1||!X.imgs||e.button)return;
  let px=e.clientX,py=e.clientY;s.setPointerCapture(e.pointerId);s.classList.add('drag');
  s.onpointermove=m=>{X.cx-=(m.clientX-px)/(X.w1*X.k);X.cy-=(m.clientY-py)/(X.h1*X.k);px=m.clientX;py=m.clientY;fixDraw();};
  s.onpointerup=s.onpointercancel=()=>{s.onpointermove=null;s.classList.remove('drag');};
};
function fixSave(){
  const X=FIX,box=$('#xSave');
  box.innerHTML=`<h3><label for="xK">Síla opravy</label> <span class="muted" id="xKn"></span></h3><input type="range" id="xK" min="0" max="100" step="5" value="${X.strength}">
    <h3>Uložit novou kopii</h3><div class="row"><button class="acc" id="xDir">Do složky</button><button id="xMon">Do Monumentu</button></div><p>Originál zůstane beze změny.</p>`;
  const k=$('#xK'),show=()=>{X.strength=+k.value;$('#xKn').textContent=k.value+' %';fixDraw();};
  k.oninput=show;k.onchange=()=>{PREF.fixK=X.strength;savePref();};show();
  const save=async body=>{
    const all=[...box.querySelectorAll('button'),$('#xGo')];all.forEach(b=>b.disabled=true);fixSay(t('Ukládám'));
    try{
      const r=await api('/api/repair_save',{job:X.shown,strength:X.strength,lang:LANG,...body});if(FIX!==X)return;
      fixSay(r.path?tf('Uloženo: {0}',r.path):t(r.new?'Kopie je nahraná. V knihovně se objeví, až ji Monument zpracuje, může to trvat několik minut.':'Úplně stejná kopie už v Monumentu je.'),'ok');
    }catch(e){if(FIX===X)fixSay(t(e.message),'bad');}
    all.forEach(b=>b.disabled=false);
  };
  $('#xDir').onclick=()=>pickFolder(PREF.fixDir||PREF.dir||'',p=>{dlg.close();if(p){PREF.fixDir=p;savePref();save({to:'folder',dir:p});}});
  $('#xMon').onclick=()=>save({to:'monument'});
}
"""
