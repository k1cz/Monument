# -*- coding: utf-8 -*-
"""Karta Doplnit nahledy na strance Lide. Pouziva pomocne funkce hlavniho skriptu."""
JS = r"""'use strict';
Object.assign(EN,{
'Doplnit náhledy':'Fill in thumbnails','Nechat na noc':'Leave for the night','Pozastavit':'Pause',
'Poznávání lidí vidí jen fotky, jejichž náhled už je v počítači.':'Recognizing people only sees photos whose thumbnail is already on the computer.',
'Chybí {0} fotek s obličeji, které ještě nemají jméno, a {1} fotek se známými lidmi.':'Missing: {0} photos with faces that have no name yet and {1} photos with known people.',
'Studio je stáhne po jedné a s pauzami, trvá to asi {0}. Jde to kdykoli pozastavit.':'Studio downloads them one at a time with breaks, it takes about {0}. You can pause it at any time.',
'Doplňuji náhledy: {0} z {1}':'Filling in thumbnails: {0} of {1}','zbývá asi {0}':'about {0} left',
'Doplňování náhledů počká na noc.':'Filling in thumbnails waits for the night.','Doplňování náhledů čeká, až bude mít Monument klid.':'Filling in thumbnails waits until the Monument is idle.',
'Hotové náhledy zůstanou. Studio musí běžet, tuhle stránku zavřít můžeš.':'Finished thumbnails stay. Studio must be running; you can close this page.',
'Na disku počítače dochází místo':'The computer is running out of disk space','Náhled se nepodařilo uložit na disk':'The thumbnail could not be saved to the disk'
});
(()=>{
let T=null,timer=0,box=null;
const lasts=s=>s<5400?tf('{0} min',num(Math.max(1,Math.round(s/60)))):tf('{0} h',num(Math.round(s/3600)));
const here=()=>ROUTE.v==='people'&&box?.isConnected;
async function load(body){
  clearTimeout(timer);
  try{T=await api('/api/thumbs',body);}catch(e){if(body)fail(e);return;}
  if(!here())return;
  draw();if(T.on)timer=setTimeout(load,3000);
}
function draw(){
  const n=T.free+T.known;box.hidden=!T.on&&!n;box.textContent='';if(box.hidden)return;
  const p=(x,cls)=>{const e=document.createElement('p');e.style.margin='0 0 6px';e.className=cls||'';e.textContent=x;box.append(e);},row=document.createElement('div');row.className='row';
  if(T.on){
    p(T.run&&T.total?tf('Doplňuji náhledy: {0} z {1}',num(T.done),num(T.total))+(T.eta?' · '+tf('zbývá asi {0}',lasts(T.eta)):''):t(T.night?'Doplňování náhledů počká na noc.':'Doplňování náhledů čeká, až bude mít Monument klid.'));
    p(t('Hotové náhledy zůstanou. Studio musí běžet, tuhle stránku zavřít můžeš.'),'muted');
    row.append(button(t('Pozastavit'),()=>load({on:false})));
  }else{
    if(T.error)p(t(T.error)+'.');
    p(t('Poznávání lidí vidí jen fotky, jejichž náhled už je v počítači.')+' '+tf('Chybí {0} fotek s obličeji, které ještě nemají jméno, a {1} fotek se známými lidmi.',num(T.free),num(T.known)));
    p(tf('Studio je stáhne po jedné a s pauzami, trvá to asi {0}. Jde to kdykoli pozastavit.',lasts(n*.8)),'muted');
    row.append(button(t('Doplnit náhledy'),()=>load({on:true}),'acc'));
    if(T.nights)row.append(button(t('Nechat na noc'),()=>load({on:true,night:true})));
  }
  box.append(row);
}
/* Vola stranka Lide po kazdem vykresleni. */
window.thumbsCard=()=>{
  box=document.createElement('div');box.className='card';box.id='thumbs';box.hidden=true;$('#page').prepend(box);
  if(T)draw();load();
};
})();
"""
