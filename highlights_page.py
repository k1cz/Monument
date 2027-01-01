# -*- coding: utf-8 -*-
"""Cast stranky pro sestrihy; monument_studio.py ji vlozi do sveho skriptu. Ceske texty maji preklad na konci."""

PAGE = r"""/* ---- sestrihy ---- */
document.head.append(Object.assign(document.createElement('style'),{textContent:`
dialog:has(#flGrid){width:min(780px,94vw)}
#flGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(84px,1fr));gap:5px;height:34vh;overflow:auto;align-content:start;margin:10px 0}
#flGrid button{position:relative;padding:0;border:0;border-radius:6px;overflow:hidden;min-width:0}
#flGrid img{width:100%;aspect-ratio:4/3;object-fit:cover;display:block}
#flGrid em{position:absolute;left:0;right:0;bottom:0;padding:8px 5px 2px;font-style:normal;font-size:10px;text-align:left;overflow:hidden;text-overflow:ellipsis;background:linear-gradient(transparent,#000c)}
#flGrid i{position:absolute;right:4px;top:3px;font-style:normal;font-size:11px;text-shadow:0 0 3px #000}
#flGrid button:hover::after,#flGrid button:focus-visible::after{content:"✕";position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:#000a;font-size:20px}
.flForm{display:grid;grid-template-columns:1fr 1fr;gap:8px 12px}.flForm label:not(.check){color:var(--dim);font-size:12px}
.flForm label input,.flForm label select{margin-top:2px}.flForm .check input{margin:0}
.flList{display:grid;gap:10px;max-width:760px;margin-bottom:8px}.flList>div{display:flex;gap:12px;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:8px}
.flList img{width:96px;height:54px;object-fit:cover;border-radius:6px}.flList b{display:block;overflow-wrap:anywhere}`}));
let FILM=null,filmT,filmSeq=0;
const filmLen=s=>dur(Math.round(s));
const filmErr=e=>String(e).split('\n').map(t).join('\n');
function spanOf(list){const a=list.filter(i=>i&&i.s!=null).map(i=>i.s);if(!a.length)return '';let lo=Infinity,hi=-Infinity;for(const s of a){if(s<lo)lo=s;if(s>hi)hi=s;}const d=s=>Math.floor(s/86400)*86400;return range(d(lo),d(hi));}
/* q = {ids} nebo {year}; nazev a podtitul jdou v dialogu prepsat */
function filmAction(){
  const b=button('Sestřih',()=>{
    if(ROUTE.v==='trip'){const tp=TRIPS.find(x=>x.id===ROUTE.id);filmDlg({ids:LIST.map(i=>i.id)},tripPlace(tp),range(tp.a,tp.b));}
    else filmDlg({ids:LIST.map(i=>i.id)},$('#title').textContent,spanOf(LIST));
  });
  $('#actions').append(b);
}
/* q.exact = polozky vybral clovek; nabidne se film ze vsech */
async function filmDlg(q,title='',subtitle){
  if(q.ids&&!q.ids.length)return toast('Na sestřih je tu málo fotek');
  if(FILM?.job&&!FILM.job.finished)return filmRun();
  try{FILM=await api('/api/film');}catch(e){return fail(e);}
  if(FILM.job&&!FILM.job.finished)return filmWatch(FILM),filmRun();
  if(subtitle===undefined)subtitle=q.ids?spanOf(q.ids.map(i=>BYID.get(i))):'';
  const others=CAT.items.some(i=>i.u!==CAT.me);
  filmForm({q,title,subtitle,skip:[],secs:q.exact?0:PREF.filmSecs||120,clips:PREF.filmClips!==false,texts:PREF.filmTexts!==false,others:q.year?!!PREF.filmOthers:true,hasOthers:others,music:!!FILM.music,dir:PREF.filmDir||FILM.dir,picks:[]});
}
function filmForm(S){
  const seq=++filmSeq,alive=()=>seq===filmSeq&&dlg.open&&$('#flGrid');
  openDlg(`<h2>Sestřih</h2><div class="flForm">
    <label><span>Název na začátku</span><input id="flTitle" maxlength="80" value="${esc(S.title)}"></label>
    <label><span>Podtitul</span><input id="flSub" maxlength="80" value="${esc(S.subtitle)}"></label>
    <label><span>Délka</span><select id="flSecs">${[...(S.q.exact?[0]:[]),30,60,120,180,300,600].map(s=>`<option value="${s}"${s===S.secs?' selected':''}>${!s?t('Celý výběr'):s<60?s+' s':s/60+' min'}</option>`).join('')}</select></label>
    <label><span>Hudba</span><span class="row" style="flex-wrap:nowrap;margin-top:2px"><button id="flSong" style="flex:1;overflow:hidden;text-overflow:ellipsis"></button><button id="flMute" aria-label="Bez hudby" title="Bez hudby">✕</button></span></label></div>
    <div class="row" style="margin-top:12px"><label class="check"><input type="checkbox" id="flClips"${S.clips?' checked':''}> <span>Kousky videí</span></label><label class="check"><input type="checkbox" id="flTexts"${S.texts?' checked':''}> <span>Popisky míst a měsíců</span></label>${S.hasOthers?`<label class="check"><input type="checkbox" id="flOthers"${S.others?' checked':''}> <span>I fotky ostatních</span></label>`:''}</div>
    <div id="flGrid"></div>
    <div class="row"><span id="flInfo" class="muted" role="status"></span><button class="ghost" id="flBack" hidden>Vrátit vyřazené</button></div>
    <label style="display:block;margin-top:10px" class="muted"><span>Uložit do složky</span></label><div class="row" style="flex-wrap:nowrap;margin-top:4px"><input id="flDir" aria-label="Uložit do složky" value="${esc(S.dir)}"><button id="flPick">Vybrat</button></div>
    <div id="flNeed" class="row" style="margin-top:12px" hidden></div>
    <div class="btns"><button data-close>Zrušit</button><button class="acc" id="flGo" disabled>Vytvořit video</button></div><input type="file" id="flFile" accept="audio/*" hidden>`);
  const read=()=>{S.title=$('#flTitle').value.trim();S.subtitle=$('#flSub').value.trim();S.dir=$('#flDir').value.trim();S.secs=+$('#flSecs').value;S.clips=$('#flClips').checked;S.texts=$('#flTexts').checked;if(S.hasOthers)S.others=$('#flOthers').checked;
    Object.assign(PREF,{filmSecs:S.secs||PREF.filmSecs,filmClips:S.clips,filmTexts:S.texts,filmDir:S.dir});if(S.q.year)PREF.filmOthers=S.others;savePref();};
  const ready=()=>{$('#flGo').disabled=!FILM.ffmpeg||S.picks.length<2;};
  const song=()=>{$('#flSong').textContent=S.music?'♪ '+FILM.music:t('Vybrat skladbu');$('#flMute').hidden=!S.music;};
  let turn=0;
  const plan=async round=>{
    const my=++turn,ok=()=>alive()&&my===turn;
    if(!round)$('#flInfo').textContent=t('Vybírám');
    try{
      const p=await api('/api/film_plan',{...S.q,seconds:S.secs,clips:S.clips,others:S.others,skip:S.skip,lang:LANG});if(!ok())return;
      S.picks=p.picks;
      $('#flGrid').innerHTML=p.picks.map(k=>`<button data-id="${k.id}" title="Vyřadit a nahradit jinou"><img alt="" src="${img(k.id)}">${k.v?'<i>▶</i>':''}${k.text&&S.texts?`<em>${esc(k.text)}</em>`:''}</button>`).join('');
      $('#flGrid').querySelectorAll('button').forEach(b=>b.onclick=()=>{S.skip.push(+b.dataset.id);plan(0);});
      $('#flBack').hidden=!S.skip.length;ready();
      const say=x=>{$('#flInfo').textContent=(p.picks.length<2?t('Na sestřih je tu málo fotek'):tf('Vybráno {0} z {1}, video bude mít {2}.',num(p.picks.length),num(p.of),filmLen(p.seconds)))+(x||'');};
      if(!p.check.length||round>1)return say();
      // ostrost fotek, ktere jeste neprosly Uklidem, spocita prohlizec z nahledu a vyber se zpresni
      let n=0,next=0,rows={};
      await Promise.all([1,2].map(async()=>{const cv=document.createElement('canvas');while(next<p.check.length&&ok()){const id=p.check[next++];try{rows[id]=await lookAt(id,cv);}catch(e){}n++;if(ok())say(' '+tf('Kontroluji ostrost {0} %.',Math.floor(100*n/p.check.length)));}}));
      if(Object.keys(rows).length)await api('/api/looks',{rows});
      if(ok())Object.keys(rows).length?plan((round||0)+1):say();
    }catch(e){if(ok()){$('#flInfo').textContent=t(e.message);}}
  };
  for(const id of ['flSecs','flClips','flTexts','flOthers'])if($('#'+id))$('#'+id).onchange=()=>{read();plan(0);};
  $('#flBack').onclick=()=>{S.skip=[];plan(0);};
  $('#flSong').onclick=()=>$('#flFile').click();
  $('#flMute').onclick=()=>{S.music=false;song();};
  $('#flFile').onchange=async()=>{const f=$('#flFile').files[0];if(!f)return;$('#flSong').disabled=true;
    try{const r=await fetch('/api/film_music?name='+encodeURIComponent(f.name),{method:'POST',body:f}),d=await r.json();if(!r.ok)throw new Error(d.error);FILM.music=d.music;S.music=true;}catch(e){fail(e);}
    if(alive()){$('#flSong').disabled=false;$('#flFile').value='';song();}};
  $('#flPick').onclick=()=>{read();filmSeq++;pickFolder(S.dir,p=>{if(p)S.dir=p;filmForm(S);});};
  $('#flGo').onclick=async()=>{
    read();$('#flGo').disabled=true;
    try{await api('/api/film',{ids:S.picks.map(k=>k.id),exact:S.q.exact,title:S.title,subtitle:S.subtitle,texts:S.texts,music:S.music,dir:S.dir,lang:LANG});await filmWatch();filmRun();}
    catch(e){fail(e);if(alive())ready();}
  };
  const need=async()=>{
    const el=$('#flNeed');if(!alive())return;
    if(FILM.ffmpeg){el.hidden=true;return ready();}
    el.hidden=false;const s=FILM.setup;
    el.innerHTML=s.running?`<span>${tf('Stahuji ffmpeg {0} %',s.size?Math.floor(100*s.bytes/s.size):0)}</span>`:`<span>${s.error?esc(filmErr(s.error)):t(FILM.can_install?'Video skládá volně šiřitelný program ffmpeg, který tu ještě není (stáhne se asi 200 MB z GitHubu).':'Video skládá program ffmpeg. Nainstaluj ho a otevři tohle okno znovu.')}</span>`;
    if(!s.running&&FILM.can_install)el.append(button(t('Stáhnout ffmpeg'),async()=>{try{await api('/api/ffmpeg_install',{});FILM.setup.running=true;need();}catch(e){fail(e);}},'acc'));
    if(s.running){await new Promise(r=>setTimeout(r,800));if(!alive())return;try{const m=S.music;FILM=await api('/api/film');S.music=m;}catch(e){}need();}
  };
  song();need();S.picks.length?plan(1):plan(0);
}
function filmState(){
  const j=FILM.job,k=j.total?j.done/j.total:0;
  // stahovani zabere zhruba tretinu casu, skladani zbytek
  const part=j.finished?1:j.phase==='load'?.35*k:j.phase==='render'?.35+.6*k:.96;
  const text=j.finished?(j.error?filmErr(j.error):j.cancel?t('Zastaveno.'):t('Hotovo.')):j.phase==='load'?tf('Stahuji ze zařízení {0} z {1}',num(j.done),num(j.total)):j.phase==='render'?tf('Skládám záběry {0} z {1}',num(j.done),num(j.total)):t('Dokončuji');
  return {part,text};
}
function filmRun(){
  openDlg('<h2>Sestřih</h2><div class="bar"><i id="flBar"></i></div><div class="muted" id="flStat" style="white-space:pre-wrap;overflow-wrap:anywhere"></div><div class="muted" id="flMore"></div><div class="btns"><button id="flStop">Zastavit</button><button id="flDirOpen" hidden>Otevřít složku</button><button data-close>Zavřít okno</button><button class="acc" id="flPlay" hidden>Přehrát</button></div>');
  $('#flStop').onclick=()=>api('/api/film_cancel',{}).catch(fail);
  $('#flPlay').onclick=()=>filmOpen(FILM.job.path);$('#flDirOpen').onclick=()=>filmOpen(FILM.job.path,true);
  filmShow();
}
const filmOpen=(path,folder)=>api('/api/film_open',{path,folder:!!folder}).catch(fail);
function filmShow(){
  const j=FILM?.job;let link=$('#filmNav');if(!j)return;
  const s=filmState();
  if(!j.finished){
    filmWatch.saw=j.id;
    if(!link){link=button('',filmRun,'ghost');link.id='filmNav';link.style.cssText='margin:0 6px 6px;text-align:left;font-variant-numeric:tabular-nums';$('.side .foot').before(link);}
    link.textContent=tf('Sestřih {0} %',Math.floor(100*s.part));
  }else link?.remove();
  if(!$('#flBar'))return;
  $('#flBar').style.width=100*s.part+'%';$('#flStat').textContent=s.text;
  $('#flMore').textContent=[j.encoder?(j.encoder==='libx264'?t('Kóduje procesor.'):t('Kóduje grafická karta.')):'',j.skipped.length?tf('Nešlo načíst {0}, film je bez nich.',items(j.skipped.length)):''].join(' ').trim();
  $('#flStop').hidden=j.finished;$('#flPlay').hidden=$('#flDirOpen').hidden=!j.path;
}
/* bezi i se zavrenym oknem, stejne jako export */
async function filmWatch(){
  clearTimeout(filmT);
  try{FILM=await api('/api/film');}catch(e){if(FILM?.job&&!FILM.job.finished)filmT=setTimeout(filmWatch,3000);return;}
  const j=FILM.job;if(!j)return;
  filmShow();
  if(!j.finished){filmT=setTimeout(filmWatch,900);return;}
  if(filmWatch.told!==j.id&&filmWatch.saw===j.id){
    filmWatch.told=j.id;
    if(!$('#flBar')){if(j.error)toast(filmErr(j.error),{err:true});else if(j.path)toast('Sestřih je hotový.',{action:'Přehrát',run:()=>filmOpen(j.path)});}
    if(ROUTE.v==='films'&&CAT)render();
  }
}
async function filmsPage(){
  const y=new Map();
  for(const i of CAT.items){if(i.s==null)continue;const k=new Date(i.s*1000).getUTCFullYear();let r=y.get(k);if(!r)y.set(k,r={n:0,own:0,cover:null});r.n++;if(i.u===CAT.me)r.own++;if(!i.v&&(!r.cover||(i.fav&&!r.cover.fav)))r.cover=i;}
  const years=[...y].filter(([,r])=>r.n>=20&&r.cover).sort((a,b)=>b[0]-a[0]);
  $('#page').innerHTML=`<div id="flDone"></div><h2 class="sect" style="margin-top:0">Celý rok</h2><p class="muted">Vyber rok a aplikace z něj poskládá video. Sestřih z výletu, alba nebo člověka uděláš tlačítkem Sestřih přímo u nich.</p>
    <div class="tiles">${years.map(([k,r])=>`<button class="tile" data-y="${k}"><div class="ph"><img alt="" loading="lazy" src="${img(r.cover.id)}"></div><b>${k}</b><span>${items(r.n)}</span></button>`).join('')}</div>`;
  $('#page').querySelectorAll('[data-y]').forEach(b=>b.onclick=()=>filmDlg({year:+b.dataset.y},b.dataset.y,''));
  try{
    const f=await api('/api/film');if(ROUTE.v!=='films'||!$('#flDone')||!f.films.length)return;
    $('#flDone').innerHTML='<h2 class="sect" style="margin-top:0">Hotové</h2><p></p><div class="flList">'+f.films.map((r,n)=>`<div><img alt="" src="${img(r.cover)}"><span style="flex:1;min-width:0"><b>${esc(r.name)}</b><span class="muted">${filmLen(r.seconds)}</span></span><button data-o="${n}">Otevřít složku</button><button class="acc" data-p="${n}">Přehrát</button></div>`).join('')+'</div>';
    $('#flDone').querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>filmOpen(f.films[b.dataset.p].path));
    $('#flDone').querySelectorAll('[data-o]').forEach(b=>b.onclick=()=>filmOpen(f.films[b.dataset.o].path,true));
    $('#flDone').nextElementSibling.style.marginTop='';
  }catch(e){fail(e);}
}
Object.assign(EN,{
'Celý výběr':'Whole selection','Sestřih':'Highlights','Sestřihy':'Highlights','Název na začátku':'Opening title','Podtitul':'Subtitle','Délka':'Length','Hudba':'Music',
'Bez hudby':'No music','Vybrat skladbu':'Choose a song','Kousky videí':'Short video clips','Popisky míst a měsíců':'Captions with places and months',
'I fotky ostatních':'Include other people\'s photos','Vrátit vyřazené':'Bring back removed','Uložit do složky':'Save to folder',
'Vytvořit video':'Create video','Vybírám':'Choosing','Vyřadit a nahradit jinou':'Remove and replace with another',
'Na sestřih je tu málo fotek':'There are too few photos here for a video','Vybráno {0} z {1}, video bude mít {2}.':'Picked {0} of {1}, the video will be {2} long.',
'Kontroluji ostrost {0} %.':'Checking sharpness {0} %.','Stahuji ffmpeg {0} %':'Downloading ffmpeg {0} %','Stáhnout ffmpeg':'Download ffmpeg',
'Video skládá volně šiřitelný program ffmpeg, který tu ještě není (stáhne se asi 200 MB z GitHubu).':'Videos are made with the free program ffmpeg, which is not here yet (about 200 MB from GitHub).',
'Video skládá program ffmpeg. Nainstaluj ho a otevři tohle okno znovu.':'Videos are made with ffmpeg. Install it and open this window again.',
'Zastaveno.':'Stopped.','Stahuji ze zařízení {0} z {1}':'Downloading from the device {0} of {1}','Skládám záběry {0} z {1}':'Putting shots together {0} of {1}',
'Dokončuji':'Finishing','Přehrát':'Play','Sestřih {0} %':'Highlights {0} %','Kóduje procesor.':'Encoding on the processor.',
'Kóduje grafická karta.':'Encoding on the graphics card.','Nešlo načíst {0}, film je bez nich.':'Could not load {0}, the video is without them.',
'Sestřih je hotový.':'The video is ready.','Celý rok':'Whole year','Hotové':'Finished',
'Vyber rok a aplikace z něj poskládá video. Sestřih z výletu, alba nebo člověka uděláš tlačítkem Sestřih přímo u nich.':'Pick a year and the app makes a video from it. For a trip, an album or a person, use the Highlights button on their page.',
'Tohle není hudební soubor':'This is not a music file','Tuhle skladbu nejde přečíst':'This song cannot be read','Ještě se skládá předchozí sestřih':'The previous video is still being made',
'Ze zařízení se nepodařilo načíst dost fotek':'Not enough photos could be loaded from the device','Zařízení přestalo odpovídat, zkus to později':'The device stopped responding, try again later','Tenhle film už na disku není':'This video is no longer on the disk',
'Chybí program ffmpeg':'The program ffmpeg is missing','Nainstaluj program ffmpeg a zkus to znovu':'Install ffmpeg and try again',
'Stažený ffmpeg je poškozený, zkus to znovu':'The downloaded ffmpeg is damaged, try again',
});
"""
