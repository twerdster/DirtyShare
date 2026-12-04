'use strict';
const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
function activateTab(tab){
  tabs.forEach(item=>{const selected=item===tab;item.setAttribute('aria-selected',String(selected));item.tabIndex=selected?0:-1;document.getElementById(`example-${item.dataset.tab}`).classList.toggle('hidden',!selected);});
}
tabs.forEach((tab,index)=>{tab.addEventListener('click',()=>activateTab(tab));tab.addEventListener('keydown',event=>{let next;if(event.key==='ArrowRight')next=(index+1)%tabs.length;if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;if(event.key==='Home')next=0;if(event.key==='End')next=tabs.length-1;if(next!==undefined){event.preventDefault();activateTab(tabs[next]);tabs[next].focus();}});});
let noticeTimer;
document.querySelectorAll('[data-copy]').forEach(button=>button.addEventListener('click',async()=>{
  const status=document.getElementById('copy-status');
  try{await navigator.clipboard.writeText(button.dataset.copy);status.textContent='Command copied. Ready for your terminal.';}
  catch{status.textContent='Copy this command: '+button.dataset.copy;}
  clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>{status.textContent='';},4500);
}));
const input=document.getElementById('preview-text');
function encodePreview(){const payload=new TextEncoder().encode(input.value);const header=new Uint8Array(8);header.set([0x44,0x53,0x30,0x31]);new DataView(header.buffer).setUint32(4,payload.length,true);const bytes=[...header,...payload];document.getElementById('frame-preview').textContent=bytes.map(b=>b.toString(16).padStart(2,'0')).join(' ');document.getElementById('frame-count').textContent=`${bytes.length} bytes total · ${payload.length} payload`;}
input.addEventListener('input',encodePreview);encodePreview();
