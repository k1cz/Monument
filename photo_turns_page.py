# -*- coding: utf-8 -*-
"""Stranka Otocene fotky. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, button, toast...)."""
JS = r"""'use strict';
Object.assign(EN,{
'Nejisté':'Not sure','Narovnané':'Straightened',
'Studio najde fotky, které leží na boku nebo jsou vzhůru nohama, a navrhne, jak je otočit. Nic se neotočí, dokud to nepotvrdíš.':'Studio finds photos that lie on their side or are upside down and suggests how to turn them. Nothing is turned until you confirm it.',
'Hledat otočené fotky':'Find rotated photos','Poprvé se stáhne model (80 MB). Všechno běží na tomhle počítači, fotky ho neopustí.':'The first time a model is downloaded (80 MB). Everything runs on this computer, the photos never leave it.',
'Hledání potřebuje místní AI. Nainstaluješ ji v Nastavení, Hledání podle obsahu.':'This needs the local AI. Install it in Settings, Content search.','Otevřít Nastavení':'Open Settings',
'Nejdřív musí proběhnout Hledání podle obsahu (stačí část Co je na fotce). Spustíš ho v Nastavení.':'Content search has to run first (the What is in the picture part is enough). Start it in Settings.',
'Stahuji model':'Downloading the model','Procházím popisy fotek':'Going through the photo descriptions','Ověřuji podezřelé fotky: {0} z {1}':'Checking suspicious photos: {0} of {1}',
'Monument neodpovídá, hledání chvíli počká.':'The Monument is not responding, the search will wait a while.','Zastavit':'Stop','Hledat dál':'Continue searching',
'Posouzeno {0} z {1} fotek.':'{0} of {1} photos checked.','Zbytek přibude, až je projde Hledání podle obsahu.':'The rest will be added once Content search goes through them.',
'Žádné jasné případy tu nejsou.':'There are no clear cases here.','Žádné nejisté případy tu nejsou.':'There are no uncertain cases here.','Zatím není nic narovnané.':'Nothing has been straightened yet.',
'Otočit {0} a {1} nechat':'Turn {0} and leave {1}','Otočit {0}':'Turn {0}','Nechat všech {0}, jak jsou':'Leave all {0} as they are',
'Vybrat všechny':'Select all','Nevybrat nic':'Select none','doprava':'to the right','doleva':'to the left','o půl otáčky':'by half a turn','zůstane, jak je':'stays as it is','Stahuji doplněk pro fotky HEIC':'Downloading the add-on for HEIC photos','Ve formátu HEIC: {0}.':'In the HEIC format: {0}.',
'Studio je umí otočit s malým doplňkem (2 MB z pypi.org). Všechno běží na tomhle počítači, fotky ho neopustí.':'Studio can turn them with a small add-on (2 MB from pypi.org). Everything runs on this computer, the photos never leave it.',
'Stáhnout a otočit':'Download and turn','Vynecháno: {0} RAW (DNG).':'Left out: {0}, RAW (DNG).','Jejich surová data Studio neumí převést na obrázek, který Monument k otočení potřebuje.':'Studio cannot convert their raw data into the picture the Monument needs for turning.',
'Pro otáčení fotek HEIC je potřeba stáhnout doplněk':'An add-on is needed to turn HEIC photos','Doplněk se nepodařilo stáhnout. Zkontroluj připojení k internetu.':'The add-on could not be downloaded. Check the internet connection.',
'Monument nevydal náhled fotky':'The Monument did not return the thumbnail','Soubor je natočený jinak, než jak fotku ukazuje Monument. Radši ji nechávám být.':'The file lies differently from how the Monument shows the photo, so it is left as it is.',
'teď':'now','po otočení':'after turning','Vzhůru nohama':'Upside down','Žádné fotky vzhůru nohama tu nejsou.':'There are no upside-down photos here.',
'zbývá asi {0}':'about {0} left','Nejpodezřelejší jsou první, potvrzovat můžeš už teď.':'The most suspicious ones come first, you can already confirm.','Hledání počká, až se dootáčejí potvrzené fotky.':'The search waits until the confirmed photos are turned.',
'Vlevo je fotka, jak leží teď, vpravo jak bude vypadat po otočení. Když je vpravo špatně, dotoč ji šipkou. Co má zůstat, jak je, odklikni.':'On the left is the photo as it lies now, on the right after turning. If the right one is wrong, turn it with the arrow. Click off what should stay as it is.',
'Vlevo je fotka, jak leží teď, vpravo po otočení. Tady se Studio plete častěji, proto není nic vybrané. Klikni na ty, které jsou správně vpravo.':'On the left is the photo as it lies now, on the right after turning. Studio is wrong more often here, so nothing is selected. Click the ones that are right on the right.',
'Vlevo je fotka, jak leží teď, vpravo po otočení. Tady si Studio není jisté. Klikni na ty, které jsou správně vpravo.':'On the left is the photo as it lies now, on the right after turning. Studio is not sure here. Click the ones that are right on the right.',
'beze změny':'no change','Otočit o čtvrt otáčky':'Turn by a quarter',
'Zařazeno na otočení: {0}':'Queued for turning: {0}','Fotky zůstanou, jak jsou':'The photos stay as they are',
'Otáčím, zbývá {0}.':'Turning, {0} left.','Na otočení čeká {0}.':'{0} waiting to be turned.','Stránku můžeš zavřít, Studio musí běžet.':'You can close this page, but Studio has to keep running.',
'Monument odpovídal pomaleji než obvykle, proto teď jedu klidným tempem.':'The Monument was answering slower than usual, so turning goes at the calm pace for now.','Změnit rychlost':'Change the speed',
'Rychlost otáčení fotek':'Speed of turning photos','Fotky se otáčejí vždy po jedné. Rychlost mění jen pauzu, po kterou Monument mezi fotkami odpočívá. Platí hned, i pro rozběhnutou frontu.':'Photos are always turned one at a time. The speed only changes how long the Monument rests between them. It applies at once, even to a queue that is already running.',
'Uloženo':'Saved','Klidně':'Calm','Rychleji':'Faster','Nejrychleji':'Fastest','pauza stejně dlouhá jako práce, výchozí':'the rest is as long as the work, default','poloviční pauza':'half the rest','skoro bez pauzy':'almost no rest','asi {0} s na fotku':'about {0} s per photo',
'Když Monument začne odpovídat pomalu nebo přestane, Studio na dalších {0} fotek samo přejde na klidné tempo.':'When the Monument starts answering slowly or stops, Studio goes back to the calm pace by itself for the next {0} photos.',
'Že Monument vyšší rychlost dlouhodobě snese, není ověřené.':'Whether the Monument can take a higher speed in the long run has not been verified.',
'Monument neodpovídal, za pár minut to zkusím znovu.':'The Monument did not respond, I will try again in a few minutes.','Začnu, až bude Monument 10 minut bez potíží odpovídat.':'I will start once the Monument has been answering without trouble for 10 minutes.',
'Zrušit čekající':'Cancel the queued ones','Nepovedlo se otočit: {0}':'Could not be turned: {0}','Zkusit znovu':'Try again','Vynechat':'Skip','Vrátí se původní natočení':'The original orientation will be restored',
'Otočená fotka se nahraje jako nová, bez ztráty kvality. Původní půjde do koše, až na stránce Opravy do souborů obě porovnáš a potvrdíš to. Jiné formáty než JPEG se otočí jen v Monumentu.':'The turned photo is uploaded as a new one, with no loss of quality. The original goes to the trash only after you compare both on the Fixes into files page and confirm. Formats other than JPEG are turned only on the Monument.',
'Otáčí se do nového souboru: {0}.':'Being turned into a new file: {0}.','Čeká na tvoje potvrzení: {0}.':'Waiting for you to confirm: {0}.',
'Zobrazeno {0} z {1}, další se ukážou po potvrzení.':'Showing {0} of {1}, more appear after you confirm.',
'Otočit jde jen vlastní fotky. Přepni nahoře v menu na sebe.':'Only your own photos can be turned. Switch to yourself at the top of the menu.',
'Hledání počká, až skončí otáčení a ostatní noční úlohy.':'The search waits until turning and the other night tasks are done.','Soubor turns.json je poškozený, otáčení je vypnuté':'The file turns.json is damaged, turning is switched off','Tahle fotka už na otočení čeká':'This photo is already waiting to be turned',
'Monument měl výpadek. Hledat půjde, až bude 10 minut bez potíží odpovídat.':'The Monument had an outage. You can search once it has been answering without trouble for 10 minutes.',
'Hledání nečekaně skončilo':'The search ended unexpectedly','Model se nepodařilo stáhnout. Zkontroluj připojení k internetu.':'The model could not be downloaded. Check your internet connection.','Stažený model je poškozený, zkus to znovu.':'The downloaded model is damaged, try again.',
'Zapsat do souborů':'Write into files','Zapsat do souborů ({0})':'Write into files ({0})','Zapsat do souborů: {0}?':'Write into files: {0}?','není JPEG':'not a JPEG',
'Každá se nahraje jako nová fotka s otočením přímo v souboru. Původní půjde do koše, až na stránce Opravy do souborů obě porovnáš a potvrdíš to. Poprvé vyber jen jednu.':'Each is uploaded as a new photo with the rotation in the file itself. The original goes to the trash only after you compare both on the Fixes into files page and confirm. Pick just one the first time.',
'Otočení zatím zná jen Monument. Aby platilo i jinde, vyber fotky a zapiš ho přímo do souborů (jen JPEG).':'Only the Monument knows the rotation so far. To make it hold elsewhere too, select photos and write it into the files (JPEG only).',
'Fotku se nepodařilo otočit':'The photo could not be turned','Zařízení otočení neuložilo':'The device did not store the rotation','Fotka už v knihovně není':'The photo is no longer in the library',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.tn .tnc{position:relative;border:2px solid var(--line);border-radius:10px;overflow:hidden;background:var(--panel)}
.tn .tnc.on{border-color:var(--acc)}.tn .tnc:not(.on):not(.full) .tnp.two span+span{opacity:.4}
.tn .tnp.two{display:flex;gap:2px;background:var(--line)}.tn .tnp.two span{flex:1;min-width:0;padding:0;background:#08090c}
.tn .tnp em{display:block;font-style:normal;font-size:11px;padding:4px 10px;color:var(--dim)}.tn .tnc.on .two span+span em{color:var(--acc)}
.tn .tnp{display:block;width:100%;padding:0;border:0;border-radius:0;background:#08090c;overflow:hidden}
.tn .tnp img{display:block;width:100%;aspect-ratio:1;object-fit:contain;background:none;transition:transform .15s}
.tn .tnc p{margin:0;padding:5px 8px;font-size:12px;display:flex;align-items:center;justify-content:space-between;gap:6px;min-height:38px}
.tn .tnc p button{padding:3px 7px}
@media(prefers-reduced-motion:reduce){.tn .tnp img{transition:none}}
</style>`);
let TN=null,tnT=0; // {data, tab, pick: id -> stupne, off: vybrano/nevybrano}
const TNTABS=[['clear','Jasné případy'],['flip','Vzhůru nohama'],['unsure','Nejisté'],['fixed','Narovnané']],TNPAGE=48;
const tnHere=()=>ROUTE.v==='turns';
const tnWay=d=>t({90:'doprava',270:'doleva',180:'o půl otáčky'}[d]||'beze změny');
async function tnDo(body){const r=await api('/api/turns',body);if(TN)Object.assign(TN.data,r);return r;}
async function turnsPage(){
  $('#page').innerHTML='<div class="dt tn"><div class="empty">…</div></div>';
  if(!CAT){firstRun();return;}
  if(foreignView()){$('#page').innerHTML=`<div class="empty">${t('Otočit jde jen vlastní fotky. Přepni nahoře v menu na sebe.')}</div>`;return;}
  await tnLoad();
  const D=TN?.data;     // nove fotky se posoudi samy, jen poprve o to clovek rekne
  if(tnHere()&&D&&D.installed&&D.model&&D.todo&&!D.scan.phase&&!D.scan.error)try{await tnDo({do:'scan_start'});tnTop();tnPoll();}catch(e){}
}
async function tnLoad(){
  try{
    const data=await api('/api/turns');if(!tnHere())return;
    TN=Object.assign(TN||{tab:null,deg:new Map(),on:new Map()},{data});
    if(!TN.tab)TN.tab=['clear','flip','unsure'].find(k=>data[k].length)||'clear';
    tnDraw();tnPoll();
  }catch(e){if(tnHere())$('#page').innerHTML=`<div class="empty">${esc(t(e.message))}</div>`;}
}
function tnPoll(){
  clearTimeout(tnT);const D=TN.data;
  if(!tnHere()||!(D.scan.phase||D.n.queued||D.heif.busy||D.files.queued))return;
  tnT=setTimeout(async()=>{
    const was=[D.scan.phase,D.n.done,D.n.error].join(),found=D.scan.done;let s;
    try{s=await api('/api/turns?light=1');}catch(e){return tnPoll();}
    if(!tnHere())return;
    const turned=s.n.done!==D.n.done;Object.assign(D,s);tnTop();
    if(turned)await refresh().catch(quiet);
    // seznam se nesmi menit pod rukama: obnovi se sam, jen kdyz v nem neni nic k potvrzeni
    if([s.scan.phase,s.n.done,s.n.error].join()!==was||(s.scan.done-found>0&&!tnList().length)){
      if(tnList().length&&TN.tab!=='fixed'){const d=await api('/api/turns').catch(()=>null);if(d&&tnHere()){tnMerge(d);}}
      else return tnLoad();
    }
    tnPoll();
  },3000);
}
/* Nove nalezene pripady se pridaji za ty, ktere uz jsou videt. */
function tnMerge(d){
  for(const k of ['clear','flip','unsure']){const now=new Map(d[k].map(x=>[x.id,x])),old=TN.data[k].filter(x=>now.has(x.id)),had=new Set(old.map(x=>x.id));d[k]=old.concat(d[k].filter(x=>!had.has(x.id)));}
  const shown=()=>tnList().slice(0,TNPAGE).map(x=>x.id).join(),was=shown();
  TN.data=d;tnTop();tnTabs();if(shown()!==was)tnGrid();
}
const tnList=()=>TN.data[TN.tab];
function tnDraw(){
  if(!tnHere())return;
  $('#page').innerHTML='<div class="dt tn"><div id="tnTop"></div><div class="opts" id="tnTabs"></div><div id="tnMain"></div></div>';
  tnTop();tnTabs();tnGrid();
}
function tnTabs(){
  const box=$('#tnTabs'),D=TN.data;box.innerHTML='';box.hidden=!D.seen&&!D.fixed.length;
  TNTABS.forEach(([k,name])=>{const b=button('',()=>{TN.tab=k;tnTabs();tnGrid();$('#page').scrollTop=0;});b.innerHTML=`${esc(t(name))}<span>${num(D[k].length)}</span>`;b.classList.toggle('on',k===TN.tab);b.setAttribute('aria-pressed',k===TN.tab);box.append(b);});
}
/* Co se prave deje: hledani a fronta na otoceni. */
function tnTop(){
  const box=$('#tnTop');if(!box)return;const D=TN.data,S=D.scan;box.innerHTML='';
  const card=(text,...btns)=>{const c=document.createElement('div');c.className='card';c.innerHTML=`<p style="margin:0">${text}</p>`;if(btns.length){const o=document.createElement('div');o.className='opts';o.style.margin='10px 0 0';o.append(...btns);c.append(o);}box.append(c);return c;};
  const run=body=>()=>tnDo(body).then(()=>{tnTop();tnPoll();},fail);
  const intro=t('Studio najde fotky, které leží na boku nebo jsou vzhůru nohama, a navrhne, jak je otočit. Nic se neotočí, dokud to nepotvrdíš.');
  const settings=()=>button(t('Otevřít Nastavení'),()=>{location.hash='settings';});
  const part=(a,b)=>`<progress style="width:100%;margin-top:8px" max="${b||1}" value="${a}"></progress>`;
  if(!D.installed)card(intro+'<br><br>'+t('Hledání potřebuje místní AI. Nainstaluješ ji v Nastavení, Hledání podle obsahu.'),settings());
  else if(S.phase)card(S.waiting?t('Monument neodpovídá, hledání chvíli počká.'):S.paused?t(D.night?'Hledání počká, až skončí otáčení a ostatní noční úlohy.':'Hledání počká, až se dootáčejí potvrzené fotky.'):S.phase==='model'?t('Stahuji model'):S.total?tf('Ověřuji podezřelé fotky: {0} z {1}',num(S.done),num(S.total))+(S.left?' · '+tf('zbývá asi {0}',S.left>5400?tf('{0} h',num(Math.round(S.left/3600))):tf('{0} min',num(Math.max(1,Math.round(S.left/60))))):'')+'<br><span class="muted">'+t('Nejpodezřelejší jsou první, potvrzovat můžeš už teď.')+'</span>'+part(S.done,S.total):t('Procházím popisy fotek'),button(t('Zastavit'),run({do:'scan_stop'})));
  else if(!D.seen&&!D.todo)card(intro+'<br><br>'+t('Nejdřív musí proběhnout Hledání podle obsahu (stačí část Co je na fotce). Spustíš ho v Nastavení.'),settings());
  else if(!D.model||D.todo||S.error)card((D.seen?tf('Posouzeno {0} z {1} fotek.',num(D.seen),num(D.photos)):intro)+(D.model?'':'<br><br>'+t('Poprvé se stáhne model (80 MB). Všechno běží na tomhle počítači, fotky ho neopustí.'))+(S.error?`<br><br>${esc(t(S.error))}`:''),button(t(D.seen?'Hledat dál':'Hledat otočené fotky'),run({do:'scan_start'}),'acc'));
  else if(D.seen<D.photos)box.insertAdjacentHTML('beforeend',`<p class="muted">${tf('Posouzeno {0} z {1} fotek.',num(D.seen),num(D.photos))} ${t('Zbytek přibude, až je projde Hledání podle obsahu.')}</p>`);
  if(D.n.queued){
    const why=D.resting?'Monument neodpovídal, za pár minut to zkusím znovu.':D.settling&&!D.now?'Začnu, až bude Monument 10 minut bez potíží odpovídat.':D.careful&&D.speed!=='calm'?'Monument odpovídal pomaleji než obvykle, proto teď jedu klidným tempem.':'Stránku můžeš zavřít, Studio musí běžet.';
    const s=D.each&&D.each[D.careful?'calm':D.speed]*D.n.queued,left=s&&!D.resting&&(D.now||!D.settling)?' '+cap(tf('zbývá asi {0}',s>5400?tf('{0} h',num(Math.round(s/3600))):tf('{0} min',num(Math.max(1,Math.round(s/60))))))+'.':'';
    const night=!D.now&&window.nightBox?.('turn',D.night);
    card(tf(D.now?'Otáčím, zbývá {0}.':'Na otočení čeká {0}.',items(D.n.queued))+(night?'':esc(left)+' '+t(why)),button(t('Zrušit čekající'),()=>tnDo({do:'cancel'}).then(tnLoad,fail)),button(t('Změnit rychlost'),()=>{location.hash='settings';}));
    if(night)box.append(night);
  }
  const N=D.files;
  if(N.queued||N.review)card([N.queued&&tf('Otáčí se do nového souboru: {0}.',num(N.queued)),N.review&&tf('Čeká na tvoje potvrzení: {0}.',num(N.review))].filter(Boolean).join(' '),button(t('Opravy do souborů'),()=>{location.hash='filefix';},N.review?'acc':''));
  const H=D.heif;
  if(H.busy)card(t('Stahuji doplněk pro fotky HEIC'));
  else if(D.installed&&H.n&&!H.ready)card(tf('Ve formátu HEIC: {0}.',items(H.n))+' '+t('Studio je umí otočit s malým doplňkem (2 MB z pypi.org). Všechno běží na tomhle počítači, fotky ho neopustí.')+(H.error?`<br><br>${esc(t(H.error))}`:''),button(t('Stáhnout a otočit'),run({do:'heif_start'}),'acc'));
  if(D.raw)box.insertAdjacentHTML('beforeend',`<p class="muted">${tf('Vynecháno: {0} RAW (DNG).',items(D.raw))} ${t('Jejich surová data Studio neumí převést na obrázek, který Monument k otočení potřebuje.')}</p>`);
  if(D.n.error>(H.ready?0:H.n)){
    const why=[...new Set(D.errors.map(e=>t(e.error)))].slice(0,3).map(esc).join('<br>');
    card(`${tf('Nepovedlo se otočit: {0}',items(D.n.error))}<br><span class="muted">${why}</span>`,button(t('Zkusit znovu'),run({do:'retry'})),button(t('Vynechat'),()=>tnDo({do:'undo',ids:D.errors.map(e=>e.id)}).then(tnLoad,fail)));
  }
}
function tnGrid(){
  const m=$('#tnMain'),D=TN.data,tab=TN.tab,list=tnList(),part=list.slice(0,tab==='fixed'?300:TNPAGE);
  if(!list.length){m.innerHTML=D.seen||D.fixed.length?`<div class="empty">${t({clear:'Žádné jasné případy tu nejsou.',flip:'Žádné fotky vzhůru nohama tu nejsou.',unsure:'Žádné nejisté případy tu nejsou.',fixed:'Zatím není nic narovnané.'}[tab])}</div>`:'';return;}
  m.innerHTML=(tab==='fixed'?'':`<p class="muted" style="margin:0 0 12px">${t({clear:'Vlevo je fotka, jak leží teď, vpravo jak bude vypadat po otočení. Když je vpravo špatně, dotoč ji šipkou. Co má zůstat, jak je, odklikni.',flip:'Vlevo je fotka, jak leží teď, vpravo po otočení. Tady se Studio plete častěji, proto není nic vybrané. Klikni na ty, které jsou správně vpravo.',unsure:'Vlevo je fotka, jak leží teď, vpravo po otočení. Tady si Studio není jisté. Klikni na ty, které jsou správně vpravo.'}[tab])}</p>`)
    +`<div class="dgrid" style="grid-template-columns:repeat(auto-fill,minmax(${tab==='fixed'?170:270}px,1fr))"></div>${tab==='fixed'?'':'<div class="dbar"></div>'}`;
  const grid=m.querySelector('.dgrid');
  if(tab==='fixed'){
    const pick=TN.write||(TN.write=new Set()),able=part.filter(x=>x.jpeg),bar=document.createElement('div');bar.className='dbar';
    [...pick].forEach(i=>able.some(x=>x.id===i)||pick.delete(i));
    const go=button('',()=>ask(tf('Zapsat do souborů: {0}?',items(pick.size)),t('Každá se nahraje jako nová fotka s otočením přímo v souboru. Původní půjde do koše, až na stránce Opravy do souborů obě porovnáš a potvrdíš to. Poprvé vyber jen jednu.'),t('Zapsat do souborů'),
      ()=>api('/api/filefix',{do:'add',ids:[...pick]}).then(()=>{pick.clear();location.hash='filefix';},fail)),'acc');
    const all=button('',()=>{const y=pick.size<able.length;pick.clear();if(y)able.forEach(x=>pick.add(x.id));paint.forEach(f=>f());count();});
    const count=()=>{go.textContent=tf('Zapsat do souborů ({0})',num(pick.size));go.disabled=!pick.size;all.disabled=!able.length;all.textContent=t(able.length&&pick.size===able.length?'Nevybrat nic':'Vybrat všechny');};
    const paint=[];
    part.forEach(x=>{const d=document.createElement('div');d.innerHTML=`<button class="tnp"><img alt="" loading="lazy" src="${img(x.id)}"></button><p><span class="muted">${x.jpeg?'':t('není JPEG')}</span></p>`;
      const draw=()=>{const y=pick.has(x.id);d.className='tnc full'+(y?' on':'');d.firstChild.setAttribute('aria-pressed',y);};
      d.firstChild.disabled=!x.jpeg;d.firstChild.onclick=()=>{pick.has(x.id)?pick.delete(x.id):pick.add(x.id);draw();count();};
      const b=button(t('Vrátit'),()=>{b.disabled=true;tnDo({do:'undo',ids:[x.id]}).then(()=>{toast('Vrátí se původní natočení');return tnLoad();},fail);});d.lastChild.append(b);paint.push(draw);draw();grid.append(d);});
    bar.append(go,all);bar.insertAdjacentHTML('beforeend',`<p class="muted" style="flex-basis:100%;margin:0;font-size:12px">${t('Otočení zatím zná jen Monument. Aby platilo i jinde, vyber fotky a zapiš ho přímo do souborů (jen JPEG).')}</p>`);
    m.append(bar);count();
    return;
  }
  const deg=x=>TN.deg.get(x.id)??x.deg,on=x=>TN.on.get(x.id)??tab==='clear',picked=()=>part.filter(x=>on(x)&&deg(x));
  const paint=[];
  part.forEach(x=>{
    const d=document.createElement('div'),name=BYID.get(x.id)?.n||'';
    d.innerHTML=`<button class="tnp two" title="${esc(name)}"><span><em>${t('teď')}</em><img alt="" loading="lazy" src="${img(x.id)}"></span><span><em>${t('po otočení')}</em><img alt="${esc(name)}" loading="lazy" src="${img(x.id)}"></span></button><p><span></span></p>`;
    const [b,p]=d.children,turn=iconBtn(button('',()=>{TN.deg.set(x.id,(deg(x)+90)%360);TN.on.set(x.id,true);draw();}),'right','Otočit o čtvrt otáčky',true);p.append(turn);
    const draw=()=>{const y=on(x)&&!!deg(x);d.className='tnc'+(y?' on':'');b.setAttribute('aria-pressed',y);b.querySelector('span+span img').style.transform=`rotate(${deg(x)}deg)`;p.firstChild.textContent=y?tnWay(deg(x)):t('zůstane, jak je');count();};
    b.onclick=()=>{if(!deg(x)){TN.deg.delete(x.id);TN.on.set(x.id,true);}else TN.on.set(x.id,!on(x));draw();};
    paint.push(draw);grid.append(d);
  });
  const go=button('',async()=>{
    const turn=picked().map(x=>({id:x.id,deg:deg(x)})),yes=new Set(turn.map(x=>x.id)),keep=part.filter(x=>!yes.has(x.id)).map(x=>x.id);
    go.disabled=true;
    try{
      await tnDo({do:'confirm',turn,keep});part.forEach(x=>{TN.on.delete(x.id);TN.deg.delete(x.id);});
      const ids=[...yes,...keep];
      toast(turn.length?tf('Zařazeno na otočení: {0}',items(turn.length)):'Fotky zůstanou, jak jsou',{action:'Vrátit',run:()=>tnDo({do:'undo',ids}).then(tnLoad,fail)});
      await tnLoad();$('#page').scrollTop=0;
    }catch(e){fail(e);await tnLoad();}
  },'acc');
  const count=()=>{const n=picked().length,k=part.length-n;go.textContent=n&&k?tf('Otočit {0} a {1} nechat',num(n),num(k)):n?tf('Otočit {0}',items(n)):tf('Nechat všech {0}, jak jsou',num(k));all.textContent=t(n===part.length?'Nevybrat nic':'Vybrat všechny');};
  const all=button('',()=>{const y=picked().length<part.length;part.forEach(x=>{TN.on.set(x.id,y);if(y&&!deg(x))TN.deg.delete(x.id);});paint.forEach(f=>f());});
  const bar=m.querySelector('.dbar');bar.append(go,all);
  if(list.length>part.length)bar.insertAdjacentHTML('beforeend',`<span class="muted">${tf('Zobrazeno {0} z {1}, další se ukážou po potvrzení.',num(part.length),num(list.length))}</span>`);
  bar.insertAdjacentHTML('beforeend',`<p class="muted" style="flex-basis:100%;margin:0;font-size:12px">${t('Otočená fotka se nahraje jako nová, bez ztráty kvality. Původní půjde do koše, až na stránce Opravy do souborů obě porovnáš a potvrdíš to. Jiné formáty než JPEG se otočí jen v Monumentu.')}</p>`);
  paint.forEach(f=>f());
}
/* ---- nastaveni ---- */
(()=>{
const plain=settingsPage,KINDS=[['calm','Klidně','pauza stejně dlouhá jako práce, výchozí'],['faster','Rychleji','poloviční pauza'],['fast','Nejrychleji','skoro bez pauzy']];
settingsPage=()=>{plain();const c=document.createElement('div');c.className='card';c.id='tnSpeed';$('#page').append(c);card();};
async function card(){
  let D;try{D=await api('/api/turns?light=1');}catch(e){$('#tnSpeed')?.remove();return;}
  const c=$('#tnSpeed');if(!c||ROUTE.v!=='settings')return;
  c.innerHTML=`<h2>${t('Rychlost otáčení fotek')}</h2><p class="muted" style="margin:0 0 12px">${t('Fotky se otáčejí vždy po jedné. Rychlost mění jen pauzu, po kterou Monument mezi fotkami odpočívá. Platí hned, i pro rozběhnutou frontu.')}</p>`
    +KINDS.map(([k,name,about])=>`<label class="row" style="margin-bottom:8px"><input type="radio" name="tnSpeed" value="${k}" ${D.speed===k?'checked':''}><span>${t(name)} <span class="muted">(${t(about)}${D.each?', '+tf('asi {0} s na fotku',num(D.each[k])):''})</span></span></label>`).join('')
    +`<p class="muted" style="margin:8px 0 0">${tf('Když Monument začne odpovídat pomalu nebo přestane, Studio na dalších {0} fotek samo přejde na klidné tempo.',20)} ${t('Že Monument vyšší rychlost dlouhodobě snese, není ověřené.')}</p>`
    +(D.careful&&D.speed!=='calm'?`<p style="margin:8px 0 0;color:#ffe2a0">${t('Monument odpovídal pomaleji než obvykle, proto teď jedu klidným tempem.')}</p>`:'');
  c.querySelectorAll('input').forEach(i=>i.onchange=()=>api('/api/turns',{do:'speed',speed:i.value}).then(()=>{toast('Uloženo');card();},x=>{fail(x);card();}));
}
if(ROUTE.v==='settings')render();
})();
if(tnHere())render();
"""
