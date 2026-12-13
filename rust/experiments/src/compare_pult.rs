use crate::artifacts::Result;
use serde_json::{json, Value};
use std::fs;
use std::path::{Component, Path, PathBuf};

const PLAN: &str = "plan.json";

struct Expected {
    task_id: String,
    experiment_id: String,
    status_sha: String,
    result_sha: String,
    acceptance: String,
    receipt_sha: Option<String>,
}

pub fn run(directory: &Path, pinned_plan_sha: &str) -> Result<Value> {
    let pinned = pinned_plan_sha.trim().to_ascii_lowercase();
    if !is_sha(&pinned) {
        return Err("plan SHA-256 must be 64 hex characters".into());
    }
    let root = directory
        .canonicalize()
        .map_err(|error| format!("comparison folder: {error}"))?;
    if !root.is_dir() {
        return Err("comparison folder is not a directory".into());
    }
    let plan_path = checked_file(&root.join(PLAN), "plan")?;
    if !plan_path.starts_with(&root) {
        return Err("plan is outside the comparison folder".into());
    }
    let plan_bytes = fs::read(&plan_path)?;
    let plan_sha = sha(&plan_bytes);
    if plan_sha != pinned {
        return Err("pinned plan SHA-256 does not match plan.json".into());
    }
    let plan: Value = serde_json::from_slice(&plan_bytes)?;
    if text(&plan, "schema")? != "harness-pult-comparison-plan/1" {
        return Err("unsupported comparison plan".into());
    }
    let experiment_id = text(&plan, "experiment_id")?;
    let task_id = text(&plan, "task_id")?;
    let mode = text(&plan, "mode")?;
    if !matches!(mode, "recorded" | "replay") {
        return Err("plan mode must be recorded or replay".into());
    }
    let receipt_ref = match plan.get("receipt") {
        Some(value) if !value.is_null() => Some(value),
        _ => None,
    };
    let (_, status_bytes, status_sha) = checked_ref(
        &root,
        plan.get("status").ok_or("plan: missing status")?,
        "status",
    )?;
    let (_, result_bytes, result_sha) = checked_ref(
        &root,
        plan.get("result").ok_or("plan: missing result")?,
        "result",
    )?;
    let status: Value = serde_json::from_slice(&status_bytes)?;
    let raw_result: Value = serde_json::from_slice(&result_bytes)?;
    if text(&status, "schema")? != "harness-chat-status/1" {
        return Err("unsupported owner status".into());
    }
    if text(&status, "id")? != task_id {
        return Err("owner status belongs to another task".into());
    }
    if status.get("result") != Some(&raw_result) {
        return Err("owner status.result differs from result.json".into());
    }
    if text(&raw_result, "schema")? != "harness-general-coordinator-result/1" {
        return Err("unsupported raw result".into());
    }
    if text(&raw_result, "id")? != task_id {
        return Err("raw result belongs to another task".into());
    }
    if text(&raw_result, "status")? != "coordinator_completed_review_pending" {
        return Err("raw result has another status".into());
    }
    if text(&raw_result, "outcome")? != "completed" {
        return Err("raw result outcome is not completed".into());
    }
    let acceptance = text(&status, "acceptance_state")?;
    let status_label = text(&status, "status")?;
    let receipt_sha = match acceptance {
        "pending" => {
            if status_label != "coordinator_completed_review_pending" {
                return Err("pending status has an unexpected label".into());
            }
            if status
                .get("acceptance")
                .is_some_and(|value| !value.is_null())
            {
                return Err("pending status must not carry acceptance".into());
            }
            if receipt_ref.is_some() {
                return Err("pending plan must not pin a receipt".into());
            }
            None
        }
        "accepted" => {
            if status_label != "accepted" {
                return Err("accepted status has an unexpected label".into());
            }
            let owner_receipt = status
                .get("acceptance")
                .filter(|value| value.is_object())
                .ok_or("accepted status is missing acceptance")?;
            let pinned_receipt = receipt_ref.ok_or("accepted plan is missing its receipt file")?;
            let (_, receipt_bytes, receipt_sha) = checked_ref(&root, pinned_receipt, "receipt")?;
            let receipt: Value = serde_json::from_slice(&receipt_bytes)?;
            if owner_receipt != &receipt {
                return Err("status.acceptance differs from receipt.json".into());
            }
            if text(owner_receipt, "schema")? != "harness-general-task-acceptance/1" {
                return Err("unsupported receipt".into());
            }
            if text(owner_receipt, "id")? != task_id
                || !same_sha(text(owner_receipt, "result_sha256")?, &result_sha)
            {
                return Err("receipt does not bind this task/result".into());
            }
            Some(receipt_sha)
        }
        _ => return Err("acceptance_state must be pending or accepted".into()),
    };
    let expected = Expected {
        task_id: task_id.to_string(),
        experiment_id: experiment_id.to_string(),
        status_sha: status_sha.clone(),
        result_sha: result_sha.clone(),
        acceptance: acceptance.to_string(),
        receipt_sha,
    };
    let baseline = read_observation(
        &root,
        plan.get("baseline")
            .ok_or("plan: missing baseline observation")?,
        "baseline",
        &expected,
    )?;
    let candidate = read_observation(
        &root,
        plan.get("candidate")
            .ok_or("plan: missing candidate observation")?,
        "candidate",
        &expected,
    )?;
    let counts = json!({
        "baseline": arm_counts(&baseline),
        "candidate": arm_counts(&candidate)
    });
    let disposition = disposition(&baseline, &candidate);
    Ok(json!({
        "schema": "harness-pult-comparison-result/1",
        "experiment_id": experiment_id,
        "task_id": task_id,
        "plan_sha256": plan_sha,
        "mode": mode,
        "execution_mode": "replay",
        "source": {
            "status_sha256": &status_sha,
            "result_sha256": &result_sha,
            "status": plan["status"].clone(),
            "result": plan["result"].clone(),
            "receipt": receipt_ref.cloned().unwrap_or(Value::Null)
        },
        "paired_samples": 1,
        "arms": {"baseline": baseline, "candidate": candidate},
        "counts": counts,
        "disposition": disposition,
        "fresh_inferences": 0,
        "costs": {"status": "unknown", "usd": null, "measured": false}
    }))
}

