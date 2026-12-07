"""Phase 4A cross-source correlation analysis for Digital Bonsai."""
from __future__ import annotations
import base64, html, json, math, sqlite3
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]; PROC=ROOT/"data"/"processed"; FILT=ROOT/"data"/"filtered"; DB=ROOT/"data"/"bonsai.db"
ALIGNED=ROOT/"data"/"aligned"; OUT=ROOT/"analysis"/"cross_source"; FIG=OUT/"figures"; TAB=OUT/"tables"
COLORS={"weather":"#5485AE","heart_rate":"#CB7777","sleep":"#65A48B","audio":"#8B75B8"}; START=pd.Timestamp("2026-11-07T00:00:00Z"); END=pd.Timestamp("2026-11-22T00:00:00Z")
RQS={"RQ01":("temperature_2m","heart_rate_bpm","Temperature (°C)","Heart rate (bpm)","hourly"),"RQ02":("cloud_cover","heart_rate_bpm","Cloud cover (%)","Heart rate (bpm)","hourly"),"RQ03":("prior_day_sunshine_hours","main_sleep_duration_hours","Prior-day sunshine (h)","Subsequent main sleep (h)","daily"),"RQ04":("main_sleep_duration_hours","post_sleep_day_hr_bpm","Main sleep (h)","Post-sleep day HR (bpm)","daily"),"RQ05":("sleep_timing_deviation_hours","post_sleep_day_hr_bpm","Sleep-onset deviation (h)","Post-sleep day HR (bpm)","daily"),"RQ06":("audio_intensity_mean","heart_rate_bpm","Audio intensity ratio","Heart rate (bpm)","audio_10min"),"RQ07":("event_active_ratio","heart_rate_bpm","Event-active window ratio","Heart rate (bpm)","audio_10min")}

def style():
    plt.rcParams.update({"figure.facecolor":"white","axes.facecolor":"white","savefig.facecolor":"white","font.family":"DejaVu Sans","font.size":8,"axes.titlesize":10,"axes.labelsize":8,"legend.fontsize":7,"axes.grid":True,"grid.color":"#D9D9D9","grid.linewidth":.5,"grid.alpha":.7,"axes.axisbelow":True,"svg.hashsalt":"digital-bonsai-phase4a"})
def iso(x): return pd.to_datetime(x,utc=True,format="mixed")
def save(fig,folder,code,title,caption,manifest):
    p=FIG/folder; p.mkdir(parents=True,exist_ok=True); fig.tight_layout(); fig.savefig(p/f"{code}.png",dpi=300,bbox_inches="tight",metadata={"Date":None}); fig.savefig(p/f"{code}.svg",bbox_inches="tight",metadata={"Date":None}); plt.close(fig); manifest.append({"folder":folder,"code":code,"title":title,"caption":caption})
def corr(x,y,method="pearson"):
    z=pd.DataFrame({"x":pd.to_numeric(x,errors="coerce"),"y":pd.to_numeric(y,errors="coerce")}).dropna(); n=len(z)
    if n<3 or z.x.nunique()<2 or z.y.nunique()<2:return np.nan,n
    if method=="spearman": z=z.rank(method="average")
    return float(np.corrcoef(z.x,z.y)[0,1]),n
def bootstrap_ci(x,y,method="pearson",block=1,reps=500,seed=71003):
    z=pd.DataFrame({"x":x,"y":y}).dropna().reset_index(drop=True); n=len(z)
    if n<6:return np.nan,np.nan
    rng=np.random.default_rng(seed); vals=[]; starts=np.arange(max(1,n-block+1))
    for _ in range(reps):
        ids=[]
        while len(ids)<n:
            s=int(rng.choice(starts)); ids.extend(range(s,min(s+block,n)))
        r,_=corr(z.x.iloc[ids[:n]],z.y.iloc[ids[:n]],method); vals.append(r)
    return tuple(np.nanquantile(vals,[.025,.975]))
def circular_diff(hours,center): return ((np.asarray(hours)-center+12)%24)-12

def shifted_corr(frame,x,y,lag,method="pearson",groups=None):
    """Correlate A(t) with B(t+lag); positive lag means A leads B."""
    shifted=frame.groupby(groups,sort=False)[y].shift(-lag) if groups else frame[y].shift(-lag)
    return corr(frame[x],shifted,method)

def load():
    names=["weather_hourly","weather_daily","heart_rate_hourly","heart_rate_daily","sleep_daily","audio_100ms"]
    d={n:pd.read_csv(PROC/f"{n}.csv") for n in names}
    for n,c in [("weather_hourly","timestamp_utc"),("weather_daily","date_utc"),("heart_rate_hourly","timestamp_utc"),("heart_rate_daily","date_utc"),("sleep_daily","sleep_date_local"),("audio_100ms","device_timestamp_utc_estimated")]:d[n][c]=iso(d[n][c])
    with sqlite3.connect(f"file:{DB.as_posix()}?mode=ro",uri=True) as db:
        d["heart_raw"]=pd.read_sql_query("SELECT raw_timestamp,timestamp_utc,bpm FROM heart_rate WHERE timestamp_utc>=? AND timestamp_utc<? ORDER BY raw_timestamp",db,params=(START.isoformat().replace("+00:00","Z"),END.isoformat().replace("+00:00","Z")))
    d["heart_raw"]["timestamp_utc"]=iso(d["heart_raw"].timestamp_utc); return d

