mod assembly;
mod memory;
mod wire;

use assembly::{Adaptation, Decision, RevealRequest};
use memory::FileMemory;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::env;
use std::ffi::OsStr;
use std::fs;
use std::io::{self, Write};
use std::path::{Path, PathBuf};
use std::process::ExitCode;
use wire::{decode, fingerprint, Failure, Outcome, Request};

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct RunRecord {
    schema: String,
    request_sha256: String,
    result_sha256: String,
    result: Value,
    selection_event: Option<Value>,
    #[serde(default, skip_serializing_if = "is_legacy")]
    compact: bool,
}

fn is_legacy(compact: &bool) -> bool {
    !compact
}

fn read<T: serde::de::DeserializeOwned>(path: &Path, code: &'static str) -> Outcome<T> {
    let bytes = fs::read(path)
        .map_err(|_| Failure::unavailable("input_unavailable", "Cannot read an input file."))?;
    decode(&bytes, code)
}

fn planned(request: &Request, catalog: &Path, compact: bool) -> Outcome<assembly::Prepared> {
    request.validate()?;
    assembly::prepare(request, &FileMemory::open(catalog)?, compact)
}

fn load_record(
    path: &Path,
    request: &Request,
    request_sha256: &str,
    compact: bool,
) -> Outcome<Option<RunRecord>> {
    let bytes = match fs::read(path) {
        Ok(bytes) => bytes,
        Err(err) if err.kind() == io::ErrorKind::NotFound => return Ok(None),
        Err(_) => return Err(journal_unavailable()),
    };
    let record: RunRecord = decode(&bytes, "journal_invalid")?;
    if record.schema != "context.run-record/1" {
        return Err(Failure::invalid(
            "journal_invalid",
            "Unknown journal format.",
        ));
    }
    if record.request_sha256 != request_sha256 || record.compact != compact {
        return Err(Failure::conflict());
    }
    let result = &record.result;
    if record.result_sha256 != fingerprint(result)
        || result["kind"] != "context.result"
        || result["schema_version"] != "1.0.0"
        || result["operation_id"] != request.operation_id
        || result["trace_id"] != request.trace_id
        || !result["payload"]["status"].is_string()
    {
        return Err(Failure::invalid(
            "journal_invalid",
            "Stored result does not address the original request.",
        ));
    }
    if result["payload"]["status"] == "ok" {
        let event = record.selection_event.as_ref().ok_or_else(|| {
            Failure::invalid("journal_invalid", "Stored selection event is missing.")
        })?;
        if result["payload"]["selection_event"]["sha256"] != fingerprint(event) {
            return Err(Failure::invalid(
                "journal_invalid",
                "Stored selection event does not match its digest.",
            ));
        }
    }
    Ok(Some(record))
}

fn journal_unavailable() -> Failure {
    Failure::unavailable(
        "journal_unavailable",
        "Cannot read or commit the operation journal.",
    )
}

fn execute(
    request: &Request,
    catalog: &Path,
    decision_path: &Path,
    adapter_path: &Path,
    journal: &Path,
    compact: bool,
) -> Outcome<Value> {
    request.validate()?;
    let request_sha256 = fingerprint(request);
    let entry = journal.join(format!(
        "{}.json",
        wire::sha256(request.operation_id.as_bytes())
    ));
    if let Some(existing) = load_record(&entry, request, &request_sha256, compact)? {
        return Ok(existing.result);
    }
    let computed: Outcome<_> = (|| {
        let prepared = planned(request, catalog, compact)?;
        let decision: Decision = read(decision_path, "selection_invalid")?;
        let selected = assembly::select(request, &prepared, &decision)?;
        let adapter: Option<Adaptation> = (adapter_path != Path::new("-"))
            .then(|| read(adapter_path, "adaptation_invalid"))
            .transpose()?;
        Ok(assembly::assemble(request, &selected, adapter.as_ref()))
    })();
    let (payload, selection_event) = match computed {
        Ok((outcome, event)) => (outcome.unwrap_or_else(|err| err.payload()), Some(event)),
        Err(failure) => (failure.payload(), None),
    };
    let result = request.result(payload);
    // Recoverable local read errors can be retried. A verified success or rejection is final.
    if result["payload"]["status"] == "unavailable" {
        return Ok(result);
    }
    let record = RunRecord {
        schema: "context.run-record/1".into(),
        request_sha256,
        result_sha256: fingerprint(&result),
        result,
        selection_event,
        compact,
    };
    fs::create_dir_all(journal).map_err(|_| journal_unavailable())?;
    let mut temp = tempfile::NamedTempFile::new_in(journal).map_err(|_| journal_unavailable())?;
    serde_json::to_writer_pretty(temp.as_file_mut(), &record).map_err(|_| journal_unavailable())?;
    temp.as_file()
        .sync_all()
        .map_err(|_| journal_unavailable())?;
    match temp.persist_noclobber(&entry) {
        Ok(_) => Ok(record.result),
        Err(err) if err.error.kind() == io::ErrorKind::AlreadyExists => {
            load_record(&entry, request, &record.request_sha256, compact)?
                .map(|winner| winner.result)
                .ok_or_else(journal_unavailable)
        }
        Err(_) => Err(journal_unavailable()),
    }
}

