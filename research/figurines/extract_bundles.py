import os
import subprocess

import patch_cab
import UnityPy
from bake_materials import bake_character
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


def is_extracted(char_id):
    return os.path.exists(os.path.join(EXTRACTED_DIR, char_id, "posed_bones.json"))


def find_idle_clip(bundle_dir, char_id):
    target = char_id + "_idle"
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
                if obj.read().m_Name == target:
                    return os.path.join(bundle_dir, name), obj.path_id
            except Exception:
                pass
    return None, None


def ensure_idle_variant(bundle_dir, char_id):
    bundle, path_id = find_idle_clip(bundle_dir, char_id)
    if bundle is None:
        return None
    patched_dir = os.path.join(bundle_dir, ".patched")
    os.makedirs(patched_dir, exist_ok=True)
    base = os.path.basename(bundle)
    base = base.removesuffix(".bundle")
    out = os.path.join(patched_dir, base + ".idle.bundle")
    if not os.path.exists(out):
        patch_cab.patch_bundle(bundle, path_id, out)
    return out


def run_unity(char_id, bundle_dir):
    environment = dict(os.environ)
    environment["ASSETS_DIR"] = assets_dir()
    environment["CHIBI_OUT_DIR"] = EXTRACTED_DIR
    environment["CAB_BUNDLE_DIR"] = bundle_dir
    environment["LD_LIBRARY_PATH"] = COMPAT_LIBS
    log_path = os.path.join(UNITY_EXTRACTOR, f"extract_{char_id}.log")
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


def extract_textures(bundle_dir, char_id):
    out = os.path.join(EXTRACTED_DIR, char_id)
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
                print(f"  {char_id}: {safe} FAILED: {exc}")
        if count:
            print(f"  {char_id}: {name}: {count} textures")
        total += count
    print(f"{char_id}: {total} textures")


def extract_character(char_id, bundle_dir):
    if ensure_idle_variant(bundle_dir, char_id) is None:
        print(f"{char_id}: no {char_id}_idle clip found, skipping")
        return False
    result, log_path = run_unity(char_id, bundle_dir)
    if result.returncode != 0:
        print(f"{char_id}: unity exited {result.returncode}, see {log_path}")
        return False
    if not os.path.exists(os.path.join(EXTRACTED_DIR, char_id, "posed_bones.json")):
        print(f"{char_id}: no posed_bones.json after unity run")
        return False
    extract_textures(bundle_dir, char_id)
    bake_character(os.path.join(EXTRACTED_DIR, char_id))
    return True


def main():
    os.makedirs(EXTRACTED_DIR, exist_ok=True)
    if not os.path.isdir(BUNDLES_DIR):
        raise SystemExit(f"no bundles dir at {BUNDLES_DIR}")
    char_ids = sorted(
        name
        for name in os.listdir(BUNDLES_DIR)
        if os.path.isdir(os.path.join(BUNDLES_DIR, name))
    )
    if not char_ids:
        print(f"no character dirs in {BUNDLES_DIR}")
        return
    extracted, skipped, failed = [], [], []
    for char_id in char_ids:
        bundle_dir = os.path.join(BUNDLES_DIR, char_id)
        if is_extracted(char_id):
            print(f"{char_id}: already extracted, skipping")
            skipped.append(char_id)
            continue
        print(f"=== {char_id} ===")
        if extract_character(char_id, bundle_dir):
            extracted.append(char_id)
        else:
            failed.append(char_id)
    print(f"\nDONE: {len(extracted)} extracted, {len(skipped)} skipped, {len(failed)} failed")
    if failed:
        print("failed: " + ", ".join(failed))


if __name__ == "__main__":
    main()
