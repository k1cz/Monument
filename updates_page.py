# -*- coding: utf-8 -*-
"""Karta Verze Studia v Nastaveni a okno s aktualizaci. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'Nová verze':'New version','Verze Studia':'Studio version','Běží verze {0}.':'Version {0} is running.','Máš nejnovější verzi.':'You have the latest version.',
'Naposledy zjišťováno {0}.':'Last checked {0}.','Zkontrolovat':'Check now','Zjišťuji':'Checking','Aktualizovat a restartovat':'Update and restart',
'Je k dispozici nová verze':'A new version is available','Nové jsou jen změny v appce, Studio kvůli nim restartovat nemusíš.':'Only the app has changed, there is no need to restart Studio for it.',
'appka':'app','a další: {0}':'and more: {0}','Teď ne':'Not now',
'Studio dokončí, co má rozdělané, stáhne novou verzi a samo se znovu spustí. Fronty budou pokračovat asi 10 minut po startu, nastavení a data zůstanou.':'Studio finishes what it is in the middle of, takes the new version and starts again by itself. The queues go on about 10 minutes after the start; settings and data stay.',
'Hledání otočených fotek se zastaví, po restartu ho spusť znovu.':'The search for rotated photos stops, start it again after the restart.',
'Mění se i balíky místní AI. Kdyby po aktualizaci hledání podle obsahu nešlo, spusť znovu její instalaci.':'The local AI packages change too. If content search does not work after the update, run its installation again.',
'Tahle verze se už jednou nespustila nebo ji někdo vrátil, proto se sama nenabízí.':'This version already failed to start or was taken back, so it is not offered by itself.',
'Vrátit předchozí verzi':'Go back to the previous version','Vrátit předchozí verzi?':'Go back to the previous version?',
'Studio se restartuje do verze {0}. Data a nastavení zůstanou.':'Studio restarts into version {0}. Data and settings stay.','Vrátit':'Go back',
'Studio se aktualizuje':'Studio is updating','Studio se restartuje':'Studio is restarting','Restartovat Studio':'Restart Studio','Restartovat Studio?':'Restart Studio?','Restartovat':'Restart',
'Studio dokončí, co má rozdělané, a samo se znovu spustí. Fronty budou pokračovat asi 10 minut po startu, nastavení a data zůstanou.':'Studio finishes what it is in the middle of and starts again by itself. The queues go on about 10 minutes after the start; settings and data stay.',
'Studio je restartované.':'Studio has restarted.','Studio napoprvé nenaběhlo, spouštěč ho spustil znovu.':'Studio did not come up the first time, it was started again.',
'Studio se zatím neozvalo. Zkontroluj připojení nebo VPN. Stránka to zkouší dál a sama se načte; když se to nepovede, je potřeba podívat se na počítač.':'Studio has not answered yet. Check the connection or the VPN. The page keeps trying and reloads by itself; if it does not, someone has to look at the computer.','Čekám, až skončí: {0}.':'Waiting for: {0}.','Dokončuji rozdělanou práci: {0}.':'Finishing work in progress: {0}.',
'Dokončuji rozdělanou práci.':'Finishing work in progress.','Restartuji. Stránka se sama načte znovu.':'Restarting. The page reloads by itself.',
'Restart trvá déle než obvykle. Podívej se do okna Studia.':'The restart is taking longer than usual. Look into the window of Studio.',
'export':'export','sestřih':'highlight video','oprava fotky':'photo repair','úprava fotky':'photo editing','fotokniha':'photo book','instalace':'installation','otáčení fotky':'turning a photo','kopie fotky':'copying a photo',
'zápis do souboru':'writing into a file','zmenšení videa':'video compression','záloha':'backup','požadavek stránky nebo telefonu':'a request of the page or the phone',
'Studio je aktualizované.':'Studio is updated.','Běží zase předchozí verze.':'The previous version is running again.',
'Nová verze se nespustila, běží zase předchozí.':'The new version did not start, the previous one is running again.','Aktualizace se nepovedla: {0}':'The update failed: {0}',
'Zjistit nové verze se nepodařilo: {0}':'Checking for new versions failed: {0}',
'Spusť Studio přes run.bat, jinak se neumí samo restartovat':'Start Studio with run.bat, otherwise it cannot restart by itself','Na počítači chybí program Git':'Git is not installed on this computer',
'Složka Studia není na větvi main':'The Studio folder is not on the main branch',
'Ve složce Studia jsou ručně změněné soubory, aktualizace by je mohla přepsat':'Files in the Studio folder were changed by hand, an update could overwrite them',
'Ve složce Studia jsou změny, které nejsou na GitHubu':'The Studio folder has changes that are not on GitHub',
'Studio se právě aktualizuje, zkus to za chvíli':'Studio is updating, try again in a moment','Aktualizace už probíhá':'An update is already running',
'Není na co přejít, zkontroluj nové verze znovu':'There is nothing to move to, check for new versions again',
'Nejnovější appka na tomhle počítači: {0}. Spárovaný telefon si ji odsud může stáhnout.':'The newest app on this computer: {0}. A paired phone can download it from here.'});
(()=>{
const JOBS={export:'export',film:'sestřih',repair:'oprava fotky',edit:'úprava fotky',book:'fotokniha',install:'instalace',turn:'otáčení fotky',copy:'kopie fotky',fix:'zápis do souboru',compress:'zmenšení videa',backup:'záloha',ask:'požadavek stránky nebo telefonu'};
const when=x=>fmt(x,new Intl.DateTimeFormat(LANG,{dateStyle:'medium',timeStyle:'short'}));
let watching=false;
const list=u=>`<ul style="margin:0 0 12px;padding-left:20px;max-height:38vh;overflow:auto">${u.changes.map(c=>`<li>${esc(c.text)}${c.app?` <span class="muted">(${t('appka')})</span>`:''}</li>`).join('')}</ul>`+
  (u.count>u.changes.length?`<p class="muted">${tf('a další: {0}',num(u.count-u.changes.length))}</p>`:'');
function outcome(l){
  if(l.do==='restart')return toast(l.result==='failed'?'Studio napoprvé nenaběhlo, spouštěč ho spustil znovu.':'Studio je restartované.');
  if(l.result==='ok')return toast(l.do==='back'?'Běží zase předchozí verze.':'Studio je aktualizované.');
  if(l.result==='failed')return toast('Nová verze se nespustila, běží zase předchozí.',{err:true});
  if(l.result==='error')toast(tf('Aktualizace se nepovedla: {0}',t(l.error||'')),{err:true});
}
/* Prubeh az do restartu; okno jde zavrit, restart se tim nezrusi */
async function watch(before,what){
  if(watching)return;watching=true;let seen=false,lost=0;
  openDlg(`<h2>${t(what==='restart'?'Studio se restartuje':'Studio se aktualizuje')}</h2><p id="upNow">${t('Dokončuji rozdělanou práci.')}</p><div class="btns"><button id="upStop">Zrušit</button></div>`);
  $('#upStop').onclick=()=>api('/api/update',{do:'cancel'}).catch(fail);
  for(;;){
    let u=null;try{u=await (await fetch('/api/update',{signal:AbortSignal.timeout(8000)})).json();}catch(e){}
    const p=$('#upNow'),b=$('#upStop');
    if(u&&u.last&&u.last.at!==before){try{sessionStorage.setItem('updated','1');}catch(e){}location.reload();return;}
    if(u&&u.phase){
      seen=true;const w=u.waits.map(x=>t(JOBS[x]||x)).join(', ');
      if(p)p.textContent=u.phase==='restarting'?t('Restartuji. Stránka se sama načte znovu.'):u.phase==='waiting'&&w?tf('Čekám, až skončí: {0}.',w):w?tf('Dokončuji rozdělanou práci: {0}.',w):t('Dokončuji rozdělanou práci.');
      if(b)b.hidden=u.phase==='restarting';
    }else if(u&&seen&&!lost){watching=false;if($('#upNow'))dlg.close();if(u.error)fail(new Error(u.error));updateCard();return;}
    else if(!u){lost++;if(p)p.textContent=t(REMOTE&&lost>60?'Studio se zatím neozvalo. Zkontroluj připojení nebo VPN. Stránka to zkouší dál a sama se načte; když se to nepovede, je potřeba podívat se na počítač.':lost>240?'Restart trvá déle než obvykle. Podívej se do okna Studia.':'Restartuji. Stránka se sama načte znovu.');if(b)b.hidden=true;}
    else if(!seen&&++lost>5){watching=false;if($('#upNow'))dlg.close();return;}
    await new Promise(r=>setTimeout(r,1000));
  }
}
async function go(what){
  try{const u=await api('/api/update');await api('/api/update',{do:what});watch(u.last.at,what);}catch(e){fail(e);}
}
async function offer(){
  let u;try{u=await api('/api/update');}catch(e){return fail(e);}
  if(u.phase)return watch(u.last.at);
  if(!u.count)return toast('Máš nejnovější verzi.');
  if(u.why)return toast(u.why,{err:true});
  openDlg(`<h2>${t('Je k dispozici nová verze')}</h2>${list(u)}${u.ai?`<p>${t('Mění se i balíky místní AI. Kdyby po aktualizaci hledání podle obsahu nešlo, spusť znovu její instalaci.')}</p>`:''}<p class="muted">${t('Studio dokončí, co má rozdělané, stáhne novou verzi a samo se znovu spustí. Fronty budou pokračovat asi 10 minut po startu, nastavení a data zůstanou.')} ${t('Hledání otočených fotek se zastaví, po restartu ho spusť znovu.')}</p><div class="btns"><button data-close>${t('Teď ne')}</button><button class="acc" id="upGo">${t('Aktualizovat a restartovat')}</button></div>`);
  $('#upGo').onclick=()=>go('update');
}
window.updateSeen=s=>{$('#updBtn').hidden=!(s&&(s.offer||s.phase));};
$('#updBtn').onclick=offer;
window.updateCard=async()=>{
  let u;try{u=await api('/api/update');}catch(e){return;}
  const c=$('#upCard');if(!c)return;
  const only=u.count&&u.changes.every(x=>x.app);
  c.innerHTML=`<h2>${t('Verze Studia')}</h2><p class="muted" style="margin:0 0 12px">${u.version?tf('Běží verze {0}.',esc(u.version))+' ':''}${u.checked?tf('Naposledy zjišťováno {0}.',when(u.checked)):''}</p>`+
    (u.why?`<p style="color:var(--bad)">${esc(t(u.why))}</p>`:'')+(u.error?`<p style="color:var(--bad)">${esc(tf('Zjistit nové verze se nepodařilo: {0}',t(u.error)))}</p>`:'')+
    (u.count?`<p>${t(only?'Nové jsou jen změny v appce, Studio kvůli nim restartovat nemusíš.':'Je k dispozici nová verze')}</p>${list(u)}`:u.checked&&!u.why&&!u.error?`<p>${t('Máš nejnovější verzi.')}</p>`:'')+
    (u.bad?`<p>${t('Tahle verze se už jednou nespustila nebo ji někdo vrátil, proto se sama nenabízí.')}</p>`:'')+
    `<div class="row">${u.count&&!u.why?`<button class="${only||u.bad?'':'acc'}" id="upNew">${t('Aktualizovat a restartovat')}</button>`:''}<button id="upCheck">${t('Zkontrolovat')}</button>${u.back&&!u.why?`<button id="upBack">${t('Vrátit předchozí verzi')}</button>`:''}${u.restart?`<button id="upAgain">${t('Restartovat Studio')}</button>`:''}</div>`;
  if($('#upNew'))$('#upNew').onclick=offer;
  if($('#upBack'))$('#upBack').onclick=()=>ask(t('Vrátit předchozí verzi?'),tf('Studio se restartuje do verze {0}. Data a nastavení zůstanou.',u.back),t('Vrátit'),()=>go('back'));
  if($('#upAgain'))$('#upAgain').onclick=()=>ask(t('Restartovat Studio?'),t('Studio dokončí, co má rozdělané, a samo se znovu spustí. Fronty budou pokračovat asi 10 minut po startu, nastavení a data zůstanou.')+' '+t('Hledání otočených fotek se zastaví, po restartu ho spusť znovu.'),t('Restartovat'),()=>go('restart'));
  $('#upCheck').onclick=async e=>{e.target.disabled=true;e.target.textContent=t('Zjišťuji');try{await api('/api/update',{do:'check'});}catch(x){fail(x);}updateCard();};
};
if($('#upCard'))updateCard();
try{if(sessionStorage.getItem('updated')){sessionStorage.removeItem('updated');api('/api/update').then(u=>outcome(u.last),()=>{});}}catch(e){}
})();
"""
