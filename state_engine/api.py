from __future__ import annotations
import asyncio,csv,json,threading,time,urllib.request,urllib.error,uuid
from functools import lru_cache
from pathlib import Path
from fastapi import FastAPI,HTTPException,Request,WebSocket
from fastapi.responses import FileResponse,JSONResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from .config import ROOT
from .engine import HistoricalReplay,PlantStateEngine,iso_now
from .activity import latest_activity_payload
from .pet import PetState,replay_view
from .evolution import DIMENSIONS,CHARACTERS,replay_state as evolution_replay_state,select_form
from .events import add_acoustic,add_feeding,recent_events
import pandas as pd

app=FastAPI(title="Digital Companion State API",version="1.0.0")
replay=HistoricalReplay(); live=PlantStateEngine(); latest_frame={"bytes":None,"content_type":None,"timestamp_utc":None,"sequence":0,"encoded_size":0,"encoding_latency_ms":None,"generated_at_ms":None,"render_fps":None,"upload_fps":0.}
current_live=None;current_activity=None;pet=PetState()
device_source={"mode":"historical","replay_index":-1,"studio":None,"updated_at":None}
pending_food={};food_lock=threading.Lock()
frame_lock=threading.Lock(); metrics_lock=threading.Lock(); last_frame_received_monotonic=None
METRICS_DIR=ROOT/"outputs"; PC_METRICS=METRICS_DIR/"device_metrics_pc.csv"; ESP_METRICS=METRICS_DIR/"device_metrics_esp32.csv"

def append_csv(path:Path,row:dict):
    with metrics_lock:
        path.parent.mkdir(parents=True,exist_ok=True);new=not path.exists()
        with path.open("a",newline="",encoding="utf-8") as handle:
            writer=csv.DictWriter(handle,fieldnames=list(row));
            if new: writer.writeheader()
            writer.writerow(row)

@lru_cache(maxsize=12)
def timeline(model="C",personalised=True,availability=False): return replay.timeline(model,personalised,availability)

@app.get("/api/v1/health")
def health(): return {"status":"ok","service":"little-me","schema_version":"1.0","replay_hours":len(replay.appearance),"frame_sequence":latest_frame["sequence"]}

@app.get("/api/v1/replay/meta")
def replay_meta(): return {"start":replay.appearance.timestamp_utc.iloc[0].isoformat(),"end":replay.appearance.timestamp_utc.iloc[-1].isoformat(),"hours":len(replay.appearance),"days":len(replay.growth),"models":["A","B","C"],"modes":["retrospective","availability-aware"]}

@lru_cache(maxsize=1)
def evolution_sources():
    weather=pd.read_csv(ROOT/"data"/"processed"/"weather_daily.csv")
    sleep=pd.read_csv(ROOT/"data"/"processed"/"sleep_daily.csv")
    return weather,sleep,replay.physical_activity

@app.get("/api/v1/evolution/meta")
def evolution_meta():
    weather,_,_=evolution_sources()
    return {"start":weather.date_utc.iloc[0],"end":weather.date_utc.iloc[-1],"days":len(weather),
            "dimensions":list(DIMENSIONS),"characters":CHARACTERS}

@app.get("/api/v1/evolution/replay")
def evolution_replay(index:int=0):
    return evolution_replay_cached(index)

@lru_cache(maxsize=32)
def evolution_replay_cached(index:int):
    weather,sleep,activity=evolution_sources()
    if not 0<=index<len(weather):raise HTTPException(404,"evolution replay day out of range")
    return evolution_replay_state(weather,sleep,activity,weather.date_utc.iloc[index])

class EvolutionSimulation(BaseModel):
    scores:dict[str,float]={};quality:dict[str,float]={};day:int=7;locked_adult:str|None=None

@app.post("/api/v1/evolution/simulate")
def evolution_simulate(body:EvolutionSimulation):
    scores={dimension:max(0.,min(100.,float(body.scores.get(dimension,50)))) for dimension in DIMENSIONS}
    quality={dimension:max(0.,min(1.,float(body.quality.get(dimension,1)))) for dimension in DIMENSIONS}
    form=select_form(scores,quality,max(1,min(7,body.day)),body.locked_adult)
    return {"schema_version":"little-me-seven-v1","mode":"studio","evolution_day":max(1,min(7,body.day)),
            "progress":max(1,min(7,body.day))/7,"scores":scores,"quality":quality,
            "status":{dimension:"manual" for dimension in DIMENSIONS},"raw":{},"form":form}

class DeviceSource(BaseModel):
    mode:str="historical";replay_index:int=-1;studio:EvolutionSimulation|None=None

@app.post("/api/v1/device/source")
def set_device_source(body:DeviceSource):
    if body.mode not in {"historical","studio"}:raise HTTPException(400,"mode must be historical or studio")
    device_source.update({"mode":body.mode,"replay_index":body.replay_index,"studio":body.studio.model_dump() if body.studio else None,"updated_at":iso_now()})
    return device_source

