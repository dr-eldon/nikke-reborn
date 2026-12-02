use std::path::PathBuf;

use crate::Model;
use crate::environment;

#[derive(Debug, Clone, PartialEq)]
pub struct Figurine {
    pub number: usize,
    pub model: Model,
}

impl Figurine {
    fn base(&self) -> PathBuf {
        PathBuf::from(
            environment::figurines_dir().join(format!("{}/{}", self.model.id, self.model.id)),
        )
    }

    pub fn mesh(&self) -> PathBuf {
        self.base().with_extension("obj")
    }

    pub fn material(&self) -> PathBuf {
        self.base().with_extension("png")
    }

    pub fn file_name(&self) -> String {
        format!("Figurine_{:<04}_{}", self.number, self.model.file_name())
    }

    pub fn camera(&self) -> PathBuf {
        environment::figurines_dir().join("camera.json")
    }
}
