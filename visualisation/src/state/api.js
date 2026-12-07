const base='';
export async function meta(){return fetch(`${base}/api/v1/replay/meta`).then(r=>r.json())}
export async function state(index,model,personalised,availability){const p=new URLSearchParams({index,model,personalised,availability_aware:availability});return fetch(`${base}/api/v1/replay/state?${p}`).then(r=>r.json())}
export async function simulate(features,model,personalised,missing){return fetch(`${base}/api/v1/simulate`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({features,model,personalised,missing})}).then(r=>r.json())}
export async function upload(blob,sequence,latency){return fetch(`${base}/api/v1/frame?sequence=${sequence}&encoding_latency_ms=${latency}`,{method:'POST',headers:{'Content-Type':blob.type},body:blob}).then(r=>r.json())}
