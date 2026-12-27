# -*- coding: utf-8 -*-
"""Vysypani kose a trvale mazani vybranych; monument_studio.py ho vlozi do sveho skriptu. Ceske texty maji preklad na zacatku."""

PAGE = r"""/* ---- trvale mazani z kose ---- */
Object.assign(EN,{'Vysypat koš':'Empty trash','Smazat natrvalo':'Delete for good','Vysypat celý koš?':'Empty the whole trash?','Smazat natrvalo?':'Delete for good?',
'Smaže se {0} a v Monumentu se uvolní asi {1}.':'{0} will be deleted, which frees about {1} on the Monument.','Nejde to vrátit zpátky.':'This cannot be undone.',
'Originály videí nahrazených menší verzí: {0}.':'Originals of videos replaced by a smaller version: {0}.','Původní fotky, které mají opravu zapsanou v novém souboru: {0}.':'Original photos whose fix is written in a new file: {0}.',
'Pozor, nová verze v knihovně chybí u: {0}. Smazáním přijdeš i o originál.':'Careful, the new version is missing from the library for: {0}. Deleting would lose the original as well.',
'Smazáno natrvalo':'Deleted for good','V koši už nic z toho není':'None of that is in the trash any more','Smazala se jen část, zbytek zůstal v koši':'Only some of it was deleted, the rest stayed in the trash',
'Nevím, čí koš to je, zkontroluj připojení v Nastavení':'It is not clear whose trash this is, check the connection in Settings'});
async function purgeAsk(ids,all){
  if(BUSY)return toast('Ještě dobíhá předchozí změna.');
  let d;try{d=await api('/api/trash_info',{ids});}catch(e){return fail(e);}
  if(!d.ids.length){toast('V koši už nic z toho není');return refresh().catch(quiet);}
  const list=(n,a)=>num(n)+' ('+a.join(', ')+(n>a.length?', …':'')+')',p=(s,c)=>`<p${c?' style="color:var(--bad)"':''}>${esc(s)}</p>`;
  openDlg(`<h2>${t(all?'Vysypat celý koš?':'Smazat natrvalo?')}</h2>`+p(tf('Smaže se {0} a v Monumentu se uvolní asi {1}.',items(d.ids.length),bytes(d.size)))
    +(d.videos?p(tf('Originály videí nahrazených menší verzí: {0}.',list(d.videos,d.names))):'')
    +(d.photos?p(tf('Původní fotky, které mají opravu zapsanou v novém souboru: {0}.',num(d.photos))):'')
    +(d.last?p(tf('Pozor, nová verze v knihovně chybí u: {0}. Smazáním přijdeš i o originál.',list(d.last,d.last_names)),true):'')
    +`<p><b>${t('Nejde to vrátit zpátky.')}</b></p><div class="btns"><button data-close autofocus>${t('Zrušit')}</button><button class="bad" id="dOk">${t(all?'Vysypat koš':'Smazat natrvalo')}</button></div>`);
  $('#dOk').onclick=()=>{dlg.close();op({op:'purge',ids:d.ids},'Smazáno natrvalo').then(()=>unselect(d.ids),quiet);};
}
function trashActions(){if(TRASH.length&&!foreignView())$('#actions').append(iconBtn(button('',()=>purgeAsk(TRASH.map(i=>i.id),true),'bad'),'bin','Vysypat koš'));}
"""
