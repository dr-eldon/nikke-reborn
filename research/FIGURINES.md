# FIGURINES — extracting the NIKKE chibi 3D models

Goal: export any chibi model from `../nikke-viewer/assets/chibi` as a `.obj`
(single frame of geometry, no animations) plus its material/texture as a
`.png`. Everything below was verified by actually extracting, decoding and
rendering the assets.

Three pipelines exist. The **bind‑pose** recipe below exports the rest/T‑pose
straight from the bundle in Python. A **posed** pipeline bakes the `idle`
frame 0 into static geometry instead (`## Posed pipeline (idle frame 0)`:
`research/figurines/unity-extractor/` for the meshes + bones,
`research/figurines/extract_textures.py` for the textures,
`research/figurines/bake_materials.py` for the combined material; output in
`research/figurines/extracted/`). A third, **`## Extracting From Game
Sources`**, runs the same posed flow from the game's own `CAB-*.bundle` files
(not the unofficial WebGL build), driven by
`research/figurines/extract_bundles.py`.

## What the asset is

`../nikke-viewer/assets/chibi` is a **Unity WebGL build** of NIKKE's chibi
(SD-character) 3D viewer, Unity `2022.3.9f1`:

```
assets/chibi/
  Build/
    chibi.data            7.9 MB  UnityWebData1.0 container (bootstrap only)
    chibi.wasm            21 MB   the Unity engine (Il2Cpp)
    chibi.framework.js    boot JS (standard createUnityInstance)
    chibi.loader.js       fetches chibi.data/.wasm over plain HTTP — no encryption, no auth
  StreamingAssets/aa/
    settings.json         Addressables settings (local catalog, no remote)
    catalog.json          Addressables catalog (binary "entry data string" format)
    AddressablesLink/link.xml  IL2CPP preserve list: Field.Runtime.SDCharacter.*
    WebGL/*.bundle        196 Unity AssetBundles (~285 MB) — THE MODELS LIVE HERE
```

The game boots the wasm, then Addressables fetches the bundles by key
(the bundle file name, e.g. `c10_01_assets_all`) and instantiates the
`SDCharacter` prefab inside. The whole pipeline is plain HTTP fetches —
there is nothing to decrypt, authenticate or deobfuscate.

**`chibi.data` contains no model content.** It is a `UnityWebData1.0`
container (format reverse-engineered below) holding only bootstrap files:
`data.unity3d` (the empty bootstrap scene, itself a UnityFS file with
scenes/lightmap data/shaders — no meshes), `boot.config`,
`ScriptingAssemblies.json`, `RuntimeInitializeOnLoads.json`,
`Il2CppData/Metadata/global-metadata.dat`,
`Resources/unity_default_resources`. Verified: its object list is
scenes, lightmaps, shaders — zero `Mesh`/`Texture2D` with model data.

### `UnityWebData1.0` container format (reverse-engineered)

```
offset  size  field
0x00    16    magic "UnityWebData1.0\0"
0x10    4     u32 header_end        (0xf0 in chibi.data)
           -- file table, packed until header_end --
        4     u32 blob_offset       (absolute offset of the blob in the file)
        4     u32 blob_size
        4     u32 name_len
        N     char name[name_len]   (no padding, no terminator)
           -- blobs stored sequentially, uncompressed --
```

chibi.data's 6 entries: `data.unity3d` @0xf0 (2,783,328 B),
`RuntimeInitializeOnLoads.json` (557 B), `ScriptingAssemblies.json` (3,129 B),
`boot.config` (93 B), `Il2CppData/Metadata/global-metadata.dat` (4,486,068 B),
`Resources/unity_default_resources` (607,376 B, ends exactly at EOF).

## The bundles

196 bundles, ~1.4 MB each:

| bundle name | count | contents |
|---|---|---|
| `c<id>_assets_all` / `c<id>_<model>_assets_all` | 191 | one character model (SDCharacter prefab) |
| `defaultlocalgroup` | 1 | the default chibi **c010_00** + the shared `c000_00_*` clips + a `nikke_locs` TextAsset |
| `n01`, `n02` | 2 | field NPCs (`field_npc_n01_*` textures; 1–2 SMRs) |
| `si_pack` | 1 | 222 `si_*` UI sprites + 6 4096×2048 icon atlases (5 `si_atlas` + 1 `sactx`) |
| `ui_pack` | 1 | 2 UI textures (`MainButton` 454×458, `DarkPanel` 1584×1514) + 2 sprites |

Bundle naming quirks (all verified):

- The file name drops the leading zero of the character id
  (`c10_01_assets_all.bundle` → objects named `c010_01_*`), but the
  **internal object names always carry the full id**. `c82_01` →
  `c082_01_*`.
- `_00` suffixes are sometimes dropped from the file name (`c110`
  contains `c110_00_*`); `c11_00` keeps its.
- Cross-references happen — a bundle's contents can be another
  character's model: `c130` ships `c131_00_weapon_skin` (a shared weapon
  from c131), `c5034` ships c225's body + weapon, `c5029` ships
  `c5027_00_skin`, `c810_01` reuses c810_**00**'s weapon/pod/sword,
  `c233_01` reuses c233_**00**'s weapon. Always read the actual mesh
  names, not the bundle name.
- Texture names have no pattern at all (`c010_01_0`, `c101_00`,
  `c132_00_1`, `c141_00_weapon`…) — **never guess, follow the PPtrs**.
- c010 has no `_00` file: its base model lives in `defaultlocalgroup`.
- The asset ids are the viewer's asset ids (`c010` = Rapi, `c012` = Anis —
  same space as `l2d.json` / `database/models.json`); see *Character IDs*.

194 bundles contain SkinnedMeshRenderers (the 191 character files +
`defaultlocalgroup` + `n01` + `n02`) covering 139 characters (192
character models incl. the `defaultlocalgroup` base): 99 have one model,
27 two, 13 three.

### Object graph of a model bundle

