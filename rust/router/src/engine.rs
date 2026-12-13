use crate::contract::*;
use std::collections::{BTreeMap, BTreeSet};

fn unique(values: &[String]) -> bool {
    values.iter().all(|value| !value.trim().is_empty())
        && values.iter().collect::<BTreeSet<_>>().len() == values.len()
}

fn has_option(axes: &BTreeMap<&str, &Axis>, axis: &str, choice: &str) -> bool {
    axes.get(axis)
        .is_some_and(|spec| spec.options.iter().any(|option| option.id == choice))
}

pub fn validate(input: &Experiment) -> Result<(), String> {
    if input.schema_version != VERSION || input.kind != EXPERIMENT_KIND {
        return Err("unsupported_experiment_version_or_kind".into());
    }
    if [&input.id, &input.task.id, &input.task.goal]
        .iter()
        .any(|value| value.trim().is_empty())
        || input.task.acceptance.is_empty()
        || input.required_axes.is_empty()
    {
        return Err("missing_experiment_fields".into());
    }
    let axes: BTreeMap<_, _> = input
        .axes
        .iter()
        .map(|axis| (axis.id.as_str(), axis))
        .collect();
    if axes.len() != input.axes.len()
        || !unique(&input.fixed_order)
        || !unique(&input.required_axes)
        || input.fixed_order.len() != axes.len()
        || input
            .fixed_order
            .iter()
            .chain(&input.required_axes)
            .any(|id| !axes.contains_key(id.as_str()))
    {
        return Err("invalid_axis_ids_or_fixed_order".into());
    }
    let mut unresolved: BTreeSet<_> = axes.keys().copied().collect();
    for axis in &input.axes {
        let option_ids = axis
            .options
            .iter()
            .map(|option| option.id.clone())
            .collect::<Vec<_>>();
        if axis.question.trim().is_empty()
            || !unique(&axis.requires)
            || !unique(&option_ids)
            || axis
                .requires
                .iter()
                .any(|id| !axes.contains_key(id.as_str()))
            || axis.options.iter().any(|option| {
                option.version.trim().is_empty()
                    || option.description.trim().is_empty()
                    || option.when.iter().any(|(key, value)| {
                        !axis.requires.contains(key) || !has_option(&axes, key, value)
                    })
            })
        {
            return Err(format!("invalid_axis:{}", axis.id));
        }
    }
    while !unresolved.is_empty() {
        let ready: Vec<_> = unresolved
            .iter()
            .copied()
            .filter(|id| {
                axes[id]
                    .requires
                    .iter()
                    .all(|dependency| !unresolved.contains(dependency.as_str()))
            })
            .collect();
        if ready.is_empty() {
            return Err("cyclic_axis_dependencies".into());
        }
        for axis in ready {
            unresolved.remove(axis);
        }
    }
    let mut pair_axes = BTreeSet::new();
    for rule in &input.compatibility {
        let mut axes_pair = [&rule.first_axis, &rule.second_axis];
        axes_pair.sort();
        if axes_pair[0] == axes_pair[1]
            || !pair_axes.insert(axes_pair)
            || !axes.contains_key(rule.first_axis.as_str())
            || !axes.contains_key(rule.second_axis.as_str())
            || rule.allowed_pairs.is_empty()
            || rule.allowed_pairs.iter().collect::<BTreeSet<_>>().len() != rule.allowed_pairs.len()
            || rule.allowed_pairs.iter().any(|pair| {
                !has_option(&axes, &rule.first_axis, &pair[0])
                    || !has_option(&axes, &rule.second_axis, &pair[1])
            })
        {
            return Err("invalid_compatibility_rule".into());
        }
    }
    let mut cohorts = BTreeSet::new();
    for row in &input.experience {
        let cohort = &row.cohort;
        let total = [
            cohort.accepted_first,
            cohort.accepted_rework,
            cohort.rejected,
            cohort.unknown,
        ]
        .into_iter()
        .map(u64::from)
        .sum::<u64>();
        if !has_option(&axes, &row.axis, &row.option_id)
            || cohort.id.trim().is_empty()
            || !cohorts.insert((&row.axis, &row.option_id, &cohort.id))
            || total != u64::from(cohort.comparable_count)
            || (total > 0 && cohort.evidence.is_empty())
            || cohort
                .when
                .iter()
                .any(|(axis, choice)| axis == &row.axis || !has_option(&axes, axis, choice))
        {
            return Err(format!("invalid_experience:{}", cohort.id));
        }
    }
    Ok(())
}

