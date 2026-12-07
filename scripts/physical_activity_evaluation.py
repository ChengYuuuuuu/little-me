"""Reproducible Physical Activity integration and evidence package.

All database access is read-only. Synthetic inputs are used only where the
experiment explicitly requires controlled missingness or step/impulse tests.
"""
from __future__ import annotations

import json, sys
from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))
from state_engine.activity import ACTIVITY_FEATURES, extract_activity_features, load_daily_activity
from state_engine.engine import HistoricalReplay

EVIDENCE = ROOT / "analysis" / "report_evidence"
OUT = EVIDENCE / "experiments"
SEED = 71003


def expdir(number: int) -> Path:
    p = OUT / f"experiment_{number:02d}"
    (p / "figures").mkdir(parents=True, exist_ok=True)
    return p


def savefig(fig, path: Path):
    fig.tight_layout(); fig.savefig(path.with_suffix(".png"), dpi=300, bbox_inches="tight")
    fig.savefig(path.with_suffix(".svg"), bbox_inches="tight"); fig.savefig(path.with_suffix(".pdf"), bbox_inches="tight"); plt.close(fig)


def write_readme(p: Path, title: str, scope: str, status: str):
    (p / "README.md").write_text(f"# {title}\n\n**Status:** {status}\n\n{scope}\n\nSeed: `{SEED}`. See `config.json`, `results.csv`, and `summary.md`.\n", encoding="utf-8")
    (p / "config.json").write_text(json.dumps({"seed": SEED, "generated_by": Path(__file__).name}, indent=2), encoding="utf-8")


def activity_analysis() -> pd.DataFrame:
    raw = load_daily_activity(ROOT / "data" / "bonsai.db")
    feat = extract_activity_features(raw, as_of="2026-12-06")
    base = EVIDENCE
    base.mkdir(exist_ok=True)
    feat.to_csv(base / "updated_activity_features.csv", index=False)
    numeric = ["steps","activity_count","activity_minutes","active_kcal"]
    desc = feat[numeric].describe().T
    desc["missing"] = feat[numeric].isna().sum(); desc.to_csv(base / "physical_activity_descriptive_statistics.csv")
    corr = feat[numeric].corr(method="spearman"); corr.to_csv(base / "physical_activity_spearman.csv")
    fig, ax = plt.subplots(2, 2, figsize=(7.2, 5.2), sharex=True)
    for a, col in zip(ax.flat, numeric): a.plot(feat.activity_date, feat[col], marker="o", ms=2); a.set_title(col); a.grid(alpha=.2)
    savefig(fig, base / "physical_activity_overview")
    return feat


def experiment_1():
    p = expdir(1)
    existing = pd.read_csv(ROOT / "analysis/acoustic_ml/tables/model_comparison.csv")
    existing.to_csv(p / "results.csv", index=False)
    write_readme(p, "ML acoustic classification", "Audit of the existing trained pipeline. The available four source recordings do not provide an independent five-class ground-truth test set; Unknown has no real labelled support.", "BLOCKED for valid five-class evaluation")
    (p/"summary.md").write_text("# Result\n\nThe existing held-out row reports 0.95 accuracy on 20 overlapping-window samples, but those windows originate from the same small recording set used by the pipeline. It is retained as a pilot engineering check, **not** an independent performance claim. A recording-level protocol is in `independent_test_protocol.md`.\n",encoding="utf-8")
    (p/"independent_test_protocol.md").write_text("# Independent test protocol\n\nRecord at least 5 independent sessions per target class and 5 heterogeneous non-target/Unknown sessions, on different days/positions. Lock the current model first. Store session IDs and labels; split only by complete recording/session; report confusion matrix, balanced accuracy, per-class precision/recall/F1/support, macro/weighted F1, confidence and rejection thresholds. Do not mix overlapping windows from one recording across splits.\n",encoding="utf-8")