const USAGE: &str = "harness-context prepare [--compact] REQUEST CATALOG\n\
harness-context reveal REQUEST CATALOG PACKET REVEAL_REQUEST\n\
harness-context select [--compact] REQUEST CATALOG DECISION\n\
harness-context run [--compact] REQUEST CATALOG DECISION ADAPTER|- JOURNAL";

fn cli() -> Outcome<(Value, bool)> {
    let mut args: Vec<_> = env::args_os().skip(1).collect();
    let compact = args.get(1).is_some_and(|arg| arg == "--compact");
    if compact {
        args.remove(1);
    }
    let command = args.first().and_then(|arg| arg.to_str());
    let expected = match command {
        Some("prepare") => 3,
        Some("select") => 4,
        Some("reveal") if !compact => 5,
        Some("run") => 6,
        _ => return Err(Failure::invalid("cli_usage", USAGE)),
    };
    if args.len() != expected {
        return Err(Failure::invalid("cli_usage", USAGE));
    }
    let request: Request = read(Path::new(&args[1]), "request_invalid")?;
    let catalog = PathBuf::from(&args[2]);
    let result = match command {
        Some("prepare") => planned(&request, &catalog, compact).map(|prepared| prepared.input),
        Some("reveal") => (|| {
            let packet: Value = read(Path::new(&args[3]), "compact_packet_invalid")?;
            let ask: RevealRequest = read(Path::new(&args[4]), "reveal_request_invalid")?;
            let prepared = planned(&request, &catalog, true)?;
            assembly::reveal(&request, &prepared, &packet, &ask)
        })(),
        Some("select") => (|| {
            let prepared = planned(&request, &catalog, compact)?;
            let decision: Decision = read(Path::new(&args[3]), "selection_invalid")?;
            Ok(assembly::select(&request, &prepared, &decision)?.input)
        })(),
        Some("run") => execute(
            &request,
            &catalog,
            Path::new(&args[3]),
            Path::new(&args[4]),
            Path::new(&args[5]),
            compact,
        ),
        _ => unreachable!(),
    };
    match result {
        Ok(output) => {
            let success = output["kind"] != "context.result" || output["payload"]["status"] == "ok";
            Ok((output, success))
        }
        Err(failure) if request.validate().is_ok() => {
            Ok((request.result(failure.payload()), false))
        }
        Err(failure) => Err(failure),
    }
}

fn main() -> ExitCode {
    if env::args_os().nth(1).as_deref() == Some(OsStr::new("--help")) {
        println!("{USAGE}");
        return ExitCode::SUCCESS;
    }
    let (body, success) = cli().unwrap_or_else(|err| (err.payload(), false));
    let stdout = io::stdout();
    let mut out = stdout.lock();
    if serde_json::to_writer_pretty(&mut out, &body).is_err() || writeln!(&mut out).is_err() {
        return ExitCode::FAILURE;
    }
    if success {
        ExitCode::SUCCESS
    } else {
        ExitCode::from(2)
    }
}
