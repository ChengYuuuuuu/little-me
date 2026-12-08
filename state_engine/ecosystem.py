"""Digital Ecosystem Island indices and reversible vegetation lifecycle."""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np

CONFIG_PATH=Path(__file__).resolve().parents[1]/"visualisation/config/ecosystem_mapping.json"
CONFIG=json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

def clamp(value): return max(0.,min(1.,float(value)))

def weighted_index(values:dict, weights:dict):
    valid=[(clamp(values[k]),float(w)) for k,w in weights.items() if values.get(k) is not None and np.isfinite(float(values[k]))]
    if not valid:return None,0.
    used=sum(w for _,w in valid);return clamp(sum(v*w for v,w in valid)/used),clamp(used/sum(weights.values()))

def recovery_index(duration=None,continuity=None,regularity=None):
    return weighted_index({"sleep_duration":duration,"sleep_continuity":continuity,"sleep_regularity":regularity},CONFIG["recovery"]["weights"])

def activity_index(active_calories=None,steps=None,activity_duration=None,activity_count=None,distance=None):
    return weighted_index({"active_calories":active_calories,"steps":steps,"activity_duration":activity_duration,"activity_count":activity_count,"distance":distance},CONFIG["activity"]["weights"])

def _has_peak(history,days):
    run=0
    for value in history:
        if value is None:continue
        run=run+1 if value else 0
        if run>=days:return True
    return False

class EcosystemLifecycle:
    def __init__(self,state=None):
        self.state={"vegetation_size":.5,"vegetation_density":.5,"alive":True,"withered":False,"recovery_streak":0,"activity_streak":0,"recovery_low_streak":0,"activity_low_streak":0,"recovery_history":[],"activity_history":[],"last_update_date":None}
        if state:self.state.update(state)

    def advance(self,date,recovery,activity,solar_radiation=None):
        if self.state["last_update_date"]==str(date):return dict(self.state)
        c=CONFIG;rt=c["recovery"]["threshold"];at=c["activity"]["threshold"];peak=c["lifecycle"]["peak_streak_days"];window=c["lifecycle"]["death_window_days"]
        rq=None if recovery is None else bool(recovery>=rt);aq=None if activity is None else bool(activity>=at)
        if rq is not None:self.state["recovery_streak"]=self.state["recovery_streak"]+1 if rq else 0
        if aq is not None:self.state["activity_streak"]=self.state["activity_streak"]+1 if aq else 0
        if rq is not None:self.state["recovery_low_streak"]=0 if rq else self.state.get("recovery_low_streak",0)+1
        if aq is not None:self.state["activity_low_streak"]=0 if aq else self.state.get("activity_low_streak",0)+1
        self.state["recovery_history"]=(self.state["recovery_history"]+[rq])[-window:]
        self.state["activity_history"]=(self.state["activity_history"]+[aq])[-window:]
        def death_due(history):return len(history)>=window and all(v is not None for v in history) and not _has_peak(history,peak)
        if death_due(self.state["recovery_history"]) or death_due(self.state["activity_history"]):self.state["alive"]=False
        wither_days=c["lifecycle"]["wither_after_low_days"]
        self.state["withered"]=(not self.state["alive"] or self.state.get("recovery_low_streak",0)>=wither_days or self.state.get("activity_low_streak",0)>=wither_days)
        if not self.state["alive"] and rq is True and aq is True:
            self.state.update({"alive":True,"withered":False,"vegetation_size":c["lifecycle"]["revival_size"],"vegetation_density":c["lifecycle"]["revival_density"],"recovery_low_streak":0,"activity_low_streak":0})
        if self.state["alive"]:
            solar=.5 if solar_radiation is None else clamp(solar_radiation);solar_rate=.65+.7*solar;base=c["lifecycle"]["base_daily_rate"]*solar_rate
            grace=c["lifecycle"]["decay_grace_days"]
            for key,value,threshold,high,streak,low_streak,minimum in (("vegetation_size",recovery,rt,c["recovery"]["high_threshold"],self.state["recovery_streak"],self.state.get("recovery_low_streak",0),c["lifecycle"]["minimum_size"]),("vegetation_density",activity,at,c["activity"]["high_threshold"],self.state["activity_streak"],self.state.get("activity_low_streak",0),c["lifecycle"]["minimum_density"])):
                if value is None:continue
                if value<threshold and low_streak<=grace:continue
                target=1. if value>=threshold else minimum
                speed=base*(.35+.65*clamp((value-threshold)/max(.001,high-threshold))) if value>=threshold else base*(.25+.75*abs(value-threshold)/max(threshold,1-threshold))
                self.state[key]=clamp(self.state[key]+np.clip(target-self.state[key],-speed,speed))
                if streak>=peak:self.state[key]=1.
        else:
            # Death changes the artwork to its withered variant. It does not erase
            # the remaining vegetation or collapse it to zero size.
            self.state["vegetation_size"]=max(float(self.state["vegetation_size"]),float(c["lifecycle"]["minimum_size"]))
            self.state["vegetation_density"]=max(float(self.state["vegetation_density"]),float(c["lifecycle"]["minimum_density"]))
        self.state["last_update_date"]=str(date);return dict(self.state)
