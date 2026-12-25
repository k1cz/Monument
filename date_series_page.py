# -*- coding: utf-8 -*-
"""Oprava data vybrane serie primo v Knihovne. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce a dSrc z Opravy data."""
JS = r"""'use strict';
Object.assign(EN,{
'Opravit datum série':'Fix the date of a series','Klikni na fotku, u které datum znáš, a nastav ho. Ostatní se srovnají kolem ní. Když nastavíš i poslední fotku, rozloží se rovnoměrně až k ní, třeba přes půlnoc.':'Click the photo whose date you know and set it. The others line up around it. If you also set the last photo, they are spread evenly up to it, even past midnight.',
'Datum označené fotky':'Date of the marked photo','Datum poslední fotky':'Date of the last photo','Podle poslední fotky':'By the last photo','Poslední fotka musí být později než označená.':'The last photo must be later than the marked one.',
'Pořadí':'Order','Rozestup':'Spacing',
'Podle názvu souboru':'By file name','Jak jsou uložené v Monumentu':'As stored on the Monument','Nechat rozestupy, jen posunout':'Keep the gaps, only shift',
'Celá série: {0} až {1}.':'Whole series: {0} to {1}.','Fotky se stejným názvem dostanou stejný čas.':'Photos with the same name get the same time.',
'{0} od jiného uživatele se nezmění.':'{0} from another user will not change.','už má datum':'already has a date','Zobrazeno prvních {0} z {1}.':'Showing the first {0} of {1}.',
'Nechat datum fotkám, které ho už mají ({0})':'Keep the date of photos that already have one ({0})',
'Opravuji {0} z {1}':'Fixing {0} of {1}','{0} s':'{0} s','{0} min':'{0} min',
'Datum se mění v Monumentu. Vrátit ho jde hned nebo později v {0}, do souborů ho zapíšeš v {1}.':'The date changes on the Monument. You can undo it now or later in {0}, and write it into the files in {1}.',
'Opravě data':'Fix dates','Opravách do souborů':'Fixes into files','Prázdné datum už Monument nejspíš vrátit neumí, opravit na jiné ho ale půjde.':'The Monument probably cannot bring back an empty date, but it can be changed to another one.',
'Vyšlo by datum mimo rozsah od roku 1970 do dneška.':'A date would fall outside the range from 1970 to today.','Oprava skončila dřív, opraveno je {0} z {1}: {2}':'Fixing stopped early, {0} of {1} are fixed: {2}',
'Opravovat jde jen vlastní fotky':'Only your own photos can be fixed',
});
document.head.insertAdjacentHTML('beforeend',`<style>
.ser{display:grid;grid-template-columns:repeat(auto-fill,minmax(112px,1fr));gap:8px;max-height:44vh;overflow:auto;padding:3px;margin:12px 0}
.ser button{padding:0;overflow:hidden;text-align:left;border-width:2px;white-space:normal}
.ser button.on{border-color:var(--acc)}
.ser img{display:block;width:100%;height:96px;object-fit:cover;background:var(--panel2)}
.ser span{display:block;padding:4px 7px 6px;font-size:12px;line-height:1.35;overflow-wrap:anywhere}
.ser small{display:block;color:var(--dim);font-size:11px}
.serset{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:10px}
.serset select,.serset input{margin-top:4px}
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
function seriesDlg(ids){
  const all=ids.map(i=>BYID.get(i)).filter(Boolean),list=all.filter(i=>i.u===CAT.me||CAT.me==null);
  if(!list.length)return fail(new Error('Opravovat jde jen vlastní fotky'));
  const known=list.filter(i=>i.s!=null).map(i=>i.s),keepable=known.length===list.length&&new Set(known).size>1;
  const X={mode:keepable&&Math.max(...known)-Math.min(...known)<=7*86400?'keep':serNumbered(list)?'name':'stored',step:60,mark:null,s:null,end:null,bad:new Set(),named:new Set(),good:[],keep:true,hints:[],busy:false,touched:false};
  const line=()=>serLine(list,X.mode,X.step);
  X.mark=line()[0].it.id;X.s=BYID.get(X.mark).s;
  const opts=[['name','Podle názvu souboru'],['stored','Jak jsou uložené v Monumentu'],...(keepable?[['keep','Nechat rozestupy, jen posunout']]:[])];
  const link=(href,text)=>`<a href="${href}">${t(text)}</a>`;
  openDlg(`<h2>${t('Opravit datum série')}</h2><p>${t('Klikni na fotku, u které datum znáš, a nastav ho. Ostatní se srovnají kolem ní. Když nastavíš i poslední fotku, rozloží se rovnoměrně až k ní, třeba přes půlnoc.')}${all.length>list.length?' '+tf('{0} od jiného uživatele se nezmění.',items(all.length-list.length)):''}</p>
    <div class="serset"><label>${t('Datum označené fotky')}<input type="datetime-local" id="srDate" step="1" min="1970-01-02T00:00:00"></label>
    <label id="srLast">${t('Datum poslední fotky')}<input type="datetime-local" id="srEnd" step="1" min="1970-01-02T00:00:00"></label>
    <label>${t('Pořadí')}<select id="srMode">${opts.map(([k,n])=>`<option value="${k}">${t(n)}</option>`).join('')}</select></label>
    <label id="srGap">${t('Rozestup')}<select id="srStep">${SER_STEPS.map(s=>`<option value="${s}">${s<60?tf('{0} s',s):tf('{0} min',s/60)}</option>`).join('')}<option value="" hidden>${t('Podle poslední fotky')}</option></select></label></div>
    <label class="check" id="srKeep" style="margin-top:10px" hidden><input type="checkbox" checked><span></span></label>
    <div class="opts" id="srHints" style="margin-top:10px"></div><div class="ser"></div><p id="srSum" aria-live="polite"></p>
    <p style="font-size:12px">${tf('Datum se mění v Monumentu. Vrátit ho jde hned nebo později v {0}, do souborů ho zapíšeš v {1}.',link('#dates','Opravě data'),link('#filefix','Opravách do souborů'))}${known.length<list.length?' '+t('Prázdné datum už Monument nejspíš vrátit neumí, opravit na jiné ho ale půjde.'):''}</p>
    <div class="btns"><button type="button" data-close>${t('Zrušit')}</button><button type="button" class="acc" id="srOk"></button></div>`);
  dlg.classList.add('wide');   // zavreni ho zase zuzi, viz compressCompare
  dlg.querySelectorAll('p a').forEach(a=>a.onclick=()=>dlg.close());
  const box=dlg.querySelector('.ser'),inp=$('#srDate'),end=$('#srEnd'),ok=$('#srOk'),sum=$('#srSum'),here=()=>box.isConnected;
  $('#srMode').value=X.mode;$('#srStep').value=X.step;
  /* [{it, s, change}]; null, dokud neni datum */
  const plan=()=>{
    const l=line(),fixed=new Map(X.keep&&X.mode!=='keep'?X.good.map(i=>[i.id,i.s]):[]);fixed.set(X.mark,X.s);
    const last=l[l.length-1],from=l.find(x=>x.it.id===X.mark).gap,free=last.gap>from&&X.mode!=='keep';   // free: poslednimu jde dat vlastni cas
    if(!free)X.end=null;
    if(X.end!=null&&X.s!=null&&X.end>X.s){const f=(X.end-X.s)/(last.gap-from);l.forEach(x=>{x.gap=Math.round(x.gap*f);});fixed.set(last.it.id,X.end);}
    $('#srLast').hidden=!free;
    const times=X.s==null?[]:serTimes(l,fixed,X.end!=null);
    return l.map(({it},n)=>{const s=times[n]??null;return {it,s,change:s!=null&&(it.s!==s||X.named.has(it.id))};});   // named: datum zna jen nazev, Monument ne
  };
  const mark=(id,s)=>{X.mark=id;X.s=s;paint();};
  const local=s=>s==null?'':new Date(s*1000).toISOString().slice(0,19),read=v=>{const s=Date.parse(v+(v.length===16?':00Z':'Z'));return isNaN(s)?null:Math.floor(s/1000);};
  function paint(date=true,ending=true){
    const p=plan(),short=X.end!=null&&X.s!=null&&X.end<=X.s,y=box.scrollTop,focus=document.activeElement?.dataset?.sr;
    if(date)inp.value=local(X.s);
    if(ending)end.value=local(X.end??p[p.length-1].s);
    $('#srStep').value=X.end==null?X.step:'';
    $('#srGap').hidden=X.mode==='keep';$('#srKeep').hidden=X.mode==='keep'||!X.good.length;
    // oznacena fotka musi byt videt, i kdyz je v dlouhe serii daleko
    const part=p.filter((x,n)=>n<SER_SHOW||n===p.length-1||x.it.id===X.mark);
    const old=new Map([...box.querySelectorAll('button')].map(b=>[+b.dataset.sr,b]));
    box.replaceChildren(...part.map(x=>{
      let b=old.get(x.it.id);
      if(!b){b=button('',()=>{if(X.busy)return;X.touched=true;const now=plan().find(q=>q.it.id===x.it.id);if(X.end!=null&&now.s===X.end)return end.focus();mark(x.it.id,x.it.s!=null&&!X.bad.has(x.it.id)?x.it.s:now.s);});b.type='button';b.dataset.sr=x.it.id;b.title=x.it.n||'';b.innerHTML=`<img alt="" loading="lazy" src="${img(x.it.id)}"><span></span>`;}
      b.classList.toggle('on',x.it.id===X.mark);b.setAttribute('aria-pressed',x.it.id===X.mark);
      b.lastChild.innerHTML=`${x.s==null?'–':dWhen(x.s)}<small>${esc(x.it.n||'')}${x.it.s==null?'':'<br>'+(x.it.s!==x.s?esc(tf('původně {0}',dWhen(x.it.s))):X.bad.has(x.it.id)?'':t('už má datum'))}</small>`;
      return b;
    }));
    box.scrollTop=y;if(focus)box.querySelector(`[data-sr="${focus}"]`)?.focus({preventScroll:true});
    const times=p.map(x=>x.s),lo=Math.min(...times),hi=Math.max(...times),out=X.s!=null&&(lo<=86400||hi>=Date.now()/1000+86400),n=p.filter(x=>x.change).length;
    const twins=X.mode==='name'&&new Set(p.map(x=>x.s)).size<p.length&&X.s!=null;
    sum.textContent=X.s==null?t('Zadej datum'):short?t('Poslední fotka musí být později než označená.'):out?t('Vyšlo by datum mimo rozsah od roku 1970 do dneška.'):[p.length>1?tf('Celá série: {0} až {1}.',dWhen(lo),dWhen(hi)):'',twins?t('Fotky se stejným názvem dostanou stejný čas.'):'',p.length>part.length?tf('Zobrazeno prvních {0} z {1}.',num(part.length),num(p.length)):''].filter(Boolean).join(' ');
    ok.textContent=n?tf('Opravit {0}',items(n)):t('Opravit datum');ok.disabled=X.busy||X.s==null||short||out||!n;
    const h=$('#srHints');h.innerHTML='';
    X.hints.forEach(g=>{const on=X.mark===g.id&&X.s===g.s,b=button('',()=>{if(X.busy)return;X.touched=true;X.end=null;mark(g.id,g.s);},on?'on':'');b.type='button';b.setAttribute('aria-pressed',on);b.innerHTML=`${dWhen(g.s)}<span>${esc(g.label)}</span>`;h.append(b);});
    if(X.hints.length)h.prepend(t('Návrh')+':');
  }
  inp.oninput=()=>{X.touched=true;X.s=read(inp.value);paint(false);};
  end.oninput=()=>{X.touched=true;X.end=read(end.value);paint(true,false);};
  /* konec "drive" nez zacatek, ale o min nez den: serie presla pres pulnoc a clovek zmenil jen hodinu. Az po opusteni pole, pri psani by datum skakalo. */
  end.onblur=()=>{if(X.end!=null&&X.s!=null&&X.end<=X.s&&X.end+86400>X.s)X.end+=86400;if(!X.busy)paint();};
  $('#srMode').onchange=e=>{X.mode=e.target.value;X.touched=true;paint();};
  $('#srStep').onchange=e=>{X.step=+e.target.value;X.end=null;X.touched=true;paint();};
  $('#srKeep input').onchange=e=>{X.keep=e.target.checked;X.touched=true;paint();};
  ok.onclick=async()=>{
    const todo=plan().filter(x=>x.change).map(x=>({id:x.it.id,s:x.s})),done=[];let failed=0,stale=false,error=null;
    if(BUSY)return toast('Ještě dobíhá předchozí změna.');
    BUSY=X.busy=true;document.body.style.cursor='progress';dlg.querySelectorAll('input,select,#srOk').forEach(e=>{e.disabled=true;});
    try{
      for(let k=0;k<todo.length;k+=SER_PART){
        if(here())ok.textContent=tf('Opravuji {0} z {1}',num(Math.min(k+SER_PART,todo.length)),num(todo.length));
        const r=await api('/api/dates',{do:'set',items:todo.slice(k,k+SER_PART)});
        done.push(...r.done);failed+=r.failed;stale=stale||r.stale;
        if(r.failed)break;   // zarizeni odmita nebo neodpovida, dal ho nezatezovat
      }
    }catch(e){error=e;}
    try{await refresh();}catch(e){error=error||e;}
    BUSY=false;document.body.style.cursor='';if(here())dlg.close();
    if(!done.length)return fail(error||new Error(tf('{0} se nepovedlo',items(todo.length))));
    unselect(done);
    const text=error?tf('Oprava skončila dřív, opraveno je {0} z {1}: {2}',num(done.length),num(todo.length),t(error.message)):tf('Datum opravené: {0}',items(done.length))+'.'+(done.length<todo.length?' '+tf('{0} se nepovedlo',items(todo.length-done.length))+'.':'')+(stale?' '+t('Monument změnu ještě zpracovává.'):'');
    toast(text,{err:!!error||done.length<todo.length,action:'Vrátit',run:()=>api('/api/dates',{do:'undo',ids:done}).then(async r=>{await refresh();toast(t('Změna je vrácená')+(r.failed?' '+tf('{0} se nepovedlo',items(r.failed))+'.':''),{err:!!r.failed});}).catch(fail)});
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
    if(first&&!X.touched){X.mark=first.id;X.s=first.s;}
    paint();
  },e=>{if(here())fail(e);});
}
"""
