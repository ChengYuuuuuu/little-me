"""Seven-dimensional Little Me evolution engine.

All functions are deterministic and side-effect free. Historical calibration
anchors are explicitly labelled retrospective and must not be reused as causal
live baselines without a completed personal calibration period.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Iterable

import numpy as np
import pandas as pd

DIMENSIONS = ("sunshine", "rainfall", "temperature", "sleep", "calories", "expenditure", "affinity")
LABELS = {"sunshine":"Sunshine", "rainfall":"Rainfall", "temperature":"Temperature", "sleep":"Sleep",
          "calories":"Calorie intake", "expenditure":"Energy expenditure", "affinity":"Affinity"}

CHARACTERS = {
    "sun_knight": {"name":"Sun Knight", "sprite":"strong.png", "parent":"sun", "high":("sunshine","expenditure","sleep")},
    "rainbow_fairy": {"name":"Rainbow Fairy", "sprite":"rainbow.png", "parent":"sun", "high":("sunshine","rainfall","affinity")},
    "flame_dumpling": {"name":"Flame Dumpling", "sprite":"dumpling.png", "parent":"flame", "high":("temperature","calories"), "low":("expenditure",)},
    "lava_giant": {"name":"Lava Giant", "sprite":"lava.png", "parent":"flame", "high":("temperature","expenditure","calories")},
    "rain_night_ghost": {"name":"Rain Night Ghost", "sprite":"ghost.png", "parent":"rain", "high":("rainfall",), "low":("sleep","affinity")},
    "thunder_beast": {"name":"Thunder Beast", "sprite":"thunder.png", "parent":"rain", "high":("rainfall","expenditure","sleep")},
    "cloud_mushroom": {"name":"Cloud Mushroom", "sprite":"mushroom.png", "parent":"cloud", "high":("rainfall",), "low":("sunshine","expenditure")},
    "midnight_cat": {"name":"Midnight Cat", "sprite":"midnight.png", "parent":"cloud", "low":("sunshine","sleep","calories")},
    "crystal_fairy": {"name":"Crystal Fairy", "sprite":"crystal.png", "parent":"frost", "high":("sleep",), "low":("temperature","calories")},
    "snowball_baby": {"name":"Snowball Baby", "sprite":"snowball.png", "parent":"frost", "high":("calories",), "low":("temperature","expenditure")},
    "heart_beast": {"name":"Heart Beast", "sprite":"heart.png", "parent":"horn", "high":("calories","expenditure","affinity")},
    "desert_wanderer": {"name":"Desert Wanderer", "sprite":"desert.png", "parent":"horn", "high":("temperature",), "low":("rainfall","calories")},
}
TEENS = {"sun":("light","sun.png"), "flame":("light","flame.png"), "rain":("mist","rain.png"),
         "cloud":("mist","cloud.png"), "frost":("spirit","frost.png"), "horn":("spirit","horn.png")}
CHILDREN = {"light":"light.png", "mist":"mist.png", "spirit":"spirit.png"}

def clamp(value: float, low=0., high=100.) -> float:
    return max(low, min(high, float(value)))

def piecewise(value: float, anchors: Iterable[tuple[float,float]]) -> float:
    points=list(anchors); x=float(value)
    if x <= points[0][0]: return float(points[0][1])
    if x >= points[-1][0]: return float(points[-1][1])
    for (x0,y0),(x1,y1) in zip(points,points[1:]):
        if x <= x1:
            return clamp(y0+(y1-y0)*(x-x0)/(x1-x0))
    return float(points[-1][1])

MAPPINGS = {
    "sunshine": ((0,0),(4.02,30),(4.81,50),(7.56,70),(10,100)),
    "rainfall": ((0,0),(.5,30),(2,50),(5,70),(20,100)),
    "temperature": ((-2,0),(8,30),(16,50),(24,70),(32,100)),
    "sleep": ((240,0),(360,30),(420,50),(480,70),(600,100)),
    "expenditure": ((376,0),(544.7,30),(601.8,50),(648.7,70),(832,100)),
}

def map_measurement(dimension: str, value: float) -> float:
    return piecewise(value, MAPPINGS[dimension])

def stage_for_day(day: int) -> tuple[str,int]:
    if day <= 1: return "neutral",1
    if day <= 3: return "child",3
    if day <= 6: return "teen",6
    return "adult",12

def _prototype(character: dict) -> tuple[dict,dict]:
    target={d:50. for d in DIMENSIONS}; weight={d:.15 for d in DIMENSIONS}
    for d in character.get("high",()): target[d]=85.;weight[d]=1.
    for d in character.get("low",()): target[d]=15.;weight[d]=1.
    return target,weight

def match(scores: dict, qualities: dict) -> list[dict]:
    ranked=[]
    for key,character in CHARACTERS.items():
        target,weights=_prototype(character); numerator=denominator=0.;missing=0
        required=set(character.get("high",()))|set(character.get("low",()))
        for dimension in DIMENSIONS:
            quality=clamp(qualities.get(dimension,0),0,1)
            # Baseline-imputed values remain usable but less influential.
            effective=quality*weights[dimension]
            if dimension in required and quality <= 0: missing+=1
            numerator += effective*((float(scores.get(dimension,50))-target[dimension])/100)**2
            denominator += effective
        distance=(numerator/denominator if denominator else 1)+.12*missing
        ranked.append({"id":key,"name":character["name"],"sprite":character["sprite"],
                       "parent":character["parent"],"distance":distance,"similarity":math.exp(-6*distance)})
    return sorted(ranked,key=lambda item:(-item["similarity"],item["id"]))

def select_form(scores: dict, qualities: dict, day: int, locked_adult: str|None=None) -> dict:
    stage,count=stage_for_day(day); ranked=match(scores,qualities)
    if stage=="neutral": key="neutral";name="Neutral";sprite="neutral.png";path=["neutral"]
    elif stage=="adult":
        winner=next((x for x in ranked if x["id"]==locked_adult),ranked[0]);key=winner["id"];name=winner["name"];sprite=winner["sprite"]
        teen=winner["parent"];path=["neutral",TEENS[teen][0],teen,key]
    elif stage=="teen":
        best={}
        for candidate in ranked: best.setdefault(candidate["parent"],candidate)
        winner=sorted(best.values(),key=lambda x:(-x["similarity"],x["parent"]))[0];key=winner["parent"];name=key.replace('_',' ').title();sprite=TEENS[key][1];path=["neutral",TEENS[key][0],key]
    else:
        groups={}
        for candidate in ranked:
            child=TEENS[candidate["parent"]][0];groups.setdefault(child,candidate)
        winner=sorted(groups.items(),key=lambda x:(-x[1]["similarity"],x[0]))[0];key=winner[0];name=key.title();sprite=CHILDREN[key];path=["neutral",key]
    return {"stage":stage,"form_count":count,"character_id":key,"character_name":name,"sprite":sprite,
            "path":path,"rankings":ranked,"adult_locked":stage=="adult"}

def _quality_value(value, default=0.):
    return default if value is None or pd.isna(value) else float(value)

def historical_days(weather: pd.DataFrame, sleep: pd.DataFrame, activity: pd.DataFrame,
                    through: str|pd.Timestamp) -> list[dict]:
    """Build causal daily records; only rows available on/before `through` are used."""
    end=pd.Timestamp(through).tz_localize(None).normalize(); w=weather.copy();s=sleep.copy();a=activity.copy()
    w["day"]=pd.to_datetime(w.date_utc).dt.normalize();s["day"]=pd.to_datetime(s.sleep_date_local).dt.normalize();a["day"]=pd.to_datetime(a.activity_date).dt.normalize()
    w=w[w.day<=end].sort_values("day");s=s[s.day<=end].sort_values("day");a=a[a.day<end].sort_values("day")
    sleep_by={r.day:r for _,r in s.iterrows()}; activity_by={r.day:r for _,r in a.iterrows()}
    records=[]
    for _,row in w.iterrows():
        sr=sleep_by.get(row.day); ar=activity_by.get(row.day)
        raw={"sunshine":float(row.total_sunshine_duration)/3600,"rainfall":float(row.total_precipitation),"temperature":float(row.mean_temperature_2m),
             "sleep":None if sr is None else float(sr.total_sleep_duration_minutes),"calories":None,
             "expenditure":None if ar is None or pd.isna(ar.get("P05_raw")) else float(ar.P05_raw),"affinity":None}
        quality={"sunshine":float(row.coverage),"rainfall":float(row.coverage),"temperature":float(row.coverage),
                 "sleep":0 if sr is None else 1.,"calories":.35,"expenditure":0 if raw["expenditure"] is None else float(ar.get("P05_quality",1)),"affinity":.35}
        status={d:"measured" for d in DIMENSIONS};status["calories"]=status["affinity"]="baseline-imputed"
        values={d:(50. if d in {"calories","affinity"} else (None if raw[d] is None else map_measurement(d,raw[d]))) for d in DIMENSIONS}
        records.append({"date":row.day.date().isoformat(),"raw":raw,"daily_scores":values,"quality":quality,"status":status})
    return records

def replay_state(weather: pd.DataFrame, sleep: pd.DataFrame, activity: pd.DataFrame, through) -> dict:
    records=historical_days(weather,sleep,activity,through)
    if not records: raise ValueError("no historical day available")
    smoothed={d:50. for d in DIMENSIONS}; qualities={d:0. for d in DIMENSIONS};alpha=1-math.exp(-math.log(2)/3)
    locked=None;adult_explanation=None
    for index,record in enumerate(records,1):
        for dimension in DIMENSIONS:
            value=record["daily_scores"][dimension];quality=record["quality"][dimension]
            if value is not None and quality>0:
                effective_alpha=alpha*quality;smoothed[dimension]=(1-effective_alpha)*smoothed[dimension]+effective_alpha*value
                qualities[dimension]=quality
        form=select_form(smoothed,qualities,min(index,7),locked)
        if index==7:
            locked=form["character_id"];adult_explanation=form["rankings"][0]
        if index>7: form=select_form(smoothed,qualities,7,locked)
    current=records[-1]
    return {"schema_version":"little-me-seven-v1","mode":"historical","date":current["date"],"evolution_day":min(len(records),7),
            "elapsed_days":len(records),"progress":min(1,len(records)/7),"scores":{k:round(v,2) for k,v in smoothed.items()},
            "quality":qualities,"raw":current["raw"],"status":current["status"],"form":form,
            "adult_character_id":locked,"adult_explanation":adult_explanation,
            "calibration":"Sunshine/expenditure anchors are retrospective calibration; replay uses no records after the selected date."}

