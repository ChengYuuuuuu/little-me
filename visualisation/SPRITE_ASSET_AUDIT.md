# Provided Sprite Asset Audit

Audit date: 2026-12-06. Active source: `visualisation/public/sprites/`.

All 20 supplied images are RGBA PNGs. The current source is copied by Vite to
`visualisation/dist/sprites/` without rewriting the original artwork.

- Original backup: `visualisation/asset_backup/provided_2026-12-06/`
- Transparency-update backup: `visualisation/asset_backup/transparency_update_2026-12-06/`
- Persistent Vite source: `visualisation/public/sprites/`

| File | Pixels | Alpha range | Fully transparent | Registry role | Notes |
|---|---:|---:|---:|---|---|
| `terrian_base.png` | 586 x 396 | 0-253 | 47.23% | island base | Supplied spelling retained. |
| `terrian_base_died.png` | 586 x 397 | RGBA | not remeasured | island condition overlay | Automatically fitted to the live terrain instance. |
| `water.png` | 417 x 264 | 0-253 | 29.98% | water | Used inside the pond region. |
| `small_water.png` | 209 x 96 | 0-255 | 38.84% | drying-stage water | Intermediate sprite between the full pond and a dry bed. |
| `rock.png` | 152 x 120 | 0-251 | 22.08% | rock | Reused by independent instances. |
| `moss_cluster.png` | 140 x 122 | 0-251 | 19.17% | moss cluster | Ground instance. |
| `moss_patch.png` | 199 x 100 | 0-249 | 37.50% | ground moss | Reused and flipped. |
| `grass.png` | 144 x 112 | 0-250 | 32.38% | grass | Renamed persistent grass source. |
| `flower.png` | 165 x 129 | 0-250 | 28.10% | flowers | Flower cluster. |
| `lily_pad.png` | 123 x 80 | 0-251 | 20.04% | lily pad | Water instance. |
| `grass_died.png` | 144 x 112 | RGBA | not remeasured | grass condition overlay | Automatically aligned with grass instances. |
| `flower_died.png` | 165 x 129 | RGBA | not remeasured | flower condition overlay | Automatically aligned with flower instances. |
| `lily_pad_died.png` | 123 x 80 | RGBA | not remeasured | lily condition overlay | Automatically aligned with lily-pad instances. |
| `moss_cluster_died.png` | 140 x 122 | RGBA | not remeasured | moss condition overlay | Automatically aligned with moss-cluster instances. |
| `moss_patch_died.png` | 199 x 100 | RGBA | not remeasured | moss condition overlay | Automatically aligned with moss-patch instances. |
| `cloud.png` | 173 x 102 | 0-255 | 24.08% | cloud | Reused in the atmosphere layer. |
| `bubble.png` | 80 x 103 | 0-246 | 70.16% | geothermal effect | Procedural local bubbles. |
| `steam.png` | 90 x 230 | 15-254 | 0.00% | geothermal effect | Unchanged; geothermal corner only. |
| `ripple.png` | 157 x 76 | 0-255 | 0.02% | water effect | Unchanged. |
| `spirit_pic.png` | 1774 x 887 | 0-255 | 0.05% | reference only | Unchanged and not placeable. |

Ten updated assets now contain substantial fully transparent background areas,
removing the rectangular translucent fringe present in the previous versions.
`steam.png`, `ripple.png`, and `spirit_pic.png` were unchanged. The renderer
preserves the supplied alpha values and does not destructively clean the images.

No `rain.png` exists in the supplied files. Rain is generated with the existing
fixed-capacity Canvas particle pool.
