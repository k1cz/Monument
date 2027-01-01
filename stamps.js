/* Razitka ve fotkach: tlacitko Najit razitko v gume a prochazeni nalezenych fotek z Uklidu. Navazuje na photo_edit.js.
   Server vrati hotove tahy gumy, takze jdou opravit i vratit stejne jako rucne zacmarane. */
Object.assign(EN,{
'Razítka ve fotkách':'Stamps in photos','Najít razítko':'Find the stamp','Hledám razítko':'Looking for a stamp',
'Našel jsem: {0}. Zkontroluj červené místo a klikni na Vymazat.':'Found: {0}. Check the red area and click Erase.',
'Na fotce je vodoznak, který nejspíš chrání cizí práci. Ten nenabízím.':'The photo has a watermark that probably protects someone else\'s work. I do not offer to erase it.',
'Je tu jen popisek, že obrázek upravila AI. Ten nechávám být.':'There is only a label saying the picture was made with AI. I leave that alone.',
'Razítko telefonu ani datum jsem nenašel.':'No phone stamp or date found.',
'Datum na fotce':'Date in the photo','Monument správné datum téhle fotky nezná. Můžeš ho vzít z obrázku.':'The Monument does not know the right date of this photo. You can take it from the picture.',
'Použít {0}':'Use {0}','Datum je opravené: {0}':'The date is fixed: {0}',
'Uložit kopii a další':'Save the copy and go on','Uložit kopii':'Save the copy','Není to razítko':'This is not a stamp','{0} z {1}. Originál zůstane beze změny.':'{0} of {1}. The original stays as it is.',
'Hotovo, další fotka s razítkem nečeká.':'Done, no other photo with a stamp is waiting.','Kopie je uložená. Chystám další fotku.':'The copy is saved. Preparing the next photo.',
'Název telefonu, datum nebo popisek aplikace, které na fotku přidal telefon. Vodoznaky fotografů a fotobank tu nejsou.':'A phone name, a date or an app label that the phone added to the photo. Watermarks of photographers and photo banks are not here.',
'Tyhle fotky už mají kopii bez razítka. Originály tu zůstávají, když je nechceš, můžeš je dát do koše.':'These photos already have a copy without the stamp. The originals are still here, move them to the trash if you do not want them.',
'Projít po jedné ({0})':'Go through one by one ({0})','Ukázat hotové ({0})':'Show finished ({0})','Zpátky na čekající ({0})':'Back to the waiting ones ({0})',
'Text ještě není přečtený u {0} fotek, mezi nimi razítka zatím nehledám.':'The text of {0} photos has not been read yet, stamps among them are not found so far.',
'Žádná fotka s razítkem nečeká.':'No photo with a stamp is waiting.','Zatím tu nic není.':'Nothing here yet.',
});
const stampSay=(id,what)=>api('/api/stamps',{id,do:what}).catch(fail);
const stampDay=([s,timed])=>new Date(s*1000).toLocaleString(LOC,{timeZone:'UTC',dateStyle:'medium',...(timed?{timeStyle:'short'}:{})});
/* najde razitko a zacmara ho; vraci true, kdyz je co mazat */
async function edStamps(E){
  const ok=await edCompute(E,'stamps',{after:edAfter(E)},'Hledám razítko',async s=>{E.stamp=s.stamps;E.rubs.push(...s.stamps.strokes);if(E.rub)edRubPaint(E);});
  if(!ok||ED!==E)return false;
  const S=E.stamp,n=S.strokes.length;
  edSay(n?tf('Našel jsem: {0}. Zkontroluj červené místo a klikni na Vymazat.',S.texts.join(', ')):t(S.skip==='foreign'?'Na fotce je vodoznak, který nejspíš chrání cizí práci. Ten nenabízím.':S.skip==='ai'?'Je tu jen popisek, že obrázek upravila AI. Ten nechávám být.':'Razítko telefonu ani datum jsem nenašel.'),n?'ok':'');
  return n>0;
}
/* vypalene datum je u fotky bez spravneho data cenna informace, proto se nabidne, nez zmizi */
function edStampDate(E,box,off){
  const S=E.stamp;if(!S?.undated||!S.dates.length)return;
  box.innerHTML=`<h3>${t('Datum na fotce')}</h3><p>${t('Monument správné datum téhle fotky nezná. Můžeš ho vzít z obrázku.')}</p><p class="row"></p>`;
  for(const d of S.dates){const b=button(tf('Použít {0}',stampDay(d)),async()=>{
    b.disabled=true;
    try{await api('/api/dates',{do:'fix',id:E.it.id,mates:[],refs:[],s:d[0]});S.undated=false;if(ED===E){edPanel();edSay(tf('Datum je opravené: {0}',stampDay(d)),'ok');}refresh();}
    catch(e){b.disabled=false;if(ED===E)edSay(t(e.message),'bad');}
  });b.disabled=off;box.lastChild.append(b);}
}

