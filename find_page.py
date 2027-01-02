# -*- coding: utf-8 -*-
"""Hledani vetou: pruh s tim, jak Studio dotaz pochopilo, a prezdivky lidi. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'Hledám':'Searching for','kdokoli':'anybody','nebo':'or','bez {0}':'without {0}','{0}: {1}':'{0}: {1}','{0} narozeniny':'birthday no. {0}','pod {0}':'under {0}','od {0} výš':'{0} and older','{0} až {1}':'{0} to {1}',
'na fotce: {0}':'in the photo: {0}','jen videa':'videos only','oblíbené':'favorites','Odebrat':'Remove','Změnit':'Change',
'Kdo je „{0}“?':'Who is “{0}”?','Myslíš {0}?':'Do you mean {0}?','Podle jména jsem odhadl: {0}':'Guessed from the name: {0}',
'{0}: chybí narozeniny, věk se proto nebere v úvahu.':'{0}: no birthday entered, so the age is ignored.','Narozeniny zatím nemá zadané nikdo, věk se proto nebere v úvahu.':'Nobody has a birthday entered yet, so the age is ignored.','Doplnit narozeniny':'Add the birthday',
'Uložit jako chytré album':'Save as a smart album','Možná taky':'Maybe these too','Ostatní bez „{0}“':'The rest, without “{0}”',
'Koho hledáš?':'Who are you looking for?','Najít člověka':'Find a person','Hledat to jako slovo':'Search for it as a word','Zrušit':'Cancel','Hledat':'Search',
'Kolik mu/jí bylo?':'How old were they?','Od':'From','Do':'To','roky':'years','měsíce':'months','U koho':'Whose age','Stačí vyplnit jedno z polí.':'Filling in one of the fields is enough.',
'Studio si to zapamatuje jako přezdívku. Když ji dáš víc lidem, hledá kteréhokoli z nich.':'Studio will remember it as a nickname. If more people have the same one, it searches for any of them.',
'Přezdívky':'Nicknames','Přezdívky: {0}':'Nicknames: {0}','Jak ho/ji při hledání nazýváš? Třeba dcera, Áňa. Odděluj čárkou.':'What do you call them when searching? For example daughter, Annie. Separate with commas.',
'Domácké podoby jmen (Anička, Honza) a skloňování Studio zná samo. Přezdívky zůstávají v tomhle počítači a ve spárovaných telefonech.':'Studio knows common Czech short forms and declension by itself. Nicknames stay on this computer and on paired phones.','Přezdívky jsou uložené':'The nicknames are saved','Uložit':'Save',
'Neplatná přezdívka':'Invalid nickname','Soubor nicks.json je poškozený, přezdívky teď nejde uložit':'The file nicks.json is damaged, nicknames cannot be saved now'
});
document.head.insertAdjacentHTML('beforeend',`<style>
#askBar{flex:none;display:flex;gap:6px;flex-wrap:wrap;align-items:center;padding:8px 16px;border-bottom:1px solid var(--line);font-size:13px}#askBar[hidden]{display:none}
#askBar .pt{display:inline-flex;border:1px solid var(--line);border-radius:99px;overflow:hidden;background:var(--panel)}#askBar .pt.off{opacity:.55}#askBar .pt.off button:first-child{text-decoration:line-through}
#askBar .pt button{border:0;background:none;padding:3px 4px 3px 11px;font-size:13px}#askBar .pt button+button{padding:3px 10px 3px 5px;color:var(--dim)}#askBar .pt button:hover{background:var(--line)}
#askBar .hint{border-radius:99px;border-style:dashed;padding:3px 11px;font-size:13px}#askBar .say{flex-basis:100%;color:var(--dim)}#askBar .say button{padding:1px 8px;font-size:12px;margin-left:6px}
.askPick{max-height:45vh;overflow:auto}.askAge{display:grid;grid-template-columns:1fr 1fr 1fr;gap:10px}.askAge input,.askAge select{width:100%}
@media(max-width:760px){.askAge{grid-template-columns:1fr 1fr}}
</style>`);
(()=>{
let GOT=null;                       // posledni odpoved Studia na dotaz, ke kteremu patri pruh
const bar=document.createElement('div');bar.id='askBar';bar.hidden=true;bar.setAttribute('role','group');bar.setAttribute('aria-label',t('Hledám'));$('#chips').before(bar);
const box=$('#q'),called=id=>who(id)?.name||'?',either=ids=>ids.map(called).join(' '+t('nebo')+' ');
const MNAME=new Intl.DateTimeFormat(LOC,{month:'long',timeZone:'UTC'}),MDAY=new Intl.DateTimeFormat(LOC,{day:'numeric',month:'numeric',timeZone:'UTC'}),YM=new Intl.DateTimeFormat(LOC,{month:'long',year:'numeric',timeZone:'UTC'}),FULL=new Intl.DateTimeFormat(LOC,{dateStyle:'medium',timeZone:'UTC'});

/* ---- hledani ---- */
/* Nejdriv se ukaze, co je hned, podoba obrazu dobehne. Dotaz, kde neni clovek, vek, obdobi ani misto, hleda Studio postaru. */
async function run(q,seq,keep){
  const live=()=>seq===qSeq;
  const d=q?await api('/api/find?q='+encodeURIComponent(q)):null;if(!live())return;
  const top=()=>{if(!keep)$('#photos').scrollTop=0;};
  GOT=d;
  if(!d||!d.parts.length){
    const r=q?new Set((await api('/api/search?q='+encodeURIComponent(q))).ids):null;if(!live())return;
    HITS=r;FOUND=null;top();aiShow();draw();if(q)await aiFind(q,seq);return;
  }
  if(!d.content){HITS=new Set(d.ids);FOUND=null;top();aiShow();draw();return;}
  HITS=new Set(d.named.concat(d.text.map(r=>r.id),d.speech.map(r=>r.id)));top();
  if(ROUTE.v==='cleanup'){FOUND=null;aiShow();draw();return;}
  FOUND={smart:d,years:[],text:d.text,speech:d.speech,look:[],weak:[],wait:AI.installed};aiShow();draw();
  if(!AI.installed)return;
  try{const r=await api('/api/find_look?lang='+LANG+'&q='+encodeURIComponent(q));if(live()){FOUND.look=r.hits;FOUND.weak=r.weak;}}catch(e){if(live())fail(e);}
  if(live()){FOUND.wait=false;aiShow();}
}
let timer;
const start=(keep)=>{clearTimeout(timer);clearTimeout(qTimer);const q=box.value.trim(),seq=++qSeq;return run(q,seq,keep).catch(e=>{if(seq===qSeq)fail(e);});};
box.oninput=()=>{clearTimeout(timer);timer=setTimeout(start,250);};
/* Katalog se zmenil: stejny dotaz znovu, bez skoku na zacatek. */
window.findAgain=()=>{if(!GOT?.parts.length)return false;start(true);return true;};
window.findBar=()=>{if(!box.value)GOT=null;draw();};
/* Vek v nadpisech dnu, kdyz se hleda jediny clovek. */
window.findAge=s=>{const p=GOT&&HITS&&!FOUND?GOT.parts.filter(p=>p.kind==='person'&&!p.not):[];return p.length===1&&p[0].ids.length===1?window.ageHtml?.(p[0].ids[0],s):'';};
const sectionsPlain=aiSections;
aiSections=(all,named)=>{
  if(!FOUND.smart)return sectionsPlain(all,named);
  const d=FOUND.smart,ok=new Map(all.map(i=>[i.id,i])),seen=new Set(),out=[];HIT.clear();
  const add=(title,rows)=>{const list=[];for(const r of rows){const i=ok.get(r.id);if(i&&!seen.has(r.id)){seen.add(r.id);list.push(i);if(r.x||r.t>0)HIT.set(r.id,r);}}if(list.length)out.push({title,list});};
  const look=l=>l.map(([id,,at])=>({id,t:at}));
  add(t('Název, místo, lidé'),d.named.map(id=>({id})));add(t('Text na fotce'),d.text);add(t('Zaznělo ve videu'),d.speech);
  add(t('Nejpodobnější podle obrazu'),look(FOUND.look));add(t('Možná taky'),look(FOUND.weak));
  if(!out.length&&!FOUND.wait)add(tf('Ostatní bez „{0}“',d.content),d.ids.map(id=>({id})));
  return out;
};

/* ---- pruh ---- */
const ageText=(m,end)=>{const k=end?m+1:m;return k%12?unit(k,'months'):unit(k/12,'years');};
function age(p){
  if(p.to==null)return tf('od {0} výš',ageText(p.from));
  if(!p.from)return tf('pod {0}',ageText(p.to,true));
  if(p.to===p.from||p.to===p.from+11&&p.from%12===0)return ageText(p.from);
  const whole=p.from%12===0&&p.to%12===11;
  return tf('{0} až {1}',num(whole?p.from/12:p.from),whole?ageText(p.to-11):unit(p.to,'months'));
}
const at=s=>new Date(s+'T00:00:00Z');
function when(p){
  if(p.months)return p.months.map(m=>MNAME.format(new Date(Date.UTC(2024,m-1,1)))).join(', ');
  if(p.days){const [a,b]=p.days.map(d=>MDAY.format(at('2024-'+d)));return a===b?a:a+' – '+b;}
  const [a,b]=[p.from,p.to];
  if(!a||!b)return a?tf('od {0}',dm(a)):tf('do {0}',dm(b));
  if(a===b)return FULL.format(at(a));
  if(a.endsWith('-01-01')&&b.endsWith('-12-31'))return a.slice(0,4)===b.slice(0,4)?a.slice(0,4):a.slice(0,4)+'–'+b.slice(0,4);
  return a.slice(0,7)===b.slice(0,7)&&a.endsWith('-01')?YM.format(at(a)):FULL.format(at(a))+' – '+FULL.format(at(b));
}
function label(p){
  if(p.kind==='person')return p.not?tf('bez {0}',either(p.ids)):either(p.ids);
  if(p.kind==='age'||p.kind==='birthday'){
    const a=p.kind==='age'?age(p):tf('{0} narozeniny',p.n+(LANG==='cs'?'.':'')),many=GOT.parts.filter(x=>x.kind==='person'&&!x.not).length>1;
    return p.of==null||many?tf('{0}: {1}',p.of==null?t('kdokoli'):either(GOT.parts[p.of].ids),a):a;
  }
  return p.kind==='date'?when(p):p.kind==='place'?p.name:p.kind==='type'?t('jen videa'):t('oblíbené');
}
/* Dotaz zustava jedina pravda: kazda zmena v pruhu prepise text v policku a hleda se znovu. */
const cut=(a,b,put='')=>{const c=[...GOT.q];return (c.slice(0,a).join('')+' '+put+' '+c.slice(b).join('')).replace(/\s+/g,' ').trim();};
const say=q=>{box.value=q;box.focus();start();};
function draw(){
  bar.innerHTML='';const d=GOT;bar.hidden=!d||!isPhotos()||ROUTE.v==='trash'||!CAT||!d.parts.length&&!d.hints.length;if(bar.hidden)return;
  if(d.parts.length){
    for(const p of d.parts){
      const c=document.createElement('span'),b=button(label(p),()=>edit(p)),x=button('✕',()=>say(cut(...p.at)));
      c.className='pt'+(p.people&&!p.people.length?' off':'');b.title=t('Změnit');x.title=t('Odebrat');x.setAttribute('aria-label',t('Odebrat')+': '+b.textContent);c.append(b,x);bar.append(c);
    }
    if(d.content){const c=document.createElement('span'),b=button(tf('na fotce: {0}',d.content),()=>box.focus());c.className='pt';
      c.append(b,button('✕',()=>{const q=[...d.q];say(d.parts.map(p=>q.slice(...p.at).join('')).join(' '));}));c.lastChild.title=t('Odebrat');c.lastChild.setAttribute('aria-label',t('Odebrat')+': '+b.textContent);bar.append(c);}
  }
  for(const h of d.hints)bar.append(h.kind==='role'?button(tf('Kdo je „{0}“?',[...d.q].slice(...h.at).join('')),()=>nameRole(h),'hint'):button(tf('Myslíš {0}?',either(h.ids)),()=>say(cut(...h.at,called(h.ids[0]))),'hint'));
  if(d.rule&&window.smartNew)bar.append(button('Uložit jako chytré album',()=>smartNew(Object.assign({},d.rule,d.content?{lang:LANG}:{}),d.q),'hint'));
  const note=(text,...more)=>{const e=document.createElement('div');e.className='say';e.append(text,...more);bar.append(e);};
  for(const p of d.parts){
    if(p.guess)note(tf('Podle jména jsem odhadl: {0}',either(p.ids)));
    if(p.unborn?.length){const miss=p.unborn.slice(0,3);note(tf('{0}: chybí narozeniny, věk se proto nebere v úvahu.',miss.map(called).join(', ')),...(window.bornDlg?miss.map(id=>button(t('Doplnit narozeniny')+(miss.length>1?': '+called(id):''),()=>bornDlg(who(id)))):[]));}
    else if(p.people&&!p.people.length)note(t('Narozeniny zatím nemá zadané nikdo, věk se proto nebere v úvahu.'));
  }
}

/* ---- zmeny ---- */
function pick(title,text,first,go,extra){
  openDlg(`<h2>${esc(title)}</h2>${text?`<p>${esc(text)}</p>`:''}<input id="askWho" placeholder="${t('Najít člověka')}" aria-label="${t('Najít člověka')}"><div class="opts askPick" style="margin-top:10px"></div><div class="btns"></div>`);
  const list=dlg.querySelector('.askPick'),people=CAT.people.slice().sort((a,b)=>first.includes(b.id)-first.includes(a.id)||b.ids.length-a.ids.length);
  const fill=()=>{list.innerHTML='';const q=plain($('#askWho').value);people.filter(p=>plain(p.name).includes(q)).slice(0,60).forEach(p=>{const b=button('',()=>{dlg.close();go(p);},first.includes(p.id)?'acc':'');b.textContent=p.name;list.append(b);});};
  $('#askWho').oninput=fill;fill();
  const foot=dlg.querySelector('.btns');if(extra)foot.append(extra);foot.append(button(t('Zrušit'),()=>dlg.close()));
}
function edit(p){
  if(p.kind==='person')return pick(t('Koho hledáš?'),'',p.ids.concat(p.alts),x=>say(cut(...p.word,x.name)),button(t('Hledat to jako slovo'),()=>{dlg.close();say(cut(...p.word,'"'+[...GOT.q].slice(...p.word).join('').replace(/"/g,'')+'"'));}));
  if(p.kind==='age')return ageDlg(p);
  const c=[...GOT.q],from=c.slice(0,p.at[0]).join('').length;box.value=GOT.q;box.focus();box.setSelectionRange(from,from+c.slice(...p.at).join('').length);
}
function ageDlg(p){
  const persons=GOT.parts.map((x,n)=>[x,n]).filter(([x])=>x.kind==='person'&&!x.not),months=p.from%12!==0||p.to!=null&&p.to%12!==11,k=months?1:12;
  openDlg(`<form><h2>${t('Kolik mu/jí bylo?')}</h2><div class="askAge"><label>${t('Od')}<input type="number" id="ageA" min="0" max="120" value="${p.from?p.from/k:''}"></label><label>${t('Do')}<input type="number" id="ageB" min="0" max="120" value="${p.to==null?'':Math.floor(p.to/k)}"></label>
    <label>&nbsp;<select id="ageU" aria-label="${t('roky')} / ${t('měsíce')}"><option value="r">${t('roky')}</option><option value="m"${months?' selected':''}>${t('měsíce')}</option></select></label></div>
    ${persons.length>1?`<label style="display:block;margin-top:10px">${t('U koho')}<select id="ageW">${persons.map(([x,n])=>`<option value="${n}"${n===p.of?' selected':''}>${esc(either(x.ids))}</option>`).join('')}</select></label>`:''}
    <p>${t('Stačí vyplnit jedno z polí.')}</p><div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button class="acc">${t('Hledat')}</button></div></form>`);
  dlg.querySelector('form').onsubmit=e=>{
    e.preventDefault();let a=$('#ageA').value,b=$('#ageB').value;if(a===''&&b==='')return;
    const u=$('#ageU').value==='r';if(a!==''&&b!==''&&+a>+b)[a,b]=[b,a];
    // Studio cte cesky, at je stranka v kterekoli reci
    const text=a===b?(u?`ve věku ${a} let`:`ve věku ${a} měsíců`):b===''?(u?`od ${a} let`:`od ${a} měsíců`):`od ${a||0} do ${b} ${u?'let':'měsíců'}`;
    const w=$('#ageW')&&GOT.parts[+$('#ageW').value];dlg.close();
    if(!w||GOT.parts.indexOf(w)===p.of)return say(cut(...p.at,text));
    // vek patri cloveku, za kterym stoji
    const c=[...GOT.q],gap=' '.repeat(p.at[1]-p.at[0]),q=[...c.slice(0,p.at[0]),...gap,...c.slice(p.at[1])];
    say((q.slice(0,w.word[1]).join('')+' '+text+' '+q.slice(w.word[1]).join('')).replace(/\s+/g,' ').trim());
  };
}
function nameRole(h){
  const word=[...GOT.q].slice(...h.at).join('');
  pick(tf('Kdo je „{0}“?',word),t('Studio si to zapamatuje jako přezdívku. Když ji dáš víc lidem, hledá kteréhokoli z nich.'),[],async p=>{try{await api('/api/nicks',{person:p.id,nicks:[h.word],more:true});start();}catch(e){fail(e);}});
}

/* ---- prezdivky na strance cloveka ---- */
const personPlain=window.agePerson;
window.agePerson=(act,p)=>{personPlain?.(act,p);act.append(button('Přezdívky',()=>nicksDlg(p)));};
async function nicksDlg(p){
  let have;try{have=(await api('/api/nicks')).nicks[p.id]||[];}catch(e){return fail(e);}
  openDlg(`<form><h2>${esc(tf('Přezdívky: {0}',p.name))}</h2><p>${t('Jak ho/ji při hledání nazýváš? Třeba dcera, Áňa. Odděluj čárkou.')}</p><input id="nkList" maxlength="400" aria-label="${t('Přezdívky')}" value="${esc(have.join(', '))}">
    <p style="font-size:12px">${t('Domácké podoby jmen (Anička, Honza) a skloňování Studio zná samo. Přezdívky zůstávají v tomhle počítači a ve spárovaných telefonech.')}</p><div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button class="acc">${t('Uložit')}</button></div></form>`);
  dlg.querySelector('form').onsubmit=async e=>{e.preventDefault();const nicks=$('#nkList').value.split(',').map(x=>x.trim()).filter(Boolean);dlg.close();try{await api('/api/nicks',{person:p.id,nicks});toast('Přezdívky jsou uložené');}catch(e){fail(e);}};
}
draw();if(ROUTE.v==='person'&&CAT)render();
})();
"""
