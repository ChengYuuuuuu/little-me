from pathlib import Path
import hashlib
import pandas as pd
from scripts.single_source_analysis import run, ROOT

def hashes(paths): return {p:hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

def test_single_source_outputs_are_complete_and_deterministic():
    sources=list((ROOT/"data"/"processed").glob("*"))+[ROOT/"data"/"bonsai.db"]; before=hashes(sources); first=run(); out=ROOT/"analysis"/"single_source"
    required=["sampling_characterisation.csv","filter_comparison.csv","periodicity_analysis.csv","spectral_analysis.csv","event_comparison.csv","recommended_methods.csv","candidate_features.csv"]
    assert all((out/"tables"/f).exists() for f in required); assert (out/"index.html").exists(); assert len(list((out/"figures").rglob("*.png")))>=10; assert hashes(sources)==before
    tracked=list(out.rglob("*"))+list((ROOT/"data"/"filtered").glob("*")); tracked=[p for p in tracked if p.is_file()]; h1=hashes(tracked); second=run(); assert first==second; assert h1==hashes(tracked)

def test_filters_are_causal_and_events_are_separate_from_windows():
    f=pd.read_csv(ROOT/"data"/"filtered"/"audio_filtered_recommended.csv"); assert abs(f.loc[0,"rms_ema0.5s"]-f.loc[0,"rms_raw"])<1e-12
    events=pd.read_csv(ROOT/"data"/"filtered"/"audio_events.csv"); comp=pd.read_csv(ROOT/"analysis"/"single_source"/"tables"/"event_comparison.csv"); assert len(events)<int(comp.active_windows.max()); assert (events.duration_seconds>0).all()

def test_missingness_and_quality_are_preserved():
    hr=pd.read_csv(ROOT/"data"/"filtered"/"heart_rate_5min.csv"); assert (hr.coverage==0).any(); assert hr.loc[hr.coverage==0,"time_weighted_mean_bpm"].isna().all(); assert set(hr.quality_flag)<= {"good","partial","missing"}