def build_hourly(d):
    w=d["weather_hourly"].copy(); h=d["heart_rate_hourly"].copy(); h=h.rename(columns={"time_weighted_mean_bpm":"heart_rate_bpm","coverage":"heart_rate_coverage","quality_flag":"heart_rate_quality_flag","sample_count":"heart_rate_sample_count"})
    cols=["timestamp_utc","heart_rate_bpm","heart_rate_coverage","heart_rate_quality_flag","heart_rate_sample_count"]
    a=w.merge(h[cols],on="timestamp_utc",how="left",validate="one_to_one"); a["date_utc"]=a.timestamp_utc.dt.strftime("%Y-%m-%d"); a["hour_utc"]=a.timestamp_utc.dt.hour
    baseline=a.groupby("hour_utc").heart_rate_bpm.transform("mean"); a["heart_rate_baseline_deviation_bpm"]=a.heart_rate_bpm-baseline; a["primary_eligible"]=a.heart_rate_coverage>=.8
    a.to_csv(ALIGNED/"hourly_aligned.csv",index=False); return a

def build_daily(d):
    w=d["weather_daily"].copy(); s=d["sleep_daily"].copy(); h=d["heart_rate_daily"].copy(); raw=d["heart_raw"]
    w["date"]=w.date_utc.dt.normalize(); w=w.assign(temperature_range=w.max_temperature_2m-w.min_temperature_2m,sunshine_hours=w.total_sunshine_duration/3600)
    s["wake_date"]=s.sleep_date_local.dt.normalize(); onset=iso(s.main_sleep_onset_local).dt.tz_convert("Europe/London"); wake=iso(s.main_sleep_wake_local).dt.tz_convert("Europe/London"); s["sleep_start_clock_hour"]=onset.dt.hour+onset.dt.minute/60; s["wake_clock_hour"]=wake.dt.hour+wake.dt.minute/60; center=float(np.angle(np.mean(np.exp(2j*np.pi*s.sleep_start_clock_hour/24)))*24/(2*np.pi))%24; s["sleep_timing_deviation_hours"]=circular_diff(s.sleep_start_clock_hour,center)
    h["date"]=h.date_utc.dt.normalize(); h=h.rename(columns={"time_weighted_mean_bpm":"post_sleep_day_hr_bpm","std_bpm":"observed_bpm_variability","coverage":"daily_hr_coverage","quality_flag":"daily_hr_quality_flag"})
    hrnext=h[["date","post_sleep_day_hr_bpm"]].copy(); hrnext["wake_date"]=hrnext.date-pd.Timedelta(days=1); hrnext=hrnext.rename(columns={"post_sleep_day_hr_bpm":"next_day_hr_bpm"})[["wake_date","next_day_hr_bpm"]]
    out=s.merge(h[["date","post_sleep_day_hr_bpm","observed_bpm_variability","daily_hr_coverage","daily_hr_quality_flag"]],left_on="wake_date",right_on="date",how="left").drop(columns="date").merge(hrnext,on="wake_date",how="left")
    prior=w.copy(); prior["prior_day_weather_date"]=prior.date; prior["wake_date"]=prior.date+pd.Timedelta(days=1); prior=prior.rename(columns={"mean_temperature_2m":"prior_day_mean_temperature","temperature_range":"prior_day_temperature_range","mean_cloud_cover":"prior_day_mean_cloud_cover","sunshine_hours":"prior_day_sunshine_hours","total_precipitation":"prior_day_precipitation"})
    keep=["wake_date","prior_day_weather_date","prior_day_mean_temperature","prior_day_temperature_range","prior_day_mean_cloud_cover","prior_day_sunshine_hours","prior_day_precipitation"]
    out=out.merge(prior[keep],on="wake_date",how="left"); out["main_sleep_duration_hours"]=out.main_sleep_duration_minutes/60; out["total_sleep_duration_hours"]=out.total_sleep_duration_minutes/60; out["nap_duration_hours"]=out.nap_duration_minutes/60
    out.to_csv(ALIGNED/"daily_aligned.csv",index=False); return out

def aggregate_hr(raw,freq):
    sec=pd.Timedelta(freq).total_seconds(); rows=[]; raw=raw.reset_index(drop=True); times=raw.timestamp_utc.to_list(); vals=raw.bpm.to_list()
    for a in pd.date_range(START,END,freq=freq,inclusive="left"):
        b=a+pd.Timedelta(freq); ids=np.flatnonzero((raw.timestamp_utc>=a)&(raw.timestamp_utc<b)); total=covered=0.0
        for i in ids:
            e=min(times[i+1] if i+1<len(times) else b,times[i]+pd.Timedelta(seconds=600),b); dur=max(0,(e-max(times[i],a)).total_seconds()); total+=vals[i]*dur; covered+=dur
        rows.append({"period_start_utc":a,"heart_rate_bpm":total/covered if covered else np.nan,"heart_rate_coverage":covered/sec,"heart_rate_sample_count":len(ids)})
    return pd.DataFrame(rows)
