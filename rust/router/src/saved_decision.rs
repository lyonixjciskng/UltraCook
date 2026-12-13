//! Offline adapter for the saved executor-choice archive. Consumers receive the
//! same typed result from archive bytes; a projected verdict is never an input.
use crate::contract::sha256;
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::io;
use std::path::{Path, PathBuf};

type Checked<T> = Result<T, &'static str>;

const AXIS: &str = "executor";
const KIND: &str = "choice";
const RECEIPT: &str = "decision-receipt.json";
const LEGACY: &str = "derived-response.json";
const REPLY: &str = "response.json";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Query {
    pub schema: String,
    pub run_id: String,
    pub revision: String,
    pub request_sha256: String,
}

impl Query {
    pub fn validate(&self) -> Checked<()> {
        let id = self.run_id.as_bytes();
        let uuid = id.len() == 36
            && id.iter().enumerate().all(|(i, c)| {
                if [8, 13, 18, 23].contains(&i) {
                    *c == b'-'
                } else {
                    c.is_ascii_hexdigit()
                }
            });
        let revision = self.revision.strip_prefix("decision-").unwrap_or("");
        if self.schema != "registry-task-query/1"
            || !uuid
            || revision.starts_with('0')
            || revision.parse::<u64>().is_err()
            || !revision.bytes().all(|c| c.is_ascii_digit())
            || !digest_valid(&self.request_sha256)
        {
            return Err("invalid_task_query");
        }
        Ok(())
    }

    pub fn request_path(&self, runs_root: &Path) -> Checked<PathBuf> {
        self.validate()?;
        Ok(runs_root
            .join(&self.run_id)
            .join(&self.revision)
            .join("request.json"))
    }

    pub fn read_request(&self, path: &Path) -> Checked<Vec<u8>> {
        self.validate()?;
        let suffix = self.request_path(Path::new(""))?;
        if !path.is_absolute() || !path.ends_with(&suffix) {
            return Err("request_path_mismatch");
        }
        let resolved = fs::canonicalize(path).map_err(|_| "request_unavailable")?;
        if !resolved.ends_with(&suffix) {
            return Err("request_path_mismatch");
        }
        let raw = fs::read(resolved).map_err(|_| "request_unavailable")?;
        if !self.request_sha256.eq_ignore_ascii_case(&sha256(&raw)) {
            return Err("request_sha_mismatch");
        }
        Ok(raw)
    }
}

fn digest_valid(digest: &str) -> bool {
    digest.len() == 64 && digest.bytes().all(|c| c.is_ascii_hexdigit())
}

