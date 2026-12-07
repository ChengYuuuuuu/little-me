"""Phase 4B feature selection and normalisation using the fixed 15-day record."""
from __future__ import annotations
import base64, html, json, math, sqlite3
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]; PROC=ROOT/"data"/"processed"; FILT=ROOT/"data"/"filtered"; DB=ROOT/"data"/"bonsai.db"
OUT=ROOT/"analysis"/"feature_selection"; TAB=OUT/"tables"; FIG=OUT/"figures"; STATE=ROOT/"data"/"state_inputs"
START=pd.Timestamp("2026-11-07T00:00:00Z"); END=pd.Timestamp("2026-11-22T00:00:00Z")
COLORS={"weather":"#5485AE","heart_rate":"#CB7777","sleep":"#65A48B"}
G={"G01":("daily_main_sleep_hours","Sleep","h"),"G02":("sleep_3d_causal_mean_hours","Sleep","h"),"G03":("sleep_timing_regularity_deviation_hours","Sleep","h"),"G04":("daily_sunshine_hours","Weather","h"),"G05":("sunshine_3d_causal_sum_hours","Weather","h"),"G06":("temperature_3d_causal_mean_c","Weather","degC"),"G07":("precipitation_3d_causal_sum_mm","Weather","mm"),"G08":("daily_time_weighted_hr_bpm","Heart rate","bpm")}
A={"A01":("current_temperature_c","Weather","degC"),"A02":("temperature_trend_6h_c","Weather","degC/6h"),"A03":("cloud_cover_3h_causal_mean_pct","Weather","%"),"A04":("precipitation_6h_causal_sum_mm","Weather","mm"),"A05":("sunshine_6h_causal_sum_hours","Weather","h"),"A06":("daylight_clock_proxy","Weather","boolean"),"A07":("heart_rate_30min_causal_mean_bpm","Heart rate","bpm"),"A08":("heart_rate_time_of_day_deviation_bpm","Heart rate","bpm"),"A09":("most_recent_main_sleep_hours","Sleep","h")}

def utc(s): return pd.to_datetime(s,utc=True,format="mixed")
def circular_diff(a,b): return ((np.asarray(a)-np.asarray(b)+12)%24)-12
def save(fig,code):
    fig.tight_layout(); fig.savefig(FIG/f"{code}.png",dpi=300,bbox_inches="tight",metadata={"Date":None}); fig.savefig(FIG/f"{code}.svg",bbox_inches="tight",metadata={"Date":None}); plt.close(fig)
def style(): plt.rcParams.update({"figure.facecolor":"white","axes.facecolor":"white","font.size":8,"axes.grid":True,"grid.alpha":.25,"svg.hashsalt":"phase4b"})

def build_growth():
    s=pd.read_csv(PROC/"sleep_daily.csv"); w=pd.read_csv(PROC/"weather_daily.csv"); h=pd.read_csv(PROC/"heart_rate_daily.csv")
    s["date_utc"]=utc(s.sleep_date_local).dt.normalize(); w["date_utc"]=utc(w.date_utc).dt.normalize(); h["date_utc"]=utc(h.date_utc).dt.normalize()
    x=w.merge(s,on="date_utc",how="outer",suffixes=("_weather","_sleep")).merge(h[["date_utc","time_weighted_mean_bpm","coverage","quality_flag"]],on="date_utc",how="left",suffixes=("","_hr")).sort_values("date_utc")
    x["daily_main_sleep_hours"]=x.main_sleep_duration_minutes/60
    x["sleep_3d_causal_mean_hours"]=x.daily_main_sleep_hours.rolling(3,min_periods=1).median()
    onset=utc(x.main_sleep_onset_local).dt.tz_convert("Europe/London"); clock=onset.dt.hour+onset.dt.minute/60
    # Causal circular centre: only current and preceding two local wake dates.
    reg=[]
    for i,v in enumerate(clock):
        hist=clock.iloc[max(0,i-3):i].dropna().to_numpy()
        centre=(np.angle(np.mean(np.exp(2j*np.pi*hist/24)))*24/(2*np.pi))%24 if len(hist)>=2 else np.nan
        reg.append(abs(circular_diff(v,centre)) if pd.notna(v) and pd.notna(centre) else np.nan)
    x["sleep_timing_regularity_deviation_hours"]=reg
    x["daily_sunshine_hours"]=x.total_sunshine_duration/3600
    x["sunshine_3d_causal_sum_hours"]=x.daily_sunshine_hours.rolling(3,min_periods=1).sum()
    x["temperature_3d_causal_mean_c"]=x.mean_temperature_2m.rolling(3,min_periods=1).mean()
    x["precipitation_3d_causal_sum_mm"]=x.total_precipitation.rolling(3,min_periods=1).sum()
    x["daily_time_weighted_hr_bpm"]=x.time_weighted_mean_bpm; x["heart_rate_coverage"]=x.coverage_hr if "coverage_hr" in x else x.coverage
    return x