fn required_closure(input: &Experiment) -> BTreeSet<&str> {
    let mut required = BTreeSet::new();
    let mut pending: Vec<_> = input.required_axes.iter().map(String::as_str).collect();
    while let Some(id) = pending.pop() {
        if required.insert(id) {
            let axis = input
                .axes
                .iter()
                .find(|axis| axis.id == id)
                .expect("validated axis");
            pending.extend(axis.requires.iter().map(String::as_str));
        }
    }
    required
}

fn matches(when: &PriorChoices, selected: &PriorChoices) -> bool {
    when.iter()
        .all(|(axis, choice)| selected.get(axis) == Some(choice))
}

fn compatible(rule: &Compatibility, selected: &PriorChoices) -> bool {
    let first = selected.get(&rule.first_axis);
    let second = selected.get(&rule.second_axis);
    rule.allowed_pairs.iter().any(|[left, right]| {
        first.is_none_or(|choice| choice == left) && second.is_none_or(|choice| choice == right)
    })
}

fn admitted(input: &Experiment, axis: &Axis, selected: &PriorChoices) -> Vec<Candidate> {
    axis.options
        .iter()
        .filter(|option| {
            if !matches(&option.when, selected) {
                return false;
            }
            input.compatibility.iter().all(|rule| {
                let (index, other_axis) = if rule.first_axis == axis.id {
                    (0, &rule.second_axis)
                } else if rule.second_axis == axis.id {
                    (1, &rule.first_axis)
                } else {
                    return true;
                };
                rule.allowed_pairs.iter().any(|pair| {
                    pair[index] == option.id
                        && selected
                            .get(other_axis)
                            .is_none_or(|other| pair[1 - index] == *other)
                })
            })
        })
        .map(|option| Candidate {
            id: option.id.clone(),
            version: option.version.clone(),
            description: option.description.clone(),
            experience: input
                .experience
                .iter()
                .filter(|row| {
                    row.axis == axis.id
                        && row.option_id == option.id
                        && matches(&row.cohort.when, selected)
                })
                .map(|row| row.cohort.clone())
                .collect(),
        })
        .collect()
}

struct Recorder<'a, F> {
    input: &'a Experiment,
    mode: Mode,
    events: Vec<Event>,
    route: Vec<Step>,
    receipt_ids: BTreeSet<String>,
    port: F,
}

