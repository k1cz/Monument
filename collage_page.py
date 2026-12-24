# -*- coding: utf-8 -*-
"""Cast stranky pro kolaze a GIFy; monument_studio.py ji vlozi do sveho skriptu. Ceske texty maji preklad na konci."""

PAGE = r"""/* ---- kolaze a GIFy ---- */
document.head.append(Object.assign(document.createElement('style'),{textContent:`
dialog:has(#kView){width:min(1040px,96vw)}
.kBody{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:18px;align-items:start}
.kTabs{display:flex;gap:4px;margin-bottom:12px}.kTabs button.on{border-color:var(--acc);color:var(--acc)}
#kView{position:relative;height:54vh;display:flex;align-items:center;justify-content:center}
#kStage{position:relative;line-height:0}#kStage canvas{display:block;border-radius:4px}
#kStage button{position:absolute;padding:0;background:none;border:0;border-radius:0;touch-action:none;cursor:pointer}
#kStage button:hover{box-shadow:inset 0 0 0 2px #fffa}#kStage button.on{box-shadow:inset 0 0 0 4px var(--acc)}
#kTools{min-height:36px;margin-top:10px;justify-content:center}
#kStrip{display:flex;gap:5px;overflow-x:auto;padding:4px 2px}
#kStrip button{position:relative;padding:0;border:0;border-radius:5px;overflow:hidden;flex:none;width:58px;height:44px}
#kStrip img{width:100%;height:100%;object-fit:cover;display:block}
#kStrip button:hover::after,#kStrip button:focus-visible::after{content:"✕";position:absolute;inset:0;display:flex;align-items:center;justify-content:center;background:#000a;font-size:18px}
.kOpts{display:grid;gap:10px}.kOpts label:not(.check){color:var(--dim);font-size:12px;display:block}
.kOpts label input,.kOpts label select{margin-top:2px}.kOpts .check{white-space:normal}.kOpts .check input{margin:0;flex:none}
#kInfo{min-height:1.45em;overflow-wrap:anywhere}
#kView:has(~#kStrip){height:44vh}
@media(max-width:760px){.kBody{grid-template-columns:1fr}#kView{height:38vh}}`}));
const KRATIO=[['1','Čtverec'],['1.3333','Na šířku 4:3'],['1.7778','Na šířku 16:9'],['0.75','Na výšku 3:4'],['0.5625','Na výšku 9:16']];
const KFULL=3600,KFACE=.45; // delsi strana ulozene kolaze; stred orezu fotky bez obliceju je kousek nad polovinou
let kSeq=0;
const kWait=ms=>new Promise(ok=>setTimeout(ok,ms));
const kClamp=(v,a,b)=>Math.min(b,Math.max(a,v));
function collageAction(){
  $('#actions').append(button('Koláž / GIF',()=>{
    const v=ROUTE.v,tp=v==='trip'&&TRIPS.find(x=>x.id===ROUTE.id);
    collageDlg({ids:LIST.map(i=>i.id),title:tp?tripName(tp):['album','memories'].includes(v)?$('#title').textContent:''});
  }));
}
/* o = {ids, exact: fotky vybral clovek, gif: otevrit rovnou animaci, title} */
function collageDlg(o){
  const n=o.ids.filter(i=>!BYID.get(i)?.v).length;
  if(n<2)return toast('Vyber aspoň dvě fotky, videa sem nejdou');
  kForm({ids:o.ids,exact:!!o.exact,gif:!!o.gif,title:o.title||'',caption:o.title||'',skip:[],photos:[],of:n,variant:0,sel:null,
    countC:o.exact&&n<=16?n:Math.min(n,6),countG:o.exact?Math.min(n,60):Math.min(n,12),ratio:PREF.kRatio||'1.3333',gap:PREF.kGap||'2',bg:PREF.kBg||'#ffffff',
    ms:null,boom:false,align:null,width:PREF.kWidth||'640',kinds:PREF.kKinds||'gif',dir:PREF.kDir||'',upload:false,thumbs:new Map(),full:new Map()});
}
/* ---- kresleni; stejne pro nahled i vysledek ---- */
/* Kterou cast fotky ukazat v policku s pomerem stran a. whole = obliceje se tam nevejdou, fotka se necha cela. */
function kCrop(p,r,a,whole){
  const vx=Math.min(1,a/r),vy=Math.min(1,r/a),b=p.box;
  if(whole||(b&&(b[2]-b[0]>vx+.001||b[3]-b[1]>vy+.001)))return null;
  const [cx,cy]=b?[(b[0]+b[2])/2,(b[1]+b[3])/2]:[.5,KFACE];
  return {x:kClamp(p.px??cx-vx/2,0,1-vx),y:kClamp(p.py??cy-vy/2,0,1-vy),vx,vy};
}
function kDraw(g,p,im,x,y,w,h,whole){
  const W=im.width,H=im.height,c=kCrop(p,W/H,w/h,whole);
  g.save();g.beginPath();g.rect(x,y,w,h);g.clip();g.imageSmoothingQuality='high';
  if(c)g.drawImage(im,c.x*W,c.y*H,c.vx*W,c.vy*H,x,y,w,h);
  else{ // cela fotka pred rozmazanym pozadim; rozmazani dela zmenseni, funguje ve vsech prohlizecich stejne
    const s=document.createElement('canvas'),k=Math.max(w/W,h/H),f=Math.min(w/W,h/H);
    s.width=Math.max(2,Math.round(24*Math.min(1,w/h)));s.height=Math.max(2,Math.round(24*Math.min(1,h/w)));
    const sg=s.getContext('2d'),z=s.width/w;sg.imageSmoothingQuality='high';sg.drawImage(im,(w-W*k)/2*z,(h-H*k)/2*z,W*k*z,H*k*z);
    g.drawImage(s,x,y,w,h);g.fillStyle='#0005';g.fillRect(x,y,w,h);
    g.drawImage(im,x+(w-W*f)/2,y+(h-H*f)/2,W*f,H*f);
  }
  g.restore();
}
/* Rozmery kolaze pro danou delsi stranu: platno, mezera a plocha pro fotky bez popisku. */
function kSizes(S,long){
  const a=+S.ratio,W=Math.round(a>=1?long:long*a),H=Math.round(a>=1?long/a:long),gap=Math.round(Math.min(W,H)*S.gap/100),cap=S.caption?Math.round(Math.min(W,H)*.1):0;
  return {W,H,gap,cap,w:W-gap,h:H-gap-cap};
}
function kCells(S,z){
  // hrany se zaokrouhluji spolecne, aby mezi fotkami bez mezer nezustala carka
  return S.cells.map(([x,y,w,h])=>{const g=z.gap/2,x0=Math.round(g+x*z.w+g),y0=Math.round(g+y*z.h+g),x1=Math.round(g+(x+w)*z.w-g),y1=Math.round(g+(y+h)*z.h-g);return [x0,y0,x1-x0,y1-y0];});
}
function kPaper(S,cv,z){
  cv.width=z.W;cv.height=z.H;const g=cv.getContext('2d');g.fillStyle=S.bg;g.fillRect(0,0,z.W,z.H);
  if(z.cap){
    let size=z.cap*.48;const font=()=>{g.font=`600 ${size}px "Segoe UI",Roboto,Arial,sans-serif`;};font();
    const room=z.W-2*Math.max(z.gap,z.cap*.3),wide=g.measureText(S.caption).width;if(wide>room){size*=room/wide;font();}
    g.fillStyle=S.bg==='#ffffff'?'#222':'#eee';g.textAlign='center';g.textBaseline='middle';g.fillText(S.caption,z.W/2,z.H-(z.cap+z.gap*.5)/2);
  }
  return g;
}
/* ---- animace ---- */
/* Posun snimku z ruky proti prostrednimu, v podilech sirky a vysky. Hleda se nejdriv nahrubo, pak jemne. */
function kShake(ims){
  const gray=(im,w)=>{const h=Math.max(8,Math.round(w*im.height/im.width)),cv=document.createElement('canvas');cv.width=w;cv.height=h;const g=cv.getContext('2d',{willReadFrequently:true});g.imageSmoothingQuality='high';g.drawImage(im,0,0,w,h);
    const d=g.getImageData(0,0,w,h).data,l=i=>.3*d[4*i]+.59*d[4*i+1]+.11*d[4*i+2],out=new Float32Array(w*h);
    // porovnavaji se hrany, ne jas: velka pohybujici se postava by jinak pretahla cele pozadi
    for(let y=0;y<h-1;y++)for(let x=0;x<w-1;x++){const i=y*w+x,v=l(i);out[i]=Math.min(25,Math.hypot(l(i+1)-v,l(i+w)-v));}return {w,h,d:out};};
  const cost=(a,b,dx,dy,m)=>{let s=0,n=0;const st=a.w>100?2:1;for(let y=m;y<a.h-m;y+=st)for(let x=m,i=y*a.w+m,j=(y+dy)*a.w+m+dx;x<a.w-m;x+=st,i+=st,j+=st){s+=Math.abs(a.d[i]-b.d[j]);n++;}return s/n;};
  const best=(a,b,cx,cy,r,m)=>{let o=[Infinity,0,0];for(let dy=cy-r;dy<=cy+r;dy++)for(let dx=cx-r;dx<=cx+r;dx++){const c=cost(a,b,dx,dy,m);if(c<o[0])o=[c,dx,dy];}return o;};
  const mid=ims[ims.length>>1],A=gray(mid,80),B=gray(mid,320),M=24;
  return ims.map(im=>{
    if(im===mid||Math.abs(im.width/im.height-mid.width/mid.height)>.02)return [0,0];
    const a=gray(im,80),b=gray(im,320);if(a.h!==A.h||b.h!==B.h)return [0,0];
    const [,x,y]=best(A,a,0,0,5,6),[c,X,Y]=best(B,b,4*x,4*y,3,M);
    if(c>.92*cost(B,b,0,0,M))return [0,0]; // posunem se nic nezlepsi: neni to stejny zaber
    const sub=(l,r)=>{const k=l+r-2*c;return k>0?kClamp((l-r)/(2*k),-.5,.5):0;}; // vrchol paraboly mezi pixely
    const at=(dx,dy)=>Math.abs(dx)>M||Math.abs(dy)>M?c:cost(B,b,dx,dy,M);
    return [(X+sub(at(X-1,Y),at(X+1,Y)))/B.w,(Y+sub(at(X,Y-1),at(X,Y+1)))/B.h];
  });
}
/* Spolecny tvar animace: nejcastejsi pomer stran fotek. */
function kShape(S){
  const n=new Map();for(const p of S.photos){const k=p.r.toFixed(1);n.set(k,[...(n.get(k)||[]),p.r]);}
  const l=[...n.values()].sort((a,b)=>b.length-a.length)[0];return kClamp(l[0],.5,2);
}
function kFrame(S,cv,p,im,W,H){
  const a=W/H,z=S.zoom||1,[dx,dy]=p.shift||[0,0],whole=Math.max(p.r/a,a/p.r)>1.15;cv.width=W;cv.height=H;
  const g=cv.getContext('2d');
  if(!whole){const c=kCrop({...p,box:null},p.r,a),m=[dx/c.vx*W,dy/c.vy*H];g.setTransform(z,0,0,z,W/2-z*(W/2+m[0]),H/2-z*(H/2+m[1]));}
  kDraw(g,whole?p:{...p,box:null},im,0,0,W,H,whole);
}
const kEven=v=>2*Math.max(1,Math.round(v/2));
const kFrameSize=(S,long)=>{const a=kShape(S);return a>=1?[kEven(long),kEven(long/a)]:[kEven(long*a),kEven(long)];};
const kOrder=(S,l)=>S.boom&&l.length>2?l.concat(l.slice(1,-1).reverse()):l;
/* ---- okno ---- */
function kForm(S){
  const seq=++kSeq,alive=()=>seq===kSeq&&dlg.open&&!!$('#kView'),opt=(l,v)=>l.map(([k,n])=>`<option value="${k}"${String(k)===String(v)?' selected':''}>${esc(t(n))}</option>`).join('');
  const nums=(top,of)=>{const m=Math.min(top,of),l=[];for(let i=2;i<=m;i+=i<16?1:4)l.push([i,num(i)]);const c=S.gif?S.countG:S.countC;for(const x of [c,m])if(x<=m&&!l.some(k=>k[0]===x))l.push([x,num(x)]);return l.sort((a,b)=>a[0]-b[0]);};
  const total=S.of+0;
  openDlg(`<h2>Koláž nebo GIF</h2><div class="kTabs"><button id="kC" aria-pressed="${!S.gif}" class="${S.gif?'':'on'}">Koláž</button><button id="kG" aria-pressed="${S.gif}" class="${S.gif?'on':''}">Animace GIF</button></div>
  <div class="kBody" id="kForm"><div style="min-width:0"><div id="kView"><div id="kStage"><canvas></canvas></div></div><div class="row" id="kTools"></div>${S.gif?'<div id="kStrip"></div>':''}</div>
  <div class="kOpts"><label><span>Počet fotek</span><select id="kCount">${opt(nums(S.gif?60:16,Math.max(total,2)),S.gif?S.countG:S.countC)}</select></label>
  ${S.gif?`<label><span>Rychlost</span><select id="kMs">${opt([[100,'Rychle (10 fotek za sekundu)'],[200,'Svižně (5 za sekundu)'],[500,'Půl sekundy na fotku'],[1000,'Sekunda na fotku'],[2000,'Dvě sekundy na fotku']],S.ms||'')}</select></label>
  <label class="check"><input type="checkbox" id="kBoom"${S.boom?' checked':''}> <span>Tam a zpátky</span></label><label class="check"><input type="checkbox" id="kAlign"> <span>Srovnat chvění ruky</span></label>
  <label><span>Velikost</span><select id="kWidth">${opt([['480','Malá (480 px)'],['640','Střední (640 px)'],['960','Velká (960 px)']],S.width)}</select></label>
  <label><span>Formát</span><select id="kKinds">${opt([['gif','GIF'],['mp4','Video MP4 (mnohem menší soubor)'],['gif,mp4','GIF i MP4']],S.kinds)}</select></label>`
  :`<label><span>Tvar</span><select id="kRatio">${opt(KRATIO,S.ratio)}</select></label><label><span>Mezery</span><select id="kGap">${opt([['0','Žádné'],['1','Úzké'],['2','Střední'],['4','Široké']],S.gap)}</select></label>
  <label><span>Pozadí</span><select id="kBg">${opt([['#ffffff','Bílé'],['#111111','Černé']],S.bg)}</select></label><label><span>Popisek</span><input id="kCap" maxlength="80" value="${esc(S.caption)}"></label>`}
  <label><span>Uložit do složky</span></label><div class="row" style="flex-wrap:nowrap;margin-top:-8px"><input id="kDir" aria-label="Uložit do složky" value="${esc(S.dir)}"><button id="kPick">Vybrat</button></div>
  <label class="check"><input type="checkbox" id="kUp"${S.upload?' checked':''}> <span>Nahrát i do Monumentu</span></label></div></div>
  <div class="muted" id="kInfo" role="status" style="margin-top:10px"></div><div class="btns"><button data-close>Zrušit</button><button class="acc" id="kGo" disabled>${S.gif?'Vytvořit animaci':'Uložit koláž'}</button></div>`);
  const info=x=>{if(alive())$('#kInfo').textContent=x;};
  const read=()=>{
    S.dir=$('#kDir').value.trim();S.upload=$('#kUp').checked;
    if(S.gif){S.ms=+$('#kMs').value;S.boom=$('#kBoom').checked;S.width=$('#kWidth').value;S.kinds=$('#kKinds').value;}
    else{S.ratio=$('#kRatio').value;S.gap=$('#kGap').value;S.bg=$('#kBg').value;S.caption=$('#kCap').value.trim();}
    Object.assign(PREF,{kDir:S.dir,kWidth:S.width,kKinds:S.kinds,kRatio:S.ratio,kGap:S.gap,kBg:S.bg});savePref();
  };
  let turn=0,timer=0,ffmpeg=true;
  const ready=()=>{if(alive())$('#kGo').disabled=S.photos.length<2||(S.gif&&!ffmpeg);};
  const thumb=async id=>{
    if(!S.thumbs.has(id)){const r=await fetch(img(id));if(!r.ok)throw new Error('Náhled fotky se nepodařilo načíst');S.thumbs.set(id,await createImageBitmap(await r.blob()));}
    return S.thumbs.get(id);
  };
  /* nahledy pro vybrane fotky; ktera nejde nacist, ta vypadne */
  const load=async list=>{
    const out=[];let next=0;
    await Promise.all([1,2,3].map(async()=>{while(next<list.length&&alive()){const n=next++,p=list[n];try{const im=await thumb(p.id);out[n]={...p,im,r:im.width/im.height};}catch(e){}}}));
    return out.filter(Boolean);
  };
  const ask=skip=>api('/api/collage_plan',{ids:S.ids,exact:S.exact,count:S.gif?S.countG:S.countC,skip});
  const plan=async()=>{
    const my=++turn,ok=()=>alive()&&my===turn;clearTimeout(timer);S.sel=null;$('#kGo').disabled=true;info(t('Vybírám'));
    try{
      let p=await ask(S.skip);
      // ostrost fotek, ktere jeste neprosly Uklidem, spocita prohlizec z nahledu a vyber se zpresni
      for(let k=0;k<2&&p.check.length&&ok();k++){
        const rows={},cv=document.createElement('canvas');for(const id of p.check){if(!ok())return;try{rows[id]=await lookAt(id,cv);}catch(e){}}
        if(!Object.keys(rows).length)break;
        await api('/api/looks',{rows});p=await ask(S.skip);
      }
      const l=await load(p.photos);if(!ok())return;
      S.photos=l;S.of=p.of;S.variant=0;if(!S.dir&&!$('#kDir').value)$('#kDir').value=S.dir=p.dir;await arrange(my);
    }catch(e){if(ok())info(t(e.message));}
  };
  /* po kazde zmene fotek nebo tvaru */
  const arrange=async(my=++turn)=>{
    clearTimeout(timer);const ok=()=>alive()&&my===turn;
    if(S.photos.length<2){$('#kStage').firstChild.width=0;$('#kStage').querySelectorAll('button').forEach(b=>b.remove());tools();ready();return info(t('Vyber aspoň dvě fotky, videa sem nejdou'));}
    if(S.gif)animate();
    else{
      const z=kSizes(S,KFULL);
      try{const d=await api('/api/collage_layout',{photos:S.photos.map(p=>[p.r,p.box]),ratio:z.w/z.h,variant:S.variant});if(!ok())return;S.cells=d.cells;S.ways=d.of;}catch(e){if(ok())info(t(e.message));return;}
      paint();
    }
    tools();ready();info(S.of>S.photos.length?tf('Vybráno {0} z {1}',num(S.photos.length),num(S.of)):'');
  };
  /* velikost nahledu: vejde se do mista a na jemnem displeji zustane ostra */
  const stage=a=>{const v=$('#kView'),w=Math.min(v.clientWidth,v.clientHeight*a),cv=$('#kStage').firstChild;cv.style.width=w+'px';cv.style.height=w/a+'px';return [cv,Math.round(Math.max(w,w/a)*Math.min(2,devicePixelRatio||1))];};
  const paint=()=>{
    const [cv,long]=stage(+S.ratio),z=kSizes(S,long),g=kPaper(S,cv,z),cells=kCells(S,z);
    cells.forEach((c,n)=>kDraw(g,S.photos[n],S.photos[n].im,...c));
    const box=$('#kStage');let bs=[...box.querySelectorAll('button')];
    if(bs.length!==cells.length){bs.forEach(b=>b.remove());bs=cells.map((_,n)=>{const b=button('',()=>tap(n));b.dataset.n=n;b.setAttribute('aria-label',tf('Fotka {0}',n+1));drag(b,n);box.append(b);return b;});}
    bs.forEach((b,n)=>{const [x,y,w,h]=cells[n];b.style.cssText=`left:${100*x/z.W}%;top:${100*y/z.H}%;width:${100*w/z.W}%;height:${100*h/z.H}%`;b.classList.toggle('on',S.sel===n);b.setAttribute('aria-pressed',S.sel===n);});
  };
  let moved=false;
  const tap=n=>{
    if(moved){moved=false;return;}
    if(S.sel==null)S.sel=n;
    else{if(S.sel!==n){const p=S.photos;[p[n],p[S.sel]]=[p[S.sel],p[n]];for(const k of [n,S.sel])delete p[k].px,delete p[k].py;}S.sel=null;}
    paint();tools();
  };
  /* tazenim se posouva vyrez fotky v policku */
  const drag=(b,n)=>{
    let from=null;
    b.onpointerdown=e=>{moved=false;if(e.button)return;const p=S.photos[n],r=b.getBoundingClientRect(),c=kCrop(p,p.r,r.width/r.height);if(c)from={x:e.clientX,y:e.clientY,c,r};};
    b.onpointermove=e=>{if(!from)return;const dx=e.clientX-from.x,dy=e.clientY-from.y;if(!moved&&Math.hypot(dx,dy)<5)return;if(!moved){moved=true;b.setPointerCapture(e.pointerId);}
      const p=S.photos[n],c=from.c;p.px=kClamp(c.x-dx/from.r.width*c.vx,0,1-c.vx);p.py=kClamp(c.y-dy/from.r.height*c.vy,0,1-c.vy);paint();};
    b.onpointerup=b.onpointercancel=()=>{from=null;};
  };
  const drop=n=>{S.skip.push(S.photos[n].id);S.photos.splice(n,1);S.of--;S.sel=null;S.variant=0;arrange();};
  const swap=async()=>{
    const n=S.sel,my=++turn,skip=S.skip.concat(S.photos[n].id);
    try{
      const have=new Set(S.photos.map(p=>p.id)),p=(await ask(skip)).photos.find(k=>!have.has(k.id)),l=p?await load([p]):[];
      if(!alive()||my!==turn)return;
      if(!l.length)return toast('Jiná vhodná fotka tu není');
      S.skip=skip;S.of--;S.photos[n]=l[0];S.sel=null;await arrange(my);
    }catch(e){fail(e);}
  };
  const tools=()=>{
    const box=$('#kTools');box.innerHTML='';const say=x=>{const s=document.createElement('span');s.className='muted';s.textContent=t(x);box.append(s);};
    if(S.photos.length<2)return;
    if(S.gif){
      const strip=$('#kStrip');strip.innerHTML='';S.photos.forEach((p,n)=>{const b=button('',()=>drop(n));b.innerHTML=`<img alt="" src="${img(p.id)}">`;b.title=t('Vyřadit');b.setAttribute('aria-label',t('Vyřadit')+' '+(n+1));strip.append(b);});
      return say('Kliknutím dole fotku vyřadíš.');
    }
    if(S.sel==null){
      if(S.ways>1)box.append(button('Jiné rozložení',()=>{S.variant++;S.photos.forEach(p=>{delete p.px;delete p.py;});arrange();}));
      return say('Klikni na dvě fotky a prohodí se. Tažením posuneš výřez.');
    }
    if(S.of>S.photos.length)box.append(button('Vyměnit za jinou',swap));
    if(S.photos.length>2)box.append(button('Vyřadit',()=>drop(S.sel)));
    say('Klikni na druhou fotku a prohodí se.');
  };
  const animate=()=>{
    clearTimeout(timer);const P=S.photos,near=P.every(p=>p.s!=null)&&P[P.length-1].s-P[0].s<=60;
    if(S.ms==null){S.ms=near&&P.length>2?200:1000;$('#kMs').value=S.ms;}
    if(S.align==null)S.align=near;
    $('#kAlign').checked=S.align;
    const a=kShape(S),same=P.filter(p=>Math.max(p.r/a,a/p.r)<=1.15);P.forEach(p=>delete p.shift);
    // srovnavaji se jen snimky z jedne chvile, u ruznych zaberu by posun byl nahodny
    const mid=same[same.length>>1],burst=same.filter(p=>p.s!=null&&Math.abs(p.s-mid.s)<=60);
    if(S.align&&burst.length>1)kShake(burst.map(p=>p.im)).forEach((s,n)=>{burst[n].shift=s;});
    S.zoom=1/(1-2*Math.max(0,...P.flatMap(p=>(p.shift||[0]).map(Math.abs)))/Math.min(1,...same.map(p=>Math.min(p.r/a,a/p.r))));
    const [cv,long]=stage(a),[W,H]=kFrameSize(S,Math.min(long,640)),g=cv.getContext('2d');
    const frames=kOrder(S,P.map(p=>{const c=document.createElement('canvas');kFrame(S,c,p,p.im,W,H);return c;}));
    cv.width=W;cv.height=H;let n=0;
    const show=()=>{if(!alive()||!S.gif)return;g.drawImage(frames[n++%frames.length],0,0);timer=setTimeout(show,S.ms);};show();
  };
  /* ---- ulozeni: teprve ted se stahuji vetsi fotky, po jedne a s prestavkami ---- */
  const big=async id=>{
    if(!S.full.has(id)){
      if(S.full.size)await kWait(400);
      for(let k=0;;k++){
        if(!alive())throw new Error('');
        try{const r=await fetch(img(id,'fs')),b=await r.blob();if(r.ok&&b.type.startsWith('image/')){S.full.set(id,b);break;}}catch(e){}
        if(k>=2)throw new Error('Fotku se nepodařilo stáhnout, zkus to za chvíli');
        await kWait(2000*(k+1));
      }
    }
    return createImageBitmap(S.full.get(id));
  };
  const jpeg=(cv,q)=>new Promise((ok,no)=>cv.toBlob(b=>b?ok(b):no(new Error('Obrázek se nepodařilo vytvořit')),'image/jpeg',q));
  const make=async()=>{
    const cv=document.createElement('canvas'),P=S.photos;let g,cells,size,out=[];
    if(S.gif)size=kFrameSize(S,+S.width);else{const z=kSizes(S,KFULL);g=kPaper(S,cv,z);cells=kCells(S,z);}
    for(let n=0;n<P.length;n++){
      info(tf('Stahuji ze zařízení {0} z {1}',num(n+1),num(P.length)));
      const im=await big(P[n].id);if(!alive()){im.close();throw new Error('');}
      if(S.gif){kFrame(S,cv,P[n],im,...size);out.push(await jpeg(cv,.95));}else kDraw(g,P[n],im,...cells[n]);
      im.close();
    }
    return S.gif?new Blob(kOrder(S,out)):jpeg(cv,.93);
  };
  $('#kGo').onclick=async()=>{
    read();if(!S.dir)return info(t('Vyber složku, kam se má soubor uložit.'));
    $('#kForm').inert=true;$('#kGo').disabled=$('#kC').disabled=$('#kG').disabled=true;
    try{
      const body=await make();info(t(S.upload?'Ukládám a nahrávám':'Ukládám'));
      const d=new Date(),day=[d.getFullYear(),d.getMonth()+1,d.getDate()].map(x=>String(x).padStart(2,'0')).join('-');
      const q=new URLSearchParams({kinds:S.gif?S.kinds:'jpg',name:[t(S.gif?'Animace':'Koláž'),(S.gif?S.title:S.caption)||day].join(' '),dir:S.dir,ms:S.ms||200,upload:S.upload?1:0});
      const r=await fetch('/api/collage_save?'+q,{method:'POST',body}),x=await r.json();if(!r.ok)throw new Error(x.error);
      if(alive())kDone(S,x);else toast(tf('Uloženo: {0}',x.files.map(f=>f.name).join(', ')));
    }catch(e){if(alive()){$('#kForm').inert=false;$('#kC').disabled=$('#kG').disabled=false;ready();info(t(e.message)||'');}}
  };
  $('#kC').onclick=()=>{if(S.gif){read();S.gif=false;S.skip=[];kForm({...S,photos:[],of:total});}};
  $('#kG').onclick=()=>{if(!S.gif){read();S.gif=true;S.skip=[];kForm({...S,photos:[],of:total});}};
  $('#kCount').onchange=()=>{S[S.gif?'countG':'countC']=+$('#kCount').value;plan();};
  for(const id of ['kRatio','kGap','kBg','kCap','kMs','kBoom'])if($('#'+id))$('#'+id).onchange=()=>{read();if(id==='kRatio')S.variant=0;if(S.photos.length)arrange();};
  if(S.gif)$('#kAlign').onchange=()=>{S.align=$('#kAlign').checked;if(S.photos.length)arrange();};
  $('#kPick').onclick=()=>{read();kSeq++;clearTimeout(timer);pickFolder(S.dir,p=>{if(p){S.dir=PREF.kDir=p;savePref();}kForm(S);});};
  if(S.gif)api('/api/film').then(f=>{if(!alive())return;ffmpeg=f.ffmpeg;ready();if(!ffmpeg)need(f);},()=>{});
  /* GIF a MP4 sklada ffmpeg; kdyz chybi, nabidne se jeho stazeni */
  const need=async f=>{
    const s=f.setup,box=$('#kTools');clearTimeout(need.t);
    if(f.ffmpeg){ffmpeg=true;tools();return ready();}
    box.innerHTML='';const say=document.createElement('span');box.append(say);
    say.textContent=s.running?tf('Stahuji ffmpeg {0} %',s.size?Math.floor(100*s.bytes/s.size):0):s.error?filmErr(s.error):t(f.can_install?'Animace skládá volně šiřitelný program ffmpeg, který tu ještě není (stáhne se asi 200 MB z GitHubu).':'Animace skládá program ffmpeg. Nainstaluj ho a otevři tohle okno znovu.');
    if(!s.running&&f.can_install)box.append(button('Stáhnout ffmpeg',async()=>{try{await api('/api/ffmpeg_install',{});need(await api('/api/film'));}catch(e){fail(e);}},'acc'));
    if(s.running){await kWait(800);if(alive())api('/api/film').then(x=>alive()&&need(x),fail);}
  };
  S.photos.length?arrange():plan();
}
function kDone(S,r){
  kSeq++;
  openDlg(`<h2>Hotovo</h2><div class="flList">${r.files.map((f,n)=>`<div><span style="flex:1;min-width:0"><b>${esc(f.name)}</b><span class="muted">${bytes(f.size)}</span></span><button data-o="${n}">Otevřít</button></div>`).join('')}</div><p id="kUpInfo"></p>
    <div class="btns"><button id="kBack">Zpět k úpravám</button><button id="kFolder">Otevřít složku</button><button class="acc" data-close>Zavřít okno</button></div>`);
  $('#kUpInfo').textContent=r.uploaded==='new'?t('Kopie je nahraná. V knihovně se objeví, až ji Monument zpracuje, může to trvat několik minut.'):r.uploaded?t('Úplně stejná kopie už v Monumentu je.'):r.upload_error?tf('Do Monumentu se nahrát nepodařilo: {0}',t(r.upload_error)):'';
  const open=(n,folder)=>api('/api/collage_open',{path:r.files[n].path,folder}).catch(fail);
  dlg.querySelectorAll('[data-o]').forEach(b=>b.onclick=()=>open(+b.dataset.o));$('#kFolder').onclick=()=>open(0,true);
  $('#kBack').onclick=()=>{S.upload=false;kForm(S);};
}
Object.assign(EN,{
'Koláž / GIF':'Collage / GIF','Koláž nebo GIF':'Collage or GIF','Koláž':'Collage','Animace':'Animation','Animace GIF':'Animated GIF',
'Vyber aspoň dvě fotky, videa sem nejdou':'Choose at least two photos, videos cannot be used here',
'Čtverec':'Square','Na šířku 4:3':'Landscape 4:3','Na šířku 16:9':'Landscape 16:9','Na výšku 3:4':'Portrait 3:4','Na výšku 9:16':'Portrait 9:16',
'Počet fotek':'Number of photos','Rychlost':'Speed','Rychle (10 fotek za sekundu)':'Fast (10 photos per second)','Svižně (5 za sekundu)':'Brisk (5 per second)',
'Půl sekundy na fotku':'Half a second per photo','Sekunda na fotku':'One second per photo','Dvě sekundy na fotku':'Two seconds per photo',
'Tam a zpátky':'Back and forth','Srovnat chvění ruky':'Steady the shake','Malá (480 px)':'Small (480 px)','Střední (640 px)':'Medium (640 px)','Velká (960 px)':'Large (960 px)',
'Formát':'Format','Video MP4 (mnohem menší soubor)':'MP4 video (much smaller file)','GIF i MP4':'GIF and MP4',
'Tvar':'Shape','Mezery':'Gaps','Žádné':'None','Úzké':'Narrow','Střední':'Medium','Široké':'Wide','Pozadí':'Background','Bílé':'White','Černé':'Black','Popisek':'Caption',
'Nahrát i do Monumentu':'Also upload to the Monument','Vytvořit animaci':'Create animation','Uložit koláž':'Save collage','Vybráno {0} z {1}':'Picked {0} of {1}',
'Fotka {0}':'Photo {0}','Jiná vhodná fotka tu není':'There is no other suitable photo here','Vyřadit':'Remove','Kliknutím dole fotku vyřadíš.':'Click a photo below to remove it.',
'Jiné rozložení':'Another layout','Klikni na dvě fotky a prohodí se. Tažením posuneš výřez.':'Click two photos to swap them. Drag to move the crop.',
'Vyměnit za jinou':'Replace with another','Klikni na druhou fotku a prohodí se.':'Click another photo to swap them.',
'Náhled fotky se nepodařilo načíst':'The photo preview could not be loaded','Fotku se nepodařilo stáhnout, zkus to za chvíli':'The photo could not be downloaded, try again in a while',
'Obrázek se nepodařilo vytvořit':'The image could not be created','Vyber složku, kam se má soubor uložit.':'Choose a folder to save the file to.','Ukládám a nahrávám':'Saving and uploading',
'Animace skládá volně šiřitelný program ffmpeg, který tu ještě není (stáhne se asi 200 MB z GitHubu).':'Animations are made with the free program ffmpeg, which is not here yet (about 200 MB from GitHub).',
'Animace skládá program ffmpeg. Nainstaluj ho a otevři tohle okno znovu.':'Animations are made with ffmpeg. Install it and open this window again.',
'Hotovo':'Done','Otevřít':'Open','Zpět k úpravám':'Back to editing','Do Monumentu se nahrát nepodařilo: {0}':'The upload to the Monument failed: {0}',
'Monument tenhle typ souboru nepřijímá':'The Monument does not accept this file type','Tenhle soubor už na disku není':'This file is no longer on the disk',
'Ještě se ukládá předchozí koláž':'The previous collage is still being saved','Neplatné rozložení':'Invalid layout','Neplatný obrázek':'Invalid image',
});
"""
