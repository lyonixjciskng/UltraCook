use crate::artifacts::{checked_bytes, json_record, load, record, reference, Result};
use crate::packing::{compare, Card, Package};
use serde_json::{json, Value};
use std::path::Path;

pub const SCOPE: &str = "block:fixture-context";
const CARDS: &[u8] = include_bytes!("../fixtures/cards.json");
const EXPECTED: &[u8] = include_bytes!("../fixtures/expected.json");
const PACKERS: &[u8] = include_bytes!("packing.rs");
const SOURCE_STEP: &str = "step:fixture-context";

pub fn envelope(kind: &str, operation: &str, trace: &str, payload: Value) -> Value {
    json!({
        "kind": kind, "operation_id": operation, "trace_id": trace,
        "schema_version": "1.0.0", "payload": payload
    })
}

pub fn pin_inputs(dir: &Path, boundary: bool) -> Result<Value> {
    let cards = if boundary {
        String::from_utf8(CARDS.to_vec())?
            .replace("8\u{a0}кг", "8 кг")
            .into_bytes()
    } else {
        CARDS.to_vec()
    };
    let snapshot = record(
        dir,
        "cards.json",
        "snapshot:fixture-context",
        if boundary { "2" } else { "1" },
        &cards,
    )?;
    let expected = record(dir, "expected.json", "oracle:units", "1", EXPECTED)?;
    record(dir, "packing.rs", "source:packers", "1", PACKERS)?;
    let a = json_record(
        dir,
        "packer-a.json",
        "packer:A",
        "1",
        &json!({
            "variant": "A", "source": crate::artifacts::reference("source:packers", "1", PACKERS)
        }),
    )?;
    let b = json_record(
        dir,
        "packer-b.json",
        "packer:B",
        "1",
        &json!({
            "variant": "B", "source": crate::artifacts::reference("source:packers", "1", PACKERS)
        }),
    )?;
    let criterion = json_record(
        dir,
        "criterion.json",
        "check:preserve-units",
        "2",
        &json!({
            "oracle": expected, "card_count": 20, "candidate_required": 20, "minimum_gain": 2
        }),
    )?;
    let rule = json_record(
        dir,
        "rule.json",
        "rule:fit-context",
        "8",
        &json!({
            "scope_id": SCOPE, "criterion": criterion, "required_disposition": "candidate_for_release",
            "allow_automatic_activation": true, "require_completed_branches": true
        }),
    )?;
    let postcheck = json_record(
        dir,
        "postcheck.json",
        "check:read-canary",
        "2",
        &json!({
            "card_id": "c01", "expected": "12 мм"
        }),
    )?;
    let rollback = json_record(
        dir,
        "rollback.json",
        "rollback:fixture-context",
        "5",
        &json!({
            "scope_id": SCOPE, "from": b, "restore": a, "postcheck": postcheck
        }),
    )?;
    let grant = json_record(
        dir,
        "grant.json",
        "grant:context-only",
        "3",
        &json!({
            "permitted_scope": SCOPE, "write_target": "active.json", "rule": rule,
            "expected_current": a, "candidate": b, "postcheck": postcheck, "rollback": rollback
        }),
    )?;
    let inputs = json!({
        "snapshot": snapshot, "expected": expected, "baseline": a, "candidate": b,
        "criterion": criterion, "rule": rule, "grant": grant, "postcheck": postcheck, "rollback": rollback
    });
    json_record(dir, "inputs.json", "inputs:fixture-context", "1", &inputs)?;
    Ok(inputs)
}

pub fn evaluate(dir: &Path, pins: &Value, trace: &str, incomplete: bool) -> Result<Value> {
    let operation = format!("{trace}:compare");
    let request = envelope(
        "experiments.request",
        &operation,
        trace,
        json!({
            "source_step": SOURCE_STEP, "snapshot": pins["snapshot"], "baseline": pins["baseline"],
            "candidate": pins["candidate"], "criterion": pins["criterion"],
            "changed_factor": "excerpt packing", "execution_mode": "isolated", "external_effects": false
        }),
    );
    json_record(
        dir,
        "experiments.request.json",
        &operation,
        "1.0.0",
        &request,
    )?;
    let cards = checked_bytes(dir, "cards.json", &pins["snapshot"])?;
    let (baseline_run, candidate_run) = compare(&cards, incomplete)?;
    let mut payload = json!({
        "status": "evaluated", "source_step": SOURCE_STEP, "promotion_performed": false,
        "baseline": save_branch(dir, pins, "baseline", Some(baseline_run))?,
        "candidate": save_branch(dir, pins, "candidate", candidate_run)?
    });
    let assessment = score(dir, pins, &payload)?;
    payload["assessment"] =
        json_record(dir, "assessment.json", "assessment:units", "1", &assessment)?;
    payload["disposition"] = assessment["disposition"].clone();
    let result = envelope("experiments.result", &operation, trace, payload);
    json_record(dir, "experiments.result.json", &operation, "1.0.0", &result)
}

