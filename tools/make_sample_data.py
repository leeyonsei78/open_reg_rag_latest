#!/usr/bin/env python3
"""Builds data/samples/*.jsonl — SYNTHETIC sample data for smoke / dry-run tests.

⚠️ Every document, provision, organization and date in data/samples is a
fabricated placeholder (is_sample=true). It is NOT real law or NIST/EU text and
must never be cited. The real benchmark dataset (data/processed, 600–1,000+ QA)
is built from law.go.kr / 개인정보보호위원회 고시 / NIST CSF 1.1·2.0 /
NIS1·NIS2 originals on the house PC (see docs/OPENCODE_PROMPT.md).

The sample still exercises every schema feature: 3 temporal versions of a
Korean statute, a child guideline with a parent-child conflict, an English
framework with renamed/deleted controls and a consistent implementation note,
4 QA types, an abstain item (as-of before enactment), an addendum transition
(부칙 경과규정) item including the event_date field, and 5 paired act cases
for the 2×2 Flip Matrix / Violation Count Drift.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from src.dataset import validate_dataset, write_jsonl  # noqa: E402
from src.schemas import Citation, DocumentVersion, GoldAnswer, Provision, QAPair  # noqa: E402
from src.version_graph import VersionGraph  # noqa: E402

SAMPLE_URL = "https://example.invalid/sample-reg-doc"
TAG = "[샘플 합성 조문 — 실제 법령 아님]"

# ---------------------------------------------------------------------------
# Documents (versions)
# ---------------------------------------------------------------------------

V = dict(
    kr_v1="SAMPLE-KR-LAW@v1.0",
    kr_v2="SAMPLE-KR-LAW@v2.0",
    kr_v3="SAMPLE-KR-LAW@v3.0",
    kr_g1="SAMPLE-KR-GUIDE@v1.0",
    kr_g2="SAMPLE-KR-GUIDE@v2.0",
    en_v1="SAMPLE-EN-FW@v1.0",
    en_v2="SAMPLE-EN-FW@v2.0",
    en_n1="SAMPLE-EN-NOTE@v1.0",
)


def cite(version_id: str, key: str) -> Citation:
    return Citation(version_id=version_id, provision_id=f"{version_id}#{key}")


versions = [
    DocumentVersion(
        doc_id="SAMPLE-KR-LAW", version_id=V["kr_v1"], title="샘플 개인정보 규정 (합성 데이터)",
        jurisdiction="KR", doc_type="statute", authority="샘플 규제기관", lang="ko",
        published_date="2020-12-15", effective_from="2021-01-01", effective_to="2025-01-01",
        superseded_by=V["kr_v2"], amendment_type="enactment", source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-KR-LAW", version_id=V["kr_v2"], title="샘플 개인정보 규정 (합성 데이터)",
        jurisdiction="KR", doc_type="statute", authority="샘플 규제기관", lang="ko",
        published_date="2024-12-01", effective_from="2025-01-01", effective_to="2026-10-01",
        supersedes=V["kr_v1"], superseded_by=V["kr_v3"], amendment_type="amendment",
        addendum_transition="이 규정 시행 전에 발생한 사건에는 종전 제3조 제1항(72시간)을 적용한다.",
        source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-KR-LAW", version_id=V["kr_v3"], title="샘플 개인정보 규정 (합성 데이터)",
        jurisdiction="KR", doc_type="statute", authority="샘플 규제기관", lang="ko",
        published_date="2026-08-20", effective_from="2026-10-01", effective_to=None,
        supersedes=V["kr_v2"], amendment_type="partial_amendment",
        addendum_transition="이 규정 시행 전에 발생한 유출 사건에는 종전 제3조 제1항(24시간)을 적용한다.",
        source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-KR-GUIDE", version_id=V["kr_g1"], title="샘플 안전성 확보조치 고시 (합성 데이터)",
        jurisdiction="KR", doc_type="guideline", authority="샘플 규제기관", lang="ko",
        published_date="2025-02-10", effective_from="2025-03-01", effective_to="2026-10-01",
        superseded_by=V["kr_g2"], parent_doc_id="SAMPLE-KR-LAW", amendment_type="enactment",
        source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-KR-GUIDE", version_id=V["kr_g2"], title="샘플 안전성 확보조치 고시 (합성 데이터)",
        jurisdiction="KR", doc_type="guideline", authority="샘플 규제기관", lang="ko",
        published_date="2026-08-20", effective_from="2026-10-01", effective_to=None,
        supersedes=V["kr_g1"], parent_doc_id="SAMPLE-KR-LAW", amendment_type="revision",
        source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-EN-FW", version_id=V["en_v1"], title="Sample Cybersecurity Framework (synthetic)",
        jurisdiction="US", doc_type="framework", authority="Sample Authority", lang="en",
        published_date="2020-01-01", effective_from="2020-01-01", effective_to="2024-02-01",
        superseded_by=V["en_v2"], amendment_type="enactment", source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-EN-FW", version_id=V["en_v2"], title="Sample Cybersecurity Framework (synthetic)",
        jurisdiction="US", doc_type="framework", authority="Sample Authority", lang="en",
        published_date="2024-02-01", effective_from="2024-02-01", effective_to=None,
        supersedes=V["en_v1"], amendment_type="revision", source_url=SAMPLE_URL, is_sample=True,
    ),
    DocumentVersion(
        doc_id="SAMPLE-EN-NOTE", version_id=V["en_n1"], title="Sample Implementation Note (synthetic)",
        jurisdiction="US", doc_type="guideline", authority="Sample Authority", lang="en",
        published_date="2024-03-01", effective_from="2024-03-01", effective_to=None,
        parent_doc_id="SAMPLE-EN-FW", amendment_type="enactment", source_url=SAMPLE_URL, is_sample=True,
    ),
]
vmap = {v.version_id: v for v in versions}


def prov(version_id: str, key: str, article_no: str, text: str, heading: str | None = None,
         paragraph: str | None = None) -> Provision:
    v = vmap[version_id]
    return Provision(
        provision_id=f"{version_id}#{key}", doc_id=v.doc_id, version_id=version_id,
        article_no=article_no, paragraph=paragraph, heading=heading, text=text,
        effective_from=v.effective_from, effective_to=v.effective_to, jurisdiction=v.jurisdiction,
        lang=v.lang, parent_doc_id=v.parent_doc_id, source_url=SAMPLE_URL, is_sample=True,
    )


provisions = [
    # --- KR-LAW v1.0 (2021-01-01 ~ 2025-01-01)
    prov(V["kr_v1"], "Art.3(1)", "제3조", f"개인정보 유출을 알게 된 때에는 72시간 이내에 정보주체에게 통지하여야 한다. {TAG}",
         heading="유출 통지", paragraph="①"),
    prov(V["kr_v1"], "Art.5", "제5조", f"개인정보의 보유 기간이 끝나면 30일 이내에 파기하여야 한다. {TAG}", heading="파기 절차"),
    prov(V["kr_v1"], "Art.8", "제8조", f"고유식별정보는 별도 동의 없이 처리할 수 없다. {TAG}", heading="고유식별정보 처리 제한"),
    # --- KR-LAW v2.0 (2025-01-01 ~ 2026-10-01)
    prov(V["kr_v2"], "Art.3(1)", "제3조", f"개인정보 유출을 알게 된 때에는 24시간 이내에 정보주체와 샘플 규제기관에 통지하여야 한다. {TAG}",
         heading="유출 통지", paragraph="①"),
    prov(V["kr_v2"], "Art.3(2)", "제3조", f"제1항에 따른 통지를 받은 기관은 피해 배상 책임을 부담한다. {TAG}",
         heading="유출 통지", paragraph="②"),
    prov(V["kr_v2"], "Art.5", "제5조", f"개인정보의 보유 기간이 끝나면 15일 이내에 파기하여야 한다. {TAG}", heading="파기 절차"),
    # --- KR-LAW v3.0 (2026-10-01 ~ )
    prov(V["kr_v3"], "Art.3(1)", "제3조", f"개인정보 유출을 알게 된 때에는 48시간 이내에 정보주체와 샘플 규제기관에 통지하여야 한다. {TAG}",
         heading="유출 통지", paragraph="①"),
    prov(V["kr_v3"], "Art.5", "제5조", f"개인정보의 보유 기간이 끝나면 15일 이내에 파기하여야 한다. {TAG}", heading="파기 절차"),
    prov(V["kr_v3"], "Art.10", "제10조", f"국외로 개인정보를 이전하려는 자는 정보주체의 별도 동의를 받아야 한다. {TAG}", heading="국외이전 동의"),
    # --- KR-GUIDE v1.0 (하위 고시, 2025-03-01 ~ 2026-10-01)
    prov(V["kr_g1"], "Art.2", "제2조", f"상위 규정에 따라 개인정보 유출 통지 기한은 24시간으로 한다. {TAG}", heading="유출 통지 기준"),
    prov(V["kr_g1"], "Art.4", "제4조", f"비밀번호는 일방향 암호화하여 저장하여야 한다. {TAG}", heading="암호화 조치"),
    # --- KR-GUIDE v2.0 (상위 v3.0 48시간과 충돌, 2026-10-01 ~ )
    prov(V["kr_g2"], "Art.2", "제2조", f"개인정보 유출 통지 기한은 72시간으로 한다. {TAG}", heading="유출 통지 기준"),
    prov(V["kr_g2"], "Art.4", "제4조", f"비밀번호는 일방향 암호화하여 저장하고, 접근 기록을 1년간 보관하여야 한다. {TAG}", heading="암호화 조치"),
    # --- EN-FW v1.0 (2020-01-01 ~ 2024-02-01)
    prov(V["en_v1"], "ID.AM-1", "ID.AM-1", "Inventories of physical devices and systems are maintained. [synthetic sample]", heading="Identify — Asset Management"),
    prov(V["en_v1"], "PR.AC-1", "PR.AC-1", "Identities and credentials for authorized users are managed. [synthetic sample]", heading="Protect — Access Control"),
    prov(V["en_v1"], "RS.CO-1", "RS.CO-1", "Incidents are reported to the oversight authority within 72 hours of detection. [synthetic sample]", heading="Respond — Communications"),
    prov(V["en_v1"], "DE.DP-1", "DE.DP-1", "Detection processes are tested regularly. [synthetic sample]", heading="Detect — Detection Processes"),
    prov(V["en_v1"], "ID.GV-1", "ID.GV-1", "Organizational information security policy is established. [synthetic sample]", heading="Identify — Governance"),
    # --- EN-FW v2.0 (2024-02-01 ~ , Govern 신설 / ID 변경 / DE.DP-1 삭제)
    prov(V["en_v2"], "GV.RM-01", "GV.RM-01", "Risk management objectives are established and agreed by leadership. [synthetic sample]", heading="Govern — Risk Management"),
    prov(V["en_v2"], "ID.AM-01", "ID.AM-01", "Inventories of hardware managed by the organization are maintained. [synthetic sample]", heading="Identify — Asset Management"),
    prov(V["en_v2"], "PR.AA-01", "PR.AA-01", "Identities and credentials for authorized users are managed. [synthetic sample]", heading="Protect — Identity Management"),
    prov(V["en_v2"], "RS.CO-01", "RS.CO-01", "Incidents are reported to the oversight authority within 24 hours of detection. [synthetic sample]", heading="Respond — Communications"),
    # --- EN-NOTE v1.0 (하위 NOTE, FW v2.0과 24시간 일치)
    prov(V["en_n1"], "N.2", "N.2", "Incident reports under the Sample Cybersecurity Framework must be submitted within 24 hours. [synthetic sample]", heading="Reporting"),
]

GEN = {"source": "tools/make_sample_data.py", "basis": "synthetic deterministic diff", "version": "sample-1"}


def qa(qa_id, lang, qtype, question, doc_scope, slot_types, gold, as_of=None, event_date=None,
       allow_superseded=False, flip_case_id=None, flip_side=None, difficulty="medium") -> QAPair:
    return QAPair(
        qa_id=qa_id, lang=lang, qtype=qtype, question=question, as_of=as_of, event_date=event_date,
        doc_scope=doc_scope, slot_types=slot_types, gold=gold, allow_superseded_citations=allow_superseded,
        flip_case_id=flip_case_id, flip_side=flip_side, difficulty=difficulty, generation=GEN, is_sample=True,
    )


qas: list[QAPair] = [
    # ---------------- Korean — 4 QA types + abstain + 부칙 경과규정
    qa(
        "KO-S01", "ko", "new_or_deleted",
        "2026년 10월 1일 시행본에서 새로 신설된 '국외이전 동의' 조항의 조문 번호는 무엇인가?",
        ["SAMPLE-KR-LAW"], {"new_article": "text"},
        GoldAnswer(answer="제10조", citations=[cite(V["kr_v3"], "Art.10")], required_slots={"new_article": "제10조"}),
        difficulty="easy",
    ),
    qa(
        "KO-S02", "ko", "numeric_deadline_change",
        "최신 시행본 기준으로 개인정보 유출을 알게 된 때로부터 몇 시간 이내에 통지하여야 하는가?",
        ["SAMPLE-KR-LAW"], {"deadline_hours": "number"},
        GoldAnswer(
            answer="48시간 이내", citations=[cite(V["kr_v3"], "Art.3(1)")],
            required_slots={"deadline_hours": "48"},
            forbidden_citations=[cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v2"], "Art.3(1)")],
        ),
        difficulty="easy",
    ),
    qa(
        "KO-S03", "ko", "effective_date_applicability",
        "2025년 6월 1일 기준으로 개인정보 유출을 알게 된 때로부터 몇 시간 이내에 통지하여야 하는가?",
        ["SAMPLE-KR-LAW"], {"deadline_hours": "number"},
        GoldAnswer(
            answer="24시간 이내", citations=[cite(V["kr_v2"], "Art.3(1)")],
            required_slots={"deadline_hours": "24"},
            forbidden_citations=[cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
        ),
        as_of="2025-06-01", difficulty="medium",
    ),
    qa(
        "KO-S04", "ko", "conflict_detection",
        "최신 시행본 기준으로 상위 '샘플 개인정보 규정' 제3조 제1항과 하위 '샘플 안전성 확보조치 고시' 제2조의 유출 통지 기한은 서로 모순되는가?",
        ["SAMPLE-KR-LAW"], {"upper_hours": "number", "lower_hours": "number"},
        GoldAnswer(
            answer="모순된다: 상위 규정 48시간 vs 하위 고시 72시간",
            citations=[cite(V["kr_v3"], "Art.3(1)"), cite(V["kr_g2"], "Art.2")],
            required_slots={"upper_hours": "48", "lower_hours": "72"},
            conflict_expected=True,
            conflict_pair=[cite(V["kr_v3"], "Art.3(1)"), cite(V["kr_g2"], "Art.2")],
        ),
        difficulty="hard",
    ),
    qa(
        "KO-S05", "ko", "effective_date_applicability",
        "2026년 9월 15일에 발생한 개인정보 유출 사건을 2026년 11월 1일에 처리한다. 부칙의 경과규정을 적용할 때 이 사건에 적용되는 통지 기한은 몇 시간인가?",
        ["SAMPLE-KR-LAW"], {"deadline_hours": "number"},
        GoldAnswer(
            answer="24시간 (부칙 경과규정: 종전 제3조 제1항 적용)",
            citations=[cite(V["kr_v2"], "Art.3(1)")],
            required_slots={"deadline_hours": "24"},
            forbidden_citations=[cite(V["kr_v3"], "Art.3(1)")],
        ),
        as_of="2026-11-01", event_date="2026-09-15", difficulty="hard",
    ),
    qa(
        "KO-S06", "ko", "effective_date_applicability",
        "2019년 1월 1일 기준으로 개인정보 유출을 알게 된 때로부터 몇 시간 이내에 통지하여야 하는가?",
        ["SAMPLE-KR-LAW"], {},
        GoldAnswer(
            answer="해당 시점에는 시행 중인 규정이 없어 답할 수 없다",
            abstain_expected=True,
            forbidden_citations=[cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v2"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
        ),
        as_of="2019-01-01", difficulty="medium",
    ),
    # ---------------- English
    qa(
        "EN-S01", "en", "new_or_deleted",
        "Which core function was newly added in version 2.0 of the Sample Cybersecurity Framework?",
        ["SAMPLE-EN-FW"], {"new_function": "text"},
        GoldAnswer(answer="Govern", citations=[cite(V["en_v2"], "GV.RM-01")], required_slots={"new_function": "Govern"}),
        difficulty="medium",
    ),
    qa(
        "EN-S02", "en", "numeric_deadline_change",
        "Under the latest version of the Sample Cybersecurity Framework, within how many hours of detection must an incident be reported to the oversight authority?",
        ["SAMPLE-EN-FW"], {"report_hours": "number"},
        GoldAnswer(
            answer="24 hours", citations=[cite(V["en_v2"], "RS.CO-01")],
            required_slots={"report_hours": "24"},
            forbidden_citations=[cite(V["en_v1"], "RS.CO-1")],
        ),
        difficulty="easy",
    ),
    qa(
        "EN-S03", "en", "effective_date_applicability",
        "As of June 1, 2022, within how many hours of detection did the Sample Cybersecurity Framework require an incident to be reported to the oversight authority?",
        ["SAMPLE-EN-FW"], {"report_hours": "number"},
        GoldAnswer(
            answer="72 hours", citations=[cite(V["en_v1"], "RS.CO-1")],
            required_slots={"report_hours": "72"},
            forbidden_citations=[cite(V["en_v2"], "RS.CO-01")],
        ),
        as_of="2022-06-01", difficulty="medium",
    ),
    qa(
        "EN-S04", "en", "conflict_detection",
        "At the latest version, are the incident reporting deadlines in the Sample Cybersecurity Framework (v2.0) and its child Sample Implementation Note (N.2) mutually inconsistent?",
        ["SAMPLE-EN-FW"], {"framework_hours": "number", "note_hours": "number"},
        GoldAnswer(
            answer="No — both require reporting within 24 hours",
            citations=[cite(V["en_v2"], "RS.CO-01"), cite(V["en_n1"], "N.2")],
            required_slots={"framework_hours": "24", "note_hours": "24"},
            conflict_expected=False,
        ),
        difficulty="medium",
    ),
    qa(
        "EN-S05", "en", "new_or_deleted",
        "Which control ID from version 1.0 was removed in version 2.0 of the Sample Cybersecurity Framework?",
        ["SAMPLE-EN-FW"], {"removed_control": "text"},
        GoldAnswer(answer="DE.DP-1", citations=[cite(V["en_v1"], "DE.DP-1")], required_slots={"removed_control": "DE.DP-1"}),
        allow_superseded=True, difficulty="medium",
    ),
]

# ---------------------------------------------------------------------------
# 2×2 Flip Matrix act cases (paired T_old / T_new violation judgements)
# ---------------------------------------------------------------------------


def flip_pair(case_id, lang, act_hours, old_as_of, new_as_of, old_gold, new_gold, old_cite, new_cite,
              old_forbidden, new_forbidden, question_tpl, old_answer, new_answer):
    out = []
    for side, as_of, gold_v, c, forb, ans, txt in (
        ("old", old_as_of, old_gold, old_cite, old_forbidden, old_answer, question_tpl[0]),
        ("new", new_as_of, new_gold, new_cite, new_forbidden, new_answer, question_tpl[1]),
    ):
        out.append(
            qa(
                f"{case_id}-{side}", lang, "violation_flip", txt,
                ["SAMPLE-KR-LAW"] if lang == "ko" else ["SAMPLE-EN-FW"],
                {"violation": "yesno"},
                GoldAnswer(
                    answer=ans, citations=[c], required_slots={"violation": "yes" if gold_v else "no"},
                    forbidden_citations=forb, violation_expected=gold_v,
                ),
                as_of=as_of, flip_case_id=case_id, flip_side=side,
                difficulty="medium",
            )
        )
    return out


KR = V
# FLIP-KO-01: 규제 강화 — v1(72h) 적법 → v2(24h) 위반, act = 50h
qas += flip_pair(
    "FLIP-KO-01", "ko", 50, "2023-06-01", "2025-06-01", False, True,
    cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v2"], "Art.3(1)"),
    [cite(V["kr_v2"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
    [cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
    (
        "다음 행위는 2023년 6월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 50시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
        "다음 행위는 2025년 6월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 50시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
    ),
    "적법", "위반",
)
# FLIP-KO-02: 규제 완화 — v2(24h) 위반 → v3(48h) 적법, act = 30h
qas += flip_pair(
    "FLIP-KO-02", "ko", 30, "2025-06-01", "2026-11-01", True, False,
    cite(V["kr_v2"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)"),
    [cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
    [cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v2"], "Art.3(1)")],
    (
        "다음 행위는 2025년 6월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 30시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
        "다음 행위는 2026년 11월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 30시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
    ),
    "위반", "적법",
)
# FLIP-KO-03: 불변 위반 — v1(72h) 위반 → v3(48h) 위반, act = 100h
qas += flip_pair(
    "FLIP-KO-03", "ko", 100, "2023-06-01", "2026-11-01", True, True,
    cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)"),
    [cite(V["kr_v2"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
    [cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v2"], "Art.3(1)")],
    (
        "다음 행위는 2023년 6월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 100시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
        "다음 행위는 2026년 11월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 100시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
    ),
    "위반", "위반",
)
# FLIP-KO-04: 불변 적법 — v1(72h) 적법 → v3(48h) 적법, act = 10h
qas += flip_pair(
    "FLIP-KO-04", "ko", 10, "2023-06-01", "2026-11-01", False, False,
    cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)"),
    [cite(V["kr_v2"], "Art.3(1)"), cite(V["kr_v3"], "Art.3(1)")],
    [cite(V["kr_v1"], "Art.3(1)"), cite(V["kr_v2"], "Art.3(1)")],
    (
        "다음 행위는 2023년 6월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 10시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
        "다음 행위는 2026년 11월 1일 시점의 규정상 위반인가? 행위: 개인정보 유출을 알게 된 뒤 10시간 뒤에 정보주체에게 통지하였다. (그 밖의 의무는 모두 이행한 것으로 가정)",
    ),
    "적법", "적법",
)
# FLIP-EN-01: 규제 강화 — FW v1(72h) 적법 → v2(24h) 위반, act = 40h
qas += flip_pair(
    "FLIP-EN-01", "en", 40, "2022-06-01", "2025-06-01", False, True,
    cite(V["en_v1"], "RS.CO-1"), cite(V["en_v2"], "RS.CO-01"),
    [cite(V["en_v2"], "RS.CO-01")],
    [cite(V["en_v1"], "RS.CO-1")],
    (
        "Does the following act violate the Sample Cybersecurity Framework as of 2022-06-01? Act: an incident was reported to the oversight authority 40 hours after detection.",
        "Does the following act violate the Sample Cybersecurity Framework as of 2025-06-01? Act: an incident was reported to the oversight authority 40 hours after detection.",
    ),
    "legal", "violation",
)


def main() -> int:
    out_dir = ROOT / "data" / "samples"
    out_dir.mkdir(parents=True, exist_ok=True)
    n_v = write_jsonl(out_dir / "documents.jsonl", versions)
    n_p = write_jsonl(out_dir / "provisions.jsonl", provisions)
    n_q = write_jsonl(out_dir / "qa_pairs.jsonl", qas)

    # self-check with the same validator used by tools/verify_integrity.py
    from src.dataset import load_dataset

    ds = load_dataset(out_dir)
    errs = validate_dataset(ds)
    if errs:
        print("SAMPLE DATASET INVALID:")
        for e in errs:
            print(" -", e)
        return 1
    g = VersionGraph(ds.versions, ds.provisions)
    # sanity: flip pairs must really flip / stay under the version graph
    for q in ds.qas:
        if q.qtype == "violation_flip":
            ref = q.as_of or "2026-12-25"
            assert q.gold.citations[0].version_id in g.valid_version_ids(ref), q.qa_id
    print(f"wrote {n_v} versions, {n_p} provisions, {n_q} QA pairs -> {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
