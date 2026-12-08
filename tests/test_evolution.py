from pathlib import Path
import pandas as pd

from state_engine.activity import extract_activity_features,load_daily_activity
from state_engine.evolution import DIMENSIONS,map_measurement,replay_state,select_form,stage_for_day

ROOT=Path(__file__).resolve().parents[1]

def sources():
    weather=pd.read_csv(ROOT/"data/processed/weather_daily.csv")
    sleep=pd.read_csv(ROOT/"data/processed/sleep_daily.csv")
    activity=extract_activity_features(load_daily_activity(ROOT/"data/bonsai.db"))
    return weather,sleep,activity

def test_approved_mapping_thresholds():
    assert map_measurement("temperature",8)==30
    assert map_measurement("temperature",16)==50
    assert map_measurement("temperature",24)==70
    assert map_measurement("sleep",360)==30
    assert map_measurement("sunshine",4.81)==50

def test_seven_day_stages_and_prototype_match():
    assert [stage_for_day(x)[0] for x in range(1,8)]==["neutral","child","child","teen","teen","teen","adult"]
    scores={dimension:50 for dimension in DIMENSIONS};scores.update(sunshine=85,expenditure=85,sleep=85)
    assert select_form(scores,{d:1 for d in DIMENSIONS},7)["character_id"]=="sun_knight"

def test_baseline_imputation_and_no_future_leakage():
    weather,sleep,activity=sources();early=replay_state(weather,sleep,activity,weather.date_utc.iloc[2]);later=replay_state(weather,sleep,activity,weather.date_utc.iloc[-1])
    assert early["elapsed_days"]==3 and later["elapsed_days"]==len(weather)
    assert early["scores"]["calories"]==50 and early["scores"]["affinity"]==50
    assert early["status"]["calories"]=="baseline-imputed" and early["quality"]["calories"]<1
    changed=weather.copy();changed.loc[changed.index[-1],"mean_temperature_2m"]=99
    assert replay_state(changed,sleep,activity,weather.date_utc.iloc[2])==early

def test_adult_identity_locks_and_replay_is_deterministic():
    weather,sleep,activity=sources();a=replay_state(weather,sleep,activity,weather.date_utc.iloc[-1]);b=replay_state(weather,sleep,activity,weather.date_utc.iloc[-1])
    assert a==b and a["form"]["adult_locked"]
    day7=replay_state(weather,sleep,activity,weather.date_utc.iloc[6])
    assert a["form"]["character_id"]==day7["form"]["character_id"]

def test_all_character_sprites_exist():
    from state_engine.evolution import CHARACTERS,CHILDREN,TEENS
    sprites=ROOT/"visualisation/public/sprites"
    expected={"neutral.png",*CHILDREN.values(),*[value[1] for value in TEENS.values()],*[value["sprite"] for value in CHARACTERS.values()]}
    assert len(expected)==22 and all((sprites/name).exists() for name in expected)
