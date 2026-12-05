# Phase 3B Exploratory Data Analysis

## Method

All results use real observations from 2026-11-07 through 2026-11-21. Figures use no interpolation, filtering, normalisation, FFT, cross-source correlation, or machine learning. Audio plots use estimated device occurrence time reconstructed in Phase 3A; reception time remains separate.

## Observed facts

### Weather

- Temperature ranged from -1.6 °C at 2026-11-14T07:00:00+00:00 to 13.4 °C at 2026-11-17T13:00:00+00:00.
- Total hourly precipitation was 56.1 mm. Mean humidity was 88.5% and mean cloud cover was 64.0%.
- Hourly temperature, humidity and cloud cover retain visible within-day variation. Precipitation and sunshine contain many zero hours and skewed non-zero values.

### Heart rate

- The analysis contains 2,776 raw samples. The mean absolute hourly difference between arithmetic and time-weighted means is 0.443 bpm, reproducing the Phase 3A value.
- 4 hourly windows have coverage below 80%. The mean circadian profile is lowest around 04:00 UTC and highest around 11:00 UTC.
- 2026-11-21 contains 561 samples. The increase is observed; its cause is not available in the data.

### Sleep

- Mean total sleep was 6.47 h. The shortest day was 2026-11-14 (3.35 h) and the longest was 2026-11-15 (8.47 h).
- 4 days contain naps. REM is unavailable for every day and is not plotted as zero.

### Audio

- There are 257,466 feature windows and 5,494 Event-active windows (2.13%). These are triggered windows, not independently segmented sound events.
- RMS median, P95 and P99 are 0.000446, 0.002044, and 0.005156 full-scale ratios. These describe the recorded feature distribution, not calibrated acoustic noise or dB SPL.
- A03 uses the midpoint of the longest continuous segment. A06 windows are selected reproducibly by minimum 10 s rolling RMS median, maximum 10 s rolling RMS standard deviation, and maximum Peak.

## Data-based interpretation

- Weather variables have different response roles: fast-changing precipitation, cloud and sunshine can support immediate appearance changes, while daily temperature, humidity and accumulated sunshine are better candidates for slow growth-state inputs.
- Time weighting matters most where one-minute and ten-minute heart-rate sampling coexist. Coverage must accompany any plant input so long unobserved periods are not treated as sustained physiology.
- Sleep duration, wake time, nap duration and multi-day regularity are more defensible long-state candidates than clinical-style sleep scores.
- Minute audio retains broad activity while suppressing individual peaks. The 100 ms stream preserves sudden interaction cues; 1 s aggregation is a useful intermediate monitoring view.

## Unverified hypotheses

- Weather day/night structure may be suitable for plant illumination, but no mapping has been validated.
- Heart-rate deviations may be useful for responsive motion, but they must not be interpreted as emotion, stress or disease.
- Audio peaks may correspond to meaningful nearby activity, but no scene labels exist.

## Potential later methods

- Audio: compare a short causal moving average with a median filter for display stability; retain the raw stream and event channel. A low-pass filter may be tested only after defining latency and cutoff requirements.
- Heart rate: a coverage-aware moving average or robust rolling median may support visual motion; filters must not bridge missing intervals.
- Weather and sleep: daily or multi-day rolling summaries may support slow plant state. No filtering is applied in this phase.

## Limitations

- Fifteen days are insufficient to establish long-term seasonality.
- Heart-rate sampling is irregular and source `raw_type=0` remains undocumented.
- Sleep stage coverage is absent for six naps and REM is unavailable.
- Audio is feature data rather than a waveform; device timestamps are estimates anchored to reception time, and no calibrated SPL or scene labels exist.
