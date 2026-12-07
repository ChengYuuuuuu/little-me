"""Generate the final, code-grounded technical evidence package."""
from __future__ import annotations
import hashlib,json,sys
from pathlib import Path
import joblib,numpy as np,pandas as pd
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:sys.path.insert(0,str(ROOT))
from state_engine.config import DEFAULT_WEIGHTS,GROWTH_FEATURES,APPEARANCE_FEATURES,ACTIVITY_FEATURES
from state_engine.engine import HistoricalReplay
from state_engine.fusion import fuse,visual_channels

E=ROOT/"analysis/report_evidence";X=E/"experiments";SEED=71003
WEATHER={"G05","G06","G07","A01","A02","A03","A04","A05","A06"};SLEEP={"G02","G03","A09"};HR={"A08"};ACT=set(ACTIVITY_FEATURES)
ALL=GROWTH_FEATURES+APPEARANCE_FEATURES+ACTIVITY_FEATURES
clamp=lambda x:max(0.,min(1.,float(x)))
ease=lambda x:clamp(x)**2*(3-2*clamp(x))

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def clean(v):return None if v is None or pd.isna(v) else float(v)
def vitality_target(f,q):
    r=[f.get(k) for k in ("G02","G03","A09") if f.get(k) is not None and q.get(k,1)>0];a=[f.get(k) for k in ("P01","P02","P03") if f.get(k) is not None and q.get(k,1)>0]
    if not r and not a:return None
    return clamp(.62*(np.mean(r) if r else .5)+.38*(np.mean(a) if a else .5))
def outputs(f,q,model="C"):
    z=fuse(f,q,model,True);v=visual_channels(f,z);vt=vitality_target(f,q);p1=f.get("P01");p2=f.get("P02")
    return {"growth":z["growth_signal"],"appearance":z["appearance_signal"],"thermal":v["thermal"],"luminosity":v["luminosity"],"moisture":v["moisture"],"rhythm":v["rhythm"],"vitality_target":np.nan if vt is None else vt,"lily_scale":np.nan if p1 is None or q.get("P01",0)<=0 else .65+.60*ease(p1),"aquatic_richness":np.nan if p2 is None or q.get("P02",0)<=0 else .35+.65*ease(p2)}

def states():return HistoricalReplay().timeline("C",True,False)

def model_details():
    package=joblib.load(ROOT/"models/acoustic/trained_model.joblib");model=package["model"]
    detail={"model_version":package["model_version"],"estimator":type(model).__name__,"network_structure":"not a neural network; ensemble of decision trees","n_estimators":model.n_estimators,"max_depth":model.max_depth,"min_samples_leaf":model.min_samples_leaf,"class_weight":model.class_weight,"random_state":model.random_state,"n_jobs":model.n_jobs,"actual_tree_count":len(model.estimators_),"tree_depth_min":min(t.tree_.max_depth for t in model.estimators_),"tree_depth_max":max(t.tree_.max_depth for t in model.estimators_),"tree_depth_mean":float(np.mean([t.tree_.max_depth for t in model.estimators_])),"feature_order":package["feature_order"],"class_mapping":package["class_mapping"],"preprocessing":package["preprocessing"],"sample_rate":package["sample_rate"],"window_seconds":package["window_seconds"],"stride_seconds":package["stride_seconds"],"confidence_threshold":package["confidence_threshold"],"model_sha256":sha(ROOT/"models/acoustic/trained_model.joblib")}
    (X/"experiment_01"/"actual_model_details.json").write_text(json.dumps(detail,indent=2),encoding="utf-8")
    return detail

