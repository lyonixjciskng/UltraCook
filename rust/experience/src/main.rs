use experience_profile::{Counts, Outcome};
use serde::{Deserialize, Serialize};
use std::{
    collections::{BTreeMap, BTreeSet},
    env,
    error::Error,
    fs,
    path::Path,
};

mod decision_series;
mod pult_replay;

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(deny_unknown_fields)]
struct Version {
    id: String,
    version: String,
}

#[derive(Clone, Debug, Deserialize, Serialize, PartialEq, Eq, PartialOrd, Ord)]
#[serde(deny_unknown_fields)]
struct Variant {
    workflow: Version,
    executor: Version,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Sample {
    schema: String,
    snapshot: String,
    provenance: String,
    window: String,
    variants: BTreeSet<Variant>,
    attempts: Vec<Attempt>,
}

#[derive(Debug, Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Attempt {
    id: String,
    task: String,
    conditions: String,
    variant: Variant,
    source: String,
    history: Vec<Event>,
    cost: Option<Cost>,
}

#[derive(Debug, Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Cost {
    currency: String,
    amount: f64,
    source: String,
}

#[derive(Debug, Deserialize, Serialize, PartialEq)]
#[serde(deny_unknown_fields)]
struct Event {
    revision: u32,
    source: String,
    decision: Option<Outcome>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct Selection {
    schema: String,
    snapshot: String,
    origin: String,
    comparisons: Vec<Comparison>,
}

#[derive(Deserialize, Serialize)]
#[serde(tag = "decision", rename_all = "snake_case", deny_unknown_fields)]
enum Comparison {
    Compare {
        left: Variant,
        right: Variant,
        rationale: String,
    },
    Abstain {
        rationale: String,
    },
}

#[derive(Serialize)]
struct Row<'a> {
    variant: &'a Variant,
    denominator: usize,
    first: Counts,
    latest: Counts,
    attempts: Vec<&'a Attempt>,
    example: Option<&'a str>,
    counterexample: Option<&'a str>,
    unknown_cost_count: usize,
}

fn first_decision(attempt: &Attempt) -> Option<Outcome> {
    attempt
        .history
        .first()
        .filter(|event| event.revision == 1)
        .and_then(|event| event.decision)
}

fn latest_decision(attempt: &Attempt) -> Option<Outcome> {
    attempt.history.last().and_then(|event| event.decision)
}

fn order_history(attempt: &mut Attempt) {
    attempt.history.sort_by(|a, b| {
        a.revision
            .cmp(&b.revision)
            .then_with(|| a.source.cmp(&b.source))
    });
}

fn summarize<'a>(variant: &'a Variant, attempts: Vec<&'a Attempt>) -> Row<'a> {
    let mut first = Counts::default();
    let mut latest = Counts::default();
    for attempt in &attempts {
        first.add(first_decision(attempt));
        latest.add(latest_decision(attempt));
    }
    let example = attempts
        .iter()
        .find(|attempt| first_decision(attempt) == Some(Outcome::Accepted))
        .map(|attempt| attempt.source.as_str());
    let counterexample = attempts
        .iter()
        .find(|attempt| {
            matches!(
                first_decision(attempt),
                Some(Outcome::Rework | Outcome::Refused)
            )
        })
        .map(|attempt| attempt.source.as_str());
    Row {
        variant,
        denominator: attempts.len(),
        first,
        latest,
        example,
        counterexample,
        unknown_cost_count: attempts
            .iter()
            .filter(|attempt| attempt.cost.is_none())
            .count(),
        attempts,
    }
}

fn validate_attempt(attempt: &Attempt, variants: &BTreeSet<Variant>) -> Result<(), Box<dyn Error>> {
    let revisions_consistent = attempt
        .history
        .windows(2)
        .all(|pair| pair[0].revision < pair[1].revision || pair[0].decision == pair[1].decision);
    let valid_cost = attempt.cost.as_ref().is_none_or(|cost| {
        cost.amount.is_finite()
            && cost.amount >= 0.0
            && !cost.source.trim().is_empty()
            && !cost.currency.trim().is_empty()
    });
    if !variants.contains(&attempt.variant)
        || !revisions_consistent
        || !valid_cost
        || [
            &attempt.id,
            &attempt.task,
            &attempt.conditions,
            &attempt.source,
        ]
        .iter()
        .any(|value| value.trim().is_empty())
        || attempt
            .history
            .iter()
            .any(|event| event.revision == 0 || event.source.trim().is_empty())
    {
        return Err(format!("invalid attempt {}", attempt.id).into());
    }
    Ok(())
}

