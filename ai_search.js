"use strict";
/* Hledani podle obsahu: nacita se za hlavnim skriptem a pouziva jeho funkce ($, api, t, tf, num, ...). */
Object.assign(EN,{
'Název, místo, lidé':'Name, place, people','Text na fotce':'Text in the photo','Zaznělo ve videu':'Said in the video','Nejpodobnější podle obrazu':'Closest match by picture',
'Hledat: Anička ve 3 letech na pláži, účtenka, 10/2021':'Search: dog on a beach, receipt, place, person, 10/2021',
' · hledám podle obrazu…':' · searching by picture…',
'Hledání podle obsahu':'Content search',
'Najde fotky podle toho, co na nich je („pes na pláži“), podle textu na účtenkách a dokumentech a videa podle toho, co v nich zaznělo. Všechno běží na tomhle počítači, fotky ho neopustí.':'Finds photos by what is in them (“dog on a beach”), by the text on receipts and documents, and videos by what was said. Everything runs on this computer, the photos never leave it.',
'Je potřeba karta NVIDIA a asi 15 GB místa na disku. Stáhne se několik GB programů a modelů.':'Needs an NVIDIA card and about 15 GB of disk space. Several GB of programs and models will be downloaded.',
'Nainstalovat':'Install','Instalace běží v novém okně. Až skončí, objeví se tady tlačítko Začít.':'The installation runs in a new window. When it finishes, a Start button appears here.',
'Začít':'Start','Pozastavit':'Pause','Pokračovat':'Continue',
'Co je na fotce':'What is in the picture','Řeč ve videích':'Speech in videos',
'Hotovo, nové fotky se přidají samy.':'Done, new photos are added automatically.','Zpracovávám…':'Processing…','Pozastaveno. Hledat jde v tom, co už je hotové.':'Paused. You can search what is already done.',
'Zpracovávám, zbývá asi {0}.':'Processing, about {0} left.','{0} h':'{0} h','{0} min':'{0} min','Za chvíli to zkusím znovu. {0}':'I will try again in a while. {0}',
'Hledání popisem se nepodařilo spustit':'Search by description could not be started','Hledání popisem neodpovědělo':'Search by description did not answer',
'Zpracování nečekaně skončilo':'Processing ended unexpectedly','Grafická karta nemá dost volné paměti':'The graphics card does not have enough free memory','Zařízení neodpovídá':'The device is not responding','Na disku není dost místa':'Not enough disk space',
'Instalace jedním kliknutím je jen pro Windows, postup je v README':'One-click installation is for Windows only, see the README',
'Katalog ještě není stažený':'The catalog is not downloaded yet','Zařízení neodpovídá, nechávám ho v klidu a zkusím to později.':'The device is not responding. Leaving it alone and trying again later.','Nepodařilo se přečíst: {0}.':'Could not be read: {0}.','Začnu, až bude Monument 10 minut bez potíží odpovídat.':'I will start once the Monument has been answering without trouble for 10 minutes.','Text':'Text','Řeč':'Speech','Přehrát od {0}':'Play from {0}',
});
const LOOK_FLOOR=2.5,LOOK_MAX=300; // o kolik odchylek nad prumerem knihovny a kolik fotek nejvys
let AI={installed:false,done:{}},aiSeq=0;
const aiOn=()=>AI.installed||Object.values(AI.done).some(d=>d[0]);
async function aiStatus(){try{AI=await api('/api/ai');}catch(e){}$('#q').placeholder=t(aiOn()?'Hledat: Anička ve 3 letech na pláži, účtenka, 10/2021':'Hledat: místo, 10/2021, osoba, název');return AI;}

/* Nejdriv se ukaze, co je hned (nazvy, text, rec), popis obrazu dobehne za chvili. */
async function aiFind(q,seq){
  if(!aiOn()||ROUTE.v==='cleanup')return;
  const live=()=>seq===qSeq;
  const f=await api('/api/ai_find?q='+encodeURIComponent(q));if(!live())return;
  FOUND={years:f.years,text:f.text,speech:f.speech,look:[],wait:AI.installed};aiShow();
  if(!AI.installed)return;
  try{const r=await api('/api/ai_look?lang='+LANG+'&q='+encodeURIComponent(q));if(live())FOUND.look=r.hits;}catch(e){if(live())fail(e);}
  if(live()){FOUND.wait=false;aiShow();}
}
function aiShow(){const s=$('#photos').scrollTop;buildList();$('#photos').scrollTop=s;}
/* Seznam rozdeleny do oddilu; kazda fotka jen jednou, v tom nejurcitejsim. */
function aiSections(all,named){
  const ok=new Map(all.map(i=>[i.id,i])),seen=new Set(),out=[];HIT.clear();
  const year=i=>!FOUND.years.length||(i.s!=null&&FOUND.years.includes(new Date(i.s*1000).getUTCFullYear()));
  const add=(title,rows)=>{const list=[];for(const r of rows){const i=ok.get(r.id);if(i&&!seen.has(r.id)&&year(i)){seen.add(r.id);list.push(i);if(r.x||r.t>0)HIT.set(r.id,r);}}if(list.length)out.push({title:t(title),list});};
  add('Název, místo, lidé',named.map(i=>({id:i.id})));
  add('Text na fotce',FOUND.text);add('Zaznělo ve videu',FOUND.speech);
  const look=[];
  for(const [id,s,at] of FOUND.look){if(s<LOOK_FLOOR||look.length>=LOOK_MAX)break;const i=ok.get(id);if(i&&year(i))look.push({id,t:at});}
  add('Nejpodobnější podle obrazu',look);
  return out;
}
const aiTime=s=>dur(Math.floor(s));

