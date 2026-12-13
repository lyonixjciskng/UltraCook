use router_matrix::contract::*;
use router_matrix::{cinema, engine, fixture::Fixtures, readonly};
use serde::de::DeserializeOwned;
use serde::Serialize;
use serde_json::json;
use std::env;
use std::fs;
use std::io::{self, Write};
use std::path::Path;
use std::process::ExitCode;
use std::time::{Instant, SystemTime, UNIX_EPOCH};

type DynError = Box<dyn std::error::Error>;

fn read<T: DeserializeOwned>(path: &str) -> Result<T, DynError> {
    Ok(serde_json::from_slice(&fs::read(path)?)?)
}

fn read_pinned<T: DeserializeOwned>(path: &str, expected: &str, kind: &str) -> Result<T, DynError> {
    let raw = fs::read(path)?;
    if sha256(&raw) != expected {
        return Err(format!("{kind}_sha_mismatch").into());
    }
    Ok(serde_json::from_slice(&raw)?)
}

fn save(path: &str, value: &impl Serialize) -> Result<(), DynError> {
    let parent = Path::new(path)
        .parent()
        .filter(|parent| !parent.as_os_str().is_empty());
    let mut file = tempfile::NamedTempFile::new_in(parent.unwrap_or(Path::new(".")))?;
    serde_json::to_writer_pretty(&mut file, value)?;
    file.write_all(b"\n")?;
    file.as_file().sync_all()?;
    file.persist_noclobber(path)?;
    Ok(())
}

fn cinema_port(path: &str, replay: bool) -> Result<cinema::Output, DynError> {
    let input: cinema::Input = serde_json::from_reader(io::stdin().lock())?;
    let origin = if replay { "replay" } else { "fixture" };
    let prepared = match cinema::prepare(&input) {
        Ok(prepared) => prepared,
        Err(code) => return Ok(cinema::blocked(&input, origin, code)),
    };
    let file = Path::new(path)
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or("cinema port requires a UTF-8 journal filename")?;
    if !replay {
        save(path, &cinema::fixture_journal(&prepared)?)?;
    }
    let raw = fs::read(path)?;
    let journal = match serde_json::from_slice::<Journal>(&raw) {
        Ok(journal) => journal,
        Err(_) => return Ok(cinema::blocked(&input, origin, "journal_format_invalid")),
    };
    Ok(cinema::evaluate(
        &input,
        &prepared,
        &journal,
        cinema::JournalRef {
            path: file.into(),
            sha256: sha256(&raw),
        },
        origin,
    ))
}

fn summarize(journal: &Journal, measured_us: u128) -> serde_json::Value {
    let runs: Vec<_> = journal.runs.iter().map(|run| {
        let selections = run.events.iter().filter(|event| {
            matches!(event.request.decision, Decision::SelectAxis { .. })
        }).count();
        let request_bytes = run.events.iter().map(|event| {
            serde_json::to_vec(&event.request).expect("request serializes as JSON").len()
        }).sum::<usize>();
        let receipts: Vec<_> = run.events.iter().filter_map(|event| match &event.attempt {
            Attempt::Answer { receipt: Some(receipt), .. } if receipt.origin != Origin::Fixture => Some(receipt),
            _ => None,
        }).collect();
        json!({
            "mode": run.mode, "stop": run.stop, "compatibility_gate": run.compatibility_gate,
            "axis_order_committed": run.route.iter().map(|step| &step.axis).collect::<Vec<_>>(),
            "commit_count": run.route.len(), "request_count": run.events.len(),
            "axis_requests": selections, "value_requests": run.events.len() - selections,
            "local_serialized_request_bytes": request_bytes,
            "new_confirmed_provider_answers": receipts.iter().filter(|receipt| receipt.origin == Origin::Live).count(),
            "recorded_provider_answers": receipts.iter().filter(|receipt| receipt.origin == Origin::Recorded).count(),
        })
    }).collect();
    json!({
        "schema_version": VERSION, "kind": "router.matrix.measurement",
        "source": "fixture", "model_invoked": false, "local_elapsed_us": measured_us,
        "input_sha256": journal.input_sha256,
        "runs": runs,
    })
}

