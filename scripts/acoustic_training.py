"""Train and evaluate the local four-class acoustic prototype.

This is explicitly a within-recording evaluation. Each source recording is split
by time before overlapping windows are created, preventing boundary leakage.
"""
from __future__ import annotations

import json, math, pickle, sys, time, wave
from pathlib import Path

import joblib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix,
    precision_recall_fscore_support, precision_score, recall_score, f1_score)
from sklearn.tree import DecisionTreeClassifier

ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.acoustic_analysis import DATA, LABELS, load_wav, segment_states, window_features

OUT=ROOT/"analysis"/"acoustic_ml"; MODELS=ROOT/"models"/"acoustic"
CLASS_IDS={"Respiratory Sounds":"C01","Laughter":"C02","Vocal & Musical Sounds":"C03","Typing":"C04"}
CLASS_ORDER=list(CLASS_IDS)
BASIC=["rms","peak","crest_factor","envelope_variation"]
TEMPORAL=["active_time_ratio","peak_count","rise_time","inter_peak_interval","autocorrelation_lag1"]
SPECTRAL=["zcr","spectral_centroid_hz","spectral_bandwidth_hz","spectral_rolloff_85_hz",
          "band_0_250","band_250_500","band_500_1000","band_1000_2000","band_2000_4000","band_4000_8000"]+[f"mfcc_{i}" for i in range(1,14)]
FEATURE_SETS={"basic":BASIC,"basic_temporal":BASIC+TEMPORAL,"all":BASIC+TEMPORAL+SPECTRAL}
COLORS={"C01":"#D55E00","C02":"#E69F00","C03":"#0072B2","C04":"#009E73"}

def preprocess(x:np.ndarray, mode:str, safe_peak:float|None=None)->tuple[np.ndarray,float]:
    y=x.astype(np.float64,copy=True)-float(np.mean(x))
    if mode.startswith("gain_"):
        requested=float(mode.split("_")[1]); peak=max(float(np.max(np.abs(y))),1e-12)
        safe=20*np.log10(0.95/peak); applied=min(requested,safe if safe_peak is None else safe_peak)
        y*=10**(applied/20); return y,float(applied)
    if mode=="normalise":
        peak=max(float(np.max(np.abs(y))),1e-12); return y*(0.95/peak),float(20*np.log10(0.95/peak))
    return y,0.0

def make_record(path:Path,x:np.ndarray,rate:int)->dict:
    main,sub=LABELS[path.stem.lower()]
    return {"x":x,"rate":rate,"main":main,"sub":sub,"path":path}

def split_windows(mode="raw", seconds=2.0, stride=1.0)->pd.DataFrame:
    rows=[]
    for path in sorted((DATA/"recordings").glob("*.wav")):
        rate,_,_,x=load_wav(path); n=len(x); boundaries=(0,int(.6*n),int(.8*n),n)
        for split,(a,b) in zip(("train","validation","test"),zip(boundaries[:-1],boundaries[1:])):
            y,gain=preprocess(x[a:b],mode)
            record=make_record(path,y,rate)
            for row in window_features(record,seconds,stride):
                row.update({"split":split,"source_start_seconds":a/rate+row["window_start_seconds"],
                            "preprocessing":mode,"applied_gain_db":gain,"class_id":CLASS_IDS[row["main_class"]]})
                rows.append(row)
    return pd.DataFrame(rows)

def fit_matrix(train:pd.DataFrame, other:pd.DataFrame, columns:list[str]):
    med=train[columns].replace([np.inf,-np.inf],np.nan).median().fillna(0)
    return train[columns].replace([np.inf,-np.inf],np.nan).fillna(med).to_numpy(), other[columns].replace([np.inf,-np.inf],np.nan).fillna(med).to_numpy(),med

class CentroidRules:
    """Transparent nearest-standardised-centroid rule baseline."""
    def fit(self,x,y):
        self.mean=x.mean(0); self.scale=x.std(0); self.scale[self.scale==0]=1; self.classes_=np.unique(y)
        z=(x-self.mean)/self.scale; self.centroids={c:z[y==c].mean(0) for c in self.classes_}; return self
    def predict_proba(self,x):
        z=(x-self.mean)/self.scale; d=np.stack([np.linalg.norm(z-self.centroids[c],axis=1) for c in self.classes_],1)
        inv=np.exp(-(d-d.min(1,keepdims=True))); return inv/inv.sum(1,keepdims=True)
    def predict(self,x): return self.classes_[np.argmax(self.predict_proba(x),axis=1)]