def formula_evidence():
    rows=[]
    for group,keys in (("growth",GROWTH_FEATURES),("appearance",APPEARANCE_FEATURES)):
        for k in keys:rows.append({"group":group,"feature":k,"model_A_base_weight":1,"model_B_base_weight":DEFAULT_WEIGHTS[k],"model_C_base_weight":DEFAULT_WEIGHTS[k],"model_C_quality_multiplier":"q_i in [0,1]"})
    pd.DataFrame(rows).to_csv(X/"experiment_02"/"fusion_weights.csv",index=False)
    spec={"normalised_input":"x_i clipped to [0,1]; upstream feature-specific normalisation","A":"sum(x_i)/N_valid","B":"sum(w_i*x_i)/sum(w_i) over valid inputs","C":"sum(w_i*q_i*x_i)/sum(w_i*q_i) over valid inputs","missing":"None/non-finite omitted; zero total effective weight returns neutral 0.5","reported_quality":"current implementation clamp(sum effective weights,0,1), not a probability and not divided by maximum weight","nonlinearity":"fusion itself is linear weighted mean plus [0,1] clipping; renderer ease is t^2(3-2t)"}
    (X/"experiment_02"/"mathematical_specification.json").write_text(json.dumps(spec,indent=2),encoding="utf-8")

def ablation(ss):
    p=X/"experiment_03";base=pd.DataFrame([outputs(s["features"],s["feature_quality"]) for s in ss]);scenarios={"full":set(),"without_weather":WEATHER,"without_sleep":SLEEP,"without_hr":HR,"without_activity":ACT,"without_quality_scores":set(),"weather_only":SLEEP|HR|ACT,"personal_only":WEATHER}
    rows=[];series=[]
    for name,removed in scenarios.items():
        vals=[];cover=[]
        for s in ss:
            f=dict(s["features"]);q=dict(s["feature_quality"])
            for k in removed:f[k]=None;q[k]=0
            if name=="without_quality_scores":q={k:1 if f.get(k) is not None else 0 for k in f}
            o=outputs(f,q);vals.append(o);cover.append(np.mean([f.get(k) is not None and q.get(k,0)>0 for k in ALL]))
        df=pd.DataFrame(vals);series.append(df.assign(scenario=name,timestamp=[s["timestamp_utc"] for s in ss]))
        row={"scenario":name,"hours":len(df),"effective_input_coverage_mean":np.mean(cover)}
        for c in base:
            valid=base[c].notna()&df[c].notna();row[f"{c}_coverage"] = valid.mean();row[f"{c}_rmsd"] = float(np.sqrt(np.mean((df.loc[valid,c]-base.loc[valid,c])**2))) if valid.any() else np.nan;row[f"{c}_mean_abs_change"] = df[c].diff().abs().mean();row[f"{c}_mean_delta"]=(df[c]-base[c]).mean()
        rows.append(row)
    pd.DataFrame(rows).to_csv(p/"complete_ablation_results.csv",index=False);pd.concat(series).to_csv(p/"complete_ablation_timeseries.csv",index=False)

