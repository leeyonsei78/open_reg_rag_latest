"""100% deterministic, rule-based scorer for the bi-temporal RAG benchmark.

No human raters and no judge LLM: every metric below is a pure function of the
gold QA record, the strict-JSON prediction, and retrieval metadata.

Bi-directional temporal error (평가 프레임의 핵심)
-------------------------------------------------
Temporal drift is NOT one-directional. A wrong-version citation is classified
by the direction of the query's temporal reference:

* Stale-Law Error (구법 오적용)        — a "latest" query answered with a
  superseded provision (old rule applied to today's question).
* Retroactive-Law Error (신법 소급 오적용) — an "as-of date" query answered
  with a provision that was not in force at that date (new rule applied to a
  past act).
* Transitional-Rule Error (부칙 경과규정 누락) — a query with an event date
  before the amendment's effective date answered with the new provision,
  ignoring the addendum transition rule.

All three are sub-tags of ``version_drift_citation`` (any forbidden citation)
and are deterministic from ``qa.as_of`` / ``qa.event_date`` / the gold
``forbidden_citations``.

Metrics (per item)
------------------
citation_em            exact match of the predicted citation set vs gold set
generation_drift       predicted citation(s) intersect gold.forbidden_citations
retrieval_drift_rate   fraction of retrieved (non-comparison) provisions that are
                       NOT in force at the query reference date / event date
slot_value_em          exact match of every required slot after type-aware
                       normalisation (number / date / text / yesno)
conflict_correct       predicted conflict flag == gold conflict flag
conflict_pair_em       (gold-conflict items) predicted conflicting pair == gold pair
abstain_correct        predicted abstain == gold abstain
schema_invalid         output failed strict schema validation (after retries)
"""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Iterable, Sequence

from .schemas import (
    Citation,
    ModelAnswer,
    ProgressItem,
    QAPair,
    RetrievalRecord,
    ScoreRecord,
    VerificationRecord,
)

ERROR_TAGS: list[str] = [
    "schema_invalid",
    "missed_abstain",
    "false_abstain",
    "version_drift_citation",
    "stale_law_error",
    "retroactive_law_error",
    "transitional_rule_error",
    "missing_citation",
    "wrong_citation",
    "slot_value_mismatch",
    "missed_conflict",
    "false_conflict",
    "conflict_pair_mismatch",
    "violation_false_positive",
    "violation_false_negative",
    "ungrounded_slot",
    "retrieval_drift_exposed",
    "verifier_repair_triggered",
    "verifier_flagged",
]

# Tags that count as an "answer error" (retrieval_drift_exposed and the two
# verifier process tags are diagnostics, not answer errors).
CORE_ERROR_TAGS: set[str] = {
    "schema_invalid",
    "missed_abstain",
    "false_abstain",
    "version_drift_citation",
    "missing_citation",
    "wrong_citation",
    "slot_value_mismatch",
    "missed_conflict",
    "false_conflict",
    "conflict_pair_mismatch",
    "violation_false_positive",
    "violation_false_negative",
    "ungrounded_slot",
}

FLIP_TRANSITIONS: tuple[str, ...] = (
    "legal_to_violation",  # 규제 강화 (과거 적법 → 현재 위반)
    "violation_to_legal",  # 규제 완화 (과거 위반 → 현재 적법)
    "stable_violation",
    "stable_legal",
)
FLIPPING_TRANSITIONS: set[str] = {"legal_to_violation", "violation_to_legal"}

DIRECTION_TAGS: tuple[str, ...] = (
    "stale_law_error",
    "retroactive_law_error",
    "transitional_rule_error",
)

_YES = {"yes", "y", "true", "예", "네", "맞음", "맞다", "있음", "그렇다", "긍정", "1"}
_NO = {"no", "n", "false", "아니오", "아니요", "아님", "없음", "틀림", "부정", "0"}
_NUM_RE = re.compile(r"-?\d+(?:\.\d+)?")
_DATE_RES = [
    re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})"),
    re.compile(r"(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일"),
    re.compile(r"(\d{4})(\d{2})(\d{2})"),
]
_PUNCT_RE = re.compile(r"[\s\u3000`~!@#$%^&*()\-_=+\[\]{};:'\",.<>/?\\|·•]+")