fn save_branch(dir: &Path, pins: &Value, name: &str, run: Option<(Package, u64)>) -> Result<Value> {
    let (status, output, ms) = match run {
        Some((package, ms)) => (
            "completed",
            json_record(
                dir,
                &format!("{name}.json"),
                &format!("package:{name}"),
                "1",
                &package,
            )?,
            json!(ms),
        ),
        None => ("failed", Value::Null, Value::Null),
    };
    Ok(json!({
        "variant": pins[name], "snapshot": pins["snapshot"], "output": output, "status": status,
        "usage": {"input_tokens": null, "output_tokens": null, "token_basis": "unknown", "duration_ms": ms, "cost_usd": 0}
    }))
}

pub fn score(dir: &Path, pins: &Value, payload: &Value) -> Result<Value> {
    let criterion: Value =
        serde_json::from_slice(&checked_bytes(dir, "criterion.json", &pins["criterion"])?)?;
    let expected: Package =
        serde_json::from_slice(&checked_bytes(dir, "expected.json", &criterion["oracle"])?)?;
    let cards: Vec<Card> =
        serde_json::from_slice(&checked_bytes(dir, "cards.json", &pins["snapshot"])?)?;
    let card_count = criterion["card_count"]
        .as_u64()
        .ok_or("missing card count")? as usize;
    if cards.len() != card_count
        || expected.len() != card_count
        || cards
            .iter()
            .map(|card| &card.id)
            .collect::<std::collections::BTreeSet<_>>()
            .len()
            != card_count
        || cards.iter().any(|card| !expected.contains_key(&card.id))
    {
        return Err("snapshot and oracle cover different cards".into());
    }
    let baseline = score_branch(dir, pins, payload, "baseline", &expected)?;
    let candidate = score_branch(dir, pins, payload, "candidate", &expected)?;
    let disposition = match (baseline["correct"].as_u64(), candidate["correct"].as_u64()) {
        (Some(a), Some(b))
            if Some(b) == criterion["candidate_required"].as_u64()
                && b.saturating_sub(a)
                    >= criterion["minimum_gain"]
                        .as_u64()
                        .ok_or("missing minimum gain")? =>
        {
            "candidate_for_release"
        }
        (Some(_), Some(_)) => "keep_baseline",
        _ => "inconclusive",
    };
    Ok(json!({
        "snapshot": pins["snapshot"], "criterion": pins["criterion"], "total": card_count,
        "baseline": baseline, "candidate": candidate, "disposition": disposition
    }))
}

fn score_branch(
    dir: &Path,
    pins: &Value,
    payload: &Value,
    name: &str,
    expected: &Package,
) -> Result<Value> {
    let branch = &payload[name];
    if branch["snapshot"] != pins["snapshot"] || branch["variant"] != pins[name] {
        return Err("branch does not match fixed inputs".into());
    }
    if branch["status"] != "completed" || branch["output"].is_null() {
        return Ok(json!({"correct": null, "mismatches": null, "output": branch["output"]}));
    }
    let actual: Package = serde_json::from_slice(&checked_bytes(
        dir,
        &format!("{name}.json"),
        &branch["output"],
    )?)?;
    if actual.keys().ne(expected.keys()) {
        return Ok(json!({"correct": null, "mismatches": null, "output": branch["output"]}));
    }
    let mismatches: Vec<_> = expected
        .iter()
        .filter(|(id, pairs)| actual.get(*id) != Some(*pairs))
        .map(|(id, _)| id)
        .collect();
    Ok(json!({
        "correct": expected.len() - mismatches.len(), "mismatches": mismatches, "output": branch["output"]
    }))
}

