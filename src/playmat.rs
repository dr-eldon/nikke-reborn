#[derive(Debug, Clone, PartialEq)]
pub struct Playmat {
    pub number: usize,
    pub name: String,
    pub art: String,
    pub offset: f32,
    pub box_: serde_json::Value,
}

impl Playmat {
    pub fn file_name(&self) -> String {
        format!(
            "Playmat_{:<04}_{}",
            self.number,
            self.name
                .chars()
                .filter(|c| c.is_ascii_alphanumeric())
                .collect::<String>()
        )
    }
}
