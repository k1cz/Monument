# -*- coding: utf-8 -*-
"""Lista dole na kazde strance: co Studio dela, jak je daleko a kolik polozek ceka na Monument. Pouziva pomocne funkce hlavniho skriptu.

Sama se na nic nepta. Praci Studia dostava s prubeznym dotazem stranky (work.py), praci teto stranky (porovnavani fotek, pozadavek,
na ktery se ceka) cte rovnou z ni."""
JS = r"""'use strict';
Object.assign(EN,{
'Teď se nic nedělá':'Nothing is running now','Čeká na Monument: {0}':'Waiting for the Monument: {0}','Na Monument nic nečeká':'Nothing waits for the Monument',
'Studio čeká':'Studio is waiting','Monument nefunguje, práce s ním stojí':'The Monument is not working, work with it is on hold','Studio už {0} s neodpovídá':'Studio has not answered for {0} s','Studio neodpovídá':'Studio does not answer',
'Co Studio dělá':'What Studio is doing','Až bude Studio na něčem pracovat, uvidíš to tady i s průběhem.':'Once Studio works on something, you will see it here with its progress.','a další: {0}':'and {0} more',
'Úlohy pokračují, i když tuhle stránku zavřeš. Studio musí běžet.':'The tasks go on even if you close this page. Studio must be running.','Tohle běží jen v téhle stránce, nezavírej ji.':'This runs only in this page, keep it open.',
'Komprese videí':'Video compression','Výměna videí za zmenšená':'Replacing videos with smaller ones','Otáčení fotek':'Turning photos','Opravy do souborů':'Fixes into files','Kopírování ke mně':'Copying to me','Záloha z PC':'PC backup',
'Soubory z telefonu':'Files from the phone','Zpracování pro hledání podle obsahu':'Processing for content search','Hledání otočených fotek':'Looking for rotated photos','Hledání pohyblivých fotek':'Looking for motion photos','Doplňování náhledů':'Filling in thumbnails','Kontrola záloh':'Backup check',
'Export':'Export','Sestřih':'Highlight video','Oprava staré fotky':'Restoring an old photo','Úprava fotky':'Editing a photo','Fotokniha':'Photo book','Třídění fotek podle obsahu':'Sorting photos by content','Učení se známých obličejů':'Learning the known faces','Stahování doplňku':'Downloading an add-on','Stahování katalogu':'Downloading the catalog',
'Porovnávání fotek':'Comparing photos','Posuzování obličejů':'Judging faces',
'Připravuji':'Preparing','Zjišťuji stav':'Checking the state','Stahuji originál':'Downloading the original','Převádím na grafické kartě':'Converting on the graphics card','Kontroluji výsledek':'Checking the result','Porovnávám obraz s originálem':'Comparing the picture with the original',
'Nahrávám do Monumentu':'Uploading to the Monument','Čekám, až to Monument zařadí':'Waiting until the Monument files it','Ověřuji nahraný soubor':'Checking the uploaded file','Přenáším datum a alba':'Carrying over the date and albums','Zmenšuji video':'Making the video smaller',
'Procházím složky':'Going through folders','Čtu soubory':'Reading files','Ověřuji videa v Monumentu':'Checking videos in the Monument','Stahuji ze zařízení':'Downloading from the device','Skládám záběry':'Putting the shots together','Dokončuji':'Finishing','Stahuji model':'Downloading the model',
'{0} z {1}':'{0} of {1}','zbývá asi {0}':'about {0} left','zbývá {0}':'{0} left','ve frontě {0}':'{0} in the queue','Monument zpracovává {0}':'the Monument is processing {0}',
'čeká, až Monument zase půjde':'waits until the Monument works again','Monument teď neodpovídá, čekám':'the Monument does not answer now, waiting','čeká na restart Studia':'waits for the restart of Studio','po chybě odpočívá, zkusí to za {0}':'rests after an error, tries again in {0}',
'čeká, až na to přijde řada':'waits for its turn','zastaveno kvůli opakovaným chybám':'stopped after repeated errors','čeká na noc, začne v {0}':'waits for the night, starts at {0}','čeká na noc':'waits for the night',
'čeká, až skončí nahrávání z telefonu':'waits until the upload from the phone ends','Monument musí být 10 minut bez potíží, začne asi za {0}':'the Monument has to be fine for 10 minutes, starts in about {0}','složka se zálohou není dostupná':'the backup folder is not available',
'Hledám, co by šlo uklidit':'Looking for things to clean up','Hledám podle popisu':'Searching by description','Načítám data pro stránku':'Loading data for the page','Ukládám změnu':'Saving the change','{0} s':'{0} s','{0} min':'{0} min','{0} h':'{0} h'});
document.head.insertAdjacentHTML('beforeend',`<style>
#work{flex:none;position:relative;z-index:25;background:var(--panel);border-top:1px solid var(--line)}
#wkBar{width:100%;height:36px;display:flex;align-items:center;gap:10px;padding:0 16px;border:0;border-radius:0;background:none;font-size:13px;text-align:left}#wkBar:hover{background:var(--panel2)}#wkBar:focus-visible{outline-offset:-2px}
#wkDot{flex:none;width:12px;height:12px;border-radius:50%;border:2px solid var(--dim)}
#work.run #wkDot{border-color:var(--acc);border-right-color:transparent;animation:wkTurn 1s linear infinite}#work.wait #wkDot{border-color:var(--acc)}#work.bad #wkDot{border-color:var(--bad);background:var(--bad)}
@keyframes wkTurn{to{transform:rotate(1turn)}}
#wkText{min-width:0;overflow:hidden;text-overflow:ellipsis;font-variant-numeric:tabular-nums}
#wkProg,.wkRow .bar{flex:0 1 160px;height:6px;border-radius:6px;background:var(--panel2);overflow:hidden}#wkProg i{display:block;height:100%;background:var(--acc)}
#wkWait{margin-left:auto;flex:none;color:var(--dim);font-variant-numeric:tabular-nums}#wkWait.on{color:var(--acc);font-weight:600}
#wkArrow{flex:none;color:var(--dim);transition:transform .15s}#wkBar[aria-expanded=true] #wkArrow{transform:rotate(180deg)}
#wkMore{position:absolute;left:0;right:0;bottom:100%;max-height:min(60vh,460px);overflow:auto;padding:14px 16px;background:var(--panel);border-top:1px solid var(--line);box-shadow:0 -10px 30px #0009}
#wkMore h2{margin:0 0 4px;font-size:15px}#wkMore p{margin:8px 0 0;color:var(--dim);font-size:13px}
.wkRow{padding:9px 0;border-top:1px solid var(--line)}.wkRow>div:first-child{display:flex;gap:4px 14px;justify-content:space-between;flex-wrap:wrap}.wkRow b{font-weight:600}.wkRow b a{color:inherit}.wkRow span{color:var(--dim);font-variant-numeric:tabular-nums}.wkRow .bar{margin:7px 0 0}
@media(max-width:760px){#wkBar{padding:0 10px;gap:8px;font-size:12.5px}#wkProg{flex:0 0 44px}#wkText{flex:1}}
@media(prefers-reduced-motion:reduce){#work.run #wkDot{animation:none;border-right-color:var(--acc);background:var(--acc)}}
</style>`);
(()=>{
/* druh prace -> [nazev, stranka, kde jsou podrobnosti] */
const NAMES={compress:['Komprese videí','compress'],replace:['Výměna videí za zmenšená','compress'],turn:['Otáčení fotek','turns'],fix:['Opravy do souborů','filefix'],copy:['Kopírování ke mně','copies'],backup:['Záloha z PC','backup'],
  phone:['Soubory z telefonu'],index:['Zpracování pro hledání podle obsahu','settings'],scan:['Hledání otočených fotek','turns'],motion:['Hledání pohyblivých fotek','settings'],thumbs:['Doplňování náhledů','people'],check:['Kontrola záloh','copycheck'],export:['Export'],film:['Sestřih','films'],
  repair:['Oprava staré fotky'],edit:['Úprava fotky'],book:['Fotokniha','book'],kinds:['Třídění fotek podle obsahu','cleanup/1'],people:['Učení se známých obličejů','people'],install:['Stahování doplňku'],sync:['Stahování katalogu'],looks:['Porovnávání fotek','cleanup'],faces:['Posuzování obličejů','cleanup']};
const PHASES={start:'Připravuji',sync:'Zjišťuji stav',download:'Stahuji originál',encode:'Převádím na grafické kartě',check:'Kontroluji výsledek',compare:'Porovnávám obraz s originálem',upload:'Nahrávám do Monumentu',wait:'Čekám, až to Monument zařadí',
  verify:'Ověřuji nahraný soubor',transfer:'Přenáším datum a alba',details:'Přenáším datum a alba',making:'Zmenšuji video',scan:'Procházím složky',read:'Čtu soubory',send:'Nahrávám do Monumentu',look:'Kontroluji výsledek',load:'Stahuji ze zařízení',render:'Skládám záběry',join:'Dokončuji',model:'Stahuji model'};
const OWN={backup:{compare:'Ověřuji videa v Monumentu'},scan:{scan:''}};       // kde stejne slovo znamena neco jineho
const ASKS=[['/api/cleanup','Hledám, co by šlo uklidit'],['/api/ai_look','Hledám podle popisu'],['/api/ai_find','Hledám podle popisu']];
const QUIET=/^\/api\/(status|ping|log|page_log|config)\b/,LATE=1500,SILENT=15000;       // ms: kdy uz pozadavek stoji za zminku, kdy je Studio potichu
const bar=$('#wkBar'),more=$('#wkMore'),box=$('#work');
let S=null,at=Date.now(),lost=false,shown='',rows='';
const lasts=s=>s<60?tf('{0} s',num(Math.max(1,Math.round(s)))):s<5400?tf('{0} min',num(Math.round(s/60))):tf('{0} h',num(Math.round(s/360)/10));
const low=x=>{const s=x.join(' · ');return /^Monument|^the Monument/.test(s)?s:s[0].toLowerCase()+s.slice(1);};
const pct=p=>p==null?'':Math.floor(100*p)+' %';
function why(j){
  const u=j.until;
  return {down:()=>t('čeká, až Monument zase půjde'),restart:()=>t('čeká na restart Studia'),rest:()=>tf('po chybě odpočívá, zkusí to za {0}',lasts(u)),next:()=>!j.wait&&j.filing?'':t('čeká, až na to přijde řada'),halted:()=>t('zastaveno kvůli opakovaným chybám'),
    night:()=>u?tf('čeká na noc, začne v {0}',u):t('čeká na noc'),phone:()=>t('čeká, až skončí nahrávání z telefonu'),settle:()=>tf('Monument musí být 10 minut bez potíží, začne asi za {0}',lasts(u)),offline:()=>t('složka se zálohou není dostupná')}[j.why]?.()||'';
}
const phase=j=>{const p=OWN[j.k]?.[j.phase]??PHASES[j.phase];return p?t(p):'';};
function doing(j){return [j.run?j.stuck?t('Monument teď neodpovídá, čekám'):phase(j):why(j),j.run&&!j.total?pct(j.part):'',j.run&&j.total?tf('{0} z {1}',num(j.done),num(j.total)):'',j.run&&j.eta?tf('zbývá asi {0}',lasts(j.eta)):''].filter(Boolean);}
function counts(j){return [j.left&&tf('zbývá {0}',num(j.left)),j.wait&&tf('ve frontě {0}',num(j.wait)),j.filing&&tf('Monument zpracovává {0}',num(j.filing))].filter(Boolean);}
/* Co dela tahle stranka sama: porovnavani v Uklidu a pozadavek, na ktery se uz chvili ceka. */
function local(now){
  const out=[];
  if(CSCAN){const all=CSCAN.all??CLEAN?.photos??0,done=CSCAN.base+CSCAN.done;out.push({k:CSCAN.faces?'faces':'looks',run:true,here:true,done,total:all,part:all?done/all:null,eta:CSCAN.rate?(all-done)/CSCAN.rate:null});}
  let old=null;for(const [key,path] of OPEN)if(!QUIET.test(path)&&now-key.start>LATE&&(!old||key.start<old.start))old={start:key.start,path,send:key.send};
  if(old){const a=ASKS.find(([p])=>old.path.startsWith(p));out.push({k:'ask',run:true,here:true,name:a?a[1]:old.send?'Ukládám změnu':'Načítám data pro stránku',secs:Math.floor((now-old.start)/1000)});}
  return out;
}
function draw(){
  if(document.hidden)return;
  const now=Date.now(),mine=local(now),jobs=[...(S?.work||[])];
  if(S?.running&&S.full)jobs.unshift({k:'sync',run:true,part:S.target?S.tid/S.target:null});
  const all=[...mine,...jobs],on=all.filter(j=>j.run),down=S?.guard&&S.guard.state!=='ok',quiet=now-at>SILENT;
  const wait=jobs.reduce((n,j)=>n+(j.wait||0)+(j.filing||0),0);
  const name=j=>t(j.name||NAMES[j.k]?.[0]||j.k);
  // napred to, co clovek vidi pracovat; co jen ceka na Monument, az kdyz nic jineho neni
  const main=on.find(j=>!j.stuck)||on[0];
  let text,cls='';
  if(lost||quiet){cls='bad';text=quiet?tf('Studio už {0} s neodpovídá',num(Math.round((now-at)/1000))):t('Studio neodpovídá');}
  else if(main&&!main.stuck){cls='run';text=name(main)+(main.secs!=null?' · '+tf('{0} s',num(main.secs)):doing(main).length?': '+low(doing(main)):'')+(on.length>1?', '+tf('a další: {0}',num(on.length-1)):'');}
  else if(down){cls='bad';text=t('Monument nefunguje, práce s ním stojí');}
  else if(main||jobs.length){const j=main||jobs[0];cls='wait';text=(main?name(j):t('Studio čeká')+' · '+name(j))+(doing(j).length?': '+low(doing(j)):'');}
  else text=S?t('Teď se nic nedělá'):t('Připojuji');
  const part=cls==='run'?main.part:null,count=wait?tf('Čeká na Monument: {0}',num(wait)):S?t('Na Monument nic nečeká'):'';
  const key=JSON.stringify([cls,text,part,count,LANG]);
  if(key!==shown){shown=key;box.className=cls;$('#wkText').textContent=text;bar.title=text;$('#wkProg').hidden=part==null;if(part!=null)$('#wkProg i').style.width=100*part+'%';
    const w=$('#wkWait');w.classList.toggle('on',!!wait);w.textContent=innerWidth<=760?(wait?'⏳ '+num(wait):''):count;w.setAttribute('aria-label',count);w.title=count;}
  if(more.hidden){rows='';return;}
  const row=j=>{const p=NAMES[j.k]?.[1],n=esc(name(j)),c=counts(j);
    return `<div class="wkRow"><div><b>${p?`<a href="#${p}">${n}</a>`:n}</b><span>${esc(c.join(' · '))}</span></div><div><span>${esc(j.secs!=null?tf('{0} s',num(j.secs)):cap(doing(j).join(' · ')||' '))}</span></div>${j.run&&j.part!=null?`<div class="bar"><i style="width:${100*j.part}%"></i></div>`:''}</div>`;};
  const html=`<h2>${t('Co Studio dělá')}</h2>${all.map(row).join('')||`<p>${t('Až bude Studio na něčem pracovat, uvidíš to tady i s průběhem.')}</p>`}${CSCAN?`<p>${t('Tohle běží jen v téhle stránce, nezavírej ji.')}</p>`:''}${jobs.length?`<p>${t('Úlohy pokračují, i když tuhle stránku zavřeš. Studio musí běžet.')}</p>`:''}`;
  if(html!==rows){rows=html;more.innerHTML=html;}
}
window.workSeen=s=>{at=Date.now();lost=!s;if(s)S=s;draw();};
const open=on=>{more.hidden=!on;bar.setAttribute('aria-expanded',on);rows='';draw();};
bar.onclick=()=>open(more.hidden);
more.onclick=e=>{if(e.target.closest('a'))open(false);};
addEventListener('pointerdown',e=>{if(!more.hidden&&!box.contains(e.target))open(false);});
addEventListener('keydown',e=>{if(e.key==='Escape'&&!more.hidden&&!dlg.open&&$('#viewer').hidden){e.stopPropagation();open(false);bar.focus();}},true);
document.addEventListener('visibilitychange',()=>{if(!document.hidden){at=Date.now();poll();}});
setInterval(draw,1000);draw();
})();
"""
