import argparse
import os
import subprocess

import patch_cab
import UnityPy
from bake_materials import bake_character
from repair_bundle import is_stale, repair
from UnityPy.export.Texture2DConverter import get_image_from_texture2d

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BUNDLES_DIR = os.path.join(SCRIPT_DIR, "bundles")
EXTRACTED_DIR = os.path.join(SCRIPT_DIR, "extracted")
UNITY_EXTRACTOR = os.path.join(SCRIPT_DIR, "unity-extractor")
COMPAT_LIBS = os.path.join(SCRIPT_DIR, "compat-libs")
UNITY_EDITOR = os.path.expanduser("~/Unity/Hub/Editor/2022.3.9f1/Editor/Unity")
ENV_FILE = os.path.join(os.path.dirname(os.path.dirname(SCRIPT_DIR)), ".env")


def assets_dir():
    try:
        with open(ENV_FILE, encoding="utf-8") as env_file:
            text = env_file.read()
    except OSError:
        raise SystemExit(f"no .env at {ENV_FILE} (set ASSETS_DIR)")
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, separator, value = line.partition("=")
            if separator:
                values[key.strip()] = value.strip()
    if not values.get("ASSETS_DIR"):
        raise SystemExit(".env is missing ASSETS_DIR")
    return values["ASSETS_DIR"]


def is_extracted(out_id):
    return os.path.exists(os.path.join(EXTRACTED_DIR, out_id, "posed_bones.json"))


def find_clip(bundle_dir, clip_name):
    for name in sorted(os.listdir(bundle_dir)):
        if not name.endswith(".bundle") or name.endswith(".idle.bundle"):
            continue
        try:
            env = UnityPy.load(os.path.join(bundle_dir, name))
        except Exception:
            continue
        for obj in env.objects:
            if obj.type.name != "AnimationClip":
                continue
            try:
                if obj.read().m_Name == clip_name:
                    return os.path.join(bundle_dir, name), obj.path_id
            except Exception:
                pass
    return None, None


def ensure_clip_variant(bundle_dir, clip_name, variant):
    bundle, path_id = find_clip(bundle_dir, clip_name)
    if bundle is None:
        return None
    patched_dir = os.path.join(bundle_dir, ".patched")
    os.makedirs(patched_dir, exist_ok=True)
    base = os.path.basename(bundle)
    base = base.removesuffix(".bundle")
    out = os.path.join(patched_dir, base + "." + variant + ".bundle")
    if not os.path.exists(out):
        patch_cab.patch_bundle(bundle, path_id, out)
    return out


def run_unity(bundle_dir, out_id, clip, exclude, time):
    environment = dict(os.environ)
    environment["ASSETS_DIR"] = assets_dir()
    environment["CHIBI_OUT_DIR"] = EXTRACTED_DIR
    environment["CAB_BUNDLE_DIR"] = bundle_dir
    environment["CAB_OUT_ID"] = out_id
    environment["LD_LIBRARY_PATH"] = COMPAT_LIBS
    if clip is not None:
        environment["CAB_CLIP"] = clip
    if exclude:
        environment["CAB_EXCLUDE"] = exclude
    if time is not None:
        environment["CAB_TIME"] = str(time)
    log_path = os.path.join(UNITY_EXTRACTOR, f"extract_{out_id}.log")
    command = [
        UNITY_EDITOR,
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        UNITY_EXTRACTOR,
        "-executeMethod",
        "CabPosedExtractor.Extract",
        "-logFile",
        log_path,
        "-logFileConsole",
    ]
    return subprocess.run(command, env=environment, stdout=subprocess.DEVNULL, check=False), log_path


def extract_textures(bundle_dir, out_id):
    out = os.path.join(EXTRACTED_DIR, out_id)
    os.makedirs(out, exist_ok=True)
    total = 0
    for name in sorted(os.listdir(bundle_dir)):
        if not name.endswith(".bundle"):
            continue
        try:
            env = UnityPy.load(os.path.join(bundle_dir, name))
        except Exception:
            continue
        count = 0
        for obj in env.objects:
            if obj.type.name != "Texture2D":
                continue
            data = obj.read()
            tex_name = data.m_Name or (os.path.basename(name).rsplit(".", 1)[0] + "_" + str(obj.path_id))
            safe = tex_name.replace("/", "_").replace(" ", "_")
            try:
                get_image_from_texture2d(data).save(os.path.join(out, safe + ".png"))
                count += 1
            except Exception as exc:
                print(f"  {out_id}: {safe} FAILED: {exc}")
        if count:
            print(f"  {out_id}: {name}: {count} textures")
        total += count
    print(f"{out_id}: {total} textures")


