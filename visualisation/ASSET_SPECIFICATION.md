# Living Pond Asset Specification

## Shared contract

- Format: binary glTF 2.0 (`.glb`), one independently replaceable asset per file.
- Coordinates: Y up, +Z forward, metres, transforms applied, scale `(1,1,1)` on export.
- Orientation: model front faces +Z. Do not bake scene placement into the asset.
- Origin: use the per-type origin below. The renderer owns placement, scale, animation and instance identity through a wrapper group.
- Materials: embedded glTF materials and textures; sRGB for base colour/emissive, linear for normal/roughness/metallic. Prefer opaque or alpha-mask; use alpha-blend only where necessary.
- Style target: low-poly, hand-painted, clear silhouette. Avoid tiny geometry that disappears at 480×480.
- Keep object names stable and avoid business/data logic in Blender rigs, drivers or node scripts.
- Recommended budget: under 5k triangles per small asset, under 20k for the island, textures at or below 1024². These are working budgets, not measured device limits.

## Asset reference dimensions

| Registry ID | File | Reference size | Origin | Placement region |
|---|---|---:|---|---|
| `island` | `terrain/island.glb` | 6.1m × 0.6m × 4.8m | surface centre; top at Y=0 | terrain |
| `rock_01` | `rocks/rock_01.glb` | 0.7m | bottom centre | shore |
| `rock_02` | `rocks/rock_02.glb` | 0.8m | bottom centre | shore |
| `moss_01` | `vegetation/moss_01.glb` | 0.7m patch | ground contact centre | shore |
| `moss_02` | `vegetation/moss_02.glb` | 0.8m patch | ground contact centre | shore |
| `flower_01` | `vegetation/flower_01.glb` | 0.4m tall | stem base | vegetation |
| `flower_02` | `vegetation/flower_02.glb` | 0.4m tall | stem base | vegetation |
| `sprout_01` | `vegetation/sprout_01.glb` | 0.45m tall | root/base centre | vegetation |
| `grass_01` | `vegetation/grass_01.glb` | 0.45m tall | root/base centre | vegetation |
| `lily_pad` | `vegetation/lily_pad.glb` | 0.45m diameter | centre on water plane | water |
| `cloud_01` | `atmosphere/cloud_01.glb` | 1.2m wide | volume centre | atmosphere |
| `cloud_02` | `atmosphere/cloud_02.glb` | 1.4m wide | volume centre | atmosphere |

`island.glb` should contain the floating island body and central pond depression, but not water, bubbles, steam, plants, rocks or clouds. Water and procedural effects remain renderer-owned.
