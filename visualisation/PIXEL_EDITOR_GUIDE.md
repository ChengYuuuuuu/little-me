# Living Pond 2.5D Editor Guide

## Routes

- `/` default Canvas 2D sprite renderer
- `/studio` Landscape Editor
- `/device` fixed 480×480 Canvas 2D renderer and JPEG frame upload
- `/legacy-pond-3d` retained Three.js pond
- `/legacy-tree` retained Three.js tree

## Editing

Drag an Asset Library card onto the canvas to create an independent instance. Select an instance from the canvas or Scene Hierarchy. Drag it to move; drag the lower-right selection handle to resize. Alt-drag pans the canvas and the mouse wheel zooms it. Arrow keys nudge by one pixel; Shift+Arrow nudges by ten. Delete removes the selection. Ctrl/Cmd+C and Ctrl/Cmd+V copy and paste instances. Ctrl/Cmd+Z and Ctrl/Cmd+Shift+Z undo and redo.

Hierarchy rows can be reordered by drag and drop. The inspector provides visibility, lock, duplicate, grouping, z-order, transform, anchor, flips, colour parameters, contact shadows, cast shadows and local highlights.

Colour settings have three non-destructive storage levels:

1. Instance colour stored on the scene instance.
2. Asset default stored in `scene.assetDefaults` and used by newly placed instances.
3. Current environmental-state override stored under the selected preset’s `overrides` object.

The original PNG is never modified. Shadow defaults use Multiply with 50% base opacity. Effective opacity, blur, projection length and linked direction are adjusted continuously by daylight, direct light, cloud and rain; the stored 50% value remains the editable art-direction baseline.

## Preview modes

- Design Mode disables data-driven transforms and freezes animation.
- Manual Simulation exposes normalised visual controls and acoustic class selection.
- Historical Replay uses the existing 360-hour/15-day replay and displays quality values.
- Live Mode requests `/api/v1/state/current`. A missing live state is reported as missing and is not interpreted as clear weather, no rain or normal heart rate.

## Saving

Save stores scene, presets and mappings in browser local storage. Export JSON creates a portable file containing all three. PNG and JPEG export only the shared 480×480 renderer canvas; editor chrome, grid and selection UI are excluded.

Replace or update artwork in `visualisation/public/sprites/`, keep the registered filename, rebuild, then choose **Reload** in the Asset Library. The image cache is refreshed without changing instance IDs or layout.
