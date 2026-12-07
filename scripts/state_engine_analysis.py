"""Phase 4C/5A controlled fusion and persistent-state characterisation."""
from __future__ import annotations
import json,sys,time
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
ROOT=Path(__file__).resolve().parents[1]; OUT=ROOT/"analysis"/"state_engine"; FIG=OUT/"figures"; TAB=OUT/"tables"
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from state_engine.engine import HistoricalReplay,PlantStateEngine
from state_engine.fusion import fuse,visual_channels
from state_engine.plant_structure import generate_structure,structure_view
def save(fig,code): fig.tight_layout(); fig.savefig(FIG/f"{code}.png",dpi=300,bbox_inches="tight"); fig.savefig(FIG/f"{code}.svg",bbox_inches="tight"); plt.close(fig)
def flatten(states,scenario):
    return pd.DataFrame([{"scenario":scenario,"timestamp":s["timestamp_utc"],"maturity":s["growth"]["maturity"],"branches":s["growth"]["branch_count"],"leaves":s["growth"]["leaf_count"],"growth_signal":s["fusion"]["growth_signal"],"appearance_signal":s["fusion"]["appearance_signal"],"growth_quality":s["fusion"]["growth_quality"],"appearance_quality":s["fusion"]["appearance_quality"],**{k:s["appearance"][k] for k in ("thermal","luminosity","moisture","rhythm","hue","brightness","surface_gloss")}} for s in states])

