use router_matrix::contract::*;
use router_matrix::engine;
use router_matrix::fixture::{prepared, Fixtures};

fn input() -> Experiment {
    serde_json::from_str(include_str!("../examples/drawing.json")).unwrap()
}

fn fixtures() -> Fixtures {
    serde_json::from_str(include_str!("../examples/decisions.json")).unwrap()
}

fn options(event: &Event) -> Vec<&Candidate> {
    let Decision::SelectValue { options, .. } = &event.request.decision else {
        panic!("expected value request")
    };
    options.iter().collect()
}

fn select(id: &str) -> Answer {
    Answer::SelectValue {
        choice_id: id.into(),
        rationale: "Контрольный ответ.".into(),
    }
}

#[test]
fn same_input_filters_options_both_ways_and_replays() {
    let model = fixtures();
    let input = input();
    let fixed = engine::run(&input, Mode::Fixed, |request| model.call(request)).unwrap();
    let adaptive = engine::run(&input, Mode::Adaptive, |request| model.call(request)).unwrap();
    assert!(matches!(fixed.stop, Stop::Clarify { .. }));
    assert_eq!(fixed.compatibility_gate, CompatibilityGate::Pending);
    assert_eq!(fixed.route.len(), 2);
    assert_eq!(fixed.events.len(), 3);
    assert_eq!(options(&fixed.events[2]).len(), 1);
    assert_eq!(options(&fixed.events[2])[0].id, "read_and_cite");
    assert_eq!(
        options(&fixed.events[2])[0].experience[0].comparable_count,
        2
    );
    assert_eq!(adaptive.stop, Stop::Complete);
    assert_eq!(adaptive.compatibility_gate, CompatibilityGate::Passed);
    assert_eq!(adaptive.events.len(), 4);
    assert_eq!(adaptive.route.len(), 3);
    assert_eq!(adaptive.route[0].choice_id, "crosscheck_image_and_cite");
    assert_eq!(options(&adaptive.events[2]).len(), 1);
    assert_eq!(options(&adaptive.events[2])[0].id, "fixture-model-vision");
    assert_eq!(
        options(&adaptive.events[3])[0].experience[0].comparable_count,
        3
    );
    assert_eq!(adaptive.events[3].request.prior_route, adaptive.route[..2]);
    assert!(adaptive.missing_required_axes.is_empty());
    engine::replay(&engine::journal(input, vec![fixed, adaptive])).unwrap();
}

#[test]
fn fixed_workflow_first_is_a_control() {
    let mut input = input();
    input.fixed_order.rotate_right(1);
    let model = fixtures();
    let fixed = engine::run(&input, Mode::Fixed, |request| model.call(request)).unwrap();
    assert_eq!(fixed.stop, Stop::Complete);
    assert_eq!(fixed.compatibility_gate, CompatibilityGate::Passed);
    assert_eq!(fixed.events.len(), 3);
    assert_eq!(fixed.route[0].axis, "workflow");
}

#[test]
fn valid_answer_adds_one_step_and_unavailability_holds_it() {
    let run = engine::run(&input(), Mode::Fixed, |request| {
        if request.prior_route.is_empty() {
            Ok(prepared(request, "first", &select("fixture-model-vision")))
        } else {
            Ok(Attempt::Unavailable {
                code: "transport_unknown".into(),
                operation_ref: Some("original:1".into()),
            })
        }
    })
    .unwrap();
    let first = &run.events[0];
    let Attempt::Answer {
        receipt: Some(receipt),
        ..
    } = &first.attempt
    else {
        panic!("missing receipt")
    };
    assert_eq!(run.route.len(), 1);
    assert_eq!(run.route[0].receipt_id, receipt.id);
    assert_eq!(run.route[0].request_sha256, first.request_sha256);
    assert_eq!(run.events[1].request.prior_route, run.route);
    assert_eq!(
        run.stop,
        Stop::Unavailable {
            code: "transport_unknown".into(),
            operation_ref: Some("original:1".into())
        }
    );
    engine::replay(&engine::journal(input(), vec![run])).unwrap();
}

fn rejected_first(expected: &str, call: impl FnMut(&Request) -> Result<Attempt, String>) {
    let input = input();
    let run = engine::run(&input, Mode::Fixed, call).unwrap();
    assert_eq!(
        run.stop,
        Stop::Rejected {
            code: expected.into()
        }
    );
    assert!(run.route.is_empty());
    assert_eq!(run.events.len(), 1);
    engine::replay(&engine::journal(input, vec![run])).unwrap();
}

