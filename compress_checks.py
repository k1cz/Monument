# -*- coding: utf-8 -*-
"""Karta Kontroly pri kompresi v Nastaveni: ktere pomale kontroly vymeny videa se maji delat. Vsechny jsou zapnute, dokud je clovek nevypne."""
NAMES = "readback", "play", "score"


def view(config):
    kept = config.get("checks") or {}
    return {k: kept.get(k) is not False for k in NAMES}


def save(config, p):
    if any(type(p.get(k)) is not bool for k in NAMES):
        raise ValueError("Neznámá akce")
    config["checks"] = {k: p[k] for k in NAMES}


JS = r"""'use strict';
Object.assign(EN,{
'Kontroly při kompresi':'Checks when compressing',
'Vypnutím se výměna zrychlí. Vždy zůstane kontrola, že je nové video v Monumentu, má správnou velikost a sedí jeho začátek, konec a několik míst uprostřed.':'Turning them off makes replacing faster. One check always stays: that the new video is in the Monument, has the right size, and its start, end and several places in the middle match.',
'Po nahrání přečíst celé video zpátky a porovnat':'After uploading, read the whole video back and compare it',
'Bez ní se nepozná poškození na místě, které rychlá kontrola nečte. Originál přitom jde do koše.':'Without it, damage in a place the quick check does not read goes unnoticed, and the original goes to the trash.',
'Po převodu přehrát celé video':'After converting, play the whole video',
'Bez ní se nemusí poznat, že se převod uprostřed poškodil.':'Without it, damage in the middle from converting may go unnoticed.',
'Změřit podobnost obrazu s originálem':'Measure how similar the picture is to the original',
'Bez ní tě Studio neupozorní na videa, u kterých může být rozdíl vidět.':'Without it, Studio does not point out videos where the difference may be visible.',
'U nových videí ukládaných rovnou zmenšených se převod kontroluje vždycky celý, výměnu tam nikdo nepotvrzuje.':'For new videos stored compressed the conversion is always checked in full, because nobody confirms those.'});
(()=>{
const ROWS=[['readback','Po nahrání přečíst celé video zpátky a porovnat','Bez ní se nepozná poškození na místě, které rychlá kontrola nečte. Originál přitom jde do koše.'],
  ['play','Po převodu přehrát celé video','Bez ní se nemusí poznat, že se převod uprostřed poškodil.'],
  ['score','Změřit podobnost obrazu s originálem','Bez ní tě Studio neupozorní na videa, u kterých může být rozdíl vidět.']];
const plain=settingsPage;
settingsPage=()=>{plain();const c=document.createElement('div');c.className='card';c.id='ckCard';c.hidden=true;$('#page').append(c);card();};
async function card(){
  let D;try{D=await api('/api/compress_checks');}catch(e){return;}
  const c=$('#ckCard');if(!c||ROUTE.v!=='settings')return;
  const draw=()=>{
    c.innerHTML=`<h2>${t('Kontroly při kompresi')}</h2><p class="muted" style="margin:0 0 12px">${t('Vypnutím se výměna zrychlí. Vždy zůstane kontrola, že je nové video v Monumentu, má správnou velikost a sedí jeho začátek, konec a několik míst uprostřed.')}</p>`
      +ROWS.map(([k,name,risk])=>`<div style="margin-bottom:12px"><label class="check" style="white-space:normal"><input type="checkbox" data-ck="${k}" ${D[k]?'checked':''}> ${t(name)}</label><div class="muted" style="margin:2px 0 0 24px">${t(risk)}</div></div>`).join('')
      +`<p class="muted" style="margin:0">${t('U nových videí ukládaných rovnou zmenšených se převod kontroluje vždycky celý, výměnu tam nikdo nepotvrzuje.')}</p>`;
    c.hidden=false;const boxes=[...c.querySelectorAll('[data-ck]')];
    for(const b of boxes)b.onchange=async()=>{
      const want=Object.fromEntries(boxes.map(x=>[x.dataset.ck,x.checked]));boxes.forEach(x=>x.disabled=true);
      try{D=await api('/api/compress_checks',want);}catch(e){fail(e);}
      if($('#ckCard')===c)draw();
    };
  };
  draw();
}
if(ROUTE.v==='settings')render();
})();
"""
