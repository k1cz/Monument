# -*- coding: utf-8 -*-
"""Zalozka Alb Chytra alba. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, num...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Chytrá alba':'Smart albums','Chytré album':'Smart album','Nové chytré album':'New smart album','Upravit pravidlo':'Edit rule','Uložit jako chytré album':'Save as smart album',
'Chytré album je pravidlo, třeba kdo na fotkách je a kdy vznikly. Nové fotky do něj přibývají samy. Je jen ve Studiu, do Monumentu se nic nezapíše, dokud nedáš Uložit do Monumentu.':'A smart album is a rule, such as who is in the photos and when they were taken. New photos join it on their own. It exists only in Studio; nothing is written to the Monument until you choose Save to the Monument.',
'Zatím tu žádné není. Můžeš začít některým z nich:':'There are none yet. You can start with one of these:','Načítám chytrá alba…':'Loading smart albums…','Chytrá alba se nepodařilo načíst.':'Smart albums could not be loaded.',
'Kdo na fotkách je':'Who is in the photos','Přidat člověka':'Add a person','Přidat člověka…':'Add a person…','musí na fotce být':'must be in the photo','stačí někdo z nich':'any of these is enough','nesmí na fotce být':'must not be in the photo',
'Jakou roli má {0}':'Role of {0}','věk od':'age from','do':'to','roky':'years','měsíce':'months','Věk od':'Age from','Věk do':'Age to','Jednotka věku':'Age unit','Nikdo jiný pojmenovaný':'Nobody else who is named','Odebrat {0}':'Remove {0}',
'Kdy':'When','Jen v těchhle měsících, v kterémkoli roce':'Only in these months of any year','Kde':'Where','Přidat místo nebo zemi':'Add a place or country','Tohle místo v knihovně není':'This place is not in the library',
'Co je na fotce':'What is in the picture','třeba pes na pláži':'for example dog on a beach','Přísnost':'Strictness','volně':'loose','středně':'medium','přísně':'strict',
'Hledání podle obsahu ještě není nainstalované, najdeš ho v Nastavení.':'Content search is not installed yet, you will find it in Settings.',
'Druh':'Kind','Fotky i videa':'Photos and videos','Jen fotky':'Photos only','Jen videa':'Videos only','Jen oblíbené':'Favorites only','Čí':'Whose','Všech':'Everyone\'s','Další podmínky':'Other conditions',
'Zadej aspoň jednu podmínku.':'Set at least one condition.','Počítám…':'Counting…','Teď sem patří {0}':'{0} match now','Název alba':'Album name',
'{0} nemá zadané narozeniny, věk nejde spočítat.':'{0} has no birthday set, so the age cannot be counted.','Někdo z pravidla už mezi lidmi není. Uprav pravidlo.':'Somebody in the rule is no longer among the people. Edit the rule.',
'Hledám podle obsahu…':'Searching by content…','Podle obsahu teď hledat nejde, chybí index nebo model.':'Searching by content is not possible now, the index or the model is missing.','Hledání podle obsahu se nepovedlo, za chvíli to zkusím znovu.':'Searching by content failed, I will try again in a while.',
'Pravidlo nejde přečíst, možná je z novější verze Studia.':'The rule cannot be read, it may come from a newer version of Studio.','Doplnit narozeniny':'Add the birthday',
'přibylo {0}':'{0} new','od minula přibylo {0}':'{0} new since last time','Nepatří sem':'Does not belong here','Vyřazeno z chytrého alba':'Removed from the smart album','Vrátit vyřazené ({0})':'Put back removed ({0})','Vyřazené fotky jsou zpátky':'Removed photos are back',
'Smazat chytré album {0}?':'Delete the smart album {0}?','Smaže se jen pravidlo. Fotky ani alba v Monumentu se nezmění.':'Only the rule is deleted. Photos and albums on the Monument stay as they are.','Smazat album':'Delete album','Chytré album je smazané':'Smart album deleted',
'Uložit do Monumentu':'Save to the Monument','Uložit do Monumentu jako album':'Save to the Monument as an album','Vznikne obyčejné album s tím, co v chytrém albu právě je ({0}). Samo se pak už nedoplňuje, tímhle tlačítkem ho ale můžeš kdykoli doplnit.':'This creates an ordinary album with what the smart album holds now ({0}). It does not update on its own, but this button can add what is missing at any time.',
'Album {0} už v Monumentu je. Přibude do něj {1}, nic se z něj neodebere.':'The album {0} already exists on the Monument. {1} will be added, nothing will be removed.','Doplnit album':'Add to album','Všechno už v albu je.':'Everything is already in the album.',
'Do tohohle alba zatím nic nepatří.':'Nothing belongs in this album yet.','Obal alba je nastavený':'Album cover set','Chytré album je uložené':'Smart album saved',
'spolu':'together','bez: {0}':'without: {0}','jen oni':'only them','někdo z: {0}':'any of: {0}','{0} nebo {1}':'{0} or {1}','kolem narozenin':'around the birthday','kolem {0}. narozenin':'around birthday no. {0}','od {0}':'from {0}','do {0}':'until {0}','jen fotky':'photos only','jen videa':'videos only','oblíbené':'favorites','není v albu':'not in an album','je v albu':'in an album','věk {0}':'age {0}','nejvýš {0}':'up to {0}','aspoň {0}':'at least {0}','Léto {0}':'Summer {0}','{0} spolu':'{0} together',
'Videa: {0}':'Videos: {0}','Studio tohohle člověka nezná':'Studio does not know this person','Neznámý člověk':'Unknown person',
'Chytré album s tímhle názvem už máš':'You already have a smart album with this name','Tohle chytré album už tu není':'This smart album is no longer here','Chybí název alba':'The album name is missing','Pravidlo je prázdné, patřila by do něj celá knihovna':'The rule is empty, the whole library would match',
'Soubor smart.json je poškozený, chytrá alba teď nejde načíst':'The file smart.json is damaged, smart albums cannot be loaded now','Věk od je vyšší než věk do':'The lower age is above the upper one','Datum od je pozdější než datum do':'The start date is after the end date','Víc chytrých alb už se sem nevejde':'There is no room for more smart albums'
});
document.head.insertAdjacentHTML('beforeend',`<style>
.sm h3{font-size:13px;margin:16px 0 6px}.sm .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:6px 0}
dialog .sm .row select,dialog .sm .row input:not([type=checkbox]){width:auto}dialog .sm .row input.age{width:58px;display:inline-block;font-size:inherit;color:inherit}
.sm .who{border:1px solid var(--line);border-radius:10px;padding:8px 10px;margin:6px 0}.sm .who b{flex:1;min-width:60px;overflow-wrap:anywhere}.sm .who .row{margin:0}.sm .who .row:first-child{flex-wrap:nowrap}dialog .sm .who .row:first-child select{min-width:0;flex:0 1 auto}.sm .who .row+.row{margin-top:6px}
.sm .two{display:grid;grid-template-columns:1fr 1fr;gap:8px}.sm .two label{font-size:12px;color:var(--dim)}
.sm .peek{display:grid;grid-template-columns:repeat(8,1fr);gap:4px;margin-top:8px}.sm .peek img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:5px;display:block}
.sm .foot{position:sticky;bottom:-18px;background:var(--panel);border-top:1px solid var(--line);margin:16px -18px -18px;padding:10px 18px 18px}.sm .foot p{margin:0}.sm .foot .btns{margin-top:10px}
.tile .fresh{color:var(--acc)}.smnote{margin:0 0 14px;max-width:760px}.smstart{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px}
</style>`);
(()=>{
let ALL=null,seq=0,bad=false,poll,freshOf=null;
const here=()=>ROUTE.v==='smart'||ROUTE.v==='smartalbum',cur=()=>ALL?.find(a=>a.id===ROUTE.id);
const call=p=>api('/api/smart',p);
const nameOf=i=>CAT.people.find(p=>p.id===i)?.name||t('Neznámý člověk');
const MO=[...Array(12)].map((_,m)=>new Intl.DateTimeFormat(LOC,{month:'short',timeZone:'UTC'}).format(new Date(Date.UTC(2026,m,1))));
const dmy=s=>new Intl.DateTimeFormat(LOC,{day:'numeric',month:'numeric',year:'numeric',timeZone:'UTC'}).format(new Date(s+'T00:00:00Z'));
/* ---- pravidlo slovy ---- */
function ageText(a){
  const lo=a.from,hi=a.to,years=(lo??0)%12===0&&(hi==null||(hi+1)%12===0),u=(n,hiEnd)=>years?unit(hiEnd?(n+1)/12-1:n/12,'years'):unit(n,'months');
  return hi==null?tf('aspoň {0}',u(lo||0)):lo==null?tf('nejvýš {0}',u(hi,true)):u(lo)===u(hi,true)?u(lo):years?`${lo/12}–${u(hi,true)}`:`${lo}–${u(hi)}`;
}
function text(r){
  const out=[],or=l=>l.map(nameOf).reduce((a,b)=>tf('{0} nebo {1}',a,b));
  const all=(r.all||[]).map(e=>Array.isArray(e)?or(e):nameOf(e)),ages=(r.ages||[]).slice();
  const who=all.map((n,k)=>{const e=r.all[k],at=ages.findIndex(a=>a.people.length===1&&a.people[0]===e);return at<0?n:`${n} (${ageText(ages.splice(at,1)[0])})`;}).concat(ages.map(a=>`${or(a.people)} (${ageText(a)})`));
  if(who.length)out.push(who.join(' + '));
  if(r.any)out.push(r.any.length>1?tf('někdo z: {0}',r.any.map(nameOf).join(', ')):nameOf(r.any[0]));
  if(r.only)out.push(t('jen oni'));if(r.not)out.push(tf('bez: {0}',r.not.map(nameOf).join(', ')));
  for(const b of r.birthdays||[])out.push(or(b.people)+' '+(b.n==null?t('kolem narozenin'):tf('kolem {0}. narozenin',b.n)));
  const y=r.from?.slice(0,4);
  if(r.from&&r.to&&r.from===y+'-01-01'&&r.to===y+'-12-31')out.push(y);
  else if(r.from&&r.to)out.push(`${dmy(r.from)} – ${dmy(r.to)}`);else if(r.from)out.push(tf('od {0}',dmy(r.from)));else if(r.to)out.push(tf('do {0}',dmy(r.to)));
  if(r.months)out.push(r.months.map(m=>MO[m-1]).join(', '));
  if(r.days)out.push(r.days.map(d=>{const [m,k]=d.split('-').map(Number);return LANG==='cs'?`${k}. ${m}.`:`${MO[m-1]} ${k}`;}).join(' – '));
  if(r.places)out.push(r.places.map(p=>p.n||p.c).join(', '));
  if(r.text)out.push(`„${r.text}“`);if(r.tags)out.push(r.tags.join(', '));
  if(r.cams)out.push(r.cams.map(i=>CAT.cameras.find(c=>c.id===i)?.name||'?').join(', '));
  if(r.kind)out.push(t(r.kind==='video'?'jen videa':'jen fotky'));if(r.fav)out.push(t('oblíbené'));if(r.album!=null)out.push(t(r.album?'je v albu':'není v albu'));
  if(r.user)out.push(CAT.users.find(u=>u.id===r.user)?.name||'?');
  return out.join(' · ');
}
const why=(a)=>({person:'Někdo z pravidla už mezi lidmi není. Uprav pravidlo.',ai:'Podle obsahu teď hledat nejde, chybí index nebo model.',content:'Hledám podle obsahu…',failed:'Hledání podle obsahu se nepovedlo, za chvíli to zkusím znovu.',rule:'Pravidlo nejde přečíst, možná je z novější verze Studia.'}[a.waiting]||'');
const reason=a=>a.waiting==='birth'?tf('{0} nemá zadané narozeniny, věk nejde spočítat.',a.unborn.map(nameOf).join(', ')):t(why(a));
/* ---- nacteni ---- */
async function load(){
  const n=++seq;clearTimeout(poll);
  try{const r=await call({do:'list'});if(n!==seq)return;ALL=r.albums;ALL.rev=REV;bad=false;}
  catch(e){if(n!==seq)return;bad=true;ALL=ALL||[];ALL.rev=REV;fail(e);}
  again();
}
function again(){
  clearTimeout(poll);if(!here())return;
  const busy=()=>!$('#viewer').hidden||SEL.size||document.hidden;       // pod rukama se seznam nemeni
  if(!busy()||!LIST.length){const sc=$('#photos').scrollTop,pg=$('#page').scrollTop;render();$('#photos').scrollTop=sc;$('#page').scrollTop=pg;}
  // obsah se pocita na pozadi, do te doby se na nej stranka pta
  clearTimeout(poll);if(ALL?.some(a=>a.waiting==='content')){const go=()=>{if(!here())return;if(busy())poll=setTimeout(go,3000);else load();};poll=setTimeout(go,3000);}
}
const need=()=>{if(need.on!==REV&&ALL?.rev!==REV){need.on=REV;load();}};
const put=a=>{if(!ALL)return;const k=ALL.findIndex(b=>b.id===a.id);if(k<0)ALL.push(a);else ALL[k]=a;};
async function change(p,done){
  try{const a=await call(p);seq++;if(p.do==='remove'){const rev=ALL.rev;ALL=ALL.filter(b=>b.id!==p.id);ALL.rev=rev;}else put(a);if(ALL?.rev!==REV||a.waiting==='content')load();if(done)toast(done);return a;}catch(e){fail(e);return null;}
}
/* ---- seznam ---- */
window.smartPage=()=>{
  freshOf=null;$('#title').textContent=t('Chytrá alba');need();
  $('#actions').append(button('Nové chytré album',()=>smartDlg({}),'acc'));
  const P=$('#page');if(!ALL){P.innerHTML=`<div class="empty">${t('Načítám chytrá alba…')}</div>`;return;}
  const intro=`<p class="muted smnote">${t('Chytré album je pravidlo, třeba kdo na fotkách je a kdy vznikly. Nové fotky do něj přibývají samy. Je jen ve Studiu, do Monumentu se nic nezapíše, dokud nedáš Uložit do Monumentu.')}</p>`;
  if(bad&&!ALL.length){P.innerHTML=`<div class="empty">${t('Chytrá alba se nepodařilo načíst.')}</div>`;P.firstChild.append(document.createElement('br'),button('Zkusit znovu',load));return;}
  const al=ALL.slice().sort((a,b)=>a.name.localeCompare(b.name,LOC,{numeric:true}));$('#sub').textContent=unit(al.length,'albums');
  if(!al.length){
    P.innerHTML=intro+`<p style="margin:0">${t('Zatím tu žádné není. Můžeš začít některým z nich:')}</p><div class="smstart"></div>`;
    for(const s of starts())P.lastChild.append(button(s.name,()=>smartDlg(s.rule,s.name)));
    return;
  }
  P.innerHTML=intro+'<div class="tiles wide"></div>';
  for(const a of al){
    const ids=scoped(a.ids),cover=scoped([a.cover])[0]||ids[0],b=document.createElement('button'),say=reason(a);b.className='tile';
    b.innerHTML=`<div class="ph">${cover?`<img alt="" loading="lazy" src="${img(cover)}">`:t('Prázdné')}</div><b>${esc(a.name)}</b><span>${items(ids.length)}${a.new?` · <span class="fresh">${tf('přibylo {0}',num(a.new))}</span>`:''}</span><br><span class="muted">${esc(text(a.rule))}</span>${say?`<br><span class="q">${esc(say)}</span>`:''}`;
    b.onclick=()=>{location.hash='smartalbum/'+a.id;};P.lastChild.append(b);
  }
};
/* Napady podle knihovny: dva lide, kteri jsou spolu nejcasteji, posledni leto a videa nejcastejsiho cloveka. */
function starts(){
  const out=[],two=new Map(),names=new Set(CAT.people.map(p=>p.id));
  OF.forEach(l=>{const p=[...new Set(l)].filter(i=>names.has(i)).sort((a,b)=>a-b);if(p.length<9)for(let i=0;i<p.length;i++)for(let j=i+1;j<p.length;j++){const k=p[i]+' '+p[j];two.set(k,(two.get(k)||0)+1);}});
  const pairs=[...two].sort((a,b)=>b[1]-a[1]).map(([k])=>k.split(' ').map(Number));
  if(pairs.length)out.push({name:tf('{0} spolu',pairs[0].map(nameOf).join(' + ')),rule:{all:pairs[0]}});
  const now=new Date(),y=now.getFullYear()-(now.getMonth()<5?1:0);
  out.push({name:tf('Léto {0}',y),rule:{from:`${y}-06-01`,to:`${y}-08-31`}});
  const vids=new Set(CAT.items.filter(i=>i.v).map(i=>i.id)),star=CAT.people.find(p=>p.ids.some(i=>vids.has(i)));if(star)out.push({name:tf('Videa: {0}',star.name),rule:{all:[star.id],kind:'video'}});
  return out;
}
/* ---- jedno album ---- */
window.smartOpen=()=>{
  need();const a=cur();
  if(ALL&&!a&&!bad){location.hash='smart';return;}
  $('#title').textContent=a?.name||t('Chytré album');if(!a)return;
  if(freshOf?.id!==a.id){       // kolik pribylo, se ukaze jednou, otevrenim je to videne
    freshOf={id:a.id,n:a.new};if(a.new)call({do:'open',id:a.id}).then(()=>{a.new=0;},quiet);
  }
  const act=$('#actions'),ids=scoped(a.ids);
  act.append(button('Upravit pravidlo',()=>smartDlg(a.rule,a.name,a.id),'acc'));
  if(a.ids.length)act.append(button('Uložit do Monumentu',()=>store(a)));
  if(ids.length)act.append(button('Export',()=>exportDlg(ids,a.name)));
  if(a.out)act.append(button(tf('Vrátit vyřazené ({0})',num(a.out)),()=>change({do:'back',id:a.id},'Vyřazené fotky jsou zpátky').then(r=>r&&render())));
  act.append(button('Smazat',()=>ask(tf('Smazat chytré album {0}?',a.name),t('Smaže se jen pravidlo. Fotky ani alba v Monumentu se nezmění.'),t('Smazat album'),()=>change({do:'remove',id:a.id},'Chytré album je smazané').then(r=>{if(r)location.hash='smart';}),true)));
};
window.smartList=()=>(cur()?.ids||[]).map(i=>BYID.get(i)).filter(Boolean);
window.smartEmpty=()=>{const a=cur();return !a?(bad?'Chytrá alba se nepodařilo načíst.':'Načítám chytrá alba…'):reason(a)||'Do tohohle alba zatím nic nepatří.';};
window.smartSub=()=>{
  const a=cur();if(!a)return;
  const s=$('#sub'),l=[text(a.rule)];if(freshOf?.n)l.push(tf('od minula přibylo {0}',num(freshOf.n)));if(a.waiting)l.push(reason(a));
  s.textContent+=' · '+l.join(' · ');
  if(a.waiting==='birth')s.append(' ',button('Doplnit narozeniny',()=>{location.hash='person/'+a.unborn[0];},'ghost'));
};
window.smartBar=(bar,ids)=>{
  const a=cur();if(!a)return;
  bar.append(button('Nepatří sem',()=>change({do:'out',id:a.id,ids}).then(r=>{if(!r)return;clearSel();render();toast('Vyřazeno z chytrého alba',{action:'Vrátit',run:()=>change({do:'back',id:a.id,ids}).then(r=>r&&here()&&render())});})));
  if(ids.length===1&&ids[0]!==a.cover)bar.append(button('Nastavit jako obal',()=>change({do:'cover',id:a.id,photo:ids[0]},'Obal alba je nastavený').then(r=>r&&clearSel())));
};
/* Jediny zapis do zarizeni, a jen po stisku a potvrzeni. */
function store(a){
  const ids=a.ids.filter(i=>BYID.has(i)),old=CAT.albums.find(b=>b.name===a.name&&(CAT.me==null||b.u==null||b.u===CAT.me)),go=id=>{if(id&&album(id))location.hash='album/'+id;};
  if(old){
    const fresh=ids.filter(i=>!old.ids.includes(i));if(!fresh.length){toast('Všechno už v albu je.');return go(old.id);}
    return ask(t('Uložit do Monumentu jako album'),tf('Album {0} už v Monumentu je. Přibude do něj {1}, nic se z něj neodebere.',a.name,items(fresh.length)),t('Doplnit album'),()=>op({op:'album_add',album:old.id,ids:fresh},tf('Přidáno do alba {0}',a.name)).then(()=>go(old.id),quiet));
  }
  ask(t('Uložit do Monumentu jako album'),tf('Vznikne obyčejné album s tím, co v chytrém albu právě je ({0}). Samo se pak už nedoplňuje, tímhle tlačítkem ho ale můžeš kdykoli doplnit.',items(ids.length)),t('Uložit do Monumentu'),()=>op({op:'album_create',name:a.name,ids},tf('Album {0} je vytvořené',a.name)).then(r=>go(r.album),quiet));
}
/* ---- uprava pravidla ---- */
function smartDlg(rule,name='',id=null){
  const R=JSON.parse(JSON.stringify(rule||{})),W=[];         // W = radky lidi; co v nich nejde vyjadrit, zustane v R a je videt jako dalsi podminka
  for(const e of R.all||[])if(!Array.isArray(e))W.push({id:e,role:'all'});
  for(const [k,role] of [['any','any'],['not','not']])for(const i of R[k]||[])if(!W.some(w=>w.id===i))W.push({id:i,role});
  R.all=(R.all||[]).filter(Array.isArray);delete R.any;delete R.not;
  R.ages=(R.ages||[]).filter(a=>{
    if(a.person!=null){a.people=[a.person];delete a.person;}
    if(a.people.length>1)return true;
    let w=W.find(w=>w.id===a.people[0]);if(w&&(w.role!=='all'||w.age))return true;
    if(!w)W.push(w={id:a.people[0],role:'all'});
    const years=(a.from??0)%12===0&&(a.to==null||(a.to+1)%12===0);w.age=true;w.years=years;w.from=a.from==null?'':years?a.from/12:a.from;w.to=a.to==null?'':years?(a.to+1)/12-1:a.to;return false;});
  const people=CAT.people.slice().sort((a,b)=>a.name.localeCompare(b.name,LOC)),places=new Map();
  for(const p of CAT.places){places.set(p.c,{c:p.c,n:null});places.set(p.n+', '+p.c,{c:p.c,n:p.n});}
  const us=CAT.users.filter(u=>u.has),sel=(k,l,v)=>`<select data-k="${k}" aria-label="${esc(t(l[0]))}">${l.slice(1).map(([x,n])=>`<option value="${x}"${String(x)===String(v??'')?' selected':''}>${esc(t(n))}</option>`).join('')}</select>`;
  openDlg(`<form class="sm"><h2>${t(id?'Upravit pravidlo':'Nové chytré album')}</h2><input id="smName" maxlength="100" aria-label="${t('Název alba')}" placeholder="${t('Název alba')}" value="${esc(name)}">
<h3>${t('Kdo na fotkách je')}</h3><div id="smWho"></div><select id="smAdd" aria-label="${t('Přidat člověka')}"></select><label class="check" id="smOnly" style="margin-top:8px"><input type="checkbox"${R.only?' checked':''}> <span>${t('Nikdo jiný pojmenovaný')}</span></label>
<h3>${t('Kdy')}</h3><div class="two"><label>${t('Od')}<input type="date" data-k="from" value="${R.from||''}"></label><label>${t('Do')}<input type="date" data-k="to" value="${R.to||''}"></label></div><p class="muted" style="margin:8px 0 6px;font-size:12px">${t('Jen v těchhle měsících, v kterémkoli roce')}</p><div class="opts" id="smMon"></div>
<h3>${t('Kde')}</h3><div class="opts" id="smPl"></div><input id="smPlace" list="smPlaces" aria-label="${t('Přidat místo nebo zemi')}" placeholder="${t('Přidat místo nebo zemi')}" style="margin-top:6px"><datalist id="smPlaces">${[...places.keys()].sort((a,b)=>a.localeCompare(b,LOC)).map(k=>`<option value="${esc(k)}">`).join('')}</datalist>
<h3>${t('Co je na fotce')}</h3><div class="row"><input data-k="text" maxlength="300" style="flex:1;min-width:180px" aria-label="${t('Co je na fotce')}" placeholder="${t('třeba pes na pláži')}" value="${esc(R.text||'')}">${sel('strict',['Přísnost',[1,'volně'],[2,'středně'],[3,'přísně']],R.strict||2)}</div>${aiOn()?'':`<p class="muted" style="margin:0;font-size:12px">${t('Hledání podle obsahu ještě není nainstalované, najdeš ho v Nastavení.')}</p>`}
<h3>${t('Druh')}</h3><div class="row">${sel('kind',['Druh',['','Fotky i videa'],['photo','Jen fotky'],['video','Jen videa']],R.kind)}${us.length>1?`<label class="muted">${t('Čí')} <select data-k="user"><option value="">${t('Všech')}</option>${us.map(u=>`<option value="${u.id}"${u.id===R.user?' selected':''}>${esc(u.name||tf('Uživatel {0}',u.id))}</option>`).join('')}</select></label>`:''}<label class="check"><input type="checkbox" id="smFav"${R.fav?' checked':''}> <span>${t('Jen oblíbené')}</span></label></div>
<div id="smMore"></div><div class="foot"><p id="smN" role="status"></p><div class="peek" id="smPeek"></div>
<div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button class="acc" id="smOk">${t('Uložit')}</button></div></div></form>`);
  const form=dlg.querySelector('form'),alive=()=>dlg.open&&form.isConnected;
  const collect=()=>{
    const r=JSON.parse(JSON.stringify(R)),of=role=>W.filter(w=>w.role===role).map(w=>w.id);
    r.all=[...of('all'),...(r.all||[])];r.any=of('any');r.not=of('not');r.only=$('#smOnly input').checked;
    for(const w of W)if(w.role==='all'&&(w.from!==''&&w.from!=null||w.to!==''&&w.to!=null)){
      const n=v=>v===''||v==null?null:Math.round(+v),lo=n(w.from),hi=n(w.to);r.ages.push({people:[w.id],from:lo==null?null:w.years===false?lo:lo*12,to:hi==null?null:w.years===false?hi:hi*12+11});}
    for(const e of form.querySelectorAll('[data-k]')){const k=e.dataset.k;delete r[k];if(e.value)r[k]=['strict','user'].includes(k)?+e.value:e.value.trim();}
    if(r.text)r.lang=rule.text===r.text&&rule.lang||LANG;else{delete r.text;delete r.strict;delete r.lang;}
    delete r.fav;if($('#smFav').checked)r.fav=true;else if(R.fav===false)r.fav=false;
    for(const k in r)if(Array.isArray(r[k])&&!r[k].length||r[k]===false&&k==='only')delete r[k];
    return r;
  };
  let n=0,timer;
  const empty=r=>!Object.keys(r).some(k=>!['only','strict','lang'].includes(k));
  const peek=(wait=400)=>{clearTimeout(timer);const k=++n;if(wait)$('#smN').textContent=t('Počítám…');timer=setTimeout(async()=>{
    const r=collect();if(!alive())return;
    if(empty(r)){$('#smN').textContent=t('Zadej aspoň jednu podmínku.');$('#smPeek').innerHTML='';return;}
    try{
      const g=await call({do:'try',rule:r});if(k!==n||!alive())return;
      $('#smN').textContent=tf('Teď sem patří {0}',items(g.ids.length))+(g.waiting?'. '+reason(g):'');
      $('#smPeek').innerHTML=g.ids.filter((_,i)=>i%Math.max(1,Math.floor(g.ids.length/8))===0).slice(0,8).map(i=>`<img alt="" src="${img(i)}">`).join('');
      if(g.waiting==='content')peek2(k);
    }catch(e){if(k===n&&alive()){$('#smN').textContent=t(e.message);$('#smPeek').innerHTML='';}}
  },wait);};
  const peek2=k=>setTimeout(()=>{if(k===n&&alive())peek(0);},2000);
  const whoUi=()=>{
    const box=$('#smWho');box.innerHTML='';
    for(const w of W){
      const d=document.createElement('div'),nm=nameOf(w.id);d.className='who';
      d.innerHTML=`<div class="row"><b>${esc(nm)}</b><select aria-label="${esc(tf('Jakou roli má {0}',nm))}">${[['all','musí na fotce být'],['any','stačí někdo z nich'],['not','nesmí na fotce být']].map(([v,l])=>`<option value="${v}"${w.role===v?' selected':''}>${t(l)}</option>`).join('')}</select></div>`;
      const x=button('✕',()=>{W.splice(W.indexOf(w),1);whoUi();peek();},'ghost');x.type='button';x.setAttribute('aria-label',tf('Odebrat {0}',nm));d.firstChild.append(x);
      d.querySelector('select').onchange=e=>{w.role=e.target.value;whoUi();peek();};
      if(w.role==='all'){
        const a=document.createElement('div');a.className='row muted';
        a.innerHTML=`${t('věk od')} <input class="age" type="number" min="0" max="150" value="${w.from??''}" aria-label="${t('Věk od')}"> ${t('do')} <input class="age" type="number" min="0" max="150" value="${w.to??''}" aria-label="${t('Věk do')}"> <select aria-label="${t('Jednotka věku')}"><option value="y">${t('roky')}</option><option value="m"${w.years===false?' selected':''}>${t('měsíce')}</option></select>`;
        const [f,g]=a.querySelectorAll('input');f.oninput=()=>{w.from=f.value;peek();};g.oninput=()=>{w.to=g.value;peek();};a.querySelector('select').onchange=e=>{w.years=e.target.value==='y';peek();};d.append(a);
      }
      box.append(d);
    }
    const s=$('#smAdd');s.innerHTML=`<option value="">${t('Přidat člověka…')}</option>`+people.filter(p=>!W.some(w=>w.id===p.id)).map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('');
    $('#smOnly').hidden=!W.some(w=>w.role!=='not')&&!R.all.length;
  };
  $('#smAdd').onchange=e=>{if(e.target.value){W.push({id:+e.target.value,role:W.length&&W.every(w=>w.role==='any')?'any':'all'});whoUi();peek();$('#smAdd').focus();}};
  const monUi=()=>{const box=$('#smMon');box.innerHTML='';MO.forEach((m,k)=>{const on=(R.months||[]).includes(k+1),b=button(m,()=>{R.months=on?R.months.filter(x=>x!==k+1):(R.months||[]).concat(k+1).sort((a,b)=>a-b);monUi();peek();box.children[k].focus();});b.type='button';b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);box.append(b);});};
  const chips=(box,list,label,drop)=>{box.innerHTML='';for(const x of list){const b=button(label(x)+' ✕',()=>{drop(x);peek();});b.type='button';b.className='on';b.setAttribute('aria-label',tf('Odebrat {0}',label(x)));box.append(b);}};
  const plUi=()=>chips($('#smPl'),R.places||[],p=>p.n?p.n+', '+p.c:p.c,p=>{R.places=R.places.filter(x=>x!==p);plUi();});
  const find=v=>places.get(v)||[...places].find(([k])=>plain(k)===plain(v))?.[1]||[...places].find(([k,p])=>p.n&&plain(p.n)===plain(v))?.[1];
  const addPlace=()=>{const e=$('#smPlace'),v=e.value.trim();if(!v)return true;const p=find(v);if(!p){toast('Tohle místo v knihovně není');return false;}e.value='';if(!(R.places||[]).some(x=>x.c===p.c&&x.n===p.n))R.places=(R.places||[]).concat(p);plUi();peek();return true;};
  $('#smPlace').onchange=addPlace;$('#smPlace').oninput=e=>{if(places.has(e.target.value)&&e.inputType!=='insertText')addPlace();};
  const moreUi=()=>{
    const l=[...R.all.map(e=>['all',e,{all:[e]}]),...R.ages.map(a=>['ages',a,{ages:[a]}]),...(R.birthdays||[]).map(b=>['birthdays',b,{birthdays:[b]}]),...(R.tags||[]).map(x=>['tags',x,{tags:[x]}]),...(R.cams||[]).map(x=>['cams',x,{cams:[x]}])];
    if(R.days)l.push(['days',null,{days:R.days}]);if(R.album!=null)l.push(['album',null,{album:R.album}]);
    const box=$('#smMore');box.innerHTML=l.length?`<h3>${t('Další podmínky')}</h3><div class="opts"></div>`:'';
    if(l.length)chips(box.lastChild,l,x=>text(x[2]),([k,v])=>{if(v===null)delete R[k];else R[k]=R[k].filter(x=>x!==v);moreUi();whoUi();});
  };
  whoUi();monUi();plUi();moreUi();
  $('#smOnly input').onchange=$('#smFav').onchange=()=>peek();
  // popis se hleda na karte, proto az po dopsani
  form.querySelectorAll('[data-k]').forEach(e=>{e.onchange=()=>peek();});
  form.onkeydown=e=>{if(e.key==='Enter'&&(e.target.id==='smPlace'||e.target.dataset.k==='text')){e.preventDefault();e.target.id==='smPlace'?addPlace():peek();}};
  form.onsubmit=async e=>{
    e.preventDefault();if(!addPlace())return;
    const r=collect();if(empty(r)){toast('Zadej aspoň jednu podmínku.');return;}
    const ok=$('#smOk');ok.disabled=true;
    const a=await change(Object.assign({do:'save',name:$('#smName').value.trim()||text(r).slice(0,100),rule:r},id?{id}:{}),'Chytré album je uložené');
    if(!a){if(alive())ok.disabled=false;return;}
    if(alive())dlg.close();
    if(ROUTE.v==='smartalbum'&&ROUTE.id===a.id)again();else location.hash='smartalbum/'+a.id;
  };
  peek(1);if(!id&&!name)$('#smName').focus();
}
window.smartNew=smartDlg;
/* ---- z filtru knihovny ---- */
function fromFilter(){
  const r={};if(F.box||F.is.some(k=>!['fav','noalbum'].includes(k)))return null;       // tohle pravidlo neumi
  if(F.people.length){if(F.people.some(i=>!CAT.people.some(p=>p.id===i)))return null;r[F.any&&F.people.length>1?'any':'all']=F.people.slice();}
  if(F.places.length)r.places=F.places.map(i=>({c:CAT.places[i].c,n:CAT.places[i].n}));else if(F.country)r.places=[{c:F.country,n:null}];
  for(const k of ['from','to'])if(F[k])r[k]=F[k];
  if(F.cams.length)r.cams=F.cams.slice();if(F.tags.length)r.tags=F.tags.map(nameOfTag);
  if(F.is.includes('fav'))r.fav=true;if(F.is.includes('noalbum'))r.album=false;
  const u=F.user||PREF.user;if(u)r.user=+u;if(PREF.fType)r.kind=PREF.fType==='v'?'video':'photo';
  const q=$('#q').value.trim();if(HITS&&q){if(!aiOn())return null;r.text=q;r.lang=LANG;}
  return r;
}
const nameOfTag=i=>CAT.tags.find(x=>x.id===i)?.name;
window.smartOffer=head=>{const r=fromFilter();if(r)head.append(button('Uložit jako chytré album',()=>smartDlg(r)));};
if(CAT&&here())render();
})();
"""
