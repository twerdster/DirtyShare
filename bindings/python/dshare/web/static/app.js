'use strict';
const $ = id => document.getElementById(id);
const token = document.querySelector('meta[name="dirtyshare-token"]').content;
const state = {channel:null, sent:0, received:0, busy:false, lastBytes:null};
const formatBytes = n => n < 1024 ? `${n} B` : n < 1048576 ? `${(n/1024).toFixed(1)} KiB` : `${(n/1048576).toFixed(1)} MiB`;
const timeout = () => Math.min(5000,Math.max(1,Number($('timeout').value)||3000));

async function api(path, data) {
  const options = {headers:{'X-DirtyShare-Token':token},cache:'no-store'};
  if(data !== undefined){options.method='POST';options.headers['Content-Type']='application/json';options.body=JSON.stringify(data);}
  const response = await fetch(path, options);
  const result = await response.json();
  if(!response.ok || result.error){const error=new Error(result.error?.message || `Request failed (${response.status})`);error.status=result.error?.status;throw error;}
  return result;
}
function notice(message,error=false){$('notice').textContent=message;$('notice').className=`notice${error?' error':''}`;}
function activity(kind,message,error=false){
  const list=$('activity-list');list.querySelector('.activity-placeholder')?.remove();
  const li=document.createElement('li');li.className=`activity-item${error?' error':''}`;
  const top=document.createElement('div');top.className='activity-top';
  const label=document.createElement('span');label.className='activity-kind';label.textContent=kind;
  const time=document.createElement('time');time.dateTime=new Date().toISOString();time.textContent=new Date().toLocaleTimeString([],{hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const detail=document.createElement('p');detail.textContent=message;top.append(label,time);li.append(top,detail);list.prepend(li);
  while(list.children.length>50)list.lastElementChild.remove();
}
function setBusy(busy,label){state.busy=busy;$('send').disabled=busy||!state.channel;$('receive').disabled=busy||!state.channel;$('connect').disabled=busy;$('run-demo').disabled=busy;
  $('endpoint').disabled=busy||!!state.channel;$('role').disabled=busy||!!state.channel;
  $('channel-state').textContent=busy?(label||'Working…'):(state.channel?'Connected':'Disconnected');
  $('channel-state').className=`state-label${busy?' busy':state.channel?' connected':''}`;
  $('connect').textContent=state.channel?'Disconnect':'Connect';$('connect-hint').classList.toggle('hidden',!!state.channel);
}
function updateTotals(){ $('sent-total').textContent=formatBytes(state.sent);$('received-total').textContent=formatBytes(state.received); }
function decode64(value){return Uint8Array.from(atob(value), c=>c.charCodeAt(0));}
function renderReceived(result){
  const bytes=decode64(result.data_base64||'');state.lastBytes=bytes;
  let text,isText=true;try{text=new TextDecoder('utf-8',{fatal:true}).decode(bytes);}catch{isText=false;text=Array.from(bytes,x=>x.toString(16).padStart(2,'0')).join(' ');}
  $('received-empty').classList.add('hidden');$('received-content').classList.remove('hidden');
  $('received-size').textContent=`${formatBytes(bytes.length)} · complete message`;$('received-text').textContent=text||'(empty message)';
  $('received-format').textContent=isText?'UTF-8 text':'Binary · hexadecimal preview';$('received-time').textContent=`${Number(result.duration_ms||0).toFixed(2)} ms`;
}
function payloadBytes(){const value=$('payload').value,encoding=$('encoding').value;if(encoding==='utf8')return new TextEncoder().encode(value).length;if(encoding==='hex'){const hex=value.replace(/\s/g,'');if(hex.length%2||!/^[0-9a-f]*$/i.test(hex))throw new Error('Enter complete hexadecimal byte pairs.');return hex.length/2;}return atob(value).length;}
function updatePayloadSize(){try{$('payload-size').textContent=formatBytes(payloadBytes());}catch{$('payload-size').textContent='Invalid format';}}
async function handleError(error,kind='Error',channelFailure=false){notice(error.message,true);activity(kind,error.message,true);
  if(channelFailure&&(error.status===-4||error.status===-6||error.status===-8||error.status===-3)){if(state.channel){try{await api('/api/channel/close',{channel_id:state.channel.id});}catch{}state.channel=null;}}
}

$('connection-form').addEventListener('submit',async event=>{event.preventDefault();setBusy(true,state.channel?'Closing…':$('role').value==='listen'?'Waiting for peer…':'Connecting…');
  try{if(state.channel){const endpoint=state.channel.endpoint;await api('/api/channel/close',{channel_id:state.channel.id});state.channel=null;notice('Channel closed.');activity('Disconnected',endpoint);}
  else{const result=await api('/api/channel/open',{endpoint:$('endpoint').value.trim(),role:$('role').value,timeout_ms:timeout(),max_message_bytes:1048576});state.channel=result.channel;notice(`Connected to ${state.channel.endpoint}`);activity('Connected',`${state.channel.role} · ${state.channel.endpoint}`);}}
  catch(error){await handleError(error,'Connection failed');}finally{setBusy(false);}
});
$('send').addEventListener('click',async()=>{if(!state.channel)return;try{if(payloadBytes()>1048576)throw new Error('Message exceeds the 1 MiB console limit.');}catch(error){notice(error.message,true);return;}setBusy(true,'Sending…');
  try{const result=await api('/api/channel/send',{channel_id:state.channel.id,encoding:$('encoding').value,data:$('payload').value,timeout_ms:timeout()});state.sent+=result.bytes;updateTotals();notice(`Accepted ${formatBytes(result.bytes)} locally. Peer processing is not acknowledged.`);activity('Sent',`${formatBytes(result.bytes)} · ${Number(result.duration_ms).toFixed(2)} ms`);}
  catch(error){await handleError(error,'Send failed',true);}finally{setBusy(false);}
});
$('receive').addEventListener('click',async()=>{if(!state.channel)return;setBusy(true,'Receiving…');try{const result=await api('/api/channel/recv',{channel_id:state.channel.id,timeout_ms:timeout()});state.received+=result.bytes;updateTotals();renderReceived(result);notice(`Received one complete message (${formatBytes(result.bytes)}).`);activity('Received',`${formatBytes(result.bytes)} · ${Number(result.duration_ms).toFixed(2)} ms`);}catch(error){await handleError(error,'Receive failed',true);}finally{setBusy(false);}});
$('run-demo').addEventListener('click',async()=>{setBusy(true,'Running loopback…');try{const result=await api('/api/demo',{data:$('payload').value});const bytes=decode64(result.data_base64||'');state.sent+=bytes.length;state.received+=bytes.length;updateTotals();renderReceived(result);notice(`Real TCP round trip complete: ${formatBytes(bytes.length)} returned in ${Number(result.duration_ms).toFixed(2)} ms.`);activity('Loopback passed',`${formatBytes(bytes.length)} · real DS01 frames over TCP`);}catch(error){await handleError(error,'Demo failed');}finally{setBusy(false);}});
$('payload').addEventListener('input',updatePayloadSize);$('encoding').addEventListener('change',updatePayloadSize);
$('download').addEventListener('click',()=>{if(!state.lastBytes)return;const url=URL.createObjectURL(new Blob([state.lastBytes],{type:'application/octet-stream'}));const a=document.createElement('a');a.href=url;a.download='dirtyshare-message.bin';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
$('clear-activity').addEventListener('click',()=>{$('activity-list').replaceChildren();const item=document.createElement('li');item.className='activity-placeholder';item.textContent='Activity cleared. Your next event will appear here.';$('activity-list').append(item);});

function showHelp(which){const body=$('help-body');body.replaceChildren();$('help-title').textContent=which==='quickstart'?'CLI quickstart':'The DS01 wire protocol';
  const add=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;body.append(e);};
  if(which==='quickstart'){add('p','Use one Python package for the library, CLI, and local browser console. These commands run on your machine.');add('h3','Install from this checkout');add('pre','python -m pip install .');add('h3','Listen in one terminal');add('pre','dirtyshare recv tcp://127.0.0.1:9000');add('h3','Send from another terminal');add('pre','dirtyshare send tcp://127.0.0.1:9000 "hello"');add('h3','Launch this console');add('pre','dirtyshare web');add('p','A package has not been published to PyPI yet.');}
  else{add('p','Every message has an eight-byte header followed by its payload. This framing works with the C, C++, Rust, and Python implementations.');add('pre','DS01       · 4 bytes, protocol identifier\nlength     · 4 bytes, unsigned little-endian\npayload    · N bytes, unchanged');add('h3','A message containing “hi”');add('pre','44 53 30 31 02 00 00 00 68 69');add('p','Empty messages are valid. The browser talks to a local HTTP bridge, which opens TCP channels. Maximum console message: 1 MiB. Native shared-memory transport is on the roadmap.');}
  $('help-dialog').showModal();
}
$('show-quickstart').addEventListener('click',()=>showHelp('quickstart'));$('show-protocol').addEventListener('click',()=>showHelp('protocol'));$('show-protocol-inline').addEventListener('click',()=>showHelp('protocol'));$('close-help').addEventListener('click',()=>$('help-dialog').close());
async function initialize(){updatePayloadSize();setBusy(false);try{const result=await api('/api/status');$('version').textContent=`v${result.version}`;$('server-label').textContent='Local bridge ready';$('server-indicator').classList.add('ready');if(result.channels?.length){state.channel=result.channels[0];$('endpoint').value=state.channel.endpoint;$('role').value=state.channel.role;setBusy(false);activity('Channel restored',state.channel.endpoint);}}catch(error){$('server-label').textContent='Bridge unavailable';notice(error.message,true);}}
initialize();
