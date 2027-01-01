'use strict';
/* Okno Upravit: filtry, ladeni, orez, pozadi, guma, malovani, uprava textem a kolorovani; portrety jsou v portrait.js, preostreni portretu z telefonu v refocus.js. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce ($, t, tf, api, button...).
   Obrazek pocita graficka karta pres WebGL a nahled i ulozena kopie jdou stejnou cestou, takze vypadaji stejne.
   Dalsi nastroje se pridavaji do EDIT_TOOLS; vysledek AI, ktery meni samotnou fotku, staci predat do edBase(). */
Object.assign(EN,{
'Spojení se Studiem se přerušilo. Než to zkusíš znovu, podívej se, jestli se kopie neuložila.':'The connection to Studio was lost. Before trying again, check whether the copy was saved.',
'Upravit':'Edit','Úprava fotky':'Edit photo','Vzhled':'Look','Ořez':'Crop','Podržet a vidět původní':'Hold to see the original','Začít znovu':'Start over',
'Světlo':'Light','Kontrast':'Contrast','Světlá místa':'Highlights','Tmavá místa':'Shadows','Teplota barev':'Warmth','Sytost barev':'Saturation','Tmavé rohy':'Dark corners','Síla filtru':'Filter strength',
'Automaticky':'Auto','Nastaví světlo, kontrast a barvy podle fotky. Posuvníky pak můžeš doladit, dalším klepnutím se vrátí zpátky.':'Sets light, contrast and colors to suit the photo. You can fine-tune the sliders, another press puts them back.',
'Každá fotka se posoudí zvlášť. Co pak posuneš, přičte se všem.':'Each photo is judged by itself. What you then move is added to all of them.','Fotce nic nechybí, automatika nic nezměnila.':'Nothing to fix, Auto changed nothing.','Beze změny zůstalo: {0}, kopie by byla stejná.':'Left as they were: {0}, a copy would be the same.',
'Živý':'Vivid','Film':'Film','Teplý':'Warm','Studený':'Cool','Vybledlý':'Faded','Sépie':'Sepia','Černobílý':'Black and white','Dramatický':'Dramatic','Bez filtru':'No filter',
'Poměr stran':'Shape','Volný':'Free','Původní':'Original','Srovnat horizont':'Level the horizon','Dvojklik na posuvník ho vrátí na začátek.':'Double-click a slider to reset it.',
'Tažením za rohy fotku ořízneš, tažením uprostřed výřez posuneš.':'Drag the corners to crop, drag inside to move the crop.','Roh výřezu':'Crop corner','Výřez':'Crop area',
'Beze změny':'Unchanged','Rozmazat':'Blur','Barva':'Color','Jiná fotka':'Another photo','Jen postava (PNG)':'Cut-out only (PNG)','Rozmazání':'Blur strength','Barva pozadí':'Background color',
'AI najde na fotce popředí: lidi, zvířata nebo věci. Samotné popředí se nemění, jen to, co je za ním.':'AI finds the foreground: people, animals or things. The foreground itself does not change, only what is behind it.',
'Najít popředí':'Find the foreground','Hledám popředí':'Finding the foreground','Opravit výběr štětcem':'Correct the selection with a brush','Přidat do popředí':'Add to foreground','Ubrat z popředí':'Remove from foreground',
'Velikost štětce':'Brush size','Zpět o tah':'Undo stroke','Pozadí je teď červené. Maluj po fotce, kolečkem myši ji přiblížíš.':'The background is now red. Paint on the photo, zoom with the mouse wheel.',
'Vybrat z knihovny':'Choose from the library','Soubor z počítače':'File from this computer','Vybrat fotku na pozadí':'Choose a background photo','Zobrazit další':'Show more','Tenhle soubor nejde otevřít jako obrázek.':'This file cannot be opened as an image.',
'Uložit novou kopii':'Save a new copy','Fotka se vystřihla jako PNG s průhledným pozadím, uloží se do složky.':'The cut-out is a PNG with a transparent background, it is saved to a folder.',
'Uložit nové kopie ({0})':'Save new copies ({0})','Filtr a ladění se použijí na všechny vybrané fotky. Klikni dole na fotku a uvidíš ji.':'The filter and adjustments apply to all the selected photos. Click a photo below to see it.',
'Ukládám {0} z {1}':'Saving {0} of {1}','Uloženo {0} z {1}.':'Saved {0} of {1}.','Nepovedlo se: {0}':'Failed: {0}','Zastaveno po třech chybách za sebou.':'Stopped after three failures in a row.',
'Kopie jsou nahrané. V knihovně se objeví, až je Monument zpracuje, může to trvat několik minut.':'The copies are uploaded. They appear in the library once the Monument has processed them, which can take a few minutes.',
'Nejdřív něco uprav, kopie by byla stejná jako originál.':'Change something first, the copy would be the same as the original.',
'Stahuji originál ze zařízení, zatím vidíš menší náhled.':'Downloading the original from the device, this is a smaller preview for now.',
'Zavřít bez uložení?':'Close without saving?','Úpravy téhle fotky se zahodí.':'The changes to this photo will be lost.','Zahodit úpravy':'Discard changes',
'Tenhle prohlížeč neumí WebGL 2, bez kterého fotku upravit nejde.':'This browser does not support WebGL 2, which editing needs.','Obrázek se nepodařilo vytvořit':'The image could not be created',
'Fotka je na tenhle počítač moc velká, kopie bude mít delší stranu {0} bodů.':'The photo is too large for this computer, the longer side of the copy will be {0} pixels.',
'Fotka je upravená v mobilu (ořez, filtr). Tady se upravuje původní originál bez těch změn.':'The photo was edited on the phone (crop, filter). Here you edit the original without those changes.',
'Pozadí mění místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.':'The background is changed by the local AI on this computer\'s graphics card, the photo never leaves it. It is not installed here yet.',
'Upravit jde jen fotka z knihovny':'Only photos in the library can be edited','Surová data (DNG) Studio upravit neumí':'Studio cannot edit raw data (DNG)','Tenhle formát fotky neumím upravit':'This photo format cannot be edited',
'Fotky HEIC umí Studio upravit, až když je nainstalovaná místní AI':'Studio can edit HEIC photos only when the local AI is installed','Tahle úprava už tu není, otevři fotku znovu':'This edit is gone, open the photo again',
'Výpočet skončil předčasně':'The computation ended unexpectedly','Fotka se ještě stahuje':'The photo is still downloading','Obrázek ještě není hotový':'The image is not ready yet',
'Guma':'Eraser','Začmárej, co má zmizet: cizího člověka, drát nebo datum v rohu. Přemaluj to celé i s okrajem a stínem. Kolečkem myši fotku přiblížíš.':'Brush over what should disappear: a stranger, a wire or a date stamp in the corner. Cover all of it including its edge and shadow. Zoom with the mouse wheel.',
'AI místo domaluje podle okolí, co za vymazanou věcí opravdu bylo, nepozná. Mimo začmárané zůstane fotka, jaká je.':'AI fills the place in from its surroundings, it cannot know what was really behind. Outside the brushed area the photo stays as it is.',
'Na grafické kartě bylo málo volné paměti, proto má výsledek méně detailů než obvykle.':'The graphics card was short of free memory, so the result has less detail than usual.','Vymazat':'Erase','Vrátit poslední úpravu AI':'Undo the last AI edit','Mažu':'Erasing','Zrušit tahy':'Clear strokes','Vymazáno. Můžeš začmárat další místo, nebo mazání vrátit.':'Erased. You can brush over another place or undo it.',
'Text':'Text','Co se má na fotce změnit?':'What should change in the photo?','Třeba: udělej z toho zimu':'For example: make it winter','Nechat lidi a popředí, jak jsou':'Keep people and the foreground as they are','Překreslit':'Redraw','Překresluju':'Redrawing',
'Změní se jen okolí. Vypni to, když chceš styl na celou fotku nebo změnit i popředí.':'Only the surroundings change. Turn this off to restyle the whole picture or to change the foreground too.',
'AI překreslí celou fotku i s obličeji, lidé pak můžou vypadat trochu jinak.':'AI redraws the whole photo including faces, so people may look slightly different.',
'Hotovo. Když se to nepovedlo, vrať úpravu a zkus to znovu, pokaždé to vyjde trochu jinak.':'Done. If it did not turn out well, undo it and try again, each attempt comes out a little different.',
'Qwen je pomalejší, ale věrněji drží obličeje, když překresluješ celou fotku.':'Qwen is slower but keeps faces closer to the original when the whole photo is redrawn.',
'Licence modelu Qwen dovoluje jen výzkum a zkoušení, ne komerční použití. Jeho obrázky proto nepoužívej k výdělku.':'The license of the Qwen model allows only research and evaluation, not commercial use, so do not use its pictures to make money.',
'Fotka počítač neopustí. Poprvé se stáhne asi {0} GB.':'The photo never leaves this computer. The first use downloads about {0} GB.','Fotka počítač neopustí. Model už v počítači je.':'The photo never leaves this computer. The model is already here.',
'Barvy':'Colors','Kolorovat':'Colorize','Zkusit jiné barvy':'Try other colors','Koloruju':'Colorizing','Síla barev':'Color strength',
'AI dá staré černobílé fotce barvy. Hodí se i na zažloutlé a hnědé skeny.':'AI gives an old black and white photo colors. It works for yellowed and brown scans too.',
'Barvy si AI domýšlí, jaké byly ve skutečnosti, nepozná. Obličeje, oblečení a detaily zůstanou z původní fotky, přidá se jen barva.':'The colors are the AI\'s guess, it cannot know the real ones. Faces, clothes and details stay from the original photo, only color is added.',
'Barevná fotka by přišla o svoje skutečné barvy.':'A color photo would lose its real colors.',
'Fotka počítač neopustí. Používá stejný model jako Text, poprvé se stáhne (16 GB).':'The photo never leaves this computer. It uses the same model as Text, downloaded on first use (16 GB).',
'Hotovo. Když ti barvy nesedí, zkus jiné, pokaždé vyjdou trochu jinak.':'Done. If the colors do not look right, try others, each attempt comes out a little different.',
'Kolorování dělá místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.':'Colorizing is done by the local AI on this computer\'s graphics card, the photo never leaves it. It is not installed here yet.',
'Zima':'Winter','Podzim':'Autumn','Noc s hvězdami':'Starry night','Akvarel':'Watercolor','Komiks':'Comic','Olejomalba':'Oil painting',
'Udělej z toho zimu, všude leží sníh':'Make it winter with snow everywhere','Udělej z toho podzim s barevným listím':'Make it autumn with colorful leaves','Ať je noc a svítí hvězdy':'Make it night with bright stars','Převeď to na akvarel':'Turn it into a watercolor','Udělej z toho komiks':'Turn it into a comic','Převeď to na olejomalbu':'Turn it into an oil painting',
'Fotku překresluje místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.':'The photo is redrawn by the local AI on this computer\'s graphics card and never leaves it. It is not installed here yet.',
'Fotka počítač neopustí. Poprvé se stáhne model, má 16 GB. Jemné detaily překreslených míst budou měkčí než na originálu.':'The photo never leaves this computer. The first use downloads a 16 GB model. Redrawn areas have softer fine detail than the original.',
'Nejdřív napiš, co se má na fotce změnit':'First write what should change in the photo','Zadání je moc dlouhé, zkus ho zkrátit':'The instruction is too long, try to shorten it',
'Tohle neudělám: svlečené nebo sexuální obrázky lidí tenhle nástroj nevytváří':'I will not do this: this tool does not make undressed or sexual pictures of people',
'Tohle neudělám: na fotce je nejspíš dítě a oblečení dětí tenhle nástroj nemění':'I will not do this: there is probably a child in the photo and this tool does not change children\'s clothes',
'Lidé na fotce jsou málo oblečení, překreslit je neumím. Zapni Nechat lidi a popředí, jak jsou.':'The people in the photo wear very little, I cannot redraw them. Turn on Keep people and the foreground as they are.',
'Model se nepodařilo stáhnout z internetu. Zkus to znovu, naváže se tam, kde to skončilo.':'The model could not be downloaded. Try again, it continues where it stopped.','Výpočet se nepovedl, zkus to znovu':'The calculation failed, try again',
'Máš začmárané místo, které ještě není vymazané. Klikni na Vymazat, nebo tahy zruš.':'You have a brushed area that is not erased yet. Click Erase, or clear the strokes.',
'Mazání dělá místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.':'Erasing is done by the local AI on this computer\'s graphics card, the photo never leaves it. It is not installed here yet.',
'Malování':'Paint','Malovat':'Paint','Gumovat malbu':'Erase paint','Smazat malbu':'Clear the painting','Barva štětce':'Brush color','Jiná barva':'Another color',
'Maluj myší přímo po fotce, kolečkem ji přiblížíš. Malba se uloží do nové kopie tak, jak ji vidíš.':'Paint on the photo with the mouse, zoom with the wheel. The painting is saved into the new copy just as you see it.',
'Udělat z malby skutečnou věc':'Turn the painting into a real thing','Co jsi namaloval?':'What did you paint?','Třeba: dřevěná loďka':'For example: a wooden boat','Proměnit':'Make it real','Zkusit jinou verzi':'Try another version','Proměňuju malbu':'Making it real',
'Stačí hrubý tvar ve správné velikosti a barvě. AI ho nahradí skutečnou věcí, která sedí do fotky. Slovy to povedeš přesněji, ale psát nic nemusíš.':'A rough shape of the right size and color is enough. AI replaces it with a real thing that fits the photo. Words make it more precise, but you can leave them out.',
'Změní se jen malba a její nejbližší okolí. Fotka počítač neopustí. Používá stejný model jako Text, poprvé se stáhne (16 GB).':'Only the painting and its close surroundings change. The photo never leaves this computer. It uses the same model as Text, downloaded on first use (16 GB).',
'Hotovo. Když se to nepovedlo, zkus jinou verzi, nebo úpravu vrať a malbu oprav.':'Done. If it did not turn out well, try another version, or undo it and correct the painting.',
'Proměnu dělá místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.':'This is done by the local AI on this computer\'s graphics card, the photo never leaves it. It is not installed here yet.',
'Nejdřív něco namaluj':'Paint something first','Napiš, co jsi namaloval. Na fotce je nejspíš dítě a bez popisu to neudělám.':'Write what you painted. There is probably a child in the photo and I will not do this without a description.',
'Lidé v místě malby jsou málo oblečení, tady to proměnit neumím.':'The people around the painting wear very little, I cannot do it here.',
'Nejdřív začmárej, co má zmizet':'First brush over what should disappear','Začmárané je skoro všechno, není podle čeho domalovat zbytek':'Almost everything is brushed over, there is nothing left to fill it in from',
'Počkej, až doběhne předchozí výpočet':'Wait until the previous computation finishes',
});
const INKS=[['#ffffff','Bílá'],['#111111','Černá'],['#8a8d95','Šedá'],['#e53935','Červená'],['#fb8c00','Oranžová'],['#fdd835','Žlutá'],['#43a047','Zelená'],['#1e88e5','Modrá'],['#8e24aa','Fialová'],['#f48fb1','Růžová'],['#6d4c41','Hnědá'],['#e0ac84','Tělová']];
Object.assign(EN,{'Bílá':'White','Černá':'Black','Šedá':'Gray','Červená':'Red','Oranžová':'Orange','Žlutá':'Yellow','Zelená':'Green','Modrá':'Blue','Fialová':'Purple','Růžová':'Pink','Hnědá':'Brown','Tělová':'Skin tone'});
ICON.sliders='<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2.200"/><circle cx="9" cy="17" r="2.200"/>';
document.head.insertAdjacentHTML('beforeend',`<style>
#ed{width:100vw;height:100dvh;max-width:none;max-height:none;border:0;border-radius:0;padding:0;background:#08090c}
#ed[open]{display:flex;flex-direction:column}
#ed .vbody{overflow:hidden;flex-direction:row}
.edl{flex:1;display:flex;flex-direction:column;min-width:0;min-height:0}
#eStage{flex:1;position:relative;min-height:0;overflow:hidden;touch-action:none;user-select:none}
#eStage canvas{position:absolute;display:block}
#eStage.clear canvas{background:repeating-conic-gradient(#8a8d95 0 25%,#c4c6cc 0 50%) 0 0/22px 22px}
#eStage.brush{cursor:crosshair}
#eCrop{position:absolute;box-shadow:0 0 0 4000px #000a;cursor:move;padding:0;border:0;border-radius:0;outline:1px solid #fff;outline-offset:0;background:linear-gradient(#fff7,#fff7) 33.33% 0/1px 100% no-repeat,linear-gradient(#fff7,#fff7) 66.66% 0/1px 100% no-repeat,linear-gradient(#fff7,#fff7) 0 33.33%/100% 1px no-repeat,linear-gradient(#fff7,#fff7) 0 66.66%/100% 1px no-repeat}
#eCrop:hover{background-color:transparent}
.eH{position:absolute;width:26px;height:26px;margin:-13px;padding:0;border-radius:50%;border:2px solid #fff;background:#0009;touch-action:none}
#eDot{position:absolute;border:1.5px solid #fff;border-radius:50%;box-shadow:0 0 0 1px #000;pointer-events:none;transform:translate(-50%,-50%)}
.edp{width:330px;flex:none;display:flex;flex-direction:column;background:var(--panel);border-left:1px solid var(--line);padding:14px 16px}
#ePanel{flex:1;min-height:0;overflow:auto;margin-right:-10px;padding-right:10px}#eSave{border-top:1px solid var(--line);margin-top:8px}#eSave h3{margin-top:12px}
.edp h3{margin:16px 0 8px;font-size:13px}.edp p{margin:8px 0;color:var(--dim)}
#eTabs{display:flex;flex-wrap:wrap;gap:4px;margin-bottom:12px}#eTabs button{flex:1 1 auto;padding-left:5px;padding-right:5px;font-size:13px}#eWords{width:100%;box-sizing:border-box;resize:vertical;margin:6px 0;padding:8px;font:inherit;color:inherit;background:transparent;border:1px solid var(--line);border-radius:8px}#ePanel .opts+.row{margin-top:12px}#eThing{width:100%;box-sizing:border-box;margin:6px 0}#eInks{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0;align-items:center}#eInks button{width:30px;height:30px;padding:0;border-radius:50%;border:2px solid var(--line)}#eInks button.on{box-shadow:0 0 0 2px var(--panel),0 0 0 4px var(--acc)}#eInks input{width:44px;height:32px;padding:2px}#eTabs button.on{border-color:var(--acc);color:var(--acc)}
.eS{display:grid;grid-template-columns:1fr auto;gap:0 8px;margin:9px 0;font-size:13px}.eS input{grid-column:1/3;padding:0;accent-color:var(--acc)}.eS output{color:var(--dim);font-variant-numeric:tabular-nums}
#eAuto{width:100%}#eAuto.on{border-color:var(--acc);color:var(--acc)}
#eLooks{display:grid;grid-template-columns:repeat(3,1fr);gap:7px}
#eLooks button{padding:0 0 4px;overflow:hidden;font-size:12px;white-space:normal;display:block}#eLooks button.on{border-color:var(--acc);color:var(--acc)}
#eLooks canvas{display:block;width:100%;height:62px;object-fit:cover;margin-bottom:3px}
#eStrip{display:flex;gap:5px;overflow-x:auto;padding:8px 12px;border-top:1px solid var(--line);background:var(--panel)}
#eStrip button{padding:0;border:2px solid transparent;border-radius:6px;overflow:hidden;flex:none;width:76px;height:58px}#eStrip button.on{border-color:var(--acc)}
#eStrip img{width:100%;height:100%;object-fit:cover;display:block}
#eMsg.bad{color:#ffc4ca}#eMsg.ok{color:var(--ok)}
#eGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:5px;height:52vh;overflow:auto;align-content:start}
#eGrid button{padding:0;border:0;border-radius:5px;overflow:hidden;height:84px}#eGrid img{width:100%;height:100%;object-fit:cover;display:block}
@media(max-width:760px){#ed .vbody{flex-direction:column}.edp{width:auto;height:46%;border-left:0;border-top:1px solid var(--line)}}
</style>`);
document.body.insertAdjacentHTML('beforeend',`<dialog id="ed" aria-label="Úprava fotky">
<div class="vtop"><button class="ghost" id="eClose">✕ Zavřít</button><b id="eTitle">Úprava fotky</b><span class="sp"></span><button class="ghost" id="eOld">Podržet a vidět původní</button><button class="ghost" id="eReset">Začít znovu</button></div>
<div class="vbody"><div class="edl"><div id="eStage"><canvas></canvas></div><div id="eStrip" hidden></div></div>
<div class="edp"><div id="eTabs"></div><div id="ePanel"></div><div id="eRun" hidden><p id="ePhase" role="status"></p><div class="bar"><i></i></div><button id="eStop">Zastavit</button></div><p id="eMsg" role="status"></p><div id="eSave"></div></div></div></dialog>`);

