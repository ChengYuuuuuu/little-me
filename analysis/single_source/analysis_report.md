# Single-source DSP and Time-series Analysis

## Observed facts

- Weather contains 360 complete hourly observations. Temperature has measurable 24-hour autocorrelation (0.523); the 15-day record cannot establish long-term seasonality.
- Heart rate contains 2,776 observations. Mean five-minute arithmetic versus time-weighted absolute difference is 0.031 bpm; average five-minute temporal coverage is 51.3%. The 21 November sample count is 561.
- Mean sleep duration is 6.47 h and the observed daily range is 5.12 h. REM remains unavailable.
- Audio contains a median uptime interval of 105 ms (9.524 Hz), 5,494 firmware-active windows and 12 Peak=1 windows. On the longest continuous segment, firmware-active windows form 175 debounced events; the adaptive-hysteresis candidate forms 617 events.

## Data-based interpretation

Weather smoothing must follow physical meaning: continuous state variables may use an EMA, while precipitation and sunshine require accumulation. Heart-rate filters operate on estimated time-weighted values and must reset across missing coverage. Sleep benefits from robust three-day summaries, but 15 points do not support complex periodic models. For audio, rms_median3 is the best tested RMS compromise subject to at least 70% peak retention and no more than 0.21 s peak shift. It reduces low-window variation by 18.2% while retaining 73.4% of the peak. Raw Peak and firmware Event remain fast channels.

## Unverified hypotheses

Apparent daily rhythms may become useful control inputs, but no behavioural, emotional, clinical or causal interpretation is validated. Audio detector variants cannot be ranked by accuracy until independent event labels are collected.

## Methods not recommended

- Weather: uniform smoothing of precipitation or sunshine, and seasonal claims from 15 days.
- Heart rate: FFT on raw irregular samples, unlimited forward fill, or clinical interpretation.
- Sleep: arithmetic clock-time averaging across midnight, REM=0 imputation, or forecasting from 15 days.
- Audio: centred filters for real-time control, dB SPL conversion, raw-speech frequency interpretation, or Precision/Recall without labels.

## Reproducibility and limits

All filters are causal where intended for interaction, all audio operations remain within a continuous segment, missing values and quality flags remain explicit, and derived values are written outside the original database and Phase 3A/3B outputs.