@app.get("/api/v1/device/state")
def device_state():
    if device_source["mode"]=="studio" and device_source["studio"]:
        body=EvolutionSimulation(**device_source["studio"]);state=evolution_simulate(body)
    else:
        weather,sleep,activity=evolution_sources();index=device_source["replay_index"]
        if index<0:index=len(weather)-1
        index=max(0,min(index,len(weather)-1));state=evolution_replay_state(weather,sleep,activity,weather.date_utc.iloc[index])
    state["interaction"]=current_activity;state["body_condition"]=pet.state.get("body_condition",50)
    state["device_source"]=device_source["mode"]
    return state

@app.get("/api/v1/device/pet-state")
def device_pet_state():
    state=device_state();form=state.get("form") or {};interaction=(pet.state.get("interactions") or [])[-1:] or [None]
    feeding=(pet.state.get("feeding",{}).get("events") or [])[-1:] or [None];sound=interaction[0];meal=feeding[0]
    sound_time=(sound or {}).get("timestamp_utc","");meal_time=(meal or {}).get("timestamp_utc","")
    event=None
    if sound and sound_time>=meal_time:
        kind=sound.get("kind","");event={"id":sound.get("key"),"type":"cough" if kind=="Respiratory Sounds" else "happy"}
    elif meal:event={"id":meal.get("submission_id") or f"feed:{meal_time}","type":"feeding"}
    evolution_id=f"evolution:{state.get('evolution_day')}:{form.get('character_id')}"
    return {"version":1,"sprite":form.get("sprite","neutral.png"),"name":form.get("character_name","Little Me"),
            "stage":form.get("stage","neutral"),"day":state.get("evolution_day",1),"progress":state.get("progress",0),
            "body_condition":state.get("body_condition",50),"event":event,"evolution_event_id":evolution_id}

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
    pet.observe(current_live)
    return current_live

@app.get("/api/v1/state/current")
def get_live():
    if current_live is None: raise HTTPException(404,"no live state has been committed")
    return current_live

@app.post("/api/v1/activity/current")
async def update_activity(request:Request):
    global current_activity
    event=await request.json()
    if event.get("predicted_class") in {"Typing","Unknown / No activity",None}:
        return {"status":"ignored","reason":"class excluded from gameplay"}
    view=pet.interact(event);accepted=view.get("accepted_event")
    if not accepted:return {"status":"ignored","reason":"confidence, intensity, overlap or cooldown"}
    current_activity=event
    labels={"Laughter":"Laughter","Vocal & Musical Sounds":"Singing","Respiratory Sounds":"Cough"};delta=accepted["reward"] or accepted["body_condition_delta"]
    add_acoustic({"key":accepted["key"],"timestamp_utc":accepted["timestamp_utc"],"event_type":labels.get(accepted["kind"],accepted["kind"]),
                  "intensity":accepted["intensity"],"confidence":accepted["confidence"],"score_name":"Affinity" if accepted["reward"] else "Body Condition","score_change":delta})
    return {"status":"accepted","pet":view}

@app.get("/api/v1/activity/current")
def get_current_activity():
    if current_activity is None: raise HTTPException(404,"no live acoustic classification")
    return current_activity

@app.get("/api/v1/pet/replay")
def pet_replay(index:int=0,model:str="C",personalised:bool=True,availability_aware:bool=False):
    states=timeline(model,personalised,availability_aware)
    if not states:raise HTTPException(404,"replay data unavailable")
    index=max(0,min(index,len(states)-1))
    return replay_view(states,index)

@app.get("/api/v1/pet/current")
def pet_current():
    if current_live is None:raise HTTPException(404,"no live pet observation")
    return pet.view(current_live)

class FeedingEvent(BaseModel):
    emoji:str;source:str="manual"

@app.post("/api/v1/pet/feed")
def pet_feed(body:FeedingEvent):
    try:return pet.feed(body.emoji,body.source)
    except ValueError as exc:raise HTTPException(400,str(exc)) from exc

@app.post("/api/v1/food/predict")
async def food_predict(request:Request):
    data=await request.body()
    if not data or len(data)>20_000_000:raise HTTPException(400,"image must be 1 byte to 20 MB")
    def infer():
        call=urllib.request.Request("http://127.0.0.1:8001/predict",data=data,headers={"Content-Type":request.headers.get("content-type","image/jpeg")},method="POST")
        with urllib.request.urlopen(call,timeout=60) as response:return json.loads(response.read())
    try:prediction=await asyncio.to_thread(infer)
    except (urllib.error.URLError,TimeoutError) as exc:raise HTTPException(503,"food inference service unavailable; run start_device_display.ps1") from exc
    prediction_id=uuid.uuid4().hex
    with food_lock:
        pending_food[prediction_id]={"prediction":prediction,"created":time.monotonic()}
        expired=[key for key,value in pending_food.items() if time.monotonic()-value["created"]>900]
        for key in expired:pending_food.pop(key,None)
    return {"prediction_id":prediction_id,"prediction":prediction,"disclaimer":"Uncertain estimate for fictional gameplay only; not medical or nutritional advice."}

class FoodConfirmation(BaseModel):
    prediction_id:str;calories:float