/* ======================= filtry ======================= */
/* con kontrast, sat sytost, fade zvednuta cerna, warm teplota, lo/hi zabarveni stinu a svetel, gray cernobila, grain zrno, vig tmave rohy */
const LOOKS=[['','Bez filtru',{}],
  ['vivid','Živý',{con:.35,sat:.45}],
  ['film','Film',{con:.2,sat:-.12,fade:.05,lo:[-.012,.008,.03],hi:[.035,.012,-.035],grain:.035}],
  ['warm','Teplý',{con:.1,sat:.1,warm:.55,hi:[.02,.005,-.02]}],
  ['cool','Studený',{con:.12,sat:-.08,warm:-.5,lo:[-.01,0,.025]}],
  ['faded','Vybledlý',{con:-.15,sat:-.35,fade:.11,lo:[.02,0,.02],hi:[.02,.012,-.02]}],
  ['sepia','Sépie',{gray:1,con:.05,fade:.04,lo:[.045,.012,-.03],hi:[.045,.012,-.055]}],
  ['bw','Černobílý',{gray:1,con:.15}],
  ['drama','Dramatický',{gray:1,con:.75,grain:.05,vig:.4}]];
const LOOK=new Map(LOOKS.map(([k,,v])=>[k,v]));
const SLIDERS=[['light','Světlo'],['con','Kontrast'],['high','Světlá místa'],['dark','Tmavá místa'],['warm','Teplota barev'],['sat','Sytost barev'],['vig','Tmavé rohy']];
const plainTune=()=>({look:'',k:1,light:0,con:0,high:0,dark:0,warm:0,sat:0,vig:0});
const plainBack=()=>({mode:'',blur:45,color:'#ffffff',photo:null});

/* Automaticke nastaveni posuvniku podle fotky, bez AI. px = body RGBA (staci zmensenina kolem 256 bodu), vysledek je v dilcich posuvniku.
   Je schvalne mirne: vecer zustane vecerem, silne zabarveni (zapad slunce, svicky) se nesrovnava a barva pleti se do vyvazeni nepocita. */
function autoTune(px){
  const hist=new Float64Array(256);let n=0,chroma=0,seen=0,cast=0,plain=0;
  for(let i=0;i<px.length;i+=4){
    if(px[i+3]<250)continue;
    const r=px[i],g=px[i+1],b=px[i+2],l=(.299*r+.587*g+.114*b)/255,top=Math.max(r,g,b),c=top?(top-Math.min(r,g,b))/top:0;
    hist[Math.min(255,Math.round(l*255))]++;n++;
    if(l>.1){seen++;chroma+=c;}
    if(l>.2&&l<.95&&c<.22){plain++;cast+=Math.log(r/b);}   // temer sede body prozradi nadech
  }
  const none={light:0,con:0,high:0,dark:0,warm:0,sat:0};if(!n)return none;
  const at=q=>{let s=0;for(let i=0;i<256;i++){s+=hist[i];if(s>=q*n)return Math.max(i,1)/255;}return 1;},lim=(v,a,b)=>Math.min(b,Math.max(a,v));
  const p2=at(.02),p20=at(.2),mid=lim(at(.5),.02,.98),p90=at(.9),p98=at(.98);
  // tma s jasnymi svetly je vecer nebo jeviste, sera fotka bez jasnych mist je podexponovana
  const night=mid<.22&&p90<.55&&p98>.6;
  const light=mid>.45?lim((.6-mid)*.6,at(.7)>.95?0:-.12,0):lim(.4/.9*Math.log2(Math.log(mid)/Math.log(.45)),0,night?.12:p98<.7?.45:.32); // bile pozadi se nesmi zasedit
  const pow=2**(-.9*light),lo=p2**pow,hi=p98**pow;
  const dark=night?0:lim((.16-p20**pow)*2.2,0,.35)*lim((p90-.4)/.3,0,1);     // protisvetlo: tmave popredi, svetle pozadi
  const high=at(.75)>.95?0:-lim((at(.95)**pow-.88)*2.5,0,.25);
  const con=night?0:lim((.8-(hi-lo))*.8,0,.35);
  const color=seen?chroma/seen:0,gray=color<.04;
  const warm=gray||night||plain<.12*n?0:lim(-.5*cast/plain/.34,-.1,.15);
  const sat=gray||night?0:lim((.3-color)*.6,0,.12);
  const out={light,con,high,dark,warm,sat};
  for(const k in out){const v=Math.round(out[k]*100);out[k]=Math.abs(v)<3?0:v;}
  return out;
}

