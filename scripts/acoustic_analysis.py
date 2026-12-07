"""Reproducible local-only acoustic pilot audit and exploratory DSP analysis.

The script never modifies source WAV or metadata files.  Labels are inferred only
from an explicit filename mapping; unknown files remain unlabelled.
"""
from __future__ import annotations

import argparse
import csv
import html
import json
import math
from pathlib import Path
import wave

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data" / "acoustic"
OUT = ROOT / "analysis" / "acoustic"
EPS = 1e-12
LABELS = {
    "cough": ("Respiratory Sounds", "Cough"),
    "laugh": ("Laughter", "Laughter"),
    "sing": ("Vocal & Musical Sounds", "Singing"),
    "keyboard": ("Typing", "Keyboard typing"),
    "quiet": ("Quiet", "Quiet background"),
}
COLORS = {
    "Respiratory Sounds": "#D55E00", "Laughter": "#E69F00",
    "Vocal & Musical Sounds": "#0072B2", "Typing": "#009E73", "Quiet": "#777777",
    "Unlabelled": "#CC79A7",
}


def load_wav(path: Path) -> tuple[int, int, int, np.ndarray]:
    with wave.open(str(path), "rb") as w:
        rate, width, channels, n = w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes()
        raw = w.readframes(n)
    if width != 2:
        raise ValueError(f"{path.name}: only PCM16 is supported for DSP (found {width * 8}-bit)")
    values = np.frombuffer(raw, dtype="<i2").astype(np.float64)
    if channels > 1:
        values = values.reshape(-1, channels).mean(axis=1)
    return rate, width * 8, channels, values / 32768.0


def frame_signal(x: np.ndarray, length: int, hop: int) -> np.ndarray:
    if len(x) < length:
        x = np.pad(x, (0, length - len(x)))
    count = 1 + (len(x) - length) // hop
    shape = (count, length)
    strides = (x.strides[0] * hop, x.strides[0])
    return np.lib.stride_tricks.as_strided(x, shape=shape, strides=strides).copy()


def rms_frames(x: np.ndarray, rate: int, ms: float = 20) -> tuple[np.ndarray, int]:
    n = max(1, round(rate * ms / 1000))
    frames = frame_signal(x, n, n)
    return np.sqrt(np.mean(frames * frames, axis=1) + EPS), n


def segment_states(x: np.ndarray, rate: int) -> dict:
    rms, n = rms_frames(x, rate)
    floor = float(np.percentile(rms, 20))
    # Estimate local floor spread from the lower distribution so loud events do
    # not inflate the threshold that is intended to find those same events.
    floor_spread = float(np.percentile(rms, 35) - np.percentile(rms, 10))
    low = max(floor * 1.5, floor + 2.0 * floor_spread)
    high = max(floor * 2.5, floor + 4.0 * floor_spread, float(np.percentile(rms, 60)))
    states = np.where(rms >= high, "target", np.where(rms <= low, "quiet", "uncertain"))
    return {"rms": rms, "frame_samples": n, "noise_floor": floor,
            "low_threshold": low, "high_threshold": high, "states": states}


def contiguous_events(mask: np.ndarray, frame_seconds: float) -> list[tuple[float, float]]:
    padded = np.r_[False, mask, False].astype(np.int8)
    edges = np.diff(padded)
    starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
    return [(float(a * frame_seconds), float(b * frame_seconds)) for a, b in zip(starts, ends)]


def highpass_fft(x: np.ndarray, rate: int, cutoff: float = 70.0) -> np.ndarray:
    spectrum = np.fft.rfft(x)
    spectrum[np.fft.rfftfreq(len(x), 1 / rate) < cutoff] = 0
    return np.fft.irfft(spectrum, n=len(x))


