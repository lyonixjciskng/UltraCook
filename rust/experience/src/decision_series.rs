use super::{order_history, read_json, Attempt};
use router_matrix::contract::sha256;
use router_matrix::saved_decision::{json_bytes, verify_archive, Query, Status, Verification};
use serde::{Deserialize, Serialize};
use std::collections::BTreeMap;
use std::error::Error;
use std::fs;
use std::path::{Path, PathBuf};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Series {
    schema: String,
    runs_root: PathBuf,
    queries: Vec<Query>,
    #[serde(default)]
    starts: Vec<StartRef>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct StartRef {
    path: PathBuf,
    sha256: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct StartReceipt {
    schema: String,
    run_id: String,
    revision: String,
    request_sha256: String,
    decision_receipt_id: String,
    event: String,
    confirmed: bool,
    attempt: Attempt,
}

#[derive(Serialize)]
struct StartObservation {
    receipt_sha256: Option<String>,
    attempt_id: Option<String>,
    status: &'static str,
}

#[derive(Serialize)]
pub struct Report {
    schema: &'static str,
    decisions: Vec<Verification>,
    duplicate_decision_records: usize,
    start_receipts: Vec<StartObservation>,
}

pub struct Observations {
    pub attempts: Vec<Attempt>,
    pub report: Report,
}

pub fn load(path: &Path) -> Result<Observations, Box<dyn Error>> {
    let base = path.canonicalize()?;
    let series: Series = read_json(&base)?;
    if series.schema != "experience-decision-series/1" {
        return Err("unsupported decision series schema".into());
    }
    let base = base.parent().ok_or("series parent missing")?;
    let root = base.join(&series.runs_root);
    let mut decisions: Vec<Verification> = vec![];
    let mut keys = BTreeMap::new();
    let mut duplicate_decision_records = 0;
    for query in series.queries {
        let key = (query.run_id.clone(), query.revision.clone());
        let request_path = query.request_path(&root)?;
        if let Some(&index) = keys.get(&key) {
            let previous: &Verification = &decisions[index];
            if !previous
                .request_sha256
                .eq_ignore_ascii_case(&query.request_sha256)
            {
                return Err("conflicting request pins for decision revision".into());
            }
            duplicate_decision_records += 1;
            continue;
        }
        let raw = query.read_request(&request_path)?;
        keys.insert(key, decisions.len());
        decisions.push(verify_archive(&query, &request_path, &raw));
    }
    let mut attempts = Vec::<Attempt>::new();
    let mut bindings = BTreeMap::new();
    let mut start_receipts = Vec::new();
    for entry in series.starts {
        let Ok(raw) = fs::read(base.join(&entry.path)) else {
            start_receipts.push(StartObservation {
                receipt_sha256: None,
                attempt_id: None,
                status: "start_receipt_unavailable",
            });
            continue;
        };
        let hash = sha256(&raw);
        if hash != entry.sha256 {
            start_receipts.push(StartObservation {
                receipt_sha256: Some(hash),
                attempt_id: None,
                status: "start_sha_mismatch",
            });
            continue;
        }
        let Ok(mut start) = serde_json::from_slice::<StartReceipt>(json_bytes(&raw)) else {
            start_receipts.push(StartObservation {
                receipt_sha256: Some(hash),
                attempt_id: None,
                status: "start_receipt_invalid",
            });
            continue;
        };
        let key = (start.run_id, start.revision);
        let id = start.attempt.id.clone();
        let decision = keys.get(&key).map(|&index| &decisions[index]);
        let status = if start.schema != "experience-attempt-start/1"
            || start.event != "execution_started"
            || !start.confirmed
        {
            "start_unconfirmed"
        } else if !decision.is_some_and(|decision| {
            decision.status == Status::Admitted
                && decision.request_sha256 == start.request_sha256
                && decision
                    .receipt
                    .as_ref()
                    .is_some_and(|receipt| receipt.id == start.decision_receipt_id)
                && decision.selected.as_ref().is_some_and(|selected| {
                    selected.id == start.attempt.variant.executor.id
                        && selected.version.as_ref()
                            == Some(&start.attempt.variant.executor.version)
                })
        }) {
            "start_decision_binding_mismatch"
        } else {
            order_history(&mut start.attempt);
            if let Some((prior_key, index)) = bindings.get(&id) {
                if prior_key != &key || attempts[*index] != start.attempt {
                    return Err(format!("conflicting confirmed start {id}").into());
                }
                "start_duplicate"
            } else {
                bindings.insert(id.clone(), (key, attempts.len()));
                attempts.push(start.attempt);
                "start_counted"
            }
        };
        start_receipts.push(StartObservation {
            receipt_sha256: Some(hash),
            attempt_id: Some(id),
            status,
        });
    }
    Ok(Observations {
        attempts,
        report: Report {
            schema: "experience-decision-observations/1",
            decisions,
            duplicate_decision_records,
            start_receipts,
        },
    })
}
