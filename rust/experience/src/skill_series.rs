use router_matrix::contract::sha256;
use router_matrix::saved_decision::{json_bytes, verify_archive, Query, Status};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::error::Error;
use std::fs;
use std::path::{Component, Path, PathBuf};

use crate::{Counts, Outcome};

pub struct Series {
    metadata: Value,
    pairs: Vec<Pair>,
    audit: Value,
}

#[derive(Serialize)]
struct Pair {
    pair_id: String,
    pins: Value,
    baseline: Branch,
    candidate: Branch,
}

#[derive(Serialize)]
struct Branch {
    attempt_id: Option<String>,
    start: Value,
    activation: Value,
    first: Option<Outcome>,
    latest: Option<Outcome>,
    revisions: Value,
    metrics: Value,
}

#[derive(Debug, Clone, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Pin {
    path: PathBuf,
    sha256: String,
}

impl Pin {
    fn read(&self, root: &Path) -> Result<Vec<u8>, Box<dyn Error>> {
        if !self
            .path
            .components()
            .all(|part| matches!(part, Component::Normal(_)))
        {
            return Err("artifact path must stay within the series directory".into());
        }
        let path = root.join(&self.path).canonicalize()?;
        if !path.starts_with(root) || !path.is_file() {
            return Err("artifact is outside the series directory".into());
        }
        let bytes = fs::read(path)?;
        if sha256(&bytes) != self.sha256 {
            return Err(format!("artifact SHA-256 mismatch: {}", self.path.display()).into());
        }
        Ok(bytes)
    }

    fn json(&self, root: &Path) -> Result<Value, Box<dyn Error>> {
        Ok(serde_json::from_slice(json_bytes(&self.read(root)?))?)
    }
}

#[derive(Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Workflow {
    id: String,
    version: String,
    artifact: Pin,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    schema: String,
    harness_result: Pin,
    workflow: Workflow,
    starts: Vec<Start>,
}

#[derive(Deserialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
struct Start {
    pair_id: String,
    branch: String,
    attempt: String,
    receipt: Pin,
    activation: Option<Pin>,
    assessments: Vec<Pin>,
    metrics: Option<Pin>,
}

struct Assignment<'a> {
    root: &'a Path,
    plan_sha256: &'a str,
    request: &'a Value,
    model: &'a Value,
    workflow: &'a Workflow,
    rubric: &'a Value,
    input: &'a Value,
    skill: &'a Value,
}