fn read_observation(
    root: &Path,
    pin: &Value,
    arm: &str,
    expected: &Expected,
) -> Result<Value> {
    let (_, bytes, _) = checked_ref(root, pin, "observation")?;
    let observation: Value = serde_json::from_slice(&bytes)?;
    if text(&observation, "schema")? != "harness-pult-observation/1" {
        return Err("unsupported observation".into());
    }
    if text(&observation, "experiment_id")? != expected.experiment_id {
        return Err("observation belongs to another experiment".into());
    }
    if text(&observation, "task_id")? != expected.task_id {
        return Err("observation belongs to another task".into());
    }
    if !same_sha(
        text(&observation, "source_status_sha256")?,
        &expected.status_sha,
    ) {
        return Err("observation pins another source status".into());
    }
    if let Some(source_result) = observation
        .get("source_result_sha256")
        .and_then(Value::as_str)
    {
        if !same_sha(source_result, &expected.result_sha) {
            return Err("observation pins another source result".into());
        }
    }
    let http_status = observation["http_status"]
        .as_u64()
        .ok_or("observation is missing http_status")?;
    if http_status == 404 {
        return Ok(json!({
            "observation": pin,
            "http_status": 404,
            "task_id": &expected.task_id,
            "source_status_sha256": &expected.status_sha,
            "supported": false,
            "correct": Value::Null,
            "outcome": "unsupported",
            "checks": Vec::<Value>::new(),
            "view": Value::Null
        }));
    }
    if http_status != 200 {
        return Err("observation http_status must be 200 or 404".into());
    }
    let view = observation
        .get("body")
        .filter(|value| value.is_object())
        .ok_or("200 observation needs a view body")?
        .clone();
    if arm == "candidate" && view.get("schema").and_then(Value::as_str) != Some("pult-general/1") {
        return Err("candidate view must be pult-general/1".into());
    }
    let expected_result_sha = Value::String(expected.result_sha.clone());
    let expected_acceptance_sha = if expected.acceptance == "accepted" {
        Value::String(
            expected
                .receipt_sha
                .as_ref()
                .ok_or("accepted case has no receipt SHA")?
                .clone(),
        )
    } else {
        Value::Null
    };
    let checks = vec![
        json!({
            "check": "schema",
            "ok": view.get("schema").and_then(Value::as_str).is_some()
        }),
        json!({
            "check": "id",
            "ok": view.get("id").and_then(Value::as_str) == Some(expected.task_id.as_str())
        }),
        json!({
            "check": "state",
            "ok": view.get("state").and_then(Value::as_str) == Some(expected.acceptance.as_str())
        }),
        json!({
            "check": "result.recorded",
            "ok": view["result"].get("recorded").and_then(Value::as_bool) == Some(true)
        }),
        json!({
            "check": "result.sha256",
            "ok": view["result"]
                .get("sha256")
                .is_some_and(|value| value == &expected_result_sha)
        }),
        json!({
            "check": "acceptance.state",
            "ok": view["acceptance"].get("state").and_then(Value::as_str)
                == Some(expected.acceptance.as_str())
        }),
        json!({
            "check": "acceptance.sha256",
            "ok": view["acceptance"]
                .get("sha256")
                .is_some_and(|value| value == &expected_acceptance_sha)
        }),
    ];
    let correct = checks
        .iter()
        .all(|check| check["ok"].as_bool() == Some(true));
    let outcome = if correct { "correct" } else { "incorrect" };
    Ok(json!({
        "observation": pin,
        "http_status": http_status,
        "task_id": &expected.task_id,
        "source_status_sha256": &expected.status_sha,
        "supported": true,
        "correct": correct,
        "outcome": outcome,
        "checks": checks,
        "view": view
    }))
}

