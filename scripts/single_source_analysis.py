"""Reproducible single-source DSP and time-series analysis for Digital Bonsai."""
from __future__ import annotations

import base64, hashlib, html, io, json, math, sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]; PROC=ROOT/"data"/"processed"; DB=ROOT/"data"/"bonsai.db"
OUT=ROOT/"analysis"/"single_source"; FIG=OUT/"figures"; TAB=OUT/"tables"; FILT=ROOT/"data"/"filtered"
START=pd.Timestamp("2026-11-07T00:00:00Z"); END=pd.Timestamp("2026-11-22T00:00:00Z")
COLORS={"weather":"#5485AE","heart_rate":"#CB7777","sleep":"#65A48B","audio":"#8B75B8"}

def style():
    plt.rcParams.update({"figure.facecolor":"white","axes.facecolor":"white","savefig.facecolor":"white","font.family":"DejaVu Sans","font.size":8,"axes.titlesize":10,"axes.labelsize":8,"legend.fontsize":7,"axes.grid":True,"grid.color":"#D9D9D9","grid.linewidth":.5,"grid.alpha":.7,"axes.axisbelow":True,"svg.hashsalt":"single-source-step1"})

def save(fig,group,code,title,caption,manifest):
    p=FIG/group; p.mkdir(parents=True,exist_ok=True); fig.tight_layout()
    fig.savefig(p/f"{code}.png",dpi=300,bbox_inches="tight",metadata={"Date":None}); fig.savefig(p/f"{code}.svg",bbox_inches="tight",metadata={"Date":None}); plt.close(fig)
    manifest.append({"group":group,"code":code,"title":title,"caption":caption})

def iso(s): return pd.to_datetime(s,utc=True,format="mixed")
def quality(c): return np.where(c>=.8,"good",np.where(c>0,"partial","missing"))

def load():
    d={n:pd.read_csv(PROC/f"{n}.csv") for n in ["weather_hourly","weather_daily","heart_rate_hourly","heart_rate_daily","sleep_daily","sleep_sessions_cleaned","audio_100ms","audio_1s"]}
    for n,c in [("weather_hourly","timestamp_utc"),("weather_daily","date_utc"),("heart_rate_hourly","timestamp_utc"),("heart_rate_daily","date_utc"),("sleep_daily","sleep_date_local"),("audio_100ms","device_timestamp_utc_estimated"),("audio_100ms","received_at_utc"),("audio_1s","period_start_utc")]: d[n][c]=iso(d[n][c])
    with sqlite3.connect(f"file:{DB.as_posix()}?mode=ro",uri=True) as db:
        d["heart_raw"]=pd.read_sql_query("SELECT raw_timestamp,timestamp_utc,bpm,raw_type FROM heart_rate WHERE timestamp_utc>=? AND timestamp_utc<? ORDER BY raw_timestamp",db,params=("2026-11-07T00:00:00Z","2026-11-22T00:00:00Z"))
    d["heart_raw"]["timestamp"]=iso(d["heart_raw"].timestamp_utc)
    return d

def acf(x,maxlag):
    a=np.asarray(x,float); a=a[np.isfinite(a)]; a=a-a.mean(); den=np.dot(a,a)
    return np.array([1.0 if k==0 else np.dot(a[:-k],a[k:])/den for k in range(maxlag+1)]) if den else np.full(maxlag+1,np.nan)

def spectrum(x,dt):
    a=np.asarray(x,float); ok=np.isfinite(a); a=a[ok]; a=a-np.mean(a); n=len(a); win=np.hanning(n); f=np.fft.rfftfreq(n,dt); p=(np.abs(np.fft.rfft(a*win))**2)/(np.sum(win**2)/dt)
    return f[1:],p[1:]

def causal_ema(values,times,tau):
    v=np.asarray(values,float); t=pd.to_datetime(times,utc=True); out=np.full(len(v),np.nan); state=np.nan; last=None
    for i,x in enumerate(v):
        if not np.isfinite(x): state=np.nan; last=None; continue
        if not np.isfinite(state): state=x
        else: state=state+(1-math.exp(-max((t.iloc[i]-last).total_seconds(),0)/tau))*(x-state)
        out[i]=state; last=t.iloc[i]
    return out

def time_weighted(raw,freq="5min",hold=600):
    rows=[]; times=raw.timestamp.to_list(); vals=raw.bpm.to_list(); edges=pd.date_range(START,END,freq=freq,inclusive="left"); duration=pd.Timedelta(freq).total_seconds()
    for a in edges:
        b=a+pd.Timedelta(freq); idx=np.flatnonzero((raw.timestamp>=a)&(raw.timestamp<b)); total=covered=0.0
        for i in idx:
            e=min(times[i+1] if i+1<len(times) else b,times[i]+pd.Timedelta(seconds=hold),b); seconds=max(0,(e-max(times[i],a)).total_seconds()); total+=vals[i]*seconds; covered+=seconds
        sub=raw.iloc[idx]; rows.append({"timestamp_utc":a,"time_weighted_mean_bpm":total/covered if covered else np.nan,"arithmetic_mean_bpm":sub.bpm.mean() if len(sub) else np.nan,"sample_count":len(sub),"covered_seconds":covered,"coverage":covered/duration,"quality_flag":quality(np.array([covered/duration]))[0]})
    return pd.DataFrame(rows)