impl Assignment<'_> {
    fn evidence(&self, pin: &Pin, start: &Start, schema: &str) -> Result<Value, Box<dyn Error>> {
        let value = pin.json(self.root)?;
        if value["schema"] != schema
            || value["pair_id"] != start.pair_id
            || value["branch"] != start.branch
            || value["attempt"] != start.attempt
            || value["plan_sha256"] != self.plan_sha256
            || &value["request"] != self.request
        {
            return Err(format!("invalid {schema} binding for {}", start.attempt).into());
        }
        Ok(value)
    }

    fn verify_start(&self, start: &Start) -> Result<(), Box<dyn Error>> {
        let value = self.evidence(&start.receipt, start, "experience-skill-start/1")?;
        if value["event"] != "execution_started"
            || value["confirmed"] != true
            || &value["model"] != self.model
            || &value["input"] != self.input
            || &value["rubric"] != self.rubric
            || value["workflow"] != serde_json::to_value(self.workflow)?
        {
            return Err(format!(
                "start differs from the pinned assignment: {}",
                start.attempt
            )
            .into());
        }
        if let Some(decision) = value.get("decision").filter(|value| !value.is_null()) {
            let query: Query = serde_json::from_value(decision["query"].clone())?;
            let runs_root = self.root.join("decision-runs").canonicalize()?;
            let path = query.request_path(&runs_root)?.canonicalize()?;
            if !runs_root.starts_with(self.root) || !path.starts_with(&runs_root) {
                return Err("decision archive must stay within the series directory".into());
            }
            let bytes = query.read_request(&path)?;
            let verified = verify_archive(&query, &path, &bytes);
            if json!({"run_id": query.run_id, "revision": query.revision,
                          "request_sha256": query.request_sha256})
                != *self.request
                || verified.status != Status::Admitted
                || !verified
                    .receipt
                    .is_some_and(|receipt| decision["receipt_id"] == receipt.id)
                || !verified.selected.is_some_and(|selected| {
                    self.model["version"].as_str() == selected.version.as_deref()
                        && format!(
                            "{}:{}",
                            self.model["provider"].as_str().unwrap_or_default(),
                            self.model["model_id"].as_str().unwrap_or_default()
                        ) == selected.id
                })
            {
                return Err("start decision receipt binding mismatch".into());
            }
        }
        Ok(())
    }

    fn activation(&self, start: &Start) -> Result<Value, Box<dyn Error>> {
        let Some(pin) = &start.activation else {
            return Ok(if start.branch == "A" {
                activation("not_requested", "Без навыка по плану", None, Value::Null)
            } else {
                activation(
                    "unknown",
                    "Активация неизвестна",
                    Some("Нет квитанции активации"),
                    Value::Null,
                )
            });
        };
        let value = self.evidence(pin, start, "experience-skill-activation/1")?;
        if start.branch != "B"
            || value["skill_id"] != self.skill["id"]
            || value["version"] != self.skill["version"]
            || value["sha256"] != self.skill["artifact"]["sha256"]
        {
            return Err("activation skill/version/branch binding mismatch".into());
        }
        let receipt = json!({"skill_id": value["skill_id"], "version": value["version"], "sha256": value["sha256"],
                             "attempt": start.attempt, "branch": start.branch, "source": pin});
        match value["status"].as_str() {
            Some("applied") => Ok(activation(
                "applied",
                "Активация подтверждена",
                None,
                receipt,
            )),
            Some("load_failed") => {
                let reason = value["reason"]
                    .as_str()
                    .filter(|s| !s.trim().is_empty())
                    .ok_or("missing load failure reason")?;
                Ok(activation(
                    "load_failed",
                    "Сбой активации",
                    Some(reason),
                    receipt,
                ))
            }
            _ => Err("invalid activation status".into()),
        }
    }

    fn project(&self, start: Option<&Start>) -> Result<Branch, Box<dyn Error>> {
        let Some(start) = start else {
            return Ok(Branch {
                attempt_id: None,
                start: Value::Null,
                activation: activation(
                    "no_confirmed_start",
                    "Активация неизвестна",
                    Some("Нет подтверждённого старта"),
                    Value::Null,
                ),
                first: None,
                latest: None,
                revisions: json!([]),
                metrics: unknown_metrics(),
            });
        };
        self.verify_start(start)?;
        let mut revisions = BTreeMap::new();
        for pin in &start.assessments {
            let value = self.evidence(pin, start, "experience-skill-assessment/1")?;
            let revision = value["revision"]
                .as_u64()
                .filter(|&n| n > 0)
                .ok_or("invalid assessment revision")?;
            if &value["rubric"] != self.rubric || value.get("outcome").is_none() {
                return Err("assessment rubric or outcome missing".into());
            }
            let outcome: Option<Outcome> = serde_json::from_value(value["outcome"].clone())?;
            if let Some((previous, prior_pin)) = revisions.insert(revision, (outcome, pin)) {
                if previous != outcome || prior_pin != pin {
                    return Err("conflicting assessment for a revision".into());
                }
            }
        }
        let first = revisions.get(&1).and_then(|(outcome, _)| *outcome);
        let latest = revisions
            .last_key_value()
            .and_then(|(_, (outcome, _))| *outcome);
        let revisions: Vec<_> = revisions.into_iter().map(|(revision, (outcome, pin))| {
            json!({"revision": revision, "outcome": outcome, "source": pin})
        }).collect();
        let metrics = match &start.metrics {
            None => unknown_metrics(),
            Some(pin) => {
                let value = self.evidence(pin, start, "experience-skill-metrics/1")?;
                let basis = value["token_basis"].as_str().ok_or("missing token basis")?;
                if !matches!(basis, "measured" | "estimated" | "unknown")
                    || ["input_tokens", "output_tokens", "duration_ms"]
                        .iter()
                        .any(|key| !value[*key].is_null() && value[*key].as_u64().is_none())
                    || (basis == "unknown"
                        && (!value["input_tokens"].is_null() || !value["output_tokens"].is_null()))
                    || (!value["cost_usd"].is_null()
                        && !value["cost_usd"]
                            .as_f64()
                            .is_some_and(|n| n.is_finite() && n >= 0.0))
                {
                    return Err("invalid metric values or token basis".into());
                }
                json!({"input_tokens": value["input_tokens"], "output_tokens": value["output_tokens"],
                       "duration_ms": value["duration_ms"], "cost_usd": value["cost_usd"],
                       "token_basis": basis, "source": pin})
            }
        };
        Ok(Branch {
            attempt_id: Some(start.attempt.clone()),
            start: serde_json::to_value(&start.receipt)?,
            activation: self.activation(start)?,
            first,
            latest,
            revisions: json!(revisions),
            metrics,
        })
    }
}

