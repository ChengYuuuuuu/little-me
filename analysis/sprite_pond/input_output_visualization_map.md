# Digital Ecosystem Island — Input–Output Mapping

This document describes the current Canvas 2D ecosystem-island implementation. Values marked unavailable remain missing and are not silently replaced by another data source.

## Environmental mapping

| Input | Actual source | Processing | Visual output | Current status |
|---|---|---|---|---|
| Cloud cover | Open-Meteo `cloud_cover` / A03 | Normalised 0–1 | Cloud opacity, brightness, saturation and grey tint | Implemented |
| Solar radiation | Not present in the current Open-Meteo schema | Missing in real mode; manual 0–1 control available | Lighting intensity and lifecycle growth-rate modifier | Manual only; real input unavailable |
| Temperature | Open-Meteo `temperature_2m` / A01 | Existing fixed physical normalisation | Environment warm/cool tint; deterministic warm/cold flower variants and their visibility ratio | Implemented using existing flower sprite |
| Precipitation | Open-Meteo hourly `precipitation` | `1-exp(-precipitation/2)`, clipped 0–1 | Full-screen rain effect | Implemented |
| Precipitation history | Hourly precipitation resampled to daily total | Consecutive zero-precipitation days; water availability `clip(1-days/7)` | Full water → small water → dry | Implemented |
| Wind speed | Open-Meteo `wind_speed_10m` | Fixed 0–60 km/h normalisation | Vegetation sway and cloud drift amplitude | Implemented |
| Time of day | Existing A06 clock/day proxy | 0 night, 1 day | Background and light intensity | Implemented |

Wind direction and independent light direction are not data mappings. Existing design-editor lighting controls remain design parameters only.

## Recovery Index

`Recovery = 0.4 × SleepDuration + 0.3 × SleepContinuity + 0.3 × SleepRegularity`

| Component | Actual field/derivation | Missing handling |
|---|---|---|
| Sleep duration | Existing normalised G02 causal sleep-duration summary | Omitted and weights renormalised when missing |
| Sleep continuity | `main_sleep_duration_minutes / (main_sleep_duration_minutes + awake_duration_minutes)` | Unavailable if awake minutes are missing |
| Sleep regularity | `1 - G03` timing-deviation score | Omitted when G03 is missing |

Recovery controls every vegetation instance’s scale and its daily change rate. Threshold is 0.7. Five qualifying days set size to its peak. Sleep duration has no separate leaf/branch/orientation mapping.

## Activity Index

`Activity = 0.4 × ActiveCalories + 0.2 × Steps + 0.2 × ActivityDuration + 0.1 × ActivityCount + 0.1 × Distance`

All five inputs come from `daily_activity` and use the existing chronological robust median/MAD logistic normalisation. Missing components are omitted with weight renormalisation.

Activity controls island-wide vegetation density and its daily rate of change. Threshold is 0.7. Five qualifying days set density to its peak. No activity value separately controls branches, roots or leaf counts.

| | Low Activity | High Activity |
|---|---|---|
| High Recovery | Tall, sparse | Tall, dense |
| Low Recovery | Small, sparse | Small, dense |

## Lifecycle

| Rule | Implementation |
|---|---|
| Growth/decline | Continuous rate based on distance from the 0.7 threshold |
| Solar modifier | Daily rate multiplied by `0.65 + 0.7 × solar`; neutral 0.5 if radiation is unavailable |
| Five-day peak | Independent Recovery and Activity streak counters |
| Fourteen-day death | Death only when all 14 observations are present and the domain has no five-day qualifying run |
| Missing data | Freezes that domain; does not count as failure or trigger death |
| Death | Either Recovery or Activity death condition sets size/density to zero and crossfades all available `_died` assets |
| Revival | Both indices qualifying; alive state returns at size 0.2 and density 0.2, then grows gradually |

The old Daily Growth, Accumulated Growth and unified maturity multiplication are frozen legacy outputs and no longer drive Canvas vegetation.

## Heart rate and water dependency

| Input | Processing | Output |
|---|---|---|
| `heart_rate_30min_causal_mean_bpm` | Fixed 40–180 bpm normalisation with coverage quality | Steam/bubble opacity, scale, count and rate |
| Dry pond | `waterEffects = 0` when water availability reaches zero | Steam and bubbles forced off regardless of HR |

Resting-HR deviation, rate-of-change and plant pulse are not separate mappings.

## Active interaction

Microphone, touchscreen, IMU and Hall Sensor mappings are **TBD**. Existing acquisition and communication code is retained. Acoustic-class ripple and vegetation-sway mappings are disabled in the current Canvas renderer.

## Debug controls

Open `/studio`, select **Preview → Manual Simulation**. Controls are independent for cloud cover, solar radiation, temperature, precipitation, days without rain, wind speed, time of day, Recovery Index, Activity Index and heart rate.

Lifecycle buttons provide:

- Advance one day
- Run five qualifying days
- Run fourteen non-qualifying days
- Test revival
- Reset simulation

The status line shows simulated day, Recovery/Activity streaks, size, density and alive/dead state. Manual state is browser memory only and never writes to SQLite.

## Central configuration

Weights, thresholds, rate, peak/death windows, revival values and normalisation ranges are stored in `visualisation/config/ecosystem_mapping.json` and consumed by both Python processing and the Studio simulator.
