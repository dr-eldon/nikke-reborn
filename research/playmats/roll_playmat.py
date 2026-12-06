"""Roll the flat NIKKE playmat into a compact spiral scroll.

The game's `PlayMatFlat_Mesh.obj` is a dense slab: thousands of triangles
across a featureless flat top, a curled end, and rounded corners. This
rebuilds the playmat as the minimal shape that reads the same — a rounded
rectangle of the measured width/depth/thickness — and curls it into an
Archimedean spiral (one layer per turn, the way a real mat rolls), so the
artwork wraps the scroll instead of sitting on a flat sheet. `--layer-gap`
sets the spacing between rolls as a fraction of the mat thickness
(0.1 = 10% apart).

Dimensions are measured from the flat mesh; the artwork UV layout is the
linear map the flat mesh's own top/bottom faces carry, so the generated
texture lands on the roll exactly where it landed on the sheet.

    blender --background --python research/playmats/roll_playmat.py -- \
        [--out research/playmats/PlayMatRolled_Mesh.obj] \
        [--corner-radius 0.15] [--core-radius 0.05] \
        [--thickness-scale 1.0] [--layer-gap 0.1] \
        [--segments 160] [--depth-segments 10]
"""

import argparse
import math
import pathlib
import sys

import bpy

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parent.parent
FLAT_MESH = ROOT / "assets" / "meshes" / "PlayMatFlat_Mesh.obj"
DEFAULT_OUT = HERE / "PlayMatRolled_Mesh.obj"

# The flat mesh's artwork UV layout, fitted from its own faces:
#   top (art):    u = -0.20507 x + 0.50002,  v = 0.18734 z + 0.70903
#   bottom (rubber): u = -0.07440 x + 0.19172,  v = 0.08715 z + 0.14292
#   walls: a single point in the dark cap band.
TOP_UV = (-0.20507, 0.50002, 0.18734, 0.70903)
BOTTOM_UV = (-0.07440, 0.19172, 0.08715, 0.14292)
WALL_UV = (0.4849, 0.1789)


def measure_flat(path):
    """Return (width, depth, thickness, x_min, y_min, z_min) of the flat mesh."""
    xs, ys, zs = [], [], []
    for line in path.read_text().splitlines():
        if line.startswith("v "):
            _, x, y, z = line.split()[:4]
            xs.append(float(x))
            ys.append(float(y))
            zs.append(float(z))
    width = max(xs) - min(xs)
    depth = max(zs) - min(zs)
    thickness = max(ys) - min(ys)
    return width, depth, thickness, min(xs), min(ys), min(zs)


def spiral_angle(arc, pitch, core):
    """Wrap angle after rolling *arc* length of mat onto a *core*-radius core.

    The neutral axis is an Archimedean spiral r(θ) = core + (pitch/2π)θ, so
    one full turn adds *pitch* to the radius (mat thickness plus any layer
    gap). Arc length is s(θ) = core·θ + (pitch/4π)θ²; this inverts it.
    """
    if pitch < 1e-9:
        return arc / max(core, 1e-9)
    return (2.0 * math.pi / pitch) * (
        math.sqrt(core * core + (pitch / math.pi) * arc) - core
    )


def spiral_radius(angle, pitch, core):
    return core + (pitch / (2.0 * math.pi)) * angle


