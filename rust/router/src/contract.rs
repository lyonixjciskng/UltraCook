use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;

pub const VERSION: &str = "1.0.0";
pub const EXPERIMENT_KIND: &str = "router.matrix.experiment";
pub const JOURNAL_KIND: &str = "router.matrix.journal";

pub type PriorChoices = BTreeMap<String, String>;

pub fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

pub fn fingerprint(value: &impl Serialize) -> String {
    sha256(&serde_json::to_vec(value).expect("matrix types serialize as JSON"))
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Task {
    pub id: String,
    pub goal: String,
    pub context: BTreeMap<String, String>,
    pub requirements: Vec<String>,
    pub acceptance: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct OptionSpec {
    pub id: String,
    pub version: String,
    pub description: String,
    pub when: PriorChoices,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Axis {
    pub id: String,
    pub question: String,
    pub requires: Vec<String>,
    pub options: Vec<OptionSpec>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Cohort {
    pub id: String,
    pub when: PriorChoices,
    pub comparable_count: u32,
    pub accepted_first: u32,
    pub accepted_rework: u32,
    pub rejected: u32,
    pub unknown: u32,
    pub evidence: Vec<String>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Experience {
    pub axis: String,
    pub option_id: String,
    pub cohort: Cohort,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Compatibility {
    pub first_axis: String,
    pub second_axis: String,
    pub allowed_pairs: Vec<[String; 2]>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Experiment {
    pub schema_version: String,
    pub kind: String,
    pub id: String,
    pub task: Task,
    pub axes: Vec<Axis>,
    pub fixed_order: Vec<String>,
    pub required_axes: Vec<String>,
    pub compatibility: Vec<Compatibility>,
    pub experience: Vec<Experience>,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Mode {
    Fixed,
    Adaptive,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Candidate {
    pub id: String,
    pub version: String,
    pub description: String,
    pub experience: Vec<Cohort>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ReadyAxis {
    pub id: String,
    pub question: String,
    pub admitted_value_count: usize,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Decision {
    SelectAxis {
        axes: Vec<ReadyAxis>,
    },
    SelectValue {
        axis: String,
        question: String,
        options: Vec<Candidate>,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub schema_version: String,
    pub kind: String,
    pub trace_id: String,
    pub operation_id: String,
    pub mode: Mode,
    pub task: Task,
    pub prior_route: Vec<Step>,
    pub decision: Decision,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Answer {
    SelectAxis {
        axis_id: String,
        rationale: String,
    },
    SelectValue {
        choice_id: String,
        rationale: String,
    },
    Abstain {
        reason: String,
    },
    Clarify {
        question: String,
    },
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum Origin {
    Fixture,
    Live,
    Recorded,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Receipt {
    pub id: String,
    pub model_id: String,
    pub origin: Origin,
    pub request_sha256: String,
    pub answer_sha256: String,
    pub source: String,
    pub provider: Option<ProviderEvidence>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ProviderEvidence {
    pub request_sha256: String,
    pub response: String,
    pub input_tokens: Option<u64>,
    pub output_tokens: Option<u64>,
    pub cost_usd: Option<String>,
    pub http_ms: Option<u64>,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum Attempt {
    Answer {
        raw_answer: String,
        receipt: Option<Receipt>,
    },
    Unavailable {
        code: String,
        operation_ref: Option<String>,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "kind", rename_all = "snake_case", deny_unknown_fields)]
pub enum AxisSource {
    FixedOrder,
    OnlyReadyAxis,
    Model { receipt_id: String },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Step {
    pub axis: String,
    pub choice_id: String,
    pub choice_version: String,
    pub axis_source: AxisSource,
    pub operation_id: String,
    pub receipt_id: String,
    pub request_sha256: String,
    pub rationale: String,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "status", rename_all = "snake_case", deny_unknown_fields)]
pub enum Stop {
    Complete,
    Blocked {
        axes_without_options: Vec<String>,
    },
    Unavailable {
        code: String,
        operation_ref: Option<String>,
    },
    Rejected {
        code: String,
    },
    Abstain {
        reason: String,
    },
    Clarify {
        question: String,
    },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(tag = "status", rename_all = "snake_case", deny_unknown_fields)]
pub enum Verdict {
    AcceptedAxis { axis: String },
    AcceptedValue { axis: String, choice_id: String },
    Stopped { stop: Stop },
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Event {
    pub request: Request,
    pub request_sha256: String,
    pub attempt: Attempt,
    pub verdict: Verdict,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Run {
    pub mode: Mode,
    pub events: Vec<Event>,
    pub route: Vec<Step>,
    pub stop: Stop,
    pub missing_required_axes: Vec<String>,
    pub compatibility_gate: CompatibilityGate,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum CompatibilityGate {
    Passed,
    Pending,
    Failed,
}

#[derive(Debug, Clone, PartialEq, Eq, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Journal {
    pub schema_version: String,
    pub kind: String,
    pub input_sha256: String,
    pub input: Experiment,
    pub runs: Vec<Run>,
    pub runs_sha256: String,
}