pub fn json_bytes(raw: &[u8]) -> &[u8] {
    raw.strip_prefix(b"\xef\xbb\xbf").unwrap_or(raw)
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct OptionPin {
    pub id: String,
    pub label: String,
    pub version: Option<String>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Status {
    NoResponse,
    Abstained,
    Rejected,
    Admitted,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ArtifactPin {
    pub file: &'static str,
    pub sha256: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize)]
pub struct ReceiptPin {
    pub id: String,
    pub format: &'static str,
    pub artifact: ArtifactPin,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Verification {
    pub schema: &'static str,
    pub run_id: String,
    pub revision: String,
    pub axis: &'static str,
    pub decision_type: &'static str,
    pub status: Status,
    pub reason: &'static str,
    pub request_sha256: String,
    pub historical_request_sha256: Option<String>,
    pub historical_response_sha256: Option<String>,
    pub admitted_options: Vec<OptionPin>,
    pub admitted_snapshot_sha256: Option<String>,
    pub response: Option<ArtifactPin>,
    pub receipt: Option<ReceiptPin>,
    pub model_id: Option<String>,
    pub choice_label: Option<String>,
    pub choice_probability: Option<f64>,
    pub selected: Option<OptionPin>,
    pub rationale: Option<String>,
    pub rationale_evidence: Option<&'static str>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SavedReceipt {
    schema: String,
    id: String,
    run_id: String,
    revision: String,
    axis: String,
    decision_type: String,
    request_sha256: String,
    admitted_snapshot_sha256: String,
    response_sha256: String,
    response_id: String,
}

#[derive(Deserialize)]
struct Candidate {
    id: String,
    label: Option<String>,
    eligible: Option<bool>,
    version: Option<String>,
}

#[derive(Deserialize)]
struct State {
    executors: Vec<Candidate>,
    run_id: Option<String>,
    revision: Option<String>,
}

fn read_optional(dir: &Path, filename: &str) -> Checked<Option<Vec<u8>>> {
    match fs::read(dir.join(filename)) {
        Ok(raw) => Ok(Some(raw)),
        Err(error) if error.kind() == io::ErrorKind::NotFound => Ok(None),
        Err(_) => Err("decision_artifact_unreadable"),
    }
}

fn artifact(file: &'static str, bytes: &[u8]) -> ArtifactPin {
    ArtifactPin {
        file,
        sha256: sha256(bytes),
    }
}

pub fn verify_archive(query: &Query, request_path: &Path, request_raw: &[u8]) -> Verification {
    let mut verification = Verification {
        schema: "router.decision-verification/1",
        run_id: query.run_id.clone(),
        revision: query.revision.clone(),
        axis: AXIS,
        decision_type: KIND,
        status: Status::Rejected,
        reason: "decision_unverified",
        request_sha256: sha256(request_raw),
        historical_request_sha256: None,
        historical_response_sha256: None,
        admitted_options: vec![],
        admitted_snapshot_sha256: None,
        response: None,
        receipt: None,
        model_id: None,
        choice_label: None,
        choice_probability: None,
        selected: None,
        rationale: None,
        rationale_evidence: None,
    };
    match verify(query, request_path, request_raw, &mut verification) {
        Ok((status, reason)) => {
            verification.status = status;
            verification.reason = reason;
        }
        Err(reason) => verification.reason = reason,
    }
    verification
}

fn field<'a>(value: &'a Value, name: &str) -> Checked<&'a str> {
    value[name]
        .as_str()
        .filter(|s| !s.trim().is_empty())
        .ok_or("decision_field_invalid")
}

fn check_identity(run: Option<&str>, revision: Option<&str>, query: &Query) -> Checked<()> {
    if run.is_some_and(|run| run != query.run_id)
        || revision.is_some_and(|revision| revision != query.revision)
    {
        return Err("decision_request_identity_mismatch");
    }
    Ok(())
}

fn snapshot(state: &State, allowed: &BTreeSet<String>) -> Checked<Vec<OptionPin>> {
    let mut by_label = BTreeMap::new();
    let mut ids = BTreeSet::new();
    for candidate in &state.executors {
        if candidate.id.trim().is_empty() || !ids.insert(&candidate.id) {
            return Err("decision_candidate_id_invalid");
        }
        if let Some(label) = &candidate.label {
            if label == "NONE"
                || label.trim().is_empty()
                || by_label.insert(label, candidate).is_some()
            {
                return Err("decision_candidate_label_invalid");
            }
        }
    }
    if !allowed.contains("NONE") {
        return Err("decision_none_not_offered");
    }
    allowed
        .iter()
        .filter(|label| *label != "NONE")
        .map(|label| {
            let candidate = by_label.get(label).ok_or("decision_option_unknown")?;
            if candidate.eligible != Some(true) {
                return Err("decision_option_excluded");
            }
            Ok(OptionPin {
                id: candidate.id.clone(),
                label: label.clone(),
                version: candidate.version.clone(),
            })
        })
        .collect()
}

fn require_choice(answer: &Value) -> Checked<()> {
    if answer["type"] != KIND {
        return Err("answer_type_mismatch");
    }
    Ok(())
}

fn winner_issue(label: &str, state: &State) -> &'static str {
    if state
        .executors
        .iter()
        .any(|c| (c.label.as_deref() == Some(label) || c.id == label) && c.eligible == Some(false))
    {
        "choice_excluded"
    } else {
        "choice_not_admitted"
    }
}

fn probabilities(value: &Value) -> Checked<BTreeMap<String, f64>> {
    value
        .as_object()
        .ok_or("answer_probabilities_invalid")?
        .iter()
        .map(|(key, entry)| {
            let probability = entry
                .as_f64()
                .filter(|p| (0.0..=1.0).contains(p))
                .ok_or("answer_probabilities_invalid")?;
            Ok((key.clone(), probability))
        })
        .collect()
}

