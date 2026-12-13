//! Verify and journal already recorded live decision evidence.
use crate::contract::*;
use crate::engine;
use serde::Deserialize;
use serde_json::Value;
use std::collections::BTreeMap;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Input {
    schema: String,
    experiment: Experiment,
    request_json: String,
    request_sha256: String,
    response_json: String,
    response_sha256: String,
    operation: String,
    bindings: BTreeMap<String, Binding>,
    rationale: String,
    #[serde(default)]
    backend: Option<Backend>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Backend {
    profile_sha256: String,
    requested_model: String,
    observed_model: String,
    observed_provider: String,
}
#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Binding {
    question: String,
    choices: BTreeMap<String, String>,
}

fn jev_profile(backend: &Backend, wire: &Value, raw: &Value, historical: bool) -> bool {
    let source = include_bytes!("../examples/openrouter-jev-profile.json");
    let profile: Value = serde_json::from_slice(source).expect("embedded backend profile");
    let pinned = wire["provider"]
        == serde_json::json!({"allow_fallbacks": false, "only": [profile["provider_slug"].clone()]});
    let archived = historical && wire["provider"] == serde_json::json!({"allow_fallbacks": false});
    backend.profile_sha256 == sha256(source)
        && profile["request_model"] == backend.requested_model
        && profile["response_model"] == backend.observed_model
        && profile["response_provider"] == backend.observed_provider
        && wire["model"] == backend.requested_model
        && raw["model"] == backend.observed_model
        && raw["provider"] == backend.observed_provider
        && (pinned || archived)
        && wire.get("models").is_none()
        && wire.get("route").is_none()
        && raw["refused"] != true
        && raw["id"].as_str().is_some_and(|id| !id.trim().is_empty())
}

