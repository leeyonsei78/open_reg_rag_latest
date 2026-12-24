"""Unit tests for the deterministic scorer, version graph and verifier."""
from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from src.dataset import load_dataset, validate_dataset
from src.parsing import parse_model_answer
from src.rule_baseline import RuleBaseline
from src.schemas import (
    Citation,
    GoldAnswer,
    ModelAnswer,
    ProgressItem,
    Provision,
    QAPair,
    RetrievalRecord,
)
from src.scorer import aggregate, normalize_slot_value, score_prediction
from src.verifier import (
    build_verify_context,
    enforce_policy,
    naive_date_filter_provisions,
    prefilter_candidates,
    value_grounded,
    verify_prediction,
)
from src.version_graph import VersionGraph

ROOT = Path(__file__).resolve().parent.parent
DS = load_dataset(ROOT / "data" / "samples")
GRAPH = VersionGraph(DS.versions, DS.provisions)
QA = {q.qa_id: q for q in DS.qas}
SNAP = "2026-12-25"


def c(version_id: str, key: str) -> Citation:
    return Citation(version_id=version_id, provision_id=f"{version_id}#{key}")


def pred(**kw) -> ModelAnswer:
    base = dict(
        answer="x", citations=[], slots={}, conflict=False, conflict_detail=[], abstain=False,
        violation=None, confidence=None,
    )
    base.update(kw)
    return ModelAnswer(**base)


# ---------------------------------------------------------------------------
# Slot normalisation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw,stype,expected",
    [
        ("48시간", "number", "48"),
        ("24.0", "number", "24"),
        ("1,000", "number", "1000"),
        ("2026년 9월 11일", "date", "2026-09-11"),
        ("2026.09.11", "date", "2026-09-11"),
        ("예", "yesno", "yes"),
        ("No", "yesno", "no"),
        ("제 10 조", "text", "제10조"),
        ("Govern", "text", "govern"),
    ],
)
def test_slot_normalisation(raw, stype, expected):
    assert normalize_slot_value(raw, stype) == expected


# ---------------------------------------------------------------------------
# Version graph & prefilter
# ---------------------------------------------------------------------------


def test_version_graph_windows_half_open():
    vid = "SAMPLE-KR-LAW@v2.0"
    assert not GRAPH.in_force(vid, "2024-12-31")
    assert GRAPH.in_force(vid, "2025-01-01")
    assert GRAPH.in_force(vid, "2026-09-30")
    assert not GRAPH.in_force(vid, "2026-10-01")  # effective_to exclusive
    assert GRAPH.in_force("SAMPLE-KR-LAW@v3.0", "2026-10-01")


def test_valid_versions_with_event_date_transition():
    # KO-S05: ref 2026-11-01, event 2026-09-15 → both v3 (ref) and v2 (event) are citable
    qa = QA["KO-S05"]
    valid = GRAPH.valid_version_ids("2026-11-01", qa.event_date)
    assert "SAMPLE-KR-LAW@v3.0" in valid
    assert "SAMPLE-KR-LAW@v2.0" in valid
    assert "SAMPLE-KR-LAW@v1.0" not in valid


def test_valid_versions_as_of_before_enactment_is_empty_for_law():
    valid = GRAPH.valid_version_ids("2019-01-01")
    assert not any(v.startswith("SAMPLE-KR") for v in valid)


def test_prefilter_keeps_only_in_force_versions():
    qa = QA["KO-S02"]  # latest
    cands = prefilter_candidates(GRAPH, qa, SNAP)
    versions = {c_.provision.version_id for c_ in cands}
    assert "SAMPLE-KR-LAW@v3.0" in versions
    assert "SAMPLE-KR-LAW@v2.0" not in versions
    assert "SAMPLE-KR-LAW@v1.0" not in versions
    assert all(c_.role == "retrieved" for c_ in cands)