fn run_cli() -> Result<(), DynError> {
    let args: Vec<_> = env::args().skip(1).collect();
    let modes = [Mode::Fixed, Mode::Adaptive];
    match args.as_slice() {
        [command, input, fixtures, output] if command == "compare" => {
            let input: Experiment = read(input)?;
            let fixtures: Fixtures = read(fixtures)?;
            fixtures.validate()?;
            let started = Instant::now();
            let runs = modes
                .into_iter()
                .map(|mode| engine::run(&input, mode, |request| fixtures.call(request)))
                .collect::<Result<Vec<_>, _>>()?;
            let measured_us = started.elapsed().as_micros();
            let journal = engine::journal(input, runs);
            save(output, &journal)?;
            println!(
                "{}",
                serde_json::to_string_pretty(&summarize(&journal, measured_us))?
            );
        }
        [command, log] if command == "replay" => {
            let journal: Journal = read(log)?;
            engine::replay(&journal)?;
            println!(
                "{}",
                json!({
                    "schema_version": VERSION, "kind": "router.matrix.replay",
                    "status": "verified", "source": "recorded", "model_invocations": 0,
                    "input_sha256": journal.input_sha256, "runs_sha256": journal.runs_sha256,
                    "runs": journal.runs.len(), "events": journal.runs.iter().map(|run| run.events.len()).sum::<usize>(),
                })
            );
        }
        [command, log] if command == "cinema-route" || command == "cinema-replay" => {
            let result = cinema_port(log, command == "cinema-replay")?;
            println!("{}", serde_json::to_string_pretty(&result)?);
        }
        [command] if command == "live-check" => {
            let input = serde_json::from_reader(io::stdin().lock())?;
            println!("{}", serde_json::to_string(&router_matrix::live::check(input)?)?);
        }
        [command] if command == "backend-audit" => {
            let input = serde_json::from_reader(io::stdin().lock())?;
            println!("{}", router_matrix::live::check_archive(input)?);
        }
        [command, root, policy, policy_sha] if command == "readonly-prepare" => {
            let request: readonly::Request = serde_json::from_reader(io::stdin().lock())?;
            let policy = read_pinned(policy, policy_sha, "policy")?;
            let now = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
            let mut output = json!({
                "schema_version": VERSION, "kind": "router.readonly.prepared",
                "operation_id": request.operation_id, "trace_id": request.trace_id,
                "scope": request.payload.scope,
            });
            match readonly::prepare(Path::new(root), &policy, policy_sha, &request, now) {
                Ok(prepared) => {
                    output["status"] = json!("prepared");
                    output["experiment"] = json!(prepared.experiment);
                    output["actions"] = json!(prepared.actions);
                }
                Err(code) => {
                    output["status"] = json!("blocked");
                    output["reason"] = json!(code);
                }
            }
            println!("{}", serde_json::to_string_pretty(&output)?);
        }
        [command, root, policy, policy_sha, journal, journal_sha, receipt, rest @ ..]
            if (command == "readonly-check" && rest.is_empty())
                || (command == "readonly-replay" && rest.len() == 1) =>
        {
            let request: readonly::Request = serde_json::from_reader(io::stdin().lock())?;
            let policy = read_pinned(policy, policy_sha, "policy")?;
            let journal = read_pinned(journal, journal_sha, "journal")?;
            let replay = rest.first().map(|sha| read_pinned::<readonly::Receipt>(receipt, sha, "receipt")).transpose()?;
            let checked_at = match &replay {
                Some(saved) => saved.checked_at,
                None => SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs(),
            };
            let checked = readonly::receipt(Path::new(root), &policy, policy_sha, &request, &journal, journal_sha, checked_at);
            if let Some(saved) = replay.as_ref() {
                if saved != &checked {
                    return Err("readonly_receipt_replay_mismatch".into());
                }
            } else {
                save(receipt, &checked)?;
            }
            println!("{}", serde_json::to_string_pretty(&json!({
                "schema_version": VERSION, "kind": "router.readonly.result",
                "operation_id": request.operation_id, "trace_id": request.trace_id,
                "mode": if replay.is_some() { "replay" } else { "check" },
                "handoff_ready": replay.is_none() && checked.verdict.status == "verified",
                "execution_authorized": false,
                "receipt": {
                    "path": Path::new(receipt).file_name().and_then(|name| name.to_str()).ok_or("invalid receipt basename")?,
                    "sha256": sha256(&fs::read(receipt)?),
                },
                "checked": checked,
            }))?);
        }
        _ => {
            return Err(
                "usage: router-matrix compare | replay | cinema-route | cinema-replay | readonly-prepare ROOT POLICY POLICY_SHA | readonly-check ROOT POLICY POLICY_SHA JOURNAL JOURNAL_SHA RECEIPT | readonly-replay ROOT POLICY POLICY_SHA JOURNAL JOURNAL_SHA RECEIPT RECEIPT_SHA".into(),
            )
        }
    }
    Ok(())
}

fn main() -> ExitCode {
    match run_cli() {
        Ok(()) => ExitCode::SUCCESS,
        Err(error) => {
            eprintln!("{error}");
            ExitCode::FAILURE
        }
    }
}
