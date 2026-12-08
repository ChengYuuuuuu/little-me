from datetime import datetime,timedelta,timezone
import pytest
from state_engine.pet import PetState,incubation,replay_view

def states(hours=120):
    start=datetime(2026,1,1,tzinfo=timezone.utc);out=[]
    for i in range(hours):
        features={"solar_radiation_normalised":.8,"rain_intensity_normalised":.05,"recovery_index":.8,"activity_index":.75,"steps_score":.8,"activity_duration_score":.7,"G03":.1}
        out.append({"timestamp_utc":(start+timedelta(hours=i)).isoformat(),"features":features,"feature_quality":{k:1 for k in features},"vitality":{"value":.8}})
    return out

def test_five_day_incubation_has_no_future_leakage():
    assert incubation(states(119))["hatched"] is False
    result=incubation(states(120));assert result["hatched"] is True
    assert len(result["scores"])==6 and result["personality"]==max(result["scores"],key=result["scores"].get)
    assert replay_view(states(120),118)["hatched"] is False

def test_persistence_feeding_and_fixed_personality(tmp_path):
    path=tmp_path/"pet.json";pet=PetState(path)
    for state in states(120)[::24]:pet.observe(state)
    personality=pet.state["personality"];assert personality
    before=pet.view()["body"]["scale"];pet.feed("🍰")
    assert pet.view()["body"]["scale"]>before
    loaded=PetState(path);assert loaded.state["personality"]==personality and loaded.state["feeding"]["count"]==1

def test_acoustic_deduplication_cooldown_and_rewards(tmp_path):
    pet=PetState(tmp_path/"pet.json");event={"predicted_class":"Laughter","confidence":.9,"timestamp_utc":"2026-01-01T00:00:00Z"}
    first=pet.interact(event)["affinity"];second=pet.interact(event)["affinity"]
    assert first==55 and second==first
    cough={"predicted_class":"Respiratory Sounds","confidence":.9,"timestamp_utc":"2026-01-01T00:00:10Z"}
    after=pet.interact(cough);assert after["affinity"]==pytest.approx(first,abs=1e-3) and after["body_condition"]==45
    typing={"predicted_class":"Typing","confidence":.9,"timestamp_utc":"2026-01-01T00:00:30Z"}
    assert pet.interact(typing)["last_activity"]=="Respiratory Sounds"

def test_calorie_feeding_updates_persistent_virtual_energy_balance(tmp_path):
    pet=PetState(tmp_path/"pet.json");before=pet.view()["body"]["scale"];view=pet.feed_calories({"calories":500,"mass":250,"fat":10,"carbohydrates":50,"protein":20})
    assert view["feeding"]["estimated_calories"]==500 and view["body"]["scale"]>before
    assert PetState(tmp_path/"pet.json").state["feeding"]["energy_balance"]==500