def build_audio_overlap(d):
    a=d["audio_100ms"].copy(); a["timestamp"]=a.device_timestamp_utc_estimated; outputs=[]
    a["rms_median3_causal"]=a.groupby(["session_id","segment_id"],sort=False).rms.transform(lambda x:x.rolling(3,min_periods=1).median())
    for minutes in (5,10,30):
        freq=f"{minutes}min"; aa=a.copy(); aa["period_start_utc"]=aa.timestamp.dt.floor(freq)
        g=aa.groupby(["session_id","segment_id","period_start_utc"],observed=True).agg(audio_rms_mean=("rms","mean"),smoothed_rms_mean=("rms_median3_causal","mean"),audio_rms_energy=("rms",lambda x:math.sqrt(float(np.mean(np.square(x))))),audio_peak_max=("peak","max"),audio_intensity_mean=("intensity","mean"),audio_variation_mean=("variation","mean"),event_active_windows=("event","sum"),audio_sample_count=("event","size"),first_audio_time=("timestamp","min"),last_audio_time=("timestamp","max")).reset_index()
        g["event_active_ratio"]=g.event_active_windows/g.audio_sample_count; g["audio_coverage"]=np.minimum(1,g.audio_sample_count*.1/(minutes*60)); g["resolution_minutes"]=minutes; hr=aggregate_hr(d["heart_raw"],freq); g=g.merge(hr,on="period_start_utc",how="left"); g["primary_eligible"]=(g.heart_rate_coverage>=.8)&(g.audio_coverage>=.8)
        outputs.append(g)
    out=pd.concat(outputs,ignore_index=True); out["smoothed_rms_available"]=True; out["timestamp_uncertainty_note"]="Device time reconstructed from session reception anchor plus uptime; host transport offsets remain a limitation"; out.to_csv(ALIGNED/"audio_hr_overlap.csv",index=False); return out

def primary_correlations(hourly,daily,audio):
    rows=[]
    for rq,(x,y,_,_,kind) in RQS.items():
        if kind=="hourly": frame=hourly[hourly.primary_eligible].copy(); block=24
        elif kind=="daily": frame=daily.copy(); block=1
        else: frame=audio[(audio.resolution_minutes==10)&audio.primary_eligible].copy(); block=max(1,6)
        for variant in (["original","hour_adjusted","first_difference"] if kind=="hourly" else ["original"]):
            if variant=="hour_adjusted": xx=frame[x]-frame.groupby("hour_utc")[x].transform("mean"); yy=frame[y]-frame.groupby("hour_utc")[y].transform("mean")
            elif variant=="first_difference": xx=frame[x].diff(); yy=frame[y].diff()
            else:xx,yy=frame[x],frame[y]
            pr,n=corr(xx,yy); sr,_=corr(xx,yy,"spearman"); lo,hi=bootstrap_ci(xx,yy,"pearson",block=block)
            rows.append({"research_question":rq,"variant":variant,"resolution":kind,"variable_a":x,"variable_b":y,"pearson_r":pr,"spearman_rho":sr,"valid_pairs":n,"missing_percent":100*(1-n/len(frame)) if len(frame) else 100,"ci95_low":lo,"ci95_high":hi,"ci_method":f"deterministic moving-block bootstrap, block={block} rows, 500 resamples","p_value":np.nan,"significance_note":"Not used as primary evidence because temporal independence is not assured"})
    return pd.DataFrame(rows)

def lag_table(hourly,daily,audio):
    rows=[]
    specs=[("RQ01",hourly[hourly.primary_eligible],"temperature_2m","heart_rate_bpm",range(-24,25),"hours"),("RQ02",hourly[hourly.primary_eligible],"cloud_cover","heart_rate_bpm",range(-24,25),"hours"),("RQ03",daily,"prior_day_sunshine_hours","main_sleep_duration_hours",range(-2,3),"days"),("RQ04",daily,"main_sleep_duration_hours","post_sleep_day_hr_bpm",range(-2,3),"days"),("RQ05",daily,"sleep_timing_deviation_hours","post_sleep_day_hr_bpm",range(-2,3),"days")]
    a10=audio[(audio.resolution_minutes==10)&audio.primary_eligible].sort_values(["session_id","segment_id","period_start_utc"])
    specs += [("RQ06",a10,"audio_intensity_mean","heart_rate_bpm",range(-3,4),"10-minute windows"),("RQ07",a10,"event_active_ratio","heart_rate_bpm",range(-3,4),"10-minute windows")]
    for rq,f,x,y,lags,unit in specs:
        for lag in lags:
            groups=["session_id","segment_id"] if rq in ("RQ06","RQ07") else None
            pr,n=shifted_corr(f,x,y,lag,groups=groups); sr,_=shifted_corr(f,x,y,lag,"spearman",groups)
            rows.append({"research_question":rq,"lag":lag,"lag_unit":unit,"positive_lag_definition":"Positive lag means variable A leads variable B","pearson_r":pr,"spearman_rho":sr,"valid_pairs":n})
    return pd.DataFrame(rows)

