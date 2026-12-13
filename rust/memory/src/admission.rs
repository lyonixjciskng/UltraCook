use crate::{
    dated::Timing,
    store::{read_file, read_relative_file, sha256, Decision, Discussion, Memory, Project, Result, Revision, Version},
};
use serde::Deserialize;
use std::path::Path;

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Admission {
    schema: String,
    project_id: String,
    decision_id: String,
    #[serde(default)]
    terms: Vec<String>,
    revisions: Vec<AdmittedRevision>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct AdmittedRevision {
    path: String,
    sha256: String,
    summary: String,
    timing: Timing,
}

fn identifier(value: &str) -> bool {
    value.len() <= 60
        && value.starts_with(|c: char| c.is_ascii_lowercase() || c.is_ascii_digit())
        && value.bytes().all(|c| c.is_ascii_lowercase() || c.is_ascii_digit() || c == b'-')
}

pub fn load(path: &Path, scope: Option<&str>) -> Result<Memory> {
    let path = path.canonicalize()?;
    let admission: Admission = serde_json::from_slice(&read_file(&path, 16_384)?)?;
    if admission.schema != "memory-admission/1"
        || !identifier(&admission.project_id)
        || !identifier(&admission.decision_id)
        || admission.project_id == admission.decision_id
        || admission.revisions.is_empty()
    {
        return Err("invalid_source_admission".into());
    }
    if scope != Some(admission.project_id.as_str()) {
        return Err("admission_project_mismatch".into());
    }
    let mut terms = admission.terms;
    for term in &mut terms {
        if term.is_empty() || !term.chars().all(char::is_alphanumeric) {
            return Err("invalid_admitted_term".into());
        }
        *term = term.to_lowercase();
    }
    let root = path.parent().ok_or("missing_admission_root")?;
    let decision = admission.decision_id;
    let project = admission.project_id;
    let logical_path = format!("projects/{project}/{decision}.md");
    let mut revisions: Vec<Revision> = Vec::new();
    for record in admission.revisions {
        record.timing.validate()?;
        if record.summary.trim().is_empty() || record.summary.len() > 4_096
            || !matches!(Path::new(&record.path).extension().and_then(|s| s.to_str()), Some("md" | "txt"))
            || record.sha256.len() != 64
            || !record.sha256.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return Err("invalid_admitted_revision".into());
        }
        let bytes = read_relative_file(root, &record.path, 65_536)?;
        if sha256(&bytes) != record.sha256 {
            return Err("admitted_source_digest_mismatch".into());
        }
        std::str::from_utf8(&bytes)?;
        let number = revisions.len() + 1;
        revisions.push(Revision {
            id: format!("{decision}-r{number}"),
            previous: revisions.last().map(|revision| revision.id.clone()),
            summary: record.summary,
            timing: Some(record.timing),
            version: Version {
                id: format!("{decision}-v{number}-{}", record.sha256),
                logical_path: logical_path.clone(),
                origin_path: record.path,
                sha256: record.sha256,
                bytes,
            },
        });
    }
    Ok(Memory {
        schema: "harness-memory/1".into(),
        projects: vec![Project {
            title: project.clone(),
            id: project,
            discussion: Discussion {
                id: format!("{decision}-discussion"),
                title: decision.clone(),
                concepts: Vec::new(),
                terms,
                decision: Decision { id: decision, revisions },
            },
        }],
    })
}
