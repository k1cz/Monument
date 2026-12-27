# -*- coding: utf-8 -*-
"""
Nova videa ulozena do Monumentu rovnou zmensena. Zapina se v Nastaveni, jen kdyz graficka karta prevod umi.

Tyka se zalohy slozek z pocitace a videi z telefonu, ktera jdou pres Studio. Original se jen cte a zustava, kde je; do Monumentu
jde zmensena verze. Kdyz se zmenseni nevyplati, kontrola neprojde nebo by ve videu neco chybelo, jde original beze zmeny.

V Monumentu je pak jiny soubor nez v pocitaci nebo telefonu. Ze k sobe patri, vi jen small_videos.json:
{SHA-1 originalu: {id, size, sha1 (zmensene verze), was (velikost originalu), quality, score}}.
"""
import json, os, shutil, threading

import safe_file, studio_log, video_tracks
from ffmpeg_tool import FfmpegError
from pc_backup import checksum
from video_compress import QUALITY, SUFFIX, CompressError, convert, duration, is_lean, losses, output_name, tags, video_stream

SAFE = 90                   # pod touhle podobnosti (VMAF) rozhoduje u starsich videi clovek; tady se nikdo nepta, jde original
FINE = {"hdr10"}            # tuhle ztratu clovek prijal zapnutim, nastaveni ji uvadi
RESERVE = 1 << 30
_making = threading.Lock()  # zaloha a telefon neprevadeji zaroven


class Small:
    def __init__(self, path, size, sha1, quality, score):
        self.path, self.size, self.sha1, self.quality, self.score = path, size, sha1, quality, score

    def drop(self):
        shutil.rmtree(os.path.dirname(self.path), ignore_errors=True)


class Fresh:
    """tool = ffmpeg_tool, config() = ulozene nastaveni, note(id, zaznam) = zapis do historie komprese."""

    def __init__(self, file, folder, tool, config, note):
        self.file, self.folder, self.tool, self.config, self.note = file, folder, tool, config, note
        self.lock, self.links = threading.RLock(), {}
        shutil.rmtree(folder, ignore_errors=True)       # rozdelany prevod po padu; je to jen mezivysledek
        try:
            with open(file, encoding="utf-8") as f:
                self.links = json.load(f)
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:      # bez zaznamu by se videa nabizela k nahrani znovu; soubor zustane k oprave
            studio_log.note("compress", "small_videos.json not readable: {}".format(type(e).__name__))
            try:
                os.replace(file, file + ".damaged")
            except OSError:
                pass

    # ---- nastaveni ----
    def able(self):
        return self.tool.find() is not None and self.tool.has_encoder("hevc_nvenc")

    def setting(self):
        c = self.config() or {}
        return {"on": c.get("on") is True, "quality": c["quality"] if c.get("quality") in QUALITY else "normal"}

    # ---- co k cemu patri ----
    def link(self, sha1, was, cid, small):
        """Zapise se pred cekanim na zarazeni; plati, jen dokud je polozka v katalogu a ma stejnou velikost."""
        with self.lock:
            self.links[sha1] = {"id": cid, "size": small.size, "sha1": small.sha1, "was": was, "quality": small.quality, "score": small.score}
            safe_file.write(self.file, json.dumps(self.links, separators=(",", ":")))
        self.note(cid, self.links[sha1])

    def all(self):
        with self.lock:
            return dict(self.links)

    def known(self, sha1, row):
        """Zaznam, kdyz je zmensena verze tohoto originalu v knihovne; row(id) = radek katalogu."""
        with self.lock:
            link = self.links.get(sha1)
        now = row(link["id"]) if link else None
        return dict(link) if now and now.get("type") and not now.get("deleted_at") and now.get("filesize") == link["size"] else None

    # ---- prevod ----
    def shrink(self, path, sha1, stop=lambda: False, progress=lambda part: None):
        """Zmensena verze, nebo None, kdyz ma jit original. Kdo ji dostane, zavola na ni nakonec drop()."""
        want = self.setting()
        if not want["on"] or not self.able():
            return None
        while not _making.acquire(timeout=0.5):
            if stop():
                raise InterruptedError
        home, small = os.path.join(self.folder, sha1), None
        try:
            small, why = self._make(path, home, want["quality"], stop, progress)
        except (CompressError, FfmpegError, OSError, ValueError, KeyError, video_tracks.TrackError) as e:
            if isinstance(e, InterruptedError):
                raise
            why = "{} {}".format(type(e).__name__, e)
        finally:
            _making.release()
            if small is None:
                shutil.rmtree(home, ignore_errors=True)
        studio_log.note("compress", "new video: {}".format("{} -> {} B, score {}".format(os.path.getsize(path), small.size, small.score)
                                                            if small else "original goes, " + why))
        return small

    def _make(self, path, home, quality, stop, progress):
        size, name = os.path.getsize(path), os.path.basename(path)
        if os.path.splitext(name)[0].endswith(SUFFIX):
            return None, "already compressed"
        info = self.tool.probe(path)
        v, length = video_stream(info), duration(info)
        if is_lean({"width": v.get("width"), "height": v.get("height"), "duration": length, "filesize": size}):
            return None, "already small"
        if "creation_time" not in tags(info):       # Monument si datum bere ze souboru, u jineho nazvu by ho nemel odkud vzit
            return None, "no date inside"
        os.makedirs(home, exist_ok=True)
        if shutil.disk_usage(home).free < size + RESERVE:
            return None, "not enough space on this computer"
        out = os.path.join(home, output_name(name))
        shares = {"encode": (0, 0.6), "check": (0.6, 0.1), "compare": (0.7, 0.3)}

        def phase(what, total):
            start, share = shares[what]
            return lambda done: progress(start + share * min(1, done / total) if total else start)
        before, after, new, score = convert(self.tool, path, out, quality, phase, stop, "new video")
        if after is None:
            return None, "saves too little, {} -> {} B".format(size, new)
        lost = set(losses(before, after)) - FINE
        if lost:
            return None, "would lose " + ", ".join(sorted(lost))
        if score is None or score < SAFE:
            return None, "score {}".format(score)
        if tags(after).get("creation_time") != tags(info)["creation_time"]:
            return None, "date differs"
        return Small(out, new, checksum(out, stop), quality, score), None


