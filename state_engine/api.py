from __future__ import annotations
import asyncio,json,time
from functools import lru_cache
from pathlib import Path
from fastapi import FastAPI,HTTPException,Request,WebSocket
from fastapi.responses import FileResponse,JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .config import ROOT
from .engine import HistoricalReplay,PlantStateEngine,iso_now
from .activity import latest_activity_payload

app=FastAPI(title="Digital Companion State API",version="1.0.0")
replay=HistoricalReplay(); live=PlantStateEngine(); latest_frame={"bytes":None,"content_type":None,"timestamp_utc":None,"sequence":0,"encoded_size":0,"encoding_latency_ms":None}
current_live=None

@lru_cache(maxsize=12)
def timeline(model="C",personalised=True,availability=False): return replay.timeline(model,personalised,availability)

@app.get("/api/v1/health")
def health(): return {"status":"ok","schema_version":"1.0","replay_hours":len(replay.appearance),"frame_sequence":latest_frame["sequence"]}

@app.get("/api/v1/replay/meta")
def replay_meta(): return {"start":replay.appearance.timestamp_utc.iloc[0].isoformat(),"end":replay.appearance.timestamp_utc.iloc[-1].isoformat(),"hours":len(replay.appearance),"days":len(replay.growth),"models":["A","B","C"],"modes":["retrospective","availability-aware"]}

@app.get("/api/v1/activity/latest")
def activity_latest():
    values,quality=latest_activity_payload(replay.physical_activity)
    if not values: raise HTTPException(404,"no completed activity day")
    row=replay.physical_activity.loc[replay.physical_activity.is_completed_day].tail(1).iloc[0]
    return {"activity_date":row.activity_date.date().isoformat(),"features":values,"quality":quality,"quality_note":row.quality_note}

@app.get("/api/v1/replay/state")
def replay_state(index:int=0,model:str="C",personalised:bool=True,availability_aware:bool=False):
    if model not in {"A","B","C"}: raise HTTPException(400,"model must be A, B or C")
    states=timeline(model,personalised,availability_aware)
    if not 0<=index<len(states): raise HTTPException(404,"replay index out of range")
    return states[index]

class Simulation(BaseModel):
    features:dict[str,float|None]={}; quality:dict[str,float]={}; model:str="C"; personalised:bool=True; missing:bool=False

class StateUpdate(BaseModel):
    timestamp_utc:str; features:dict[str,float|None]; quality:dict[str,float]={}; model:str="C"; personalised:bool=True; activity:dict|None=None

@app.post("/api/v1/state/update")
def update_live(body:StateUpdate):
    global current_live
    current_live=live.apply(body.timestamp_utc,body.features,body.quality,body.model,body.personalised,True,body.activity)
    return current_live

@app.get("/api/v1/state/current")
def get_live():
    if current_live is None: raise HTTPException(404,"no live state has been committed")
    return current_live

@app.post("/api/v1/simulate")
def simulate(body:Simulation):
    features={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09","P01","P02","P03","P04","P05","P06"]}; features.update(body.features); quality={k:1. for k in features}; quality.update(body.quality)
    if body.missing:
        for k in ["A03","A05","G03"]: quality[k]=0
    return PlantStateEngine("synthetic",71003,persist=False).apply(iso_now(),features,quality,body.model,body.personalised,False,{"mode":"synthetic","activity_state":"synthetic_test","predicted_class":None,"confidence":None,"event_rate":None,"data_quality":"synthetic","timestamp_utc":iso_now()})

@app.post("/api/v1/frame")
async def upload_frame(request:Request,sequence:int=0,encoding_latency_ms:float=0):
    data=await request.body()
    if len(data)>2_000_000: raise HTTPException(413,"frame too large")
    latest_frame.update({"bytes":data,"content_type":request.headers.get("content-type","image/jpeg"),"timestamp_utc":iso_now(),"sequence":sequence,"encoded_size":len(data),"encoding_latency_ms":encoding_latency_ms})
    return {k:v for k,v in latest_frame.items() if k!="bytes"}

@app.get("/api/v1/frame/latest")
def frame_latest():
    if latest_frame["bytes"] is None: raise HTTPException(404,"no frame captured")
    return Response(latest_frame["bytes"],media_type=latest_frame["content_type"],headers={"X-Frame-Sequence":str(latest_frame["sequence"]),"X-Frame-Timestamp":latest_frame["timestamp_utc"]})

@app.get("/api/v1/frame/meta")
def frame_meta(): return {k:v for k,v in latest_frame.items() if k!="bytes"}

@app.websocket("/api/v1/ws/state")
async def ws_state(ws:WebSocket):
    await ws.accept(); i=0
    try:
        while True:
            await ws.send_json(timeline("C",True,False)[i%360]); i+=1; await asyncio.sleep(1)
    except Exception: pass

DIST=ROOT/"visualisation"/"dist"
if DIST.exists():
    app.mount("/assets",StaticFiles(directory=DIST/"assets"),name="assets")
    if (DIST/"models").exists(): app.mount("/models",StaticFiles(directory=DIST/"models"),name="models")
    if (DIST/"sprites").exists(): app.mount("/sprites",StaticFiles(directory=DIST/"sprites"),name="sprites")
    @app.get("/")
    def index(): return FileResponse(DIST/"index.html")
    @app.get("/device")
    def device(): return FileResponse(DIST/"index.html")
    @app.get("/studio")
    def studio(): return FileResponse(DIST/"index.html")
    @app.get("/legacy-tree")
    def legacy_tree(): return FileResponse(DIST/"index.html")
    @app.get("/legacy-pond-3d")
    def legacy_pond_3d(): return FileResponse(DIST/"index.html")

def main():
    import uvicorn; uvicorn.run("state_engine.api:app",host="127.0.0.1",port=8000,reload=False)
if __name__=="__main__": main()
