use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::fs;
use std::io::Write;
use std::path::PathBuf;
use std::process::{Command, Output, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};

const RUN: &str = "00000000-0000-4000-8000-000000000005";
static NEXT: AtomicU64 = AtomicU64::new(0);

struct Fixture {
    temp: PathBuf,
    input: Value,
}

impl Fixture {
    fn new() -> Self {
        let temp = std::env::temp_dir().join(format!(
            "registry-projection-test-{}-{}",
            std::process::id(),
            NEXT.fetch_add(1, Ordering::Relaxed)
        ));
        fs::create_dir(&temp).unwrap();
        let dir = temp.join(RUN).join("decision-1");
        fs::create_dir_all(&dir).unwrap();
        let request = dir.join("request.json");
        let state = json!({
            "executors": [
                {"id":"shared", "eligible":true, "reason":null},
                {"id":"out", "eligible":false, "reason":"experience_unverified"},
                {"id":"no-reason", "eligible":false},
            ],
            "job":{"available_lead_skills":[{"id":"shared", "purpose":"private omitted"}]},
        });
        let mut bytes = vec![0xef, 0xbb, 0xbf];
        bytes.extend(
            serde_json::to_vec(&json!({"questions":"secret omitted", "state":state.to_string()}))
                .unwrap(),
        );
        fs::write(&request, &bytes).unwrap();
        let input = json!({
            "query":{"schema":"registry-task-query/1","run_id":RUN,"revision":"decision-1","request_sha256":format!("{:x}",Sha256::digest(&bytes))},
            "request_path":request, "receipts":[]
        });
        Self { temp, input }
    }

    fn receipt(&self, kind: &str) -> Value {
        json!({"schema":"registry-task-use-receipt/1","run_id":RUN,"revision":"decision-1",
            "request_sha256":self.input["query"]["request_sha256"],"kind":kind,"candidate_id":"shared",
            "event": if kind=="executor" {"model_invoked"} else {"skill_applied"}, "confirmed":true})
    }

    fn add_receipt(&mut self, name: &str, value: &Value) -> Vec<u8> {
        let path = self.temp.join(name);
        let bytes = serde_json::to_vec(value).unwrap();
        fs::write(&path, &bytes).unwrap();
        self.input["receipts"]
            .as_array_mut()
            .unwrap()
            .push(json!({"path":path}));
        bytes
    }

    fn invoke(&self) -> Output {
        let mut child = Command::new(env!("CARGO_BIN_EXE_registry-task-project"))
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped())
            .spawn()
            .unwrap();
        child
            .stdin
            .take()
            .unwrap()
            .write_all(&serde_json::to_vec(&self.input).unwrap())
            .unwrap();
        child.wait_with_output().unwrap()
    }

    fn projected(&self) -> Value {
        let out = self.invoke();
        assert!(
            out.status.success(),
            "{}",
            String::from_utf8_lossy(&out.stderr)
        );
        let json = String::from_utf8(out.stdout).unwrap();
        assert!(!json.contains("omitted"));
        serde_json::from_str(&json).unwrap()
    }
}

impl Drop for Fixture {
    fn drop(&mut self) {
        // Created with create_dir under a unique test-owned name.
        let _ = fs::remove_dir_all(&self.temp);
    }
}

#[test]
fn independent_statuses_and_resolving_field_references() {
    let f = Fixture::new();
    let out = f.projected();
    let rows = out["rows"].as_array().unwrap();
    assert_eq!(out["schema"], "registry-task-candidates/1");
    assert_eq!(out["query"], f.input["query"]);
    assert_eq!(rows.len(), 4);
    assert_eq!(rows[0]["eligibility"]["status"], "допущен");
    assert_eq!(rows[1]["eligibility"]["reason"], "experience_unverified");
    assert_eq!(rows[2]["eligibility"]["reason"], "нет данных");
    assert_eq!(rows[3]["eligibility"]["status"], "нет данных");
    assert_eq!(rows[3]["offered"]["reason"], "Предъявлен ведущему");
    assert_eq!(rows[0]["offered"]["reason"], "Предъявлен decision-модели");
    for row in rows {
        assert_eq!(row["use"]["status"], "неизвестно");
        for facet in ["offered", "eligibility", "use"] {
            for key in row[facet]["refs"].as_array().unwrap() {
                let field = &out["fields"][key.as_str().unwrap()];
                assert_eq!(field["source"], "request");
                assert!(field["path"]
                    .as_str()
                    .unwrap()
                    .starts_with("$.state (decoded JSON)."));
            }
        }
    }
    assert_eq!(out["sources"], json!({}));
}