fn verify(
    query: &Query,
    path: &Path,
    raw: &[u8],
    result: &mut Verification,
) -> Checked<(Status, &'static str)> {
    query.validate()?;
    if !query
        .request_sha256
        .eq_ignore_ascii_case(&result.request_sha256)
    {
        return Err("request_sha_mismatch");
    }
    let dir = path.parent().ok_or("request_path_mismatch")?;
    let response_bytes = read_optional(dir, REPLY)?;
    let new_receipt = read_optional(dir, RECEIPT)?;
    let legacy_receipt = read_optional(dir, LEGACY)?;
    let has_receipt = new_receipt.is_some() || legacy_receipt.is_some();

    let request: Value =
        serde_json::from_slice(json_bytes(raw)).map_err(|_| "decision_request_invalid")?;
    let state: State =
        serde_json::from_str(field(&request, "state")?).map_err(|_| "decision_state_invalid")?;
    check_identity(
        request["run_id"].as_str(),
        request["revision"].as_str(),
        query,
    )?;
    check_identity(state.run_id.as_deref(), state.revision.as_deref(), query)?;
    let primary = &request["questions"][AXIS];
    if primary.is_null() && response_bytes.is_none() && !has_receipt {
        return Ok((Status::NoResponse, "decision_response_missing"));
    }
    if primary["type"] != KIND {
        return Err("decision_request_type_invalid");
    }
    let offered: BTreeSet<_> = primary["criteria"]
        .as_object()
        .ok_or("decision_options_invalid")?
        .keys()
        .cloned()
        .collect();
    result.admitted_options = snapshot(&state, &offered)?;
    // Include the reserved abstention option explicitly in this versioned hash.
    result.admitted_snapshot_sha256 = Some(crate::contract::fingerprint(&json!({
        "axis": AXIS, "decision_type": KIND, "options": result.admitted_options, "abstention": "NONE"
    })));
    let Some(response_bytes) = response_bytes else {
        return if has_receipt {
            Err("decision_raw_response_missing")
        } else {
            Ok((Status::NoResponse, "decision_response_missing"))
        };
    };
    result.response = Some(artifact(REPLY, &response_bytes));
    let response: Value = serde_json::from_slice(json_bytes(&response_bytes))
        .map_err(|_| "decision_response_invalid")?;
    if new_receipt.is_none() && legacy_receipt.is_none() {
        return Err("decision_receipt_missing");
    }
    if new_receipt.is_some() && legacy_receipt.is_some() {
        return Err("decision_receipt_ambiguous");
    }
    let response_id = field(&response, "id")?;
    let request_model = field(&request, "model")?;
    let model_id = field(&response, "model")?;
    if model_id != request_model
        && !(legacy_receipt.is_some()
            && request_model == "respan/span-02"
            && model_id == "respan/span-02-20261015")
    {
        return Err("decision_model_mismatch");
    }

    let pick = if let Some(bytes) = new_receipt {
        let receipt: SavedReceipt =
            serde_json::from_slice(json_bytes(&bytes)).map_err(|_| "decision_receipt_invalid")?;
        if receipt.schema != "router.saved-decision-receipt/1" || receipt.id.trim().is_empty() {
            return Err("decision_receipt_invalid");
        }
        if receipt.request_sha256 != result.request_sha256
            || receipt.run_id != query.run_id
            || receipt.revision != query.revision
        {
            return Err("decision_receipt_request_mismatch");
        }
        if receipt.axis != AXIS
            || receipt.decision_type != KIND
            || Some(&receipt.admitted_snapshot_sha256) != result.admitted_snapshot_sha256.as_ref()
        {
            return Err("decision_receipt_snapshot_mismatch");
        }
        if receipt.response_sha256 != sha256(&response_bytes) || receipt.response_id != response_id
        {
            return Err("decision_receipt_response_mismatch");
        }
        if result
            .admitted_options
            .iter()
            .any(|option| option.version.as_ref().is_none_or(|s| s.trim().is_empty()))
        {
            return Err("decision_option_version_missing");
        }
        result.receipt = Some(ReceiptPin {
            id: receipt.id,
            format: "router.saved-decision-receipt/1",
            artifact: artifact(RECEIPT, &bytes),
        });
        if request["questions"]
            .as_object()
            .is_none_or(|questions| questions.len() != 1)
            || response["answers"]
                .as_object()
                .is_none_or(|answers| answers.len() != 1)
        {
            return Err("answer_questions_mismatch");
        }
        let answer = &response["answers"][AXIS];
        let pick = verified_answer(answer, &offered, &state)?;
        let rationale = answer
            .get("rationale")
            .ok_or("answer_rationale_missing")?
            .as_str()
            .ok_or("answer_rationale_invalid")?;
        if rationale.trim().is_empty() {
            return Err("answer_rationale_empty");
        }
        result.rationale = Some(rationale.to_owned());
        result.rationale_evidence = Some("verified");
        pick
    } else {
        let bytes = legacy_receipt.expect("one receipt");
        let derived: Value =
            serde_json::from_slice(json_bytes(&bytes)).map_err(|_| "decision_receipt_invalid")?;
        let ensemble = &derived["ensemble"];
        if derived["response_kind"] != "derived_permutation_mean"
            || ensemble["schema"] != "decision-ensemble-summary/1"
            || ensemble["aggregation"] != "arithmetic_mean_by_stable_label"
        {
            return Err("decision_receipt_invalid");
        }
        let canonical_request = historical_sha(&request);
        let canonical_response = historical_sha(&response);
        if ensemble["request_sha256"] != canonical_request {
            return Err("decision_receipt_request_mismatch");
        }
        if ensemble["raw_response_sha256"] != canonical_response
            || derived["id"] != response_id
            || derived["model"] != model_id
        {
            return Err("decision_receipt_response_mismatch");
        }
        result.historical_request_sha256 = Some(canonical_request);
        result.historical_response_sha256 = Some(canonical_response);
        result.receipt = Some(ReceiptPin {
            id: response_id.to_owned(),
            format: "decision-ensemble-summary/1",
            artifact: artifact(LEGACY, &bytes),
        });
        let pick = verified_ensemble(&request, &response, &derived, &offered, &state)?;
        // The ensemble establishes the choice, without binding a rationale to that choice.
        result.rationale_evidence = Some("legacy_unavailable");
        pick
    };
    result.model_id = Some(model_id.to_owned());
    result.choice_probability = Some(pick.1);
    result.choice_label = Some(pick.0.clone());
    if pick.0 == "NONE" {
        Ok((Status::Abstained, "decision_none"))
    } else {
        result.selected = result
            .admitted_options
            .iter()
            .find(|option| option.label == pick.0)
            .cloned();
        Ok((Status::Admitted, "decision_choice_verified"))
    }
}

