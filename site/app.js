'use strict';
const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
function activateTab(tab){
  tabs.forEach(item=>{const selected=item===tab;item.setAttribute('aria-selected',String(selected));item.tabIndex=selected?0:-1;document.getElementById(`example-${item.dataset.tab}`).classList.toggle('hidden',!selected);});
}
tabs.forEach((tab,index)=>{tab.addEventListener('click',()=>activateTab(tab));tab.addEventListener('keydown',event=>{let next;if(event.key==='ArrowRight')next=(index+1)%tabs.length;if(event.key==='ArrowLeft')next=(index+tabs.length-1)%tabs.length;if(event.key==='Home')next=0;if(event.key==='End')next=tabs.length-1;if(next!==undefined){event.preventDefault();activateTab(tabs[next]);tabs[next].focus();}});});
let noticeTimer;
document.querySelectorAll('[data-copy], [data-copy-target]').forEach(button=>button.addEventListener('click',async()=>{
  const status=document.getElementById('copy-status');
  const value=button.dataset.copyTarget ? document.getElementById(button.dataset.copyTarget).textContent : button.dataset.copy;
  try{await navigator.clipboard.writeText(value);status.textContent='Copied to clipboard.';}
  catch{status.textContent='Copy this text: '+value;}
  clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>{status.textContent='';},4500);
}));
const input=document.getElementById('preview-text');
function encodePreview(){const payload=new TextEncoder().encode(input.value);const header=new Uint8Array(8);header.set([0x44,0x53,0x30,0x31]);new DataView(header.buffer).setUint32(4,payload.length,true);const bytes=[...header,...payload];document.getElementById('frame-preview').textContent=bytes.map(b=>b.toString(16).padStart(2,'0')).join(' ');document.getElementById('frame-count').textContent=`${bytes.length} bytes total · ${payload.length} payload`;}
input.addEventListener('input',encodePreview);encodePreview();

// This is an explicit browser walkthrough, not a raw TCP connection.
const operationSteps = [
  {name:'open', status:'Connected. Both peers have opened a channel.', event:'OPEN     Sender connected; receiver accepted one peer.', next:'Send measurement'},
  {name:'send', status:'Measurement sent. The receiver can now read it.', event:'SEND     Sender to receiver: {"temperature_C":23.4}', next:'Receive acknowledgement'},
  {name:'receive', status:'Acknowledgement received. The receiver validated the measurement.', event:'RECEIVE  ACK temperature_C=23.4', next:'Close channel'},
  {name:'close', status:'Closed. Both peers released their channels.', event:'CLOSE    Channel released on both peers.', next:'Complete'}
];
let operationCount = 0;
const nextOperation = document.getElementById('demo-next');
const resetOperations = document.getElementById('demo-reset');
const operationEvents = document.getElementById('demo-events');
function renderOperations(){
  const step = operationSteps[operationCount - 1];
  document.getElementById('demo-progress').textContent = `${operationCount} of 4 operations`;
  document.getElementById('demo-status').textContent = step ? step.status : 'Ready. The receiver is waiting for a connection.';
  nextOperation.textContent = step ? step.next : 'Start walkthrough';
  nextOperation.disabled = operationCount === operationSteps.length;
  resetOperations.disabled = operationCount === 0;
  document.querySelectorAll('[data-operation]').forEach((item,index)=>{
    item.classList.toggle('done',index < operationCount);
    if(index === operationCount - 1)item.setAttribute('aria-current','step');
    else item.removeAttribute('aria-current');
  });
  document.querySelectorAll('[data-demo-line]').forEach(line=>line.classList.toggle('active',Boolean(step && line.dataset.demoLine === step.name)));
}
nextOperation.addEventListener('click',()=>{
  if(operationCount >= operationSteps.length)return;
  const event = document.createElement('li');
  event.textContent = operationSteps[operationCount].event;
  operationEvents.append(event);
  operationCount += 1;
  renderOperations();
});
resetOperations.addEventListener('click',()=>{
  operationCount = 0;
  operationEvents.replaceChildren();
  renderOperations();
});
renderOperations();
