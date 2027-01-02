# -*- coding: utf-8 -*-
"""Oprava data vybrane serie primo v Knihovne. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce a dSrc z Opravy data."""
JS = r"""'use strict';
Object.assign(EN,{
'Opravit datum série':'Fix the date of a series','Klikni na fotku, u které datum znáš, a nastav ho. Takhle jich můžeš nastavit víc, třeba první a poslední. Ostatní se mezi ně rozloží, i přes půlnoc.':'Click a photo whose date you know and set it. You can set several this way, such as the first and the last one. The others are spread between them, even past midnight.',
'Datum označené fotky':'Date of the marked photo','Datum poslední fotky':'Date of the last photo','Podle nastavených fotek':'By the photos you set','Nastavené časy nejdou po sobě: {0} má být po {1}.':'The dates you set are out of order: {0} should come after {1}.','nastaveno':'set','odhad':'estimate','Podle čeho':'Based on','Vlevo je fotka ze série, vpravo podobná fotka s datem. Odklikni dvojice, které k sobě nepatří; časy ostatních fotek jsou jen odhad mezi nimi.':'On the left is a photo of the series, on the right a similar one with a date. Click off the pairs that do not belong together; the times of the other photos are only an estimate between them.','Vlevo je fotka ze série, vpravo podobná fotka s datem. Klepnutím posuneš celou sérii podle jiné dvojice, rozestupy zůstanou.':'On the left is a photo of the series, on the right a similar one with a date. Click another pair to shift the whole series by it, the gaps stay.','Uvolnit tuhle fotku':'Release this photo','původní datum':'original date',
'Podobné fotky s datem. Klepnutím převezmeš jejich čas pro označenou fotku.':'Similar photos with a date. Click one to use its time for the marked photo.','Jiné fotky z téže doby. Klepnutím převezmeš jejich čas pro označenou fotku.':'Other photos from the same time. Click one to use its time for the marked photo.',
'Pořadí':'Order','Rozestup':'Spacing',
'Podle názvu souboru':'By file name','Jak jsou uložené v Monumentu':'As stored on the Monument','Nechat rozestupy, jen posunout':'Keep the gaps, only shift',
'Celá série: {0} až {1}.':'Whole series: {0} to {1}.','Fotky se stejným názvem dostanou stejný čas.':'Photos with the same name get the same time.',
'{0} od jiného uživatele se nezmění.':'{0} from another user will not change.','už má datum':'already has a date','Zobrazeno prvních {0} z {1}.':'Showing the first {0} of {1}.',
'Nechat datum fotkám, které ho už mají ({0})':'Keep the date of photos that already have one ({0})',
'Opravuji {0} z {1}':'Fixing {0} of {1}','{0} s':'{0} s','{0} min':'{0} min',
'Datum se mění v Monumentu. Vrátit ho jde hned nebo později v {0}, do souborů ho zapíšeš v {1}.':'The date changes on the Monument. You can undo it now or later in {0}, and write it into the files in {1}.',
'Opravě data':'Fix dates','Opravách do souborů':'Fixes into files','Prázdné datum už Monument nejspíš vrátit neumí, opravit na jiné ho ale půjde.':'The Monument probably cannot bring back an empty date, but it can be changed to another one.',
'Vyšlo by datum mimo rozsah od roku 1970 do dneška.':'A date would fall outside the range from 1970 to today.','Oprava skončila dřív, opraveno je {0} z {1}: {2}':'Fixing stopped early, {0} of {1} are fixed: {2}',
'Přibližné datum.':'Approximate date.','Den a hodina jsou jen odhad, uprav je, jestli je znáš.':'The day and hour are only a guess, change them if you know them.','Vyber rok, ten z fotek jistě poznat nejde.':'Choose the year, the photos do not tell it for sure.','Zapsat přibližné datum ({0})':'Write the approximate date ({0})',
'Opravovat jde jen vlastní fotky':'Only your own photos can be fixed',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.ser{display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));gap:8px;max-height:38vh;overflow:auto;padding:3px;margin:12px 0}
.ser button,.serrow button{display:flex;flex-direction:column;justify-content:flex-start;align-items:stretch}
.ser button{padding:0;overflow:hidden;text-align:left;border-width:2px;white-space:normal}
.ser button.on{border-color:var(--acc)}
.ser img{display:block;width:100%;height:96px;object-fit:cover;background:var(--panel2)}
.ser span{display:block;padding:4px 7px 6px;font-size:12px;line-height:1.35;overflow-wrap:anywhere}
.ser small{display:block;color:var(--dim);font-size:11px}
.serset{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}
.serrow{display:flex;gap:8px;margin-top:8px;height:132px}.serrow>img{height:100%;width:170px;object-fit:contain;background:#08090c;border-radius:8px;flex:none;border:2px solid var(--acc)}
.serrow>div{display:flex;gap:6px;overflow-x:auto;flex:1;min-width:0}
.serrow button{padding:0;flex:none;width:118px;overflow:hidden;text-align:left;border-width:2px}.serrow button img{display:block;width:100%;height:84px;object-fit:cover}.serrow button span{display:block;padding:2px 6px;font-size:11px;white-space:nowrap}
.serrow .pair{width:200px}.serrow .pair.on{border-color:var(--acc)}#srPairs .serrow{height:118px}.serrow .pair i{display:flex;gap:2px}.serrow .pair img{width:50%;flex:1;min-width:0}
.serset select,.serset input{margin-top:4px}
#srGuess{margin:12px 0 0;padding:10px 12px;border-radius:8px;background:var(--panel2)}#srGuess b{color:#ffe2a0}#srGuess .opts{margin:8px 0 0}
</style>`);
const SER_PART=40,SER_SHOW=120,SER_STEPS=[1,10,60,300,900]; // zapis po castech, aby byl videt postup
const serName=(a,b)=>(a.n||'').localeCompare(b.n||'','en',{numeric:true,sensitivity:'base'});
/* Nejcastejsi zacatek nazvu pred poslednim cislem; true, kdyz ho ma aspon 80 % fotek a cislo tedy urcuje poradi. */
function serNumbered(list){
  const seen=new Map();
  list.forEach(i=>{const m=/^(.*?)\d+\D*$/.exec((i.n||'').replace(/\.\w+$/,''));if(m){const k=m[1].toLowerCase();seen.set(k,(seen.get(k)||0)+1);}});
  return Math.max(0,...seen.values())>=list.length*.8;
}
/* Fotky v poradi, v jakem vznikly, a jejich odstup v sekundach od prvni. */
function serLine(list,mode,step){
  const a=list.slice();
  a.sort(mode==='name'?(x,y)=>serName(x,y)||x.id-y.id:(x,y)=>(x.s??0)-(y.s??0)||x.id-y.id);
  let k=-1;
  return a.map((it,n)=>{
    if(mode==='keep')return {it,gap:it.s-a[0].s};
    if(!n||mode!=='name'||serName(a[n-1],it))k++;   // dve kopie stejne fotky maji stejny nazev, patri k sobe
    return {it,gap:k*step};
  });
}
/* Cas kazde fotky z poradi line. fixed = {id: cas} fotek, ktere datum maji: ostatni se drzi nejblizsi z nich,
   a kdyz se s danym rozestupem mezi dve nevejdou (nebo vzdycky se spread), rozdeli se rovnomerne. */
function serTimes(line,fixed,spread){
  const at=line.map((x,n)=>fixed.has(x.it.id)?n:-1).filter(n=>n>=0),time=n=>fixed.get(line[n].it.id),gap=n=>line[n].gap;
  return line.map((x,n)=>{
    if(fixed.has(x.it.id))return fixed.get(x.it.id);
    const a=at.filter(k=>k<n).pop(),b=at.find(k=>k>n);
    if(a==null)return time(b)+gap(n)-gap(b);
    if(b!=null&&time(b)>=time(a)&&gap(b)>gap(a)&&(spread||gap(b)-gap(a)>time(b)-time(a)))return Math.floor(time(a)+(time(b)-time(a))*(gap(n)-gap(a))/(gap(b)-gap(a)));
    return time(a)+gap(n)-gap(a);
  });
}
/* from = navrh ze stranky Oprava data: {pins: [{id, s, ref, at}], day, guess, clock, done}, viz date_finder.py
   guess = {s, days, text}: priblizny den k predvyplneni, nebo dny v ruznych letech, ze kterych clovek vybere */
function seriesDlg(ids,from={}){
  const all=ids.map(i=>BYID.get(i)).filter(Boolean),list=all.filter(i=>i.u===CAT.me||CAT.me==null);
  if(!list.length)return fail(new Error('Opravovat jde jen vlastní fotky'));
  const known=list.filter(i=>i.s!=null).map(i=>i.s),keepable=known.length===list.length&&new Set(known).size>1;
  const X={mode:keepable&&Math.max(...known)-Math.min(...known)<=7*86400?'keep':serNumbered(list)?'name':'stored',step:60,mark:null,pins:new Map(),auto:null,spread:false,clash:null,bad:new Set(),named:new Set(),good:[],keep:true,hints:[],busy:false,touched:false};
  const line=()=>serLine(list,X.mode,X.step);
  const pairs=(from.pins||[]).filter(p=>list.some(i=>i.id===p.id));
  X.day=from.day??null;if(from.ids&&!from.clock)X.mode='name';
  X.mark=line()[0].it.id;
  if(pairs.length){X.touched=true;X.mark=pairs[0].id;(X.mode==='keep'?pairs.slice(0,1):pairs).forEach(p=>X.pins.set(p.id,p.s));}
  else if(from.guess){X.touched=true;if(from.guess.s!=null)X.pins.set(X.auto=X.mark,from.guess.s);}
  else if(!from.ids&&BYID.get(X.mark).s!=null)X.pins.set(X.auto=X.mark,BYID.get(X.mark).s);
  /* Plati porad jen predvyplneny odhad, clovek na datum jeste nesahl? */
  const guessed=()=>from.guess?.s!=null&&X.pins.size===1&&[...X.pins.values()][0]===from.guess.s;
  const opts=[['name','Podle názvu souboru'],['stored','Jak jsou uložené v Monumentu'],...(keepable?[['keep','Nechat rozestupy, jen posunout']]:[])];
  const link=(href,text)=>`<a href="${href}">${t(text)}</a>`;
  openDlg(`<h2>${t('Opravit datum série')}</h2><p>${t('Klikni na fotku, u které datum znáš, a nastav ho. Takhle jich můžeš nastavit víc, třeba první a poslední. Ostatní se mezi ně rozloží, i přes půlnoc.')}${all.length>list.length?' '+tf('{0} od jiného uživatele se nezmění.',items(all.length-list.length)):''}</p>
    <div id="srGuess" hidden></div><div class="serset" style="margin-top:12px"><label>${t('Datum označené fotky')}<input type="datetime-local" id="srDate" step="1" min="1970-01-02T00:00:00"></label>
    <label id="srLast">${t('Datum poslední fotky')}<input type="datetime-local" id="srEnd" step="1" min="1970-01-02T00:00:00"></label>
    <label>${t('Pořadí')}<select id="srMode">${opts.map(([k,n])=>`<option value="${k}">${t(n)}</option>`).join('')}</select></label>
    <label id="srGap">${t('Rozestup')}<select id="srStep">${SER_STEPS.map(s=>`<option value="${s}">${s<60?tf('{0} s',s):tf('{0} min',s/60)}</option>`).join('')}<option value="" hidden>${t('Podle nastavených fotek')}</option></select></label></div>
    <label class="check" id="srKeep" style="margin-top:10px" hidden><input type="checkbox" checked><span></span></label>
    <div class="opts" id="srHints" style="margin-top:10px"></div><div id="srPairs" hidden></div><p id="srNear" style="margin:10px 0 0" hidden></p><div class="serrow" id="srRow"><img alt=""><div></div></div><div class="ser"></div><p id="srSum" aria-live="polite"></p>
    <p style="font-size:12px">${tf('Datum se mění v Monumentu. Vrátit ho jde hned nebo později v {0}, do souborů ho zapíšeš v {1}.',link('#dates','Opravě data'),link('#filefix','Opravách do souborů'))}${known.length<list.length?' '+t('Prázdné datum už Monument nejspíš vrátit neumí, opravit na jiné ho ale půjde.'):''}</p>
    <div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button type="button" class="acc" id="srOk"></button></div>`);
  dlg.classList.add('wide');   // zavreni ho zase zuzi, viz compressCompare
  dlg.querySelectorAll('p a').forEach(a=>a.onclick=()=>dlg.close());
  const box=dlg.querySelector('.ser'),inp=$('#srDate'),end=$('#srEnd'),ok=$('#srOk'),sum=$('#srSum'),here=()=>box.isConnected;
  $('#srMode').value=X.mode;$('#srStep').value=X.step;
  /* pins = casy, ktere clovek nastavil. Prvni (auto) je jen puvodni datum fotky a zmizi, jakmile clovek nastavi jinou. */
  const pin=(id,s,own=true)=>{
    if(own){X.touched=true;if(X.auto&&id!==X.auto||X.mode==='keep')X.pins.clear();X.auto=null;}
    if(s==null)X.pins.delete(id);else X.pins.set(id,s);
  };
  /* [{it, s, change}]; s je null, dokud neni zadne datum */
  const plan=()=>{
    const l=line(),fixed=new Map(X.keep&&X.mode!=='keep'?X.good.map(i=>[i.id,i.s]):[]);X.pins.forEach((s,id)=>fixed.set(id,s));
    const set=l.filter(x=>X.pins.has(x.it.id)),spread=X.mode!=='keep'&&set.length>1&&set[set.length-1].gap>set[0].gap;
    X.clash=X.mode==='keep'?null:set.slice(1).map((x,n)=>[x,set[n]]).find(([x,q])=>x.gap>q.gap&&X.pins.get(x.it.id)<=X.pins.get(q.it.id))||null;
    if(spread&&!X.clash){   // pred prvni a za posledni nastavenou fotkou plati prumerny rozestup mezi nimi
      const a=set[0],b=set[set.length-1],f=(X.pins.get(b.it.id)-X.pins.get(a.it.id))/(b.gap-a.gap);l.forEach(x=>{x.gap=Math.round(x.gap*f);});
    }
    X.spread=spread;
    const times=X.pins.size?serTimes(l,fixed,spread):[];
    return l.map(({it},n)=>{const s=times[n]??null;return {it,s,change:s!=null&&(it.s!==s||X.named.has(it.id))};});   // named: datum zna jen nazev, Monument ne
  };
  const local=s=>s==null?'':new Date(s*1000).toISOString().slice(0,19),read=v=>{const s=Date.parse(v+(v.length===16?':00Z':'Z'));return isNaN(s)?null:Math.floor(s/1000);};
  let around='',ask=null,wait=0;
  /* Pas fotek, podle kterych jde cas poznat: z teze doby, a dokud se datum nevi, podobne oznacene. */
  function strip(p){
    const at=guessed()?X.day:p.find(x=>x.it.id===X.mark).s??X.day,mine=new Set(p.map(x=>x.it.id)),row=$('#srRow'),bar=row.lastChild;
    row.firstChild.src=img(X.mark);row.firstChild.alt=BYID.get(X.mark).n||'';
    const show=(key,l,text)=>{
      if(key!==around){around=key;bar.replaceChildren(...l.map(i=>{const b=button('',()=>{if(X.busy)return;pin(X.mark,i.s);paint();});b.type='button';b.dataset.s=i.s;b.title=i.n||'';b.innerHTML=`<img alt="" loading="lazy" src="${img(i.id)}"><span>${dWhen(i.s)}</span>`;return b;}));}
      row.hidden=false;$('#srNear').hidden=!l.length;$('#srNear').textContent=t(text);
    };
    ask?.abort();clearTimeout(wait);
    if(at!=null){
      const day=Math.floor((at-43200)/86400)*86400+43200;      // od poledne do poledne, at noc zustane pohromade
      const l=CAT.items.filter(i=>i.u===BYID.get(X.mark).u&&i.s>=day&&i.s<day+86400&&!mine.has(i.id)).slice(0,400).reverse();
      show('d'+day,l,'Jiné fotky z téže doby. Klepnutím převezmeš jejich čas pro označenou fotku.');
      const near=[...bar.children].reduce((m,b)=>!m||Math.abs(b.dataset.s-at)<Math.abs(m.dataset.s-at)?b:m,null);
      if(near)bar.scrollLeft=near.offsetLeft-bar.offsetLeft-bar.clientWidth/2+59;
    }else if(around!=='m'+X.mark){
      const id=X.mark;show('',[], '');
      if(X.bad.has(id)){ask=new AbortController();const {signal}=ask;wait=setTimeout(()=>api('/api/dates_near?id='+id,undefined,signal).then(d=>{
        if(here()&&!signal.aborted&&d.refs)show('m'+id,d.refs.filter(i=>!mine.has(i.id)),'Podobné fotky s datem. Klepnutím převezmeš jejich čas pro označenou fotku.');},()=>{}),350);}
    }
  }
  /* Dvojice, ze kterych navrh vzesel; opory jdou jednotlive vypnout, posun hodin jde vzit z jine z nich. */
  function pairRow(){
    const box=$('#srPairs');box.hidden=!pairs.length;if(!pairs.length)return;
    const keep=X.mode==='keep';
    if(!box.firstChild){
      box.innerHTML='<p style="margin:10px 0 0"></p><div class="serrow"><div></div></div>';
      pairs.forEach(p=>{
        const b=button('',()=>{if(X.busy)return;if(X.mode==='keep'){X.pins.clear();X.pins.set(p.id,p.at);}else if(X.pins.has(p.id))X.pins.delete(p.id);else X.pins.set(p.id,p.at);X.touched=true;X.auto=null;X.mark=p.id;paint();});
        b.type='button';b.className='pair';b.dataset.pair=p.id;b.title=(BYID.get(p.id)?.n||'')+' = '+(BYID.get(p.ref)?.n||'');
        b.innerHTML=`<i><img alt="" loading="lazy" src="${img(p.id)}"><img alt="" loading="lazy" src="${img(p.ref)}"></i><span>${dWhen(p.at)}</span>`;box.lastChild.firstChild.append(b);
      });
    }
    box.firstChild.innerHTML=`<b>${t('Podle čeho')}.</b> ${t(keep?'Vlevo je fotka ze série, vpravo podobná fotka s datem. Klepnutím posuneš celou sérii podle jiné dvojice, rozestupy zůstanou.':'Vlevo je fotka ze série, vpravo podobná fotka s datem. Odklikni dvojice, které k sobě nepatří; časy ostatních fotek jsou jen odhad mezi nimi.')}`;
    box.querySelectorAll('[data-pair]').forEach(b=>{const on=X.pins.has(+b.dataset.pair);b.classList.toggle('on',on);b.setAttribute('aria-pressed',on);b.style.opacity=on||keep?1:.45;});
  }
  function guessRow(){
    const g=from.guess,box=$('#srGuess');if(!g)return;
    const note=guessed()?['Přibližné datum.','Den a hodina jsou jen odhad, uprav je, jestli je znáš.']:g.days.length&&!X.pins.size?['','Vyber rok, ten z fotek jistě poznat nejde.']:['',''];
    box.hidden=false;box.innerHTML=`${note[0]?`<b>${t(note[0])}</b> `:''}${esc(g.text)} ${t(note[1])}`;
    if(!g.days.length)return;
    const bar=document.createElement('div');bar.className='opts';
    g.days.forEach(s=>{const on=X.pins.get(X.mark)===s,b=button(String(new Date(s*1000).getUTCFullYear()),()=>{if(X.busy)return;X.pins.clear();pin(X.mark,s);paint();},on?'on':'');b.type='button';b.setAttribute('aria-pressed',on);bar.append(b);});
    box.append(bar);
  }
  function paint(date=true,ending=true){
    const p=plan(),y=box.scrollTop,focus=document.activeElement?.dataset?.sr,me=p.find(x=>x.it.id===X.mark),last=p[p.length-1],clash=X.clash;
    if(date)inp.value=local(me.s);
    if(ending)end.value=local(last.s);
    $('#srLast').hidden=X.mode==='keep'||p.length<2||last.it.id===X.mark;
    $('#srStep').value=X.spread?'':X.step;
    $('#srGap').hidden=X.mode==='keep';$('#srKeep').hidden=X.mode==='keep'||!X.good.length;
    strip(p);pairRow();guessRow();const rough=guessed();
    // nastavene fotky a konec musi byt videt, i kdyz jsou v dlouhe serii daleko
    const part=p.filter((x,n)=>n<SER_SHOW||n===p.length-1||x.it.id===X.mark||X.pins.has(x.it.id));
    const old=new Map([...box.querySelectorAll('button')].map(b=>[+b.dataset.sr,b]));
    box.replaceChildren(...part.map(x=>{
      let b=old.get(x.it.id);const set=X.pins.has(x.it.id)&&!rough;
      if(!b){b=button('',()=>{if(X.busy)return;X.mark=x.it.id;paint();});b.type='button';b.dataset.sr=x.it.id;b.title=x.it.n||'';b.innerHTML=`<img alt="" loading="lazy" src="${img(x.it.id)}"><span></span>`;}
      b.classList.toggle('on',x.it.id===X.mark);b.setAttribute('aria-pressed',x.it.id===X.mark);
      b.lastChild.innerHTML=`${set?`<b title="${t('nastaveno')}">📌 `:''}${x.s==null?'–':dWhen(x.s)}${set?'</b>':rough||X.mode!=='keep'&&x.change&&pairs.length?` <i>${t('odhad')}</i>`:''}<small>${esc(x.it.n||'')}${x.it.s==null?'':'<br>'+(x.it.s!==x.s?esc(tf('původně {0}',dWhen(x.it.s))):X.bad.has(x.it.id)?'':t('už má datum'))}</small>`;
      return b;
    }));
    box.scrollTop=y;if(focus)box.querySelector(`[data-sr="${focus}"]`)?.focus({preventScroll:true});
    const none=!X.pins.size,times=p.map(x=>x.s),lo=Math.min(...times),hi=Math.max(...times),out=!none&&(lo<=86400||hi>=Date.now()/1000+86400),n=p.filter(x=>x.change).length;
    const twins=X.mode==='name'&&new Set(times).size<p.length;
    sum.textContent=none?t('Zadej datum'):clash?tf('Nastavené časy nejdou po sobě: {0} má být po {1}.',clash[0].it.n,clash[1].it.n):out?t('Vyšlo by datum mimo rozsah od roku 1970 do dneška.'):[p.length>1?tf('Celá série: {0} až {1}.',dWhen(lo),dWhen(hi)):'',twins?t('Fotky se stejným názvem dostanou stejný čas.'):'',p.length>part.length?tf('Zobrazeno prvních {0} z {1}.',num(part.length),num(p.length)):''].filter(Boolean).join(' ');
    ok.textContent=n?tf(rough?'Zapsat přibližné datum ({0})':'Opravit {0}',items(n)):t('Opravit datum');ok.disabled=X.busy||none||!!clash||out||!n;
    const h=$('#srHints');h.innerHTML='';
    const own=me.it.s!=null&&me.it.s!==me.s?[{id:X.mark,s:me.it.s,label:t('původní datum')}]:[];
    X.hints.concat(own).forEach(g=>{const on=X.pins.get(g.id)===g.s,b=button('',()=>{if(X.busy)return;if(!own.includes(g))X.pins.clear();pin(X.mark=g.id,g.s);paint();},on?'on':'');b.type='button';b.setAttribute('aria-pressed',on);b.innerHTML=`${dWhen(g.s)}<span>${esc(g.label)}</span>`;h.append(b);});
    if(h.children.length)h.prepend(t('Návrh')+':');
    if(X.pins.size>1&&X.pins.has(X.mark)){const b=button(t('Uvolnit tuhle fotku'),()=>{if(X.busy)return;pin(X.mark,null);paint();},'ghost');b.type='button';h.append(b);}
  }
  /* Nastavena fotka "drive" nez predchozi, ale o min nez den: serie presla pres pulnoc a clovek zmenil jen hodinu.
     Az po opusteni pole, pri psani by datum skakalo. */
  const roll=id=>{
    const l=line().filter(x=>X.pins.has(x.it.id)),n=l.findIndex(x=>x.it.id===id),s=X.pins.get(id),before=n>0&&l[n].gap>l[n-1].gap?X.pins.get(l[n-1].it.id):null;
    if(X.busy||before==null||s>before||s+86400<=before)return;     // jinak neprekreslovat, zmizelo by tlacitko, na ktere clovek klika
    X.pins.set(id,s+86400);paint();
  };
  const lastId=()=>{const l=line();return l[l.length-1].it.id;};
  inp.oninput=()=>{pin(X.mark,read(inp.value));paint(false);};
  inp.onblur=()=>roll(X.mark);
  end.oninput=()=>{X.auto=null;pin(lastId(),read(end.value));paint(true,false);};
  end.onblur=()=>roll(lastId());
  $('#srMode').onchange=e=>{X.mode=e.target.value;X.touched=true;if(X.mode==='keep'&&X.pins.size>1)X.pins=new Map([[...X.pins][0]]);if(X.mode==='keep'&&X.pins.size)X.mark=[...X.pins.keys()][0];paint();};
  $('#srStep').onchange=e=>{X.step=+e.target.value;X.touched=true;const first=line().find(x=>X.pins.has(x.it.id));if(first)X.pins=new Map([[first.it.id,X.pins.get(first.it.id)]]);paint();};
  $('#srKeep input').onchange=e=>{X.keep=e.target.checked;X.touched=true;paint();};
  ok.onclick=async()=>{
    const todo=plan().filter(x=>x.change).map(x=>({id:x.it.id,s:x.s})),done=[];let failed=0,held=0,stale=false,error=null;
    if(BUSY)return toast('Ještě dobíhá předchozí změna.');
    BUSY=X.busy=true;document.body.style.cursor='progress';dlg.querySelectorAll('input,select,#srOk').forEach(e=>{e.disabled=true;});
    try{
      for(let k=0;k<todo.length;k+=SER_PART){
        if(here())ok.textContent=tf('Opravuji {0} z {1}',num(Math.min(k+SER_PART,todo.length)),num(todo.length));
        const r=await api('/api/dates',{do:'set',items:todo.slice(k,k+SER_PART)});
        done.push(...r.done);failed+=r.failed;held+=r.held;stale=stale||r.stale;
        if(r.failed)break;   // zarizeni odmita nebo neodpovida, dal ho nezatezovat
      }
    }catch(e){error=e;}
    try{await refresh();}catch(e){error=error||e;}
    BUSY=false;document.body.style.cursor='';if(here())dlg.close();from.done?.();
    if(!done.length)return fail(error||new Error(tf('{0} se nepovedlo',items(todo.length))));
    unselect(done);
    const text=error?tf('Oprava skončila dřív, opraveno je {0} z {1}: {2}',num(done.length),num(todo.length),t(error.message)):tf('Datum opravené: {0}',items(done.length))+'.'+(done.length<todo.length?' '+tf('{0} se nepovedlo',items(todo.length-done.length))+'.':'')+(held?' '+tf('U otočených nebo upravených fotek čeká datum na zápis do souboru: {0}.',num(held)):'')+(stale?' '+t('Monument změnu ještě zpracovává.'):'');
    toast(text,{err:!!error||done.length<todo.length,link:held?['Opravy do souborů','#filefix']:null,action:'Vrátit',run:()=>api('/api/dates',{do:'undo',ids:done}).then(async r=>{await refresh();from.done?.();toast(t('Změna je vrácená')+(r.failed?' '+tf('{0} se nepovedlo',items(r.failed))+'.':''),{err:!!r.failed});}).catch(fail)});
  };
  paint();
  api('/api/dates',{do:'hints',ids:list.map(i=>i.id)}).then(r=>{
    if(!here()||X.busy)return;
    X.bad=new Set(r.bad);X.named=new Set(r.named);
    const good=line().map(x=>x.it).filter(i=>i.s!=null&&!X.bad.has(i.id)),days=new Set(),add=(id,s,label,sure=true)=>{const d=Math.floor(s/86400);if(!days.has(d)&&days.size<5){days.add(d);X.hints.push({id,s,label,sure});}};
    if(X.bad.size){
      X.good=good;$('#srKeep span').textContent=tf('Nechat datum fotkám, které ho už mají ({0})',num(good.length));
      good.forEach(i=>add(i.id,i.s,t('už má datum')));
      if(good.length&&X.mode==='keep'&&!X.touched)X.mode=$('#srMode').value=serNumbered(list)?'name':'stored';   // spravne a spatne hodiny dohromady nejde jen posunout
    }
    r.hints.forEach(g=>add(g.id,g.s,dSrc(g),g.src!=='seq'));
    // cisla souboru po vymene karty zacinaji znovu, proto se datum podle nich jen nabidne
    const first=X.hints.find(g=>g.sure);
    if(first&&!X.touched){X.pins.clear();X.auto=null;pin(X.mark=first.id,first.s,false);}
    paint();
  },e=>{if(here())fail(e);});
}
"""