def sync_lookup():
    with sqlite3.connect(f"file:{DB.as_posix()}?mode=ro",uri=True) as db:
        hr=pd.read_sql_query("SELECT timestamp_utc,synced_at_utc FROM heart_rate WHERE timestamp_utc>=? AND timestamp_utc<?",db,params=(START.isoformat().replace("+00:00","Z"),END.isoformat().replace("+00:00","Z")))
        sleep=pd.read_sql_query("SELECT end_utc,synced_at_utc FROM sleep_sessions WHERE end_utc>=? AND end_utc<?",db,params=(START.isoformat().replace("+00:00","Z"),END.isoformat().replace("+00:00","Z")))
    hr["timestamp_utc"]=utc(hr.timestamp_utc); hr["synced_at_utc"]=utc(hr.synced_at_utc); sleep["end_utc"]=utc(sleep.end_utc); sleep["synced_at_utc"]=utc(sleep.synced_at_utc)
    return hr,sleep

def build_appearance(growth):
    w=pd.read_csv(PROC/"weather_hourly.csv"); h5=pd.read_csv(FILT/"heart_rate_5min.csv"); w["timestamp_utc"]=utc(w.timestamp_utc); w["retrieval_timestamp_utc"]=utc(w.retrieval_timestamp_utc); h5["timestamp_utc"]=utc(h5.timestamp_utc)
    x=w.sort_values("timestamp_utc").copy(); x["current_temperature_c"]=x.temperature_2m; x["temperature_trend_6h_c"]=x.temperature_2m-x.temperature_2m.shift(6)
    x["cloud_cover_3h_causal_mean_pct"]=x.cloud_cover.rolling(3,min_periods=1).mean(); x["precipitation_6h_causal_sum_mm"]=x.precipitation.rolling(6,min_periods=1).sum(); x["sunshine_6h_causal_sum_hours"]=x.sunshine_duration.rolling(6,min_periods=1).sum()/3600
    # Historical weather lacks is_day; this is an explicit clock proxy, not an observation.
    local=x.timestamp_utc.dt.tz_convert("Europe/London"); x["daylight_clock_proxy"]=((local.dt.hour>=7)&(local.dt.hour<17)).astype(int)
    h5["hr_weighted"]=h5.time_weighted_mean_bpm*h5.coverage; h5["heart_rate_30min_causal_mean_bpm"]=h5.hr_weighted.rolling(6,min_periods=1).sum()/h5.coverage.rolling(6,min_periods=1).sum().replace(0,np.nan); h5["hr_30min_coverage"]=h5.coverage.rolling(6,min_periods=1).mean()
    hourly=h5.set_index("timestamp_utc").resample("1h").last().reset_index(); x=x.merge(hourly[["timestamp_utc","heart_rate_30min_causal_mean_bpm","hr_30min_coverage"]],on="timestamp_utc",how="left")
    hour=x.timestamp_utc.dt.hour; baselines=[]
    for i,r in x.iterrows():
        prior=x.loc[:i-1] if i else x.iloc[:0]; vals=prior.loc[prior.timestamp_utc.dt.hour==r.timestamp_utc.hour,"heart_rate_30min_causal_mean_bpm"].dropna(); baselines.append(vals.median() if len(vals)>=3 else np.nan)
    x["heart_rate_time_of_day_deviation_bpm"]=x.heart_rate_30min_causal_mean_bpm-np.asarray(baselines)
    sleeps=growth[["main_sleep_wake_utc","daily_main_sleep_hours"]].copy(); sleeps["main_sleep_wake_utc"]=utc(sleeps.main_sleep_wake_utc); sleeps=sleeps.sort_values("main_sleep_wake_utc")
    x=pd.merge_asof(x.sort_values("timestamp_utc"),sleeps,left_on="timestamp_utc",right_on="main_sleep_wake_utc",direction="backward"); x["most_recent_main_sleep_hours"]=x.daily_main_sleep_hours; x["date_utc"]=x.timestamp_utc.dt.normalize()
    return x

