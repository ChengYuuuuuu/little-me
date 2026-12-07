import hashlib
from pathlib import Path
import numpy as np
import pandas as pd
from scripts.cross_source_analysis import ROOT, corr, circular_diff, shifted_corr, run

def hashes(paths):return {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
def test_correlation_and_constant_handling():
    r,n=corr(pd.Series([1,2,3]),pd.Series([2,4,6])); assert n==3 and abs(r-1)<1e-12
    r,n=corr(pd.Series([1,1,1]),pd.Series([1,2,3])); assert np.isnan(r) and n==3
def test_circular_sleep_time_difference():
    d=circular_diff([23.8,.2],0); assert np.allclose(d,[-.2,.2])
def test_positive_lag_direction_with_synthetic_series():
    f=pd.DataFrame({"a":np.random.default_rng(71003).normal(size=100)}); f["b"]=f.a.shift(2)
    scores={lag:shifted_corr(f,"a","b",lag)[0] for lag in range(-3,4)}
    assert max(scores,key=scores.get)==2
def test_cross_source_outputs_and_integrity():
    sources=[ROOT/"data"/"bonsai.db"]+list((ROOT/"data"/"processed").glob("*"))+list((ROOT/"analysis"/"single_source").rglob("*")); sources=[p for p in sources if p.is_file()]; before=hashes(sources); result=run(); assert hashes(sources)==before
    h=pd.read_csv(ROOT/"data"/"aligned"/"hourly_aligned.csv"); d=pd.read_csv(ROOT/"data"/"aligned"/"daily_aligned.csv"); a=pd.read_csv(ROOT/"data"/"aligned"/"audio_hr_overlap.csv"); assert len(h)==360 and len(d)==15 and set(a.resolution_minutes)=={5,10,30}; assert not ((a.audio_sample_count==0)&(a.audio_rms_mean==0)).any(); assert result.keys()=={f"RQ{i:02d}" for i in range(1,8)}
    paired=d.dropna(subset=["prior_day_weather_date"]); wd=pd.to_datetime(paired.wake_date,utc=True); pdw=pd.to_datetime(paired.prior_day_weather_date,utc=True); assert ((wd-pdw)==pd.Timedelta(days=1)).all()
def test_audio_does_not_cross_segments_and_lag_definition():
    a=pd.read_csv(ROOT/"data"/"aligned"/"audio_hr_overlap.csv"); assert a.groupby(["resolution_minutes","session_id","segment_id","period_start_utc"]).size().max()==1
    lag=pd.read_csv(ROOT/"analysis"/"cross_source"/"tables"/"lagged_correlation_results.csv"); assert (lag.positive_lag_definition=="Positive lag means variable A leads variable B").all()
def test_pipeline_is_deterministic():
    targets=list((ROOT/"data"/"aligned").glob("*.csv"))+list((ROOT/"analysis"/"cross_source").rglob("*")); targets=[p for p in targets if p.is_file()]
    before=hashes(targets); run(); after=hashes(targets)
    assert before==after
