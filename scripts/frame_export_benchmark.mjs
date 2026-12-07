const port=Number(process.argv[2]||9222);
const tabs=await fetch(`http://127.0.0.1:${port}/json`).then(r=>r.json());
const target=tabs.find(t=>t.type==='page'&&t.url.includes('127.0.0.1'))||tabs.find(t=>t.type==='page'); if(!target)throw new Error('No browser page');
const ws=new WebSocket(target.webSocketDebuggerUrl); await new Promise((ok,fail)=>{ws.onopen=ok;ws.onerror=fail});
let id=0;const pending=new Map();ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id&&pending.has(m.id)){pending.get(m.id)(m);pending.delete(m.id)}};
function call(method,params={}){return new Promise(resolve=>{const n=++id;pending.set(n,resolve);ws.send(JSON.stringify({id:n,method,params}))})}
await call('Runtime.enable'); await new Promise(r=>setTimeout(r,2500));
const expression=`(async()=>{const canvas=document.querySelector('#scene, #pond, canvas');const out=[];for(const type of ['image/jpeg','image/png']){for(const quality of type==='image/jpeg'?[0.55,0.75,0.9]:[1]){const samples=[];for(let i=0;i<12;i++){const t=performance.now();const blob=await new Promise(r=>canvas.toBlob(r,type,quality));samples.push({bytes:blob.size,ms:performance.now()-t})}out.push({format:type,quality,frames:samples})}}return out})()`;
const result=await call('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
const diagnostic=await call('Runtime.evaluate',{expression:`(()=>{const c=document.querySelector('#scene, #pond, canvas');return {title:document.title,bodyClass:document.body.className,canvas:[c?.width,c?.height],stateText:document.querySelector('#stamp')?.textContent||'',dataUrlLength:c?.toDataURL('image/png').length}})()`,returnByValue:true});
if(process.argv[3]){const {writeFileSync}=await import('node:fs');const shot=await call('Runtime.evaluate',{expression:`document.querySelector('#scene, #pond, canvas')?.toDataURL('image/png')`,returnByValue:true});const value=shot.result?.result?.value;if(value)writeFileSync(process.argv[3],Buffer.from(value.split(',')[1],'base64'));else console.error(JSON.stringify({captureError:shot}))}
console.log(JSON.stringify({frames:result.result?.result?.value||result,diagnostic:diagnostic.result?.result?.value||diagnostic}));ws.close();
