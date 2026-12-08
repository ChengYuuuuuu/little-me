from __future__ import annotations
import json,math
from collections import defaultdict
from datetime import datetime,timezone
from pathlib import Path
from statistics import mean,pstdev
from .config import ROOT

PERSONALITIES={
    "Sunny":("🐶",{"sunshine":.40,"recovery":.30,"activity":.30}),
    "Melancholy":("🐱",{"rain":.40,"low_sunshine":.30,"low_activity":.30}),
    "Energetic":("🦊",{"steps":.35,"activity_duration":.30,"activity":.20,"recovery":.15}),
    "Sleepy":("🐨",{"low_recovery":.60,"low_activity":.40}),
    "Peaceful":("🐢",{"sleep_regularity":.45,"moderate_activity":.30,"stable_routine":.25}),
    "Curious":("🐉",{"weather_variability":.50,"activity_variability":.50}),
}
FOODS={"🍚":(.08,.04),"🥩":(.12,.07),"🥦":(.04,.08),"🍰":(.16,.03),"🥛":(.07,.09),"🍎":(.05,.07)}
FEATURE_MAP={"sunshine":"solar_radiation_normalised","rain":"rain_intensity_normalised","recovery":"recovery_index","activity":"activity_index","steps":"steps_score","activity_duration":"activity_duration_score"}

def clamp(value):return max(0.,min(1.,float(value)))
def utc_now():return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def valid(state,key):
    value=state.get("features",{}).get(key); quality=state.get("feature_quality",{}).get(key,1)
    return None if value is None or quality is None or float(quality)<=.05 else clamp(value)

def daily_values(states):
    days=defaultdict(list)
    for state in states: days[str(state["timestamp_utc"])[:10]].append(state)
    result=[]
    for date,rows in sorted(days.items()):
        values={}
        for key in set(FEATURE_MAP.values())|{"G03"}:
            found=[valid(row,key) for row in rows];found=[x for x in found if x is not None]
            values[key]=mean(found) if found else None
        result.append((date,values))
    return result

def incubation(states):
    days=daily_values(states)
    dense_history=bool(states and states[0].get("mode")=="replay") or len(states)>max(1,len(days)*2);progress=min(1,(len(states)/120) if dense_history else (len(days)/5))
    runs=[]
    for day in days:
        date=datetime.fromisoformat(day[0]).date()
        if not runs or (date-datetime.fromisoformat(runs[-1][-1][0]).date()).days!=1:runs.append([day])
        else:runs[-1].append(day)
    selected=next((run[:5] for run in runs if len(run)>=5),None)
    if selected is None or (dense_history and len(states)<120):return {"hatched":False,"progress":progress,"days":min(5,len(days)),"personality":None,"emoji":"🥚","scores":{},"feature_values":{}}
    series={key:[v[key] for _,v in selected if v.get(key) is not None] for key in set(FEATURE_MAP.values())|{"G03"}}
    avg={key:(mean(values) if values else None) for key,values in series.items()}
    def get(name,default=.5):
        value=avg.get(FEATURE_MAP.get(name,name));return default if value is None else value
    activity=get("activity");sun=get("sunshine");rain=get("rain");recovery=get("recovery")
    feature_values={"sunshine":sun,"rain":rain,"recovery":recovery,"activity":activity,"steps":get("steps"),"activity_duration":get("activity_duration"),
      "low_sunshine":1-sun,"low_activity":1-activity,"low_recovery":1-recovery,"moderate_activity":1-abs(activity-.5)*2,
      "sleep_regularity":1-get("G03"),"stable_routine":1-(pstdev(series.get("activity_index",[])) if len(series.get("activity_index",[]))>1 else 0),
      "weather_variability":mean([pstdev(series[k]) for k in ("solar_radiation_normalised","rain_intensity_normalised") if len(series.get(k,[]))>1] or [0]),
      "activity_variability":pstdev(series.get("activity_index",[])) if len(series.get("activity_index",[]))>1 else 0}
    scores={name:sum(weights[key]*feature_values[key] for key in weights) for name,(_,weights) in PERSONALITIES.items()}
    personality=max(scores,key=scores.get)
    return {"hatched":True,"progress":1.,"days":5,"personality":personality,"emoji":PERSONALITIES[personality][0],"scores":scores,"feature_values":feature_values,"incubation_dates":[d for d,_ in selected]}

def weather(state):
    rain=valid(state,"rain_intensity_normalised") or 0;sun=valid(state,"solar_radiation_normalised") or 0
    return "🌧️" if rain>.18 else "☀️" if sun>.55 else "☁️"

def mood_view(value,activity=None):
    if activity=="Feeding":return "😋"
    if activity=="Laughter":return "😄"
    if activity=="Vocal & Musical Sounds":return "🤩"
    if activity=="Respiratory Sounds":return "😵‍💫"
    if value>=.82:return "🥰"
    if value>=.66:return "😄"
    if value>=.5:return "😌"
    if value>=.34:return "😴"
    return "😔"