pub fn request_promotion(dir: &Path, pins: &Value, evaluated_ref: &Value) -> Result<Option<Value>> {
    let result: Value = serde_json::from_slice(&checked_bytes(
        dir,
        "experiments.result.json",
        evaluated_ref,
    )?)?;
    if result["payload"]["disposition"] != "candidate_for_release" {
        return Ok(None);
    }
    let trace = result["trace_id"].as_str().ok_or("missing trace")?;
    let operation = format!("{trace}:promote");
    let request = envelope(
        "experiments.promote.request",
        &operation,
        trace,
        json!({
            "scope_id": SCOPE, "rule": pins["rule"], "grant": pins["grant"],
            "assessed_experiment": evaluated_ref, "assessment": result["payload"]["assessment"],
            "candidate": pins["candidate"], "expected_current": pins["baseline"],
            "postcheck": pins["postcheck"], "rollback": pins["rollback"]
        }),
    );
    json_record(
        dir,
        "experiments.promote.request.json",
        &operation,
        "1.0.0",
        &request,
    )?;
    Ok(Some(request))
}

pub fn authorize(dir: &Path, pins: &Value, request: &Value) -> Result<()> {
    let q = &request["payload"];
    let rule: Value = serde_json::from_slice(&checked_bytes(dir, "rule.json", &pins["rule"])?)?;
    let grant: Value = serde_json::from_slice(&checked_bytes(dir, "grant.json", &pins["grant"])?)?;
    let result: Value = serde_json::from_slice(&checked_bytes(
        dir,
        "experiments.result.json",
        &q["assessed_experiment"],
    )?)?;
    let payload = &result["payload"];
    let assessment: Value =
        serde_json::from_slice(&checked_bytes(dir, "assessment.json", &q["assessment"])?)?;
    let recomputed = score(dir, pins, payload)?;
    let criterion: Value =
        serde_json::from_slice(&checked_bytes(dir, "criterion.json", &pins["criterion"])?)?;
    let rule_matches = request["schema_version"] == "1.0.0"
        && request["kind"] == "experiments.promote.request"
        && q["scope_id"] == SCOPE
        && q["scope_id"] == rule["scope_id"]
        && q["rule"] == pins["rule"]
        && pins["rule"]["id"] == "rule:fit-context"
        && pins["rule"]["version"] == "8"
        && criterion
            == json!({
                "oracle": reference("oracle:units", "1", EXPECTED),
                "card_count": 20, "candidate_required": 20, "minimum_gain": 2
            })
        && rule["criterion"] == pins["criterion"]
        && rule["allow_automatic_activation"] == true
        && rule["require_completed_branches"] == true;
    let grant_matches = q["scope_id"] == grant["permitted_scope"]
        && grant["write_target"] == "active.json"
        && q["grant"] == pins["grant"]
        && pins["grant"]["id"] == "grant:context-only"
        && pins["grant"]["version"] == "3"
        && q["rule"] == grant["rule"]
        && q["expected_current"] == pins["baseline"]
        && q["candidate"] == pins["candidate"]
        && q["expected_current"]["id"] == "packer:A"
        && q["candidate"]["id"] == "packer:B"
        && q["expected_current"] == grant["expected_current"]
        && q["candidate"] == grant["candidate"]
        && q["postcheck"] == grant["postcheck"]
        && q["rollback"] == grant["rollback"];
    let evidence_matches = result["trace_id"] == request["trace_id"]
        && request["operation_id"]
            == format!(
                "{}:promote",
                result["trace_id"].as_str().ok_or("missing trace")?
            )
        && q["assessment"] == payload["assessment"]
        && q["expected_current"] == payload["baseline"]["variant"]
        && q["candidate"] == payload["candidate"]["variant"]
        && payload["promotion_performed"] == false
        && assessment == recomputed
        && recomputed["disposition"] == payload["disposition"]
        && recomputed["disposition"] == rule["required_disposition"]
        && recomputed["disposition"] == "candidate_for_release";
    if !(rule_matches && grant_matches && evidence_matches) {
        return Err("promotion denied: scope, grant or evaluation mismatch".into());
    }
    let study_request = load(&dir.join("experiments.request.json"))?;
    if study_request["operation_id"] != result["operation_id"]
        || study_request["trace_id"] != result["trace_id"]
        || study_request["payload"]["snapshot"] != pins["snapshot"]
        || study_request["payload"]["criterion"] != pins["criterion"]
    {
        return Err("promotion denied: experiment binding mismatch".into());
    }
    Ok(())
}
