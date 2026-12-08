# Living Pond Canvas 2D Implementation

The visual system uses `SpriteRenderer`, an HTML Canvas 2D renderer shared by the viewer, Landscape Editor and 480×480 Device Mode. It uses the supplied PNG artwork from the persistent `visualisation/public/sprites` source directory.

Static assets are cached once, processed colour variants use a bounded cache, image smoothing is disabled, transforms are integer-aligned at draw time, and internal resolution can be 160, 240 or 480 before nearest-neighbour output to 480×480. Animation uses `requestAnimationFrame` delta time.

A04 is a six-hour accumulated precipitation feature. It controls bounded pond water level, but is not treated as instantaneous rain intensity. Historical replay therefore shows no rain streaks by default. Rain streaks require Manual Simulation or a future quality-qualified `rain_intensity_normalised` live field. G07 remains long-term accumulated precipitation for moss coverage.

Pond hydration now has a complete, time-smoothed dry-state sequence. High A04 displays the full `water.png`; setting manual `rainIntensity` to zero makes it crossfade to `small_water.png`, which then scales down and fades to zero rather than disappearing instantly. Raising the value reverses the sequence. Lily pads, acoustic ripples, and geothermal water effects are suppressed as the remaining water disappears. Existing saved scenes migrate to schema 2.2 by adding the locked intermediate water layer without replacing user layout changes.

Historical replay does not include selected A08 heart-rate deviation. The geothermal area therefore uses a quiet fallback unless a valid, quality-qualified A08 is supplied through live/manual input. A09 remains recent sleep duration and is never interpreted as heart rate.

Browser QA screenshots are stored beside this report. Ten updated sprites now have substantial fully transparent background regions, removing the earlier rectangular translucent fringe. The renderer preserves the supplied alpha values; exact measurements and unchanged exceptions are recorded in `visualisation/SPRITE_ASSET_AUDIT.md`.

Six paired ecological condition sprites are registered as automatic overlays:
`terrain_base_died`, `grass_died`, `flower_died`, `lily_pad_died`, `moss_cluster_died`, and
`moss_patch_died`. They reuse the live instance transform and ID, crossfading
with the live sprite instead of switching abruptly. The transition is driven by
explicit A09 sleep, A01 temperature extremity, and A04 dryness and reverses when
those inputs recover. This is a visual metaphor only. The renamed `grass.png`
is now the persistent grass source; the obsolete `glass.png` reference was
removed.

## Weather-aware shadows

Scene schema 2.1 migrates contact and cast shadow base opacity to 0.50 and uses Canvas `multiply` compositing. Contact and alpha-silhouette cast shadows apply configurable blur. The effective render parameters are continuously modulated rather than replacing the stored art settings: direct light and daylight strengthen cast shadows; cloud and rain reduce cast strength, shorten projection and increase blur; light direction controls linked cast direction; sun elevation changes projection length. Ground receiving is clipped to the island area so shadows do not extend across the white background.

QA comparison frames: `shadow-sunny.png` and `shadow-rainy.png`.
