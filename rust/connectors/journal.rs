use fs2::FileExt;
use serde_json::{json, Value};
use std::fs::OpenOptions;
use std::io::{self, Read, Write};

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args_os().nth(1).ok_or("journal path required")?;
    let command: Value = serde_json::from_reader(io::stdin().lock())?;
    let present = |name: &str| command[name].as_str().is_some_and(|s| !s.trim().is_empty());
    let valid = match command["event"].as_str() {
        Some("claim") => present("owner") && present("fingerprint"),
        Some("finish") => present("owner") && !command["result"].is_null(),
        Some("lookup") => present("fingerprint"),
        Some("inspect") => true,
        _ => false,
    };
    if !present("key") || !valid {
        return Err("invalid journal command".into());
    }
    let mut journal = OpenOptions::new().read(true).append(true).create(true).open(path)?;
    journal.lock_exclusive()?;

    let mut history = String::new();
    journal.read_to_string(&mut history)?;
    if !history.is_empty() && !history.ends_with('\n') {
        return Err("incomplete journal entry; reconcile before continuing".into());
    }
    let mut original = None;
    let mut outcome = None;
    for line in history.lines() {
        let entry: Value = serde_json::from_str(line)?;
        if entry["key"] != command["key"] {
            continue;
        }
        match entry["event"].as_str() {
            Some("claim") => original = Some(entry),
            Some("finish") => outcome = Some(entry["result"].clone()),
            _ => return Err("invalid journal event".into()),
        }
    }
    let reply = match (command["event"].as_str(), original) {
        (Some("claim"), None) => {
            append(&mut journal, &command)?;
            json!({"kind": "send"})
        }
        (Some("claim" | "lookup"), Some(entry)) if entry["fingerprint"] == command["fingerprint"] => {
            json!({"kind": "original", "claim": entry, "result": outcome})
        }
        (Some("claim" | "lookup"), Some(_)) => json!({"kind": "conflict"}),
        (Some("lookup"), None) => json!({"kind": "expired"}),
        (Some("inspect"), entry) => json!({"claim": entry, "result": outcome}),
        (Some("finish"), Some(entry))
            if entry["owner"] == command["owner"] && outcome.is_none()
                && (command.get("fingerprint").is_none() || command["fingerprint"] == entry["fingerprint"]) =>
        {
            append(&mut journal, &command)?;
            json!({"kind": "stored"})
        }
        _ => return Err("journal transition rejected".into()),
    };
    println!("{reply}");
    Ok(())
}

fn append(file: &mut std::fs::File, event: &Value) -> io::Result<()> {
    let line = format!("{event}\n");
    file.write_all(line.as_bytes())?;
    file.sync_all()
}