/* ======================= kresleni ======================= */
const ED_VS=`#version 300 es
in vec2 p;out vec2 v;void main(){v=p*.5+.5;gl_Position=vec4(p,0.,1.);}`;
const ED_HEAD=`#version 300 es
precision highp float;precision highp int;in vec2 v;out vec4 o;
uniform sampler2D img,mask;
`;
/* Popredi a pozadi se rozmazavaji kazde zvlast a jen z bodu, ktere k nim jiste patri; jinak by kolem postavy byla zare. */
const ED_PART=ED_HEAD+`uniform float want;
void main(){float m=texture(mask,v).r,w=smoothstep(.55,.98,want>.5?m:1.-m);vec3 c=pow(texture(img,v).rgb,vec3(2.2));o=vec4(c*w,w);}`;
/* Rozmazani kruhem jako u objektivu: body ve spirale, svetla dostanou vetsi vahu, aby z nich byla kolecka. */
const ED_BLUR=ED_HEAD+`uniform vec2 px;uniform float r,lod,glow;
void main(){vec4 s=vec4(0.);for(int i=0;i<128;i++){float f=float(i)+.5,a=f*2.39996323;
  vec4 c=textureLod(img,v+px*r*sqrt(f/128.)*vec2(cos(a),sin(a)),lod);
  float l=c.a>.001?dot(c.rgb,vec3(.3,.59,.11))/c.a:0.;s+=c*(1.+glow*smoothstep(.55,1.,l));}
  o=s.a>1e-4?vec4(s.rgb/s.a,min(1.,s.a/8.)):vec4(0.);}`;
const ED_FINAL=ED_HEAD+`uniform sampler2D wide,nearB,nearF,photo,ink;
uniform vec4 tile,frame,tune,tune2,look,look2;uniform vec3 lo,hi,color;uniform vec2 size,photoSize,outSize;uniform float angle,look3,k;uniform int back;uniform bool show,plain,inked;
float luma(vec3 c){return dot(c,vec3(.299,.587,.114));}
vec3 gam(vec3 c){return pow(max(c,0.),vec3(1./2.2));}
vec3 contrast(vec3 c,float a){return a>0.?mix(c,c*c*(3.-2.*c),a):mix(c,vec3(.5)+(c-.5)*.35,-a);}
vec3 warmth(vec3 c,float a){float l=luma(c);c*=vec3(1.+.16*a,1.+.02*a,1.-.18*a);float n=luma(c);return n>.0001?c*l/n:c;}
vec3 satur(vec3 c,float a){float l=luma(c),s=max(c.r,max(c.g,c.b))-min(c.r,min(c.g,c.b));return mix(vec3(l),c,1.+(a>0.?a*(1.2-s):a));}
float noise(vec2 q){return fract(sin(dot(floor(q),vec2(12.9898,78.233)))*43758.5453);}
vec3 toned(vec3 c,vec2 at){
  if(tune.x!=0.)c=pow(c,vec3(exp2(-tune.x*.9)));
  float l=luma(c);
  if(tune.w!=0.){float n=l*(1.+(tune.w>0.?1.6:.9)*tune.w*pow(1.-l,3.));c*=l>.0001?n/l:1.;l=n;}
  if(tune.z!=0.){float n=l+tune.z*.9*l*l*l*(1.-l);c*=l>.0001?n/l:1.;}
  c=clamp(c,0.,1.);
  if(tune2.x!=0.)c=warmth(c,tune2.x);
  if(tune.y!=0.)c=contrast(clamp(c,0.,1.),tune.y*.8);
  if(tune2.y!=0.)c=satur(c,tune2.y);
  c=clamp(c,0.,1.);
  vec3 d=c;float edge=length((at-.5)*vec2(1.,1.))*1.41421;
  if(look2.y>0.)d=vec3(luma(d));
  if(look.w!=0.)d=warmth(d,look.w);
  d=contrast(clamp(d,0.,1.),look.x);d=satur(d,look.y);
  l=luma(d);d+=lo*(1.-l)+hi*l;d=look.z+d*(1.-look.z);
  if(look2.x>0.){vec2 q=at*outSize*min(1.,1800./max(outSize.x,outSize.y));d+=(noise(q)+noise(q*.5+7.)-1.)*look2.x*(1.-abs(2.*l-1.)*.6);}
  d*=1.-look3*smoothstep(.35,1.,edge);
  c=mix(c,d,k);
  c*=1.-tune2.z*.9*smoothstep(.3,1.05,edge);
  return clamp(c,0.,1.);
}
void main(){
  vec2 at=tile.xy+vec2(v.x,1.-v.y)*tile.zw,q=frame.xy+(at-.5)*frame.zw;float s=sin(angle),t=cos(angle);
  vec2 uv=vec2(q.x*t+q.y*s,q.y*t-q.x*s)/size+.5;
  if(uv.x<-.0005||uv.y<-.0005||uv.x>1.0005||uv.y>1.0005){o=vec4(0.);return;}
  vec3 c=texture(img,uv).rgb;c=mix(c,vec3(luma(c)),look2.z);float m=1.;
  if(back>0||show)m=texture(mask,uv).r;
  float a=1.;
  if(back>0){
    if(back==2)c=mix(vec3(luma(c)),c,m);
    else{
      vec3 f=c;
      if(m>.004&&m<.996){ // na okraji (vlasy) je v bodu primichane stare pozadi, to se odecte
        vec4 F=texture(nearF,uv),B=texture(nearB,uv);
        if(F.a>.02&&B.a>.02){vec3 g=gam(F.rgb),b=gam(B.rgb);f=clamp(g+m*(c-m*g-(1.-m)*b),0.,1.);}
      }
      if(back==5){a=m;c=f;}
      else{
        vec3 b=color;
        if(back==1){vec4 w=texture(wide,uv);b=w.a>.0005?gam(w.rgb):c;}
        if(back==4){float r=outSize.x/outSize.y,p=photoSize.x/photoSize.y;b=texture(photo,(at-.5)*(r>p?vec2(1.,p/r):vec2(r/p,1.))+.5).rgb;}
        c=m>.996?c:mix(b,f,m);
      }
    }
  }
  if(!plain)c=toned(c,at);
  if(show)c=mix(mix(c,vec3(1.,.12,.16),.55),c,m);
  if(inked){vec4 p=texture(ink,uv);o=vec4(c*a*(1.-p.a)+p.rgb,a+p.a*(1.-a));return;}
  o=vec4(c*a,a);
}`;
const ED_BACKS={blur:1,gray:2,color:3,photo:4,cut:5};
let PAINT=null;
function painter(){
  if(PAINT)return PAINT;
  const cv=document.createElement('canvas'),gl=cv.getContext('webgl2',{alpha:true,preserveDrawingBuffer:true,antialias:false});
  if(!gl)throw new Error('Tenhle prohlížeč neumí WebGL 2, bez kterého fotku upravit nejde.');
  gl.getExtension('EXT_color_buffer_float');gl.getExtension('EXT_color_buffer_half_float');
  const prog=fs=>{const p=gl.createProgram();for(const [k,s] of [[gl.VERTEX_SHADER,ED_VS],[gl.FRAGMENT_SHADER,fs]]){const h=gl.createShader(k);gl.shaderSource(h,s);gl.compileShader(h);if(!gl.getShaderParameter(h,gl.COMPILE_STATUS))throw new Error('shader: '+gl.getShaderInfoLog(h));gl.attachShader(p,h);}
    gl.bindAttribLocation(p,0,'p');gl.linkProgram(p);if(!gl.getProgramParameter(p,gl.LINK_STATUS))throw new Error('shader: '+gl.getProgramInfoLog(p));const at=new Map();return {p,u:n=>{if(!at.has(n))at.set(n,gl.getUniformLocation(p,n));return at.get(n);}};};
  const P={cv,gl,max:Math.min(gl.getParameter(gl.MAX_TEXTURE_SIZE),16384),part:prog(ED_PART),blur:prog(ED_BLUR),final:prog(ED_FINAL),tex:{},key:''};
  gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,2,gl.FLOAT,false,0,0);
  const params=mip=>{gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,gl.CLAMP_TO_EDGE);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,gl.LINEAR);gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,mip?gl.LINEAR_MIPMAP_LINEAR:gl.LINEAR);};
  P.drop=name=>{const x=P.tex[name];if(x){gl.deleteTexture(x.t);if(x.f)gl.deleteFramebuffer(x.f);delete P.tex[name];}};
  P.load=(name,src,mip,ink)=>{P.drop(name);const t=gl.createTexture();gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,t);gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,!!ink);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA8,gl.RGBA,gl.UNSIGNED_BYTE,src);if(mip)gl.generateMipmap(gl.TEXTURE_2D);params(mip);P.tex[name]={t,w:src.width,h:src.height};if(!ink)P.key='';};
  P.space=wide=>{const s=wide?'display-p3':'srgb';if('unpackColorSpace' in gl){gl.unpackColorSpace=s;gl.drawingBufferColorSpace=s;}};
  const target=(name,w,h,mip)=>{
    P.drop(name);const t=gl.createTexture(),f=gl.createFramebuffer();gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,t);gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA16F,w,h,0,gl.RGBA,gl.HALF_FLOAT,null);params(mip);
    gl.bindFramebuffer(gl.FRAMEBUFFER,f);gl.framebufferTexture2D(gl.FRAMEBUFFER,gl.COLOR_ATTACHMENT0,gl.TEXTURE_2D,t,0);
    if(gl.checkFramebufferStatus(gl.FRAMEBUFFER)!==gl.FRAMEBUFFER_COMPLETE){gl.bindFramebuffer(gl.FRAMEBUFFER,null);throw new Error('Tenhle prohlížeč neumí WebGL 2, bez kterého fotku upravit nejde.');}
    gl.viewport(0,0,w,h);P.tex[name]={t,f,w,h};};
  const bind=(g,unit,uniform,name)=>{gl.activeTexture(gl.TEXTURE0+unit);gl.bindTexture(gl.TEXTURE_2D,P.tex[name]?.t||P.tex.none.t);gl.uniform1i(g.u(uniform),unit);};
  Object.assign(P,{prog,params,target,bind});           // pro zalozku Portret
  const dot=document.createElement('canvas');dot.width=dot.height=1;P.load('none',dot);
  /* rozmazane vrstvy; pocitaji se znovu, jen kdyz se zmeni fotka, maska nebo sila */
  P.layers=(back,ver)=>{
    const key=[ver,back.mode==='blur'?back.blur:-1].join();if(P.key===key)return;
    const s=P.tex.img,z=Math.min(1,1600/Math.max(s.w,s.h)),w=Math.max(1,Math.round(s.w*z)),h=Math.max(1,Math.round(s.h*z));
    for(const [name,want] of [['partB',0],['partF',1]]){target(name,w,h,true);const g=P.part;gl.useProgram(g.p);bind(g,0,'img','img');bind(g,1,'mask','mask');gl.uniform1f(g.u('want'),want);gl.drawArrays(gl.TRIANGLES,0,3);gl.activeTexture(gl.TEXTURE0);gl.bindTexture(gl.TEXTURE_2D,P.tex[name].t);gl.generateMipmap(gl.TEXTURE_2D);}
    const long=Math.max(w,h),run=(name,from,r,glow)=>{target(name,w,h);const g=P.blur;gl.useProgram(g.p);bind(g,0,'img',from);gl.uniform2f(g.u('px'),1/w,1/h);gl.uniform1f(g.u('r'),r);gl.uniform1f(g.u('lod'),Math.max(0,Math.log2(r/6)));gl.uniform1f(g.u('glow'),glow);gl.drawArrays(gl.TRIANGLES,0,3);};
    run('nearB','partB',long*.012,0);run('nearF','partF',long*.012,0);
    if(back.mode==='blur')run('wide','partB',long*(.003+.037*(back.blur/100)**1.5),3);else P.drop('wide');
    P.drop('partB');P.drop('partF');gl.bindFramebuffer(gl.FRAMEBUFFER,null);P.key=key;
  };
  /* vykresli cast (tile, v podilech) vysledku velkeho W x H bodu do platna ctx */
  P.draw=(ctx,W,H,S,tile=[0,0,1,1])=>{
    ptPaint(P,S.faces,!!S.faces);
    const back=S.mask?ED_BACKS[S.back.mode]||0:0,T=S.tune,L=LOOK.get(T.look)||{},g=P.final;
    if(back&&back!==2)P.layers(S.back,S.ver);
    const w=ctx.canvas.width,h=ctx.canvas.height,step=Math.min(2048,P.max);ctx.clearRect(0,0,w,h);
    for(let y=0;y<h;y+=step)for(let x=0;x<w;x+=step){
      const a=Math.min(step,w-x),b=Math.min(step,h-y);if(cv.width!==a||cv.height!==b){cv.width=a;cv.height=b;}
      gl.bindFramebuffer(gl.FRAMEBUFFER,null);gl.viewport(0,0,a,b);gl.useProgram(g.p);
      bind(g,0,'img',S.first?'first':'img');bind(g,1,'mask',S.rub?'rub':'mask');bind(g,2,'wide','wide');bind(g,3,'nearB','nearB');bind(g,4,'nearF','nearF');bind(g,5,'photo','photo');bind(g,6,'ink','ink');gl.uniform1i(g.u('inked'),S.ink&&P.tex.ink?1:0);
      gl.uniform4f(g.u('tile'),tile[0]+x/w*tile[2],tile[1]+y/h*tile[3],a/w*tile[2],b/h*tile[3]);
      gl.uniform4f(g.u('frame'),S.frame.cx,S.frame.cy,S.frame.w,S.frame.h);gl.uniform1f(g.u('angle'),S.angle*Math.PI/180);gl.uniform2f(g.u('size'),S.W,S.H);gl.uniform2f(g.u('outSize'),W,H);
      gl.uniform4f(g.u('tune'),T.light/100,T.con/100,T.high/100,T.dark/100);gl.uniform4f(g.u('tune2'),T.warm/100,T.sat/100,T.vig/100,0);
      gl.uniform4f(g.u('look'),L.con||0,L.sat||0,L.fade||0,L.warm||0);gl.uniform4f(g.u('look2'),L.grain||0,L.gray||0,1-(S.tint??100)/100,0);gl.uniform1f(g.u('look3'),L.vig||0);gl.uniform3f(g.u('lo'),...(L.lo||[0,0,0]));gl.uniform3f(g.u('hi'),...(L.hi||[0,0,0]));gl.uniform1f(g.u('k'),T.look?T.k:0);
      gl.uniform1i(g.u('back'),back);gl.uniform1i(g.u('show'),S.show&&(S.mask||S.rub)?1:0);gl.uniform1i(g.u('plain'),tuned(T)?0:1);
      const c=S.back.color;gl.uniform3f(g.u('color'),...[1,3,5].map(i=>parseInt(c.slice(i,i+2),16)/255));
      const ph=P.tex.photo;gl.uniform2f(g.u('photoSize'),ph?.w||1,ph?.h||1);
      gl.drawArrays(gl.TRIANGLES,0,3);ctx.drawImage(cv,0,0,a,b,x,y,a,b);
    }
  };
  P.free=()=>{for(const n of Object.keys(P.tex))if(n!=='none')P.drop(n);P.key='';cv.width=cv.height=1;};
  cv.addEventListener('webglcontextlost',()=>{if(PAINT===P)PAINT=null;if(ED)edSay(t('Obrázek se nepodařilo vytvořit'),'bad');});
  return PAINT=P;
}
const tuned=T=>!!T.look||SLIDERS.some(([k])=>T[k]);

