use serde::Serialize;
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fs;
use std::io::{self, Write};
use std::path::Path;
use tempfile::NamedTempFile;

pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

pub fn transaction_file(path: &Path, bytes: &[u8], replace: bool) -> Result<()> {
    let mut temp = NamedTempFile::new_in(path.parent().expect("artifact directory"))?;
    temp.write_all(bytes)?;
    temp.as_file().sync_all()?;
    if replace {
        temp.persist(path)?;
    } else {
        temp.persist_noclobber(path)?;
    }
    Ok(())
}

pub fn encode(data: &impl Serialize) -> Result<Vec<u8>> {
    let mut bytes = serde_json::to_vec_pretty(data)?;
    bytes.push(b'\n');
    Ok(bytes)
}

pub fn reference(name: &str, version: &str, bytes: &[u8]) -> Value {
    json!({"id": name, "version": version, "sha256": format!("{:x}", Sha256::digest(bytes))})
}

pub fn record(dir: &Path, file: &str, id: &str, version: &str, bytes: &[u8]) -> Result<Value> {
    transaction_file(&dir.join(file), bytes, false)?;
    Ok(reference(id, version, bytes))
}

pub fn json_record(
    dir: &Path,
    file: &str,
    id: &str,
    version: &str,
    value: &impl Serialize,
) -> Result<Value> {
    record(dir, file, id, version, &encode(value)?)
}

pub fn load(path: &Path) -> Result<Value> {
    Ok(serde_json::from_slice(&fs::read(path)?)?)
}

pub fn checked_bytes(dir: &Path, file: &str, expected: &Value) -> Result<Vec<u8>> {
    let bytes = fs::read(dir.join(file))?;
    let actual = reference(
        expected["id"].as_str().unwrap_or_default(),
        expected["version"].as_str().unwrap_or_default(),
        &bytes,
    );
    if &actual != expected {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            format!("SHA-256 mismatch: {file}"),
        )
        .into());
    }
    Ok(bytes)
}
