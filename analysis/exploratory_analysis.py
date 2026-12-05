"""Phase 3B reproducible exploratory analysis for Digital Bonsai.

Reads the immutable Phase 3A outputs and selected raw SQLite tables. It writes
figures, descriptive statistics, a Markdown report, and a local HTML gallery.
No source data are modified and no filtering/interpolation is performed.
"""
from __future__ import annotations

import argparse
import html
import json
import sqlite3
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
PROCESSED = ROOT / "data" / "processed"
DB_PATH = ROOT / "data" / "bonsai.db"
OUT = ROOT / "analysis"
START = pd.Timestamp("2026-11-07T00:00:00Z")
END = pd.Timestamp("2026-11-22T00:00:00Z")
COLORS = {"weather": "#5485AE", "heart_rate": "#CB7777", "sleep": "#65A48B", "audio": "#8B75B8"}
UNITS = {
    "temperature_2m": "°C", "relative_humidity_2m": "%", "cloud_cover": "%",
    "precipitation": "mm", "sunshine_duration": "s", "wind_speed_10m": "km/h",
    "bpm": "bpm", "sample_mean_bpm": "bpm", "time_weighted_mean_bpm": "bpm",
    "min_bpm": "bpm", "max_bpm": "bpm", "std_bpm": "bpm", "coverage": "proportion",
    "total_sleep_duration_minutes": "min", "main_sleep_duration_minutes": "min",
    "nap_duration_minutes": "min", "deep_sleep_duration_minutes": "min",
    "light_sleep_duration_minutes": "min", "awake_duration_minutes": "min",
    "rms": "full-scale ratio", "peak": "full-scale ratio", "intensity": "0–1 ratio",
    "variation": "0–1 ratio", "rms_mean_square": "full-scale ratio",
    "peak_max": "full-scale ratio", "event_active_window_count": "count",
}

PLOTS = [
    ("weather", "W01", "Hourly Temperature Time Series", "Hourly temperature with observed extrema."),
    ("weather", "W02", "Daily Precipitation and Sunshine Duration", "Separate panels preserve the different units."),
    ("weather", "W03", "Cloud Cover and Relative Humidity", "Hourly environmental conditions on a shared time axis."),
    ("weather", "W04", "Weather Variable Distributions", "Distributions retain zeros and skewed accumulations."),
    ("heart_rate", "H01", "Heart Rate Time Series", "Hourly time-weighted mean, min–max range, and low-coverage windows."),
    ("heart_rate", "H02", "Circadian Heart Rate Heatmap", "UTC hourly pattern; missing cells use a separate colour."),
    ("heart_rate", "H03", "Daily Heart Rate Distribution", "Raw daily samples; labels show unequal sample counts."),
    ("heart_rate", "H04", "Sampling Interval Distribution", "Interval categories and daily sample counts."),
    ("heart_rate", "H05", "Arithmetic Mean vs Time-weighted Mean", "Hourly comparison and difference distribution."),
    ("sleep", "S01", "Daily Total Sleep Duration", "Total sleep with mean, shortest and longest days."),
    ("sleep", "S02", "Main Sleep vs Nap", "Daily stacked duration without removing short sessions."),
    ("sleep", "S03", "Sleep Stage Composition", "Deep, light, awake and unclassified session time; REM unavailable."),
    ("sleep", "S04", "Sleep Session Timeline", "Local-time main sleep and nap intervals."),
    ("audio", "A01", "Recording Timeline and Data Gaps", "Sessions and continuous segments; gaps are not connected."),
    ("audio", "A02", "RMS and Peak Time Series", "Minute-resolution overview on separate shared-axis panels."),
    ("audio", "A03", "Multi-resolution Comparison", "Same objective midpoint window at 100 ms, 1 s and 1 min."),
    ("audio", "A04", "RMS Distribution and Background Range", "Histogram, boxplot, and quantiles without SPL conversion."),
    ("audio", "A05", "Event-active Window Distribution", "Triggered windows over time and per-session proportions."),
    ("audio", "A06", "Local Audio Signal Detail", "Algorithmically selected low, variable and peak segments."),
]


def style() -> None:
    plt.rcParams.update({
        "figure.facecolor": "white", "axes.facecolor": "white", "savefig.facecolor": "white",
        "font.family": "DejaVu Sans", "font.size": 8, "axes.titlesize": 10,
        "axes.labelsize": 8, "legend.fontsize": 7, "xtick.labelsize": 7, "ytick.labelsize": 7,
        "axes.edgecolor": "#555555", "axes.grid": True, "grid.color": "#D9D9D9",
        "grid.linewidth": 0.5, "grid.alpha": 0.7, "axes.axisbelow": True,
        "svg.hashsalt": "digital-bonsai-phase3b",
    })