class PetState:
    def __init__(self,path:Path|None=None,persist=True):
        self.path=path or ROOT/"data"/"runtime_state"/"pet_state.json";self.persist=persist
        self.state={"schema_version":"pet-v1","personality":None,"personality_emoji":"🥚","personality_scores":{},"incubation_features":{},"observations":[],"mood":.55,"affinity":50.,"affinity_updated_utc":None,"body_condition":50.,"body_condition_updated_utc":None,"feeding":{"events":[],"count":0,"mass":0.,"balance":0.,"estimated_calories":0.,"virtual_expenditure":0.,"energy_balance":0.,"smoothed_balance":0.,"last_expenditure_date":None},"interactions":[],"last_activity":None}
        if persist and self.path.exists():self.state.update(json.loads(self.path.read_text(encoding="utf-8")))
        # Old files with no meaningful gameplay interaction history used zero.
        meaningful=[x for x in self.state.get("interactions",[]) if x.get("kind") not in {"Typing","Unknown / No activity"}]
        if not meaningful and not self.state.get("affinity_updated_utc"):self.state["affinity"]=50.
        elif self.state.get("affinity",0)<=1:self.state["affinity"]*=100
        self.state.setdefault("affinity_updated_utc",None);self.state.setdefault("body_condition",50.);self.state.setdefault("body_condition_updated_utc",None)
        for key,value in {"estimated_calories":0.,"virtual_expenditure":0.,"energy_balance":0.,"smoothed_balance":0.,"last_expenditure_date":None}.items():self.state["feeding"].setdefault(key,value)
    def save(self):
        if not self.persist:return
        self.path.parent.mkdir(parents=True,exist_ok=True);tmp=self.path.with_suffix(".tmp");tmp.write_text(json.dumps(self.state,ensure_ascii=False,indent=2),encoding="utf-8");tmp.replace(self.path)
    def observe(self,source):
        self._recover(source.get("timestamp_utc") or utc_now())
        date=str(source["timestamp_utc"])[:10];entry={"date":date,"timestamp_utc":source["timestamp_utc"],"features":source.get("features",{}),"feature_quality":source.get("feature_quality",{})}
        self.state["observations"]=[x for x in self.state["observations"] if x["date"]!=date]+[entry];self.state["observations"]=self.state["observations"][-30:]
        if not self.state["personality"]:
            result=incubation(self.state["observations"])
            if result["hatched"]:self.state.update({"personality":result["personality"],"personality_emoji":result["emoji"],"personality_scores":result["scores"],"incubation_features":result["feature_values"],"incubation_dates":result["incubation_dates"]})
        vitality=source.get("vitality",{}).get("value");rain=valid(source,"rain_intensity_normalised") or 0;sun=valid(source,"solar_radiation_normalised") or 0
        target=clamp((.75*(vitality if vitality is not None else .5))+.15*sun-.12*rain+.08*self.state["affinity"]/100)
        feeding=self.state["feeding"]
        if feeding["last_expenditure_date"]!=date:
            activity=valid(source,"P05");expenditure=0 if activity is None else activity*400
            feeding["virtual_expenditure"]+=expenditure;feeding["energy_balance"]-=expenditure;feeding["last_expenditure_date"]=date
        feeding["smoothed_balance"]=.9*feeding["smoothed_balance"]+.1*feeding["energy_balance"]
        self.state["mood"]=clamp(.8*self.state["mood"]+.2*target);self.save();return self.view(source)
    def feed(self,emoji,source="manual"):
        if emoji not in FOODS:raise ValueError("unsupported food")
        mass,balance=FOODS[emoji];event={"id":len(self.state["feeding"]["events"])+1,"timestamp_utc":utc_now(),"emoji":emoji,"source":source}
        feeding=self.state["feeding"];feeding["events"].append(event);feeding["events"]=feeding["events"][-200:];feeding["count"]+=1;feeding["mass"]+=mass;feeding["balance"]+=balance;self.state["mood"]=clamp(self.state["mood"]+.04);self.state["last_activity"]="Feeding";self.save();return self.view()
    def feed_calories(self,prediction,source="phone_camera",confirmed_calories=None,submission_id=None):
        estimated=max(0.,float(prediction["calories"]));calories=estimated if confirmed_calories is None else max(0.,float(confirmed_calories));feeding=self.state["feeding"]
        event={"id":len(feeding["events"])+1,"submission_id":submission_id,"timestamp_utc":utc_now(),"source":source,"estimated_calories":estimated,"confirmed_calories":calories,"prediction":prediction,"uncertain":False}
        feeding["events"].append(event);feeding["events"]=feeding["events"][-200:];feeding["count"]+=1;feeding["estimated_calories"]+=calories;feeding["energy_balance"]+=calories;feeding["smoothed_balance"]=.9*feeding["smoothed_balance"]+.1*feeding["energy_balance"];self.state["mood"]=clamp(self.state["mood"]+.04);self.state["last_activity"]="Feeding";self.save();return self.view()
    def interact(self,event):
        kind=event.get("predicted_class") or "Unknown / No activity";confidence=float(event.get("confidence") or 0);intensity=float(event.get("intensity") or 0);stamp=event.get("timestamp_utc") or utc_now()
        if kind in {"Unknown / No activity","Typing"}:return self.view()
        if kind=="Vocal & Musical Sounds":
            if confidence<=.65:return self.view()
        elif kind in {"Laughter","Respiratory Sounds"}:
            if intensity<=1:return self.view()
        else:return self.view()
        self._recover(stamp)
        key=f"{kind}:{stamp[:19]}";history=self.state["interactions"]
        if any(x["key"]==key for x in history):return self.view()
        now=datetime.fromisoformat(stamp.replace("Z","+00:00"));recent=[x for x in history if (now-datetime.fromisoformat(x["timestamp_utc"].replace("Z","+00:00"))).total_seconds()<600]
        if recent and (now-datetime.fromisoformat(recent[-1]["timestamp_utc"].replace("Z","+00:00"))).total_seconds()<10:return self.view()
        reward=5 if kind in {"Laughter","Vocal & Musical Sounds"} else 0
        if kind=="Respiratory Sounds":self.state["body_condition"]=max(0.,self.state["body_condition"]-5.)
        self.state["affinity"]=max(0.,min(100.,self.state["affinity"]+reward));self.state["affinity_updated_utc"]=stamp;self.state["body_condition_updated_utc"]=stamp
        accepted={"key":key,"kind":kind,"timestamp_utc":stamp,"intensity":intensity,"confidence":confidence,"reward":reward,"body_condition_delta":-5 if kind=="Respiratory Sounds" else 0}
        history.append(accepted);self.state["interactions"]=history[-100:];self.state["last_activity"]=kind;self.save();view=self.view();view["accepted_event"]=accepted;return view
    def _recover(self,stamp):
        now=datetime.fromisoformat(stamp.replace("Z","+00:00"))
        previous=self.state.get("affinity_updated_utc")
        if previous:
            days=max(0,(now-datetime.fromisoformat(previous.replace("Z","+00:00"))).total_seconds()/86400)
            self.state["affinity"]=30+(self.state["affinity"]-30)*2**(-days/7)
        body_previous=self.state.get("body_condition_updated_utc")
        if body_previous:
            days=max(0,(now-datetime.fromisoformat(body_previous.replace("Z","+00:00"))).total_seconds()/86400)
            self.state["body_condition"]=50+(self.state["body_condition"]-50)*2**(-days/2)
        self.state["affinity_updated_utc"]=stamp;self.state["body_condition_updated_utc"]=stamp
    def view(self,source=None):
        incub=incubation(self.state["observations"]) if not self.state["personality"] else {"hatched":True,"progress":1,"days":5}
        feed=self.state["feeding"];energy_shape=max(-.12,min(.22,math.tanh(feed["smoothed_balance"]/2500)*.22));mass=min(.35,math.log1p(feed["mass"])*.12)+energy_shape;balance=min(.18,math.log1p(feed["balance"])*.07)
        return {"schema_version":"pet-v1","mode":"live" if self.persist else "simulation","hatched":bool(self.state["personality"]),"incubation":incub,"personality":self.state["personality"],"emoji":self.state["personality_emoji"],"personality_scores":self.state["personality_scores"],"incubation_features":self.state["incubation_features"],"mood":self.state["mood"],"expression":mood_view(self.state["mood"],self.state["last_activity"]),"affinity":self.state["affinity"],"body_condition":self.state["body_condition"],"body":{"width":1+mass,"height":1+mass*.55-balance*.2,"scale":1+mass*.4,"feeding_count":feed["count"]},"feeding":feed,"weather":weather(source) if source else "☁️","last_activity":self.state["last_activity"],"extensions":{"feeding_event":"api/v1/pet/feed","imu":None,"bmp280":None,"hall":None,"phone_camera_food":None}}

def replay_view(states,index):
    used=states[:index+1];result=incubation(used);current=states[index];vitality=current.get("vitality",{}).get("value",.5);rain=valid(current,"rain_intensity_normalised") or 0;sun=valid(current,"solar_radiation_normalised") or 0;mood=clamp(.8*vitality+.12*sun-.12*rain)
    return {"schema_version":"pet-v1","mode":"replay","hatched":result["hatched"],"incubation":result,"personality":result.get("personality"),"emoji":result["emoji"],"personality_scores":result.get("scores",{}),"incubation_features":result.get("feature_values",{}),"mood":mood,"expression":mood_view(mood),"affinity":0.,"body":{"width":1.,"height":1.,"scale":1.,"feeding_count":0},"weather":weather(current),"last_activity":None}
