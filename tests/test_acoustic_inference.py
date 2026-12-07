from pathlib import Path
import numpy as np

from sensors.acoustic_inference import AcousticClassifier, PCMWindowBuffer, DEFAULT_MODEL

def test_saved_model_reloads_and_preserves_schema():
    clf=AcousticClassifier(DEFAULT_MODEL,smoothing=1)
    assert len(clf.package["feature_order"])==9
    assert set(clf.package["class_mapping"])=={"C01","C02","C03","C04"}

def test_silence_is_rejected_without_crashing():
    clf=AcousticClassifier(DEFAULT_MODEL,smoothing=1)
    result=clf.predict_pcm(np.zeros(32000,dtype=np.int16))
    assert result["predicted_class"]=="Unknown / No activity"
    assert result["activity_state"]=="no_activity"

def test_bounded_buffer_produces_fixed_windows_and_resets():
    b=PCMWindowBuffer(); outputs=[]
    for _ in range(100): outputs.extend(b.add(np.ones(320,dtype=np.int16)))
    assert outputs and all(len(x)==32000 for x in outputs)
    b.add(np.ones(100000,dtype=np.int16)); assert len(b.data)<=64000
    b.reset(); assert len(b.data)==0
