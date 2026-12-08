# Digital Companion Living Pond

The existing Python State Engine remains authoritative. The visual system uses the shared Canvas 2D `SpriteRenderer` and the supplied pixel-art assets.

Build with `npm.cmd run build`, then start the repository-level `start_bonsai.ps1` script. Routes:

- `/` Sprite Living Pond replay view
- `/studio` 2D Landscape Editor
- `/device` fixed 480×480 sprite canvas and latest-frame upload

Persistent sprite sources are under `public/sprites/`. See `SPRITE_ASSET_AUDIT.md` and `PIXEL_EDITOR_GUIDE.md`.
