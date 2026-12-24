"""Strict JSON schemas for corpus records, QA items, model answers and run logs.

Every artefact of the benchmark (documents, provisions, QA pairs, model
predictions, progress log lines) is a Pydantic model so that both dataset
integrity and model output conformance can be checked deterministically.
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Jurisdiction = Literal["KR", "US", "EU"]
DocType = Literal["statute", "guideline", "regulation", "framework", "directive"]
QType = Literal[
    "new_or_deleted",
    "numeric_deadline_change",
    "effective_date_applicability",
    "conflict_detection",
    "violation_flip",
]
FlipSide = Literal["old", "new"]
Lang = Literal["ko", "en"]
SlotType = Literal["number", "date", "text", "yesno"]
RunMode = Literal["dry_run", "smoke", "full"]
Role = Literal["retrieved", "comparison", "context"]

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _check_iso_date(v: Any, field: str) -> Any:
    if v is None:
        return v
    if not isinstance(v, str) or not _DATE_RE.match(v):
        raise ValueError(f"{field} must be an ISO date YYYY-MM-DD, got {v!r}")
    _dt.date.fromisoformat(v)
    return v


# ---------------------------------------------------------------------------
# Corpus
# ---------------------------------------------------------------------------


class DocumentVersion(BaseModel):
    """One temporal version of a regulatory document (statute / guideline ...)."""

    model_config = ConfigDict(extra="forbid")

    doc_id: str
    version_id: str
    title: str
    jurisdiction: Jurisdiction
    doc_type: DocType
    authority: str
    lang: Lang
    published_date: str | None = None
    effective_from: str
    effective_to: str | None = None  # exclusive; None = in force from effective_from onwards
    supersedes: str | None = None  # version_id of the previous version
    superseded_by: str | None = None  # version_id of the next version
    parent_doc_id: str | None = None  # hierarchy link (e.g. guideline -> parent statute)
    amendment_type: Literal[
        "enactment", "amendment", "partial_amendment", "revision", "repeal"
    ] | None = None
    addendum_transition: str | None = None  # 부칙 경과규정 summary (verbatim)
    source_url: str | None = None
    is_sample: bool = False

    @field_validator("published_date", "effective_from", "effective_to")
    @classmethod
    def _dates(cls, v: Any, info: Any) -> Any:
        return _check_iso_date(v, info.field_name)

    @model_validator(mode="after")
    def _order(self) -> "DocumentVersion":
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("effective_to must be strictly after effective_from")
        return self


class Provision(BaseModel):
    """A citable provision (article / paragraph / control) inside a version."""

    model_config = ConfigDict(extra="forbid")

    provision_id: str  # "<version_id>#<article_key>"
    doc_id: str
    version_id: str
    article_no: str
    paragraph: str | None = None
    heading: str | None = None
    text: str
    effective_from: str
    effective_to: str | None = None
    jurisdiction: Jurisdiction
    lang: Lang
    parent_doc_id: str | None = None
    source_url: str | None = None
    is_sample: bool = False

    @field_validator("effective_from", "effective_to")
    @classmethod
    def _dates(cls, v: Any, info: Any) -> Any:
        return _check_iso_date(v, info.field_name)

    @model_validator(mode="after")
    def _order(self) -> "Provision":
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("effective_to must be strictly after effective_from")
        return self


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version_id: str
    provision_id: str


class GoldAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    citations: list[Citation] = Field(default_factory=list)
    required_slots: dict[str, str] = Field(default_factory=dict)
    forbidden_citations: list[Citation] = Field(default_factory=list)
    conflict_expected: bool = False
    conflict_pair: list[Citation] | None = None
    abstain_expected: bool = False
    violation_expected: bool | None = None  # violation_flip items: does the act violate the rule on this side?

    @model_validator(mode="after")
    def _pair(self) -> "GoldAnswer":
        if self.conflict_expected:
            if self.conflict_pair is None or len(self.conflict_pair) != 2:
                raise ValueError("conflict_expected=true requires conflict_pair with exactly 2 citations")
            if self.conflict_pair[0] == self.conflict_pair[1]:
                raise ValueError("conflict_pair must contain two distinct citations")
        elif self.conflict_pair is not None:
            raise ValueError("conflict_pair must be null when conflict_expected=false")
        if self.abstain_expected and self.citations:
            raise ValueError("abstain_expected=true must not carry gold citations")
        return self


class QAPair(BaseModel):
    """One bi-temporal question with a deterministic gold answer."""

    model_config = ConfigDict(extra="forbid")

    qa_id: str
    lang: Lang
    qtype: QType
    question: str
    as_of: str | None = None  # reference date for as-of queries; None -> snapshot date (latest)
    event_date: str | None = None  # 행위/사건 시점 (부칙 경과규정 적용 판단용)
    doc_scope: list[str]  # doc_ids relevant to the question (search scope)
    slot_types: dict[str, SlotType] = Field(default_factory=dict)
    gold: GoldAnswer
    allow_superseded_citations: bool = False  # e.g. deletion questions cite the removed provision
    flip_case_id: str | None = None  # pairs the T_old / T_new queries of one act case (2x2 flip matrix)
    flip_side: FlipSide | None = None
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    generation: dict[str, Any] | None = None  # provenance (diff source, generator version ...)
    is_sample: bool = False

    @field_validator("as_of", "event_date")
    @classmethod
    def _dates(cls, v: Any, info: Any) -> Any:
        return _check_iso_date(v, info.field_name)

    @model_validator(mode="after")
    def _slots(self) -> "QAPair":
        if set(self.slot_types.keys()) != set(self.gold.required_slots.keys()):
            raise ValueError(
                f"slot_types keys {sorted(self.slot_types)} != required_slots keys "
                f"{sorted(self.gold.required_slots)}"
            )
        is_flip = self.qtype == "violation_flip"
        if is_flip and (self.flip_case_id is None or self.flip_side is None):
            raise ValueError("violation_flip QA requires flip_case_id and flip_side")
        if is_flip and self.gold.violation_expected is None:
            raise ValueError("violation_flip QA requires gold.violation_expected")
        if (not is_flip) and self.gold.violation_expected is not None:
            raise ValueError("violation_expected is only allowed on violation_flip QA")
        if (not is_flip) and (self.flip_case_id is not None or self.flip_side is not None):
            raise ValueError("flip_case_id/flip_side are only allowed on violation_flip QA")
        return self


# ---------------------------------------------------------------------------
# Model output (strict JSON)
# ---------------------------------------------------------------------------


class ModelAnswer(BaseModel):
    """The only accepted model output format (validated strictly).

    `extra="ignore"` is deliberate: an otherwise valid answer is not punished
    for an extra explanatory key, but all six required keys must be present.
    """

    model_config = ConfigDict(extra="ignore")

    answer: str
    citations: list[Citation]
    slots: dict[str, str]
    conflict: bool
    conflict_detail: list[Citation]
    abstain: bool
    violation: bool | None = None  # required key; null for non violation_flip questions
    confidence: float | None = None

    @field_validator("slots", mode="before")
    @classmethod
    def _slot_str(cls, v: Any) -> Any:
        if isinstance(v, dict):
            out: dict[str, str] = {}
            for k, val in v.items():
                if isinstance(val, bool):
                    out[str(k)] = "yes" if val else "no"
                elif val is None:
                    out[str(k)] = ""
                else:
                    out[str(k)] = str(val)
            return out
        return v

    @field_validator("citations", "conflict_detail", mode="before")
    @classmethod
    def _cit_list(cls, v: Any) -> Any:
        if v is None:
            return []
        if isinstance(v, dict):
            return [v]
        return v


# ---------------------------------------------------------------------------
# Run-time records (progress.jsonl / live_status.json)
# ---------------------------------------------------------------------------


class RetrievalRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provision_id: str
    version_id: str
    role: Role
    in_force: bool
    rank: int | None = None
    score: float | None = None


class VerificationRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attempts: int = 1
    initial_violations: list[str] = Field(default_factory=list)
    final_violations: list[str] = Field(default_factory=list)
    repaired: bool = False
    policy_applied: bool = False
    flagged: bool = False
    verifier_abstain: bool = False
    notes: str | None = None


class ScoreRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_invalid: bool
    citation_em: bool
    citation_precision: float | None
    citation_recall: float | None
    citation_f1: float | None
    generation_drift: bool
    retrieval_drift_rate: float | None
    slot_value_em: bool
    slot_accuracy: float | None
    conflict_correct: bool
    pred_conflict: bool = False
    conflict_pair_em: bool | None
    abstain_correct: bool
    gold_conflict_expected: bool = False
    gold_abstain_expected: bool = False
    violation_correct: bool | None = None
    pred_violation: bool | None = None
    gold_violation: bool | None = None
    error_tags: list[str] = Field(default_factory=list)


class ProgressItem(BaseModel):
    """One evaluated (arm, model, think, qa) slot, appended to progress.jsonl."""

    model_config = ConfigDict(extra="forbid")

    seq: int
    ts: str
    run_id: str
    mode: RunMode
    arm: str
    model: str
    think: str
    lang: Lang
    qa_id: str
    qtype: QType
    flip_case_id: str | None = None
    flip_side: FlipSide | None = None
    prediction: ModelAnswer | None = None
    raw_output: str | None = None
    retrieved: list[RetrievalRecord] = Field(default_factory=list)
    verification: VerificationRecord | None = None
    score: ScoreRecord
    latency_s: float
    tokens: dict[str, Any] | None = None
    error: str | None = None

    @property
    def key(self) -> str:
        return f"{self.arm}|{self.model}|{self.think}|{self.qa_id}"


class RunConfig(BaseModel):
    """run_config.json — written once at run creation, updated on resume."""

    model_config = ConfigDict(extra="allow")

    run_id: str
    mode: RunMode
    created_at: str
    updated_at: str | None = None
    dataset_dir: str
    dataset_sha256: dict[str, str] = Field(default_factory=dict)
    snapshot_date: str
    arms: list[str]
    models: list[str]
    thinks: list[str]
    langs: list[str]
    limit: int | None = None
    top_k: int = 5
    seed: int = 42
    temperature: float = 0.0
    max_retries: int = 1
    num_ctx: int = 8192
    max_context_chars: int = 24000
    llm_backend: str = "ollama"
    ollama_url: str | None = None
    retriever: str = "bm25"
    embed_model: str | None = None
    total_items: int = 0
    planned_by_cell: dict[str, int] = Field(default_factory=dict)
    argv: list[str] = Field(default_factory=list)
