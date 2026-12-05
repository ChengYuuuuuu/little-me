# EDA Review

| Source | Observed phenomenon | Sampling | Distribution | Temporal pattern | Noise and outliers | Limitation | Recommended method |
|---|---|---|---|---|---|---|---|
| Weather | Continuous environmental variation and intermittent rainfall | Complete hourly historical series | Rainfall and sunshine are zero-inflated; continuous variables are bounded | Within-day structure and short persistence | Rapid changes may be real weather transitions | Fifteen days do not establish seasonality | Variable-specific smoothing, accumulation, ACF and cautious periodogram |
| Heart rate | Irregular physiological observations | Mainly 1 and 10 minute intervals | Bounded 53–147 bpm in this sample | Hour-of-day and daily variation | Peaks are retained unless invalid; four low-coverage hours exist | Sampling mode changes and raw_type is undocumented | Time-weighted aggregation with coverage and causal robust smoothing |
| Sleep | Main sleep and naps across 15 local wake dates | Session and daily data | Small sample; REM unavailable | Onset, wake and duration vary by day | Short sessions are genuine records | Six naps have no stage data | Raw daily values plus 3-day robust summaries |
| Audio | Feature envelopes with sparse high-amplitude windows | Nominal 10 Hz, actual median interval 105 ms | Strongly right-skewed RMS and bounded derived features | Bursts, quiet periods and session gaps | Peak saturation and transport gaps are explicit | Not a waveform; no SPL calibration or labels | Segment-aware causal filters, envelope PSD and debounced events |

Observed facts are separated from engineering interpretations in the full report. No cross-source analysis is performed.
