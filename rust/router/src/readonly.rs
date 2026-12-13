//! Project-local admission of read-only routes. No connector or decision transport.
use crate::contract::*;
use crate::engine;
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};
use std::fs;
use std::path::{Component, Path};

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Pin {
    pub id: String,
    pub version: String,
    pub sha256: String,
}

impl Pin {
    fn valid(&self) -> bool {
        !self.id.trim().is_empty() && !self.version.trim().is_empty() && valid_sha(&self.sha256)
    }
}

fn valid_sha(digest: &str) -> bool {
    digest.len() == 64
        && digest
            .bytes()
            .all(|ch| ch.is_ascii_digit() || (b'a'..=b'f').contains(&ch))
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Handoff {
    Local,
    External,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum ToolMode {
    Direct,
    McpCompact,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Action {
    pub operation: Pin,
    pub adapter: Pin,
    pub input_schema: Pin,
    pub mode: ToolMode,
    pub scope: Handoff,
    pub effect: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ApprovedSource {
    pub source: Pin,
    pub path: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Grant {
    pub id: String,
    pub scope: Handoff,
    pub sources: Vec<Pin>,
    pub actions: Vec<Pin>,
    pub valid_from: u64,
    pub valid_until: u64,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Policy {
    pub schema: String,
    pub project_id: String,
    pub sources: Vec<ApprovedSource>,
    pub actions: Vec<Observation>,
    pub grants: Vec<Grant>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Availability {
    Verified,
    Unavailable,
    Unknown,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Observation {
    pub action: Action,
    pub availability: Availability,
    pub verified_at: u64,
    pub valid_until: u64,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub schema_version: String,
    pub kind: String,
    pub trace_id: String,
    pub operation_id: String,
    pub payload: Payload,
}

#[derive(Debug, Clone, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Payload {
    pub project_id: String,
    pub task: Task,
    pub effect: String,
    pub scope: Handoff,
    pub sources: Vec<Pin>,
    pub required_axes: Vec<String>,
    pub grant_ref: String,
    pub actions: Vec<Observation>,
}

pub struct Prepared {
    pub experiment: Experiment,
    pub actions: Vec<Action>,
}

fn unique(values: impl IntoIterator<Item = String>) -> bool {
    let mut seen = BTreeSet::new();
    values
        .into_iter()
        .all(|value| !value.trim().is_empty() && seen.insert(value))
}

fn verify_source(root: &Path, entry: &ApprovedSource) -> Result<(), &'static str> {
    let relative = Path::new(&entry.path);
    if !entry.source.valid()
        || relative.as_os_str().is_empty()
        || relative
            .components()
            .any(|item| !matches!(item, Component::Normal(_)))
    {
        return Err("source_scope_invalid");
    }
    let path = root
        .join(relative)
        .canonicalize()
        .map_err(|_| "source_unavailable")?;
    if !path.starts_with(root) || !path.is_file() {
        return Err("source_scope_invalid");
    }
    let bytes = fs::read(path).map_err(|_| "source_unavailable")?;
    if sha256(&bytes) != entry.source.sha256 {
        return Err("source_sha_mismatch");
    }
    Ok(())
}

pub fn prepare(
    root: &Path,
    policy: &Policy,
    policy_sha: &str,
    request: &Request,
    checked_at: u64,
) -> Result<Prepared, &'static str> {
    let p = &request.payload;
    if request.schema_version != VERSION
        || request.kind != "router.readonly.request"
        || policy.schema != "router.local-policy/1"
    {
        return Err("schema_drift");
    }
    if p.project_id != policy.project_id
        || [
            &p.project_id,
            &request.trace_id,
            &request.operation_id,
            &p.task.id,
            &p.task.goal,
        ]
        .iter()
        .any(|value| value.trim().is_empty())
        || p.task.acceptance.is_empty()
        || p.task.requirements.is_empty()
        || p.task
            .acceptance
            .iter()
            .chain(&p.task.requirements)
            .any(|value| value.trim().is_empty())
    {
        return Err("request_scope_invalid");
    }
    if p.effect != "read" {
        return Err("read_only_required");
    }
    if p.required_axes.iter().any(|axis| axis != "action") {
        return Err("required_axis_unknown");
    }
    if p.required_axes.len() != 1 {
        return Err("required_axis_missing_or_repeated");
    }
    if p.sources.is_empty() || !unique(p.sources.iter().map(|pin| pin.id.clone())) {
        return Err("source_required");
    }
    if p.actions.is_empty() || !unique(p.actions.iter().map(|row| row.action.operation.id.clone()))
    {
        return Err("action_required");
    }
    if !unique(
        policy
            .sources
            .iter()
            .map(|row| format!("{}\0{}", row.source.id, row.source.version)),
    ) || !unique(policy.actions.iter().map(|row| {
        format!(
            "{}\0{}",
            row.action.operation.id, row.action.operation.version
        )
    })) || !unique(policy.grants.iter().map(|row| row.id.clone()))
    {
        return Err("policy_ambiguous");
    }
    let grant = policy
        .grants
        .iter()
        .find(|grant| grant.id == p.grant_ref)
        .ok_or("grant_unknown")?;
    if grant.scope != p.scope {
        return Err("grant_scope_mismatch");
    }
    if p.scope != Handoff::Local {
        return Err("external_handoff_disabled");
    }
    if checked_at < grant.valid_from {
        return Err("grant_not_yet_valid");
    }
    if checked_at >= grant.valid_until {
        return Err("grant_expired");
    }

    let root = root
        .canonicalize()
        .map_err(|_| "project_root_unavailable")?;
    for source in &p.sources {
        let entry = policy
            .sources
            .iter()
            .find(|entry| entry.source == *source)
            .ok_or("source_unknown")?;
        if !grant.sources.contains(source) {
            return Err("grant_source_mismatch");
        }
        verify_source(&root, entry)?;
    }
    let mut actions = Vec::new();
    for obs in &p.actions {
        let action = &obs.action;
        let known = policy
            .actions
            .iter()
            .find(|row| {
                row.action.operation.id == action.operation.id
                    && row.action.operation.version == action.operation.version
            })
            .ok_or("action_unknown")?;
        if known.action.input_schema != action.input_schema || !action.input_schema.valid() {
            return Err("schema_drift");
        }
        if known.action != *action || !action.operation.valid() || !action.adapter.valid() {
            return Err("action_snapshot_mismatch");
        }
        if action.effect != "read" {
            return Err("read_only_required");
        }
        if action.scope != p.scope {
            return Err("adapter_scope_mismatch");
        }
        if !grant.actions.contains(&action.operation) {
            return Err("grant_action_mismatch");
        }
        if [obs, known].iter().any(|row| {
            row.availability != Availability::Verified
                || checked_at < row.verified_at
                || checked_at >= row.valid_until
        }) {
            return Err("adapter_unavailable");
        }
        if obs != known {
            return Err("adapter_observation_mismatch");
        }
        actions.push(action.clone());
    }
    let options = actions
        .iter()
        .map(|action| OptionSpec {
            id: action.operation.id.clone(),
            version: action.operation.version.clone(),
            description: format!("Read-only action via {}", action.adapter.id),
            when: PriorChoices::new(),
        })
        .collect();
    let mut task = p.task.clone();
    task.context.extend(BTreeMap::from([
        ("readonly.request_sha256".into(), fingerprint(request)),
        ("readonly.policy_sha256".into(), policy_sha.into()),
    ]));
    Ok(Prepared {
        experiment: Experiment {
            schema_version: VERSION.into(),
            kind: EXPERIMENT_KIND.into(),
            id: format!("{}:{}", request.trace_id, request.operation_id),
            task,
            axes: vec![Axis {
                id: "action".into(),
                question: "Which admitted read-only action fits the task?".into(),
                requires: vec![],
                options,
            }],
            fixed_order: p.required_axes.clone(),
            required_axes: p.required_axes.clone(),
            compatibility: vec![],
            experience: vec![],
        },
        actions,
    })
}

#[derive(Debug, Deserialize, Serialize, PartialEq, Eq)]
#[serde(deny_unknown_fields)]
pub struct Verdict {
    pub status: String,
    pub reason: String,
    pub origin: Option<Origin>,
    pub stop: Option<Stop>,
    pub route: Vec<Step>,
    pub selected_action: Option<Action>,
    pub retry: Option<String>,
    pub original_operation: Option<String>,
}

pub fn blocked(code: &str) -> Verdict {
    Verdict {
        status: "blocked".into(),
        reason: code.into(),
        origin: None,
        stop: None,
        route: vec![],
        selected_action: None,
        retry: None,
        original_operation: None,
    }
}

pub fn verify(prepared: &Prepared, journal: &Journal) -> Verdict {
    if journal.input != prepared.experiment {
        return blocked("journal_snapshot_mismatch");
    }
    if engine::replay(journal).is_err() {
        return blocked("journal_replay_invalid");
    }
    let mut fixed = journal.runs.iter().filter(|run| run.mode == Mode::Fixed);
    let Some(run) = fixed.next() else {
        return blocked("journal_fixed_run_missing");
    };
    if fixed.next().is_some() {
        return blocked("journal_fixed_run_ambiguous");
    }

    let mut result = blocked("decision_incomplete");
    result.stop = Some(run.stop.clone());
    result.route = run.route.clone();
    for event in &run.events {
        let Attempt::Answer {
            receipt: Some(receipt),
            ..
        } = &event.attempt
        else {
            continue;
        };
        let proof_ok = match receipt.origin {
            Origin::Fixture => receipt.provider.is_none(),
            Origin::Recorded => receipt
                .provider
                .as_ref()
                .is_none_or(|proof| provider_evidence_valid(proof, &receipt.model_id)),
            Origin::Live => receipt
                .provider
                .as_ref()
                .is_some_and(|proof| provider_evidence_valid(proof, &receipt.model_id)),
        };
        if !proof_ok || result.origin.is_some_and(|origin| origin != receipt.origin) {
            return blocked("decision_origin_invalid");
        }
        result.origin = Some(receipt.origin);
    }
    match &run.stop {
        Stop::Unavailable {
            operation_ref: Some(operation),
            ..
        } if !operation.trim().is_empty() => {
            result.status = "unknown".into();
            result.reason = "decision_outcome_unknown".into();
            result.retry = Some("read_original".into());
            result.original_operation = Some(operation.clone());
        }
        Stop::Rejected { code } => result.reason = code.clone(),
        Stop::Clarify { .. } => result.reason = "decision_clarify".into(),
        Stop::Abstain { .. } => result.reason = "decision_abstain".into(),
        Stop::Unavailable { .. } => result.reason = "decision_unavailable".into(),
        Stop::Blocked { .. } => result.reason = "required_axis_blocked".into(),
        Stop::Complete => {
            let [step] = run.route.as_slice() else {
                return blocked("required_axis_missing_or_repeated");
            };
            if step.axis != "action" || run.compatibility_gate != CompatibilityGate::Passed {
                return blocked("route_incompatible");
            }
            let Some(action) = prepared.actions.iter().find(|action| {
                action.operation.id == step.choice_id
                    && action.operation.version == step.choice_version
            }) else {
                return blocked("action_snapshot_mismatch");
            };
            result.status = "verified".into();
            result.reason = "read_only_route_verified".into();
            result.selected_action = Some(action.clone());
        }
    }
    result
}

fn provider_evidence_valid(proof: &ProviderEvidence, model: &str) -> bool {
    valid_sha(&proof.request_sha256)
        && serde_json::from_str::<serde_json::Value>(&proof.response).is_ok_and(|value| {
            value["model"].as_str() == Some(model)
                && value["id"].as_str().is_some_and(|id| !id.trim().is_empty())
        })
}

#[derive(Debug, PartialEq, Eq, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub schema: String,
    pub request_sha256: String,
    pub policy_sha256: String,
    pub journal_sha256: String,
    pub checked_at: u64,
    pub scope: Handoff,
    pub verdict: Verdict,
}

pub fn receipt(
    root: &Path,
    policy: &Policy,
    policy_sha: &str,
    request: &Request,
    journal: &Journal,
    journal_sha: &str,
    checked_at: u64,
) -> Receipt {
    let verdict = match prepare(root, policy, policy_sha, request, checked_at) {
        Ok(prepared) => verify(&prepared, journal),
        Err(code) => blocked(code),
    };
    Receipt {
        schema: "router.readonly-receipt/1".into(),
        request_sha256: fingerprint(request),
        policy_sha256: policy_sha.into(),
        journal_sha256: journal_sha.into(),
        checked_at,
        scope: request.payload.scope,
        verdict,
    }
}
