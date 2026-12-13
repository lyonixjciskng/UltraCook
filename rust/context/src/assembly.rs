use crate::memory::{
    Candidate, Claim, EvidenceMode, MemoryPort, SearchResults, Style, TemplateOption,
};
use crate::wire::{
    fingerprint, sha256, valid_id, valid_sha, DecisionRef, Failure, Origin, Outcome, Pin, Request,
    Task,
};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::HashSet;

pub struct Prepared {
    pub input: Value,
    search: SearchResults,
}

pub fn prepare(request: &Request, memory: &impl MemoryPort, compact: bool) -> Outcome<Prepared> {
    let search = memory.search(request, compact)?;
    if search.templates.is_empty() {
        return Err(Failure::unavailable(
            "no_template",
            "No pinned template supports the target role.",
        ));
    }
    let candidates = if compact {
        Value::Array(search.candidates.iter().map(fragment_ref).collect())
    } else {
        json!(search.candidates)
    };
    let mut input = json!({
        "schema": if compact { "context.selection-compact/1" } else { "context.selection-input/1" },
        "request_sha256": fingerprint(request),
        "task": request.payload.task, "target": request.payload.target,
        "budget": request.payload.budget, "route": request.payload.route,
        "candidates": candidates, "templates": search.templates,
    });
    if compact {
        input["packet_sha256"] = json!(fingerprint(&input));
        check_budget(request, estimate(&input), "compact_index_budget_exceeded")?;
    }
    Ok(Prepared { search, input })
}