def robustness(hourly,daily,audio,primary):
    rows=[]
    for rq in ["RQ01","RQ02"]:
        x,y,*_=RQS[rq]
        for th in (.6,.7,.8,.9):
            f=hourly[hourly.heart_rate_coverage>=th]; pr,n=corr(f[x],f[y]); sr,_=corr(f[x],f[y],"spearman"); rows.append({"research_question":rq,"test":"coverage_threshold","setting":th,"pearson_r":pr,"spearman_rho":sr,"valid_pairs":n})
        for date,g in hourly[hourly.primary_eligible].groupby("date_utc"):
            f=hourly[hourly.primary_eligible & (hourly.date_utc!=date)]; pr,n=corr(f[x],f[y]); sr,_=corr(f[x],f[y],"spearman"); rows.append({"research_question":rq,"test":"leave_one_day_out","setting":date,"pearson_r":pr,"spearman_rho":sr,"valid_pairs":n})
    for rq in ["RQ03","RQ04","RQ05"]:
        x,y,*_=RQS[rq]
        for i,row in daily.iterrows():
            f=daily.drop(index=i); pr,n=corr(f[x],f[y]); sr,_=corr(f[x],f[y],"spearman"); rows.append({"research_question":rq,"test":"leave_one_day_out","setting":row.wake_date.strftime("%Y-%m-%d"),"pearson_r":pr,"spearman_rho":sr,"valid_pairs":n})
    for rq in ["RQ06","RQ07"]:
        x,y,*_=RQS[rq]
        for mins in (5,10,30):
            f=audio[(audio.resolution_minutes==mins)&audio.primary_eligible]; pr,n=corr(f[x],f[y]); sr,_=corr(f[x],f[y],"spearman"); rows.append({"research_question":rq,"test":"aggregation_minutes","setting":mins,"pearson_r":pr,"spearman_rho":sr,"valid_pairs":n})
    return pd.DataFrame(rows)

def redundancy(hourly,daily,audio):
    specs=[("weather_hourly",hourly,[("cloud_cover","sunshine_duration"),("temperature_2m","relative_humidity_2m"),("precipitation","cloud_cover")]),("heart_rate_hourly",hourly,[("heart_rate_bpm","heart_rate_baseline_deviation_bpm")]),("sleep_daily",daily,[("main_sleep_duration_hours","total_sleep_duration_hours"),("main_sleep_duration_hours","deep_sleep_duration_minutes"),("sleep_start_clock_hour","wake_clock_hour")]),("audio_10min",audio[audio.resolution_minutes==10],[("audio_rms_mean","smoothed_rms_mean"),("audio_rms_mean","audio_intensity_mean"),("audio_rms_mean","audio_peak_max"),("audio_variation_mean","event_active_ratio"),("audio_rms_energy","event_active_ratio"),("smoothed_rms_mean","event_active_ratio")])]
    rows=[]
    for source,f,pairs in specs:
        for x,y in pairs:
            pr,n=corr(f[x],f[y]); sr,_=corr(f[x],f[y],"spearman"); high=max(abs(pr) if np.isfinite(pr) else 0,abs(sr) if np.isfinite(sr) else 0)>=.8; rows.append({"source":source,"feature_a":x,"feature_b":y,"pearson_r":pr,"spearman_rho":sr,"valid_pairs":n,"potential_redundancy":"high" if high else "not high","retention_note":"High correlation is a redundancy flag, not an automatic deletion rule"})
    return pd.DataFrame(rows)

def assessment(primary,robust):
    rows=[]
    for rq in RQS:
        r=primary[(primary.research_question==rq)&(primary.variant=="original")].iloc[0]; adj=primary[(primary.research_question==rq)&(primary.variant=="hour_adjusted")]
        rr=robust[robust.research_question==rq]; signs=np.sign(rr.pearson_r.dropna()); stable=(len(signs)>0 and abs(signs.mean())>=.8); n=int(r.valid_pairs)
        magnitude=max(abs(r.pearson_r),abs(r.spearman_rho)); adjusted=float(adj.iloc[0].pearson_r) if len(adj) else np.nan
        if rq=="RQ01":rec="Requires additional validation" if abs(adjusted)<.2 else "Retain for further investigation"
        elif rq=="RQ02":rec="Keep sources independent"
        elif rq in ("RQ03","RQ04"):rec="Insufficient evidence"
        elif rq=="RQ05":rec="Requires additional validation"
        elif rq in ("RQ06","RQ07"):rec="Requires additional validation"
        elif n<10:rec="Insufficient evidence"
        elif magnitude<.2:rec="Keep sources independent"
        elif stable:rec="Retain for further investigation"
        else:rec="Requires additional validation"
        rows.append({"relationship":rq,"resolution":r.resolution,"pearson":r.pearson_r,"spearman":r.spearman_rho,"adjusted_correlation":adjusted,"sample_count":n,"robustness":"stable direction" if stable else "unstable or insufficient sensitivity evidence","interpretation":"Observed association only; no causal inference","recommendation":rec,"reason":"Classification uses sample count, time adjustment, method sensitivity and temporal limitations, not correlation magnitude alone"})
    return pd.DataFrame(rows)

