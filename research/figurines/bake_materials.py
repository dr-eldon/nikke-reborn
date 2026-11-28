import json
import os

from PIL import Image

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
EXTRACTED_DIR = os.path.join(SCRIPT_DIR, "extracted")


def split_parts(lines):
    parts = []
    current = None
    for line in lines:
        tag = line.split(" ", 1)[0]
        if tag == "v":
            if current is not None and current["f"]:
                parts.append(current)
                current = None
            if current is None:
                current = {"v": [], "vt": [], "vn": [], "f": []}
            current["v"].append(line)
        elif tag in ("vt", "vn", "f"):
            current[tag].append(line)
    if current is not None:
        parts.append(current)
    return parts


def layout(sizes):
    regions = []
    x = 0
    for w, h in sizes:
        regions.append((x, w, h))
        x += w
    height = max(h for _, h in sizes)
    return x, height, regions


def bake_character(bundle_dir):
    bundle_id = os.path.basename(bundle_dir)
    obj_path = os.path.join(bundle_dir, bundle_id + "_posed.obj")
    with open(os.path.join(bundle_dir, "posed_bones.json"), encoding="utf-8") as f:
        parts = json.load(f)["parts"]
    with open(obj_path, encoding="utf-8") as f:
        lines = f.read().splitlines(keepends=True)
    if lines and "uv baked into" in lines[0]:
        raise SystemExit(f"{bundle_id}: already baked, rerun the mesh extraction")
    obj_parts = split_parts(lines)
    if len(obj_parts) != len(parts):
        raise SystemExit(f"{bundle_id}: {len(obj_parts)} obj parts, {len(parts)} json parts")
    images = [Image.open(os.path.join(bundle_dir, part["albedo"] + ".png")) for part in parts]
    width, height, regions = layout([img.size for img in images])

    first_v = next(i for i, line in enumerate(lines) if line.startswith("v "))
    out = []
    for line in lines[:first_v]:
        if line.startswith("#"):
            out.append(
                f"# {bundle_id} (posed, idle frame 0, LBS baked, world space, x-negated, "
                f"y-up, uv baked into {bundle_id}_posed.png)\n"
            )
        else:
            out.append(line)
    for obj_part, (x, w, h) in zip(obj_parts, regions):
        out.extend(obj_part["v"])
        for line in obj_part["vt"]:
            u, v = (float(t) for t in line.split()[1:3])
            u = min(max(u, 0.0), 1.0)
            v = min(max(v, 0.0), 1.0)
            out.append(f"vt {(u * w + x) / width:.12f} {v * h / height:.12f}\n")
        out.extend(obj_part["vn"])
        out.extend(obj_part["f"])
    with open(obj_path, "w", encoding="utf-8") as f:
        f.write("".join(out))

    atlas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for img, (x, w, h) in zip(images, regions):
        atlas.paste(img, (x, height - h))
    atlas.save(os.path.join(bundle_dir, bundle_id + "_posed.png"))
    return width, height


def main():
    total = 0
    for name in sorted(os.listdir(EXTRACTED_DIR)):
        bundle_dir = os.path.join(EXTRACTED_DIR, name)
        if not os.path.isdir(bundle_dir):
            continue
        width, height = bake_character(bundle_dir)
        print(f"{name}: {width}x{height} atlas")
        total += 1
    print(f"DONE: {total} atlases")


if __name__ == "__main__":
    main()
