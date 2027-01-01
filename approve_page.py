# -*- coding: utf-8 -*-
"""Stranka Ke schvaleni: prehled, co ceka na potvrzeni, a prochazeni po jednom ve velkem. Nacte se za skripty stranek,
jejichz funkce a potvrzeni pouziva (komprese, dates.js, file_fix.js, guard.js)."""
JS = r"""'use strict';
Object.assign(EN,{
'Zmenšená videa':'Compressed videos','Opravené a otočené soubory':'Fixed and turned files','Navržené obličeje':'Suggested faces','Navržená data':'Suggested dates','Navržená otočení':'Suggested turns',
'Studio video zmenšilo. Když ho potvrdíš, nahradí v Monumentu originál a ten půjde do koše.':'Studio made the video smaller. Once you confirm, it replaces the original on the Monument and the original goes to the trash.',
'V Monumentu jsou obě verze. Když novou potvrdíš, původní půjde do koše.':'The Monument holds both versions. Once you confirm the new one, the original goes to the trash.',
'Monument si myslí, že na fotkách poznal tyhle lidi.':'The Monument thinks it recognized these people.',
'Datum je poznat z názvu souboru nebo z téměř stejné fotky.':'The date is clear from the file name or from a near-identical photo.',
'Fotky, které nejspíš leží na boku. Otočená se pak ještě vrátí sem k porovnání, než původní půjde do koše.':'Photos that probably lie on their side. A turned JPEG comes back here for comparison before the original goes to the trash.',
'Projít ve velkém ({0})':'Go through in large ({0})','Projít všechno ({0})':'Go through everything ({0})','Otevřít přehled':'Open the overview',
'Nic nečeká na tvoje schválení.':'Nothing is waiting for your approval.','Zjišťuji, co čeká na schválení':'Checking what is waiting for approval',
'Uvidíš vždycky jednu věc přes celou obrazovku. Co přeskočíš, zůstane tady.':'You see one thing at a time across the whole screen. What you skip stays here.',
'Monument teď nefunguje. Tohle půjde schválit, až bude zase v pořádku.':'The Monument is not working now. This can be approved once it is well again.',
'Monument teď nefunguje. Schválit to můžeš, provede se to, až bude zase v pořádku.':'The Monument is not working now. You can approve this, it will be done once it is well again.',
'Bez jasného návrhu':'Without a clear suggestion','Tady musíš rozhodnout víc než ano nebo ne, proto to nahoře nepočítám.':'These take more than a yes or no, so they are not counted above.',
'Nejisté otočení':'Uncertain turns','Datum k ručnímu doplnění':'Dates to fill in by hand','Nepojmenované skupiny obličejů':'Unnamed groups of faces','Fotky upravené v mobilu':'Photos edited on the phone',
'{0} z {1}':'{0} of {1}','Přeskočit':'Skip','Otočit':'Turn','Zpátky':'Back','Ano':'Yes','Hotovo, nic dalšího tu nečeká.':'Done, nothing else is waiting here.','Přeskočeno: {0}.':'Skipped: {0}.','Projít přeskočené':'Go through the skipped ones',
'Porovnat s originálem':'Compare with the original','Originál půjde do koše Monumentu, odkud ho jde obnovit.':'The original goes to the trash on the Monument and can be restored from there.',
'Klepni na místo, které chceš vidět zblízka. Přiblíží se na obou fotkách, tažením se posuneš.':'Tap the spot you want to see up close. Both photos zoom in, drag to move.',
'Otočená fotka':'Turned photo','Velkou fotku se nepodařilo načíst, bez ní to potvrdit nejde.':'The large photo could not be loaded, it cannot be confirmed without it.','Načíst znovu':'Load again',
'Je to {0}?':'Is this {0}?','Klepni na obličeje, které sem nepatří.':'Tap the faces that do not belong here.','Takhle {0} vypadá':'This is what {0} looks like','Ano, všechny':'Yes, all','Potvrdit vybrané ({0})':'Confirm the selected ({0})',
'Zobrazeno {0} nejčastějších z {1}, zbytek se nabídne příště.':'Showing the {0} most frequent of {1}, the rest is offered next time.',
'Navržené datum':'Suggested date','Podle téhle fotky':'Based on this photo','Nechat, jak je':'Leave as it is','Otočit doprava o čtvrt otáčky':'Turn right by a quarter',
'Datum zůstane, jak je':'The date stays as it is','Otočení je zařazené':'The turn is queued','Fotka zůstane, jak je':'The photo stays as it is','Nové video':'New video',
'Video se nahradí, až na něj přijde řada':'The video will be replaced when its turn comes','Původní fotka půjde do koše':'The original photo goes to the trash','Zmenšené video je zahozené':'The compressed video is discarded','Novou verzi jsem dal do koše':'The new version is in the trash',
'Originál půjde do koše':'The original goes to the trash','Prohlížeč video neumí přehrát.':'The browser cannot play the video.',
'A = ano, N = ne, šipka doprava = přeskočit, Esc = zavřít':'Y = yes, N = no, right arrow = skip, Esc = close',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.ap{max-width:760px}
.apstrip{display:flex;gap:6px;margin:12px 0;overflow:hidden}.apstrip img{width:92px;height:92px;flex:none;object-fit:cover;border-radius:8px;background:var(--panel2)}
.ap .card h2 span{color:var(--dim);font-weight:400}.ap .held{color:#ffe2a0}
.apmore a{display:flex;justify-content:space-between;gap:12px;padding:9px 0;border-top:1px solid var(--line);color:var(--txt);text-decoration:none}.apmore a:hover b{color:var(--acc)}.apmore b{font-weight:500}
#ap{position:fixed;inset:0;background:#08090c;z-index:60;display:flex;flex-direction:column;outline:0}
#ap .vtop{flex:none}#apPos{color:var(--dim);white-space:nowrap;font-variant-numeric:tabular-nums}
#apBody{flex:1;min-height:0;display:flex;gap:8px;padding:0 10px}
#apBody figure{flex:1 1 0;min-width:0;min-height:0;margin:0;display:flex;flex-direction:column}
#apBody figcaption{flex:none;padding:2px 2px 6px;font-size:13px;color:var(--dim);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.apPic{flex:1;min-height:0;position:relative;overflow:hidden;border-radius:8px;background:var(--panel);container-type:size}
.apPic img,.apPic video{position:absolute;left:50%;top:50%;width:100cqw;height:100cqh;object-fit:contain;transform:translate(-50%,-50%) rotate(var(--r,0deg));background:none}
.apPic img.side{width:100cqh;height:100cqw}
#apBody.zoomable .apPic{cursor:zoom-in;touch-action:none;user-select:none}#apBody.zoomable .apPic img{left:0;top:0;transform:scale(var(--z,1));transform-origin:var(--x,50%) var(--y,50%)}
#apBody.in .apPic{cursor:grab}
#apText{flex:none;padding:10px 14px 0;text-align:center;overflow-wrap:anywhere;max-height:30vh;overflow:auto}#apText b{font-size:17px}#apText p{margin:3px 0 0;color:var(--dim)}#apText .warn{color:#ffe2a0}
#apBar{flex:none;display:flex;justify-content:center;flex-wrap:wrap;gap:10px;padding:12px 14px calc(14px + env(safe-area-inset-bottom))}#apBar>button{min-height:46px;padding:9px 20px;min-width:130px}
.apFaces{flex:1;overflow:auto;display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;align-content:start;padding:3px}
.apFaces.few{grid-template-columns:repeat(auto-fit,minmax(150px,300px));justify-content:center;align-content:center}
.apFaces button{padding:0;border:0;border-radius:12px;overflow:hidden;aspect-ratio:1;position:relative;opacity:.3}.apFaces button.on{opacity:1;box-shadow:0 0 0 2px var(--acc)}
.apFaces em{position:absolute;right:6px;bottom:5px;font-style:normal;font-size:12px;background:#000b;border-radius:5px;padding:0 6px}
#apBody .apWho{flex:0 0 min(26%,240px)}.apWho img{width:100%;aspect-ratio:1;object-fit:cover;border-radius:12px}
/* hlaseni nesmi zakryt fotku, o ktere se prave rozhoduje: jen posledni a v horni liste */
body.apOn #toasts{bottom:auto;top:4px;right:8px;max-width:calc(100vw - 110px)}body.apOn .toast:not(:last-child):not(.err){display:none}body.apOn .toast{padding:6px 10px;font-size:13px}
@media(max-width:760px),(orientation:portrait){
  #apBody{flex-direction:column}#apBody.tall{flex-direction:row}
  #apBar{gap:8px;padding-top:10px}#apBar>button{flex:1 1 30%;min-width:0;padding:9px 6px;white-space:normal}#apBar>button.acc{flex-basis:100%;order:-1}
  #apBody .apWho{flex:none;flex-direction:row-reverse;justify-content:flex-end;align-items:center;gap:12px}.apWho img{width:84px;height:84px}.apFaces{grid-template-columns:repeat(auto-fill,minmax(104px,1fr))}
  .apstrip img{width:72px;height:72px}
}
</style>`);
(()=>{
/* data = navrhy ze serveru, gone = rozhodnute, jen se to jeste uklada; rozhodnuti se posilaji po jednom (line) */
const AP={data:null,at:0,down:false,gone:new Set(),busy:0,line:Promise.resolve()};
let R=null;         // otevrene prochazeni: {el, list, at, total, skipped, x, held}
const KINDS=[
  {k:'video',name:'Zmenšená videa',page:'compress',about:'Studio video zmenšilo. Když ho potvrdíš, nahradí v Monumentu originál a ten půjde do koše.',count:'videos'},
  {k:'file',name:'Opravené a otočené soubory',page:'filefix',about:'V Monumentu jsou obě verze. Když novou potvrdíš, původní půjde do koše.'},
  {k:'face',name:'Navržené obličeje',page:'people',about:'Monument si myslí, že na fotkách poznal tyhle lidi.'},
  {k:'date',name:'Navržená data',page:'dates',about:'Datum je poznat z názvu souboru nebo z téměř stejné fotky.'},
  {k:'turn',name:'Navržená otočení',page:'turns',about:'Fotky, které nejspíš leží na boku. Otočená se pak ještě vrátí sem k porovnání, než původní půjde do koše.'}];
const here=()=>ROUTE.v==='approve';
/* Co ceka, ve stejnem tvaru pro vsechny druhy: {kind, k: klic, v: puvodni zaznam, id: fotka} */
function waiting(kind){
  const d=AP.data,of={
    video:()=>!CMP?[]:CMP.jobs.filter(j=>['review','ready'].includes(j.state)).map(j=>[j.state+j.id,j,j.id]),
    file:()=>!FF?[]:FF.review.map(j=>[j.id,j,j.new_id]),
    face:()=>!CAT?[]:CAT.people.filter(p=>p.ask).map(p=>[p.id,p,null]),
    date:()=>!d?[]:d.dates.clear.map(x=>[x.id,x,x.id]),
    turn:()=>!d?[]:d.turns.clear.map(x=>[x.id,x,x.id])}[kind]();
  return of.map(([k,v,id])=>({kind,k:kind+k,v,id})).filter(x=>!AP.gone.has(x.k));
}
/* U techto druhu se pri vypadku neda nic videt ve velkem, nebo by se zapisovalo hned. Videa a otoceni maji vlastni frontu, ktera pocka. */
const held=x=>AP.down&&(['file','face','date'].includes(x.kind)||x.v.state==='review');
const nFile=()=>!FF?0:Math.max(waiting('file').length,FF.n.review-[...AP.gone].filter(k=>k.startsWith('file')).length);
const nOf=k=>k==='file'?nFile():waiting(k).length;
let shown='';
window.apCount=()=>{
  COUNTS.dates=nOf('date');COUNTS.turns=nOf('turn');COUNTS.faces=nOf('face');COUNTS.approve=KINDS.reduce((n,K)=>n+nOf(K.k),0);
  const now=JSON.stringify([COUNTS.approve,COUNTS.dates,COUNTS.turns,COUNTS.faces,COUNTS.compress,COUNTS.filefix]);
  if(now!==shown){shown=now;if(here())draw();}
};
let loading=null;
function load(){
  return loading??=api('/api/approve').then(d=>{AP.data=d;AP.at=Date.now();AP.rev=REV;},e=>{if(here()&&!AP.data)fail(e);}).finally(()=>{loading=null;drawCounts();if(here()&&!R)draw();});
}
/* Po zmene knihovny se navrhy prepocitavaji: na strance brzy, jinde jen obcas, at to nebrzdi zbytek Studia. */
window.apSeen=()=>{drawCounts();if(!R&&AP.rev!==REV&&Date.now()-AP.at>(here()?15e3:6e5))load();};
window.approvePage=()=>{
  if(!CAT){close();firstRun();return;}
  $('#page').innerHTML='<div class="ap" id="apTop"></div>';draw();
  const go=()=>{if(here()&&ROUTE.id!=null&&!R)open(ROUTE.id);};
  if(ROUTE.id==null)close();
  const fresh=Promise.all([load(),CMP||api('/api/compress').then(cmpSet,()=>{}),api('/api/filefix').then(r=>{FF=r;ffPoll();},()=>{})]).then(()=>{drawCounts();if(here()&&!R)draw();});
  AP.data&&CMP&&FF?go():fresh.then(go);
};
addEventListener('hashchange',e=>{if(!here()){close();if(/#(dates|turns)/.test(e.oldURL))load();}});
addEventListener('beforeunload',e=>{if(AP.busy)e.preventDefault();});

/* ---- prehled ---- */
const thumb=x=>x.kind==='face'?pthumb(x.v):`<img alt="" loading="lazy" src="${img(x.id)}">`;
function draw(){
  const box=$('#apTop');if(!box||!here())return;box.innerHTML='';
  const all=KINDS.map(K=>({...K,xs:waiting(K.k),n:nOf(K.k),err:AP.data?.[K.k+'s']?.error})),sum=all.reduce((s,K)=>s+K.n,0);
  const card=html=>{const c=document.createElement('div');c.className='card';c.innerHTML=html;box.append(c);return c;};
  const row=(c,...b)=>{const r=document.createElement('div');r.className='row';r.append(...b.filter(Boolean));c.append(r);};
  const able=all.reduce((s,K)=>s+K.xs.filter(x=>!held(x)).length,0);
  if(sum){
    if(all.filter(K=>K.n).length>1){const c=card(`<p class="muted" style="margin:0 0 12px">${t('Uvidíš vždycky jednu věc přes celou obrazovku. Co přeskočíš, zůstane tady.')}</p>`),b=button(tf('Projít všechno ({0})',num(able)),()=>{location.hash='approve/0';},'acc');b.disabled=!able;row(c,b);}
  }else box.insertAdjacentHTML('beforeend',`<div class="empty">${t(AP.data?'Nic nečeká na tvoje schválení.':'Zjišťuji, co čeká na schválení')}</div>`);
  all.forEach((K,i)=>{
    if(K.err)return card(`<h2>${t(K.name)}</h2><p style="margin:0">${esc(t(K.err))}</p>`);
    if(!K.n)return;
    const free=K.xs.filter(x=>!held(x)),c=card(`<h2>${t(K.name)} <span>${num(K.n)}</span></h2><p class="muted" style="margin:0">${t(K.about)}</p>${AP.down?`<p class="held" style="margin:8px 0 0">${t(free.length?'Monument teď nefunguje. Schválit to můžeš, provede se to, až bude zase v pořádku.':'Monument teď nefunguje. Tohle půjde schválit, až bude zase v pořádku.')}</p>`:''}<div class="apstrip" aria-hidden="true">${K.xs.slice(0,8).map(thumb).join('')}</div>`);
    c.querySelectorAll('.apstrip img').forEach(m=>m.onerror=()=>m.remove());
    const b=button(tf('Projít ve velkém ({0})',num(free.length)),()=>{location.hash='approve/'+(i+1);},'acc');b.disabled=!free.length;
    const safe=K.k==='video'?K.xs.map(x=>x.v).filter(j=>j.state==='ready'&&cmpSafe(j)):[];
    row(c,b,safe.length>1&&button(tf('Nahradit ta bez viditelného rozdílu ({0})',num(safe.length)),()=>compressReplace(safe)),button(t('Otevřít přehled'),()=>{location.hash=K.page;},'ghost'));
  });
  const more=[['turns','Nejisté otočení',AP.data?.turns.other],['dates','Datum k ručnímu doplnění',AP.data?.dates.other],['people','Nepojmenované skupiny obličejů',CAT.groups.length],['filefix','Fotky upravené v mobilu',FF?.n.edited],['cleanup/'+CTABS.findIndex(x=>x[0]==='stamps'),'Razítka ve fotkách',AP.data?.stamps]].filter(m=>m[2]);
  if(more.length)card(`<h2>${t('Bez jasného návrhu')}</h2><p class="muted" style="margin:0 0 10px">${t('Tady musíš rozhodnout víc než ano nebo ne, proto to nahoře nepočítám.')}</p><div class="apmore">${more.map(([p,name,n])=>`<a href="#${p}"><b>${t(name)}</b><span class="muted">${num(n)}</span></a>`).join('')}</div>`);
}

/* ---- prochazeni ve velkem ---- */
const quit=()=>location.replace('#approve');
function open(n){
  const list=(n?[KINDS[n-1]].filter(Boolean):KINDS).flatMap(K=>waiting(K.k)).filter(x=>!held(x));
  if(!list.length)return quit();
  const d=document.createElement('div');d.id='ap';d.tabIndex=-1;d.setAttribute('role','dialog');d.setAttribute('aria-modal','true');d.setAttribute('aria-label',t('Ke schválení'));
  d.innerHTML='<div class="vtop"><b id="apName"></b><span class="sp"></span><span id="apPos"></span></div><div id="apBody"></div><div id="apText" role="status"></div><div id="apBar"></div>';
  d.firstChild.prepend(button('✕ '+t('Zavřít'),quit,'ghost'));
  document.body.append(d);document.body.classList.add('apOn');
  R={el:d,list,at:0,total:list.length,past:0};d.focus();show();
}
function close(){if(!R)return;clearTimeout(R.t);R.el.remove();R=null;document.body.classList.remove('apOn');if(here())draw();}
function step(d){R.at=Math.max(0,R.at+d);show();}
/* Rozhodnuto: dalsi vec je hned videt, ulozi se to na pozadi. Kdyz to neprojde, vrati se na konec seznamu. */
function decide(x,run){
  AP.gone.add(x.k);AP.busy++;drawCounts();
  if(R){const i=R.list.indexOf(x);if(i>=0){R.list.splice(i,1);R.past++;if(i<R.at)R.at--;}show();}
  AP.line=AP.line.then(run).then(ok=>{if(ok===false)throw null;}).then(()=>{
    for(const k of ['dates','turns'])if(AP.data&&x.kind+'s'===k)AP.data[k].clear=AP.data[k].clear.filter(y=>y!==x.v&&y.id!==x.v.id);
  },e=>{if(e&&e.message!=='busy')fail(e);if(R){R.list.push(x);R.past--;if(R.list.length===1||!R.x)show();else place();}})
    .then(()=>{AP.gone.delete(x.k);AP.busy--;drawCounts();if(here()&&!R)draw();});
}
const place=()=>{$('#apPos').textContent=R.x?tf('{0} z {1}',num(R.past+R.at+1),num(R.total)):'';};
/* Mezitim se to mohlo rozhodnout jinde, treba v mobilu. */
const live=x=>x.kind==='face'?CAT.people.some(p=>p.id===x.v.id&&p.ask):x.kind==='video'?CMP.jobs.some(j=>j.id===x.v.id&&j.state===x.v.state):x.kind==='file'?FF.review.some(j=>j.id===x.v.id):AP.data[x.kind+'s'].clear.some(y=>y.id===x.v.id);
function show(){
  for(;R.list[R.at]&&!live(R.list[R.at]);)R.list.splice(R.at,1),R.past++;
  const x=R.x=R.list[R.at]||null,body=$('#apBody'),text=$('#apText'),bar=$('#apBar');
  body.className='';body.innerHTML=text.innerHTML=bar.innerHTML='';place();R.ready=false;R.empty=null;R.lock=Date.now()+450;
  if(!x){
    $('#apName').textContent='';const left=R.list.length;
    body.innerHTML=`<div class="empty" style="margin:auto">${left?tf('Přeskočeno: {0}.',num(left)):t('Hotovo, nic dalšího tu nečeká.')}</div>`;
    if(left)bar.append(button(t('Projít přeskočené'),()=>{R.at=0;show();}));
    bar.append(button(t('Zavřít'),quit,'acc'));return;
  }
  $('#apName').textContent=t(KINDS.find(K=>K.k===x.kind).name);
  /* potvrdit jde, az kdyz je co posoudit; kratka pauza brani tomu, aby dvojite klepnuti rozhodlo i o dalsi veci */
  const act=(label,run,cls)=>{const b=button(t(label),()=>{if(R?.x===x&&Date.now()>=R.lock&&!held(x))run();},cls);b.dataset.act='';return b;};
  const V=VIEWS[x.kind](x,body,text,act);
  R.yes=V.yes;R.no=V.no;V.yes.className='acc';R.ready=!V.wait;
  const skip=button(t('Přeskočit'),()=>step(1));skip.title=t('A = ano, N = ne, šipka doprava = přeskočit, Esc = zavřít');
  bar.append(V.no,...(V.extra||[]),skip,V.yes);
  lock();
  if(V.wait)V.wait.then(()=>{if(R?.x!==x)return;R.ready=true;lock();
    const nx=R.list[R.at+1];if(nx&&!AP.down)(nx.kind==='file'?[nx.v.id,nx.v.new_id]:['date','turn'].includes(nx.kind)?[nx.v.id]:[]).forEach(i=>{new Image().src=img(i,'fs');});
  },()=>{if(R?.x!==x||V.soft)return;
    text.insertAdjacentHTML('beforeend',`<p class="warn">${t('Velkou fotku se nepodařilo načíst, bez ní to potvrdit nejde.')}</p>`);text.append(button(t('Načíst znovu'),show));});
}
function lock(){
  if(!R?.x)return;const off=held(R.x);
  R.yes.disabled=off||!R.ready||!!R.empty?.();R.el.querySelectorAll('[data-act]').forEach(b=>{if(b!==R.yes)b.disabled=off;});
  let n=$('#apHeld');if(off&&!n)$('#apText').insertAdjacentHTML('beforeend',`<p class="warn" id="apHeld">${t('Monument teď nefunguje. Tohle půjde schválit, až bude zase v pořádku.')}</p>`);else if(!off)n?.remove();
}
/* Obrazek ve velkem; small = kdyz velky neni, staci maly nahled (pri vypadku je jen ten). */
function pic(body,id,caption,small){
  const f=document.createElement('figure'),m=new Image(),name=BYID.get(id)?.n||'';f.innerHTML=`<figcaption>${caption}</figcaption><div class="apPic"></div>`;m.alt=name;m.draggable=false;
  f.lastChild.append(m);body.append(f);
  const done=new Promise((ok,no)=>{m.onload=()=>ok(m);m.onerror=()=>{if(small&&!m.dataset.low){m.dataset.low=1;m.src=img(id);}else no(new Error('image'));};});
  done.catch(()=>{});m.src=img(id,small&&AP.down?'tn':'fs');
  return {m,done,f};
}
/* Dve fotky vedle sebe nebo pod sebou, podle toho, jak budou vetsi. */
function fit(body,ps){
  return Promise.all(ps.map(p=>p.done)).then(ms=>{
    const W=body.clientWidth,H=body.clientHeight,r=ms.map(m=>{const v=m.naturalWidth/m.naturalHeight;return m.classList.contains('side')?1/v:v;});
    const area=(w,h)=>r.reduce((s,v)=>{const a=Math.min(w,h*v);return s+a*a/v;},0);
    const row=area(W/ps.length,H)>=area(W,H/ps.length);body.style.flexDirection=row?'row':'column';
  });
}
function zoom(body){
  body.classList.add('zoomable');let d=null,at=[50,50],z=1;
  const put=()=>{body.style.setProperty('--z',z);body.style.setProperty('--x',at[0]+'%');body.style.setProperty('--y',at[1]+'%');body.classList.toggle('in',z>1);};put();
  const lim=v=>Math.max(0,Math.min(100,v));
  body.onpointerdown=e=>{const p=e.target.closest('.apPic');if(!p||e.button)return;d={x:e.clientX,y:e.clientY,r:p.getBoundingClientRect(),moved:false};body.setPointerCapture(e.pointerId);};
  body.onpointermove=e=>{if(!d)return;const dx=e.clientX-d.x,dy=e.clientY-d.y;if(!d.moved&&Math.hypot(dx,dy)<6)return;d.moved=true;d.x=e.clientX;d.y=e.clientY;
    if(z>1){at=[lim(at[0]-100*dx/d.r.width/(z-1)),lim(at[1]-100*dy/d.r.height/(z-1))];put();}};
  body.onpointerup=()=>{const p=d;d=null;if(!p||p.moved)return;if(z>1)z=1;else{z=3.5;at=[lim(100*(p.x-p.r.left)/p.r.width),lim(100*(p.y-p.r.top)/p.r.height)];}put();};
  body.onpointercancel=()=>{d=null;};
}
const say=(text,undo)=>toast(t(text)+'.',undo?{action:'Vrátit',run:undo}:{});
const VIEWS={
  video(x,body,text,act){
    const j=x.v,late=j.state==='review',f=document.createElement('figure'),v=document.createElement('video');
    f.innerHTML=`<figcaption>${t('Nové video')}</figcaption><div class="apPic"></div>`;v.controls=true;v.playsInline=true;v.preload='metadata';v.poster=img(j.id);v.src=late?img(j.new_id,'fs'):'/api/compress_file?id='+j.id;
    v.onerror=()=>{if(v.isConnected)text.insertAdjacentHTML('beforeend',`<p class="warn">${t('Prohlížeč video neumí přehrát.')}</p>`);};
    f.lastChild.append(v);body.append(f);
    const low=j.score==null||j.score<SAFE;
    text.innerHTML=`<b>${esc(j.name)}</b><p>${gain(j.size,j.new_size)}</p>${late?`<p class="warn">${j.lost?.length?tf('Na novém videu chybí: {0}.',j.lost.map(k=>t(CLOST[k])).join(', '))+' ':''}${t('V Monumentu jsou teď obě verze.')}</p>`:`<p class="${low?'warn':''}">${likeness(j).replace(/^ · /,'')}</p>${(j.losses||[]).map(k=>`<p class="warn">${t(CNOTE[k])}</p>`).join('')}`}`;
    if(late)return {yes:act('Dát originál do koše',()=>ask('Dát originál do koše?','Údaje, které se nepřenesly, na novém videu chybět zůstanou.','Do koše',()=>decide(x,async()=>{const ok=await cmp({action:'accept_loss',ids:[j.id]});if(ok)say('Originál půjde do koše');return ok;}),true)),
      no:act('Nechat originál',()=>decide(x,async()=>{const ok=await cmp({action:'undo',ids:[j.id]});if(ok)say('Novou verzi jsem dal do koše');return ok;}))};
    const send=()=>decide(x,async()=>{const ok=await cmp({action:'replace',ids:[j.id]});if(ok)say('Video se nahradí, až na něj přijde řada');return ok;}),notes=cmpNotes([j]);
    const both=button(t('Porovnat s originálem'),()=>{v.pause();compressCompare(j.id,yes);});both.disabled=AP.down;
    const yes=()=>{if(R?.x!==x)return;if(notes)ask('Nahradit originál?',t('Originál půjde do koše Monumentu, odkud ho jde obnovit.')+notes,'Nahradit',send);else send();};
    return {yes:act('Nahradit',yes),no:act('Zahodit',()=>decide(x,async()=>{const ok=await cmp({action:'discard',state:'ready',ids:[j.id]});if(ok)say('Zmenšené video je zahozené');return ok;})),extra:[both]};
  },
  file(x,body,text,act){
    const j=x.v,ps=[pic(body,j.id,t(j.spin?'Původní fotka':'V Monumentu teď')),pic(body,j.new_id,t(j.spin?'Otočená fotka':'Nový soubor'))];
    const has=[j.when!=null&&tf('datum {0}',ffWhen(j.when)),j.place&&t('poloha'),j.turn&&tf('otočení o {0}°',j.turn)].filter(Boolean).join(', ');
    text.innerHTML=`<b>${esc(j.name)}</b><p>${esc(tf('V souboru je teď: {0}.',has))} ${t('Klepni na místo, které chceš vidět zblízka. Přiblíží se na obou fotkách, tažením se posuneš.')}</p>${j.plain?`<p class="warn">${t('Bez úpravy z mobilu, je to celá fotka.')}</p>`:''}${j.lost.length?`<p class="warn">${esc(tf('Na nové fotce chybí: {0}.',ffLost(j)))}${j.lost.includes('people')?' '+t('Lidi Monument obvykle doplní sám během pár minut.'):''}</p>`:''}`;
    zoom(body);
    const yes=()=>{const go=accepted=>decide(x,async()=>{const ok=await ffDo({do:'confirm',ids:[j.id],accepted});if(ok)say('Původní fotka půjde do koše');return ok;});
      if(j.lost.length||j.plain)ffConfirm([j],go);else go(false);};
    const no=(act,done)=>()=>decide(x,async()=>{const ok=await ffDo({do:act,ids:[j.id]});if(ok)toast(done);return ok;});
    return {wait:fit(body,ps),yes:act('Původní do koše',yes),no:j.spin?act('Otočení je špatně',no('refuse','Otočená fotka je v koši, původní zůstala, jak byla')):act('Nechat původní',no('undo','Nová verze je v koši')),
      extra:j.back?[act('Otočení je špatně',()=>ask('Vrátit otočení?',t('Nová verze půjde do koše a původní fotka se v Monumentu vrátí do původního natočení.'),'Vrátit otočení',no('turn_back','Původní natočení se vrátí, až na fotku přijde řada')))]:[]};
  },
  face(x,body,text,act){
    const p=x.v,off=new Set();let faces=[],part=[];
    body.innerHTML=`<figure class="apWho"><figcaption>${esc(tf('Takhle {0} vypadá',p.name))}</figcaption>${pthumb(p)}</figure><div class="apFaces"></div>`;
    text.innerHTML=`<b>${esc(tf('Je to {0}?',p.name))}</b><p></p>`;
    const send=(accept,reject)=>decide(x,()=>op({op:'person_review',person:p.id,accept,reject},'Uloženo').then(()=>true));
    const yes=act('Ano',()=>send(part.map(f=>f.f).filter(f=>!off.has(f)),[...off]));
    const label=()=>{yes.textContent=part.length<2?t('Ano'):off.size?tf('Potvrdit vybrané ({0})',num(part.length-off.size)):t('Ano, všechny');R.empty=()=>part.length>0&&off.size===part.length;lock();};
    const wait=api('/api/faces?person='+p.id).then(r=>{
      if(R?.x!==x)return;faces=r.faces;part=faces.slice(0,60);const g=body.querySelector('.apFaces');
      if(!part.length){R.list.splice(R.at,1);R.past++;return show();}
      g.classList.toggle('few',part.length<5);
      for(const f of part){const b=document.createElement('button');b.className='on';b.setAttribute('aria-pressed',true);b.setAttribute('aria-label',t('Obličej'));b.innerHTML=crop(f)+(f.n>1?`<em>${f.n}×</em>`:'');
        b.onclick=()=>{if(part.length<2)return;off.has(f.f)?off.delete(f.f):off.add(f.f);b.classList.toggle('on',!off.has(f.f));b.setAttribute('aria-pressed',!off.has(f.f));label();};g.append(b);}
      placeCrops(g);label();
      text.lastChild.textContent=[part.length>1&&t('Klepni na obličeje, které sem nepatří.'),faces.length>60&&tf('Zobrazeno {0} nejčastějších z {1}, zbytek se nabídne příště.',num(60),num(faces.length))].filter(Boolean).join(' ');
    });
    return {wait,yes,no:act('Nikdo z nich to není',()=>part.length&&send([],part.map(f=>f.f)))};
  },
  date(x,body,text,act){
    const v=x.v,ps=[pic(body,v.id,t('Tahle fotka')+' · '+esc(v.n||''),true)];
    if(v.ref)ps.push(pic(body,v.ref,t('Podle téhle fotky'),true));
    text.innerHTML=`<p>${t('Navržené datum')}</p><b>${dWhen(v.s)}</b><p>${esc([dSrc(v),v.place,v.old!=null&&v.old!==v.s&&tf('původně {0}',dWhen(v.old))].filter(Boolean).join(' · '))}</p>${v.rough?`<p class="warn">${t('hodina jen odhadem')}</p>`:''}`;
    const undo=body=>()=>api('/api/dates',body).then(load,fail);
    return {wait:fit(body,ps),yes:act('Opravit datum',()=>decide(x,async()=>{
        const r=await api('/api/dates',{do:'fix_many',items:[{id:v.id,s:v.s}]});if(!r.done.length)return false;say('Datum je opravené',undo({do:'undo',ids:r.done}));})),
      no:act('Nechat, jak je',()=>decide(x,async()=>{await api('/api/dates',{do:'keep',ids:[v.id]});say('Datum zůstane, jak je',undo({do:'keep',ids:[v.id],on:false}));}))};
  },
  turn(x,body,text,act){
    const v=x.v,ps=[pic(body,v.id,t('teď'),true),pic(body,v.id,t('po otočení'),true)];let deg=v.deg;
    text.innerHTML='<b></b>';
    const undo=()=>api('/api/turns',{do:'undo',ids:[v.id]}).then(load,fail);
    const yes=act('Otočit',()=>decide(x,async()=>{await api('/api/turns',{do:'confirm',turn:[{id:v.id,deg}],keep:[]});say('Otočení je zařazené',undo);}));
    const put=()=>{const m=ps[1].m;m.style.setProperty('--r',deg+'deg');m.classList.toggle('side',deg%180===90);text.firstChild.textContent=cap(t({90:'doprava',270:'doleva',180:'o půl otáčky'}[deg]||'beze změny'));R.empty=()=>!deg;lock();if(R.ready)fit(body,ps);};
    const more=iconBtn(button('',()=>{deg=(deg+90)%360;put();}),'right','Otočit doprava o čtvrt otáčky',true);more.style.minWidth='56px';
    R.yes=yes;const wait=fit(body,ps);put();
    return {wait,yes,no:act('Nechat, jak je',()=>decide(x,async()=>{await api('/api/turns',{do:'confirm',turn:[],keep:[v.id]});say('Fotka zůstane, jak je',undo);})),extra:[more]};
  }};
/* Klavesy; vraci true, kdyz je prochazeni otevrene a zbytek stranky je nema dostat. */
window.apKey=e=>{
  if(!R)return false;
  if(e.ctrlKey||e.metaKey||e.altKey||e.repeat)return true;
  const k=e.key.toLowerCase(),run={escape:quit,arrowright:()=>R.x&&step(1),arrowleft:()=>step(-1),a:()=>R.x&&R.yes.click(),y:()=>R.x&&R.yes.click(),n:()=>R.x&&R.no.click()}[k];
  if(run&&!(e.target.tagName==='VIDEO'&&k.startsWith('arrow'))){e.preventDefault();run();}
  return true;
};
window.apOpen=()=>!!R||AP.busy>0;
const guard=window.guardSeen;
window.guardSeen=g=>{guard?.(g);const down=!!g&&g.state!=='ok';if(down===AP.down)return;AP.down=down;if(R)lock();else if(here())draw();};
setTimeout(()=>{if(!AP.data&&!loading)load();},3000);
if(here())render();else drawCounts();
})();
"""
