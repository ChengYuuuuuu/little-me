import pandas as pd
from state_engine.activity import extract_activity_features
from state_engine.engine import PlantStateEngine
from state_engine.engine import HistoricalReplay


def sample():
    return pd.DataFrame({"source":["x"]*8,"activity_date":pd.date_range("2030-01-01",periods=8),"steps":[100,200,300,400,500,600,700,800],"activity_minutes":[10,None,30,40,50,60,70,80],"activity_count":range(8),"active_kcal":range(100,108)})


def test_causal_windows_and_missing_are_preserved():
    result=extract_activity_features(sample(),as_of="2030-01-09")
    assert pd.isna(result.loc[1,"P03_raw"])
    assert result.loc[1,"P03_quality"] == 0
    assert result.loc[2,"P02_raw"] == 200
    assert result.loc[6,"P06_quality"] == 1


def test_incomplete_current_day_is_excluded():
    result=extract_activity_features(sample(),as_of="2030-01-08")
    assert not result.loc[7,"is_completed_day"]
    assert pd.isna(result.loc[7,"P01_raw"])


def test_vitality_freezes_when_personal_inputs_missing():
    engine=PlantStateEngine("activity-test",1,False)
    before=engine.vitality["value"]
    state=engine.apply("2030-01-01T00:00:00Z",{}, {}, commit=True)
    assert state["vitality"]["value"] == before
    assert state["vitality"]["quality"] == "missing"


def test_replay_does_not_mutate_vitality():
    engine=PlantStateEngine("activity-test",1,False)
    before=engine.vitality["value"]
    state=engine.apply("2030-01-01T00:00:00Z",{"P01":1,"P02":1,"P03":1},{"P01":1,"P02":1,"P03":1},commit=False)
    assert state["vitality"]["target"] == 0.69
    assert engine.vitality["value"] == before


def test_historical_replay_uses_only_prior_completed_activity_day():
    replay=HistoricalReplay()
    states=replay.timeline()
    first=states[0]
    assert first["features"]["P01"] is not None
    assert pd.Timestamp(first["timestamp_utc"]).normalize() > replay.physical_activity.iloc[0].activity_date.tz_localize("UTC")