#[test]
fn positive_uses_bind_to_candidate_kind_and_exact_receipt_bytes() {
    let mut f = Fixture::new();
    let skill = f.receipt("skill");
    let bytes = f.add_receipt("навык #1.json", &skill);
    f.add_receipt("duplicate.json", &skill);
    let out = f.projected();
    let sources = out["sources"].as_object().unwrap();
    assert_eq!(sources.len(), 1);
    let (source_key, source) = sources.iter().next().unwrap();
    assert_eq!(source["sha"], format!("{:x}", Sha256::digest(&bytes)));
    assert!(source["url"]
        .as_str()
        .unwrap()
        .ends_with("%D0%BD%D0%B0%D0%B2%D1%8B%D0%BA%20%231.json"));
    assert!(source["at"].is_null());
    assert_eq!(out["rows"][3]["use"]["status"], "подтверждено");
    assert_eq!(out["rows"][0]["use"]["status"], "неизвестно");
    for key in out["rows"][3]["use"]["refs"].as_array().unwrap() {
        let field = &out["fields"][key.as_str().unwrap()];
        assert_eq!(field["source"].as_str().unwrap(), source_key);
        let property = field["path"].as_str().unwrap().strip_prefix("$.").unwrap();
        assert_eq!(skill[property], field["value"]);
    }
    let mut executor = f.receipt("executor");
    executor["at"] = json!("2026-11-18T03:04:05Z");
    f.add_receipt("executor.json", &executor);
    let out = f.projected();
    assert_eq!(out["rows"][0]["use"]["status"], "подтверждено");
    assert!(out["sources"]
        .as_object()
        .unwrap()
        .values()
        .any(|source| source["at"] == executor["at"]));
}

#[test]
fn missing_or_mismatched_attempts_never_confirm_use() {
    let mut f = Fixture::new();
    for (n, (key, value)) in [
        ("run_id", json!("00000000-0000-4000-8000-000000000006")),
        ("revision", json!("decision-2")),
        ("request_sha256", json!("0".repeat(64))),
        ("schema", json!("provider-observation/1")),
        ("candidate_id", json!("other")),
        ("kind", json!("skill")),
        ("event", json!("assigned")),
        ("event", json!("unknown")),
        ("confirmed", json!(false)),
        ("confirmed", json!(null)),
        ("confirmed", json!("true")),
    ]
    .into_iter()
    .enumerate()
    {
        let mut receipt = f.receipt("executor");
        receipt[key] = value;
        f.add_receipt(&format!("observation-{n}.json"), &receipt);
    }
    let out = f.projected();
    assert_eq!(out["sources"], json!({}));
    assert!(out["rows"]
        .as_array()
        .unwrap()
        .iter()
        .all(|r| r["use"]["status"] == "неизвестно"));
}

#[test]
fn invalid_identity_and_digest_fail_without_partial_output() {
    let mut f = Fixture::new();
    let original = f.input["query"].clone();
    for (key, value) in [
        ("run_id", "bad"),
        ("run_id", "00000000-0000-4000-8000-000000000006"),
        ("revision", "../decision-1"),
        ("revision", "decision-2"),
        ("schema", "registry-task-query/2"),
        (
            "request_sha256",
            "0000000000000000000000000000000000000000000000000000000000000000",
        ),
    ] {
        f.input["query"] = original.clone();
        f.input["query"][key] = json!(value);
        let out = f.invoke();
        assert!(
            !out.status.success() && out.stdout.is_empty(),
            "{key}={value}"
        );
    }
    f.input["query"] = original;
    let path = PathBuf::from(f.input["request_path"].as_str().unwrap());
    let raw = fs::read(&path).unwrap();
    let mut request: Value = serde_json::from_slice(&raw[3..]).unwrap();
    request["revision"] = json!("decision-2");
    let bytes = serde_json::to_vec(&request).unwrap();
    fs::write(path, &bytes).unwrap();
    f.input["query"]["request_sha256"] = json!(format!("{:x}", Sha256::digest(&bytes)));
    let out = f.invoke();
    assert!(!out.status.success() && out.stdout.is_empty());
}