/* ---- prochazeni po jedne: {ids, at}; razitko se najde a vymaze samo, uklada az clovek ---- */
async function stampOpen(ids,at){
  const old=ED;if(old){edRelease(old.job);rfForget(old);for(const n of ['first','mask','rub','ink'])PAINT?.drop(n);}
  const E=edNew({it:BYID.get(ids[at]),tab:'erase',walk:{ids,at}});edOpen(E);
  if(ED!==E||!await E.ready||ED!==E)return;
  if(E.ai!==false&&await edStamps(E)&&!(E.stamp.undated&&E.stamp.dates.length))await edErase(E);
}
function stampNext(E){
  const {ids,at}=E.walk,next=ids.findIndex((id,n)=>n>at&&BYID.has(id));
  if(next>=0)return stampOpen(ids,next);
  $('#ed').close();toast('Hotovo, další fotka s razítkem nečeká.');
}
function stampFoot(E,box,off){
  const {ids,at}=E.walk,busy=E.saving||E.cutting,last=at===ids.length-1;
  box.innerHTML=`<p>${E.rubs.length&&!busy?t('Máš začmárané místo, které ještě není vymazané. Klikni na Vymazat, nebo tahy zruš.'):tf('{0} z {1}. Originál zůstane beze změny.',num(at+1),num(ids.length))}</p><div class="row"></div>`;
  const add=(name,run,cls,dis)=>{const b=button(name,run,cls);b.disabled=dis;box.lastChild.append(b);};
  add(last?'Uložit kopii':'Uložit kopii a další',async()=>{await edGo(E,{to:'monument'});if(ED===E&&E.saved===edMark(E)){toast('Kopie je nahraná. V knihovně se objeví, až ji Monument zpracuje, může to trvat několik minut.');stampNext(E);}},'acc',off);
  add('Přeskočit',()=>stampNext(E),'',!!busy);
  add('Není to razítko',async()=>{await stampSay(E.it.id,'no');if(ED===E)stampNext(E);},'ghost',!!busy);
}
$('#ed').addEventListener('close',()=>{if(ROUTE.v==='cleanup'&&cleanTab()==='stamps')cleanLoad();});

/* ---- zalozka Uklidu ---- */
let stampDone=false;
window.stampList=()=>(stampDone?CLEAN.stamped:CLEAN.stamps)||[];
window.stampEmpty=()=>stampDone?'Zatím tu nic není.':'Žádná fotka s razítkem nečeká.';
window.stampFilt=(box,list)=>{
  const say=text=>{const p=document.createElement('div');p.className='muted';p.style.flexBasis='100%';p.textContent=text;box.append(p);};
  const live=l=>(l||[]).filter(i=>BYID.has(i)&&shown(BYID.get(i))),wait=live(CLEAN.stamps),done=live(CLEAN.stamped);
  say(t(stampDone?'Tyhle fotky už mají kopii bez razítka. Originály tu zůstávají, když je nechceš, můžeš je dát do koše.':'Název telefonu, datum nebo popisek aplikace, které na fotku přidal telefon. Vodoznaky fotografů a fotobank tu nejsou.'));
  if(CLEAN.unread)say(tf('Text ještě není přečtený u {0} fotek, mezi nimi razítka zatím nehledám.',num(CLEAN.unread)));
  if(!stampDone&&list.length)box.append(button(tf('Projít po jedné ({0})',num(list.length)),()=>stampOpen(list.map(i=>i.id),0),'acc'));
  if(done.length||stampDone)box.append(button(stampDone?tf('Zpátky na čekající ({0})',num(wait.length)):tf('Ukázat hotové ({0})',num(done.length)),()=>{stampDone=!stampDone;$('#photos').scrollTop=0;buildList();}));
};
