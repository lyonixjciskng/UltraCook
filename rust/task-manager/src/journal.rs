use crate::task::{Command, Journal};
use fs2::FileExt;
use serde_json::Value;
use std::error::Error;
use std::fs::{self, File, OpenOptions};
use std::io;
use std::path::Path;
use tempfile::NamedTempFile;

type Result<T> = std::result::Result<T, Box<dyn Error>>;

fn locked<T>(directory: &Path, run: impl FnOnce(Journal, &Path) -> Result<T>) -> Result<T> {
    fs::create_dir_all(directory)?;
    let lock = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(directory.join("task.lock"))?;
    FileExt::lock_exclusive(&lock)?;
    let path = directory.join("task.json");
    let journal: Journal = match File::open(&path) {
        Ok(file) => serde_json::from_reader(file)?,
        Err(error) if error.kind() == io::ErrorKind::NotFound => Journal::default(),
        Err(error) => return Err(error.into()),
    };
    journal.validate_schema()?;
    run(journal, &path)
}

pub fn open<T>(
    directory: &Path,
    read: impl FnOnce(&Journal) -> serde_json::Result<T>,
) -> Result<T> {
    locked(directory, |journal, _| Ok(read(&journal)?))
}

pub fn apply(directory: &Path, command: Command) -> Result<Value> {
    locked(directory, |mut journal, path| {
        let response = match journal.apply(command) {
            Ok(response) => response,
            Err(error) => return Ok(serde_json::to_value(error)?),
        };
        if !response.replayed {
            let temporary = NamedTempFile::new_in(directory)?;
            serde_json::to_writer_pretty(temporary.as_file(), &journal)?;
            temporary.as_file().sync_all()?;
            temporary.persist(path)?;
        }
        Ok(serde_json::to_value(response)?)
    })
}
