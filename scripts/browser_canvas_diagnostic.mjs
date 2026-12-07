import {writeFileSync} from 'node:fs';
const port=Number(process.argv[2]),output=process.argv[3],urlPart=process.argv[4]||'127.0.0.1';
const tabs=await fetch(`http://127.0.0.1:${port}/json`).then(r=>r.json()),target=tabs.find(t=>t.type==='page'&&t.url.includes(urlPart));
if(!target)throw new Error(`No page matching ${urlPart}`);
const ws=new WebSocket(target.webSocketDebuggerUrl);await new Promise((ok,fail)=>{ws.onopen=ok;ws.onerror=fail});let id=0;const pending=new Map();ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id&&pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}};const call=(method,params={})=>new Promise(resolve=>{const n=++id;pending.set(n,resolve);ws.send(JSON.stringify({id:n,method,params}))});
await call('Runtime.enable');await call('Page.enable');await new Promise(r=>setTimeout(r,4000));
const diagnostic=await call('Runtime.evaluate',{expression:`(()=>{const c=document.querySelector('#scene, #pond, canvas');return {title:document.title,path:location.pathname,bodyClass:document.body.className,canvas:[c?.width,c?.height],stamp:document.querySelector('#stamp')?.textContent||'',dataUrlLength:c?.toDataURL('image/png').length||0,studioControls:document.querySelectorAll('.inspector input').length}})()`,returnByValue:true});
const shot=await call('Page.captureScreenshot',{format:'png',fromSurface:true});if(output)writeFileSync(output,Buffer.from(shot.result.data,'base64'));console.log(JSON.stringify(diagnostic.result.result.value));ws.close();