impl<F: FnMut(&Request) -> Result<Attempt, String>> Recorder<'_, F> {
    fn decide(&mut self, decision: Decision) -> Result<(Answer, Receipt), Stop> {
        let request = Request {
            schema_version: VERSION.into(),
            kind: "router.matrix.decision.request".into(),
            trace_id: self.input.id.clone(),
            operation_id: format!(
                "{}:{:?}:{}",
                self.input.id,
                self.mode,
                1 + self.events.len()
            ),
            mode: self.mode,
            task: self.input.task.clone(),
            prior_route: self.route.clone(),
            decision,
        };
        let request_sha256 = fingerprint(&request);
        // A decision port records uncertainty as an explicit outcome, with no fallback choice.
        let attempt = (self.port)(&request).unwrap_or_else(|code| Attempt::Unavailable {
            code,
            operation_ref: None,
        });
        let result = check(&request, &request_sha256, &attempt, &mut self.receipt_ids);
        let verdict = match &result {
            Ok((Answer::SelectAxis { axis_id, .. }, _)) => Verdict::AcceptedAxis {
                axis: axis_id.clone(),
            },
            Ok((Answer::SelectValue { choice_id, .. }, _)) => {
                let Decision::SelectValue { axis, .. } = &request.decision else {
                    unreachable!()
                };
                Verdict::AcceptedValue {
                    axis: axis.clone(),
                    choice_id: choice_id.clone(),
                }
            }
            Err(stop) => Verdict::Stopped { stop: stop.clone() },
            _ => unreachable!("terminal answers return a stop"),
        };
        self.events.push(Event {
            request,
            request_sha256,
            attempt,
            verdict,
        });
        result
    }

    fn assemble(&mut self) -> Stop {
        let required = required_closure(self.input);
        let mut selected = PriorChoices::new();
        let axes: BTreeMap<_, _> = self
            .input
            .axes
            .iter()
            .map(|axis| (axis.id.as_str(), axis))
            .collect();
        loop {
            if required.iter().all(|axis| selected.contains_key(*axis)) {
                return if compatible_route(self.input, &self.route) {
                    Stop::Complete
                } else {
                    rejected("route_combination_incompatible")
                };
            }
            let ready: Vec<_> = self
                .input
                .fixed_order
                .iter()
                .filter(|id| {
                    required.contains(id.as_str())
                        && !selected.contains_key(*id)
                        && axes[id.as_str()]
                            .requires
                            .iter()
                            .all(|dependency| selected.contains_key(dependency))
                })
                .map(|id| {
                    (
                        axes[id.as_str()],
                        admitted(self.input, axes[id.as_str()], &selected),
                    )
                })
                .collect();
            let admitted_axes: Vec<_> = ready
                .iter()
                .filter(|(_, options)| !options.is_empty())
                .collect();
            let (axis, options, axis_source) = match admitted_axes.as_slice() {
                [] => {
                    return Stop::Blocked {
                        axes_without_options: ready
                            .iter()
                            .map(|(axis, _)| axis.id.clone())
                            .collect(),
                    }
                }
                [(axis, options)] if self.mode == Mode::Adaptive => {
                    (*axis, options, AxisSource::OnlyReadyAxis)
                }
                [(axis, options), ..] if self.mode == Mode::Fixed => {
                    (*axis, options, AxisSource::FixedOrder)
                }
                several => {
                    let decision = Decision::SelectAxis {
                        axes: several
                            .iter()
                            .map(|(axis, options)| ReadyAxis {
                                id: axis.id.clone(),
                                question: axis.question.clone(),
                                admitted_value_count: options.len(),
                            })
                            .collect(),
                    };
                    let (answer, receipt) = match self.decide(decision) {
                        Ok(result) => result,
                        Err(stop) => return stop,
                    };
                    let Answer::SelectAxis { axis_id, .. } = answer else {
                        unreachable!()
                    };
                    let (axis, options) = several
                        .iter()
                        .find(|(axis, _)| axis.id == axis_id)
                        .expect("validated ready axis");
                    (
                        *axis,
                        options,
                        AxisSource::Model {
                            receipt_id: receipt.id,
                        },
                    )
                }
            };
            let decision = Decision::SelectValue {
                axis: axis.id.clone(),
                question: axis.question.clone(),
                options: options.clone(),
            };
            let (answer, receipt) = match self.decide(decision) {
                Ok(result) => result,
                Err(stop) => return stop,
            };
            let Answer::SelectValue {
                choice_id,
                rationale,
            } = answer
            else {
                unreachable!()
            };
            let candidate = options
                .iter()
                .find(|option| option.id == choice_id)
                .expect("validated option");
            let event = self.events.last().expect("decision is recorded");
            selected.insert(axis.id.clone(), choice_id.clone());
            self.route.push(Step {
                axis: axis.id.clone(),
                choice_id,
                choice_version: candidate.version.clone(),
                axis_source,
                operation_id: event.request.operation_id.clone(),
                receipt_id: receipt.id,
                request_sha256: event.request_sha256.clone(),
                rationale,
            });
        }
    }
}

// Recheck versioned choices, directed dependencies and every pair against the final combination.
fn compatible_route(input: &Experiment, route: &[Step]) -> bool {
    let mut selected = PriorChoices::new();
    for step in route {
        let Some(axis) = input.axes.iter().find(|axis| axis.id == step.axis) else {
            return false;
        };
        if selected.contains_key(&step.axis)
            || axis.requires.iter().any(|id| !selected.contains_key(id))
            || !axis.options.iter().any(|option| {
                option.id == step.choice_id
                    && option.version == step.choice_version
                    && matches(&option.when, &selected)
            })
        {
            return false;
        }
        selected.insert(step.axis.clone(), step.choice_id.clone());
    }
    input
        .compatibility
        .iter()
        .all(|rule| compatible(rule, &selected))
}

fn rejected(code: &str) -> Stop {
    Stop::Rejected { code: code.into() }
}

