import json
from state_engine.plant_structure import generate_structure,structure_view
from state_engine.engine import PlantStateEngine

def test_structure_is_deterministic_and_bounded():
    a=generate_structure(seed=7);b=generate_structure(seed=7)
    assert json.dumps(a,sort_keys=True)==json.dumps(b,sort_keys=True)
    assert len(a["branches"])==56 and len(a["leaves"])==280

def test_growth_is_idempotent_per_day_and_monotonic():
    e=PlantStateEngine("test",7,False); f={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09"]}
    a=e.apply("2030-01-01T23:00:00Z",f,{},"C",True,True); b=e.apply("2030-01-01T23:30:00Z",f,{},"C",True,True); c=e.apply("2030-01-02T23:00:00Z",f,{},"C",True,True)
    assert a["growth"]["maturity"]==b["growth"]["maturity"]<c["growth"]["maturity"]

def test_appearance_does_not_mutate_structure():
    e=PlantStateEngine("test",7,False); f={k:.2 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09"]}; a=e.apply("2030-01-01",f)
    f.update({"A01":.9,"A04":.9});b=e.apply("2030-01-01",f)
    assert a["structure"]==b["structure"] and a["appearance"]!=b["appearance"]