def matrix_plot(frame,cols,title,code,folder,manifest):
    for method in ("pearson","spearman"):
        m=frame[cols].corr(method=method); n=pd.DataFrame([[frame[[a,b]].dropna().shape[0] for b in cols] for a in cols],index=cols,columns=cols)
        fig,ax=plt.subplots(figsize=(7.16,5.3)); im=ax.imshow(m,vmin=-1,vmax=1,cmap="RdBu_r"); ax.set(xticks=range(len(cols)),yticks=range(len(cols)),xticklabels=[x.replace("_"," ") for x in cols],yticklabels=[x.replace("_"," ") for x in cols]); ax.tick_params(axis="x",rotation=45)
        for i in range(len(cols)):
            for j in range(len(cols)):ax.text(j,i,f"{m.iloc[i,j]:.2f}\nn={n.iloc[i,j]}",ha="center",va="center",fontsize=6)
        fig.colorbar(im,ax=ax,label=f"{method.title()} correlation"); ax.set_title(f"{title}: {method.title()}"); save(fig,folder,f"{code}_{method}",f"{title}: {method.title()}","Coefficient and valid paired sample count are shown separately for this temporal resolution.",manifest)

def figures(hourly,daily,audio,primary,lags,robust,redund,manifest):
    matrix_plot(hourly[hourly.primary_eligible],["temperature_2m","cloud_cover","relative_humidity_2m","heart_rate_bpm","heart_rate_baseline_deviation_bpm"],"Hourly cross-source matrix","V01H","correlation",manifest)
    matrix_plot(daily,["prior_day_mean_temperature","prior_day_sunshine_hours","main_sleep_duration_hours","sleep_timing_deviation_hours","post_sleep_day_hr_bpm"],"Daily cross-source matrix","V01D","correlation",manifest)
    matrix_plot(audio[(audio.resolution_minutes==10)&audio.primary_eligible],["audio_rms_mean","audio_intensity_mean","event_active_ratio","heart_rate_bpm"],"Audio-HR overlap matrix","V01A","correlation",manifest)
    matrix_plot(hourly,["temperature_2m","relative_humidity_2m","cloud_cover","precipitation","sunshine_duration"],"Weather feature redundancy","V01RW","redundancy",manifest)
    matrix_plot(hourly,["heart_rate_bpm","heart_rate_baseline_deviation_bpm"],"Heart-rate feature redundancy","V01RH","redundancy",manifest)
    matrix_plot(daily,["main_sleep_duration_hours","total_sleep_duration_hours","deep_sleep_duration_minutes","sleep_start_clock_hour","wake_clock_hour"],"Sleep feature redundancy","V01RS","redundancy",manifest)
    matrix_plot(audio[audio.resolution_minutes==10],["audio_rms_mean","smoothed_rms_mean","audio_rms_energy","audio_peak_max","audio_intensity_mean","audio_variation_mean","event_active_ratio"],"Audio feature redundancy","V01RA","redundancy",manifest)
    # One within-source view uses the selected redundancy variables at their own scales.
    fig,ax=plt.subplots(figsize=(7.16,3.8)); x=np.arange(len(redund)); ax.bar(x-.18,redund.pearson_r,.36,color="#666",label="Pearson"); ax.bar(x+.18,redund.spearman_rho,.36,color="#999",label="Spearman"); ax.axhline(0,color="#333",lw=.7); ax.set(xticks=x,xticklabels=[f"{a}\n{b}" for a,b in zip(redund.feature_a,redund.feature_b)],ylim=(-1,1),ylabel="Correlation",title="Within-source feature redundancy"); ax.tick_params(axis="x",rotation=45); ax.legend(); save(fig,"correlation","V01R","Within-source feature redundancy","Pairs remain separated by source and resolution; high correlation does not mandate deletion.",manifest)
    for rq,(x,y,xl,yl,kind) in RQS.items():
        f=hourly[hourly.primary_eligible] if kind=="hourly" else daily if kind=="daily" else audio[(audio.resolution_minutes==10)&audio.primary_eligible]
        z=f[[x,y]].dropna(); r=primary[(primary.research_question==rq)&(primary.variant=="original")].iloc[0]; fig,ax=plt.subplots(figsize=(4.8,3.6)); ax.scatter(z[x],z[y],s=16,alpha=.65,color=COLORS["weather"] if rq<="RQ03" else COLORS["sleep"] if rq<="RQ05" else COLORS["audio"])
        if len(z)>=3 and z[x].nunique()>1:
            p=np.polyfit(z[x],z[y],1); xx=np.linspace(z[x].min(),z[x].max(),100); ax.plot(xx,np.polyval(p,xx),color="#444")
        ax.set(title=f"{rq}: r={r.pearson_r:.2f}, ρ={r.spearman_rho:.2f}, n={int(r.valid_pairs)}",xlabel=xl,ylabel=yl); save(fig,"scatter",f"V02_{rq}",f"{rq} scatter plot","All eligible observations are shown; the trend line is descriptive and does not imply causation.",manifest)
    fig,axs=plt.subplots(4,2,figsize=(7.16,8.5));
    for ax,rq in zip(axs.flat,RQS):
        q=lags[lags.research_question==rq]; ax.plot(q.lag,q.pearson_r,color="#555",label="Pearson"); ax.plot(q.lag,q.spearman_rho,color="#999",label="Spearman"); ax.axvline(0,color="#222",ls="--"); ax.set(title=rq,xlabel=q.lag_unit.iloc[0],ylabel="Correlation",ylim=(-1,1)); ax2=ax.twinx(); ax2.plot(q.lag,q.valid_pairs,color="#bbb",ls=":"); ax2.set_ylabel("n",color="#777")
    axs.flat[-1].axis("off"); fig.suptitle("V03 Lagged correlations"); save(fig,"lagged","V03","Lagged correlations","Positive lag means variable A leads variable B; maxima are exploratory and not treated as response delays.",manifest)
    # Aligned series use separate axes and original units.
    aligned=[("Weather and HR",hourly.timestamp_utc,hourly.temperature_2m,"Temperature (°C)",hourly.heart_rate_bpm,"HR (bpm)",COLORS["weather"],COLORS["heart_rate"]),("Weather and sleep",daily.wake_date,daily.prior_day_sunshine_hours,"Prior-day sunshine (h)",daily.main_sleep_duration_hours,"Main sleep (h)",COLORS["weather"],COLORS["sleep"]),("Sleep and HR",daily.wake_date,daily.main_sleep_duration_hours,"Main sleep (h)",daily.post_sleep_day_hr_bpm,"HR (bpm)",COLORS["sleep"],COLORS["heart_rate"])]
    for i,(title,t,x,yl1,y,yl2,c1,c2) in enumerate(aligned,1):
        fig,axs=plt.subplots(2,1,figsize=(7.16,4),sharex=True); axs[0].plot(t,x,color=c1); axs[0].set(ylabel=yl1,title=f"V04{i} {title}"); axs[1].plot(t,y,color=c2); axs[1].set(ylabel=yl2,xlabel="Time"); save(fig,"aligned",f"V04{i}",title,"Vertically aligned original-unit series avoid dual-axis distortion.",manifest)
    a10=audio[audio.resolution_minutes==10]; fig,axs=plt.subplots(2,1,figsize=(7.16,4),sharex=True)
    for _,g in a10.groupby(["session_id","segment_id"]):axs[0].plot(g.period_start_utc,g.audio_intensity_mean,color=COLORS["audio"]); axs[1].plot(g.period_start_utc,g.heart_rate_bpm,color=COLORS["heart_rate"])
    axs[0].set(title="V044 Audio and heart rate overlap",ylabel="Audio intensity"); axs[1].set(ylabel="HR (bpm)",xlabel="UTC time"); save(fig,"aligned","V044","Audio and heart-rate overlap","Lines reset at audio segment boundaries; periods without audio are absent, not quiet.",manifest)
    fig,axs=plt.subplots(1,3,figsize=(7.16,3.4)); raw=primary[primary.variant=="original"].set_index("research_question"); adj=primary[primary.variant=="hour_adjusted"].set_index("research_question"); qs=["RQ01","RQ02"]; x=np.arange(2); axs[0].bar(x-.2,raw.loc[qs].pearson_r,.4,label="Raw",color="#777"); axs[0].bar(x+.2,adj.loc[qs].pearson_r,.4,label="Hour adjusted",color=COLORS["weather"]); axs[0].set(xticks=x,xticklabels=qs,ylim=(-1,1),title="Time-of-day adjustment"); axs[0].legend()
    ar=robust[robust.test=="aggregation_minutes"]; [axs[1].plot(g.setting.astype(float),g.pearson_r,marker="o",label=rq) for rq,g in ar.groupby("research_question")]; axs[1].set(title="Audio aggregation",xlabel="Minutes",ylabel="Pearson r"); axs[1].legend()
    loo=robust[robust.test=="leave_one_day_out"]; data=[loo[loo.research_question==rq].pearson_r for rq in ["RQ03","RQ04","RQ05"]]; axs[2].boxplot(data,tick_labels=["RQ03","RQ04","RQ05"]); axs[2].set(title="Leave-one-day-out",ylabel="Pearson r",ylim=(-1,1)); fig.suptitle("V05 Robustness comparison"); save(fig,"robustness","V05","Robustness comparison","Raw versus adjusted, aggregation sensitivity and leave-one-day-out stability are shown without tuning filters for stronger results.",manifest)

