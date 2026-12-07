# Blender to Living Pond

1. Set Scene Units to Metric with Unit Scale 1.0. Model at the reference dimensions in `ASSET_SPECIFICATION.md`.
2. Put the asset at its specified origin, use Y as up and make its visual front face +Z.
3. Apply rotation and scale (`Ctrl+A`). Leave the exported root transform at location zero, rotation zero and scale one.
4. Keep the silhouette simple and inspect it using an orthographic camera at approximately the Studio angle. Test readability at 480×480.
5. Pack image textures, remove unused objects and modifiers, and triangulate only if a modifier/export issue requires it.
6. Export with **File → Export → glTF 2.0**, Format **glTF Binary (.glb)**, Selected Objects, +Y Up, Materials enabled. Avoid lights, cameras and animations unless the asset specification is later revised.
7. Save to the matching path inside `visualisation/public/models/`. For example, export the first moss asset as `visualisation/public/models/vegetation/moss_01.glb`.
8. Open `/studio`, select **Auto GLB / fallback**, then choose **Reload registered assets**. A valid file replaces only the geometry inside the existing wrapper. Position, scale, data mapping, animation and instance IDs remain intact.

For a one-off check before copying a file, select an instance and use **Preview selected GLB**. This browser preview is temporary and is not saved into the repository.
