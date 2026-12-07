"""Collect and summarise timestamped ESP32 end-to-end latency trials.

`mark` records manually observed stage timestamps. `summarise` calculates stage
and total distributions. It does not pretend a host timestamp is physical display time.
"""
from __future__ import annotations
import argparse,csv,json,time
from pathlib import Path
import numpy as np,pandas as pd

STAGES=["stimulus","esp32_capture","host_receive","feature_end","inference_end","api_response","frame_encoded","esp32_frame_receive","display_visible"]

def mark(path,trial,stage):
    if stage not in STAGES: raise ValueError(stage)
    path.parent.mkdir(parents=True,exist_ok=True);new=not path.exists()
    with path.open("a",newline="",encoding="utf-8") as f:
        w=csv.writer(f)
        if new:w.writerow(["trial","stage","monotonic_ns","wall_time_ns","manual"])
        w.writerow([trial,stage,time.perf_counter_ns(),time.time_ns(),stage in {"stimulus","display_visible"}])
    print(f"marked trial={trial} stage={stage}")

def summarise(path,out):
    raw=pd.read_csv(path);wide=raw.pivot(index="trial",columns="stage",values="monotonic_ns")/1e6;rows=[]
    pairs=list(zip(STAGES[:-1],STAGES[1:]))+[("stimulus","display_visible")]
    for a,b in pairs:
        if a not in wide or b not in wide:continue
        v=(wide[b]-wide[a]).dropna();
        if len(v):rows.append({"from":a,"to":b,"n":len(v),"mean_ms":v.mean(),"median_ms":v.median(),"std_ms":v.std(ddof=1),"p95_ms":v.quantile(.95),"min_ms":v.min(),"max_ms":v.max()})
    result=pd.DataFrame(rows);out.mkdir(parents=True,exist_ok=True);raw.to_csv(out/"raw_markers.csv",index=False);wide.to_csv(out/"trial_timestamps_ms.csv");result.to_csv(out/"latency_summary.csv",index=False);print(result.to_string(index=False))

if __name__=="__main__":
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest="command",required=True);m=sub.add_parser("mark");m.add_argument("--file",type=Path,required=True);m.add_argument("--trial",type=int,required=True);m.add_argument("--stage",choices=STAGES,required=True);s=sub.add_parser("summarise");s.add_argument("--file",type=Path,required=True);s.add_argument("--out",type=Path,required=True);a=p.parse_args();mark(a.file,a.trial,a.stage) if a.command=="mark" else summarise(a.file,a.out)
