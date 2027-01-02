# -*- coding: utf-8 -*-
"""Zalozka Serie na strance Oprava data. Nacte se za dates.js a series.js a pouziva jejich funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'Série':'Series','Žádná série bez data tu není.':'There is no undated series here.',
'Fotky bez data, které vznikly spolu. Studio jim hledá čas podle podobných fotek z téže akce. Nic se nezapíše, dokud sérii neotevřeš a nepotvrdíš.':'Undated photos taken together. Studio looks for their time using similar photos from the same event. Nothing is written until you open a series and confirm it.',
'Bez rejstříku hledání v obsahu se poznají jen téměř stejné fotky, návrhů proto bude málo.':'Without the content search index only near-identical photos are recognized, so there will be few suggestions.',
'Hledám podobné fotky z téže akce':'Looking for similar photos from the same event','Čeká na hledání':'Waiting to be searched',
'{0} až {1}':'{0} to {1}','Hodiny fotoaparátu se posunou, rozestupy zůstanou.':'The camera clock is shifted, the gaps stay.',
'Podle podobné fotky: {0}, zbytek je odhad. Počítej s odchylkou desítek minut.':'By a similar photo: {0}, the rest is an estimate. Expect it to be off by tens of minutes.','Nejdelší úsek bez opory: {0}.':'Longest stretch without a match: {0}.',
'Shoduje se {0}.':'{0} agree.','Nejistý návrh, zkontroluj ho.':'Uncertain suggestion, check it.',
'Nejspíš z akce {0}. Přesný čas se z podobných fotek poznat nedá, nastav ho ručně podle fotek z téže doby.':'Probably from the event of {0}. Similar photos do not tell the exact time, set it by hand using photos from the same time.','Akci ani čas se nepodařilo spolehlivě poznat.':'Neither the event nor the time could be recognized reliably.',
'Nejspíš {0}':'Probably {0}','Jen zhruba: {0}':'Only roughly: {0}','Název souborů říká {0}.':'The file names say {0}.',
'Odhad vychází z toho, {0}. Podobně určené období sedělo ve zkoušce asi v 9 případech z 10.':'The estimate is based on {0}. Periods found this way were right in about 9 of 10 trials.','Odhad vychází z toho, {0}. Takhle široké období sedělo ve zkoušce asi v 8 případech z 10.':'The estimate is based on {0}. Periods this wide were right in about 8 of 10 trials.',
'Takové období sedělo ve zkoušce asi v 9 případech z 10.':'Such periods were right in about 9 of 10 trials.','Takhle široké období sedělo ve zkoušce asi v 8 případech z 10.':'Periods this wide were right in about 8 of 10 trials.',
'kdy jsou vyfocení stejní lidé':'when the same people were photographed','kdy vznikly podobné fotky':'when similar photos were taken','kdy se fotilo stejným fotoaparátem':'when the same camera was used','co se nahrálo těsně před sérií a po ní':'what was uploaded just before and after the series','jaký den je v názvu souborů':'the day in the file names',
'Fotky s datem, o které se odhad opírá':'Dated photos behind the estimate','stejní lidé':'same people','podobná fotka':'similar photo','nahráno vedle':'uploaded next to it',
'Zkontrolovat':'Check','Nastavit ručně':'Set by hand','i s druhou kopií {0}':'{0} with the second copy','{0} h {1} min':'{0} h {1} min',
'Tahle série se mezitím změnila, načti stránku znovu':'This series has changed meanwhile, reload the page',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.dser{padding:12px;margin:0 0 12px}.dser h3{margin:0}
.dser .row{display:grid;grid-template-columns:repeat(8,1fr);gap:4px;margin:8px 0}
.dser .row img{width:100%;aspect-ratio:1;object-fit:cover;background:var(--panel2);border-radius:4px;display:block}
.dser figure{margin:0;min-width:0}.dser figcaption{font-size:12px;color:var(--dim);margin-top:2px;overflow-wrap:anywhere}
.dser p{margin:0 0 8px}.dser .warn{color:#ffe2a0}
@media(max-width:700px){.dser .row{grid-template-columns:repeat(4,1fr)}}
</style>`);
/* Navrhy se hledaji po jednom a jen pro serie, ktere jsou videt; odchod ze stranky hledani zrusi. */
const DSER={wait:[],ac:null,eye:null};
function dSeriesStop(){DSER.wait=[];DSER.ac?.abort();DSER.ac=null;DSER.eye?.disconnect();}
async function dSeriesPump(){
  if(DSER.ac)return;
  while(DSER.wait.length){
    const {g,show}=DSER.wait.shift(),ac=DSER.ac=new AbortController();show('busy');
    let r;try{r=await api('/api/dates_series?key='+g.key,undefined,ac.signal);}catch(e){r={error:e.message};}
    if(DSER.ac!==ac)return;     // mezitim se zalozka prekreslila
    show(r);
  }
  DSER.ac=null;
}
const dSpan=s=>s<3600?tf('{0} min',Math.round(s/60)):tf('{0} h {1} min',Math.floor(s/3600),Math.round(s%3600/60));
/* Cas prvni a posledni fotky, jak ho ukaze i okno serie, a nejdelsi usek mezi oporami. */
const DBY={person:'kdy jsou vyfocení stejní lidé',look:'kdy vznikly podobné fotky',camera:'kdy se fotilo stejným fotoaparátem',beside:'co se nahrálo těsně před sérií a po ní',name:'jaký den je v názvu souborů'};
const DREF={person:'stejní lidé',look:'podobná fotka',beside:'nahráno vedle'};
/* Jen priblizne obdobi: jak je jiste, z ceho vyslo a fotky s datem, o ktere se opira. */
function dPeriodParts(p){
  const fmt=(s,o)=>new Date(s*1000).toLocaleDateString(LOC,{timeZone:'UTC',...o}),months=p.end-p.start<730*86400;
  const part=s=>fmt(s,months?{month:'long',year:'numeric'}:{year:'numeric'}),a=part(p.start),b=part(p.end),span=a===b?a:tf('{0} až {1}',a,b);
  return {head:tf(p.sure?'Nejspíš {0}':'Jen zhruba: {0}',span),name:p.named?tf('Název souborů říká {0}.',fmt(Date.UTC(2000,p.named[0]-1,p.named[1])/1000,{day:'numeric',month:'long'})):''};
}
function dPeriodText(p){
  const {head,name}=dPeriodParts(p),by=new Intl.ListFormat(LOC).format(Object.keys(DBY).filter(k=>p.by.includes(k)).map(k=>t(DBY[k])));
  return [`<p${p.sure?'':' class="warn"'}><b>${esc(head)}</b>${name?' '+esc(name):''}</p>`,
    `<p class="muted">${esc(tf(p.sure?'Odhad vychází z toho, {0}. Podobně určené období sedělo ve zkoušce asi v 9 případech z 10.':'Odhad vychází z toho, {0}. Takhle široké období sedělo ve zkoušce asi v 8 případech z 10.',by))}</p>`,
    p.refs.length?`<p class="muted" style="margin:0">${t('Fotky s datem, o které se odhad opírá')}:</p><div class="row">${p.refs.map(r=>`<figure><img alt="" ${dSrcOf(r.id)}><figcaption>${new Date(r.s*1000).toLocaleDateString(LOC,{timeZone:'UTC',dateStyle:'medium'})}<br>${t(DREF[r.why])}</figcaption></figure>`).join('')}</div>`:''];
}
/* Totez pro okno serie: co predvyplnit, nebo z jakych roku vybrat. */
function dGuess(p){
  const {head,name}=dPeriodParts(p);
  return {s:p.guess,days:p.guess==null?p.days:[],text:[head+'.',name,t(p.sure?'Takové období sedělo ve zkoušce asi v 9 případech z 10.':'Takhle široké období sedělo ve zkoušce asi v 8 případech z 10.')].filter(Boolean).join(' ')};
}
function dSeriesText(g,r){
  const text=[],at=r.pins.map(p=>p.s);
  const date=s=>new Date(s*1000).toLocaleDateString(LOC,{timeZone:'UTC',dateStyle:'medium'});
  if(!r.pins.length&&r.period)return dPeriodText(r.period);
  if(!r.pins.length)return [`<p class="warn">${r.day!=null?tf('Nejspíš z akce {0}. Přesný čas se z podobných fotek poznat nedá, nastav ho ručně podle fotek z téže doby.',date(r.day)===date(r.until)?date(r.day):tf('{0} až {1}',date(r.day),date(r.until))):t('Akci ani čas se nepodařilo spolehlivě poznat.')}</p>`];
  const own=g.ids.map(i=>BYID.get(i)?.s).filter(s=>s!=null);
  const lo=g.clock?Math.min(...own)+r.shift:Math.min(...at),hi=g.clock?Math.max(...own)+r.shift:Math.max(...at);
  text.push(`<p><b>${t('Návrh')}: ${lo===hi?dWhen(lo):tf('{0} až {1}',dWhen(lo),dWhen(hi))}</b></p>`);
  let more;
  if(g.clock)more=t('Hodiny fotoaparátu se posunou, rozestupy zůstanou.')+' '+tf('Shoduje se {0}.',items(r.pins.length));
  else{const gap=Math.max(0,...at.slice(1).map((s,n)=>s-at[n]));more=tf('Podle podobné fotky: {0}, zbytek je odhad. Počítej s odchylkou desítek minut.',items(r.pins.length))+(gap>=1800?' '+tf('Nejdelší úsek bez opory: {0}.',dSpan(gap)):'');}
  text.push(`<p class="muted">${esc(more)}</p>`);
  if(!r.sure)text.push(`<p class="warn">${t('Nejistý návrh, zkontroluj ho.')}</p>`);
  return text;
}
function dSeries(list){
  const m=$('#dMain');
  if(!list.length){m.innerHTML=`<div class="empty">${t('Žádná série bez data tu není.')}</div>`;return;}
  m.innerHTML=`<p class="muted" style="margin:0 0 12px">${t('Fotky bez data, které vznikly spolu. Studio jim hledá čas podle podobných fotek z téže akce. Nic se nezapíše, dokud sérii neotevřeš a nepotvrdíš.')}${DT.data.ai?'':' '+t('Bez rejstříku hledání v obsahu se poznají jen téměř stejné fotky, návrhů proto bude málo.')}</p>`;
  DSER.eye=new IntersectionObserver(l=>l.forEach(e=>{if(e.isIntersecting){DSER.eye.unobserve(e.target);DSER.wait.push(e.target.job);dSeriesPump();}}),{rootMargin:'200px'});
  list.forEach(g=>{
    const c=document.createElement('div'),n=g.ids.length,some=[...new Set(Array.from({length:Math.min(8,n)},(_,k)=>g.ids[Math.round(k*(n-1)/Math.max(1,Math.min(8,n)-1))]))];
    const name=i=>BYID.get(i)?.n||'',extra=n>g.count&&!g.clock;
    c.className='card dser';c.dataset.key=g.key;
    c.innerHTML=`<h3>${items(g.count)}${extra?` <span class="muted">(${tf('i s druhou kopií {0}',num(n))})</span>`:''}</h3><p class="muted" style="overflow-wrap:anywhere">${esc(tf('{0} až {1}',name(g.ids[0]),name(g.ids[n-1])))} · ${t(DWHY[g.why])}</p><div class="row">${some.map(i=>`<img alt="" ${dSrcOf(i)}>`).join('')}</div><div class="say" aria-live="polite"><p class="muted">${t('Čeká na hledání')}</p></div><div class="opts" style="margin:0"></div>`;
    const say=c.querySelector('.say'),bar=c.querySelector('.opts');
    const open=r=>seriesDlg(g.ids,{ids:g.ids,pins:r?.pins,day:r?.day??r?.period?.near,guess:r?.period&&dGuess(r.period),clock:g.clock,done:()=>dNext([])});
    const act=r=>{
      const b=button(t(r?.pins?.length?'Zkontrolovat':'Nastavit ručně'),()=>open(r),r?.pins?.length?'acc':'');
      const k=button(t(g.why==='none'?'Nechat bez data':'Datum je správně'),async()=>{
        k.disabled=true;
        try{await api('/api/dates',{do:'keep',ids:g.ids});toast('Fotka se už nebude nabízet',{action:'Vrátit',run:()=>api('/api/dates',{do:'keep',ids:g.ids,on:false}).then(()=>dNext([]),fail)});await dNext([]);}catch(e){k.disabled=false;fail(e);}
      });
      bar.replaceChildren(b,k);
    };
    c.job={g,show:r=>{
      if(r==='busy'){say.innerHTML=`<p class="muted">${t('Hledám podobné fotky z téže akce')}…</p>`;return;}
      if(r.error||!r.pins){say.innerHTML=`<p class="warn">${esc(t(r.error||'Tahle série se mezitím změnila, načti stránku znovu'))}</p>`;return;}
      say.innerHTML=dSeriesText(g,r).join('');act(r);say.querySelectorAll('img').forEach(m=>DEYE.observe(m));
    }};
    act(null);m.append(c);DSER.eye.observe(c);
  });
  dFill(()=>{});
}
if(dHere())render();
"""
