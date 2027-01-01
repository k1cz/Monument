# -*- coding: utf-8 -*-
"""Karta Nocni rezim v Nastaveni, ranni souhrn a vysvetleni na strankach uloh. Pouziva pomocne funkce hlavniho skriptu."""
JS = r"""'use strict';
Object.assign(EN,{
'Noční režim':'Night mode','Otáčení fotek, zápis oprav do souborů a zpracování pro Hledání podle obsahu poběží jen v noci a po sobě, přes den nechají Monument v klidu. Spustí se jen to, co je zadané nebo zapnuté.':'Turning photos, writing fixes into files and processing for Content search will run only at night, one after another, and leave the Monument alone during the day. Only what has been asked for or switched on is run.',
'Zapnout noční režim':'Turn night mode on','Od':'From','Do':'To','Během práce nenechat počítač usnout':'Keep the computer awake while working',
'Platí jen v nastaveném čase a jen dokud je co dělat. Spící počítač to neprobudí a nastavení napájení ve Windows se nemění.':'Only within the set hours and only while there is something to do. It does not wake a sleeping computer and the power settings of Windows stay as they are.',
'Studio musí běžet, okno prohlížeče zavřít můžeš.':'Studio must be running; the browser window can be closed.',
'Úlohy teď běží hned, jak je zadáš.':'Tasks now run as soon as you ask for them.','V noci není co dělat.':'There is nothing to do at night.','Další noc: od {0}. Čeká na ni: {1}.':'The next night starts at {0}. Waiting for it: {1}.',
'Pracuje se: {0}.':'Working on: {0}.','Všechno je hotové.':'Everything is done.','otáčení fotek':'turning photos','zápis do souborů':'writing into files','hledání podle obsahu':'content search','kontrola záloh':'backup check','zkontrolováno souborů v zálohách: {0}':'files checked in the backups: {0}','Kontrola záloh':'Backup check',
'otáčení fotek ({0})':'turning photos ({0})','zápis do souborů ({0})':'writing into files ({0})',
'Spustit hned':'Start now','Nechat na noc':'Leave for the night','Zkusit znovu':'Try again','Souhrn poslední noci':'Summary of the last night',
'Neplatné nastavení':'Invalid setting','Začátek a konec musí být v jiný čas':'The start and the end must differ','Noční režim je vypnutý, úlohy běží samy':'Night mode is off, tasks run by themselves',
'Počká to na noc, od {0}.':'It waits for the night and starts at {0}.','Nejdřív je na řadě: {0}.':'First in line: {0}.',
'Zastaveno kvůli opakovaným chybám, samo to nepoběží.':'Stopped after repeated errors, it will not go on by itself.','Důvod: {0}':'Reason: {0}',
'Do Monumentu se nahrávají fotky odjinud, počkám, až to skončí.':'Photos are being uploaded to the Monument from elsewhere, waiting until that ends.',
'Studio teď s Monumentem dělá něco jiného, počkám, až to skončí.':'Studio is doing something else with the Monument, waiting until that ends.',
'Monument tuhle noc několikrát přestal odpovídat, do další noci ho nechám v klidu.':'The Monument stopped answering several times tonight, it is left alone until the next night.',
'Souhrn noci':'Summary of the night','Noční úlohy':'Night tasks','otočeno {0}':'turned {0}','ke kontrole {0} se zápisem do souboru':'written into files, to check: {0}','do hledání přidáno {0}':'added to the search: {0}','nepovedlo se {0}':'failed: {0}',
'nic se neudělalo':'nothing was done','zbývá {0}':'left: {0}','nic nezbývá':'nothing left','Podrobnosti':'Details','Zavřít':'Close','Otáčení fotek':'Turning photos','Zápis do souborů':'Writing into files','Hledání podle obsahu':'Content search',
'připraveno ke kontrole {0}':'ready to check: {0}','upravené v mobilu, čekají na tebe: {0}':'edited on the phone, waiting for you: {0}','nešlo přečíst: {0}':'unreadable: {0}','přidáno {0}':'added: {0}',
'Co práci zdrželo':'What held the work up','Od {0} do {1} počítač spal.':'The computer slept from {0} to {1}.','Od {0} do {1} Studio neběželo.':'Studio was not running from {0} to {1}.',
'Spící počítač Studio neprobudí. Pomůže začít dřív, dokud u něj ještě jsi.':'Studio does not wake a sleeping computer. An earlier start helps, while you are still at it.',
'Kvůli nahrávání do Monumentu odjinud: {0}.':'Because of uploads to the Monument from elsewhere: {0}.','Kvůli jiné práci Studia: {0}.':'Because of other work of Studio: {0}.','Než byl Monument 10 minut bez potíží: {0}.':'Until the Monument had been fine for 10 minutes: {0}.',
'Zkontrolovat zápisy':'Check the written files','Otočené fotky':'Rotated photos','bez popisu':'no description'});
(()=>{
const NAMES={turn:'otáčení fotek',fix:'zápis do souborů',index:'hledání podle obsahu'},INDEX=[['look','Co je na fotce'],['text','Text na fotce'],['speech','Řeč ve videích']];
const clock=s=>new Date(s*1000).toLocaleTimeString(LOC,{hour:'numeric',minute:'2-digit'});
const day=s=>new Date(s*1000).toLocaleString(LOC,{day:'numeric',month:'numeric',hour:'numeric',minute:'2-digit'});
const hm=x=>{const d=new Date();d.setHours(...x.split(':').map(Number),0,0);return clock(d/1000);};
const lasted=s=>s<5400?tf('{0} min',num(Math.max(1,Math.round(s/60)))):tf('{0} h',num(Math.round(s/3600)));
const sum=o=>Object.values(o||{}).reduce((a,b)=>a+b,0);
const act=body=>api('/api/night',body);
const BLOCK={phone:'Do Monumentu se nahrávají fotky odjinud, počkám, až to skončí.',other:'Studio teď s Monumentem dělá něco jiného, počkám, až to skončí.'};

/* Proc uloha ceka kvuli nocnimu rezimu; null, kdyz ji rezim nebrzdi a stranka si vystaci sama. */
window.nightBox=(kind,N)=>{
  if(!N)return null;
  let text='',btn=null;
  const go=(label,body)=>button(t(label),e=>{e.target.disabled=true;act(body).then(()=>setTimeout(render,300),x=>{fail(x);render();});},'acc');
  if(N.halted!=null){text=t('Zastaveno kvůli opakovaným chybám, samo to nepoběží.')+' '+(N.halted?tf('Důvod: {0}',t(N.halted)):'');btn=go('Zkusit znovu',{do:'again',kind});}
  else if(N.ended){text=t('Monument tuhle noc několikrát přestal odpovídat, do další noci ho nechám v klidu.');btn=go('Spustit hned',{do:'now'});}
  else if(!N.active){text=tf('Počká to na noc, od {0}.',hm(N.from));btn=go('Spustit hned',{do:'now'});}
  else if(N.stage&&!N.mine)text=tf('Nejdřív je na řadě: {0}.',t(NAMES[N.stage]));
  else if(BLOCK[N.block])text=t(BLOCK[N.block]);
  else return null;
  const c=document.createElement('div');c.className='card';
  const p=document.createElement('p');p.style.margin='0';p.textContent=text;c.append(p);
  if(btn){const r=document.createElement('div');r.className='row';r.style.marginTop='10px';r.append(btn);c.append(r);}
  return c;
};

/* ---- ranni souhrn ---- */
function brief(L){
  const r=L.results,bad=r.turn.failed+r.fix.failed+r.index.failed;
  const parts=[r.turn.done&&tf('otočeno {0}',num(r.turn.done)),r.fix.done&&tf('ke kontrole {0} se zápisem do souboru',num(r.fix.done)),sum(r.index.done)&&tf('do hledání přidáno {0}',num(sum(r.index.done))),r.check?.done&&tf('zkontrolováno souborů v zálohách: {0}',num(r.check.done))].filter(Boolean);
  if(!parts.length)parts.push(t('nic se neudělalo'));
  if(bad)parts.push(tf('nepovedlo se {0}',num(bad)));
  return parts.join(', ');
}
function details(L){
  const r=L.results,line=x=>x.filter(Boolean).join(' · ');
  const why=x=>(x.why||[]).length?`<ul style="margin:4px 0 0;padding-left:20px" class="muted">${x.why.map(([e,n])=>`<li>${esc(t(e||'bez popisu'))}${n>1?` (${num(n)})`:''}</li>`).join('')}</ul>`:'';
  const halted=k=>L.halted[k]!=null?`<p style="margin:4px 0 0;color:#ffe2a0">${esc(t('Zastaveno kvůli opakovaným chybám, samo to nepoběží.')+' '+(L.halted[k]?tf('Důvod: {0}',t(L.halted[k])):''))}</p>`:'';
  const part=(name,body)=>`<h3 style="margin:14px 0 4px;font-size:14px">${t(name)}</h3>${body}`;
  const left=n=>n?tf('zbývá {0}',num(n)):t('nic nezbývá');
  const used=x=>x.done||x.failed||x.left||x.edited;
  let h=`<h2>${t('Souhrn noci')}</h2><p class="muted" style="margin-top:0">${day(L.start)} – ${day(L.end)}</p>`;
  if(used(r.turn))h+=part('Otáčení fotek',esc(line([tf('otočeno {0}',num(r.turn.done)),r.turn.failed&&tf('nepovedlo se {0}',num(r.turn.failed)),left(r.turn.left)]))+why(r.turn)+halted('turn'));
  if(used(r.fix))h+=part('Zápis do souborů',esc(line([tf('připraveno ke kontrole {0}',num(r.fix.done)),r.fix.edited&&tf('upravené v mobilu, čekají na tebe: {0}',num(r.fix.edited)),r.fix.failed&&tf('nepovedlo se {0}',num(r.fix.failed)),left(r.fix.left)]))+why(r.fix)+halted('fix'));
  const ix=INDEX.filter(([k])=>r.index.done[k]||r.index.left[k]);
  if(ix.length)h+=part('Hledání podle obsahu',ix.map(([k,name])=>esc(t(name)+': '+line([tf('přidáno {0}',num(r.index.done[k])),left(r.index.left[k])]))).join('<br>')+(r.index.failed?`<br>${tf('nešlo přečíst: {0}',num(r.index.failed))}`:'')+halted('index'));
  if(r.check?.done||r.check?.left)h+=part('Kontrola záloh',esc(line([tf('zkontrolováno souborů v zálohách: {0}',num(r.check.done)),left(r.check.left)])));
  const slow=L.gaps.map(([a,b,k])=>tf(k==='sleep'?'Od {0} do {1} počítač spal.':'Od {0} do {1} Studio neběželo.',clock(a),clock(b)));
  if(L.gaps.some(g=>g[2]==='sleep'))slow.push(t('Spící počítač Studio neprobudí. Pomůže začít dřív, dokud u něj ještě jsi.'));
  for(const [k,text] of [['phone','Kvůli nahrávání do Monumentu odjinud: {0}.'],['other','Kvůli jiné práci Studia: {0}.'],['device','Než byl Monument 10 minut bez potíží: {0}.']])if(L.waits[k]>=60)slow.push(tf(text,lasted(L.waits[k])));
  if(L.ended)slow.push(t('Monument tuhle noc několikrát přestal odpovídat, do další noci ho nechám v klidu.'));
  if(slow.length)h+=part('Co práci zdrželo',slow.map(esc).join('<br>'));
  openDlg(h+`<div class="btns"><button data-close>${t('Zavřít')}</button>${r.turn.failed?`<button data-to="turns">${t('Otočené fotky')}</button>`:''}${r.fix.done||r.fix.edited||r.fix.failed?`<button class="acc" data-to="filefix">${t('Zkontrolovat zápisy')}</button>`:''}</div>`);
  dlg.querySelectorAll('[data-to]').forEach(b=>b.onclick=()=>{dlg.close();location.hash=b.dataset.to;});
}
let shown=false;
window.nightSeen=async fresh=>{
  const n=$('#nightNote');
  if(!fresh){n.hidden=true;shown=false;return;}
  if(shown)return;shown=true;
  let N;try{N=await api('/api/night');}catch(e){shown=false;return;}
  if(!N.last){shown=false;return;}
  const gone=()=>{n.hidden=true;act({do:'seen'}).catch(quiet);};
  n.textContent=t('Noční úlohy')+': '+brief(N.last)+'. ';
  n.append(button(t('Podrobnosti'),()=>{gone();details(N.last);}),' ',button(t('Zavřít'),gone,'ghost'));n.hidden=false;
};

/* ---- nastaveni ---- */
const plain=settingsPage;let timer;
settingsPage=()=>{plain();const c=document.createElement('div');c.className='card';c.id='ntCard';$('#page').append(c);card();};
async function card(){
  clearTimeout(timer);let N;try{N=await api('/api/night');}catch(e){return;}
  const c=$('#ntCard');if(!c||ROUTE.v!=='settings')return;
  c.innerHTML=`<h2>${t('Noční režim')}</h2><p class="muted" style="margin:0 0 12px">${t('Otáčení fotek, zápis oprav do souborů a zpracování pro Hledání podle obsahu poběží jen v noci a po sobě, přes den nechají Monument v klidu. Spustí se jen to, co je zadané nebo zapnuté.')}</p>
<label class="row"><input type="checkbox" id="ntOn" ${N.on?'checked':''}>${t('Zapnout noční režim')}</label>
<div id="ntMore"><div class="row" style="margin-top:12px"><label class="row">${t('Od')}<input type="time" id="ntFrom" value="${N.from}" required></label><label class="row">${t('Do')}<input type="time" id="ntTo" value="${N.to}" required></label></div>
${N.windows?`<label class="row" style="margin-top:12px"><input type="checkbox" id="ntAwake" ${N.awake?'checked':''}>${t('Během práce nenechat počítač usnout')}</label><p class="muted" style="margin:4px 0 0">${t('Platí jen v nastaveném čase a jen dokud je co dělat. Spící počítač to neprobudí a nastavení napájení ve Windows se nemění.')}</p>`:''}
<p class="muted" style="margin:8px 0 0">${t('Studio musí běžet, okno prohlížeče zavřít můžeš.')}</p></div><div id="ntState" style="margin-top:12px"></div>`;
  const save=async()=>{
    const from=$('#ntFrom').value,to=$('#ntTo').value;if(!from||!to)return;
    try{N=await act({do:'set',on:$('#ntOn').checked,from,to,awake:$('#ntAwake')?$('#ntAwake').checked:N.awake});state(N);setTimeout(tick,700);}catch(e){fail(e);card();}
  };
  for(const id of ['#ntOn','#ntFrom','#ntTo','#ntAwake'])if($(id))$(id).onchange=save;
  state(N);timer=setTimeout(tick,5000);
}
async function tick(){
  clearTimeout(timer);if(!$('#ntState')||ROUTE.v!=='settings')return;
  try{state(await api('/api/night'));}catch(e){}
  timer=setTimeout(tick,5000);
}
function state(N){
  const box=$('#ntState');if(!box)return;box.innerHTML='';$('#ntMore').hidden=!N.on;
  const p=(text,warn)=>{const e=document.createElement('p');e.style.margin='0 0 8px';if(warn)e.style.color='#ffe2a0';e.textContent=text;box.append(e);};
  const run=body=>()=>act(body).then(r=>{state(r);setTimeout(tick,700);},fail),row=document.createElement('div');row.className='row';
  const wait=[N.left.turn&&tf('otáčení fotek ({0})',num(N.left.turn)),N.left.fix&&tf('zápis do souborů ({0})',num(N.left.fix)),N.left.index&&t('hledání podle obsahu'),N.left.check&&t('kontrola záloh')].filter(Boolean);
  if(!N.on)p(t('Úlohy teď běží hned, jak je zadáš.'));
  else{
    if(N.stage){
      p(tf('Pracuje se: {0}.',t(NAMES[N.stage])));
      if(BLOCK[N.block])p(t(BLOCK[N.block]));else if(N.settling)p(t('Začnu, až bude Monument 10 minut bez potíží odpovídat.'));
    }else if(N.inside&&N.left.check)p(tf('Pracuje se: {0}.',t('kontrola záloh')));
    else if(N.inside&&!N.ended)p(t('Všechno je hotové.'));
    else p(wait.length?tf('Další noc: od {0}. Čeká na ni: {1}.',hm(N.from),wait.join(', ')):t('V noci není co dělat.'));
    if(N.ended)p(t('Monument tuhle noc několikrát přestal odpovídat, do další noci ho nechám v klidu.'),true);
    for(const k in N.halted){
      p(cap(t(NAMES[k]))+': '+t('Zastaveno kvůli opakovaným chybám, samo to nepoběží.')+' '+(N.halted[k]?tf('Důvod: {0}',t(N.halted[k])):''),true);
      const b=button(t('Zkusit znovu'),run({do:'again',kind:k}));b.style.marginBottom='8px';box.append(b);
    }
    if(N.manual)row.append(button(t('Nechat na noc'),run({do:'stop'})));
    else if(wait.length&&(!N.inside||N.ended))row.append(button(t('Spustit hned'),run({do:'now'})));
  }
  if(N.last)row.append(button(t('Souhrn poslední noci'),()=>details(N.last)));
  box.append(row);
}
if(ROUTE.v==='settings')render();
})();
"""
