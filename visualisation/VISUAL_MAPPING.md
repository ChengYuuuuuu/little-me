# Living Pond visual mapping

The renderer consumes the existing normalised features and their existing quality/freshness state. It does not recompute fusion or modify persistent growth.

| Timescale | Existing factor | Pond channel |
|---|---|---|
| Growth | G02 3-day sleep duration | sprout count/readiness and size |
| Growth | G03 sleep timing deviation | vegetation spatial rhythm/layout (reserved in deterministic scene layout) |
| Growth | G05 3-day sunlight | flower abundance |
| Growth | G06 3-day temperature | vegetation variety balance |
| Growth | G07 3-day precipitation | moss coverage |
| Growth | persisted maturity | total ecological richness |
| Appearance | A01 + A02 temperature state/trend | local warm/cool environment tint |
| Appearance | A03 cloud cover | cloud scale/coverage |
| Appearance | A04 recent precipitation / manual `rainIntensity` | time-smoothed pond hydration: at 0, full water transitions through `small_water`, then shrinks and fades to a dry bed; increasing the value reverses the sequence |
| Appearance | A05 recent sunlight | flower opening |
| Appearance | A06 daylight clock proxy | light state |
| Appearance | A09 recent main sleep | plant extension/sway amplitude |
| Appearance | optional A08 HR deviation | local geothermal bubbles and steam only |

Vegetation condition is a reversible visual metaphor, not a health or emotion
assessment. The renderer combines explicit A09 recent sleep, A01 temperature
extremity, and A04 dryness. When any input enters the adverse end of its
normalised range, the live island terrain, flower, grass, lily-pad, and moss sprites crossfade
over several seconds to their matching `*_died.png` overlays. Recovery reverses
the same crossfade. Missing inputs retain the neutral fallback and are not
treated as adverse conditions.

A08 is optional and is not part of the selected historical replay schema. When unavailable or low quality, geothermal motion uses a quiet natural baseline. A09 must never be used as heart rate. No mapping claims emotion or real-time beat synchronisation.

Activity is reversible: Respiratory Sounds produce brief vegetation disturbance, Laughter produces a broad ripple, Vocal & Musical produces sustained sway, Typing produces small fast ripples, and missing/Unknown activity uses natural ambient motion.
