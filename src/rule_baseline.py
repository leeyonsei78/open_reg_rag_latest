"""Arm 0 — Pure rule-based (non-LLM) baseline: BM25 + version metadata filter.

No vector database, no LLM. The baseline shares the *rule-based* pre-filter of
Arm 3 (the metadata filter is itself a deterministic rule) and then answers by
extractive heuristics:

* citations = BM25 top-1 candidate (or a contradiction pair for conflict questions)
* slots     = regex / keyword extraction from the best-matching sentence
* conflict  = two top candidates from different documents whose best sentences
              contain different numeric values
* violation = for violation_flip questions, the act's number exceeds the limit
              in the top provision ("N시간 이내" / "within N hours" rules)
* abstain   = no candidate in force at the reference date, or empty question numbers
"""
from __future__ import annotations

import re
from typing import Sequence

from .retrieval import BM25Index, tokenize
from .schemas import Citation, ModelAnswer, Provision, QAPair, RetrievalRecord
from .scorer import _NUM_RE, canon_number, parse_dates_in_text
from .verifier import build_verify_context, prefilter_candidates
from .version_graph import VersionGraph

_SENT_SPLIT = re.compile(r"(?<=[.!?。])\s+|\n+")
_CODE_RE = re.compile(r"[A-Za-z]+(?:[.\-][A-Za-z0-9]+)+")
_ARTICLE_RE = re.compile(r"제\s*\d+\s*조(?:\s*제?\s*\d+\s*항)?|\d+\s*항|\d+\s*호")
_DURATION_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(?:시간|hours?|h\b)|within\s+(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*(?:일|days?)")
_DATE_STRIP_RE = re.compile(r"\d{4}\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일|\d{4}[-./]\d{1,2}[-./]\d{1,2}|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}[-./]\d{1,2}[-./]\d{4}")


def clean_for_numbers(sentence: str) -> str:
    return _ARTICLE_RE.sub(" ", _CODE_RE.sub(" ", sentence))


def extract_numbers(text: str) -> list[str]:
    return [canon_number(x) for x in _NUM_RE.findall(clean_for_numbers(text).replace(",", ""))]


def best_sentence(question: str, text: str, lang: str = "ko") -> str:
    qset = set(tokenize(question, lang))
    sents = [s.strip() for s in _SENT_SPLIT.split(text) if s.strip()] or [text]
    return max(sents, key=lambda s: (len(qset & set(tokenize(s, lang))), -len(s)))


def extract_slot_value(text: str, question: str, slot_type: str, lang: str = "ko") -> str:
    sent = best_sentence(question, text, lang)
    cleaned = clean_for_numbers(sent).replace(",", "")
    if slot_type == "number":
        m = _NUM_RE.search(cleaned)
        return canon_number(m.group(0)) if m else ""
    if slot_type == "date":
        ds = parse_dates_in_text(sent)
        return ds[0] if ds else ""
    if slot_type == "yesno":
        low = sent.casefold()
        return "yes" if any(w in low for w in ("yes", "true", "모순", "위반", "있다", "한다", "맞다")) else "no"
    m = re.search(r"제\s*\d+\s*조", sent)
    if m:
        return re.sub(r"\s+", "", m.group(0))
    m = re.search(r"[A-Z][A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*", sent)
    if m:
        return m.group(0)
    toks = [t for t in tokenize(sent, lang) if len(t) >= 2 and not t.isdigit()]
    return toks[0] if toks else ""


class RuleBaseline:
    name = "arm0_rule"

    def __init__(self, graph: VersionGraph, provisions: Sequence[Provision], snapshot_date: str, top_k: int = 5):
        self.graph = graph
        self.snapshot_date = snapshot_date
        self.top_k = top_k
        self.bm25 = BM25Index(provisions)

    def predict(self, qa: QAPair) -> tuple[ModelAnswer, list[RetrievalRecord]]:
        ref = qa.as_of or self.snapshot_date
        ctx = build_verify_context(self.graph, qa, ref)
        candidates = prefilter_candidates(self.graph, qa, ref)
        if not candidates:
            return (
                ModelAnswer(
                    answer="기준 시점에 유효한 조항이 없어 답변을 보류한다.",
                    citations=[],
                    slots={},
                    conflict=False,
                    conflict_detail=[],
                    abstain=True,
                    violation=None,
                ),
                [],
            )
        roles = {c.provision.provision_id: c.role for c in candidates}
        ranked = self.bm25.search(qa.question, qa.lang, list(roles), self.top_k)
        retrieved = [
            RetrievalRecord(
                provision_id=pid,
                version_id=self.graph.provisions[pid].version_id,
                role=roles[pid],
                in_force=self.graph.provisions[pid].version_id in ctx.valid_version_ids,
                rank=i + 1,
                score=round(sc, 6),
            )
            for i, (pid, sc) in enumerate(ranked)
        ]
        if not ranked:
            return (
                ModelAnswer(
                    answer="검색된 조항이 없어 답변을 보류한다.", citations=[], slots={},
                    conflict=False, conflict_detail=[], abstain=True, violation=None,
                ),
                retrieved,
            )

        pair: list[Provision] = []
        if qa.qtype == "conflict_detection":
            pair = self._detect_conflict(qa, ranked, roles)
        conflict = bool(pair)

        if conflict:
            cits = [Citation(version_id=p.version_id, provision_id=p.provision_id) for p in pair]
            detail = list(cits)
            answer = " / ".join(best_sentence(qa.question, p.text, p.lang) for p in pair)[:400]
            slots = {
                k: extract_slot_value(pair[min(i, len(pair) - 1)].text, qa.question, t, qa.lang)
                for i, (k, t) in enumerate(qa.slot_types.items())
            }
        else:
            base_p = self.graph.provisions[ranked[0][0]]
            cits = [Citation(version_id=base_p.version_id, provision_id=base_p.provision_id)]
            detail = []
            answer = best_sentence(qa.question, base_p.text, base_p.lang)[:300]
            slots = {k: extract_slot_value(base_p.text, qa.question, t, qa.lang) for k, t in qa.slot_types.items()}

        violation: bool | None = None
        if qa.qtype == "violation_flip":
            top_p = self.graph.provisions[ranked[0][0]]
            violation = self._judge_violation(qa, top_p)
            for k, t in qa.slot_types.items():
                if t == "yesno" and violation is not None:
                    slots[k] = "yes" if violation else "no"

        return (
            ModelAnswer(
                answer=answer,
                citations=cits,
                slots=slots,
                conflict=conflict,
                conflict_detail=detail,
                abstain=False,
                violation=violation,
            ),
            retrieved,
        )

    # ------------------------------------------------------------ conflict
    def _detect_conflict(self, qa: QAPair, ranked: Sequence[tuple[str, float]], roles: dict[str, str]) -> list[Provision]:
        # only in-force ('retrieved') provisions can contradict each other; comparison-role
        # prior versions are distractors for a non-LLM rule baseline
        top = [
            self.graph.provisions[pid]
            for pid, _ in ranked[: max(self.top_k, 4)]
            if roles.get(pid, "retrieved") == "retrieved"
        ]
        uniq: list[Provision] = []
        seen: set[str] = set()
        for p in top:
            if p.version_id not in seen:
                seen.add(p.version_id)
                uniq.append(p)
        for i in range(len(uniq)):
            for j in range(i + 1, len(uniq)):
                a, b = uniq[i], uniq[j]
                if a.doc_id == b.doc_id:  # cross-version of one doc = amendment, not conflict
                    continue
                na = set(extract_numbers(best_sentence(qa.question, a.text, a.lang)))
                nb = set(extract_numbers(best_sentence(qa.question, b.text, b.lang)))
                if na and nb and na != nb:
                    return [a, b]
        return []

    # ------------------------------------------------------------ violation
    def _judge_violation(self, qa: QAPair, top_p: Provision) -> bool | None:
        """Compare the act's duration in the question with the limit in the provision."""
        q_clean = _DATE_STRIP_RE.sub(" ", _ARTICLE_RE.sub(" ", qa.question)).replace(",", "")
        m = _DURATION_RE.search(q_clean) or _NUM_RE.search(q_clean)
        act = canon_number(m.group(1) or m.group(2) or m.group(3) or m.group(0)) if m else None
        nums = extract_numbers(best_sentence(qa.question, top_p.text, top_p.lang))
        if act is None or not nums:
            return None
        try:
            return float(act) > float(nums[0])
        except ValueError:
            return None