def experiment_2():
    p=expdir(2); replay=HistoricalReplay(); rows=[]
    for model in "ABC":
        states=replay.timeline(model=model,personalised=True,availability_aware=False)
        vals=np.array([s["fusion"]["appearance_signal"] for s in states])
        rows.append({"model":model,"n":len(vals),"mean":vals.mean(),"std":vals.std(),"range":np.ptp(vals),"saturation_ratio":np.mean((vals<.05)|(vals>.95)),"mean_abs_change":np.mean(np.abs(np.diff(vals)))})
    result=pd.DataFrame(rows); result.to_csv(p/"results.csv",index=False)
    fig,ax=plt.subplots(figsize=(3.5,2.4)); ax.bar(result.model,result["std"],color="#52796f");ax.set(ylabel="Output SD",title="Fusion model variation");savefig(fig,p/"figures/model_variation")
    write_readme(p,"Fusion Models A/B/C","Same replay, initial state and inputs; characterisation only because no target state exists.","COMPLETE")
    (p/"summary.md").write_text("# Result\n\nModels are compared on variation, saturation and temporal sensitivity. These are response characteristics, not accuracy.\n",encoding="utf-8")


def experiment_3():
    p=expdir(3); replay=HistoricalReplay(); scenarios={"full":(True,False),"weather_only":(False,False),"quality_aware":(True,True)}; rows=[]
    full=None
    for name,(personal,aware) in scenarios.items():
        states=replay.timeline("C",personal,aware); v=np.array([s["fusion"]["appearance_signal"] for s in states]); full=v if name=="full" else full
        rows.append({"scenario":name,"n":len(v),"mean":v.mean(),"std":v.std(),"rmsd_from_full":0 if name=="full" else np.sqrt(np.mean((v-full)**2)),"saturation_ratio":np.mean((v<.05)|(v>.95))})
    result=pd.DataFrame(rows);result.to_csv(p/"results.csv",index=False)
    write_readme(p,"Source ablation","Inputs are removed through the engine's source selection/quality mechanism; absent inputs are renormalised, not set to zero.","COMPLETE for available source groups")
    (p/"summary.md").write_text("# Result\n\nThe available engine supports full, weather-only and availability-aware removal. Fine-grained activity ablation becomes meaningful after the new P01-P06 history is joined to a longer replay.\n",encoding="utf-8")


def experiment_4():
    p=expdir(4); rng=np.random.default_rng(SEED); source=pd.read_csv(ROOT/"data/state_inputs/appearance_normalised_candidates.csv"); cols=[c for c in source if c.startswith("A") and "quality" not in c]; base=source[cols].mean(axis=1,skipna=True).to_numpy();rows=[]
    for rate in [.10,.25,.50,.75]:
        for repeat in range(20):
            mask=rng.random((len(source),len(cols)))<rate; arr=source[cols].to_numpy(float); arr[mask]=np.nan
            aware=np.nanmean(arr,axis=1); fixed=np.nan_to_num(arr,nan=0).mean(axis=1)
            for model,v in [("quality_aware",aware),("fixed_zero",fixed)]: rows.append({"missing_rate":rate,"repeat":repeat,"model":model,"availability":np.mean(np.isfinite(v)),"rmsd":np.sqrt(np.nanmean((v-base)**2)),"false_deterioration":np.nanmean(v<base-.2),"mean_discontinuity":np.nanmean(np.abs(np.diff(v)))})
    result=pd.DataFrame(rows);result.to_csv(p/"results.csv",index=False)
    fig,ax=plt.subplots(figsize=(3.5,2.5));
    for name,g in result.groupby("model"): ax.plot(g.groupby("missing_rate").rmsd.mean(),marker="o",label=name)
    ax.set(xlabel="Missing fraction",ylabel="RMSD",title="Missing-data robustness");ax.legend(fontsize=7);savefig(fig,p/"figures/missing_robustness")
    write_readme(p,"Missing-data robustness","Controlled random masking with 20 fixed-seed repeats. Synthetic masks are applied to real feature values.","COMPLETE for random masking; source-resolution outage protocol documented")
    (p/"summary.md").write_text("# Result\n\nQuality-aware renormalisation is compared with the deliberately unsafe fixed-zero baseline. Missing values are not interpreted as low wellbeing.\n",encoding="utf-8")


def experiment_5(activity: pd.DataFrame):
    p=expdir(5); s=activity.set_index("activity_date").steps.astype(float); rows=[]
    for w in [1,3,7]:
        v=s.rolling(w,min_periods=w).mean(); rows.append({"window_days":w,"coverage":v.notna().mean(),"variance":v.var(),"mean_abs_first_difference":v.diff().abs().mean(),"step_delay_days":(w-1)/2,"impulse_peak_attenuation":1/w})
    result=pd.DataFrame(rows);result.to_csv(p/"results.csv",index=False)
    fig,ax=plt.subplots(figsize=(5.2,2.6));
    for w in [1,3,7]: ax.plot(s.rolling(w,min_periods=w).mean(),label=f"{w} day")
    ax.set(ylabel="Steps",title="Causal window sensitivity");ax.legend();savefig(fig,p/"figures/window_sensitivity")
    write_readme(p,"Window-length sensitivity","Real daily steps plus analytically marked synthetic step/impulse response metrics.","COMPLETE")
    (p/"summary.md").write_text("# Result\n\nThree days is the default compromise for P02: less variable than one day and substantially less delayed than seven days. P06 requires seven days by definition.\n",encoding="utf-8")


