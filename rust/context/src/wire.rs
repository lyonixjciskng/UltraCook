use serde::{de::DeserializeOwned, Deserialize, Serialize};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};

#[derive(Debug)]
pub struct Failure {
    status: &'static str,
    pub code: &'static str,
    message: String,
    retry: &'static str,
}

impl Failure {
    pub fn invalid(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            status: "invalid",
            code,
            message: message.into(),
            retry: "correct_input",
        }
    }

    pub fn denied(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            status: "denied",
            code,
            message: message.into(),
            retry: "never",
        }
    }

    pub fn unavailable(code: &'static str, message: impl Into<String>) -> Self {
        Self {
            status: "unavailable",
            code,
            message: message.into(),
            retry: "after_recovery",
        }
    }

    pub fn conflict() -> Self {
        Self {
            status: "conflict",
            code: "operation_conflict",
            message: "This operation ID already belongs to a different request.".into(),
            retry: "read_original",
        }
    }

    pub fn payload(&self) -> Value {
        json!({"status": self.status, "code": self.code, "message": self.message, "retry": self.retry})
    }
}

pub type Outcome<T> = Result<T, Failure>;

pub fn sha256(bytes: &[u8]) -> String {
    format!("{:x}", Sha256::digest(bytes))
}

pub fn fingerprint(value: &impl Serialize) -> String {
    // All objects are first converted to Value so keys are sorted at every depth.
    let value = serde_json::to_value(value).expect("serializable local data");
    sha256(&serde_json::to_vec(&value).expect("serializable JSON"))
}

pub fn decode<T: DeserializeOwned>(bytes: &[u8], code: &'static str) -> Outcome<T> {
    serde_json::from_slice(bytes.strip_prefix(b"\xef\xbb\xbf").unwrap_or(bytes))
        .map_err(|err| Failure::invalid(code, err.to_string()))
}

pub fn valid_id(s: &str) -> bool {
    s.len() <= 128
        && s.as_bytes().first().is_some_and(u8::is_ascii_alphanumeric)
        && s.bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"._:/-".contains(&b))
}

pub fn valid_sha(s: &str) -> bool {
    s.len() == 64
        && s.bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

#[derive(Clone, Debug, Deserialize, Eq, Hash, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Pin {
    pub id: String,
    pub version: String,
    pub sha256: String,
}

