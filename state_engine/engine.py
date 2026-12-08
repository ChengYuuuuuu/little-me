from __future__ import annotations
import json,threading
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
import pandas as pd
from .config import ACTIVITY_FEATURES,APPEARANCE_FEATURES,GROWTH_FEATURES,MODEL_VERSION,RUNTIME,STATE_INPUTS
from .fusion import fuse,visual_channels,clamp
from .plant_structure import generate_structure,structure_view
from .activity import extract_activity_features,load_daily_activity
from .ecosystem import CONFIG,EcosystemLifecycle,recovery_index

def iso_now(): return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def clean(v): return None if pd.isna(v) else float(v)

class PlantStateEngine:
    def __init__(self,plant_id="little-me",seed=71003,persist=True):
        self.plant_id=plant_id; self.seed=seed; self.persist=persist; self.lock=threading.RLock(); RUNTIME.mkdir(parents=True,exist_ok=True)
        self.path=RUNTIME/f"{plant_id}.json"; self.topology=generate_structure(plant_id,seed); self.growth={"maturity":.08,"branch_count":5,"branch_length_scale":.45,"trunk_thickness_scale":.55,"leaf_count":18,"last_growth_date":None}
        self.vitality={"value":.72,"last_update_utc":None,"model":"bounded_exponential_v1"}
        self.ecosystem=EcosystemLifecycle()
        if persist and self.path.exists():
            saved=json.loads(self.path.read_text(encoding="utf-8")); self.growth.update(saved.get("growth",{})); self.vitality.update(saved.get("vitality",{}));self.ecosystem=EcosystemLifecycle(saved.get("ecosystem"))
    def apply(self,timestamp,features,quality=None,model="C",personalised=True,commit=False,activity=None):
        with self.lock:
            fused=fuse(features,quality,model,personalised); date=str(timestamp)[:10]
            aq=quality or {}; recovery=[features.get(k) for k in ("G02","G03","A09") if features.get(k) is not None and aq.get(k,1)>0]
            movement=[features.get(k) for k in ACTIVITY_FEATURES[:3] if features.get(k) is not None and aq.get(k,1)>0]
            recovery_signal=float(np.mean(recovery)) if recovery else None; activity_signal=float(np.mean(movement)) if movement else None
            vitality_target=None if recovery_signal is None and activity_signal is None else clamp((.62*(recovery_signal if recovery_signal is not None else .5)+.38*(activity_signal if activity_signal is not None else .5)))
            if commit and vitality_target is not None:
                now=pd.Timestamp(timestamp); previous=pd.Timestamp(self.vitality["last_update_utc"]) if self.vitality["last_update_utc"] else now-pd.Timedelta(days=1)
                hours=max(0.,min(72.,(now-previous).total_seconds()/3600)); alpha=1-np.exp(-hours/72.)
                delta=np.clip((vitality_target-self.vitality["value"])*alpha,-.08,.08); self.vitality["value"]=clamp(self.vitality["value"]+delta); self.vitality["last_update_utc"]=str(timestamp)
            recovery_index_value=features.get("recovery_index");activity_index_value=features.get("activity_index");solar=features.get("solar_radiation_normalised")
            if commit:self.ecosystem.advance(date,recovery_index_value,activity_index_value,solar);self._save()
            visual=visual_channels(features,fused); visual.update({"hue":90+55*(visual["thermal"]-.5),"brightness":.35+.55*visual["luminosity"],"saturation":.35+.5*(1-visual["moisture"]*.25),"leaf_angle":-.25+.5*visual["moisture"],"leaf_shape":.6+.5*visual["rhythm"],"surface_gloss":.12+.65*visual["moisture"]})
            physical={"features":{k:features.get(k) for k in ACTIVITY_FEATURES},"quality":{k:aq.get(k,0) for k in ACTIVITY_FEATURES},"signal":activity_signal}
            return {"schema_version":"1.0","extensions_version":"ecosystem-island-v1","model_version":MODEL_VERSION,"timestamp_utc":str(timestamp),"plant_id":self.plant_id,"mode":"live" if commit else "replay","features":features,"feature_quality":quality or {},"fusion":fused,"growth":dict(self.growth),"recovery":{"signal":recovery_index_value,"quality":aq.get("recovery_index",0)},"physical_activity":{**physical,"index":activity_index_value},"ecosystem":dict(self.ecosystem.state),"vitality":{**self.vitality,"target":vitality_target,"quality":"missing" if vitality_target is None else "legacy"},"appearance":visual,"activity":activity or {"mode":"not_connected","predicted_class":None,"confidence":None,"activity_state":"unavailable","event_rate":None,"data_quality":"not_connected","timestamp_utc":None},"structure":structure_view(self.topology,self.growth)}
    def _save(self):
        if self.persist:
            tmp=self.path.with_suffix(".tmp"); tmp.write_text(json.dumps({"plant_id":self.plant_id,"seed":self.seed,"growth":self.growth,"vitality":self.vitality,"ecosystem":self.ecosystem.state},indent=2),encoding="utf-8"); tmp.replace(self.path)