def _nfc(s: str) -> str:
    return unicodedata.normalize("NFC", str(s)).strip()


def canon_number(num: str) -> str:
    try:
        d = Decimal(num).normalize()
        out = format(d, "f")
        return out.rstrip(".") if "." in out else out
    except (InvalidOperation, ValueError):
        return num


def parse_dates_in_text(text: str) -> list[str]:
    text = _nfc(text)
    found: list[str] = []
    for rx in _DATE_RES:
        for m in rx.finditer(text):
            y, mo, da = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if 1 <= mo <= 12 and 1 <= da <= 31:
                found.append(f"{y:04d}-{mo:02d}-{da:02d}")
    return found


def normalize_slot_value(value: str | None, slot_type: str) -> str:
    """Type-aware canonical form used for exact-match slot grading."""
    if value is None:
        return ""
    s = _nfc(value)
    if slot_type == "yesno":
        key = s.casefold().strip(" .!")
        if key in _YES:
            return "yes"
        if key in _NO:
            return "no"
        return key
    if slot_type == "number":
        cleaned = s.replace(",", "").replace(" ", "")
        nums = _NUM_RE.findall(cleaned)
        uniq = {canon_number(x) for x in nums}
        if len(uniq) == 1:
            return next(iter(uniq))
        return cleaned.casefold()
    if slot_type == "date":
        ds = parse_dates_in_text(s)
        uniq = set(ds)
        if len(uniq) == 1:
            return next(iter(uniq))
        return s.casefold()
    # text
    return _PUNCT_RE.sub("", s.casefold())


def _cset(cits: Sequence[Citation] | None) -> frozenset[tuple[str, str]]:
    if not cits:
        return frozenset()
    return frozenset((c.version_id, c.provision_id) for c in cits)


def _set_f1(pred: frozenset, gold: frozenset) -> tuple[float, float, float]:
    inter = len(pred & gold)
    if not pred and not gold:
        return 1.0, 1.0, 1.0
    precision = inter / len(pred) if pred else 0.0
    recall = inter / len(gold) if gold else 1.0
    f1 = 0.0 if (precision + recall) == 0 else 2 * precision * recall / (precision + recall)
    return precision, recall, f1


def drift_direction(qa: QAPair) -> str:
    """Which bi-directional temporal error a forbidden citation represents."""
    if qa.event_date:
        return "transitional_rule_error"
    if qa.as_of:
        return "retroactive_law_error"
    return "stale_law_error"


def retrieval_drift(retrieved: Sequence[RetrievalRecord] | None, enabled: bool) -> float | None:
    """Fraction of retrieved (non-comparison) provisions that are stale.

    Returns None when the arm has no retrieval channel at all (Arm 1).
    """
    if not enabled:
        return None
    counted = [r for r in (retrieved or []) if r.role == "retrieved"]
    if not counted:
        return 0.0
    return sum(1 for r in counted if not r.in_force) / len(counted)


