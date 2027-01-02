# -*- coding: utf-8 -*-
"""Zalozka Vzpominek Nejlepsi roku. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, num...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Nejlepší roku':'Best of the year','Nejlepší z roku {0}':'Best of {0}','Rok':'Year','Kolik toho vybrat':'How many to pick',
'Vybírám nejlepší z roku':'Picking the best of the year','I videa':'Videos too','I fotky ostatních':'Photos of others too',
'Z tohohle roku tu nic není.':'There is nothing from this year here.','vybráno z {0}':'picked from {0}','zpřesňuji {0} %':'refining {0} %',
'upraveno':'edited','malůvky a doklady zatím nerozpoznané':'drawings and documents not recognized yet','Ve výběru se můžou objevit. Rozpozná je hledání podle obsahu v Nastavení.':'Some may show up in the selection. Content search in Settings recognizes them.',
'Doplnit do {0}':'Fill up to {0}','Navrhnout znovu':'Suggest again','Navrhnout výběr znovu?':'Suggest the selection again?',
'Tvoje úpravy výběru za rok {0} se zahodí. Fotky, alba ani hotová videa se nezmění.':'Your changes to the {0} selection will be discarded. Photos, albums and finished videos stay as they are.',
'Vyřadit z výběru':'Remove from selection','Vyměnit za jiné':'Replace with others','Vyřazeno z výběru':'Removed from the selection','Vyměněno':'Replaced',
'Další vhodné už tu nejsou, výběr je kratší.':'There are no more suitable ones, the selection is shorter.',
'Mezi nejlepší roku':'To best of the year','Přidáno mezi nejlepší roku {0}':'Added to the best of {0}','Mezi nejlepšími už jsou.':'Already among the best.','Bez data nejde poznat rok.':'Without a date the year is unknown.',
'Vytvořit album':'Create album','Nové album z výběru':'New album from the selection','Album už tu je':'The album already exists','Doplnit album':'Add to album',
'Album {0} už tu je. Přibude do něj {1}, nic se z něj neodebere.':'Album {0} already exists. {1} will be added, nothing will be removed.',
'Soubor best.json je poškozený, výběr roku nejde upravit':'The file best.json is damaged, the selection cannot be edited','Neplatný rok':'Invalid year','Neplatný počet':'Invalid number'
});
let BEST=null,bSeq=0,bBusy=false,bNote='',bFailed=0;
const bYear=()=>ROUTE.v==='best'?ROUTE.id:null,bHere=y=>bYear()===y;
const bSeen=()=>BEST?.ids.filter(i=>BYID.has(i))||[];
function bYears(){
  const n=new Map();for(const i of CAT.items)if(i.s!=null){const y=new Date(i.s*1000).getUTCFullYear();n.set(y,(n.get(y)||0)+1);}
  const now=new Date(),l=[...n].filter(([y,k])=>k>=20&&y<=now.getFullYear()).map(([y])=>y).sort((a,b)=>b-a);
  // rok se ohlizi, az kdyz konci; do te doby se nabidne ten minuly
  return {all:l,def:l.find(y=>y<now.getFullYear()||now.getMonth()===11)??l[0]??now.getFullYear()};
}
window.bestStale=()=>{BEST=null;};
/* Vola se pri kazdem vykresleni zalozky. */
window.bestPage=()=>{
  const ys=bYears(),act=$('#actions');
  if(!ROUTE.id){ROUTE.id=ys.def;history.replaceState(null,'','#best/'+ys.def);}
  const y=ROUTE.id;$('#title').textContent=tf('Nejlepší z roku {0}',y);
  const sel=(label,list,v,run)=>{const s=document.createElement('select');s.setAttribute('aria-label',t(label));s.title=t(label);for(const k of list)s.add(new Option(k,k,false,k===v));s.onchange=()=>run(+s.value);act.append(s);return s;};
  sel('Rok',[...new Set([y,...ys.all])].sort((a,b)=>b-a),y,k=>{location.hash='best/'+k;});
  if(BEST?.year!==y){if(bFailed!==y)bestLoad(y);return;}
  const have=bSeen().length,lock=b=>{b.disabled=bBusy;return b;};
  lock(sel('Kolik toho vybrat',[...new Set([30,60,100,200,300,BEST.count])].sort((a,b)=>a-b),BEST.count,count=>bestDo({do:'set',count})));
  const box=(key,label)=>{const l=document.createElement('label'),i=document.createElement('input');l.className='check';i.type='checkbox';i.checked=BEST[key];i.onchange=()=>bestDo({do:'set',[key]:i.checked});lock(i);l.append(i,' ',Object.assign(document.createElement('span'),{textContent:t(label)}));act.append(l);};
  act.append(lock(button('Vytvořit album',bestAlbum,'acc')),lock(button('Sestřih',()=>filmDlg({ids:bSeen(),exact:true},tf('Nejlepší z roku {0}',y),''))),lock(button('Koláž / GIF',()=>collageDlg({ids:bSeen(),title:String(y)}))),lock(button('Fotokniha',()=>bookDlg({ids:bSeen(),title:String(y),exact:true}))));
  box('videos','I videa');if(CAT.items.some(i=>i.u!==CAT.me))box('others','I fotky ostatních');
  if(BEST.edited&&have<BEST.count&&have<BEST.of)act.append(lock(button(tf('Doplnit do {0}',num(BEST.count)),async()=>{const d=await bestDo({do:'set'});if(d&&d.ids.length<=have)toast('Další vhodné už tu nejsou, výběr je kratší.');})));
  if(BEST.edited)act.append(lock(button('Navrhnout znovu',()=>ask(t('Navrhnout výběr znovu?'),tf('Tvoje úpravy výběru za rok {0} se zahodí. Fotky, alba ani hotová videa se nezmění.',y),t('Navrhnout znovu'),()=>bestDo({do:'reset'})),'ghost')));
};
window.bestList=()=>{const ids=new Set(BEST?.year===bYear()?BEST.ids:[]);return ids.size?CAT.items.filter(i=>ids.has(i.id)):[];};
window.bestEmpty=()=>BEST?.year===bYear()?'Z tohohle roku tu nic není.':bFailed===bYear()?'Výběr se nepodařilo načíst.':'Vybírám nejlepší z roku';
window.bestSub=()=>{
  if(BEST?.year!==bYear())return;
  const l=[tf('vybráno z {0}',num(BEST.of))];if(BEST.edited)l.push(t('upraveno'));if(bNote)l.push(bNote);
  const s=$('#sub');s.textContent+=' · '+l.join(' · ');
  if(BEST.unsorted){const e=document.createElement('span');e.textContent=' · '+t('malůvky a doklady zatím nerozpoznané');e.title=t('Ve výběru se můžou objevit. Rozpozná je hledání podle obsahu v Nastavení.');s.append(e);}
};
const subLine=()=>{$('#sub').textContent=items(LIST.length);bestSub();};
const bestDraw=()=>{const a=$('#photos').scrollTop;render();$('#photos').scrollTop=a;selChanged();};
async function bestLoad(y){
  if(bestLoad.at===y)return;bestLoad.at=y;bFailed=0;
  const my=++bSeq;
  try{const d=await api('/api/best',{year:y});if(my!==bSeq||!bHere(y))return;BEST=d;bNote='';bestDraw();bestCheck(y,my,1);}
  catch(e){if(my===bSeq&&bHere(y)){bFailed=y;fail(e);bestDraw();}}
  finally{if(bestLoad.at===y)bestLoad.at=null;}
}
/* Ostrost fotek, ktere jeste neprosly Uklidem, spocita prohlizec z nahledu a navrh se zpresni. */
async function bestCheck(y,my,round){
  const todo=BEST.check,ok=()=>my===bSeq&&bHere(y)&&!BEST.edited,rows={};if(!todo.length)return;
  const cv=document.createElement('canvas');let bad=0,n=0;
  for(const id of todo){
    while(ok()&&imgsWaiting())await new Promise(r=>setTimeout(r,200));
    if(!ok())break;
    try{rows[id]=await lookAt(id,cv);bad=0;}catch(e){if(++bad>=4)break;}   // zarizeni nejspis neodpovida
    if(++n%10===0&&ok()){bNote=tf('zpřesňuji {0} %',Math.floor(100*n/todo.length));subLine();}
  }
  if(bad<4)bNote='';
  try{
    if(Object.keys(rows).length)await api('/api/looks',{rows});
    bNote='';if(!ok())return;
    if(!Object.keys(rows).length||SEL.size)return subLine();     // rozdelany vyber fotek se nesmi zmenit pod rukama
    const d=await api('/api/best',{year:y});if(!ok()||SEL.size)return;
    BEST=d;bestDraw();if(round<2&&bad<4)bestCheck(y,my,round+1);
  }catch(e){if(ok()){bNote='';subLine();}}
}
async function bestDo(body){
  const y=bYear();if(bBusy||BEST?.year!==y)return null;
  bBusy=true;const my=++bSeq;bNote='';bestDraw();
  try{
    const d=await api('/api/best',{year:y,seen:bSeen(),...body});
    if(my===bSeq&&bHere(y)){BEST=d;if(!d.edited)bestCheck(y,my,1);}
    return d;
  }catch(e){fail(e);return null;}
  finally{bBusy=false;if(bHere(y))bestDraw();}
}
window.bestBar=(bar,ids)=>{
  if(ROUTE.v==='best'){
    bar.append(button('Vyměnit za jiné',async()=>{const d=await bestDo({do:'swap',ids});if(!d)return;clearSel();toast(d.fresh<ids.length?'Další vhodné už tu nejsou, výběr je kratší.':'Vyměněno');},'acc'),
      button('Vyřadit z výběru',async()=>{const d=await bestDo({do:'remove',ids});if(!d)return;clearSel();toast('Vyřazeno z výběru',{action:'Vrátit',run:()=>bestAdd(ids)});}));
  }else bar.append(button('Mezi nejlepší roku',()=>bestAdd(ids).then(clearSel,quiet)));
};
async function bestAdd(ids){
  try{
    const r=await api('/api/best_add',{ids}),y=Object.keys(r.added).filter(k=>r.added[k]);
    if(BEST&&r.added[BEST.year]!=null){const was=bYear();if(was)BEST=await api('/api/best',{year:was});else BEST=null;if(was&&bHere(was))bestDraw();}
    toast(y.length?tf('Přidáno mezi nejlepší roku {0}',y.join(', ')):r.nodate===ids.length?'Bez data nejde poznat rok.':'Mezi nejlepšími už jsou.');
  }catch(e){fail(e);throw e;}
}
function bestAlbum(){
  const ids=bSeen(),name=tf('Nejlepší z roku {0}',BEST.year),old=CAT.albums.find(a=>a.name===name&&(CAT.me==null||a.u==null||a.u===CAT.me));
  const go=id=>{if(id&&album(id))location.hash='album/'+id;};
  if(!ids.length)return toast('Z tohohle roku tu nic není.');
  if(!old)return askName(t('Nové album z výběru'),name,t('Vytvořit'),n=>op({op:'album_create',name:n,ids},tf('Album {0} je vytvořené',n)).then(r=>go(r.album),quiet));
  const fresh=ids.filter(i=>!old.ids.includes(i));if(!fresh.length){toast('Všechno už v albu je.');return go(old.id);}
  ask(t('Album už tu je'),tf('Album {0} už tu je. Přibude do něj {1}, nic se z něj neodebere.',name,items(fresh.length)),t('Doplnit album'),()=>op({op:'album_add',album:old.id,ids:fresh},tf('Přidáno do alba {0}',name)).then(()=>go(old.id),quiet));
}
if(CAT&&ROUTE.v==='best')render();
"""
