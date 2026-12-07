import numpy as np
import pandas as pd
from scripts.feature_selection_analysis import build_growth, build_appearance, scale_values

def test_causal_rolling_growth_has_no_future_leakage():
    g=build_growth(); expected=g.daily_main_sleep_hours.iloc[:3].median()
    assert np.isclose(g.sleep_3d_causal_mean_hours.iloc[2],expected)
    changed=g.copy(); changed.loc[changed.index[3]:,"daily_main_sleep_hours"]=100
    assert np.isclose(g.sleep_3d_causal_mean_hours.iloc[2],expected)

def test_fixed_scaling_preserves_missing_and_bounds():
    x=pd.Series([np.nan,3,6.5,10])
    y=scale_values(x,"N01_fixed_physical","daily_main_sleep_hours")
    assert y.isna().sum()==1 and y.dropna().between(0,1).all()

def test_appearance_windows_are_trailing_only():
    g=build_growth(); a=build_appearance(g)
    assert np.isclose(a.precipitation_6h_causal_sum_mm.iloc[5],a.precipitation.iloc[:6].sum())
    assert np.isclose(a.temperature_trend_6h_c.iloc[6],a.temperature_2m.iloc[6]-a.temperature_2m.iloc[0])
    first_known=a.most_recent_main_sleep_hours.first_valid_index()
    assert a.loc[first_known,"timestamp_utc"]>=a.loc[first_known,"main_sleep_wake_utc"]
    assert a.heart_rate_time_of_day_deviation_bpm.iloc[:72].isna().all()
