# -*- coding: utf-8 -*-
"""Karta Sitova slozka v Nastaveni. Nacte se za hlavnim skriptem a pouziva jeho pomocne funkce."""
JS = r"""'use strict';
Object.assign(EN,{
'Síťová složka Monumentu':'Network folder of the Monument',
'Komprese čte videa ze síťové složky (Samba) místo stahování. Nová videa nad 50 MB Studio kopíruje do složky QuickImport, odkud si je Monument sám zařadí. Jinak se do složky nezapisuje. Když není dostupná, použije se přímé spojení, velká videa ale Monument většinou zahodí.':'Compression reads videos from the network folder (Samba) instead of downloading them. Studio copies new videos over 50 MB to its QuickImport folder and the Monument adds them to the library itself. Nothing else is written there. If the folder is not available, the direct connection is used, but the Monument drops most large videos sent that way.',
'Používat síťovou složku pro velká videa':'Use the network folder for large videos','Adresa složky':'Folder address',
'Posílat přes síťovou složku všechno, i fotky a menší videa':'Send everything through the network folder, photos and smaller videos too',
'Platí pro soubory z telefonu, když v appce zvolíš cestu přes počítač, a pro všechno, co nahrává Studio samo. Když složka není dostupná, soubory se nepošlou a počkají, webová služba se místo ní nepoužije.':'Applies to files from the phone, when the way through the computer is chosen in the app, and to everything Studio uploads itself. If the folder is not available, files are not sent and wait, the web service is not used instead.',
'Fotky, do kterých Studio zapisuje opravy (otočení, datum), jdou dál webovou službou, protože originál se smí nahradit jen po ověření.':'Photos that Studio writes fixes into (rotation, date) still go over the web service, because the original may be replaced only after a check.','Uživatel':'User name','Heslo':'Password',
'Uložené, vyplň jen při změně':'Saved, fill in only to change it',
'Jméno a heslo nastavíš v původní appce Monument u síťového disku. Když složku ve Windows otevřeš bez přihlašování, nech obojí prázdné. Heslo se uloží zašifrované pro tvůj účet ve Windows.':'The user name and password are set in the original Monument app, under the network drive. If Windows opens the folder without asking, leave both empty. The password is stored encrypted for your Windows account.',
'Zkouším složku':'Trying the folder','Složka funguje, originály vidím.':'The folder works and I can see the originals.',
'Složka funguje. Windows už jsou k Monumentu přihlášené pod jiným jménem a čte se pod ním, vyplněné jméno se nepoužilo.':'The folder works. Windows is already signed in to the Monument under another name and that one is used, not the name filled in here.',
'Uloženo. Studio síťovou složku nepoužívá.':'Saved. Studio does not use the network folder.','Uloženo, ale složka zatím nefunguje. {0}':'Saved, but the folder does not work yet. {0}',
'Čtu ze síťové složky.':'Reading from the network folder.','Stahuji přímo z Monumentu.':'Downloading directly from the Monument.',
'Originál přečtený ze síťové složky':'Original read from the network folder','Originál stažený přímo z Monumentu':'Original downloaded directly from the Monument',
'Vyplň adresu síťové složky':'Fill in the address of the network folder','Adresu napiš ve tvaru \\\\server\\složka':'Write the address as \\\\server\\folder',
'Jméno a heslo jdou použít jen s adresou ve tvaru \\\\server\\složka':'A user name and password work only with an address like \\\\server\\folder',
'K uživatelskému jménu vyplň i heslo':'Fill in the password for the user name too','Monument jméno nebo heslo k síťové složce nepřijal':'The Monument did not accept the user name or password for the network folder',
'Síťová složka není dostupná. Zkontroluj adresu a že je Monument zapnutý.':'The network folder is not available. Check the address and that the Monument is on.',
'K síťové složce nemám přístup, vyplň jméno a heslo':'No access to the network folder, fill in the user name and password','Ve složce chybí Users s originály, zkontroluj adresu':'The folder has no Users with the originals, check the address',
'Síťová složka neodpovídá':'The network folder is not responding','Síťovou složku se nepodařilo přečíst':'The network folder could not be read','Soubor v síťové složce není':'The file is not in the network folder',
'Uložené heslo se nepodařilo přečíst, zadej ho znovu':'The saved password could not be read, enter it again',
'Heslo umím uložit jen ve Windows. Složku připoj v systému a jméno i heslo nech prázdné.':'The password can be saved only on Windows. Connect the folder in the system and leave the user name and password empty.'});
(()=>{
const plain=settingsPage;
settingsPage=()=>{plain();if(REMOTE)return;const c=document.createElement('form');c.className='card';c.id='shCard';$('#page').append(c);card();};
async function card(){
  let D;try{D=await api('/api/share');}catch(e){$('#shCard')?.remove();return;}
  const c=$('#shCard');if(!c||ROUTE.v!=='settings')return;
  const f=(id,l,v,ph,type)=>`<label for="${id}">${t(l)}</label><input id="${id}" type="${type||'text'}" value="${esc(v)}" placeholder="${esc(ph||'')}" autocomplete="${type?'new-password':'off'}" spellcheck="false">`;
  c.innerHTML=`<h2>${t('Síťová složka Monumentu')}</h2><p class="muted" style="margin:0 0 12px">${t('Komprese čte videa ze síťové složky (Samba) místo stahování. Nová videa nad 50 MB Studio kopíruje do složky QuickImport, odkud si je Monument sám zařadí. Jinak se do složky nezapisuje. Když není dostupná, použije se přímé spojení, velká videa ale Monument většinou zahodí.')}</p>
    <label class="row" style="margin-bottom:12px"><input type="checkbox" id="shOn" ${D.on?'checked':''}><span>${t('Používat síťovou složku pro velká videa')}</span></label>
    <label class="row"><input type="checkbox" id="shAll" ${D.all?'checked':''}><span>${t('Posílat přes síťovou složku všechno, i fotky a menší videa')}</span></label>
    <p class="muted" style="margin:4px 0 12px">${t('Platí pro soubory z telefonu, když v appce zvolíš cestu přes počítač, a pro všechno, co nahrává Studio samo. Když složka není dostupná, soubory se nepošlou a počkají, webová služba se místo ní nepoužije.')} ${t('Fotky, do kterých Studio zapisuje opravy (otočení, datum), jdou dál webovou službou, protože originál se smí nahradit jen po ověření.')}</p>
    <div class="kv">${f('shPath','Adresa složky',D.path,'\\\\'+D.host+'\\…')}${f('shUser','Uživatel',D.user)}${f('shPass','Heslo','',D.password?t('Uložené, vyplň jen při změně'):'','password')}</div>
    <p class="muted" style="margin:12px 0">${t('Jméno a heslo nastavíš v původní appce Monument u síťového disku. Když složku ve Windows otevřeš bez přihlašování, nech obojí prázdné. Heslo se uloží zašifrované pro tvůj účet ve Windows.')}</p>
    <div class="row"><button class="acc" id="shGo">${t('Uložit a vyzkoušet')}</button><span id="shMsg" class="muted" role="status" style="flex:1"></span></div>`;
  const on=$('#shOn'),all=$('#shAll');on.onchange=()=>{all.disabled=!on.checked;if(!on.checked)all.checked=false;};on.onchange();
  c.onsubmit=async e=>{e.preventDefault();
    const b=$('#shGo'),m=$('#shMsg'),say=(x,bad)=>{m.textContent=x;m.style.color=bad?'var(--bad)':'';};
    b.disabled=true;say(t('Zkouším složku'));
    try{
      const r=await api('/api/share',{on:$('#shOn').checked,all:$('#shAll').checked,path:$('#shPath').value,user:$('#shUser').value,password:$('#shPass').value});
      $('#shPass').value='';$('#shPass').placeholder=r.password?t('Uložené, vyplň jen při změně'):'';$('#shPath').value=r.path;
      say(r.error?tf('Uloženo, ale složka zatím nefunguje. {0}',t(r.error)):!r.on?t('Uloženo. Studio síťovou složku nepoužívá.'):t(r.other?'Složka funguje. Windows už jsou k Monumentu přihlášené pod jiným jménem a čte se pod ním, vyplněné jméno se nepoužilo.':'Složka funguje, originály vidím.'),!!r.error);
    }catch(x){say(t(x.message),true);}
    b.disabled=false;
  };
}
if(ROUTE.v==='settings')render();
})();
"""
