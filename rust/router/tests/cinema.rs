use router_matrix::cinema::*;
use router_matrix::contract::*;
use router_matrix::{engine, fixture};

const V2: &[u8] = include_bytes!("../../memory/fixtures/cinema-v2.md");
const V1: &[u8] = include_bytes!("../../memory/fixtures/cinema-v1.md");

fn input(version: u8) -> Input {
    let bytes = if version == 2 { V2 } else { V1 };
    let facts = Facts {
        schema: "harness-maf-memory/1".into(),
        run_id: "fixture-run".into(),
        trace_id: "trace:fixture-run".into(),
        document: Document {
            project_id: "cinema".into(),
            revision_id: format!("cinema-player-r{version}"),
            version_id: format!("cinema-player-v{version}"),
            logical_path: "projects/cinema/failover.md".into(),
            sha256: sha256(bytes),
            content_bytes: bytes.into(),
        },
    };
    Input {
        schema: REQUEST_SCHEMA.into(),
        run_id: facts.run_id.clone(),
        trace_id: facts.trace_id.clone(),
        facts_sha256: canonical_sha(&facts),
        facts,
        criterion: Criterion {
            goal: "С какого плеера продолжить сеанс при сбое?".into(),
            source_version: format!("cinema-player-v{version}"),
            required_constraints: [
                "use_exact_revision",
                "cite_version_and_line",
                "preserve_player_number",
                "no_external_actions",
            ]
            .into_iter()
            .map(str::to_owned)
            .collect(),
        },
        instruction: None,
    }
}

fn reference(journal: &Journal) -> JournalRef {
    JournalRef {
        path: "router.journal.json".into(),
        sha256: fingerprint(journal),
    }
}

fn rejected(output: &Output, code: &str) {
    assert_eq!(output.readiness.instruction.status, "blocked");
    assert_eq!(output.readiness.instruction.code, code);
    assert_eq!(output.readiness.executor_handoff.status, "blocked");
    assert!(output.target.is_none());
    assert!(!output.execution_authorized && !output.model_invoked);
}

fn accepted_journal(input: &Input) -> (Prepared, Journal) {
    let prepared = prepare(input).unwrap();
    let journal = fixture_journal(&prepared).unwrap();
    (prepared, journal)
}

#[test]
fn route_binds_exact_revision_and_versions_with_workflow_first() {
    for (version, player) in [(1, 2), (2, 3)] {
        let input = input(version);
        let (prepared, journal) = accepted_journal(&input);
        let output = evaluate(&input, &prepared, &journal, reference(&journal), "fixture");
        assert_eq!(output.readiness.instruction.status, "ready");
        assert_eq!(
            output.readiness.executor_handoff.code,
            "instruction_missing"
        );
        assert_eq!(output.origin, "fixture");
        assert_eq!(
            output
                .route
                .iter()
                .map(|step| (step.axis.as_str(), step.choice_version.as_str()))
                .collect::<Vec<_>>(),
            [("workflow", "1"), ("model_id", "1"), ("reasoning", "1")]
        );
        assert_eq!(output.target.unwrap().scope, "local_fixture_only");
        assert!(output
            .source
            .unwrap()
            .excerpt
            .contains(&format!("№ {player}")));
        assert!(!output.execution_authorized && !output.model_invoked);
        assert_eq!(journal.runs[0].events.len(), 3);
    }
}

#[test]
fn source_replacement_does_not_pass_even_with_recalculated_hashes() {
    let mut request = input(2);
    request.facts.document.content_bytes[1] ^= 1;
    request.facts.document.sha256 = sha256(&request.facts.document.content_bytes);
    assert_eq!(prepare(&request).err(), Some("facts_sha_mismatch"));
    request.facts_sha256 = canonical_sha(&request.facts);
    assert_eq!(prepare(&request).err(), Some("source_not_pinned"));
    let mut request = input(1);
    request.criterion.source_version = "cinema-player-v2".into();
    assert_eq!(prepare(&request).err(), Some("source_not_pinned"));
}

#[test]
fn missing_constraint_or_trace_mismatch_blocks_before_routing() {
    let mut request = input(2);
    request.criterion.required_constraints.pop();
    assert_eq!(
        prepare(&request).err(),
        Some("required_constraints_mismatch")
    );
    let mut request = input(2);
    request.facts.trace_id = "trace:other".into();
    request.facts_sha256 = canonical_sha(&request.facts);
    assert_eq!(prepare(&request).err(), Some("facts_identity_mismatch"));
}

#[test]
fn replay_does_not_accept_different_facts_catalog_version_or_required_axes() {
    let request = input(2);
    let (prepared, journal) = accepted_journal(&request);
    let historic = prepare(&input(1)).unwrap();
    rejected(
        &evaluate(
            &input(1),
            &historic,
            &journal,
            reference(&journal),
            "replay",
        ),
        "journal_snapshot_mismatch",
    );

    let mut missing = journal.clone();
    missing.input.required_axes.pop();
    missing.input_sha256 = fingerprint(&missing.input);
    rejected(
        &evaluate(&request, &prepared, &missing, reference(&missing), "replay"),
        "required_axis_missing",
    );

    let mut changed = journal.clone();
    changed.input.axes[1].options[0].version = "2".into();
    changed.input_sha256 = fingerprint(&changed.input);
    rejected(
        &evaluate(&request, &prepared, &changed, reference(&changed), "replay"),
        "journal_snapshot_mismatch",
    );

    let mut route_tamper = journal;
    route_tamper.runs[0].route[1].choice_version = "2".into();
    route_tamper.runs_sha256 = fingerprint(&route_tamper.runs);
    rejected(
        &evaluate(
            &request,
            &prepared,
            &route_tamper,
            reference(&route_tamper),
            "replay",
        ),
        "journal_replay_invalid",
    );
}