def metrics(frame,code,name,source,unit,resolution,availability_note):
    s=pd.to_numeric(frame[name],errors="coerce"); valid=s.dropna(); completeness=float(s.notna().mean()); variation=float(valid.std()) if len(valid)>1 else 0; med=float(valid.median()) if len(valid) else np.nan; mad=float(np.median(np.abs(valid-med))) if len(valid) else np.nan
    dif=valid.diff().abs().dropna(); stability=float(1/(1+(dif.median()/(mad+1e-12)))) if len(dif) else np.nan
    outliers=float(np.mean(np.abs(valid-med)>3*1.4826*(mad+1e-12))) if len(valid) else np.nan
    return {"feature_id":code,"feature":name,"source":source,"unit":unit,"resolution":resolution,"rows":len(s),"valid_rows":len(valid),"completeness":completeness,"coverage":completeness,"mean":valid.mean(),"std":variation,"min":valid.min(),"max":valid.max(),"temporal_stability_score":stability,"robust_outlier_ratio":outliers,"availability_note":availability_note}

def assess(q):
    recommendation={"G01":"optional","G02":"recommended","G03":"recommended","G04":"redundant","G05":"recommended","G06":"recommended","G07":"recommended","G08":"optional",
                    "A01":"recommended","A02":"recommended","A03":"recommended","A04":"recommended","A05":"recommended","A06":"recommended","A07":"optional","A08":"optional","A09":"recommended"}
    redundancy={"G01":"retained as interpretable raw counterpart to G02","G02":"overlaps G01 by construction","G03":"distinct circular timing signal","G04":"subsumed by causal G05 for slow state","G05":"overlaps G04 by construction","G06":"distinct thermal state","G07":"zero-inflated accumulation","G08":"distinct source but delayed sync",
                "A01":"related to A02 but state vs change","A02":"derived from A01","A03":"partly inverse to sunshine, not equivalent","A04":"zero-inflated","A05":"partly inverse to cloud, not equivalent","A06":"clock proxy, not observed is_day","A07":"related to A08 but absolute vs relative","A08":"derived from A07 and retrospective baseline","A09":"stepwise daily context"}
    rows=[]
    for _,r in q.iterrows():
        delayed="delayed" in r.availability_note or "retrospective" in r.availability_note or "available only after" in r.availability_note
        reliability=5 if r.completeness>=.98 else 4 if r.completeness>=.8 else 2
        realtime=2 if delayed else 5
        informative=4 if r["std"]>0 else 1; responsive=4 if r.resolution=="hourly" else 2
        rows.append({**r.to_dict(),"reliability_score_1_5":reliability,"informativeness_score_1_5":informative,"responsiveness_score_1_5":responsive,"interpretability_score_1_5":5 if r.feature_id not in {"G03","A08"} else 4,"design_relevance_score_1_5":4,"realtime_availability_score_1_5":realtime,"redundancy_evidence":redundancy[r.feature_id],"selection":recommendation[r.feature_id]})
    return pd.DataFrame(rows)

