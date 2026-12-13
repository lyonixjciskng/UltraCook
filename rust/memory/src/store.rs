use fs2::FileExt;
use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::collections::HashSet;
use std::fs::{self, File, OpenOptions};
use std::io::{ErrorKind, Write};
use std::path::{Path, PathBuf};
use tempfile::NamedTempFile;

pub type Result<T> = std::result::Result<T, Box<dyn std::error::Error>>;

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Memory {
    pub schema: String,
    pub projects: Vec<Project>,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Project {
    pub id: String,
    pub title: String,
    pub discussion: Discussion,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Discussion {
    pub id: String,
    pub title: String,
    pub concepts: Vec<String>,
    #[serde(default, skip_serializing_if = "Vec::is_empty")]
    pub terms: Vec<String>,
    pub decision: Decision,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Decision {
    pub id: String,
    pub revisions: Vec<Revision>,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Revision {
    pub id: String,
    pub previous: Option<String>,
    pub summary: String,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub timing: Option<crate::dated::Timing>,
    pub version: Version,
}

#[derive(Debug, Deserialize, Serialize)]
pub struct Version {
    pub id: String,
    pub logical_path: String,
    pub origin_path: String,
    pub sha256: String,
    pub bytes: Vec<u8>,
}

impl Memory {
    fn validate(&self) -> Result<()> {
        if self.schema != "harness-memory/1" {
            return Err("unsupported_store_schema".into());
        }
        let mut ids = HashSet::new();
        for project in &self.projects {
            let discussion = &project.discussion;
            let decision = &discussion.decision;
            if decision.revisions.is_empty() {
                return Err("decision_has_no_revision".into());
            }
            for id in [&project.id, &discussion.id, &decision.id] {
                if id.is_empty() || !ids.insert(id) {
                    return Err("invalid_or_duplicate_record_id".into());
                }
            }
            let mut previous = None;
            for (index, revision) in decision.revisions.iter().enumerate() {
                let version = &revision.version;
                let number = index + 1;
                if revision.id != format!("{}-r{number}", decision.id)
                    || version.id != format!("{}-v{number}", decision.id)
                    || revision.previous.as_ref() != previous
                    || version.logical_path != decision.revisions[0].version.logical_path
                {
                    return Err("inconsistent_revision_chain".into());
                }
                if !ids.insert(&revision.id) || !ids.insert(&version.id) {
                    return Err("invalid_or_duplicate_record_id".into());
                }
                version.verify()?;
                if let Some(timing) = &revision.timing {
                    timing.validate()?;
                }
                previous = Some(&revision.id);
            }
        }
        Ok(())
    }
}

impl Version {
    pub fn verify(&self) -> Result<()> {
        if sha256(&self.bytes) != self.sha256 {
            return Err(format!("version_digest_mismatch: {}", self.id).into());
        }
        Ok(())
    }
}

pub fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

pub fn workspace() -> Result<PathBuf> {
    // A Cargo workspace shares a target directory across all crates.
    let root = std::env::var_os("ULTRACOOK_MEMORY_DIR")
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from(env!("CARGO_MANIFEST_DIR")))
        .canonicalize()?;
    if !root.join("Cargo.toml").is_file() || !root.join("fixtures").is_dir() {
        return Err("missing_memory_workspace".into());
    }
    Ok(root.to_path_buf())
}

fn safe_child(parent: &Path, name: &str) -> Result<PathBuf> {
    let path = parent.join(name);
    match path.symlink_metadata() {
        Ok(metadata) => {
            if metadata.file_type().is_symlink() || path.canonicalize()?.parent() != Some(parent) {
                return Err(format!("scope_escape: {}", path.display()).into());
            }
        }
        Err(error) if error.kind() == ErrorKind::NotFound => {}
        Err(error) => return Err(error.into()),
    }
    Ok(path)
}

pub struct Store {
    directory: PathBuf,
    _lock: File,
}

impl Store {
    pub fn open(name: &str, exclusive: bool) -> Result<Self> {
        if name.is_empty()
            || name.len() > 60
            || !name.starts_with(|c: char| c.is_ascii_alphanumeric())
            || !name
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
        {
            return Err("invalid_store_name".into());
        }
        let local = safe_child(&workspace()?, ".local")?;
        if exclusive {
            fs::create_dir_all(&local)?;
        }
        Self::in_directory(safe_child(&local.canonicalize()?, name)?, exclusive)
    }

    pub fn in_directory(directory: PathBuf, exclusive: bool) -> Result<Self> {
        if exclusive {
            fs::create_dir_all(&directory)?;
        }
        let directory = directory.canonicalize()?;
        let lock_path = safe_child(&directory, "memory.lock")?;
        let lock = OpenOptions::new()
            .read(true)
            .write(exclusive)
            .create(exclusive)
            .truncate(false)
            .open(lock_path)?;
        if exclusive {
            FileExt::lock_exclusive(&lock)?;
        } else {
            FileExt::lock_shared(&lock)?;
        }
        Ok(Self {
            directory,
            _lock: lock,
        })
    }

    pub fn read(&self) -> Result<Memory> {
        let path = safe_child(&self.directory, "memory.json")?;
        let value: Memory = serde_json::from_reader(File::open(path)?)?;
        value.validate()?;
        Ok(value)
    }

    pub fn seed(&self, memory: &Memory) -> Result<()> {
        let path = safe_child(&self.directory, "memory.json")?;
        let temporary = self.write_temporary(memory)?;
        temporary.persist_noclobber(path)?;
        Ok(())
    }

    pub fn replace(&self, memory: &Memory) -> Result<()> {
        let path = safe_child(&self.directory, "memory.json")?;
        let temporary = self.write_temporary(memory)?;
        temporary.persist(path)?;
        Ok(())
    }

    fn write_temporary(&self, memory: &Memory) -> Result<NamedTempFile> {
        memory.validate()?;
        let mut temporary = NamedTempFile::new_in(&self.directory)?;
        serde_json::to_writer_pretty(temporary.as_file_mut(), memory)?;
        temporary.write_all(b"\n")?;
        temporary.as_file().sync_all()?;
        Ok(temporary)
    }
}

pub fn read_relative_file(root: &Path, relative: &str, max_bytes: u64) -> Result<Vec<u8>> {
    if relative.contains(['\\', ':']) {
        return Err("path_outside_allowed_scope".into());
    }
    let mut path = root.to_path_buf();
    for part in relative.split('/') {
        if part.is_empty() || part == "." || part == ".." {
            return Err("invalid_relative_path".into());
        }
        path = safe_child(&path, part)?.canonicalize()?;
    }
    read_file(&path, max_bytes)
}

pub fn read_scoped_file(relative: &str, prefix: &str, max_bytes: u64) -> Result<Vec<u8>> {
    let (head, tail) = relative.split_once('/').ok_or("path_outside_allowed_scope")?;
    if head != prefix {
        return Err("path_outside_allowed_scope".into());
    }
    let root = safe_child(&workspace()?, prefix)?.canonicalize()?;
    read_relative_file(&root, tail, max_bytes)
}

pub fn read_file(path: &Path, max_bytes: u64) -> Result<Vec<u8>> {
    if !path.is_file() {
        return Err("expected_scoped_file".into());
    }
    let source = File::open(path)?;
    use std::io::Read;
    let mut bytes = Vec::new();
    source.take(max_bytes + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 > max_bytes {
        return Err("file_size_limit_exceeded".into());
    }
    Ok(bytes)
}