def weather(d,manifest,tables):
    h=d["weather_hourly"].copy(); c=COLORS["weather"]; vars=["temperature_2m","relative_humidity_2m","cloud_cover","wind_speed_10m"]
    tables["sampling"].append({"source":"weather","session_id":"not applicable","records":len(h),"segments":1,"nominal_rate_hz":1/3600,"median_uptime_interval_ms":np.nan,"mean_uptime_interval_ms":np.nan,"std_uptime_interval_ms":np.nan,"uptime_jitter_mad_ms":np.nan,"effective_rate_hz":1/3600,"median_receive_interval_ms":np.nan,"std_receive_interval_ms":np.nan,"missing_sequence_numbers":0,"saturated_peak_windows":np.nan})
    f=h[["timestamp_utc"]+vars+["precipitation","sunshine_duration"]].copy()
    for v in vars:
        for w in (3,6,24): f[f"{v}_sma_{w}h"]=h[v].rolling(w,min_periods=w).mean()
        f[f"{v}_ema_6h"]=h[v].ewm(span=6,adjust=False).mean(); f[f"{v}_median_3h"]=h[v].rolling(3,min_periods=3).median()
    for w in (3,6,24): f[f"precipitation_accum_{w}h"]=h.precipitation.rolling(w,min_periods=w).sum(); f[f"sunshine_accum_{w}h_seconds"]=h.sunshine_duration.rolling(w,min_periods=w).sum()
    f.to_csv(FILT/"weather_filtered.csv",index=False)
    fig,axs=plt.subplots(2,1,figsize=(7.16,4.4),sharex=True); axs[0].plot(h.timestamp_utc,h.temperature_2m,color="#999",lw=.6,label="Raw"); axs[0].plot(h.timestamp_utc,f.temperature_2m_sma_6h,color=c,label="6 h SMA"); axs[0].plot(h.timestamp_utc,f.temperature_2m_ema_6h,color="#315A7D",label="6 h EMA"); axs[0].set(ylabel="Temperature (°C)",title="WTS01 Weather filtering comparison"); axs[0].legend(ncol=3)
    axs[1].plot(h.timestamp_utc,f.precipitation_accum_24h,color=c,label="24 h rainfall accumulation"); axs[1].set(ylabel="Rainfall (mm)",xlabel="UTC date"); save(fig,"weather","WTS01","Weather filtering comparison","Raw temperature is compared with 6-hour causal summaries; rainfall is accumulated rather than averaged.",manifest)
    profiles=[]
    for v in vars+["precipitation","sunshine_duration"]:
        p=h.groupby(h.timestamp_utc.dt.hour)[v].agg(["mean","std","count"]).reset_index().rename(columns={"timestamp_utc":"hour"}); p.insert(0,"variable",v); profiles.append(p)
    profile=pd.concat(profiles,ignore_index=True); profile.to_csv(FILT/"weather_diurnal_profiles.csv",index=False)
    fig,axs=plt.subplots(2,2,figsize=(7.16,4.5),sharex=True)
    for ax,v,y in zip(axs.flat,vars,["Temperature (°C)","Humidity (%)","Cloud cover (%)","Wind (km/h)"]):
        p=profile[profile.variable==v]; ax.plot(p.hour,p["mean"],color=c); ax.fill_between(p.hour,p["mean"]-p["std"],p["mean"]+p["std"],color=c,alpha=.18); ax.set(title=v.replace("_"," ").title(),ylabel=y,xlabel="Hour (UTC)",xticks=range(0,24,4))
    fig.suptitle("WTS02 Mean 24-hour weather profiles"); save(fig,"weather","WTS02","Mean 24-hour weather profiles","Hourly means and between-day standard deviations; 15 days do not establish long-term seasonality.",manifest)
    periodic=[]; spectral=[]; fig,axs=plt.subplots(2,2,figsize=(7.16,4.6))
    for i,v in enumerate(["temperature_2m","relative_humidity_2m"]):
        a=acf(h[v],48); axs[0,i].stem(range(49),a,linefmt=c,markerfmt=" ",basefmt=" "); axs[0,i].axvline(24,color="#777",ls="--"); axs[0,i].set(title=f"{v} ACF",xlabel="Lag (h)",ylabel="ACF")
        fr,pw=spectrum(h[v],3600); period=1/fr/3600; mask=(period>=2)&(period<=180); axs[1,i].plot(period[mask],pw[mask],color=c); axs[1,i].set(xscale="log",title=f"{v} periodogram",xlabel="Period (h)",ylabel="Power")
        for lag in (1,12,24,48): periodic.append({"source":"weather","variable":v,"method":"ACF","lag":lag,"lag_unit":"hours","value":a[lag],"sample_count":len(h),"notes":"raw hourly series"})
        j=np.argmax(pw[mask]); spectral.append({"source":"weather","variable":v,"sampling_interval_seconds":3600,"sample_count":len(h),"frequency_resolution_hz":1/(len(h)*3600),"dominant_frequency_hz":fr[mask][j],"dominant_period_hours":period[mask][j],"method":"Hann-window periodogram","limitations":"15-day window; trend leakage and coarse low-frequency resolution"})
    save(fig,"weather","WTS03","Weather autocorrelation and spectra","ACF checks persistence and 24-hour lags; periodograms are interpreted cautiously over a 15-day window.",manifest); tables["periodicity"].extend(periodic); tables["spectral"].extend(spectral)
    return {"temp_acf24":periodic[2]["value"],"temp_period":spectral[0]["dominant_period_hours"]}