/* ======================= stav ======================= */
let ED=null; // otevrena uprava; souradnice vyrezu jsou v bodech fotky od jejiho stredu, uz po srovnani horizontu
const edSay=(text,cls='')=>{$('#eMsg').textContent=text;$('#eMsg').className=cls;};
const edWait=ms=>new Promise(ok=>setTimeout(ok,ms));
const edClamp=(v,a,b)=>Math.min(b,Math.max(a,v));
const rad=E=>E.angle*Math.PI/180;
/* sedi cely vyrez uvnitr natocene fotky? */
function edInside(E,r){
  const s=Math.sin(rad(E)),c=Math.cos(rad(E)),e=.01+1e-6*E.W;
  return [[-1,-1],[1,-1],[-1,1],[1,1]].every(([a,b])=>{const x=r.cx+a*r.w/2,y=r.cy+b*r.h/2;return Math.abs(x*c+y*s)<=E.W/2+e&&Math.abs(y*c-x*s)<=E.H/2+e;});
}
/* nejvetsi vyrez uprostred s pomerem stran a */
function edBiggest(E,a=E.aspect||E.W/E.H){
  const s=Math.abs(Math.sin(rad(E))),c=Math.cos(rad(E)),h=Math.min(E.W/(a*c+s),E.H/(a*s+c));return {cx:0,cy:0,w:a*h,h};
}
function edShrink(E,from,to){ // co nejbliz k to, ale porad uvnitr; from uvnitr je
  if(edInside(E,to))return to;let a=0,b=1;const mix=k=>Object.fromEntries(['cx','cy','w','h'].map(n=>[n,from[n]+(to[n]-from[n])*k]));
  for(let i=0;i<18;i++){const m=(a+b)/2;edInside(E,mix(m))?a=m:b=m;}return mix(a);
}
const edWhole=E=>{const s=Math.abs(Math.sin(rad(E))),c=Math.cos(rad(E));return {cx:0,cy:0,w:E.W*c+E.H*s,h:E.W*s+E.H*c};};
const edCropped=E=>E.angle!==0||Math.abs(E.crop.w-E.W)>.5||Math.abs(E.crop.h-E.H)>.5;
const edChanged=E=>E.erased.length>0||!!E.focus||E.paint.some(q=>q.c)||!!E.faces?.some(f=>ptOn(f.v))||tuned(E.tune)||!!(E.many&&E.auto)||edCropped(E)||!!(E.mask&&E.back.mode&&(E.back.mode!=='photo'||E.back.photo));
const edScene=(E,more)=>({tune:E.tune,back:E.back.mode==='photo'&&!E.back.photo?{...E.back,mode:''}:E.back,mask:E.mask,ver:E.ver,frame:E.crop,angle:E.angle,W:E.W,H:E.H,show:false,tint:edTinted(E)?E.tint:100,ink:E.paint.length>0||!!E.inking,faces:E.faces,...more});
const edTinted=E=>E.erased.some(p=>p.color); // fotku obarvila AI, sila barev jde menit

/* ======================= nacteni fotky ======================= */
const edCanvas=(w,h,wide)=>{const cv=document.createElement('canvas');cv.width=w;cv.height=h;return [cv,cv.getContext('2d',{colorSpace:wide?'display-p3':'srgb'})];};
/* z orientace v souboru a otoceni v Monumentu udela rovnou fotku; moc velkou zmensi na to, co karta unese */
async function edDecode(blob,turn=0,wide=false){
  const im=await createImageBitmap(blob),k=Math.min(1,painter().max/Math.max(im.width,im.height));if(!turn&&k===1)return im;
  const w=Math.round(im.width*k),h=Math.round(im.height*k),[cv,g]=edCanvas(turn%180?h:w,turn%180?w:h,wide);
  g.imageSmoothingQuality='high';g.translate(cv.width/2,cv.height/2);g.rotate(turn*Math.PI/180);g.drawImage(im,-w/2,-h/2,w,h);im.close();return cv;
}
/* vymeni fotku pod upravami; vyrez a maska zustavaji na stejnem miste */
function edBase(E,src,wide){
  const P=painter(),whole=!E.crop||!edCropped(E),k=src.width/(E.W||src.width),same=E.W&&Math.abs(src.width/src.height-E.W/E.H)<.01*E.W/E.H;
  P.space(wide);P.load('img',src,true);E.wide=wide;E.ver++;E.W=src.width;E.H=src.height;
  if(same&&whole)E.crop=edBiggest(E); // nahled ma jine zaokrouhleni, cela fotka musi zustat cela
  else if(same){for(const n of ['cx','cy','w','h'])E.crop[n]*=k;if(!edInside(E,E.crop))E.crop=edShrink(E,edBiggest(E,E.crop.w/E.crop.h),E.crop);}else{E.angle=0;E.aspect=null;E.crop=edBiggest(E);}
  src.close?.();
}
/* Obrazek ze Studia nebo do nej. Kratky vypadek spojeni (mobil na Wi-Fi nebo VPN) se zkusi prekonat a zapise se do logu, jinak by po nem nezustala stopa. */
async function edFetch(path,body,tries=3){
  for(let n=1;;n++){
    let r,out;
    try{r=await fetch(path,body?{method:'POST',body}:undefined);out=r.ok&&!body?await r.blob():await r.json();}
    catch(e){
      pageLog(`${path.split('?')[0]} ${/kind=(\w+)/.exec(path)?.[1]||''} failed, try ${n} of ${tries}: ${e}`);if(n<tries){await edWait(700*n);continue;}
      throw new Error(tries>1?'Monument Studio neodpovídá. Běží ještě jeho okno?':'Spojení se Studiem se přerušilo. Než to zkusíš znovu, podívej se, jestli se kopie neuložila.');
    }
    if(REMOTE&&r.status===401)location.replace('/pair');
    if(!r.ok)throw new Error(out.error||tf('Chyba {0}',r.status));return out;
  }
}
const edImage=(job,kind)=>edFetch(`/api/edit_image?job=${job}&kind=${kind}`);
async function edFs(it){const r=await fetch(img(it.id,'fs'));if(!r.ok)throw new Error('Velký náhled se nepodařilo načíst.');return edDecode(await r.blob());}
/* otevre fotku na serveru a pocka na original; alive() = jeste o ni nekdo stoji */
async function edOriginal(id,alive,opened=()=>{}){
  const o=await api('/api/edit',{do:'open',id});opened(o);
  for(;;){
    if(!alive())return null;
    const s=await api('/api/edit_status?job='+o.job);
    if(s.load.phase==='error')throw new Error(s.load.error);
    if(s.load.phase==='done'){
      const src=await edDecode(await edImage(o.job,'source'),s.rotate,s.wide);return alive()?{job:o.job,src,wide:s.wide,edited:s.edited,depth:s.depth}:null;
    }
    await edWait(300);
  }
}
const edRelease=job=>job&&api('/api/edit',{do:'close',job}).catch(quiet);
async function edLoad(E,it){
  const turn=++E.turn,alive=()=>ED===E&&E.turn===turn;E.it=it;$('#eTitle').textContent=it.n||t('Úprava fotky');
  E.ready=null;
  const quick=edFs(it).then(src=>{if(alive()&&!E.full){edBase(E,src,false);if(E.many&&E.auto){edAuto(E);edPanel();}edDraw();edLooks();}},()=>{});
  if(E.many){await quick;if(alive()&&!E.W)edSay(t('Velký náhled se nepodařilo načíst.'),'bad');return;}
  edSay(t('Stahuji originál ze zařízení, zatím vidíš menší náhled.'));
  E.ready=edOriginal(it.id,alive,o=>{if(!alive())return edRelease(o.job);E.job=o.job;E.ai=o.ai;E.installer=o.installer;E.qwen=o.qwen;if(E.tab==='back')edPanel();}).then(o=>{
    if(!o)return false;E.full=true;E.depth=o.depth;edBase(E,o.src,o.wide);edDraw();edLooks();
    edSay(t(o.edited?'Fotka je upravená v mobilu (ořez, filtr). Tady se upravuje původní originál bez těch změn.':''));if(Math.max(E.W,E.H)===painter().max)edSay(tf('Fotka je na tenhle počítač moc velká, kopie bude mít delší stranu {0} bodů.',num(painter().max)));
    edPanel();edFoot();return true;
  },e=>{if(alive()){E.broken=true;edSay(t(e.message),'bad');edFoot();}return false;});
}

