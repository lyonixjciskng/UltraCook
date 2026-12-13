mod general;
mod journal;
mod task;

use std::env;
use std::error::Error;
use std::io;
use std::path::PathBuf;

fn main() -> Result<(), Box<dyn Error>> {
    let mut args = env::args_os().skip(1);
    let directory = PathBuf::from(args.next().ok_or("expected journal directory")?);
    let mode = args.next().ok_or("expected read, sync or apply")?;
    let value = if mode == "read" {
        journal::open(&directory, |state| serde_json::to_value(state.card()))?
    } else if mode == "sync" {
        journal::open(&directory, |state| Ok(state.sync_state()))?
    } else if mode == "apply" {
        match serde_json::from_reader::<_, task::Command>(io::stdin().lock()) {
            Ok(command) => journal::apply(&directory, command)?,
            Err(_) => serde_json::json!({"error": "Некорректный формат команды", "status": 400}),
        }
    } else if mode == "general" {
        match serde_json::from_reader::<_, serde_json::Value>(io::stdin().lock()) {
            Ok(observation) => general::project(&observation),
            Err(_) => serde_json::json!({
                "schema": "pult-general/1", "id": "", "state": "unknown",
                "result": {"recorded": false},
                "acceptance": {"state": "unknown", "sha256": null},
            }),
        }
    } else {
        return Err("expected read, sync, apply or general".into());
    };
    serde_json::to_writer(io::stdout().lock(), &value)?;
    Ok(())
}