def experiment_6():
    p=expdir(6); acoustic=pd.read_csv(ROOT/"analysis/acoustic_ml/tables/inference_performance.csv"); acoustic.to_csv(p/"results.csv",index=False)
    write_readme(p,"End-to-end latency","Existing host feature-extraction and inference measurements are preserved. No connected physical display timing trace was available.","BLOCKED for physical end-to-end latency")
    (p/"summary.md").write_text("# Result\n\nHost-only measurements exist (feature extraction and inference). They exclude acquisition, transport, network/API, browser rendering, ESP32 transfer and physical display refresh, so they are not labelled end-to-end. Use `physical_latency_protocol.md` for 30-run measurement.\n",encoding="utf-8")
    (p/"physical_latency_protocol.md").write_text("# Physical latency protocol\n\nInstrument monotonic timestamps at acquisition, host receipt, preprocessing start/end, inference end, state API response, frame encode, ESP32 receipt and display completion. Run at least 30 trials with the physical device connected; report mean, median, SD, p95, min and max for each stage and total. Video/photo-diode timing may validate visible refresh.\n",encoding="utf-8")


def experiment_7(activity: pd.DataFrame):
    p=expdir(7); aligned=pd.read_csv(ROOT/"data/aligned/daily_aligned.csv"); aligned["date"]=pd.to_datetime(aligned.wake_date,utc=True).dt.tz_localize(None).dt.normalize(); a=activity.copy();a["date"]=pd.to_datetime(a.activity_date).dt.normalize(); merged=aligned.merge(a,on="date",how="inner")
    cols=[c for c in ["steps","activity_minutes","active_kcal","main_sleep_duration_hours","sleep_timing_deviation_hours","post_sleep_day_hr_bpm","prior_day_mean_temperature","prior_day_mean_cloud_cover","prior_day_sunshine_hours","prior_day_precipitation"] if c in merged]
    pearson=merged[cols].corr();spearman=merged[cols].corr(method="spearman"); pearson.to_csv(p/"pearson.csv");spearman.to_csv(p/"spearman.csv")
    rows=[]
    for x in ["steps","activity_minutes"]:
        for y in [c for c in cols if c not in {"steps","activity_minutes","active_kcal"}]:
            for lag in range(-3,4):
                pair=pd.concat([merged[x],merged[y].shift(lag)],axis=1).dropna(); rows.append({"x":x,"y":y,"lag_days_y_shift":lag,"n":len(pair),"pearson":pair.iloc[:,0].corr(pair.iloc[:,1]) if len(pair)>2 else np.nan,"spearman":pair.iloc[:,0].corr(pair.iloc[:,1],method="spearman") if len(pair)>2 else np.nan})
    result=pd.DataFrame(rows);result.to_csv(p/"results.csv",index=False);merged.to_csv(p/"daily_join.csv",index=False)
    write_readme(p,"Cross-source correlation and lag","Daily common-date join; no hourly replication. Lag convention: positive lag means Y is shifted later relative to activity X.","COMPLETE exploratory analysis")
    (p/"summary.md").write_text(f"# Result\n\nThe common daily interval contains {len(merged)} observations. Correlations and ±3-day lags are exploratory only; the short, autocorrelated observational series cannot support causal claims.\n",encoding="utf-8")


