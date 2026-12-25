# -*- coding: utf-8 -*-
"""Stranka Oprava data. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, button, toast...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Bez data':'No date','Nesmyslné datum':'Wrong date','Datum jen v názvu':'Date only in the name','Opravené':'Fixed',
'Hledám fotky se špatným datem':'Looking for photos with a wrong date','Všechny fotky tu mají datum v pořádku.':'All photos here have a good date.','Zatím není nic opravené.':'Nothing has been fixed yet.',
'Opravit jde jen vlastní fotky. Přepni nahoře v menu na sebe.':'Only your own photos can be fixed. Switch to yourself at the top of the menu.',
'Tahle fotka':'This photo','Nemá žádné datum.':'It has no date.','Datum je v budoucnosti.':'The date is in the future.',
'Vypadá to na vynulované hodiny ve fotoaparátu.':'It looks like the camera clock was reset.','Digitální fotka nemůže být tak stará.':'A digital photo cannot be that old.',
'Datum zná jen název souboru, Monument ho nemá.':'Only the file name has the date, the Monument does not.',
'Podobné fotky s datem':'Similar photos with a date','Klikni na ty, které k ní opravdu patří. Datum se vezme z nich.':'Click the ones that really belong with it. The date is taken from them.',
'Hledám podobné fotky':'Looking for similar photos','Nic podobného s datem se nenašlo. Datum můžeš napsat ručně.':'Nothing similar with a date was found. You can type the date in.',
'téměř stejná':'near-identical','podobná':'similar','sousední číslo souboru':'neighboring file number','podobný obsah':'similar content','podobný čas':'similar time',
'Porovnáno je zatím {0} z {1} fotek. Víc podobných se najde, až porovnání v Úklidu doběhne.':'{0} of {1} photos are compared so far. More similar ones will turn up once the comparison in Clean-up finishes.','Otevřít Úklid':'Open Clean-up',
'Opravit zároveň':'Fix together','Další fotky se špatným datem, které k ní asi patří. Klikni na ty, které mají dostat stejné datum.':'More photos with a wrong date that probably belong with it. Click the ones that should get the same date.',
'Vybrat všechny':'Select all','Nové datum a čas':'New date and time','Převzít i místo: {0}':'Also take the place: {0}','Opravit datum':'Fix date','Opravit {0}':'Fix {0}',
'Datum je správně':'The date is right','Nechat bez data':'Leave without a date','Vybrané fotky jsou z různých dní, datum je podle nejpodobnější z nich.':'The selected photos are from different days, the date comes from the most similar one.',
'Datum je opravené':'The date is fixed','Datum opravené: {0}':'Dates fixed: {0}','{0} se nepovedlo':'{0} failed','Místo se doplní, až opravu zapíšeš do souboru.':'The place is added when you write the fix into the file.',
'Monument změnu ještě zpracovává.':'The Monument is still processing the change.','Fotka se už nebude nabízet':'The photo will not be offered again','Změna je vrácená':'The change is undone',
'Datum se mění v Monumentu. Uložený originál zůstává, jaký byl; opravené datum dostane do EXIF až soubor JPEG při exportu.':'The date changes on the Monument. The stored original stays as it was; the fixed date is written into EXIF when a JPEG is exported.',
'Jasné případy':'Clear cases','Tady je datum poznat z názvu souboru nebo z téměř stejné fotky. Projdi je, odklikni, co nesedí, a potvrď zbytek najednou.':'Here the date is clear from the file name or a near-identical photo. Look through them, click off what is wrong and confirm the rest at once.',
'Žádné další jasné případy tu nejsou.':'There are no more clear cases.','z názvu souboru':'from the file name','den z názvu, čas z vedlejší fotky':'day from the name, time from a neighboring photo','z téměř stejné fotky':'from a near-identical photo','ze sousedních čísel souborů':'from neighboring file numbers','hodina jen odhadem':'the hour is a guess',
'Opravit vybrané ({0})':'Fix selected ({0})','Opravit {0}?':'Fix {0}?','Zapíše se datum, které u nich vidíš. Fotkám bez data už Monument prázdné datum nejspíš nevrátí, opravit je na jiné půjde.':'The date shown on each will be written. The Monument probably cannot bring back an empty date, but it can be changed to another one.',
'Zobrazeno {0} z {1}, další se ukážou po potvrzení.':'Showing {0} of {1}, more appear after you confirm.','Návrhy se mezitím změnily, zkontroluj je znovu':'The suggestions have changed meanwhile, check them again',
'Nové datum zná zatím jen Monument.':'Only the Monument knows the new date so far.','Zapsat opravy přímo do souborů':'Write the fixes into the files',
'Návrh':'Suggestion','nebo':'or','Den a měsíc jsou v názvu nejisté, vyber správné datum.':'Day and month in the name are uncertain, pick the right date.','Podobná fotka má jiný den než název, zkontroluj datum.':'The similar photo is from another day than the name says, check the date.',
'původně {0}':'was {0}','bez data':'no date','Monument má teď jiné datum':'The Monument has a different date now','Čeká na zápis do souboru':'Waiting to be written into the file','Předchozí':'Previous','Další':'Next','bez náhledu':'no preview',
'Zadej datum':'Enter a date','Datum musí být od roku 1970 do dneška':'The date must be between 1970 and today','Tahle fotka už opravu nepotřebuje':'This photo no longer needs fixing',
'Některá z fotek by dostala datum mimo rozsah, oprav ji zvlášť':'One of the photos would get a date out of range, fix it separately','Tahle změna už je vrácená':'This change is already undone',
'Fotka je v Monumentu otočená nebo upravená a není to JPEG. Změna data by jí v Monumentu poškodila originál, proto zůstalo původní.':'The photo is rotated or edited on the Monument and is not a JPEG. Changing its date would damage its original on the Monument, so the date stayed as it was.',
'Fotka je v Monumentu otočená nebo upravená, vrácení data by jí v Monumentu poškodilo originál. Můžeš jí dát jiné datum, zapíše se do souboru.':'The photo is rotated or edited on the Monument, undoing the date would damage its original there. You can give it another date, which goes into the file.',
'U otočených nebo upravených fotek čeká datum na zápis do souboru: {0}.':'For rotated or edited photos the date is waiting to be written into the file: {0}.',
'Soubor dates.json je poškozený, oprava data je vypnutá':'The file dates.json is damaged, fixing dates is turned off',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.dt{max-width:1180px;padding-bottom:20px}
.dt .opts{margin-bottom:14px}
.dt h3{margin:20px 0 4px;font-size:14px}.dt h3+p{margin:0 0 10px;color:var(--dim)}
.dtop{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.dtop figure{margin:0;min-width:0}
.dtop .pic{height:min(44vh,430px);background:#08090c;border-radius:10px;display:flex;align-items:center;justify-content:center;overflow:hidden;color:var(--dim);text-align:center;padding:0}
.dtop .pic img{width:100%;height:100%;object-fit:contain}
.dtop figcaption{padding:7px 2px 0;overflow-wrap:anywhere}
.dgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:10px}
.dgrid button{padding:0;white-space:normal;overflow:hidden;text-align:left;display:block;border-width:2px}
.dgrid button.on{border-color:var(--acc)}
.dgrid img{width:100%;aspect-ratio:1;object-fit:cover;display:block;background:var(--panel2)}
.dgrid span{display:block;padding:5px 8px 7px;font-size:12px;line-height:1.35;overflow-wrap:anywhere}
.dgrid small{display:block;color:var(--dim);font-size:11px}
.dbar{position:sticky;bottom:-16px;margin:18px -16px -36px;padding:12px 16px;background:var(--panel);border-top:1px solid var(--line);display:flex;flex-wrap:wrap;gap:10px;align-items:center}
.dbar .hint{flex-basis:100%;margin:0;color:#ffe2a0}
@media(max-width:700px){.dtop .pic{height:34vh}.dgrid{grid-template-columns:repeat(auto-fill,minmax(100px,1fr))}}
</style>`);
let DT=null; // {data, tab, at, cur, refs, mates, last}: seznam vadnych fotek a rozdelana oprava
const DTABS=[['clear','Jasné případy'],['series','Série'],['none','Bez data'],['bad','Nesmyslné datum'],['name','Datum jen v názvu'],['fixed','Opravené']];
const DWHY={none:'Nemá žádné datum.',future:'Datum je v budoucnosti.',reset:'Vypadá to na vynulované hodiny ve fotoaparátu.',early:'Digitální fotka nemůže být tak stará.',name:'Datum zná jen název souboru, Monument ho nemá.'};
const DSIM={copy:'téměř stejná',look:'podobná',seq:'sousední číslo souboru',ai:'podobný obsah',time:'podobný čas'};
const dWhen=s=>s==null?t('bez data'):new Date(s*1000).toLocaleString(LOC,{timeZone:'UTC',dateStyle:'medium',timeStyle:'short'});
const dList=()=>DT.tab==='fixed'?DT.data.fixed:DT.tab==='clear'?DT.data.clear:DT.tab==='series'?DT.data.series||[]:DT.data.items.filter(i=>DT.tab==='bad'?!['none','name'].includes(i.why):i.why===DT.tab);
const dHere=()=>ROUTE.v==='dates';
async function datesPage(){
  $('#page').innerHTML='<div class="dt"></div>';
  if(!CAT){firstRun();return;}
  if(foreignView()){$('#page').innerHTML=`<div class="empty">${t('Opravit jde jen vlastní fotky. Přepni nahoře v menu na sebe.')}</div>`;return;}
  if(!DT)$('.dt').innerHTML='<div class="empty">Hledám fotky se špatným datem</div>';
  try{
    const data=await api('/api/dates');if(!dHere())return;
    DT=Object.assign(DT||{at:0,cur:null},{data});
    if(!DT.tab)DT.tab=(DTABS.find(([k])=>{DT.tab=k;return dList().length;})||DTABS[1])[0];
    dDraw();
  }catch(e){if(dHere())$('#page').innerHTML=`<div class="empty">${esc(t(e.message))}</div>`;}
}
/* Prohlizec drzi k serveru jen 6 spojeni. Obrazky si proto berou nejvys 4, nactou se, az kdyz jsou videt, a s odchodem
   od fotky se zrusi; jinak by na ne cekalo vsechno ostatni vcetne hledani a zapisu. */
const DPAUSE=150,DSEARCH=350; // ms bez dalsiho kliknuti, nez se zacne nacitat obrazek a hledat podobne fotky
const DIMG={wait:[],now:new Set(),timer:0};
const DEYE=new IntersectionObserver(l=>l.forEach(e=>{if(e.isIntersecting){DEYE.unobserve(e.target);DIMG.wait.push(e.target);dPump();}}),{rootMargin:'200px'});
const dSrcOf=id=>`data-src="${img(id)}"`;
function dPump(){
  while(DIMG.now.size<4&&DIMG.wait.length){
    const m=DIMG.wait.shift();if(!m.isConnected)continue;
    const bad=m.onerror,end=()=>{DIMG.now.delete(m);dPump();};
    DIMG.now.add(m);m.onload=end;m.onerror=()=>{end();bad?.call(m);};m.src=m.dataset.src;
  }
}
function dStop(all=true){
  clearTimeout(DIMG.timer);DEYE.disconnect();DIMG.wait=[];
  for(const m of [...DIMG.now])if(all||!m.isConnected){m.onload=m.onerror=null;m.removeAttribute('src');DIMG.now.delete(m);}
}
/* Prepise obsah a spusti nacitani. Obrazky, ktere uz v nem byly (i rozdelane), zustanou, ostatni rozdelane se zrusi. */
function dFill(write,pause=0){
  const main=$('#dMain'),old=new Map();
  main.querySelectorAll('img[src]').forEach(m=>{if(!m.complete||m.naturalWidth)old.set(m.dataset.src,m);});
  write();
  main.querySelectorAll('img[data-src]:not([src])').forEach(m=>{const o=old.get(m.dataset.src);if(o){old.delete(m.dataset.src);m.replaceWith(o);}});
  dStop(false);
  DIMG.timer=setTimeout(()=>{main.querySelectorAll('img[data-src]:not([src])').forEach(m=>DEYE.observe(m));dPump();},pause);
}
addEventListener('hashchange',()=>{if(!dHere()){dStop();window.dSeriesStop?.();DT?.cur?.ac?.abort();if(DT?.cur?.wait)DT.cur=null;}});
function dDraw(){
  if(!dHere()||!$('.dt'))return;dStop();window.dSeriesStop?.();
  const box=$('.dt'),list=dList();box.innerHTML='<div class="opts"></div><div id="dMain"></div>';
  const was=DT.tab;
  DTABS.forEach(([k,name])=>{DT.tab=k;const n=dList().length,b=button('',()=>{DT.tab=k;DT.at=0;DT.cur?.ac?.abort();DT.cur=null;dDraw();});b.innerHTML=`${esc(t(name))}<span>${num(n)}</span>`;b.classList.toggle('on',k===was);b.setAttribute('aria-pressed',k===was);box.firstChild.append(b);});
  DT.tab=was;$('#sub').textContent=['fixed','clear','series'].includes(was)||!list.length?'':num(Math.min(DT.at,list.length-1)+1)+' / '+num(list.length);
  if(was==='fixed')return dFixed(list);
  if(was==='clear')return dClear(list);
  if(was==='series')return window.dSeries?.(list);
  if(!list.length){$('#dMain').innerHTML='<div class="empty">Všechny fotky tu mají datum v pořádku.</div>';return;}
  DT.at=Math.max(0,Math.min(DT.at,list.length-1));
  const id=list[DT.at].id;
  if(DT.cur?.id===id)dOne();else{DT.cur?.ac?.abort();dLoad(id);}
}
function dGo(d){const n=dList().length;if(!n)return;DT.at=(DT.at+d+n)%n;DT.cur?.ac?.abort();DT.cur=null;dDraw();$('#page').scrollTop=0;}
/* Fotka bez otisku se porovnat neda; dopocita se z jednoho nahledu. */
async function dNear(id,signal){
  let d=await api('/api/dates_near?id='+id,undefined,signal);
  if(!d.look)try{await api('/api/looks',{rows:{[id]:await lookAt(id,document.createElement('canvas'),signal)}});d=await api('/api/dates_near?id='+id,undefined,signal);}catch(e){}
  return d;
}
async function dLoad(id){
  const it=dList()[DT.at];
  DT.cur={id,wait:true,n:it.n,why:it.why,s:BYID.get(id)?.s??null,refs:[],mates:[],pick:[],with:new Set(),show:null,ac:new AbortController()};dOne();
  const {signal}=DT.cur.ac;
  await new Promise(ok=>setTimeout(ok,DSEARCH));if(signal.aborted)return;
  try{const d=await dNear(id,signal);if(DT.cur?.id!==id)return;const g=d.guess;Object.assign(DT.cur,d,{wait:false,date:g&&!(g.alt?.length&&!g.sure)?g.s:null,pick:g?.ref?[g.ref]:[],show:g?.ref??null});}
  catch(e){if(DT.cur?.id!==id)return;DT.cur.wait=false;DT.cur.error=e.message;}
  if(dHere())dOne();
}
/* Datum z vybranych: z jednoho dne prostredek mezi krajnimi, jinak nejpodobnejsi (prvni v poradi). */
function dGuess(){
  const X=DT.cur,s=X.refs.filter(r=>X.pick.includes(r.id)).map(r=>r.s);X.mixed=false;
  if(!s.length){const g=X.guess;X.date=g&&!(g.alt?.length&&!g.sure)?g.s:null;return;}
  const a=Math.min(...s),b=Math.max(...s);X.mixed=b-a>86400;X.date=X.mixed?s[0]:Math.floor((a+b)/2);
}
const DSRC={name:'z názvu souboru',copy:'z téměř stejné fotky',seq:'ze sousedních čísel souborů'};
const dSrc=g=>t(g.src==='name'&&!g.rough&&!g.timed?'den z názvu, čas z vedlejší fotky':DSRC[g.src]);
const dPic=(id,size)=>`<img alt="" data-src="${img(id,size)}">`;
function dOne(){
  const X=DT.cur,main=$('#dMain'),last=X.refs.find(r=>r.id===X.show);if(!main)return;
  dFill(()=>{main.innerHTML=`<div class="dtop"><figure><div class="pic">${dPic(X.id,'fs')}</div><figcaption><b>${t('Tahle fotka')}</b> · ${esc(X.n||'')}<br><span class="muted">${t(DWHY[X.why])}${X.s!=null?' '+dWhen(X.s):''}</span></figcaption></figure>
    <figure><div class="pic">${last?dPic(last.id,last.v?'tn':'fs'):''}</div><figcaption>${last?`<b>${dWhen(last.s)}</b> · ${esc(last.n||'')}<br><span class="muted">${esc([last.why.map(w=>t(DSIM[w])).join(', '),last.place].filter(Boolean).join(' · '))}</span>`:''}</figcaption></figure></div>
    <h3>${t('Podobné fotky s datem')}</h3><p>${X.wait?t('Hledám podobné fotky'):X.error?esc(t(X.error)):t(X.refs.length?'Klikni na ty, které k ní opravdu patří. Datum se vezme z nich.':'Nic podobného s datem se nenašlo. Datum můžeš napsat ručně.')}</p><div class="dgrid" id="dRefs"></div>
    <div id="dMore"></div><div id="dMates"></div><div class="dbar"></div>`;
  main.querySelectorAll('.pic img').forEach(m=>m.onerror=()=>m.replaceWith(t('bez náhledu')));
  X.refs.forEach(r=>$('#dRefs').append(dTile(r,X.pick.includes(r.id),()=>{
    const on=X.pick.includes(r.id);X.pick=on?X.pick.filter(i=>i!==r.id):X.pick.concat(r.id);X.show=on?X.pick[X.pick.length-1]??null:r.id;dGuess();dKeep();})));
  const D=DT.data;
  if(!X.wait&&D.seen<D.photos){$('#dMore').innerHTML=`<p class="muted">${tf('Porovnáno je zatím {0} z {1} fotek. Víc podobných se najde, až porovnání v Úklidu doběhne.',num(D.seen),num(D.photos))} <a href="#cleanup">${t('Otevřít Úklid')}</a></p>`;}
  if(X.mates.length){
    const all=X.mates.every(m=>X.with.has(m.id));
    $('#dMates').innerHTML=`<h3>${t('Opravit zároveň')}</h3><p>${t('Další fotky se špatným datem, které k ní asi patří. Klikni na ty, které mají dostat stejné datum.')}</p><div class="dgrid"></div>`;
    const g=$('#dMates .dgrid');X.mates.forEach(m=>g.append(dTile(m,X.with.has(m.id),()=>{X.with.has(m.id)?X.with.delete(m.id):X.with.add(m.id);dKeep();})));
    if(X.mates.length>1)$('#dMates p').append(' ',button(t(all?'Zrušit výběr':'Vybrat všechny'),()=>{X.with=new Set(all?[]:X.mates.map(m=>m.id));dKeep();}));
  }},X.wait?DPAUSE:0);
  dBar();
}
/* prekresleni bez skoku stranky */
function dKeep(){const p=$('#page'),y=p.scrollTop,f=document.activeElement?.dataset?.d;dOne();p.scrollTop=y;if(f)document.querySelector(`[data-d="${f}"]`)?.focus({preventScroll:true});}
function dTile(r,on,run){
  const b=button('',run,on?'on':'');b.dataset.d=r.id;b.setAttribute('aria-pressed',on);b.title=r.n||'';
  b.innerHTML=`<img alt="" ${dSrcOf(r.id)}><span>${r.v?'▶ ':''}${dWhen(r.s)}<small>${esc([r.why.map(w=>t(DSIM[w])).join(', '),r.place].filter(Boolean).join(' · '))}</small></span>`;
  return b;
}
function dBar(){
  const X=DT.cur,bar=$('.dbar'),g=X.guess;bar.innerHTML='';
  if(g){
    const row=document.createElement('div');row.className='opts';row.style.cssText='flex-basis:100%;margin:0;align-items:center';
    const open=g.alt?.length&&!g.sure,ref=X.refs.find(r=>r.id===g.ref),opts=[[g.s,dSrc(g)],...(open?g.alt.map(s=>[s,dSrc(g)]):[])];
    if(g.src==='name'&&ref&&Math.abs(ref.s-g.s)>59)opts.push([ref.s,DSIM[ref.why[0]]]);
    row.append(t('Návrh')+':');
    opts.forEach(([s,src])=>{const b=button('',()=>{X.date=s;X.mixed=false;dBar();},X.date===s?'on':'');b.setAttribute('aria-pressed',X.date===s);b.innerHTML=`${dWhen(s)}<span>${esc(t(src))}</span>`;row.append(b);});
    if(g.rough)row.insertAdjacentHTML('beforeend',`<span class="muted">${t('hodina jen odhadem')}</span>`);
    bar.append(row);
    const warn=open?'Den a měsíc jsou v názvu nejisté, vyber správné datum.':g.src==='name'&&!g.sure?'Podobná fotka má jiný den než název, zkontroluj datum.':'';
    if(warn)bar.insertAdjacentHTML('beforeend',`<p class="muted" style="flex-basis:100%;margin:0;color:#ffe2a0">${t(warn)}</p>`);
  }
  const from=X.placed?null:X.refs.find(r=>X.pick.includes(r.id)&&r.loc&&r.place),n=X.with.size+1;
  if(X.mixed)bar.insertAdjacentHTML('beforeend',`<p class="hint">${t('Vybrané fotky jsou z různých dní, datum je podle nejpodobnější z nich.')}</p>`);
  bar.insertAdjacentHTML('beforeend',`<label for="dDate">${t('Nové datum a čas')}</label><input type="datetime-local" id="dDate" step="1" min="1970-01-02T00:00:00" max="${new Date(Date.now()+864e5).toISOString().slice(0,19)}">`);
  const inp=$('#dDate'),ok=button(n>1?tf('Opravit {0}',items(n)):t('Opravit datum'),()=>dFix(from),'acc');
  if(X.date!=null)inp.value=new Date(X.date*1000).toISOString().slice(0,19);
  inp.oninput=()=>{const v=Date.parse(inp.value+(inp.value.length===16?':00Z':'Z'));X.date=isNaN(v)?null:Math.floor(v/1000);X.mixed=false;bar.querySelector('.hint')?.remove();ok.disabled=X.date==null||X.busy;};
  if(from){const l=document.createElement('label');l.className='check';l.innerHTML=`<input type="checkbox" ${X.noPlace?'':'checked'}><span>${esc(tf('Převzít i místo: {0}',from.place))}</span>`;l.firstChild.onchange=e=>{X.noPlace=!e.target.checked;};bar.append(l);}
  ok.disabled=X.date==null||X.wait||!!X.error||!!X.busy;
  const keep=button(t(X.why==='none'?'Nechat bez data':'Datum je správně'),dRight);keep.disabled=X.wait||!!X.busy;if(X.why==='name')keep.hidden=true;
  const sp=document.createElement('span');sp.className='sp';
  bar.append(ok,keep,sp,button(t('Předchozí'),()=>dGo(-1)),button(t('Další'),()=>dGo(1)));
  bar.insertAdjacentHTML('beforeend',`<p class="muted" style="flex-basis:100%;margin:0;font-size:12px">${t('Datum se mění v Monumentu. Uložený originál zůstává, jaký byl; opravené datum dostane do EXIF až soubor JPEG při exportu.')}</p>`);
}
/* Hotove fotky zmizi ze seznamu a na jejich miste je dalsi. */
async function dNext(gone){
  const now=dList()[DT.at]?.id;
  if(gone.includes(now))DT.cur=null;
  try{DT.data=await api('/api/dates');}catch(e){DT.data.items=DT.data.items.filter(i=>!gone.includes(i.id));DT.data.clear=DT.data.clear.filter(i=>!gone.includes(i.id));}
  const at=dList().findIndex(i=>i.id===DT.cur?.id);if(at>=0)DT.at=at;
  dDraw();if(dHere()&&at<0)$('#page').scrollTop=0;
}
const dUndo=ids=>api('/api/dates',{do:'undo',ids}).then(r=>{
  toast(t('Změna je vrácená')+(r.failed?' '+tf('{0} se nepovedlo',items(r.failed))+'.':''),{err:!!r.failed});DT.cur=null;return dNext([]);},fail);
async function dFix(from){
  const X=DT.cur;if(X.busy)return;X.busy=true;dBar();document.body.style.cursor='progress';
  try{
    const r=await api('/api/dates',{do:'fix',id:X.id,mates:[...X.with],refs:X.pick,s:X.date,place:from&&!X.noPlace?from.id:null});
    await dDone(r);
  }catch(e){fail(e);X.busy=false;if(DT.cur===X&&dHere()&&$('.dbar'))dBar();}
  finally{document.body.style.cursor='';}
}
async function dRight(){
  const id=DT.cur.id;
  try{await api('/api/dates',{do:'keep',ids:[id]});toast('Fotka se už nebude nabízet',{action:'Vrátit',run:()=>api('/api/dates',{do:'keep',ids:[id],on:false}).then(()=>dNext([]),fail)});await dNext([id]);}catch(e){fail(e);}
}
/* Jasne pripady: vedle sebe fotka a to, podle ceho je datum; potvrdi se jen to, co je videt. */
function dClear(list){
  const m=$('#dMain'),part=list.slice(0,48),off=DT.off||(DT.off=new Set());
  if(!list.length){m.innerHTML=`<div class="empty">${t('Žádné další jasné případy tu nejsou.')}</div>`;return;}
  m.innerHTML=`<p class="muted" style="margin:0 0 12px">${t('Tady je datum poznat z názvu souboru nebo z téměř stejné fotky. Projdi je, odklikni, co nesedí, a potvrď zbytek najednou.')}</p><div class="dgrid" style="grid-template-columns:repeat(auto-fill,minmax(230px,1fr))"></div><div class="dbar"></div>`;
  const bar=$('.dbar'),go=button('',()=>{
    const pick=part.filter(x=>!off.has(x.id)).map(x=>({id:x.id,s:x.s}));
    ask(tf('Opravit {0}?',items(pick.length)),t('Zapíše se datum, které u nich vidíš. Fotkám bez data už Monument prázdné datum nejspíš nevrátí, opravit je na jiné půjde.'),t('Opravit datum'),()=>dMany(pick,go));
  },'acc'),count=()=>{const n=part.filter(x=>!off.has(x.id)).length;go.textContent=tf('Opravit vybrané ({0})',num(n));go.disabled=!n;};
  part.forEach(x=>{
    const b=button('',()=>{off.has(x.id)?off.delete(x.id):off.add(x.id);paint();count();}),paint=()=>{b.classList.toggle('on',!off.has(x.id));b.setAttribute('aria-pressed',!off.has(x.id));b.style.opacity=off.has(x.id)?.45:1;};
    b.title=x.n||'';b.dataset.d=x.id;
    b.innerHTML=`<div style="display:flex;gap:2px">${[x.id,x.ref].filter(Boolean).map(i=>`<img alt="" ${dSrcOf(i)} style="flex:1;min-width:0;height:150px;aspect-ratio:auto;object-fit:contain">`).join('')}</div><span><b>${dWhen(x.s)}</b><small>${esc([dSrc(x),x.rough&&t('hodina jen odhadem'),x.place].filter(Boolean).join(' · '))}<br>${esc(x.n||'')}${x.old!=null&&x.old!==x.s?'<br>'+esc(tf('původně {0}',dWhen(x.old))):''}</small></span>`;
    paint();$('#dMain .dgrid').append(b);
  });
  dFill(()=>{});
  bar.append(go);if(list.length>part.length)bar.insertAdjacentHTML('beforeend',`<span class="muted">${tf('Zobrazeno {0} z {1}, další se ukážou po potvrzení.',num(part.length),num(list.length))}</span>`);
  count();
}
async function dMany(pick,go){
  go.disabled=true;document.body.style.cursor='progress';
  try{dDone(await api('/api/dates',{do:'fix_many',items:pick}));}catch(e){fail(e);await dNext([]);}
  finally{document.body.style.cursor='';}
}
function dDone(r){
  const text=[(r.done.length>1?tf('Datum opravené: {0}',items(r.done.length)):t('Datum je opravené'))+'.'];
  if(r.failed)text.push(tf('{0} se nepovedlo',items(r.failed))+'.');
  if(r.placed)text.push(t('Místo se doplní, až opravu zapíšeš do souboru.'));
  if(r.held)text.push(tf('U otočených nebo upravených fotek čeká datum na zápis do souboru: {0}.',num(r.held)));
  if(r.stale)text.push(t('Monument změnu ještě zpracovává.'));
  toast(text.join(' '),{link:r.placed||r.held?['Opravy do souborů','#filefix']:null,action:'Vrátit',run:()=>dUndo(r.done)});
  return dNext(r.done);
}
function dFixed(list){
  const m=$('#dMain');
  if(!list.length){m.innerHTML='<div class="empty">Zatím není nic opravené.</div>';return;}
  m.innerHTML=`<p class="muted" style="margin:0 0 12px">${t('Nové datum zná zatím jen Monument.')} <a href="#filefix">${t('Zapsat opravy přímo do souborů')}</a></p><div class="dgrid"></div>`;
  list.slice(0,300).forEach(f=>{
    const d=document.createElement('div');d.className='card';d.style.cssText='padding:0;margin:0;overflow:hidden';
    d.innerHTML=`<img alt="" ${dSrcOf(f.id)}><span title="${esc(f.n||'')}">${dWhen(f.s)}<small>${esc(tf('původně {0}',dWhen(f.old)))}${f.held?'<br>'+t('Čeká na zápis do souboru'):f.wait?'<br>'+t('Monument má teď jiné datum'):''}</small></span>`;
    const b=button('Vrátit',()=>{b.disabled=true;dUndo([f.id]).then(()=>{b.disabled=false;});});b.style.cssText='margin:0 8px 8px;padding:3px 11px';d.append(b);m.lastChild.append(d);});
  dFill(()=>{});
}
if(dHere())render();
"""