fn profile(sample: &Sample, selection: &Selection) -> Result<serde_json::Value, Box<dyn Error>> {
    if sample.schema != "experience-sample/1"
        || selection.schema != "experience-selection/1"
        || sample.snapshot != selection.snapshot
    {
        return Err("unsupported schema or selection references a different snapshot".into());
    }
    let mut unique = BTreeMap::new();
    for attempt in &sample.attempts {
        validate_attempt(attempt, &sample.variants)?;
        if let Some(previous) = unique.insert(attempt.id.as_str(), attempt) {
            if previous != attempt {
                return Err(format!("conflicting attempt {}", attempt.id).into());
            }
        }
    }

    let attempts_for = |variant: &Variant| -> Vec<&Attempt> {
        unique
            .values()
            .copied()
            .filter(|attempt| &attempt.variant == variant)
            .collect()
    };
    let all_rows: Vec<_> = sample
        .variants
        .iter()
        .map(|variant| summarize(variant, attempts_for(variant)))
        .collect();
    let mut comparisons = Vec::new();
    for comparison in &selection.comparisons {
        let Comparison::Compare {
            left,
            right,
            rationale,
        } = comparison
        else {
            comparisons.push(serde_json::to_value(comparison)?);
            continue;
        };
        let axis = match (
            left.workflow == right.workflow,
            left.executor == right.executor,
        ) {
            (false, true) => "workflow",
            (true, false) => "executor",
            _ => return Err("comparison must change exactly one axis".into()),
        };
        if !sample.variants.contains(left) || !sample.variants.contains(right) {
            return Err("comparison mentions an undeclared variant".into());
        }
        let left_attempts = attempts_for(left);
        let right_attempts = attempts_for(right);
        let left_keys = task_conditions(&left_attempts);
        let right_keys = task_conditions(&right_attempts);
        let shared: BTreeSet<_> = left_keys.intersection(&right_keys).copied().collect();
        let left_matched = left_attempts
            .into_iter()
            .filter(|attempt| {
                shared.contains(&(attempt.task.as_str(), attempt.conditions.as_str()))
            })
            .collect();
        let right_matched = right_attempts
            .into_iter()
            .filter(|attempt| {
                shared.contains(&(attempt.task.as_str(), attempt.conditions.as_str()))
            })
            .collect();
        comparisons.push(serde_json::json!({
            "decision": if shared.is_empty() { "no_overlap" } else { "compare" },
            "rationale": rationale, "axis": axis,
            "shared_task_conditions": shared,
            "left_only_task_conditions": left_keys.difference(&right_keys).collect::<Vec<_>>(),
            "right_only_task_conditions": right_keys.difference(&left_keys).collect::<Vec<_>>(),
            "left": summarize(left, left_matched),
            "right": summarize(right, right_matched),
        }));
    }

    Ok(serde_json::json!({
        "schema": "experience-profile/1",
        "snapshot": sample.snapshot,
        "provenance": sample.provenance,
        "window": sample.window,
        "selection_origin": selection.origin,
        "unique_attempts": unique.len(),
        "duplicate_attempt_records": sample.attempts.len() - unique.len(),
        "rows": all_rows,
        "comparisons": comparisons,
    }))
}

fn task_conditions<'a>(attempts: &[&'a Attempt]) -> BTreeSet<(&'a str, &'a str)> {
    attempts
        .iter()
        .map(|attempt| (attempt.task.as_str(), attempt.conditions.as_str()))
        .collect()
}

fn read_json<T: serde::de::DeserializeOwned>(path: &Path) -> Result<T, Box<dyn Error>> {
    let bytes = fs::read(path)?;
    serde_json::from_slice(&bytes).map_err(|error| format!("{}: {error}", path.display()).into())
}

fn main() -> Result<(), Box<dyn Error>> {
    let args: Vec<_> = env::args_os().skip(1).collect();
    if let [flag, report, pinned] = args.as_slice() {
        if flag == "--pult-replay" {
            let result = pult_replay::load(
                Path::new(report),
                pinned.to_str().ok_or("report SHA-256 must be text")?,
            )?;
            println!("{}", serde_json::to_string_pretty(&result)?);
            return Ok(());
        }
    }
    if let [flag, series] = args.as_slice() {
        if flag == "--skill-series" {
            let profile = experience_profile::skill_series::load(Path::new(series))?.profile();
            println!("{}", serde_json::to_string_pretty(&profile)?);
            return Ok(());
        }
    }
    let (sample_path, selection_path, series_path) = match args.as_slice() {
        [sample, selection] => (sample, selection, None),
        [sample, selection, flag, series] if flag == "--decision-series" => {
            (sample, selection, Some(Path::new(series)))
        }
        _ => return Err(
            "usage: experience-profile SAMPLE.json SELECTION.json [--decision-series SERIES.json] | --skill-series SERIES.json | --pult-replay REPORT.json REPORT-SHA256"
                .into(),
        ),
    };
    let mut sample: Sample = read_json(Path::new(sample_path))?;
    let selection = read_json(Path::new(selection_path))?;
    let observations = series_path.map(decision_series::load).transpose()?;
    let audit = observations.map(|observations| {
        sample.attempts.extend(observations.attempts);
        observations.report
    });
    for attempt in &mut sample.attempts {
        order_history(attempt);
    }
    let mut result = profile(&sample, &selection)?;
    if let Some(audit) = audit {
        result["decision_series"] = serde_json::to_value(audit)?;
    }
    println!("{}", serde_json::to_string_pretty(&result)?);
    Ok(())
}