def scale_values(s,method,feature):
    x=pd.to_numeric(s,errors="coerce"); valid=x.dropna()
    physical={"daily_main_sleep_hours":(3,10),"sleep_3d_causal_mean_hours":(3,10),"sleep_timing_regularity_deviation_hours":(0,6),"daily_sunshine_hours":(0,16),"sunshine_3d_causal_sum_hours":(0,36),"temperature_3d_causal_mean_c":(-10,35),"precipitation_3d_causal_sum_mm":(0,25),"daily_time_weighted_hr_bpm":(40,180),"current_temperature_c":(-10,35),"temperature_trend_6h_c":(-10,10),"cloud_cover_3h_causal_mean_pct":(0,100),"precipitation_6h_causal_sum_mm":(0,10),"sunshine_6h_causal_sum_hours":(0,6),"daylight_clock_proxy":(0,1),"heart_rate_30min_causal_mean_bpm":(40,180),"heart_rate_time_of_day_deviation_bpm":(-30,30),"most_recent_main_sleep_hours":(3,10)}
    if not len(valid): return x
    if method=="N01_fixed_physical": lo,hi=physical[feature]; y=(x-lo)/(hi-lo)
    elif method=="N02_minmax_retrospective": lo,hi=valid.min(),valid.max(); y=(x-lo)/(hi-lo+1e-12)
    elif method=="N03_robust_percentile_retrospective": lo,hi=valid.quantile(.05),valid.quantile(.95); y=(x-lo)/(hi-lo+1e-12)
    elif method=="N04_baseline_relative": med=valid.median(); scale=1.4826*np.median(np.abs(valid-med))+1e-12; y=.5+.2*(x-med)/scale
    else:
        if "precipitation" in feature: y=1-np.exp(-np.maximum(x,0)/5)
        elif feature in {"daily_time_weighted_hr_bpm","heart_rate_30min_causal_mean_bpm"}: y=1/(1+np.exp(-(x-80)/15))
        else: y=scale_values(x,"N01_fixed_physical",feature)
    return y.clip(0,1)

def normalisation_table(growth,appearance):
    rows=[]; methods=["N01_fixed_physical","N02_minmax_retrospective","N03_robust_percentile_retrospective","N04_baseline_relative","N05_bounded_nonlinear"]
    for code,(name,source,unit) in {**G,**A}.items():
        frame=growth if code.startswith("G") else appearance; raw=pd.to_numeric(frame[name],errors="coerce")
        for method in methods:
            y=scale_values(raw,method,name); rows.append({"feature_id":code,"feature":name,"method":method,"valid_rows":int(y.notna().sum()),"output_mean":y.mean(),"output_std":y.std(),"information_rank_correlation":raw.corr(y,method="spearman"),"saturation_ratio":float(((y<=0)|(y>=1)).mean()),"median_absolute_step":y.diff().abs().median(),"missing_preserved":int(y.isna().sum())==int(raw.isna().sum()),"retrospective_fit":method in {"N02_minmax_retrospective","N03_robust_percentile_retrospective","N04_baseline_relative"}})
    return pd.DataFrame(rows)

def recommended_table():
    choices={"G02":("N01_fixed_physical","causal three-day sleep summary; raw G01 remains inspectable"),"G03":("N01_fixed_physical","circular timing deviation, direction-neutral"),"G05":("N01_fixed_physical","causal accumulated sunshine"),"G06":("N01_fixed_physical","interpretable thermal range"),"G07":("N05_bounded_nonlinear","skewed precipitation accumulation; mapping remains direction-neutral"),
             "A01":("N01_fixed_physical","current weather state"),"A02":("N01_fixed_physical","temperature change distinct from level"),"A03":("N01_fixed_physical","native bounded percentage"),"A04":("N05_bounded_nonlinear","zero-inflated recent precipitation"),"A05":("N01_fixed_physical","bounded six-hour accumulation"),"A06":("none","binary clock proxy; replace with observed is_day in live API"),"A09":("N01_fixed_physical","latest sleep context, stepwise until next sync")}
    return pd.DataFrame([{"feature_id":k,"feature":({**G,**A})[k][0],"status":"recommended","normalisation":v[0],"reason":v[1]} for k,v in choices.items()])