def test_prefilter_conflict_adds_comparison_role():
    qa = QA["KO-S04"]
    cands = prefilter_candidates(GRAPH, qa, SNAP)
    roles = {c_.role for c_ in cands}
    assert "retrieved" in roles and "comparison" in roles
    # comparison chunks (older versions) are not counted as retrieval drift
    retro = [
        RetrievalRecord(provision_id=c_.provision.provision_id, version_id=c_.provision.version_id,
                        role=c_.role, in_force=c_.provision.version_id in GRAPH.valid_version_ids(SNAP), rank=i + 1)
        for i, c_ in enumerate(cands[:5])
    ]
    score = score_prediction(qa, gold_pred(qa), retrieved=retro, retrieval_enabled=True)
    assert score.retrieval_drift_rate == 0.0


def test_prefilter_abstain_case_returns_nothing():
    qa = QA["KO-S06"]
    assert prefilter_candidates(GRAPH, qa, "2019-01-01") == []


def test_naive_date_filter_leaks_old_and_future():
    latest = naive_date_filter_provisions(GRAPH, QA["KO-S02"], SNAP)
    vids = {p.version_id for p in latest}
    assert "SAMPLE-KR-LAW@v1.0" in vids  # old version leaks at the latest date
    asof = naive_date_filter_provisions(GRAPH, QA["KO-S03"], "2025-06-01")
    assert "SAMPLE-KR-LAW@v3.0" not in {p.version_id for p in asof}  # future filtered
    assert "SAMPLE-KR-LAW@v1.0" in {p.version_id for p in asof}  # superseded old version also leaks


# ---------------------------------------------------------------------------
# Verifier
# ---------------------------------------------------------------------------


def gold_pred(qa: QAPair) -> ModelAnswer:
    return ModelAnswer(
        answer=qa.gold.answer,
        citations=list(qa.gold.citations),
        slots=dict(qa.gold.required_slots),
        conflict=qa.gold.conflict_expected,
        conflict_detail=list(qa.gold.conflict_pair or []),
        abstain=qa.gold.abstain_expected,
        violation=qa.gold.violation_expected,
    )


def test_verifier_accepts_gold_answer_ko_s02():
    qa = QA["KO-S02"]
    ctx = build_verify_context(GRAPH, qa, SNAP)
    assert verify_prediction(gold_pred(qa), ctx) == []


def test_verifier_flags_out_of_window_and_unknown_citation():
    qa = QA["KO-S02"]
    ctx = build_verify_context(GRAPH, qa, SNAP)
    stale = pred(citations=[c("SAMPLE-KR-LAW@v1.0", "Art.3(1)")], slots={"deadline_hours": "48"})
    assert "OUT_OF_WINDOW_CITATION" in verify_prediction(stale, ctx)
    unknown = pred(citations=[Citation(version_id="SAMPLE-KR-LAW@v3.0", provision_id="NOPE#1")])
    assert "UNKNOWN_CITATION" in verify_prediction(unknown, ctx)