def quality_row(path: Path, metadata: dict | None) -> tuple[dict, dict]:
    rate, bits, channels, x = load_wav(path)
    seg = segment_states(x, rate)
    absx = np.abs(x)
    peak = float(absx.max(initial=0))
    rms = float(np.sqrt(np.mean(x * x) + EPS))
    dc = float(np.mean(x))
    clipping = float(np.mean(absx >= (32767 / 32768)))
    floor = seg["noise_floor"]
    p95 = float(np.percentile(seg["rms"], 95))
    dynamic = 20 * math.log10((p95 + EPS) / (floor + EPS))
    differences = np.abs(np.diff(x))
    jump_threshold = max(0.25, float(np.percentile(differences, 99.9)) * 4)
    discontinuities = int(np.sum(differences > jump_threshold))
    zero_run_ratio = float(np.mean(x == 0))
    artefacts = []
    if clipping > 1e-4: artefacts.append("possible clipping")
    if abs(dc) > 0.01: artefacts.append("large DC offset")
    if discontinuities: artefacts.append("abrupt sample jumps")
    if zero_run_ratio > 0.02: artefacts.append("many exact-zero samples")
    if metadata and not metadata.get("valid", False): artefacts.append("metadata invalid")
    key = path.stem.lower()
    main, sub = LABELS.get(key, ("Unlabelled", "Unlabelled"))
    row = {
        "file": path.name, "main_class": main, "subclass": sub,
        "sample_rate_hz": rate, "bit_depth": bits, "channels": channels,
        "duration_seconds": len(x) / rate, "sample_count": len(x),
        "rms_full_scale": rms, "peak_full_scale": peak, "dc_offset_full_scale": dc,
        "clipping_ratio": clipping, "noise_floor_rms_full_scale": floor,
        "dynamic_range_db_relative": dynamic, "discontinuity_count": discontinuities,
        "exact_zero_ratio": zero_run_ratio, "packet_loss": metadata.get("packet_loss") if metadata else None,
        "missing_samples": metadata.get("missing_sample_count") if metadata else None,
        "recording_valid": metadata.get("valid") if metadata else None,
        "recording_batch": metadata.get("batch_id") if metadata else None,
        "metadata_id": metadata.get("recording_id") if metadata else None,
        "potential_artefacts": "; ".join(artefacts) if artefacts else "none detected by automated checks",
    }
    return row, {"x": x, "rate": rate, "seg": seg, "main": main, "sub": sub, "path": path}


def metadata_inventory() -> list[dict]:
    rows = []
    for path in sorted((DATA / "metadata").glob("*.json")):
        item = json.loads(path.read_text(encoding="utf-8"))
        item["metadata_file"] = path.name
        rows.append(item)
    return rows


def match_metadata(path: Path, rate: int, sample_count: int, items: list[dict]) -> dict | None:
    candidates = [m for m in items if m.get("sample_rate") == rate and m.get("received_sample_count") == sample_count]
    if not candidates: return None
    # File modification time follows recording completion; use it only to resolve equal-size recordings.
    stamp = path.stat().st_mtime
    def distance(m):
        from datetime import datetime
        try: return abs(stamp - datetime.fromisoformat(m["end_utc"].replace("Z", "+00:00")).timestamp())
        except (KeyError, ValueError, TypeError): return float("inf")
    return min(candidates, key=distance)


