from __future__ import annotations
import threading
from fastapi import FastAPI,HTTPException,Request
from .inference import Predictor

app=FastAPI(title="NutriConsistNet V2 local inference");predictor=None;predict_lock=threading.Lock()
@app.on_event("startup")
def load_model():
    global predictor;predictor=Predictor()
@app.get("/health")
def health():return {"status":"ok","model":"NutriConsistNet V2","device":str(predictor.device) if predictor else None}
@app.post("/predict")
async def predict(request:Request):
    data=await request.body()
    if not data or len(data)>20_000_000:raise HTTPException(400,"image must be 1 byte to 20 MB")
    try:
        with predict_lock:return predictor.predict(data)
    except Exception as exc:raise HTTPException(400,f"invalid image: {exc}") from exc
