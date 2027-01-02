# -*- coding: utf-8 -*-
"""Nabidka "Nejspis je to..." v okne Kdo je to?. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, num...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Nejspíš:':'Most likely:','Možná:':'Maybe:','Porovnávám se známými lidmi…':'Comparing with known people…','Učím se známé obličeje ({0} z {1})…':'Learning the known faces ({0} of {1})…',
'Nikomu pojmenovanému se to moc nepodobá, nejspíš je to někdo nový.':'This does not look much like anyone named, it is probably somebody new.','Odebrat odlišné ({0})':'Remove the different ones ({0})',
'Označené obličeje vypadají jako někdo jiný než {0}.':'The marked faces look like somebody else than {0}.',
'Studio umí navrhnout, kdo to je, podle už potvrzených obličejů. Počítá se jen v tomhle počítači.':'Studio can suggest who this is from faces already confirmed. It is computed on this computer only.',
'Zapnout návrhy (stáhne {0} MB)':'Turn on suggestions (downloads {0} MB)','Stahuji model: {0} %':'Downloading the model: {0} %',
'Stažený model je poškozený, zkus to znovu.':'The downloaded model is damaged, try again.','Model se nepodařilo stáhnout. Zkontroluj připojení k internetu.':'The model could not be downloaded. Check the internet connection.'
});
document.head.insertAdjacentHTML('beforeend',`<style>
#nWho{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:10px;color:var(--dim)}#nWho p{margin:0;flex:1 1 100%}
.faces button.other{box-shadow:0 0 0 2px var(--bad)}.faces button .oth{position:absolute;left:4px;top:3px;max-width:90%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:11px;background:var(--bad);color:#fff;border-radius:5px;padding:0 5px}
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
"""