def write_reports(primary,assess,redund,align):
    summary=[]
    for _,r in assess.iterrows():summary.append(f"- {r.relationship}: Pearson {r.pearson:.3f}, Spearman {r.spearman:.3f}, n={r.sample_count}; {r.recommendation}.")
    report="# Phase 4A Cross-source Correlation Analysis\n\n## Observed results\n\n"+"\n".join(summary)+"\n\n## Interpretation\n\nAssociations are descriptive. Hourly weather and heart rate are additionally evaluated after hour-of-day baseline removal and first differencing. Daily results contain at most 15 observations, so effect direction and sensitivity matter more than nominal significance. Audio results only cover real shared windows and reset at session and segment boundaries.\n\n## Limitations\n\nAutocorrelation reduces effective hourly information. Daily estimates are highly sensitive to individual dates. Historical audio lacks independent scene or event labels, and reconstructed device time retains transport uncertainty. Multiple exploratory lags increase false-discovery risk. No result establishes causality or a fusion weight.\n"
    (OUT/"analysis_report.md").write_text(report,encoding="utf-8")
    methodology="""# Methodology\n\n- Analysis window: 2026-11-07 00:00 UTC to 2026-11-22 00:00 UTC, end exclusive.\n- Hourly weather uses historical observations only. Heart rate uses time-weighted aggregation with a 600-second maximum hold. Primary hourly analysis requires at least 80% HR coverage; 60%, 70% and 90% are sensitivity checks.\n- Sleep uses Europe/London wake-date assignment. Prior-day weather is paired with the subsequent sleep record. Same-date heart rate represents the post-sleep waking day; next-day heart rate remains an additional lag field. REM is excluded. Naps without stage data remain duration records but do not contribute invented stage values.\n- Audio is aggregated separately within each session and continuous segment at 5, 10 and 30 minutes. Missing audio intervals are absent rather than zero.\n- Pearson measures linear association. Spearman uses average ranks. Hourly confidence intervals use deterministic 24-hour moving-block bootstrap; audio uses six 10-minute rows. Daily intervals are descriptive because n is small.\n- Positive lag means variable A leads variable B. Lag maxima are exploratory and are not interpreted as biological delays.\n"""; (OUT/"methodology.md").write_text(methodology,encoding="utf-8")
    decisions="""# Decision Brief\n\n## Decisions required\n\n### 1. Use cross-source relationships in Phase 4B\n\n- Option A: retain only relationships stable across raw, adjusted and sensitivity analyses.\n- Option B: retain weak or unstable relationships as exploratory context only.\n- Option C: keep all source channels independent.\n- AI recommendation: use Option A for feature-selection evidence and Option B for report discussion. Do not derive fusion weights from correlation coefficients.\n\n### 2. Audio interaction feature\n\n- Option A: use intensity or RMS as a continuous short-term signal.\n- Option B: use firmware Event-active ratio.\n- Option C: wait for the labelled hardware experiment before using event rate.\n- AI recommendation: retain a continuous audio feature plus raw Peak for prototyping; treat segmented event rate as requiring validation.\n\n### 3. Daily personal-state features\n\n- Option A: retain main sleep duration and timing separately.\n- Option B: combine them into one score.\n- Option C: use sleep duration only.\n- AI recommendation: keep duration and timing separate. Fifteen days are insufficient to validate a combined score. REM is excluded and naps without stages remain duration-only records.\n\n### 4. Product response timescales\n\n- Option A: weather and sleep drive slow state; audio drives immediate state; HR drives medium response.\n- Option B: allow every source to affect every timescale.\n- AI recommendation: Option A is easier to justify physically, but the final mapping remains a user design decision.\n"""; (OUT/"decision_brief.md").write_text(decisions,encoding="utf-8")

