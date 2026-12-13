use crate::model::{current_chain, Chain};
use crate::store::{read_scoped_file, sha256, Memory, Project, Result};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

const WAREHOUSE: &[&str] = &[
    "склад",
    "склада",
    "складе",
    "складской",
    "складские",
    "складских",
    "складским",
    "сканер",
    "сканеры",
    "сканеров",
    "штрихкод",
    "штрихкоды",
    "warehouse",
    "scanner",
    "scanners",
    "barcode",
];
const LAB: &[&str] = &[
    "лаборатория",
    "лаборатории",
    "лабораторный",
    "лабораторные",
    "лабораторных",
    "лаба",
    "датчик",
    "датчики",
    "датчиков",
    "сенсор",
    "сенсоры",
    "lab",
    "laboratory",
    "sensor",
    "sensors",
];
const CINEMA: &[&str] = &[
    "кинотеатр",
    "кинотеатра",
    "кинотеатре",
    "сеанс",
    "сеанса",
    "сеансе",
    "кинопоказ",
    "кинопоказа",
    "плеер",
    "плеера",
    "cinema",
    "screening",
    "projector",
];
const DOMAIN: &[(&str, &[&str])] = &[
    ("warehouse_operations", WAREHOUSE),
    ("lab_monitoring", LAB),
    ("cinema_playback", CINEMA),
];
const SHARED: &[(&str, &[&str])] = &[
    ("north", &["север", "севера", "north"]),
    (
        "failover",
        &[
            "переключение",
            "переключить",
            "запасной",
            "резерв",
            "резервный",
            "запаску",
            "дублёр",
            "дублер",
            "фейловер",
            "failover",
            "backup",
            "standby",
            "cutover",
        ],
    ),
];

#[derive(Clone, Debug, Serialize)]
pub struct Evidence {
    concept: &'static str,
    query_terms: Vec<String>,
}

#[derive(Debug, Serialize)]
struct Candidate<'a> {
    candidate_id: &'a str,
    evidence: Vec<Evidence>,
    chain: Chain<'a>,
    #[serde(skip)]
    has_project_evidence: bool,
}

fn match_concepts(words: &[&str], dictionary: &[(&'static str, &[&str])]) -> Vec<Evidence> {
    dictionary
        .iter()
        .filter_map(|(concept, aliases)| {
            let mut terms: Vec<_> = words
                .iter()
                .filter(|word| aliases.contains(word))
                .map(|word| (*word).to_string())
                .collect();
            terms.sort();
            terms.dedup();
            (!terms.is_empty()).then_some(Evidence {
                concept,
                query_terms: terms,
            })
        })
        .collect()
}

pub struct ProjectMatch<'a> {
    pub project: &'a Project,
    pub evidence: Vec<Evidence>,
    pub has_project_evidence: bool,
}

pub fn match_projects<'a>(
    memory: &'a Memory,
    query: &str,
    scope: Option<&str>,
) -> Result<Vec<ProjectMatch<'a>>> {
    if query.trim().is_empty() || query.len() > 2_048 {
        return Err("empty_or_oversized_query".into());
    }
    let projects = memory
        .projects
        .iter()
        .filter(|project| scope.is_none_or(|scope| project.id == scope));
    if scope.is_some() && projects.clone().next().is_none() {
        return Err("unknown_project".into());
    }
    let normalized = query.to_lowercase();
    let words: Vec<_> = normalized
        .split(|c: char| !c.is_alphanumeric())
        .filter(|v| !v.is_empty())
        .collect();
    let explicit_terms: Vec<_> = normalized
        .split(|c: char| !(c.is_ascii_alphanumeric() || c == '-'))
        .filter(|term| !term.is_empty())
        .collect();
    let explicit: Vec<_> = projects
        .clone()
        .filter_map(|project| {
            let mut refs: Vec<_> = explicit_terms
                .iter()
                .filter(|&&term| {
                    term == project.id
                        || term == project.discussion.id
                        || term == project.discussion.decision.id
                })
                .map(|term| (*term).to_owned())
                .collect();
            refs.sort();
            refs.dedup();
            (!refs.is_empty()).then_some((project.id.as_str(), refs))
        })
        .collect();
    let domain_matches = match_concepts(&words, DOMAIN);
    let shared_matches = match_concepts(&words, SHARED);
    let mut candidates = Vec::new();
    for project in projects {
        let has_concept = |evidence: &&Evidence| {
            project
                .discussion
                .concepts
                .iter()
                .any(|concept| concept == evidence.concept)
        };
        let domain: Vec<_> = domain_matches.iter().filter(has_concept).collect();
        let mut local_terms: Vec<_> = project
            .discussion
            .terms
            .iter()
            .filter(|term| words.contains(&term.as_str()))
            .cloned()
            .collect();
        local_terms.sort();
        local_terms.dedup();
        let direct = explicit.iter().find(|(id, _)| *id == project.id);
        if (!explicit.is_empty() && direct.is_none())
            || (explicit.is_empty()
                && !domain_matches.is_empty()
                && domain.is_empty()
                && local_terms.is_empty())
        {
            continue;
        }
        let has_project_evidence = direct.is_some() || !domain.is_empty() || !local_terms.is_empty();
        let mut reasons = Vec::new();
        if let Some((_, references)) = direct {
            reasons.push(Evidence {
                concept: "explicit_reference",
                query_terms: references.clone(),
            });
        }
        if !local_terms.is_empty() {
            reasons.push(Evidence {
                concept: "admitted_term",
                query_terms: local_terms,
            });
        }
        reasons.extend(
            domain
                .into_iter()
                .chain(shared_matches.iter().filter(has_concept))
                .cloned(),
        );
        if !reasons.is_empty() {
            candidates.push(ProjectMatch {
                project,
                evidence: reasons,
                has_project_evidence,
            });
        }
    }
    candidates.sort_by_key(|candidate| candidate.project.id.as_str());
    Ok(candidates)
}