fn arm_counts(observation: &Value) -> Value {
    let supported = observation["supported"].as_bool().unwrap_or(false);
    let correct = observation["correct"].as_bool();
    json!({
        "supported": if supported { 1u64 } else { 0u64 },
        "unsupported": if supported { 0u64 } else { 1u64 },
        "correct": if correct == Some(true) { 1u64 } else { 0u64 },
        "incorrect": if correct == Some(false) { 1u64 } else { 0u64 }
    })
}

fn disposition(baseline: &Value, candidate: &Value) -> &'static str {
    let baseline_supported = baseline["supported"].as_bool().unwrap_or(false);
    let baseline_correct = baseline["correct"].as_bool();
    let candidate_supported = candidate["supported"].as_bool().unwrap_or(false);
    let candidate_correct = candidate["correct"].as_bool();
    match (baseline_supported, candidate_supported) {
        (false, false) => "both_unsupported",
        (false, true) => "baseline_unsupported",
        (true, false) => "candidate_unsupported",
        (true, true) => match (baseline_correct, candidate_correct) {
            (Some(true), Some(true)) => "tie",
            (Some(true), Some(false)) => "baseline_correct",
            (Some(false), Some(true)) => "candidate_correct",
            (Some(false), Some(false)) => "tie_incorrect",
            _ => "inconclusive",
        },
    }
}

fn checked_ref(root: &Path, pin: &Value, label: &str) -> Result<(PathBuf, Vec<u8>, String)> {
    let relative = pin
        .get("path")
        .and_then(Value::as_str)
        .ok_or_else(|| format!("{label}: missing path"))?;
    let expected = pin
        .get("sha256")
        .and_then(Value::as_str)
        .ok_or_else(|| format!("{label}: missing sha256"))?;
    if !is_sha(expected) {
        return Err(format!("{label}: bad sha256").into());
    }
    let relative = Path::new(relative);
    if relative.as_os_str().is_empty()
        || relative.is_absolute()
        || relative
            .components()
            .any(|part| !matches!(part, Component::Normal(_)))
    {
        return Err(format!("{label}: path must stay inside the comparison folder").into());
    }
    let path = checked_file(&root.join(relative), label)?;
    if !path.starts_with(root) {
        return Err(format!("{label}: path leaves the comparison folder").into());
    }
    let bytes = fs::read(&path).map_err(|error| format!("{label}: {error}"))?;
    let actual = sha(&bytes);
    if !same_sha(&actual, expected) {
        return Err(format!("{label}: SHA-256 mismatch").into());
    }
    Ok((path, bytes, actual))
}

fn checked_file(path: &Path, label: &str) -> Result<PathBuf> {
    let metadata = fs::symlink_metadata(path).map_err(|error| format!("{label}: {error}"))?;
    if metadata.file_type().is_symlink() || !metadata.is_file() {
        return Err(format!("{label}: expected a regular local file").into());
    }
    Ok(path
        .canonicalize()
        .map_err(|error| format!("{label}: {error}"))?)
}

