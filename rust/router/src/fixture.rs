use crate::contract::*;
use serde::Deserialize;
use std::collections::BTreeSet;

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Fixtures {
    pub schema_version: String,
    pub kind: String,
    pub id: String,
    pub next_axes: Vec<AxisAnswer>,
    pub values: Vec<ValueAnswer>,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct AxisAnswer {
    pub axis_id: String,
    pub rationale: String,
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ValueAnswer {
    pub axis: String,
    pub admitted_ids: Vec<String>,
    pub answer: Answer,
}

impl Fixtures {
    pub fn validate(&self) -> Result<(), String> {
        if self.schema_version != VERSION
            || self.kind != "router.matrix.fixtures"
            || self.id.trim().is_empty()
        {
            return Err("unsupported_fixture_version_kind_or_id".into());
        }
        Ok(())
    }

    pub fn call(&self, request: &Request) -> Result<Attempt, String> {
        let answer = match &request.decision {
            Decision::SelectAxis { axes } => self
                .next_axes
                .iter()
                .find(|rule| axes.iter().any(|axis| axis.id == rule.axis_id))
                .map(|rule| Answer::SelectAxis {
                    axis_id: rule.axis_id.clone(),
                    rationale: rule.rationale.clone(),
                }),
            Decision::SelectValue { axis, options, .. } => {
                let admitted: BTreeSet<_> = options.iter().map(|option| &option.id).collect();
                self.values
                    .iter()
                    .find(|rule| {
                        &rule.axis == axis
                            && admitted == rule.admitted_ids.iter().collect::<BTreeSet<_>>()
                    })
                    .map(|rule| rule.answer.clone())
            }
        }
        .ok_or("fixture_answer_missing")?;
        Ok(prepared(request, &self.id, &answer))
    }
}

pub fn prepared(request: &Request, id: &str, answer: &Answer) -> Attempt {
    let request_sha256 = fingerprint(request);
    let raw_answer = serde_json::to_string(answer).expect("answer serializes as JSON");
    let receipt = Receipt {
        id: format!("fixture:{id}:{request_sha256}"),
        model_id: "fixture:decision".into(),
        origin: Origin::Fixture,
        request_sha256,
        answer_sha256: sha256(raw_answer.as_bytes()),
        source: id.into(),
        provider: None,
    };
    Attempt::Answer {
        raw_answer,
        receipt: Some(receipt),
    }
}
