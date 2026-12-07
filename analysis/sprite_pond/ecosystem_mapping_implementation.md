# Ecosystem Mapping Implementation

## Modified files

- `visualisation/config/ecosystem_mapping.json`: central weights, thresholds and lifecycle parameters.
- `state_engine/ecosystem.py`: Recovery/Activity weighted indices and lifecycle state machine.
- `state_engine/activity.py`: five-component Activity Index using actual `daily_activity` fields.
- `state_engine/engine.py`: historical index inputs, weather/wind/dry-day/HR features, lifecycle persistence and state output.
- `visualisation/src/sprite/stateMapping.js`: final ecosystem mapping contract; active interaction marked TBD.
- `visualisation/src/sprite/SpriteRenderer.js`: size, density, lifecycle crossfade, dark clouds, solar lighting, temperature variants, rain, dry pond, wind and HR-water dependency.
- `visualisation/src/studio/SpriteStudio.js`: real/manual modes and lifecycle time controls.
- `visualisation/src/studio/ecosystemDebug.js`: browser-only time simulation.
- `tests/test_ecosystem.py` and `visualisation/test/physicalActivityMapping.test.js`: core rules and mapping tests.

## Data limitations

- The collected Open-Meteo schema has sunshine duration but no solar-radiation field. Real solar radiation remains unavailable; the manual control is functional.
- Sleep continuity is derived only when both asleep and awake minutes exist. REM is not substituted.
- The scene has one flower sprite. Warm/cold variants reuse that asset with deterministic warm/cool tint and visibility; independently authored warm/cold species assets do not exist.
- Current historical replay covers a short period. Lifecycle behaviour is deterministic engineering logic, not a validated health model.
- Manual simulation is intentionally isolated from the database and disappears on reset/reload.

## Verification

- Python core: 9 index/lifecycle/activity tests passed; State API: 4 passed.
- Canvas/JavaScript: 15 passed, 0 failed.
- Vite production build passed.
- Latest historical replay check produced Recovery Index 0.756, Activity Index 0.427, wind 0.178, water availability 0.857 and normalised HR 0.341. Solar radiation remained `None` as required by the missing source field.
- In that replay the Activity domain had no five-day qualifying run in 14 fully observed days, so the deterministic lifecycle correctly entered the dead state. This is an engineering visual rule, not a health assessment.
