"""Proposed method core — Version-Aware Dual-Channel Verifier (Arm 3).

Channel 1 (pre-retrieval): **Version-graph metadata pre-filter**
    Given the bi-temporal reference of a query (``ref_date = as_of`` or the
    snapshot date; optional ``event_date`` for 부칙 경과규정), only provisions of
    versions in force at those dates are exposed to the generator, as role
    ``retrieved``. For conflict-detection / deletion questions the immediately
    preceding versions (and hierarchy counterparts) are added as role
    ``comparison`` so that cross-version and parent-child contradictions can be
    detected; comparison chunks are excluded from the retrieval-drift metric.

Channel 2 (post-generation): **Deterministic verifier**
    Checks the strict-JSON answer against the version graph and the cited texts
    (unknown citation, citation outside the valid window, missing conflict pair,
    abstain with citations, missing citation, ungrounded slot values).
    On violation the pipeline may re-prompt once with the violation list
    (corrective retry); after retries are exhausted a conservative policy is
    enforced: out-of-window citations are stripped, a conflict without a valid
    pair is withdrawn, and when no valid citation remains the answer is
    abstained (``verifier_abstain``) with a ``flagged`` record.

Everything here is deterministic and rule-based.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Sequence

from .scorer import _NUM_RE, canon_number, normalize_slot_value, parse_dates_in_text
from .schemas import Citation, ModelAnswer, Provision, QAPair
from .version_graph import VersionGraph

VIOLATION_CODES: tuple[str, ...] = (
    "SCHEMA_INVALID",
    "UNKNOWN_CITATION",
    "OUT_OF_WINDOW_CITATION",
    "MISSING_CONFLICT_PAIR",
    "MISSING_CITATION",
    "ABSTAIN_WITH_CITATIONS",
    "NO_EVIDENCE_ANSWERED",
    "UNGROUNDED_SLOT",
)


@dataclass
class Candidate:
    provision: Provision
    role: str  # "retrieved" | "comparison"


@dataclass
class VerifyContext:
    graph: VersionGraph
    ref_date: str
    event_date: str | None
    valid_version_ids: set[str]  # in force at ref_date / event_date
    allowed_version_ids: set[str]  # valid + legitimately comparable historical versions
    slot_types: dict[str, str]
    qtype: str
    allow_extra_versions: bool = False
    notes: list[str] = field(default_factory=list)


def build_verify_context(graph: VersionGraph, qa: QAPair, ref_date: str) -> VerifyContext:
    valid = graph.valid_version_ids(ref_date, qa.event_date)
    extra = qa.qtype == "conflict_detection" or qa.allow_superseded_citations
    allowed = set(valid)
    notes: list[str] = []
    if extra:
        cmp_ids = graph.comparison_version_ids(qa.doc_scope, ref_date)
        allowed |= cmp_ids
        notes.append(f"comparison versions allowed: {len(cmp_ids - valid)}")
    if qa.event_date:
        notes.append("event_date given: 행위 시점(부칙 경과규정) 버전을 유효 인용 범위에 포함")
    return VerifyContext(
        graph=graph,
        ref_date=ref_date,
        event_date=qa.event_date,
        valid_version_ids=valid,
        allowed_version_ids=allowed,
        slot_types=dict(qa.slot_types),
        qtype=qa.qtype,
        allow_extra_versions=extra,
        notes=notes,
    )


def prefilter_candidates(graph: VersionGraph, qa: QAPair, ref_date: str) -> list[Candidate]:
    """Channel 1 — version-graph pre-filter. Returns candidates in stable order."""
    ctx = build_verify_context(graph, qa, ref_date)
    out: list[Candidate] = []
    for p in graph.doc_provisions(qa.doc_scope):
        if p.version_id in ctx.valid_version_ids:
            out.append(Candidate(p, "retrieved"))
        elif p.version_id in ctx.allowed_version_ids:
            out.append(Candidate(p, "comparison"))
    return out


def all_scope_provisions(graph: VersionGraph, qa: QAPair) -> list[Provision]:
    """No filter — every version of the (hierarchy-expanded) scope (Arm 2a)."""
    return graph.doc_provisions(qa.doc_scope)


def naive_date_filter_provisions(graph: VersionGraph, qa: QAPair, ref_date: str) -> list[Provision]:
    """Naive recency filter (Arm 2b): keep every provision with effective_from <= ref_date.

    It ignores effective_to / repeal / 부칙 경과규정 / hierarchy, i.e. the
    straightforward 'only show what existed on that date' filter.
    """
    return [p for p in graph.doc_provisions(qa.doc_scope) if p.effective_from <= ref_date]


# ---------------------------------------------------------------------------
# Channel 2 — deterministic post-generation verifier
# ---------------------------------------------------------------------------


def _citation_code(c: Citation, ctx: VerifyContext) -> str:
    p = ctx.graph.provisions.get(c.provision_id)
    if p is None or p.version_id != c.version_id:
        return "UNKNOWN_CITATION"
    if c.version_id not in ctx.allowed_version_ids:
        return "OUT_OF_WINDOW_CITATION"
    return ""


def value_grounded(value: str, slot_type: str, text: str) -> bool:
    nv = normalize_slot_value(value, slot_type)
    if not nv:
        return True
    if slot_type == "number":
        nums = {canon_number(x) for x in _NUM_RE.findall(text.replace(",", ""))}
        return nv in nums
    if slot_type == "date":
        return nv in set(parse_dates_in_text(text)) or nv in text
    if slot_type == "yesno":
        return True  # semantic judgement, not substring-grounded
    return nv in normalize_slot_value(text, "text")


def verify_prediction(
    pred: ModelAnswer,
    ctx: VerifyContext,
    evidence: Sequence[Candidate] | None = None,
) -> list[str]:
    """Return a de-duplicated, ordered list of violation codes ([] = pass)."""
    found: set[str] = set()
    cited_texts: list[str] = []

    for c in list(pred.citations) + list(pred.conflict_detail):
        code = _citation_code(c, ctx)
        if code:
            found.add(code)
        elif c in pred.citations:
            cited_texts.append(ctx.graph.provisions[c.provision_id].text)

    detail_set = {(c.version_id, c.provision_id) for c in pred.conflict_detail}
    if pred.conflict and len(detail_set) < 2:
        found.add("MISSING_CONFLICT_PAIR")
    if pred.abstain and (pred.citations or pred.conflict):
        found.add("ABSTAIN_WITH_CITATIONS")
    if (not pred.abstain) and (not pred.citations) and (not pred.conflict):
        found.add("MISSING_CITATION")
    if evidence is not None and len(evidence) == 0 and (not pred.abstain):
        found.add("NO_EVIDENCE_ANSWERED")

    if pred.citations and cited_texts and (not pred.abstain):
        joined = "\n".join(cited_texts)
        for key, value in pred.slots.items():
            st = ctx.slot_types.get(key, "text")
            if not value_grounded(value, st, joined):
                found.add("UNGROUNDED_SLOT")
                break

    return [c for c in VIOLATION_CODES if c in found]


def enforce_policy(pred: ModelAnswer, ctx: VerifyContext) -> tuple[ModelAnswer, list[str], bool]:
    """Conservative repair after retries are exhausted.

    Returns ``(new_pred, remaining_violations, verifier_abstain_flag)``.
    """
    cits = [c for c in pred.citations if _citation_code(c, ctx) == ""]
    det = [c for c in pred.conflict_detail if _citation_code(c, ctx) == ""]
    conflict = bool(pred.conflict) and len({(c.version_id, c.provision_id) for c in det}) >= 2
    if not conflict:
        det = []
    abstain = bool(pred.abstain)
    answer = pred.answer
    slots = dict(pred.slots)
    verifier_abstain = False

    if not abstain and not conflict and not cits:
        abstain = True
        verifier_abstain = True
        answer = "[verifier] 검증 가능한 유효 조항이 없어 답변을 보류합니다."
    if abstain:
        cits = []
        slots = {}

    new_pred = ModelAnswer(
        answer=answer,
        citations=cits,
        slots=slots,
        conflict=conflict,
        conflict_detail=det,
        abstain=abstain,
        violation=pred.violation,
        confidence=pred.confidence,
    )
    remaining = verify_prediction(new_pred, ctx)
    return new_pred, remaining, verifier_abstain
