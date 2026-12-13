use crate::artifacts::{
    checked_bytes, encode, json_record, load, reference, transaction_file, Result,
};
use crate::packing::{Card, Packer};
use crate::study::{authorize, envelope, SCOPE};
use serde_json::{json, Value};
use std::fs::{self, File, OpenOptions};
use std::io::ErrorKind;
use std::path::Path;
use std::time::{SystemTime, UNIX_EPOCH};

pub struct FixtureBlock<'a> {
    dir: &'a Path,
    pins: &'a Value,
}

struct Promotion<'a> {
    request: &'a Value,
    check: Value,
    operation: &'a str,
    trace: &'a str,
    previous: &'a Value,
    candidate: &'a Value,
}

impl<'a> FixtureBlock<'a> {
    pub fn new(dir: &'a Path, pins: &'a Value) -> Result<Self> {
        transaction_file(&dir.join("active.json"), &encode(&pins["baseline"])?, false)?;
        Ok(Self { dir, pins })
    }

    // Called under the run lock by both publish and recovery.
    fn switch(&self, expected: &Value, next: &Value) -> Result<()> {
        let path = self.dir.join("active.json");
        if &load(&path)? != expected {
            return Err("stale active version".into());
        }
        transaction_file(&path, &encode(next)?, true)
    }

    pub fn read(&self, card_id: &str, fault: bool) -> Result<Value> {
        let active = load(&self.dir.join("active.json"))?;
        let (packer, descriptor) = if active == self.pins["baseline"] {
            (Packer::A, "packer-a.json")
        } else if active == self.pins["candidate"] {
            (Packer::B, "packer-b.json")
        } else {
            return Err("active pointer is outside the fixture allowlist".into());
        };
        let descriptor: Value =
            serde_json::from_slice(&checked_bytes(self.dir, descriptor, &active)?)?;
        checked_bytes(self.dir, "packing.rs", &descriptor["source"])?;
        let cards: Vec<Card> = serde_json::from_slice(&checked_bytes(
            self.dir,
            "cards.json",
            &self.pins["snapshot"],
        )?)?;
        let canary = cards
            .iter()
            .find(|card| card.id == card_id)
            .ok_or("canary is missing")?;
        let mut text = packer.excerpt(&canary.text);
        if fault && matches!(packer, Packer::B) {
            text = text
                .split_whitespace()
                .next()
                .unwrap_or_default()
                .to_owned();
        }
        Ok(json!({"version": active, "card_id": card_id, "text": text}))
    }

    fn lock(&self) -> Result<File> {
        let file = OpenOptions::new()
            .read(true)
            .write(true)
            .create(true)
            .truncate(false)
            .open(self.dir.join("promotion.lock"))?;
        file.lock()?;
        Ok(file)
    }

