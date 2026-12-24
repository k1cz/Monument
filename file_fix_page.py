# -*- coding: utf-8 -*-
"""Stranka Opravy do souboru. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, img, toast...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Datum opravené v Oprava data a otočení fotky zná jen Monument. Tady se zapíšou přímo do souboru, takže budou platit i jinde.':'The dates fixed in Fix dates and the rotation are known only to the Monument. Here they are written into the file itself, so they hold elsewhere too.',
'Opravený soubor se nahraje jako nová fotka. Původní jde do koše, až když obě porovnáš a potvrdíš to.':'The fixed file is uploaded as a new photo. The original goes to the trash only after you compare both and confirm.',
'Monument maže fotky se stejným obrazem, jaký už má. Neotočené fotce proto Studio ubere poslední řádek bodů, jinak se obraz nemění. Na skutečném Monumentu to ještě není vyzkoušené, začni jednou fotkou.':'The Monument deletes photos with the same picture as one it already has. Studio therefore removes the last row of pixels from a photo that is not rotated, otherwise the picture stays the same. This has not been tried on a real Monument yet, start with one photo.',
'Kvůli chybě jsem zápis zastavil. Nezapsaných fotek: {0}.':'Writing stopped because of an error. Photos not written: {0}.',
'Monument novou verzi hned po nahrání smazal. Původní fotka zůstala.':'The Monument deleted the new version right after the upload. The original stayed.',
'Čekají na zápis do souboru':'Waiting to be written into the file','Žádná vlastní fotka JPEG nemá opravu, která by v souboru chyběla.':'None of your own JPEG photos has a fix that is missing from its file.',
'Zapsat do souborů ({0})':'Write into files ({0})','datum':'date','otočení':'rotation','úprava v Monumentu':'edit on the Monument','Zobrazeno {0} z {1}.':'Showing {0} of {1}.',
'Porovnej a potvrď':'Compare and confirm','Vlevo původní, vpravo nová s opravou v souboru. Klikni na fotku pro větší náhled.':'The original is on the left, the new one with the fix in the file on the right. Click a photo for a larger preview.',
'V souboru je teď: {0}.':'The file now has: {0}.','datum {0}':'date {0}','poloha':'location','otočení o {0}°':'rotation by {0}°',
'Na nové fotce chybí: {0}.':'Missing on the new photo: {0}.','Lidi může Monument ještě rozpoznat sám, zkus to později.':'The Monument may still recognize the people by itself, try again later.',
'Původní do koše':'Original to trash','Přesto původní do koše':'Original to trash anyway','Nechat původní':'Keep the original','Všechny původní do koše ({0})':'All originals to trash ({0})',
'Původní do koše: {0}?':'Originals to trash: {0}?','V knihovně zůstanou nové verze s opravou v souboru. Původní půjde z koše obnovit, dokud ho nevysypeš.':'The new versions with the fix in the file stay in the library. The originals can be restored from the trash until it is emptied.',
'Tohle se na novou fotku nepřeneslo: {0}.':'This did not carry over to the new photo: {0}.','Nová verze je v koši':'The new version is in the trash',
'Monument neodpovídal, zápis chvíli počká a pak zkusí pokračovat.':'The Monument did not respond. Writing will wait a while and then try to continue.',
'Hotovo: {0}':'Done: {0}','Původní fotky jsou v koši.':'The originals are in the trash.',
'Stahuji originál':'Downloading the original','Nahrávám opravenou fotku':'Uploading the fixed photo','Čekám, až Monument fotku zařadí':'Waiting for the Monument to add the photo','Porovnávám nahranou fotku':'Comparing the uploaded photo','Přenáším alba a oblíbené':'Transferring albums and favorites',
'Ve výběru není žádná fotka s opravou k zapsání':'No photo in the selection has a fix to write','Fotka už je v jiném stavu, obnov stránku':'The photo is in a different state now, reload the page','Opravit jde jen vlastní fotky':'Only your own photos can be fixed',
'Fotka se mezitím změnila, nová verze už neodpovídá. Dej ji do koše a zapiš opravu znovu.':'The photo has changed meanwhile and the new version no longer matches. Move it to the trash and write the fix again.',
'Nová verze v knihovně není v pořádku, původní fotka zůstala':'The new version in the library is not right, the original stayed','Na téhle fotce už není co opravit':'There is nothing left to fix on this photo',
'Do tohohle souboru opravu zapsat nejde':'The fix cannot be written into this file','Monument novou verzi nepřijal jako samostatný soubor':'The Monument did not accept the new version as a separate file',
'Fotka je upravená v mobilu (ořez, filtr), taková úprava se do souboru zapsat nedá':'The photo was edited on the phone (crop, filter). That kind of edit cannot be written into the file',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.ff{max-width:1100px}
.ffgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:10px;margin:12px 0}
.ffgrid button{padding:0;white-space:normal;overflow:hidden;text-align:left;display:block;border-width:2px}
.ffgrid button.on{border-color:var(--acc)}
.ffgrid img{width:100%;aspect-ratio:1;object-fit:cover;display:block;background:var(--panel2)}
.ffgrid span{display:block;padding:5px 8px 7px;font-size:12px;line-height:1.35;overflow-wrap:anywhere}
.ffpair{display:flex;gap:6px}
.ffpair img{width:150px;height:110px;object-fit:contain;background:#08090c;border-radius:6px;display:block}
@media(max-width:700px){.ffpair img{width:32vw}}
</style>`);
let FF=null,ffT=0;const ffPick=new Set();
const FFPHASE={start:'Zjišťuji stav',sync:'Zjišťuji stav',download:'Stahuji originál',upload:'Nahrávám opravenou fotku',wait:'Čekám, až Monument fotku zařadí',verify:'Porovnávám nahranou fotku',details:'Přenáším alba a oblíbené'};
const ffHere=()=>ROUTE.v==='filefix';
const ffWhen=s=>s==null?t('bez data'):new Date(s*1000).toLocaleString(LOC,{timeZone:'UTC',dateStyle:'medium',timeStyle:'short'});
const ffLost=j=>j.lost.map(k=>t(CLOST[k])).join(', ');
async function ffDo(body){try{FF=await api('/api/filefix',body);ffDraw();ffPoll();return true;}catch(e){fail(e);return false;}}
async function fileFixPage(){
  $('#page').innerHTML='<div class="ff" id="ffTop"></div>';
  if(!CAT){firstRun();return;}
  try{FF=await api('/api/filefix');}catch(e){return fail(e);}
  ffDraw();ffPoll();
}
function ffPoll(){
  clearTimeout(ffT);if(!FF)return;
  const n=FF.n,k=n.review+n.error;$('#nFix').textContent=k?num(k):'';
  if(!(FF.now||n.queued||n.waiting))return;
  ffT=setTimeout(async()=>{
    const was=JSON.stringify(FF);
    try{FF=await api('/api/filefix');}catch(e){return ffHere()&&fail(e);}
    if(was!==JSON.stringify(FF))ffDraw();
    ffPoll();
  },ffHere()?1500:10000);
}
function ffConfirm(jobs){
  const lost=jobs.length===1&&jobs[0].lost.length?tf('Tohle se na novou fotku nepřeneslo: {0}.',ffLost(jobs[0]))+' ':'';
  ask(tf('Původní do koše: {0}?',num(jobs.length)),lost+t('V knihovně zůstanou nové verze s opravou v souboru. Původní půjde z koše obnovit, dokud ho nevysypeš.'),t('Původní do koše'),
    ()=>ffDo({do:'confirm',ids:jobs.map(j=>j.id),accepted:!!lost}),!!lost);
}
function ffDraw(){
  const box=$('#ffTop');if(!ffHere()||!box)return;
  const n=FF.n,w=FF.now,safe=FF.review.filter(j=>!j.lost.length),part=FF.todo.slice(0,200),y=$('#page').scrollTop;let h='';
  h+=`<div class="card"><p style="margin-top:0">${t('Datum opravené v Oprava data a otočení fotky zná jen Monument. Tady se zapíšou přímo do souboru, takže budou platit i jinde.')}</p><p>${t('Opravený soubor se nahraje jako nová fotka. Původní jde do koše, až když obě porovnáš a potvrdíš to.')}</p><p style="margin-bottom:0;color:#ffe2a0">${t('Monument maže fotky se stejným obrazem, jaký už má. Neotočené fotce proto Studio ubere poslední řádek bodů, jinak se obraz nemění. Na skutečném Monumentu to ještě není vyzkoušené, začni jednou fotkou.')}</p></div>`;
  if(FF.halted)h+=`<div class="card">${tf('Kvůli chybě jsem zápis zastavil. Nezapsaných fotek: {0}.',num(FF.halted))}</div>`;
  if(FF.resting)h+=`<div class="card">${t('Monument neodpovídal, zápis chvíli počká a pak zkusí pokračovat.')}</div>`;
  else if(FF.settling)h+=`<div class="card">${t('Začnu, až bude Monument 10 minut bez potíží odpovídat.')}</div>`;
  if(w||n.queued||n.waiting)h+=`<div class="card"><h2>${t(w?FFPHASE[w.phase]:FF.settling||FF.resting?'Ve frontě':'Právě se pracuje')}</h2>${w?`<b style="overflow-wrap:anywhere">${esc(w.name)}</b><div class="bar"><i style="width:${100*w.part}%"></i></div>`:''}<div class="row"><span class="muted" style="flex:1">${[n.queued&&tf('Ve frontě: {0}',num(n.queued)),n.waiting&&tf('Monument zpracovává: {0}',num(n.waiting))].filter(Boolean).join(' · ')}</span>${n.queued?`<button data-ff="cancel">${t('Zrušit čekající')}</button>`:''}</div></div>`;
  if(n.review)h+=`<div class="card"><h2>${t('Porovnej a potvrď')} (${num(n.review)})</h2><p class="muted" style="margin-top:0">${t('Vlevo původní, vpravo nová s opravou v souboru. Klikni na fotku pro větší náhled.')}</p>${FF.review.map((j,i)=>{
    const has=[j.when!=null&&tf('datum {0}',ffWhen(j.when)),j.place&&t('poloha'),j.turn&&tf('otočení o {0}°',j.turn)].filter(Boolean).join(', ');
    return `<div class="row cjob"><div class="ffpair" style="flex:none">${[j.id,j.new_id].map(c=>`<a href="${img(c,'fs')}" target="_blank" rel="noopener"><img alt="" loading="lazy" src="${img(c)}"></a>`).join('')}</div><div><b>${esc(j.name)}</b><div class="muted">${esc(tf('V souboru je teď: {0}.',has))}${j.lost.length?`<br><span style="color:#ffe2a0">${esc(tf('Na nové fotce chybí: {0}.',ffLost(j)))}${j.lost.includes('people')?' '+t('Lidi může Monument ještě rozpoznat sám, zkus to později.'):''}</span>`:''}</div></div><span class="row"><button class="${j.lost.length?'':'acc'}" data-yes="${i}">${t(j.lost.length?'Přesto původní do koše':'Původní do koše')}</button><button class="ghost" data-no="${j.id}">${t('Nechat původní')}</button></span></div>`;}).join('')}${safe.length>1?`<div class="row" style="margin-top:12px"><button id="ffAll">${tf('Všechny původní do koše ({0})',num(safe.length))}</button></div>`:''}</div>`;
  if(n.error)h+=`<div class="card"><h2>${t('Nepovedlo se')} (${num(n.error)})</h2>${FF.errors.map(j=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(j.id)}"><div><b>${esc(j.name)}</b><div class="muted">${esc(t(j.error||''))}</div></div></div>`).join('')}<div class="row" style="margin-top:12px"><button data-ff="retry" class="acc">${t('Zkusit znovu')}</button><button data-ff="clear">${t('Vyprázdnit seznam')}</button></div></div>`;
  if(n.done)h+=`<div class="card"><h2>${tf('Hotovo: {0}',num(n.done))}</h2><p class="muted" style="margin-top:0">${t('Původní fotky jsou v koši.')}</p>${n.error?'':`<button data-ff="clear">${t('Vyprázdnit seznam')}</button>`}</div>`;
  h+=`<div class="card"><h2>${t('Čekají na zápis do souboru')} (${num(FF.todo.length)})</h2>${part.length?`<div class="ffgrid"></div><div class="row"><button class="acc" id="ffGo"></button><button id="ffSel"></button>${FF.todo.length>part.length?`<span class="muted">${tf('Zobrazeno {0} z {1}.',num(part.length),num(FF.todo.length))}</span>`:''}</div>`:`<p class="muted">${t('Žádná vlastní fotka JPEG nemá opravu, která by v souboru chyběla.')}</p>`}</div>`;
  box.innerHTML=h;
  box.querySelectorAll('[data-ff]').forEach(b=>b.onclick=()=>{b.disabled=true;ffDo({do:b.dataset.ff});});
  box.querySelectorAll('[data-yes]').forEach(b=>b.onclick=()=>ffConfirm([FF.review[+b.dataset.yes]]));
  box.querySelectorAll('[data-no]').forEach(b=>b.onclick=async()=>{b.disabled=true;if(await ffDo({do:'undo',ids:[+b.dataset.no]}))toast('Nová verze je v koši');});
  if($('#ffAll'))$('#ffAll').onclick=()=>ffConfirm(safe);
  if(part.length){
    const ids=new Set(part.map(x=>x.id));[...ffPick].forEach(i=>ids.has(i)||ffPick.delete(i));
    const count=()=>{$('#ffGo').textContent=tf('Zapsat do souborů ({0})',num(ffPick.size));$('#ffGo').disabled=!ffPick.size;$('#ffSel').textContent=t(ffPick.size===part.length?'Zrušit výběr':'Vybrat všechny');};
    part.forEach(x=>{
      const b=button('',()=>{ffPick.has(x.id)?ffPick.delete(x.id):ffPick.add(x.id);paint();count();}),paint=()=>{b.classList.toggle('on',ffPick.has(x.id));b.setAttribute('aria-pressed',ffPick.has(x.id));};
      b.title=x.n||'';b.innerHTML=`<img alt="" loading="lazy" src="${img(x.id)}"><span>${ffWhen(x.s)}<small style="display:block;color:var(--dim)">${[x.date&&t('datum'),x.edited&&t('úprava v Monumentu')].filter(Boolean).join(', ')}</small></span>`;
      paint();box.querySelector('.ffgrid').append(b);});
    count();
    $('#ffSel').onclick=()=>{const all=ffPick.size===part.length;ffPick.clear();if(!all)part.forEach(x=>ffPick.add(x.id));ffDraw();};
    $('#ffGo').onclick=async()=>{const ids=[...ffPick];$('#ffGo').disabled=true;if(await ffDo({do:'add',ids})){ffPick.clear();ffDraw();}};
  }
  $('#page').scrollTop=y;
}
api('/api/filefix').then(r=>{if(!FF){FF=r;ffPoll();}},()=>{});
if(ffHere())render();
"""