fn activation(status: &str, label: &str, reason: Option<&str>, receipt: Value) -> Value {
    json!({"status": status, "label": label, "reason": reason, "receipt": receipt})
}

fn unknown_metrics() -> Value {
    json!({"input_tokens": null, "output_tokens": null, "duration_ms": null, "cost_usd": null,
           "token_basis": "unknown", "source": null})
}

pub fn load(path: &Path) -> Result<Series, Box<dyn Error>> {
    let path = path.canonicalize()?;
    let root = path.parent().ok_or("series directory missing")?;
    let input: Input = serde_json::from_slice(json_bytes(&fs::read(&path)?))?;
    if input.schema != "experience-skill-series-input/1"
        || input.workflow.id.trim().is_empty()
        || input.workflow.version.trim().is_empty()
    {
        return Err("invalid skill series manifest".into());
    }
    input.workflow.artifact.read(root)?;
    let result = input.harness_result.json(root)?;
    let plan_sha256 = result["plan_sha256"]
        .as_str()
        .ok_or("missing Harness² plan SHA")?;
    let model = &result["model"];
    let skill = &result["skill"];
    let rubric = &result["rubric"];
    let splits = result["splits"]
        .as_object()
        .ok_or("missing Harness² splits")?;
    if result["schema"] != "harness-skill-ab-result/1"
        || result["promotion_performed"] != false
        || result["workflow"] != serde_json::to_value(&input.workflow)?
        || ["provider", "model_id", "version", "effort"]
            .iter()
            .any(|key| model[*key].as_str().is_none_or(|s| s.trim().is_empty()))
        || plan_sha256.len() != 64
        || !plan_sha256.bytes().all(|b| b.is_ascii_hexdigit())
        || ["id", "version"]
            .iter()
            .any(|key| skill[*key].as_str().is_none_or(|s| s.trim().is_empty()))
    {
        return Err("invalid Harness² result".into());
    }
    serde_json::from_value::<Pin>(rubric.clone())?.read(root)?;
    serde_json::from_value::<Pin>(skill["artifact"].clone())?.read(root)?;
    let mut slots = BTreeMap::new();
    let mut attempts = BTreeMap::new();
    let mut duplicate_starts = 0;
    for start in &input.starts {
        if start.attempt.trim().is_empty() || !matches!(start.branch.as_str(), "A" | "B") {
            return Err("missing attempt ID or invalid branch".into());
        }
        if let Some(previous) = attempts.insert(start.attempt.as_str(), start) {
            if previous != start {
                return Err("conflicting bindings for attempt ID".into());
            }
            duplicate_starts += 1;
            continue;
        }
        if slots
            .insert((start.pair_id.as_str(), start.branch.as_str()), start)
            .is_some()
        {
            return Err("multiple confirmed attempts for one planned slot".into());
        }
    }
    let mut pair_ids = BTreeSet::new();
    let mut pairs = vec![];
    for (split, rows) in splits {
        for row in rows.as_array().ok_or("invalid Harness² split")? {
            let pair_id = row["pair_id"]
                .as_str()
                .filter(|s| !s.trim().is_empty())
                .ok_or("invalid pair ID")?;
            if !pair_ids.insert(pair_id) {
                return Err("duplicate planned pair".into());
            }
            serde_json::from_value::<Pin>(row["input"].clone())?.read(root)?;
            let mut branch = |arm: &'static str| {
                let request = &row["assignments"][arm];
                if !request.is_object() {
                    return Err("missing branch assignment".into());
                }
                let observed = row["arms"].get(arm).ok_or("missing Harness² arm")?;
                let start = slots.remove(&(pair_id, arm));
                match start {
                    Some(start)
                        if observed["attempt"] == start.attempt
                            && observed["start"] == serde_json::to_value(&start.receipt)? => {}
                    None if observed.is_null() => {}
                    _ => return Err("start does not match the Harness² observation".into()),
                }
                let assignment = Assignment {
                    root,
                    plan_sha256,
                    request,
                    model,
                    workflow: &input.workflow,
                    rubric,
                    input: &row["input"],
                    skill,
                };
                assignment.project(start)
            };
            pairs.push(Pair {
                pair_id: pair_id.to_string(),
                pins: json!({"split": split, "task_id": row["task_id"], "input": row["input"], "assignments": row["assignments"]}),
                baseline: branch("A")?, candidate: branch("B")?,
            });
        }
    }
    if !slots.is_empty() {
        return Err("start is outside the pinned pair set".into());
    }
    Ok(Series {
        metadata: json!({"experiment_id": result["experiment_id"], "provenance": result["provenance"],
                         "plan_sha256": plan_sha256, "harness_result": input.harness_result,
                         "model": model, "workflow": input.workflow, "skill": skill, "rubric": rubric}),
        pairs,
        audit: json!({"duplicate_start_imports": duplicate_starts}),
    })
}