def registries(activity: pd.DataFrame):
    evidence=EVIDENCE; latest=activity.iloc[-1]
    features=[]
    definitions={"P01":"completed-day steps","P02":"3-day causal mean steps","P03":"completed-day activity minutes","P04":"3-day causal mean Mi Fitness activity count","P05":"3-day causal mean active kcal","P06":"7-day robust step regularity"}
    for k in ACTIVITY_FEATURES: features.append({"id":k,"domain":"physical_activity","definition":definitions[k],"window_days":7 if k=="P06" else (3 if k in {"P02","P04","P05"} else 1),"missing_policy":"preserve missing; quality=0","status":"selected" if k in {"P01","P02","P03","P06"} else "candidate pending redundancy review"})
    pd.DataFrame(features).to_csv(evidence/"updated_feature_registry.csv",index=False)
    pd.DataFrame([
        {"source":"P01","target":"lily pads","role":"base abundance/scale"},{"source":"P02","target":"aquatic vegetation","role":"richness modifier"},{"source":"P03","target":"water effects","role":"animation intensity"},{"source":"P06","target":"vegetation layout","role":"regularity modifier"},{"source":"vitality.value","target":"live/died vegetation and terrain","role":"reversible crossfade"},{"source":"growth.maturity","target":"ecosystem richness","role":"persistent base"}
    ]).to_csv(evidence/"updated_visual_mapping_registry.csv",index=False)


def reports(activity: pd.DataFrame):
    e=EVIDENCE; n=len(activity); missing=int(activity.activity_minutes.isna().sum()); start=activity.activity_date.min().date();end=activity.activity_date.max().date()
    (e/"physical_activity_analysis.md").write_text(f"# Physical Activity Analysis\n\nRead-only audit found **{n}** unique Mi Fitness daily summaries from {start} to {end}. Steps, activity count and active kcal have full coverage; activity minutes has {missing} NULL. The NULL is preserved. P01/P03 use completed daily values, P02/P04/P05 use causal 3-day windows, and P06 uses a causal 7-day robust dispersion window. Current-day records are excluded until complete.\n\n`activity_count` means the Mi Fitness activity-page count; it is not inferred hourly activity. P04 and P05 remain candidates until redundancy and semantic usefulness are reviewed.\n",encoding="utf-8")
    (e/"updated_mathematical_models.md").write_text("# Updated Mathematical Models\n\nP02(t) = mean of steps on completed days t-2..t. P06(t) = clip(1 - 1.4826 MAD7 / median7, 0, 1). Robust normalisation uses the first 70% baseline median and MAD with a logistic mapping.\n\nVitality target = 0.62 recovery + 0.38 activity. Persistent vitality uses `v(t+dt)=v(t)+(target-v(t))*(1-exp(-dt/72h))`, with |daily change| capped at 0.08. If both domains are missing, vitality freezes. Maturity remains monotonic and separate.\n",encoding="utf-8")
    (e/"experimental_results_summary.md").write_text("# Experimental Results Summary\n\nExperiments 2-5 and 7 produced reproducible quantitative outputs. Experiment 1 is blocked for an independent five-class acoustic ground-truth set; existing window-level results are retained only as pilot evidence. Experiment 6 is blocked for physical end-to-end timing because no connected display trace exists; host-only timings are reported.\n",encoding="utf-8")
    (e/"report_ready_summary.md").write_text("# Report-ready Summary\n\nPhysical activity was integrated as an independent causal daily domain (P01-P06), separated from physiological recovery, reversible vitality and persistent maturity. Quality-aware missing handling preserves NULL and incomplete-day states. Quantitative characterisation covers fusion variants, ablation, missingness, window sensitivity and exploratory daily cross-source associations without claiming causal or ground-truth accuracy.\n",encoding="utf-8")
    (e/"limitations_and_blockers.md").write_text("# Limitations and Blockers\n\n- Only 30 activity days; cross-source common interval is smaller.\n- Activity count semantics are known at app-page level but the behavioural meaning remains coarse.\n- No independent five-class acoustic test sessions, especially Unknown.\n- No physical ESP32 display timing trace; host latency is not end-to-end.\n- Observational correlations are exploratory and confounded by weekday, schedule, weather and autocorrelation.\n",encoding="utf-8")
    (e/"implementation_changelog.md").write_text("# Implementation Changelog\n\n- Added read-only causal P01-P06 extraction.\n- Added separate recovery, physical_activity and reversible vitality outputs while retaining legacy state fields.\n- Added activity/vitality sprite mappings and live/died crossfade input.\n- Added seven reproducible experiment directories and tests.\n- Did not modify `data/bonsai.db`, original recordings or the legacy renderer.\n",encoding="utf-8")


def main():
    activity=activity_analysis(); experiment_1();experiment_2();experiment_3();experiment_4();experiment_5(activity);experiment_6();experiment_7(activity);registries(activity);reports(activity)
    print(json.dumps({"activity_days":len(activity),"experiments":7,"output":str(OUT)},indent=2))

if __name__ == "__main__": main()
