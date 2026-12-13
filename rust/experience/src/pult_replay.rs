use router_matrix::contract::sha256;
use serde_json::{json, Value};
use std::{error::Error, fs, path::Path};

type Result<T> = std::result::Result<T, Box<dyn Error>>;

pub fn load(path: &Path, pinned_sha: &str) -> Result<Value> {
    let bytes = fs::read(path).map_err(|error| format!("{}: {error}", path.display()))?;
    let mut result = parse_pinned(&bytes, pinned_sha)?;
    result["source"]["path"] = json!(path.to_string_lossy());
    Ok(result)
}

fn parse_pinned(bytes: &[u8], pinned_sha: &str) -> Result<Value> {
    let pinned = pinned_sha.trim().to_ascii_lowercase();
    if !is_sha(&pinned) {
        return Err("report SHA-256 must be 64 hex characters".into());
    }
    let actual = sha256(bytes);
    if actual != pinned {
        return Err("pinned report SHA-256 does not match the report".into());
    }
    parse_report(bytes, &actual)
}

fn parse_report(bytes: &[u8], report_sha: &str) -> Result<Value> {
    let report: Value = serde_json::from_slice(bytes)?;
    if report["schema"] != "harness-pult-comparison-result/1" {
        return Err("unsupported Pult comparison report".into());
    }
    let mode = text(&report, "mode")?;
    if mode != "recorded" && mode != "replay" {
        return Err("report mode must be recorded or replay".into());
    }
    if let Some(execution) = report.get("execution_mode").and_then(Value::as_str) {
        if execution != "replay" {
            return Err("report is not a replay".into());
        }
    }
    let experiment_id = text(&report, "experiment_id")?;
    let task_id = text(&report, "task_id")?;
    let plan_sha = text(&report, "plan_sha256")?;
    if !is_sha(plan_sha) {
        return Err("report plan SHA-256 is invalid".into());
    }
    let source = report
        .get("source")
        .filter(|value| value.is_object())
        .ok_or("report is missing source pins")?;
    let status_sha = text(source, "status_sha256")?;
    let result_sha = text(source, "result_sha256")?;
    if !is_sha(status_sha) || !is_sha(result_sha) {
        return Err("report source SHA-256 is invalid".into());
    }
    if report["paired_samples"].as_u64() != Some(1) {
        return Err("report must contain one paired sample".into());
    }
    if report["fresh_inferences"].as_u64() != Some(0) {
        return Err("report must show zero fresh inferences".into());
    }
    let arms = report
        .get("arms")
        .filter(|value| value.is_object())
        .ok_or("report is missing arm observations")?;
    let mut selected = serde_json::Map::new();
    for arm in ["baseline", "candidate"] {
        let value = arms
            .get(arm)
            .ok_or_else(|| format!("report is missing {arm}"))?;
        if text(value, "task_id")? != task_id {
            return Err(format!("{arm} belongs to another task").into());
        }
        if !same_sha(text(value, "source_status_sha256")?, status_sha) {
            return Err(format!("{arm} pins another source status").into());
        }
        let observation = value
            .get("observation")
            .filter(|value| value.is_object())
            .ok_or_else(|| format!("{arm} is missing its observation reference"))?;
        text(observation, "path")?;
        if !is_sha(text(observation, "sha256")?) {
            return Err(format!("{arm} observation SHA-256 is invalid").into());
        }
        selected.insert(arm.to_string(), value.clone());
    }
    let disposition = text(&report, "disposition")?;
    let costs = report
        .get("costs")
        .filter(|value| value.is_object())
        .cloned()
        .ok_or("report is missing costs")?;
    Ok(json!({
        "schema": "experience-pult-replay/1",
        "source": {
            "report_sha256": report_sha,
            "experiment_id": experiment_id,
            "task_id": task_id,
            "plan_sha256": plan_sha,
            "status_sha256": status_sha,
            "result_sha256": result_sha
        },
        "mode": "replay",
        "source_mode": mode,
        "replay_observation": {
            "experiment": {
                "id": experiment_id,
                "task_id": task_id,
                "plan_sha256": plan_sha
            },
            "paired_samples": 1,
            "arms": selected,
            "disposition": disposition,
            "fresh_inferences": 0,
            "confirmed_execution_attempts_added": 0,
            "costs": costs
        }
    }))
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

    #[test]
    fn rejects_wrong_report_sha_and_foreign_arm() {
        let task = "0123456789abcdef0123456789abcdef";
        let status_sha = "a".repeat(64);
        let report = json!({
            "schema": "harness-pult-comparison-result/1",
            "experiment_id": "pult-general-replay-1",
            "task_id": task,
            "plan_sha256": "c".repeat(64),
            "mode": "recorded",
            "execution_mode": "replay",
            "source": {
                "status_sha256": status_sha.clone(),
                "result_sha256": "b".repeat(64)
            },
            "paired_samples": 1,
            "fresh_inferences": 0,
            "costs": {"status": "unknown", "usd": null, "measured": false},
            "disposition": "baseline_unsupported",
            "arms": {
                "baseline": {
                    "task_id": task,
                    "source_status_sha256": status_sha.clone(),
                    "observation": {"path": "baseline.json", "sha256": "d".repeat(64)}
                },
                "candidate": {
                    "task_id": task,
                    "source_status_sha256": status_sha.clone(),
                    "observation": {"path": "candidate.json", "sha256": "e".repeat(64)}
                }
            }
        });
        let bytes = serde_json::to_vec(&report).unwrap();
        let sha = sha256(&bytes);
        let result = parse_pinned(&bytes, &sha).unwrap();
        assert_eq!(result["mode"], "replay");
        assert_eq!(
            result["replay_observation"]["confirmed_execution_attempts_added"],
            0
        );
        assert!(parse_pinned(&bytes, &"0".repeat(64)).is_err());

        let mut foreign = report;
        foreign["arms"]["candidate"]["task_id"] = json!("fedcba9876543210fedcba9876543210");
        let bytes = serde_json::to_vec(&foreign).unwrap();
        let sha = sha256(&bytes);
        assert!(parse_pinned(&bytes, &sha).is_err());
    }
}