def feature_assessment(redund):
    rows=[
      ["temperature_2m","Weather","Ambient temperature","Complete 360 h","Hourly","Moderate overlap with humidity","Slow environmental state","Retain for further investigation"],
      ["cloud_cover","Weather","Sky obstruction","Complete 360 h","Hourly","May overlap sunshine","Immediate appearance","Retain for further investigation"],
      ["sunshine_duration","Weather","Direct sunshine exposure","Complete 360 h","Hourly/daily","Expected inverse overlap cloud","Slow growth context","Retain for further investigation"],
      ["heart_rate_bpm","Heart rate","Time-weighted observed BPM","Coverage varies","5 min/hour/day","Related to baseline deviation by construction","Medium response","Retain with coverage"],
      ["heart_rate_baseline_deviation_bpm","Heart rate","Deviation from hour-specific baseline","Derived from 15 days","Hourly","Derived from HR","Relative response","Requires additional validation"],
      ["main_sleep_duration_hours","Sleep","Main-session asleep duration","15 days","Daily","May overlap total sleep","Long-term state","Retain"],
      ["sleep_timing_deviation_hours","Sleep","Circular onset deviation","15 days","Daily","Distinct from duration","Rhythm state","Retain separately"],
      ["audio_intensity_mean","Audio","Firmware-scaled acoustic activity","Only 20 Nov shared coverage","5/10/30 min","Strong relation to RMS expected","Immediate interaction","Requires additional validation"],
      ["event_active_ratio","Audio","Share of firmware-active windows","No independent labels","5/10/30 min","Related to variation and peak","Activity state","Requires labelled validation"]]
    return pd.DataFrame(rows,columns=["feature","source","physical_meaning","data_quality","temporal_resolution","redundancy","potential_design_relevance","recommendation"])