#[test]
fn wrong_type_foreign_id_abstention_and_clarification_never_issue_a_target() {
    let cases = [
        (
            Answer::SelectAxis {
                axis_id: "workflow".into(),
                rationale: "Неверный тип.".into(),
            },
            "answer_kind_mismatch",
        ),
        (
            Answer::SelectValue {
                choice_id: "foreign:workflow".into(),
                rationale: "Чужой ID.".into(),
            },
            "choice_id_not_admitted",
        ),
        (
            Answer::Abstain {
                reason: "Мало сведений.".into(),
            },
            "decision_abstained",
        ),
        (
            Answer::Clarify {
                question: "Какую позицию сверить?".into(),
            },
            "decision_clarification_required",
        ),
    ];
    let request = input(2);
    let prepared = prepare(&request).unwrap();
    for (answer, code) in cases {
        let run = engine::run(&prepared.experiment, Mode::Fixed, |req| {
            Ok(fixture::prepared(req, "cinema-local-v1", &answer))
        })
        .unwrap();
        let journal = engine::journal(prepared.experiment.clone(), vec![run]);
        let output = evaluate(&request, &prepared, &journal, reference(&journal), "replay");
        rejected(&output, code);
        assert!(output.decisions.is_some());
    }
}

#[test]
fn workflow_rejects_model_from_other_compatible_pair() {
    let request = input(2);
    let prepared = prepare(&request).unwrap();
    let run = engine::run(&prepared.experiment, Mode::Fixed, |req| {
        let choice = if req.prior_route.is_empty() {
            "fixture:cinema-cite"
        } else {
            "fixture:cinema-review"
        };
        Ok(fixture::prepared(
            req,
            "cinema-local-v1",
            &Answer::SelectValue {
                choice_id: choice.into(),
                rationale: "Проверка пары.".into(),
            },
        ))
    })
    .unwrap();
    let journal = engine::journal(prepared.experiment.clone(), vec![run]);
    let output = evaluate(&request, &prepared, &journal, reference(&journal), "replay");
    rejected(&output, "choice_id_not_admitted");
    assert_eq!(output.route.len(), 1);
}

#[test]
fn forged_live_flag_is_never_admitted() {
    let request = input(2);
    let (prepared, mut journal) = accepted_journal(&request);
    let Attempt::Answer {
        receipt: Some(receipt),
        ..
    } = &mut journal.runs[0].events[0].attempt
    else {
        panic!("fixture receipt missing");
    };
    receipt.origin = Origin::Live;
    journal.runs_sha256 = fingerprint(&journal.runs);
    rejected(
        &evaluate(&request, &prepared, &journal, reference(&journal), "replay"),
        "non_fixture_decision",
    );
}

#[test]
fn only_replayed_and_pinned_instruction_can_pass_local_handoff() {
    let mut request = input(2);
    let (prepared, journal) = accepted_journal(&request);
    let evidence = reference(&journal);
    let initial = evaluate(&request, &prepared, &journal, evidence.clone(), "fixture");
    let instruction = Instruction {
        schema: INSTRUCTION_SCHEMA.into(),
        run_id: request.run_id.clone(),
        trace_id: request.trace_id.clone(),
        facts_sha256: request.facts_sha256.clone(),
        criterion_sha256: initial.criterion_sha256.clone(),
        journal_sha256: evidence.sha256.clone(),
        goal: request.criterion.goal.clone(),
        required_constraints: request.criterion.required_constraints.clone(),
        source: initial.source.unwrap(),
        target: initial.target.unwrap(),
    };
    request.instruction = Some(InstructionPin {
        sha256: canonical_sha(&instruction),
        payload: instruction,
    });
    assert_eq!(
        evaluate(&request, &prepared, &journal, evidence.clone(), "fixture")
            .readiness
            .executor_handoff
            .code,
        "instruction_requires_replay"
    );
    let replayed = evaluate(&request, &prepared, &journal, evidence.clone(), "replay");
    assert_eq!(
        replayed.readiness.executor_handoff.status,
        "ready_local_fixture"
    );
    assert_eq!(
        replayed.verified_instruction_sha256,
        request.instruction.as_ref().map(|pin| pin.sha256.clone())
    );
    assert!(!replayed.execution_authorized);
    let pin = request.instruction.as_mut().unwrap();
    pin.payload.source.excerpt = pin.payload.source.excerpt.replace("№ 3", "№ 9");
    pin.sha256 = canonical_sha(&pin.payload);
    let changed = evaluate(&request, &prepared, &journal, evidence, "replay");
    assert_eq!(changed.readiness.instruction.status, "ready");
    assert_eq!(
        changed.readiness.executor_handoff.code,
        "instruction_binding_mismatch"
    );
    assert!(changed.verified_instruction_sha256.is_none() && !changed.execution_authorized);
}