fn sha(bytes: &[u8]) -> String {
    crate::artifacts::reference("pinned", "1", bytes)["sha256"]
        .as_str()
        .unwrap_or_default()
        .to_owned()
}

fn text<'a>(value: &'a Value, key: &str) -> Result<&'a str> {
    Ok(value
        .get(key)
        .and_then(Value::as_str)
        .filter(|value| !value.trim().is_empty())
        .ok_or_else(|| format!("missing or empty {key}"))?)
}

fn is_sha(value: &str) -> bool {
    value.len() == 64 && value.bytes().all(|byte| byte.is_ascii_hexdigit())
}

fn same_sha(left: &str, right: &str) -> bool {
    left.eq_ignore_ascii_case(right)
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn put(root: &Path, name: &str, value: &Value) -> Value {
        let bytes = serde_json::to_vec(value).unwrap();
        fs::write(root.join(name), &bytes).unwrap();
        json!({"path": name, "sha256": sha(&bytes)})
    }

    #[test]
    fn pending_unsupported_pair_and_rejections() {
        let dir = tempfile::tempdir().unwrap();
        let root = dir.path();
        let task = "0123456789abcdef0123456789abcdef";
        let raw_result = json!({
            "schema": "harness-general-coordinator-result/1",
            "id": task,
            "status": "coordinator_completed_review_pending",
            "outcome": "completed",
            "summary": "recorded ordinary General result",
            "artifacts": [],
            "input_sha256": "a".repeat(64),
            "context_sha256": "b".repeat(64)
        });
        let result_ref = put(root, "result.json", &raw_result);
        let status_ref = put(
            root,
            "status.json",
            &json!({
                "schema": "harness-chat-status/1",
                "id": task,
                "decision_mode": "general_matrix",
                "route": {"origin": "programmatic_local_keep"},
                "target": {"kind": "leader"},
                "status": "coordinator_completed_review_pending",
                "acceptance_state": "pending",
                "result": raw_result
            }),
        );
        let baseline_ref = put(
            root,
            "baseline.json",
            &json!({
                "schema": "harness-pult-observation/1",
                "experiment_id": "pult-general-replay-1",
                "task_id": task,
                "source_status_sha256": status_ref["sha256"],
                "http_status": 404,
                "body": {"error": "not found"}
            }),
        );
        let candidate_ref = put(
            root,
            "candidate.json",
            &json!({
                "schema": "harness-pult-observation/1",
                "experiment_id": "pult-general-replay-1",
                "task_id": task,
                "source_status_sha256": status_ref["sha256"],
                "http_status": 200,
                "body": {
                    "schema": "pult-general/1",
                    "id": task,
                    "state": "pending",
                    "result": {"recorded": true, "sha256": result_ref["sha256"]},
                    "acceptance": {"state": "pending", "sha256": null}
                }
            }),
        );
        let plan_ref = put(
            root,
            "plan.json",
            &json!({
                "schema": "harness-pult-comparison-plan/1",
                "experiment_id": "pult-general-replay-1",
                "mode": "recorded",
                "task_id": task,
                "status": status_ref,
                "result": result_ref,
                "receipt": null,
                "baseline": baseline_ref,
                "candidate": candidate_ref
            }),
        );
        let report = run(root, plan_ref["sha256"].as_str().unwrap()).unwrap();
        assert_eq!(report["paired_samples"], 1);
        assert_eq!(report["arms"]["baseline"]["outcome"], "unsupported");
        assert_eq!(report["arms"]["candidate"]["correct"], true);
        assert_eq!(report["disposition"], "baseline_unsupported");
        assert_eq!(report["fresh_inferences"], 0);
        assert!(run(root, &"0".repeat(64)).is_err());

        let mut plan: Value =
            serde_json::from_slice(&fs::read(root.join("plan.json")).unwrap()).unwrap();
        let mut baseline: Value =
            serde_json::from_slice(&fs::read(root.join("baseline.json")).unwrap()).unwrap();
        baseline["task_id"] = json!("fedcba9876543210fedcba9876543210");
        plan["baseline"] = put(root, "baseline.json", &baseline);
        let plan_ref = put(root, "plan.json", &plan);
        assert!(run(root, plan_ref["sha256"].as_str().unwrap()).is_err());
    }
}