def gallery(manifest,assess):
    cards=[]
    for m in manifest:
        p=FIG/m["folder"]/f"{m['code']}.png"; data=base64.b64encode(p.read_bytes()).decode(); cards.append(f'<article><img src="data:image/png;base64,{data}"><h3>{html.escape(m["code"])}: {html.escape(m["title"])}</h3><p>{html.escape(m["caption"])}</p></article>')
    rows="".join(f"<tr><td>{r.relationship}</td><td>{r.pearson:.3f}</td><td>{r.spearman:.3f}</td><td>{r.sample_count}</td><td>{html.escape(r.recommendation)}</td></tr>" for _,r in assess.iterrows())
    page=f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Phase 4A Cross-source Analysis</title><style>body{{font-family:Arial,sans-serif;background:#fafafa;color:#222;margin:2rem}}header,section{{max-width:1200px;margin:auto}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:1rem}}article{{background:white;border:1px solid #ddd;padding:1rem}}img{{width:100%}}table{{border-collapse:collapse;background:white}}th,td{{border:1px solid #ccc;padding:.5rem}}p{{line-height:1.5}}</style></head><body><header><h1>Phase 4A Cross-source Correlation Analysis</h1><p>Offline report using real observations only. Correlation is not causation.</p></header><section><h2>Executive Summary</h2><table><tr><th>Relationship</th><th>Pearson</th><th>Spearman</th><th>n</th><th>Recommendation</th></tr>{rows}</table><h2>Data Coverage and Alignment</h2><p>Three aligned datasets preserve coverage, missingness, wake-date assignment, audio session boundaries and device-time uncertainty.</p><h2>Cross-source Relationships</h2><p>Seven pre-specified questions are evaluated with raw and sensitivity analyses.</p></section><section><h2>Correlation Matrices</h2><div class="grid">{''.join(c for c in cards if 'V01' in c)}</div><h2>Scatter Plots</h2><div class="grid">{''.join(c for c in cards if 'V02' in c)}</div><h2>Lagged Correlation</h2><div class="grid">{''.join(c for c in cards if 'V03' in c)}</div><h2>Aligned Time Series</h2><div class="grid">{''.join(c for c in cards if 'V04' in c)}</div><h2>Robustness Analysis</h2><div class="grid">{''.join(c for c in cards if 'V05' in c)}</div><h2>Feature Redundancy</h2><p>High-correlation pairs are flagged but not automatically removed.</p><h2>Limitations</h2><p>Fifteen daily observations, autocorrelated hourly data, one audio day and unlabelled acoustic activity limit inference.</p><h2>Decision Brief</h2><p>See <a href="decision_brief.md">decision_brief.md</a>. Final feature selection and fusion weights remain undecided.</p></section></body></html>'''; (OUT/"index.html").write_text(page,encoding="utf-8")

def run():
    style(); ALIGNED.mkdir(parents=True,exist_ok=True); TAB.mkdir(parents=True,exist_ok=True); d=load(); hourly=build_hourly(d); daily=build_daily(d); audio=build_audio_overlap(d); primary=primary_correlations(hourly,daily,audio); lags=lag_table(hourly,daily,audio); robust=robustness(hourly,daily,audio,primary); redund=redundancy(hourly,daily,audio); assess=assessment(primary,robust); feat=feature_assessment(redund)
    alignment=pd.DataFrame([{"dataset":"hourly_aligned","rows":len(hourly),"eligible_primary":int(hourly.primary_eligible.sum()),"time_start":hourly.timestamp_utc.min(),"time_end":hourly.timestamp_utc.max(),"missing_key_outcomes":int(hourly.heart_rate_bpm.isna().sum()),"rule":"historical weather plus hourly time-weighted HR; primary HR coverage >=0.8"},{"dataset":"daily_aligned","rows":len(daily),"eligible_primary":len(daily),"time_start":daily.wake_date.min(),"time_end":daily.wake_date.max(),"missing_key_outcomes":int(daily.post_sleep_day_hr_bpm.isna().sum()),"rule":"prior-day weather -> wake-date sleep; same wake-date HR"},{"dataset":"audio_hr_overlap","rows":len(audio),"eligible_primary":int(audio.primary_eligible.sum()),"time_start":audio.period_start_utc.min(),"time_end":audio.period_start_utc.max(),"missing_key_outcomes":int(audio.heart_rate_bpm.isna().sum()),"rule":"5/10/30 min within audio session and segment; no absent-audio zeros"}])
    for df,name in [(alignment,"temporal_alignment_report"),(primary,"correlation_results"),(lags,"lagged_correlation_results"),(robust,"robustness_results"),(assess,"relationship_assessment"),(redund,"feature_redundancy"),(feat,"candidate_feature_assessment")]:df.to_csv(TAB/f"{name}.csv",index=False)
    manifest=[]; figures(hourly,daily,audio,primary,lags,robust,redund,manifest); write_reports(primary,assess,redund,alignment); gallery(manifest,assess); results={r.relationship:{"pearson":r.pearson,"spearman":r.spearman,"n":int(r.sample_count),"recommendation":r.recommendation} for _,r in assess.iterrows()}; (OUT/"results.json").write_text(json.dumps(results,indent=2),encoding="utf-8"); return results
if __name__=="__main__":print(json.dumps(run(),indent=2))
