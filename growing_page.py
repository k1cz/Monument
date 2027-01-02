# -*- coding: utf-8 -*-
"""Zalozka Vzpominek Jak jsme rostli (#growing/<osoba>/<osoba>...). Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'Jak jsme rostli':'How we grew','Z každého věku nejlepší fotka. Vyber jednoho člověka, nebo až čtyři vedle sebe ve stejném věku.':'The best photo from every age. Pick one person, or up to four side by side at the same age.',
'Lidé na stránce':'People on the page','Doplnit narozeniny…':'Add a birthday…','Nejvýš čtyři lidi najednou':'Four people at most',
'Jak dělit věk':'How to split the age','Po letech':'By years','Po půl roce':'By half-years','První tři roky po měsících':'First three years by months','Co z fotky ukázat':'What to show of the photo','Obličej zblízka':'Face close up','Jen společné věky':'Only ages they share',
'do 1 roku':'under 1 year','do půl roku':'under half a year','půl roku':'half a year','{0} roku':'{0} years','první měsíc':'first month',
'Aby šlo fotky seřadit podle věku, doplň aspoň jedny narozeniny.':'To sort the photos by age, add at least one birthday.','Nejdřív někoho pojmenuj na stránce Lidé.':'Name somebody on the People page first.','Hledám nejlepší fotky…':'Looking for the best photos…','Fotky se nepodařilo načíst.':'The photos could not be loaded.',
'Žádná fotka s datem a potvrzeným obličejem tu není.':'There is no photo with a date and a confirmed face.','Společný věk s fotkou tu žádný není.':'There is no shared age with a photo.',
'Tak starý(á) ještě není':'Not that old yet','Z tohohle věku tu fotka není':'No photo from this age',
'Možná to není {0}':'This may not be {0}','Možná má špatné datum':'The date may be wrong','vybraná ručně':'chosen by hand','Vyměnit':'Change','Vyměnit ({0})':'Change ({0})',
'{0}: {1}':'{0}: {1}','Klikni na fotku, která má tenhle věk zastupovat. Nejlepší jsou první.':'Click the photo that should stand for this age. The best ones are first.','Vrátit návrh':'Back to the suggestion','Otevřít fotku':'Open the photo','Fotka je vyměněná':'The photo is changed',
'Uložit obrázek':'Save picture','Skládám obrázek: {0} z {1}':'Putting the picture together: {0} of {1}','{0} fotek se nepodařilo načíst, v obrázku chybí.':'{0} photos could not be loaded and are missing in the picture.','Obrázek se nepodařilo uložit':'The picture could not be saved',
'Neznámé dělení věku':'Unknown split of the age','Nejdřív doplň datum narození':'Add the date of birth first','Vyber jednoho až čtyři lidi':'Pick one to four people','Z tohohle věku tu žádná fotka není':'There is no photo from this age','Tahle fotka do tohohle věku nepatří':'This photo does not belong to this age',
'Soubor growing.json je poškozený, vybrané fotky teď nejde změnit':'The file growing.json is damaged, chosen photos cannot be changed now'
});
document.head.insertAdjacentHTML('beforeend',`<style>
.gwOpt{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0}.gwOpt select{width:auto;max-width:100%}.gwOpt button.on{background:var(--acc);color:#1a1300;border-color:transparent}
.gw{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(100%,calc(var(--n)*165px)),1fr));gap:18px 16px;margin-top:16px}
.gwAge h3{margin:0 0 6px;font-size:15px}.gwAge>div{display:grid;grid-template-columns:repeat(var(--n),minmax(0,1fr));gap:6px}
.gwAge figure{margin:0;min-width:0}.gwPic{position:relative;aspect-ratio:1;border-radius:10px;overflow:hidden;background:var(--panel2)}
.gwPic>button:first-child{display:block;width:100%;height:100%;padding:0;border:0;border-radius:0;background:none}
.gwPic .gwSwap{position:absolute;right:6px;bottom:6px;padding:3px 9px;font-size:12px;background:#000b;color:#fff;border-color:#fff4}
.gw figcaption{margin-top:4px;font-size:12px;color:var(--dim);line-height:1.35;overflow-wrap:anywhere}.gw figcaption b{color:var(--txt);font-weight:500}.gw figcaption .bad{display:block;color:var(--bad)}
.gwNone{display:grid;place-items:center;height:100%;padding:8px;text-align:center;font-size:12px;color:var(--dim)}
.gw.fit .crop img,.faces.fit .crop img{width:100%!important;height:100%!important;left:0!important;top:0!important;object-fit:contain!important}
</style>`);
(()=>{
const MOST=4,ZOOM=2.1,CROP=1.35;            // kolikrat vetsi okoli obliceje je videt; o kolik ho zvetsuje uz placeCrops
const STEPS={year:'Po letech',half:'Po půl roce',month:'První tři roky po měsících'};
let D=null,KEY='',seq=0,bad=false,making=false,refined='';
const here=()=>ROUTE.v==='growing',page=()=>$('#page'),name=id=>who(id)?.name||'?';
const step=()=>STEPS[PREF.growStep]?PREF.growStep:'year',fit=()=>PREF.growFit==='whole';
const ageText=(pid,s)=>{const p=who(pid);return p?.b?ageAt(p.b,s)?.text||'':'';};
const DATE=new Intl.DateTimeFormat(LOC,{day:'numeric',month:'numeric',year:'numeric',timeZone:'UTC'}),date=s=>DATE.format(new Date(s*1000));
function label(n,st=D.step){
  if(st==='month')return n?unit(n,'months'):t('první měsíc');
  if(st==='half'){if(n<2)return t(n?'půl roku':'do půl roku');if(n%2)return tf('{0} roku',(n/2).toLocaleString(LOC));n/=2;}
  return n?unit(n,'years'):t('do 1 roku');
}
/* Kdo je na strance: z adresy, naposledy vybrani, jinak dva nejmladsi. Starsi je vlevo. */
function people(){
  const can=CAT.people.filter(p=>p.b),ok=l=>[...new Set(l.map(Number))].filter(i=>can.some(p=>p.id===i)).slice(0,MOST);
  let l=ok(location.hash.split('/').slice(1));if(!l.length)l=ok(PREF.growWho||[]);
  return l.length?l:can.sort((a,b)=>a.b<b.b?1:-1).slice(0,2).reverse().map(p=>p.id);
}
const rows=()=>D.ages.filter(a=>!PREF.growBoth||D.people.length<2||a.cells.every(Boolean));
const cells=()=>rows().flatMap(a=>a.cells.map((c,k)=>c&&{...c,n:a.n,pid:D.people[k]}).filter(Boolean)).filter(c=>BYID.has(c.id));
window.growPage=()=>{
  if(!CAT)return firstRun();
  $('#title').textContent=t('Jak jsme rostli');
  const ps=people(),key=JSON.stringify([ps,step(),REV]);
  if(ps.length&&key!==KEY){if(!D||String(D.people)!==String(ps)||D.step!==step())D=null;KEY=key;load(ps);}
  draw();
};
window.growSeen=()=>{if(here()&&!making){const y=page().scrollTop;render();page().scrollTop=y;}};
async function load(ps,round=0){
  const my=++seq;bad=false;
  try{const d=await api('/api/growing',{people:ps,step:step()});if(my!==seq)return;D=d;}
  catch(e){if(my!==seq)return;bad=true;KEY='';if(here())fail(e);}
  if(here()){redraw();if(D&&!bad&&round<2)refine(ps,my,round);}
}
/* Ostrost fotek, ktere jeste neprosly Uklidem, spocita prohlizec z nahledu ulozenych v pocitaci a navrh se zpresni. */
async function refine(ps,my,round){
  const todo=D.check,key=todo.join(),found={},cv=document.createElement('canvas');if(!todo.length||refined===key)return;refined=key;
  for(const id of todo){if(my!==seq||!here())return;try{found[id]=await lookAt(id,cv);}catch(e){}}
  if(!Object.keys(found).length)return;
  try{await api('/api/looks',{rows:found});}catch(e){return;}
  while(dlg.open||making||!$('#viewer').hidden){await new Promise(ok=>setTimeout(ok,500));if(my!==seq)return;}    // nic nemenit pod rukama
  if(my===seq&&here())load(ps,round+1);
}
const go=ps=>{PREF.growWho=ps;savePref();location.hash='growing/'+ps.join('/');};
const redraw=()=>{const y=page().scrollTop;render();page().scrollTop=y;};
const pick=(title,opts,v,run)=>{const s=document.createElement('select');s.title=t(title);s.setAttribute('aria-label',s.title);opts.forEach(([k,n])=>s.add(new Option(n,k,false,k===v)));s.onchange=()=>run(s.value);return s;};
const wide=b=>{const e=ZOOM/CROP;return [b[0]-b[2]*(e-1)/2,b[1]-b[3]*(e-1)/2,b[2]*e,b[3]*e].map(Math.round);};
const pic=(c,size)=>`<span class="crop" data-box="${(c.box&&!fit()?wide(c.box):[0,0,0,0]).join()}"><img alt="" loading="lazy" src="${img(c.id,size)}"></span>`;
const size=c=>fit()||!c.box||c.box[2]>=1800?'tn':'fs';
const odd=(c,pid)=>c.odd?t(c.odd==='face'?tf('Možná to není {0}',name(pid)):'Možná má špatné datum'):'';
const para=x=>{const p=document.createElement('p');p.className='muted';p.textContent=t(x);return p;};
const empty=x=>{const e=document.createElement('div');e.className='empty';e.textContent=t(x);return e;};
function draw(){
  const box=page(),ps=people(),act=$('#actions'),line=()=>{const d=document.createElement('div');d.className='gwOpt';return d;};
  box.textContent='';act.textContent='';$('#sub').textContent='';
  if(!CAT.people.length)return box.append(empty('Nejdřív někoho pojmenuj na stránce Lidé.'));
  box.append(para('Z každého věku nejlepší fotka. Vyber jednoho člověka, nebo až čtyři vedle sebe ve stejném věku.'));
  const who1=line(),opt=line(),none=CAT.people.filter(p=>!p.b);who1.setAttribute('role','group');who1.setAttribute('aria-label',t('Lidé na stránce'));
  CAT.people.filter(p=>p.b).sort((a,b)=>a.b<b.b?-1:1).forEach(p=>{const on=ps.includes(p.id),b=button('',()=>{
      if(!on&&ps.length>=MOST)return toast('Nejvýš čtyři lidi najednou');
      const l=on?ps.filter(i=>i!==p.id):[...ps,p.id].sort((a,b)=>who(a).b<who(b).b?-1:1);if(l.length)go(l);},on?'on':'');
    b.textContent=p.name;b.setAttribute('aria-pressed',on);who1.append(b);});
  if(none.length)who1.append(pick('Doplnit narozeniny…',[['',t('Doplnit narozeniny…')],...none.map(p=>[String(p.id),p.name])],'',v=>{if(v)bornDlg(who(+v));}));
  box.append(who1);
  if(!ps.length)return box.append(empty('Aby šlo fotky seřadit podle věku, doplň aspoň jedny narozeniny.'));
  opt.append(pick('Jak dělit věk',Object.entries(STEPS).map(([k,v])=>[k,t(v)]),step(),v=>{PREF.growStep=v;savePref();render();}),
    pick('Co z fotky ukázat',[['face',t('Obličej zblízka')],['whole',t('Celá fotka')]],fit()?'whole':'face',v=>{PREF.growFit=v;savePref();redraw();}));
  if(ps.length>1){const l=document.createElement('label'),i=document.createElement('input');l.className='check';i.type='checkbox';i.checked=!!PREF.growBoth;i.onchange=()=>{PREF.growBoth=i.checked;savePref();redraw();};l.append(i,' '+t('Jen společné věky'));opt.append(l);}
  box.append(opt);
  if(!D)return box.append(empty(bad?'Fotky se nepodařilo načíst.':'Hledám nejlepší fotky…'));
  const rs=rows(),cs=cells();
  if(!rs.length)return box.append(empty(D.ages.length?'Společný věk s fotkou tu žádný není.':'Žádná fotka s datem a potvrzeným obličejem tu není.'));
  const ids=[...new Set(cs.map(c=>c.id))],title=D.people.map(name).join(', '),save=button('Uložit obrázek',()=>poster(save),'acc');
  act.append(iconBtn(button('',show),'play','Promítat'),save);save.disabled=making;
  if(D.people.length===1)act.append(button('Sestřih',()=>filmDlg({ids,exact:true},title)),button('Koláž / GIF',()=>collageDlg({ids,title,exact:true})));
  const g=document.createElement('div');g.className='gw'+(fit()?' fit':'');g.style.setProperty('--n',D.people.length);
  for(const a of rs){
    const e=document.createElement('section'),h=document.createElement('h3'),line=document.createElement('div');e.className='gwAge';h.textContent=label(a.n);
    a.cells.forEach((c,k)=>line.append(tile(c&&BYID.has(c.id)?c:null,D.people[k],a.n,k)));e.append(h,line);g.append(e);
  }
  box.append(g);placeCrops(g);
}
function tile(c,pid,n,k){
  const f=document.createElement('figure'),p=document.createElement('div'),cap=document.createElement('figcaption');p.className='gwPic';
  const many=D.people.length>1;
  if(!c){p.innerHTML=`<div class="gwNone">${esc(t(D.now[k]<n?'Tak starý(á) ještě není':'Z tohohle věku tu fotka není'))}</div>`;if(many)cap.innerHTML=`<b>${esc(name(pid))}</b>`;}
  else{
    const b=button('',()=>view(c.id,pid,n));b.innerHTML=pic(c,size(c));b.title=t('Otevřít fotku');b.setAttribute('aria-label',`${b.title}: ${name(pid)}, ${ageText(pid,c.s)}`);p.append(b);
    if(c.of>1||c.hand){const s=button(tf('Vyměnit ({0})',num(c.of)),()=>swap(pid,n,k),'gwSwap');s.setAttribute('aria-label',`${t('Vyměnit')}: ${name(pid)}, ${label(n)}`);p.append(s);}
    cap.innerHTML=(many?`<b>${esc(name(pid))}</b> · `:'')+esc([ageText(pid,c.s),date(c.s),c.hand&&t('vybraná ručně')].filter(Boolean).join(' · '))+(c.odd?`<span class="bad">${esc(odd(c,pid))}</span>`:'');
  }
  f.append(p,cap);return f;
}
function view(id,pid,n){const cs=cells();LIST=cs.map(c=>BYID.get(c.id));openViewer(Math.max(0,cs.findIndex(c=>c.id===id&&c.pid===pid&&c.n===n)));}
function show(){LIST=cells().map(c=>({...BYID.get(c.id),cap:name(c.pid)+', '+ageText(c.pid,c.s)}));slideshow(0);LIST=LIST.map(i=>BYID.get(i.id));}
async function swap(pid,n,k){
  const ask={person:pid,step:D.step,n},d=D;let got;try{got=await api('/api/growing',{do:'more',...ask});}catch(e){return fail(e);}
  if(D!==d||!here())return;
  const cell=d.ages.find(a=>a.n===n).cells[k];
  openDlg(`<h2>${esc(tf('{0}: {1}',name(pid),label(n)))}</h2><p>${t('Klikni na fotku, která má tenhle věk zastupovat. Nejlepší jsou první.')}</p><div class="faces pick big${fit()?' fit':''}"></div><div class="btns">${cell.hand?`<button type="button" class="ghost" id="gwBack">${t('Vrátit návrh')}</button>`:''}<button type="button" id="fMore"></button><button type="button" data-close>${t('Zrušit')}</button></div>`);
  dlg.classList.add('wide');
  const put=async body=>{dlg.close();try{const r=await api('/api/growing',{...body,...ask});
    const a=(D||d).ages.find(a=>a.n===n),at=(D||d).people.indexOf(pid);if((D||d).step===ask.step&&a&&at>=0)a.cells[at]=r.cell;if(here())redraw();if(body.do==='pick')toast('Fotka je vyměněná');}catch(e){fail(e);}};
  faceGrid(got.photos,c=>c.id===got.on&&cell.hand?dlg.close():put({do:'pick',id:c.id}),(c,b)=>{if(c.id===got.on){b.classList.add('on');b.setAttribute('aria-current','true');}
    b.title=[ageText(pid,c.s),date(c.s),odd(c,pid)].filter(Boolean).join(' · ');b.setAttribute('aria-label',b.title);return pic(c,'tn')+`<i class="yr">${c.odd?'⚠ ':''}${esc(ageText(pid,c.s))}</i>`;});
  if($('#gwBack'))$('#gwBack').onclick=()=>put({do:'reset'});
}
/* ---- obrazek ke stazeni: veky vedle sebe, lide pod sebou ---- */
async function load1(id){for(const s of ['fs','tn'])try{const r=await fetch(img(id,s));if(r.ok)return await createImageBitmap(await r.blob());}catch(e){}return null;}
function paint(g,c,im,x,y,S){
  if(fit()||!c.box)return kDraw(g,{},im,x,y,S,S,true);
  const W=im.width,H=im.height,[a,b,w,h]=c.box.map(v=>v/1e4),side=Math.min(Math.max(w*W,h*H)*ZOOM,W,H),at=(p,l,M)=>Math.max(0,Math.min(M-side,(p+l/2)*M-side/2));
  g.imageSmoothingQuality='high';g.drawImage(im,at(a,w,W),at(b,h,H),side,side,x,y,S,S);
}
async function poster(btn){
  if(making)return;making=true;
  const rs=rows(),ps=D.people,P=ps.length,all=cells().length,word=btn.textContent,names=ps.map(name),txt=rs.map(a=>label(a.n)),d=D;let done=0,lost=0;btn.disabled=true;
  // sloupcu tolik, aby byl obrazek zhruba na sirku 4:3
  const N=rs.length,cols=Math.max(1,Math.min(N,Math.round(Math.sqrt(N*(P+.2)*4/3)))),lines=Math.ceil(N/cols),S=Math.floor(Math.min(620,Math.sqrt(24e6/(cols*lines*(P+.2))))),gap=Math.round(S*.04),cap=Math.round(S*.17),top=Math.round(S*.36);
  const cv=document.createElement('canvas'),g=cv.getContext('2d'),font=(px,b)=>{g.font=`${b?600:400} ${Math.round(px)}px "Segoe UI",Roboto,Arial,sans-serif`;};
  cv.width=cols*(S+gap)+gap;cv.height=top+lines*(P*(S+gap)+cap)+gap;
  try{
    g.fillStyle='#fff';g.fillRect(0,0,cv.width,cv.height);g.fillStyle='#222';g.textAlign='center';g.textBaseline='middle';
    let px=S*.17;const head=names.join(' · ');font(px,true);const wd=g.measureText(head).width;if(wd>cv.width*.92)font(px*=cv.width*.92/wd,true);g.fillText(head,cv.width/2,top/2);
    for(let i=0;i<N;i++){
      const x=gap+i%cols*(S+gap),y=top+Math.floor(i/cols)*(P*(S+gap)+cap);
      for(let k=0;k<P;k++){
        const c=rs[i].cells[k],Y=y+k*(S+gap);g.fillStyle='#eee';g.fillRect(x,Y,S,S);
        if(c&&BYID.has(c.id)){const im=await load1(c.id);if(im){paint(g,c,im,x,Y,S);im.close();}else lost++;btn.textContent=tf('Skládám obrázek: {0} z {1}',num(++done),num(all));}
        if(P>1&&i%cols===0){font(S*.075,true);const w=Math.min(S,g.measureText(names[k]).width+S*.08);g.fillStyle='#000a';g.fillRect(x,Y+S-S*.13,w,S*.13);g.fillStyle='#fff';g.fillText(names[k],x+w/2,Y+S-S*.062,S*.92);}
      }
      font(S*.1,true);g.fillStyle='#222';g.fillText(txt[i],x+S/2,y+P*(S+gap)+cap*.35,S);
    }
    if(all&&lost===all)throw new Error('Fotky se nepodařilo načíst.');
    const blob=await new Promise(ok=>cv.toBlob(ok,'image/jpeg',.92));if(!blob)throw new Error('Obrázek se nepodařilo uložit');
    const a=document.createElement('a');a.href=URL.createObjectURL(blob);a.download=t('Jak jsme rostli')+' - '+names.join(', ').replace(/[\\/:*?"<>|]/g,' ')+'.jpg';document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(a.href),60000);
    if(lost)toast(tf('{0} fotek se nepodařilo načíst, v obrázku chybí.',num(lost)),{err:true});
  }catch(e){fail(e);}
  finally{making=false;btn.disabled=false;btn.textContent=word;if(here()&&(D!==d||!btn.isConnected))redraw();}
}
if(CAT&&here())render();
})();
"""