fn check(
    request: &Request,
    digest: &str,
    attempt: &Attempt,
    used: &mut BTreeSet<String>,
) -> Result<(Answer, Receipt), Stop> {
    let Attempt::Answer {
        raw_answer,
        receipt,
    } = attempt
    else {
        let Attempt::Unavailable {
            code,
            operation_ref,
        } = attempt
        else {
            unreachable!()
        };
        return Err(Stop::Unavailable {
            code: code.clone(),
            operation_ref: operation_ref.clone(),
        });
    };
    let answer =
        serde_json::from_str::<Answer>(raw_answer).map_err(|_| rejected("invalid_answer_type"))?;
    let receipt = receipt
        .as_ref()
        .ok_or_else(|| rejected("missing_receipt"))?;
    if [&receipt.id, &receipt.model_id, &receipt.source]
        .iter()
        .any(|s| s.trim().is_empty())
        || receipt.request_sha256 != digest
        || receipt.answer_sha256 != sha256(raw_answer.as_bytes())
    {
        return Err(rejected("receipt_binding_mismatch"));
    }
    if !used.insert(receipt.id.clone()) {
        return Err(rejected("duplicate_receipt"));
    }
    let rationale = match (&request.decision, &answer) {
        (_, Answer::Abstain { reason }) if !reason.trim().is_empty() => {
            return Err(Stop::Abstain {
                reason: reason.clone(),
            });
        }
        (_, Answer::Clarify { question }) if !question.trim().is_empty() => {
            return Err(Stop::Clarify {
                question: question.clone(),
            });
        }
        (_, Answer::Abstain { .. } | Answer::Clarify { .. }) => {
            return Err(rejected("missing_rationale"))
        }
        (Decision::SelectAxis { axes }, Answer::SelectAxis { axis_id, rationale }) => {
            if !axes.iter().any(|axis| axis.id == *axis_id) {
                return Err(rejected("axis_not_ready"));
            }
            rationale
        }
        (
            Decision::SelectValue { options, .. },
            Answer::SelectValue {
                choice_id,
                rationale,
            },
        ) => {
            if !options.iter().any(|option| option.id == *choice_id) {
                return Err(rejected("choice_id_not_admitted"));
            }
            rationale
        }
        _ => return Err(rejected("answer_kind_mismatch")),
    };
    if rationale.trim().is_empty() {
        return Err(rejected("missing_rationale"));
    }
    Ok((answer, receipt.clone()))
}

pub fn run(
    input: &Experiment,
    mode: Mode,
    port: impl FnMut(&Request) -> Result<Attempt, String>,
) -> Result<Run, String> {
    validate(input)?;
    let mut recorder = Recorder {
        input,
        mode,
        events: vec![],
        route: vec![],
        receipt_ids: BTreeSet::new(),
        port,
    };
    let stop = recorder.assemble();
    let missing_required_axes: Vec<_> = input
        .required_axes
        .iter()
        .filter(|id| !recorder.route.iter().any(|step| step.axis == **id))
        .cloned()
        .collect();
    let compatibility_gate = if !compatible_route(input, &recorder.route) {
        CompatibilityGate::Failed
    } else if stop == Stop::Complete {
        CompatibilityGate::Passed
    } else {
        CompatibilityGate::Pending
    };
    Ok(Run {
        mode,
        events: recorder.events,
        route: recorder.route,
        stop,
        missing_required_axes,
        compatibility_gate,
    })
}

pub fn journal(input: Experiment, runs: Vec<Run>) -> Journal {
    Journal {
        schema_version: VERSION.into(),
        kind: JOURNAL_KIND.into(),
        input_sha256: fingerprint(&input),
        runs_sha256: fingerprint(&runs),
        input,
        runs,
    }
}

pub fn replay(journal: &Journal) -> Result<(), String> {
    if journal.kind != JOURNAL_KIND || journal.schema_version != VERSION {
        return Err("unsupported_journal_version_or_kind".into());
    }
    if journal.input_sha256 != fingerprint(&journal.input)
        || journal.runs_sha256 != fingerprint(&journal.runs)
    {
        return Err("journal_digest_mismatch".into());
    }
    if journal.runs.is_empty() {
        return Err("journal_has_no_runs".into());
    }
    for saved in &journal.runs {
        let mut events = saved.events.iter();
        let rebuilt = run(&journal.input, saved.mode, |request| {
            let event = events.next().ok_or("replay_missing_event")?;
            if request != &event.request || fingerprint(request) != event.request_sha256 {
                return Err("replay_request_changed".into());
            }
            Ok(event.attempt.clone())
        })?;
        if &rebuilt != saved || events.next().is_some() {
            return Err(format!("replay_history_mismatch:{:?}", saved.mode));
        }
    }
    Ok(())
}
