# -*- coding: utf-8 -*-
"""Presun fotek mezi uzivateli. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, button...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Přesun mezi uživateli':'Move between users','Přesunout k uživateli':'Move to a user','Komu':'To','Přesunout':'Move','Zkopírovat':'Copy',
'Přesune se {0} ({1}).':'{0} will be moved ({1}).','Přesune se {0}, zkopíruje se {1} ({2}).':'{0} will be moved, {1} copied ({2}).','Zkopíruje se {0} ({1}).':'{0} will be copied ({1}).',
'Originál půjde do koše původního vlastníka, až bude kopie ověřená.':'The original goes to its owner\'s trash once the copy is verified.',
'Originály zůstanou původnímu vlastníkovi, protože Studio nemá jeho přihlášení.':'The originals stay with their owner, because Studio does not have their sign-in.',
'Datum a místo se přenesou. Zařazení do alb, oblíbené a jména lidí ne.':'Date and place carry over. Albums, favorites and names of people do not.',
'Z vybraných v albech: {0}, oblíbené: {1}, s pojmenovanými lidmi: {2}.':'From the selection in albums: {0}, favorites: {1}, with named people: {2}.',
'Vynechá se {0}: jsou upravené nebo otočené a úprava by se ztratila.':'{0} will be skipped: they are edited or rotated and the edit would be lost.',
'Tomuhle uživateli z výběru není co přesunout.':'There is nothing in the selection to move to this user.',
'K přesunu je potřeba přihlášení druhého uživatele. Přidáš ho v Nastavení.':'Moving needs the other user\'s sign-in. You add it in Settings.','Otevřít Nastavení':'Open Settings',
'Právě se pracuje':'In progress','Ve frontě: {0}':'In the queue: {0}','Monument zpracovává: {0}':'The Monument is processing: {0}','Zrušit čekající':'Cancel the queued ones',
'Monument neodpovídal, přesun chvíli počká a pak zkusí pokračovat.':'The Monument did not respond. Moving will wait a while and then try to continue.',
'Hotovo: {0}':'Done: {0}','Z toho jen zkopírované: {0}':'Only copied: {0}','Vyprázdnit seznam':'Clear the list',
'Kopie už u nového vlastníka je. Opakování přesun dokončí.':'The new owner already has the copy. Trying again finishes the move.',
'Vyber fotky v knihovně a dej Přesunout k uživateli. Tady uvidíš, jak přesun pokračuje.':'Select photos in the library and choose Move to a user. You will see the progress here.',
'Zjišťuji stav':'Checking','Stahuji originál':'Downloading the original','Nahrávám kopii':'Uploading the copy','Čekám, až Monument kopii zařadí':'Waiting for the Monument to add the copy','Porovnávám kopii s originálem':'Comparing the copy with the original','Přenáším datum a místo':'Transferring date and place','Dávám originál do koše':'Moving the original to the trash',
'Přihlášení dalších uživatelů':'Sign-in of other users','Pro přesun fotek mezi uživateli. Údaje z telefonu druhého uživatele zadej jen s jeho souhlasem: Studio pak může jeho jménem nahrávat a dávat přesunuté fotky do koše. Zůstávají jen v souboru config.json na tomto počítači.':'For moving photos between users. Enter the details from the other user\'s phone only with their consent: Studio can then upload and move the moved photos to the trash on their behalf. They stay only in config.json on this computer.',
'přihlášení uložené':'sign-in saved','bez přihlášení':'no sign-in','Přidat přihlášení':'Add sign-in','Přihlášení je uložené':'The sign-in is saved','Přihlášení je odebrané':'The sign-in is removed','Přidáno do fronty':'Added to the queue',
'Vyplň clid i Authorization':'Fill in both clid and Authorization','Tohle nevypadá jako clid a Authorization':'This does not look like a clid and Authorization','Takový telefon Monument nezná':'The Monument does not know this phone',
'Tohle je přihlášení k tvému vlastnímu účtu':'This is the sign-in of your own account','Monument tohle přihlášení odmítl':'The Monument refused this sign-in','Za tohohle uživatele se Studio neumí přihlásit':'Studio cannot sign in as this user',
'Ve výběru není nic, co by šlo přesunout':'There is nothing in the selection that can be moved','Chybí přihlášení uživatele, doplň ho v Nastavení':'The user\'s sign-in is missing, add it in Settings',
'Originál už v knihovně není':'The original is no longer in the library','Fotka je upravená nebo otočená, úprava by se ztratila':'The photo is edited or rotated, the edit would be lost','Originál se mezitím změnil':'The original has changed in the meantime',
'Kopie se liší od originálu, originál zůstal na místě':'The copy differs from the original, the original was left in place','Tenhle typ souboru Studio nahrát neumí':'Studio cannot upload this file type','Stažený originál neodpovídá údajům v Monumentu':'The downloaded original does not match the Monument\'s records',
'Monument kopii nepřijal jako samostatný soubor, originál zůstal na místě':'The Monument did not accept the copy as a separate file, the original was left in place','Monument kopii nepřiřadil novému vlastníkovi, originál zůstal na místě':'The Monument did not assign the copy to the new owner, the original was left in place',
'Stejný soubor má nový vlastník v koši, nejdřív ho tam obnov nebo smaž':'The new owner has the same file in the trash, restore or delete it there first','Monument kopii opakovaně zahodil, originál zůstal na místě':'The Monument repeatedly dropped the copy, the original was left in place',
'Monument kopii ani po hodině nezařadil do knihovny, originál zůstal na místě':'The Monument did not add the copy to the library even after an hour, the original was left in place','Na kopii se nepodařilo přenést datum nebo místo, originál zůstal na místě':'The date or place could not be transferred to the copy, the original was left in place',
'Kopie mezitím zmizela, originál zůstal na místě':'The copy has disappeared in the meantime, the original was left in place','Originál se nepodařilo dát do koše, soubor je teď u obou uživatelů':'The original could not be moved to the trash, both users now have the file',
});
let MV=null,mvT=0;
const MPHASE={start:'Zjišťuji stav',sync:'Zjišťuji stav',download:'Stahuji originál',upload:'Nahrávám kopii',wait:'Čekám, až Monument kopii zařadí',verify:'Porovnávám kopii s originálem',details:'Přenáším datum a místo',trash:'Dávám originál do koše'};
const mvHere=()=>ROUTE.v==='moves',mvName=u=>u.name||tf('Uživatel {0}',u.id);
async function mvDo(body){try{MV=await api('/api/move',body);mvDraw();mvPoll();return true;}catch(e){fail(e);return false;}}
async function moveDlg(ids){
  let P;try{P=await api('/api/move',{do:'plan',ids});}catch(e){return fail(e);}
  const to=P.to.filter(u=>u.move+u.copy+u.edited).sort((a,b)=>b.move+b.copy-a.move-a.copy);
  if(!to.length){
    openDlg(`<h2>${t('Přesunout k uživateli')}</h2><p>${t('K přesunu je potřeba přihlášení druhého uživatele. Přidáš ho v Nastavení.')}</p><div class="btns"><button data-close>Zrušit</button><button class="acc" id="mSet">${t('Otevřít Nastavení')}</button></div>`);
    $('#mSet').onclick=()=>{dlg.close();location.hash='settings';};return;
  }
  openDlg(`<h2>${t('Přesunout k uživateli')}</h2><div class="kv"><label for="mTo">${t('Komu')}</label><select id="mTo">${to.map(u=>`<option value="${u.id}">${esc(mvName(u))}${u.me?' '+t('(ty)'):''}</option>`).join('')}</select></div><div id="mText"></div><div class="btns"><button data-close>Zrušit</button><button class="acc" id="mGo"></button></div>`);
  const draw=()=>{
    const u=to.find(u=>u.id===+$('#mTo').value),s=bytes(u.bytes),l=[];
    if(!u.move&&!u.copy)l.push(t('Tomuhle uživateli z výběru není co přesunout.'));
    else{
      l.push(u.move&&u.copy?tf('Přesune se {0}, zkopíruje se {1} ({2}).',items(u.move),items(u.copy),s):tf(u.move?'Přesune se {0} ({1}).':'Zkopíruje se {0} ({1}).',items(u.move||u.copy),s));
      if(u.move)l.push(t('Originál půjde do koše původního vlastníka, až bude kopie ověřená.'));
      if(u.copy)l.push(t('Originály zůstanou původnímu vlastníkovi, protože Studio nemá jeho přihlášení.'));
      l.push(t('Datum a místo se přenesou. Zařazení do alb, oblíbené a jména lidí ne.')+(u.albums+u.favs+u.people?' '+tf('Z vybraných v albech: {0}, oblíbené: {1}, s pojmenovanými lidmi: {2}.',num(u.albums),num(u.favs),num(u.people)):''));
    }
    if(u.edited)l.push(tf('Vynechá se {0}: jsou upravené nebo otočené a úprava by se ztratila.',items(u.edited)));
    $('#mText').innerHTML=l.map(x=>`<p>${esc(x)}</p>`).join('');
    $('#mGo').textContent=t(u.move||!u.copy?'Přesunout':'Zkopírovat');$('#mGo').disabled=!(u.move+u.copy);
  };
  $('#mTo').onchange=draw;draw();
  $('#mGo').onclick=async()=>{const u=+$('#mTo').value;dlg.close();if(await mvDo({do:'add',ids,to:u})){clearSel();toast('Přidáno do fronty');location.hash='moves';}};
}
async function movesPage(){
  $('#page').innerHTML='<div id="mvTop"></div>';
  try{MV=await api('/api/move');}catch(e){return fail(e);}
  mvDraw();mvPoll();
}
function mvPoll(){
  clearTimeout(mvT);const busy=MV&&(MV.now||MV.n.queued||MV.n.waiting);
  $('#nMov').textContent=MV&&MV.n.error?num(MV.n.error):'';
  if(!busy)return;
  mvT=setTimeout(async()=>{try{MV=await api('/api/move');}catch(e){return mvHere()&&fail(e);}mvDraw();mvPoll();},mvHere()?1500:10000);
}
function mvDraw(){
  if(!mvHere()||!$('#mvTop'))return;
  const n=MV.n,w=MV.now;let h='';
  if(MV.resting)h+=`<div class="card">${t('Monument neodpovídal, přesun chvíli počká a pak zkusí pokračovat.')}</div>`;
  if(w||n.queued||n.waiting)h+=`<div class="card"><h2>${t(w?MPHASE[w.phase]:'Právě se pracuje')}</h2>${w?`<b style="overflow-wrap:anywhere">${esc(w.name)}</b><div class="bar"><i style="width:${100*w.part}%"></i></div>`:''}<div class="row"><span class="muted" style="flex:1">${[n.queued&&tf('Ve frontě: {0}',num(n.queued)),n.waiting&&tf('Monument zpracovává: {0}',num(n.waiting))].filter(Boolean).join(' · ')}</span>${n.queued?`<button data-mv="cancel">${t('Zrušit čekající')}</button>`:''}</div></div>`;
  if(n.error)h+=`<div class="card"><h2>${t('Nepovedlo se')} (${num(n.error)})</h2>${MV.errors.map(j=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(j.id)}"><div><b>${esc(j.name)}</b><div class="muted">${esc(t(j.error||''))}${j.new_id&&!j.keep?'<br>'+t('Kopie už u nového vlastníka je. Opakování přesun dokončí.'):''}</div></div></div>`).join('')}<div class="row" style="margin-top:12px"><button data-mv="retry" class="acc">${t('Zkusit znovu')}</button></div></div>`;
  if(n.done)h+=`<div class="card"><h2>${tf('Hotovo: {0}',num(n.done))}</h2>${MV.kept?`<p class="muted" style="margin-top:0">${tf('Z toho jen zkopírované: {0}',num(MV.kept))}</p>`:''}<button data-mv="clear">${t('Vyprázdnit seznam')}</button></div>`;
  $('#mvTop').innerHTML=h||`<div class="empty">${t('Vyber fotky v knihovně a dej Přesunout k uživateli. Tady uvidíš, jak přesun pokračuje.')}</div>`;
  $('#mvTop').querySelectorAll('[data-mv]').forEach(b=>b.onclick=()=>{b.disabled=true;mvDo({do:b.dataset.mv});});
}
/* Nastaveni: prihlaseni dalsich uzivatelu */
async function moveSettings(){
  let d;try{d=await api('/api/move');}catch(e){return;}
  if(ROUTE.v!=='settings'||!CAT)return;
  const us=d.users.filter(u=>!u.me);if(!us.length)return;
  $('#mvSet')?.remove();
  $('#page').insertAdjacentHTML('beforeend',`<form class="card" id="mvSet"><h2>${t('Přihlášení dalších uživatelů')}</h2>${us.map(u=>`<div class="row"><span style="flex:1">${esc(mvName(u))} · <span class="muted">${t(u.access?'přihlášení uložené':'bez přihlášení')}</span></span>${u.access?`<button type="button" data-out="${u.id}">Odebrat</button>`:''}</div>`).join('')}
    <div class="kv" style="margin-top:12px"><label for="mClid">clid</label><input id="mClid" autocomplete="off"><label for="mAuth">Authorization</label><input id="mAuth" type="password" autocomplete="off"></div><div class="row" style="margin-top:12px"><button class="acc">${t('Přidat přihlášení')}</button></div><p class="muted" style="margin:14px 0 0">${t('Pro přesun fotek mezi uživateli. Údaje z telefonu druhého uživatele zadej jen s jeho souhlasem: Studio pak může jeho jménem nahrávat a dávat přesunuté fotky do koše. Zůstávají jen v souboru config.json na tomto počítači.')}</p></form>`);
  const go=(body,text)=>api('/api/move',body).then(()=>{toast(text);moveSettings();},fail);
  $('#mvSet').onsubmit=e=>{e.preventDefault();go({do:'login',clid:$('#mClid').value,auth:$('#mAuth').value},'Přihlášení je uložené');};
  $('#mvSet').querySelectorAll('[data-out]').forEach(b=>b.onclick=()=>go({do:'logout',user:+b.dataset.out},'Přihlášení je odebrané'));
}
api('/api/move').then(r=>{if(!MV){MV=r;mvPoll();}},()=>{});
if(mvHere()||ROUTE.v==='settings')render();
"""