def metrics(model,x,y,experiment,split,train_s=0,extract_ms=0,model_bytes=0):
    start=time.perf_counter(); p=model.predict(x); latency=(time.perf_counter()-start)*1000/max(len(x),1)
    scores=model.predict_proba(x) if hasattr(model,"predict_proba") else None
    row={"experiment":experiment,"split":split,"accuracy":accuracy_score(y,p),"balanced_accuracy":balanced_accuracy_score(y,p),
         "macro_precision":precision_score(y,p,average="macro",zero_division=0),"macro_recall":recall_score(y,p,average="macro",zero_division=0),
         "macro_f1":f1_score(y,p,average="macro",zero_division=0),"support":len(y),"training_time_seconds":train_s,
         "feature_extraction_ms_per_window":extract_ms,"inference_latency_ms_per_window":latency,"model_size_bytes":model_bytes}
    return row,p,scores

def save_figure(fig,name):
    fig.tight_layout(); fig.savefig(OUT/"figures"/f"{name}.png",dpi=300,bbox_inches="tight"); fig.savefig(OUT/"figures"/f"{name}.svg",bbox_inches="tight"); plt.close(fig)

def run():
    for p in (OUT/"figures",OUT/"tables",OUT/"audio_examples",MODELS): p.mkdir(parents=True,exist_ok=True)
    preprocessing=[]; datasets={}
    for mode in ("raw","gain_20","gain_30","gain_40","normalise"):
        t=time.perf_counter(); df=split_windows(mode); elapsed=(time.perf_counter()-t)*1000/len(df); datasets[mode]=df
        for file,g in df.groupby("file"):
            peak=float(g.peak.max()); rms=float(g.rms.mean()); floor=float(g.rms.quantile(.1));
            preprocessing.append({"method":mode,"file":file,"applied_gain_db":g.applied_gain_db.iloc[0],"peak":peak,"mean_rms":rms,
              "clipping_risk_ratio":float(peak>=1),"noise_floor_proxy":floor,"dynamic_range_db":20*np.log10((g.rms.quantile(.95)+1e-12)/(floor+1e-12)),"feature_extraction_ms_per_window":elapsed})
    prep=pd.DataFrame(preprocessing); prep.to_csv(OUT/"tables"/"preprocessing_comparison.csv",index=False)
    # Short local playback examples; source WAVs remain untouched.
    for path in sorted((DATA/"recordings").glob("*.wav")):
        rate,_,_,x=load_wav(path); excerpt=x[:5*rate]
        for suffix,signal in (("raw",excerpt),("gain20_demo",preprocess(excerpt,"gain_20")[0])):
            pcm=np.round(np.clip(signal,-1,32767/32768)*32768).astype("<i2")
            with wave.open(str(OUT/"audio_examples"/f"{path.stem}_{suffix}.wav"),"wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(pcm.tobytes())
    # Select preprocessing using validation RF/all only. Test is untouched here.
    prep_scores=[]
    for mode,df in datasets.items():
        tr,va=df[df.split=="train"],df[df.split=="validation"]; xt,xv,med=fit_matrix(tr,va,FEATURE_SETS["all"])
        m=RandomForestClassifier(n_estimators=120,max_depth=8,min_samples_leaf=2,class_weight="balanced",random_state=42,n_jobs=-1).fit(xt,tr.class_id)
        prep_scores.append({"method":mode,"validation_macro_f1":f1_score(va.class_id,m.predict(xv),average="macro",zero_division=0),"validation_balanced_accuracy":balanced_accuracy_score(va.class_id,m.predict(xv))})
    prep_score=pd.DataFrame(prep_scores).sort_values(["validation_macro_f1","validation_balanced_accuracy"],ascending=False)
    # Prefer the least transformative method within numerical ties.
    best_score=prep_score.validation_macro_f1.max(); selected=next(m for m in ("raw","gain_20","gain_30","gain_40","normalise") if prep_score.loc[prep_score.method==m,"validation_macro_f1"].iloc[0]>=best_score-1e-9)
    prep_score.to_csv(OUT/"tables"/"preprocessing_validation.csv",index=False)
    df=datasets[selected]; df.to_csv(OUT/"tables"/"dataset_split.csv",index=False)
    experiments=[("E0","rules","basic_temporal"),("E1","rf","basic"),("E2","rf","basic_temporal"),("E3","rf","all"),("E4","tree","all")]
    rows=[]; predictions=[]; fitted={}
    for eid,kind,fset in experiments:
        cols=FEATURE_SETS[fset]; tr=df[df.split=="train"]; va=df[df.split=="validation"]
        xt,xv,med=fit_matrix(tr,va,cols); y=tr.class_id.to_numpy(); start=time.perf_counter()
        if kind=="rules": model=CentroidRules().fit(xt,y)
        elif kind=="rf": model=RandomForestClassifier(n_estimators=120,max_depth=8,min_samples_leaf=2,class_weight="balanced",random_state=42,n_jobs=-1).fit(xt,y)
        else: model=DecisionTreeClassifier(max_depth=6,min_samples_leaf=2,class_weight="balanced",random_state=42).fit(xt,y)
        train_s=time.perf_counter()-start; size=len(pickle.dumps(model)); row,p,score=metrics(model,xv,va.class_id,eid,"validation",train_s,prep[prep.method==selected].feature_extraction_ms_per_window.mean(),size)
        row.update({"model":kind,"feature_set":fset,"feature_count":len(cols),"preprocessing":selected}); rows.append(row); fitted[eid]=(model,med,cols)
        for i,(idx,r) in enumerate(va.reset_index(drop=True).iterrows()): predictions.append({"experiment":eid,"split":"validation","file":r.file,"time_seconds":r.source_start_seconds,"true_class":r.class_id,"predicted_class":p[i],"confidence":float(score[i].max()) if score is not None else np.nan})
    val=pd.DataFrame(rows)
    # Selection is based only on validation, with latency/size tie-breaking.
    eligible=val.sort_values(["macro_f1","balanced_accuracy","inference_latency_ms_per_window","model_size_bytes"],ascending=[False,False,True,True])
    selected_eid=eligible.iloc[0].experiment; selected_kind=eligible.iloc[0].model; selected_fset=eligible.iloc[0].feature_set
    # Locked final test: refit on train+validation, fit imputation there only.
    cols=FEATURE_SETS[selected_fset]; tv=df[df.split.isin(["train","validation"])]; te=df[df.split=="test"]; xt,xte,med=fit_matrix(tv,te,cols); start=time.perf_counter()
    if selected_kind=="rules": final=CentroidRules().fit(xt,tv.class_id.to_numpy())
    elif selected_kind=="rf": final=RandomForestClassifier(n_estimators=120,max_depth=8,min_samples_leaf=2,class_weight="balanced",random_state=42,n_jobs=-1).fit(xt,tv.class_id)
    else: final=DecisionTreeClassifier(max_depth=6,min_samples_leaf=2,class_weight="balanced",random_state=42).fit(xt,tv.class_id)
    train_s=time.perf_counter()-start; model_bytes=len(pickle.dumps(final)); testrow,ptest,stest=metrics(final,xte,te.class_id,selected_eid,"test",train_s,prep[prep.method==selected].feature_extraction_ms_per_window.mean(),model_bytes)
    testrow.update({"model":selected_kind,"feature_set":selected_fset,"feature_count":len(cols),"preprocessing":selected}); results=pd.concat([val,pd.DataFrame([testrow])],ignore_index=True); results.to_csv(OUT/"tables"/"model_comparison.csv",index=False)
    for i,(_,r) in enumerate(te.reset_index(drop=True).iterrows()): predictions.append({"experiment":selected_eid,"split":"test","file":r.file,"time_seconds":r.source_start_seconds,"true_class":r.class_id,"predicted_class":ptest[i],"confidence":float(stest[i].max())})
    pred=pd.DataFrame(predictions); pred.to_csv(OUT/"tables"/"prediction_timeline.csv",index=False)
    # Per-class metrics and failures on locked test.
    pr,re,f1,su=precision_recall_fscore_support(te.class_id,ptest,labels=list(CLASS_IDS.values()),zero_division=0)
    pc=pd.DataFrame({"class_id":list(CLASS_IDS.values()),"class_name":CLASS_ORDER,"precision":pr,"recall":re,"f1":f1,"support":su}); pc.to_csv(OUT/"tables"/"per_class_metrics.csv",index=False)
    failures=pred[(pred.split=="test")&(pred.true_class!=pred.predicted_class)].copy(); failures["interpretation"]="within-recording window error; inspect event content and boundary"; failures.to_csv(OUT/"tables"/"failure_analysis.csv",index=False)
    val[val.experiment.isin(["E1","E2","E3"])].to_csv(OUT/"tables"/"feature_ablation.csv",index=False)
    results[["experiment","split","training_time_seconds","feature_extraction_ms_per_window","inference_latency_ms_per_window","model_size_bytes"]].to_csv(OUT/"tables"/"inference_performance.csv",index=False)
    # Provisional rejection threshold: 10th percentile of correct validation confidence, bounded conservatively.
    vm,vm_med,vm_cols=fitted[selected_eid]; va=df[df.split=="validation"]; _,xv,_=fit_matrix(df[df.split=="train"],va,vm_cols); vp=vm.predict(xv); vs=vm.predict_proba(xv).max(1); correct=vs[vp==va.class_id.to_numpy()]; threshold=float(np.clip(np.percentile(correct,10) if len(correct) else .55,.45,.85))
    package={"model":final,"feature_medians":med.to_dict(),"feature_order":cols,"class_order":list(final.classes_),"class_mapping":{v:k for k,v in CLASS_IDS.items()},"preprocessing":selected,"window_seconds":2.0,"stride_seconds":1.0,"sample_rate":16000,"confidence_threshold":threshold,"model_version":"acoustic-personal-v1"}
    joblib.dump(package,MODELS/"trained_model.joblib")
    (MODELS/"preprocessing_config.json").write_text(json.dumps({k:package[k] for k in ("preprocessing","window_seconds","stride_seconds","sample_rate","confidence_threshold")},indent=2),encoding="utf-8")
    (MODELS/"feature_schema.json").write_text(json.dumps({"feature_order":cols,"groups":{"basic":BASIC,"temporal":TEMPORAL,"spectral":SPECTRAL}},indent=2),encoding="utf-8")
    metadata={"model_version":package["model_version"],"selected_experiment":selected_eid,"model_type":selected_kind,"classes":package["class_mapping"],"training_scope":"personal prototype; one recording per class","evaluation_scope":"within-recording temporal holdout","selected_using":"validation only","locked_test_metrics":testrow,"rejection_status":"provisional; no independent unknown/background dataset"}
    (MODELS/"model_metadata.json").write_text(json.dumps(metadata,indent=2),encoding="utf-8")
    # Figures M01-M09.
    fig,ax=plt.subplots(figsize=(8,4)); v=val.set_index("experiment"); v[["accuracy","balanced_accuracy","macro_f1"]].plot.bar(ax=ax); ax.set_ylim(0,1); ax.set_title("M01 — Validation model performance"); save_figure(fig,"M01_model_performance")
    fig,ax=plt.subplots(figsize=(7,4)); ab=val[val.experiment.isin(["E1","E2","E3"])]; ax.bar(ab.experiment,ab.macro_f1,color="#0072B2"); ax.set_ylim(0,1); ax.set_title("M02 — Feature ablation (validation macro F1)"); save_figure(fig,"M02_feature_ablation")
    fig,axes=plt.subplots(1,2,figsize=(10,4)); cmv=confusion_matrix(va.class_id,vm.predict(xv),labels=list(CLASS_IDS.values())); cmt=confusion_matrix(te.class_id,ptest,labels=list(CLASS_IDS.values()));
    for ax,cm,title in zip(axes,(cmv,cmt),("Validation","Locked test")): ax.imshow(cm,cmap="Blues"); ax.set_xticks(range(4),CLASS_IDS.values()); ax.set_yticks(range(4),CLASS_IDS.values()); ax.set_title(title); [ax.text(j,i,cm[i,j],ha="center",va="center") for i in range(4) for j in range(4)]
    save_figure(fig,"M03_confusion_matrices")
    fig,ax=plt.subplots(figsize=(8,4)); pc.set_index("class_id")[["precision","recall","f1"]].plot.bar(ax=ax); ax.set_ylim(0,1); ax.set_title("M04 — Locked-test per-class metrics"); save_figure(fig,"M04_per_class_performance")
    imp=getattr(final,"feature_importances_",np.zeros(len(cols))); order=np.argsort(imp)[-15:]; fig,ax=plt.subplots(figsize=(8,5)); ax.barh(np.array(cols)[order],imp[order]); ax.set_title("M05 — Selected-model feature importance"); save_figure(fig,"M05_feature_importance")
    fig,ax=plt.subplots(figsize=(8,4)); ps=prep_score.set_index("method"); ps[["validation_macro_f1","validation_balanced_accuracy"]].plot.bar(ax=ax); ax.set_ylim(0,1); ax.set_title("M06 — Preprocessing comparison"); save_figure(fig,"M06_preprocessing")
    fig,ax=plt.subplots(figsize=(7,5)); ax.scatter(val.model_size_bytes/1024,val.inference_latency_ms_per_window,s=80); [ax.text(r.model_size_bytes/1024,r.inference_latency_ms_per_window,r.experiment) for _,r in val.iterrows()]; ax.set_xlabel("Model size (KiB)"); ax.set_ylabel("Inference ms/window"); ax.set_title("M07 — Complexity and latency"); save_figure(fig,"M07_complexity_latency")
    fig,axes=plt.subplots(4,1,figsize=(11,8),sharex=True); pt=pred[pred.split=="test"]
    for ax,(file,g) in zip(axes,pt.groupby("file")): ax.step(g.time_seconds,g.predicted_class,where="post",label="prediction"); ax.scatter(g.time_seconds,g.true_class,s=12,label="file label"); ax.set_title(file); ax.legend(loc="upper right")
    save_figure(fig,"M08_prediction_timeline")
    fig,ax=plt.subplots(figsize=(7,4)); counts=failures.groupby(["true_class","predicted_class"]).size() if len(failures) else pd.Series(dtype=int); ax.bar(range(len(counts)),counts.values); ax.set_xticks(range(len(counts)),[f"{a}→{b}" for a,b in counts.index],rotation=30); ax.set_title("M09 — Locked-test misclassifications"); save_figure(fig,"M09_failure_analysis")
    # Reports and HTML.
    report=f"""# Acoustic classification prototype report

## Method

Four 30 s recordings were split chronologically before windowing: first 60% training, middle 20% validation, final 20% locked test. Each partition produced 2 s windows at 1 s stride without crossing boundaries. This is **within-recording evaluation**, not independent-recording generalisation. Filename labels define recording scope; no human event annotations exist. Quiet windows were not used as a fifth class, and low-level keyboard windows were retained.

Selected preprocessing: **{selected}**. Selected experiment: **{selected_eid}** ({selected_kind}, {selected_fset}, {len(cols)} features). The test set was used once after selection.

## Actual locked-test result

Accuracy {testrow['accuracy']:.3f}; balanced accuracy {testrow['balanced_accuracy']:.3f}; macro precision {testrow['macro_precision']:.3f}; macro recall {testrow['macro_recall']:.3f}; macro F1 {testrow['macro_f1']:.3f}; {len(te)} windows. Model size {model_bytes/1024:.1f} KiB; inference {testrow['inference_latency_ms_per_window']:.3f} ms/window.

## Interpretation

Digital gain scales signal and noise together and does not improve the original analogue SNR. Peak normalisation is causal per window here but removes level information. Preprocessing and model selection used validation results only. Confidence is uncalibrated and the Unknown threshold ({threshold:.3f}) is provisional because there is no independent background/unknown dataset. Broad class names describe the intended interface, but training coverage is only cough, laughter, singing, and keyboard typing respectively.
"""
    (OUT/"analysis_report.md").write_text(report,encoding="utf-8")
    brief=f"""# Decision brief

- Selected: {selected_eid}, {selected_kind}, preprocessing `{selected}`, feature set `{selected_fset}`.
- Locked-test macro F1: {testrow['macro_f1']:.3f}; balanced accuracy: {testrow['balanced_accuracy']:.3f}.
- This result measures temporal holdout within the same four recordings only.
- The saved model supports the four target outputs plus provisional Unknown/No activity rejection.
- Physical live-stream behaviour still requires the user to connect the ESP32 and perform four ordinary-distance actions.
"""; (OUT/"decision_brief.md").write_text(brief,encoding="utf-8")
    cards="".join(f'<h2>{p.stem}</h2><img src="figures/{p.name}">' for p in sorted((OUT/"figures").glob("*.png")))
    page=f'''<!doctype html><meta charset="utf-8"><title>Acoustic ML</title><style>body{{font:15px system-ui;max-width:1200px;margin:auto;padding:25px}}img{{width:100%}}.warn{{padding:12px;background:#fff3cd}}</style><h1>Acoustic classification prototype</h1><p class="warn">Within-recording evaluation only; confidence is uncalibrated; Unknown rejection is provisional.</p><pre>{report}</pre>{cards}'''
    (OUT/"index.html").write_text(page,encoding="utf-8")
    print(json.dumps({"selected":selected_eid,"preprocessing":selected,"test_macro_f1":testrow["macro_f1"],"test_balanced_accuracy":testrow["balanced_accuracy"],"test_windows":len(te)},indent=2))

if __name__=="__main__": run()