fn verified_answer(
    answer: &Value,
    offered: &BTreeSet<String>,
    state: &State,
) -> Checked<(String, f64)> {
    require_choice(answer)?;
    let choice = field(answer, "choice")?;
    if !offered.contains(choice) {
        return Err(winner_issue(choice, state));
    }
    let vector = probabilities(&answer["probabilities"])?;
    if vector.keys().ne(offered)
        || (vector.values().sum::<f64>() - 1.0).abs() > 1e-5
        || vector.values().any(|p| *p > vector[choice])
    {
        return Err("answer_probabilities_invalid");
    }
    Ok((choice.into(), vector[choice]))
}

fn verified_ensemble(
    request: &Value,
    response: &Value,
    derived: &Value,
    offered: &BTreeSet<String>,
    state: &State,
) -> Checked<(String, f64)> {
    let questions = request["questions"]
        .as_object()
        .ok_or("answer_questions_mismatch")?;
    let answers = response["answers"]
        .as_object()
        .ok_or("answer_questions_mismatch")?;
    if questions.keys().ne(answers.keys())
        || !(1..=3).contains(&questions.len())
        || derived["ensemble"]["effective_orderings"].as_u64() != Some(questions.len() as u64)
        || derived["answers"]
            .as_object()
            .is_none_or(|map| map.len() != 1)
    {
        return Err("answer_questions_mismatch");
    }
    let answer = &derived["answers"][AXIS];
    require_choice(answer)?;
    let claimed = field(answer, "choice")?;
    if !offered.contains(claimed) {
        return Err(winner_issue(claimed, state));
    }

    let mut means: BTreeMap<_, _> = offered.iter().map(|label| (label, 0.0)).collect();
    for (name, question) in questions {
        if question["type"] != KIND
            || question["criteria"]
                .as_object()
                .is_none_or(|map| map.keys().ne(offered))
        {
            return Err("decision_ensemble_options_mismatch");
        }
        let answer = &answers[name];
        verified_answer(answer, offered, state)?;
        for (label, probability) in probabilities(&answer["probabilities"])? {
            *means.get_mut(&label).expect("same offered keys") += probability;
        }
    }
    for mean in means.values_mut() {
        *mean /= questions.len() as f64;
    }
    let (&winner, &probability) = means
        .iter()
        .reduce(|best, row| if row.1 > best.1 { row } else { best })
        .ok_or("answer_probabilities_invalid")?;
    let recorded = probabilities(&answer["probabilities"])?;
    if winner != claimed
        || means.iter().any(|(label, p)| {
            recorded
                .get(*label)
                .is_none_or(|value| (p - value).abs() > 1e-9)
        })
        || recorded.iter().any(|(label, p)| {
            !offered.contains(label)
                && (*p != 0.0
                    || !state
                        .executors
                        .iter()
                        .any(|row| row.label.as_ref() == Some(label)))
        })
    {
        return Err("decision_ensemble_result_mismatch");
    }
    Ok((claimed.into(), probability))
}

// Historical Python producer hashed json.dumps(sort_keys=True, ensure_ascii=False)
// with its default spaces. Archive number tokens were written by the same Python
// serializer and are retained by serde_json's arbitrary_precision feature.
fn historical_sha(value: &Value) -> String {
    fn write(value: &Value, output: &mut String) {
        match value {
            Value::Array(items) => {
                output.push('[');
                for (i, item) in items.iter().enumerate() {
                    if i != 0 {
                        output.push_str(", ");
                    }
                    write(item, output);
                }
                output.push(']');
            }
            Value::Object(entries) => {
                output.push('{');
                for (i, (key, item)) in entries.iter().enumerate() {
                    if i != 0 {
                        output.push_str(", ");
                    }
                    output.push_str(&serde_json::to_string(key).expect("JSON string"));
                    output.push_str(": ");
                    write(item, output);
                }
                output.push('}');
            }
            _ => output.push_str(&value.to_string()),
        }
    }
    let mut canonical = String::new();
    write(value, &mut canonical);
    sha256(canonical.as_bytes())
}