def figures(growth,appearance,quality,norm,assessment,recs,hr_sync):
    style(); daily_ids=list(G); hourly_ids=list(A)
    fig,axs=plt.subplots(4,2,figsize=(11,10),sharex=True)
    for ax,code in zip(axs.flat,daily_ids): name,source,unit=G[code]; ax.plot(growth.date_utc,growth[name],color=COLORS[source.lower().replace(" ","_")] if source.lower().replace(" ","_") in COLORS else COLORS["heart_rate"]); ax.set(title=f"{code} {name}",ylabel=unit)
    save(fig,"F01_growth_candidate_time_series")
    fig,axs=plt.subplots(5,2,figsize=(11,11),sharex=True)
    for ax,code in zip(axs.flat,hourly_ids): name,source,unit=A[code]; ax.plot(appearance.timestamp_utc,appearance[name],color=COLORS.get(source.lower().replace(" ","_"),COLORS["heart_rate"]),lw=.8); ax.set(title=f"{code} {name}",ylabel=unit)
    axs.flat[-1].axis("off"); save(fig,"F02_appearance_candidate_time_series")
    fig,ax=plt.subplots(figsize=(10,5)); ax.bar(quality.feature_id,quality.completeness,color=[COLORS.get(s.lower().replace(" ","_"),"#777") for s in quality.source]); ax.set(ylim=(0,1.05),ylabel="Completeness",title="F03 Feature availability and coverage"); save(fig,"F03_feature_availability")
    allf=pd.concat([growth[[v[0] for v in G.values()]],appearance[[v[0] for v in A.values()]].resample("1D",on=appearance.timestamp_utc.name if False else None).mean(numeric_only=True) if False else pd.DataFrame()]) if False else None
    corr=pd.concat([growth.set_index("date_utc")[[v[0] for v in G.values()]],appearance.set_index("timestamp_utc")[[v[0] for v in A.values()]].resample("1D").mean()],axis=1).corr(method="spearman")
    fig,ax=plt.subplots(figsize=(11,9)); im=ax.imshow(corr,vmin=-1,vmax=1,cmap="coolwarm"); ax.set_xticks(range(len(corr)),[c.split("_")[0] for c in corr],rotation=90); ax.set_yticks(range(len(corr)),[c.split("_")[0] for c in corr]); fig.colorbar(im,ax=ax,label="Spearman rho"); ax.set_title("F04 Feature correlation and redundancy (daily aligned)"); save(fig,"F04_feature_correlation")
    subset=norm[norm.feature_id.isin(["G02","G07","A01","A07"])]; fig,axs=plt.subplots(2,2,figsize=(10,7));
    for ax,(fid,g) in zip(axs.flat,subset.groupby("feature_id")): ax.bar(np.arange(len(g)),g.output_std,color="#777"); ax.set_xticks(np.arange(len(g)),[m.split("_")[0] for m in g.method],rotation=30); ax.set(title=f"{fid} output spread",ylabel="Std")
    save(fig,"F05_normalisation_comparison")
    fig,axs=plt.subplots(2,3,figsize=(11,6));
    for ax,fid in zip(axs.flat,["G02","G05","G07","A01","A03","A07"]): name=({**G,**A})[fid][0]; raw=(growth if fid.startswith("G") else appearance)[name]; ax.hist(scale_values(raw,recs.set_index("feature_id").normalisation.get(fid,"N01_fixed_physical"),name).dropna(),bins=10,color="#777"); ax.set(title=fid,xlabel="Normalised state")
    save(fig,"F06_normalised_distributions")
    fig,ax=plt.subplots(figsize=(10,5)); pivot=norm.pivot(index="feature_id",columns="method",values="saturation_ratio"); pivot.plot.bar(ax=ax); ax.set(title="F07 Outlier and saturation sensitivity",ylabel="Saturation ratio"); save(fig,"F07_outlier_saturation")
    fig,ax=plt.subplots(figsize=(9,5)); stab=quality.set_index("feature_id").temporal_stability_score; ax.bar(stab.index,stab.values,color="#777"); ax.set(title="F08 Feature stability across time scales",ylabel="Stability score",ylim=(0,1)); save(fig,"F08_feature_stability")
    dims=["reliability_score_1_5","informativeness_score_1_5","responsiveness_score_1_5","interpretability_score_1_5","design_relevance_score_1_5","realtime_availability_score_1_5"]; fig,ax=plt.subplots(figsize=(10,8)); im=ax.imshow(assessment[dims],vmin=1,vmax=5,cmap="YlGn"); ax.set_xticks(range(len(dims)),[d.replace("_score_1_5","") for d in dims],rotation=30); ax.set_yticks(range(len(assessment)),assessment.feature_id); fig.colorbar(im,ax=ax); ax.set_title("F09 Feature selection evidence matrix"); save(fig,"F09_selection_evidence")
    fig,ax=plt.subplots(figsize=(11,4)); batches=hr_sync.groupby("synced_at_utc").agg(start=("timestamp_utc","min"),end=("timestamp_utc","max"),count=("timestamp_utc","size")).reset_index();
    for i,r in batches.iterrows(): ax.plot([r.start,r.end],[i,i],lw=8,color=COLORS["heart_rate"]); ax.scatter(r.synced_at_utc,i,marker="D",color="black"); ax.text(r.synced_at_utc,i,f" sync {r.synced_at_utc:%m-%d}",va="bottom",fontsize=7)
    ax.set(title="F10 Observation intervals and heart-rate availability",xlabel="Observation time; diamonds show retrieval/sync time",yticks=range(len(batches)),yticklabels=[f"batch {i+1}" for i in range(len(batches))]); save(fig,"F10_freshness_timeline")

