# -*- coding: utf-8 -*-
"""Pohyblive fotky na strance: znacka na nahledu, prehrani v prohlizeci, varovani pred kosem a hledani v Nastaveni."""

# Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, button, ask...).
JS = r"""'use strict';
Object.assign(EN,{
'Pohyblivá fotka':'Motion photo','Pohyblivé fotky':'Motion photos','Přehrát pohyb':'Play motion','Zastavit pohyb':'Stop motion','Načítám video':'Loading the video',
'Video z téhle fotky se nepodařilo přehrát.':'The video in this photo could not be played.','pohyblivá, vybraná k ponechání není':'motion photo, the one to keep is not',
'Pohyblivé jsou i s videem: {0}.':'Motion photos, the video goes with them: {0}.',
'Studio ještě neověřilo, jestli nejsou pohyblivé: {0}.':'Not checked yet, may be motion photos: {0}.',
'Fotka s krátkým videem uvnitř souboru. Monument je neoznačuje, Studio je pozná podle konce souboru: každou zkontroluje, když ji otevřeš, nebo projde všechny tvé fotky z telefonů.':'A photo with a short video inside the same file. The Monument does not mark them, Studio recognizes them by the end of the file: it checks each one when you open it, or goes through all your phone photos.',
'Nalezeno: {0}':'Found: {0}','zbývá zkontrolovat: {0}':'left to check: {0}','Všechny fotky z telefonů jsou zkontrolované.':'All phone photos are checked.',
'Najít pohyblivé fotky':'Find motion photos','Pozastavit hledání':'Pause the search','Nové fotky se kontrolují samy.':'New photos are checked automatically.',
'Čekám, až bude mít Monument volno.':'Waiting until the Monument is free.','Čte se po jedné, s pauzami. Hledání jde kdykoli pozastavit a pokračuje, kde skončilo.':'They are read one at a time, with pauses. The search can be paused any time and continues where it stopped.',
'Tahle fotka žádné video neobsahuje':'This photo contains no video','Video se nepodařilo načíst celé':'The video could not be loaded completely','Fotka už v knihovně není':'The photo is no longer in the library',
});
window.MO=new Set();
(()=>{
let LEFT=new Set(),ST=null,timer;
const RING='<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="5" fill="currentColor" stroke="none"/><path d="M12 3a9 9 0 1 1-7.800 4.500"/><path d="M7.500 4.200h.01"/></svg>';
document.head.insertAdjacentHTML('beforeend',`<style>
.cell .mo{position:absolute;right:6px;top:6px;z-index:1;color:#fff;filter:drop-shadow(0 1px 2px #000)}.cell .fav~.mo{right:28px}.cell .hit~.mo{top:28px}
.mo svg,.moplay svg{display:block;width:18px;height:18px;fill:none;stroke:currentColor;stroke-width:2;stroke-linecap:round}
.stage .moplay{position:absolute;z-index:2;top:auto;bottom:16px;left:50%;transform:translateX(-50%);width:auto;height:auto;padding:8px 14px;border-radius:20px;font-size:14px;display:flex;gap:8px;align-items:center;background:#000a}
.stage video.movid{position:absolute;max-width:none;max-height:none;object-fit:contain;pointer-events:none}
</style>`);
const mark=()=>`<span class="mo" title="${t('Pohyblivá fotka')}">${RING}</span>`;
const plainCell=cell;
cell=(it,n)=>{const d=plainCell(it,n);if(MO.has(it.id))d.insertAdjacentHTML('beforeend',mark());return d;};
function found(id){
  MO.add(id);LEFT.delete(id);
  document.querySelectorAll(`#canvas .cell[data-id="${id}"]`).forEach(c=>{if(!c.querySelector('.mo'))c.insertAdjacentHTML('beforeend',mark());});
}
/* Nove nalezene se jen dokresli, seznam se kvuli nim neprestavuje. */
async function load(){
  clearTimeout(timer);
  try{
    ST=await api('/api/motion');const now=new Set(ST.ids);
    LEFT=new Set(ST.left);[...MO].forEach(i=>{if(!now.has(i))MO.delete(i);});now.forEach(i=>{if(!MO.has(i))found(i);});
    draw();
  }catch(e){}
  timer=setTimeout(load,ST?.on&&ST.left.length?10000:60000);
}

/* ---- prohlizec ---- */
const plainShow=show;
show=()=>{
  plainShow();const it=LIST[VP];if(!it||it.v||$('#viewer').hidden)return;
  if(MO.has(it.id))return offer(it.id);
  if(!LEFT.has(it.id)&&it.u===CAT.me)return;
  const id=it.id,go=()=>{if(VID===id&&!$('#viewer').hidden)api('/api/motion_check?id='+id).then(r=>{LEFT.delete(id);if(!r.motion)return;found(id);if(VID===id&&!$('#viewer').hidden)offer(id);},()=>{});};
  SETTLE?SETTLE.then(go):go();
};
function offer(id){
  if($('#vMedia .moplay'))return;
  const b=document.createElement('button');b.className='moplay';b.title=t('Přehrát pohyb')+' (M)';
  const label=k=>b.innerHTML=RING+`<span>${t(k)}</span>`;label('Přehrát pohyb');$('#vMedia').append(b);
  let v=null,busy=false;
  const end=()=>{v?.remove();v=null;busy=false;label('Přehrát pohyb');};
  const place=async()=>{
    const m=$('#vMedia .hi')||$('#vMedia .blur'),s=$('.stage').getBoundingClientRect(),r=m.getBoundingClientRect();
    const css=((ROT.get(id)||0)+(window.ffSpin?.(id)||0))%360,W=m.naturalWidth,H=m.naturalHeight;
    let deg=css;
    // stejny tvar jako fotka = lezi stejne; jinak se fotka otocila a video v ni zustalo, jak bylo
    if((W>H)!==(v.videoWidth>v.videoHeight)&&W!==H)deg+=(await api('/api/motion_turn?id='+id)).deg;
    if(!v)return;
    const side=deg%180!==0,w=side?r.height:r.width,h=side?r.width:r.height;
    Object.assign(v.style,{width:w+'px',height:h+'px',left:r.left-s.left+(r.width-w)/2+'px',top:r.top-s.top+(r.height-h)/2+'px',transform:deg?`rotate(${deg}deg)`:''});
  };
  const start=plain=>{
    v=document.createElement('video');v.className='movid';v.playsInline=true;v.style.opacity=0;const me=v;
    let failed=false;
    const bad=()=>{if(v!==me||failed)return;failed=true;v.remove();v=null;plain?(end(),b.isConnected&&toast('Video z téhle fotky se nepodařilo přehrát.',{err:true})):start(true);};
    v.onerror=bad;v.onended=end;
    v.onloadeddata=async()=>{if(!me.videoWidth)return bad();try{await place();}catch(e){}if(v!==me)return;v.style.opacity=1;label('Zastavit pohyb');v.play().catch(()=>{if(v===me)end();});};
    v.src=`/api/motion_video?id=${id}`+(plain?'&plain=1':'');b.before(v);
  };
  b.onclick=()=>{if(busy)return end();busy=true;label('Načítám video');start(false);};
}
addEventListener('keydown',e=>{if(e.key.toLowerCase()==='m'&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!$('#viewer').hidden&&!dlg.open&&!$('#fix')?.open&&!$('#ed')?.open&&!/INPUT|TEXTAREA|SELECT/.test(e.target.tagName))$('#vMedia .moplay')?.click();});

/* ---- kos ---- */
window.moWarn=ids=>{
  const n=ids.filter(i=>MO.has(i)).length,q=ids.filter(i=>LEFT.has(i)).length;
  return (n?' '+tf('Pohyblivé jsou i s videem: {0}.',num(n)):'')+(q?' '+tf('Studio ještě neověřilo, jestli nejsou pohyblivé: {0}.',num(q)):'');
};

/* ---- nastaveni ---- */
const plainSettings=settingsPage;
settingsPage=()=>{plainSettings();if(!CFG.configured)return;const c=document.createElement('div');c.className='card';c.id='moCard';$('#page').append(c);draw();load();};
function draw(){
  const c=$('#moCard');if(!c||!ST)return;
  const left=ST.left.length;
  c.innerHTML=`<h2>${t('Pohyblivé fotky')}</h2><p class="muted" style="margin:0 0 12px">${t('Fotka s krátkým videem uvnitř souboru. Monument je neoznačuje, Studio je pozná podle konce souboru: každou zkontroluje, když ji otevřeš, nebo projde všechny tvé fotky z telefonů.')}</p>
<p style="margin:0 0 12px">${tf('Nalezeno: {0}',num(ST.ids.length))}${left?' · '+tf('zbývá zkontrolovat: {0}',num(left)):''}</p>`;
  const say=k=>{const p=document.createElement('p');p.className='muted';p.style.margin='0 0 12px';p.textContent=t(k);c.append(p);};
  if(!left)say('Všechny fotky z telefonů jsou zkontrolované.');
  if(ST.on)say(!left?'Nové fotky se kontrolují samy.':ST.resting||ST.waiting?'Čekám, až bude mít Monument volno.':'Čte se po jedné, s pauzami. Hledání jde kdykoli pozastavit a pokračuje, kde skončilo.');
  if(left||!ST.on)c.append(button(t(ST.on?'Pozastavit hledání':'Najít pohyblivé fotky'),()=>api('/api/motion',{on:!ST.on}).then(load,fail),ST.on?'':'acc'));
}
load();
})();
"""