#[test]
fn rejection_of_value_from_another_axis() {
    rejected_first("choice_id_not_admitted", |request| {
        Ok(prepared(request, "foreign", &select("medium")))
    });
}

#[test]
fn rejection_of_response_for_another_decision_kind() {
    rejected_first("answer_kind_mismatch", |request| {
        Ok(prepared(
            request,
            "type",
            &Answer::SelectAxis {
                axis_id: "model_id".into(),
                rationale: "Учебный ответ.".into(),
            },
        ))
    });
}

#[test]
fn rejection_of_response_without_receipt() {
    rejected_first("missing_receipt", |_| {
        Ok(Attempt::Answer {
            raw_answer: serde_json::to_string(&select("fixture-model-vision")).unwrap(),
            receipt: None,
        })
    });
}

#[test]
fn rejection_of_receipt_pinned_to_different_request() {
    rejected_first("receipt_binding_mismatch", |request| {
        let mut other_request = request.clone();
        other_request.task.goal.push_str(" Изменено.");
        Ok(prepared(
            &other_request,
            "binding",
            &select("fixture-model-vision"),
        ))
    });
}

#[test]
fn rejection_of_valid_json_with_extra_or_duplicate_fields() {
    for raw in [
        r#"{"kind":"select_value","choice_id":"fixture-model-vision","rationale":"x","extra":true}"#,
        r#"{"kind":"select_value","choice_id":"fixture-model-vision","choice_id":"fixture-model-text","rationale":"x"}"#,
    ] {
        rejected_first("invalid_answer_type", |_| {
            Ok(Attempt::Answer {
                raw_answer: raw.into(),
                receipt: None,
            })
        });
    }
}

#[test]
fn blocked_reasoning_is_not_offered() {
    let run = engine::run(&input(), Mode::Adaptive, |request| {
        let Decision::SelectAxis { axes } = &request.decision else {
            panic!("expected axis request")
        };
        assert!(!axes.iter().any(|axis| axis.id == "reasoning"));
        Ok(prepared(
            request,
            "blocked-axis",
            &Answer::SelectAxis {
                axis_id: "reasoning".into(),
                rationale: "Учебный ответ.".into(),
            },
        ))
    })
    .unwrap();
    assert_eq!(
        run.stop,
        Stop::Rejected {
            code: "axis_not_ready".into()
        }
    );
    assert!(run.route.is_empty());
}

#[test]
fn abstention_preserves_previous_steps() {
    let run = engine::run(&input(), Mode::Fixed, |request| {
        let answer = if request.prior_route.is_empty() {
            select("fixture-model-vision")
        } else {
            Answer::Abstain {
                reason: "Недостаточно сведений.".into(),
            }
        };
        Ok(prepared(request, "abstain", &answer))
    })
    .unwrap();
    assert!(matches!(run.stop, Stop::Abstain { .. }));
    assert_eq!(run.route.len(), 1);
    assert_eq!(run.events.len(), 2);
}

#[test]
fn no_options_returns_blocked_and_no_call_for_empty_axis() {
    let mut input = input();
    input.required_axes = vec!["reasoning".into()];
    input.axes[1].options.remove(0);
    let run = engine::run(&input, Mode::Fixed, |request| {
        assert!(request.prior_route.is_empty());
        Ok(prepared(request, "blocked", &select("fixture-model-text")))
    })
    .unwrap();
    assert_eq!(
        run.stop,
        Stop::Blocked {
            axes_without_options: vec!["reasoning".into()]
        }
    );
    assert_eq!(run.events.len(), 1);
}

#[test]
fn changed_history_fails_even_if_outer_hash_is_recalculated() {
    let input = input();
    let mut run = engine::run(&input, Mode::Adaptive, |request| fixtures().call(request)).unwrap();
    run.route[1].choice_id = "fixture-model-text".into();
    assert!(engine::replay(&engine::journal(input, vec![run])).is_err());
}

#[test]
fn invalid_inputs_stop_before_decision_requests() {
    let mut input = input();
    input.axes[0].requires = vec!["reasoning".into()];
    assert_eq!(
        engine::run(&input, Mode::Fixed, |_| panic!("no decision expected")).unwrap_err(),
        "cyclic_axis_dependencies"
    );
    input.schema_version = "2.0.0".into();
    assert_eq!(
        engine::run(&input, Mode::Fixed, |_| panic!("no decision expected")).unwrap_err(),
        "unsupported_experiment_version_or_kind"
    );
}
