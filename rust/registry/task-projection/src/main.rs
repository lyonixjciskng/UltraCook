use router_matrix::saved_decision::{json_bytes, verify_archive, Query, Verification};
use serde::{Deserialize, Serialize};
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::collections::BTreeMap;
use std::fs;
use std::io::{self, BufWriter};
use std::path::{Path, PathBuf};

type Result<T> = std::result::Result<T, &'static str>;

#[derive(Deserialize)]
struct ReceiptPath {
    path: PathBuf,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct Input {
    query: Query,
    request_path: PathBuf,
    #[serde(default)]
    receipts: Vec<ReceiptPath>,
}

// Only materialize the fields needed by this projection. The archived envelope
// also contains private prompts and inputs unrelated to the candidate card.
fn check_identity(run_id: Option<&str>, revision: Option<&str>, query: &Query) -> Result<()> {
    if run_id.is_some_and(|id| id != query.run_id)
        || revision.is_some_and(|rev| rev != query.revision)
    {
        return Err("request identity mismatch");
    }
    Ok(())
}

#[derive(Deserialize)]
struct Envelope {
    state: String,
    run_id: Option<String>,
    revision: Option<String>,
}

#[derive(Deserialize)]
struct State {
    executors: Vec<Candidate>,
    job: Job,
    run_id: Option<String>,
    revision: Option<String>,
}

#[derive(Deserialize)]
struct Job {
    available_lead_skills: Vec<Candidate>,
}

#[derive(Deserialize)]
struct Candidate {
    id: String,
    eligible: Option<bool>,
    reason: Option<String>,
}

#[derive(Serialize)]
struct Field {
    source: String,
    path: String,
    value: Value,
}

#[derive(Serialize)]
struct Status {
    status: &'static str,
    reason: String,
    refs: Vec<String>,
}

#[derive(Serialize)]
struct Row {
    id: String,
    kind: &'static str,
    offered: Status,
    eligibility: Status,
    #[serde(rename = "use")]
    usage: Status,
}

#[derive(Serialize)]
struct Source {
    file: String,
    url: String,
    sha: String,
    at: Option<String>,
}

#[derive(Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
struct UseReceipt {
    schema: String,
    run_id: String,
    revision: String,
    request_sha256: String,
    candidate_id: String,
    kind: String,
    event: String,
    confirmed: bool,
    at: Option<String>,
}

#[derive(Serialize)]
struct Output {
    schema: &'static str,
    query: Query,
    rows: Vec<Row>,
    fields: BTreeMap<String, Field>,
    sources: BTreeMap<String, Source>,
    decision: Verification,
}

fn sha256(raw: &[u8]) -> String {
    format!("{:x}", Sha256::digest(raw))
}

fn load_request(raw: &[u8], query: &Query) -> Result<State> {
    let envelope: Envelope =
        serde_json::from_slice(json_bytes(raw)).map_err(|_| "invalid request envelope")?;
    check_identity(
        envelope.run_id.as_deref(),
        envelope.revision.as_deref(),
        query,
    )?;
    let state: State =
        serde_json::from_str(&envelope.state).map_err(|_| "invalid decoded request state")?;
    check_identity(state.run_id.as_deref(), state.revision.as_deref(), query)?;
    Ok(state)
}

fn field(
    fields: &mut BTreeMap<String, Field>,
    source: &str,
    key: String,
    path: String,
    value: Value,
) -> String {
    fields.insert(
        key.clone(),
        Field {
            source: source.to_owned(),
            path,
            value,
        },
    );
    key
}

fn candidate_row(
    fields: &mut BTreeMap<String, Field>,
    kind: &'static str,
    index: usize,
    candidate: Candidate,
) -> Row {
    let (recipient, list) = match kind {
        "executor" => ("decision-модели", "executors"),
        _ => ("ведущему", "job.available_lead_skills"),
    };
    let mut request_field = |name: &str, value: Value| {
        field(
            fields,
            "request",
            format!("{kind}_{index}_{name}"),
            format!("$.state (decoded JSON).{list}[{index}].{name}"),
            value,
        )
    };
    let id_ref = request_field("id", Value::String(candidate.id.clone()));
    let mut eligibility_refs = Vec::new();
    if let Some(eligible) = candidate.eligible {
        eligibility_refs.push(request_field("eligible", Value::Bool(eligible)));
    }
    let reason = match candidate.reason.filter(|s| !s.trim().is_empty()) {
        Some(reason) => {
            eligibility_refs.push(request_field("reason", Value::String(reason.clone())));
            reason
        }
        None if candidate.eligible == Some(true) => "Проверка пройдена".to_owned(),
        None => "нет данных".to_owned(),
    };
    if eligibility_refs.is_empty() {
        eligibility_refs.push(id_ref.clone());
    }
    Row {
        id: candidate.id,
        kind,
        offered: Status {
            status: "предъявлен",
            reason: format!("Предъявлен {recipient}"),
            refs: vec![id_ref.clone()],
        },
        eligibility: Status {
            status: match candidate.eligible {
                Some(true) => "допущен",
                Some(false) => "исключён",
                None => "нет данных",
            },
            reason,
            refs: eligibility_refs,
        },
        usage: Status {
            status: "неизвестно",
            reason: "ID подтверждает предъявление. Квитанция применения отсутствует.".to_owned(),
            refs: vec![id_ref],
        },
    }
}

// Render a local file URI without treating spaces, non-ASCII bytes, '#', or
// '%' in a path as URL syntax. Windows drive paths and UNC paths differ.
fn file_url(path: &Path) -> Result<String> {
    let path = path.to_str().ok_or("receipt path is not Unicode")?;
    #[cfg(windows)]
    let path = if let Some(unc) = path.strip_prefix(r"\\?\UNC\") {
        format!("//{}", unc.replace('\\', "/"))
    } else {
        path.strip_prefix(r"\\?\")
            .unwrap_or(path)
            .replace('\\', "/")
    };
    let mut url = if path.starts_with("//") {
        "file:".to_owned()
    } else if path.starts_with('/') {
        "file://".to_owned()
    } else {
        "file:///".to_owned()
    };
    for b in path.bytes() {
        if b.is_ascii_alphanumeric() || b"-._~/:".contains(&b) {
            url.push(char::from(b));
        } else {
            use std::fmt::Write;
            write!(url, "%{b:02X}").unwrap();
        }
    }
    Ok(url)
}

fn apply_receipt(
    path: &Path,
    output: &mut Output,
    indices: &BTreeMap<(&'static str, String), usize>,
) -> Result<()> {
    if !path.is_absolute() {
        return Err("receipt path must be absolute");
    }
    let raw = fs::read(path).map_err(|_| "cannot read receipt")?;
    let receipt = match serde_json::from_slice::<UseReceipt>(json_bytes(&raw)) {
        Ok(receipt) => receipt,
        Err(e) if e.is_data() => return Ok(()), // Foreign schema or incomplete evidence.
        Err(_) => return Err("invalid receipt JSON"),
    };
    let query = &output.query;
    if receipt.schema != "registry-task-use-receipt/1"
        || receipt.run_id != query.run_id
        || receipt.revision != query.revision
        || receipt.request_sha256 != query.request_sha256
        || !receipt.confirmed
    {
        return Ok(());
    }
    let (kind, reason) = match (receipt.kind.as_str(), receipt.event.as_str()) {
        ("executor", "model_invoked") => ("executor", "Квитанция подтверждает вызов модели"),
        ("skill", "skill_applied") => ("skill", "Квитанция подтверждает применение навыка"),
        _ => return Ok(()),
    };
    let Some(&index) = indices.get(&(kind, receipt.candidate_id.clone())) else {
        return Ok(());
    };
    let sha = sha256(&raw);
    let key = format!("receipt_{sha}");
    if output.sources.contains_key(&key) {
        return Ok(());
    }
    output.sources.insert(
        key.clone(),
        Source {
            file: path
                .file_name()
                .and_then(|n| n.to_str())
                .ok_or("invalid receipt filename")?
                .to_owned(),
            url: file_url(path)?,
            sha,
            at: receipt.at.clone(),
        },
    );
    let usage = &mut output.rows[index].usage;
    if usage.status != "подтверждено" {
        usage.status = "подтверждено";
        usage.reason = reason.to_owned();
        usage.refs.clear();
    }
    let values = serde_json::to_value(receipt).map_err(|_| "cannot serialize receipt fields")?;
    for name in [
        "event",
        "confirmed",
        "candidate_id",
        "kind",
        "run_id",
        "revision",
        "request_sha256",
    ] {
        usage.refs.push(field(
            &mut output.fields,
            &key,
            format!("{key}_{name}"),
            format!("$.{name}"),
            values[name].clone(),
        ));
    }
    Ok(())
}

fn project(input: Input) -> Result<Output> {
    let raw = input.query.read_request(&input.request_path)?;
    let state = load_request(&raw, &input.query)?;
    let decision = verify_archive(&input.query, &input.request_path, &raw);
    let mut output = Output {
        schema: "registry-task-candidates/1",
        query: input.query,
        rows: Vec::new(),
        fields: BTreeMap::new(),
        sources: BTreeMap::new(),
        decision,
    };
    let mut indices = BTreeMap::new();
    for (kind, list) in [
        ("executor", state.executors),
        ("skill", state.job.available_lead_skills),
    ] {
        for (index, candidate) in list.into_iter().enumerate() {
            if candidate.id.trim().is_empty()
                || indices
                    .insert((kind, candidate.id.clone()), output.rows.len())
                    .is_some()
            {
                return Err("missing or duplicate candidate ID");
            }
            output
                .rows
                .push(candidate_row(&mut output.fields, kind, index, candidate));
        }
    }
    for receipt in input.receipts {
        apply_receipt(&receipt.path, &mut output, &indices)?;
    }
    Ok(output)
}

fn run() -> std::result::Result<(), Box<dyn std::error::Error>> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let mut writer = BufWriter::new(io::stdout().lock());
    if let [flag, series] = args.as_slice() {
        if flag == "--skill-series" {
            let card = experience_profile::skill_series::load(Path::new(series))?.registry();
            serde_json::to_writer(&mut writer, &card)?;
            return Ok(io::Write::flush(&mut writer)?);
        }
    }
    if !args.is_empty() {
        return Err("invalid projector arguments".into());
    }
    let input: Input =
        serde_json::from_reader(io::stdin().lock()).map_err(|_| "invalid projector input")?;
    let output = project(input)?;
    serde_json::to_writer(&mut writer, &output).map_err(|_| "cannot write projection")?;
    Ok(io::Write::flush(&mut writer)?)
}

fn main() {
    if let Err(message) = run() {
        eprintln!("{message}");
        std::process::exit(1);
    }
}
