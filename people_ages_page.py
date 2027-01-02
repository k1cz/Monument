# -*- coding: utf-8 -*-
"""Narozeniny a vek, vsechny obliceje cloveka (#faces/<osoba>) a kontrola obliceju (#facecheck). Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'před narozením':'before birth','v den narození':'on the day of birth','{0} a {1}':'{0} and {1}','teď {0}':'now {0}',
'Narozeniny':'Birthday','Jak rostl(a)':'Growing up','Kdy se narodil(a) {0}?':'When was {0} born?','U fotek pak uvidíš věk a kontrola obličejů pozná, co k němu nesedí.':'Photos will then show the age, and the face check will notice what does not fit it.','Datum narození':'Date of birth',
'Datum zůstává jen v tomhle počítači a ve spárovaných telefonech, do Monumentu se nezapisuje.':'The date stays on this computer and on paired phones only, it is not written to the Monument.','Smazat datum':'Remove the date','Narozeniny jsou uložené':'The birthday is saved',
'Obličeje':'Faces','Obličeje: {0}':'Faces: {0}','Kontrola obličejů':'Face check','obličejů: {0}':'faces: {0}',
'Všechny obličeje, které Monument u člověka sloučil. Jeden obličej může být i ve víc fotkách. Klikni na ty, které sem nepatří. Nejmíň podobné a podezřelé (červeně) jsou první.':'All faces the Monument merged into this person. One face can be in more photos. Click those that do not belong here. The least similar and the suspicious ones (red) come first.',
'Nejméně podobné první':'Least similar first','Od nejnovějších':'Newest first','Od nejstarších':'Oldest first','Nejvíc fotek první':'Most photos first','Řazení':'Order',
'Vybrané sem nepatří ({0})':'Selected do not belong here ({0})','Prohlédnout fotky':'Look at the photos','Zrušit výběr':'Clear selection','Zobrazit další ({0})':'Show more ({0})',
'Komu obličej patří?':'Whose face is it?','Komu patří vybrané obličeje ({0})?':'Whose are the selected faces ({0})?','Nikdo z nich, jen odebrat':'None of them, just remove','Zrušit':'Cancel','Fotky v knihovně zůstanou.':'The photos stay in the library.',
'Za {0} s: {1}':'In {0} s: {1}','odebrat od {0} ({1})':'remove from {0} ({1})','přesunout k {0} ({1})':'move to {0} ({1})','Vrátit':'Undo','Hned':'Now',
'Odebráno od {0}':'Removed from {0}','Přesunuto k {0}':'Moved to {0}','U {0} to uvidíš jen ve Studiu a v appce Domácí fotky, Monument tenhle obličej přesunout neuměl.':'You will see it with {0} only in Studio and in the Home Photos app, the Monument could not move this face.',
'Fotky: {0}':'Photos: {0}','Klikni na fotky, které k {0} nepatří.':'Click the photos that do not belong to {0}.',
'Studio projde potvrzené obličeje všech pojmenovaných lidí a ukáže ty, které k nim nejspíš nepatří: podobají se někomu jinému, nepodobají se nikomu známému nebo neodpovídají věku. Samo nic nemění.':'Studio goes through the confirmed faces of all named people and shows those that probably do not belong to them: they look like somebody else, like nobody known, or do not match the age. It changes nothing by itself.',
'Zkontrolovat':'Check','Zkontrolovat znovu':'Check again','Nejdřív se musí naučit {0} obličejů, asi {1} min. Běží to jen v počítači a Monument to nezatíží.':'First it has to learn {0} faces, about {1} min. It runs on the computer only and puts no load on the Monument.',
'Kontroluji obličeje…':'Checking the faces…','Učím se obličeje: {0} z {1}':'Learning the faces: {0} of {1}','Kontrola se zastavila na chybě. Podrobnosti jsou v záznamu Studia.':'The check stopped on an error. Details are in the Studio log.','Zkusit znovu':'Try again',
'Kontrola potřebuje lokální AI, zapneš ji v Nastavení.':'The check needs the local AI, turn it on in Settings.','Zapnout rozpoznávání (stáhne {0} MB)':'Turn on recognition (downloads {0} MB)','Stahuji model: {0} %':'Downloading the model: {0} %',
'Zkontrolováno {0} z {1} obličejů.':'Checked {0} of {1} faces.','Ostatní nemají v počítači náhled, proto je zkontrolovat nejde. Až přibydou, dej Zkontrolovat znovu.':'The others have no thumbnail on the computer, so they cannot be checked. Once they are added, use Check again.',
'Všichni lidé':'All people','Člověk':'Person','Důvod':'Reason','Všechny důvody':'All reasons','Před narozením':'Before birth','Podobá se jinému':'Looks like somebody else','Nepodobá se':'Does not look like them','Nesedí věk':'Age does not fit',
'Podezřelé obličeje tu nejsou.':'There are no suspicious faces.','Aby šlo hlídat i věk, doplň narozeniny:':'To watch the age too, add birthdays:','Narozeniny:':'Birthdays:','doplnit':'add',
'Označeno jako {0}':'Marked as {0}','Fotka je podle data z doby před narozením.':'By its date, the photo is from before the birth.','Víc se podobá: {0}.':'Looks more like {0}.','Trochu víc se podobá: {0}.':'Looks slightly more like {0}.','Ostatním fotkám se skoro nepodobá.':'It hardly looks like the other photos.','Ostatním fotkám se moc nepodobá.':'It does not look much like the other photos.',
'Vypadá spíš na {0}, možná je špatné datum.':'Looks more like {0}, the date may be wrong.','Týká se {0} z {1} fotek tohohle obličeje.':'Concerns {0} of {1} photos of this face.','Stejný obličej je na {0} fotkách.':'The same face is in {0} photos.','bez data':'no date',
'Kontrolovaný':'Checked','Je to {0}':'It is {0}','Není to {0}…':'It is not {0}…','Opravit datum':'Fix the date','Označeno jako správné':'Marked as right','Celá fotka':'Whole photo','Zavřít':'Close','Obličej':'Face',
'Tohle datum narození není platné':'This date of birth is not valid','Tenhle obličej už k člověku nepatří':'This face no longer belongs to the person','Monument změnu přijal, ale ještě ji nepotvrdil. Zkontroluj to za chvíli.':'The Monument accepted the change but has not confirmed it yet. Check it in a while.',
'Soubor births.json je poškozený, narozeniny teď nejde uložit':'The file births.json is damaged, birthdays cannot be saved now','Nejsou vybrané žádné obličeje':'No faces are selected','Nejdřív zavři fotku':'Close the photo first'
});
Object.assign(UNITS,{days:[['den','dny','dní'],['day','days']],months:[['měsíc','měsíce','měsíců'],['month','months']],years:[['rok','roky','let'],['year','years']],
  tmonths:[['měsíc','měsíce','měsíců'],['month','months']]});
document.head.insertAdjacentHTML('beforeend',`<style>
.age{color:var(--dim);font-size:11px;display:block}.age.bad,.agebad{color:var(--bad)}.gh .age{display:inline;font-size:inherit;margin-left:8px}
.fcs{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,430px),1fr));gap:12px;margin-top:14px}
.fc{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:12px;display:flex;flex-direction:column;gap:10px}
.fc .three{display:flex;gap:10px}.fc figure{margin:0;flex:1;min-width:0;max-width:150px;font-size:12px;color:var(--dim)}.fc figure.me{flex:1.35;max-width:190px;color:inherit}
.fc figure button{display:block;width:100%;aspect-ratio:1;padding:0;border:0;border-radius:10px;overflow:hidden}.fc figure.me button{box-shadow:0 0 0 2px var(--acc)}
.fc figcaption{margin-top:5px;overflow-wrap:anywhere;line-height:1.35}.fc p{margin:0}.fc .row{margin-top:auto}
.fcrow{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}.fcrow select{width:auto}
#page .faces.all{max-height:none;overflow:visible;grid-template-columns:repeat(auto-fill,minmax(104px,1fr))}
.faces .cellf{position:relative}.faces .cellf>button:first-child{width:100%;display:block}.faces .cellf.odd>button:first-child:not(.on){box-shadow:0 0 0 2px var(--bad)}
.faces .cellf .zoom{display:grid;place-items:center;position:absolute;right:4px;top:4px;width:26px;height:26px;aspect-ratio:auto;padding:0;border-radius:6px;background:#000b;opacity:1;line-height:1}
.fcbar{position:sticky;bottom:0;z-index:4;display:flex;flex-wrap:wrap;gap:8px;padding:10px 0;background:var(--bg,#0f1116)}
.whole{position:relative;display:table;margin:auto}.whole img{display:block;max-width:100%;max-height:70vh}.whole i{position:absolute;border:2px solid var(--acc);border-radius:6px;box-shadow:0 0 0 1px #000}
</style>`);
(()=>{
const WAIT=8,PART=60,CARDS=30;              // s: jak dlouho jde zmena vratit; kolik obliceju a karet se ukaze najednou
const day=s=>{const d=new Date(s*1000);return [d.getUTCFullYear(),d.getUTCMonth(),d.getUTCDate()];};
const DATE=new Intl.DateTimeFormat(LOC,{day:'numeric',month:'numeric',year:'numeric',timeZone:'UTC'}),date=s=>s==null?t('bez data'):DATE.format(new Date(s*1000));
/* ---- vek ---- */
function age(born,s){
  if(!born||s==null)return null;
  const from=Date.parse(born+'T00:00:00Z')/1000,a=day(from),b=day(s);
  if(s<from)return {text:t('před narozením'),bad:true};
  let m=(b[0]-a[0])*12+b[1]-a[1];if(b[2]<a[2]&&b[2]<new Date(Date.UTC(b[0],b[1]+1,0)).getUTCDate())m--;      // narozeni 31. maji v kratsim mesici narozeniny posledni den
  if(m<1){const d=Math.floor((s-from)/86400);return {text:d?unit(d,'days'):t('v den narození')};}
  if(m<12)return {text:unit(m,'months')};
  const y=Math.floor(m/12),r=m%12;
  return {text:y<2&&r?tf('{0} a {1}',unit(1,'years'),unit(r,'months')):unit(y,'years')};
}
window.bornDlg=bornDlg;window.ageAt=age;
const ageOf=(pid,s)=>{const p=CAT.people.find(p=>p.id===pid);return p?age(p.b,s):null;};
window.ageHtml=(pid,s)=>{const a=ageOf(pid,s);return a?`<span class="age${a.bad?' bad':''}">${esc(a.text)}</span>`:'';};
const now=()=>{const d=new Date();return Date.UTC(d.getFullYear(),d.getMonth(),d.getDate())/1000;};
window.agePerson=(act,p)=>{
  act.append(button('Obličeje',()=>{location.hash='faces/'+p.id;}));
  act.append(button(p.b?tf('teď {0}',age(p.b,now())?.text||''):'Narozeniny',()=>bornDlg(p)));
  if(p.b){act.lastChild.title=t('Narozeniny')+' '+date(Date.parse(p.b)/1000);act.append(button('Jak rostl(a)',()=>{location.hash='growing/'+p.id;}));}
};
function bornDlg(p){
  openDlg(`<form><h2>${esc(tf('Kdy se narodil(a) {0}?',p.name))}</h2><p>${t('U fotek pak uvidíš věk a kontrola obličejů pozná, co k němu nesedí.')}</p><input type="date" id="bDate" min="1850-01-01" max="${new Date().toLocaleDateString('sv')}" value="${p.b||''}" aria-label="${t('Datum narození')}" required>
    <p style="font-size:12px">${t('Datum zůstává jen v tomhle počítači a ve spárovaných telefonech, do Monumentu se nezapisuje.')}</p><div class="btns">${p.b?`<button type="button" class="ghost" id="bNo">${t('Smazat datum')}</button>`:''}<button type="button" data-close>${t('Zrušit')}</button><button class="acc">${t('Uložit')}</button></div></form>`);
  const save=async d=>{dlg.close();try{await api('/api/ages',{do:'born',person:p.id,date:d});await refresh();toast('Narozeniny jsou uložené');if(onCheck()){render();load();}}catch(e){fail(e);}};
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();if($('#bDate').value)save($('#bDate').value);};
  if($('#bNo'))$('#bNo').onclick=()=>save(null);
}
/* ---- spolecne ---- */
const name=id=>who(id)?.name||'?';
const small=f=>`<span class="crop" data-box="${f.box.join()}"><img alt="" loading="lazy" src="${img(f.cid)}"></span>`;
function whole(f){
  const [x,y,w,h]=f.box.map(v=>v/100);
  openDlg(`<div class="whole"><img alt="" src="${img(f.cid,'fs')}"><i style="left:${x}%;top:${y}%;width:${w}%;height:${h}%"></i></div><p style="text-align:center">${esc(date(f.s))}</p><div class="btns"><button data-close>${t('Zavřít')}</button></div>`);
  dlg.classList.add('wide');
}
/* Zmeny se posilaji po jedne a az po chvili, aby sly vratit: Monument sam odebrani vratit neumi. */
let pend=null,chain=Promise.resolve();const gone=new Set();
function later(what,bodies,done,keys){
  if(pend)pend.send();
  const el=document.createElement('div'),txt=document.createElement('span'),end=Date.now()+WAIT*1000;el.className='toast';keys.forEach(k=>gone.add(k));
  const stop=()=>{clearInterval(p.timer);el.remove();pend=null;};
  const p=pend={bodies,stop,send(){stop();chain=chain.then(()=>run(bodies,done,keys));}};
  const tick=()=>{txt.textContent=tf('Za {0} s: {1}',Math.max(0,Math.ceil((end-Date.now())/1000)),what)+' ';if(Date.now()>=end&&pend===p)p.send();};
  el.append(txt,button(t('Vrátit'),()=>{stop();keys.forEach(k=>gone.delete(k));draw();}),button(t('Hned'),()=>p.send()));$('#toasts').append(el);tick();p.timer=setInterval(tick,500);draw();
}
async function run(bodies,done,keys){
  for(let n=0;BUSY&&n<240;n++)await new Promise(ok=>setTimeout(ok,500));      // dobiha jina zmena
  BUSY=true;document.body.style.cursor='progress';
  try{
    let warn=null,marked=0;
    for(const b of bodies){const r=await api('/api/ages',b);warn=r.warning||warn;marked+=r.marked||0;}
    await refresh();
    toast(warn?t(warn):done+'.'+(marked?' '+tf('U {0} to uvidíš jen ve Studiu a v appce Domácí fotky, Monument tenhle obličej přesunout neuměl.',name(bodies[0].to)):''));
  }catch(e){fail(e);}
  finally{BUSY=false;document.body.style.cursor='';}
  if(onCheck())await load();else if(ROUTE.v==='faces')await loadFaces();
  keys.forEach(k=>gone.delete(k));draw();
}
addEventListener('pagehide',()=>{if(!pend)return;const b=pend.bodies;pend.stop();b.forEach(x=>fetch('/api/ages',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify(x)}));});
/* Komu obliceje patri; go(osoba nebo null) */
function whose(pid,n,first,go){
  const ps=CAT.people.filter(p=>p.id!==pid).sort((a,b)=>(b.id===first)-(a.id===first));
  openDlg(`<h2>${n>1?tf('Komu patří vybrané obličeje ({0})?',num(n)):t('Komu obličej patří?')}</h2><p>${t('Fotky v knihovně zůstanou.')}</p><div class="opts"></div><div class="btns"><button data-close>${t('Zrušit')}</button></div>`);
  const box=dlg.querySelector('.opts');
  ps.forEach(p=>{const b=button('',()=>{dlg.close();go(p.id);},p.id===first?'acc':'');b.textContent=p.name;box.append(b);});
  box.append(button(t('Nikdo z nich, jen odebrat'),()=>{dlg.close();go(null);}));
}
const send=(pid,to,bodies,n,keys)=>later(to?tf('přesunout k {0} ({1})',name(to),num(n)):tf('odebrat od {0} ({1})',name(pid),num(n)),bodies.map(b=>({do:'change',person:pid,to,...b})),
  to?tf('Přesunuto k {0}',name(to)):tf('Odebráno od {0}',name(pid)),keys);
/* Vsechny fotky jednoho obliceje; podezrele jsou predvybrane. */
async function photosDlg(pid,face,other){
  let ph;try{ph=(await api('/api/ages',{do:'photos',person:pid,face})).photos;}catch(e){return fail(e);}
  if(!ph.length)return toast('Tenhle obličej už k člověku nepatří');
  const on=new Set(ph.filter(p=>p.odd).map(p=>p.cid));ph.sort((a,b)=>b.odd-a.odd);
  openDlg(`<h2>${esc(tf('Obličeje: {0}',name(pid)))}</h2><p>${esc(tf('Klikni na fotky, které k {0} nepatří.',name(pid)))}</p><div class="faces pick big"></div><div class="btns"><button type="button" id="fMore"></button><button type="button" data-close>${t('Zrušit')}</button><button type="button" class="acc" id="pGo"></button></div>`);
  dlg.classList.add('wide');
  const go=$('#pGo'),foot=()=>{go.textContent=tf('Vybrané sem nepatří ({0})',num(on.size));go.disabled=!on.size;};foot();
  faceGrid(ph,(f,b)=>{on.has(f.cid)?on.delete(f.cid):on.add(f.cid);b.classList.toggle('on',on.has(f.cid));b.setAttribute('aria-pressed',on.has(f.cid));foot();},
    (f,b)=>{b.classList.toggle('on',on.has(f.cid));b.setAttribute('aria-pressed',on.has(f.cid));return small(f)+`<i class="yr">${esc(ageOf(pid,f.s)?.text||date(f.s))}</i>`;});
  go.onclick=()=>{const ids=[...on];whose(pid,ids.length,other,to=>send(pid,to,[{face,ids}],ids.length,ids.length===ph.length?[pid+':'+face]:[]));};
}
const page=()=>$('#page'),draw=()=>{const y=page().scrollTop;if(onCheck())drawCheck();else if(ROUTE.v==='faces')drawFaces();else return;page().scrollTop=y;};
const para=x=>{const p=document.createElement('p');p.className='muted';p.textContent=x;return p;};
const row=(...x)=>{const d=document.createElement('div');d.className='fcrow';d.append(...x.filter(Boolean));return d;};
const pick=(label,opts,v,run)=>{const s=document.createElement('select');s.setAttribute('aria-label',t(label));opts.forEach(([k,n])=>s.add(new Option(n,k,false,String(k)===String(v))));s.onchange=()=>run(s.value);return s;};

/* ---- vsechny obliceje cloveka ---- */
let FACES=null,fpid=null,fon=new Set(),fshow=PART,sort='odd';
const SORT={odd:['Nejméně podobné první',(a,b)=>b.odd-a.odd||(b.gap??-9)-(a.gap??-9)||(b.s||0)-(a.s||0)],new:['Od nejnovějších',(a,b)=>(b.s??-1e12)-(a.s??-1e12)],old:['Od nejstarších',(a,b)=>(a.s??1e12)-(b.s??1e12)],n:['Nejvíc fotek první',(a,b)=>b.n-a.n]};
const fkey=f=>fpid+':'+(f.f??'-'+f.cid);
async function loadFaces(){
  const pid=fpid;try{const d=await api('/api/ages',{do:'faces',person:pid});if(pid!==fpid)return;FACES=d.faces;const have=new Set(FACES.map(fkey));fon.forEach(k=>{if(!have.has(k))fon.delete(k);});}catch(e){FACES=FACES||[];fail(e);}
  if(ROUTE.v==='faces')draw();
}
window.facesPage=()=>{
  if(!CAT)return firstRun();
  const p=who(ROUTE.id);if(!p?.name){location.hash='people';return;}
  $('#title').textContent=tf('Obličeje: {0}',p.name);$('#actions').append(button(p.b?tf('teď {0}',age(p.b,now())?.text||''):'Narozeniny',()=>bornDlg(p)),button('Kontrola obličejů',()=>{PID=p.id;location.hash='facecheck';}));
  if(fpid!==p.id){fpid=p.id;FACES=null;fon=new Set();fshow=PART;page().textContent='';loadFaces();}
  else if(facesPage.rev!==REV)loadFaces();
  facesPage.rev=REV;if(FACES)draw();
};
function drawFaces(){
  const box=page(),all=FACES.filter(f=>!gone.has(fkey(f))).sort(SORT[sort][1]),g=document.createElement('div'),bar=document.createElement('div');
  $('#sub').textContent=tf('obličejů: {0}',num(all.length));g.className='faces pick all';bar.className='fcbar';
  const foot=()=>{bar.textContent='';bar.hidden=!fon.size;if(!fon.size)return;const sel=all.filter(f=>fon.has(fkey(f)));
    bar.append(button(tf('Vybrané sem nepatří ({0})',num(sel.length)),()=>whose(fpid,sel.length,null,to=>{
      const fs=sel.filter(f=>f.f).map(f=>f.f),ids=sel.filter(f=>!f.f).map(f=>f.cid),keys=sel.map(fkey);fon.clear();
      send(fpid,to,[...(fs.length?[{faces:fs}]:[]),...(ids.length?[{ids}]:[])],sel.length,keys);}),'acc'),button(t('Zrušit výběr'),()=>{fon.clear();draw();}));};
  for(const f of all.slice(0,fshow)){
    const c=document.createElement('div'),b=document.createElement('button'),z=document.createElement('button'),k=fkey(f);c.className='cellf'+(f.odd?' odd':'');b.type=z.type='button';
    const a=ageOf(fpid,f.s)?.text||date(f.s);b.setAttribute('aria-label',t('Obličej')+' '+a);b.innerHTML=small(f)+(f.n>1?`<em>${num(f.n)}×</em>`:'')+`<i class="yr">${esc(a)}</i>`;
    const set=()=>{b.classList.toggle('on',fon.has(k));b.setAttribute('aria-pressed',fon.has(k));};set();
    b.onclick=()=>{fon.has(k)?fon.delete(k):fon.add(k);set();foot();};
    z.className='zoom';z.textContent='⤢';z.title=t(f.f&&f.n>1?'Prohlédnout fotky':'Celá fotka');z.setAttribute('aria-label',z.title);z.onclick=()=>f.f&&f.n>1?photosDlg(fpid,f.f):whole(f);
    c.append(b,z);g.append(c);
  }
  box.textContent='';
  box.append(para(t('Všechny obličeje, které Monument u člověka sloučil. Jeden obličej může být i ve víc fotkách. Klikni na ty, které sem nepatří. Nejmíň podobné a podezřelé (červeně) jsou první.')),
    row(pick('Řazení',Object.entries(SORT).map(([k,v])=>[k,t(v[0])]),sort,v=>{sort=v;fshow=PART;draw();})),g);
  if(all.length>fshow)box.append(row(button(tf('Zobrazit další ({0})',num(all.length-fshow)),()=>{fshow+=4*PART;draw();})));
  box.append(bar);foot();placeCrops(g);
}

/* ---- kontrola ---- */
let D=null,PID='',KIND='',cards=CARDS,seq=0;
const onCheck=()=>ROUTE.v==='facecheck';
const KINDS={before:['Před narozením',x=>x.before],other:['Podobá se jinému',x=>!!x.other],odd:['Nepodobá se',x=>x.odd],age:['Nesedí věk',x=>x.looks!=null&&!x.before]};
async function load(extra){
  const my=++seq;
  try{
    for(let body={do:'state',...extra};my===seq;body={do:'state'}){
      const d=await api('/api/ages',body);if(my!==seq||!onCheck())return;
      const same=D&&JSON.stringify(D)===JSON.stringify(d);D=d;if(!same&&!dlg.open)draw();
      if(!d.busy&&!d.setup?.busy)return;
      await new Promise(ok=>setTimeout(ok,1500));
    }
  }catch(e){if(my===seq&&onCheck())fail(e);}
}
window.faceCheckPage=()=>{if(!CAT)return firstRun();$('#title').textContent=t('Kontrola obličejů');if(D)draw();else page().textContent='';load();};
const looks=y=>y<2?unit(Math.max(1,Math.round(y*12)),'months'):unit(Math.round(y),'years');
function head(box){
  const d=D,start=label=>button(t(label),()=>load({do:'start'}),'acc');
  box.append(para(t('Studio projde potvrzené obličeje všech pojmenovaných lidí a ukáže ty, které k nim nejspíš nepatří: podobají se někomu jinému, nepodobají se nikomu známému nebo neodpovídají věku. Samo nic nemění.')));
  const none=CAT.people.every(p=>!p.b),bs=CAT.people.map(p=>{const b=button('',()=>bornDlg(p));b.textContent=p.name+': '+(p.b?date(Date.parse(p.b)/1000):t('doplnit'));return b;});
  box.append(row(Object.assign(document.createElement('span'),{textContent:t(none?'Aby šlo hlídat i věk, doplň narozeniny:':'Narozeniny:')}),...bs));
  if(!d.ready){
    if(d.setup?.busy)box.append(para(tf('Stahuji model: {0} %',Math.floor(100*d.setup.done/d.setup.size))));
    else if(d.setup?.can)box.append(row(button(tf('Zapnout rozpoznávání (stáhne {0} MB)',num(Math.round(d.setup.size/1e6))),()=>load({do:'setup'}),'acc')));
    else box.append(para(t('Kontrola potřebuje lokální AI, zapneš ji v Nastavení.')));
    return;
  }
  if(d.busy)box.append(para(d.of?tf('Učím se obličeje: {0} z {1}',num(d.done),num(d.of)):t('Kontroluji obličeje…')));
  else if(d.why==='learn')box.append(para(tf('Nejdřív se musí naučit {0} obličejů, asi {1} min. Běží to jen v počítači a Monument to nezatíží.',num(d.of),num(Math.max(1,Math.round(d.of*.18/60))))),row(start('Zkontrolovat')));
  else if(d.why==='down')box.append(para(t('Kontrola se zastavila na chybě. Podrobnosti jsou v záznamu Studia.')),row(start('Zkusit znovu')));
  const of=Object.entries(d.people).filter(([p])=>!PID||p==PID).reduce((a,[,[x,y]])=>[a[0]+x,a[1]+y],[0,0]);
  if(d.at){
    const p=para(tf('Zkontrolováno {0} z {1} obličejů.',num(of[0]),num(of[1])));box.append(p);
    if(of[0]<of[1]){const a=document.createElement('a');a.href='#people';a.textContent=t('Doplnit náhledy');p.append(' '+t('Ostatní nemají v počítači náhled, proto je zkontrolovat nejde. Až přibydou, dej Zkontrolovat znovu.')+' ',a);}
  }
  if(d.at&&!d.busy&&d.why!=='down')box.append(row(button(t('Zkontrolovat znovu'),()=>load({do:'start'}))));
}
const xkey=x=>x.person+':'+(x.face??'-'+x.at.cid);
function card(x){
  const c=document.createElement('div'),n=name(x.person),pics=document.createElement('div'),why=document.createElement('p');c.className='fc';pics.className='three';
  const fig=(f,cap,pid,me)=>{const e=document.createElement('figure'),b=document.createElement('button');if(me)e.className='me';b.type='button';b.title=t('Celá fotka');b.setAttribute('aria-label',b.title);b.innerHTML=small(f);b.onclick=()=>whole(f);
    const q=document.createElement('figcaption');q.innerHTML=`${esc(cap)}<br>${esc(date(f.s))}${ageHtml(pid,f.s)}`;e.append(b,q);pics.append(e);};
  fig(x.at,tf('Označeno jako {0}',n),x.person,true);if(x.own)fig(x.own,n,x.person);if(x.ref)fig(x.ref,name(x.other),x.other);
  const say=[];
  if(x.before)say.push(t('Fotka je podle data z doby před narozením.'));
  if(x.other)say.push(tf(x.gap>=.08?'Víc se podobá: {0}.':'Trochu víc se podobá: {0}.',name(x.other)));
  if(x.odd)say.push(t(x.sure&&!x.before?'Ostatním fotkám se skoro nepodobá.':'Ostatním fotkám se moc nepodobá.'));
  if(x.looks!=null)say.push(tf('Vypadá spíš na {0}, možná je špatné datum.',looks(x.looks)));
  if(!x.whole&&x.n>x.ids.length)say.push(tf('Týká se {0} z {1} fotek tohohle obličeje.',num(x.ids.length),num(x.n)));else if(x.n>1)say.push(tf('Stejný obličej je na {0} fotkách.',num(x.n)));
  why.textContent=say.join(' ');
  const move=to=>send(x.person,to,[x.whole&&x.face?{faces:[x.face]}:{...(x.face?{face:x.face}:{}),ids:x.ids}],x.whole?x.n:x.ids.length,[xkey(x)]),acts=row();
  acts.append(button(tf('Je to {0}',n),async()=>{const tell=w=>api('/api/ages',{do:w,person:x.person,ids:x.ids});
    gone.add(xkey(x));draw();
    try{await tell('fine');toast('Označeno jako správné',{action:'Vrátit',run:()=>tell('back').then(()=>{gone.delete(xkey(x));load();},fail)});}catch(e){gone.delete(xkey(x));draw();fail(e);}}));
  const dated=(x.before||x.looks!=null)&&window.seriesDlg&&x.ids.some(i=>BYID.has(i)&&(CAT.me==null||BYID.get(i).u===CAT.me));
  if(x.other)acts.append(button(tf('Je to {0}',name(x.other)),()=>move(x.other),'acc'));
  acts.append(button(tf('Není to {0}…',n),()=>whose(x.person,1,x.other,move),x.other||dated&&!x.odd?'':'acc'));
  if(dated)acts.append(button('Opravit datum',()=>seriesDlg(x.ids),x.other||x.odd?'':'acc'));
  if(x.face&&x.n>1)acts.append(button('Prohlédnout fotky',()=>photosDlg(x.person,x.face,x.other)));
  c.append(pics,why,acts);return c;
}
function drawCheck(){
  const box=page();box.textContent='';head(box);
  const left=D.items.filter(x=>!gone.has(xkey(x))&&who(x.person)),mine=left.filter(x=>!PID||x.person==PID),seen=mine.filter(x=>!KIND||KINDS[KIND][1](x));
  $('#sub').textContent=left.length?num(left.length):'';
  if(left.length){
    const n=f=>left.filter(f).length,ps=CAT.people.filter(p=>n(x=>x.person===p.id)||p.id==PID);
    box.append(row(pick('Člověk',[['',t('Všichni lidé')+` (${num(left.length)})`],...ps.map(p=>[p.id,`${p.name} (${num(n(x=>x.person===p.id))})`])],PID,v=>{PID=v;cards=CARDS;draw();}),
      pick('Důvod',[['',t('Všechny důvody')],...Object.entries(KINDS).map(([k,v])=>[k,`${t(v[0])} (${num(mine.filter(v[1]).length)})`])],KIND,v=>{KIND=v;cards=CARDS;draw();})));
  }
  if(!seen.length){if(D.at&&!D.busy){const e=document.createElement('div');e.className='empty';e.textContent=t('Podezřelé obličeje tu nejsou.');box.append(e);}return;}
  const g=document.createElement('div');g.className='fcs';g.append(...seen.slice(0,cards).map(card));box.append(g);
  if(seen.length>cards)box.append(row(button(tf('Zobrazit další ({0})',num(seen.length-cards)),()=>{cards+=2*CARDS;draw();})));
  placeCrops(g);
}
window.agesSeen=()=>{if(onCheck()||ROUTE.v==='faces')render();};
if(CAT&&(onCheck()||ROUTE.v==='faces')||CAT&&ROUTE.v==='person')render();
})();
"""
