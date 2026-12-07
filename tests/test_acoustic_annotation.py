import wave
from pathlib import Path
import numpy as np
import pytest

from sensors.acoustic_annotation import Annotation, save_annotation, suggest_event

def test_event_suggestion_and_multiple_annotations(tmp_path: Path):
    wav_path=tmp_path/"x.wav"; samples=np.zeros(16000,dtype="<i2"); samples[7000:8000]=12000
    with wave.open(str(wav_path),"wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000); w.writeframes(samples.tobytes())
    start,end=suggest_event(wav_path)
    assert start < 7000 < end and start < 8000 <= end
    annotation=Annotation("1","B","R","C01","Cough",str(wav_path),"a","b",start,end,start/16000,end/16000,0.5,"quiet","d",True,"human_confirmed")
    target=tmp_path/"label.json"; save_annotation(target,annotation); save_annotation(target,annotation)
    assert target.read_text().count('"sample_id"') == 2

def test_rejects_subclass_mismatch():
    a=Annotation("1","B","R","C05","Cough","x","a","b",0,1,0,1,1,"quiet","d",True,"confirmed")
    with pytest.raises(ValueError): a.validate()
