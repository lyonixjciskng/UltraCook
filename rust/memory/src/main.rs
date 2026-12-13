mod admission;
mod dated;
mod model;
mod search;
mod store;

use clap::{Parser, Subcommand};
use serde::Deserialize;
use serde_json::{json, Value};
use std::io::{self, Read};
use std::path::PathBuf;
use store::{Result, Store};

#[derive(Parser)]
#[command(about = "Isolated Harness memory pilot")]
struct Cli {
    #[arg(long, global = true, default_value = "demo")]
    store: String,
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Create a new seeded store.
    Seed {
        /// Include the separate cinema scenario.
        #[arg(long)]
        cinema: bool,
    },
    /// Read memory-query/1 from a file under fixtures/ or from stdin with --request -.
    Query {
        #[arg(long)]
        request: String,
        /// Replay a request-bound response JSON under fixtures/.
        #[arg(long)]
        decision: Option<String>,
        /// A locally approved manifest for a scoped, dated query.
        #[arg(long)]
        admission: Option<PathBuf>,
    },
    /// Resolve a natural-language query or emit a bounded decision request.
    Search {
        #[arg(long)]
        query: String,
        #[arg(long)]
        project: Option<String>,
        /// Replay a request-bound response JSON in fixtures/.
        #[arg(long)]
        decision: Option<String>,
    },
    /// Follow a decision to its current accepted revision and exact file pointer.
    Follow {
        #[arg(long)]
        decision_id: String,
    },
    /// List accepted and superseded revisions, oldest first.
    History {
        #[arg(long)]
        decision_id: String,
    },
    /// Return pinned file bytes, SHA-256, logical path, and capture origin.
    Open {
        #[arg(long)]
        version_id: String,
    },
    /// Accept a correction in this isolated store if its predecessor is current.
    Correct {
        #[arg(long)]
        decision_id: String,
        #[arg(long)]
        expected_previous: String,
        #[arg(long)]
        summary: String,
        #[arg(long)]
        source: String,
        /// Optional JSON metadata with accepted_on, valid_from and valid_until.
        #[arg(long)]
        timing: Option<String>,
    },
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct QueryRequest {
    schema: String,
    query: String,
    project: Option<String>,
    as_of: Option<String>,
}

fn read_query(request: &str) -> Result<QueryRequest> {
    const REQUEST_LIMIT: u64 = 16_384;
    let bytes = if request == "-" {
        let mut bytes = Vec::new();
        io::stdin().take(REQUEST_LIMIT + 1).read_to_end(&mut bytes)?;
        if bytes.len() as u64 > REQUEST_LIMIT {
            return Err("request_size_limit_exceeded".into());
        }
        bytes
    } else {
        store::read_scoped_file(request, "fixtures", REQUEST_LIMIT)?
    };
    let request: QueryRequest = serde_json::from_slice(&bytes)?;
    if request.schema != "memory-query/1" {
        return Err("unsupported_query_schema".into());
    }
    Ok(request)
}

fn query(memory: &store::Memory, request: &QueryRequest, decision: Option<&str>) -> Result<Value> {
    if let Some(as_of) = &request.as_of {
        if decision.is_some() {
            return Err("dated_query_does_not_support_replay".into());
        }
        return dated::query(memory, &request.query, request.project.as_deref(), as_of);
    }
    let mut result = search::search(memory, &request.query, request.project.as_deref(), decision)?;
    result["schema"] = json!("memory-result/1");
    if result["status"] == "resolved" {
        let project_id = result["selected"]["candidate_id"]
            .as_str()
            .ok_or("missing_selected_project")?;
        let project = memory
            .projects
            .iter()
            .find(|project| project.id == project_id)
            .ok_or("missing_selected_project")?;
        let revision = project
            .discussion
            .decision
            .revisions
            .last()
            .ok_or("missing_selected_revision")?;
        let actual_chain = model::Chain::new(project, revision)?;
        if result["selected"]["chain"] != serde_json::to_value(actual_chain)? {
            return Err("selected_version_mismatch".into());
        }
        result["status"] = json!("verified");
        result["content_bytes"] = json!(revision.version.bytes);
        result["content_utf8"] = json!(std::str::from_utf8(&revision.version.bytes).ok());
    }
    Ok(result)
}

fn run(cli: Cli) -> Result<Value> {
    if let Command::Query { request, decision, admission } = &cli.command {
        let request = read_query(request)?;
        if let Some(path) = admission {
            if request.as_of.is_none() || decision.is_some() {
                return Err("admission_requires_dated_query_without_replay".into());
            }
            let memory = admission::load(path, request.project.as_deref())?;
            return query(&memory, &request, None);
        }
        let store = Store::open(&cli.store, false)?;
        return query(&store.read()?, &request, decision.as_deref());
    }
    let exclusive = matches!(cli.command, Command::Seed { .. } | Command::Correct { .. });
    let store = Store::open(&cli.store, exclusive)?;
    if let Command::Seed { cinema } = cli.command {
        let memory = model::seed_memory(cinema)?;
        store.seed(&memory)?;
        return Ok(
            json!({"status": "seeded", "store": cli.store, "project_count": memory.projects.len()}),
        );
    }
    let mut memory = store.read()?;
    match cli.command {
        Command::Seed { .. } => unreachable!(),
        Command::Query { .. } => unreachable!(),
        Command::Search {
            query,
            project,
            decision,
        } => search::search(&memory, &query, project.as_deref(), decision.as_deref()),
        Command::Follow { decision_id } => {
            let project = model::project_for_decision(&memory, &decision_id)?;
            Ok(json!({"status": "resolved", "chain": model::current_chain(project)?}))
        }
        Command::History { decision_id } => {
            let project = model::project_for_decision(&memory, &decision_id)?;
            let history = project
                .discussion
                .decision
                .revisions
                .iter()
                .map(|revision| model::Chain::new(project, revision))
                .collect::<Result<Vec<_>>>()?;
            Ok(json!({"status": "resolved", "history": history}))
        }
        Command::Open { version_id } => {
            for project in &memory.projects {
                for revision in &project.discussion.decision.revisions {
                    if revision.version.id == version_id {
                        let chain = model::Chain::new(project, revision)?;
                        return Ok(json!({
                            "status": "verified",
                            "chain": chain,
                            "content_utf8": std::str::from_utf8(&revision.version.bytes).ok(),
                            "content_bytes": revision.version.bytes
                        }));
                    }
                }
            }
            Err("unknown_version".into())
        }
        Command::Correct {
            decision_id,
            expected_previous,
            summary,
            source,
            timing,
        } => {
            let timing = timing.as_deref().map(serde_json::from_str).transpose()?;
            model::correct(
                &mut memory,
                &decision_id,
                &expected_previous,
                &summary,
                &source,
                timing,
            )?;
            let chain = model::current_chain(model::project_for_decision(&memory, &decision_id)?)?;
            store.replace(&memory)?;
            Ok(json!({"status": "corrected", "chain": chain}))
        }
    }
}

fn main() {
    match run(Cli::parse()) {
        Ok(output) => println!(
            "{}",
            serde_json::to_string_pretty(&output).expect("serialize JSON output")
        ),
        Err(error) => {
            eprintln!("{}", json!({"status": "error", "error": error.to_string()}));
            std::process::exit(1);
        }
    }
}
