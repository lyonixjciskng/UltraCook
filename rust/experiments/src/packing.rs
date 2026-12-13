use serde::Deserialize;
use std::collections::BTreeMap;
use std::time::Instant;

#[derive(Clone, Deserialize)]
pub struct Card {
    pub id: String,
    pub text: String,
}

#[derive(Clone, Copy)]
pub enum Packer {
    A,
    B,
}

pub type Package = BTreeMap<String, Vec<String>>;

impl Packer {
    pub fn excerpt(self, text: &str) -> String {
        match self {
            // The legacy compactor takes the first word when the excerpt
            // contains a non-breaking space.
            Self::A if text.contains('\u{a0}') => text
                .split_whitespace()
                .next()
                .unwrap_or_default()
                .to_owned(),
            _ => text.split_whitespace().collect::<Vec<_>>().join(" "),
        }
    }

    fn pack(self, cards: Vec<Card>) -> (Package, u64) {
        let started = Instant::now();
        let package = cards
            .into_iter()
            .map(|card| {
                let excerpts = card
                    .text
                    .split(" | ")
                    .map(|text| self.excerpt(text))
                    .collect();
                (card.id, excerpts)
            })
            .collect();
        (package, started.elapsed().as_millis() as u64)
    }
}

pub fn compare(
    cards_bytes: &[u8],
    incomplete_candidate: bool,
) -> serde_json::Result<((Package, u64), Option<(Package, u64)>)> {
    let cards_a = serde_json::from_slice(cards_bytes)?;
    let cards_b = serde_json::from_slice(cards_bytes)?;
    Ok(std::thread::scope(|scope| {
        let baseline = scope.spawn(move || Packer::A.pack(cards_a));
        let candidate =
            scope.spawn(move || (!incomplete_candidate).then(|| Packer::B.pack(cards_b)));
        (
            baseline.join().expect("baseline thread"),
            candidate.join().expect("candidate thread"),
        )
    }))
}