def missing(ss):
    p=X/"experiment_04";rng=np.random.default_rng(SEED);baseline=pd.DataFrame([outputs(s["features"],s["feature_quality"]) for s in ss]);rows=[]
    def score(kind,rate,rep,masked,condition):
        df=pd.DataFrame(masked);common=[c for c in baseline if baseline[c].notna().any()];composite=df[common].mean(axis=1);basecomp=baseline[common].mean(axis=1);delta=composite-basecomp
        rows.append({"condition":condition,"missing_rate":rate,"repeat":rep,"method":kind,"n_hours":len(df),"output_availability":composite.notna().mean(),"rmsd":np.sqrt(np.nanmean(delta**2)),"false_deterioration_rate":np.nanmean(delta < -.20),"mean_discontinuity":composite.diff().abs().mean(),"mean_delta":delta.mean()})
    for rate in (.10,.25,.50,.75):
        for rep in range(30):
            masks=rng.random((len(ss),len(ALL)))<rate
            for kind in ("model_C_quality_aware","fixed_zero"):
                out=[]
                for i,s in enumerate(ss):
                    f=dict(s["features"]);q=dict(s["feature_quality"])
                    for j,k in enumerate(ALL):
                        if masks[i,j]:
                            if kind=="model_C_quality_aware":f[k]=None;q[k]=0
                            else:f[k]=0;q[k]=1
                    out.append(outputs(f,q,"C"))
                score(kind,rate,rep,out,"random_independent")
    # Source-specific contiguous outages on the real hourly replay.
    groups={"weather":WEATHER,"sleep":SLEEP,"activity":ACT,"all":set(ALL)}
    for hours in (1,6,24,72):
        starts=np.linspace(0,max(0,len(ss)-hours),min(10,max(1,len(ss)-hours+1)),dtype=int)
        for source,keys in groups.items():
            for rep,start in enumerate(starts):
                for kind in ("model_C_quality_aware","fixed_zero"):
                    out=[]
                    for i,s in enumerate(ss):
                        f=dict(s["features"]);q=dict(s["feature_quality"])
                        if start<=i<start+hours:
                            for k in keys:
                                if kind=="model_C_quality_aware":f[k]=None;q[k]=0
                                else:f[k]=0;q[k]=1
                        out.append(outputs(f,q,"C"))
                    score(kind,hours/len(ss),rep,out,f"outage_{source}_{hours}h")
    raw=pd.DataFrame(rows);raw.to_csv(p/"complete_missing_raw_results.csv",index=False)
    agg=raw.groupby(["condition","missing_rate","method"]).agg(repeats=("repeat","nunique"),rmsd_mean=("rmsd","mean"),rmsd_sd=("rmsd","std"),rmsd_ci_low=("rmsd",lambda x:x.quantile(.025)),rmsd_ci_high=("rmsd",lambda x:x.quantile(.975)),false_deterioration_mean=("false_deterioration_rate","mean"),false_deterioration_sd=("false_deterioration_rate","std"),availability_mean=("output_availability","mean"),discontinuity_mean=("mean_discontinuity","mean")).reset_index();agg.to_csv(p/"complete_missing_summary.csv",index=False)
    definition={"seed":SEED,"random_repeats":30,"false_deterioration":"fraction of hourly replay outputs for which mean available output-channel delta versus unmasked baseline is < -0.20","quality_aware":"actual state_engine.fusion.fuse with model='C'; missing feature=None and q=0","fixed_zero":"missing feature forced to 0 with q=1","outage_note":"weather is hourly; sleep/activity are daily summaries held across hours, so 1h/6h outages test delivery loss, not new independent daily observations"};(p/"definitions.json").write_text(json.dumps(definition,indent=2),encoding="utf-8")

def windows():
    p=X/"experiment_05";activity=pd.read_csv(E/"updated_activity_features.csv");s=activity.steps.astype(float);rng=np.random.default_rng(SEED);rows=[]
    for w in (1,3,7):
        v=s.rolling(w,min_periods=w).mean();diff=v.diff().abs();boots=[]
        valid=v.dropna().to_numpy()
        for _ in range(1000):boots.append(np.var(rng.choice(valid,len(valid),replace=True),ddof=1))
        rows.append({"window_days":w,"valid_days":v.notna().sum(),"coverage":v.notna().mean(),"mean":v.mean(),"variance":v.var(),"variance_bootstrap_ci_low":np.quantile(boots,.025),"variance_bootstrap_ci_high":np.quantile(boots,.975),"std":v.std(),"mean_abs_first_difference":diff.mean(),"max_abs_first_difference":diff.max(),"analytical_step_midpoint_delay_days":(w-1)/2,"impulse_peak_attenuation":1/w})
    pd.DataFrame(rows).to_csv(p/"complete_window_comparison.csv",index=False)

def vitality(ss):
    p=X/"experiment_08_vitality_sensitivity";p.mkdir(exist_ok=True);daily=[]
    for s in ss:
        if pd.Timestamp(s["timestamp_utc"]).hour==23:
            f=s["features"];q=s["feature_quality"];r=[f.get(k) for k in ("G02","G03","A09") if f.get(k) is not None and q.get(k,0)>0];a=[f.get(k) for k in ("P01","P02","P03") if f.get(k) is not None and q.get(k,0)>0];daily.append((np.mean(r) if r else .5,np.mean(a) if a else .5))
    def sim(w,tau,cap):
        v=.72;out=[]
        for r,a in daily:
            target=w*r+(1-w)*a;v=clamp(v+np.clip((target-v)*(1-np.exp(-24/tau)),-cap,cap));out.append(v)
        return np.array(out)
    default=sim(.62,72,.08);rows=[]
    for w in (.4,.62,.8):
        for tau in (24,72,168):
            for cap in (.04,.08,.16):
                v=sim(w,tau,cap);rows.append({"recovery_weight":w,"activity_weight":1-w,"tau_hours":tau,"daily_cap":cap,"n_days":len(v),"mean":v.mean(),"std":v.std(),"range":np.ptp(v),"mean_abs_daily_change":np.mean(np.abs(np.diff(v))),"rmsd_from_default":np.sqrt(np.mean((v-default)**2))})
    pd.DataFrame(rows).to_csv(p/"vitality_parameter_sensitivity.csv",index=False);(p/"README.md").write_text("# Vitality parameter sensitivity\n\n0.62/0.38, 72 h and 0.08 were design parameters, not empirically fitted coefficients. This grid characterises sensitivity on the real replay; it does not validate a health construct.\n",encoding="utf-8")

