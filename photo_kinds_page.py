# -*- coding: utf-8 -*-
"""Zalozka Uklidu Maluvky, WhatsApp, bez lidi. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, num...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Malůvky, WhatsApp, bez lidí':'Drawings, WhatsApp, no people','Co to je':'What it is','Kdo na tom je':'Who is in it',
'Cokoli':'Anything','Malůvky a kresby':'Drawings and paintings','Obrázky s textem, přání, plakáty':'Pictures with text, greetings, posters','Obrazovky (snímky i fotky)':'Screens (screenshots and photos)',
'Doklady, účtenky, papíry':'Documents, receipts, papers','Prázdné a jednobarevné':'Blank and single-color','Z WhatsAppu':'From WhatsApp','Fotky bez údajů o foťáku':'Photos without camera data',
'Kdokoli i nikdo':'Anyone or no one','Nikdo, koho mám pojmenovaného':'No one I have named','Úplně bez obličeje':'No face at all','Obličej, který nemá jméno':'A face without a name',
'Hledám, co by šlo vytřídit':'Looking for things to sort out','Rozpoznávám, co na fotkách je. Trvá to chvilku.':'Recognizing what is in the photos. This takes a moment.','Zkusit znovu':'Try again',
'Rozpoznávání nečekaně skončilo':'Recognition ended unexpectedly',
'Bez hledání podle obsahu nejde poznat, co na fotce je. Fungují jen WhatsApp, údaje o foťáku a lidé.':'Without content search it is not possible to tell what is in a photo. Only WhatsApp, camera data and people work.',
'Obsah ještě není známý u položek: {0}. V těchhle skupinách zatím chybí.':'The content is not known yet for {0} items. They are missing from these groups for now.','Otevřít nastavení':'Open settings',
'Je to jen odhad, projdi je, než něco smažeš. Můžou tu být i malůvky na památku.':'This is only a guess, look through them before you delete anything. Some drawings may be keepsakes.',
'Patří sem i krajiny, výlety, jídlo a lidé zády, nejsou to samé zbytečnosti. Videa tu nejsou, v těch Monument obličeje nehledá.':'This also holds landscapes, trips, food and people from behind, so it is not all junk. Videos are not here, the Monument does not look for faces in them.',
'Jsou tu i fotky blízkých, které ti někdo poslal.':'This also holds photos of family and friends that someone sent you.',
'Vyber nahoře, co hledáš, nebo kdo na tom nemá být.':'Choose above what you are looking for, or who should not be in it.',
'Nic takového tu není. Zkus jinou volbu nebo období.':'There is nothing like that here. Try another choice or period.'
});
const KKINDS=[['','Cokoli'],['draw','Malůvky a kresby'],['graphic','Obrázky s textem, přání, plakáty'],['screen','Obrazovky (snímky i fotky)'],['doc','Doklady, účtenky, papíry'],['blank','Prázdné a jednobarevné'],['wa','Z WhatsAppu'],['plain','Fotky bez údajů o foťáku']];
const KPEOPLE=[['','Kdokoli i nikdo'],['nobody','Nikdo, koho mám pojmenovaného'],['noface','Úplně bez obličeje'],['stranger','Obličej, který nemá jméno']];
let KD=null,kLoading=false,kAsked=null,kTimer=0,kStarted=false,KF={kind:'draw',who:''};
/* rev = pro ktery stav knihovny uz se ptalo; bez toho by se pri zpozdenem katalogu ptalo porad dokola */
async function kindsLoad(){
  if(kLoading)return;kLoading=true;kAsked=REV;
  try{
    const d=await api('/api/kinds');if(!d.kinds)return;
    d.sets=Object.fromEntries(Object.entries(d.kinds).map(([k,v])=>[k,new Set(v)]));
    d.sets.noface=new Set(d.noface);d.sets.stranger=new Set(d.stranger);d.sets.nobody=new Set(d.noface.concat(d.stranger));
    KD=d;if(d.ready&&d.todo&&!d.busy&&!d.error&&!kStarted)await kindsStart();else if(d.busy)kindsWatch();
  }catch(e){fail(e);}
  finally{kLoading=false;}
  if(inKinds()&&CLEAN)buildList();
}
async function kindsStart(){kStarted=true;Object.assign(KD,await api('/api/kinds',{}));kindsWatch();}
function kindsWatch(){
  clearTimeout(kTimer);
  kTimer=setTimeout(async()=>{
    try{const s=await api('/api/kinds_status');if(s.busy)return kindsWatch();}catch(e){return kindsWatch();}
    kindsLoad();
  },1000);
}
const kindsHas=(id,kind,who)=>(!kind||KD.sets[kind].has(id))&&(!who||KD.sets[who].has(id));
window.kindsList=()=>{
  if(!KD||KD.rev!==REV&&kAsked!==REV)kindsLoad();
  if(!KD||!KF.kind&&!KF.who)return [];
  for(const i in KD.size)CLEAN.info[i]??=[KD.size[i],0,0];
  const from=KF.kind?KD.kinds[KF.kind]:[...KD.sets[KF.who]];
  return from.filter(i=>BYID.has(i)&&kindsHas(i,KF.kind,KF.who)).sort((a,b)=>(BYID.get(b).s??-Infinity)-(BYID.get(a).s??-Infinity)||b-a);
};
window.kindsEmpty=()=>!KD?'Hledám, co by šlo vytřídit':!KF.kind&&!KF.who?'Vyber nahoře, co hledáš, nebo kdo na tom nemá být.':KD.busy?'Rozpoznávám, co na fotkách je. Trvá to chvilku.':'Nic takového tu není. Zkus jinou volbu nebo období.';
window.kindsFilt=box=>{
  if(!KD)return;
  const live=k=>[...KD.sets[k]].filter(i=>BYID.has(i)&&shown(BYID.get(i)));
  const pick=(label,key,opts,other)=>{const s=document.createElement('select');s.setAttribute('aria-label',t(label));
    for(const [v,name] of opts)s.add(new Option(t(name)+(v?' ('+num(live(v).filter(i=>kindsHas(i,other==='kind'?KF.kind:'',other==='who'?KF.who:'')).length)+')':''),v,false,v===KF[key]));
    s.onchange=()=>{KF[key]=s.value;ANCHOR=null;$('#photos').scrollTop=0;buildList();};box.append(s);};
  pick('Co to je','kind',KKINDS,'who');pick('Kdo na tom je','who',KPEOPLE,'kind');
  const say=(text,act)=>{const p=document.createElement('div');p.className='muted';p.style.flexBasis='100%';p.append(t(text));if(act)p.append(' ',act);box.prepend(p);};
  const guess=KF.kind&&!['wa','plain'].includes(KF.kind),settings=()=>button('Otevřít nastavení',()=>{location.hash='settings';});
  if(guess)say('Je to jen odhad, projdi je, než něco smažeš. Můžou tu být i malůvky na památku.');
  else if(KF.kind==='wa')say('Jsou tu i fotky blízkých, které ti někdo poslal.');
  else if(!KF.kind&&KF.who)say('Patří sem i krajiny, výlety, jídlo a lidé zády, nejsou to samé zbytečnosti. Videa tu nejsou, v těch Monument obličeje nehledá.');
  if(!guess)return;
  if(KD.busy)say('Rozpoznávám, co na fotkách je. Trvá to chvilku.');
  else if(!KD.ready)say('Bez hledání podle obsahu nejde poznat, co na fotce je. Fungují jen WhatsApp, údaje o foťáku a lidé.',settings());
  else if(KD.error)say(KD.error,button('Zkusit znovu',()=>kindsStart().then(buildList,fail)));
  else if(KD.unread)say(tf('Obsah ještě není známý u položek: {0}. V těchhle skupinách zatím chybí.',num(KD.unread)),settings());
};
if(inKinds())render();
"""
