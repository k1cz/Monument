# -*- coding: utf-8 -*-
"""Zalozka Vzpominek Narozeniny (#birthdays, #birthdays/<osoba>). Nacte se za hlavnim skriptem a ages.js a pouziva jejich funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'Blíží se':'Coming up','dnes':'today','zítra':'tomorrow','za {0}':'in {0}','bude {0}':'turns {0}','Nepřipomínat':'Do not remind','Zase připomínat':'Remind again',
'Narozeniny: {0}':'Birthdays: {0}','Zatím neznám ničí narozeniny. Vyber člověka a doplň datum, pak tu uvidíš jeho oslavy rok po roku.':'No birthdays are known yet. Pick a person and add the date, and you will see their birthday parties year after year.',
'Doplnit narozeniny':'Add a birthday','Nejdřív pojmenuj někoho na stránce Lidé.':'First name somebody on the People page.','Hledám oslavy…':'Looking for the parties…','Oslavy se nepodařilo načíst.':'The parties could not be loaded.','Zkusit znovu':'Try again',
'Narození':'Birth','Oslavy':'Birthday parties','Přidat':'Add','Vráceno':'Brought back','Všechny fotky z toho dne':'All photos from that day','{0}. narozeniny':'Birthday no. {0}','narozeniny měl(a) {0}':'the birthday was on {0}','první dny':'the first days','v den narozenin':'on the birthday','dort':'cake','přání':'wishes','album oslavy':'party album','sešlo se víc lidí':'more people together','víkend poblíž':'weekend nearby','vybráno ručně':'picked by hand',
'nejspíš':'probably','Je to jen odhad, oslavu tu nic přímo neukazuje.':'This is only a guess, nothing here shows a party directly.','Tenhle den oslava nebyla':'There was no party on this day','Přidat den':'Add a day','Přidat den oslavy':'Add a party day','Který den se slavilo?':'On which day was the party?','Den oslavy':'Day of the party','Navrhnout znovu':'Suggest again',
'Z oslavy tu žádné fotky nejsou. Jestli se slavilo jindy, přidej den.':'There are no photos of the party here. If it was on another day, add the day.','Zobrazit všech {0}':'Show all {0}','Zobrazit méně':'Show fewer','Vyřazeno':'Removed','Přidáno':'Added','Vrátit':'Undo',
'Každý rok po jedné':'One from each year','{0}: rok po roku':'{0}: year after year','Narozeniny rok po roku':'Birthdays year after year','Z oslav tu žádné fotky nejsou.':'There are no photos of parties here.',
'Dort na fotkách pozná hledání podle obsahu, které zapneš v Nastavení. Bez něj se oslava hledá hlavně podle dne a lidí.':'Content search, which you turn on in Settings, recognizes a cake in photos. Without it, parties are looked for mostly by the day and people.',
'{0} fotek z těch dnů hledání podle obsahu ještě neprošlo, oslavy se můžou zpřesnit.':'Content search has not been through {0} photos from those days yet, the parties may get more accurate.',
'Soubor parties.json je poškozený, oslavy teď nejde upravit':'The file parties.json is damaged, the parties cannot be edited now','Z toho dne tu nejsou žádné fotky':'There are no photos from that day','Tenhle den je od narozenin moc daleko':'This day is too far from the birthday','Neplatné datum':'Invalid date','Tenhle člověk už mezi lidmi není':'This person is no longer among the people'
});
document.head.insertAdjacentHTML('beforeend',`<style>
.bdnext{display:flex;gap:10px;overflow-x:auto;padding:2px 2px 8px;margin:0 0 6px}.bdnext .one{flex:none;display:flex;gap:10px;align-items:center;background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:8px 12px 8px 8px}
.bdnext .one.soon{border-color:var(--acc)}.bdnext .who{display:flex;gap:10px;align-items:center;background:none;border:0;padding:0;text-align:left}.bdnext .who i{width:44px;height:44px;border-radius:50%;overflow:hidden;background:var(--panel2);flex:none}
.bdnext .who img{width:100%;height:100%;object-fit:cover}.bdnext .who span{color:var(--dim);font-size:12px;display:block}.bdnext .x{padding:2px 8px;font-size:12px;color:var(--dim)}
.bdrow{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0}.bdrow select{width:auto}
.bdy{margin:22px 0 0}.bdy h2{margin:0;font-size:17px}.bdy h2 small{color:var(--dim);font-weight:400;font-size:13px;margin-left:8px}
.bdday{display:inline-flex;align-items:center;gap:6px;background:var(--panel);border:1px solid var(--line);border-radius:99px;padding:3px 4px 3px 12px;font-size:12.5px}.bdday.maybe{border-style:dashed}.bdday em{font-style:normal;color:var(--dim)}
.bdday button{border:0;background:none;padding:2px 8px;border-radius:99px;color:var(--dim)}.bdday>button:first-child{padding-left:0;color:inherit}
.bdpics{display:grid;grid-template-columns:repeat(auto-fill,minmax(128px,1fr));gap:6px}.bdpics button{position:relative;padding:0;border:0;border-radius:8px;overflow:hidden;aspect-ratio:1;background:var(--panel2)}
.bdpics img{width:100%;height:100%;object-fit:cover;display:block}.bdpics button:hover img{filter:brightness(1.1)}.bdpics .vid{position:absolute;right:6px;bottom:6px;background:#000b;border-radius:5px;padding:0 6px;font-size:11px;font-style:normal}
@media(max-width:700px){.bdpics{grid-template-columns:repeat(3,1fr)}}
</style>`);
(()=>{
const SOON=14,AHEAD=60;             // dni: odkdy se narozeniny pripominaji cislem v menu a odkdy jsou v seznamu nahore
const WHY={birth:'první dny',day:'v den narozenin',cake:'dort',wish:'přání',album:'album oslavy',crowd:'sešlo se víc lidí',weekend:'víkend poblíž',own:'vybráno ručně'};
let STATE=null,YEARS=null,stale=false,loading=null,failed=null,seq=0,rev=null,readDay='';const OPEN1=new Set();      // roky, u kterych jsou videt vsechny fotky
const here=()=>ROUTE.v==='birthdays',page=()=>$('#page');
const at=d=>Date.parse(d+'T00:00:00Z')/1000,F1=new Intl.DateTimeFormat(LOC,{weekday:'short',day:'numeric',month:'numeric',year:'numeric',timeZone:'UTC'}),F2=new Intl.DateTimeFormat(LOC,{day:'numeric',month:'long',timeZone:'UTC'});
const short=d=>F1.format(new Date(at(d)*1000)),long=d=>F2.format(new Date(at(d)*1000));
const el=(tag,cls,text)=>{const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=text;return e;};
const when=n=>n===0?t('dnes'):n===1?t('zítra'):tf('za {0}',unit(n,'days')),years=n=>unit(n,'years');
/* Cislo v menu a na zalozce: kolik narozenin je v pristich dnech. */
function remind(){
  const soon=(STATE?.people||[]).filter(p=>!p.quiet&&p.in<=SOON&&who(p.id)),a=$('#nav a[href="#memories"]');if(!a)return;
  let e=a.querySelector('em');if(!e){e=el('em','badge wait');a.append(e);}
  e.textContent=soon.length?num(soon.length):'';a.title=[t('Vzpomínky'),...soon.map(p=>`${who(p.id).name} ${when(p.in)}`)].join(' · ');
  setCount('birthdays',soon.length);
}
async function readState(){
  const d=new Date().toDateString();
  try{STATE=await api('/api/birthdays',{do:'state'});rev=REV;readDay=d;remind();return true;}catch(e){if(here())fail(e);return false;}
}
/* Koho ukazat: vybraneho, jinak toho, kdo ma narozeniny nejdriv. */
function current(){
  const known=STATE?.people||[],id=ROUTE.id??(known.find(p=>!p.quiet)||known[0])?.id;return CAT.people.find(p=>p.id===id);
}
window.birthdaysPage=()=>{
  if(!CAT)return firstRun();
  $('#title').textContent=t('Narozeniny');
  if(!STATE||rev!==REV||readDay!==new Date().toDateString()){
    if(!STATE)page().replaceChildren(el('div','empty',t('Hledám oslavy…')));
    stale=true;readState().then(ok=>{if(!here())return;if(ok)render();else if(!STATE){const e=el('div','empty',t('Oslavy se nepodařilo načíst.'));e.append(el('br'),button('Zkusit znovu',render));page().replaceChildren(e);}});
    return;
  }
  const p=current();
  if(p&&ROUTE.id==null){ROUTE.id=p.id;history.replaceState(null,'','#birthdays/'+p.id);}      // po zmene data by se jinak ukazal nekdo jiny
  if(p)$('#title').textContent=tf('Narozeniny: {0}',p.name);
  if(p?.b&&(YEARS?.person!==p.id||stale)&&failed!==p.id&&loading!==p.id)load(p.id);
  if(p?.b){
    const act=$('#actions'),ids=()=>shown().map(i=>i.id),covers=()=>(YEARS?.person===p.id?YEARS.years:[]).map(y=>y.cover).filter(i=>BYID.has(i)).reverse(),title=tf('{0}: rok po roku',p.name);
    const some=(list,run)=>()=>{const l=list();l.length?run(l):toast('Z oslav tu žádné fotky nejsou.');};
    act.append(iconBtn(button('',some(ids,()=>slideshow(0))),'play','Promítat'),
      button('Sestřih',some(ids,l=>filmDlg({ids:l,exact:true},title,''))),button('Koláž / GIF',some(covers,l=>collageDlg({ids:l,exact:true,title}))),
      button('Vytvořit album',some(ids,l=>askName(t('Nové album z výběru'),title,t('Vytvořit'),n=>op({op:'album_create',name:n,ids:l},tf('Album {0} je vytvořené',n)).then(r=>{if(r.album&&album(r.album))location.hash='album/'+r.album;},quiet))),'acc'));
  }
  draw(p);
};
const shown=()=>here()?LIST:[];
async function load(pid){
  const my=++seq;loading=pid;stale=false;
  try{const d=await api('/api/birthdays',{do:'person',person:pid});if(my!==seq)return;YEARS=d;failed=null;}
  catch(e){if(my!==seq)return;failed=pid;fail(e);}
  loading=null;if(here()&&$('#viewer').hidden)render();
}
async function change(p,body,done,undo){
  try{const d=await api('/api/birthdays',{do:'days',person:p.id,...body});seq++;loading=null;if(current()?.id===p.id)YEARS=d;if(here())render();toast(done,undo?{action:'Vrátit',run:undo}:{});}catch(e){fail(e);}
}
function draw(p){
  const box=page(),y=box.dataset.bd===String(p?.id)?box.scrollTop:0;box.dataset.bd=p?.id;box.textContent='';ROWS=[];LIST=[];
  const known=STATE.people.filter(x=>who(x.id)),next=known.filter(x=>!x.quiet&&x.in<=AHEAD);
  if(next.length){
    box.append(el('h2','sect',t('Blíží se')));const l=el('div','bdnext');
    for(const x of next){
      const q=who(x.id),one=el('div','one'+(x.in<=SOON?' soon':'')),b=el('button','who'),s=el('div');b.type='button';b.onclick=()=>{location.hash='birthdays/'+x.id;};
      b.innerHTML=`<i>${pthumb(q)}</i>`;s.append(el('b','',q.name),el('span','',`${long(x.next)}, ${when(x.in)}`),el('span','',tf('bude {0}',years(x.age))));b.append(s);
      const no=button('×',()=>quiet1(x.id,true),'x');no.title=t('Nepřipomínat');no.setAttribute('aria-label',`${t('Nepřipomínat')}: ${q.name}`);one.append(b,no);l.append(one);
    }
    box.append(l);
  }
  if(!CAT.people.length){box.append(el('div','empty',t('Nejdřív pojmenuj někoho na stránce Lidé.')));return;}
  const row=el('div','bdrow'),s=el('select');s.setAttribute('aria-label',t('Člověk'));
  if(!p)s.add(new Option('–','',true,true));
  for(const q of CAT.people)s.add(new Option(q.name+(q.b?'':` (${t('doplnit')})`),q.id,false,q.id===p?.id));
  s.onchange=()=>{if(s.value)location.hash='birthdays/'+s.value;};row.append(s);
  if(p){row.append(button(t(p.b?'Datum narození':'Doplnit narozeniny'),()=>window.bornDlg(p),p.b?'':'acc'));if(known.find(x=>x.id===p.id)?.quiet)row.append(button('Zase připomínat',()=>quiet1(p.id,false)));}
  box.append(row);
  if(!known.length&&!p?.b)box.append(el('div','empty',t('Zatím neznám ničí narozeniny. Vyber člověka a doplň datum, pak tu uvidíš jeho oslavy rok po roku.')));
  if(!p?.b)return;
  if(YEARS?.person!==p.id){
    const e=el('div','empty',t(failed===p.id?'Oslavy se nepodařilo načíst.':'Hledám oslavy…'));if(failed===p.id)e.append(el('br'),button('Zkusit znovu',()=>{failed=null;render();}));box.append(e);return;
  }
  if(!YEARS.index)box.append(el('p','muted',t('Dort na fotkách pozná hledání podle obsahu, které zapneš v Nastavení. Bez něj se oslava hledá hlavně podle dne a lidí.')));
  else if(YEARS.unread)box.append(el('p','muted',tf('{0} fotek z těch dnů hledání podle obsahu ještě neprošlo, oslavy se můžou zpřesnit.',num(YEARS.unread))));
  if(!YEARS.years.length)box.append(el('div','empty',t('Z oslav tu žádné fotky nejsou.')));
  const list=[];for(const r of YEARS.years)box.append(year(p,r,list));
  LIST=list;$('#sub').textContent=items(list.length);box.scrollTop=y;
}
function year(p,r,list){
  const sec=el('section','bdy'),h=el('h2','',r.age?tf('{0}. narozeniny',num(r.age)):t('Narození')),row=el('div','bdrow'),days=r.days.map(d=>d.day);
  h.append(el('small','',r.age?`${r.year} · ${tf('narozeniny měl(a) {0}',short(r.date))}`:short(r.date)));
  const set=(d,done,undo)=>change(p,{year:r.year,days:d},done,undo);
  for(const d of r.days){
    const c=el('span','bdday'+(d.sure?'':' maybe')),b=button('',()=>goFilter({from:d.day,to:d.day})),x=button('×',()=>set(days.filter(k=>k!==d.day),'Vyřazeno',()=>change(p,{year:r.year,days:r.edited?days:null},'Vráceno')));
    b.append(short(d.day),' ',el('em','',(d.sure?'':t('nejspíš')+' · ')+d.why.map(w=>t(WHY[w]||w)).join(', ')));b.title=d.sure?t('Všechny fotky z toho dne'):t('Je to jen odhad, oslavu tu nic přímo neukazuje.');
    x.title=t('Tenhle den oslava nebyla');x.setAttribute('aria-label',`${x.title}: ${short(d.day)}`);c.append(b,x);row.append(c);
  }
  row.append(button('Přidat den',()=>addDay(p,r,days),'ghost'));
  if(r.edited)row.append(button('Navrhnout znovu',()=>change(p,{year:r.year,days:null},'Hotovo'),'ghost'));
  sec.append(h,row);
  const g=el('div','bdpics');
  const key=p.id+'/'+r.year,all=r.all.filter(i=>BYID.has(i)),wide=OPEN1.has(key);
  for(const id of wide?all:r.ids){
    const it=BYID.get(id);if(!it)continue;const n=list.push(it)-1,b=el('button');b.type='button';b.setAttribute('aria-label',`${fmt(it.s,DAY)} ${it.n||''}`);
    b.innerHTML=`<img alt="" loading="lazy" src="${img(id)}">${it.v?`<i class="vid">▶ ${dur(it.dur)}</i>`:''}`;b.onclick=()=>openViewer(n);g.append(b);
  }
  if(all.length>r.ids.length){const b=button(wide?'Zobrazit méně':tf('Zobrazit všech {0}',num(all.length)),()=>{OPEN1.has(key)?OPEN1.delete(key):OPEN1.add(key);draw(p);},'ghost');b.setAttribute('aria-expanded',wide);row.append(b);}
  sec.append(g.children.length?g:el('p','muted',t('Z oslavy tu žádné fotky nejsou. Jestli se slavilo jindy, přidej den.')));
  return sec;
}
function addDay(p,r,days){
  openDlg(`<form><h2>${esc(t('Přidat den oslavy'))}</h2><p>${esc(t('Který den se slavilo?'))}</p><input type="date" id="bdDay" value="${r.date}" aria-label="${esc(t('Den oslavy'))}" required><div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button class="acc">${t('Přidat')}</button></div></form>`);
  dlg.querySelector('form').onsubmit=e=>{e.preventDefault();const d=$('#bdDay').value;if(!d)return;dlg.close();change(p,{year:r.year,days:[...new Set([...days,d])]},'Přidáno');};
}
async function quiet1(pid,on){
  try{STATE=await api('/api/birthdays',{do:'quiet',person:pid,on});remind();if(here())render();if(on)toast('Hotovo',{action:'Vrátit',run:()=>quiet1(pid,false)});}catch(e){fail(e);}
}
/* Po kazde zmene knihovny: pripominky hned, oslavy az kdyz je stranka otevrena. */
const before=window.agesSeen;
window.agesSeen=()=>{before?.();if(here()){LIST=LIST.map(i=>BYID.get(i.id)).filter(Boolean);stale=true;failed=null;if($('#viewer').hidden)render();}else{stale=true;readState();}};
const person=window.agePerson;
window.agePerson=(act,p)=>{person?.(act,p);if(p.b)act.append(button('Oslavy',()=>{location.hash='birthdays/'+p.id;}));};
const closed=$('#viewer');new MutationObserver(()=>{if(closed.hidden&&here()&&stale)render();}).observe(closed,{attributes:true,attributeFilter:['hidden']});
if(CAT){if(here())render();else readState();}
})();
"""
