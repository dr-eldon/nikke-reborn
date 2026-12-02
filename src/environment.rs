use std::path::{Path, PathBuf};

fn root_dir() -> &'static Path {
    Path::new(env!("CARGO_MANIFEST_DIR"))
}

pub fn output_dir() -> PathBuf {
    root_dir().join("output")
}

pub fn assets_dir() -> PathBuf {
    root_dir().join("assets")
}

pub fn images_dir() -> PathBuf {
    assets_dir().join("images")
}

pub fn gallery_dir() -> PathBuf {
    assets_dir().join("gallery")
}

pub fn meshes_dir() -> PathBuf {
    assets_dir().join("meshes")
}

pub fn figurines_dir() -> PathBuf {
    assets_dir().join("figurines")
}
