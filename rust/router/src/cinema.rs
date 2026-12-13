//! Route and handoff checks for the offline Cinema exercise.
use crate::contract::*;
use crate::{engine, fixture};
use serde::{Deserialize, Serialize};
use std::collections::{BTreeMap, BTreeSet};

pub const REQUEST_SCHEMA: &str = "harness-maf-cinema-route-request/1";
pub const RESULT_SCHEMA: &str = "harness-maf-cinema-route/1";
pub const INSTRUCTION_SCHEMA: &str = "harness-maf-cinema-instruction/1";
const PROFILE: &str = "cinema-local-workflow-first/1";
const FIXTURE_ID: &str = "cinema-local-v1";
const GOAL: &str = "С какого плеера продолжить сеанс при сбое?";
const CONSTRAINTS: [&str; 4] = [
    "use_exact_revision",
    "cite_version_and_line",
    "preserve_player_number",
    "no_external_actions",
];
const AXES: [&str; 3] = ["workflow", "model_id", "reasoning"];
const DIRECT: &str = "fixture:cinema-cite";
const REVIEW: &str = "fixture:cinema-crosscheck";
const CITER: &str = "fixture:cinema-text";
const REVIEWER: &str = "fixture:cinema-review";

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Input {
    pub schema: String,
    pub run_id: String,
    pub trace_id: String,
    pub facts: Facts,
    pub facts_sha256: String,
    pub criterion: Criterion,
    #[serde(default)]
    pub instruction: Option<InstructionPin>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Facts {
    pub schema: String,
    pub run_id: String,
    pub trace_id: String,
    pub document: Document,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Document {
    pub project_id: String,
    pub revision_id: String,
    pub version_id: String,
    pub logical_path: String,
    pub sha256: String,
    pub content_bytes: Vec<u8>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Criterion {
    pub goal: String,
    pub source_version: String,
    pub required_constraints: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Source {
    pub project_id: String,
    pub revision_id: String,
    pub version_id: String,
    pub logical_path: String,
    pub sha256: String,
    pub locator: String,
    pub excerpt: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub provider: String,
    pub model_id: String,
    pub model_version: String,
    pub role: String,
    pub scope: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct InstructionPin {
    pub sha256: String,
    pub payload: Instruction,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Instruction {
    pub schema: String,
    pub run_id: String,
    pub trace_id: String,
    pub facts_sha256: String,
    pub criterion_sha256: String,
    pub journal_sha256: String,
    pub goal: String,
    pub required_constraints: Vec<String>,
    pub source: Source,
    pub target: Target,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct JournalRef {
    pub path: String,
    pub sha256: String,
}

#[derive(Debug, Serialize)]
pub struct Gate {
    pub status: &'static str,
    pub code: String,
}

#[derive(Debug, Serialize)]
pub struct Readiness {
    pub instruction: Gate,
    pub executor_handoff: Gate,
}

#[derive(Debug, Serialize)]
pub struct Output {
    pub schema: &'static str,
    pub profile: &'static str,
    pub run_id: String,
    pub trace_id: String,
    pub facts_sha256: String,
    pub criterion_sha256: String,
    pub origin: &'static str,
    pub model_invoked: bool,
    pub execution_authorized: bool,
    pub source: Option<Source>,
    pub target: Option<Target>,
    pub route: Vec<Step>,
    pub stop: Option<Stop>,
    pub readiness: Readiness,
    pub decisions: Option<JournalRef>,
    pub verified_instruction_sha256: Option<String>,
}

pub struct Prepared {
    pub experiment: Experiment,
    source: Source,
}

fn strings(values: &[&str]) -> Vec<String> {
    values.iter().map(|value| (*value).to_owned()).collect()
}

pub fn canonical_sha(value: &impl Serialize) -> String {
    // Via Value, serde_json sorts object keys and emits compact UTF-8 JSON.
    fingerprint(&serde_json::to_value(value).expect("cinema types serialize as JSON"))
}

fn safe_id(value: &str) -> bool {
    (1..=128).contains(&value.len())
        && value
            .bytes()
            .all(|ch| ch.is_ascii_alphanumeric() || b"._:-".contains(&ch))
}

pub fn prepare(input: &Input) -> Result<Prepared, &'static str> {
    if input.schema != REQUEST_SCHEMA || input.facts.schema != "harness-maf-memory/1" {
        return Err("unsupported_schema");
    }
    if !safe_id(&input.run_id)
        || !safe_id(&input.trace_id)
        || input
            .trace_id
            .strip_prefix("trace:")
            .is_none_or(str::is_empty)
        || input.facts.run_id != input.run_id
        || input.facts.trace_id != input.trace_id
    {
        return Err("facts_identity_mismatch");
    }
    if input.facts_sha256 != canonical_sha(&input.facts) {
        return Err("facts_sha_mismatch");
    }
    if input.criterion.goal != GOAL {
        return Err("criterion_not_supported");
    }
    let constraints: BTreeSet<_> = input
        .criterion
        .required_constraints
        .iter()
        .map(String::as_str)
        .collect();
    if constraints != BTreeSet::from(CONSTRAINTS)
        || constraints.len() != input.criterion.required_constraints.len()
    {
        return Err("required_constraints_mismatch");
    }
    let (revision, digest, expected_excerpt) = match input.criterion.source_version.as_str() {
        "cinema-player-v1" => (
            "cinema-player-r1",
            "a5a82eff4d9df8e6ee666d7f7bfd69d29f9f1fd2bbccfa642a3ef4149667c38b",
            "Если основной плеер остановился, продолжить сеанс с плеера № 2.",
        ),
        "cinema-player-v2" => (
            "cinema-player-r2",
            "dcc5e1db014ee0d2cac8fd7270546aa0ce4dd3879504f58e2aa74663adffe848",
            "Если основной плеер остановился, продолжить сеанс с плеера № 3.",
        ),
        _ => return Err("source_version_not_supported"),
    };
    let doc = &input.facts.document;
    if doc.project_id != "cinema"
        || doc.revision_id != revision
        || doc.version_id != input.criterion.source_version
        || doc.logical_path != "projects/cinema/failover.md"
        || doc.sha256 != digest
        || sha256(&doc.content_bytes) != digest
    {
        return Err("source_not_pinned");
    }
    let line = std::str::from_utf8(&doc.content_bytes)
        .ok()
        .and_then(|text| text.lines().nth(2));
    if line != Some(expected_excerpt) {
        return Err("source_line_mismatch");
    }
    let source = Source {
        project_id: doc.project_id.clone(),
        revision_id: doc.revision_id.clone(),
        version_id: doc.version_id.clone(),
        logical_path: doc.logical_path.clone(),
        sha256: doc.sha256.clone(),
        locator: "line:3".into(),
        excerpt: expected_excerpt.into(),
    };
    let task = Task {
        id: format!("{}:{}", input.run_id, input.trace_id),
        goal: input.criterion.goal.clone(),
        context: BTreeMap::from([
            ("facts_sha256".into(), input.facts_sha256.clone()),
            ("criterion_sha256".into(), canonical_sha(&input.criterion)),
            ("source_version".into(), source.version_id.clone()),
            ("source_sha256".into(), source.sha256.clone()),
            ("source_locator".into(), source.locator.clone()),
            ("excerpt".into(), source.excerpt.clone()),
            ("profile".into(), PROFILE.into()),
        ]),
        requirements: input.criterion.required_constraints.clone(),
        acceptance: vec![
            "Ответ содержит номер плеера и ссылку на строку точной версии инструкции.".into(),
        ],
    };
    Ok(Prepared {
        experiment: experiment(input, task),
        source,
    })
}

fn option(id: &str, description: &str, when: PriorChoices) -> OptionSpec {
    OptionSpec {
        id: id.into(),
        version: "1".into(),
        description: description.into(),
        when,
    }
}

fn experiment(input: &Input, task: Task) -> Experiment {
    let axes = vec![
        Axis {
            id: "workflow".into(),
            question: "Как ответить по закреплённой инструкции?".into(),
            requires: vec![],
            options: vec![
                option(
                    DIRECT,
                    "Выписать ответ по строке закреплённой версии с точной ссылкой.",
                    PriorChoices::new(),
                ),
                option(
                    REVIEW,
                    "Сверить номер и версию двумя локальными проходами перед ответом.",
                    PriorChoices::new(),
                ),
            ],
        },
        Axis {
            id: "model_id".into(),
            question: "Какая локальная тестовая роль подходит workflow?".into(),
            requires: strings(&["workflow"]),
            options: vec![
                option(
                    CITER,
                    "Учебная роль для ответов с прямой цитатой.",
                    PriorChoices::new(),
                ),
                option(
                    REVIEWER,
                    "Учебная роль для повторной сверки текста.",
                    PriorChoices::new(),
                ),
            ],
        },
        Axis {
            id: "reasoning".into(),
            question: "Какой режим проверки совместим с локальной ролью?".into(),
            requires: strings(&["model_id"]),
            options: vec![
                option(
                    "literal",
                    "Один проход по источнику.",
                    PriorChoices::from([("model_id".into(), CITER.into())]),
                ),
                option(
                    "crosscheck",
                    "Сверка номера и ссылки двумя проходами.",
                    PriorChoices::from([("model_id".into(), REVIEWER.into())]),
                ),
            ],
        },
    ];
    Experiment {
        schema_version: VERSION.into(),
        kind: EXPERIMENT_KIND.into(),
        id: format!("{}:{}", PROFILE, input.trace_id),
        task,
        axes,
        fixed_order: strings(&AXES),
        required_axes: strings(&AXES),
        compatibility: vec![Compatibility {
            first_axis: "workflow".into(),
            second_axis: "model_id".into(),
            allowed_pairs: vec![
                [DIRECT.into(), CITER.into()],
                [REVIEW.into(), REVIEWER.into()],
            ],
        }],
        experience: vec![],
    }
}

pub fn fixture_journal(prepared: &Prepared) -> Result<Journal, String> {
    let run = engine::run(&prepared.experiment, Mode::Fixed, |request| {
        let Decision::SelectValue { axis, .. } = &request.decision else {
            return Err("unexpected_fixture_request".into());
        };
        let (choice, rationale) = match axis.as_str() {
            "workflow" => (
                DIRECT,
                "Вопрос разрешается по одной строке проверенной версии.",
            ),
            "model_id" => (
                CITER,
                "Локальная тестовая роль поддерживает прямое цитирование.",
            ),
            "reasoning" => ("literal", "Достаточно сверить строку и ссылку."),
            _ => return Err("unexpected_fixture_axis".into()),
        };
        Ok(fixture::prepared(
            request,
            FIXTURE_ID,
            &Answer::SelectValue {
                choice_id: choice.into(),
                rationale: rationale.into(),
            },
        ))
    })?;
    Ok(engine::journal(prepared.experiment.clone(), vec![run]))
}

fn gate(status: &'static str, code: impl Into<String>) -> Gate {
    Gate {
        status,
        code: code.into(),
    }
}

pub fn blocked(input: &Input, origin: &'static str, reason: &str) -> Output {
    Output {
        schema: RESULT_SCHEMA,
        profile: PROFILE,
        run_id: input.run_id.clone(),
        trace_id: input.trace_id.clone(),
        facts_sha256: input.facts_sha256.clone(),
        criterion_sha256: canonical_sha(&input.criterion),
        origin,
        model_invoked: false,
        execution_authorized: false,
        source: None,
        target: None,
        route: vec![],
        stop: None,
        readiness: Readiness {
            instruction: gate("blocked", reason),
            executor_handoff: gate("blocked", reason),
        },
        decisions: None,
        verified_instruction_sha256: None,
    }
}

pub fn evaluate(
    input: &Input,
    prepared: &Prepared,
    journal: &Journal,
    evidence: JournalRef,
    origin: &'static str,
) -> Output {
    if journal.runs.len() != 1 || journal.runs[0].mode != Mode::Fixed {
        return blocked(input, origin, "journal_policy_mismatch");
    }
    if AXES.iter().any(|axis| {
        !journal
            .input
            .required_axes
            .iter()
            .any(|candidate| candidate == axis)
    }) {
        return blocked(input, origin, "required_axis_missing");
    }
    if journal.input != prepared.experiment {
        return blocked(input, origin, "journal_snapshot_mismatch");
    }
    if engine::replay(journal).is_err() {
        return blocked(input, origin, "journal_replay_invalid");
    }
    let run = &journal.runs[0];
    if run.events.iter().any(|event| {
        matches!(&event.attempt, Attempt::Answer { receipt: Some(receipt), .. }
            if receipt.origin != Origin::Fixture || receipt.provider.is_some()
                || receipt.source != FIXTURE_ID || receipt.model_id != "fixture:decision"
                || receipt.id != format!("fixture:{FIXTURE_ID}:{}", event.request_sha256))
    }) {
        return blocked(input, origin, "non_fixture_decision");
    }
    let reason = match &run.stop {
        Stop::Complete => "route_ready",
        Stop::Rejected { code } => code,
        Stop::Blocked { .. } => "required_axis_blocked",
        Stop::Unavailable { .. } => "decision_unavailable",
        Stop::Abstain { .. } => "decision_abstained",
        Stop::Clarify { .. } => "decision_clarification_required",
    };
    let mut result = blocked(input, origin, reason);
    result.source = Some(prepared.source.clone());
    result.decisions = Some(evidence.clone());
    result.route = run.route.clone();
    result.stop = Some(run.stop.clone());
    if run.stop != Stop::Complete {
        return result;
    }
    let [workflow, model, reasoning] = run.route.as_slice() else {
        result.readiness.instruction = gate("blocked", "required_axis_missing");
        result.readiness.executor_handoff = gate("blocked", "required_axis_missing");
        return result;
    };
    if [
        workflow.axis.as_str(),
        model.axis.as_str(),
        reasoning.axis.as_str(),
    ] != AXES
        || run.compatibility_gate != CompatibilityGate::Passed
        || !run.missing_required_axes.is_empty()
        || [workflow, model, reasoning]
            .iter()
            .any(|step| step.choice_version != "1")
    {
        result.readiness.instruction = gate("blocked", "route_compatibility_failed");
        result.readiness.executor_handoff = gate("blocked", "route_compatibility_failed");
        return result;
    }
    // Admission and availability are scoped to the explicitly declared local test roles.
    let role = match model.choice_id.as_str() {
        CITER => "technical-writer",
        REVIEWER => "technical-reviewer",
        _ => {
            result.readiness.instruction = gate("blocked", "local_test_role_unavailable");
            result.readiness.executor_handoff = gate("blocked", "local_test_role_unavailable");
            return result;
        }
    };
    let target = Target {
        provider: "demo".into(),
        model_id: model.choice_id.clone(),
        model_version: model.choice_version.clone(),
        role: role.into(),
        scope: "local_fixture_only".into(),
    };
    result.target = Some(target.clone());
    result.readiness.instruction = gate("ready", "pinned_facts_and_route");
    let mut handoff = "instruction_missing";
    if let Some(instruction) = &input.instruction {
        let expected = Instruction {
            schema: INSTRUCTION_SCHEMA.into(),
            run_id: input.run_id.clone(),
            trace_id: input.trace_id.clone(),
            facts_sha256: input.facts_sha256.clone(),
            criterion_sha256: result.criterion_sha256.clone(),
            journal_sha256: evidence.sha256,
            goal: input.criterion.goal.clone(),
            required_constraints: input.criterion.required_constraints.clone(),
            source: prepared.source.clone(),
            target,
        };
        handoff = if origin != "replay" {
            "instruction_requires_replay"
        } else if instruction.sha256 != canonical_sha(&instruction.payload) {
            "instruction_sha_mismatch"
        } else if instruction.payload != expected {
            "instruction_binding_mismatch"
        } else {
            result.verified_instruction_sha256 = Some(instruction.sha256.clone());
            "local_fixture_ready"
        };
    }
    result.readiness.executor_handoff = gate(
        if handoff == "local_fixture_ready" {
            "ready_local_fixture"
        } else {
            "blocked"
        },
        handoff,
    );
    result
}