class HistoricalReplay:
    def __init__(self):
        self.growth=pd.read_csv(STATE_INPUTS/"growth_normalised_candidates.csv"); self.appearance=pd.read_csv(STATE_INPUTS/"appearance_normalised_candidates.csv"); self.appearance["timestamp_utc"]=pd.to_datetime(self.appearance.timestamp_utc,utc=True); self.growth["date_utc"]=pd.to_datetime(self.growth.date_utc,utc=True)
        db=STATE_INPUTS.parent/"bonsai.db"
        self.physical_activity=extract_activity_features(load_daily_activity(db),as_of=None) if db.exists() else pd.DataFrame()
        sleep_path=STATE_INPUTS.parent/"processed"/"sleep_daily.csv";self.sleep_daily=pd.read_csv(sleep_path) if sleep_path.exists() else pd.DataFrame()
        if len(self.sleep_daily):self.sleep_daily["sleep_date_local"]=pd.to_datetime(self.sleep_daily.sleep_date_local)
        weather_path=STATE_INPUTS.parent/"processed"/"weather_hourly.csv";self.weather_hourly=pd.read_csv(weather_path) if weather_path.exists() else pd.DataFrame()
        if len(self.weather_hourly):
            self.weather_hourly["timestamp_utc"]=pd.to_datetime(self.weather_hourly.timestamp_utc,utc=True);daily=self.weather_hourly.set_index("timestamp_utc").precipitation.resample("1D").sum();run=0;days=[]
            for value in daily:run=run+1 if value<=0 else 0;days.append(run)
            self.dry_days=pd.Series(days,index=daily.index)
        appearance_raw=STATE_INPUTS/"appearance_hourly.csv";self.appearance_raw=pd.read_csv(appearance_raw) if appearance_raw.exists() else pd.DataFrame()
        if len(self.appearance_raw):self.appearance_raw["timestamp_utc"]=pd.to_datetime(self.appearance_raw.timestamp_utc,utc=True)
    def timeline(self,model="C",personalised=True,availability_aware=False):
        engine=PlantStateEngine("replay",71003,persist=False); states=[]
        for _,row in self.appearance.iterrows():
            ts=row.timestamp_utc; day=self.growth[self.growth.date_utc<=ts.normalize()].tail(1); features={k:clean(row.get(k)) for k in APPEARANCE_FEATURES}; quality={k:clean(row.get(f"{k}_quality_candidate")) or 0 for k in APPEARANCE_FEATURES}
            if len(day):
                d=day.iloc[0]; features.update({k:clean(d.get(k)) for k in GROWTH_FEATURES}); quality.update({k:clean(d.get(f"{k}_quality_candidate")) or 0 for k in GROWTH_FEATURES})
                sleep=self.sleep_daily[self.sleep_daily.sleep_date_local<=ts.tz_localize(None).normalize()].tail(1) if len(self.sleep_daily) else pd.DataFrame()
                continuity=None
                if len(sleep):
                    sr=sleep.iloc[0];asleep=clean(sr.get("main_sleep_duration_minutes"));awake=clean(sr.get("awake_duration_minutes"));den=(asleep or 0)+(awake or 0);continuity=(asleep/den) if asleep is not None and awake is not None and den else None
                ri,rq=recovery_index(features.get("G02"),continuity,None if features.get("G03") is None else 1-features["G03"]);features["recovery_index"]=ri;quality["recovery_index"]=rq;features["sleep_continuity_score"]=continuity
            if len(self.physical_activity):
                # The current calendar day is incomplete at every hourly replay point.
                completed=self.physical_activity[self.physical_activity.activity_date<ts.tz_localize(None).normalize()].tail(1)
                if len(completed):
                    p=completed.iloc[0]; features.update({k:clean(p.get(k)) for k in ACTIVITY_FEATURES}); quality.update({k:clean(p.get(f"{k}_quality")) or 0 for k in ACTIVITY_FEATURES});features["activity_index"]=clean(p.activity_index);quality["activity_index"]=clean(p.activity_index_quality) or 0
            if len(self.weather_hourly):
                wr=self.weather_hourly[self.weather_hourly.timestamp_utc<=ts].tail(1)
                if len(wr):
                    w=wr.iloc[0];features["wind_speed_normalised"]=clamp(float(w.wind_speed_10m)/CONFIG["normalisation"]["wind_speed_kmh"][1]);quality["wind_speed_normalised"]=1;features["rain_intensity_normalised"]=clamp(1-np.exp(-max(0,float(w.precipitation))/2));quality["rain_intensity_normalised"]=1
                dry=self.dry_days[self.dry_days.index<=ts.normalize()].tail(1);features["days_without_rain"]=float(dry.iloc[0]) if len(dry) else None;features["water_availability"]=None if not len(dry) else clamp(1-float(dry.iloc[0])/CONFIG["water"]["dry_after_days_without_rain"]);quality["water_availability"]=1 if len(dry) else 0
            features["solar_radiation_normalised"]=None;quality["solar_radiation_normalised"]=0
            if len(self.appearance_raw):
                hr=self.appearance_raw[self.appearance_raw.timestamp_utc<=ts].tail(1)
                bpm=clean(hr.iloc[0].get("heart_rate_30min_causal_mean_bpm")) if len(hr) else None;coverage=clean(hr.iloc[0].get("hr_30min_coverage")) if len(hr) else 0
                features["heart_rate_normalised"]=None if bpm is None else clamp((bpm-CONFIG["normalisation"]["heart_rate_bpm"][0])/(CONFIG["normalisation"]["heart_rate_bpm"][1]-CONFIG["normalisation"]["heart_rate_bpm"][0]));quality["heart_rate_normalised"]=coverage or 0
            if availability_aware:
                # Historical weather was retrieved after the analysis window; HR is not selected.
                for k in ["A01","A02","A03","A04","A05","A06","G05","G06","G07"]: quality[k]=0
                if ts<pd.Timestamp("2026-11-21T20:57:56Z"):
                    for k in ["G02","G03","A09"]: quality[k]=0
            # Advance once on the first available record of each day. The lifecycle
            # guards against duplicate dates, so replay no longer depends on an
            # exact 23:00 sample being present in the historical time series.
            engine.ecosystem.advance(str(ts)[:10],features.get("recovery_index"),features.get("activity_index"),features.get("solar_radiation_normalised"))
            state=engine.apply(ts.isoformat(),features,quality,model,personalised,commit=False); states.append(state)
        return states