Every model bundle is self-contained (`m_Dependencies` empty; the
`AssetBundle` manifest's `m_Name` is a build hash, e.g.
`8a38461c…bundle`). Class IDs for 2022.3.9f1 (UnityPy values):

```
GameObject 1        Transform 4          MeshRenderer 23     MeshFilter 33
SkinnedMeshRenderer 137                  Mesh 43            Material 21
Shader 48           Texture2D 28         Sprite 213         AnimationClip 74
Animator 95         AnimatorController 91 AnimatorOverrideController 221
Avatar 90           CapsuleCollider 136  MonoBehaviour 114  MonoScript 115
AssetBundle 142     TextAsset 49
```

```
<id>[_<model>]_var                    root GO (identity): Animator, CapsuleCollider,
                                        3–5 MonoBehaviours (Field.Runtime.SDCharacter.*)
├── <id>_<model>_skin        (GO, identity)   SkinnedMeshRenderer → mesh *_skin   → material <id>_<model>
├── <id>_<model>_weapon_skin (GO, rotated)    SkinnedMeshRenderer → mesh *_weapon_skin → material <id>_<model>_weapon
├── (extra parts: sword/pod/car/acc/Object003…)   only on some models (c810, c101_01, c810_02…)
├── ground_var (identity)                      MeshFilter (unnamed ground-disc mesh) +
│                                              MeshRenderer → material ground → texture ground_NNN
└── Bip001 / Bone004…                      the rig (56–~80 bone GOs; no mesh content)
```

Plus, at bundle scope (not under the root GO): the meshes, materials,
shaders, textures, `Avatar`, `AnimatorController`,
`AnimatorOverrideController`, 31 `AnimationClip`s
(`c000_00_idle`, `c010_01_shot`, … — the animations we skip), and the
bundle manifest.

How many parts (SMRs per bundle): 24 have 1, 156 have 2 (body + weapon),
10 have 3, and 4 have 4–8 (c810 has body/weapon/sword/pod; c82_01 adds
`Object002/3/4`; c810_02 adds `Object003/4/5` + `acc`; `si_pack`/`ui_pack`
have 0). The 3-part bundles: c101_01 (`car`), c110 (two weapons),
c191_01 (`etc_obj`), c200_01 (`tile_01`), c201_01 (`obj_01`), c232 (two
shields), c233_01 (`acc`), c382 (`acc`), c430_02 (`acc`), c71 (two
weapons).

**The model to export = every `SkinnedMeshRenderer` (class 137).** The
ground disc is a `MeshRenderer`+`MeshFilter` (classes 23/33) — a
presentation prop, skip it.

## Mesh format — the two storage modes

`Mesh` (class 43) objects come in two variants; both decode to the same
result. `m_MeshCompression`: `0` = legacy streams, `1` or `3` =
compressed.

### Mode A — compressed (the default: 371 of 387 SMR meshes)

(`m_MeshCompression` is 1 or 3; both decode identically — the value is a
build flag, the data layout is the same. The 194 ground-disc meshes and 16
legacy character/NPC meshes below are the mode-B exceptions.)

All vertex data lives in `m_CompressedMesh`, a set of
`PackedBitVector`s:

```
CompressedMesh
  m_Vertices     PackedBitVector   # positions,  NumItems = 3 × V
  m_Normals      PackedBitVector   # (x, y) only, NumItems = 2 × V
  m_NormalSigns  PackedBitVector   # 1 bit × V, sign of the derived z
  m_Tangents     PackedBitVector   # (x, y), + m_TangentSigns (2 bits × V) — empty here
  m_UV           PackedBitVector   # see UV layout below
  m_Weights      PackedBitVector   # 5-bit ints (0..31, weight = value / 31)
  m_BoneIndices  PackedBitVector   # 6-bit ints, paired with m_Weights
  m_Triangles    PackedBitVector   # indices, BitSize = 11 here (u16 values)
  m_Colors / m_FloatColors          — absent
  m_UVInfo       int               # per-UV-channel layout bits
```

`PackedBitVector`: `m_Data` (bytes), `m_NumItems`, `m_BitSize`,
`m_Start`, `m_Range`. Values are packed **little-endian, bit 0 first**,
`m_Data` length = `ceil(m_NumItems × m_BitSize / 8)`.

Decoding:

```
unpack_ints(i)    # read m_BitSize bits at item i from m_Data (LE bit order)
unpack_floats(i)  = unpack_ints(i) * (m_Range / (2^m_BitSize − 1)) + m_Start
```

(Quantized over `[m_Start, m_Start + m_Range]`; the max code maps exactly
to `start + range`.) `m_VertexCount = m_Vertices.m_NumItems // 3`.

Normals are reconstructed per vertex from `(x, y)` + 1 sign bit:
`z = sqrt(1 − x² − y²)` (0 + renormalize if negative), then `z *= −1`
when the sign bit is `0`.

UV layout — `m_UVInfo` holds 4 bits per channel (ch 0..7 at bits
`4×ch..4×ch+3`); bit 3 = channel present, `dim = 1 + (bits & 3)`.
Channels are packed in order, `dim × V` values each. Seen in the wild:
`0` (no info → first `2×V` = uv0, next `2×V` = uv1), `5` (uv0 only, 2D),
`85` (uv0 + uv1, both 2D — 4×V values total). We only export uv0.

Skinning (weights/bone indices) is packed sparsely: per vertex,
(weight, bone) pairs until the 5-bit weights sum to 31 (or a 4th is
implied). **Not needed for a static frame.**

`m_SubMeshes[i]`: `firstByte` is in *bytes* of u16 indices (so the index
offset is `firstByte // 2`), `indexCount` in index units, `topology 0`
(triangles). One bundle has two submeshes (`c233_01_skin`: 8,094 + 648
indices, both with the same material) — just concatenate the faces.

Example (`c010_01_skin`): 1,769 vertices, 6,507 triangle indices
(2,169 tris), positions 20-bit over ±0.61/2.27/0.73, normals 10-bit,
UV 16-bit, 56 bones, `m_LocalAABB` center (≈0, 1.14, 0.17) extent
(0.61, 1.13, 0.66) — a standing chibi ~2.27 units tall.

