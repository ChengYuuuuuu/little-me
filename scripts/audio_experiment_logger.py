"""Interactive UTC label logger for the controlled ESP32 audio experiment."""
from __future__ import annotations
import argparse, csv
from datetime import datetime, timezone
from pathlib import Path

def now(): return datetime.now(timezone.utc).isoformat().replace("+00:00","Z")
def main():
    p=argparse.ArgumentParser(); p.add_argument("--output",type=Path,default=Path("data/experiment/audio_labels.csv")); a=p.parse_args(); a.output.parent.mkdir(parents=True,exist_ok=True)
    exists=a.output.exists(); scene=None
    with a.output.open("a",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=["timestamp_utc","record_type","label","notes"])
        if not exists: w.writeheader()
        print("Commands: s <label> start scene; x end scene; e [note] mark discrete event; q quit")
        while True:
            cmd=input("> ").strip(); ts=now()
            if cmd=="q": break
            if cmd.startswith("s "): scene=cmd[2:].strip(); w.writerow({"timestamp_utc":ts,"record_type":"scene_start","label":scene,"notes":""})
            elif cmd=="x" and scene: w.writerow({"timestamp_utc":ts,"record_type":"scene_end","label":scene,"notes":""}); scene=None
            elif cmd.startswith("e"): w.writerow({"timestamp_utc":ts,"record_type":"discrete_event","label":"manual_event","notes":cmd[1:].strip()})
            else: print("Invalid command")
            f.flush()
if __name__=="__main__": main()