def score_prediction(
    qa: QAPair,
    prediction: ModelAnswer | None,
    retrieved: Sequence[RetrievalRecord] | None = None,
    retrieval_enabled: bool = True,
    schema_invalid: bool = False,
    verification: VerificationRecord | None = None,
) -> ScoreRecord:
    gold = qa.gold
    rdrift = retrieval_drift(retrieved, retrieval_enabled)

    if prediction is None or schema_invalid:
        tags = {"schema_invalid"}
        if rdrift is not None and rdrift > 0:
            tags.add("retrieval_drift_exposed")
        if verification is not None:
            if verification.attempts > 1:
                tags.add("verifier_repair_triggered")
            if verification.flagged:
                tags.add("verifier_flagged")
        return ScoreRecord(
            schema_invalid=True,
            citation_em=False,
            citation_precision=None,
            citation_recall=None,
            citation_f1=None,
            generation_drift=False,
            retrieval_drift_rate=rdrift,
            slot_value_em=False,
            slot_accuracy=None,
            conflict_correct=False,
            pred_conflict=False,
            conflict_pair_em=None,
            abstain_correct=False,
            gold_conflict_expected=gold.conflict_expected,
            gold_abstain_expected=gold.abstain_expected,
            violation_correct=(False if gold.violation_expected is not None else None),
            pred_violation=None,
            gold_violation=gold.violation_expected,
            error_tags=[t for t in ERROR_TAGS if t in tags],
        )

    gold_set = _cset(gold.citations)
    pred_set = _cset(prediction.citations)
    forbidden = _cset(gold.forbidden_citations)
    conflict_set = _cset(prediction.conflict_detail)

    precision, recall, f1 = _set_f1(pred_set, gold_set)
    citation_em = pred_set == gold_set
    generation_drift = bool((pred_set & forbidden) or (conflict_set & forbidden))

    matched = 0
    total_slots = len(gold.required_slots)
    for k, gv in gold.required_slots.items():
        st = qa.slot_types.get(k, "text")
        pv = prediction.slots.get(k, "")
        if normalize_slot_value(pv, st) == normalize_slot_value(gv, st):
            matched += 1
    slot_accuracy = (matched / total_slots) if total_slots else None
    slot_value_em = matched == total_slots

    conflict_correct = prediction.conflict == gold.conflict_expected
    conflict_pair_em: bool | None = None
    if gold.conflict_expected:
        conflict_pair_em = bool(prediction.conflict) and conflict_set == _cset(gold.conflict_pair)
    abstain_correct = prediction.abstain == gold.abstain_expected

    violation_correct: bool | None = None
    pred_violation: bool | None = None
    if gold.violation_expected is not None:
        pred_violation = prediction.violation
        violation_correct = pred_violation is not None and pred_violation == gold.violation_expected

    tags = set()
    if rdrift is not None and rdrift > 0:
        tags.add("retrieval_drift_exposed")
    if verification is not None:
        if verification.attempts > 1:
            tags.add("verifier_repair_triggered")
        if verification.flagged:
            tags.add("verifier_flagged")
        if "UNGROUNDED_SLOT" in verification.final_violations:
            tags.add("ungrounded_slot")

    if gold.abstain_expected:
        if not prediction.abstain:
            tags.add("missed_abstain")
    elif prediction.abstain:
        tags.add("false_abstain")

    if generation_drift:
        tags.add("version_drift_citation")
        tags.add(drift_direction(qa))
    if gold.citations and not pred_set and not prediction.abstain:
        tags.add("missing_citation")
    if pred_set and not citation_em and not generation_drift:
        tags.add("wrong_citation")
    if total_slots and not slot_value_em:
        tags.add("slot_value_mismatch")
    if gold.conflict_expected and not prediction.conflict:
        tags.add("missed_conflict")
    if (not gold.conflict_expected) and prediction.conflict:
        tags.add("false_conflict")
    if gold.conflict_expected and prediction.conflict and conflict_pair_em is False:
        tags.add("conflict_pair_mismatch")
    if gold.violation_expected is not None and not violation_correct:
        if gold.violation_expected and pred_violation is not True:
            tags.add("violation_false_negative")
        else:
            tags.add("violation_false_positive")

    return ScoreRecord(
        schema_invalid=False,
        citation_em=citation_em,
        citation_precision=precision,
        citation_recall=recall,
        citation_f1=f1,
        generation_drift=generation_drift,
        retrieval_drift_rate=rdrift,
        slot_value_em=slot_value_em,
        slot_accuracy=slot_accuracy,
        conflict_correct=conflict_correct,
        pred_conflict=bool(prediction.conflict),
        conflict_pair_em=conflict_pair_em,
        abstain_correct=abstain_correct,
        gold_conflict_expected=gold.conflict_expected,
        gold_abstain_expected=gold.abstain_expected,
        violation_correct=violation_correct,
        pred_violation=pred_violation if gold.violation_expected is not None else None,
        gold_violation=gold.violation_expected,
        error_tags=[t for t in ERROR_TAGS if t in tags],
    )


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------


def _mean(xs: Sequence[float]) -> float | None:
    return (sum(xs) / len(xs)) if xs else None


