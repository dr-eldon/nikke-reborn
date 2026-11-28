# unity-extractor

One-time Unity editor tool that loads the chibi AssetBundles and exports every
character's **idle frame‑0 posed** mesh (baked, static) + bone matrices,
instead of the bind/T‑pose the Python extractor (`research/FIGURINES.md`)
produces.

Textures are a **separate static step** (`research/figurines/extract_textures.py`):
the bundle `Texture2D`s are not readable from the editor without a graphics
context, so they're decoded straight from the bundle with UnityPy and dropped
into the same output dirs.

Why Unity: the `idle` pose lives in humanoid/muscle `AnimationClip`s that the
`Animator` retargets onto the bones. Running inside the real engine means Unity
does the retarget natively — we only sample frame 0 and bake the posed geometry
with ordinary linear‑blend skinning (validated in‑script).

## Setup

1. Unity **2022.3.x** (Hub) — `2022.3.9f1` matches the bundle build; any 2022.3
   patch should load them.
2. New empty **3D (Core)** project.
3. Copy `Assets/ChibiPosedExtractor.cs` into the project's `Assets/`.
4. Two env vars drive the run (set by `research/figurines/extract.py`;
   export them for a manual run):
   - `ASSETS_DIR` → the `nikke-viewer` assets root; bundles are read from
     `ASSETS_DIR/chibi/StreamingAssets/aa/WebGL` (the 196 `.bundle`s).
   - `CHIBI_OUT_DIR` → where output lands.

## Run

Menu **NIKKE → Extract Chibi (Idle Frame 0)**. All 196 bundles load (~2 min),
each character is posed at idle frame 0 and written to `OutDir/<bundle_id>/`:

- `<mesh>_posed.obj` — posed vertices/normals, one per `SkinnedMeshRenderer`
  (body, weapon, …). Same OBJ convention as the pipeline: `(−x, y, z)`,
  `(u, 1−v)`, winding as‑is.
- `posed_bones.json` — posed + bind bone world matrices per part, plus each
  part's `_MainTex` albedo name (pairs the mesh with its texture). For a
  downstream renderer that wants to pose the bind mesh itself.
- `extract.log.txt` — full run log.

Then run the texture step to fill the same dirs with the albedo / weapon /
ground / rim PNGs:

```
uv run python research/figurines/extract_textures.py
```

## Verify (read the log)

Per character the script self‑checks:

- `LBS no-op max-err … (ok)` — binding the bones to themselves reproduces the
  input mesh, so the skinning math/spaces are correct. `FAIL` = stop.
- `bones moved max … (ok)` — the Animator actually moved the bones from bind
  pose. `NOT MOVED -> output==bind` means the edit‑mode Animator did not pose
  (report this; the fix is a Play‑Mode harness).

Expected first targets: `defaultlocalgroup` (Rapi base `c010_00`) and `c12`
(Anis).
