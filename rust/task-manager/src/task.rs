use serde::{Deserialize, Serialize};

const TASK_ID: &str = "Т-01";
const JOURNAL_SCHEMA: &str = "task-journal/1";

#[derive(Clone, Copy, PartialEq, Eq, Deserialize, Serialize)]
#[serde(rename_all = "lowercase")]
enum Action {
    Issue,
    Revise,
    Accept,
}

#[derive(Deserialize, Serialize, PartialEq, Eq)]
#[serde(rename_all = "camelCase", deny_unknown_fields)]
pub struct Command {
    schema: String,
    task_id: String,
    operation_id: String,
    action: Action,
    target_version: Option<u32>,
    label: Option<String>,
    feedback: Option<String>,
}

#[derive(Clone, Deserialize, Serialize)]
struct Version {
    number: u32,
    label: String,
    url: String,
    feedback: Option<String>,
}

#[derive(Clone, Deserialize, Serialize)]
struct Operation {
    id: String,
    action: Action,
    version: u32,
}

#[derive(Deserialize, Serialize)]
struct Event {
    command: Command,
    operation: Operation,
}

#[derive(Deserialize, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Journal {
    schema: String,
    versions: Vec<Version>,
    accepted_version: Option<u32>,
    events: Vec<Event>,
}

