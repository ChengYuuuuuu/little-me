import numpy as np
import pandas as pd

from scripts.acoustic_training import preprocess, split_windows

def test_time_split_windows_do_not_cross_boundaries():
    df=split_windows("raw")
    limits={"train":(0,18.12),"validation":(18.10,24.18),"test":(24.14,30.21)}
    for _,r in df.iterrows():
        lo,hi=limits[r.split]
        assert r.source_start_seconds>=lo-.05
        assert r.source_start_seconds+r.window_length_seconds<=hi+.05

def test_gain_is_float_and_peak_safe():
    x=np.array([-.08,.08],dtype=float)
    y,gain=preprocess(x,"gain_40")
    assert y.dtype.kind=="f"
    assert np.max(np.abs(y))<=.9500001
    assert gain<40
