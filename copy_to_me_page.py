# -*- coding: utf-8 -*-
"""Kopie fotek druheho uzivatele k sobe. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Zkopírovat ke mně':'Copy to me','Zkopírovat':'Copy','Zkopíruje se {0} ({1}).':'{0} will be copied ({1}).',
'Originály zůstanou druhému uživateli. Smazat si je může jen on sám.':'The originals stay with the other user. Only they can delete them.',
'Datum a souřadnice se přenesou. Zařazení do alb, oblíbené a jména lidí ne.':'Date and coordinates carry over. Albums, favorites and names of people do not.',
'Už ve své knihovně máš: {0}.':'Already in your library: {0}.','Upravené nebo otočené: {0}. Zkopíruje se původní soubor bez úpravy.':'Edited or rotated: {0}. The original file is copied without the edit.',
'Právě se pracuje':'In progress','Ve frontě: {0}':'In the queue: {0}','Monument zpracovává: {0}':'The Monument is processing: {0}','Zrušit čekající':'Cancel the queued ones',
'Monument neodpovídal, kopírování chvíli počká a pak zkusí pokračovat.':'The Monument did not respond. Copying will wait a while and then try to continue.',
'Zkopírováno: {0}':'Copied: {0}','Vyprázdnit seznam':'Clear the list','Přidáno do fronty':'Added to the queue',
'Vyber fotky druhého uživatele a dej Zkopírovat ke mně. Tady uvidíš, jak kopírování pokračuje.':'Select the other user\'s photos and choose Copy to me. You will see the progress here.',
'Zjišťuji stav':'Checking','Stahuji originál':'Downloading the original','Nahrávám kopii':'Uploading the copy','Čekám, až Monument kopii zařadí':'Waiting for the Monument to add the copy','Porovnávám kopii s originálem':'Comparing the copy with the original','Přenáším datum a místo':'Transferring date and place',
'Studio neví, který účet je tvůj':'Studio does not know which account is yours','Ve výběru není nic nového ke zkopírování':'There is nothing new in the selection to copy',
'Originál už v knihovně není':'The original is no longer in the library','Originál se mezitím změnil':'The original has changed in the meantime','Kopie se liší od originálu':'The copy differs from the original',
'Tenhle typ souboru Studio nahrát neumí':'Studio cannot upload this file type','Stažený originál neodpovídá údajům v Monumentu':'The downloaded original does not match the Monument\'s records',
'Monument kopii nepřijal jako samostatný soubor':'The Monument did not accept the copy as a separate file','Monument kopii nepřiřadil tobě':'The Monument did not assign the copy to you',
'Stejný soubor máš v koši, nejdřív ho tam obnov nebo smaž':'You have the same file in the trash, restore or delete it there first','Monument kopii opakovaně zahodil':'The Monument repeatedly dropped the copy',
'Monument kopii ani po hodině nezařadil do knihovny':'The Monument did not add the copy to the library even after an hour','Na kopii se nepodařilo přenést datum':'The date could not be transferred to the copy','Bez místa: {0}. Monument ho u těchto kopií nedovolil zapsat.':'Without a place: {0}. The Monument did not allow setting it on these copies.',
});
let CP=null,cpT=0;
const CPHASES={start:'Zjišťuji stav',sync:'Zjišťuji stav',download:'Stahuji originál',upload:'Nahrávám kopii',wait:'Čekám, až Monument kopii zařadí',verify:'Porovnávám kopii s originálem',details:'Přenáším datum a místo'};
const cpHere=()=>ROUTE.v==='copies';
async function cpDo(body){try{CP=await api('/api/copy',body);cpDraw();cpPoll();return true;}catch(e){fail(e);return false;}}
async function copyDlg(ids){
  let P;try{P=await api('/api/copy',{do:'plan',ids});}catch(e){return fail(e);}
  const l=[];
  if(P.copy)l.push(tf('Zkopíruje se {0} ({1}).',items(P.copy),bytes(P.bytes)),t('Originály zůstanou druhému uživateli. Smazat si je může jen on sám.'),t('Datum a souřadnice se přenesou. Zařazení do alb, oblíbené a jména lidí ne.'));
  if(P.have)l.push(tf('Už ve své knihovně máš: {0}.',num(P.have)));
  if(P.edited)l.push(tf('Upravené nebo otočené: {0}. Zkopíruje se původní soubor bez úpravy.',num(P.edited)));
  openDlg(`<h2>${t('Zkopírovat ke mně')}</h2>${l.map(x=>`<p>${esc(x)}</p>`).join('')}<div class="btns"><button data-close>Zrušit</button><button class="acc" id="cpGo"${P.copy?'':' disabled'}>${t('Zkopírovat')}</button></div>`);
  $('#cpGo').onclick=async()=>{dlg.close();if(await cpDo({do:'add',ids})){clearSel();toast('Přidáno do fronty');location.hash='copies';}};
}
async function copiesPage(){
  $('#page').innerHTML='<div id="cpTop"></div>';
  try{CP=await api('/api/copy');}catch(e){return fail(e);}
  cpDraw();cpPoll();
}
function cpPoll(){
  clearTimeout(cpT);const busy=CP&&(CP.now||CP.n.queued||CP.n.waiting);
  $('#nCopy').textContent=CP&&CP.n.error?num(CP.n.error):'';
  if(!busy)return;
  cpT=setTimeout(async()=>{try{CP=await api('/api/copy');}catch(e){return cpHere()&&fail(e);}cpDraw();cpPoll();},cpHere()?1500:10000);
}
function cpDraw(){
  if(!cpHere()||!$('#cpTop'))return;
  const n=CP.n,w=CP.now;let h='';
  if(CP.resting)h+=`<div class="card">${t('Monument neodpovídal, kopírování chvíli počká a pak zkusí pokračovat.')}</div>`;
  else if(CP.settling)h+=`<div class="card">${t('Začnu, až bude Monument 10 minut bez potíží odpovídat.')}</div>`;
  if(w||n.queued||n.waiting)h+=`<div class="card"><h2>${t(w?CPHASES[w.phase]:CP.settling||CP.resting?'Ve frontě':'Právě se pracuje')}</h2>${w?`<b style="overflow-wrap:anywhere">${esc(w.name)}</b><div class="bar"><i style="width:${100*w.part}%"></i></div>`:''}<div class="row"><span class="muted" style="flex:1">${[n.queued&&tf('Ve frontě: {0}',num(n.queued)),n.waiting&&tf('Monument zpracovává: {0}',num(n.waiting))].filter(Boolean).join(' · ')}</span>${n.queued?`<button data-cp="cancel">${t('Zrušit čekající')}</button>`:''}</div></div>`;
  if(n.error)h+=`<div class="card"><h2>${t('Nepovedlo se')} (${num(n.error)})</h2>${CP.errors.map(j=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(j.id)}"><div><b>${esc(j.name)}</b><div class="muted">${esc(t(j.error||''))}</div></div></div>`).join('')}<div class="row" style="margin-top:12px"><button data-cp="retry" class="acc">${t('Zkusit znovu')}</button></div></div>`;
  if(n.done)h+=`<div class="card"><h2>${tf('Zkopírováno: {0}',num(n.done))}</h2>${CP.noplace?`<p class="muted" style="margin-top:0">${tf('Bez místa: {0}. Monument ho u těchto kopií nedovolil zapsat.',num(CP.noplace))}</p>`:''}<button data-cp="clear">${t('Vyprázdnit seznam')}</button></div>`;
  $('#cpTop').innerHTML=h||`<div class="empty">${t('Vyber fotky druhého uživatele a dej Zkopírovat ke mně. Tady uvidíš, jak kopírování pokračuje.')}</div>`;
  $('#cpTop').querySelectorAll('[data-cp]').forEach(b=>b.onclick=()=>{b.disabled=true;cpDo({do:b.dataset.cp});});
}
api('/api/copy').then(r=>{if(!CP){CP=r;cpPoll();}},()=>{});
if(cpHere())render();
"""
