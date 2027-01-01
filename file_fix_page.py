# -*- coding: utf-8 -*-
"""Stranka Opravy do souboru. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, img, toast...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Datum opravené v Oprava data a otočení fotky zná jen Monument. Tady se zapíšou přímo do souboru, takže budou platit i jinde.':'The dates fixed in Fix dates and the rotation are known only to the Monument. Here they are written into the file itself, so they hold elsewhere too.',
'Opravený soubor se nahraje jako nová fotka. Původní jde do koše, až když obě porovnáš a potvrdíš to.':'The fixed file is uploaded as a new photo. The original goes to the trash only after you compare both and confirm.',
'Monument maže fotky se stejným obrazem, jaký už má. Neotočené fotce proto Studio ubere poslední řádek bodů, jinak se obraz nemění.':'The Monument deletes photos with the same picture as one it already has. Studio therefore removes the last row of pixels from a photo that is not rotated, otherwise the picture stays the same.',
'Zápis má přestávku a v {0} bude sám pokračovat.':'Writing is paused and will go on by itself at {0}.','Důvod: {0}':'Reason: {0}','Pokračovat':'Continue','Čekám, až na mě přijde řada. Monument dělá jen jednu věc naráz.':'Waiting for my turn. The Monument does one thing at a time.',
'Po startu Studia nebo po výpadku čekám, až bude Monument 10 minut bez potíží odpovídat. Pak začnu sám.':'After Studio starts or after an outage I wait until the Monument has answered without trouble for 10 minutes. Then I start by myself.',
'Monument novou verzi hned po nahrání smazal. Původní fotka zůstala.':'The Monument deleted the new version right after the upload. The original stayed.',
'Čekají na zápis do souboru':'Waiting to be written into the file','Žádná vlastní fotka JPEG nemá opravu, která by v souboru chyběla.':'None of your own JPEG photos has a fix that is missing from its file.',
'Zapsat do souborů ({0})':'Write into files ({0})','datum':'date','otočení':'rotation','úprava v Monumentu':'edit on the Monument','Zobrazeno {0} z {1}.':'Showing {0} of {1}.',
'Porovnej a potvrď':'Compare and confirm','Fotka v Monumentu a nový soubor mají vypadat stejně, pak je oprava zapsaná správně. U otočených je vidět i původní soubor, tak fotka vypadala jinde. Klikni na fotku pro větší náhled.':'The photo on the Monument and the new file should look the same, then the fix is written correctly. For rotated photos the original file is shown too, that is how the photo looked elsewhere. Click a photo for a larger preview.',
'Původní soubor':'Original file','V Monumentu teď':'On the Monument now','Nový soubor':'New file','Otočení je špatně':'The rotation is wrong','Vrátit otočení?':'Undo the rotation?','Nová verze půjde do koše a původní fotka se v Monumentu vrátí do původního natočení.':'The new version goes to the trash and the original photo on the Monument returns to its original rotation.','Vrátit otočení':'Undo the rotation','Původní natočení se vrátí, až na fotku přijde řada':'The original rotation returns when it is the photo\'s turn','Tuhle fotku otoč zpátky v jejím detailu':'Rotate this photo back in its detail view',
'V souboru je teď: {0}.':'The file now has: {0}.','datum {0}':'date {0}','poloha':'location','otočení o {0}°':'rotation by {0}°',
'Na nové fotce chybí: {0}.':'Missing on the new photo: {0}.','Lidi Monument obvykle doplní sám během pár minut.':'The Monument usually adds the people by itself within a few minutes.',
'Bez označených lidí: {0}. Monument je obvykle doplní sám během pár minut, i když je původní fotka v koši. Koho nenajde, toho si u nové fotky zapamatuje Studio.':'Without marked people: {0}. The Monument usually adds them by itself within a few minutes, even when the original is in the trash. Studio itself remembers anyone it does not find.',
'Fotky, na kterých chybí něco jiného než lidé, potvrď jednotlivě: {0}.':'Confirm photos that lack something other than people one by one: {0}.',
'Původní do koše':'Original to trash','Přesto původní do koše':'Original to trash anyway','Nechat původní':'Keep the original','Všechny původní do koše ({0})':'All originals to trash ({0})',
'Původní do koše: {0}?':'Originals to trash: {0}?','V knihovně zůstanou nové verze s opravou v souboru. Původní půjde z koše obnovit, dokud ho nevysypeš.':'The new versions with the fix in the file stay in the library. The originals can be restored from the trash until it is emptied.',
'Tohle se na novou fotku nepřeneslo: {0}.':'This did not carry over to the new photo: {0}.','Nová verze je v koši':'The new version is in the trash',
'Hotovo: {0}':'Done: {0}','Původní fotky jsou v koši.':'The originals are in the trash.',
'Stahuji originál':'Downloading the original','Nahrávám opravenou fotku':'Uploading the fixed photo','Čekám, až Monument fotku zařadí':'Waiting for the Monument to add the photo','Porovnávám nahranou fotku':'Comparing the uploaded photo','Přenáším alba a oblíbené':'Transferring albums and favorites',
'Ve výběru není žádná fotka s opravou k zapsání':'No photo in the selection has a fix to write','Fotka už je v jiném stavu, obnov stránku':'The photo is in a different state now, reload the page','Opravit jde jen vlastní fotky':'Only your own photos can be fixed',
'Fotka se mezitím změnila, nová verze už neodpovídá. Dej ji do koše a zapiš opravu znovu.':'The photo has changed meanwhile and the new version no longer matches. Move it to the trash and write the fix again.',
'Nová verze v knihovně není v pořádku, původní fotka zůstala':'The new version in the library is not right, the original stayed','Na téhle fotce už není co opravit':'There is nothing left to fix on this photo',
'Monument místo původní fotky vydává jiný soubor, než má v seznamu. Pro jistotu jsem do něj nic nezapsal.':'The Monument returns a different file than the original it lists. To be safe I wrote nothing into it.','Soubor není JPEG, i když se tak jmenuje':'The file is not a JPEG, although it is named so','Soubor má poškozenou hlavičku JPEG, opravu do něj zapsat nejde':'The JPEG header of the file is damaged, the fix cannot be written into it',
'Soubor má poškozené údaje EXIF, opravu do nich zapsat nejde':'The EXIF data of the file is damaged, the fix cannot be written into it','Údaje EXIF v souboru jsou plné, oprava se do nich nevejde':'The EXIF data of the file is full, the fix does not fit in',
'Z fotky nejde ubrat řádek bodů bez přepočítání obrazu, Monument by ji smazal jako stejnou':'A row of pixels cannot be removed from the photo without re-encoding, and the Monument would delete it as the same picture',
'Do tohohle souboru opravu zapsat nejde':'The fix cannot be written into this file','Monument novou verzi nepřijal jako samostatný soubor':'The Monument did not accept the new version as a separate file',
'Nepoznal jsem, jak je fotka v Monumentu otočená':'I could not tell how the photo is rotated on the Monument','Upravené v mobilu':'Edited on the phone',
'Původní fotka':'Original photo','Otočená fotka':'Rotated photo','Otočená fotka je v koši, původní zůstala, jak byla':'The rotated photo is in the trash, the original stayed as it was',
'U nově otočených je vlevo původní fotka a vpravo otočená, ta má ležet správně.':'For newly rotated photos the original is on the left and the rotated one on the right, which should lie the right way.',
'Otočená fotka se nahraje jako nová. Až bude hotová, porovnej je a původní pošli do koše.':'The rotated photo is uploaded as a new one. When it is ready, compare both and move the original to the trash.','údaje o snímku (clona, čas, ISO)':'shot details (aperture, time, ISO)',
'Fotka se právě otáčí nebo čeká na potvrzení v Opravách do souborů':'The photo is being rotated or is waiting for you to confirm it in Fixes into files','Otočit jde jen vlastní fotka JPEG z knihovny':'Only your own JPEG photo from the library can be rotated',
'Fotky jsou vidět tak, jak je teď ukazuje Monument. Špatně otočené vyber a vrať je do původního natočení, ze seznamu tím zmizí. Kde na otočení nezáleží, dej Nechat, jak jsou.':'The photos are shown the way the Monument shows them now. Select the wrongly rotated ones and return them to their original rotation, which also takes them off the list. Where the rotation does not matter, use Leave as they are.',
'otočeno o {0}°':'rotated by {0}°','Vrátit otočení ({0})':'Undo the rotation ({0})','Vrátit otočení: {0}?':'Undo the rotation: {0}?',
'Dalších vybraných se to netýká: {0}. Neotočilo je Studio, nebo už mají v Monumentu změněné i datum.':'This does not apply to the other selected photos: {0}. Studio did not rotate them, or their date was changed on the Monument too.',
'Fotky se v Monumentu vrátí do původního natočení a do souboru se nic nezapíše.':'The photos return to their original rotation on the Monument and nothing is written into the files.',
'Původní natočení se vrátí, až na fotky přijde řada':'The original rotation comes back when it is the photos\' turn',
'Ořez, filtr nebo jemné narovnání do souboru zapsat nejde. Můžu uložit celou fotku bez téhle úpravy, jen se správným datem a otočením. Nic se nesmaže, dokud obě verze neporovnáš.':'A crop, a filter or a slight straightening cannot be written into the file. I can save the whole photo without that edit, only with the right date and rotation. Nothing is deleted until you compare both versions.',
'Uložit bez úpravy':'Save without the edit','Uložit všechny bez úpravy ({0})':'Save all without the edit ({0})','Nechat všechny, jak jsou':'Leave all as they are','Nechat, jak jsou ({0})':'Leave as they are ({0})','Ponechané, jak jsou: {0}':'Left as they are: {0}','Nabídnout znovu':'Offer again','Zjišťuji otočení':'Checking the rotation',
'Datum i otočení už v souboru jsou, chybí v něm jen úprava z mobilu. Není co zapsat.':'The file already has the date and the rotation, only the phone edit is missing. There is nothing to write.',
'Bez úpravy z mobilu, je to celá fotka.':'Without the phone edit, this is the whole photo.','Bez úpravy z mobilu: {0}. Úprava zůstane jen na původních fotkách a po vysypání koše zmizí.':'Without the phone edit: {0}. The edit stays only on the originals and is gone once the trash is emptied.',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.ff{max-width:1100px}
.ffgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(132px,1fr));gap:10px;margin:12px 0}
.ffgrid button{padding:0;white-space:normal;overflow:hidden;text-align:left;display:block;border-width:2px}
.ffgrid button.on{border-color:var(--acc)}
.ffgrid img{width:100%;aspect-ratio:1;object-fit:cover;display:block;background:var(--panel2)}
.ffgrid span{display:block;padding:5px 8px 7px;font-size:12px;line-height:1.35;overflow-wrap:anywhere}
.ffpair{display:flex;flex-wrap:wrap;gap:6px}.ffpair figure{margin:0}.ffpair figcaption{font-size:12px;color:var(--dim);margin-bottom:4px}
.ffpair .was{width:150px;height:110px;overflow:hidden;background:#08090c;border-radius:6px;display:grid;place-items:center}.ffpair .was img{background:none}.ffpair .was{--w:150px}.ffpair .was .side{width:110px;height:var(--w)}
.ffpair img{width:150px;height:110px;object-fit:contain;background:#08090c;border-radius:6px;display:block}
@media(min-width:701px){.cjob .ffpair{flex:none}}
@media(max-width:700px){.ffpair img,.ffpair .was{width:32vw;--w:32vw}}
</style>`);
let FF=null,ffT=0,ffBusy=false;const ffPick=new Set();
const FFPHASE={start:'Zjišťuji stav',sync:'Zjišťuji stav',download:'Stahuji originál',upload:'Nahrávám opravenou fotku',wait:'Čekám, až Monument fotku zařadí',verify:'Porovnávám nahranou fotku',details:'Přenáším alba a oblíbené'};
const ffHere=()=>ROUTE.v==='filefix';
const ffWhen=s=>s==null?t('bez data'):new Date(s*1000).toLocaleString(LOC,{timeZone:'UTC',dateStyle:'medium',timeStyle:'short'});
const ffLost=j=>j.lost.map(k=>t(CLOST[k])).join(', ');
async function ffDo(body){try{FF=await api('/api/filefix',body);ffDraw();ffPoll();return true;}catch(e){fail(e);return false;}}
/* Fotky, ktere se otaceji do noveho souboru, ukazuje prohlizec otocene uz ted. */
window.ffSpin=id=>FF?.spins?.[id]||0;
window.ffTurn=async(id,deg)=>{FF=await api('/api/filefix',{do:'spin',turns:[[id,deg]],hand:true});ffPoll();};
async function fileFixPage(){
  $('#page').innerHTML='<div class="ff" id="ffTop"></div>';
  if(!CAT){firstRun();return;}
  try{FF=await api('/api/filefix');}catch(e){return fail(e);}
  ffDraw();ffPoll();
}
function ffPoll(){
  clearTimeout(ffT);if(!FF)return;
  const n=FF.n;setCount('filefix',n.review+n.error+n.edited);
  const busy=FF.now||n.queued||n.waiting;if(!(busy||FF.looking))return;
  ffT=setTimeout(async()=>{
    const was=JSON.stringify(FF);
    try{FF=await api('/api/filefix');}catch(e){return ffHere()&&fail(e);}
    if(was!==JSON.stringify(FF))ffDraw();
    ffPoll();
  },busy&&ffHere()?1500:10000);
}
/* Popis upravy z mobilu nemusi otoceni prozradit, pozna se proto porovnanim upraveneho nahledu s originalem. */
async function ffSeen(id){
  const load=async s=>{const r=await fetch(img(id,s));if(!r.ok)throw Error(t('Zařízení neodpovídá'));return createImageBitmap(await r.blob());};
  const gray=(b,k)=>{const N=48,c=document.createElement('canvas');c.width=c.height=N;const g=c.getContext('2d');g.translate(N/2,N/2);g.rotate(k*Math.PI/2);g.drawImage(b,-N/2,-N/2,N,N);const d=g.getImageData(0,0,N,N).data,o=[];for(let i=0;i<d.length;i+=4)o.push(d[i]*.3+d[i+1]*.6+d[i+2]*.1);const m=o.reduce((x,y)=>x+y)/o.length;return o.map(v=>v-m);};
  const dot=(a,b)=>a.reduce((s,v,i)=>s+v*b[i],0),view=gray(await load('fs'),0),orig=await load('orig');
  const like=[0,1,2,3].map(k=>{const o=gray(orig,k);return dot(view,o)/(Math.sqrt(dot(view,view)*dot(o,o))||1);}),top=Math.max(...like);
  return top>.85&&like.filter(v=>v>top-.15).length===1?90*like.indexOf(top):null;
}
async function ffPlain(jobs){
  if(ffBusy)return;ffBusy=true;ffDraw();
  try{const turns=[];for(const j of jobs)turns.push([j.id,j.turn==null?await ffSeen(j.id):null]);await ffDo({do:'plain',turns});}catch(e){fail(e);}
  ffBusy=false;ffDraw();
}
function ffConfirm(jobs,done){
  const bare=jobs.filter(j=>j.lost.length).length;
  const lost=!bare?'':(jobs.length===1&&jobs[0].lost.some(k=>k!=='people')?tf('Tohle se na novou fotku nepřeneslo: {0}.',ffLost(jobs[0])):tf('Bez označených lidí: {0}. Monument je obvykle doplní sám během pár minut, i když je původní fotka v koši. Koho nenajde, toho si u nové fotky zapamatuje Studio.',num(bare)))+' ';
  const cut=jobs.filter(j=>j.plain).length,gone=cut?tf('Bez úpravy z mobilu: {0}. Úprava zůstane jen na původních fotkách a po vysypání koše zmizí.',num(cut))+' ':'';
  ask(tf('Původní do koše: {0}?',num(jobs.length)),lost+gone+t('V knihovně zůstanou nové verze s opravou v souboru. Původní půjde z koše obnovit, dokud ho nevysypeš.'),t('Původní do koše'),
    ()=>done?done(!!lost):ffDo({do:'confirm',ids:jobs.map(j=>j.id),accepted:!!lost}),!!lost);
}
function ffDraw(){
  const box=$('#ffTop');if(!ffHere()||!box)return;
  const n=FF.n,w=FF.now,safe=FF.review.filter(j=>j.lost.every(k=>k==='people')),bare=safe.filter(j=>j.lost.length).length,part=FF.todo.slice(0,200),y=$('#page').scrollTop;let h='';
  h+=`<div class="card"><p style="margin-top:0">${t('Datum opravené v Oprava data a otočení fotky zná jen Monument. Tady se zapíšou přímo do souboru, takže budou platit i jinde.')}</p><p>${t('Opravený soubor se nahraje jako nová fotka. Původní jde do koše, až když obě porovnáš a potvrdíš to.')}</p><p style="margin-bottom:0" class="muted">${t('Monument maže fotky se stejným obrazem, jaký už má. Neotočené fotce proto Studio ubere poslední řádek bodů, jinak se obraz nemění.')}</p></div>`;
  const todoNow=n.queued||n.waiting,night=!w&&todoNow&&window.nightBox?.('fix',FF.night),halt=!w&&todoNow&&!night&&(FF.resting||FF.settling),onward=`<button class="acc" data-ff="resume">${t('Pokračovat')}</button>`;
  if(halt&&FF.resting)h+=`<div class="card"><b>${tf('Zápis má přestávku a v {0} bude sám pokračovat.',new Date(FF.until*1000).toLocaleTimeString(LOC,{hour:'numeric',minute:'2-digit'}))}</b>${FF.why?`<p style="color:#ffe2a0">${esc(tf('Důvod: {0}',t(FF.why)))}</p>`:''}<div class="row" style="margin-top:10px">${onward}</div></div>`;
  else if(halt)h+=`<div class="card">${t('Po startu Studia nebo po výpadku čekám, až bude Monument 10 minut bez potíží odpovídat. Pak začnu sám.')}${FF.outage?'':`<div class="row" style="margin-top:10px">${onward}</div>`}</div>`;
  if(night)h+='<div id="ffNight"></div>';
  if(w||n.queued||n.waiting)h+=`<div class="card"><h2>${t(w?FFPHASE[w.phase]:'Ve frontě')}</h2>${w||halt||night||!n.queued?'':`<p class="muted" style="margin-top:0">${t('Čekám, až na mě přijde řada. Monument dělá jen jednu věc naráz.')}</p>`}${w?`<b style="overflow-wrap:anywhere">${esc(w.name)}</b><div class="bar"><i style="width:${100*w.part}%"></i></div>`:''}<div class="row"><span class="muted" style="flex:1">${[n.queued&&tf('Ve frontě: {0}',num(n.queued)),n.waiting&&tf('Monument zpracovává: {0}',num(n.waiting))].filter(Boolean).join(' · ')}</span>${n.queued?`<button data-ff="cancel">${t('Zrušit čekající')}</button>`:''}</div></div>`;
  if(n.review)h+=`<div class="card"><h2>${t('Porovnej a potvrď')} (${num(n.review)})</h2><p class="muted" style="margin-top:0">${t('Fotka v Monumentu a nový soubor mají vypadat stejně, pak je oprava zapsaná správně. U otočených je vidět i původní soubor, tak fotka vypadala jinde. Klikni na fotku pro větší náhled.')}${FF.review.some(j=>j.spin)?' '+t('U nově otočených je vlevo původní fotka a vpravo otočená, ta má ležet správně.'):''}</p>${safe.length>1?`<div class="row" style="margin-bottom:12px"><button class="acc" id="ffAll">${tf('Všechny původní do koše ({0})',num(safe.length))}</button></div>${bare?`<p style="color:#ffe2a0">${tf('Bez označených lidí: {0}. Monument je obvykle doplní sám během pár minut, i když je původní fotka v koši. Koho nenajde, toho si u nové fotky zapamatuje Studio.',num(bare))}</p>`:''}${safe.length<FF.review.length?`<p class="muted">${tf('Fotky, na kterých chybí něco jiného než lidé, potvrď jednotlivě: {0}.',num(FF.review.length-safe.length))}</p>`:''}`:''}${FF.review.map((j,i)=>{
    const has=[j.when!=null&&tf('datum {0}',ffWhen(j.when)),j.place&&t('poloha'),j.turn&&tf('otočení o {0}°',j.turn)].filter(Boolean).join(', ');
    return `<div class="row cjob"><div class="ffpair">${j.turn&&!j.plain&&!j.spin?`<figure><figcaption>${t('Původní soubor')}</figcaption><div class="was"><img alt="" loading="lazy" src="${img(j.id)}" class="${j.turn%180?'side':''}" style="transform:rotate(${-j.turn}deg)"></div></figure>`:''}${[[j.id,j.spin?'Původní fotka':'V Monumentu teď'],[j.new_id,j.spin?'Otočená fotka':'Nový soubor']].map(([c,x])=>`<figure><figcaption>${t(x)}</figcaption><a href="${img(c,'fs')}" target="_blank" rel="noopener"><img alt="" loading="lazy" src="${img(c)}"></a></figure>`).join('')}</div><div><b>${esc(j.name)}</b><div class="muted">${esc(tf('V souboru je teď: {0}.',has))}${j.plain?`<br><span style="color:#ffe2a0">${t('Bez úpravy z mobilu, je to celá fotka.')}</span>`:''}${j.lost.length?`<br><span style="color:#ffe2a0">${esc(tf('Na nové fotce chybí: {0}.',ffLost(j)))}${j.lost.includes('people')?' '+t('Lidi Monument obvykle doplní sám během pár minut.'):''}</span>`:''}</div></div><span class="row"><button data-yes="${i}">${t(j.lost.length?'Přesto původní do koše':'Původní do koše')}</button>${j.spin?`<button class="ghost" data-refuse="${j.id}">${t('Otočení je špatně')}</button>`:`<button class="ghost" data-no="${j.id}">${t('Nechat původní')}</button>`}${j.back?`<button class="ghost" data-back="${j.id}">${t('Otočení je špatně')}</button>`:''}</span></div>`;}).join('')}</div>`;
  const cut=FF.edited.filter(j=>!j.nothing);
  if(n.edited)h+=`<div class="card"><h2>${t('Upravené v mobilu')} (${num(n.edited)})</h2><p class="muted" style="margin-top:0">${t('Ořez, filtr nebo jemné narovnání do souboru zapsat nejde. Můžu uložit celou fotku bez téhle úpravy, jen se správným datem a otočením. Nic se nesmaže, dokud obě verze neporovnáš.')}</p>${FF.edited.map(j=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(j.id)}"><div><b>${esc(j.name)}</b>${j.nothing?`<div class="muted">${t('Datum i otočení už v souboru jsou, chybí v něm jen úprava z mobilu. Není co zapsat.')}</div>`:''}</div>${j.nothing||cut.length<2?'':`<button data-cut="${j.id}" ${ffBusy?'disabled':''}>${t('Uložit bez úpravy')}</button>`}</div>`).join('')}<div class="row" style="margin-top:12px">${cut.length?`<button class="acc" id="ffCut" ${ffBusy?'disabled':''}>${ffBusy?t('Zjišťuji otočení'):cut.length>1?tf('Uložit všechny bez úpravy ({0})',num(cut.length)):t('Uložit bez úpravy')}</button>`:''}<button data-ff="leave" ${ffBusy?'disabled':''}>${t('Nechat všechny, jak jsou')}</button></div></div>`;
  if(n.error)h+=`<div class="card"><h2>${t('Nepovedlo se')} (${num(n.error)})</h2>${FF.errors.map(j=>`<div class="row cjob"><img alt="" loading="lazy" src="${img(j.id)}"><div><b>${esc(j.name)}</b><div class="muted">${esc(t(j.error||''))}</div></div></div>`).join('')}<div class="row" style="margin-top:12px"><button data-ff="retry" class="acc">${t('Zkusit znovu')}</button><button data-ff="clear">${t('Vyprázdnit seznam')}</button></div></div>`;
  if(n.done)h+=`<div class="card"><h2>${tf('Hotovo: {0}',num(n.done))}</h2><p class="muted" style="margin-top:0">${t('Původní fotky jsou v koši.')}</p>${n.error?'':`<button data-ff="clear">${t('Vyprázdnit seznam')}</button>`}</div>`;
  h+=`<div class="card"><h2>${t('Čekají na zápis do souboru')} (${num(FF.todo.length)})</h2>${part.length?`${part.some(x=>x.back)?`<p class="muted">${t('Fotky jsou vidět tak, jak je teď ukazuje Monument. Špatně otočené vyber a vrať je do původního natočení, ze seznamu tím zmizí. Kde na otočení nezáleží, dej Nechat, jak jsou.')}</p>`:''}<div class="ffgrid"></div><div class="row"><button class="acc" id="ffGo"></button><button id="ffSel"></button><button class="ghost" id="ffLeave"></button><button class="ghost" id="ffBack"></button>${FF.todo.length>part.length?`<span class="muted">${tf('Zobrazeno {0} z {1}.',num(part.length),num(FF.todo.length))}</span>`:''}</div>`:`<p class="muted">${t('Žádná vlastní fotka JPEG nemá opravu, která by v souboru chyběla.')}</p>`}${n.left?`<div class="row" style="margin-top:12px"><span class="muted">${tf('Ponechané, jak jsou: {0}',num(n.left))}</span><button class="ghost" data-ff="offer">${t('Nabídnout znovu')}</button></div>`:''}</div>`;
  box.innerHTML=h;if(night)$('#ffNight').replaceWith(night);
  box.querySelectorAll('[data-ff]').forEach(b=>b.onclick=()=>{b.disabled=true;ffDo({do:b.dataset.ff});});
  box.querySelectorAll('[data-yes]').forEach(b=>b.onclick=()=>ffConfirm([FF.review[+b.dataset.yes]]));
  box.querySelectorAll('[data-no]').forEach(b=>b.onclick=async()=>{b.disabled=true;if(await ffDo({do:'undo',ids:[+b.dataset.no]}))toast('Nová verze je v koši');});
  box.querySelectorAll('[data-refuse]').forEach(b=>b.onclick=async()=>{b.disabled=true;if(await ffDo({do:'refuse',ids:[+b.dataset.refuse]}))toast('Otočená fotka je v koši, původní zůstala, jak byla');});
  box.querySelectorAll('[data-back]').forEach(b=>b.onclick=()=>ask('Vrátit otočení?',t('Nová verze půjde do koše a původní fotka se v Monumentu vrátí do původního natočení.'),'Vrátit otočení',async()=>{if(await ffDo({do:'turn_back',ids:[+b.dataset.back]}))toast('Původní natočení se vrátí, až na fotku přijde řada');}));
  if($('#ffCut'))$('#ffCut').onclick=()=>ffPlain(cut);
  box.querySelectorAll('[data-cut]').forEach(b=>b.onclick=()=>ffPlain(cut.filter(j=>j.id===+b.dataset.cut)));
  if($('#ffAll'))$('#ffAll').onclick=()=>ffConfirm(safe);
  if(part.length){
    const ids=new Set(part.map(x=>x.id));[...ffPick].forEach(i=>ids.has(i)||ffPick.delete(i));
    const turnedBack=()=>part.filter(x=>x.back&&ffPick.has(x.id)).map(x=>x.id);
    const count=()=>{$('#ffGo').textContent=tf('Zapsat do souborů ({0})',num(ffPick.size));$('#ffLeave').textContent=tf('Nechat, jak jsou ({0})',num(ffPick.size));$('#ffGo').disabled=$('#ffLeave').disabled=!ffPick.size;const k=turnedBack().length;$('#ffBack').textContent=tf('Vrátit otočení ({0})',num(k));$('#ffBack').disabled=!k;$('#ffBack').hidden=!part.some(x=>x.back);$('#ffSel').textContent=t(ffPick.size===part.length?'Zrušit výběr':'Vybrat všechny');};
    part.forEach(x=>{
      const b=button('',()=>{ffPick.has(x.id)?ffPick.delete(x.id):ffPick.add(x.id);paint();count();}),paint=()=>{b.classList.toggle('on',ffPick.has(x.id));b.setAttribute('aria-pressed',ffPick.has(x.id));};
      b.title=x.n||'';b.innerHTML=`<img alt="" loading="lazy" src="${img(x.id)}"><span>${ffWhen(x.s)}<small style="display:block;color:var(--dim)">${[x.date&&t('datum'),x.edited&&(x.turn?tf('otočeno o {0}°',x.turn):t('úprava v Monumentu'))].filter(Boolean).join(', ')}</small></span>`;
      paint();box.querySelector('.ffgrid').append(b);});
    count();
    $('#ffSel').onclick=()=>{const all=ffPick.size===part.length;ffPick.clear();if(!all)part.forEach(x=>ffPick.add(x.id));ffDraw();};
    $('#ffLeave').onclick=async()=>{const ids=[...ffPick];$('#ffLeave').disabled=true;if(await ffDo({do:'leave',ids})){ffPick.clear();ffDraw();}};
    $('#ffBack').onclick=()=>{const ids=turnedBack(),other=ffPick.size-ids.length;ask(tf('Vrátit otočení: {0}?',num(ids.length)),(other?tf('Dalších vybraných se to netýká: {0}. Neotočilo je Studio, nebo už mají v Monumentu změněné i datum.',num(other))+' ':'')+t('Fotky se v Monumentu vrátí do původního natočení a do souboru se nic nezapíše.'),'Vrátit otočení',async()=>{if(await ffDo({do:'straight_back',ids})){ids.forEach(i=>ffPick.delete(i));ffDraw();toast('Původní natočení se vrátí, až na fotky přijde řada',{link:['Otočené fotky','#turns']});}});};
    $('#ffGo').onclick=async()=>{const ids=[...ffPick];$('#ffGo').disabled=true;if(await ffDo({do:'add',ids})){ffPick.clear();ffDraw();}};
  }
  $('#page').scrollTop=y;
}
api('/api/filefix').then(r=>{if(!FF){FF=r;ffPoll();}},()=>{});
if(ffHere())render();
"""