def cross_source():
    p=X/"experiment_07";df=pd.read_csv(p/"daily_join.csv");numeric=df.select_dtypes(include=np.number);numeric.corr().to_csv(p/"pearson_complete_matrix.csv");numeric.corr(method="spearman").to_csv(p/"spearman_complete_matrix.csv")
    n=pd.DataFrame(index=numeric.columns,columns=numeric.columns,dtype=int)
    for a in numeric:
        for b in numeric:n.loc[a,b]=numeric[[a,b]].dropna().shape[0]
    n.to_csv(p/"pairwise_valid_n.csv")

def inventory():
    paths=[]
    for base in [E,ROOT/"analysis/acoustic_ml",ROOT/"analysis/state_engine",ROOT/"analysis/cross_source"]:
        for f in base.rglob("*"):
            if f.is_file() and f.suffix.lower() in {".csv",".json",".png",".svg",".pdf",".py",".md"}:paths.append({"path":str(f.relative_to(ROOT)).replace('\\','/'),"type":f.suffix.lower()[1:],"bytes":f.stat().st_size})
    for f in [ROOT/"scripts/physical_activity_evaluation.py",ROOT/"scripts/technical_evidence_final.py",ROOT/"scripts/evaluate_independent_acoustic_test.py",ROOT/"scripts/esp32_e2e_latency.py",ROOT/"scripts/acoustic_training.py",ROOT/"sensors/acoustic_inference.py"]:paths.append({"path":str(f.relative_to(ROOT)).replace('\\','/'),"type":"py","bytes":f.stat().st_size})
    pd.DataFrame(paths).drop_duplicates("path").sort_values("path").to_csv(E/"evidence_file_inventory.csv",index=False)

