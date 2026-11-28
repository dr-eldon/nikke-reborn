import os
import subprocess

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(os.path.dirname(SCRIPT_DIR))
ENV_FILE = os.path.join(REPO_ROOT, ".env")
UNITY_EXTRACTOR = os.path.join(SCRIPT_DIR, "unity-extractor")
EXTRACTED_DIR = os.path.join(SCRIPT_DIR, "extracted")
TEXTURE_SCRIPT = os.path.join(SCRIPT_DIR, "extract_textures.py")
BAKE_SCRIPT = os.path.join(SCRIPT_DIR, "bake_materials.py")
UNITY_EDITOR = os.path.expanduser("~/Unity/Hub/Editor/2022.3.9f1/Editor/Unity")
COMPAT_LIBS = os.path.join(SCRIPT_DIR, "compat-libs")


def assets_dir():
    """The ``nikke-viewer`` assets dir from ``.env`` (``ASSETS_DIR``)."""
    try:
        with open(ENV_FILE, encoding="utf-8") as env_file:
            text = env_file.read()
    except OSError:
        raise SystemExit(f"no .env at the repo root (set ASSETS_DIR)")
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


def output_environment():
    environment = dict(os.environ)
    environment["ASSETS_DIR"] = assets_dir()
    environment["CHIBI_OUT_DIR"] = EXTRACTED_DIR
    return environment


def extract_meshes():
    environment = output_environment()
    environment["LD_LIBRARY_PATH"] = COMPAT_LIBS
    command = [
        UNITY_EDITOR,
        "-batchmode",
        "-nographics",
        "-quit",
        "-projectPath",
        UNITY_EXTRACTOR,
        "-executeMethod",
        "ChibiPosedExtractor.Extract",
        "-logFile",
        os.path.join(UNITY_EXTRACTOR, "extract.log"),
        "-logFileConsole",
    ]
    subprocess.run(command, env=environment, check=True)


def extract_textures():
    command = ["uv", "run", "python", TEXTURE_SCRIPT]
    subprocess.run(command, env=output_environment(), check=True)


def bake_materials():
    command = ["uv", "run", "python", BAKE_SCRIPT]
    subprocess.run(command, env=output_environment(), check=True)


def main():
    os.makedirs(EXTRACTED_DIR, exist_ok=True)
    extract_meshes()
    extract_textures()
    bake_materials()


if __name__ == "__main__":
    main()