def _violation_transition(old_v: bool | None, new_v: bool | None) -> str:
    """Map (T_old judgement, T_new judgement) to a 2x2 transition cell."""
    if old_v is None or new_v is None:
        return "undetermined"
    if old_v and new_v:
        return "stable_violation"
    if old_v and not new_v:
        return "violation_to_legal"
    if (not old_v) and new_v:
        return "legal_to_violation"
    return "stable_legal"


def aggregate(items: Iterable[ProgressItem]) -> dict:
    items = list(items)
    n = len(items)
    base: dict = {
        "n": 0,
        "schema_invalid_rate": None,
        "citation_em": None,
        "citation_f1": None,
        "generation_drift_rate": None,
        "stale_law_error_rate": None,
        "retroactive_law_error_rate": None,
        "transitional_rule_error_rate": None,
        "retrieval_drift_rate": None,
        "retrieval_drift_n": 0,
        "slot_value_em": None,
        "slot_value_n": 0,
        "conflict_tp": 0,
        "conflict_fp": 0,
        "conflict_fn": 0,
        "conflict_tn": 0,
        "conflict_precision": None,
        "conflict_recall": None,
        "conflict_f1": None,
        "conflict_pair_em": None,
        "conflict_pair_n": 0,
        "abstain_accuracy": None,
        "false_abstain_rate": None,
        "missed_abstain_rate": None,
        "violation_accuracy": None,
        "violation_count_drift_old": None,
        "violation_count_drift_new": None,
        "violation_bias_old": None,
        "violation_bias_new": None,
        "violation_count_drift_total": None,
        "violation_bias_total": None,
        "flip_cases_n": 0,
        "flip_accuracy": None,
        "flip_direction_accuracy": None,
        "flip_matrix": None,
        "error_tag_counts": {t: 0 for t in ERROR_TAGS},
        "error_item_rate": None,
        "mean_latency_s": None,
        "mean_attempts": None,
        "repair_rate": None,
        "flagged_rate": None,
        "verifier_abstain_rate": None,
        "prompt_tokens": 0,
        "completion_tokens": 0,
    }
    if n == 0:
        return base

    sc = [it.score for it in items]
    base["n"] = n
    base["schema_invalid_rate"] = sum(1 for s in sc if s.schema_invalid) / n
    base["citation_em"] = sum(1 for s in sc if s.citation_em) / n
    base["citation_f1"] = _mean([s.citation_f1 for s in sc if s.citation_f1 is not None])
    base["generation_drift_rate"] = sum(1 for s in sc if s.generation_drift) / n
    for tag in DIRECTION_TAGS:
        base[f"{tag}_rate"] = sum(1 for s in sc if tag in s.error_tags) / n
    rds = [s.retrieval_drift_rate for s in sc if s.retrieval_drift_rate is not None]
    base["retrieval_drift_rate"] = _mean(rds)
    base["retrieval_drift_n"] = len(rds)
    sv = [1.0 if s.slot_value_em else 0.0 for s in sc if s.slot_accuracy is not None]
    base["slot_value_em"] = _mean(sv)
    base["slot_value_n"] = len(sv)

    tp = fp = fn = tn = 0
    for s in sc:
        gold_pos = s.gold_conflict_expected
        pred_pos = bool(s.pred_conflict)
        if gold_pos and pred_pos:
            tp += 1
        elif gold_pos and not pred_pos:
            fn += 1
        elif (not gold_pos) and pred_pos:
            fp += 1
        else:
            tn += 1
    base.update(conflict_tp=tp, conflict_fp=fp, conflict_fn=fn, conflict_tn=tn)
    base["conflict_precision"] = tp / (tp + fp) if (tp + fp) else None
    base["conflict_recall"] = tp / (tp + fn) if (tp + fn) else None
    base["conflict_f1"] = (2 * tp / (2 * tp + fp + fn)) if (tp + fp + fn) > 0 else None
    cpe = [1.0 if s.conflict_pair_em else 0.0 for s in sc if s.conflict_pair_em is not None]
    base["conflict_pair_em"] = _mean(cpe)
    base["conflict_pair_n"] = len(cpe)

    base["abstain_accuracy"] = sum(1 for s in sc if s.abstain_correct) / n
    answerable = [s for s in sc if not s.gold_abstain_expected]
    abstain_gold = [s for s in sc if s.gold_abstain_expected]
    base["false_abstain_rate"] = (
        _mean([1.0 if "false_abstain" in s.error_tags else 0.0 for s in answerable])
        if answerable
        else None
    )
    base["missed_abstain_rate"] = (
        _mean([1.0 if "missed_abstain" in s.error_tags else 0.0 for s in abstain_gold])
        if abstain_gold
        else None
    )

    # ---- 2x2 Flip Matrix & Violation Count Drift (temporal-side comparison) ----
    flip_items = [it for it in items if it.score.gold_violation is not None]
    if flip_items:
        vc = [it.score.violation_correct for it in flip_items]
        base["violation_accuracy"] = _mean([1.0 if v else 0.0 for v in vc])
        for side in ("old", "new"):
            side_items = [it for it in flip_items if it.flip_side == side]
            if side_items:
                pred_sum = sum(1 for it in side_items if it.score.pred_violation is True)
                gold_sum = sum(1 for it in side_items if it.score.gold_violation is True)
                base[f"violation_count_drift_{side}"] = abs(pred_sum - gold_sum)
                base[f"violation_bias_{side}"] = pred_sum - gold_sum  # + = 과다(소급 오판), - = 과소(구법 오적용)
        all_pred = sum(1 for it in flip_items if it.score.pred_violation is True)
        all_gold = sum(1 for it in flip_items if it.score.gold_violation is True)
        base["violation_count_drift_total"] = abs(all_pred - all_gold)
        base["violation_bias_total"] = all_pred - all_gold

        cases: dict[str, dict[str, ProgressItem]] = {}
        for it in flip_items:
            if it.flip_case_id and it.flip_side:
                cases.setdefault(it.flip_case_id, {})[it.flip_side] = it
        matrix = {g: {p: 0 for p in (*FLIP_TRANSITIONS, "undetermined")} for g in FLIP_TRANSITIONS}
        paired = 0
        both_correct = 0
        flipping_paired = 0
        flipping_correct = 0
        for sides in cases.values():
            if "old" not in sides or "new" not in sides:
                continue
            o, nw = sides["old"].score, sides["new"].score
            if o.gold_violation is None or nw.gold_violation is None:
                continue
            paired += 1
            gold_tr = _violation_transition(o.gold_violation, nw.gold_violation)
            pred_tr = _violation_transition(o.pred_violation, nw.pred_violation)
            matrix[gold_tr][pred_tr] += 1
            ok = bool(o.violation_correct) and bool(nw.violation_correct)
            both_correct += 1 if ok else 0
            if gold_tr in FLIPPING_TRANSITIONS:
                flipping_paired += 1
                flipping_correct += 1 if ok else 0
        base["flip_cases_n"] = paired
        base["flip_matrix"] = matrix if paired else None
        base["flip_accuracy"] = (both_correct / paired) if paired else None
        base["flip_direction_accuracy"] = (flipping_correct / flipping_paired) if flipping_paired else None

    counts = {t: 0 for t in ERROR_TAGS}
    err_items = 0
    for s in sc:
        if any(t in CORE_ERROR_TAGS for t in s.error_tags):
            err_items += 1
        for t in s.error_tags:
            counts[t] = counts.get(t, 0) + 1
    base["error_tag_counts"] = counts
    base["error_item_rate"] = err_items / n

    base["mean_latency_s"] = _mean([it.latency_s for it in items])
    ver = [it.verification for it in items if it.verification is not None]
    if ver:
        base["mean_attempts"] = _mean([v.attempts for v in ver])
        base["repair_rate"] = sum(1 for v in ver if v.attempts > 1) / len(ver)
        base["flagged_rate"] = sum(1 for v in ver if v.flagged) / len(ver)
        base["verifier_abstain_rate"] = sum(1 for v in ver if v.verifier_abstain) / len(ver)

    pt = ct = 0
    for it in items:
        if it.tokens:
            pt += int(it.tokens.get("prompt_eval_count") or 0)
            ct += int(it.tokens.get("eval_count") or 0)
    base["prompt_tokens"] = pt
    base["completion_tokens"] = ct
    return base