def run():
    for p in (OUT,TAB,FIG,STATE): p.mkdir(parents=True,exist_ok=True)
    growth=build_growth(); appearance=build_appearance(growth); hr_sync,sleep_sync=sync_lookup()
    quality=[]
    for code,(name,source,unit) in G.items():
        note="retrospective daily record" if source!="Heart rate" else "delayed batch sync; observations 7–19 Nov became available 21 Nov"
        quality.append(metrics(growth,code,name,source,unit,"daily",note))
    for code,(name,source,unit) in A.items():
        note="historical weather retrieved 4 Dec; live system must use current/forecast API" if source=="Weather" else "delayed batch sync, not continuously available" if source=="Heart rate" else "available only after sleep sync; held as most recent value"
        quality.append(metrics(appearance,code,name,source,unit,"hourly",note))
    quality=pd.DataFrame(quality); quality["quality_score_candidate_formula"]="validity_indicator * coverage * freshness_factor (parameters not locked)"; assessment=assess(quality); norm=normalisation_table(growth,appearance); recs=recommended_table()
    growth[["date_utc"]+[v[0] for v in G.values()]+["heart_rate_coverage"]].to_csv(STATE/"growth_daily.csv",index=False); appearance[["timestamp_utc"]+[v[0] for v in A.values()]+["hr_30min_coverage","retrieval_timestamp_utc"]].to_csv(STATE/"appearance_hourly.csv",index=False)
    gn=pd.DataFrame({"date_utc":growth.date_utc}); an=pd.DataFrame({"timestamp_utc":appearance.timestamp_utc})
    for _,r in recs.iterrows():
        frame=growth if r.feature_id.startswith("G") else appearance; target=gn if r.feature_id.startswith("G") else an
        target[r.feature_id]=frame[r.feature] if r.normalisation=="none" else scale_values(frame[r.feature],r.normalisation,r.feature)
        target[f"{r.feature_id}_quality_candidate"]=frame[r.feature].notna().astype(float)
    gn["growth_source_quality_note"]="retrospective completeness only; apply freshness at runtime"; an["weather_quality_candidate"]=appearance.quality_flag.eq("valid").astype(float); an["sleep_quality_candidate"]=appearance.most_recent_main_sleep_hours.notna().astype(float); an["heart_rate_coverage_candidate"]=appearance.hr_30min_coverage
    gn.to_csv(STATE/"growth_normalised_candidates.csv",index=False); an.to_csv(STATE/"appearance_normalised_candidates.csv",index=False)
    quality.to_csv(TAB/"feature_quality.csv",index=False); assessment[assessment.feature_id.str.startswith("G")].to_csv(TAB/"growth_candidate_features.csv",index=False); assessment[assessment.feature_id.str.startswith("A")].to_csv(TAB/"appearance_candidate_features.csv",index=False); assessment.to_csv(TAB/"feature_assessment.csv",index=False); norm.to_csv(TAB/"normalisation_comparison.csv",index=False); recs.to_csv(TAB/"recommended_features.csv",index=False)
    figures(growth,appearance,quality,norm,assessment,recs,hr_sync)
    report=f"""# Phase 4B Feature Selection & Normalisation

## Audit

Phase 3C is complete: causal filtering, time-series characterisation and source-specific candidate methods are present. Phase 4A is complete: aligned hourly/daily/audio tables, Pearson/Spearman/lagged correlations and robustness checks are present. Phase 4B adds only causal state candidates, quality/availability metadata, normalisation comparisons and fusion alternatives.

## Recommendations

Growth: G02, G03, G05, G06 and G07. G01 and G08 remain optional; G04 is redundant with the causal three-day sunshine accumulation. Appearance: A01–A06 and A09. A07/A08 remain optional because the observed heart-rate feed was batch-synchronised rather than continuously available.

N01 fixed physical-range scaling is the default because it is stable, interpretable and can run without fitting future data. N05 is reserved for skewed precipitation. N02/N03/N04 results are retrospective comparisons only. Missing values remain missing and carry quality fields; they are never converted to zero.

## Availability facts

Weather has 360/360 historical hours, retrieved retrospectively on 4 December; production appearance must use current/forecast inputs. Sleep has 15 main sessions assigned by local wake date, with REM missing rather than zero. Heart rate has 2,776 valid observations, but 7–19 November observations were first synchronised on 21 November and the final two days on 23 November. Therefore hourly HR states describe physiology at observation time but were not available to the system at that time.

## Fusion alternatives

- Model A, direct mapping: simplest and interpretable; weak coordination and abrupt missing-source behaviour.
- Model B, fixed weighted fusion: smoother combined state; weights are subjective and quality-blind.
- Model C, quality-aware multi-timescale fusion: separates daily Growth from hourly Appearance and attenuates stale/low-coverage inputs; best missing-data behaviour but highest implementation and tuning cost. No weights are locked here.

Normalisation expresses relative data state. It does not decide whether a value is good, healthy, positive, or how the plant should look.

For quality-aware fusion, the candidate structure is `validity indicator × coverage × freshness factor`. Missing values remain missing and receive zero validity; freshness decay shape and minimum accepted quality are intentionally not fixed in this phase.
"""; (OUT/"analysis_report.md").write_text(report,encoding="utf-8")
    brief="""# Phase 4B decision brief

Recommended starting point: Model C architecture with no final weights yet. Use fixed physical scaling for interpretable state variables and bounded precipitation transforms. Keep HR quality-aware and stale until a sync makes observations available. Decisions still required: physical range policy, freshness decay shape, minimum quality threshold, whether G03 timing deviation is direction-neutral or mapped asymmetrically, and final plant design mapping.
"""; (OUT/"decision_brief.md").write_text(brief,encoding="utf-8")
    cards=[]
    for p in sorted(FIG.glob("*.png")): cards.append(f'<section><h2>{html.escape(p.stem)}</h2><img src="figures/{p.name}"></section>')
    page=f'''<!doctype html><meta charset="utf-8"><title>Phase 4B</title><style>body{{font:15px/1.5 system-ui;max-width:1200px;margin:auto;padding:25px}}img{{width:100%}}.note{{background:#fff3cd;padding:12px}}</style><h1>Phase 4B — Feature Selection & Normalisation</h1><p class="note">15-day retrospective evidence only. Correlation is not causation; normalisation is not design mapping.</p><pre>{html.escape(report)}</pre>{''.join(cards)}'''; (OUT/"index.html").write_text(page,encoding="utf-8")
    return {"growth_recommended":recs[recs.feature_id.str.startswith("G")].feature_id.tolist(),"appearance_recommended":recs[recs.feature_id.str.startswith("A")].feature_id.tolist(),"figures":10}

if __name__=="__main__": print(json.dumps(run(),indent=2))