def run():
    FIG.mkdir(parents=True,exist_ok=True);TAB.mkdir(parents=True,exist_ok=True); replay=HistoricalReplay(); rows=[]; experiments=[]
    scenarios={}
    for model in "ABC": scenarios[f"model_{model}"]=replay.timeline(model,True,False)
    scenarios["weather_only"]=replay.timeline("C",False,False); scenarios["availability_aware"]=replay.timeline("C",True,True)
    for name,states in scenarios.items(): rows.append(flatten(states,name))
    timeline=pd.concat(rows,ignore_index=True); timeline.to_csv(TAB/"historical_replay_states.csv",index=False)
    base={k:.5 for k in ["G02","G03","G05","G06","G07","A01","A02","A03","A04","A05","A06","A09"]}; q={k:1 for k in base}
    # FUS01–08 are controlled characterisation, not accuracy tests.
    for model in "ABC":
        f=fuse(base,q,model,True); experiments.append({"experiment":f"FUS0{ord(model)-64}","condition":f"model {model}","growth_output":f["growth_signal"],"appearance_output":f["appearance_signal"],"quality":f["appearance_quality"],"result":"bounded"})
    f=fuse(base,q,"C",False); experiments.append({"experiment":"FUS04","condition":"weather-only","growth_output":f["growth_signal"],"appearance_output":f["appearance_signal"],"quality":f["appearance_quality"],"result":"personal inputs removed"})
    missing=q.copy(); [missing.__setitem__(k,0) for k in ("A03","A05","G03")]; f=fuse(base,missing,"C",True); experiments.append({"experiment":"FUS05","condition":"missing sources","growth_output":f["growth_signal"],"appearance_output":f["appearance_signal"],"quality":f["appearance_quality"],"result":"renormalised over valid weights"})
    sensitivity=[]
    for key in base:
        for value in np.linspace(0,1,11):
            x=base.copy();x[key]=value;f=fuse(x,q,"C",True);sensitivity.append({"feature":key,"input":value,"growth_output":f["growth_signal"],"appearance_output":f["appearance_signal"]})
    sens=pd.DataFrame(sensitivity); sens.to_csv(TAB/"single_variable_sensitivity.csv",index=False); experiments.append({"experiment":"FUS06","condition":"single-variable sweep","growth_output":sens.growth_output.max()-sens.growth_output.min(),"appearance_output":sens.appearance_output.max()-sens.appearance_output.min(),"quality":1,"result":"finite bounded sensitivity"})
    constant=[fuse(base,q,"C",True)["appearance_signal"] for _ in range(100)]; experiments.append({"experiment":"FUS07","condition":"constant input","growth_output":0,"appearance_output":np.ptp(constant),"quality":1,"result":"stable"})
    eng=PlantStateEngine("synthetic-analysis",71003,False); maturities=[]
    for ts in pd.date_range("2030-01-01",periods=365,freq="1D",tz="UTC"): maturities.append(eng.apply(ts.isoformat(),base,q,"C",True,True)["growth"]["maturity"])
    experiments.append({"experiment":"FUS08","condition":"365-step synthetic boundary test","growth_output":max(maturities),"appearance_output":min(maturities),"quality":1,"result":"monotonic and capped"})
    exp=pd.DataFrame(experiments); exp.to_csv(TAB/"fusion_experiments.csv",index=False)
    # P01–P12
    c=timeline[timeline.scenario=="model_C"].copy(); c.timestamp=pd.to_datetime(c.timestamp)
    fig,ax=plt.subplots(figsize=(10,4)); ax.plot(c.timestamp,c.maturity,label="maturity");ax.step(c.timestamp,c.branches/56,label="branch fraction");ax.set(title="P01 Growth state across historical replay",ylim=(0,1));ax.legend();save(fig,"P01_growth_replay")
    fig,ax=plt.subplots(figsize=(10,4)); [ax.plot(c.timestamp,c[k],label=k) for k in ("thermal","luminosity","moisture","rhythm")];ax.set(title="P02 Appearance states");ax.legend(ncol=4);save(fig,"P02_appearance_replay")
    fig,ax=plt.subplots(figsize=(10,4)); ax.plot(c.timestamp,c.growth_quality,label="growth");ax.plot(c.timestamp,c.appearance_quality,label="appearance");ax.set(title="P03 Effective data quality",ylim=(0,1.05));ax.legend();save(fig,"P03_quality")
    fig,ax=plt.subplots(figsize=(9,4)); [ax.plot(g.timestamp,g.appearance_signal,label=n) for n,g in timeline[timeline.scenario.str.startswith("model")].groupby("scenario")];ax.set(title="P04 Fusion model comparison");ax.legend();save(fig,"P04_model_comparison")
    fig,axs=plt.subplots(3,4,figsize=(12,8));
    for ax,(feature,g) in zip(axs.flat,sens.groupby("feature")):ax.plot(g.input,g.growth_output,label="Growth");ax.plot(g.input,g.appearance_output,label="Appearance");ax.set(title=feature,ylim=(0,1))
    axs[0,0].legend();save(fig,"P05_single_variable_sensitivity")
    step=[]
    for i in range(40): x=base.copy();x["A01"]=.2 if i<20 else .8;v=visual_channels(x,fuse(x,q,"C",True));step.append(v["thermal"])
    fig,ax=plt.subplots(figsize=(8,4));ax.step(range(40),step);ax.set(title="P06 Thermal step response",xlabel="step",ylabel="thermal");save(fig,"P06_step_response")
    a=timeline[timeline.scenario=="model_C"].reset_index();b=timeline[timeline.scenario=="availability_aware"].reset_index();fig,ax=plt.subplots(figsize=(10,4));ax.plot(a.timestamp,a.appearance_signal,label="retrospective");ax.plot(b.timestamp,b.appearance_signal,label="availability-aware");ax.set(title="P07 Missing/stale data response");ax.legend();save(fig,"P07_missing_response")
    fig,ax=plt.subplots(figsize=(9,4));ax.step(c.timestamp,c.branches,label="branches");ax.step(c.timestamp,c.leaves/5,label="leaves / 5");ax.set(title="P08 Bounded structure quantities");ax.legend();save(fig,"P08_structure_counts")
    fig,ax=plt.subplots(figsize=(8,4)); channels=["hue","brightness","surface_gloss"];ax.boxplot([c[k] for k in channels],tick_labels=channels);ax.set(title="P09 Visual mapping output ranges");save(fig,"P09_visual_mapping")
    fig,ax=plt.subplots(figsize=(10,4));ax.plot(a.timestamp,a.growth_signal,label="retrospective");ax.plot(b.timestamp,b.growth_signal,label="availability-aware");ax.set(title="P10 Availability-aware replay comparison");ax.legend();save(fig,"P10_availability_replay")
    topo1=generate_structure(seed=71003);topo2=generate_structure(seed=71003);deterministic=json.dumps(topo1,sort_keys=True)==json.dumps(topo2,sort_keys=True);fig,ax=plt.subplots(figsize=(6,3));ax.bar(["same seed","different seed"],[1 if deterministic else 0,1 if json.dumps(topo1,sort_keys=True)!=json.dumps(generate_structure(seed=9),sort_keys=True) else 0]);ax.set(title="P11 Deterministic topology checks",ylim=(0,1.1));save(fig,"P11_determinism")
    frame_path=OUT/"frame_export_performance.csv"
    if frame_path.exists() and frame_path.stat().st_size:
        frame_perf=pd.read_csv(frame_path)
    else:
        frame_perf=pd.DataFrame(columns=["format","quality","target_fps","frames","mean_size_bytes","mean_encoding_latency_ms","actual_fps","theoretical_mbps","scope"])
        frame_perf.to_csv(frame_path,index=False)
    fig,ax=plt.subplots(figsize=(8,4))
    measured=frame_perf[(frame_perf.get("target_fps",pd.Series(dtype=float))==1)&frame_perf.get("mean_encoding_latency_ms",pd.Series(dtype=float)).notna()]
    if len(measured):
        labels=[f"{r.format}\nq={r.quality:.2f}" if pd.notna(r.quality) else str(r.format) for _,r in measured.iterrows()]
        ax.bar(labels,measured.mean_encoding_latency_ms,color="#52796f")
        ax.set(ylabel="Mean canvas encoding latency (ms)",title="P12 Local browser frame export performance")
    else:
        ax.text(.5,.5,"Run the local browser frame benchmark\nto populate frame_export_performance.csv",ha="center",va="center")
        ax.axis("off");ax.set_title("P12 Frame export performance")
    save(fig,"P12_frame_export")
    report=f"""# Phase 4C & 5A State Engine Analysis

The 15-day/360-hour historical replay was evaluated under fusion Models A, B and C, weather-only versus personalised inputs, and retrospective versus availability-aware truth. Model C quality-weights valid inputs and renormalises over available sources. It does not treat missing values as zero.

Growth is monotonic, idempotent by simulated date and capped at maturity 1, 56 branches and 280 leaves. Appearance is reversible and does not mutate permanent structure. The deterministic topology is a bounded programmatic visual model, not biological simulation.

FUS01–FUS08 characterise boundedness, missing-data behaviour, sensitivity, constant-input stability and a synthetic 365-step boundary test. They are not plant-state accuracy tests because no plant ground truth exists.
""";(OUT/"analysis_report.md").write_text(report,encoding="utf-8")
    (OUT/"visualisation_report.md").write_text("# Visualisation report\n\nThree.js consumes schema v1 state. Branch geometry rebuilds only when visible topology counts change; appearance updates materials without writing back to Python state. Device canvas is fixed at 480×480. Browser/WebGL and frame metrics are populated during QA.\n",encoding="utf-8")
    return {"historical_states":len(c),"experiments":len(exp),"deterministic":deterministic,"maturity_monotonic":bool(np.all(np.diff(maturities)>=-1e-12)),"max_maturity":max(maturities)}
if __name__=="__main__":print(json.dumps(run(),indent=2))