JS = r"""'use strict';
Object.assign(EN,{
'Nová videa rovnou zmenšená':'New videos stored compressed',
'Ukládat nová videa zmenšená na grafické kartě':'Store new videos compressed on the graphics card',
'Týká se zálohy složek z počítače a videí z telefonu, která jdou přes Studio. Do Monumentu se uloží jen zmenšená verze, originál zůstane v počítači nebo telefonu. Pokud ho tam smažeš, plnou kvalitu už nezískáš zpět.':'Applies to the backup of folders from this computer and to phone videos that go through Studio. Only the smaller version is stored in the Monument, the original stays on the computer or phone. If you delete it there, the full quality is gone for good.',
'Když by zmenšení ušetřilo málo, obraz by byl viditelně horší nebo by ve videu chyběly údaje z kamery, uloží se originál. U videí HDR10+ zůstane HDR, ale ztratí se úpravy jasu po scénách.':'If compressing would save little, make the picture visibly worse or lose the camera data, the original is stored. HDR10+ videos keep HDR but lose the brightness adjustments for each scene.',
'Grafická karta teď převod neumí, nová videa se ukládají v původní velikosti.':'The graphics card cannot convert right now, new videos are stored in their original size.',
'Uloženo zmenšených: {0}, ušetřeno {1}.':'Stored compressed: {0}, saved {1}.','Zmenšuji video: {0} %':'Compressing the video: {0}%'});
(()=>{
const plain=settingsPage;
settingsPage=()=>{plain();const c=document.createElement('div');c.className='card';c.id='fvCard';c.hidden=true;$('#page').append(c);card();};
async function card(){
  let D;try{D=await api('/api/fresh');}catch(e){return;}
  const c=$('#fvCard');if(!c||ROUTE.v!=='settings'||!(D.able||D.on))return;
  const draw=()=>{
    c.innerHTML=`<h2>${t('Nová videa rovnou zmenšená')}</h2><p class="muted" style="margin:0 0 12px">${t('Týká se zálohy složek z počítače a videí z telefonu, která jdou přes Studio. Do Monumentu se uloží jen zmenšená verze, originál zůstane v počítači nebo telefonu. Pokud ho tam smažeš, plnou kvalitu už nezískáš zpět.')}</p>
    <label class="check" style="white-space:normal"><input type="checkbox" id="fvOn" ${D.on?'checked':''}> ${t('Ukládat nová videa zmenšená na grafické kartě')}</label>
    <div class="row" style="margin-top:12px"><label for="fvQ">${t('Kvalita')}</label><select id="fvQ">${CQ.map(([k,n])=>`<option value="${k}" ${k===D.quality?'selected':''}>${t(n)}</option>`).join('')}</select></div>
    <p class="muted" style="margin:12px 0 0">${t('Když by zmenšení ušetřilo málo, obraz by byl viditelně horší nebo by ve videu chyběly údaje z kamery, uloží se originál. U videí HDR10+ zůstane HDR, ale ztratí se úpravy jasu po scénách.')}</p>
    ${D.on&&!D.able?`<p style="margin:12px 0 0;color:var(--bad)">${t('Grafická karta teď převod neumí, nová videa se ukládají v původní velikosti.')}</p>`:''}
    ${D.count?`<p class="muted" style="margin:12px 0 0">${tf('Uloženo zmenšených: {0}, ušetřeno {1}.',num(D.count),bytes(D.saved))}</p>`:''}`;
    c.hidden=false;$('#fvOn').onchange=$('#fvQ').onchange=save;
  };
  const save=async()=>{
    $('#fvOn').disabled=$('#fvQ').disabled=true;
    try{D=await api('/api/fresh',{on:$('#fvOn').checked,quality:$('#fvQ').value});}catch(e){fail(e);}
    if($('#fvCard')===c)draw();
  };
  draw();
}
if(ROUTE.v==='settings')render();
})();
"""