fn fragment_ref(candidate: &Candidate) -> Value {
    let mut entry = json!({
        "source": candidate.source, "locator": candidate.locator, "position": candidate.position,
        "fragment_sha256": sha256(candidate.excerpt.as_bytes()),
        "required": candidate.required, "matched_terms": candidate.matched_terms,
        "selectable": candidate.claim.is_some() || candidate.mode == Some(EvidenceMode::Verbatim),
    });
    entry["id"] = json!(fingerprint(&entry));
    entry
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct RevealRequest {
    schema: String,
    packet_sha256: String,
    fragments: Vec<String>,
}

pub fn reveal(
    request: &Request,
    prepared: &Prepared,
    packet: &Value,
    ask: &RevealRequest,
) -> Outcome<Value> {
    if packet != &prepared.input || packet["packet_sha256"] != ask.packet_sha256 {
        return Err(Failure::invalid(
            "compact_packet_mismatch",
            "Packet does not match this request and the current pinned catalog.",
        ));
    }
    let mut seen = HashSet::new();
    if ask.schema != "context.reveal-request/1"
        || ask.fragments.is_empty()
        || !ask
            .fragments
            .iter()
            .all(|id| valid_sha(id) && seen.insert(id))
    {
        return Err(Failure::invalid(
            "reveal_request_invalid",
            "Expected distinct fragment IDs from the sealed packet.",
        ));
    }
    let entries = packet["candidates"]
        .as_array()
        .expect("rebuilt compact packet");
    let mut fragments = Vec::new();
    for id in &ask.fragments {
        let (entry, candidate) = entries
            .iter()
            .zip(&prepared.search.candidates)
            .find(|(entry, _)| entry["id"] == *id)
            .ok_or_else(|| {
                Failure::denied(
                    "reveal_fragment_not_offered",
                    "Fragment is outside the sealed packet.",
                )
            })?;
        fragments.push(json!({"reference": entry, "excerpt": candidate.excerpt,
            "citation": candidate.citation, "claim": candidate.claim}));
    }
    let reply = json!({
        "schema": "context.revealed-fragments/1",
        "packet_sha256": ask.packet_sha256, "fragments": fragments,
    });
    check_budget(
        request,
        estimate(packet) + estimate(ask) + estimate(&reply),
        "reveal_budget_exceeded",
    )?;
    Ok(reply)
}

fn estimate(value: &impl Serialize) -> usize {
    serde_json::to_vec(value)
        .expect("serializable context frame")
        .len()
        + 32
}

fn check_budget(request: &Request, size: usize, code: &'static str) -> Outcome<()> {
    let limit = request.payload.budget.max_input_tokens;
    if size as u64 > limit {
        return Err(Failure::invalid(
            code,
            format!("Estimated input is {size} tokens (limit {limit})."),
        ));
    }
    Ok(())
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Decision {
    schema: String,
    input_sha256: String,
    decision: DecisionRef,
    receipt: Option<Pin>,
    template: Pin,
    template_why: String,
    selected: Vec<Selection>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Selection {
    source: Pin,
    locator: String,
    why: String,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Facts {
    task: Task,
    evidence: Vec<Evidence>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
struct Evidence {
    source: Pin,
    locator: String,
    citation: String,
    excerpt: String,
    claim: Option<Claim>,
}

pub struct Selected<'a> {
    pub input: Value,
    locked: Facts,
    template: &'a TemplateOption,
    decision: &'a Decision,
    considered: &'a [Candidate],
    selection_input_sha256: String,
}

pub fn select<'a>(
    request: &Request,
    prepared: &'a Prepared,
    choice: &'a Decision,
) -> Outcome<Selected<'a>> {
    let input_sha256 = fingerprint(&prepared.input);
    let reference = &choice.decision;
    if choice.schema != "context.selection-response/1"
        || !valid_id(&reference.id)
        || !valid_id(&reference.model_id)
        || !reference.request.valid()
        || choice.template_why.trim().is_empty()
        || choice.selected.is_empty()
    {
        return Err(Failure::invalid(
            "selection_invalid",
            "Selection must name a template, fragments, and reasons.",
        ));
    }
    if choice.input_sha256 != input_sha256 || reference.request.sha256 != input_sha256 {
        return Err(Failure::invalid(
            "selection_input_mismatch",
            "The selection addresses a different prepared input.",
        ));
    }
    provenance(reference.origin, choice.receipt.as_ref())?;
    let template = prepared
        .search
        .templates
        .iter()
        .find(|candidate| candidate.pin == choice.template)
        .ok_or_else(|| {
            Failure::denied(
                "template_not_offered",
                "Decision selected a template outside the offered set.",
            )
        })?;
    let mut seen = HashSet::new();
    let mut evidence = Vec::new();
    for item in &choice.selected {
        if item.why.trim().is_empty() || !seen.insert((&item.source, &item.locator)) {
            return Err(Failure::invalid(
                "selection_invalid",
                "Every selected fragment needs a distinct anchor and a reason.",
            ));
        }
        let candidate = prepared
            .search
            .candidates
            .iter()
            .find(|candidate| candidate.source == item.source && candidate.locator == item.locator)
            .ok_or_else(|| {
                Failure::denied(
                    "fragment_not_offered",
                    "Decision selected a fragment outside the verified candidates.",
                )
            })?;
        if candidate.claim.is_none() && candidate.mode != Some(EvidenceMode::Verbatim) {
            return Err(Failure::invalid(
                "fragment_missing_claim",
                "A fragment needs a verified structured claim or an explicit verbatim catalog entry.",
            ));
        }
        evidence.push(Evidence {
            source: candidate.source.clone(),
            locator: candidate.locator.clone(),
            citation: candidate.citation.clone(),
            excerpt: candidate.excerpt.clone(),
            claim: candidate.claim.clone(),
        });
    }
    if prepared.search.candidates.iter().any(|candidate| {
        candidate.required && !seen.contains(&(&candidate.source, &candidate.locator))
    }) {
        return Err(Failure::invalid(
            "required_fragment_missing",
            "Selection omitted a required source range.",
        ));
    }
    let locked = Facts {
        task: request.payload.task.clone(),
        evidence,
    };
    let input = json!({
        "schema": "context.adaptation-input/1",
        "selection_input_sha256": input_sha256, "selection_sha256": fingerprint(&json!({
            "template": choice.template, "template_why": choice.template_why,
            "selected": choice.selected, "decision": choice.decision, "receipt": choice.receipt,
        })),
        "target": request.payload.target, "template": template.pin,
        "protected": locked, "allowed_styles": template.body.styles,
    });
    if prepared.input["schema"] == "context.selection-compact/1" {
        check_budget(
            request,
            estimate(&input),
            "compact_adaptation_budget_exceeded",
        )?;
    }
    Ok(Selected {
        input,
        locked,
        template,
        decision: choice,
        considered: &prepared.search.candidates,
        selection_input_sha256: input_sha256,
    })
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Adaptation {
    schema: String,
    input_sha256: String,
    origin: Origin,
    receipt: Option<Pin>,
    editable: Style,
    protected: Facts,
}

pub fn assemble(
    request: &Request,
    selected: &Selected,
    answer: Option<&Adaptation>,
) -> (Outcome<Value>, Value) {
    let adapter_input_sha256 = fingerprint(&selected.input);
    let baseline = Style {
        task_intro: String::new(),
        evidence_intro: String::new(),
        reverse_requirements: false,
    };
    let adaptation = answer.map_or_else(
        || {
            json!({
                "mode": "assembled_blocks", "origin": null, "model_invoked_here": false,
            })
        },
        |response| {
            json!({
                "mode": "adapted", "origin": response.origin, "receipt": response.receipt,
                "receipt_verification": "caller_supplied", "model_invoked_here": false,
                "adapter_input_sha256": adapter_input_sha256,
            })
        },
    );
    let event = json!({
        "schema": "context.selection-event/1",
        "operation_id": request.operation_id,
        "trace_id": request.trace_id,
        "request_sha256": fingerprint(request),
        "selection_input_sha256": selected.selection_input_sha256,
        "selection": selected.decision.decision, "selection_receipt": selected.decision.receipt,
        "selection_model_invoked_here": false,
        "target": request.payload.target, "scope": request.payload.scope,
        "template": selected.template.pin, "template_why": selected.decision.template_why,
        "selected": selected.decision.selected,
        "considered": selected.considered.iter().map(|c| json!({
            "source": c.source, "locator": c.locator, "matched_terms": c.matched_terms,
            "has_verified_claim": c.claim.is_some()
        })).collect::<Vec<_>>(),
        "protected": selected.locked, "adaptation": adaptation,
        "budget": request.payload.budget, "input_token_estimator": "json_message_utf8_bytes_plus_32_per_message/1",
    });
    let result = (|| {
        let style = match answer {
            Some(response) => verify_adaptation(selected, response, &adapter_input_sha256)?,
            None => &baseline,
        };
        let messages = render(&selected.locked, style);
        let size = serde_json::to_vec(&messages)
            .expect("serializable messages")
            .len()
            + 32 * messages.len();
        if size as u64 > request.payload.budget.max_input_tokens {
            return Err(Failure::invalid(
                "input_budget_exceeded",
                format!(
                    "Estimated input is {size} tokens (limit {}).",
                    request.payload.budget.max_input_tokens
                ),
            ));
        }
        let fragments = selected
            .locked
            .evidence
            .iter()
            .zip(&selected.decision.selected)
            .map(|(e, choice)| {
                json!({"source": e.source, "locator": e.locator,
                "excerpt": e.excerpt, "why": choice.why})
            })
            .collect::<Vec<_>>();
        let facts = selected
            .locked
            .evidence
            .iter()
            .map(|e| json!({"text": e.excerpt, "evidence": [e.source]}))
            .collect::<Vec<_>>();
        Ok(json!({
            "status": "ok", "target": request.payload.target, "fragments": fragments, "facts": facts,
            "prompt": {"template": selected.template.pin, "messages": messages}, "gaps": [],
            "usage": {"input_tokens": size, "output_tokens": null, "token_basis": "estimated",
                "duration_ms": null, "cost_usd": null },
            "decisions": [selected.decision.decision],
            "selection_event": {"id": "event:context-selection", "version": "1", "sha256": fingerprint(&event)},
        }))
    })();
    (result, event)
}

fn verify_adaptation<'a>(
    selected: &Selected,
    answer: &'a Adaptation,
    input_sha256: &str,
) -> Outcome<&'a Style> {
    if answer.schema != "context.adaptation-response/1" || answer.input_sha256 != input_sha256 {
        return Err(Failure::invalid(
            "adaptation_input_mismatch",
            "Adapter response belongs to a different input or format.",
        ));
    }
    provenance(answer.origin, answer.receipt.as_ref())?;
    let expected = &selected.locked;
    let received = &answer.protected;
    if received.task != expected.task {
        return Err(Failure::invalid(
            "adaptation_task_changed",
            "Goal, requirements or acceptance criteria changed.",
        ));
    }
    if received.evidence.len() != expected.evidence.len() {
        return Err(Failure::invalid(
            "adaptation_evidence_changed",
            "Count of protected evidence entries changed.",
        ));
    }
    for (original, received) in expected.evidence.iter().zip(&received.evidence) {
        if original.claim.is_some() != received.claim.is_some() {
            return Err(Failure::invalid(
                "adaptation_claim_changed",
                "Structured claim presence changed.",
            ));
        }
        for (changed, code, field) in [
            (
                original.claim.as_ref().map(|c| &c.number)
                    != received.claim.as_ref().map(|c| &c.number),
                "adaptation_number_changed",
                "number",
            ),
            (
                original.claim.as_ref().map(|c| &c.unit)
                    != received.claim.as_ref().map(|c| &c.unit),
                "adaptation_unit_changed",
                "unit",
            ),
            (
                original.claim.as_ref().map(|c| &c.prohibition)
                    != received.claim.as_ref().map(|c| &c.prohibition),
                "adaptation_prohibition_changed",
                "prohibition",
            ),
            (
                original.source != received.source
                    || original.locator != received.locator
                    || original.citation != received.citation,
                "adaptation_link_changed",
                "source pin, locator or citation",
            ),
            (
                original.excerpt != received.excerpt,
                "adaptation_excerpt_changed",
                "verbatim excerpt",
            ),
        ] {
            if changed {
                return Err(Failure::invalid(
                    code,
                    format!("Protected {field} changed at {}.", original.locator),
                ));
            }
        }
    }
    if !selected.template.body.styles.contains(&answer.editable) {
        return Err(Failure::invalid(
            "adaptation_text_not_allowed",
            "Editable phrasing is outside the selected template's approved styles.",
        ));
    }
    Ok(&answer.editable)
}

fn render(facts: &Facts, style: &Style) -> Vec<Value> {
    let mut requirements = facts.task.requirements.clone();
    if style.reverse_requirements {
        requirements.reverse();
    }
    let mut system = vec![style.task_intro.as_str()];
    system.extend(
        requirements
            .iter()
            .chain(&facts.task.acceptance)
            .map(String::as_str),
    );
    let system = system
        .into_iter()
        .filter(|s| !s.is_empty())
        .collect::<Vec<_>>()
        .join(" ");
    let mut user = facts.task.goal.clone();
    for evidence in &facts.evidence {
        if style.evidence_intro.is_empty() {
            user.push_str(&format!("\n{}\n{}", evidence.citation, evidence.excerpt));
        } else {
            user.push_str(&format!(
                " {} {}. {}",
                style.evidence_intro, evidence.citation, evidence.excerpt
            ));
        }
    }
    vec![
        json!({"role": "system", "content": system}),
        json!({"role": "user", "content": user}),
    ]
}

fn provenance(origin: Origin, receipt: Option<&Pin>) -> Outcome<()> {
    if (origin != Origin::Fixture && receipt.is_none()) || receipt.is_some_and(|r| !r.valid()) {
        return Err(Failure::invalid(
            "response_provenance_invalid",
            "Live or recorded origin needs a valid producer receipt pin.",
        ));
    }
    Ok(())
}
