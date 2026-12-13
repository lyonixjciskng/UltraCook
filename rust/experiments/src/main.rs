mod artifacts;
mod block;
mod compare_pult;
mod packing;
mod study;

use artifacts::{json_record, load, Result};
use block::FixtureBlock;
use std::fs;
use std::path::{Path, PathBuf};

struct Scenario {
    name: &'static str,
    boundary: bool,
    incomplete: bool,
    faulty_read: bool,
}

fn run_scenario(root: &Path, run_id: &str, scenario: Scenario, pause: bool) -> Result<()> {
    let dir = root.join(scenario.name);
    fs::create_dir(&dir)?;
    let pins = study::pin_inputs(&dir, scenario.boundary)?;
    let block = FixtureBlock::new(&dir, &pins)?;
    let trace = format!("trace:{run_id}:{}", scenario.name);
    let evaluated = study::evaluate(&dir, &pins, &trace, scenario.incomplete)?;
    if let Some(request) = study::request_promotion(&dir, &pins, &evaluated)? {
        block.promote(&request, scenario.faulty_read, pause)?;
        if pause {
            println!("Stopped before receipt: {}", dir.display());
            return Ok(());
        }
    }
    let observed = block.read("c01", false)?;
    json_record(
        &dir,
        "final-read.json",
        "observation:fixture-context",
        "1",
        &observed,
    )?;
    let assessment = load(&dir.join("assessment.json"))?;
    println!(
        "{}: A={} B={} {} active={}",
        scenario.name,
        assessment["baseline"]["correct"],
        assessment["candidate"]["correct"],
        assessment["disposition"],
        observed["version"]["id"]
    );
    Ok(())
}

fn main() -> Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    if let [command, directory, plan_sha] = args.as_slice() {
        if command == "compare-pult" {
            let sha = plan_sha.to_str().ok_or("plan SHA-256 must be text")?;
            let result = compare_pult::run(Path::new(directory), sha)?;
            println!("{}", serde_json::to_string(&result)?);
            return Ok(());
        }
    }
    let module = std::env::var_os("ULTRACOOK_EXPERIMENT_DIR")
        .map(std::path::PathBuf::from)
        .unwrap_or_else(|| std::path::PathBuf::from(env!("CARGO_MANIFEST_DIR")))
        .canonicalize()?;
    if let [command] = args.as_slice() {
        if command == "--fixture-module" {
            println!("{}", serde_json::to_string(&module)?);
            return Ok(());
        }
    }
    let runs = module.join("runs");
    if let [command, directory] = args.as_slice() {
        if command == "recover" {
            let dir = fixture_directory(&runs, Path::new(directory))?;
            let result = FixtureBlock::recover(&dir)?;
            println!("{}", serde_json::to_string(&result)?);
            return Ok(());
        }
    }
    let interrupt = match args.as_slice() {
        [] => None,
        [command] if command == "interrupt-fixture" => Some(false),
        [command, fault] if command == "interrupt-fixture" && fault == "bad-canary" => Some(true),
        _ => return Err(
            "use no arguments, compare-pult <comparison-dir> <plan-sha256>, recover <fixture-scenario-dir>, or interrupt-fixture [bad-canary]"
                .into(),
        ),
    };
    fs::create_dir_all(&runs)?;
    if runs.canonicalize()? != runs {
        return Err("fixture runs directory was redirected".into());
    }
    let run = tempfile::Builder::new()
        .prefix("fixture-")
        .tempdir_in(&runs)?;
    let root = run.into_path();
    let run_id = root
        .file_name()
        .and_then(|name| name.to_str())
        .ok_or("invalid run name")?;
    println!("Evidence: {}", root.display());
    if let Some(faulty_read) = interrupt {
        return run_scenario(
            &root,
            run_id,
            Scenario {
                name: "interrupted",
                boundary: false,
                incomplete: false,
                faulty_read,
            },
            true,
        );
    }
    for scenario in [
        Scenario {
            name: "activation",
            boundary: false,
            incomplete: false,
            faulty_read: false,
        },
        Scenario {
            name: "rollback",
            boundary: false,
            incomplete: false,
            faulty_read: true,
        },
        Scenario {
            name: "below-threshold",
            boundary: true,
            incomplete: false,
            faulty_read: false,
        },
        Scenario {
            name: "missing-result",
            boundary: false,
            incomplete: true,
            faulty_read: false,
        },
    ] {
        run_scenario(&root, run_id, scenario, false)?;
    }
    Ok(())
}

fn fixture_directory(runs: &Path, dir: &Path) -> Result<PathBuf> {
    let dir = dir.canonicalize()?;
    if runs.canonicalize()? != runs {
        return Err("fixture runs directory was redirected".into());
    }
    let mut parts = dir.strip_prefix(runs)?.components();
    let run = parts
        .next()
        .and_then(|part| part.as_os_str().to_str())
        .ok_or("missing fixture run")?;
    let scenario = parts
        .next()
        .and_then(|part| part.as_os_str().to_str())
        .ok_or("missing scenario")?;
    if !run.starts_with("fixture-")
        || !["activation", "rollback", "interrupted"].contains(&scenario)
        || parts.next().is_some()
    {
        return Err("recovery requires an existing local fixture scenario".into());
    }
    for entry in fs::read_dir(&dir)? {
        let entry = entry?;
        if !entry.file_type()?.is_file() || !entry.path().canonicalize()?.starts_with(&dir) {
            return Err("fixture scenario contains a redirected or non-file entry".into());
        }
    }
    Ok(dir)
}
