"""Deterministic bounded topology; a programmatic visual model, not botany."""
from __future__ import annotations
import hashlib,math,random
from .config import STRUCTURE_VERSION

def _seed(seed,*parts): return int(hashlib.sha256(":".join(map(str,(seed,*parts))).encode()).hexdigest()[:16],16)

def generate_structure(plant_id="little-me",seed=71003,max_branches=56,max_leaves=280):
    branches=[]
    for i in range(max_branches):
        rng=random.Random(_seed(seed,"branch",i)); parent=None if i<5 else f"b{rng.randrange(max(1,i//2))}"
        level=0 if parent is None else 1+(i%3); angle=rng.uniform(0,math.tau); up=rng.uniform(.38,.93)
        branches.append({"branch_id":f"b{i}","parent_id":parent,"birth_day":int(i/max_branches*15),"attachment":rng.uniform(.12,.95),
          "direction":[math.cos(angle)*(1-up),up,math.sin(angle)*(1-up)],"curve":rng.uniform(-.22,.22),"length":rng.uniform(.45,1.15)*(1-.12*level),"radius":rng.uniform(.025,.07)/(level+1),"growth_threshold":(i+1)/max_branches})
    leaves=[]
    for i in range(max_leaves):
        rng=random.Random(_seed(seed,"leaf",i)); branch=branches[i%max_branches]; leaves.append({"leaf_id":f"l{i}","branch_id":branch["branch_id"],"attachment":rng.uniform(.3,1),"orientation":[rng.uniform(-1,1),rng.uniform(-.4,.8),rng.uniform(-1,1)],"scale":rng.uniform(.65,1.25),"growth_threshold":(i+1)/max_leaves})
    return {"plant_id":plant_id,"seed":seed,"structure_version":STRUCTURE_VERSION,"bounds":{"max_branches":max_branches,"max_leaves":max_leaves,"max_height":4.5},"branches":branches,"leaves":leaves}

def structure_view(topology,growth):
    maturity=max(0,min(1,float(growth["maturity"]))); branch_limit=int(growth["branch_count"]); leaf_limit=int(growth["leaf_count"])
    branches=[]
    for b in topology["branches"][:branch_limit]:
        progress=max(0,min(1,(maturity-b["growth_threshold"]+.15)/.15)); branches.append({**b,"growth_progress":progress,"length":b["length"]*growth["branch_length_scale"],"radius":b["radius"]*growth["trunk_thickness_scale"]})
    visible={b["branch_id"] for b in branches}; leaves=[l for l in topology["leaves"][:leaf_limit] if l["branch_id"] in visible]
    return {**{k:topology[k] for k in ("plant_id","seed","structure_version","bounds")},"branches":branches,"leaves":leaves}
