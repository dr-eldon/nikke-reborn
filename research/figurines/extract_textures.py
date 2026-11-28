import glob
import os
import pathlib

import UnityPy
from UnityPy.export.Texture2DConverter import get_image_from_texture2d

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"
SKIP = {"si_pack", "ui_pack"}


def bundle_dir() -> pathlib.Path:
    """The chibi bundle dir from ``.env`` (``ASSETS_DIR``)."""
    try:
        text = ENV_FILE.read_text(encoding="utf-8")
    except OSError:
        raise SystemExit(f"no {ENV_FILE.name} at the repo root (set ASSETS_DIR)")
    values = {}
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, separator, value = line.partition("=")
            if separator:
                values[key.strip()] = value.strip()
    if not values.get("ASSETS_DIR"):
        raise SystemExit(".env is missing ASSETS_DIR")
    return pathlib.Path(values["ASSETS_DIR"]) / "chibi" / "StreamingAssets" / "aa" / "WebGL"


def bundle_id(path):
    stem = os.path.basename(path)
    if "." in stem:
        stem = stem.rsplit(".", 1)[0]
    return stem.replace("_assets_all", "")


def main():
    total = 0
    bundles = sorted(glob.glob(os.path.join(bundle_dir(), "*.bundle")))
    for path in bundles:
        bid = bundle_id(path)
        if bid in SKIP:
            continue
        out = os.path.join("./extracted", bid)
        os.makedirs(out, exist_ok=True)
        env = UnityPy.load(path)
        count = 0
        for o in env.objects:
            if o.type != 28:
                continue
            d = o.read()
            name = d.m_Name or (bid + "_" + str(o.path_id))
            safe = name.replace("/", "_").replace(" ", "_")
            try:
                get_image_from_texture2d(d).save(os.path.join(out, safe + ".png"))
                count += 1
            except Exception as exc:
                print(f"  {bid}: {safe} FAILED: {exc}")
        print(f"{bid}: {count} textures")
        total += count
    print(f"DONE: {total} textures")


if __name__ == "__main__":
    main()
