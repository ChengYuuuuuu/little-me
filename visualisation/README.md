# Digital Companion Living Pond

The existing Python State Engine remains authoritative. The default visual system is now the shared Canvas 2D `SpriteRenderer`, using the supplied pixel-art assets. The previous Three.js `LivingPondRenderer` and `PlantRenderer` remain available as backups.

Build with `npm.cmd run build`, then start the repository-level `start_bonsai.ps1` script. Routes:

- `/` Sprite Living Pond replay view
- `/studio` 2D Landscape Editor
- `/device` fixed 480×480 sprite canvas and latest-frame upload
- `/legacy-pond-3d` preserved Three.js pond
- `/legacy-tree` preserved Three.js tree

Persistent sprite sources are under `public/sprites/`. See `SPRITE_ASSET_AUDIT.md` and `PIXEL_EDITOR_GUIDE.md`. The earlier GLB pipeline remains in the repository for the legacy Three.js view.