fn totals<'a>(branches: impl Iterator<Item = &'a Branch>) -> Value {
    let mut started = 0;
    let mut first = Counts::default();
    let mut latest = Counts::default();
    for branch in branches.filter(|branch| branch.attempt_id.is_some()) {
        started += 1;
        first.add(branch.first);
        latest.add(branch.latest);
    }
    json!({"started": started, "first": first, "latest": latest})
}

impl Series {
    pub fn profile(&self) -> Value {
        let complete = self.pairs.iter().filter(|pair| {
            pair.baseline.attempt_id.is_some() && pair.candidate.attempt_id.is_some()
        });
        let complete_count = complete.clone().count();
        json!({
            "schema": "experience-skill-series-profile/1",
            "series": self.metadata,
            "pairs_planned": self.pairs.len(),
            "pairs_complete_by_start": complete_count,
            "pairs_incomplete_by_start": self.pairs.len() - complete_count,
            "all_confirmed_starts": {
                "baseline": totals(self.pairs.iter().map(|pair| &pair.baseline)),
                "candidate": totals(self.pairs.iter().map(|pair| &pair.candidate)),
            },
            "paired_confirmed_starts": {
                "baseline": totals(complete.clone().map(|pair| &pair.baseline)),
                "candidate": totals(complete.map(|pair| &pair.candidate)),
            },
            "pairs": self.pairs,
            "audit": self.audit,
        })
    }

    pub fn registry(&self) -> Value {
        let rows: Vec<_> = self
            .pairs
            .iter()
            .flat_map(|pair| {
                [("baseline", &pair.baseline), ("candidate", &pair.candidate)].map(
                    |(name, branch)| {
                        json!({
                            "pair_id": pair.pair_id,
                            "branch": name,
                            "attempt_id": branch.attempt_id,
                            "start": branch.start,
                            "activation": branch.activation,
                        })
                    },
                )
            })
            .collect();
        json!({"schema": "registry-skill-series/1", "series": self.metadata, "rows": rows})
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn incomplete_and_unknown_are_distinct_from_a_refusal() {
        let branch = |attempt_id: Option<&str>, first, latest| Branch {
            attempt_id: attempt_id.map(str::to_string),
            start: Value::Null,
            activation: Value::Null,
            first,
            latest,
            revisions: Value::Null,
            metrics: Value::Null,
        };
        let series = Series {
            metadata: Value::Null,
            pairs: vec![
                Pair {
                    pair_id: "pair-1".into(),
                    pins: Value::Null,
                    baseline: branch(Some("a1"), None, Some(Outcome::Accepted)),
                    candidate: branch(Some("b1"), Some(Outcome::Refused), Some(Outcome::Refused)),
                },
                Pair {
                    pair_id: "pair-2".into(),
                    pins: Value::Null,
                    baseline: branch(Some("a2"), None, None),
                    candidate: branch(None, None, None),
                },
            ],
            audit: Value::Null,
        };
        let profile = series.profile();
        assert_eq!(profile["pairs_planned"], 2);
        assert_eq!(profile["pairs_complete_by_start"], 1);
        assert_eq!(profile["all_confirmed_starts"]["baseline"]["started"], 2);
        assert_eq!(profile["all_confirmed_starts"]["candidate"]["started"], 1);
        assert_eq!(
            profile["paired_confirmed_starts"]["baseline"]["first"]["unknown"],
            1
        );
        assert_eq!(
            profile["paired_confirmed_starts"]["baseline"]["latest"]["accepted"],
            1
        );
        assert_eq!(
            profile["paired_confirmed_starts"]["candidate"]["latest"]["refused"],
            1
        );
    }
}
