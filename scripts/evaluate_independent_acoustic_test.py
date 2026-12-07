"""Locked evaluation of 100 independent acoustic WAV samples.

This script never trains a model and never adjusts its rejection threshold.
It reads the already frozen package in models/acoustic/trained_model.joblib.
"""
from __future__ import annotations
import argparse, json, sys, wave
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import accuracy_score, balanced_accuracy_score, confusion_matrix, precision_recall_fscore_support

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.acoustic_analysis import window_features

LABELS={"C01":"Respiratory Sounds","C02":"Laughter","C03":"Vocal & Musical Sounds","C04":"Typing","C05":"Unknown / No activity"}

def read_wav(path, expected_rate):
    with wave.open(str(path),"rb") as w:
        if w.getnchannels()!=1 or w.getsampwidth()!=2 or w.getframerate()!=expected_rate:
            raise ValueError(f"{path}: require mono 16-bit PCM {expected_rate} Hz")
        x=np.frombuffer(w.readframes(w.getnframes()),dtype="<i2").astype(float)/32768
    return x-x.mean()

def evaluate(root:Path, model_path:Path, out:Path):
    package=joblib.load(model_path); model=package["model"]; order=package["feature_order"]; med=package["feature_medians"]
    threshold=float(package["confidence_threshold"]); rows=[]
    for code,name in LABELS.items():
        files=sorted((root/code).glob("*.wav"))
        if len(files)!=20: raise ValueError(f"{code}: expected exactly 20 WAV files, found {len(files)}")
        for path in files:
            x=read_wav(path,package["sample_rate"]); record={"x":x,"rate":package["sample_rate"],"main":name,"sub":name,"path":path}
            windows=window_features(record,package["window_seconds"],package["stride_seconds"])
            if not windows: raise ValueError(f"{path}: too short for one locked 2 s window")
            matrix=np.array([[r[c] if np.isfinite(r[c]) else med[c] for c in order] for r in windows])
            probabilities=model.predict_proba(matrix); mean=probabilities.mean(0); winner=int(np.argmax(mean)); confidence=float(mean[winner]); class_id=str(model.classes_[winner])
            predicted=class_id if confidence>=threshold else "C05"
            rows.append({"file":str(path.relative_to(root)),"true_id":code,"predicted_id":predicted,"true_class":name,"predicted_class":LABELS[predicted],"confidence":confidence,"windows":len(windows),"locked_threshold":threshold})
    out.mkdir(parents=True,exist_ok=True); frame=pd.DataFrame(rows);frame.to_csv(out/"sample_predictions.csv",index=False)
    labels=list(LABELS);cm=confusion_matrix(frame.true_id,frame.predicted_id,labels=labels);pd.DataFrame(cm,index=labels,columns=labels).to_csv(out/"confusion_matrix.csv")
    precision,recall,f1,support=precision_recall_fscore_support(frame.true_id,frame.predicted_id,labels=labels,zero_division=0)
    per=pd.DataFrame({"class_id":labels,"class_name":[LABELS[x] for x in labels],"precision":precision,"recall":recall,"f1":f1,"support":support});per.to_csv(out/"per_class_metrics.csv",index=False)
    summary={"samples":len(frame),"accuracy":accuracy_score(frame.true_id,frame.predicted_id),"balanced_accuracy":balanced_accuracy_score(frame.true_id,frame.predicted_id),"macro_f1":float(f1.mean()),"weighted_f1":float(np.average(f1,weights=support)),"locked_model":str(model_path),"locked_threshold":threshold}
    (out/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf-8");print(json.dumps(summary,indent=2))

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--data",type=Path,default=ROOT/"data/acoustic/independent_test");p.add_argument("--model",type=Path,default=ROOT/"models/acoustic/trained_model.joblib");p.add_argument("--out",type=Path,default=ROOT/"analysis/report_evidence/experiments/experiment_01/independent_results");a=p.parse_args();evaluate(a.data,a.model,a.out)