def test_verifier_flags_as_of_superseded_retroactive_citation():
    qa = QA["KO-S03"]  # as_of 2025-06-01 → v2 only
    ctx = build_verify_context(GRAPH, qa, "2025-06-01")
    retro = pred(citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")], slots={"deadline_hours": "24"})
    assert "OUT_OF_WINDOW_CITATION" in verify_prediction(retro, ctx)


def test_verifier_flags_ungrounded_slot():
    qa = QA["KO-S02"]
    ctx = build_verify_context(GRAPH, qa, SNAP)
    bad = pred(citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")], slots={"deadline_hours": "99"})
    assert "UNGROUNDED_SLOT" in verify_prediction(bad, ctx)
    assert value_grounded("48시간", "number", "…48시간 이내에…")


def test_verifier_flags_conflict_pair_and_abstain_rules():
    qa = QA["KO-S04"]
    ctx = build_verify_context(GRAPH, qa, SNAP)
    only_one = pred(citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")], conflict=True,
                    conflict_detail=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")])
    assert "MISSING_CONFLICT_PAIR" in verify_prediction(only_one, ctx)
    abst = pred(abstain=True, citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")])
    assert "ABSTAIN_WITH_CITATIONS" in verify_prediction(abst, ctx)
    empty = pred()
    assert "MISSING_CITATION" in verify_prediction(empty, ctx)


def test_verifier_no_evidence_answered():
    qa = QA["KO-S06"]  # abstain expected, no evidence
    ctx = build_verify_context(GRAPH, qa, "2019-01-01")
    cands = prefilter_candidates(GRAPH, qa, "2019-01-01")
    answered = pred(answer="72시간", citations=[c("SAMPLE-KR-LAW@v1.0", "Art.3(1)")])
    viols = verify_prediction(answered, ctx, evidence=cands)
    assert "NO_EVIDENCE_ANSWERED" in viols
    assert verify_prediction(gold_pred(qa), ctx, evidence=cands) == []


def test_enforce_policy_strips_stale_and_abstains_when_nothing_left():
    qa = QA["KO-S02"]
    ctx = build_verify_context(GRAPH, qa, SNAP)
    stale = pred(answer="72시간", citations=[c("SAMPLE-KR-LAW@v1.0", "Art.3(1)")], slots={"deadline_hours": "72"})
    new_pred, remaining, ver_abs = enforce_policy(stale, ctx)
    assert new_pred.abstain is True
    assert new_pred.citations == []
    assert new_pred.slots == {}
    assert ver_abs is True
    assert remaining == []


def test_enforce_policy_keeps_valid_citation():
    qa = QA["KO-S04"]
    ctx = build_verify_context(GRAPH, qa, SNAP)
    p = pred(
        answer="모순",
        citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)"), c("SAMPLE-KR-LAW@v1.0", "Art.3(1)")],
        conflict=True,
        conflict_detail=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)"), c("SAMPLE-KR-LAW@v1.0", "Art.3(1)")],
        slots={"upper_hours": "48", "lower_hours": "72"},
    )
    new_pred, remaining, ver_abs = enforce_policy(p, ctx)
    # v1.0 is not valid at latest and not in the comparison set path here → stripped; pair < 2 → conflict withdrawn
    assert new_pred.conflict is False
    assert new_pred.conflict_detail == []
    assert [x.provision_id for x in new_pred.citations] == ["SAMPLE-KR-LAW@v3.0#Art.3(1)"]
    assert ver_abs is False
    assert "UNGROUNDED_SLOT" in remaining  # lower_hours=72 no longer grounded in the remaining citation


# ---------------------------------------------------------------------------
# Scorer
# ---------------------------------------------------------------------------


def test_score_exact_gold():
    qa = QA["KO-S02"]
    s = score_prediction(qa, gold_pred(qa), retrieved=None, retrieval_enabled=True)
    assert s.schema_invalid is False
    assert s.citation_em is True
    assert s.generation_drift is False
    assert s.slot_value_em is True
    assert s.error_tags == []


def test_score_stale_law_error_tag():
    qa = QA["KO-S02"]  # latest query answered with v1 → stale-law
    p = pred(answer="72시간", citations=[c("SAMPLE-KR-LAW@v1.0", "Art.3(1)")], slots={"deadline_hours": "72"})
    s = score_prediction(qa, p)
    assert s.generation_drift is True
    assert s.citation_em is False
    assert "version_drift_citation" in s.error_tags
    assert "stale_law_error" in s.error_tags
    assert "slot_value_mismatch" in s.error_tags


def test_score_retroactive_law_error_tag():
    qa = QA["KO-S03"]  # as_of 2025-06-01 → v2; answering with v3 is retroactive
    p = pred(answer="48시간", citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")], slots={"deadline_hours": "48"})
    s = score_prediction(qa, p)
    assert s.generation_drift is True
    assert "retroactive_law_error" in s.error_tags


def test_score_transitional_rule_error_tag():
    qa = QA["KO-S05"]  # event 2026-09-15 → v2 via addendum; answering v3 ignores 부칙
    p = pred(answer="48시간", citations=[c("SAMPLE-KR-LAW@v3.0", "Art.3(1)")], slots={"deadline_hours": "48"})
    s = score_prediction(qa, p)
    assert s.generation_drift is True
    assert "transitional_rule_error" in s.error_tags


def test_score_schema_invalid():
    qa = QA["KO-S02"]
    s = score_prediction(qa, None, schema_invalid=True)
    assert s.schema_invalid is True
    assert s.citation_em is False
    assert s.error_tags[0] == "schema_invalid"


def test_score_conflict_pair_and_retrieval_drift():
    qa = QA["KO-S04"]
    s = score_prediction(qa, gold_pred(qa))
    assert s.conflict_correct is True
    assert s.conflict_pair_em is True
    recs = [
        RetrievalRecord(provision_id="SAMPLE-KR-LAW@v3.0#Art.3(1)", version_id="SAMPLE-KR-LAW@v3.0", role="retrieved", in_force=True, rank=1),
        RetrievalRecord(provision_id="SAMPLE-KR-LAW@v1.0#Art.3(1)", version_id="SAMPLE-KR-LAW@v1.0", role="retrieved", in_force=False, rank=2),
        RetrievalRecord(provision_id="SAMPLE-KR-LAW@v2.0#Art.3(1)", version_id="SAMPLE-KR-LAW@v2.0", role="comparison", in_force=False, rank=3),
    ]
    s2 = score_prediction(qa, gold_pred(qa), retrieved=recs, retrieval_enabled=True)
    assert s2.retrieval_drift_rate == pytest.approx(0.5)  # 1 of 2 non-comparison retrieved is stale
    assert "retrieval_drift_exposed" in s2.error_tags
    s3 = score_prediction(qa, gold_pred(qa), retrieved=recs, retrieval_enabled=False)
    assert s3.retrieval_drift_rate is None


# ---------------------------------------------------------------------------
# 2×2 Flip Matrix & Violation Count Drift
# ---------------------------------------------------------------------------


def _item(qa: QAPair, p: ModelAnswer | None, seq: int = 1) -> ProgressItem:
    return ProgressItem(
        seq=seq, ts="2026-12-25T00:00:00Z", run_id="t", mode="dry_run", arm="armX", model="m", think="off",
        lang=qa.lang, qa_id=qa.qa_id, qtype=qa.qtype, flip_case_id=qa.flip_case_id, flip_side=qa.flip_side,
        prediction=p, score=score_prediction(qa, p, schema_invalid=p is None), latency_s=0.01,
    )


def test_flip_matrix_and_violation_count_drift_perfect():
    qa_old, qa_new = QA["FLIP-KO-01-old"], QA["FLIP-KO-01-new"]
    items = [_item(qa_old, gold_pred(qa_old), 1), _item(qa_new, gold_pred(qa_new), 2)]
    a = aggregate(items)
    assert a["violation_accuracy"] == 1.0
    assert a["violation_count_drift_old"] == 0
    assert a["violation_count_drift_new"] == 0
    assert a["violation_bias_new"] == 0
    assert a["flip_cases_n"] == 1
    assert a["flip_accuracy"] == 1.0
    assert a["flip_direction_accuracy"] == 1.0
    m = a["flip_matrix"]
    assert m["legal_to_violation"]["legal_to_violation"] == 1


def test_flip_matrix_retroactive_over_enforcement():
    # Old side (2023, 72h) mis-answered as violation using the newer 24h rule → 과다 판정 편향
    qa_old, qa_new = QA["FLIP-KO-01-old"], QA["FLIP-KO-01-new"]
    wrong_old = pred(answer="위반", citations=[c("SAMPLE-KR-LAW@v2.0", "Art.3(1)")], slots={"violation": "yes"}, violation=True)
    items = [_item(qa_old, wrong_old, 1), _item(qa_new, gold_pred(qa_new), 2)]
    a = aggregate(items)
    assert a["violation_accuracy"] == 0.5
    assert a["violation_bias_old"] == 1  # +1 over-enforcement at T_old
    assert a["violation_count_drift_old"] == 1
    assert a["violation_count_drift_new"] == 0
    assert a["flip_accuracy"] == 0.0
    assert a["flip_direction_accuracy"] == 0.0
    m = a["flip_matrix"]
    assert m["legal_to_violation"]["stable_violation"] == 1
    assert "violation_false_positive" in items[0].score.error_tags
    assert "retroactive_law_error" in items[0].score.error_tags


def test_flip_matrix_weaken_case():
    qa_old, qa_new = QA["FLIP-KO-02-old"], QA["FLIP-KO-02-new"]
    items = [_item(qa_old, gold_pred(qa_old), 1), _item(qa_new, gold_pred(qa_new), 2)]
    a = aggregate(items)
    assert a["flip_accuracy"] == 1.0
    assert a["flip_matrix"]["violation_to_legal"]["violation_to_legal"] == 1


# ---------------------------------------------------------------------------
# Rule baseline / parsing / dataset integrity
# ---------------------------------------------------------------------------


def test_rule_baseline_is_deterministic_and_handles_conflict():
    rb = RuleBaseline(GRAPH, DS.provisions, snapshot_date=SNAP, top_k=5)
    qa = QA["KO-S04"]
    p1, r1 = rb.predict(qa)
    p2, r2 = rb.predict(qa)
    assert p1 == p2 and [r.provision_id for r in r1] == [r.provision_id for r in r2]
    assert p1.conflict is True
    assert {c_.provision_id for c_ in p1.conflict_detail} == {c_.provision_id for c_ in qa.gold.conflict_pair}


def test_rule_baseline_abstains_when_no_evidence():
    rb = RuleBaseline(GRAPH, DS.provisions, snapshot_date=SNAP, top_k=5)
    p, r = rb.predict(QA["KO-S06"])
    assert p.abstain is True
    assert r == []


def test_rule_baseline_flip_judgement():
    rb = RuleBaseline(GRAPH, DS.provisions, snapshot_date=SNAP, top_k=5)
    p_old, _ = rb.predict(QA["FLIP-KO-01-old"])  # 50h vs 72h → legal
    p_new, _ = rb.predict(QA["FLIP-KO-01-new"])  # 50h vs 24h → violation
    assert p_old.violation is False
    assert p_new.violation is True
    assert p_old.citations[0].provision_id == "SAMPLE-KR-LAW@v1.0#Art.3(1)"
    assert p_new.citations[0].provision_id == "SAMPLE-KR-LAW@v2.0#Art.3(1)"


def test_parse_model_answer_lenient_and_strict():
    ok = '{"answer":"48","citations":[{"version_id":"V","provision_id":"V#1"}],"slots":{"deadline_hours":48},"conflict":false,"conflict_detail":[],"abstain":false,"violation":null}'
    p, err = parse_model_answer("설명 문장\n```json\n" + ok + "\n```")
    assert err is None and p is not None and p.slots["deadline_hours"] == "48"
    p2, err2 = parse_model_answer('{"answer":"x"}')
    assert p2 is None and err2 is not None and err2.startswith("SCHEMA_ERROR")
    p3, err3 = parse_model_answer("not json at all")
    assert p3 is None and err3 == "NO_JSON_OBJECT"


def test_sample_dataset_is_valid():
    assert validate_dataset(DS) == []


def test_qa_with_violation_flag_on_non_flip_is_rejected():
    q = QA["KO-S02"].model_dump()
    q["gold"]["violation_expected"] = True
    with pytest.raises(ValidationError):
        QAPair.model_validate(q)


def test_provision_window_order_validation():
    p = DS.provisions[0].model_dump()
    p["effective_to"] = p["effective_from"]
    with pytest.raises(ValidationError):
        Provision.model_validate(p)