### Mode B — legacy streams (16 character/NPC meshes + all ground discs)

The classic stream layout (identical to the game's `.asset` files the
card pipeline already parses — see `unity-viewer/src/unity.rs`):
`m_IndexBuffer` is a byte blob (u16 LE, `m_IndexFormat 0`),
`m_VertexData.m_DataSize` is the concatenated per-stream vertex blob,
`m_Channels` lists (slot, offset, format, stream) with stream starts
8-byte aligned and each vertex `round4(max(offset + dim × elem_size))`
wide; formats `0` = f32, `1` = f16, `10` = f32 blend weights.
`c131_01_skin`: 1,977 verts / 2,644 tris, f32 positions + normals in
stream 0, f16 uv0 in stream 1, f16 uv1 + f32 blend weights in stream 2.

The 16 mode-B character/NPC meshes are: the `_01` models of c022, c131,
c202, c212 and c352 (body + weapon each = 10), plus the six field-NPC
meshes `field_npc_{collector,femalecommander,malecommander,massnikke,
fakerapture,unknown}_001` (c950/c951/c952/c953/c955/c958). Every
ground-disc mesh is mode B as well. `MeshHandler.process()` handles both
modes, so the extractor above is identical for all of them.

Both modes: max vertex count across all 387 SMR meshes is **5,791**
(fits u16 indexing; `m_Use16BitIndices` true).

### What the geometry means (single frame)

The stored mesh data is the **bind pose** (rest geometry, pre-skinning) —
a valid single static frame. The 31 `AnimationClip`s (+ `Animator`/
`AnimatorOverrideController`) would deform it via bone tracks; the recipe
below ignores all of that and exports the rest frame. That is exactly what
the reference 3D chibi viewer shows as its still ("Only a T-Pose, no
animations", per the viewer's `notice.html`), so the exported frame matches
what ships. The posed pipeline (`## Posed pipeline (idle frame 0)`) instead
*uses* the `Animator` to sample the `idle` frame 0 and bake it.

The extractor writes **one OBJ per `SkinnedMeshRenderer`, in that part's
local (bind) space** — the raw vertex data, no transform applied. That is
correct for a single part. To compose a full model (body + weapon +
accessories) into one OBJ you must place each part with its SMR's local
transform, read from the SMR's `GameObject → Transform`
(`m_LocalPosition/Rotation/Scale`). Body SMRs are identity; weapon/pod/
accessory SMRs are rotated (c010_01 weapon: quat (−0.7071, 0, 0, 0.7071)
= 90° about X). Bake each part's transform into its vertices before
concatenating, or keep the parts as separate OBJs and position them in
the consumer.

## Texture format

766 `Texture2D`s across the bundles. Formats (Unity enum):

| format | count | what | decode |
|---|---|---|---|
| 12 `DXT5` (BC3) | 571 | all model albedos (body 512², weapon 256², 3 × 1024²), atlases | BCn → RGBA |
| 3 `RGB24` | 193 | rim ramps `SDToon_Tex_RimDefault_NNN` (256×2) | → RGB |
| 4 `RGBA32` | 2 | ui_pack | raw |

All `m_ColorSpace = 1` (sRGB). Mip counts: 1 for all model textures
(the two 9/10-mip ones are si_pack atlases; only mip 0 is ever needed).
Sizes: 512² × 398, 256² × 163, 256×2 × 193, 1024² × 3, 4096×2048 × 6,
128², 454×458, 1584×1514.

The image bytes are the texture object's `m_ImageData` (a *stream
offset*, not inline bytes — go through the object's
`get_image_data()`), decoded with Pillow's native BCn support
(`Image.frombytes("RGBA", (w, h), data, "bcn", 3)` for DXT5). Verified:
body albedos come out 98% non-black, fully opaque RGBA.

## Materials and shaders

`Material` (21): one per part (body, weapon, ground).
`m_SavedProperties.m_TexEnvs` (a list of `(name, UnityTexEnv)`; the
texture PPtr is `UnityTexEnv.m_Texture`):

- body/weapon materials → `_MainTex` (the albedo to export) and
  `_RimTex` (the 256×2 rim ramp);
- ground material → `_MainTex` → `ground_NNN`;
- the two ui_pack materials carry a URP-style set (`_BaseMap`, …) —
  ignore.

The shader PPtr resolves to a `Shader` (48) whose `m_Name` is empty and
`compressedBlob` is Unity's compressed-shader container. Two shaders per
bundle, decodable to a text dump (UnityPy `export_shader`):

- `NK/Unlit/Field/NK_Field_SDToon` — the character toon shader (unlit;
  does rim/ramp shading from `_RimTex` + material floats);
- `NK/Unlit/FX/NK_Vfx_blend` — the ground/unlit shader.

Not needed for an albedo `.png`; recorded for completeness (the material
also carries toon params: `_RimPower`, `_RimRange`, `_RampPower`,
`_LightDir`, `_RampColor`, … in `m_SavedProperties.m_Floats`/`m_Colors`).

## Coordinate convention / OBJ output

Unity is left-handed (Y-up). The pipeline's existing OBJ convention
(`unity-viewer/src/obj.rs`, `mesh-convert`) is: file holds
`(−x_unity, y_unity, z_unity)` positions/normals (X-negated) and
`(u, 1 − v)` UVs; the wgpu loader applies a 180° Y rotation and its
position mapping at load, which round-trips exactly to the raw Unity
coordinates (verified numerically: file → load → stored == raw). Both
extractors write OBJs in that same convention so they render identically
to the pipeline's existing in-game `.obj` assets and open unmirrored in
Blender. Winding is written as-is (the decompressed triangle order is
Unity's native front-face order, `_Cull = 2` back).

## Working extraction recipe (verified)

Python, using the project's existing deps (`UnityPy 1.25.4`,
`texture2ddecoder`, `Pillow` — all already in `pyproject.toml` /
`uv.lock`):

