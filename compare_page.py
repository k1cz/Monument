# -*- coding: utf-8 -*-
"""Porovnani skupiny vedle sebe v Uklidu; monument_studio.py ho vlozi do sveho skriptu. Ceske texty maji preklad na konci."""

PAGE = r"""/* ---- porovnani skupiny vedle sebe ---- */
document.head.append(Object.assign(document.createElement('style'),{textContent:`
#cv{position:fixed;inset:0;background:#08090c;z-index:60;display:flex;flex-direction:column;outline:0}
#cv .vtop{flex-wrap:wrap}#cvInfo{color:var(--dim);font-variant-numeric:tabular-nums}#cvInfo.warn{color:var(--bad);font-weight:600}
#cvBody{flex:1;min-height:0;margin:0 10px;display:grid;gap:8px;overflow:hidden}
.cvP{display:flex;flex-direction:column;min-width:0;min-height:0;border-radius:8px;overflow:hidden;background:var(--panel);box-shadow:inset 0 0 0 2px var(--line)}
.cvP.bin{box-shadow:inset 0 0 0 2px var(--bad)}
.cvPic{flex:1;min-height:0;margin:2px 2px 0;position:relative;overflow:hidden;cursor:zoom-in;touch-action:none;user-select:none;border-radius:6px 6px 0 0}
#cv.in .cvPic{cursor:grab}#cv.drag .cvPic{cursor:grabbing}
.cvPic img{position:absolute;max-width:none;display:block}
.cvPic em{position:absolute;left:8px;top:8px;font-style:normal;font-size:12px;background:#000b;border-radius:5px;padding:1px 7px;pointer-events:none}.cvPic em:empty{display:none}
.cvFoot{flex:none;height:78px;padding:7px 9px;display:flex;gap:9px;align-items:flex-start;overflow:hidden;font-size:12px;line-height:1.45}
.cvFoot>button{flex:none;min-width:98px;font-weight:600;background:var(--ok);color:#06251a;border-color:transparent}
.cvP.bin .cvFoot>button{background:#b3303d;color:#fff}
.cvFoot kbd{font:inherit;opacity:.75;margin-right:5px}
.cvFoot div{min-width:0;color:var(--dim)}.cvFoot b{color:var(--ok);font-weight:600}.cvFoot i{font-style:normal;color:#ffc9ce}
#cvHelp{flex:none;padding:7px 14px 9px;font-size:12px;color:var(--dim);text-align:center}
@media(max-height:620px){#cvHelp{display:none}}`}));
const CVMAX=6;          // vic fotek vedle sebe uz je moc malych; vetsi skupina se proti navrhu listuje po peti
const CVWAIT=[4000,8000,16000,30000,60000];
/* CV = otevrene porovnani: ids = cela skupina, page = ktera cast je videt, z/x/y = spolecne priblizeni a stred (0-1), off = posun jedne fotky */
let CV=null;
function cvGroups(){
  const out=[];let last;
  if(ROUTE.v==='cleanup'&&cleanGroups())for(const it of LIST){const k=CGROUP.get(it.id);if(!out.length||k!==last)out.push({k,ids:[]});last=k;out[out.length-1].ids.push(it.id);}
  return out;
}
const cvPages=ids=>ids.length<=CVMAX?1:Math.ceil((ids.length-1)/(CVMAX-1));
const cvPart=(ids,p)=>ids.length<=CVMAX?ids:[ids[0],...ids.slice(1+p*(CVMAX-1),1+(p+1)*(CVMAX-1))];
function cvOpen(id){
  const gs=cvGroups(),at=gs.findIndex(g=>g.ids.includes(id));if(at<0)return;
  const d=document.createElement('div');d.id='cv';d.tabIndex=-1;d.setAttribute('role','dialog');d.setAttribute('aria-label',t('Porovnání vedle sebe'));
  d.innerHTML='<div class="vtop"><b id="cvTitle"></b><span id="cvInfo"></span><span class="sp"></span></div><div id="cvBody"></div><div id="cvHelp"></div>';
  document.body.append(d);
  CV={el:d,gs,at,page:0,z:1,x:.5,y:.5,off:new Map(),cells:new Map(),pics:new Map(),full:new Map(),jobs:new Map(),bad:new Set(),fails:0,rest:0};
  d.firstChild.prepend(button('✕ Zavřít',cvClose,'ghost'));
  const b=(id,label,run,cls)=>{const x=button(t(label),run,cls);x.id=id;d.firstChild.append(x);return x;};
  b('cvMore','',()=>cvTurn(1)).title=t('Další fotky ze stejné skupiny (Page Down)');
  b('cvWorse','Vybrat horší',cvWorse);b('cvFit','Celé fotky',cvReset).title=t('Zrušit přiblížení (0)');
  b('cvPrev','← Předchozí skupina',()=>cvGo(-1));b('cvNext','Další skupina →',()=>cvGo(1),'acc');
  $('#cvHelp').textContent=t('Kolečko nebo klik přiblíží všechny fotky naráz · tažení posouvá · Shift a tažení posune jen jednu · 1 až 6 nechat nebo do koše · Shift a číslo nechá jen tuhle · šipky přejdou na další skupinu');
  cvPointer($('#cvBody'));CV.ro=new ResizeObserver(()=>CV&&cvLayout());CV.ro.observe($('#cvBody'));
  d.focus();cvShow();
}
function cvClose(){
  const S=CV;if(!S)return;CV=null;clearTimeout(S.t);clearTimeout(S.zt);S.ro.disconnect();S.jobs.forEach(j=>j.abort());
  [...S.pics.values(),...S.full.values()].forEach(p=>p.url&&URL.revokeObjectURL(p.url));S.el.remove();
  const n=LIST.findIndex(i=>i.id===S.gs[S.at]?.ids[0]);if(ROUTE.v==='cleanup'&&n>=0)scrollIfAway(n);
}
const cvIds=()=>cvPart(CV.gs[CV.at].ids,CV.page);
function cvGo(d){if(!CV.gs[CV.at+d])return;CV.at+=d;CV.page=0;cvReset();cvShow();}
function cvTurn(d){const n=cvPages(CV.gs[CV.at].ids);if(n<2)return;CV.page=(CV.page+d+n)%n;cvShow();}
/* Seznam se mohl zmenit (synchronizace, kos): zustat u stejne skupiny, a kdyz zmizela, u te, ktera je ted na jejim miste. */
function cvSync(){
  if(!CV)return;
  const was=CV.gs[CV.at].ids,gs=cvGroups();if(!gs.length)return cvClose();
  let at=-1;for(const id of was){at=gs.findIndex(g=>g.ids.includes(id));if(at>=0)break;}
  CV.gs=gs;CV.at=at<0?Math.min(CV.at,gs.length-1):at;
  if(gs[CV.at].ids.join()!==was.join())CV.page=0;
  cvShow();
}
function cvShow(){
  const S=CV,g=S.gs[S.at],cg=cleanGroups()[g.k],ids=cvIds(),pages=cvPages(g.ids),n=LIST.findIndex(i=>i.id===g.ids[0]);
  $('#cvTitle').textContent=cleanHead(g.k,n,n+g.ids.length);
  $('#cvMore').hidden=pages<2;$('#cvMore').textContent=tf('Další fotky ({0}/{1})',S.page+1,pages);
  $('#cvPrev').disabled=!S.at;$('#cvNext').disabled=S.at===S.gs.length-1;
  $('#cvWorse').hidden=!cleanSuggest(cg,new Set(g.ids)).length;
  const old=S.cells;S.cells=new Map();$('#cvBody').innerHTML='';
  ids.forEach((id,k)=>{
    const it=BYID.get(id),f=CLEAN.info[id]||[],key=img(id);let c=old.get(id);
    if(c?.key!==key){ // nahled uz prohlizec ma z mrizky, velka fotka ho pak vystrida
      c={key,el:document.createElement('div'),pic:document.createElement('div'),im:new Image(),tag:document.createElement('em'),foot:document.createElement('div'),ratio:f[1]&&f[2]?f[1]/f[2]:1.5};
      c.el.className='cvP';c.pic.className='cvPic';c.pic.dataset.id=id;c.foot.className='cvFoot';c.im.alt=it.n||'';c.im.draggable=false;
      c.im.onload=()=>{const r=c.im.naturalWidth/c.im.naturalHeight;if(CV===S&&Math.abs(r/c.ratio-1)>.02){c.ratio=r;cvLayout();}};
      c.im.src=key;c.pic.append(c.im,c.tag);c.el.append(c.pic,c.foot);
    }
    const why=[cleanFlaw(cg.marks?.[id])].concat(cleanNotes(cg,it)).filter(Boolean).join(', ');
    c.foot.innerHTML=`<button></button><div>${cg.ids.find(i=>BYID.has(i))===id?`<b>${t('návrh: nechat')}</b> · `:''}${it.fav?'★ · ':''}${INALB.has(id)?t('v albu')+' · ':''}${cleanTime(it.s)}<br>${f[1]?f[1]+'×'+f[2]+' · ':''}${mb(f[0]||0)}${why?`<br><i>${why}</i>`:''}</div>`;
    c.foot.title=it.n||'';c.n=k+1;c.foot.firstChild.onclick=e=>cvPick(id,e.shiftKey);
    S.cells.set(id,c);$('#cvBody').append(c.el);
  });
  cvMarks();cvLayout();cvLoad();
}
function cvMarks(){
  const S=CV,ids=S.gs[S.at].ids,bin=ids.filter(i=>SEL.has(i)).length,info=$('#cvInfo');
  S.cells.forEach((c,id)=>{const on=SEL.has(id),b=c.foot.firstChild;c.el.classList.toggle('bin',on);
    b.innerHTML=`<kbd>${c.n}</kbd>${t(on?'Do koše':'Nechat')}`;b.title=t(on?'Klikni a fotka zůstane':'Klikni a fotka se označí do koše. Smaže se až po potvrzení na stránce.');b.setAttribute('aria-pressed',on);});
  info.className=bin===ids.length?'warn':'';
  info.textContent=tf('Skupina {0} z {1}',num(S.at+1),num(S.gs.length))+' · '+(bin===ids.length?t('Nezůstane žádná fotka!'):tf('do koše {0} z {1}',num(bin),num(ids.length)));
}
function cvPick(id,only){
  const ids=CV.gs[CV.at].ids;let kept=0;
  if(only)ids.forEach(i=>{if(i===id)SEL.delete(i);else if(BYID.get(i).fav||INALB.has(i))kept+=!SEL.has(i);else SEL.add(i);});
  else SEL.has(id)?SEL.delete(id):SEL.add(id);
  selChanged();if(kept)toast('Oblíbené a fotky v albech zůstaly, vyřadíš je jednotlivě.');
}
function cvWorse(){
  const g=CV.gs[CV.at],ids=cleanSuggest(cleanGroups()[g.k],new Set(g.ids)),all=ids.every(i=>SEL.has(i));
  ids.forEach(i=>all?SEL.delete(i):SEL.add(i));selChanged();
}

/* rozlozeni: tolik sloupcu, aby byly fotky co nejvetsi */
function cvLayout(){
  const S=CV,box=$('#cvBody'),n=S.cells.size,W=box.clientWidth,H=box.clientHeight;if(!W||!H||!n)return;
  const r=[...S.cells.values()].reduce((a,c)=>a+c.ratio,0)/n;let best=0,cols=1;
  for(let c=1;c<=n;c++){const rows=Math.ceil(n/c),w=Math.min((W-8*(c-1))/c,((H-8*(rows-1))/rows-78)*r);if(w>best){best=w;cols=c;}}
  box.style.gridTemplateColumns=`repeat(${cols},minmax(0,1fr))`;box.style.gridTemplateRows=`repeat(${Math.ceil(n/cols)},minmax(0,1fr))`;
  S.cells.forEach(c=>{c.w=c.pic.clientWidth;c.h=c.pic.clientHeight;const k=Math.min(c.w/c.ratio,c.h);c.fh=k;c.fw=k*c.ratio;});
  cvPlace();
}
function cvPlace(){
  const S=CV,cs=[...S.cells.values()];let mx=.5,my=.5;
  for(const c of cs){mx=Math.min(mx,c.w/2/(c.fw*S.z));my=Math.min(my,c.h/2/(c.fh*S.z));}
  S.x=Math.min(1-mx,Math.max(mx,S.x));S.y=Math.min(1-my,Math.max(my,S.y));
  // meni se skutecna velikost, ne transform: prohlizec pak obrazek prekresli ostre
  S.cells.forEach((c,id)=>{const w=c.fw*S.z,h=c.fh*S.z,[ox,oy]=S.off.get(id)||[0,0],in1=(v,a,b)=>a>=b?(a-b)/2:Math.min(0,Math.max(a-b,v));
    c.l=in1(c.w/2-(S.x+ox)*w,c.w,w);c.t=in1(c.h/2-(S.y+oy)*h,c.h,h);
    c.im.style.cssText=`left:${c.l}px;top:${c.t}px;width:${w}px;height:${h}px`;});
  S.el.classList.toggle('in',S.z>1);$('#cvFit').disabled=S.z===1&&!S.off.size;
}
function cvReset(){CV.z=1;CV.x=CV.y=.5;CV.off.clear();cvPlace();}
/* bod pod kurzorem zustane na miste, u ostatnich fotek je uprostred totez misto */
function cvZoom(z,id,px,py){
  const S=CV,c=S.cells.get(id)||[...S.cells.values()][0];if(!c)return;
  if(px==null){px=c.w/2;py=c.h/2;}
  const u=(px-c.l)/(c.fw*S.z),v=(py-c.t)/(c.fh*S.z),[ox,oy]=S.off.get(id)||[0,0];
  S.z=Math.min(20,Math.max(1,z));if(S.z<1.02)return cvReset();
  S.x=u-ox-(px-c.w/2)/(c.fw*S.z);S.y=v-oy-(py-c.h/2)/(c.fh*S.z);cvPlace();
  clearTimeout(S.zt);S.zt=setTimeout(cvLoad,500); // original az kdyz se clovek zastavi
}
function cvPointer(box){
  const at=e=>{const p=e.target.closest('.cvPic');if(!p)return null;const r=p.getBoundingClientRect();return [+p.dataset.id,e.clientX-r.left,e.clientY-r.top];};
  box.addEventListener('wheel',e=>{const a=at(e);if(!a)return;e.preventDefault();cvZoom(CV.z*Math.exp(-Math.max(-100,Math.min(100,e.deltaY*(e.deltaMode?33:1)))*.0025),...a);},{passive:false});
  let d=null;
  box.addEventListener('pointerdown',e=>{const a=at(e);if(!a||e.button)return;d={a,X:e.clientX,Y:e.clientY,moved:false};box.setPointerCapture(e.pointerId);});
  box.addEventListener('pointermove',e=>{
    if(!d||!CV)return;const dx=e.clientX-d.X,dy=e.clientY-d.Y;if(!d.moved&&Math.hypot(dx,dy)<5)return;
    d.moved=true;d.X=e.clientX;d.Y=e.clientY;const c=CV.cells.get(d.a[0]);if(!c||CV.z===1)return;CV.el.classList.add('drag');
    const x=dx/(c.fw*CV.z),y=dy/(c.fh*CV.z);
    if(e.shiftKey){const o=CV.off.get(d.a[0])||[0,0];CV.off.set(d.a[0],[o[0]-x,o[1]-y]);}else{CV.x-=x;CV.y-=y;}
    cvPlace();});
  box.addEventListener('pointerup',()=>{const p=d;d=null;CV?.el.classList.remove('drag');if(!p||p.moved||!CV)return;
    if(CV.z>1)return cvReset();
    const c=CV.cells.get(p.a[0]),big=CV.pics.get(p.a[0]);if(c)cvZoom(Math.max(2.5,Math.min(8,(big?.w||0)/c.fw/devicePixelRatio)),...p.a);});
  box.addEventListener('pointercancel',()=>{d=null;CV?.el.classList.remove('drag');});
}

/* Nacitani je schvalne pomale: nejvys dve velke fotky naraz (server je navic pousti pres omezeni pro hromadne cteni),
   nejdriv tahle cast skupiny, pak zacatek dalsi. Original az po priblizeni, po jednom a jen to, co je videt. */
const cvBusy=()=>!!CV&&[...CV.jobs.values()].some(j=>!j.ahead);
const cvOrig=id=>{const it=BYID.get(id),f=CLEAN.info[id];return !!it&&!it.v&&/\.(jpe?g|png|webp)$/i.test(it.n||'')&&f?.[0]<40<<20&&Math.max(f[1],f[2])>2100;};
function cvLoad(){
  const S=CV;if(!S)return;
  const now=cvIds(),nx=S.gs[S.at+1],next=nx?cvPart(nx.ids,0):[],want=now.concat(next),photo=i=>BYID.has(i)&&!BYID.get(i).v;
  // co uz neni potreba, prestat stahovat a uvolnit; po navratu je to v pameti prohlizece
  const wanted=new Set(want.map(i=>'fs'+i).concat(now.map(i=>'orig'+i)));
  S.jobs.forEach((j,k)=>{if(!wanted.has(k)){j.abort();S.jobs.delete(k);}else if(k.startsWith('fs'))j.ahead=!now.includes(+k.slice(2));});
  [[S.pics,want],[S.full,now]].forEach(([m,keep])=>m.forEach((p,i)=>{if(!keep.includes(i)||p.key!==img(i,'fs')){if(p.url)URL.revokeObjectURL(p.url);m.delete(i);}}));
  now.forEach(cvSwap);
  clearTimeout(S.t);const wait=S.rest-Date.now();
  if(wait>0){S.t=setTimeout(cvLoad,wait);return cvTags();}
  const todo=ids=>ids.filter(i=>photo(i)&&!S.pics.has(i)&&!S.jobs.has('fs'+i)&&!S.bad.has('fs'+i));
  const first=todo(now);
  while(S.jobs.size<2&&first.length)cvFetch(first.shift(),'fs');
  if(!S.jobs.size&&!first.length){
    const c=i=>S.cells.get(i),blur=now.find(i=>S.pics.has(i)&&!S.full.has(i)&&!S.bad.has('orig'+i)&&cvOrig(i)&&c(i).fw*S.z*devicePixelRatio>S.pics.get(i).w*1.1);
    if(blur!=null)cvFetch(blur,'orig');
    else{const a=todo(next)[0];if(a!=null)cvFetch(a,'fs',true);}
  }
  cvTags();
}
async function cvFetch(id,size,ahead){
  const S=CV,k=size+id,key=img(id,'fs'),job=new AbortController();job.ahead=!!ahead;S.jobs.set(k,job);
  let p=null,off=false,url;
  try{
    // pri rychlem listovani se nic nezacne stahovat
    await new Promise(ok=>setTimeout(ok,120));if(job.signal.aborted)return;
    const r=await fetch(size==='fs'?key+'&bulk=1':img(id,size),{signal:job.signal});
    if(r.ok){
      url=URL.createObjectURL(await r.blob());const m=new Image();m.src=url;await m.decode();
      if(size==='fs'||cvAlike(m,S.pics.get(id)?.im))p={url,key,im:m,w:m.naturalWidth};
    }else off=r.status>=500;
  }catch(e){off=e instanceof TypeError;}
  if(!p&&url)URL.revokeObjectURL(url);
  if(CV!==S||job.signal.aborted||S.jobs.get(k)!==job){if(p)URL.revokeObjectURL(url);return;}
  S.jobs.delete(k);
  if(p){S.fails=0;(size==='fs'?S.pics:S.full).set(id,p);}
  else if(!off)S.bad.add(k);
  else if(size==='orig'){S.bad.add(k);} // zmensena fotka je videt, original zarizeni netreba nutit
  else S.rest=Date.now()+CVWAIT[Math.min(S.fails++,CVWAIT.length-1)];
  cvLoad();
}
/* Original nemusi ukazovat to co Monument (otoceni a upravy jsou jen v jeho kopii), pak zustane mensi obrazek. */
function cvAlike(a,b){
  if(!b||Math.abs(a.naturalWidth/a.naturalHeight/(b.naturalWidth/b.naturalHeight)-1)>.02)return false;
  const N=24,px=m=>{const c=document.createElement('canvas');c.width=c.height=N;const g=c.getContext('2d',{willReadFrequently:true});g.imageSmoothingQuality='high';g.drawImage(m,0,0,N,N);return g.getImageData(0,0,N,N).data;};
  const p=px(a),q=px(b);let d=0;for(let i=0;i<p.length;i++)d+=Math.abs(p[i]-q[i]);return d/(N*N*3)<14;
}
function cvSwap(id){const c=CV.cells.get(id),p=CV.full.get(id)||CV.pics.get(id);if(c&&p&&c.im.src!==p.url)c.im.src=p.url;}
function cvTags(){
  const S=CV,rest=S.rest>Date.now();
  S.cells.forEach((c,id)=>{const v=BYID.get(id)?.v;
    c.tag.textContent=v?'▶ '+dur(BYID.get(id).dur||0):S.bad.has('fs'+id)?t('Velký náhled se nepodařilo načíst.'):!S.pics.has(id)?t(rest?'Monument neodpovídá, zkouším to znovu':'Načítám'):S.jobs.has('orig'+id)?t('Načítám plné rozlišení'):'';});
}
function cvKey(e){
  if(e.ctrlKey||e.metaKey||e.altKey)return;
  const digit=/^(?:Digit|Numpad)(\d)$/.exec(e.code); // podle klavesy, na ceske klavesnici jsou nahore pismena
  if(digit){
    e.preventDefault();if(digit[1]==='0')return cvReset();
    const id=cvIds()[digit[1]-1];if(id!=null&&!e.repeat)cvPick(id,e.shiftKey);return;
  }
  const run={Escape:cvClose,ArrowRight:()=>cvGo(1),ArrowLeft:()=>cvGo(-1),PageDown:()=>cvTurn(1),PageUp:()=>cvTurn(-1),'+':()=>cvZoom(CV.z*1.4),'-':()=>cvZoom(CV.z/1.4)}[e.key];
  if(run){e.preventDefault();run();}
}
Object.assign(EN,{
'Porovnání vedle sebe':'Side by side','Otevře celou skupinu velkou vedle sebe.':'Opens the whole group side by side in large pictures.',
'Další fotky ze stejné skupiny (Page Down)':'More photos of the same group (Page Down)','Další fotky ({0}/{1})':'More photos ({0}/{1})',
'Celé fotky':'Whole photos','Zrušit přiblížení (0)':'Reset the zoom (0)','← Předchozí skupina':'← Previous group','Další skupina →':'Next group →',
'Kolečko nebo klik přiblíží všechny fotky naráz · tažení posouvá · Shift a tažení posune jen jednu · 1 až 6 nechat nebo do koše · Shift a číslo nechá jen tuhle · šipky přejdou na další skupinu':'Wheel or click zooms all photos at once · drag to move · Shift and drag moves just one · 1 to 6 keep or trash · Shift and a number keeps only that one · arrows go to the next group',
'návrh: nechat':'suggestion: keep','v albu':'in an album','Nechat':'Keep','Klikni a fotka zůstane':'Click to keep the photo',
'Klikni a fotka se označí do koše. Smaže se až po potvrzení na stránce.':'Click to mark the photo for the trash. It is removed only after you confirm on the page.',
'Skupina {0} z {1}':'Group {0} of {1}','Nezůstane žádná fotka!':'No photo will be left!','do koše {0} z {1}':'to trash {0} of {1}',
'Oblíbené a fotky v albech zůstaly, vyřadíš je jednotlivě.':'Favorites and album photos stayed, remove them one by one.',
'Načítám':'Loading','Načítám plné rozlišení':'Loading full resolution',
});
"""
