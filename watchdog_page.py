# -*- coding: utf-8 -*-
"""Pruh o vypadku Monumentu na vsech strankach a karta s historii v Nastaveni. Pouziva pomocne funkce hlavniho skriptu."""
JS = r"""'use strict';
Object.assign(EN,{
'Monument neodpovídá, Studio ho teď nechává v klidu':'The Monument does not answer, Studio is leaving it alone now','Monument nevidí svůj disk, Studio ho teď nechává v klidu':'The Monument cannot see its disk, Studio is leaving it alone now',
'Monument od {0} neodpovídá.':'The Monument has not answered since {0}.','Monument od {0} není v síti.':'The Monument has been off the network since {0}.','Monument od {0} nevidí svůj disk.':'The Monument has not seen its disk since {0}.',
'Všechno, co s ním Studio dělá, je pozastavené a bude pokračovat samo.':'Everything Studio does with it is paused and will go on by itself.',
'Nic do něj teď nenahrávej, ani z mobilu.':'Do not upload anything to it now, not even from the phone.',
'Možná je vypnutý, nebo tenhle počítač není v domácí síti.':'It may be switched off, or this computer is not on the home network.',
'Další zkouška za {0} s.':'Next check in {0} s.','Právě to zkouším.':'Checking now.',
'Už zase odpovídá. Než Studio začne pracovat, musí {0} min vydržet bez chyby, zatím {1}.':'It answers again. It has to hold for {0} min without an error before Studio starts working, so far {1}.',
'Zkusit teď':'Check now','Pokračovat i tak':'Go on anyway','Monument od {0} do {1} nefungoval, teď je zase v pořádku.':'The Monument was not working from {0} to {1}, now it is fine again.',
'Hlídač Monumentu':'Monument watchdog','Když Monument přestane odpovídat nebo nevidí svůj disk, Studio se ho přestane ptát, občas ho šetrně zkusí a pokračuje, až je opravdu v pořádku.':'When the Monument stops answering or cannot see its disk, Studio stops asking it, checks it gently now and then and goes on once it is really fine.',
'Upozornit mě i ve Windows':'Notify me in Windows too','Vyzkoušet upozornění':'Try the notification','Monument teď odpovídá.':'The Monument is answering now.',
'Výpadky':'Outages','Zatím žádný výpadek.':'No outage so far.','Zobrazit všechny':'Show all','ještě trvá':'still going on',
'neodpovídal':'did not answer','nebyl v síti':'was off the network','neviděl disk':'did not see its disk','pokračováno ručně':'continued by hand','při ověřování znovu přestal odpovídat: {0}×':'stopped again while being checked: {0}×',
'Poslední odpověď před výpadkem':'Last answer before the outage','Studio předtím běželo':'Studio had been running for','Co Studio dělalo':'What Studio was doing','Přibylo v Monumentu':'Added to the Monument',
'{0} souborů, {1}':'{0} files, {1}','Dotazy před výpadkem':'Requests before the outage','Zůstalo bez odpovědi':'Left without an answer','Průběh':'Course','Hodiny zařízení':'Clock of the device','Důvod':'Reason','nic':'nothing',
'Vše se týká posledních 10 minut před výpadkem.':'Everything covers the last 10 minutes before the outage.','jdou jinak o {0}':'off by {0}','bez odpovědi {0}':'unanswered: {0}',
'synchronizace':'synchronization','indexování pro hledání':'content search indexing','záloha z počítače':'PC backup','komprese videí':'video compression','otáčení fotek':'turning photos','zápis do souborů':'writing into files','kopírování ke mně':'copying to me','export':'export',
'není v síti':'not on the network','odmítá spojení':'refuses connections','přijme spojení, ale nenaváže šifrování':'accepts connections but never finishes the TLS handshake','po navázání spojení mlčí':'silent after connecting','hlásí chybu (HTTP 5xx)':'reports an error (HTTP 5xx)','odpovídá jen na lehký dotaz':'answers only the light request','odpovídá, ale soubory nepošle':'answers but sends no files','nevidí disk':'cannot see its disk','odpovídá':'answers','v pořádku':'fine'});
(()=>{
const WORKS={sync:'synchronizace',index:'indexování pro hledání',backup:'záloha z počítače',compress:'komprese videí',turn:'otáčení fotek',fix:'zápis do souborů',copy:'kopírování ke mně',export:'export'};
const STAGES={network:'není v síti',refused:'odmítá spojení',tls:'přijme spojení, ale nenaváže šifrování',http:'po navázání spojení mlčí',error:'hlásí chybu (HTTP 5xx)',answers:'odpovídá jen na lehký dotaz',read:'odpovídá, ale soubory nepošle',storage:'nevidí disk',ok:'odpovídá',well:'v pořádku',forced:'pokračováno ručně'};
const HEAD={silent:'Monument od {0} neodpovídá.',network:'Monument od {0} není v síti.',storage:'Monument od {0} nevidí svůj disk.'};
const KIND={silent:'neodpovídal',network:'nebyl v síti',storage:'neviděl disk'};
const day=s=>new Date(s*1000).toLocaleString(LOC,{day:'numeric',month:'numeric',hour:'numeric',minute:'2-digit'});
const clock=s=>new Date(s*1000).toLocaleTimeString(LOC,{hour:'numeric',minute:'2-digit',second:'2-digit'});
const when=s=>new Date(s*1000).toDateString()===new Date().toDateString()?new Date(s*1000).toLocaleTimeString(LOC,{hour:'numeric',minute:'2-digit'}):day(s);
const lasted=s=>s<90?tf('{0} s',num(s)):s<5400?tf('{0} min',num(Math.round(s/60))):tf('{0} h',num(Math.round(s/360)/10));
const act=body=>api('/api/guard',body);
let drawn='',shape='';
window.guardSeen=g=>{
  const n=$('#guardNote'),key=JSON.stringify([g,LANG]);if(key===drawn)return;drawn=key;
  if(!g){n.hidden=true;shape='';return;}
  const run=(body,b)=>()=>{b().disabled=true;act(body).then(()=>setTimeout(()=>{b().disabled=false;poll();},1500),fail);};
  const btn=(label,body,cls)=>{const b=button(t(label),run(body,()=>b),cls);return b;};
  const now=LANG+g.state+g.kind+g.since,put=text=>{if(now===shape&&n.firstChild)n.firstChild.nodeValue=text;else{n.textContent=text;shape=now;return true;}};
  n.hidden=false;n.className='note'+(g.state==='ok'?'':' err');
  if(g.state==='ok'){
    if(!put(tf('Monument od {0} do {1} nefungoval, teď je zase v pořádku.',when(g.since),when(g.end))+' '))return;
    n.append(button(t('Podrobnosti'),async()=>{try{const G=await act({do:'seen'});poll();detail(G.events[0]);}catch(e){fail(e);}}),' ',btn('Zavřít',{do:'seen'},'ghost'));return;
  }
  const s=[tf(HEAD[g.kind],when(g.since)),t('Všechno, co s ním Studio dělá, je pozastavené a bude pokračovat samo.')];
  if(g.kind==='storage')s.push(t('Nic do něj teď nenahrávej, ani z mobilu.'));
  if(g.kind==='network')s.push(t('Možná je vypnutý, nebo tenhle počítač není v domácí síti.'));
  s.push(g.state==='check'?tf('Už zase odpovídá. Než Studio začne pracovat, musí {0} min vydržet bez chyby, zatím {1}.',num(Math.round(g.need/60)),lasted(g.good)):g.next?tf('Další zkouška za {0} s.',num(g.next)):t('Právě to zkouším.'));
  if(!put(s.join(' ')+' '))return;
  if(g.state==='down')n.append(btn('Zkusit teď',{do:'check'}),' ');
  n.append(btn('Pokračovat i tak',{do:'force'},'ghost'));
};
function title(e){return day(e.start)+' · '+t(KIND[e.kind])+' · '+(e.end?lasted(e.end-e.start):t('ještě trvá'));}
function detail(e){
  const b=e.before,row=(k,v)=>v?`<dt class="muted" style="margin-top:10px">${esc(t(k))}</dt><dd style="margin:0;overflow-wrap:anywhere">${v}</dd>`:'';
  const came=e.arrived&&e.arrived[0]?tf('{0} souborů, {1}',num(e.arrived[0]),bytes(e.arrived[1])):t('nic');
  openDlg(`<h2>${esc(title(e))}</h2><p class="muted" style="margin:0">${t('Vše se týká posledních 10 minut před výpadkem.')}</p><dl style="margin:0">`+
    row('Důvod',esc(e.why||''))+row('Poslední odpověď před výpadkem',e.last_ok?clock(e.last_ok):'')+row('Studio předtím běželo',lasted(Math.max(0,b.uptime)))+
    row('Co Studio dělalo',esc(b.works.map(w=>t(WORKS[w]||w)).join(', ')||t('nic')))+row('Přibylo v Monumentu',esc(came))+
    row('Dotazy před výpadkem',b.calls.map(([w,n,bad,size])=>esc(`${num(n)}× ${w}`+(size?`, ${bytes(size)}`:'')+(bad?', '+tf('bez odpovědi {0}',num(bad)):''))).join('<br>'))+
    row('Zůstalo bez odpovědi',b.open.map(([w,s])=>esc(`${w} (${lasted(s)})`)).join('<br>'))+
    row('Hodiny zařízení',e.clock!=null&&Math.abs(e.clock)>120?esc(tf('jdou jinak o {0}',lasted(Math.abs(e.clock)))):'')+
    row('Průběh',e.stages.map(([at,s])=>esc(clock(at)+' '+t(STAGES[s]||s))).join('<br>')+(e.relapses?'<br>'+esc(tf('při ověřování znovu přestal odpovídat: {0}×',num(e.relapses))):''))+
    `</dl><div class="btns"><button data-close>${t('Zavřít')}</button></div>`);
  dlg.scrollTop=0;
}
/* ---- nastaveni ---- */
const plain=settingsPage;
settingsPage=()=>{plain();const c=document.createElement('div');c.className='card';c.id='gdCard';$('#page').append(c);card(5);};
async function card(most){
  let G;try{G=await api('/api/guard');}catch(e){return;}
  const c=$('#gdCard');if(!c||ROUTE.v!=='settings')return;
  const g=G.now&&G.now.state!=='ok'?G.now:null;
  c.innerHTML=`<h2>${t('Hlídač Monumentu')}</h2><p class="muted" style="margin:0 0 12px">${t('Když Monument přestane odpovídat nebo nevidí svůj disk, Studio se ho přestane ptát, občas ho šetrně zkusí a pokračuje, až je opravdu v pořádku.')}</p>
${G.windows?`<div class="row" style="margin-bottom:12px"><label class="row"><input type="checkbox" id="gdTell" ${G.notify?'checked':''}>${t('Upozornit mě i ve Windows')}</label><button id="gdTry">${t('Vyzkoušet upozornění')}</button></div>`:''}
<p style="margin:0 0 12px">${g?esc(tf(HEAD[g.kind],when(g.since))):G.events.length?'':t('Zatím žádný výpadek.')}</p>${G.events.length?`<h3 style="margin:0 0 6px;font-size:14px">${t('Výpadky')}</h3>`:''}<div id="gdList" style="display:flex;flex-direction:column;gap:6px;align-items:flex-start"></div>`;
  for(const e of G.events.slice(0,most)){const b=button(title(e),()=>detail(e));b.style.cssText='white-space:normal;text-align:left';$('#gdList').append(b);}
  if(G.events.length>most)$('#gdList').append(button(t('Zobrazit všechny'),()=>card(1e9),'ghost'));
  if($('#gdTell')){$('#gdTell').onchange=x=>act({do:'notify',on:x.target.checked}).catch(fail);$('#gdTry').onclick=()=>act({do:'test'}).catch(fail);}
}
if(ROUTE.v==='settings')render();
})();
"""