def list_parts(char_id, bundle_dir):
    parts = []
    for name in sorted(os.listdir(bundle_dir)):
        if not name.endswith(".bundle"):
            continue
        try:
            env = UnityPy.load(os.path.join(bundle_dir, name))
        except Exception:
            continue
        for obj in env.objects:
            if obj.type.name != "SkinnedMeshRenderer":
                continue
            smr = obj.read()
            go_name = smr.m_GameObject.read().m_Name
            mesh = smr.m_Mesh.read() if smr.m_Mesh else None
            mesh_name = mesh.m_Name if mesh is not None else "?"
            parts.append((go_name, mesh_name))
    if not parts:
        print(f"{char_id}: no SkinnedMeshRenderer parts found")
        return
    print(f"{char_id}: {len(parts)} parts")
    for go_name, mesh_name in sorted(parts):
        print(f"  {go_name} (mesh {mesh_name})")


def repair_stale_bundles(bundle_dir):
    for name in sorted(os.listdir(bundle_dir)):
        if not name.startswith("CAB-") or not name.endswith(".bundle"):
            continue
        path = os.path.join(bundle_dir, name)
        if not is_stale(path):
            continue
        try:
            repair(path)
        except Exception as exc:
            print(f"  {name}: repair failed: {exc}")


def extract_character(char_id, bundle_dir, clip, exclude, time):
    if clip is None:
        clip_name = char_id + "_idle"
        variant = ensure_clip_variant(bundle_dir, clip_name, "idle")
        out_id = char_id
    else:
        clip_name = clip
        variant = ensure_clip_variant(bundle_dir, clip_name, clip_name)
        out_id = clip_name
    if variant is None:
        print(f"{char_id}: no {clip_name} clip found, skipping")
        return False
    repair_stale_bundles(bundle_dir)
    result, log_path = run_unity(bundle_dir, out_id, clip, exclude, time)
    if result.returncode != 0:
        print(f"{char_id}: unity exited {result.returncode}, see {log_path}")
        return False
    out_dir = os.path.join(EXTRACTED_DIR, out_id)
    if not os.path.exists(os.path.join(out_dir, "posed_bones.json")):
        print(f"{out_id}: no posed_bones.json after unity run, see {log_path}")
        return False
    extract_textures(bundle_dir, out_id)
    bake_character(out_dir)
    return True


def parse_args():
    parser = argparse.ArgumentParser(
        description="Extract posed figurine geometry from a character's CAB bundles."
    )
    parser.add_argument(
        "characters",
        nargs="*",
        help="character bundle directories under bundles/ (default: all of them)",
    )
    parser.add_argument(
        "--clip",
        nargs="+",
        help="animation clip(s) to sample, e.g. c513_00_talk_idle (default: each character's idle)",
    )
    parser.add_argument(
        "--exclude",
        help="comma-separated part names to leave out of the bake, e.g. weapon parts",
    )
    parser.add_argument(
        "--time",
        type=float,
        help="sample time within the clip in seconds (default: 0.01)",
    )
    parser.add_argument(
        "--list-parts",
        action="store_true",
        help="print each part's renderer and mesh names (what --exclude matches) and exit",
    )
    return parser.parse_args()


def main():
    args = parse_args()
    os.makedirs(EXTRACTED_DIR, exist_ok=True)
    if not os.path.isdir(BUNDLES_DIR):
        raise SystemExit(f"no bundles dir at {BUNDLES_DIR}")
    if args.characters:
        char_ids = args.characters
    else:
        char_ids = sorted(
            name
            for name in os.listdir(BUNDLES_DIR)
            if os.path.isdir(os.path.join(BUNDLES_DIR, name))
        )
        if not char_ids:
            raise SystemExit("no character dirs in " + BUNDLES_DIR)
    if args.list_parts:
        for char_id in char_ids:
            bundle_dir = os.path.join(BUNDLES_DIR, char_id)
            if not os.path.isdir(bundle_dir):
                print(f"{char_id}: no bundle dir at {bundle_dir}")
                continue
            list_parts(char_id, bundle_dir)
        return
    clips = args.clip or [None]
    extracted, skipped, failed = [], [], []
    for char_id in char_ids:
        bundle_dir = os.path.join(BUNDLES_DIR, char_id)
        if not os.path.isdir(bundle_dir):
            print(f"{char_id}: no bundle dir at {bundle_dir}")
            failed.append(char_id)
            continue
        for clip in clips:
            out_id = clip or char_id
            if is_extracted(out_id):
                print(f"{out_id}: already extracted, skipping")
                skipped.append(out_id)
                continue
            print(f"=== {out_id} ===")
            if extract_character(char_id, bundle_dir, clip, args.exclude, args.time):
                extracted.append(out_id)
            else:
                failed.append(out_id)
    print(f"\nDONE: {len(extracted)} extracted, {len(skipped)} skipped, {len(failed)} failed")
    if failed:
        print("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()