$('#q').addEventListener('focus',()=>{if(AI.installed)api('/api/ai',{do:'warm'}).catch(quiet);});

/* video se otevre na miste, ktere hledani naslo */
const showPlain=show;
show=()=>{
  showPlain();
  const h=FOUND&&HIT.get(VID),v=$('#vMedia video');
  if(h&&h.t>0&&v)v.addEventListener('loadedmetadata',()=>{v.currentTime=Math.max(0,h.t-1);},{once:true});
};
/* text a prepis v podrobnostech */
const infoPlain=info;
info=async id=>{
  await infoPlain(id);if(id!==VID||!aiOn())return;
  let d;try{d=await api('/api/ai_item?id='+id);}catch(e){return;}
  const dl=$('#vInfo dl');if(id!==VID||!dl||dl.querySelector('.aiT'))return;
  const row=(name,el)=>{const a=document.createElement('dt'),b=document.createElement('dd');a.textContent=t(name);b.className='aiT';b.append(el);dl.append(a,b);};
  if(d.text){const p=document.createElement('div');p.style.whiteSpace='pre-wrap';p.textContent=d.text;row('Text',p);}
  if(d.speech.length){
    const box=document.createElement('div');
    d.speech.forEach(([at,x])=>{const b=document.createElement('button');b.className='ghost';b.style.cssText='display:block;text-align:left;white-space:normal;padding:3px 6px;width:100%';b.title=tf('Přehrát od {0}',aiTime(at));
      const s=document.createElement('span');s.className='muted';s.textContent=aiTime(at)+' ';b.append(s,x);
      b.onclick=()=>{const v=$('#vMedia video');if(v){v.currentTime=at;v.play().catch(quiet);}};box.append(b);});
    row('Řeč',box);
  }
};

/* nastaveni */
const settingsPlain=settingsPage;
let aiTimer;
settingsPage=()=>{
  settingsPlain();
  const c=document.createElement('div');c.className='card';c.id='aiCard';$('#page').append(c);aiCard();
};
async function aiCard(){
  clearTimeout(aiTimer);await aiStatus();
  const c=$('#aiCard');if(!c||ROUTE.v!=='settings')return;
  const h=s=>s<5400?tf('{0} min',num(Math.max(1,Math.round(s/60)))):tf('{0} h',num(Math.round(s/3600)));
  const D=AI.done,left=Object.values(D).some(d=>d[0]<d[1]);
  let night=null,html=`<h2>${t('Hledání podle obsahu')}</h2><p class="muted" style="margin:0 0 12px">${t('Najde fotky podle toho, co na nich je („pes na pláži“), podle textu na účtenkách a dokumentech a videa podle toho, co v nich zaznělo. Všechno běží na tomhle počítači, fotky ho neopustí.')}</p>`;
  if(!AI.installed)html+=`<p class="muted" style="margin:0 0 12px">${t(aiCard.inst?'Instalace běží v novém okně. Až skončí, objeví se tady tlačítko Začít.':'Je potřeba karta NVIDIA a asi 15 GB místa na disku. Stáhne se několik GB programů a modelů.')}</p><button class="acc" data-do="install">${t('Nainstalovat')}</button>`;
  else{
    const bar=(name,k)=>{const [a,b]=D[k]||[0,0];return `<div>${t(name)}</div><div><progress max="${b||1}" value="${b?a:1}" style="width:160px;vertical-align:middle;accent-color:var(--acc)"></progress> ${num(a)} / ${num(b)}</div>`;};
    night=AI.enabled&&left&&!AI.running&&window.nightBox?.('index',AI.night);
    const say=night?'':AI.enabled&&left&&AI.waiting?t('Zařízení neodpovídá, nechávám ho v klidu a zkusím to později.'):AI.enabled&&left&&!AI.running&&AI.settling?t('Začnu, až bude Monument 10 minut bez potíží odpovídat.'):AI.running?(AI.left?tf('Zpracovávám, zbývá asi {0}.',h(AI.left)):t('Zpracovávám…')):AI.error&&AI.enabled?tf('Za chvíli to zkusím znovu. {0}',t(AI.error)):!left?t('Hotovo, nové fotky se přidají samy.'):Object.values(D).some(d=>d[0])?t('Pozastaveno. Hledat jde v tom, co už je hotové.'):'';
    html+=`<div class="kv">${bar('Co je na fotce','look')}${bar('Text na fotce','text')}${bar('Řeč ve videích','speech')}</div><p class="muted" style="margin:12px 0">${esc(say)}</p>`;
    if(AI.failed)html+=`<p class="muted" style="margin:0 0 12px">${tf('Nepodařilo se přečíst: {0}.',items(AI.failed))}</p>`;
    if(AI.running||(AI.enabled&&left&&(AI.waiting||AI.settling||night)))html+=`<button data-do="pause">${t('Pozastavit')}</button>`;
    else if(left)html+=`<button class="acc" data-do="start">${t(Object.values(D).some(d=>d[0])?'Pokračovat':'Začít')}</button>`;
  }
  c.innerHTML=html;if(night){night.style.margin='12px 0 0';c.append(night);}
  const b=c.querySelector('[data-do]');
  if(b)b.onclick=()=>{b.disabled=true;if(b.dataset.do==='install')aiCard.inst=true;api('/api/ai',{do:b.dataset.do}).then(()=>setTimeout(aiCard,600),e=>{aiCard.inst=false;fail(e);aiCard();});};
  aiTimer=setTimeout(aiCard,4000);
}
aiStatus();setInterval(aiStatus,60000);
if(ROUTE.v==='settings')render();