/* ======================= okno ======================= */
const edNew=o=>({turn:0,tab:'look',tune:plainTune(),back:plainBack(),angle:0,aspect:null,crop:null,W:0,H:0,ver:0,mask:null,strokes:[],rub:null,rubs:[],erased:[],paint:[],inks:null,inking:false,ink:'#e53935',thing:'',words:'',keep:true,tint:80,brush:null,brushSize:6,z:1,vx:.5,vy:.5,job:null,...o});
function edOpen(E){
  try{painter();}catch(e){return fail(e);}
  ED=E;$('#eStrip').hidden=!E.many;$('#eStrip').innerHTML='';$('#eRun').hidden=true;edSay('');
  if(E.many)E.many.forEach(it=>{const b=button('',()=>{if(E.saving)return;edPick(E,it);});b.dataset.id=it.id;b.setAttribute('aria-label',it.n||'');b.innerHTML=`<img alt="" loading="lazy" src="${img(it.id)}">`;$('#eStrip').append(b);});
  if(!$('#ed').open)$('#ed').showModal();edPanel();edFoot();edPick(E,E.many?E.many[0]:E.it);
}
function edPick(E,it){rfForget(E);E.depth=false;E.rf=null;E.rfFailed=false;E.erased=[];E.faces=null;E.face=0;E.ptFailed=false;E.rubs=[];E.rub=null;E.paint=[];E.inks=null;$('#eStrip').querySelectorAll('button').forEach(b=>b.classList.toggle('on',+b.dataset.id===it.id));E.W=0;E.crop=null;edSay('');edLoad(E,it);}
iconBtn($('#vEdit'),'sliders','Upravit').onclick=()=>edOpen(edNew({it:LIST[VP]}));$('#vEdit').title+=' (E)';
window.editMany=ids=>{const l=ids.map(i=>BYID.get(i)).filter(i=>i&&!i.v);if(l.length===1)edOpen(edNew({it:l[0]}));else if(l.length)edOpen(edNew({many:l}));};
function edLeave(){
  const E=ED;if(!E||E.saving)return;
  if(edOk(E)&&E.saved!==edMark(E))return ask(t('Zavřít bez uložení?'),t('Úpravy téhle fotky se zahodí.'),t('Zahodit úpravy'),()=>$('#ed').close(),true);
  $('#ed').close();
}
const edOk=E=>!!E.W&&edChanged(E);
const edMark=E=>JSON.stringify([E.auto?{look:E.tune.look,k:E.tune.k,vig:E.tune.vig,...E.auto.shift,auto:1}:E.tune,{...E.back,photo:!!E.back.photo},E.angle,E.many?0:E.crop,E.strokes.length,E.erased.map(p=>p.id),E.focus,E.tint,E.paint.length,(E.faces||[]).map(f=>f.v)]);
$('#eClose').onclick=edLeave;
$('#ed').addEventListener('cancel',e=>{if(e.target===$('#ed')){e.preventDefault();edLeave();}});
$('#ed').addEventListener('close',()=>{const E=ED;ED=null;if(E?.job)edRelease(E.job);PAINT?.free();$('#ePanel').innerHTML='';if(!$('#viewer').hidden)$('#vEdit').focus();});
$('#eReset').onclick=()=>{const E=ED;if(!E||E.saving||E.cutting||!E.W)return;const erased=E.erased.length;if(E.focus&&!erased){rfBack();E.ver++;}rfForget(E);Object.assign(E,{tint:80,rubs:[],erased:[],paint:[],tune:plainTune(),auto:null,angle:0,aspect:null,z:1,vx:.5,vy:.5,strokes:[]});E.back.mode='';E.brush=null;for(const f of E.faces||[])f.v=ptPlain();E.crop=edBiggest(E);if(E.mask)edMaskPaint(E);edRubPaint(E);edInkPaint(E);edPanel();edFoot();edDraw();edLooks();if(erased)edPatch(E).catch(e=>ED===E&&edSay(t(e.message),'bad'));};
{const b=$('#eOld'),set=on=>{if(ED&&ED.old!==on){ED.old=on;edDraw();}};b.onpointerdown=()=>set(true);b.onpointerup=b.onpointerleave=b.onpointercancel=b.onblur=()=>set(false);
b.onkeydown=e=>{if(e.key===' '||e.key==='Enter'){e.preventDefault();set(true);}};b.onkeyup=()=>set(false);}

/* ---- automaticke ladeni: auto.back = posuvniky pred nim, auto.base = co vyslo, auto.shift = co k tomu pridal clovek ---- */
function edAuto(E){ // spocita ho pro prave nactenou fotku, bez filtru a bez vymeneneho pozadi
  const a=E.auto;if(!a||!E.W)return;
  const z=Math.min(1,256/Math.max(E.crop.w,E.crop.h)),[cv,g]=edCanvas(Math.max(1,Math.round(E.crop.w*z)),Math.max(1,Math.round(E.crop.h*z)));
  painter().draw(g,cv.width,cv.height,edScene(E,{tune:plainTune(),back:plainBack(),ink:false}));
  a.base=autoTune(g.getImageData(0,0,cv.width,cv.height).data);
  for(const k in a.base)E.tune[k]=edClamp(a.base[k]+(a.shift[k]||0),-100,100);
}
function edAutoSet(E){
  if(!E.W)return;edSay('');
  if(E.auto){Object.assign(E.tune,E.auto.back);E.auto=null;}
  else{const back={};for(const [k] of SLIDERS)if(k!=='vig')back[k]=E.tune[k];E.auto={back,base:{},shift:{}};edAuto(E);
    if(!Object.values(E.auto.base).some(Boolean))edSay(t('Fotce nic nechybí, automatika nic nezměnila.'),'ok');}
  edPanel();edFoot();edDraw();$('#eAuto')?.focus();
}

/* ---- nahled ---- */
let edFrame=0;
function edDraw(){if(!edFrame)edFrame=requestAnimationFrame(()=>{edFrame=0;try{edPaint();}catch(e){if(ED)edSay(t(e.message),'bad');}});}
function edPaint(){
  const E=ED,s=$('#eStage'),cv=s.firstElementChild;if(!E||!E.W)return;
  const crop=E.tab==='crop'&&!E.old,f=crop?edWhole(E):E.crop,pad=crop?26:0,W=s.clientWidth-2*pad,H=s.clientHeight-2*pad;if(W<20||H<20)return;
  const k=Math.min(W/f.w,H/f.h),z=crop?1:E.z,w=Math.min(W,f.w*k*z),h=Math.min(H,f.h*k*z),tw=w/(f.w*k*z),th=h/(f.h*k*z);
  if(!crop){E.vx=edClamp(E.vx,tw/2,1-tw/2);E.vy=edClamp(E.vy,th/2,1-th/2);}
  const tile=crop?[0,0,1,1]:[E.vx-tw/2,E.vy-th/2,tw,th],d=Math.min(2,devicePixelRatio||1);
  // spocitat vic bodu, nez jich fotka ma, je zbytecne
  const q=Math.min(d,Math.max(1,E.W/(f.w*k*z)));
  const cw=Math.max(1,Math.round(w*q)),ch=Math.max(1,Math.round(h*q));if(cv.width!==cw||cv.height!==ch||cv.wide!==E.wide){cv.width=cw;cv.height=ch;}
  const x=(s.clientWidth-w)/2,y=(s.clientHeight-h)/2;Object.assign(cv.style,{left:x+'px',top:y+'px',width:w+'px',height:h+'px'});
  E.view={x,y,w,h,f,tile};
  const S=edScene(E,{frame:f,show:!!E.brush&&E.brush!=='ink'&&!E.old});if(E.tab==='erase'&&E.rub){S.rub=S.show=E.rubs.length>0||!!E.rubbing;}
  if(E.old||S.rub)S.back={...E.back,mode:''};if(E.old){S.tune=plainTune();S.first=!!painter().tex.first;S.tint=100;S.faces=null;S.rub=S.show=S.ink=false;}
  painter().draw(edCtx(cv,E.wide),f.w*k*z*q,f.h*k*z*q,S,tile);
  s.classList.toggle('clear',!E.old&&S.back.mode==='cut'&&!!E.mask&&!E.brush);s.classList.toggle('brush',!!E.brush);
  edCropBox();ptMark(E);rfMark(E);
}
function edCtx(cv,wide){ // barevny prostor platna jde zvolit jen jednou, pri zmene se platno vymeni
  if(cv.wide===undefined||cv.wide===wide){cv.wide=wide;return cv.getContext('2d',{colorSpace:wide?'display-p3':'srgb'});}
  const n=document.createElement('canvas');n.width=cv.width;n.height=cv.height;n.style.cssText=cv.style.cssText;n.wide=wide;cv.replaceWith(n);return n.getContext('2d',{colorSpace:wide?'display-p3':'srgb'});
}
new ResizeObserver(edDraw).observe($('#eStage'));
/* bod na obrazovce -> bod ve vysledku (od stredu fotky, po srovnani) */
function edAt(E,e){const r=$('#eStage').getBoundingClientRect(),V=E.view;return {x:V.f.cx+(V.tile[0]+(e.clientX-r.left-V.x)/V.w*V.tile[2]-.5)*V.f.w,y:V.f.cy+(V.tile[1]+(e.clientY-r.top-V.y)/V.h*V.tile[3]-.5)*V.f.h};}
const edSource=(E,p)=>{const s=Math.sin(rad(E)),c=Math.cos(rad(E));return {x:(p.x*c+p.y*s)/E.W+.5,y:(p.y*c-p.x*s)/E.H+.5};};

/* ---- orez ---- */
function edCropBox(){
  const E=ED,s=$('#eStage'),on=E.tab==='crop'&&!E.old&&E.crop;let b=$('#eCrop');
  if(!on){b?.remove();return;}
  if(!b){
    b=document.createElement('div');b.id='eCrop';b.tabIndex=0;b.setAttribute('role','group');b.setAttribute('aria-label',t('Výřez'));s.append(b);
    for(const [sx,sy] of [[-1,-1],[1,-1],[-1,1],[1,1]]){const h=document.createElement('button');h.className='eH';h.style.cssText=`left:${sx<0?0:100}%;top:${sy<0?0:100}%;cursor:${sx===sy?'nwse':'nesw'}-resize`;h.setAttribute('aria-label',t('Roh výřezu'));
      const size=(r,x,y)=>{const min=.04*Math.max(ED.W,ED.H),fx=r.cx-sx*r.w/2,fy=r.cy-sy*r.h/2;let w=Math.max(min,(x-fx)*sx),h=Math.max(min,(y-fy)*sy);const a=ED.aspect;if(a){w=Math.max(w,h*a);h=w/a;}return {cx:fx+sx*w/2,cy:fy+sy*h/2,w,h};};
      edDrag(h,(r,p,q)=>edShrink(ED,r,size(r,r.cx+sx*r.w/2+p.x-q.x,r.cy+sy*r.h/2+p.y-q.y)));
      h.onkeydown=e=>edNudge(e,(r,x,y)=>edShrink(ED,r,size(r,r.cx+sx*r.w/2+x,r.cy+sy*r.h/2+y)));b.append(h);}
    const move=(r,x,y)=>{let m={...r};for(const d of [{cx:r.cx+x},{cy:r.cy+y}])m=edShrink(ED,m,{...m,...d});return m;};
    edDrag(b,(r,p,q)=>move(r,p.x-q.x,p.y-q.y));b.onkeydown=e=>edNudge(e,move);
  }
  const V=E.view,c=E.crop,X=x=>V.x+((x-V.f.cx)/V.f.w+.5)*V.w,Y=y=>V.y+((y-V.f.cy)/V.f.h+.5)*V.h;
  Object.assign(b.style,{left:X(c.cx-c.w/2)+'px',top:Y(c.cy-c.h/2)+'px',width:c.w/V.f.w*V.w+'px',height:c.h/V.f.h*V.h+'px'});
}
function edDrag(el,to){
  el.onpointerdown=e=>{if(e.button||!ED||ED.saving)return;e.stopPropagation();e.preventDefault();el.focus();el.setPointerCapture(e.pointerId);const r={...ED.crop},q=edAt(ED,e);
    el.onpointermove=m=>{if(!ED)return;ED.crop=to(r,edAt(ED,m),q);ED.own=true;edCropBox();edInfo();};};
  el.onpointerup=el.onpointercancel=()=>{if(el.onpointermove){el.onpointermove=null;edFoot();}};
}
function edNudge(e,to){const d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];if(!d||ED.saving)return;e.preventDefault();e.stopPropagation();const k=.01*Math.max(ED.W,ED.H);ED.crop=to({...ED.crop},d[0]*k,d[1]*k);ED.own=true;edCropBox();edInfo();edFoot();}
function edInfo(){const x=$('#eSize');if(x&&ED?.crop)x.textContent=`${num(Math.round(ED.crop.w))} × ${num(Math.round(ED.crop.h))}`;}

/* ---- mys na fotce: stetec, posun a priblizeni ---- */
$('#eStage').onwheel=e=>{
  const E=ED;if(!E?.view||E.tab==='crop')return;e.preventDefault();
  const V=E.view,r=$('#eStage').getBoundingClientRect(),u=(e.clientX-r.left-V.x)/V.w,v=(e.clientY-r.top-V.y)/V.h,px=V.tile[0]+u*V.tile[2],py=V.tile[1]+v*V.tile[3],z=E.z;
  E.z=edClamp(E.z*2**(-e.deltaY/400),1,12);const k=z/E.z;E.vx=px+(E.vx-px)*k;E.vy=py+(E.vy-py)*k;edDraw();edDot(e);
};
$('#eStage').onpointerdown=e=>{
  const E=ED,s=$('#eStage');if(!E?.view||e.button||E.tab==='crop'||E.saving||E.cutting)return;s.setPointerCapture(e.pointerId);
  if(E.brush){
    const rub=E.brush==='rub',ink=E.brush==='ink',list=ink?E.paint:rub?E.rubs:E.strokes,m0=ink?E.inks:rub?E.rub:E.mask,up=ink?edInkUp:rub?edRubUp:edMaskUp;E.rubbing=rub;E.inking=ink;
    const q={...(ink?{c:E.ink}:{}),add:E.brush==='add',r:E.brushSize/100*Math.max(E.crop.w,E.crop.h)/2/E.z/Math.max(E.W,E.H),p:[]},put=m=>{for(const c of m.getCoalescedEvents?.()||[m]){const a=edSource(E,edAt(E,c));q.p.push([a.x,a.y]);}edStroke(m0,q,Math.max(0,q.p.length-1-(m.getCoalescedEvents?.().length||1)),rub||ink);up(E);};
    q.p.push(Object.values(edSource(E,edAt(E,e))));edStroke(m0,q,0,rub||ink);up(E);s.onpointermove=m=>{edDot(m);put(m);};s.onpointerup=s.onpointercancel=()=>{s.onpointermove=edDot;s.onpointerup=s.onpointercancel=null;E.rubbing=E.inking=false;if(ED!==E)return;list.push(q);if(rub||ink)edPanel();else if($('#eUndo'))$('#eUndo').disabled=false;edFoot();};return;
  }
  let x=e.clientX,y=e.clientY;s.onpointermove=m=>{const V=E.view;E.vx-=(m.clientX-x)/V.w*V.tile[2];E.vy-=(m.clientY-y)/V.h*V.tile[3];x=m.clientX;y=m.clientY;edDraw();};
  s.onpointercancel=()=>{s.onpointermove=edDot;s.onpointerup=s.onpointercancel=null;};s.onpointerup=u=>{s.onpointercancel();if(Math.hypot(u.clientX-e.clientX,u.clientY-e.clientY)<5&&ED===E){ptTap(E,u);rfTap(E,u);}};
};
function edDot(e){
  let d=$('#eDot');const E=ED,s=$('#eStage');if(!E?.brush||!E.view){d?.remove();return;}
  if(!d){d=document.createElement('div');d.id='eDot';s.append(d);}
  const r=s.getBoundingClientRect(),V=E.view,w=E.brushSize/100*Math.max(E.crop.w,E.crop.h)/E.z*V.w/(V.f.w*V.tile[2]);Object.assign(d.style,{left:e.clientX-r.left+'px',top:e.clientY-r.top+'px',width:w+'px',height:w+'px'});
}
$('#eStage').onpointermove=edDot;$('#eStage').onpointerleave=()=>$('#eDot')?.remove();

