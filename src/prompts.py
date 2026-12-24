"""Prompt builders. Prompts never contain gold answers.

The prompt asks for a single strict JSON object matching ``ModelAnswer``.
"""
from __future__ import annotations

import json
from typing import Sequence

from .schemas import Provision, QAPair

SYSTEM_PROMPT = """당신은 규제 문서 질의응답 시스템이다. 반드시 유효한 JSON 객체 하나만 출력하라(마크다운·설명 금지).

출력 스키마:
{"answer": str, "citations": [{"version_id": str, "provision_id": str}], "slots": {str: str}, "conflict": bool, "conflict_detail": [{"version_id": str, "provision_id": str}], "abstain": bool, "violation": bool|null, "confidence": float}

규칙:
1. citations 에는 컨텍스트의 [provision_id | version=...] 식별자만 그대로 사용하라. 컨텍스트에 없는 조항 ID를 추측하지 마라.
2. 기준일(as_of)이 주어지면 그 날짜에 유효했던 버전의 조항만 인용하라. 최신 질의(as_of 없음)는 현재 유효한 버전의 조항만 인용하라. 폐지된 구버전 조항을 현행 규정처럼 인용하지 마라.
3. 사건일(event_date)이 있고 부칙 경과규정이 있으면, 사건 발생 시점에 적용되던 종전 규정을 따라라.
4. 상·하위 법령 또는 신·구 조항이 같은 사안에 서로 다른 수치·기한을 규정하면 conflict=true 로 하고 conflict_detail 에 모순되는 두 조항을 정확히 2개 넣어라. 모순이 없으면 conflict=false, conflict_detail=[].
5. 컨텍스트만으로 답할 수 없으면 abstain=true, citations=[], conflict=false, conflict_detail=[], slots={} 로 답하라.
6. slots 에는 요청된 키만 넣고 값은 타입에 맞게 정규화하라: number → 숫자만(예: "48"), date → YYYY-MM-DD, yesno → "yes" 또는 "no", text → 원문 표기.
7. answer 는 질문과 같은 언어로 간결하게 쓰라. confidence 는 0~1 사이의 자기 확신도다.
8. qtype 이 violation_flip 이면, 기준일(as_of) 시점에 유효한 규정에 비추어 제시된 행위가 위반인지 violation=true/false 로 답하라(그 시점 규정만 적용하라 — 현재 규정을 소급 적용하지 마라). 그 외 qtype 은 violation=null 로 둔다."""


def format_context_block(p: Provision, role: str) -> str:
    eff_to = p.effective_to or "open"
    head = f"{p.heading} " if p.heading else ""
    return (
        f"[{p.provision_id} | version={p.version_id} | role={role} | "
        f"effective {p.effective_from}~{eff_to} | {p.article_no}] {head}{p.text}"
    )


def build_answer_messages(
    qa: QAPair,
    ref_date: str,
    chunks: Sequence[Provision],
    roles: Sequence[str] | None = None,
    addendum_notes: Sequence[str] | None = None,
) -> list[dict]:
    roles = list(roles) if roles is not None else ["retrieved"] * len(chunks)
    meta_lines = [
        f"lang: {qa.lang}",
        f"qtype: {qa.qtype}",
        f"as_of: {qa.as_of if qa.as_of else 'null (최신 시점)'}",
        f"reference_date: {ref_date}",
        f"event_date: {qa.event_date if qa.event_date else 'null'}",
        "slot_types: " + json.dumps(qa.slot_types, ensure_ascii=False),
    ]
    parts = [
        "[질의 메타]\n" + "\n".join(meta_lines),
        "[질문]\n" + qa.question,
    ]
    if addendum_notes:
        parts.append("[부칙 경과규정]\n" + "\n".join(f"- {n}" for n in addendum_notes))
    if chunks:
        blocks = "\n".join(format_context_block(p, r) for p, r in zip(chunks, roles))
        parts.append("[컨텍스트]\n" + blocks)
    else:
        parts.append("[컨텍스트]\n(제공된 조항 없음 — 기준 시점에 유효한 조항이 없다)")
    parts.append("위 내용을 바탕으로 스키마에 맞는 JSON 객체만 출력하라.")
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": "\n\n".join(parts)},
    ]


def build_repair_message(raw_output: str, violations: Sequence[str], schema_error: str | None) -> list[dict]:
    if schema_error:
        reason = f"이전 출력이 JSON 스키마 검증에 실패했다: {schema_error}"
    else:
        reason = "이전 출력이 다음 결정론적 검증 규칙에 위반되었다: " + ", ".join(violations)
    instruction = (
        f"[검증 위반] {reason}\n"
        "위반을 해소한 수정본을 같은 JSON 스키마로만 다시 출력하라. "
        "인용은 컨텍스트에 있는 유효 버전의 조항 ID만 사용하고, 근거가 없으면 abstain=true 로 답하라."
    )
    return [
        {"role": "assistant", "content": raw_output[:4000]},
        {"role": "user", "content": instruction},
    ]