    fn promotion<'r>(&self, request: &'r Value) -> Result<Promotion<'r>> {
        authorize(self.dir, self.pins, request)?;
        let q = &request["payload"];
        let trace = request["trace_id"].as_str().ok_or("missing trace")?;
        let operation = request["operation_id"]
            .as_str()
            .ok_or("missing operation")?;
        let a = &q["expected_current"];
        let b = &q["candidate"];
        let check: Value =
            serde_json::from_slice(&checked_bytes(self.dir, "postcheck.json", &q["postcheck"])?)?;
        if check != json!({"card_id": "c01", "expected": "12 мм"}) {
            return Err("postcheck is outside the approved fixture rule".into());
        }
        let rollback: Value =
            serde_json::from_slice(&checked_bytes(self.dir, "rollback.json", &q["rollback"])?)?;
        if rollback
            != json!({"scope_id": SCOPE, "from": b, "restore": a, "postcheck": q["postcheck"]})
        {
            return Err("rollback target is not the saved baseline".into());
        }
        Ok(Promotion {
            request,
            check,
            operation,
            trace,
            previous: a,
            candidate: b,
        })
    }

    fn intent(promotion: &Promotion, before: &Value, fault: bool) -> Value {
        let q = &promotion.request["payload"];
        json!({
            "operation_id": promotion.operation, "trace_id": promotion.trace, "scope_id": SCOPE,
            "rule": q["rule"], "assessment": q["assessment"], "before": before,
            "restore": promotion.previous, "candidate": promotion.candidate, "fixture_fault": fault
        })
    }

    pub fn promote(
        &self,
        request: &Value,
        inject_fault: bool,
        stop_after_switch: bool,
    ) -> Result<()> {
        let _lock = self.lock()?;
        let promotion = self.promotion(request)?;
        let before = self.read("c01", false)?;
        if before["version"] != *promotion.previous || before["text"] != promotion.check["expected"]
        {
            return Err("precondition: expected a readable baseline".into());
        }
        let intent = Self::intent(&promotion, &before, inject_fault);
        json_record(
            self.dir,
            "promotion-intent.json",
            &format!("{}:intent", promotion.operation),
            "1",
            &intent,
        )?;
        self.switch(promotion.previous, promotion.candidate)?;
        if !stop_after_switch {
            self.finish(&promotion, &intent)?;
        }
        Ok(())
    }

    pub fn recover(dir: &Path) -> Result<Value> {
        let pins = load(&dir.join("inputs.json"))?;
        let block = FixtureBlock { dir, pins: &pins };
        let _lock = block.lock()?;
        let request = load(&dir.join("experiments.promote.request.json"))?;
        let promotion = block.promotion(&request)?;
        let intent = load(&dir.join("promotion-intent.json"))?;
        let fault = intent["fixture_fault"].as_bool().unwrap_or(false);
        let before = json!({"version": promotion.previous, "card_id": "c01", "text": promotion.check["expected"]});
        let mut expected = Self::intent(&promotion, &before, fault);
        if !intent
            .as_object()
            .ok_or("invalid promotion intent")?
            .contains_key("fixture_fault")
        {
            // Older intents have the same binding, with no simulated fault flag.
            expected.as_object_mut().unwrap().remove("fixture_fault");
        }
        if intent != expected {
            return Err("saved intent does not bind to the original promotion".into());
        }
        block.finish(&promotion, &intent)
    }

    fn finish(&self, promotion: &Promotion, intent_body: &Value) -> Result<Value> {
        let q = &promotion.request["payload"];
        let operation = promotion.operation;
        let trace = promotion.trace;
        let a = promotion.previous;
        let b = promotion.candidate;
        let intent = reference(
            &format!("{operation}:intent"),
            "1",
            &fs::read(self.dir.join("promotion-intent.json"))?,
        );
        let receipt_path = self.dir.join("receipt.json");
        match fs::read(&receipt_path) {
            Ok(raw) => return self.finish_result(promotion, &intent, &raw),
            Err(error) if error.kind() == ErrorKind::NotFound => {}
            Err(error) => return Err(error.into()),
        }

        let rollback_path = self.dir.join("rollback-intent.json");
        let mut after_switch = Value::Null;
        let mut after_restore = Value::Null;
        let mut error = None;
        let mut current = Value::Null;
        let mut status = "unknown";
        let active = load(&self.dir.join("active.json"))?;
        let mut rollback_started = false;
        match fs::read(&rollback_path) {
            Ok(bytes) => {
                let saved: Value = serde_json::from_slice(&bytes)?;
                if saved["intent"] != intent || saved["candidate"] != *b || saved["restore"] != *a {
                    return Err("rollback intent mismatch".into());
                }
                after_switch = saved["after_switch"].clone();
                rollback_started = true;
            }
            Err(problem) if problem.kind() == ErrorKind::NotFound => {}
            Err(problem) => return Err(problem.into()),
        }
        if active == *b && !rollback_started {
            match self.read("c01", intent_body["fixture_fault"] == true) {
                Ok(observation) => after_switch = observation,
                Err(problem) => error = Some(problem.to_string()),
            }
            if after_switch["version"] == *b && after_switch["text"] == promotion.check["expected"]
            {
                status = "activated";
                current = b.clone();
            } else {
                json_record(
                    self.dir,
                    "rollback-intent.json",
                    &format!("{operation}:rollback"),
                    "1",
                    &json!({
                        "intent": intent, "candidate": b, "restore": a, "after_switch": after_switch
                    }),
                )?;
                rollback_started = true;
            }
        }
        if rollback_started && (active == *a || active == *b) {
            if active == *b {
                self.switch(b, a)?;
            }
            after_restore = self.read("c01", false)?;
            if after_restore["version"] == *a
                && after_restore["text"] == promotion.check["expected"]
            {
                status = "rolled_back";
                current = a.clone();
            }
        }
        if status == "unknown" && error.is_none() {
            error = Some("active pointer cannot confirm this promotion".to_owned());
        }
        let confirmed_at = if current.is_null() {
            None
        } else {
            Some(utc_now()?)
        };
        json_record(
            self.dir,
            "receipt.json",
            &format!("{operation}:receipt"),
            "1",
            &json!({
                "operation_id": operation, "trace_id": trace, "scope_id": SCOPE, "rule": q["rule"],
                "assessment": q["assessment"], "status": status, "current": current, "confirmed_at": confirmed_at,
                "intent": intent, "before": intent_body["before"], "after_switch": after_switch,
                "after_restore": after_restore, "rollback_started": rollback_started, "error": error
            }),
        )?;
        self.finish_result(promotion, &intent, &fs::read(receipt_path)?)
    }

    fn finish_result(&self, promotion: &Promotion, intent: &Value, raw: &[u8]) -> Result<Value> {
        let q = &promotion.request["payload"];
        let operation = promotion.operation;
        let trace = promotion.trace;
        let saved: Value = serde_json::from_slice(raw)?;
        if saved["operation_id"] != operation
            || saved["trace_id"] != trace
            || saved["scope_id"] != SCOPE
            || saved["intent"] != *intent
            || saved["rule"] != q["rule"]
            || saved["assessment"] != q["assessment"]
        {
            return Err("receipt does not belong to the original promotion".into());
        }
        let status = saved["status"].as_str().ok_or("receipt status missing")?;
        let current = &saved["current"];
        let bound_read = |field: &str, version: &Value| {
            saved[field]["version"] == *version
                && saved[field]["card_id"] == "c01"
                && saved[field]["text"] == promotion.check["expected"]
        };
        let (postcheck_status, rollback_status) = match status {
            "activated"
                if current == promotion.candidate && bound_read("after_switch", current) =>
            {
                ("passed", "not_needed")
            }
            "rolled_back"
                if current == promotion.previous && bound_read("after_restore", current) =>
            {
                ("failed", "restored")
            }
            "unknown" if current.is_null() && saved["rollback_started"] == true => {
                ("failed", "unknown")
            }
            "unknown" if current.is_null() => ("not_run", "not_needed"),
            _ => return Err("receipt contradicts the saved readback".into()),
        };
        let receipt = reference(&format!("{operation}:receipt"), "1", raw);
        let result = envelope(
            "experiments.promote.result",
            operation,
            trace,
            json!({
                "status": status, "scope_id": SCOPE, "rule": q["rule"], "previous": promotion.previous, "candidate": promotion.candidate,
                "current": current, "assessment": q["assessment"], "receipt": receipt,
                "rule_verdict": "pass", "postcheck_status": postcheck_status, "rollback_status": rollback_status,
                "confirmed_at": saved["confirmed_at"], "next": if current.is_null() { "inspect_original" } else { "none" }
            }),
        );
        let file = "experiments.promote.result.json";
        match fs::read(self.dir.join(file)) {
            Ok(existing) if serde_json::from_slice::<Value>(&existing)? == result => {}
            Ok(_) => return Err("saved promotion result conflicts with its receipt".into()),
            Err(error) if error.kind() == ErrorKind::NotFound => {
                json_record(self.dir, file, operation, "1.0.0", &result)?;
            }
            Err(error) => return Err(error.into()),
        }
        Ok(result)
    }
}

fn utc_now() -> Result<String> {
    let seconds = SystemTime::now().duration_since(UNIX_EPOCH)?.as_secs();
    let mut days = seconds / 86_400;
    let mut year = 1970;
    let leap = |year| year % 4 == 0 && (year % 100 != 0 || year % 400 == 0);
    while days >= 365 + u64::from(leap(year)) {
        days -= 365 + u64::from(leap(year));
        year += 1;
    }
    let months = [
        31,
        28 + u64::from(leap(year)),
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
    let mut month = 0;
    while days >= months[month] {
        days -= months[month];
        month += 1;
    }
    let (month, day) = (month + 1, days + 1);
    let (hour, minute, second) = ((seconds / 3600) % 24, (seconds / 60) % 60, seconds % 60);
    Ok(format!(
        "{year:04}-{month:02}-{day:02}T{hour:02}:{minute:02}:{second:02}Z"
    ))
}