/* ---- maska popredi: co nasla AI a tahy stetcem pres ni ---- */
function edStroke(m,q,from,hard){ // hard = ostry okraj presne v sirce stetce (guma)
  const W=m.cv.width,H=m.cv.height,g=m.g,r=Math.max(.75,q.r*Math.max(W,H));g.save();g.lineCap=g.lineJoin='round';if(q.c==='')g.globalCompositeOperation='destination-out';g.strokeStyle=g.fillStyle=q.c||(q.add?'#fff':'#000');g.shadowColor=g.strokeStyle;g.shadowBlur=hard?0:r*.35;g.lineWidth=r*(hard?2:1.7);
  g.beginPath();const P=q.p.slice(from);g.moveTo(P[0][0]*W,P[0][1]*H);if(P.length===1)g.lineTo(P[0][0]*W+.01,P[0][1]*H);for(const [x,y] of P.slice(1))g.lineTo(x*W,y*H);g.stroke();g.restore();
}
function edMaskPaint(E){const m=E.mask;m.g.drawImage(m.ai,0,0);for(const q of E.strokes)edStroke(m,q,0);edMaskUp(E);}
function edMaskUp(E){painter().load('mask',E.mask.cv);E.ver++;edDraw();}
/* ---- guma: zacmarana mista (v E.rub cerne) a zaplaty, ktere na ne namalovala AI ---- */
function edRubPaint(E){
  if(!E.rub){const k=Math.min(1,2048/Math.max(E.W,E.H)),[cv,g]=edCanvas(Math.max(1,Math.round(E.W*k)),Math.max(1,Math.round(E.H*k)));E.rub={cv,g};}
  const m=E.rub;m.g.fillStyle='#fff';m.g.fillRect(0,0,m.cv.width,m.cv.height);for(const q of E.rubs)edStroke(m,q,0,true);edRubUp(E);
}
function edRubUp(E){painter().load('rub',E.rub.cv);edDraw();}
/* ---- malovani: tahy {c: barva, r, p} v podilech fotky; c prazdne = guma na malbu. Malba lezi nad fotkou i filtry, barva je tedy presne ta zvolena ---- */
function edInkPaint(E,most=2048){
  if(!E.paint.length&&!E.inks)return;const k=Math.min(1,most/Math.max(E.W,E.H)),[cv,g]=edCanvas(Math.max(1,Math.round(E.W*k)),Math.max(1,Math.round(E.H*k)));E.inks={cv,g};
  for(const q of E.paint)edStroke(E.inks,q,0,true);edInkUp(E);
}
function edInkUp(E){painter().load('ink',E.inks.cv,false,true);edDraw();}
const edAfter=E=>E.erased.map(p=>p.id);
/* slozi fotku znovu z originalu a zaplat; mimo zaplaty jsou body originalu */
async function edPatch(E){
  const s=await api('/api/edit_status?job='+E.job),get=q=>edImage(E.job,q);
  const src=await edDecode(await get('source'),s.rotate,s.wide),list=[];if(E.erased.length)for(const p of [...(E.focus?[E.layer]:[]),...E.erased])list.push([p,await createImageBitmap(await get('patch&n='+p.id))]);
  if(ED!==E)return;const P=painter();
  if(!list.length){P.drop('first');edBase(E,src,E.wide);if(E.focus){E.sharp=false;rfFull(E);}}
  else{
    if(!P.tex.first)P.load('first',src,true);
    const [cv,g]=edCanvas(src.width,src.height,E.wide),k=src.width/list[0][0].W;g.drawImage(src,0,0);src.close?.();
    for(const [p,im] of list){g.drawImage(im,p.x*k,p.y*k,p.w*k,p.h*k);im.close();}
    edBase(E,cv,E.wide);cv.width=cv.height=1;
  }
  edDraw();edLooks();edPanel();edFoot();
  if(E.faces){const busy=E.cutting;await ptFind(E,true);E.cutting=busy;}
  if(E.mask)await edCut(E,true); // popredi se musi najit znovu, jinak by v masce zustala vymazana postava
}
async function edErase(E){
  const n=await edCompute(E,'erase',{strokes:E.rubs.map(q=>({r:q.r,p:q.p})),after:edAfter(E)},'Mažu',async s=>{E.erased.push(s.erase);E.rubs=[];edRubPaint(E);await edPatch(E);});
  if(n&&ED===E&&!$('#eMsg').textContent)edSay(t('Vymazáno. Můžeš začmárat další místo, nebo mazání vrátit.'),'ok');
}
/* veta navic, kdyz AI kvuli pameti karty kreslila mensi obrazek */
const edSmall=E=>E.erased.at(-1)?.small?' '+t('Na grafické kartě bylo málo volné paměti, proto má výsledek méně detailů než obvykle.'):'';
async function edRedraw(E){
  const n=await edCompute(E,'redraw',{text:E.words,keep:E.keep,after:edAfter(E),model:PREF.editModel},'Překresluju',async s=>{if(PREF.editModel==='qwen')E.qwen=0;E.erased.push(s.redraw);await edPatch(E);});
  if(n&&ED===E&&!$('#eMsg').textContent)edSay(t('Hotovo. Když se to nepovedlo, vrať úpravu a zkus to znovu, pokaždé to vyjde trochu jinak.')+edSmall(E),'ok');
}
async function edColor(E){
  const old=E.erased.at(-1)?.color?1:0; // dalsi pokus predchozi barvy nahradi, pocita se zase z puvodni fotky
  const n=await edCompute(E,'color',{after:edAfter(E).slice(0,E.erased.length-old)},'Koloruju',async s=>{E.erased.splice(E.erased.length-old,old,{...s.color,color:true});await edPatch(E);});
  if(n&&ED===E&&!$('#eMsg').textContent)edSay(t('Hotovo. Když ti barvy nesedí, zkus jiné, pokaždé vyjdou trochu jinak.')+edSmall(E),'ok');
}
/* z malby udela skutecnou vec; again = jina verze te posledni, pocita se zase z puvodni malby */
async function edReal(E,again){
  const old=again?1:0,paint=again?E.erased.at(-1).paint:E.paint;
  const n=await edCompute(E,'paint',{strokes:paint.map(q=>({c:q.c,r:q.r,p:q.p})),text:E.thing,after:edAfter(E).slice(0,E.erased.length-old)},'Proměňuju malbu',async s=>{E.erased.splice(E.erased.length-old,old,{...s.paint,paint});if(!again){E.paint=[];edInkPaint(E);}await edPatch(E);});
  if(n&&ED===E&&!$('#eMsg').textContent)edSay(t('Hotovo. Když se to nepovedlo, zkus jinou verzi, nebo úpravu vrať a malbu oprav.')+edSmall(E),'ok');
}
async function edUnerase(E){
  const last=E.erased.pop(),mine=E.paint;if(last.paint){E.paint=[...last.paint,...mine];if(!E.inks)E.inks={};edInkPaint(E);} /* malba se vrati, at jde opravit */
  edSay('');E.cutting=true;edPanel();
  try{await edPatch(E);}catch(e){if(ED===E){E.erased.push(last);E.paint=mine;edInkPaint(E);edSay(t(e.message),'bad');}}
  finally{E.cutting=false;if(ED===E){edPanel();edFoot();}}
}
/* spusti vypocet AI, ukazuje prubeh a po dokonceni zavola done(stav); true = povedlo se */
async function edCompute(E,kind,body,label,done){
  const alive=()=>ED===E,paint=(phase,part)=>{$('#ePhase').textContent=t({download:'Stahuji model (jen poprvé)',wait:'Čekám na grafickou kartu',run:label}[phase]||'Stahuji fotku ze zařízení')+(phase==='download'?' '+Math.floor(100*(part||0))+' %':'');$('#eRun .bar').hidden=phase!=='download'&&!(phase==='run'&&part);$('#eRun .bar i').style.width=100*(part||0)+'%';};
  E.cutting=true;edPanel();paint('load');$('#eRun').hidden=false;edSay('');$('#eStop').onclick=()=>{E.halt=true;if(E.job)api('/api/edit',{do:'stop',job:E.job}).catch(quiet);};E.halt=false;
  try{
    if(!await E.ready||!alive()||E.halt)return false;
    const under=await rfKeep(E);if(!alive()||E.halt)return false;
    await api('/api/edit',{do:kind,job:E.job,...body,after:[...under,...body.after]});
    for(;;){
      const s=await api('/api/edit_status?job='+E.job),c=s[kind];if(!alive())return false;
      if(c.phase==='error')throw new Error(c.error);if(c.phase==='stopped')return false;
      if(c.phase==='done'){await done(s);return alive();}paint(c.phase,c.part);await edWait(400);
    }
  }catch(e){if(alive())edSay(t(e.message),'bad');return false;}
  finally{E.cutting=false;if(alive()){$('#eRun').hidden=true;edPanel();edFoot();}}
}
/* najde popredi; again = fotka se pod maskou zmenila, tahy stetcem i zvolene pozadi zustanou */
const edCut=(E,again)=>edCompute(E,'cut',{after:edAfter(E)},'Hledám popředí',async()=>{
  const ai=await createImageBitmap(await edImage(E.job,'mask'),{colorSpaceConversion:'none'});if(ED!==E)return;
  const [cv,g]=edCanvas(ai.width,ai.height);E.mask={cv,g,ai};if(!again){E.strokes=[];if(!E.back.mode)E.back.mode='blur';}edMaskPaint(E);
});