def heart(d,manifest,tables):
    raw=d["heart_raw"].copy(); c=COLORS["heart_rate"]; hr5=time_weighted(raw); hr5.to_csv(FILT/"heart_rate_5min.csv",index=False)
    iv=raw.raw_timestamp.diff().dropna(); tables["sampling"].append({"source":"heart_rate","session_id":"analysis period","records":len(raw),"segments":int((iv>600).sum()+1),"nominal_rate_hz":np.nan,"median_uptime_interval_ms":iv.median()*1000,"mean_uptime_interval_ms":iv.mean()*1000,"std_uptime_interval_ms":iv.std()*1000,"uptime_jitter_mad_ms":(iv-iv.median()).abs().median()*1000,"effective_rate_hz":1/iv.median(),"median_receive_interval_ms":np.nan,"std_receive_interval_ms":np.nan,"missing_sequence_numbers":np.nan,"saturated_peak_windows":np.nan})
    for w in (3,5): hr5[f"median_{w}min"]=hr5.time_weighted_mean_bpm.rolling(max(1,w//5),min_periods=1).median()
    for tau in (600,900,1800): hr5[f"ema_{tau//60}min"]=causal_ema(hr5.time_weighted_mean_bpm,hr5.timestamp_utc,tau)
    hr5.to_csv(FILT/"heart_rate_filtered.csv",index=False)
    intervals=raw.groupby(raw.timestamp.dt.date).raw_timestamp.diff(); dist=intervals.value_counts().sort_index(); fig,axs=plt.subplots(1,2,figsize=(7.16,3.4)); axs[0].bar(dist.index.astype(str),dist.values,color=c); axs[0].set(xlabel="Interval (s)",ylabel="Count",title="Observed sampling intervals"); axs[0].tick_params(axis="x",rotation=60)
    daily=raw.groupby(raw.timestamp.dt.strftime("%d Nov")).size(); axs[1].bar(daily.index,daily,color=c); axs[1].set(title="Daily sample count",ylabel="Samples"); axs[1].tick_params(axis="x",rotation=60); fig.suptitle("HRTS01 Heart-rate sampling characteristics"); save(fig,"heart_rate","HRTS01","Heart-rate sampling characteristics","Intervals are calculated within days; the 21 November increase is shown without assigning a cause.",manifest)
    longest=max((g for _,g in hr5.groupby((hr5.coverage==0).cumsum())),key=len); fig,ax=plt.subplots(figsize=(7.16,3.5)); ax.plot(longest.timestamp_utc,longest.time_weighted_mean_bpm,color="#999",lw=.7,label="5 min weighted"); ax.plot(longest.timestamp_utc,longest.ema_10min,color=c,label="10 min causal EMA"); ax.plot(longest.timestamp_utc,longest.ema_30min,color="#8E4F4F",label="30 min causal EMA"); ax.set(title="HRTS02 Causal heart-rate filtering",ylabel="Estimated heart rate (bpm)",xlabel="UTC time"); ax.legend(); save(fig,"heart_rate","HRTS02","Causal heart-rate filtering","Filtered values are estimates from time-weighted aggregation, not new physiological measurements.",manifest)
    hour=raw.assign(hour=raw.timestamp.dt.hour).groupby("hour").bpm.agg(["mean","median","std"]); dailyw=d["heart_rate_daily"]; a=acf(d["heart_rate_hourly"].time_weighted_mean_bpm.dropna(),48)
    fig,axs=plt.subplots(1,2,figsize=(7.16,3.5)); axs[0].plot(hour.index,hour["mean"],color=c,label="Mean"); axs[0].plot(hour.index,hour["median"],color="#8E4F4F",label="Median"); axs[0].fill_between(hour.index,hour["mean"]-hour["std"],hour["mean"]+hour["std"],color=c,alpha=.16); axs[0].set(xlabel="Hour (UTC)",ylabel="Heart rate (bpm)",title="24-hour profile"); axs[0].legend(); axs[1].stem(range(49),a,linefmt=c,markerfmt=" ",basefmt=" "); axs[1].axvline(24,color="#777",ls="--"); axs[1].set(title="Hourly ACF",xlabel="Lag (h)",ylabel="ACF"); save(fig,"heart_rate","HRTS03","Heart-rate rhythm and autocorrelation","Mean and median hour-of-day profiles are descriptive personal rhythms, not diagnostic signals.",manifest)
    for lag in (1,12,24,48): tables["periodicity"].append({"source":"heart_rate","variable":"time_weighted_mean_bpm","method":"ACF","lag":lag,"lag_unit":"hours","value":a[lag],"sample_count":int(d["heart_rate_hourly"].time_weighted_mean_bpm.notna().sum()),"notes":"hourly time-weighted series; missing hours omitted"})
    mad=float(np.nanmean(np.abs(hr5.arithmetic_mean_bpm-hr5.time_weighted_mean_bpm))); return {"records":len(raw),"mad5":mad,"coverage":float(hr5.coverage.mean()),"nov21":int((raw.timestamp.dt.date==pd.Timestamp("2026-11-21").date()).sum())}

def sleep_analysis(d,manifest,tables):
    s=d["sleep_daily"].copy(); c=COLORS["sleep"]; duration=["total_sleep_duration_minutes","main_sleep_duration_minutes","nap_duration_minutes","deep_sleep_duration_minutes","light_sleep_duration_minutes","stage_data_coverage"]
    tables["sampling"].append({"source":"sleep","session_id":"15 local wake dates","records":len(d["sleep_sessions_cleaned"]),"segments":15,"nominal_rate_hz":1/86400,"median_uptime_interval_ms":np.nan,"mean_uptime_interval_ms":np.nan,"std_uptime_interval_ms":np.nan,"uptime_jitter_mad_ms":np.nan,"effective_rate_hz":1/86400,"median_receive_interval_ms":np.nan,"std_receive_interval_ms":np.nan,"missing_sequence_numbers":np.nan,"saturated_peak_windows":np.nan})
    o=pd.DataFrame({"sleep_date_local":s.sleep_date_local})
    for v in duration: o[v]=s[v]; o[f"{v}_ma3"]=s[v].rolling(3,min_periods=3).mean(); o[f"{v}_median3"]=s[v].rolling(3,min_periods=3).median()
    for col in ["main_sleep_onset_local","main_sleep_wake_local"]:
        t=pd.to_datetime(s[col],utc=True); hours=t.dt.hour+t.dt.minute/60+t.dt.second/3600; unwrapped=np.where(hours<12,hours+24,hours); o[col+"_clock_hour"]=hours; o[col+"_unwrapped_hour"]=unwrapped; o[col+"_median3_unwrapped"]=pd.Series(unwrapped).rolling(3,min_periods=3).median()
    o.to_csv(FILT/"sleep_smoothed.csv",index=False)
    fig,axs=plt.subplots(2,1,figsize=(7.16,4.5),sharex=True); x=s.sleep_date_local; axs[0].plot(x,s.total_sleep_duration_minutes/60,marker="o",color=c,label="Raw"); axs[0].plot(x,o.total_sleep_duration_minutes_ma3/60,color="#39745F",label="3-day MA"); axs[0].plot(x,o.total_sleep_duration_minutes_median3/60,color="#A6CDBD",label="3-day median"); axs[0].set(title="SLTS01 Sleep duration trends",ylabel="Hours"); axs[0].legend(ncol=3); axs[1].plot(x,s.stage_data_coverage,color=c,marker="o"); axs[1].set(ylabel="Stage coverage",xlabel="Local sleep date"); save(fig,"sleep","SLTS01","Sleep duration trends","Three-day summaries retain REM as unavailable and do not fill missing stage data.",manifest)
    fig,ax=plt.subplots(figsize=(7.16,3.5)); ax.plot(x,o.main_sleep_onset_local_unwrapped_hour,marker="o",color=c,label="Sleep onset"); ax.plot(x,o.main_sleep_wake_local_unwrapped_hour,marker="o",color="#39745F",label="Wake time"); ax.set(title="SLTS02 Main-sleep timing",ylabel="Unwrapped local clock hour",xlabel="Local wake date"); ax.legend(); ax.tick_params(axis="x",rotation=45); save(fig,"sleep","SLTS02","Main-sleep timing","Times before noon are represented after 24:00 so ordinary averages do not fail across midnight.",manifest)
    return {"mean":float(s.total_sleep_duration_minutes.mean()/60),"range":float((s.total_sleep_duration_minutes.max()-s.total_sleep_duration_minutes.min())/60),"napdays":int((s.nap_duration_minutes>0).sum())}

def segment_events(frame,active,on=2,off=3,merge=.5):
    times=frame.device_timestamp_utc_estimated.reset_index(drop=True); active=np.asarray(active,bool); events=[]; start=None; act=ina=0
    for i,v in enumerate(active):
        if v: act+=1; ina=0
        else: ina+=1; act=0
        if start is None and act>=on: start=i-on+1
        if start is not None and ina>=off:
            end=i-off; events.append([start,end]); start=None
    if start is not None: events.append([start,len(active)-1])
    merged=[]
    for e in events:
        if merged and (times.iloc[e[0]]-times.iloc[merged[-1][1]]).total_seconds()<=merge: merged[-1][1]=e[1]
        else: merged.append(e)
    return merged

def audio(d,manifest,tables):
    a=d["audio_100ms"].copy(); a.device_timestamp_utc_estimated=iso(a.device_timestamp_utc_estimated); c=COLORS["audio"]
    sampling=[]
    for sid,g in a.groupby("session_id"):
        up=g.uptime_gap_ms.dropna(); recv=pd.to_datetime(g.received_at_utc,utc=True).diff().dt.total_seconds()*1000
        sampling.append({"source":"audio","session_id":sid,"records":len(g),"segments":g.segment_id.nunique(),"nominal_rate_hz":10,"median_uptime_interval_ms":up.median(),"mean_uptime_interval_ms":up.mean(),"std_uptime_interval_ms":up.std(),"uptime_jitter_mad_ms":(up-up.median()).abs().median(),"effective_rate_hz":1000/up.median(),"median_receive_interval_ms":recv.median(),"std_receive_interval_ms":recv.std(),"missing_sequence_numbers":int((g.seq_gap.fillna(1).clip(lower=1)-1).sum()),"saturated_peak_windows":int((g.peak>=1).sum())})
    tables["sampling"].extend(sampling)
    fig,axs=plt.subplots(1,2,figsize=(7.16,3.5)); axs[0].hist(a.uptime_gap_ms.dropna().clip(90,130),bins=40,color=c); axs[0].axvline(100,color="#555",ls="--",label="Nominal 100 ms"); axs[0].set(xlabel="Uptime interval (ms)",ylabel="Count",title="Device uptime intervals"); axs[0].legend(); axs[1].hist(a.receive_offset_ms.clip(-3000,3000),bins=50,color=c); axs[1].set(xlabel="Reception minus reconstructed time (ms)",ylabel="Count",title="Host timing offset"); save(fig,"audio","ADSP01","Audio timing characterisation","Device uptime and host reception timing are analysed separately; clipping is visual only.",manifest)
    groups=list(a.groupby(["session_id","segment_id"],sort=False)); longest=max(groups,key=lambda z:len(z[1]))[1].sort_values("device_timestamp_utc_estimated").reset_index(drop=True); dt=longest.uptime_gap_ms.fillna(longest.uptime_gap_ms.median())/1000
    filt=pd.DataFrame({"device_timestamp_utc_estimated":longest.device_timestamp_utc_estimated,"session_id":longest.session_id,"segment_id":longest.segment_id,"rms_raw":longest.rms,"intensity_raw":longest.intensity,"variation_raw":longest.variation,"peak_raw":longest.peak,"event_firmware":longest.event})
    variants={}
    for v in ["rms","intensity","variation"]:
        x=longest[v]
        for n in (3,5,10): filt[f"{v}_sma{n}"]=x.rolling(n,min_periods=1).mean(); variants[f"{v}_sma{n}"]=filt[f"{v}_sma{n}"]
        for n in (3,5,7): filt[f"{v}_median{n}"]=x.rolling(n,min_periods=1).median(); variants[f"{v}_median{n}"]=filt[f"{v}_median{n}"]
        for tau in (.2,.5,1,2): filt[f"{v}_ema{tau}s"]=causal_ema(x,longest.device_timestamp_utc_estimated,tau); variants[f"{v}_ema{tau}s"]=filt[f"{v}_ema{tau}s"]
    filt["rms_median3_ema0.5s"]=causal_ema(filt.rms_median3,longest.device_timestamp_utc_estimated,.5); variants["rms_median3_ema0.5s"]=filt["rms_median3_ema0.5s"]; filt.to_csv(FILT/"audio_filtered_recommended.csv",index=False)
    roll=longest.rms.rolling(100,min_periods=50); centers={"low":roll.std().idxmin(),"variation":roll.std().idxmax(),"peak":longest.peak.idxmax(),"representative":len(longest)//2}
    windows={k:(max(0,i-50),min(len(longest),i+50)) for k,i in centers.items()}
    for code,key in [("ADSP02","low"),("ADSP03","variation"),("ADSP04","peak")]:
        lo,hi=windows[key]; fig,ax=plt.subplots(figsize=(7.16,3.3)); ax.plot(longest.device_timestamp_utc_estimated.iloc[lo:hi],longest.rms.iloc[lo:hi],color="#999",label="Raw RMS"); ax.plot(longest.device_timestamp_utc_estimated.iloc[lo:hi],filt.rms_sma5.iloc[lo:hi],color=c,label="SMA 5"); ax.plot(longest.device_timestamp_utc_estimated.iloc[lo:hi],filt["rms_ema0.5s"].iloc[lo:hi],color="#5F4D88",label="EMA τ=0.5 s"); ax.plot(longest.device_timestamp_utc_estimated.iloc[lo:hi],filt["rms_median3_ema0.5s"].iloc[lo:hi],color="#4E8A76",label="Median 3 + EMA"); ax.set(title=f"{code} {key.title()} window",ylabel="RMS full-scale ratio",xlabel="Estimated device time (UTC)"); ax.legend(ncol=4); save(fig,"audio",code,f"{key.title()} audio filter window","Causal filters are compared on the same real continuous segment; Peak and Event remain unfiltered fast channels.",manifest)
    comp=[]
    for name,y in variants.items():
        raw=longest[name.split("_")[0]].to_numpy(); yy=np.asarray(y); base=windows["low"]; pk=windows["peak"]; rmse=float(np.sqrt(np.nanmean((yy-raw)**2))); mae=float(np.nanmean(np.abs(yy-raw))); den=np.nanstd(raw[slice(*base)]); br=float(np.nanstd(yy[slice(*base)])/den) if den>0 else np.nan; peakden=np.nanmax(raw[slice(*pk)]); pr=float(np.nanmax(yy[slice(*pk)])/peakden) if peakden>0 else np.nan; shift=(np.nanargmax(yy[slice(*pk)])-np.nanargmax(raw[slice(*pk)]))*float(np.nanmedian(dt)); comp.append({"source":"audio","variable":name.split("_")[0],"method":name,"parameters":name.split("_",1)[1],"background_std_ratio":br,"background_reduction_percent":100*(1-br) if np.isfinite(br) else np.nan,"peak_retention_ratio":pr,"peak_timing_shift_seconds":shift,"mae_vs_raw":mae,"rmse_vs_raw":rmse,"causal":True,"computational_cost":"O(1) EMA/SMA; O(k) rolling median"})
    tables["filter"].extend(comp); ct=pd.DataFrame(comp); rr=ct[ct.variable=="rms"].copy(); eligible=rr[(rr.peak_retention_ratio>=.70)&(rr.peak_timing_shift_seconds<=.21)]; best=eligible.sort_values("background_reduction_percent",ascending=False).iloc[0] if len(eligible) else rr.sort_values("peak_retention_ratio",ascending=False).iloc[0]
    fig,ax=plt.subplots(figsize=(7.16,3.6)); ax.scatter(rr.background_reduction_percent,rr.peak_retention_ratio,color=c); [ax.annotate(r.method,(r.background_reduction_percent,r.peak_retention_ratio),fontsize=6) for _,r in rr.iterrows()]; ax.set(title="ADSP05 Quantitative RMS filter comparison",xlabel="Background variation reduction (%)",ylabel="Peak retention ratio"); save(fig,"audio","ADSP05","Quantitative RMS filter comparison","MAE and RMSE measure change from the raw feature, not measurement accuracy.",manifest)
    lo,hi=windows["representative"]; x=longest.rms.iloc[lo:hi]; fr,pw=spectrum(x,float(np.nanmedian(dt))); fe,pe=spectrum(filt["rms_ema0.5s"].iloc[lo:hi],float(np.nanmedian(dt))); fig,ax=plt.subplots(figsize=(7.16,3.4)); ax.plot(fr,pw,color="#999",label="Raw RMS envelope"); ax.plot(fe,pe,color=c,label="EMA τ=0.5 s"); ax.set(title="ADSP06 RMS-envelope spectral comparison",xlabel="Modulation frequency (Hz)",ylabel="Power",xlim=(0,4.5)); ax.legend(); save(fig,"audio","ADSP06","RMS-envelope spectral comparison","The spectrum describes feature-envelope modulation below Nyquist, not acoustic pitch or the 16 kHz waveform.",manifest)
    j=int(np.argmax(pw)); tables["spectral"].append({"source":"audio","variable":"rms envelope","sampling_interval_seconds":float(np.nanmedian(dt)),"sample_count":len(x),"frequency_resolution_hz":1/(len(x)*float(np.nanmedian(dt))),"dominant_frequency_hz":fr[j],"dominant_period_hours":1/fr[j]/3600,"method":"Hann-window periodogram on continuous segment","limitations":"~9.524 Hz feature stream; no raw-audio spectrum; finite segment"})
    noise=pd.DataFrame({"timestamp":longest.device_timestamp_utc_estimated,"rms":longest.rms,"log_rms":np.log10(longest.rms.clip(lower=1e-9))})
    for seconds in (30,60,300,600):
        n=max(1,round(seconds/float(np.nanmedian(dt)))); noise[f"median_{seconds}s"]=longest.rms.rolling(n,min_periods=max(2,n//4)).median(); noise[f"p20_{seconds}s"]=longest.rms.rolling(n,min_periods=max(2,n//4)).quantile(.2)
    noise.to_csv(FILT/"audio_background_estimates.csv",index=False); sl=slice(max(0,centers["variation"]-1000),min(len(longest),centers["variation"]+1000)); fig,ax=plt.subplots(figsize=(7.16,3.5)); ax.plot(noise.timestamp.iloc[sl],noise.rms.iloc[sl],color="#bbb",lw=.6,label="Raw RMS"); ax.plot(noise.timestamp.iloc[sl],noise.p20_30s.iloc[sl],color=c,label="30 s P20"); ax.plot(noise.timestamp.iloc[sl],noise.p20_300s.iloc[sl],color="#5F4D88",label="5 min P20"); ax.set(title="ADSP07 Background estimator response",ylabel="RMS full-scale ratio",xlabel="Estimated device time (UTC)"); ax.legend(); save(fig,"audio","ADSP07","Background estimator response","Rolling percentiles resist brief events better than a mean; values are not calibrated dB SPL.",manifest)
    adaptive=longest.rms>(noise.p20_60s*4); fixed=longest.peak>=.015; hyster=np.zeros(len(longest),bool); state=False
    for i,val in enumerate(longest.rms): state=(val>max(noise.p20_60s.iloc[i]*4,.0015)) if not state else not (val<max(noise.p20_60s.iloc[i]*2,.00075)); hyster[i]=state
    methods={"firmware":longest.event.astype(bool).to_numpy(),"fixed_peak_0.015":fixed.to_numpy(),"adaptive_rms_4x_p20":adaptive.fillna(False).to_numpy(),"adaptive_hysteresis":hyster}
    event_rows=[]; event_cmp=[]
    for method,active in methods.items():
        evs=segment_events(longest,active,2,3,.5); event_cmp.append({"method":method,"active_windows":int(active.sum()),"active_window_percent":100*active.mean(),"segmented_events":len(evs),"on_windows":2,"off_windows":3,"merge_gap_seconds":.5,"labels_available":False})
        if method=="adaptive_hysteresis":
            for eid,(s,e) in enumerate(evs,1):
                g=longest.iloc[s:e+1]; event_rows.append({"event_id":eid,"session_id":g.session_id.iloc[0],"start_timestamp_utc":g.device_timestamp_utc_estimated.iloc[0],"end_timestamp_utc":g.device_timestamp_utc_estimated.iloc[-1],"duration_seconds":(g.device_timestamp_utc_estimated.iloc[-1]-g.device_timestamp_utc_estimated.iloc[0]).total_seconds()+float(np.nanmedian(dt)),"maximum_rms":g.rms.max(),"maximum_peak":g.peak.max(),"mean_intensity":g.intensity.mean(),"active_window_count":len(g),"potential_saturation":bool((g.peak>=1).any()),"method":"adaptive hysteresis; 2 on, 3 off, 0.5 s merge"})
    tables["event"].extend(event_cmp); pd.DataFrame(event_rows).to_csv(FILT/"audio_events.csv",index=False)
    ec=pd.DataFrame(event_cmp); fig,axs=plt.subplots(1,2,figsize=(7.16,3.5)); axs[0].bar(ec.method,ec.active_windows,color=c); axs[0].set(ylabel="Active windows",title="Window-level output"); axs[0].tick_params(axis="x",rotation=35); axs[1].bar(ec.method,ec.segmented_events,color=c); axs[1].set(ylabel="Segmented events",title="Debounced events"); axs[1].tick_params(axis="x",rotation=35); fig.suptitle("ADSP08 Event detector comparison"); save(fig,"audio","ADSP08","Event detector comparison","Outputs are compared without Precision, Recall or F1 because labelled independent events are unavailable.",manifest)
    return {"median_ms":float(a.uptime_gap_ms.median()),"rate":1000/float(a.uptime_gap_ms.median()),"events":int(a.event.sum()),"segmented":len(event_rows),"firmware_segmented":int(ec.loc[ec.method=="firmware","segmented_events"].iloc[0]),"saturation":int((a.peak>=1).sum()),"best":best.method,"best_reduction":float(best.background_reduction_percent),"best_retention":float(best.peak_retention_ratio),"best_shift":float(best.peak_timing_shift_seconds)}

def write_tables(tables,results):
    TAB.mkdir(parents=True,exist_ok=True)
    pd.DataFrame(tables["sampling"]).to_csv(TAB/"sampling_characterisation.csv",index=False)
    pd.DataFrame(tables["filter"]).to_csv(TAB/"filter_comparison.csv",index=False)
    pd.DataFrame(tables["periodicity"]).to_csv(TAB/"periodicity_analysis.csv",index=False)
    pd.DataFrame(tables["spectral"]).to_csv(TAB/"spectral_analysis.csv",index=False)
    pd.DataFrame(tables["event"]).to_csv(TAB/"event_comparison.csv",index=False)
    rec=[
      ["weather","Environmental exposure","Variable-specific causal summaries","Temperature/humidity: 6 h EMA; rainfall: 24 h accumulation",f"Temperature ACF at 24 h={results['weather']['temp_acf24']:.3f}","15 days; no seasonal inference","Immediate appearance and slow environmental state"],
      ["heart_rate","Irregular physiological observations","Time-weighted aggregation","5 min and hourly; 600 s maximum hold; coverage flags",f"5 min arithmetic/weighted MAD={results['heart']['mad5']:.3f} bpm","Estimates; no emotional or clinical inference","Coverage-aware dynamic input"],
      ["sleep","Daily personal rhythm","Raw plus robust 3-day summary","3-day rolling median; unwrapped local clock time",f"Mean={results['sleep']['mean']:.2f} h; range={results['sleep']['range']:.2f} h","15 days; REM unavailable","Slow state and rhythm"],
      ["audio","Feature-envelope activity","Causal short-window smoother with fast raw channels",f"{results['audio']['best']}; raw Peak and Event retained",f"Background reduction={results['audio']['best_reduction']:.1f}%; peak retention={results['audio']['best_retention']:.3f}; shift={results['audio']['best_shift']:.3f} s","No raw audio, SPL calibration or labels","Immediate interaction candidate"],
    ]; pd.DataFrame(rec,columns=["data_source","phenomenon","method","parameters","quantitative_evidence","limitations","recommended_application"]).to_csv(TAB/"recommended_methods.csv",index=False)
    feat=[
      ["temperature_6h_ema","Weather","Causal EMA of hourly temperature","°C","6 h","Complete hourly coverage","Slow appearance"],["rainfall_24h","Weather","Rolling 24 h precipitation sum","mm","24 h","Complete hourly coverage","Environmental response"],["heart_rate_5min_weighted","Heart rate","Zero-order hold capped at 600 s","bpm","5 min","Coverage reported; no long gaps","Dynamic motion candidate"],["heart_rate_relative_baseline","Heart rate","Weighted HR minus personal hourly baseline","bpm","5 min","Adequate hour-of-day coverage","Relative dynamic input"],["main_sleep_duration","Sleep","Longest session per local wake date","min","daily","Session present","Slow growth state"],["sleep_timing_deviation","Sleep","Unwrapped onset/wake deviation from median","h","daily","Valid local timestamps","Rhythm state"],["audio_rms_ema","Audio","Time-aware causal EMA of RMS","full-scale ratio","τ=0.5 s","Continuous segment","Smooth immediate input"],["audio_peak_raw","Audio","Unfiltered maximum PCM ratio","full-scale ratio","~105 ms","No saturation","Fast response"],["segmented_event_count","Audio","Debounced adaptive-hysteresis events","count","minute/session","Requires labelled validation","Activity candidate"]
    ]; pd.DataFrame(feat,columns=["feature","source","calculation","unit","time_scale","data_quality_requirement","potential_application"]).to_csv(TAB/"candidate_features.csv",index=False)

def reports(results):
    eda="""# EDA Review\n\n| Source | Observed phenomenon | Sampling | Distribution | Temporal pattern | Noise and outliers | Limitation | Recommended method |\n|---|---|---|---|---|---|---|---|\n| Weather | Continuous environmental variation and intermittent rainfall | Complete hourly historical series | Rainfall and sunshine are zero-inflated; continuous variables are bounded | Within-day structure and short persistence | Rapid changes may be real weather transitions | Fifteen days do not establish seasonality | Variable-specific smoothing, accumulation, ACF and cautious periodogram |\n| Heart rate | Irregular physiological observations | Mainly 1 and 10 minute intervals | Bounded 53–147 bpm in this sample | Hour-of-day and daily variation | Peaks are retained unless invalid; four low-coverage hours exist | Sampling mode changes and raw_type is undocumented | Time-weighted aggregation with coverage and causal robust smoothing |\n| Sleep | Main sleep and naps across 15 local wake dates | Session and daily data | Small sample; REM unavailable | Onset, wake and duration vary by day | Short sessions are genuine records | Six naps have no stage data | Raw daily values plus 3-day robust summaries |\n| Audio | Feature envelopes with sparse high-amplitude windows | Nominal 10 Hz, actual median interval 105 ms | Strongly right-skewed RMS and bounded derived features | Bursts, quiet periods and session gaps | Peak saturation and transport gaps are explicit | Not a waveform; no SPL calibration or labels | Segment-aware causal filters, envelope PSD and debounced events |\n\nObserved facts are separated from engineering interpretations in the full report. No cross-source analysis is performed.\n"""; (OUT/"eda_review.md").write_text(eda,encoding="utf-8")
    r=f"""# Single-source DSP and Time-series Analysis\n\n## Observed facts\n\n- Weather contains 360 complete hourly observations. Temperature has measurable 24-hour autocorrelation ({results['weather']['temp_acf24']:.3f}); the 15-day record cannot establish long-term seasonality.\n- Heart rate contains {results['heart']['records']:,} observations. Mean five-minute arithmetic versus time-weighted absolute difference is {results['heart']['mad5']:.3f} bpm; average five-minute temporal coverage is {100*results['heart']['coverage']:.1f}%. The 21 November sample count is {results['heart']['nov21']}.\n- Mean sleep duration is {results['sleep']['mean']:.2f} h and the observed daily range is {results['sleep']['range']:.2f} h. REM remains unavailable.\n- Audio contains a median uptime interval of {results['audio']['median_ms']:.0f} ms ({results['audio']['rate']:.3f} Hz), {results['audio']['events']:,} firmware-active windows and {results['audio']['saturation']} Peak=1 windows. On the longest continuous segment, firmware-active windows form {results['audio']['firmware_segmented']} debounced events; the adaptive-hysteresis candidate forms {results['audio']['segmented']} events.\n\n## Data-based interpretation\n\nWeather smoothing must follow physical meaning: continuous state variables may use an EMA, while precipitation and sunshine require accumulation. Heart-rate filters operate on estimated time-weighted values and must reset across missing coverage. Sleep benefits from robust three-day summaries, but 15 points do not support complex periodic models. For audio, {results['audio']['best']} is the best tested RMS compromise subject to at least 70% peak retention and no more than 0.21 s peak shift. It reduces low-window variation by {results['audio']['best_reduction']:.1f}% while retaining {100*results['audio']['best_retention']:.1f}% of the peak. Raw Peak and firmware Event remain fast channels.\n\n## Unverified hypotheses\n\nApparent daily rhythms may become useful control inputs, but no behavioural, emotional, clinical or causal interpretation is validated. Audio detector variants cannot be ranked by accuracy until independent event labels are collected.\n\n## Methods not recommended\n\n- Weather: uniform smoothing of precipitation or sunshine, and seasonal claims from 15 days.\n- Heart rate: FFT on raw irregular samples, unlimited forward fill, or clinical interpretation.\n- Sleep: arithmetic clock-time averaging across midnight, REM=0 imputation, or forecasting from 15 days.\n- Audio: centred filters for real-time control, dB SPL conversion, raw-speech frequency interpretation, or Precision/Recall without labels.\n\n## Reproducibility and limits\n\nAll filters are causal where intended for interaction, all audio operations remain within a continuous segment, missing values and quality flags remain explicit, and derived values are written outside the original database and Phase 3A/3B outputs.\n"""; (OUT/"analysis_report.md").write_text(r,encoding="utf-8")

def protocol():
    p="""# Controlled ESP32 Audio Experiment Protocol\n\n## Purpose\n\nCollect labelled feature-envelope data for detector evaluation without storing raw audio. Scene labels describe intervals; manually marked discrete claps provide event ground truth.\n\n## Setup\n\nKeep the ESP32 location, orientation, microphone gain, serial host and room fixed. Synchronise the host clock before starting. Run the existing serial receiver and the experiment logger together. Record the ESP32 session ID in the label file.\n\n## Sequence\n\nRepeat the following sequence three times, leaving 10 seconds of quiet transition between stages:\n\n1. Quiet background: 60 seconds.\n2. Normal speech: 60 seconds at a fixed marked position.\n3. Deliberate clapping: 10 isolated claps, at least 2 seconds apart. Press the event key at each clap.\n4. Background music: 60 seconds at a documented device volume and distance.\n5. Return to quiet: 60 seconds.\n\nUse `python scripts/audio_experiment_logger.py --output data/experiment/audio_labels.csv`. Press Enter to start or end each scene; press `e` immediately for each deliberately generated discrete event. The logger records UTC host timestamps and does not synthesize sensor results.\n\n## Later validation\n\nMatch detected and labelled discrete events using a declared tolerance, initially ±0.5 s. One detection can match at most one label. Precision is TP/(TP+FP), Recall is TP/(TP+FN), and F1 is their harmonic mean. Detection latency is detected start minus labelled event time. Report unmatched detections, unmatched labels and the tolerance. Scene intervals are not individual-event ground truth.\n"""; (OUT/"audio_experiment_protocol.md").write_text(p,encoding="utf-8")

def gallery(manifest):
    sections=[]
    labels={"weather":"Weather Analysis","heart_rate":"Heart Rate Analysis","sleep":"Sleep Analysis","audio":"Audio DSP"}
    for group in labels:
        cards=[]
        for m in [x for x in manifest if x["group"]==group]:
            data=base64.b64encode((FIG/group/f"{m['code']}.png").read_bytes()).decode(); cards.append(f'<article><img src="data:image/png;base64,{data}" alt="{html.escape(m["title"])}"><h3>{m["code"]}: {html.escape(m["title"])}</h3><p>{html.escape(m["caption"])}</p><p><b>Engineering implication:</b> See the recommended-method and candidate-feature tables. <b>Limitation:</b> Interpretation is restricted to the observed single-source data.</p></article>')
        sections.append(f'<section><h2>{labels[group]}</h2><div class="grid">{"".join(cards)}</div></section>')
    page=f'''<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Single-source analysis</title><style>body{{font-family:Arial,sans-serif;background:#fafafa;color:#222;margin:2rem}}header,section{{max-width:1200px;margin:auto}}nav a{{margin-right:1rem}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(420px,1fr));gap:1rem}}article{{background:white;border:1px solid #ddd;padding:1rem}}img{{width:100%}}p{{line-height:1.5}}</style></head><body><header><h1>Digital Bonsai: Single-source DSP and Time-series Analysis</h1><nav><a href="eda_review.md">EDA Review</a><a href="analysis_report.md">Analysis Report</a><a href="audio_experiment_protocol.md">Experiment Protocol</a></nav><p>All figures are embedded for offline viewing.</p></header><section><h2>EDA Review</h2><p>Observed phenomena, sampling, distributions, temporal patterns, outliers, limitations and suitable methods are summarised in the linked EDA review. Existing Phase 3B figures were not recreated.</p></section>{''.join(sections)}<section><h2>Filter Comparison</h2><p>Quantitative causal-filter results are in <code>tables/filter_comparison.csv</code>.</p><h2>Event Detection</h2><p>Window-level and debounced outputs are in <code>tables/event_comparison.csv</code>. Accuracy scores are withheld until labelled hardware data exist.</p><h2>Recommended Methods</h2><p>See <code>tables/recommended_methods.csv</code> and <code>tables/candidate_features.csv</code>.</p><h2>Limitations</h2><p>No cross-source correlation, data fusion, final feature selection, machine learning or state mapping is performed.</p><h2>Decisions Required from User</h2><p>Confirm the controlled-audio protocol, acceptable interaction latency, and whether the adaptive event detector should be validated after labelled hardware data are collected.</p></section></body></html>'''; (OUT/"index.html").write_text(page,encoding="utf-8")

def run():
    style(); OUT.mkdir(parents=True,exist_ok=True); TAB.mkdir(parents=True,exist_ok=True); FILT.mkdir(parents=True,exist_ok=True); d=load(); manifest=[]; tables={k:[] for k in ["sampling","filter","periodicity","spectral","event"]}
    results={"weather":weather(d,manifest,tables),"heart":heart(d,manifest,tables),"sleep":sleep_analysis(d,manifest,tables),"audio":audio(d,manifest,tables)}; write_tables(tables,results); reports(results); protocol(); gallery(manifest); (OUT/"results.json").write_text(json.dumps(results,indent=2),encoding="utf-8"); return results

if __name__=="__main__": print(json.dumps(run(),indent=2))
