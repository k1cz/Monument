# -*- coding: utf-8 -*-
"""Zalozka Vzpominek Fotokniha: seznam knih, uprava stranek a kresleni stranek do PDF. Pouziva pomocne funkce hlavniho skriptu
a z kolazi kCrop, kDraw a kClamp, aby se vyrez fotky s obliceji choval vsude stejne."""
JS = r"""'use strict';
Object.assign(EN,{
'Fotokniha':'Photo book','Do fotoknihy':'To photo book','Fotokniha z výběru':'Photo book from the selection','Nová fotokniha':'New photo book','Nová':'New','Do které knihy?':'Which book?',
'Název':'Title','Podtitul':'Subtitle','Formát':'Format','Pozadí':'Background','Bílé':'White','Krémové':'Cream','Černé':'Black','Fotek na stránce':'Photos per page','Málo':'Few','Středně':'Medium','Hodně':'Many',
'A4 na šířku':'A4 landscape','A4 na výšku':'A4 portrait','Čtverec 21 × 21 cm':'Square 21 × 21 cm','Čtverec 30 × 30 cm':'Square 30 × 30 cm',
'Nejvýš fotek':'Photos at most','Vybere je Studio: oblíbené, s lidmi a ostré, bez skoro stejných. Videa do knihy nejdou.':'Studio picks them: favorites, with people and sharp ones, without near-identical shots. Videos do not go into the book.',
'Připravit knihu':'Prepare the book','Rozkládám fotky na stránky':'Laying the photos out on pages','Nejdřív vyber fotky, videa do knihy nejdou':'Pick photos first, videos do not go into the book',
'Zatím tu žádná fotokniha není.':'There is no photo book yet.','Otevři výběr Nejlepší roku, album, člověka nebo výlet a dej Fotokniha. Studio fotky rozloží na stránky, ty je upravíš a vznikne PDF pro tisk.':'Open Best of the year, an album, a person or a trip and choose Photo book. Studio lays the photos out on pages, you adjust them and get a PDF for printing.',
'Nejlepší roku':'Best of the year','stránek':'pages','PDF je ze starší podoby knihy':'The PDF is from an older state of the book','PDF hotové':'PDF ready','Smazat fotoknihu?':'Delete the photo book?','Fotky ani hotové PDF se nesmažou.':'Neither the photos nor the finished PDF will be deleted.','Smazat':'Delete','Otevřít':'Open',
'Fotoknihy':'Photo books','Krok zpět':'Undo','Smazáno':'Deleted','Neznámá akce':'Unknown action','Fotku se nepodařilo načíst':'The photo could not be loaded','Vytvořit PDF':'Create PDF','Rozložit znovu':'Lay out again','Rozložit stránky znovu?':'Lay the pages out again?','Fotky zůstanou, ale úpravy stránek, nadpisů a popisků se zahodí. Vrátit to jde tlačítkem Krok zpět.':'The photos stay, but changes to pages, headings and captions will be discarded. Undo brings them back.',
'Popisky':'Captions','Věk lidí':'Ages of people','Věk se ukáže u lidí, kteří mají ve Studiu vyplněné narozeniny.':'The age is shown for people whose birthday is filled in in Studio.',
'Titulní strana':'Title page','Strana {0}':'Page {0}','Jiné rozložení':'Other layout','Text':'Text','Přidat fotku':'Add a photo','Smazat stránku':'Delete page','Nová stránka':'New page','O stránku dřív':'One page earlier','O stránku dál':'One page later',
'Prázdná stránka':'Empty page','Fotka {0} na straně {1}':'Photo {0} on page {1}','Vybraná fotka':'Selected photo','Vyměnit':'Replace','Vyřadit':'Remove','Na celou stranu':'Full page','Ne přes celou stranu':'Not full page','Přesunout na předchozí stranu':'Move to the previous page','Přesunout na další stranu':'Move to the next page',
'Klikni na druhou fotku a prohodí se. Tažením posuneš výřez.':'Click another photo to swap them. Drag to move the crop.','Klikni na fotku a vyměň ji, vyřaď, nebo ji klepnutím na druhou prohoď.':'Click a photo to replace or remove it, or click another one to swap them.',
'Fotka vyřazena':'Photo removed','Na stránku se víc fotek nevejde':'No more photos fit on the page','Nadpis':'Heading','Popisek':'Caption','Text stránky':'Page text','Složit popisek sám':'Write the caption automatically','Prázdný popisek se na stránce neukáže.':'An empty caption is not shown on the page.',
'Vyber fotku':'Choose a photo','Z čeho je kniha':'What the book is made from','Z podobné doby':'From about the same time','Jiná vhodná fotka tu není':'There is no other suitable photo here','malé rozlišení':'low resolution','Na tuhle velikost má fotka málo bodů, v tisku může být neostrá.':'The photo has too few pixels for this size and may print blurry.',
'Z knihy zmizelo fotek, které už nejsou v knihovně: {0}':'Photos no longer in the library were left out of the book: {0}','Fotokniha se nepodařila načíst.':'The photo book could not be loaded.','Načítám fotoknihu':'Loading the photo book',
'Uložit do složky':'Save to folder','Spadávka 3 mm':'3 mm bleed','Přesah pro tiskárnu, který se po tisku ořízne. Na domácí tisk ho vypni.':'Extra edge the print shop trims after printing. Turn it off for printing at home.',
'Větší fotky se čtou z Monumentu v plné kvalitě, po jedné a s přestávkami. Může to trvat i desítky minut. Tuhle stránku mezitím nezavírej.':'Larger photos are read from the Monument in full quality, one at a time with breaks. It can take tens of minutes. Do not close this page meanwhile.',
'Strana {0} z {1}':'Page {0} of {1}','Monument teď neodpovídá, čekám na něj.':'The Monument is not responding now, waiting for it.','Ukládám PDF':'Saving the PDF','PDF je hotové':'The PDF is ready','{0}, stran {1}':'{0}, {1} pages','Otevřít PDF':'Open PDF','Otevřít složku':'Open folder','Stáhnout':'Download',
'Méně než 150 bodů na palec mají fotky na stranách {0}. V tisku můžou být méně ostré.':'Photos on pages {0} have less than 150 dots per inch and may print less sharp.','Zastavit':'Stop','Vytváření PDF se zastavilo':'Creating the PDF was stopped','Fotku na straně {0} se nepodařilo načíst. Vyměň ji, nebo to zkus znovu.':'The photo on page {0} could not be loaded. Replace it or try again.',
'Monument dlouho neodpovídá. Zkus to později, načtené fotky se nebudou číst znovu.':'The Monument has not responded for a long time. Try again later, photos already read will not be read again.','Přidáno do fotoknihy {0}':'Added to the photo book {0}','V téhle knize už jsou.':'They are already in this book.','Otevřít knihu':'Open the book','Nejdřív dokonči PDF':'Finish the PDF first',
'Soubor books.json je poškozený, fotoknihy teď nejde měnit':'The file books.json is damaged, photo books cannot be changed now','Tahle fotokniha už tu není':'This photo book is no longer here','Nejsou vybrané žádné fotky':'No photos are selected','Nejsou vybrané žádné fotky, videa do knihy nejdou':'No photos are selected, videos do not go into the book',
'Neplatné nastavení fotoknihy':'Invalid photo book settings','Neplatná stránka fotoknihy':'Invalid photo book page','Fotokniha se mezitím změnila jinde, načti ji znovu':'The photo book has changed elsewhere meanwhile, load it again','Fotoknih už je moc, nějakou nejdřív smaž':'There are too many photo books, delete one first',
'Tolik fotek se do jedné knihy nevejde':'That many photos do not fit into one book','Jedna fotokniha se právě vytváří':'Another photo book is being created','Vytváření PDF se mezitím přerušilo, spusť ho znovu':'Creating the PDF was interrupted, start it again','Ve fotoknize ještě chybí stránky':'Some pages of the photo book are still missing','PDF už na disku není, vytvoř ho znovu':'The PDF is no longer on the disk, create it again'
});
(()=>{
document.head.append(Object.assign(document.createElement('style'),{textContent:`
.bOpts{display:flex;flex-wrap:wrap;gap:10px 14px;align-items:end;margin-bottom:6px}.bOpts>label:not(.check){display:grid;gap:3px;font-size:12px;color:var(--dim)}.bOpts input:not([type=checkbox]){width:210px}.bOpts .check{padding-bottom:8px}
.bHint{min-height:1.5em;margin:0 0 12px;color:var(--dim)}
.bPages{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(330px,100%),1fr));gap:22px 20px;padding-bottom:90px;align-items:start}
.bPage{min-width:0}.bSheet{position:relative;box-shadow:0 2px 14px #000a;line-height:0}.bSheet canvas{width:100%;display:block}
.bSheet>button{position:absolute;padding:0;background:none;border:0;border-radius:0;touch-action:pan-y;cursor:pointer}
.bSheet>button:hover{box-shadow:inset 0 0 0 2px #fffa}.bSheet>button.on{box-shadow:inset 0 0 0 4px var(--acc);touch-action:none}
.bSheet em{position:absolute;right:4px;top:4px;line-height:1.3;font-style:normal;font-size:11px;background:#7d3440;color:#fff;border-radius:5px;padding:1px 6px}
.bFoot{min-height:29px;display:flex;gap:4px;align-items:center;margin-top:7px;font-size:13px;color:var(--dim)}.bFoot span{margin-right:auto}.bFoot button{padding:3px 8px;font-size:13px}
#bBar{position:fixed;left:50%;bottom:54px;transform:translateX(-50%)}
.bPick{display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));gap:6px}.bPick button{padding:0;border:0;overflow:hidden;aspect-ratio:1;position:relative}.bPick img{width:100%;height:100%;object-fit:cover;display:block}
.bPick i{position:absolute;left:4px;bottom:3px;font-style:normal;font-size:11px;background:#000b;border-radius:5px;padding:0 5px}
.bScroll{max-height:62vh;overflow:auto}.bScroll h3{font-size:13px;margin:14px 0 8px;color:var(--dim);font-weight:500}
.bWarn{color:var(--acc)!important}`}));
const FORMATS=[['a4l','A4 na šířku'],['a4p','A4 na výšku'],['sq21','Čtverec 21 × 21 cm'],['sq30','Čtverec 30 × 30 cm']],BGS=[['#ffffff','Bílé'],['#f6f1e7','Krémové'],['#161616','Černé']],DENS=[[1,'Málo'],[2,'Středně'],[3,'Hodně']];
const DPI=300,TEXT_DPI=600,LOW=150;
const FONT={title:'Georgia,"Times New Roman",serif',sub:'Georgia,"Times New Roman",serif',head:'Georgia,"Times New Roman",serif',note:'"Segoe UI",Roboto,Arial,sans-serif'};
const page=()=>$('#page'),here=()=>ROUTE.v==='book',call=b=>api('/api/book',b),wait=ms=>new Promise(ok=>setTimeout(ok,ms));
const options=(l,v)=>l.map(([k,n])=>`<option value="${k}"${String(k)===String(v)?' selected':''}>${esc(t(n))}</option>`).join('');
const DAY=new Intl.DateTimeFormat(LOC,{day:'numeric',month:'numeric',year:'numeric',timeZone:'UTC'});
let B=null,L=[],SIZES={},BLEED=3,UNDO=[],SELP=null,seq=0,failed=null,RUN=null;
/* SELP = [stranka, policko] vybrane fotky */

/* ---- kresleni; stejne pro nahled i tisk. k = bodu na mm ---- */
function write(g,T,k,dx=0,dy=0,color=T.c){
  let size=T.s*k;const font=()=>{g.font=`${T.k==='note'?'':T.k==='sub'?'italic ':'600 '}${size}px ${FONT[T.k]}`;};font();
  const wide=g.measureText(T.t).width;if(wide>T.w*k){size*=T.w*k/wide;font();}
  g.fillStyle=color;g.textAlign='center';g.textBaseline='middle';g.fillText(T.t,(T.x+dx)*k,(T.y+dy)*k);
  return Math.min(wide,T.w*k)/k;
}
/* Spodek fotky pres celou stranu ztmavne, aby na ni byl popisek citelny. */
function shade(g,w,h,part){const s=g.createLinearGradient(0,h*(1-part),0,h);s.addColorStop(0,'#0000');s.addColorStop(1,'#000a');g.fillStyle=s;g.fillRect(0,h*(1-part),w,h*part);}
const dark=(look,c)=>look.shade?(look.shade+BLEED)/c[3]:0;
const spot=(ph,look,n)=>({...ph,box:look.box[n]});

/* ---- nahledy ---- */
const THUMBS=new Map();let loading=0;const line=[];
function thumb(id){
  if(!THUMBS.has(id))THUMBS.set(id,new Promise((ok,no)=>line.push({id,ok,no})));
  while(loading<4&&line.length){
    const j=line.shift();loading++;
    (async()=>{const r=await fetch(img(j.id));if(!r.ok)throw new Error();return createImageBitmap(await r.blob());})().then(j.ok,e=>{THUMBS.delete(j.id);j.no(e);}).finally(()=>{loading--;if(line.length)thumb(line[0].id);});
  }
  return THUMBS.get(id);
}
const size=()=>SIZES[B.format];
async function paint(n){
  const card=page().querySelector(`.bPage[data-n="${n}"]`),p=B.pages[n],look=L[n];if(!card||!look)return;
  const cv=card.querySelector('canvas'),[W,H]=size(),my=card.turn=(card.turn||0)+1,wide=cv.clientWidth||330,k=wide*Math.min(2,devicePixelRatio||1)/W;
  const ims=await Promise.all(p.ph.map(h=>thumb(h.id).catch(()=>null)));if(card.turn!==my||!card.isConnected)return;
  // skutecny tvar fotky je videt az na nahledu; kdyz katalog tvrdil neco jineho, stranka se rozlozi znovu
  let off=false;ims.forEach((im,i)=>{if(!im||!look.r[i])return;const r=im.width/im.height;if(Math.abs(Math.log(r/look.r[i]))>.03&&p.ph[i].r!==+r.toFixed(4)){p.ph[i].r=+r.toFixed(4);off=true;}});
  if(off){relook([n],false);return;}
  cv.width=Math.round(W*k);cv.height=Math.round(H*k);const g=cv.getContext('2d');g.fillStyle=B.bg;g.fillRect(0,0,cv.width,cv.height);
  look.cells.forEach((c,i)=>{
    const [x,y,w,h]=c.map(v=>v*k);
    if(ims[i])kDraw(g,spot(p.ph[i],look,i),ims[i],x,y,w,h);else{g.fillStyle='#8884';g.fillRect(x,y,w,h);}
    if(dark(look,c)){g.save();g.translate(x,y);shade(g,w,h,dark(look,c));g.restore();}
  });
  look.texts.forEach(T=>write(g,T,k));
}
const EYE=new IntersectionObserver(l=>l.forEach(e=>{if(e.isIntersecting&&here()&&B){EYE.unobserve(e.target);paint(+e.target.dataset.n);}}),{rootMargin:'600px'});
let drawn=0;
addEventListener('resize',()=>{clearTimeout(drawn);drawn=setTimeout(()=>{if(here()&&B&&ROUTE.id)page().querySelectorAll('.bPage').forEach(c=>EYE.observe(c));},300);});

/* ---- seznam ---- */
window.bookPage=()=>{
  if(!CAT)return firstRun();
  $('#title').textContent=t('Fotokniha');
  if(!ROUTE.id){B=null;return list();}
  if(B?.id===ROUTE.id)return draw();
  if(failed!==ROUTE.id)open(ROUTE.id);
};
async function list(){
  const my=++seq;SELP=null;bar();
  try{
    const d=await call({do:'list'});if(my!==seq||!here()||ROUTE.id)return;
    const box=page();box.textContent='';
    if(!d.books.length){
      box.innerHTML=`<div class="empty"><b>${t('Zatím tu žádná fotokniha není.')}</b><br>${t('Otevři výběr Nejlepší roku, album, člověka nebo výlet a dej Fotokniha. Studio fotky rozloží na stránky, ty je upravíš a vznikne PDF pro tisk.')}<br></div>`;
      box.firstChild.append(button(t('Nejlepší roku'),()=>{location.hash='best';},'acc'));return;
    }
    const g=document.createElement('div');g.className='tiles wide';box.append(g);
    for(const b of d.books){
      const e=document.createElement('div');e.innerHTML=`<button class="tile" style="width:100%"><div class="ph">${b.cover?`<img alt="" loading="lazy" src="${img(b.cover)}">`:''}</div><b></b><span></span></button><div class="row" style="margin-top:6px"></div>`;
      e.querySelector('b').textContent=b.title+(b.sub?' · '+b.sub:'');e.querySelector('span').textContent=[unit(b.photos,'photos'),unit(b.pages,'pages'),b.made?.here&&t(b.made.old?'PDF je ze starší podoby knihy':'PDF hotové')].filter(Boolean).join(' · ');
      e.querySelector('.tile').onclick=()=>{location.hash='book/'+b.id;};
      const r=e.querySelector('.row');if(b.made?.here)r.append(button(t('Otevřít PDF'),()=>see(b)));
      r.append(button(t('Smazat'),()=>ask(t('Smazat fotoknihu?'),t('Fotky ani hotové PDF se nesmažou.'),t('Smazat'),()=>call({do:'delete',id:b.id}).then(list,fail),true),'ghost'));g.append(e);
    }
  }catch(e){fail(e);}
}
UNITS.photos=[['fotka','fotky','fotek'],['photo','photos']];UNITS.pages=[['strana','strany','stran'],['page','pages']];
/* V pocitaci PDF otevre program, v mobilu se stahne. */
const see=(b,folder)=>REMOTE?void window.open('/api/book_file?id='+b.id):api('/api/book_open',{id:b.id,folder}).catch(fail);
async function open(id){
  const my=++seq;page().innerHTML=`<div class="empty">${t('Načítám fotoknihu')}</div>`;
  try{
    const d=await call({do:'open',id});if(my!==seq||!here()||ROUTE.id!==id)return;
    B=d.book;L=d.looks;SIZES=d.sizes;BLEED=d.bleed;UNDO=[];SELP=null;if(d.lost)toast(tf('Z knihy zmizelo fotek, které už nejsou v knihovně: {0}',num(d.lost)));
    render();
  }catch(e){if(my===seq){failed=id;page().innerHTML=`<div class="empty">${t('Fotokniha se nepodařila načíst.')}</div>`;fail(e);failed=null;}}
}

/* ---- ukladani; kdyz se neco deje rychle za sebou, ulozi se az posledni stav ---- */
let timer=0,saving=null,dirty=false;
const body=()=>({id:B.id,rev:B.rev,title:B.title,sub:B.sub,format:B.format,bg:B.bg,density:B.density,notes:B.notes,ages:B.ages,pages:B.pages,out:B.out});
function later(){dirty=true;clearTimeout(timer);timer=setTimeout(flush,700);}
async function flush(){
  clearTimeout(timer);if(saving){await saving;if(dirty)return flush();return;}
  if(!dirty||!B)return;dirty=false;const b=B;
  saving=call({do:'save',...body()}).then(d=>{b.rev=d.rev;},e=>{fail(e);if(B===b){B=null;if(here()&&ROUTE.id===b.id)open(b.id);}});
  await saving;saving=null;if(dirty)return flush();
}
addEventListener('hashchange',()=>{SELP=null;bar();if(dirty)flush();});
addEventListener('pagehide',()=>{if(dirty&&B)fetch('/api/book',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({do:'save',...body()})});});
addEventListener('beforeunload',e=>{if(RUN)e.preventDefault();});

/* ---- zmeny ---- */
const copy=()=>JSON.stringify({...body(),looks:L});
function before(){UNDO.push(copy());if(UNDO.length>60)UNDO.shift();}
function undo(){const s=UNDO.pop();if(!s)return;shape++;const {looks,rev,...b}=JSON.parse(s);Object.assign(B,b);L=looks;SELP=null;later();draw();}
/* Nechat server znovu rozlozit zmenene stranky. */
async function relook(ns,note=true){
  const b=B,was=shape,my=++asked;if(note)later();ns.forEach(n=>last.set(n,my));
  try{
    const d=await call({do:'look',...body(),pages:ns.map(n=>b.pages[n]),at:ns});if(B!==b||was!==shape)return;      // mezitim pribyla nebo zmizela stranka
    const fresh=ns.filter(n=>last.get(n)===my);fresh.forEach(n=>{L[n]=d.looks[ns.indexOf(n)];});fresh.forEach(redraw);later();
  }catch(e){fail(e);}
}
let shape=0,asked=0;const last=new Map();
const all=()=>B.pages.map((_,n)=>n);
function change(run,ns){before();run();SELP=null;return relook(ns);}
/* Zmena poctu stranek: cely seznam se sestavi znovu. */
async function rebuild(run){
  before();run();SELP=null;const b=B,my=++shape;
  try{const d=await call({do:'look',...body(),at:all()});if(B!==b||my!==shape)return;L=d.looks;later();draw();}catch(e){fail(e);}
}
const clear=ph=>{const {px,py,...k}=ph;return k;};
function drop(n,i){
  const p=B.pages[n],id=p.ph[i].id,gone=()=>{p.ph.splice(i,1);p.ph=p.ph.map(clear);delete p.v;delete p.full;if(n)B.out=[...new Set([...B.out,id])];};
  (n&&p.ph.length===1?rebuild(()=>{gone();takeOut(n);}):change(gone,[n])).then(()=>toast('Fotka vyřazena',{action:'Vrátit',run:undo}));
}
/* Smazana stranka preda nadpis kapitoly dalsi, pokud ta vlastni nema a dalsi kapitola to neni. */
function takeOut(n){const p=B.pages[n],q=B.pages[n+1];if(p.head&&q&&!q.head)q.head=p.head;B.pages.splice(n,1);}
function swap(a,b){
  const [n,i]=a,[m,j]=b,x=B.pages[n].ph[i],y=B.pages[m].ph[j];
  change(()=>{B.pages[n].ph[i]=clear(y);B.pages[m].ph[j]=clear(x);for(const q of [n,m])delete B.pages[q].full;},[...new Set([n,m])]);
}
function move(n,i,to){
  if(B.pages[to].ph.length>=12)return toast('Na stránku se víc fotek nevejde');
  const go=()=>{const p=B.pages[n],q=B.pages[to],[x]=p.ph.splice(i,1);p.ph=p.ph.map(clear);q.ph=to<n?[...q.ph.map(clear),clear(x)]:[clear(x),...q.ph.map(clear)];for(const k of [p,q]){delete k.v;delete k.full;}};
  B.pages[n].ph.length===1?rebuild(()=>{go();takeOut(n);}):change(go,[n,to]);
}
/* Vyber jine fotky; run(id) */
async function choose(s,run){
  let d;try{d=await call({do:'offer',id:B.id,s,used:B.pages.slice(1).flatMap(p=>p.ph.map(h=>h.id))});}catch(e){return fail(e);}
  const part=(name,ids)=>ids.length?`<h3>${t(name)}</h3><div class="bPick">${ids.map(i=>{const k=BYID.get(i);return `<button data-id="${i}" aria-label="${esc(k?.n||'')}"><img alt="" loading="lazy" src="${img(i)}">${k?.s!=null?`<i>${DAY.format(new Date(k.s*1000))}</i>`:''}</button>`;}).join('')}</div>`:'';
  if(!d.ids.length&&!d.near.length)return toast('Jiná vhodná fotka tu není');
  openDlg(`<h2>${t('Vyber fotku')}</h2><div class="bScroll">${part('Z čeho je kniha',d.ids)}${part('Z podobné doby',d.near)}</div><div class="btns"><button data-close>${t('Zrušit')}</button></div>`);dlg.classList.add('wide');
  dlg.querySelectorAll('[data-id]').forEach(b=>b.onclick=()=>{dlg.close();run(+b.dataset.id);});
}
dlg.addEventListener('close',()=>{if(dlg.querySelector('.bScroll'))dlg.classList.remove('wide');});
const middle=n=>{const s=(B.pages[n]?.ph||[]).map(h=>BYID.get(h.id)?.s).filter(s=>s!=null);return s.length?s[s.length>>1]:null;};
function texts(n){
  const p=B.pages[n];
  openDlg(`<form><h2>${t('Text stránky')}</h2><label>${t('Nadpis')}<input id="bHead" maxlength="80" value="${esc(p.head||'')}"></label><label style="display:block;margin-top:10px">${t('Popisek')}<input id="bText" maxlength="200" value="${esc(p.text??(B.notes?L[n].auto:''))}"></label>
    <p style="margin-top:8px">${t('Prázdný popisek se na stránce neukáže.')}</p><div class="btns"><button type="button" class="ghost" id="bAuto">${t('Složit popisek sám')}</button><button type="button" data-close>${t('Zrušit')}</button><button class="acc">${t('Uložit')}</button></div></form>`);
  $('#bAuto').onclick=()=>{$('#bText').value=L[n].auto;};
  dlg.querySelector('form').onsubmit=e=>{
    e.preventDefault();const head=$('#bHead').value.trim(),text=$('#bText').value.trim();dlg.close();
    change(()=>{if(head)p.head=head;else delete p.head;if(text===L[n].auto&&(B.notes||!text))delete p.text;else p.text=text;},[n]);
  };
}

/* ---- stranky ---- */
function draw(){
  const box=page(),top=box.scrollTop,act=$('#actions');act.textContent='';
  const back=button(t('Krok zpět'),undo);back.disabled=!UNDO.length;act.append(button('← '+t('Fotoknihy'),()=>{location.hash='book';}),back,button(t('Vytvořit PDF'),pdfDlg,'acc'));
  $('#title').textContent=B.title;count();
  box.innerHTML=`<div class="bOpts"><label>${t('Název')}<input id="bTitle" maxlength="120" value="${esc(B.title)}"></label><label>${t('Podtitul')}<input id="bSub" maxlength="120" value="${esc(B.sub)}"></label>
    <label>${t('Formát')}<select id="bFormat">${options(FORMATS,B.format)}</select></label><label>${t('Pozadí')}<select id="bBg">${options(BGS,B.bg)}</select></label>
    <label>${t('Fotek na stránce')}<select id="bDens">${options(DENS,B.density)}</select></label><label class="check"><input type="checkbox" id="bNotes"${B.notes?' checked':''}> ${t('Popisky')}</label>
    <label class="check" title="${t('Věk se ukáže u lidí, kteří mají ve Studiu vyplněné narozeniny.')}"><input type="checkbox" id="bAges"${B.ages?' checked':''}> ${t('Věk lidí')}</label></div>
    <p class="bHint" id="bHint"></p><div class="bPages"></div>`;
  const whole=(key,v)=>{before();B[key]=v;relook(all());};
  $('#bTitle').onchange=e=>{const v=e.target.value.trim();if(!v){e.target.value=B.title;return;}before();B.title=v;$('#title').textContent=v;relook([0]);};
  $('#bSub').onchange=e=>{before();B.sub=e.target.value.trim();relook([0]);};
  $('#bFormat').onchange=e=>whole('format',e.target.value);$('#bBg').onchange=e=>whole('bg',e.target.value);
  $('#bNotes').onchange=e=>whole('notes',e.target.checked);$('#bAges').onchange=e=>whole('ages',e.target.checked);
  $('#bDens').onchange=e=>{const density=+e.target.value;e.target.value=B.density;ask(t('Rozložit stránky znovu?'),t('Fotky zůstanou, ale úpravy stránek, nadpisů a popisků se zahodí. Vrátit to jde tlačítkem Krok zpět.'),t('Rozložit znovu'),()=>again(density));};
  const g=box.querySelector('.bPages');B.pages.forEach((_,n)=>g.append(card(n)));
  box.scrollTop=top;hint();bar();
}
function count(){$('#sub').textContent=unit(new Set(B.pages.slice(1).flatMap(p=>p.ph.map(h=>h.id))).size,'photos')+' · '+unit(B.pages.length,'pages');const b=$('#actions').children[1];if(b)b.disabled=!UNDO.length;}
async function again(density){
  await flush();const b=B;if(!b)return;
  try{const d=await call({do:'again',id:b.id,density});if(B!==b)return;before();shape++;b.density=density;b.pages=d.book.pages;L=d.looks;SELP=null;later();draw();}catch(e){fail(e);}
}
function card(n){
  const e=document.createElement('div'),foot=document.createElement('div');e.className='bPage';e.dataset.n=n;e.innerHTML='<div class="bSheet"><canvas></canvas></div>';foot.className='bFoot';
  foot.innerHTML=`<span>${n?tf('Strana {0}',num(n+1)):t('Titulní strana')}</span>`;e.append(foot);
  const b=(x,label,run)=>{const k=button(x,run);k.title=t(label);k.setAttribute('aria-label',t(label)+', '+(n+1));foot.append(k);return k;};
  if(n){
    b('⟳','Jiné rozložení',()=>change(()=>{const p=B.pages[n];p.v=((p.v||0)+1)%Math.max(1,L[n].of);p.ph=p.ph.map(clear);},[n])).dataset.ways='';
    b('T','Text',()=>texts(n));
    b('＋','Přidat fotku',()=>B.pages[n].ph.length>=12?toast('Na stránku se víc fotek nevejde'):choose(middle(n)??middle(n-1),id=>change(()=>{const p=B.pages[n];p.ph=[...p.ph.map(clear),{id}];delete p.v;delete p.full;B.out=B.out.filter(i=>i!==id);},[n])));
    b('←','O stránku dřív',()=>rebuild(()=>{const [p]=B.pages.splice(n,1);B.pages.splice(n-1,0,p);})).disabled=n<2;
    b('→','O stránku dál',()=>rebuild(()=>{const [p]=B.pages.splice(n,1);B.pages.splice(n+1,0,p);})).disabled=n>=B.pages.length-1;
    b('✕','Smazat stránku',()=>rebuild(()=>{B.out=[...new Set([...B.out,...B.pages[n].ph.map(h=>h.id)])];takeOut(n);}).then(()=>toast('Smazáno',{action:'Vrátit',run:undo})));
  }else if(!B.pages[0].ph.length)b('＋','Přidat fotku',()=>choose(middle(1),id=>change(()=>{B.pages[0].ph=[{id}];},[0])));
  if(n===B.pages.length-1)b(t('Nová stránka'),'Nová stránka',()=>choose(middle(n),id=>rebuild(()=>{B.pages.push({ph:[{id}]});})));
  sheet(e,n);return e;
}
/* Policka nad nakreslenou strankou. */
function sheet(e,n){
  const box=e.querySelector('.bSheet'),[W,H]=size(),p=B.pages[n],look=L[n];box.style.aspectRatio=W+'/'+H;box.querySelectorAll('button,em').forEach(b=>b.remove());
  const cv=box.querySelector('canvas');cv.style.aspectRatio=W+'/'+H;
  const ways=e.querySelector('[data-ways]');if(ways)ways.disabled=look.of<2;
  look.cells.forEach((c,i)=>{
    if(!p.ph[i])return;
    const x=Math.max(0,c[0]),y=Math.max(0,c[1]),r=Math.min(W,c[0]+c[2]),d=Math.min(H,c[1]+c[3]),b=button('',()=>tap(n,i));
    b.style.cssText=`left:${100*x/W}%;top:${100*y/H}%;width:${100*(r-x)/W}%;height:${100*(d-y)/H}%`;b.dataset.i=i;b.setAttribute('aria-label',tf('Fotka {0} na straně {1}',i+1,n+1));
    b.classList.toggle('on',SELP?.[0]===n&&SELP[1]===i);b.setAttribute('aria-pressed',b.classList.contains('on'));drag(b,n,i);
    if(dpi(n,i)<LOW){const w=document.createElement('em');w.textContent=t('malé rozlišení');w.title=t('Na tuhle velikost má fotka málo bodů, v tisku může být neostrá.');b.append(w);}
    box.append(b);
  });
  EYE.unobserve(e);EYE.observe(e);
}
function redraw(n){const e=page().querySelector(`.bPage[data-n="${n}"]`);if(e&&B)sheet(e,n);count();bar();hint();}
/* Kolik bodu na palec fotka v policku ma. */
function need(n,i){      // delsi strana cele fotky v mm, kdyby se tiskla cela ve velikosti policka
  const c=L[n].cells[i],r=L[n].r[i]||1.5,k=kCrop(spot(B.pages[n].ph[i],L[n],i),r,c[2]/c[3]);
  const w=k?c[2]/k.vx:Math.min(c[2],c[3]*r);return Math.max(w,w/r);
}
const dpi=(n,i)=>{const px=L[n].px?.[i];return px?px/(need(n,i)/25.4):999;};
let moved=false;
function tap(n,i){
  if(moved){moved=false;return;}
  if(SELP&&!(SELP[0]===n&&SELP[1]===i)){const a=SELP;SELP=null;return swap(a,[n,i]);}
  SELP=SELP?null:[n,i];marks();
}
function marks(){document.querySelectorAll('.bSheet>button').forEach(b=>{const on=!!SELP&&+b.closest('.bPage').dataset.n===SELP[0]&&+b.dataset.i===SELP[1];b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);});bar();hint();}
function hint(){const h=$('#bHint');if(h)h.textContent=t(SELP?'Klikni na druhou fotku a prohodí se. Tažením posuneš výřez.':'Klikni na fotku a vyměň ji, vyřaď, nebo ji klepnutím na druhou prohoď.');}
/* Tazenim se posouva vyrez fotky. */
function drag(b,n,i){
  let from=null;
  b.onpointerdown=e=>{moved=false;if(e.button||(e.pointerType==='touch'&&!b.classList.contains('on')))return;const c=L[n].cells[i],p=B.pages[n].ph[i],k=kCrop(spot(p,L[n],i),L[n].r[i],c[2]/c[3]),w=b.parentNode.clientWidth/size()[0];if(k)from={x:e.clientX,y:e.clientY,k,w:c[2]*w,h:c[3]*w,was:copy()};};
  b.onpointermove=e=>{
    if(!from)return;const dx=e.clientX-from.x,dy=e.clientY-from.y;if(!moved&&Math.hypot(dx,dy)<5)return;
    if(!moved){moved=true;b.setPointerCapture(e.pointerId);UNDO.push(from.was);}
    const p=B.pages[n].ph[i],k=from.k;p.px=+kClamp(k.x-dx/from.w*k.vx,0,1-k.vx).toFixed(4);p.py=+kClamp(k.y-dy/from.h*k.vy,0,1-k.vy).toFixed(4);paint(n);
  };
  b.onpointerup=b.onpointercancel=()=>{if(from&&moved){later();count();}from=null;};
}
/* Lista s tim, co jde s vybranou fotkou. */
function bar(){
  $('#bBar')?.remove();if(!SELP||!here()||!B)return;
  const [n,i]=SELP,p=B.pages[n],e=document.createElement('div');e.id='bBar';e.className='selbar';e.innerHTML=`<b>${t('Vybraná fotka')}</b>`;
  e.append(button(t('Vyměnit'),()=>choose(BYID.get(p.ph[i].id)?.s??null,id=>change(()=>{const old=p.ph[i].id;p.ph[i]={id};delete p.full;B.out=[...new Set([...B.out.filter(k=>k!==id),...(n?[old]:[])])];},[n])),'acc'),button(t('Vyřadit'),()=>drop(n,i)));
  if(n&&p.ph.length===1)e.append(button(t(L[n].full?'Ne přes celou stranu':'Na celou stranu'),()=>change(()=>{p.full=!L[n].full;delete p.ph[0].px;delete p.ph[0].py;},[n])));
  if(n>1)e.append(button(t('Přesunout na předchozí stranu'),()=>move(n,i,n-1)));
  if(n&&n<B.pages.length-1)e.append(button(t('Přesunout na další stranu'),()=>move(n,i,n+1)));
  e.append(button(t('Zrušit výběr'),()=>{SELP=null;marks();},'ghost'));document.body.append(e);
}
addEventListener('keydown',e=>{if(e.key==='Escape'&&SELP&&!dlg.open){SELP=null;marks();}});

/* ---- PDF ---- */
async function pdfDlg(){
  let dir=PREF.bookDir||'',bleed=PREF.bookBleed!==false;
  if(!dir)try{dir=(await call({do:'list'})).dir;}catch(e){}
  openDlg(`<h2>${t('Vytvořit PDF')}</h2><label>${t('Uložit do složky')}</label><div class="row" style="flex-wrap:nowrap;margin:4px 0 12px"><input id="bDir" aria-label="${t('Uložit do složky')}" value="${esc(dir)}"><button id="bPick">${t('Vybrat')}</button></div>
    <label class="check"><input type="checkbox" id="bBleed"${bleed?' checked':''}> ${t('Spadávka 3 mm')}</label><p style="margin:4px 0 12px">${t('Přesah pro tiskárnu, který se po tisku ořízne. Na domácí tisk ho vypni.')}</p>
    <p>${t('Větší fotky se čtou z Monumentu v plné kvalitě, po jedné a s přestávkami. Může to trvat i desítky minut. Tuhle stránku mezitím nezavírej.')}</p><div class="btns"><button data-close>${t('Zrušit')}</button><button class="acc" id="bGo">${t('Vytvořit PDF')}</button></div>`);
  const keep=()=>{PREF.bookDir=$('#bDir').value.trim();PREF.bookBleed=$('#bBleed').checked;savePref();};
  $('#bPick').onclick=()=>{keep();pickFolder(PREF.bookDir,p=>{if(p){PREF.bookDir=p;savePref();}pdfDlg();});};
  $('#bGo').onclick=()=>{keep();make();};
}
/* Fotka pro tisk; kdyz Monument neodpovida, ceka se az dvacet minut. */
async function full(R,id,px,n){
  let waited=0;
  for(const s of [0,5,10,20,40,60]){await pause(s);const im=await once();if(im)return ready(im);}
  while(waited<1200){await pause(60);const im=await once();if(im)return ready(im);}
  throw new Error('Monument dlouho neodpovídá. Zkus to později, načtené fotky se nebudou číst znovu.');
  function ready(im){if(waited)R.main();return im;}
  async function pause(s){waited+=s;if(s)R.say(t('Monument teď neodpovídá, čekám na něj.'));for(let k=0;k<2*s;k++){if(R.stop.signal.aborted)throw new Error('');await wait(500);}}
  async function once(){
    let r,b;try{r=await fetch(`/api/book_photofile?id=${id}&px=${Math.ceil(px)}`,{signal:R.stop.signal});b=await r.blob();}catch(e){if(R.stop.signal.aborted)throw new Error('');return null;}
    if(r.status===503)return null;
    const bad=new Error(tf('Fotku na straně {0} se nepodařilo načíst. Vyměň ji, nebo to zkus znovu.',n+1));if(!r.ok)throw bad;
    const turn=+r.headers.get('X-Turn')||0,big=+r.headers.get('X-Long')>1.3*px;
    try{
      let im=await createImageBitmap(b);if(!big&&!turn)return im;
      // zmensit a dotocit rovnou, at se v pameti nedrzi obrovska fotka
      const k=Math.min(1,px/Math.max(im.width,im.height)),w=Math.round(im.width*k),h=Math.round(im.height*k),side=turn%180,cv=document.createElement('canvas');cv.width=side?h:w;cv.height=side?w:h;
      const g=cv.getContext('2d');g.imageSmoothingQuality='high';g.translate(cv.width/2,cv.height/2);g.rotate(turn*Math.PI/180);g.drawImage(im,-w/2,-h/2,w,h);im.close();return cv;
    }catch(e){throw bad;}
  }
}
const jpeg=cv=>new Promise((ok,no)=>cv.toBlob(async b=>b?ok(new Uint8Array(await b.arrayBuffer())):no(new Error('Obrázek se nepodařilo vytvořit')),'image/jpeg',.94));
/* Text jako jednobitova maska: v tisku ostry a nezavisly na pismech v tiskarne. */
function mask(T){
  const k=TEXT_DPI/25.4,cv=document.createElement('canvas'),g0=cv.getContext('2d'),w=write(g0,T,k)+2,h=T.s*1.6;
  cv.width=Math.ceil(w*k);cv.height=Math.ceil(h*k);const g=cv.getContext('2d',{willReadFrequently:true});write(g,T,k,w/2-T.x,h/2-T.y,'#000');
  const d=g.getImageData(0,0,cv.width,cv.height).data,row=cv.width+7>>3,out=new Uint8Array(row*cv.height);
  for(let y=0,a=3;y<cv.height;y++)for(let x=0;x<cv.width;x++,a+=4)if(d[a]>127)out[y*row+(x>>3)]|=128>>(x&7);
  return {row:{x:T.x-w/2,y:T.y-h/2,w:cv.width/k,h:cv.height/k,pw:cv.width,ph:cv.height,c:T.c,len:out.length},data:out};
}
async function sheetBody(R,n){
  const p=B.pages[n],look=L[n],head={bg:B.bg,images:[],masks:[]},parts=[];
  for(let i=0;i<look.cells.length;i++){
    if(!p.ph[i])continue;
    const c=look.cells[i],im=await full(R,p.ph[i].id,need(n,i)/25.4*DPI,n);R.step();
    const ph=spot(p.ph[i],look,i),k=kCrop(ph,im.width/im.height,c[2]/c[3]),have=(k?im.width*k.vx:Math.max(im.width,im.height*c[2]/c[3]))/(c[2]/25.4);
    if(have<LOW)R.low.add(n+1);
    const res=Math.min(DPI,Math.max(have,LOW))/25.4,cv=document.createElement('canvas');cv.width=Math.round(c[2]*res);cv.height=Math.round(c[3]*res);
    const g=cv.getContext('2d');kDraw(g,ph,im,0,0,cv.width,cv.height);if(dark(look,c))shade(g,cv.width,cv.height,dark(look,c));im.close?.();
    const raw=await jpeg(cv);head.images.push({x:c[0],y:c[1],w:c[2],h:c[3],pw:cv.width,ph:cv.height,len:raw.length});parts.push(raw);cv.width=0;
  }
  for(const T of look.texts)if(T.t){const m=mask(T);head.masks.push(m.row);parts.push(m.data);}
  const j=new TextEncoder().encode(JSON.stringify(head)),z=new Uint8Array(4);new DataView(z.buffer).setUint32(0,j.length);return new Blob([z,j,...parts]);
}
async function make(){
  if(RUN)return;
  const R=RUN={stop:new AbortController(),low:new Set(),n:0,of:B.pages.reduce((a,p)=>a+p.ph.length,0),say(x){if($('#bStat'))$('#bStat').textContent=x;},step(){this.n++;if($('#bProg'))$('#bProg').style.width=100*this.n/Math.max(1,this.of)+'%';}};
  openDlg(`<h2>${t('Vytvořit PDF')}</h2><div class="bar"><i id="bProg"></i></div><div class="muted" id="bStat" role="status"></div><p style="margin-top:12px">${t('Tohle běží jen v téhle stránce, nezavírej ji.')}</p><div class="btns"><button id="bStop">${t('Zastavit')}</button></div>`);
  $('#bStop').onclick=()=>R.stop.abort();const hold=e=>e.preventDefault();dlg.addEventListener('cancel',hold);let job=null,book=B;
  try{
    await flush();if(!B)throw new Error('');book=B;
    // rozmery fotek jsou jiste az z nahledu, proto musi byt vsechny nactene driv, nez se zacne kreslit
    await settle(R);job=(await call({do:'pdf',id:B.id,rev:B.rev,dir:PREF.bookDir,bleed:PREF.bookBleed})).job;
    for(let n=0;n<B.pages.length;n++){
      const say=R.main=()=>R.say(tf('Strana {0} z {1}',num(n+1),num(B.pages.length)));say();
      const data=await sheetBody(R,n);say();
      for(let k=0;;k++){
        if(R.stop.signal.aborted)throw new Error('');
        let r,d;try{r=await fetch(`/api/book_page?job=${job}&n=${n}`,{method:'POST',body:data,signal:R.stop.signal});d=await r.json();}catch(e){if(R.stop.signal.aborted||k>4)throw new Error(k>4?'Monument Studio neodpovídá. Běží ještě jeho okno?':'');await wait(2000);continue;}
        if(!r.ok)throw new Error(d.error);break;
      }
    }
    R.say(t('Ukládám PDF'));const d=await call({do:'pdf_done',job});job=null;done(book,d,[...R.low]);
  }catch(e){
    if(job)call({do:'pdf_stop',job}).catch(()=>{});dlg.close();e.message?fail(e):toast('Vytváření PDF se zastavilo');
  }finally{RUN=null;dlg.removeEventListener('cancel',hold);}
}
async function settle(R){
  for(let round=0;round<3;round++){
    const off=[];
    for(let n=0;n<B.pages.length;n++){const p=B.pages[n];for(const [i,h] of p.ph.entries()){
      if(R.stop.signal.aborted)throw new Error('');
      const im=await thumb(h.id).catch(()=>null);if(!im)continue;const r=im.width/im.height;if(Math.abs(Math.log(r/L[n].r[i]))>.03&&h.r!==+r.toFixed(4)){h.r=+r.toFixed(4);off.push(n);}
    }}
    if(!off.length)break;await relook([...new Set(off)]);
  }
  await flush();if(!B)throw new Error('');
}
function done(b,d,low){
  openDlg(`<h2>${t('PDF je hotové')}</h2><p style="overflow-wrap:anywhere">${esc(d.path)}<br>${esc(tf('{0}, stran {1}',bytes(d.size),num(d.pages)))}</p>${low.length?`<p class="bWarn">${esc(tf('Méně než 150 bodů na palec mají fotky na stranách {0}. V tisku můžou být méně ostré.',low.join(', ')))}</p>`:''}<div class="btns"><button data-close>${t('Zavřít')}</button></div>`);
  const r=dlg.querySelector('.btns');if(REMOTE)r.append(button(t('Stáhnout'),()=>see(b),'acc'));else r.append(button(t('Otevřít složku'),()=>see(b,true)),button(t('Otevřít PDF'),()=>see(b),'acc'));
}

/* ---- zalozeni knihy ---- */
/* o = {ids, title, person, exact: fotky uz clovek vybral} */
window.bookDlg=async o=>{
  const ids=o.ids.filter(i=>BYID.has(i)&&!BYID.get(i).v),n=ids.length;if(!n)return toast('Nejdřív vyber fotky, videa do knihy nejdou');
  let books=[];if(o.exact)try{books=(await call({do:'list'})).books;}catch(e){return fail(e);}
  const top=Math.min(n,300),all=o.exact&&n<=300,nums=[...new Set([30,60,100,150,200,300,top])].filter(k=>k<=top).sort((a,b)=>a-b);
  openDlg(`<form><h2>${t('Nová fotokniha')}</h2>${books.length?`<label>${t('Do které knihy?')}<select id="bBook" style="margin:4px 0 12px"><option value="">${t('Nová')}</option>${books.map(b=>`<option value="${b.id}">${esc(b.title)}</option>`).join('')}</select></label>`:''}
    <div id="bNew"><label>${t('Název')}<input id="bName" maxlength="120" style="margin:4px 0 12px" value="${esc(o.title||t('Fotokniha'))}"></label>
    ${all?'':`<label>${t('Nejvýš fotek')}<select id="bCount" style="margin-top:4px">${nums.map(k=>`<option${k===Math.min(60,top)?' selected':''} value="${k}">${num(k)}</option>`).join('')}</select></label><p style="margin:4px 0 12px">${t('Vybere je Studio: oblíbené, s lidmi a ostré, bez skoro stejných. Videa do knihy nejdou.')}</p>`}
    <label>${t('Formát')}<select id="bForm" style="margin:4px 0 12px">${options(FORMATS,PREF.bookFormat||'a4l')}</select></label><label>${t('Fotek na stránce')}<select id="bMany" style="margin-top:4px">${options(DENS,PREF.bookDens||2)}</select></label></div>
    <div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button class="acc" id="bMake">${t('Připravit knihu')}</button></div></form>`);
  const pick=$('#bBook');if(pick)pick.onchange=()=>{$('#bNew').hidden=!!pick.value;$('#bMake').textContent=t(pick.value?'Do fotoknihy':'Připravit knihu');};
  dlg.querySelector('form').onsubmit=async e=>{
    e.preventDefault();const b=$('#bMake');b.disabled=true;
    try{
      if(pick?.value){
        const id=+pick.value;if(dirty)await flush();const d=await call({do:'add',book:id,ids});dlg.close();clearSel();if(B?.id===id)B=null;
        return toast(d.added?tf('Přidáno do fotoknihy {0}',books.find(k=>k.id===id).title):'V téhle knize už jsou.',{action:'Otevřít knihu',run:()=>{location.hash='book/'+id;}});
      }
      b.textContent=t('Rozkládám fotky na stránky');PREF.bookFormat=$('#bForm').value;PREF.bookDens=+$('#bMany').value;savePref();
      const d=await call({do:'new',ids,count:all?n:+$('#bCount').value,title:$('#bName').value,format:PREF.bookFormat,density:PREF.bookDens,person:o.person,lang:LANG});dlg.close();location.hash='book/'+d.id;
    }catch(x){fail(x);if(b.isConnected){b.disabled=false;b.textContent=t('Připravit knihu');}}
  };
};
/* Tlacitko na strance alba, cloveka, vyletu, vzpominek a oblibenych. */
window.bookAction=()=>$('#actions').append(button('Fotokniha',()=>bookDlg({ids:LIST.map(i=>i.id),title:ROUTE.v==='favorites'?'':$('#title').textContent,person:ROUTE.v==='person'?ROUTE.id:undefined})));
if(CAT&&(ROUTE.v==='book'||isPhotos()))render();
})();
"""