/* ======================= nastroje v panelu ======================= */
const edNoAi=(E,why)=>`<p>${t(why)}</p><p>${E.installer?t('Spusť install-ai.bat ve složce Monument Studia (stáhne několik GB) a pak tohle okno otevři znovu.'):''}</p>`;
const edSlider=(id,label,value,min=-100,max=100,step=1)=>`<label class="eS"><span>${t(label)}</span><output>${value.toLocaleString(LOC)}${id==='angle'?'°':''}</output><input type="range" data-s="${id}" min="${min}" max="${max}" step="${step}" value="${value}"></label>`;
function edSliders(box,on,zero={}){box.querySelectorAll('[data-s]').forEach(i=>{const o=i.parentElement.querySelector('output'),go=()=>{o.textContent=(+i.value).toLocaleString(LOC)+(i.dataset.s==='angle'?'°':'');on(i.dataset.s,+i.value);edDraw();};i.oninput=go;i.onchange=()=>{edLooks();edFoot();};i.ondblclick=()=>{i.value=zero[i.dataset.s]??0;go();edFoot();edLooks();};});}
const edOpts=(name,l,cur)=>`<div class="opts">${l.map(([k,n])=>`<button data-${name}="${k}" class="${String(k)===String(cur)?'on':''}" aria-pressed="${String(k)===String(cur)}">${t(n)}</button>`).join('')}</div>`;
/* hotova zadani: tlacitko, text a jestli ma popredi zustat */
const EDIT_IDEAS=[['Zima','Udělej z toho zimu, všude leží sníh',true],['Podzim','Udělej z toho podzim s barevným listím',true],['Noc s hvězdami','Ať je noc a svítí hvězdy',true],['Akvarel','Převeď to na akvarel',false],['Komiks','Udělej z toho komiks',false],['Olejomalba','Převeď to na olejomalbu',false]];
const EDIT_TOOLS=[
  {id:'look',name:'Vzhled',many:true,panel(E,box){
    const T=E.tune;
    box.innerHTML=(E.many?`<p>${t('Filtr a ladění se použijí na všechny vybrané fotky. Klikni dole na fotku a uvidíš ji.')}</p>`:'')+`<button id="eAuto" class="${E.auto?'on':''}" aria-pressed="${!!E.auto}">${t('Automaticky')}</button><p>${t(E.many&&E.auto?'Každá fotka se posoudí zvlášť. Co pak posuneš, přičte se všem.':'Nastaví světlo, kontrast a barvy podle fotky. Posuvníky pak můžeš doladit, dalším klepnutím se vrátí zpátky.')}</p><div id="eLooks">${LOOKS.map(([k,n])=>`<button data-l="${k}" class="${T.look===k?'on':''}" aria-pressed="${T.look===k}"><canvas width="132" height="84"></canvas>${t(n)}</button>`).join('')}</div>`+
      (T.look?edSlider('k','Síla filtru',Math.round(T.k*100),0):'')+SLIDERS.map(([k,n])=>edSlider(k,n,T[k],k==='vig'?0:-100)).join('')+`<p>${t('Dvojklik na posuvník ho vrátí na začátek.')}</p>`;
    box.querySelectorAll('[data-l]').forEach(b=>b.onclick=()=>{T.look=b.dataset.l;T.k=1;edPanel();edFoot();edDraw();box.querySelector(`[data-l="${T.look}"]`)?.focus();});
    $('#eAuto').onclick=()=>edAutoSet(E);edSliders(box,(k,v)=>{T[k]=k==='k'?v/100:v;if(E.auto&&k in E.auto.base)E.auto.shift[k]=v-E.auto.base[k];},{k:100});edLooks();
  }},
  {id:'crop',name:'Ořez',panel(E,box){
    const R=[['','Volný'],['o','Původní'],['1','1:1'],[4/3,'4:3'],[3/2,'3:2'],[16/9,'16:9'],[3/4,'3:4'],[2/3,'2:3'],[9/16,'9:16']],cur=E.aspectKey??'';
    box.innerHTML=`<p>${t('Tažením za rohy fotku ořízneš, tažením uprostřed výřez posuneš.')}</p><h3>${t('Poměr stran')}</h3>${edOpts('a',R,cur)}${edSlider('angle','Srovnat horizont',E.angle,-20,20,.1)}<p id="eSize"></p>`;
    box.querySelectorAll('[data-a]').forEach(b=>b.onclick=()=>{E.aspectKey=b.dataset.a;E.aspect=E.aspectKey==='o'?E.W/E.H:+E.aspectKey||null;if(E.aspect){E.crop=edBiggest(E);}edPanel();edFoot();edDraw();});
    edSliders(box,(k,v)=>{E.angle=v;
      if(!E.own)E.crop=edBiggest(E);
      else if(!edInside(E,E.crop)){const c=E.crop;let q={...edBiggest(E,c.w/c.h)};if(q.w>c.w){q.w=c.w;q.h=c.h;}E.crop=edShrink(E,q,c);}
      edInfo();});edInfo();
  }},
  {id:'back',name:'Pozadí',panel(E,box){
    const B=E.back;
    if(E.ai===false){box.innerHTML=edNoAi(E,'Pozadí mění místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.');return;}
    if(!E.mask){box.innerHTML=`<p>${t('AI najde na fotce popředí: lidi, zvířata nebo věci. Samotné popředí se nemění, jen to, co je za ním.')}</p><button class="acc" id="eGo">${t('Najít popředí')}</button>`;$('#eGo').disabled=E.cutting||E.broken||E.ai===undefined;$('#eGo').onclick=()=>edCut(E);return;}
    box.innerHTML=edOpts('b',[['','Beze změny'],['blur','Rozmazat'],['gray','Černobílé'],['color','Barva'],['photo','Jiná fotka'],['cut','Jen postava (PNG)']],B.mode)+
      (B.mode==='blur'?edSlider('blur','Rozmazání',B.blur,1):'')+(B.mode==='color'?`<p><label class="row"><input type="color" id="eColor" value="${B.color}" style="width:60px;height:36px;padding:2px"> ${t('Barva pozadí')}</label></p>`:'')+
      (B.mode==='photo'?`<p class="row"><button id="eLib">${t('Vybrat z knihovny')}</button><button id="eFile">${t('Soubor z počítače')}</button></p>`:'')+
      `<h3>${t('Opravit výběr štětcem')}</h3>${edOpts('p',[['add','Přidat do popředí'],['del','Ubrat z popředí']],E.brush)}`+(E.brush?edSlider('size','Velikost štětce',E.brushSize,1,40)+`<p>${t('Pozadí je teď červené. Maluj po fotce, kolečkem myši ji přiblížíš.')}</p><button id="eUndo" ${E.strokes.length?'':'disabled'}>${t('Zpět o tah')}</button>`:'');
    box.querySelectorAll('[data-b]').forEach(b=>b.onclick=()=>{B.mode=b.dataset.b;E.brush=null;edPanel();edFoot();edDraw();if(B.mode==='photo'&&!B.photo)edLibrary(E);});
    box.querySelectorAll('[data-p]').forEach(b=>b.onclick=()=>{E.brush=E.brush===b.dataset.p?null:b.dataset.p;edPanel();edDraw();});
    edSliders(box,(k,v)=>{if(k==='size')E.brushSize=v;else B[k]=v;},{blur:45,size:6});
    if($('#eColor'))$('#eColor').oninput=e=>{B.color=e.target.value;edDraw();edFoot();};
    if($('#eLib'))$('#eLib').onclick=()=>edLibrary(E);
    if($('#eFile'))$('#eFile').onclick=()=>{const i=document.createElement('input');i.type='file';i.accept='image/*';i.onchange=()=>i.files[0]&&edPhoto(E,()=>edDecode(i.files[0]));i.click();};
    if($('#eUndo'))$('#eUndo').onclick=()=>{E.strokes.pop();edMaskPaint(E);edPanel();edFoot();};
  }},
  {id:'erase',name:'Guma',panel(E,box){
    if(E.ai===false){box.innerHTML=edNoAi(E,'Mazání dělá místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.');return;}
    if(!E.W||!E.full){box.innerHTML='';return;}      // cmarat jde az po originalu, nahled muze mit jine rozmery
    if(!E.rub)edRubPaint(E);
    const off=E.cutting||E.saving,none=off||!E.rubs.length;E.brush=off?null:'rub';if(off)$('#eDot')?.remove();
    box.innerHTML=`<p>${t('Začmárej, co má zmizet: cizího člověka, drát nebo datum v rohu. Přemaluj to celé i s okrajem a stínem. Kolečkem myši fotku přiblížíš.')}</p>`+edSlider('size','Velikost štětce',E.brushSize,1,40)+
      `<p class="row"><button id="eStamp" ${off?'disabled':''}>${t('Najít razítko')}</button><button class="acc" id="eWipe" ${none?'disabled':''}>${t('Vymazat')}</button><button id="eUndo" ${none?'disabled':''}>${t('Zpět o tah')}</button><button id="eNone" ${none?'disabled':''}>${t('Zrušit tahy')}</button></p>`+
      (E.erased.length?`<p><button id="eBack" ${off?'disabled':''}>${t('Vrátit poslední úpravu AI')}</button></p>`:'')+`<div id="eStampDate"></div><p>${t('AI místo domaluje podle okolí, co za vymazanou věcí opravdu bylo, nepozná. Mimo začmárané zůstane fotka, jaká je.')}</p>`;
    edSliders(box,(k,v)=>{E.brushSize=v;},{size:6});
    const redo=()=>{edRubPaint(E);edPanel();edFoot();};
    $('#eStamp').onclick=()=>edStamps(E);edStampDate(E,$('#eStampDate'),off);$('#eWipe').onclick=()=>edErase(E);$('#eUndo').onclick=()=>{E.rubs.pop();redo();};$('#eNone').onclick=()=>{E.rubs=[];redo();};
    if($('#eBack'))$('#eBack').onclick=()=>edUnerase(E);
  }},
  {id:'paint',name:'Malování',panel(E,box){
    if(!E.W||!E.full){box.innerHTML='';return;}
    if(!E.inks){E.inks={};edInkPaint(E);}
    const off=E.cutting||E.saving,none=off||!E.paint.length,again=!E.paint.length&&!!E.erased.at(-1)?.paint;E.brush=off?null:'ink';if(off)$('#eDot')?.remove();
    if(E.ink)E.lastInk=E.ink;
    box.innerHTML=`<p>${t('Maluj myší přímo po fotce, kolečkem ji přiblížíš. Malba se uloží do nové kopie tak, jak ji vidíš.')}</p>`+
      `<div id="eInks" role="group" aria-label="${t('Barva štětce')}">${INKS.map(([c,n])=>`<button data-c="${c}" class="${E.ink===c?'on':''}" aria-pressed="${E.ink===c}" aria-label="${t(n)}" title="${t(n)}" style="background:${c}"></button>`).join('')}<input type="color" id="eInk" value="${E.lastInk||'#e53935'}" aria-label="${t('Jiná barva')}" title="${t('Jiná barva')}"></div>`+
      edOpts('w',[['','Malovat'],['1','Gumovat malbu']],E.ink?'':'1')+edSlider('size','Velikost štětce',E.brushSize,1,40)+
      `<p class="row"><button id="eUndo" ${none?'disabled':''}>${t('Zpět o tah')}</button><button id="eNone" ${none?'disabled':''}>${t('Smazat malbu')}</button></p><h3>${t('Udělat z malby skutečnou věc')}</h3>`+
      (E.ai===false?edNoAi(E,'Proměnu dělá místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.'):
      `<p>${t('Stačí hrubý tvar ve správné velikosti a barvě. AI ho nahradí skutečnou věcí, která sedí do fotky. Slovy to povedeš přesněji, ale psát nic nemusíš.')}</p><label>${t('Co jsi namaloval?')}<input id="eThing" maxlength="200" placeholder="${t('Třeba: dřevěná loďka')}" ${off?'disabled':''}></label>`+
      `<p class="row"><button class="acc" id="eReal" ${off||!again&&!E.paint.some(q=>q.c)?'disabled':''}>${t(again?'Zkusit jinou verzi':'Proměnit')}</button>${E.erased.length?`<button id="eBack" ${off?'disabled':''}>${t('Vrátit poslední úpravu AI')}</button>`:''}</p>`+
      `<p>${t('Změní se jen malba a její nejbližší okolí. Fotka počítač neopustí. Používá stejný model jako Text, poprvé se stáhne (16 GB).')}</p>`);
    const pick=(c,at)=>{E.ink=c;edPanel();$(at)?.focus();},redo=()=>{edInkPaint(E);edPanel();edFoot();};
    box.querySelectorAll('[data-c]').forEach(b=>b.onclick=()=>pick(b.dataset.c,`[data-c="${b.dataset.c}"]`));
    box.querySelectorAll('[data-w]').forEach(b=>b.onclick=()=>pick(b.dataset.w?'':E.lastInk||'#e53935',`[data-w="${b.dataset.w}"]`));
    $('#eInk').onchange=e=>pick(e.target.value,'#eInk');edSliders(box,(k,v)=>{E.brushSize=v;},{size:6});
    $('#eUndo').onclick=()=>{E.paint.pop();redo();};$('#eNone').onclick=()=>{E.paint=[];redo();};
    const w=$('#eThing');if(w){w.value=E.thing;w.oninput=()=>{E.thing=w.value;};w.onkeydown=e=>{e.stopPropagation();if(e.key==='Enter'&&!$('#eReal').disabled)edReal(E,again);};$('#eReal').onclick=()=>edReal(E,again);}
    if($('#eBack'))$('#eBack').onclick=()=>edUnerase(E);
  }},
  {id:'text',name:'Text',panel(E,box){
    if(E.ai===false){box.innerHTML=edNoAi(E,'Fotku překresluje místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.');return;}
    if(!E.W||!E.full){box.innerHTML='';return;}
    const off=E.cutting||E.saving||E.rubs.length>0,qwen=PREF.editModel==='qwen',go=()=>{$('#eDraw').disabled=off||!E.words.trim();};
    box.innerHTML=`<label>${t('Co se má na fotce změnit?')}<textarea id="eWords" rows="3" maxlength="400" placeholder="${t('Třeba: udělej z toho zimu')}" ${off?'disabled':''}></textarea></label>`+
      `<div class="opts">${EDIT_IDEAS.map(([n],i)=>`<button data-i="${i}" ${off?'disabled':''}>${t(n)}</button>`).join('')}</div>`+
      `<label class="row"><input type="checkbox" id="eKeep" ${E.keep?'checked':''} ${off?'disabled':''}> ${t('Nechat lidi a popředí, jak jsou')}</label><p>${t(E.keep?'Změní se jen okolí. Vypni to, když chceš styl na celou fotku nebo změnit i popředí.':'AI překreslí celou fotku i s obličeji, lidé pak můžou vypadat trochu jinak.')}</p>`+
      `<p>${t('Model')}</p>${edOpts('model',[['flux','FLUX.2 klein'],['qwen','Qwen-Image 2.1']],qwen?'qwen':'flux')}${qwen?`<p>${t('Qwen je pomalejší, ale věrněji drží obličeje, když překresluješ celou fotku.')} ${t('Licence modelu Qwen dovoluje jen výzkum a zkoušení, ne komerční použití. Jeho obrázky proto nepoužívej k výdělku.')}</p>`:''}`+
      `<p class="row"><button class="acc" id="eDraw">${t('Překreslit')}</button>${E.erased.length?`<button id="eBack" ${E.cutting||E.saving?'disabled':''}>${t('Vrátit poslední úpravu AI')}</button>`:''}</p>`+
      `<p>${t(E.rubs.length?'Máš začmárané místo, které ještě není vymazané. Klikni na Vymazat, nebo tahy zruš.':qwen?'':'Fotka počítač neopustí. Poprvé se stáhne model, má 16 GB. Jemné detaily překreslených míst budou měkčí než na originálu.')}${qwen&&!E.rubs.length?tf(E.qwen?'Fotka počítač neopustí. Poprvé se stáhne asi {0} GB.':'Fotka počítač neopustí. Model už v počítači je.',num(E.qwen)):''}</p>`;
    box.querySelectorAll('[data-model]').forEach(b=>{b.disabled=off;b.onclick=()=>{PREF.editModel=b.dataset.model;savePref();edPanel();};});
    const w=$('#eWords');w.value=E.words;w.oninput=()=>{E.words=w.value;go();};w.onkeydown=e=>{e.stopPropagation();if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!$('#eDraw').disabled)edRedraw(E);};go();
    box.querySelectorAll('[data-i]').forEach(b=>b.onclick=()=>{const [,text,keep]=EDIT_IDEAS[+b.dataset.i];E.words=t(text);E.keep=keep;edPanel();$('#eWords').focus();});
    $('#eKeep').onchange=e=>{E.keep=e.target.checked;edPanel();$('#eKeep').focus();};
    $('#eDraw').onclick=()=>edRedraw(E);if($('#eBack'))$('#eBack').onclick=()=>edUnerase(E);
  }},
  {id:'color',name:'Barvy',panel(E,box){
    if(E.ai===false){box.innerHTML=edNoAi(E,'Kolorování dělá místní AI na grafické kartě tohoto počítače, fotka ho neopustí. Zatím tu není nainstalovaná.');return;}
    if(!E.W||!E.full){box.innerHTML='';return;}
    const off=E.cutting||E.saving,on=edTinted(E);
    box.innerHTML=`<p>${t('AI dá staré černobílé fotce barvy. Hodí se i na zažloutlé a hnědé skeny.')} ${t('Barevná fotka by přišla o svoje skutečné barvy.')}</p>`+
      `<p class="row"><button class="acc" id="eTint" ${off||E.rubs.length?'disabled':''}>${t(on?'Zkusit jiné barvy':'Kolorovat')}</button>${E.erased.length?`<button id="eBack" ${off?'disabled':''}>${t('Vrátit poslední úpravu AI')}</button>`:''}</p>`+
      (on?edSlider('tint','Síla barev',E.tint,0):'')+`<p>${t('Barvy si AI domýšlí, jaké byly ve skutečnosti, nepozná. Obličeje, oblečení a detaily zůstanou z původní fotky, přidá se jen barva.')}</p>`+
      `<p>${t(E.rubs.length?'Máš začmárané místo, které ještě není vymazané. Klikni na Vymazat, nebo tahy zruš.':'Fotka počítač neopustí. Používá stejný model jako Text, poprvé se stáhne (16 GB).')}</p>`;
    edSliders(box,(k,v)=>{E.tint=v;},{tint:80});
    $('#eTint').onclick=()=>edColor(E);if($('#eBack'))$('#eBack').onclick=()=>edUnerase(E);
  }}];