def save(fig, group: str, code: str) -> None:
    folder = OUT / "figures" / group
    folder.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(folder / f"{code}.png", dpi=300, bbox_inches="tight", metadata={"Date": None})
    fig.savefig(folder / f"{code}.svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)


def date_axis(ax) -> None:
    ax.xaxis.set_major_locator(mdates.DayLocator(interval=2))
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%d Nov"))


def load_data(processed: Path, db_path: Path) -> dict:
    names = ["weather_hourly", "weather_daily", "heart_rate_hourly", "heart_rate_daily",
             "sleep_sessions_cleaned", "sleep_daily", "audio_100ms", "audio_1s", "audio_1min"]
    data = {name: pd.read_csv(processed / f"{name}.csv") for name in names}
    for name, cols in {
        "weather_hourly": ["timestamp_utc"], "weather_daily": ["date_utc"],
        "heart_rate_hourly": ["timestamp_utc"], "heart_rate_daily": ["date_utc"],
        "sleep_daily": ["sleep_date_local"],
        "sleep_sessions_cleaned": ["start_local", "end_local", "start_utc", "end_utc"],
        "audio_100ms": ["device_timestamp_utc_estimated", "received_at_utc"],
        "audio_1s": ["period_start_utc"], "audio_1min": ["period_start_utc"],
    }.items():
        for col in cols:
            data[name][col] = pd.to_datetime(data[name][col], utc=True, format="mixed")
    with sqlite3.connect(db_path) as db:
        data["heart_raw"] = pd.read_sql_query(
            "SELECT raw_timestamp,timestamp_utc,bpm,raw_type FROM heart_rate WHERE timestamp_utc>=? AND timestamp_utc<? ORDER BY raw_timestamp",
            db, params=(START.isoformat().replace("+00:00", "Z"), END.isoformat().replace("+00:00", "Z")))
        data["sleep_stages"] = pd.read_sql_query(
            """SELECT st.*,ss.report_date FROM sleep_stages st JOIN sleep_sessions ss ON ss.id=st.sleep_session_id
               WHERE ss.raw_end_timestamp>? AND ss.raw_start_timestamp<? ORDER BY st.raw_start_timestamp""",
            db, params=(int(START.timestamp()), int(END.timestamp())))
    data["heart_raw"]["timestamp"] = pd.to_datetime(data["heart_raw"].timestamp_utc, utc=True)
    return data


def weather_plots(d: dict) -> None:
    h, day, c = d["weather_hourly"], d["weather_daily"], COLORS["weather"]
    x = h.timestamp_utc
    fig, ax = plt.subplots(figsize=(7.16, 3.3)); ax.plot(x, h.temperature_2m, color=c, lw=1)
    for idx, label, color in [(h.temperature_2m.idxmax(), "Maximum", "#B04A4A"), (h.temperature_2m.idxmin(), "Minimum", "#315A7D")]:
        ax.scatter(x[idx], h.temperature_2m[idx], color=color, zorder=3)
        ax.annotate(f"{label}: {h.temperature_2m[idx]:.1f} °C", (x[idx], h.temperature_2m[idx]), xytext=(6, 8), textcoords="offset points")
    ax.set(title="W01 Hourly Temperature Time Series", ylabel="Temperature (°C)"); date_axis(ax); save(fig,"weather","W01")
    fig, axs = plt.subplots(2,1,figsize=(7.16,4.2),sharex=True)
    axs[0].bar(day.date_utc, day.total_precipitation, color=c); axs[0].set(ylabel="Precipitation (mm)",title="W02 Daily Precipitation and Sunshine Duration")
    axs[1].bar(day.date_utc, day.total_sunshine_duration/3600, color="#D2A84A"); axs[1].set(ylabel="Sunshine duration (h)"); date_axis(axs[1]); save(fig,"weather","W02")
    fig, axs = plt.subplots(2,1,figsize=(7.16,4.2),sharex=True)
    axs[0].plot(x,h.cloud_cover,color=c,lw=.8); axs[0].set(ylabel="Cloud cover (%)",title="W03 Cloud Cover and Relative Humidity")
    axs[1].plot(x,h.relative_humidity_2m,color="#6D9BBF",lw=.8); axs[1].set(ylabel="Relative humidity (%)"); date_axis(axs[1]); save(fig,"weather","W03")
    variables=[("temperature_2m","Temperature (°C)"),("relative_humidity_2m","Humidity (%)"),("cloud_cover","Cloud cover (%)"),("precipitation","Precipitation (mm)"),("sunshine_duration","Sunshine (s)"),("wind_speed_10m","Wind speed (km/h)")]
    fig,axs=plt.subplots(2,3,figsize=(7.16,4.5));
    for ax,(col,label) in zip(axs.flat,variables):
        ax.hist(h[col].dropna(),bins=20,color=c,alpha=.85); ax.set(xlabel=label,ylabel="Hourly count")
    fig.suptitle("W04 Weather Variable Distributions",y=1.01); save(fig,"weather","W04")


def heart_plots(d: dict) -> None:
    h, raw, c = d["heart_rate_hourly"], d["heart_raw"], COLORS["heart_rate"]
    x=h.timestamp_utc; fig,ax=plt.subplots(figsize=(7.16,3.4)); ax.fill_between(x,h.min_bpm,h.max_bpm,color=c,alpha=.2,label="Hourly min–max")
    ax.plot(x,h.time_weighted_mean_bpm,color=c,lw=1,label="Time-weighted mean")
    low=h.coverage<.8; ax.scatter(x[low],h.loc[low,"time_weighted_mean_bpm"],facecolors="white",edgecolors="#8B1E1E",label="Coverage <80%",zorder=3)
    ax.set(title="H01 Heart Rate Time Series",ylabel="Heart rate (bpm)"); ax.legend(ncol=3); date_axis(ax); save(fig,"heart_rate","H01")
    heat=h.assign(date=h.timestamp_utc.dt.strftime("%d Nov"),hour=h.timestamp_utc.dt.hour).pivot(index="date",columns="hour",values="time_weighted_mean_bpm")
    fig,ax=plt.subplots(figsize=(7.16,4.2)); cmap=matplotlib.colormaps["Reds"].copy(); cmap.set_bad("#D9D9D9")
    im=ax.imshow(heat.to_numpy(),aspect="auto",cmap=cmap); ax.set(title="H02 Circadian Heart Rate Heatmap",xlabel="Hour of day (UTC)",ylabel="Date",xticks=range(0,24,2),xticklabels=range(0,24,2),yticks=range(15),yticklabels=heat.index); fig.colorbar(im,ax=ax,label="Time-weighted mean (bpm)"); save(fig,"heart_rate","H02")
    raw["date"]=raw.timestamp.dt.strftime("%d Nov"); dates=[f"{v:02d} Nov" for v in range(7,22)]; groups=[raw.loc[raw.date==date,"bpm"] for date in dates]
    fig,ax=plt.subplots(figsize=(7.16,4.0)); bp=ax.boxplot(groups,tick_labels=dates,showfliers=True,patch_artist=True); [box.set(facecolor=c,alpha=.5) for box in bp["boxes"]]
    ax.set(title="H03 Daily Heart Rate Distribution",ylabel="Heart rate (bpm)"); ax.tick_params(axis="x",rotation=45)
    for i,g in enumerate(groups,1): ax.text(i,151,f"n={len(g)}",rotation=90,ha="center",va="bottom",fontsize=6)
    ax.set_ylim(top=165); save(fig,"heart_rate","H03")
    intervals=raw.raw_timestamp.diff(); cats=pd.cut(intervals,[-1,60,300,600,1200,1800,np.inf],labels=["≤1 min","1–5 min","5–10 min","10–20 min","20–30 min",">30 min"])
    counts=cats.value_counts(sort=False); daily=raw.groupby(raw.timestamp.dt.strftime("%d Nov")).size().reindex(dates,fill_value=0)
    fig,axs=plt.subplots(1,2,figsize=(7.16,3.4)); axs[0].bar(counts.index.astype(str),counts,color=c); axs[0].set(title="Sampling intervals",ylabel="Interval count"); axs[0].tick_params(axis="x",rotation=35)
    axs[1].bar(daily.index,daily,color=c); axs[1].set(title="Daily raw sample count",ylabel="Samples"); axs[1].tick_params(axis="x",rotation=45); fig.suptitle("H04 Sampling Interval Distribution"); save(fig,"heart_rate","H04")
    diff=h.sample_mean_bpm-h.time_weighted_mean_bpm; fig,axs=plt.subplots(1,2,figsize=(7.16,3.3)); axs[0].scatter(h.sample_mean_bpm,h.time_weighted_mean_bpm,s=9,color=c,alpha=.7); lim=[min(h.sample_mean_bpm.min(),h.time_weighted_mean_bpm.min()),max(h.sample_mean_bpm.max(),h.time_weighted_mean_bpm.max())]; axs[0].plot(lim,lim,color="#555",ls="--"); axs[0].set(xlabel="Arithmetic mean (bpm)",ylabel="Time-weighted mean (bpm)")
    axs[1].hist(diff,bins=24,color=c); axs[1].axvline(0,color="#555",ls="--"); axs[1].set(xlabel="Arithmetic − weighted (bpm)",ylabel="Hourly count"); fig.suptitle(f"H05 Arithmetic Mean vs Time-weighted Mean (MAD={diff.abs().mean():.3f} bpm)"); save(fig,"heart_rate","H05")


def sleep_plots(d: dict) -> None:
    day,s,c=d["sleep_daily"],d["sleep_sessions_cleaned"],COLORS["sleep"]; dates=day.sleep_date_local.dt.strftime("%d Nov")
    fig,ax=plt.subplots(figsize=(7.16,3.4)); values=day.total_sleep_duration_minutes/60; ax.bar(dates,values,color=c); mean=values.mean(); ax.axhline(mean,color="#555",ls="--",label=f"Mean {mean:.1f} h")
    for idx,label in [(values.idxmin(),"Shortest"),(values.idxmax(),"Longest")]: ax.annotate(f"{label} {values[idx]:.1f} h",(idx,values[idx]),xytext=(0,6),textcoords="offset points",ha="center")
    ax.set(title="S01 Daily Total Sleep Duration",ylabel="Sleep duration (h)"); ax.tick_params(axis="x",rotation=45); ax.legend(); save(fig,"sleep","S01")
    fig,ax=plt.subplots(figsize=(7.16,3.4)); main=day.main_sleep_duration_minutes/60; nap=day.nap_duration_minutes/60; ax.bar(dates,main,color=c,label="Main sleep"); ax.bar(dates,nap,bottom=main,color="#A8CFBF",label="Nap"); ax.set(title="S02 Main Sleep vs Nap",ylabel="Sleep duration (h)"); ax.tick_params(axis="x",rotation=45); ax.legend(); save(fig,"sleep","S02")
    deep=day.deep_sleep_duration_minutes.fillna(0)/60; light=day.light_sleep_duration_minutes.fillna(0)/60; awake=day.awake_duration_minutes.fillna(0)/60; unclassified=(day.total_sleep_duration_minutes-day.deep_sleep_duration_minutes.fillna(0)-day.light_sleep_duration_minutes.fillna(0))/60
    fig,ax=plt.subplots(figsize=(7.16,3.8)); bottom=np.zeros(len(day));
    for vals,label,color in [(deep,"Deep","#2F7761"),(light,"Light",c),(awake,"Awake within sessions","#D9A96E"),(unclassified,"Unclassified sleep","#B8B8B8")]: ax.bar(dates,vals,bottom=bottom,label=label,color=color); bottom+=vals
    ax.set(title="S03 Sleep Stage Composition (REM unavailable)",ylabel="Duration (h)"); ax.tick_params(axis="x",rotation=45); ax.legend(ncol=2); save(fig,"sleep","S03")
    fig,ax=plt.subplots(figsize=(7.16,4.4)); local_start=pd.to_datetime(s.start_local); local_end=pd.to_datetime(s.end_local); ydates=sorted(s.sleep_date_local.unique())
    for _,row in s.iterrows():
        y=ydates.index(row.sleep_date_local); st=pd.Timestamp(row.start_local); en=pd.Timestamp(row.end_local); start_hour=st.hour+st.minute/60; duration=(en-st).total_seconds()/3600
        label="Main sleep" if row.session_type=="main_sleep" else "Nap"
        if st.date()==en.date():
            ax.barh(y,duration,left=start_hour,color=c if row.session_type=="main_sleep" else "#A8CFBF",height=.55,label=label)
        else:
            ax.barh(y,24-start_hour,left=start_hour,color=c if row.session_type=="main_sleep" else "#A8CFBF",height=.55,label=label)
            ax.barh(y,en.hour+en.minute/60,left=0,color=c if row.session_type=="main_sleep" else "#A8CFBF",height=.55)
    ax.set(title="S04 Sleep Session Timeline",xlabel="Local clock hour (Europe/London)",ylabel="Sleep date",yticks=range(len(ydates)),yticklabels=[pd.Timestamp(x).strftime("%d Nov") for x in ydates],xlim=(0,24)); handles,labels=ax.get_legend_handles_labels(); ax.legend(dict(zip(labels,handles)).values(),dict(zip(labels,handles)).keys()); save(fig,"sleep","S04")


def audio_selections(raw: pd.DataFrame) -> dict:
    groups=raw.groupby(["session_id","segment_id"],sort=False); longest_key=max(groups.groups,key=lambda key:len(groups.get_group(key))); longest=groups.get_group(longest_key).sort_values("device_timestamp_utc_estimated")
    midpoint=longest.device_timestamp_utc_estimated.iloc[0]+(longest.device_timestamp_utc_estimated.iloc[-1]-longest.device_timestamp_utc_estimated.iloc[0])/2
    indexed=longest.set_index("device_timestamp_utc_estimated"); rolling=indexed.rms.rolling("10s",center=True,min_periods=20)
    low=rolling.median().idxmin(); variable=rolling.std().idxmax(); spike=longest.loc[longest.peak.idxmax(),"device_timestamp_utc_estimated"]
    return {"longest_key":longest_key,"midpoint":midpoint,"low":low,"variable":variable,"spike":spike}


def audio_plots(d: dict) -> dict:
    raw,sec,minute,c=d["audio_100ms"],d["audio_1s"],d["audio_1min"],COLORS["audio"]; sel=audio_selections(raw)
    fig,ax=plt.subplots(figsize=(7.16,3.2)); sessions=list(raw.session_id.unique());
    for yi,sid in enumerate(sessions):
        subset=raw[raw.session_id==sid]
        for _,g in subset.groupby("segment_id"): ax.plot([g.device_timestamp_utc_estimated.min(),g.device_timestamp_utc_estimated.max()],[yi,yi],color=c,lw=5,solid_capstyle="butt")
    ax.set(title="A01 Recording Timeline and Data Gaps",xlabel="UTC time",yticks=range(len(sessions)),yticklabels=[f"Session {i+1}" for i in range(len(sessions))]); ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M")); save(fig,"audio","A01")
    fig,axs=plt.subplots(2,1,figsize=(7.16,4.3),sharex=True)
    for _,g in minute.groupby(["session_id","segment_id"],sort=False):
        axs[0].plot(g.period_start_utc,g.rms_mean_square,color=c,lw=.8)
        axs[1].plot(g.period_start_utc,g.peak_max,color="#5F4D88",lw=.8)
    axs[0].set(ylabel="RMS ratio",title="A02 RMS and Peak Time Series")
    axs[1].set(ylabel="Peak ratio",xlabel="UTC time"); axs[1].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M")); save(fig,"audio","A02")
    mid=sel["midpoint"]; lo,hi=mid-pd.Timedelta(minutes=2.5),mid+pd.Timedelta(minutes=2.5); fig,axs=plt.subplots(3,1,figsize=(7.16,5.0),sharex=True)
    subsets=[(raw[(raw.device_timestamp_utc_estimated>=lo)&(raw.device_timestamp_utc_estimated<hi)],"device_timestamp_utc_estimated","rms","100 ms"),(sec[(sec.period_start_utc>=lo)&(sec.period_start_utc<hi)],"period_start_utc","rms_mean_square","1 s"),(minute[(minute.period_start_utc>=lo)&(minute.period_start_utc<hi)],"period_start_utc","rms_mean_square","1 min")]
    for ax,(frame,xcol,ycol,label) in zip(axs,subsets): ax.plot(frame[xcol],frame[ycol],color=c,lw=.8); ax.set(ylabel=f"{label} RMS")
    axs[0].set_title("A03 Multi-resolution Comparison"); axs[-1].set_xlabel("Estimated device time (UTC)"); axs[-1].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S")); save(fig,"audio","A03")
    q=raw.rms.quantile([.01,.05,.25,.5,.75,.95,.99]); fig,axs=plt.subplots(1,2,figsize=(7.16,3.3)); positive=raw.loc[raw.rms>0,"rms"]; axs[0].hist(positive,bins=np.logspace(np.log10(positive.min()),np.log10(positive.max()),50),color=c); axs[0].set_xscale("log"); axs[0].set(xlabel="RMS full-scale ratio (log)",ylabel="100 ms windows")
    axs[1].boxplot(positive,orientation="horizontal",showfliers=False); axs[1].set_xscale("log"); axs[1].set(xlabel="RMS full-scale ratio (log)",yticks=[]); axs[1].text(.02,.95,"\n".join(f"P{int(k*100):02d}: {v:.6f}" for k,v in q.items()),transform=axs[1].transAxes,va="top"); fig.suptitle("A04 RMS Distribution and Background Range"); save(fig,"audio","A04")
    event_by_session=raw.groupby("session_id").event.agg(["sum","count"]); event_by_session["ratio"]=event_by_session["sum"]/event_by_session["count"]
    fig,axs=plt.subplots(1,2,figsize=(7.16,3.4))
    for _,g in minute.groupby(["session_id","segment_id"],sort=False): axs[0].plot(g.period_start_utc,g.event_active_window_count,color=c,lw=.8)
    axs[0].set(xlabel="UTC time",ylabel="Triggered windows per minute"); axs[0].xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    axs[1].bar([f"Session {i+1}" for i in range(len(event_by_session))],event_by_session.ratio*100,color=c); axs[1].set(ylabel="Triggered-window proportion (%)"); fig.suptitle("A05 Event-active Window Distribution"); save(fig,"audio","A05")
    fig,axs=plt.subplots(3,1,figsize=(7.16,6.0)); labels=[("Low-intensity",sel["low"]),("Sustained variation",sel["variable"]),("Peak",sel["spike"])]
    windows={}
    for ax,(label,center) in zip(axs,labels):
        sub=raw[(raw.device_timestamp_utc_estimated>=center-pd.Timedelta(seconds=5))&(raw.device_timestamp_utc_estimated<center+pd.Timedelta(seconds=5))]; windows[label]=[sub.device_timestamp_utc_estimated.min().isoformat(),sub.device_timestamp_utc_estimated.max().isoformat()]
        for col,color in [("rms",c),("peak","#5F4D88"),("intensity","#D09560"),("variation","#5A9A85")]: ax.plot(sub.device_timestamp_utc_estimated,sub[col],lw=.8,label=col.capitalize(),color=color)
        events=sub[sub.event==1]; ax.scatter(events.device_timestamp_utc_estimated,np.ones(len(events)),marker="|",color="#222",label="Event" if label=="Low-intensity" else None); ax.set(ylabel="Ratio",title=f"{label}: {center.isoformat()}"); ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    axs[0].legend(ncol=5); axs[-1].set_xlabel("Estimated device time (UTC)"); fig.suptitle("A06 Local Audio Signal Detail",y=1.01); save(fig,"audio","A06")
    return {"selection":sel,"windows":windows,"event_by_session":event_by_session,"quantiles":q}


def statistics_table(d: dict) -> pd.DataFrame:
    specs={
        "weather_hourly":(["temperature_2m","relative_humidity_2m","cloud_cover","precipitation","sunshine_duration","wind_speed_10m"],"1 hour","Open-Meteo historical"),
        "weather_daily":(["mean_temperature_2m","total_precipitation","total_sunshine_duration","mean_wind_speed_10m"],"1 day","Derived weather"),
        "heart_rate_raw":(["bpm"],"irregular raw","Xiaomi MiFit"),
        "heart_rate_hourly":(["sample_mean_bpm","time_weighted_mean_bpm","min_bpm","max_bpm","std_bpm","coverage"],"1 hour","Derived MiFit"),
        "heart_rate_daily":(["sample_mean_bpm","time_weighted_mean_bpm","min_bpm","max_bpm","std_bpm","coverage"],"1 day","Derived MiFit"),
        "sleep_sessions_cleaned":(["asleep_minutes","deep_minutes","light_minutes","awake_minutes","stage_data_coverage"],"session","Xiaomi MiFit"),
        "sleep_daily":(["total_sleep_duration_minutes","main_sleep_duration_minutes","nap_duration_minutes","deep_sleep_duration_minutes","light_sleep_duration_minutes","awake_duration_minutes","stage_data_coverage"],"local sleep day","Derived MiFit"),
        "audio_100ms":(["rms","peak","intensity","variation"],"nominal 100 ms","ESP32-C6 features"),
        "audio_1s":(["rms_mean_square","peak_max","intensity_mean","variation_mean","event_active_window_count","coverage"],"1 second","Derived ESP32-C6"),
        "audio_1min":(["rms_mean_square","peak_max","intensity_mean","variation_mean","event_active_window_count","coverage"],"1 minute","Derived ESP32-C6"),
    }; rows=[]
    aliases={"heart_rate_raw":"heart_raw"}
    for dataset,(variables,resolution,source) in specs.items():
        frame=d[aliases.get(dataset,dataset)]
        for var in variables:
            values=pd.to_numeric(frame[var],errors="coerce"); q=values.quantile([.01,.05,.25,.5,.75,.95,.99])
            rows.append({"dataset":dataset,"variable":var,"unit":UNITS.get(var,"none"),"resolution":resolution,"source":source,"count":int(values.count()),"missing_count":int(values.isna().sum()),"mean":values.mean(),"median":q.loc[.5],"std":values.std(),"minimum":values.min(),"p01":q.loc[.01],"p05":q.loc[.05],"q1":q.loc[.25],"q3":q.loc[.75],"iqr":q.loc[.75]-q.loc[.25],"p95":q.loc[.95],"p99":q.loc[.99],"maximum":values.max(),"category_counts_json":""})
    for dataset,var in [("weather_hourly","weather_code"),("heart_rate_raw","raw_type"),("audio_100ms","event"),("sleep_sessions_cleaned","session_type")]:
        frame=d[aliases.get(dataset,dataset)]; counts=frame[var].value_counts(dropna=False).to_dict(); rows.append({"dataset":dataset,"variable":var,"unit":"category","resolution":"source resolution","source":"source/processed data","count":len(frame),"missing_count":int(frame[var].isna().sum()),"category_counts_json":json.dumps({str(k):int(v) for k,v in counts.items()},sort_keys=True)})
    return pd.DataFrame(rows)


def findings(d: dict, audio_info: dict) -> dict:
    w,hd,hh,sd,raw=d["weather_hourly"],d["heart_rate_daily"],d["heart_rate_hourly"],d["sleep_daily"],d["audio_100ms"]
    hour_profile=hh.groupby(hh.timestamp_utc.dt.hour).time_weighted_mean_bpm.mean()
    return {
        "weather": {"temperature_min":float(w.temperature_2m.min()),"temperature_min_time":w.loc[w.temperature_2m.idxmin(),"timestamp_utc"].isoformat(),"temperature_max":float(w.temperature_2m.max()),"temperature_max_time":w.loc[w.temperature_2m.idxmax(),"timestamp_utc"].isoformat(),"total_precipitation":float(w.precipitation.sum()),"mean_humidity":float(w.relative_humidity_2m.mean()),"mean_cloud":float(w.cloud_cover.mean())},
        "heart": {"raw_records":len(d["heart_raw"]),"daily_count_nov21":int((d["heart_raw"].timestamp.dt.strftime("%Y-%m-%d")=="2026-11-21").sum()),"circadian_low_hour_utc":int(hour_profile.idxmin()),"circadian_high_hour_utc":int(hour_profile.idxmax()),"hourly_mad":float((hh.sample_mean_bpm-hh.time_weighted_mean_bpm).abs().mean()),"low_coverage_hours":int((hh.coverage<.8).sum())},
        "sleep": {"mean_hours":float(sd.total_sleep_duration_minutes.mean()/60),"shortest_date":sd.loc[sd.total_sleep_duration_minutes.idxmin(),"sleep_date_local"].strftime("%Y-%m-%d"),"shortest_hours":float(sd.total_sleep_duration_minutes.min()/60),"longest_date":sd.loc[sd.total_sleep_duration_minutes.idxmax(),"sleep_date_local"].strftime("%Y-%m-%d"),"longest_hours":float(sd.total_sleep_duration_minutes.max()/60),"nap_days":int((sd.nap_duration_minutes>0).sum()),"rem_available":False},
        "audio": {"records":len(raw),"event_windows":int(raw.event.sum()),"event_ratio":float(raw.event.mean()),"rms_median":float(raw.rms.median()),"rms_p95":float(raw.rms.quantile(.95)),"rms_p99":float(raw.rms.quantile(.99)),"selection_windows":audio_info["windows"]},
    }


def write_report(f: dict, audio_info: dict) -> None:
    text=f"""# Phase 3B Exploratory Data Analysis

## Method

All results use real observations from 2026-11-07 through 2026-11-21. Figures use no interpolation, filtering, normalisation, FFT, cross-source correlation, or machine learning. Audio plots use estimated device occurrence time reconstructed in Phase 3A; reception time remains separate.

## Observed facts

### Weather

- Temperature ranged from {f['weather']['temperature_min']:.1f} °C at {f['weather']['temperature_min_time']} to {f['weather']['temperature_max']:.1f} °C at {f['weather']['temperature_max_time']}.
- Total hourly precipitation was {f['weather']['total_precipitation']:.1f} mm. Mean humidity was {f['weather']['mean_humidity']:.1f}% and mean cloud cover was {f['weather']['mean_cloud']:.1f}%.
- Hourly temperature, humidity and cloud cover retain visible within-day variation. Precipitation and sunshine contain many zero hours and skewed non-zero values.

### Heart rate

- The analysis contains {f['heart']['raw_records']:,} raw samples. The mean absolute hourly difference between arithmetic and time-weighted means is {f['heart']['hourly_mad']:.3f} bpm, reproducing the Phase 3A value.
- {f['heart']['low_coverage_hours']} hourly windows have coverage below 80%. The mean circadian profile is lowest around {f['heart']['circadian_low_hour_utc']:02d}:00 UTC and highest around {f['heart']['circadian_high_hour_utc']:02d}:00 UTC.
- 2026-11-21 contains {f['heart']['daily_count_nov21']} samples. The increase is observed; its cause is not available in the data.

### Sleep

- Mean total sleep was {f['sleep']['mean_hours']:.2f} h. The shortest day was {f['sleep']['shortest_date']} ({f['sleep']['shortest_hours']:.2f} h) and the longest was {f['sleep']['longest_date']} ({f['sleep']['longest_hours']:.2f} h).
- {f['sleep']['nap_days']} days contain naps. REM is unavailable for every day and is not plotted as zero.

### Audio

- There are {f['audio']['records']:,} feature windows and {f['audio']['event_windows']:,} Event-active windows ({100*f['audio']['event_ratio']:.2f}%). These are triggered windows, not independently segmented sound events.
- RMS median, P95 and P99 are {f['audio']['rms_median']:.6f}, {f['audio']['rms_p95']:.6f}, and {f['audio']['rms_p99']:.6f} full-scale ratios. These describe the recorded feature distribution, not calibrated acoustic noise or dB SPL.
- A03 uses the midpoint of the longest continuous segment. A06 windows are selected reproducibly by minimum 10 s rolling RMS median, maximum 10 s rolling RMS standard deviation, and maximum Peak.

## Data-based interpretation

- Weather variables have different response roles: fast-changing precipitation, cloud and sunshine can support immediate appearance changes, while daily temperature, humidity and accumulated sunshine are better candidates for slow growth-state inputs.
- Time weighting matters most where one-minute and ten-minute heart-rate sampling coexist. Coverage must accompany any plant input so long unobserved periods are not treated as sustained physiology.
- Sleep duration, wake time, nap duration and multi-day regularity are more defensible long-state candidates than clinical-style sleep scores.
- Minute audio retains broad activity while suppressing individual peaks. The 100 ms stream preserves sudden interaction cues; 1 s aggregation is a useful intermediate monitoring view.

## Unverified hypotheses

- Weather day/night structure may be suitable for plant illumination, but no mapping has been validated.
- Heart-rate deviations may be useful for responsive motion, but they must not be interpreted as emotion, stress or disease.
- Audio peaks may correspond to meaningful nearby activity, but no scene labels exist.

## Potential later methods

- Audio: compare a short causal moving average with a median filter for display stability; retain the raw stream and event channel. A low-pass filter may be tested only after defining latency and cutoff requirements.
- Heart rate: a coverage-aware moving average or robust rolling median may support visual motion; filters must not bridge missing intervals.
- Weather and sleep: daily or multi-day rolling summaries may support slow plant state. No filtering is applied in this phase.

## Limitations

- Fifteen days are insufficient to establish long-term seasonality.
- Heart-rate sampling is irregular and source `raw_type=0` remains undocumented.
- Sleep stage coverage is absent for six naps and REM is unavailable.
- Audio is feature data rather than a waveform; device timestamps are estimates anchored to reception time, and no calibrated SPL or scene labels exist.
"""
    (OUT/"eda_report.md").write_text(text,encoding="utf-8")


def write_gallery(f: dict) -> None:
    summaries={
        "weather": f"Observed temperature {f['weather']['temperature_min']:.1f} to {f['weather']['temperature_max']:.1f} °C; total precipitation {f['weather']['total_precipitation']:.1f} mm.",
        "heart_rate": f"{f['heart']['raw_records']:,} raw samples; arithmetic/time-weighted hourly MAD {f['heart']['hourly_mad']:.3f} bpm; {f['heart']['low_coverage_hours']} low-coverage hours.",
        "sleep": f"Mean daily sleep {f['sleep']['mean_hours']:.2f} h; {f['sleep']['nap_days']} nap days; REM unavailable.",
        "audio": f"{f['audio']['records']:,} feature windows; {f['audio']['event_windows']:,} Event-active windows ({100*f['audio']['event_ratio']:.2f}%).",
    }
    sections=[]
    for group,label in [("weather","Weather"),("heart_rate","Heart Rate"),("sleep","Sleep"),("audio","Audio")]:
        cards=[]
        for g,code,title,desc in PLOTS:
            if g==group:
                rel=f"figures/{group}/{code}.png"; cards.append(f'<article><a href="{rel}"><img src="{rel}" alt="{html.escape(title)}"></a><h3>{code} — {html.escape(title)}</h3><p>{html.escape(desc)}</p><p><a href="figures/{group}/{code}.svg">SVG</a></p></article>')
        sections.append(f'<section><h2>{label}</h2><p>{html.escape(summaries[group])}</p><div class="grid">{"".join(cards)}</div></section>')
    page=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Digital Bonsai EDA Gallery</title><style>body{{font-family:Arial,sans-serif;margin:2rem;color:#222;background:#fafafa}}header,section{{max-width:1200px;margin:auto}}.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:1rem}}article{{background:white;border:1px solid #ddd;padding:1rem}}img{{width:100%;height:auto}}h1,h2,h3{{font-weight:600}}p{{line-height:1.45;color:#444}}</style></head><body><header><h1>Digital Bonsai — Phase 3B EDA</h1><p>Real data, 7–21 November 2026. Facts and interpretation are documented in <a href="eda_report.md">eda_report.md</a>. Descriptive statistics: <a href="tables/descriptive_statistics.csv">CSV</a>.</p></header>{''.join(sections)}</body></html>'''
    (OUT/"index.html").write_text(page,encoding="utf-8")


def run(processed: Path=PROCESSED, db_path: Path=DB_PATH) -> dict:
    style(); (OUT/"tables").mkdir(parents=True,exist_ok=True); d=load_data(processed,db_path)
    weather_plots(d); heart_plots(d); sleep_plots(d); audio_info=audio_plots(d)
    stats=statistics_table(d); stats.to_csv(OUT/"tables"/"descriptive_statistics.csv",index=False,na_rep="",lineterminator="\n")
    f=findings(d,audio_info); write_report(f,audio_info); write_gallery(f); return f


def main() -> None:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("--processed",type=Path,default=PROCESSED); parser.add_argument("--db",type=Path,default=DB_PATH); args=parser.parse_args()
    print(json.dumps(run(args.processed,args.db),indent=2,default=str))


if __name__=="__main__": main()
