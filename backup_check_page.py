# -*- coding: utf-8 -*-
"""Zalozka Kontrola zaloh (backup_check.py). Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Kontrola záloh':'Backup check','Další kopie fotek':'Other copies of the photos','Přidat kopii':'Add a copy',
'Vyber složku nebo disk, kde máš fotky ještě jednou. Studio porovná, co z Monumentu v ní chybí a co je v ní poškozené. Jen čte, nic nemaže, nekopíruje ani neopravuje a Monument při tom nechá v klidu.':'Pick a folder or a disk where you keep the photos once more. Studio compares what is missing there from the Monument and what is damaged. It only reads: nothing is deleted, copied or repaired, and the Monument is left alone.',
'Porovnávají se jen tvoje fotky a videa, ne fotky druhého uživatele.':'Only your photos and videos are compared, not those of the other user.',
'Číst hned':'Read now','Přečíst všechno znovu':'Read everything again','Pokračovat v kontrole':'Continue the check',
'Znovu se přečtou i soubory, které už Studio jednou četlo. Pozná se tak, jestli se některý od minula nepoškodil. U velkého disku to trvá hodiny.':'Files Studio has already read are read once more. That shows whether any of them has been damaged since. With a large disk it takes hours.',
'Přečíst znovu':'Read again','Odebrat kopii ze seznamu?':'Remove the copy from the list?','Zapomene se jen výsledek kontroly. Soubory v kopii zůstanou, jak jsou.':'Only the result of the check is forgotten. The files in the copy stay as they are.',
'Procházím složky':'Going through the folders','Čtu soubory v kopii':'Reading the files in the copy','Dívám se na soubory, které se liší':'Looking at the files that differ',
'Kontrola teď čeká':'The check is waiting','Seznam souborů je hotový. Číst je začnu v noci od {0}.':'The list of files is ready. I will start reading them at night, from {0}.','Složka teď není dostupná. Jakmile bude, budu pokračovat.':'The folder is not available now. I will go on as soon as it is.',
'Čeká na předchozí kontrolu nebo na katalog z Monumentu.':'Waiting for the previous check or for the catalog from the Monument.',
'Ještě nezkontrolováno.':'Not checked yet.','Naposledy zkontrolováno {0}.':'Last checked {0}.','Kontrola není dokončená.':'The check is not finished.',
'Všechny tvoje fotky a videa z Monumentu jsou i tady ({0}).':'All your photos and videos from the Monument are here too ({0}).',
'Zatím ověřeno {0} z {1}, v kopii určitě chybí {2}.':'Verified so far: {0} of {1}. Certainly missing in the copy: {2}.','Z {0} fotek a videí v kopii chybí {1}.':'Of {0} photos and videos, {1} are missing in the copy.','Nejspíš poškozené: {0}.':'Probably damaged: {0}.','Nejde přečíst: {0}.':'Cannot be read: {0}.',
'Některé složky nešly otevřít, chybějící soubory můžou být v nich: {0}':'Some folders could not be opened, the missing files may be in them: {0}',
'Výsledek':'Result','Nejspíš poškozené':'Probably damaged','Nejde přečíst':'Cannot be read','Chybí v kopii':'Missing in the copy','Jiná verze':'Another version','Sedí název a velikost':'Name and size match','Ještě nepřečteno':'Not read yet','Stejné':'Same',
'Na souboru v kopii je vidět, že není v pořádku.':'The file in the copy is visibly not all right.',
'Soubor v kopii je, ale disk ho nevydal. Při další kontrole se zkusí znovu.':'The file is in the copy but the disk did not hand it over. The next check tries again.',
'Tyhle fotky a videa v kopii nejsou.':'These photos and videos are not in the copy.',
'V kopii je stejný snímek, ale jiný soubor. Obvykle jde o originál z doby, než se změnilo datum, otočení nebo velikost videa. Není to poškození.':'The copy has the same shot but a different file. Usually it is the original from before the date, the rotation or the size of the video changed. That is not damage.',
'U {0} je soubor stejně velký, ale obsah se liší. Může jít o přepsané údaje i o poškození, podle souboru se to poznat nedá.':'For {0} the file has the same size but different content. It may be rewritten details or damage, the file itself does not tell.',
'U většiny videí Monument neukládá otisk obsahu, jen název a velikost. Ty sedí a soubor šel přečíst, víc se bez stahování z Monumentu ověřit nedá.':'For most videos the Monument stores no fingerprint of the content, only the name and size. Those match and the file could be read; more cannot be verified without downloading from the Monument.',
'Soubor odpovídající velikosti nebo názvu v kopii je, obsah se teprve přečte.':'The copy has a file of that size or name, its content has yet to be read.',
'Obsah v kopii je do posledního bajtu stejný jako v Monumentu.':'The content of the copy is the same as on the Monument, to the last byte.',
'přidáno až po kontrole':'added after the check','v kopii je stejný název, ale jiný snímek nebo neznámé datum':'the copy has the same name, but another shot or an unknown date','originál před úpravou ve Studiu':'the original from before a change in Studio','v kopii je menší soubor':'the file in the copy is smaller','v kopii je větší soubor':'the file in the copy is larger','stejná velikost, jiný obsah':'same size, different content',
'prázdný soubor':'empty file','začátek souboru jsou samé nuly':'the file starts with nothing but zeros','soubor je useknutý nebo mu chybí část':'the file is cut off or a part of it is missing','obsah se od minulé kontroly změnil, datum souboru ne':'the content has changed since the last check, the date of the file has not','jen v cloudu, obsah se nečetl':'only in the cloud, content not read','v kopii má jiný název':'has another name in the copy',
'Bez data':'No date','Zobrazit další':'Show more','v kopii {0}':'in the copy {0}',
'Tahle kopie už v seznamu není':'This copy is no longer on the list','Tahle složka už v seznamu je':'This folder is already on the list','Tahle složka je přímo na Monumentu, není to další kopie':'This folder is on the Monument itself, it is not another copy',
'Ve složce teď nejsou žádné fotky, i když minule byly. Je připojený správný disk? Minulý výsledek zůstal.':'There are no photos in the folder now, although there were last time. Is the right disk connected? The last result is kept.',
'Kontrola se nepovedla, podrobnosti jsou v záznamu chyb':'The check failed, details are in the error log','Výsledek kontroly se nepodařilo uložit':'The result of the check could not be saved'});
(()=>{
const TABS={damaged:'Nejspíš poškozené',unread:'Nejde přečíst',missing:'Chybí v kopii',version:'Jiná verze',named:'Sedí název a velikost',pending:'Ještě nepřečteno',same:'Stejné'};
const HELP={damaged:'Na souboru v kopii je vidět, že není v pořádku.',unread:'Soubor v kopii je, ale disk ho nevydal. Při další kontrole se zkusí znovu.',missing:'Tyhle fotky a videa v kopii nejsou.',
  version:'V kopii je stejný snímek, ale jiný soubor. Obvykle jde o originál z doby, než se změnilo datum, otočení nebo velikost videa. Není to poškození.',
  named:'U většiny videí Monument neukládá otisk obsahu, jen název a velikost. Ty sedí a soubor šel přečíst, víc se bez stahování z Monumentu ověřit nedá.',
  pending:'Soubor odpovídající velikosti nebo názvu v kopii je, obsah se teprve přečte.',same:'Obsah v kopii je do posledního bajtu stejný jako v Monumentu.'};
const WHY={new:'přidáno až po kontrole',other:'v kopii je stejný název, ale jiný snímek nebo neznámé datum',before:'originál před úpravou ve Studiu',smaller:'v kopii je menší soubor',larger:'v kopii je větší soubor',same_size:'stejná velikost, jiný obsah',
  empty:'prázdný soubor',zeros:'začátek souboru jsou samé nuly',cut:'soubor je useknutý nebo mu chybí část',changed:'obsah se od minulé kontroly změnil, datum souboru ne',cloud:'jen v cloudu, obsah se nečetl',renamed:'v kopii má jiný název'};
const PHASE={scan:'Procházím složky',read:'Čtu soubory v kopii',look:'Dívám se na soubory, které se liší'},PAGE=100;
let K=null,timer,open=null,tab=null,shown='',rate=null;
const here=()=>ROUTE.v==='copycheck',sum=o=>Object.values(o).reduce((a,b)=>a+b,0);
const clock=x=>{const d=new Date();d.setHours(...x.split(':').map(Number),0,0);return d.toLocaleTimeString(LOC,{hour:'numeric',minute:'2-digit'});};
async function act(body){try{K=await api('/api/backup_check',body);draw();poll();return true;}catch(e){fail(e);return false;}}
window.copyCheckPage=async()=>{
  $('#page').innerHTML='<div id="ccTop"></div><div id="ccList"></div>';shown='';
  try{K=await api('/api/backup_check');}catch(e){return fail(e);}
  if(here()){draw();poll();}
};
function poll(){
  clearTimeout(timer);setCount('copycheck',K?K.copies.reduce((n,c)=>n+(c.n.damaged||0)+(c.n.unread||0),0):0);
  if(!K||!K.copies.some(c=>c.want)&&K.ready)return;
  timer=setTimeout(async()=>{try{K=await api('/api/backup_check');}catch(e){if(here())fail(e);return;}if(here())draw();poll();},here()?2000:30000);
}
function left(c){       // odhad jen z toho, co se cte od otevreni stranky; preskocene soubory by ho zkreslily
  const j=c.job,now=Date.now()/1000;
  if(!rate||rate.id!==c.id||j.bytes<rate.bytes)rate={id:c.id,at:now,bytes:j.bytes};
  const sec=now-rate.at,done=j.bytes-rate.bytes;if(sec<20||!done)return '';
  const min=Math.ceil((j.all_bytes-j.bytes)/(done/sec)/60);
  return ' · '+(min<90?tf('zbývá asi {0} min',num(min)):tf('zbývá asi {0} h',num(Math.round(min/60))));
}
EN['zbývá asi {0} h']='about {0} h left';
function work(c){
  if(!c.want)return c.error?`<p class="note err" style="margin:10px 0 0">${esc(t(c.error))}</p>`:'';
  const j=c.job,night=c.waiting==='night',off=c.waiting==='offline';
  const head=night||off||!c.phase?'Kontrola teď čeká':PHASE[c.phase];
  const text=night?tf('Seznam souborů je hotový. Číst je začnu v noci od {0}.',K.night?clock(K.night):''):off?t('Složka teď není dostupná. Jakmile bude, budu pokračovat.'):!c.phase?t('Čeká na předchozí kontrolu nebo na katalog z Monumentu.')
    :c.phase==='scan'?unit(j.done,'files'):tf('{0} z {1}',num(j.done),num(j.total))+(c.phase==='read'?' · '+tf('{0} z {1}',bytes(j.bytes),bytes(j.all_bytes))+left(c):'');
  const part=c.phase==='read'&&j.all_bytes?j.bytes/j.all_bytes:c.phase==='look'&&j.total?j.done/j.total:0;
  return `<div style="margin-top:10px"><b>${t(head)}</b><div class="bar"><i style="width:${100*part}%"></i></div><div class="muted">${esc(text)}</div></div>`;
}
function verdict(c){
  const all=sum(c.n);if(!c.scanned||!all)return t('Ještě nezkontrolováno.');
  const n=c.n,have=(n.same||0)+(n.named||0)+(n.version||0),l=[];
  if(n.pending)l.push(tf('Zatím ověřeno {0} z {1}, v kopii určitě chybí {2}.',num(have),num(all),num(n.missing||0)));
  else l.push(have===all?tf('Všechny tvoje fotky a videa z Monumentu jsou i tady ({0}).',num(all)):tf('Z {0} fotek a videí v kopii chybí {1}.',num(all),num(n.missing||0)));
  if(n.damaged)l.push(tf('Nejspíš poškozené: {0}.',num(n.damaged)));
  if(n.unread)l.push(tf('Nejde přečíst: {0}.',num(n.unread)));
  if(!c.want)l.push(c.finished>=c.scanned?tf('Naposledy zkontrolováno {0}.',new Date(c.finished*1000).toLocaleString(LOC,{dateStyle:'medium',timeStyle:'short'})):t('Kontrola není dokončená.'));
  return l.join(' ');
}
function draw(){
  const box=$('#ccTop');if(!here()||!box)return;
  let h=`<div class="card"><h2>${t('Další kopie fotek')}</h2><p class="muted" style="margin:0 0 12px">${t('Vyber složku nebo disk, kde máš fotky ještě jednou. Studio porovná, co z Monumentu v ní chybí a co je v ní poškozené. Jen čte, nic nemaže, nekopíruje ani neopravuje a Monument při tom nechá v klidu.')}</p><p class="muted" style="margin:0 0 12px">${t('Porovnávají se jen tvoje fotky a videa, ne fotky druhého uživatele.')}</p><button id="ccAdd" class="${K.copies.length?'':'acc'}">${t('Přidat kopii')}</button></div>`;
  for(const c of K.copies){
    const b=(what,label,cls)=>`<button data-do="${what}" data-id="${c.id}" class="${cls||''}">${t(label)}</button>`,part=c.scanned&&c.finished<c.scanned;
    h+=`<div class="card"><div class="row"><b style="overflow-wrap:anywhere;flex:1">${esc(c.path)}</b>${b('remove','Odebrat','ghost')}</div><p style="margin:8px 0 0">${esc(verdict(c))}</p>${work(c)}
${c.blind.length?`<p style="margin:10px 0 0;color:#ffe2a0;overflow-wrap:anywhere">${esc(tf('Některé složky nešly otevřít, chybějící soubory můžou být v nich: {0}',c.blind.slice(0,5).join(', ')+(c.blind.length>5?'…':'')))}</p>`:''}
<div class="row" style="margin-top:12px">${c.want?(c.waiting==='night'?b('now','Číst hned','acc'):'')+b('stop','Zastavit'):b('start',part?'Pokračovat v kontrole':'Zkontrolovat','acc')+(c.finished?b('again','Přečíst všechno znovu'):'')}</div></div>`;
  }
  box.innerHTML=h;
  $('#ccAdd').onclick=()=>pickFolder('',path=>{dlg.close();if(path)act({do:'add',path});});
  box.querySelectorAll('[data-do]').forEach(x=>x.onclick=()=>{
    const body={do:x.dataset.do,id:+x.dataset.id},go=()=>{x.disabled=true;rate=null;act(body).then(ok=>{if(!ok)x.disabled=false;});};
    if(body.do==='again')ask('Přečíst všechno znovu','Znovu se přečtou i soubory, které už Studio jednou četlo. Pozná se tak, jestli se některý od minula nepoškodil. U velkého disku to trvá hodiny.','Přečíst znovu',go);
    else if(body.do==='remove')ask('Odebrat kopii ze seznamu?','Zapomene se jen výsledek kontroly. Soubory v kopii zůstanou, jak jsou.','Odebrat',go);
    else go();
  });
  results();
}
/* ---- vysledek: kopie > stav > mesic ---- */
function results(){
  const box=$('#ccList'),with_=K.copies.filter(c=>sum(c.n)&&c.scanned);
  if(!with_.length){box.innerHTML='';shown='';return;}
  const c=with_.find(c=>c.id===open)||with_[0];open=c.id;
  const tabs=Object.keys(TABS).filter(k=>c.n[k]);if(!tabs.includes(tab))tab=tabs[0];
  const key=JSON.stringify([LANG,with_.map(c=>c.id),open,tab,c.n,c.why]);if(key===shown)return;      // pri cteni by se rozbalene mesice zaviraly
  const keep=shown&&JSON.parse(shown),same=keep&&keep[0]===LANG&&keep[2]===open&&keep[3]===tab;
  const wide=same?[...box.querySelectorAll('details[open]')].map(d=>d.dataset.m):[];
  shown=key;
  box.innerHTML=`<div class="card"><h2>${t('Výsledek')}</h2>${with_.length>1?`<div class="opts" style="margin-bottom:10px">${with_.map(x=>`<button data-copy="${x.id}" class="${x===c?'on':''}">${esc(x.path)}</button>`).join('')}</div>`:''}
<div class="opts">${tabs.map(k=>`<button data-tab="${k}" class="${k===tab?'on':''}">${t(TABS[k])}<span>${num(c.n[k])}</span></button>`).join('')}</div><p class="muted">${t(HELP[tab])}</p>${tab==='version'&&c.why.same_size?`<p style="color:#ffe2a0">${esc(tf('U {0} je soubor stejně velký, ale obsah se liší. Může jít o přepsané údaje i o poškození, podle souboru se to poznat nedá.',items(c.why.same_size)))}</p>`:''}<div id="ccMonths"></div></div>`;
  box.querySelectorAll('[data-copy]').forEach(b=>b.onclick=()=>{open=+b.dataset.copy;results();});
  box.querySelectorAll('[data-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.tab;results();});
  months(c.id,tab,key,wide);
}
const list=(id,state,more)=>api(`/api/backup_check_list?id=${id}&state=${state}${more||''}`);
async function months(id,state,key,wide){
  let d;try{d=await list(id,state);}catch(e){return fail(e);}
  const box=$('#ccMonths');if(!box||shown!==key)return;box.innerHTML='';
  for(const [m,n] of d.months){
    const e=document.createElement('details');e.dataset.m=m;
    e.innerHTML=`<summary style="cursor:pointer;padding:4px 0">${esc(m==='none'?t('Bez data'):cap(MON.format(new Date(m+'-01T00:00:00Z'))))} <span class="muted">${num(n)}</span></summary><div></div>`;
    e.ontoggle=()=>{if(e.open&&!e.dataset.full){e.dataset.full=1;month(e.lastElementChild,id,state,m);}};
    e.open=wide.includes(m)||d.months.length===1&&n<=PAGE;box.append(e);
  }
}
async function month(box,id,state,m){
  let d;try{d=await list(id,state,'&month='+m);}catch(e){return fail(e);}
  const more=from=>{
    const part=d.items.slice(from,from+PAGE),old=box.querySelector('[data-more]');if(old)old.remove();
    box.insertAdjacentHTML('beforeend',part.map(x=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(x.id)}"><div><b>${esc(x.name||'')}</b><div class="muted">${[esc(bytes(x.size||0))+(x.copy!=null&&x.copy!==x.size?', '+esc(tf('v kopii {0}',bytes(x.copy))):''),x.why&&esc(t(WHY[x.why]))].filter(Boolean).join(' · ')}</div>${x.path?`<div class="muted">${esc(x.path)}</div>`:''}</div></div>`).join(''));
    if(d.items.length>from+PAGE){const b=button(t('Zobrazit další')+` (${num(d.items.length-from-PAGE)})`,()=>more(from+PAGE));b.dataset.more=1;box.append(b);}
  };
  box.innerHTML='';more(0);
}
api('/api/backup_check').then(r=>{if(!K){K=r;poll();}},()=>{});
if(here())render();
})();
"""
