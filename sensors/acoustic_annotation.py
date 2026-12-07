"""Annotation data model and conservative RMS event-boundary suggestion."""
from __future__ import annotations

from dataclasses import asdict, dataclass
import json
from pathlib import Path
import wave

import numpy as np

MAIN_CLASSES = {
    "C01": ("Respiratory Sounds", ("Cough", "Throat clearing", "Sniff")),
    "C02": ("Laughter", ("Laughter",)),
    "C03": ("Vocal & Musical Sounds", ("Singing", "Humming", "Music playback", "Speech")),
    "C04": ("Typing", ("Keyboard typing",)),
    "C05": ("Quiet", ("Quiet background",)),
}

@dataclass
class Annotation:
    sample_id: str
    batch_id: str
    recording_id: str
    class_label: str
    subclass_label: str
    recording_path: str
    start_utc: str
    end_utc: str
    event_start_sample: int
    event_end_sample: int
    event_start_seconds: float
    event_end_seconds: float
    distance_m: float
    background_condition: str
    device_id: str
    valid: bool
    annotation_status: str
    notes: str = ""

    def validate(self):
        if self.class_label not in MAIN_CLASSES:
            raise ValueError("unknown main class")
        if self.subclass_label not in MAIN_CLASSES[self.class_label][1]:
            raise ValueError("subclass does not belong to main class")
        if not 0 <= self.event_start_sample <= self.event_end_sample:
            raise ValueError("invalid event sample interval")
        if self.event_start_seconds < 0 or self.event_end_seconds < self.event_start_seconds:
            raise ValueError("invalid event time interval")
        return self

def load_pcm16_mono(path: Path):
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ValueError("annotation preview requires mono 16-bit PCM")
        rate = wav.getframerate()
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype="<i2").copy()
    return rate, samples

def suggest_event(path: Path, frame_ms=20, margin_ms=60) -> tuple[int, int]:
    """Suggest only; the UI/user must confirm this before ground-truth use."""
    rate, samples = load_pcm16_mono(path)
    if not len(samples): return 0, 0
    frame = max(1, round(rate * frame_ms / 1000))
    padded = np.pad(samples.astype(np.float64), (0, (-len(samples)) % frame))
    rms = np.sqrt(np.mean(padded.reshape(-1, frame) ** 2, axis=1))
    baseline = float(np.percentile(rms, 30))
    threshold = max(baseline * 2.5, float(np.percentile(rms, 75)))
    active = np.flatnonzero(rms > threshold)
    if not len(active): return 0, len(samples)
    margin = round(rate * margin_ms / 1000)
    return max(0, int(active[0] * frame - margin)), min(len(samples), int((active[-1] + 1) * frame + margin))

def save_annotation(path: Path, annotation: Annotation):
    annotation.validate()
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    existing.append(asdict(annotation))
    path.write_text(json.dumps(existing, indent=2), encoding="utf-8")
