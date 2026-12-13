use serde::Deserialize;
use serde_json::json;
use std::{collections::HashSet, io, process::ExitCode};

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Request {
    schema_version: String,
    expected_id: String,
    case: Case,
    decision: Decision,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Case {
    schema_version: String,
    case_id: String,
    material_id: Option<String>,
    original_answer: Option<OriginalAnswer>,
    tool: String,
    tool_version: Option<String>,
    task: String,
    mechanism: String,
    verdict: String,
    sources: Vec<Source>,
    primary_source: String,
    limit: String,
    quick_step: String,
    options: Vec<OptionText>,
}

#[derive(Deserialize, PartialEq, Eq)]
#[serde(rename_all = "snake_case")]
enum AnswerStatus {
    SavedModelText,
    SavedStructuredOnly,
    Unavailable,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OriginalAnswer {
    status: AnswerStatus,
    source_id: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Source {
    id: String,
    #[serde(rename = "ref")]
    reference: String,
    snapshot: String,
    fact: String,
    #[serde(default)]
    metrics: Vec<Metric>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Metric {
    label: String,
    value: u64,
    unit: Unit,
}

#[derive(Deserialize)]
enum Unit {
    #[serde(rename = "байт")]
    Byte,
}

impl Unit {
    fn fits(&self, value: u64) -> bool {
        match self {
            Self::Byte => value <= 9_007_199_254_740_991,
        }
    }
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct OptionText {
    id: String,
    text: String,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Decision {
    schema_version: String,
    case_id: String,
    selected: String,
    source_ids: Vec<String>,
    reason: String,
    model: String,
}

fn require(condition: bool, message: &'static str) -> Result<(), &'static str> {
    if condition {
        Ok(())
    } else {
        Err(message)
    }
}

fn id_is_valid(id: &str) -> bool {
    !id.is_empty()
        && id
            .bytes()
            .all(|ch| ch.is_ascii_lowercase() || ch.is_ascii_digit() || ch == b'-')
}

fn not_blank(value: &str) -> bool {
    !value.trim().is_empty()
}

fn validate(req: &Request) -> Result<(), &'static str> {
    let case = &req.case;
    let decision = &req.decision;
    require(
        req.schema_version == "reels-validation-request/1",
        "unsupported validation request version",
    )?;
    require(
        case.schema_version == "reels-case/1",
        "unsupported case version",
    )?;
    require(
        decision.schema_version == "reels-decision/1",
        "unsupported decision version",
    )?;
    require(
        id_is_valid(&req.expected_id)
            && case.case_id == req.expected_id
            && decision.case_id == req.expected_id,
        "case ID mismatch",
    )?;
    if let Some(id) = &case.material_id {
        require(
            id.strip_prefix("ig:").is_some_and(|part| {
                part.len() == 11
                    && part
                        .bytes()
                        .all(|ch| ch.is_ascii_alphanumeric() || matches!(ch, b'-' | b'_'))
            }),
            "invalid Instagram material ID",
        )?;
    }
    require(
        [
            &case.tool,
            &case.task,
            &case.mechanism,
            &case.verdict,
            &case.limit,
            &case.quick_step,
            &decision.model,
            &decision.reason,
        ]
        .iter()
        .all(|v| not_blank(v))
            && case.tool_version.as_deref().is_none_or(not_blank),
        "blank required text or version",
    )?;

    let mut sources = HashSet::new();
    for source in &case.sources {
        require(
            id_is_valid(&source.id) && sources.insert(source.id.as_str()),
            "invalid or duplicate source ID",
        )?;
        require(
            [&source.reference, &source.snapshot, &source.fact]
                .iter()
                .all(|v| not_blank(v))
                && !source.reference.contains(['\r', '\n', '<', '>']),
            "invalid source reference or snapshot",
        )?;
        require(
            source
                .metrics
                .iter()
                .all(|m| not_blank(&m.label) && m.unit.fits(m.value)),
            "invalid metric label or range",
        )?;
    }
    require(
        sources.contains(case.primary_source.as_str()),
        "missing primary source",
    )?;
    if let Some(answer) = &case.original_answer {
        require(
            case.material_id.is_some() && sources.contains(answer.source_id.as_str()),
            "missing material ID or archive source",
        )?;
        if answer.status == AnswerStatus::Unavailable {
            require(
                case.tool_version.is_none() && case.sources.iter().all(|s| s.metrics.is_empty()),
                "unavailable material cannot carry a tool version or measurements",
            )?;
        }
    }

    let mut options = HashSet::new();
    for option in &case.options {
        require(
            id_is_valid(&option.id)
                && options.insert(option.id.as_str())
                && not_blank(&option.text),
            "invalid or duplicate option",
        )?;
    }
    require(
        options.len() >= 2 && options.contains(decision.selected.as_str()),
        "invalid selected option",
    )?;
    let mut used = HashSet::new();
    require(
        !decision.source_ids.is_empty()
            && decision
                .source_ids
                .iter()
                .all(|id| sources.contains(id.as_str()) && used.insert(id)),
        "missing, unknown or duplicate decision source",
    )
}

fn main() -> ExitCode {
    let result = serde_json::from_reader::<_, Request>(io::stdin().lock())
        .map_err(|err| err.to_string())
        .and_then(|req| {
            validate(&req)
                .map(|()| req.expected_id)
                .map_err(str::to_owned)
        });
    match result {
        Ok(id) => {
            println!(
                "{}",
                json!({
                    "schema_version": "reels-validation/1",
                    "case_id": id,
                    "status": "valid"
                })
            );
            ExitCode::SUCCESS
        }
        Err(err) => {
            eprintln!("{err}");
            ExitCode::FAILURE
        }
    }
}
