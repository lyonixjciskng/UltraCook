use crate::{model::Chain, search::match_projects, store::{Memory, Result}};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Timing {
    pub accepted_on: String,
    pub valid_from: String,
    pub valid_until: String,
}

fn day(value: &str) -> bool {
    let bytes = value.as_bytes();
    if bytes.len() != 10
        || bytes[4] != b'-'
        || bytes[7] != b'-'
        || !bytes.iter().enumerate().all(|(i, b)| i == 4 || i == 7 || b.is_ascii_digit())
    {
        return false;
    }
    let year: u32 = value[..4].parse().unwrap_or_default();
    let month: u32 = value[5..7].parse().unwrap_or_default();
    let date: u32 = value[8..].parse().unwrap_or_default();
    let days = match month {
        1 | 3 | 5 | 7 | 8 | 10 | 12 => 31,
        4 | 6 | 9 | 11 => 30,
        2 if year % 4 == 0 && (year % 100 != 0 || year % 400 == 0) => 29,
        2 => 28,
        _ => 0,
    };
    year > 0 && (1..=days).contains(&date)
}

fn bounded(value: &str) -> bool {
    !matches!(value, "unknown" | "unbounded")
}

impl Timing {
    pub fn validate(&self) -> Result<()> {
        let from = &self.valid_from;
        let until = &self.valid_until;
        if !day(&self.accepted_on)
            || (bounded(from) && !day(from))
            || (bounded(until) && !day(until))
            || (bounded(from) && bounded(until) && from >= until)
        {
            return Err("invalid_revision_timing".into());
        }
        Ok(())
    }

    fn applicability(&self, as_of: &str) -> Option<&'static str> {
        let from = self.valid_from.as_str();
        let until = self.valid_until.as_str();
        if self.accepted_on.as_str() > as_of
            || (bounded(from) && as_of < from)
            || (bounded(until) && as_of >= until)
        {
            None
        } else if from == "unknown" || until == "unknown" {
            Some("unknown")
        } else {
            Some("applicable")
        }
    }
}

pub fn query(memory: &Memory, query: &str, scope: Option<&str>, as_of: &str) -> Result<Value> {
    if !day(as_of) {
        return Err("invalid_as_of_date".into());
    }
    let mut candidates = Vec::new();
    let mut selected_version = None;
    for hit in match_projects(memory, query, scope)? {
        for revision in &hit.project.discussion.decision.revisions {
            let applicability = match &revision.timing {
                Some(timing) => timing.applicability(as_of),
                None => Some("unknown"),
            };
            let Some(applicability) = applicability else { continue };
            candidates.push(json!({
                "candidate_id": hit.project.id,
                "chain": Chain::new(hit.project, revision)?,
                "evidence": hit.evidence,
                "timing": revision.timing,
                "applicability": applicability
            }));
            if applicability == "applicable" && hit.has_project_evidence {
                selected_version = Some(&revision.version);
            }
        }
    }
    let mut result = json!({
        "schema": "memory-result/1",
        "status": if candidates.is_empty() { "no_match" } else { "ambiguous" },
        "query": query,
        "scope": scope,
        "as_of": as_of,
        "candidates": candidates
    });
    // Any competing revision, including one whose applicability is unknown, prevents a choice.
    if let (Some(version), [candidate]) = (selected_version, candidates.as_slice()) {
        result["status"] = json!("verified");
        result["selected"] = candidate.clone();
        result["content_bytes"] = json!(version.bytes);
        result["content_utf8"] = json!(std::str::from_utf8(&version.bytes).ok());
    }
    Ok(result)
}
