use serde_json::{json, Value};

const STATUS_SCHEMA: &str = "harness-chat-status/1";
const ACCEPTANCE_SCHEMA: &str = "harness-general-task-acceptance/1";
const ACCEPTANCE_KEYS: [&str; 5] = ["schema", "id", "result_sha256", "reviewer", "evidence"];

fn valid_id(text: &str) -> bool {
    text.len() == 32 && text.bytes().all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f'))
}

fn valid_sha(value: Option<&Value>) -> Option<&str> {
    value.and_then(Value::as_str).filter(|text| {
        text.len() == 64 && text.bytes().all(|byte| matches!(byte, b'0'..=b'9' | b'a'..=b'f'))
    })
}

fn python_space(character: char) -> bool {
    character.is_whitespace() || matches!(character, '\u{1c}'..='\u{1f}')
}

fn text_ok(value: &Value, limit: usize) -> bool {
    value.as_str().map_or(false, |text| {
        !text.trim_matches(python_space).is_empty()
            && text.chars().count() <= limit
            && !text.contains('\0')
    })
}

fn receipt_ok(receipt: &Value, id: &str, result_sha: &str, result: &Value) -> bool {
    let exact = receipt.as_object().map_or(false, |row| {
        row.len() == ACCEPTANCE_KEYS.len() && ACCEPTANCE_KEYS.iter().all(|key| row.contains_key(*key))
    });
    let evidence = match &receipt["evidence"] {
        Value::String(_) => text_ok(&receipt["evidence"], 4000),
        Value::Array(items) => {
            !items.is_empty() && items.len() <= 30 && items.iter().all(|item| text_ok(item, 4000))
        }
        _ => false,
    };
    exact
        && receipt["schema"] == ACCEPTANCE_SCHEMA
        && receipt["id"] == id
        && receipt["result_sha256"] == result_sha
        && receipt["reviewer"] != result["agent_id"]
        && text_ok(&receipt["reviewer"], 150)
        && evidence
}

fn unverified(id: &str, reason: &str) -> Value {
    json!({
        "schema": "pult-general/1",
        "id": id,
        "state": "unknown",
        "result": { "recorded": false },
        "acceptance": { "state": "unknown", "sha256": null },
        "reason": reason,
    })
}

fn pending(id: &str, result_sha: &str) -> Value {
    json!({
        "schema": "pult-general/1",
        "id": id,
        "state": "pending",
        "result": { "recorded": true, "sha256": result_sha },
        "acceptance": { "state": "pending", "sha256": null },
    })
}

fn correction(id: &str, result_sha: &str, status: &Value) -> Value {
    let child = status["correction"]["child_id"].as_str().unwrap_or_default();
    let mut view = json!({
        "schema": "pult-general/1",
        "id": id,
        "state": "correction",
        "result": { "recorded": true, "sha256": result_sha },
        "acceptance": { "state": "blocked", "sha256": null },
    });
    if valid_id(child) && child != id {
        view["correction"] = json!({ "child_id": child });
    }
    view
}

pub fn project(observation: &Value) -> Value {
    let id = observation["id"].as_str().unwrap_or_default();
    if !valid_id(id) {
        return unverified("", "id_invalid");
    }
    let status = &observation["status"];
    let scope = status["schema"] == STATUS_SCHEMA
        && status["id"] == id
        && status["decision_mode"] == "general_matrix"
        && status["route"]["origin"] == "programmatic_local_keep"
        && status["route"]["target"]["kind"] == "leader"
        && status["completion_version"] == 2;
    if !scope {
        return unverified(id, "status_unverified");
    }
    let result = &status["result"];
    let result_file = &observation["result"];
    let result_sha = valid_sha(observation.get("result_sha256"));
    let acceptance_sha = valid_sha(observation.get("acceptance_sha256"));
    let acceptance_state = status["acceptance_state"].as_str().unwrap_or_default();
    let owner_trusts_result = match status["status"].as_str() {
        Some("coordinator_completed_review_pending") | Some("accepted") => true,
        Some("blocked") => matches!(
            status["reason"].as_str(),
            Some("host_ingress_correction_pending") | Some("host_ingress_acceptance_invalid")
        ),
        _ => false,
    };
    let completed = result["id"] == id
        && result["status"] == "coordinator_completed_review_pending"
        && result["outcome"] == "completed"
        && result["summary"].as_str().map_or(false, |text| !text.trim().is_empty())
        && result_file == result
        && owner_trusts_result;
    if status["status"] == "blocked"
        && status["reason"] == "host_ingress_correction_pending"
        && completed
        && result_sha.is_some()
    {
        return correction(id, result_sha.unwrap(), status);
    }
    if !completed || result_sha.is_none() {
        let state = if acceptance_state == "open" {
            "open"
        } else if acceptance_state == "blocked" || result["status"] == "coordinator_blocked" {
            "blocked"
        } else {
            "damaged"
        };
        return json!({
            "schema": "pult-general/1",
            "id": id,
            "state": state,
            "result": { "recorded": false },
            "acceptance": { "state": state, "sha256": null },
            "reason": "result_unverified",
        });
    }
    let result_sha = result_sha.unwrap();
    let receipt = &status["acceptance"];
    let acceptance_file = &observation["acceptance"];
    match acceptance_state {
        "pending" if status["status"] == "coordinator_completed_review_pending" && acceptance_sha.is_none() => pending(id, result_sha),
        "accepted" if status["status"] == "accepted" && acceptance_sha.is_some()
            && acceptance_file == receipt && receipt_ok(receipt, id, result_sha, result) => json!({
            "schema": "pult-general/1",
            "id": id,
            "state": "accepted",
            "result": { "recorded": true, "sha256": result_sha },
            "acceptance": { "state": "accepted", "sha256": acceptance_sha.unwrap() },
        }),
        _ => json!({
            "schema": "pult-general/1",
            "id": id,
            "state": "damaged",
            "result": { "recorded": true, "sha256": result_sha },
            "acceptance": { "state": "damaged", "sha256": null },
            "reason": "acceptance_damaged",
        }),
    }
}