```python
import UnityPy, os
from UnityPy.helpers.MeshHelper import MeshHandler
from UnityPy.export.Texture2DConverter import get_image_from_texture2d

def extract(bundle: str, out: str):
    os.makedirs(out, exist_ok=True)
    env = UnityPy.load(bundle)                      # UnityFS + serialization
    objs = {o.path_id: o for o in env.objects}
    name = lambda pid: objs[pid].read().m_Name if pid in objs else None

    # material -> its _MainTex texture name (the albedo to pair with)
    mat_main = {}
    for o in env.objects:
        if o.type == 21:
            d = o.read()
            mat_main[o.path_id] = next(
                (name(te.m_Texture.path_id)
                 for n, te in d.m_SavedProperties.m_TexEnvs
                 if n == "_MainTex" and te.m_Texture), None)

    # one OBJ per SkinnedMeshRenderer (bind pose, no animation)
    for o in env.objects:
        if o.type != 137:
            continue
        smr = o.read()
        mesh = objs[smr.m_Mesh.path_id].read()
        mat = smr.m_Materials[0] if smr.m_Materials else None
        h = MeshHandler(mesh); h.process()          # decompresses BOTH modes
        lines = [f"# {mesh.m_Name}", f"o {mesh.m_Name}"]
        for x, y, z in h.m_Vertices:                # raw Unity (LH)
            lines.append(f"v {-x:.6f} {y:.6f} {z:.6f}")       # pipeline convention
        for u, v in (getattr(h, "m_UV0", None) or []):
            lines.append(f"vt {u:.6f} {1.0 - v:.6f}")
        for nx, ny, nz in (h.m_Normals or []):
            lines.append(f"vn {-nx:.6f} {ny:.6f} {nz:.6f}")
        for tri in h.get_triangles():               # all submeshes, native order
            for a, b, c in tri:
                lines.append(f"f {a+1}/{a+1}/{a+1} {b+1}/{b+1}/{b+1} {c+1}/{c+1}/{c+1}")
        open(f"{out}/{mesh.m_Name}.obj", "w").write("\n".join(lines) + "\n")
        print(f"{mesh.m_Name}.obj  (uses {mat_main.get(mat.path_id) if mat else None}.png)")

    # every Texture2D -> PNG (DXT5/RGB24/RGBA32 all decode)
    for o in env.objects:
        if o.type == 28:
            d = o.read()
            get_image_from_texture2d(d).save(f"{out}/{d.m_Name}.png")
```

Notes:

- The `print` reports each OBJ's paired albedo PNG (via the part's
  material `_MainTex`), so you know which texture goes with which mesh.
- `MeshHandler.process()` handles compressed **and** legacy meshes;
  `get_triangles()` slices per submesh (`firstByte // 2`).
- `get_image_from_texture2d(tex)` = `parse_image_data(tex.get_image_data(),
  tex.m_Width, tex.m_Height, tex.m_TextureFormat, version, platform,
  m_PlatformBlob, flip=True)`; flip is on by default (top row first →
  bottom-left origin), which matches the pipeline's UV convention.
- Runtime: ~0.7 s per bundle (most of it `UnityPy.load`); all 196 bundles
  ≈ 2 min. The pure-Python `unpack_ints` is the only slow part.
- `si_pack`/`ui_pack` have no SMRs (skip for figurines); the ground disc
  is a `MeshRenderer`/`MeshFilter` (class 23/33), not a 137, so it is
  already excluded.

## Verified results

Extracted and render-checked (`unity-viewer` headless, RTX 5090):

| model | mode | OBJ | tris | material → PNG |
|---|---|---|---|---|
| c010_01 (default skin) | A | 1,769 v | 2,169 | `c010_01` → `c010_01_0.png` 512² RGBA |
| c010_01 weapon | A | 357 v | 255 | `c010_01_weapon` → `c010_01_weapon_0.png` 256² |
| c110_00 (3-part: two weapons) | A | 1,808 v | 2,333 | `c110_00` → `c110_00_0.png` 512² |
| c022_01 | B | 1,814 v | 2,319 | `c022_01` → `c022_01.png` 512² |
| c131_01 | B | 1,977 v | 2,644 | `c131_01` → `c131_01_1.png` 512² |
| c955 (field NPC) | B | 2,777 v | 2,785 | `field_npc_fakerapture_001` → `…_001.png` 512² |
| c5038_00 (1-part model) | A | 1,500 v | 1,908 | `c5038_00` → `c5038_00.png` 512² |

Render of `c010_01_skin.obj` + `c010_01_0.png`: coherent standing chibi
silhouette spanning 90% of the frame, 8,266 distinct colors in the figure
region (texture applied, not flat). The legacy-mode bundles (c022_01,
c955) and the ground disc + rim ramp also render coherently.

The early worked samples — Rapi (base model from `defaultlocalgroup`) and
Anis (bundle `c12`): per-part bind-pose OBJs + albedo PNGs, a full-model
composite (body + weapon with SMR transforms baked into a combined 768×512
albedo, weapon UVs remapped into the right region), a rendered `preview.png`
of each — no longer exist on disk. They were superseded by the full posed
extraction, which covers every bundle in `research/figurines/extracted/`
(both characters included).

## Gotchas (all hit and fixed)

- UnityPy 1.25 field names: `m_MipCount` (not `m_MipsCount`),
  `Texture2D.image_data` is the **stream offset int** (use
  `get_image_data()`), `m_TexEnvs` is a **list of tuples**
  (`(name, UnityTexEnv)`), the PPtr is `UnityTexEnv.m_Texture`,
  `GameObject.m_Component` is a list of `ComponentPair`
  (`.component` PPtr), `Transform` has no `m_Name` (follow
  `m_GameObject`).
- `Shader.m_Name` is empty — the name is inside `compressedBlob`
  (recoverable via `export_shader`).