pub fn search(
    memory: &Memory,
    query: &str,
    scope: Option<&str>,
    response_path: Option<&str>,
) -> Result<Value> {
    let candidates = match_projects(memory, query, scope)?
        .into_iter()
        .map(|hit| {
            Ok(Candidate {
                candidate_id: &hit.project.id,
                evidence: hit.evidence,
                chain: current_chain(hit.project)?,
                has_project_evidence: hit.has_project_evidence,
            })
        })
        .collect::<Result<Vec<_>>>()?;
    match candidates.as_slice() {
        [] => Ok(json!({
            "schema": "memory-search/1",
            "status": "no_match",
            "query": query,
            "scope": scope,
            "candidates": [],
            "decision_model": {"status": "not_requested", "called": false}
        })),
        [candidate] if candidate.has_project_evidence => Ok(json!({
            "schema": "memory-search/1",
            "status": "resolved",
            "query": query,
            "scope": scope,
            "decision_model": {"status": "not_requested", "called": false},
            "resolution": "deterministic_single_candidate",
            "selected": candidate,
            "candidates": candidates
        })),
        _ => resolve_alternatives(query, scope, candidates, response_path),
    }
}

#[derive(Debug, Deserialize)]
#[serde(deny_unknown_fields)]
struct AdapterResponse {
    schema: String,
    request_sha256: String,
    outcome: Outcome,
    rationale: String,
    candidate_id: Option<String>,
}

#[derive(Debug, Deserialize)]
#[serde(rename_all = "snake_case")]
enum Outcome {
    Select,
    Abstain,
}

fn resolve_alternatives(
    query: &str,
    scope: Option<&str>,
    candidates: Vec<Candidate<'_>>,
    response_path: Option<&str>,
) -> Result<Value> {
    let request = json!({
        "schema": "memory-decision-request/1",
        "task": {"query": query, "project_scope": scope, "goal": "identify_intended_project"},
        "options": candidates,
        "experience": [],
        "previous_steps": [],
        "allows_abstain": true,
        "grants_authority": false
    });
    let binding = sha256(&serde_json::to_vec(&request)?);
    let base = json!({
        "schema": "memory-search/1",
        "status": "ambiguous",
        "query": query,
        "scope": scope,
        "candidates": candidates,
        "decision_request": {"request_sha256": binding, "payload": request},
        "decision_model": {"status": "awaiting_response", "called": false}
    });
    let Some(response_path) = response_path else {
        return Ok(base);
    };
    let response = read_scoped_file(response_path, "fixtures", 16_384)?;
    let reply = serde_json::from_slice::<AdapterResponse>(&response)?;
    let mut result = apply_response(base, &binding, &candidates, reply)?;
    result["decision_model"]["replay_source"] = json!({
        "path": response_path, "sha256": sha256(&response)
    });
    Ok(result)
}

fn apply_response(
    mut result: Value,
    binding: &str,
    candidates: &[Candidate<'_>],
    reply: AdapterResponse,
) -> Result<Value> {
    if reply.schema != "memory-decision-response/1" || reply.request_sha256 != binding {
        return Err("decision_response_binding_mismatch".into());
    }
    if reply.rationale.trim().is_empty() || reply.rationale.len() > 4_096 {
        return Err("invalid_decision_rationale".into());
    }
    let rationale = reply.rationale;
    match (reply.outcome, reply.candidate_id) {
        (Outcome::Abstain, None) => {
            result["decision_model"] = json!({
                "status": "fixture_abstained", "called": false, "mode": "fixture_replay",
                "rationale": rationale
            });
        }
        (Outcome::Select, Some(id)) => {
            let candidate = candidates
                .iter()
                .find(|candidate| candidate.candidate_id == id)
                .ok_or("decision_response_candidate_outside_request")?;
            result["status"] = json!("resolved");
            result["resolution"] = json!("fixture_selection");
            result["selected"] = serde_json::to_value(candidate)?;
            result["decision_model"] = json!({
                "status": "fixture_selected", "called": false, "mode": "fixture_replay",
                "rationale": rationale
            });
        }
        _ => return Err("decision_response_invalid_outcome".into()),
    }
    Ok(result)
}