fn choice<'a>(
    question: &Value,
    answer: &'a Value,
    quantized: bool,
) -> Result<(&'a str, bool), String> {
    let options = question["criteria"]
        .as_object()
        .ok_or("live_criteria_invalid")?;
    if question["type"] != "choice" || answer["type"] != "choice" {
        return Err("live_answer_type_or_catalog_mismatch".into());
    }
    let selected = answer["choice"]
        .as_str()
        .ok_or("live_answer_choice_invalid")?;
    if !options.contains_key(selected) {
        return Err("live_choice_not_admitted".into());
    }
    let vector = answer["probabilities"]
        .as_object()
        .ok_or("live_probability_shape")?;
    if vector.keys().ne(options.keys()) {
        return Err("live_probability_catalog".into());
    }
    let scores = vector
        .values()
        .map(|v| v.as_f64().filter(|p| (0.0..=1.0).contains(p)))
        .collect::<Option<Vec<_>>>()
        .ok_or("live_probability_invalid")?;
    let weight = vector[selected]
        .as_f64()
        .ok_or("live_probability_invalid")?;
    let drift = (scores.iter().sum::<f64>() - 1.0).abs();
    let rounded = drift > 1e-5;
    // The pinned Jev release has historical vectors quantized to hundredths, including sum 0.99.
    let acceptable_rounding = quantized
        && drift <= 0.01 + 1e-9
        && scores
            .iter()
            .all(|p| (p * 100.0 - (p * 100.0).round()).abs() <= 1e-7);
    if (rounded && !acceptable_rounding) || scores.iter().any(|score| *score > weight + 1e-8) {
        return Err("live_probability_winner_or_sum".into());
    }
    Ok((selected, rounded))
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Archive {
    schema: String,
    request_json: String,
    response_json: String,
    request_sha256: String,
    response_sha256: String,
    backend: Backend,
}

pub fn check_archive(input: Archive) -> Result<Value, String> {
    if input.schema != "router.openrouter-jev-audit/2"
        || sha256(input.request_json.as_bytes()) != input.request_sha256
        || sha256(input.response_json.as_bytes()) != input.response_sha256
    {
        return Err("live_evidence_binding_invalid".into());
    }
    let wire: Value = serde_json::from_str(&input.request_json).map_err(|_| "live_request_json")?;
    let raw: Value =
        serde_json::from_str(&input.response_json).map_err(|_| "live_response_json")?;
    if !jev_profile(&input.backend, &wire, &raw, true) {
        return Err("live_response_model_or_status".into());
    }
    let questions = wire["questions"].as_object().ok_or("live_request_axes")?;
    let answers = raw["answers"].as_object().ok_or("live_response_axes")?;
    if questions.is_empty() || questions.keys().ne(answers.keys()) {
        return Err("live_response_axes_or_pin".into());
    }
    let mut rounded = 0;
    for (key, question) in questions {
        rounded += usize::from(choice(question, &answers[key], true)?.1);
    }
    Ok(
        serde_json::json!({"schema": "router.openrouter-jev-audit-result/2", "status": "verified",
        "origin": "recorded", "dispatch_ready": false, "checked_choices": questions.len(),
        "hundredth_rounding_accepted": rounded, "observed_model": input.backend.observed_model,
        "observed_provider": input.backend.observed_provider, "request_sha256": input.request_sha256,
        "response_sha256": input.response_sha256}),
    )
}

pub fn check(input: Input) -> Result<Journal, String> {
    if sha256(input.request_json.as_bytes()) != input.request_sha256
        || sha256(input.response_json.as_bytes()) != input.response_sha256
        || input.rationale.trim().is_empty()
        || input.bindings.keys().ne(input
            .experiment
            .axes
            .iter()
            .map(|axis| &axis.id)
            .collect::<std::collections::BTreeSet<_>>())
    {
        return Err("live_evidence_binding_invalid".into());
    }
    let wire: Value = serde_json::from_str(&input.request_json).map_err(|_| "live_request_json")?;
    let raw: Value =
        serde_json::from_str(&input.response_json).map_err(|_| "live_response_json")?;
    let model = raw["model"].as_str().ok_or("live_response_model")?;
    let admitted = match (input.schema.as_str(), &input.backend) {
        ("router.live-check/1", None) => {
            wire["model"] == "respan/span-02"
                && matches!(model, "respan/span-02" | "respan/span-02-20261015")
                && input.operation == format!("jev-code:{}", input.request_sha256)
        }
        ("router.live-check/2", Some(backend)) => {
            jev_profile(backend, &wire, &raw, false)
                && input.operation == format!("openrouter-matrix:{}", input.request_sha256)
        }
        _ => false,
    };
    if !admitted
        || raw["refused"] == true
        || raw["id"].as_str().is_none_or(|id| id.trim().is_empty())
    {
        return Err("live_response_model_or_status".into());
    }
    let qs = wire["questions"].as_object().ok_or("live_request_axes")?;
    let answers = raw["answers"].as_object().ok_or("live_response_axes")?;
    let ctx = &input.experiment.task.context;
    let packet_bound = ctx
        .get("context_packet")
        .zip(ctx.get("context_packet_sha256"))
        .is_some_and(|(packet, pin)| {
            sha256(packet.as_bytes()) == *pin
                && wire["state"]["context_sha256"] == *pin
                && serde_json::from_str::<Value>(packet)
                    .is_ok_and(|value| value == wire["state"]["context"])
        });
    if qs.keys().ne(answers.keys()) || !packet_bound {
        return Err("live_response_axes_or_pin".into());
    }
    let reason = answers
        .get("reason")
        .and_then(|row| row["choice"].as_str())
        .ok_or("live_reason_choice_missing")?;
    if answers["reason"]["type"] != "choice"
        || qs["reason"]["criteria"][reason].as_str() != Some(input.rationale.as_str())
    {
        return Err("live_reason_not_bound".into());
    }
    if input.schema == "router.live-check/2" {
        choice(&qs["reason"], &answers["reason"], true)?;
    }
    let mut picks = BTreeMap::new();
    for (axis, binding) in &input.bindings {
        let question = qs.get(&binding.question).ok_or("live_question_absent")?;
        let answer = answers.get(&binding.question).ok_or("live_answer_absent")?;
        let choices = question["criteria"]
            .as_object()
            .ok_or("live_criteria_invalid")?;
        if question["type"] != "choice"
            || answer["type"] != "choice"
            || choices.keys().ne(binding.choices.keys())
            || binding.choices.iter().any(|(key, value)| key != value)
        {
            return Err("live_answer_type_or_catalog_mismatch".into());
        }
        let choice = choice(question, answer, input.schema == "router.live-check/2")?.0;
        let selected = binding
            .choices
            .get(choice)
            .ok_or("live_choice_not_admitted")?;
        picks.insert(axis.as_str(), selected);
    }
    let run = engine::run(&input.experiment, Mode::Fixed, |request| {
        let Decision::SelectValue { axis, .. } = &request.decision else {
            return Err("live_checked_axis_expected".into());
        };
        let choice = picks.get(axis.as_str()).ok_or("live_checked_axis_absent")?;
        let answer = if *choice == "NONE" {
            Answer::Abstain {
                reason: input.rationale.clone(),
            }
        } else if *choice == "CLARIFY" {
            Answer::Clarify {
                question: input.rationale.clone(),
            }
        } else {
            Answer::SelectValue {
                choice_id: (*choice).clone(),
                rationale: input.rationale.clone(),
            }
        };
        let raw_answer = serde_json::to_string(&answer).expect("typed answer");
        Ok(Attempt::Answer {
            receipt: Some(Receipt {
                id: format!("{}:{}", input.operation, axis),
                model_id: model.to_owned(),
                origin: Origin::Live,
                request_sha256: fingerprint(request),
                answer_sha256: sha256(raw_answer.as_bytes()),
                source: input.operation.clone(),
                provider: Some(ProviderEvidence {
                    request_sha256: input.request_sha256.clone(),
                    response: input.response_sha256.clone(),
                    input_tokens: None,
                    output_tokens: None,
                    cost_usd: None,
                    http_ms: None,
                }),
            }),
            raw_answer,
        })
    })?;
    let journal = engine::journal(input.experiment, vec![run]);
    engine::replay(&journal)?;
    Ok(journal)
}