impl Pin {
    pub fn valid(&self) -> bool {
        valid_id(&self.id) && !self.version.trim().is_empty() && valid_sha(&self.sha256)
    }
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Request {
    pub schema_version: String,
    pub kind: String,
    pub operation_id: String,
    pub trace_id: String,
    pub payload: Input,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Input {
    pub task: Task,
    pub target: Target,
    pub scope: Scope,
    pub budget: Budget,
    pub route: Vec<Route>,
}

#[derive(Clone, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Task {
    pub goal: String,
    pub requirements: Vec<String>,
    pub acceptance: Vec<String>,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Target {
    pub provider: String,
    pub model_id: String,
    pub role: String,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Scope {
    pub project_id: String,
    pub audience: String,
    pub as_of: String,
    pub allowed_sources: Vec<Pin>,
    pub allowed_manifests: Vec<Pin>,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Budget {
    pub max_input_tokens: u64,
    pub reserve_output_tokens: u64,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct Route {
    pub axis: String,
    pub choice_id: String,
    pub decision: DecisionRef,
}

#[derive(Debug, Deserialize, Serialize)]
#[serde(deny_unknown_fields)]
pub struct DecisionRef {
    pub id: String,
    pub model_id: String,
    pub origin: Origin,
    pub request: Pin,
}

#[derive(Clone, Copy, Debug, Deserialize, Eq, PartialEq, Serialize)]
#[serde(rename_all = "snake_case")]
pub enum Origin {
    Fixture,
    Recorded,
    Live,
}

impl Request {
    pub fn validate(&self) -> Outcome<()> {
        use std::collections::HashSet;
        let Input {
            task,
            target,
            scope,
            budget,
            route,
        } = &self.payload;
        let ids = [
            &self.operation_id,
            &self.trace_id,
            &scope.project_id,
            &target.provider,
            &target.model_id,
            &target.role,
        ];
        let texts = std::iter::once(&task.goal)
            .chain(&task.requirements)
            .chain(&task.acceptance);
        let pins_valid = |pins: &[Pin]| {
            pins.iter().all(Pin::valid) && pins.iter().collect::<HashSet<_>>().len() == pins.len()
        };
        if self.schema_version != "1.0.0"
            || self.kind != "context.request"
            || !ids.into_iter().all(|s| valid_id(s))
            || !matches!(scope.audience.as_str(), "local" | "external_public")
            || !valid_timestamp(&scope.as_of)
            || task.acceptance.is_empty()
            || !texts.into_iter().all(|s| !s.trim().is_empty())
            || budget.max_input_tokens == 0
            || !pins_valid(&scope.allowed_sources)
            || !pins_valid(&scope.allowed_manifests)
            || route.iter().any(|r| {
                ![&r.axis, &r.choice_id, &r.decision.id, &r.decision.model_id]
                    .into_iter()
                    .all(|s| valid_id(s))
                    || !r.decision.request.valid()
            })
        {
            return Err(Failure::invalid(
                "request_invalid",
                "Expected a valid context.request 1.0.0.",
            ));
        }
        Ok(())
    }

    pub fn result(&self, payload: Value) -> Value {
        json!({"schema_version": "1.0.0", "kind": "context.result",
            "operation_id": self.operation_id, "trace_id": self.trace_id, "payload": payload})
    }
}

// The local catalog uses UTC instants. Normalize input offsets for chronological comparison.
pub fn timestamp(s: &str) -> Option<(i64, String)> {
    let b = s.as_bytes();
    if b.len() < 20
        || b[4] != b'-'
        || b[7] != b'-'
        || b[10] != b'T'
        || b[13] != b':'
        || b[16] != b':'
    {
        return None;
    }
    let n = |start, end| {
        let segment: &[u8] = b.get(start..end)?;
        if !segment.iter().all(u8::is_ascii_digit) {
            return None;
        }
        std::str::from_utf8(segment).ok()?.parse::<i64>().ok()
    };
    let (year, month, day) = (n(0, 4)?, n(5, 7)?, n(8, 10)?);
    let (hour, minute, second) = (n(11, 13)?, n(14, 16)?, n(17, 19)?);
    let leap = |y: i64| y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
    let days = [
        31,
        if leap(year) { 29 } else { 28 },
        31,
        30,
        31,
        30,
        31,
        31,
        30,
        31,
        30,
        31,
    ];
    if !(1..=12).contains(&month)
        || !(1..=days[month as usize - 1]).contains(&day)
        || hour > 23
        || minute > 59
        || second > 59
    {
        return None;
    }
    let mut zone = 19;
    let mut fraction = "";
    if b[zone] == b'.' {
        zone += 1;
        let start = zone;
        while b.get(zone).is_some_and(u8::is_ascii_digit) {
            zone += 1;
        }
        if zone == start {
            return None;
        }
        fraction = s.get(start..zone)?.trim_end_matches('0');
    }
    let offset = match b.get(zone..)? {
        b"Z" => 0,
        [sign @ (b'+' | b'-'), _, _, b':', _, _] => {
            let (h, m) = (n(zone + 1, zone + 3)?, n(zone + 4, zone + 6)?);
            if h > 23 || m > 59 {
                return None;
            }
            (h * 60 + m) * if *sign == b'+' { 1 } else { -1 }
        }
        _ => return None,
    };
    let y = year - 1;
    let ordinal = y * 365 + y.div_euclid(4) - y.div_euclid(100)
        + y.div_euclid(400)
        + days[..month as usize - 1].iter().sum::<i64>()
        + day;
    Some((
        (ordinal * 1440 + hour * 60 + minute - offset) * 60 + second,
        fraction.into(),
    ))
}

fn valid_timestamp(s: &str) -> bool {
    timestamp(s).is_some()
}