def report(model):
    text=f"""# Final Technical Evidence

Generated from the actual repository and local experimental data. Original WAV files and `data/bonsai.db` were not modified.

## 1. Actual acoustic model

The saved model is **scikit-learn RandomForestClassifier**, not a neural network: 120 trees, `max_depth=8`, `min_samples_leaf=2`, balanced class weights, seed 42. Actual saved-tree depth range is {model['tree_depth_min']}–{model['tree_depth_max']} (mean {model['tree_depth_mean']:.2f}). Input is the nine-element vector `rms, peak, crest_factor, envelope_variation, active_time_ratio, peak_count, rise_time, inter_peak_interval, autocorrelation_lag1`. Missing/non-finite features use medians fitted on train+validation only.

Training data are four approximately 30 s recordings: cough→C01, laughter→C02, singing→C03, keyboard→C04. Each recording was split chronologically 60/20/20 before 2 s windows with 1 s stride. Preprocessing is DC removal only (`raw`). E2 was selected on validation; the final forest was refit on train+validation. The locked within-recording test contains 20 windows and is not independent-recording evidence. C05 Unknown is rejection, not a trained class. Mean probabilities are smoothed over the latest three live windows; reject if maximum score < {model['confidence_threshold']:.6f} or RMS < 1e-5.

Code: `scripts/acoustic_training.py` (features, split, selection, packaging), `scripts/acoustic_analysis.py` (feature calculation), `sensors/acoustic_inference.py` (live decision), `models/acoustic/trained_model.joblib` (SHA-256 `{model['model_sha256']}`). Full machine-readable details: `experiments/experiment_01/actual_model_details.json`. The locked 100-sample protocol and evaluator are beside it and in `scripts/evaluate_independent_acoustic_test.py`.

## 2. Fusion Models A/B/C

For valid features V: A = Σxᵢ/|V|; B = Σwᵢxᵢ/Σwᵢ; C = Σwᵢqᵢxᵢ/Σwᵢqᵢ. Inputs are clipped to [0,1]. None/non-finite inputs are omitted; if total effective weight is zero, output is 0.5. Full weights are in `experiment_02/fusion_weights.csv`. Fusion is linear apart from clipping. Renderer smoothstep is `t²(3−2t)`.

The earlier missing experiment used `nanmean`, so it was not literally Model C. `complete_missing_raw_results.csv` corrects this by calling `fuse(..., model='C')`. Model C is now the actual quality-aware condition. Current `growth_quality`/`appearance_quality` are clipped sums of effective weights, not calibrated probabilities or fractional coverage—an important implementation limitation.

## 3. Vitality

`0.62 recovery + 0.38 activity`, time constant 72 h and daily cap 0.08 were **design parameters**, not fitted or clinically validated. The 27-combination sensitivity grid is in `experiment_08_vitality_sensitivity/vitality_parameter_sensitivity.csv`. Missing both domains freezes state. Vitality is reversible; Maturity remains persistent.

## 4. Ablation and missingness

Complete ablations include full, without weather, sleep, HR, activity, quality scores, weather-only and personal-only. The tables report input/output coverage, RMSD, mean delta, mean absolute change and the actual Canvas-related lily/richness/vitality outputs. HR ablation is expected to be zero in this replay because A08 is absent.

Missingness raw results use seed {SEED}, 30 repeats for each 10/25/50/75% random rate, plus 1/6/24/72 h contiguous outages for weather, sleep, activity and all sources. False deterioration is the fraction of replay hours where the mean available output-channel delta from the unmasked baseline is below −0.20. Raw and uncertainty summaries are in Experiment 04.

## 5. Windows and cross-source evidence

The full 1/3/7-day table includes valid days, coverage, variance with 1,000 bootstrap resamples, temporal variation, analytical delay and impulse attenuation. Cross-source matrices use the common 2026-11-07–2026-11-21 interval: only 15 daily observations. Pairwise N and ±3-day lag results are supplied. These correlations are exploratory, autocorrelated and unsuitable for causal claims.

## 6. Canvas 2D execution audit

Actual path: SQLite daily activity → `state_engine/activity.py` P01–P06 → `HistoricalReplay.timeline()` → `/api/v1/replay/state` → `visualisation/src/main.js` → `SpriteRenderer.updateState()` → `mapState()` → `dataTransform()`/`drawInstance()`.

- P01 affects lily-pad scale: `0.65 + 0.60*smoothstep(P01)` when valid.
- P02 multiplies aquatic richness: `0.35 + 0.65*smoothstep(P02)` when valid.
- Vitality drives live/died alpha: live opacity `v`, died opacity `1-v`; `vegetationHealth` approaches target exponentially in render time.
- P03 reaches `mapped.physical.minutes` but its declared animation mapping is **not consumed by drawing code**.
- P04 and P05 reach state/API but have **no Canvas mapping**.
- P06 reaches `mapped.physical.regularity` but is **not consumed by drawing code**.

Therefore P01, P02 and Vitality currently have verified Canvas effects; P03–P06 do not all influence pixels. This is reported rather than silently adding new functionality. `renderer_evidence_low.png` and `renderer_evidence_high.png` are actual Canvas captures; the pixel-difference JSON and renderer tests establish that healthy/dead crossfade is executed, not only registered.

## 7. ESP32 latency

The executable protocol distinguishes host inference from network, frame encoding, ESP32 receipt and visible refresh. `stimulus` and `display_visible` require manual/video or photodiode observation. No physical end-to-end results are claimed until 30 complete trials exist.

## 8. Test and file inventory

`test_results.json` records exact pass/fail counts and commands. `evidence_file_inventory.csv` lists every existing figure, CSV, JSON and analysis script in scope.
"""
    (E/"technical_evidence_final.md").write_text(text,encoding="utf-8")

def main():
    ss=states();m=model_details();formula_evidence();ablation(ss);missing(ss);windows();vitality(ss);cross_source();report(m);inventory();print(json.dumps({"states":len(ss),"output":str(E)},indent=2))
if __name__=="__main__":main()
