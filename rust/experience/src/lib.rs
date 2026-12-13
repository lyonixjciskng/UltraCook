use serde::{Deserialize, Serialize};

pub mod skill_series;

#[derive(Clone, Copy, Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
pub enum Outcome {
    Accepted,
    Rework,
    Refused,
}

#[derive(Default, Serialize)]
pub struct Counts {
    accepted: usize,
    rework: usize,
    refused: usize,
    unknown: usize,
}

impl Counts {
    pub fn add(&mut self, decision: Option<Outcome>) {
        match decision {
            Some(Outcome::Accepted) => self.accepted += 1,
            Some(Outcome::Rework) => self.rework += 1,
            Some(Outcome::Refused) => self.refused += 1,
            None => self.unknown += 1,
        }
    }
}
