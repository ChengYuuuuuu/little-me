"""Configurable direct, fixed-weight and quality-aware fusion."""
from __future__ import annotations
import math
from .config import DEFAULT_WEIGHTS,GROWTH_FEATURES,APPEARANCE_FEATURES

def clamp(v,lo=0.,hi=1.): return max(lo,min(hi,float(v)))

def fuse(features:dict,quality:dict|None=None,model="C",personalised=True)->dict:
    quality=quality or {}; selected=GROWTH_FEATURES+APPEARANCE_FEATURES
    if not personalised: selected=[k for k in selected if k not in {"G02","G03","A09"}]
    valid={k:clamp(features[k]) for k in selected if features.get(k) is not None and math.isfinite(float(features[k]))}
    def combine(keys):
        vals=[]; weights=[]; effective={}
        for k in keys:
            if k not in valid: continue
            base=1. if model=="A" else DEFAULT_WEIGHTS.get(k,1.)
            q=1. if model in {"A","B"} else clamp(quality.get(k,1.))
            w=base*q; vals.append(valid[k]); weights.append(w); effective[k]=w
        value=sum(v*w for v,w in zip(vals,weights))/sum(weights) if sum(weights)>0 else .5
        return clamp(value),effective,sum(weights)
    growth,gw,gq=combine([k for k in GROWTH_FEATURES if k in selected]); appearance,aw,aq=combine([k for k in APPEARANCE_FEATURES if k in selected])
    # Direction-neutral state channels; these are not health scores.
    return {"growth_signal":growth,"appearance_signal":appearance,"effective_weights":{**gw,**aw},"growth_quality":clamp(gq),"appearance_quality":clamp(aq),"fusion_model":model,"personalised":personalised}

def visual_channels(features:dict,fused:dict)->dict:
    get=lambda k,d=.5: clamp(features.get(k,d) if features.get(k) is not None else d)
    return {"thermal":clamp(.65*get("A01")+.35*get("A02")),
            "luminosity":clamp(.55*get("A05")+.25*(1-get("A03"))+.20*get("A06")),
            "moisture":clamp(.65*get("A04")+.35*get("G07")),
            "rhythm":clamp(.55*(1-get("G03"))+.45*get("A09")),
            "quality":fused["appearance_quality"]}