- The compressed-mesh `VertexData` (`m_VertexData`) is **empty**
  (`m_DataSize` b"", 0 channels) for compressed meshes — all the data is
  in `m_CompressedMesh`; don't try the stream path.
- `m_Vertices.m_NumItems` is 3×V (scalar count), not V — the vertex
  count is `NumItems // 3`.
- Bundle file name ≠ internal id (leading zero; `_00` drop; cross-model
  sharing) — derive everything from object names/PPtrs.
- Don't parse the table in `chibi.data` assuming fixed-size entries:
  names are variable-length with no padding.
- `m_UVInfo` (not `m_UV.info`) controls the packed UV layout; handle
  `0`, `5` and `85` (all seen).
- Normals store (x, y) + a z-sign bit, not three components.
- Submesh `firstByte` is in u16 **bytes** even for compressed meshes.

## Posed pipeline (idle frame 0)

The recipe above exports the **bind pose** (rest/T‑pose). A second pipeline
bakes the **`idle` animation's frame 0** into static geometry, for a card that
shows the chibi in its natural standing pose. It can't reuse the Python pass:
the `idle` pose lives in humanoid/muscle `AnimationClip`s that the `Animator`
retargets onto the bones, so it needs the real engine.

**Meshes + bones — Unity (C#).** `research/figurines/unity-extractor/Assets/ChibiPosedExtractor.cs`
is a one‑time editor tool (menu **NIKKE → Extract Chibi (Idle Frame 0)**, also
runnable headless via `-executeMethod ChibiPosedExtractor.Extract`). Per bundle
it instantiates the `SDCharacter`, sets the `Animator` to `AlwaysAnimate`,
drives to the default (idle) state's frame 0 (`Play(stateHash, 0, 0)` +
`Update(0)`), and reads the posed vertices/normals **verbatim** from the
engine: `SkinnedMeshRenderer.BakeMesh` runs the engine's own skinning and
hands back the part in the SMR's local space (no re‑implemented blend math).
Each part is then moved to **world space** by the SMR's **rigid** transform —
`TRS(position, rotation, 1)`, i.e. the SMR's `localToWorldMatrix` **with the
scale dropped** (the raw mesh is Z‑up in mesh‑local space; baking to world
space puts the character in the engine's Y‑up world frame). The scale is
excluded on purpose: some weapon SMRs carry a non‑uniform authoring scale
(c810_00's sword SMR is scaled ×1.734 in z and its carrier sits at y≈2.75)
and applying it shears the baked part — the rigid part alone is what lands
every weapon in the hand across all 193 characters. Output, per character, to
`research/figurines/extracted/<bundle_id>/` (the extractor's `CHIBI_OUT_DIR`,
with `ASSETS_DIR` supplying the bundle dir — both set by
`research/figurines/extract.py`, which also runs the texture and bake
passes):

- `<id>_posed.obj` — **one combined OBJ per character**: every
  `SkinnedMeshRenderer` (body, weapon, …) baked into a single `o <id>` object,
  vertex indices offset per part. Convention: positions/normals **X‑negated**
  (`(−x, y, z)`, matching the reference `RedHood.obj` and the `wgpu` load
  mapping), UVs raw `(u, v)` (the bake pass remaps them into the combined
  atlas), and the triangle order **reversed** — the
  X‑negation is a reflection, so the order must flip to keep the winding
  consistent (front faces stay front).
- `posed_bones.json` — posed + bind bone world matrices per part (world space),
  plus each part's `_MainTex` **albedo name** (pairs the mesh with its texture).
- `<id>_posed.png` — the combined **albedo atlas**, the character's
  single final material (bake pass below).

**Textures — Python (static).** The bundle `Texture2D`s are **not readable**
from the editor: `EncodeToPNG` needs CPU pixel access, which for a
non‑readable GPU texture requires a `RenderTexture` blit → a graphics context.
This box is headless with no working GLX, so the pixels are decoded straight
from the bundle instead — `research/figurines/extract_textures.py`
(UnityPy `get_image_from_texture2d`, the same decoder as the recipe above)
writes the albedo / weapon / ground / rim PNGs into the same dirs. The
bundle dir is not hardcoded: it comes from `ASSETS_DIR` in `.env` (the
`nikke-viewer` assets root, `ASSETS_DIR/chibi/StreamingAssets/aa/WebGL`).
`si_pack`/`ui_pack` are skipped (UI, no character).

**Materials — Python (bake).** The combined OBJ's parts still carry
per‑texture UVs, so a character would need one material per part.
`research/figurines/bake_materials.py` composites the part albedos into a
single atlas and rewrites the OBJ's UVs into it. Layout: the parts in
`posed_bones.json` order sit left‑to‑right in a row at native size,
bottom‑aligned — width `W = Σ wᵢ`, height `H = max hᵢ` (512² for a body only,
up to 2304×512 for multi‑weapon characters). Each part's UV `(u, v)` maps to
`(u·wᵢ + xᵢ)/W, v·hᵢ/H` — the bottom‑aligned paste keeps the
viewer's `row = (1−v)·size` sampling convention. Source UVs slightly outside
`[0, 1]` (143 vertices across 32 bundles — artist bleed) are clamped first,
so the atlas never samples a neighbouring part or the transparent margin. The
OBJ is rewritten in place: the `v`/`vn`/`f` blocks stay byte‑identical, the
remapped `vt` lines are written at 12‑decimal precision, and the header notes
the atlas — which also guards against a second bake. Output: `<id>_posed.png`
(RGBA, transparent margin); the OBJ + atlas pair renders the whole character
with one material. Verified per vertex: all 465,835 remapped UVs round‑trip
to the exact source pixel (vertices on texture‑edge / pixel‑gridline
boundaries excluded, where the pixel pick is inherent to the coordinate).

**Self‑checks (in `research/figurines/extracted/extract.log.txt`, per
character):**
- `bones moved max … (ok)` — the `Animator` actually moved the bones off the
  bind pose. `NOT MOVED -> output==bind` would mean the edit‑mode `Animator`
  didn't pose (fix: a Play‑mode harness).

**Result (verified):** 194 character dirs in `research/figurines/extracted/` — 194
combined posed OBJs, 194 valid `posed_bones.json`, 194 `<id>_posed.png`
atlases, plus the albedo / weapon / ground / rim PNGs.
`ok=193 warn=1 skip=2`: `si_pack`/`ui_pack` (no character)
are the skips; `c955` (field NPC) is the `warn` — its `Animator` didn't move
off bind, so its OBJ is the bind pose.

**Winding / orientation.** Verified against the reference `RedHood.obj`
(3rd‑party Blender export of `c470`): Y‑up, consistent front winding, a single
combined object, and matching X range. The X‑negation is what keeps left/right
correct (without it the model is mirrored); the triangle‑order reversal
compensates so the winding stays consistent. A handful of characters (c140_01/
02, c180_00, c192, c233_00, c450, c5046, c70_00, c812) carry **source‑data**
back‑wound faces — a few faces in the source mesh are wound opposite their
stored normals. Since `RedHood.obj` is clean (300/300), these are source
artifacts, not extraction bugs; we keep the source winding as‑is (the renderer
handles back‑faces).

**C# gotchas hit (Unity 2022.3.9f1, verified by reflection on the real ref
assemblies):**
- `System.IO.Path.GetFileNameWithoutSuffix` is **absent** in this runtime — use
  `GetFileName` + strip the extension.
- `AnimatorStateInfo` exposes only hashes (`fullPathHash`, `shortNameHash`,
  `nameHash`), **no** `fullPathName` string — test `shortNameHash ==
  Animator.StringToHash("idle")`.
- `BoneWeight` bone indices are `boneIndex0..3` (not `bone0..3`); weights are
  `weight0..3`.
- `AnimatorController` / `AnimatorState` / `AnimatorStateMachine` don't resolve
  via `Assembly.LoadFrom` in a minimal .NET host (base‑type deps), so the idle
  state is reported as a hash rather than walked from the controller.
- `SkinnedMeshRenderer.BakeMesh` is `void BakeMesh(Mesh)` in this version —
  no zero‑arg overload; pass a destination `Mesh`, read `vertices`/`normals`,
  then `DestroyImmediate` it. The result is in the SMR's **local** space —
  transform it out with the SMR's rigid transform (see above).

## Extracting From Game Sources

The pipelines above read the **unofficial WebGL build**
(`../nikke-viewer/assets/chibi` — 196 plain UnityFS bundles). A third source
is the **game's own bundles**: `CAB-<32‑hex>.bundle` files pulled from the
NIKKE client. Same chibi models, but packaged for the game — the character's
`Animator` is an `AnimatorOverrideController` (class 221) whose base the
engine binds at runtime, so it loads **"not valid"** standalone and the
`Animator` machine can't be driven. The posed frame is therefore applied
directly with `AnimationClip.SampleAnimation` on the character's `<id>_idle`
muscle clip. Verified end‑to‑end on `c513_00`: one bundle dir → posed OBJ +
`posed_bones.json` + albedo atlas, **byte‑identical** to a manual run.

**Layout + run.** Drop a character's bundles in
`research/figurines/bundles/<character_id>/` (one dir per character — the
extractor loads every `CAB-*.bundle` in the dir, so two characters can't
share one) and run:

```
cd research/figurines && uv run python extract_bundles.py
```

`extract_bundles.py` is the single entry point. It scans `bundles/*/`, **skips
any `<id>` already in `extracted/`** (marker `extracted/<id>/posed_bones.json`),
and per new character: finds the `<id>_idle` clip → writes the idle variant →
runs the Unity pose pass (one `Unity -batchmode` per character, isolated so one
bad bundle can't abort the batch) → decodes the albedo `Texture2D`s (UnityPy) →
bakes the atlas. Output lands in `research/figurines/extracted/<id>/` with the
same files and OBJ convention as the posed pipeline above (`<id>_posed.obj`,
`posed_bones.json`, `<id>_posed.png` + the albedo/weapon/ground/rim PNGs).
Re‑running is incremental — only newly dropped characters are touched.

**Which bundles to copy.** The minimum is the **mesh/root bundle** (the one
whose main asset is the `<id>_var` GameObject — self‑contained: root,
`Avatar`, meshes, materials and the albedo `Texture2D`s all live in it) **plus
the idle‑clip bundle** (the one holding the `<id>_idle` `AnimationClip`,
separate from the mesh bundle). For `c513_00` that is `CAB-226f…`
(root/avatar/mesh/textures) + `CAB-889b…` (all 15 clips). In practice just copy
the **whole set** the client loads for the character: the pipeline is lenient —
it skips truncated/corrupt bundles and ignores the ground/shader extras — so
there is nothing to hunt for. The only hard requirement is that the set has a
`<id>_var` root and an `<id>_idle` clip.

**The pose — why `SampleAnimation`.** `CabPosedExtractor.cs`
(`-executeMethod CabPosedExtractor.Extract`) instantiates
the `<id>_var` root and applies the clip with `idleClip.SampleAnimation(inst,
0.5f)` — a sampled idle frame (t = 0.5 s; t = 0 crashed the native sampler).
The muscle channels retarget onto the bones via the root `Animator`'s
**auto‑resolved in‑bundle `Avatar`** (the same reason the WebGL posed pipeline
needs the real engine — an `idle` pose is a humanoid muscle clip, not bind
geometry). Two things keep it from segfaulting (`signo 11`, null deref):
- **Warm‑up.** The root's own controller is the broken 221, so before sampling
  the script sets it to the WebGL provider's valid controller (`c043_00`),
  `Play`s + `Update`s it 10× to initialise the native animation state, then
  disables the `Animator` and destroys the legacy `Animation` component.
  `SampleAnimation` on a never‑initialised animator crashes.
- **The `Avatar` must be in‑bundle and PPtr‑referenced by the root** (true for
  the game's character template) — that is what the muscle clip maps onto.

**The idle variant.** `SampleAnimation` wants the `<id>_idle` clip to be the
bundle's *main* asset (the extractor loads `GetAllAssetNames()[0]`), but in the
client it is one of ~15 clips. `patch_cab.py` rewrites the bundle's single
main‑asset `PPtr` (the unique `{file_id=0, path_id, 8×0}` record in the
manifest region) to the `<id>_idle` clip's `path_id`, and stamps the `CAB-`
identity hash's last 4 hex chars with `1d1e` so Unity treats the variant as a
distinct bundle (no cache collision with the original). `extract_bundles.py`
writes it to `bundles/<id>/.patched/<bundle>.idle.bundle`; the extractor
auto‑discovers `*.idle.bundle` there.

**Files.** `extract_bundles.py` (orchestrator) · `patch_cab.py` (idle‑variant
patcher) · `unity-extractor/Assets/CabPosedExtractor.cs` (the pose pass;
reuses `ChibiPosedExtractor.ProcessCharacter` for the LBS‑bake + OBJ/JSON
write and `bake_materials.py` for the atlas).

**Gotchas (hit and fixed).**
- The character's 221 override loads "not valid" — its base controller isn't
  in the character's bundles (the engine binds it at runtime), so the
  `Animator` machine can't drive it; `SampleAnimation` is the workaround.
- `SampleAnimation` segfaults on a cold animator — the warm‑up above is
  mandatory; t = 0.0 also crashes the native sampler, hence 0.5.
- The `<id>_idle` clip is in a **separate bundle** from the mesh/root — copying
  only the mesh bundle yields a root with no pose to sample.
- Truncated client bundles (declared size @0x1E `>` actual length) are skipped,
  not fatal; a stray/partial `.idle.bundle` at the bundle‑dir root destabilised
  `Instantiate` until removed — variants belong only in `.patched/`.
- One dir per character: the extractor globs `CAB-*.bundle` in
  `CAB_BUNDLE_DIR`, so mixed characters collide on the `*_var` root.

## Character IDs

Resolved. The chibi asset id space **is** the viewer's asset id space
(same zero-padded ids as `../nikke-viewer/assets/l2d/<id>` and this
project's `database/models.json`): bundle `c10_01` → internal `c010_01` →
character `c010` = **Rapi**, model 01 ("Rapi_old" per `models.json`).
Anis is `c012`, not `c010` — earlier "mismatch" was searching the
character table without the leading zero.

- The 192 character model bundles (191 files + `defaultlocalgroup`)
  group under 139 ids; names come from `database/characters.json`
  (313 entries).
- `defaultlocalgroup` = `c010_00`, Rapi's base model (the default
  chibi), plus the shared `c000_00_*` clips and a `nikke_locs`
  TextAsset.
- Ranges: `c0xx`–`c4xx` the standard named cast; `c500` = Elegg (a named
  event character, full 2-part model); the `c50xx` block (c5028–c5049)
  and all of `c95x` are **field NPCs** (background characters) — several
  are literally mesh-named `field_npc_…` — which is why most of them are
  absent from the curated `database/characters.json`. `n01`/`n02` are
  further field NPCs.
- The 23 bundles not in the project DB (c5028–c5049, c950/953/955/958)
  are extractable regardless; they just have no curated name.

Full inventory in [Appendix A](#appendix-a-bundle-inventory).

Resolved follow-ups:

- The 24 one-part bundles are **genuinely weaponless**: none contains a
  weapon mesh or material anywhere in the bundle (verified for all 24).
  "No weapon" is the shipped content, not a missing reference. They are
  exactly the field-NPC / background block above plus n01.
- `n01` = `field_npc_n01_001` (1 part), `n02` = `field_npc_n02_001`
  (body + weapon) — generic field-NPC ids, no character identity.

## Appendix A — bundle inventory

All 196 bundles; `— *` = field NPC / background character, not in
`database/characters.json` (extractable regardless).

| bundle | character | model |
|---|---|---|
| `c810_00` | 2B | 00 |
| `c810_01` | 2B | 01 |
| `c810_02` | 2B | 02 |
| `c811_00` | A2 | 00 |
| `c811_01` | A2 | 01 |
| `c811_02` | A2 | 02 |
| `c310_00` | Ade | 00 |
| `c172` | Admi | base |
| `c191_00` | Alice | 00 |
| `c191_01` | Alice | 01 |
| `c351` | Anchor | base |
| `c12` | Anis | base |
| `c15` | Anis: Sparkling Summer | base |
| `c121` | Anne: Miracle Fairy | base |
| `c432` | Aria | base |
| `c60_00` | Belorta | 00 |
| `c381` | Biscuit | base |
| `c270_00` | Blanc | 00 |
| `c270_01` | Blanc | 01 |
| `c70_00` | Brid | 00 |
| `c70_01` | Brid | 01 |
| `c70_02` | Brid | 02 |
| `c80_00` | Centi | 00 |
| `c80_01` | Centi | 01 |
| `c311` | Cocoa | base |
| `c110` | Crow | base |
| `c40_00` | D | 00 |
| `c043_00` | D: Killer Wife | 00 |
| `c20` | Delta | base |
| `c72_00` | Diesel | 00 |
| `c72_01` | Diesel | 01 |
| `c72_02` | Diesel | 02 |
| `c202_00` | Dolla | 00 |
| `c202_01` | Dolla | 01 |
| `c233_00` | Dorothy | 00 |
| `c233_01` | Dorothy | 01 |
| `c101_00` | Drake | 00 |
| `c101_01` | Drake | 01 |
| `c101_02` | Drake | 02 |
| `c500_00` | Elegg | 00 |
| `c90_00` | Emma | 00 |
| `c90_01` | Emma | 01 |
| `c90_02` | Emma | 02 |
| `c241` | Epinel | base |
| `c291` | Ether | base |
| `c92` | Eunhwa | base |
| `c210_00` | Exia | 00 |
| `c210_01` | Exia | 01 |
| `c210_02` | Exia | 02 |
| `c951` | Faceless NPC 12 | base |
| `c952` | Faceless NPC 13 | base |
| `c242` | Folkwang | base |
| `c142_00` | Frima | 00 |
| `c142_01` | Frima | 01 |
| `c180_00` | Guillotine | 00 |
| `c180_01` | Guillotine | 01 |
| `c400` | Guilty | base |
| `c230_00` | Harran | 00 |
| `c230_01` | Harran | 01 |
| `c352_00` | Helm | 00 |
| `c352_01` | Helm | 01 |
| `c353` | Helm: Aquamarine | base |
| `c802` | Himeno | base |
| `c231` | Isabel | base |
| `c111` | Jackal | base |
| `c150_00` | Julia | 00 |
| `c150_01` | Julia | 01 |
| `c100` | Laplace | base |
| `c382` | Leona | base |
| `c82_00` | Liter | 00 |
| `c82_01` | Liter | 01 |
| `c82_02` | Liter | 02 |
| `c190` | Ludmilla | base |
| `c194` | Ludmilla: Winter Owner | base |
| `c181_00` | Maiden | 00 |
| `c181_01` | Maiden | 01 |
| `c800_00` | Makima | 00 |
| `c800_01` | Makima | 01 |
| `c321` | Marciana | base |
| `c13` | Marian | base |
| `c130` | Mary | base |
| `c132` | Mary: Bay Goddess | base |
| `c350_00` | Mast | 00 |
| `c350_01` | Mast | 01 |
| `c102_00` | Maxwell | 00 |
| `c102_01` | Maxwell | 01 |
| `c61_00` | Mica | 00 |
| `c62` | Mica: Snow Buddy | base |
| `c161` | Mihara | base |
| `c141_00` | Milk | 00 |
| `c141_01` | Milk | 01 |
| `c32_00` | Miranda | 00 |
| `c260_00` | Modernia | 00 |
| `c260_01` | Modernia | 01 |
| `c281` | Moran | base |
| `c120` | N102 | base |
| `c450` | Naga | base |
| `c11_00` | Neon | 00 |
| `c11_01` | Neon | 01 |
| `c14` | Neon: Blue Ocean | base |
| `c380` | Nero | base |
| `c193` | Neve | base |
| `c261` | Nihilister | base |
| `c232` | Noah | base |
| `c271_00` | Noir | 00 |
| `c271_01` | Noir | 01 |
| `c430_00` | Noise | 00 |
| `c430_01` | Noise | 01 |
| `c430_02` | Noise | 02 |
| `c212_00` | Novel | 00 |
| `c212_01` | Novel | 01 |
| `c212_02` | Novel | 02 |
| `c812` | Pascal | base |
| `c131_00` | Pepper | 00 |
| `c131_01` | Pepper | 01 |
| `c30_00` | Poli | 00 |
| `c30_01` | Poli | 01 |
| `c801` | Power | base |
| `c170_00` | Privaty | 00 |
| `c170_01` | Privaty | 01 |
| `c170_02` | Privaty | 02 |
| `c313_00` | Privaty: Unkind Maid | 00 |
| `c302` | Product 08 | base |
| `c303` | Product 12 | base |
| `c307` | Product 23 | base |
| `c402` | Quency | base |
| `c33` | Quiry | base |
| `c10_01` | Rapi | 01 |
| `c10_02` | Rapi | 02 |
| `defaultlocalgroup` | Rapi | default chibi (c010_00) + shared clips |
| `c221` | Rapunzel | base |
| `c470` | Red Hood | base |
| `c392` | Rei | base |
| `c280` | Rosanna | base |
| `c200_00` | Rupee | 00 |
| `c200_01` | Rupee | 01 |
| `c203` | Rupee: Winter Shopper | base |
| `c282_00` | Sakura | 00 |
| `c282_01` | Sakura | 01 |
| `c222` | Scarlet | base |
| `c225` | Scarlet: Black Shadow | base |
| `c907` | Shifty | base |
| `c22_00` | Signal | 00 |
| `c22_01` | Signal | 01 |
| `c401` | Sin | base |
| `c220` | Snow White | base |
| `c224` | Snow White: Innocent Days | base |
| `c312` | Soda | base |
| `c300` | Soldier EG | base |
| `c301` | Soldier FA | base |
| `c306` | Soldier OW | base |
| `c71` | Soline | base |
| `c140_00` | Sugar | 00 |
| `c140_01` | Sugar | 01 |
| `c140_02` | Sugar | 02 |
| `c451` | Tia | base |
| `c192` | Tove | base |
| `c91` | Vesti | base |
| `c112_00` | Viper | 00 |
| `c112_01` | Viper | 01 |
| `c431` | Volume | base |
| `c201_00` | Yan | 00 |
| `c201_01` | Yan | 01 |
| `c171` | Yulha | base |
| `c160_00` | Yuni | 00 |
| `c160_01` | Yuni | 01 |
| `c304` | iDoll Flower | base |
| `c305` | iDoll Ocean | base |
| `c308` | iDoll Sun | base |
| `c5028` | — * | base |
| `c5029` | — * | base |
| `c5030_00` | — * | 00 |
| `c5030_01` | — * | 01 |
| `c5034` | — * | base |
| `c5035` | — * | base |
| `c5037` | — * | base |
| `c5038` | — * | base |
| `c5039` | — * | base |
| `c5040_00` | — * | 00 |
| `c5041_00` | — * | 00 |
| `c5042_00` | — * | 00 |
| `c5043_00` | — * | 00 |
| `c5044_00` | — * | 00 |
| `c5045` | — * | base |
| `c5046` | — * | base |
| `c5047` | — * | base |
| `c5048` | — * | base |
| `c5049` | — * | base |
| `c950` | — * | base |
| `c953` | — * | base |
| `c955` | — * | base |
| `c958` | — * | base |
| `n01` | — | field NPC |
| `n02` | — | field NPC |
| `si_pack` | — | UI atlas (no SMR) |
| `ui_pack` | — | UI atlas (no SMR) |