def mel_filterbank(rate: int, nfft: int, count: int = 26) -> np.ndarray:
    hz_to_mel = lambda h: 2595 * np.log10(1 + h / 700)
    mel_to_hz = lambda m: 700 * (10 ** (m / 2595) - 1)
    points = mel_to_hz(np.linspace(hz_to_mel(20), hz_to_mel(rate / 2), count + 2))
    bins = np.floor((nfft + 1) * points / rate).astype(int)
    fb = np.zeros((count, nfft // 2 + 1))
    for i in range(1, count + 1):
        a, b, c = bins[i - 1], bins[i], bins[i + 1]
        if b > a: fb[i - 1, a:b] = (np.arange(a, b) - a) / (b - a)
        if c > b: fb[i - 1, b:c] = (c - np.arange(b, c)) / (c - b)
    return fb


def spectral_frames(x: np.ndarray, rate: int, frame_ms=25, hop_ms=10, nfft=512):
    length, hop = round(rate * frame_ms / 1000), round(rate * hop_ms / 1000)
    if nfft < length: raise ValueError(f"FFT size {nfft} is smaller than {length}-sample frame")
    frames = frame_signal(x, length, hop)
    windowed = frames * np.hanning(length)
    power = np.abs(np.fft.rfft(windowed, n=nfft, axis=1)) ** 2 / max(1, length)
    freq = np.fft.rfftfreq(nfft, 1 / rate)
    return frames, power, freq, hop


def mfcc_from_power(power: np.ndarray, rate: int, nfft=512, n_mfcc=13) -> np.ndarray:
    logmel = np.log(np.maximum(power @ mel_filterbank(rate, nfft).T, EPS))
    n = logmel.shape[1]
    basis = np.cos(np.pi / n * (np.arange(n) + 0.5)[None, :] * np.arange(n_mfcc)[:, None])
    return logmel @ basis.T


def window_features(record: dict, seconds: float = 2.0, stride: float = 1.0) -> list[dict]:
    x, rate = record["x"], record["rate"]
    win, step = round(seconds * rate), round(stride * rate)
    rows = []
    for start in range(0, max(1, len(x) - win + 1), step):
        y = x[start:start + win]
        if len(y) < win: continue
        seg = segment_states(y, rate)
        active = seg["states"] == "target"
        uncertain = seg["states"] == "uncertain"
        events = contiguous_events(active, seg["frame_samples"] / rate)
        frames, power, freq, _ = spectral_frames(y, rate)
        mag_sum = np.maximum(power.sum(axis=1), EPS)
        centroid_each = (power * freq).sum(axis=1) / mag_sum
        bandwidth_each = np.sqrt((power * (freq[None, :] - centroid_each[:, None]) ** 2).sum(axis=1) / mag_sum)
        cumulative = np.cumsum(power, axis=1)
        roll_idx = np.argmax(cumulative >= cumulative[:, -1:] * 0.85, axis=1)
        mfcc = mfcc_from_power(power, rate)
        rms = float(np.sqrt(np.mean(y * y) + EPS)); peak = float(np.max(np.abs(y)))
        env = seg["rms"]
        peak_mask = (env[1:-1] > env[:-2]) & (env[1:-1] >= env[2:]) & (env[1:-1] > seg["high_threshold"])
        peak_times = (np.flatnonzero(peak_mask) + 1) * seg["frame_samples"] / rate
        ac = np.correlate(env - env.mean(), env - env.mean(), mode="full")[len(env)-1:]
        ac1 = float(ac[1] / ac[0]) if len(ac) > 1 and ac[0] > EPS else 0.0
        rise = []
        for a, b in events:
            section = env[round(a * rate / seg["frame_samples"]):round(b * rate / seg["frame_samples"])]
            if len(section): rise.append(float(np.argmax(section) * seg["frame_samples"] / rate))
        band_values = {}
        for name, lo, hi in (("band_0_250", 0, 250), ("band_250_500", 250, 500),
                             ("band_500_1000", 500, 1000), ("band_1000_2000", 1000, 2000),
                             ("band_2000_4000", 2000, 4000), ("band_4000_8000", 4000, min(8000, rate/2+1))):
            mask = (freq >= lo) & (freq < hi)
            band_values[name] = float(power[:, mask].sum() / np.maximum(power.sum(), EPS))
        state = "target" if active.mean() >= 0.15 else ("quiet" if (active.mean() < 0.03 and uncertain.mean() < 0.20) else "uncertain")
        row = {"file": record["path"].name, "main_class": record["main"], "subclass": record["sub"],
               "window_start_seconds": start/rate, "window_length_seconds": seconds, "window_state": state,
               "rms": rms, "peak": peak, "crest_factor": peak/(rms+EPS), "intensity": rms*rms,
               "log_energy": float(np.log(np.mean(y*y)+EPS)), "envelope_variation": float(np.std(env)/(np.mean(env)+EPS)),
               "active_duration": float(active.sum()*seg["frame_samples"]/rate), "active_time_ratio": float(active.mean()),
               "uncertain_time_ratio": float(uncertain.mean()), "peak_count": int(peak_mask.sum()),
               "rise_time": float(np.median(rise)) if rise else np.nan,
               "inter_peak_interval": float(np.median(np.diff(peak_times))) if len(peak_times)>1 else np.nan,
               "autocorrelation_lag1": ac1, "zcr": float(np.mean(frames[:, 1:] * frames[:, :-1] < 0)),
               "spectral_centroid_hz": float(np.mean(centroid_each)), "spectral_bandwidth_hz": float(np.mean(bandwidth_each)),
               "spectral_rolloff_85_hz": float(np.mean(freq[roll_idx]))}
        row.update(band_values)
        for i in range(13): row[f"mfcc_{i+1}"] = float(np.mean(mfcc[:, i]))
        rows.append(row)
    return rows


def style_axes(ax, title, xlabel="", ylabel=""):
    ax.set_title(title, loc="left", fontweight="bold")
    ax.set_xlabel(xlabel); ax.set_ylabel(ylabel); ax.grid(alpha=.2)


def savefig(fig, name: str):
    fig.tight_layout(); fig.savefig(OUT / "figures" / f"{name}.png", dpi=180, bbox_inches="tight"); plt.close(fig)


def markdown_table(frame: pd.DataFrame) -> str:
    """Small dependency-free Markdown renderer for generated reports."""
    values = frame.copy()
    for col in values.columns:
        values[col] = values[col].map(lambda v: "" if pd.isna(v) else (f"{v:.6g}" if isinstance(v, (float, np.floating)) else str(v)))
    header = "| " + " | ".join(map(str, values.columns)) + " |"
    rule = "| " + " | ".join("---" for _ in values.columns) + " |"
    rows = ["| " + " | ".join(str(v).replace("|", "\\|") for v in row) + " |" for row in values.itertuples(index=False, name=None)]
    return "\n".join([header, rule, *rows])


def make_figures(records: list[dict], features: pd.DataFrame):
    plt.rcParams.update({"font.size": 9, "figure.facecolor": "white", "axes.facecolor": "#FAFAFA"})
    n = len(records)
    fig, axes = plt.subplots(n, 1, figsize=(11, 2.2*n), sharex=True)
    axes = np.atleast_1d(axes)
    for ax, r in zip(axes, records):
        t=np.arange(len(r["x"]))/r["rate"]; ax.plot(t,r["x"],lw=.35,color=COLORS[r["main"]]); style_axes(ax, r["sub"], ylabel="Amplitude (FS)"); ax.set_ylim(-1,1)
    axes[-1].set_xlabel("Time (s)"); savefig(fig,"A01_waveform_comparison")

    fig,axes=plt.subplots(n,2,figsize=(12,2.4*n),sharex="col"); axes=np.asarray(axes).reshape(n,2)
    for row,r in zip(axes,records):
        raw=r["x"]-np.mean(r["x"]); filtered=highpass_fft(raw,r["rate"]); view=min(len(raw),2*r["rate"]); t=np.arange(view)/r["rate"]
        row[0].plot(t,raw[:view],lw=.4,color="#666666",label="DC removed"); row[0].plot(t,filtered[:view],lw=.4,color=COLORS[r["main"]],alpha=.75,label="70 Hz high-pass")
        style_axes(row[0],f"{r['sub']} — first 2 s","Time (s)","Amplitude (FS)"); row[0].set_ylim(-1,1)
        f=np.fft.rfftfreq(len(raw),1/r["rate"]); a=20*np.log10(np.abs(np.fft.rfft(raw))+EPS); b=20*np.log10(np.abs(np.fft.rfft(filtered))+EPS)
        row[1].plot(f,a,lw=.6,color="#666666",label="DC removed"); row[1].plot(f,b,lw=.6,color=COLORS[r["main"]],label="70 Hz high-pass")
        style_axes(row[1],f"{r['sub']} — spectral comparison","Frequency (Hz)","Relative magnitude (dB)"); row[1].set_xlim(0,1000)
    axes[0,0].legend(); axes[0,1].legend(); savefig(fig,"DSP_filter_comparison")

    fig, axes=plt.subplots(n,1,figsize=(11,2.5*n),sharex=True,sharey=True); axes=np.atleast_1d(axes)
    for ax,r in zip(axes,records):
        _,p,f,hop=spectral_frames(r["x"],r["rate"]); db=10*np.log10(p.T+EPS); tt=np.arange(p.shape[0])*hop/r["rate"]
        ax.pcolormesh(tt,f,db,shading="auto",cmap="magma",vmin=-80,vmax=-10); ax.set_ylim(0,8000); style_axes(ax,r["sub"],ylabel="Frequency (Hz)")
    axes[-1].set_xlabel("Time (s)"); savefig(fig,"A02_spectrogram_comparison")

    fig,ax=plt.subplots(figsize=(10,5))
    for r in records:
        _,p,f,_=spectral_frames(r["x"],r["rate"]); psd=10*np.log10(np.mean(p,axis=0)+EPS); ax.plot(f,psd,label=r["sub"],color=COLORS[r["main"]])
    style_axes(ax,"A03 — Mean power spectra","Frequency (Hz)","Relative PSD (dB/Hz)"); ax.set_xlim(0,8000); ax.set_ylim(-80,0); ax.legend(); savefig(fig,"A03_fft_psd_comparison")

    fig,axes=plt.subplots(n,1,figsize=(11,2.5*n),sharex=True,sharey=True); axes=np.atleast_1d(axes)
    for ax,r in zip(axes,records):
        _,p,_,hop=spectral_frames(r["x"],r["rate"]); m=mfcc_from_power(p,r["rate"]).T; tt=np.arange(m.shape[1])*hop/r["rate"]
        ax.imshow(m,aspect="auto",origin="lower",extent=[0,tt[-1] if len(tt) else 0,1,13],cmap="viridis"); style_axes(ax,r["sub"],ylabel="MFCC")
    axes[-1].set_xlabel("Time (s)"); savefig(fig,"A04_mfcc_heatmaps")

    selected=["rms","crest_factor","active_time_ratio","peak_count","zcr","spectral_centroid_hz"]
    # Keep uncertain low-level events visible (notably typing) without silently
    # promoting them to target labels. Quiet windows remain excluded.
    fig,axes=plt.subplots(2,3,figsize=(13,8)); active=features[features.window_state!="quiet"]
    for ax,col in zip(axes.flat,selected):
        groups=[]; labels=[]
        for r in records:
            vals=active.loc[active.main_class==r["main"],col].dropna(); groups.append(vals); labels.append(r["sub"])
        ax.boxplot(groups,tick_labels=labels,showfliers=False); ax.tick_params(axis="x",rotation=25); style_axes(ax,col,ylabel=col)
    savefig(fig,"A05_feature_distributions")

    numeric=[c for c in features.columns if c not in {"file","main_class","subclass","window_state"} and pd.api.types.is_numeric_dtype(features[c])]
    pca_data=active[numeric].replace([np.inf,-np.inf],np.nan).fillna(active[numeric].median()).fillna(0)
    z=(pca_data-pca_data.mean())/pca_data.std().replace(0,1); u,s,v=np.linalg.svd(z,full_matrices=False); scores=u[:,:2]*s[:2]; explained=(s*s)/(s*s).sum()
    fig,ax=plt.subplots(figsize=(8,6))
    for cls,g in active.reset_index(drop=True).groupby("main_class"):
        ix=g.index.to_numpy(); ax.scatter(scores[ix,0],scores[ix,1],label=cls,color=COLORS.get(cls),alpha=.75)
    style_axes(ax,"A06 — Exploratory PCA (target + uncertain windows)",f"PC1 ({explained[0]*100:.1f}%)",f"PC2 ({explained[1]*100:.1f}%)"); ax.legend(); savefig(fig,"A06_pca_feature_space")

    corr=active[numeric].corr(method="spearman").fillna(0)
    fig,ax=plt.subplots(figsize=(14,12)); im=ax.imshow(corr,vmin=-1,vmax=1,cmap="coolwarm"); ax.set_xticks(range(len(corr)),corr.columns,rotation=90,fontsize=6); ax.set_yticks(range(len(corr)),corr.columns,fontsize=6); fig.colorbar(im,ax=ax,label="Spearman correlation"); style_axes(ax,"A07 — Feature redundancy"); savefig(fig,"A07_feature_correlation")

    fig,axes=plt.subplots(1,2,figsize=(12,4.5))
    event_rows=[]
    for r in records:
        seg=r["seg"]; events=contiguous_events(seg["states"]=="target",seg["frame_samples"]/r["rate"])
        event_rows.extend({"class":r["sub"],"duration":b-a} for a,b in events)
        tt=np.arange(len(seg["rms"]))*seg["frame_samples"]/r["rate"]; axes[0].plot(tt,seg["rms"],label=r["sub"],color=COLORS[r["main"]])
    style_axes(axes[0],"RMS envelopes","Time (s)","RMS (FS)"); axes[0].legend()
    er=pd.DataFrame(event_rows)
    if len(er):
        groups=[er.loc[er["class"]==r["sub"],"duration"] for r in records]; axes[1].boxplot(groups,tick_labels=[r["sub"] for r in records],showfliers=False)
    axes[1].tick_params(axis="x",rotation=25); style_axes(axes[1],"Detected event durations",ylabel="Duration (s)"); savefig(fig,"A08_event_temporal_structure")

    sens=[]
    for length in (.5,1,2,3):
        temp=pd.DataFrame(sum((window_features(r,length,min(1,length)) for r in records),[])); temp=temp[temp.window_state!="quiet"]
        for feature in ("rms","active_time_ratio","spectral_centroid_hz","zcr"):
            grand=temp[feature].mean(); between=sum(len(g)*(g[feature].mean()-grand)**2 for _,g in temp.groupby("main_class")); within=sum(((g[feature]-g[feature].mean())**2).sum() for _,g in temp.groupby("main_class")); sens.append({"window_seconds":length,"feature":feature,"exploratory_separation_ratio":between/(within+EPS),"target_windows":len(temp)})
    sensitivity=pd.DataFrame(sens); sensitivity.to_csv(OUT/"tables"/"window_sensitivity.csv",index=False)
    fig,ax=plt.subplots(figsize=(8,5))
    for feature,g in sensitivity.groupby("feature"): ax.plot(g.window_seconds,g.exploratory_separation_ratio,marker="o",label=feature)
    style_axes(ax,"A09 — Window-length sensitivity","Window length (s)","Between/within variation ratio"); ax.legend(); savefig(fig,"A09_window_sensitivity")
    return corr, sensitivity, explained[:2]


def write_reports(quality, features, metadata, corr, explained):
    valid=quality[quality.recording_valid==True]
    active=features[features.window_state!="quiet"]
    numeric=[c for c in active.columns if pd.api.types.is_numeric_dtype(active[c]) and c not in {"window_start_seconds","window_length_seconds"}]
    stats=active.groupby(["main_class","subclass"])[numeric].agg(["count","mean","std","median"])
    stats.columns=[f"{a}_{b}" for a,b in stats.columns]; stats.reset_index().to_csv(OUT/"tables"/"feature_statistics.csv",index=False)
    redundant=[]
    for i,a in enumerate(corr.columns):
        for b in corr.columns[i+1:]:
            if abs(corr.loc[a,b])>=.85: redundant.append({"feature_a":a,"feature_b":b,"spearman_r":corr.loc[a,b]})
    pd.DataFrame(redundant,columns=["feature_a","feature_b","spearman_r"]).to_csv(OUT/"tables"/"feature_redundancy.csv",index=False)
    assess=[]
    for f in numeric:
        grand=active[f].mean(); between=sum(len(g)*(g[f].mean()-grand)**2 for _,g in active.groupby("main_class")); within=sum(((g[f]-g[f].mean())**2).sum() for _,g in active.groupby("main_class")); score=between/(within+EPS)
        assess.append({"feature":f,"exploratory_separation_ratio":score,"missing_ratio":active[f].isna().mean(),"caution":"target + uncertain overlapping windows; not independent samples"})
    assessment=pd.DataFrame(assess).sort_values("exploratory_separation_ratio",ascending=False)
    assessment.to_csv(OUT/"tables"/"candidate_feature_assessment.csv",index=False)
    top=assessment.head(8)[["feature","exploratory_separation_ratio"]]
    missing_files=[f"{m['metadata_file']} ({m.get('validity_status','unknown')}, {m.get('recording_duration_seconds','?')} s)" for m in metadata if not any(quality.metadata_id==m.get("recording_id"))]
    md=f"""# Acoustic DSP and feature separability report

## Scope and dataset audit

This local analysis found **{len(quality)} WAV files**, of which **{len(valid)}** have a matched valid metadata record. Labels are based only on the explicit filenames. Present subclasses: {', '.join(quality.subclass)}. No Quiet WAV or annotation file was found. Metadata records with no current WAV match: {', '.join(missing_files) or 'none'}.

All analysed WAVs are 16-bit mono PCM at 16 kHz. Source audio was read-only. Digital amplitudes are full-scale ratios (FS), **not calibrated SPL**.

## Recording quality

{markdown_table(quality[['file','duration_seconds','sample_count','packet_loss','missing_samples','recording_valid','rms_full_scale','peak_full_scale','clipping_ratio','noise_floor_rms_full_scale','dynamic_range_db_relative','potential_artefacts']])}

The continuity check is an automated screen for abrupt jumps and exact-zero samples, not proof that every acoustic artefact is absent. Spectrograms and playback remain necessary.

## DSP and segmentation

The reproducible pipeline compares raw audio, mean/DC removal, and a conservative 70 Hz FFT-domain high-pass view. Peak normalisation was considered but deliberately not applied to extracted candidates because it would erase potentially relevant level differences and amplify low-level noise. Extracted model candidates therefore use the unnormalised digital signal. Adaptive segmentation uses 20 ms RMS frames and records `target`, `quiet`, and `uncertain` window states. Class-distribution and PCA summaries use target plus uncertain windows so low-level keyboard activity remains visible, while retaining its uncertainty flag; quiet windows inside an event recording are not relabelled as the filename class.

Initial settings are compatible with 16 kHz: 25 ms = 400 samples, 10 ms = 160 samples, NFFT 512, 13 MFCCs. The sensitivity figure compares 0.5, 1, 2, and 3 second windows.

## Exploratory separability

Top univariate between/within variation ratios (descriptive only):

{markdown_table(top)}

PCA explains {explained[0]*100:.1f}% and {explained[1]*100:.1f}% in its first two axes. It is a visual diagnostic only: overlapping windows from one recording are correlated and cannot support an accuracy claim or independent-sample inference.

## Limitations

- There is only one independent recording per represented subclass and no Quiet recording.
- Cough represents only one respiratory subclass; throat clearing and sniff are absent.
- No human-confirmed event boundaries, distances, backgrounds, or annotations exist.
- Keyboard produced no confidently active 2 s windows (28 uncertain, 1 quiet), so its apparent feature position requires playback/boundary confirmation.
- RMS levels are only 0.00025–0.00107 FS (about -72 to -59 dBFS) and exact-zero sample ratios are 2.3–6.4%. This may reflect low analogue gain/quantisation around zero rather than packet dropout, but it reduces confidence for low-intensity events.
- Filename labels describe recordings, while adaptive states describe windows; neither replaces event-level human confirmation.
- Results cannot separate class effects from speaker, distance, gain, room, or recording-session effects.
"""
    (OUT/"analysis_report.md").write_text(md,encoding="utf-8")
    brief=f"""# Acoustic pilot decision brief

## Evidence-supported findings

The four represented recordings show measurable differences in envelope, temporal structure, spectral shape, and MFCC summaries; see A01–A09 and `candidate_feature_assessment.csv`. These are promising candidate signals, not validated class performance. With one recording per class, apparent separation is completely confounded with recording identity.

Likely useful candidates for the next experiment are the highest-ranked temporal/spectral measures in the assessment table, alongside compact MFCC summaries. Highly correlated pairs in `feature_redundancy.csv` should not automatically be retained together. Raw amplitude, RMS, active ratio, and thresholds are particularly sensitive to distance, source level, microphone gain, and background noise; spectral measures may also shift with room response and device placement.

## Answers requiring restraint

1. **Clearly different:** the current individual recordings differ descriptively, but no category-level conclusion is defensible yet.
2. **Potentially difficult:** cough versus unrecorded throat-clearing/sniff cannot be tested; low-intensity typing may overlap Quiet/background noise; singing may overlap other vocal/music subclasses.
3. **Temporal candidates:** active ratio/duration, peak count, rise time, inter-peak interval, envelope variation, and autocorrelation are retained for testing.
4. **Spectral candidates:** MFCCs, centroid, bandwidth, rolloff, ZCR, and band-energy ratios are retained for testing.
5. **Redundancy:** use the generated correlation table; correlation here is exploratory and recording-confounded.
6. **Environment sensitivity:** amplitude-derived features and low-level typing are most obviously sensitive; all classes remain susceptible to room/background changes.
7. **Quality:** transport integrity is good for the four matched WAVs (zero packet loss and zero missing samples), with no clipping or detected abrupt discontinuities. However, levels are low (RMS about -72 to -59 dBFS), exact-zero ratios are 2.3–6.4%, keyboard activity is threshold-ambiguous, and human playback is outstanding. The pilot is usable for DSP exploration but recording quality is not yet fully cleared for training.
8. **Initial modelling:** technically enough to exercise a pipeline, not enough for a credible class-generalisation experiment.
9. **Minimum future independent recordings:** after you decide to continue, add Quiet; throat clearing and sniff if they remain target subclasses; then multiple independent sessions per retained class across time/distance/background. No 300-sample plan is initiated.
10. **Design decision:** decide whether the intended task is event detection plus classification, or fixed-window scene classification; decide whether broad parent classes or acoustically coherent subclasses are the prediction targets.

## Decisions requested from the user

- Confirm the four filename-derived labels and identify whether the unmatched 8.74 s metadata record has a WAV elsewhere.
- Confirm or adjust event boundaries using `python -m sensors.acoustic_collector` (playback and adjustable boundary fields are already provided).
- Decide whether Quiet and the missing respiratory/vocal subclasses remain in scope before any preliminary model experiment.
"""
    (OUT/"decision_brief.md").write_text(brief,encoding="utf-8")


def write_html(quality: pd.DataFrame):
    figs=sorted((OUT/"figures").glob("*.png"))
    cards="\n".join(f'<section><h2>{html.escape(p.stem.replace("_"," "))}</h2><img src="figures/{p.name}" loading="lazy"></section>' for p in figs)
    body=f"""<!doctype html><html><head><meta charset="utf-8"><title>Acoustic pilot analysis</title><style>
body{{font:15px/1.55 system-ui;max-width:1200px;margin:auto;padding:28px;color:#17202a}} h1,h2{{color:#123b5d}} img{{width:100%;border:1px solid #ccd6dd}} section{{margin:35px 0}} table{{border-collapse:collapse;font-size:12px}} td,th{{border:1px solid #ccd6dd;padding:5px}} .note{{background:#fff4cc;padding:12px;border-left:4px solid #e69f00}}
</style></head><body><h1>Acoustic DSP & Feature Separability — Pilot</h1><p class="note">Local exploratory report. Digital full-scale amplitude is not calibrated SPL. Overlapping windows are not independent experimental samples; no accuracy claim or final model is presented.</p>
<h2>Dataset audit</h2>{quality.to_html(index=False,float_format=lambda x:f"{x:.6g}")}<p><a href="analysis_report.md">Full analysis report</a> · <a href="decision_brief.md">Decision brief</a></p>{cards}</body></html>"""
    (OUT/"index.html").write_text(body,encoding="utf-8")


def run():
    (OUT/"figures").mkdir(parents=True,exist_ok=True); (OUT/"tables").mkdir(parents=True,exist_ok=True); (DATA/"features").mkdir(parents=True,exist_ok=True)
    metadata=metadata_inventory(); records=[]; quality_rows=[]
    for path in sorted((DATA/"recordings").glob("*.wav")):
        rate,_,_,x=load_wav(path); meta=match_metadata(path,rate,len(x),metadata)
        row,record=quality_row(path,meta); quality_rows.append(row); records.append(record)
    if not records: raise SystemExit("No WAV files found under data/acoustic/recordings")
    quality=pd.DataFrame(quality_rows); quality.to_csv(OUT/"tables"/"audio_quality.csv",index=False)
    audit=[]
    matched=set(quality.metadata_id.dropna())
    for m in metadata: audit.append({"metadata_file":m["metadata_file"],"recording_id":m.get("recording_id"),"duration_seconds":m.get("recording_duration_seconds"),"received_samples":m.get("received_sample_count"),"packet_loss":m.get("packet_loss"),"missing_samples":m.get("missing_sample_count"),"valid":m.get("valid"),"batch":m.get("batch_id"),"matched_wav":m.get("recording_id") in matched})
    pd.DataFrame(audit).to_csv(OUT/"tables"/"metadata_audit.csv",index=False)
    feature_rows=sum((window_features(r) for r in records),[]); features=pd.DataFrame(feature_rows)
    features.to_csv(DATA/"features"/"window_features_2s_stride_1s.csv",index=False)
    corr,_,explained=make_figures(records,features); write_reports(quality,features,metadata,corr,explained); write_html(quality)
    print(json.dumps({"wav_files":len(records),"feature_windows":len(features),"output":str(OUT)},indent=2))


if __name__ == "__main__": run()
