use crate::{dated::Timing, store::*};
use serde::Serialize;

pub fn seed_memory(cinema: bool) -> Result<Memory> {
    let mut memory = Memory {
        schema: "harness-memory/1".into(),
        projects: Vec::new(),
    };
    memory.projects.push(seed_project(
        "north-warehouse",
        "Север · склад",
        "Сканеры и запасной шлюз",
        "warehouse-cutover",
        "Переключить складские сканеры вручную за 30 минут.",
        "fixtures/warehouse-v1.md",
        "projects/north-warehouse/failover.md",
        &["warehouse_operations", "north", "failover"],
    )?);
    memory.projects.push(seed_project(
        "north-lab",
        "Север · лаборатория",
        "Датчики и запасной шлюз",
        "lab-cutover",
        "Переключить лабораторные датчики за 60 минут после проверки журнала.",
        "fixtures/lab-v1.md",
        "projects/north-lab/failover.md",
        &["lab_monitoring", "north", "failover"],
    )?);
    if cinema {
        let mut project = seed_project(
            "cinema",
            "Кинотеатр",
            "Резервный плеер для сеанса",
            "cinema-player",
            "При сбое продолжить сеанс с плеера № 2.",
            "fixtures/cinema-v1.md",
            "projects/cinema/failover.md",
            &["cinema_playback", "failover"],
        )?;
        project.discussion.decision.revisions[0].timing = Some(Timing {
            accepted_on: "2026-01-01".into(),
            valid_from: "2026-01-01".into(),
            valid_until: "2026-07-01".into(),
        });
        memory.projects.push(project);
    }
    Ok(memory)
}

fn seed_project(
    project_id: &str,
    project_title: &str,
    discussion_title: &str,
    decision_id: &str,
    summary: &str,
    source: &str,
    logical_path: &str,
    concepts: &[&str],
) -> Result<Project> {
    let revision = capture_revision(decision_id, 1, None, summary, source, logical_path)?;
    Ok(Project {
        id: project_id.into(),
        title: project_title.into(),
        discussion: Discussion {
            id: format!("{project_id}-failover"),
            title: discussion_title.into(),
            concepts: concepts.iter().map(|name| (*name).to_owned()).collect(),
            terms: Vec::new(),
            decision: Decision {
                id: decision_id.into(),
                revisions: vec![revision],
            },
        },
    })
}

fn capture_revision(
    decision_id: &str,
    number: usize,
    previous: Option<String>,
    summary: &str,
    source: &str,
    logical_path: &str,
) -> Result<Revision> {
    if summary.trim().is_empty() || summary.len() > 4_096 {
        return Err("empty_or_oversized_summary".into());
    }
    let bytes = read_scoped_file(source, "fixtures", 65_536)?;
    Ok(Revision {
        id: format!("{decision_id}-r{number}"),
        previous,
        summary: summary.trim().into(),
        timing: None,
        version: Version {
            id: format!("{decision_id}-v{number}"),
            logical_path: logical_path.into(),
            origin_path: source.into(),
            sha256: sha256(&bytes),
            bytes,
        },
    })
}

pub fn correct(
    memory: &mut Memory,
    id: &str,
    expected_previous: &str,
    summary: &str,
    source: &str,
    timing: Option<Timing>,
) -> Result<()> {
    let decision = &mut memory
        .projects
        .iter_mut()
        .find(|project| project.discussion.decision.id == id)
        .ok_or("unknown_decision")?
        .discussion
        .decision;
    let current = decision
        .revisions
        .last()
        .ok_or("decision_has_no_revision")?;
    if current.id != expected_previous {
        return Err(format!(
            "stale_revision: expected {expected_previous}, current {}",
            current.id
        )
        .into());
    }
    current.version.verify()?;
    let mut next = capture_revision(
        id,
        decision.revisions.len() + 1,
        Some(current.id.clone()),
        summary,
        source,
        &current.version.logical_path,
    )?;
    next.timing = timing;
    // The request represents a correction to the current accepted record.
    decision.revisions.push(next);
    Ok(())
}

#[derive(Debug, Serialize)]
pub struct Chain<'a> {
    project_id: &'a str,
    project_title: &'a str,
    discussion_id: &'a str,
    discussion_title: &'a str,
    decision_id: &'a str,
    revision_id: &'a str,
    previous_revision_id: Option<&'a str>,
    status: &'static str,
    summary: &'a str,
    version: VersionPointer<'a>,
}

#[derive(Debug, Serialize)]
pub struct VersionPointer<'a> {
    id: &'a str,
    logical_path: &'a str,
    captured_from: &'a str,
    sha256: &'a str,
    bytes: usize,
}

impl<'a> Chain<'a> {
    pub fn new(project: &'a Project, revision: &'a Revision) -> Result<Self> {
        revision.version.verify()?;
        let discussion = &project.discussion;
        let status = if discussion.decision.revisions.last().map(|r| r.id.as_str())
            == Some(revision.id.as_str())
        {
            "accepted"
        } else {
            "superseded"
        };
        Ok(Self {
            project_id: &project.id,
            project_title: &project.title,
            discussion_id: &discussion.id,
            discussion_title: &discussion.title,
            decision_id: &discussion.decision.id,
            revision_id: &revision.id,
            previous_revision_id: revision.previous.as_deref(),
            status,
            summary: &revision.summary,
            version: VersionPointer::new(&revision.version),
        })
    }
}

impl<'a> VersionPointer<'a> {
    fn new(version: &'a Version) -> Self {
        Self {
            id: &version.id,
            logical_path: &version.logical_path,
            captured_from: &version.origin_path,
            sha256: &version.sha256,
            bytes: version.bytes.len(),
        }
    }
}

pub fn project_for_decision<'a>(memory: &'a Memory, id: &str) -> Result<&'a Project> {
    memory
        .projects
        .iter()
        .find(|project| project.discussion.decision.id == id)
        .ok_or_else(|| "unknown_decision".into())
}

pub fn current_chain(project: &Project) -> Result<Chain<'_>> {
    let revision = project
        .discussion
        .decision
        .revisions
        .last()
        .ok_or("decision_has_no_revision")?;
    Chain::new(project, revision)
}