impl Default for Journal {
    fn default() -> Self {
        Self {
            schema: JOURNAL_SCHEMA.into(),
            versions: Vec::new(),
            accepted_version: None,
            events: Vec::new(),
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Card {
    schema: &'static str,
    id: &'static str,
    title: &'static str,
    executor: &'static str,
    #[serde(flatten)]
    state: CardState,
    versions: Vec<Version>,
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct CardState {
    status: &'static str,
    step: &'static str,
    waiting: Option<&'static str>,
    actions: &'static [Action],
    accepted_version: Option<u32>,
}

impl CardState {
    fn new(has_version: bool, accepted_version: Option<u32>) -> Self {
        let (status, step, waiting, actions): (_, _, _, &[_]) = if accepted_version.is_some() {
            ("accepted", "Владелец принял результат", None, &[])
        } else if !has_version {
            ("draft", "Задача готова к выдаче", None, &[Action::Issue])
        } else {
            (
                "review",
                "Исполнитель вернул превью",
                Some("На проверке у владельца"),
                &[Action::Revise, Action::Accept],
            )
        };
        Self {
            status,
            step,
            waiting,
            actions,
            accepted_version,
        }
    }
}

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct CardChange<'a> {
    operation: &'a Operation,
    target_version: Option<u32>,
    #[serde(skip_serializing_if = "Option::is_none")]
    label: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    feedback: Option<&'a str>,
    #[serde(skip_serializing_if = "Option::is_none")]
    state: Option<CardState>,
}

#[derive(Serialize)]
pub struct Reply {
    card: Card,
    pub replayed: bool,
    operation: Operation,
}

#[derive(Serialize)]
pub struct Rejection {
    status: u16,
    error: &'static str,
}

impl Rejection {
    fn invalid(error: &'static str) -> Self {
        Self { status: 400, error }
    }

    fn conflict(error: &'static str) -> Self {
        Self { status: 409, error }
    }
}

impl Command {
    fn validate(&self) -> Result<(), Rejection> {
        if self.schema != "task-command/1" || self.task_id != TASK_ID {
            return Err(Rejection::invalid("Неизвестный формат или ID задачи"));
        }
        if self.operation_id.is_empty()
            || self.operation_id.len() > 96
            || !self
                .operation_id
                .bytes()
                .all(|b| b.is_ascii_alphanumeric() || b == b'-')
        {
            return Err(Rejection::invalid("Некорректный ID операции"));
        }
        let has_label = self.label.as_deref().is_some_and(|label| {
            !label.trim().is_empty()
                && label.chars().count() <= 80
                && !label.chars().any(char::is_control)
        });
        let has_feedback = self
            .feedback
            .as_deref()
            .is_some_and(|feedback| !feedback.trim().is_empty() && feedback.chars().count() <= 400);
        let valid_shape = match self.action {
            Action::Issue => has_label && self.target_version.is_none() && self.feedback.is_none(),
            Action::Revise => has_label && has_feedback && self.target_version.is_some(),
            Action::Accept => {
                self.target_version.is_some() && self.label.is_none() && self.feedback.is_none()
            }
        };
        if !valid_shape {
            return Err(Rejection::invalid(
                "Проверьте версию, надпись (до 80 знаков) и правку (до 400 знаков)",
            ));
        }
        Ok(())
    }
}

// The local executor renders the label explicitly entered in the command.
// Its result is part of the same commit as the command receipt.
fn execute(number: u32, label: &str) -> Version {
    Version {
        number,
        label: label.trim().into(),
        url: format!("/artifacts/v{number}"),
        feedback: None,
    }
}

impl Journal {
    pub fn validate_schema(&self) -> Result<(), &'static str> {
        if self.schema != JOURNAL_SCHEMA {
            return Err("unsupported journal schema");
        }
        Ok(())
    }

    pub fn card(&self) -> Card {
        Card {
            schema: "task-card/1",
            id: TASK_ID,
            title: "Подготовить табличку для лотка",
            executor: "Локальный тестовый исполнитель",
            state: CardState::new(!self.versions.is_empty(), self.accepted_version),
            versions: self.versions.clone(),
        }
    }

    pub fn sync_state(&self) -> serde_json::Value {
        let changes: Vec<_> = self
            .events
            .iter()
            .map(|event| {
                let state = match event.operation.action {
                    Action::Issue => Some(CardState::new(true, None)),
                    Action::Revise => None,
                    Action::Accept => Some(CardState::new(true, Some(event.operation.version))),
                };
                CardChange {
                    operation: &event.operation,
                    target_version: event.command.target_version,
                    label: event.command.label.as_deref().map(str::trim),
                    feedback: event.command.feedback.as_deref(),
                    state,
                }
            })
            .collect();
        serde_json::json!({ "card": self.card(), "changes": changes })
    }

    pub fn apply(&mut self, command: Command) -> Result<Reply, Rejection> {
        command.validate()?;
        if let Some(event) = self
            .events
            .iter()
            .find(|event| event.operation.id == command.operation_id)
        {
            if event.command != command {
                return Err(Rejection::conflict("ID операции занят другой командой"));
            }
            return Ok(Reply {
                card: self.card(),
                replayed: true,
                operation: event.operation.clone(),
            });
        }
        if self.accepted_version.is_some() {
            return Err(Rejection::conflict("Результат уже принят"));
        }
        let latest = self.versions.last().map(|version| version.number);
        let version = match command.action {
            Action::Issue if latest.is_none() => {
                self.versions
                    .push(execute(1, command.label.as_deref().unwrap()));
                1
            }
            Action::Issue => return Err(Rejection::conflict("Задача уже выдана")),
            _ if latest.is_none() || latest != command.target_version => {
                return Err(Rejection::conflict(
                    "Команда должна указывать текущую версию",
                ));
            }
            Action::Revise => {
                let number = latest.unwrap() + 1;
                self.versions
                    .last_mut()
                    .unwrap()
                    .feedback
                    .clone_from(&command.feedback);
                self.versions
                    .push(execute(number, command.label.as_deref().unwrap()));
                number
            }
            Action::Accept => {
                self.accepted_version = latest;
                latest.unwrap()
            }
        };
        let operation = Operation {
            id: command.operation_id.clone(),
            action: command.action,
            version,
        };
        self.events.push(Event {
            command,
            operation: operation.clone(),
        });
        Ok(Reply {
            card: self.card(),
            replayed: false,
            operation,
        })
    }
}
