# -*- coding: utf-8 -*-
"""Nabidka "Nejspis je to..." v okne Kdo je to? a nabidka volnych obliceju na strance cloveka. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, num...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Nejspíš:':'Most likely:','Možná:':'Maybe:','Porovnávám se známými lidmi…':'Comparing with known people…','Učím se známé obličeje ({0} z {1})…':'Learning the known faces ({0} of {1})…',
'Nikomu pojmenovanému se to moc nepodobá, nejspíš je to někdo nový.':'This does not look much like anyone named, it is probably somebody new.','Odebrat odlišné ({0})':'Remove the different ones ({0})',
'Označené obličeje vypadají jako někdo jiný než {0}.':'The marked faces look like somebody else than {0}.',
'Studio umí navrhnout, kdo to je, podle už potvrzených obličejů. Počítá se jen v tomhle počítači.':'Studio can suggest who this is from faces already confirmed. It is computed on this computer only.',
'Zapnout návrhy (stáhne {0} MB)':'Turn on suggestions (downloads {0} MB)','Stahuji model: {0} %':'Downloading the model: {0} %',
'Stažený model je poškozený, zkus to znovu.':'The downloaded model is damaged, try again.','Model se nepodařilo stáhnout. Zkontroluj připojení k internetu.':'The model could not be downloaded. Check the internet connection.',
'Nejspíš je to taky {0}':'This is probably also {0}','Možná je to {0}':'This may be {0}','Studio hledá další obličeje, které patří k {0}…':'Studio is looking for more faces that belong to {0}…',
'Studio se učí obličeje: {0} z {1}. Nabídka se průběžně doplňuje.':'Studio is learning the faces: {0} of {1}. The offers are being added.',
'Studio může najít další obličeje, které patří k {0}. Nejdřív se musí naučit {1} obličejů, asi {2} min. Běží to jen v počítači a Monument to nezatíží.':'Studio can find more faces that belong to {0}. First it has to learn {1} faces, about {2} min. It runs on the computer only and puts no load on the Monument.',
'Začít hledat':'Start looking','Zkusit znovu':'Try again','Hledání dalších obličejů se zastavilo na chybě. Podrobnosti jsou v záznamu Studia.':'Looking for more faces stopped on an error. Details are in the Studio log.','Další volné obličeje, které patří k {0}, teď nevidím.':'I see no more free faces that belong to {0} now.',
'U {0} obličejů to nejde poznat, protože jejich náhled v počítači ještě není.':'{0} faces cannot be judged because their thumbnail is not on the computer yet.',
'Aby šlo hledat další obličeje, potvrď nejdřív u {0} aspoň tři fotky.':'To look for more faces, confirm at least three photos of {0} first.',
'Potvrdit vybrané ({0})':'Confirm selected ({0})','Vybrané to nejsou ({0})':'Selected are not them ({0})','Vybrat všechny':'Select all','Zrušit výběr':'Clear selection','Zobrazit víc':'Show more','Zobrazit míň':'Show less','Zvětšit':'Enlarge',
'Za {0} s přidám k {1}: {2}':'In {0} s I will add to {1}: {2}','Vrátit':'Undo','Přidat hned':'Add now','Přidáno k {0}':'Added to {0}','Odmítnuto, znovu se nenabídnou':'Refused, they will not be offered again',
'Monument některé obličeje nepřidal, zůstaly v nabídce':'The Monument did not add some of the faces, they stay in the offers'
});
document.head.insertAdjacentHTML('beforeend',`<style>
#nWho{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px;color:var(--dim)}#nWho p{margin:0;flex:1 1 100%}
.faces button.other{box-shadow:0 0 0 2px var(--bad)}.faces button .oth{position:absolute;left:4px;top:3px;max-width:90%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px;background:var(--bad);color:#fff;border-radius:5px;padding:0 5px}
#offers{flex:none;padding:12px 18px;border-bottom:1px solid var(--line);max-height:65vh;overflow:auto}#offers p{margin:0;color:var(--dim)}
#offers h3{margin:0 0 8px;font-size:14px}#offers h3 em{font-style:normal;color:var(--dim);font-weight:400;margin-left:6px}#offers .faces+h3{margin-top:12px}
#offers .faces{max-height:none;margin:0;overflow:visible}#offers .faces.less{max-height:190px;overflow:auto}#offers .off1{position:relative}#offers .off1>button:first-child{width:100%;display:block}
#offers .zoom{display:grid;place-items:center;position:absolute;right:4px;top:4px;width:24px;height:24px;aspect-ratio:auto;padding:0;border-radius:6px;background:#000b;opacity:1;line-height:1}
#offers .row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px}
</style>`);
/* faces = nabizene obliceje, drop(f) = odskrtne oblicej. Jmeno se jen predvyplni, ulozi ho az clovek. */
window.whoIsIt=async(faces,drop)=>{
  const box=$('#nWho'),open=()=>box.isConnected&&dlg.open,wait=ms=>new Promise(ok=>setTimeout(ok,ms));
  const say=x=>{box.textContent=x;};
  const mark=o=>{dlg.querySelectorAll('.oth').forEach(e=>e.remove());dlg.querySelectorAll('.other').forEach(b=>b.classList.remove('other'));
    for(const [f,p] of o){const b=dlg.querySelector(`[data-f="${f}"]`);if(!b)continue;b.classList.add('other');const e=document.createElement('span');e.className='oth';e.textContent=(who(p)?.name||'')+'?';b.append(e);}};
  const show=d=>{
    const ps=d.people.map(x=>({...x,p:who(x.person)})).filter(x=>x.p?.name);box.textContent='';
    if(!ps.length)return say(d.busy?d.learn?tf('Učím se známé obličeje ({0} z {1})…',num(d.learn[0]),num(d.learn[1])):t('Porovnávám se známými lidmi…'):t('Nikomu pojmenovanému se to moc nepodobá, nejspíš je to někdo nový.'));
    box.append(t(ps[0].level==='likely'?'Nejspíš:':'Možná:'));
    ps.forEach((x,n)=>{const b=button(x.p.name,()=>{$('#nName').value=x.p.name;nameHint();},n===0&&x.level==='likely'?'acc':'');b.type='button';box.append(b);});
    const other=Object.entries(d.other||{}).filter(([f])=>dlg.querySelector(`[data-f="${f}"]`));
    if(faces.length>1)mark(other);
    if(!d.busy&&other.length&&other.length<faces.length){const p=document.createElement('p');p.textContent=tf('Označené obličeje vypadají jako někdo jiný než {0}.',ps[0].p.name);
      const b=button(tf('Odebrat odlišné ({0})',num(other.length)),()=>{other.forEach(([f])=>drop(+f));b.remove();});b.type='button';box.append(p,b);}
  };
  const ask=extra=>api('/api/who',{faces,...extra});
  try{
    for(let d=await ask();open();d=await ask()){
      if(d.ready){show(d);if(!d.busy)return;}
      else if(d.setup?.busy)say(tf('Stahuji model: {0} %',Math.floor(100*d.setup.done/d.setup.size)));
      else{
        if(!d.setup?.can)return;
        box.textContent='';const p=document.createElement('p');p.textContent=d.setup.error?t(d.setup.error):t('Studio umí navrhnout, kdo to je, podle už potvrzených obličejů. Počítá se jen v tomhle počítači.');
        const b=button(tf('Zapnout návrhy (stáhne {0} MB)',num(Math.round(d.setup.size/1e6))),async()=>{b.disabled=true;try{await ask({do:'setup'});}catch(e){return fail(e);}whoIsIt(faces,drop);});b.type='button';box.append(p,b);return;
      }
      await wait(1000);
    }
  }catch(e){if(open())say('');}
};

/* ---- nabidka u cloveka ---- */
(()=>{
const WAIT=10;                  // s: jak dlouho jde potvrzeni vratit, nez se posle Monumentu
const box=$('#offers'),name=()=>who(pid)?.name||'';
let pid=null,data=null,on=new Set(),known=new Set(),more=false,seq=0,pend=null,drawn='';
const alive=n=>n===seq&&ROUTE.v==='person'&&ROUTE.id===pid;
async function load(extra,n=++seq){
  try{
    for(let body={person:pid,...extra};alive(n);body={person:pid}){
      const d=await api('/api/person_offers',body);
      if(!alive(n))return;
      data=d;draw();
      if(!d.busy&&!d.setup?.busy)return;
      await new Promise(ok=>setTimeout(ok,2000));
    }
  }catch(e){if(alive(n)){box.hidden=true;if(extra)fail(e);}}
}
/* Vola se pri kazdem vykresleni stranky; nova data si vezme jen pri zmene cloveka nebo katalogu. */
window.offersPage=()=>{
  const p=ROUTE.v==='person'&&CAT?who(ROUTE.id):null;
  if(!p?.name){box.hidden=true;pid=null;seq++;return;}
  const key=p.id+':'+REV;
  if(pid!==p.id){pid=p.id;data=null;on=new Set();known=new Set();more=false;box.hidden=true;}
  else if(box.dataset.key===key)return;
  box.dataset.key=key;drawn='';load();
};
function tile(f){
  const c=document.createElement('div'),b=document.createElement('button'),z=document.createElement('button');c.className='off1';
  b.type=z.type='button';b.setAttribute('aria-label',t('Obličej')+(f.y?' '+f.y[0]:''));b.innerHTML=`<span class="crop" data-box="${f.box.join()}"><img alt="" loading="lazy" src="${img(f.cid)}"></span>`+(f.n>1?`<em>${f.n}×</em>`:'')+yearTag(f);
  const set=()=>{b.classList.toggle('on',on.has(f.f));b.setAttribute('aria-pressed',on.has(f.f));};set();
  b.onclick=()=>{on.has(f.f)?on.delete(f.f):on.add(f.f);set();foot();};
  z.className='zoom';z.textContent='⤢';z.title=t('Zvětšit');z.setAttribute('aria-label',t('Zvětšit'));
  z.onclick=()=>openDlg(`<img alt="" src="${img(f.cid,'fs')}" style="display:block;max-width:100%;max-height:70vh;margin:auto"><div class="btns"><button data-close>${t('Zavřít')}</button></div>`);
  c.append(b,z);return c;
}
const free=()=>data.faces.filter(f=>!(pend?.pid===pid&&pend.ids.includes(f.f)));
function foot(){
  const r=box.querySelector('.row.act');if(!r)return;
  const ids=free().filter(f=>on.has(f.f)).map(f=>f.f),b=(label,run,cls)=>{const x=button(label,run,cls);x.disabled=!ids.length;return x;};r.textContent='';
  r.append(b(tf('Potvrdit vybrané ({0})',num(ids.length)),()=>confirm(ids),'acc'),b(tf('Vybrané to nejsou ({0})',num(ids.length)),()=>refuse(ids)),
    button(t(ids.length?'Zrušit výběr':'Vybrat všechny'),()=>{on=ids.length?new Set():new Set(free().map(f=>f.f));drawn='';draw();}));
  if(free().length>8)r.append(button(t(more?'Zobrazit míň':'Zobrazit víc'),()=>{more=!more;drawn='';draw();}));
}
function draw(){
  const say=x=>{const p=document.createElement('p');p.textContent=x;return p;},d=data,fs=free(),key=JSON.stringify([d,more,pend?.ids]);
  if(key===drawn)return;drawn=key;
  for(const f of fs)if(!known.has(f.f)){known.add(f.f);if(f.sure)on.add(f.f);}        // predvybrane jsou jen ty jiste a jen poprve
  const top=box.scrollTop,tops=[...box.querySelectorAll('.faces')].map(x=>x.scrollTop);box.textContent='';box.hidden=false;
  if(!d.ready){
    if(d.setup?.busy)return box.append(say(tf('Stahuji model: {0} %',Math.floor(100*d.setup.done/d.setup.size))));
    if(!d.setup?.can){box.hidden=true;return;}
    const r=document.createElement('div');r.className='row';r.append(button(tf('Zapnout návrhy (stáhne {0} MB)',num(Math.round(d.setup.size/1e6))),()=>load({do:'setup'})));
    return box.append(say(t(d.setup.error||'Studio umí navrhnout, kdo to je, podle už potvrzených obličejů. Počítá se jen v tomhle počítači.')),r);
  }
  if(d.why==='few')return box.append(say(tf('Aby šlo hledat další obličeje, potvrď nejdřív u {0} aspoň tři fotky.',name())));
  if(d.why==='learn'&&!d.busy){
    const r=document.createElement('div');r.className='row';r.append(button(t('Začít hledat'),()=>load({do:'learn'}),'acc'));
    return box.append(say(tf('Studio může najít další obličeje, které patří k {0}. Nejdřív se musí naučit {1} obličejů, asi {2} min. Běží to jen v počítači a Monument to nezatíží.',name(),num(d.of),num(Math.max(1,Math.round(d.of*.18/60))))),r);
  }
  if(d.why==='down'){
    const r=document.createElement('div');r.className='row';r.append(button(t('Zkusit znovu'),()=>load({do:'learn'})));
    box.append(say(t('Hledání dalších obličejů se zastavilo na chybě. Podrobnosti jsou v záznamu Studia.')),r);
    if(!fs.length)return;
  }
  for(const [sure,label] of [[true,'Nejspíš je to taky {0}'],[false,'Možná je to {0}']]){
    const l=fs.filter(f=>f.sure===sure);if(!l.length)continue;
    const h=document.createElement('h3'),g=document.createElement('div'),n=document.createElement('em');n.textContent=num(l.length);h.append(tf(label,name()),n);
    g.className='faces pick'+(more?'':' less');g.append(...l.map(tile));box.append(h,g);
  }
  if(fs.length){const r=document.createElement('div');r.className='row act';box.append(r);foot();}
  const last=[];
  if(d.busy)last.push(d.of?tf('Studio se učí obličeje: {0} z {1}. Nabídka se průběžně doplňuje.',num(d.seen),num(d.of)):fs.length?'':tf('Studio hledá další obličeje, které patří k {0}…',name()));
  else if(!fs.length&&!d.why)last.push(tf('Další volné obličeje, které patří k {0}, teď nevidím.',name()));
  if(!d.busy&&d.missing)last.push(tf('U {0} obličejů to nejde poznat, protože jejich náhled v počítači ještě není.',num(d.missing)));
  if(last.some(Boolean)){const p=say(last.filter(Boolean).join(' '));if(!d.busy&&d.missing){const a=document.createElement('a');a.href='#people';a.textContent=t('Doplnit náhledy');p.append(' ',a);}p.style.marginTop=fs.length?'10px':'';box.append(p);}
  placeCrops(box);box.scrollTop=top;[...box.querySelectorAll('.faces')].forEach((x,n)=>x.scrollTop=tops[n]||0);
}
/* Potvrzeni ceka WAIT sekund, aby slo vratit: Monument pridani najednou vratit neumi. */
function confirm(ids){
  if(pend)send();
  const el=document.createElement('div'),txt=document.createElement('span'),end=Date.now()+WAIT*1000,p={pid,ids,name:name(),el};pend=p;el.className='toast';
  const tick=()=>{txt.textContent=tf('Za {0} s přidám k {1}: {2}',Math.max(0,Math.ceil((end-Date.now())/1000)),p.name,num(ids.length))+' ';if(Date.now()>=end&&pend===p)send();};
  el.append(txt,button(t('Vrátit'),()=>{drop();drawn='';if(data&&pid===p.pid)draw();}),button(t('Přidat hned'),()=>send()));$('#toasts').append(el);tick();p.timer=setInterval(tick,500);
  drawn='';draw();
}
function drop(){clearInterval(pend.timer);pend.el.remove();pend=null;}
async function send(){
  const p=pend;drop();
  for(let n=0;BUSY&&n<120;n++)await new Promise(ok=>setTimeout(ok,500));      // dobiha jina zmena
  if(data&&pid===p.pid)data.faces=data.faces.filter(f=>!p.ids.includes(f.f));
  op({op:'person_add',person:p.pid,accept:p.ids},tf('Přidáno k {0}',p.name)).catch(()=>{if(pid===p.pid)load();});
}
addEventListener('pagehide',()=>{if(!pend)return;const p=pend;drop();fetch('/api/op',{method:'POST',keepalive:true,headers:{'Content-Type':'application/json'},body:JSON.stringify({op:'person_add',person:p.pid,accept:p.ids})});});
async function refuse(ids){
  const at=pid,tell=what=>api('/api/person_offers',{person:at,do:what,faces:ids});
  try{
    await tell('no');ids.forEach(i=>on.delete(i));
    toast('Odmítnuto, znovu se nenabídnou',{action:'Vrátit',run:()=>tell('back').then(()=>{if(pid===at)load();},fail)});
    if(pid===at)load();
  }catch(e){fail(e);}
}
})();
"""