def build(options):
    width, depth, thickness, x_min, _y_min, _z_min = measure_flat(FLAT_MESH)
    thickness *= options.thickness_scale
    pitch = thickness * (1.0 + options.layer_gap)
    core = options.core_radius
    segments = options.segments
    depth_segments = options.depth_segments
    corner = min(options.corner_radius, width / 4.0, depth / 4.0)

    def arc_of_theta(t):
        return core * t + (pitch / (4.0 * math.pi)) * t * t

    # The corner regions get uniform arc-length columns (so the corner arcs
    # stay smooth even where the spiral is wide-radius and angle-uniform
    # spacing would starve them); the main spiral gets uniform wrap-angle
    # columns (so the roll is smooth at every radius).
    n_corner = max(3, segments // 16)
    n_main = max(1, segments - 2 * n_corner)
    theta_a = spiral_angle(corner, pitch, core)
    theta_b = spiral_angle(width - corner, pitch, core)

    cols = [corner * k / n_corner for k in range(n_corner + 1)]
    cols += [arc_of_theta(theta_a + (theta_b - theta_a) * k / n_main)
             for k in range(1, n_main)]
    cols += [(width - corner) + corner * k / n_corner
             for k in range(n_corner + 1)]

    half = depth / 2.0

    def z_extent(s):
        # Footprint half-depth at arc length s: the full depth across the
        # middle, pulled in along the corner arc within `corner` of each end.
        if s < corner:
            d = corner - s
        elif s > width - corner:
            d = s - (width - corner)
        else:
            d = 0.0
        return (half - corner) + math.sqrt(max(0.0, corner * corner - d * d))

    # Each column spans its own z-range, so the rounded corners are traced by
    # the exact arc instead of a projected grid (which pinched into a dent).
    footprint = []
    for s in cols:
        zmax = z_extent(s)
        x = s - width / 2.0
        footprint.append([
            (x, -zmax + 2.0 * zmax * j / depth_segments)
            for j in range(depth_segments + 1)
        ])

    def top_uv(x, z):
        a, b, c, d = TOP_UV
        # Rolling puts the art on the outside of the spiral; seen from outside
        # the flat map reads mirrored, so mirror u (u -> 1 - u).
        return (1.0 - (a * x + b), c * z + d)

    def bottom_uv(x, z):
        a, b, c, d = BOTTOM_UV
        return (a * x + b, c * z + d)

    verts = []
    uvs = []
    grid = (segments + 1) * (depth_segments + 1)

    def add(x, y, z, uv):
        verts.append((x, y, z))
        uvs.append(uv)
        return len(verts) - 1

    def top_index(i, j):
        return i * (depth_segments + 1) + j

    def bottom_index(i, j):
        return grid + i * (depth_segments + 1) + j

    half = thickness / 2.0
    for i in range(segments + 1):
        for j in range(depth_segments + 1):
            x, z = footprint[i][j]
            add(x, half, z, top_uv(x, z))
    for i in range(segments + 1):
        for j in range(depth_segments + 1):
            x, z = footprint[i][j]
            add(x, -half, z, bottom_uv(x, z))

    faces = []
    for i in range(segments):
        for j in range(depth_segments):
            a = top_index(i, j)
            b = top_index(i + 1, j)
            c = top_index(i + 1, j + 1)
            d = top_index(i, j + 1)
            faces.append((a, b, c, d))
            faces.append((bottom_index(i, j), bottom_index(i, j + 1),
                          bottom_index(i + 1, j + 1), bottom_index(i + 1, j)))

    # Side walls: duplicate the footprint boundary so the wall band keeps its
    # own (constant) UV and a normal that stays horizontal through the roll.
    boundary = []
    boundary += [(i, 0) for i in range(segments + 1)]
    boundary += [(segments, j) for j in range(1, depth_segments + 1)]
    boundary += [(i, depth_segments) for i in range(segments - 1, -1, -1)]
    boundary += [(0, j) for j in range(depth_segments - 1, 0, -1)]
    wall_base = len(verts)
    for i, j in boundary:
        x, z = footprint[i][j]
        add(x, half, z, WALL_UV)
        add(x, -half, z, WALL_UV)
    count = len(boundary)
    for k in range(count):
        k2 = (k + 1) % count
        wt, wb = wall_base + 2 * k, wall_base + 2 * k + 1
        wt2, wb2 = wall_base + 2 * k2, wall_base + 2 * k2 + 1
        faces.append((wt, wt2, wb2, wb))

    roll(verts, width, pitch, core)
    return verts, uvs, faces, width, depth, thickness


def roll(verts, width, pitch, core):
    """Curl every vertex onto the spiral; x drives the wrap angle, y the radius."""
    for n, (x, y, z) in enumerate(verts):
        angle = spiral_angle(x + width / 2.0, pitch, core)
        radius = spiral_radius(angle, pitch, core) + y
        verts[n] = (radius * math.cos(angle), radius * math.sin(angle), z)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=pathlib.Path, default=DEFAULT_OUT)
    parser.add_argument("--corner-radius", type=float, default=0.15)
    parser.add_argument("--core-radius", type=float, default=0.05)
    parser.add_argument("--thickness-scale", type=float, default=1.0)
    parser.add_argument("--layer-gap", type=float, default=0.0)
    parser.add_argument("--segments", type=int, default=160)
    parser.add_argument("--depth-segments", type=int, default=10)
    options = parser.parse_args(sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else [])

    verts, uvs, faces, width, depth, thickness = build(options)

    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    mesh = bpy.data.meshes.new("PlayMatRolledMesh")
    mesh.from_pydata(verts, [], faces)
    mesh.validate()
    obj = bpy.data.objects.new("PlayMatRolledMesh", mesh)
    bpy.context.collection.objects.link(obj)
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    uv_layer = mesh.uv_layers.new(name="UVMap")
    for poly in mesh.polygons:
        for loop_index in poly.loop_indices:
            uv_layer.data[loop_index].uv = uvs[mesh.loops[loop_index].vertex_index]

    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35.0))

    options.out.parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.obj_export(
        filepath=str(options.out),
        export_selected_objects=True,
        export_uv=True,
        export_normals=True,
        export_materials=False,
        forward_axis="Y",
        up_axis="Z",
    )
    write_header(options.out, width, depth, thickness, len(verts), len(faces))
    print(f"wrote {options.out} ({len(verts)} verts, {len(faces)} faces)", flush=True)


def write_header(path, width, depth, thickness, verts, faces):
    """Replace Blender's banner with the house OBJ convention note."""
    lines = path.read_text().splitlines()
    body = [ln for ln in lines if not ln.startswith("#") and ln.strip()]
    header = [
        "# PlayMatRolledMesh",
        f"# Rebuilt from PlayMatFlat_Mesh.obj by research/playmats/roll_playmat.py: a minimal",
        f"# rounded-rectangle slab ({width:.4f} x {depth:.4f} x {thickness:.4f}), curled",
        "# into an Archimedean spiral (one layer thickness per turn). Right-handed",
        "# coordinates, bottom-left UV origin — the house OBJ convention; the artwork",
        "# UV layout is the flat mesh's own top/bottom face map.",
        f"# {verts} verts, {faces} faces.",
    ]
    path.write_text("\n".join(header + body) + "\n")


if __name__ == "__main__":
    main()