async function edPhoto(E,load){
  let src;try{src=await load();}catch(e){if(ED===E)edSay(t(e.message==='Velký náhled se nepodařilo načíst.'?e.message:'Tenhle soubor nejde otevřít jako obrázek.'),'bad');return;}
  if(ED!==E)return;const P=painter();P.load('photo',src,true);src.close?.();E.back.photo=true;edSay('');edDraw();edFoot();
}
function edLibrary(E){
  const opts=[['view',$('#title').textContent],...(CAT.items.some(i=>i.fav)?[['fav',t('Oblíbené')]]:[]),...CAT.albums.filter(a=>a.ids.length).map(a=>[a.id,a.name])];let n=0,list=[];
  openDlg(`<h2>${t('Vybrat fotku na pozadí')}</h2><select id="eFrom" aria-label="${t('Alba')}" style="margin-bottom:10px">${opts.map(([k,v])=>`<option value="${k}">${esc(v)}</option>`).join('')}</select><div id="eGrid"></div><div class="btns"><button id="eMore">${t('Zobrazit další')}</button><button data-close>${t('Zrušit')}</button></div>`);
  const more=()=>{for(const it of list.slice(n,n+60)){const b=button('',()=>{dlg.close();edPhoto(E,()=>edFs(it));});b.setAttribute('aria-label',it.n||'');b.innerHTML=`<img alt="" loading="lazy" src="${img(it.id)}">`;$('#eGrid').append(b);}n+=60;$('#eMore').hidden=n>=list.length;};
  const fill=()=>{const v=$('#eFrom').value;list=(v==='view'?LIST:v==='fav'?CAT.items.filter(i=>i.fav):album(+v).ids.map(i=>BYID.get(i))).filter(i=>i&&!i.v&&i.id!==E.it.id);n=0;$('#eGrid').innerHTML='';more();};
  $('#eFrom').onchange=fill;$('#eMore').onclick=more;fill();
}
function edPanel(){
  const E=ED;if(!E)return;const tabs=EDIT_TOOLS.filter(x=>(!E.many||x.many)&&(!x.when||x.when(E))),box=$('#eTabs');box.innerHTML='';box.hidden=tabs.length<2;
  for(const x of tabs){const b=button(t(x.name),()=>{if(E.saving)return;E.tab=x.id;E.brush=null;$('#eDot')?.remove();edPanel();edDraw();});b.classList.toggle('on',E.tab===x.id);b.setAttribute('aria-pressed',E.tab===x.id);box.append(b);}
  if(!E.W&&E.tab==='crop'){$('#ePanel').innerHTML='';return;}
  EDIT_TOOLS.find(x=>x.id===E.tab).panel(E,$('#ePanel'));$('#ePanel').inert=!!E.saving;
}
let edLooksT=0;
function edLooks(){clearTimeout(edLooksT);edLooksT=setTimeout(()=>{ // nahledy filtru
  const E=ED;if(!E?.W||E.tab!=='look'||E.saving)return;const f=E.crop,z=132/Math.max(f.w,f.h);
  document.querySelectorAll('#eLooks [data-l]').forEach(b=>{const cv=b.firstElementChild;cv.width=Math.max(1,Math.round(f.w*z));cv.height=Math.max(1,Math.round(f.h*z));
    // zrno by v malem nahledu jen rusilo
    const S=edScene(E,{tune:{...E.tune,look:b.dataset.l,k:1}});painter().draw(cv.getContext('2d'),cv.width,cv.height,S);});
},60);}

/* ======================= ulozeni ======================= */
function edFoot(){
  const E=ED,box=$('#eSave');if(!E)return;const cut=E.mask&&E.back.mode==='cut',open=E.rubs.length>0,off=E.broken||E.saving||E.cutting||open||!E.W||!edChanged(E);
  box.innerHTML=`<h3>${E.many?tf('Uložit nové kopie ({0})',num(E.many.length)):t('Uložit novou kopii')}</h3><div class="row"><button class="${cut?'':'acc'}" id="eMon" ${off||cut?'disabled':''}>${t('Do Monumentu')}</button><button class="${cut?'acc':''}" id="eDir" ${off?'disabled':''}>${t('Do složky')}</button></div>
    <p>${t(open?'Máš začmárané místo, které ještě není vymazané. Klikni na Vymazat, nebo tahy zruš.':cut?'Fotka se vystřihla jako PNG s průhledným pozadím, uloží se do složky.':!E.broken&&E.W&&!edChanged(E)?'Nejdřív něco uprav, kopie by byla stejná jako originál.':'Originál zůstane beze změny.')}</p>`;
  if(E.walk)return stampFoot(E,box,off);
  $('#eMon').onclick=()=>edGo(E,{to:'monument'});
  $('#eDir').onclick=()=>pickFolder(PREF.fixDir||PREF.dir||'',p=>{dlg.close();if(p){PREF.fixDir=p;savePref();edGo(E,{to:'folder',dir:p});}});
}
/* spocita vysledek v plne velikosti; fotka uz musi byt nactena v painter() */
async function edRender(S,wide,type){
  const [cv,g]=edCanvas(Math.max(1,Math.round(S.frame.w)),Math.max(1,Math.round(S.frame.h)),wide);painter().draw(g,cv.width,cv.height,S);
  const b=await new Promise(ok=>cv.toBlob(ok,type,.94));cv.width=cv.height=1;if(!b)throw new Error('Obrázek se nepodařilo vytvořit');return b;
}
async function edSend(job,blob,to){
  return edFetch('/api/edit_save?'+new URLSearchParams({job,lang:LANG,...to}),blob,1); // podruhe by mohla vzniknout druha kopie
}
async function edGo(E,to){
  const busy=on=>{E.saving=on;$('#eClose').disabled=$('#eReset').disabled=on;edPanel();edFoot();};busy(true);E.brush=null;edDraw();
  try{
    if(E.many)await edGoMany(E,to);
    else{
      edSay(t('Stahuji fotku ze zařízení'));if(!await E.ready||ED!==E)return;edSay(t('Ukládám'));await edWait(30);rfFull(E);if(E.paint.length)edInkPaint(E,4096); // ostrejsi nez v nahledu
      const mark=edMark(E),r=await edSend(E.job,await edRender(edScene(E),E.wide,E.mask&&E.back.mode==='cut'?'image/png':'image/jpeg'),to);if(E.stamp?.strokes.length)await stampSay(E.it.id,'done');if(ED!==E)return;E.saved=mark;
      edSay(r.path?tf('Uloženo: {0}',r.path):t(r.new?'Kopie je nahraná. V knihovně se objeví, až ji Monument zpracuje, může to trvat několik minut.':'Úplně stejná kopie už v Monumentu je.'),'ok');
    }
  }catch(e){if(ED===E)edSay(t(e.message),'bad');}
  finally{if(ED===E){busy(false);edDraw();}}
}
async function edGoMany(E,to){
  let ok=0,same=0,row=0,halt=false;const bad=[],now=E.it,alive=()=>ED===E&&!halt;E.turn++;
  $('#eRun').hidden=false;$('#eRun .bar').hidden=false;$('#eStop').onclick=()=>{halt=true;};edSay('');
  for(const [n,it] of E.many.entries()){
    if(!alive()||row>=3)break;
    $('#ePhase').textContent=tf('Ukládám {0} z {1}',num(n+1),num(E.many.length));$('#eRun .bar i').style.width=100*n/E.many.length+'%';
    let job=null;
    try{
      if(n)await edWait(1000);      // at si zarizeni mezi fotkami odpocine
      const o=await edOriginal(it.id,alive,x=>{job=x.job;});if(!o)break;
      E.crop=null;E.W=0;edBase(E,o.src,o.wide);edAuto(E);if(!tuned(E.tune)){same++;row=0;continue;}await edSend(o.job,await edRender(edScene(E),o.wide,'image/jpeg'),to);ok++;row=0;
    }catch(e){bad.push((it.n||it.id)+': '+t(e.message));row++;}
    finally{edRelease(job);}
  }
  if(ED!==E)return;$('#eRun').hidden=true;if(ok+same===E.many.length)E.saved=edMark(E);
  await edLoad(E,now);if(ED!==E)return;
  if(ok+same===E.many.length)E.saved=edMark(E);
  const text=[tf('Uloženo {0} z {1}.',num(ok),num(E.many.length)),ok&&to.to==='monument'?t('Kopie jsou nahrané. V knihovně se objeví, až je Monument zpracuje, může to trvat několik minut.'):'',same?tf('Beze změny zůstalo: {0}, kopie by byla stejná.',num(same)):'',row>=3?t('Zastaveno po třech chybách za sebou.'):'',bad.length?tf('Nepovedlo se: {0}',bad.slice(0,5).join('; ')+(bad.length>5?'…':'')):''].filter(Boolean).join(' ');
  edSay(text,bad.length?'bad':'ok');
}