@app.post("/api/v1/food/confirm")
def food_confirm(body:FoodConfirmation):
    with food_lock:pending=pending_food.pop(body.prediction_id,None)
    if pending is None:raise HTTPException(409,"prediction already confirmed or expired")
    calories=max(0.,float(body.calories));prediction=pending["prediction"];stamp=iso_now()
    add_feeding(body.prediction_id,stamp,float(prediction["calories"]),calories)
    view=pet.feed_calories(prediction,confirmed_calories=calories,submission_id=body.prediction_id)
    return {"status":"recorded","pet":view}

@app.get("/api/v1/game/live")
def game_live():
    acoustic,feeding,totals=recent_events();today=iso_now()[:10];today_calories=next((x["calories"] for x in totals if x["date"]==today),0.)
    return {"pet":pet.view(current_live),"latest_acoustic":current_activity,"acoustic_events":acoustic,"feeding_events":feeding,"daily_calories":totals,
            "calorie_score":round(min(100.,today_calories/20.),2),"today_calories":today_calories}

@app.post("/api/v1/pet/simulate")
def pet_simulate(body:Simulation):
    features={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09","P01","P02","P03","P04","P05","P06"]};features.update(body.features);quality={k:1. for k in features};quality.update(body.quality)
    source=PlantStateEngine("pet-synthetic",71003,persist=False).apply(iso_now(),features,quality,body.model,body.personalised,False,None)
    temporary=PetState(persist=False)
    return temporary.observe(source)

@app.post("/api/v1/simulate")
def simulate(body:Simulation):
    features={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09","P01","P02","P03","P04","P05","P06"]}; features.update(body.features); quality={k:1. for k in features}; quality.update(body.quality)
    if body.missing:
        for k in ["A03","A05","G03"]: quality[k]=0
    return PlantStateEngine("synthetic",71003,persist=False).apply(iso_now(),features,quality,body.model,body.personalised,False,{"mode":"synthetic","activity_state":"synthetic_test","predicted_class":None,"confidence":None,"event_rate":None,"data_quality":"synthetic","timestamp_utc":iso_now()})

@app.post("/api/v1/frame")
async def upload_frame(request:Request,sequence:int=0,encoding_latency_ms:float=0,generated_at_ms:float|None=None,render_fps:float|None=None):
    global last_frame_received_monotonic
    data=await request.body()
    if len(data)>2_000_000: raise HTTPException(413,"frame too large")
    now=time.monotonic();upload_fps=0. if last_frame_received_monotonic is None else 1/max(.001,now-last_frame_received_monotonic);last_frame_received_monotonic=now;received=iso_now()
    with frame_lock:latest_frame.update({"bytes":data,"content_type":request.headers.get("content-type","image/jpeg"),"timestamp_utc":received,"sequence":sequence,"encoded_size":len(data),"encoding_latency_ms":encoding_latency_ms,"generated_at_ms":generated_at_ms,"render_fps":render_fps,"upload_fps":upload_fps})
    append_csv(PC_METRICS,{"received_at_utc":received,"frame_id":sequence,"generated_at_browser_ms":generated_at_ms,"render_fps":render_fps,"encoding_ms":round(encoding_latency_ms,3),"jpeg_bytes":len(data),"upload_fps":round(upload_fps,3)})
    return {k:v for k,v in latest_frame.items() if k!="bytes"}

@app.get("/api/v1/frame/latest")
def frame_latest(request:Request):
    with frame_lock: frame=dict(latest_frame)
    if frame["bytes"] is None: raise HTTPException(404,"no frame captured")
    etag=f'"{frame["sequence"]}"'
    headers={"ETag":etag,"Cache-Control":"no-store","X-Frame-Sequence":str(frame["sequence"]),"X-Frame-Timestamp":frame["timestamp_utc"]}
    if request.headers.get("if-none-match")==etag:return Response(status_code=304,headers=headers)
    return Response(frame["bytes"],media_type=frame["content_type"],headers=headers)

@app.get("/api/v1/frame/meta")
def frame_meta(): return {k:v for k,v in latest_frame.items() if k!="bytes"}

@app.post("/api/v1/frame/device-metrics")
async def device_metrics(request:Request):
    body=await request.json();allowed=("frame_id","download_ms","decode_ms","display_ms","display_fps","free_heap","minimum_free_heap","largest_free_block","free_psram","download_failures","dropped_frames")
    row={"received_at_utc":iso_now(),**{key:body.get(key) for key in allowed}};append_csv(ESP_METRICS,row);return {"status":"ok"}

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
    if (DIST/"sprites").exists(): app.mount("/sprites",StaticFiles(directory=DIST/"sprites"),name="sprites")
    @app.get("/")
    def index(): return FileResponse(DIST/"index.html",headers={"Cache-Control":"no-store"})
    @app.get("/device")
    def device(): return FileResponse(DIST/"index.html",headers={"Cache-Control":"no-store"})
    @app.get("/studio")
    def studio(): return FileResponse(DIST/"index.html",headers={"Cache-Control":"no-store"})

def main():
    import uvicorn; uvicorn.run("state_engine.api:app",host="127.0.0.1",port=8000,reload=False)
if __name__=="__main__": main()
