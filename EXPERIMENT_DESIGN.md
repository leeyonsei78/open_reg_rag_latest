# EXPERIMENT_DESIGN — open_reg_rag_latest

> Bi-temporal Regulatory-Document RAG: Temporal Drift, Version-Conflict Detection, and
> Violation Count Drift under Transitional Clauses
> 목표 저널: ① Information Processing & Management (IPM, Elsevier, SCIE Q1, 구독형 $0) ② Knowledge-Based Systems (KBS, SCIE Q1) ③ Expert Systems with Applications (ESWA, SCIE Q1)
> 저자: 단독 저자 · Independent Researcher · 평가: LLM-as-judge 0회 · 인간 평가자 0명 · 100% 결정론적 채점

---

## 1. 실무 동기와 문제 정의 — 양방향 시점 오류 (Bidirectional Temporal Error)

규제 준수(컴플라이언스) 검토·내부 감사·분쟁 대응·제재 심의에서 반복되는 질문은
**"그 행위가 행해진 시점의 규정에 비추어 위반이었는가, 그리고 지금 시점에서 다시 판단하면 어떻게 되는가"** 이다.
특히 **“당시에는 위반이 아니었는데 지금은 위반인 행위”**(규제 강화), 또는 **“당시 위반이었는데 지금은 적법인 행위”**(규제 완화)가
다툼이 되는 지점이며, 이때 적용되어야 하는 규칙은 다음과 같다.

- **행위 시점 기준(행위 시법)**: 과거 행위의 적법성은 *그 당시* 시행 중이던 법령으로 판단한다. 현행 규정을 과거에 소급 적용하면 당시 적법했던 행위를 위반으로 오판한다.
- **처리 시점 기준 + 부칙 경과규정**: 시행일 이후에 처리하더라도, 사건이 시행 전에 발생했다면 **부칙의 경과규정**이 종전 규정 적용을 유지할 수 있다.
- **현행 시점 기준**: 현재 진행 중인 행위·의무는 현행 규정으로 판단해야 하며, 폐지·개정된 구버전 규정을 적용하면 현재의 위반을 놓친다.

시점을 명시적으로 다루지 않는 RAG·LLM 시스템은 이 지점에서 **양방향(bidirectional) 시점 오류**를 낸다.

| 오류 유형 | 질의 유형 | 무엇이 잘못됐는가 | 실무 결과 | 코드 태그 |
|---|---|---|---|---|
| **Stale-Law Error** (구법 오적용) | 최신 시점(latest) 질의 | 폐지·개정된 구버전 조항을 인용·적용 | **현재 위반을 적법으로 놓침** | `stale_law_error` |
| **Retroactive-Law Error** (신법 소급 오적용) | 과거 기준일(`as_of`) 질의 | 기준일에 시행 중이지 않던 현행 조항을 인용·적용 | **당시 적법했던 행위를 위반으로 오판** — 분쟁·감사·제재 검토에서 치명적 | `retroactive_law_error` |
| **Transitional-Rule Error** (부칙 경과규정 누락) | `as_of`(처리일) + `event_date`(사건일) 질의 | 부칙 경과규정을 무시하고 신규정(또는 무관한 구규정)을 적용 | 적용 법령 판단 오류 | `transitional_rule_error` |

이 세 오류는 모두 **`version_drift_citation`**(정답 `forbidden_citations` 인용)의 하위 분류이며, 질의 메타(`as_of`, `event_date`)만으로 결정론적으로 분류된다 (`src/scorer.py: drift_direction`).

---

## 2. 연구 질문과 기여

### 2.1 연구 질문 (RQ)

| RQ | 질문 | 측정 |
|---|---|---|
| RQ1 | 시점 드리프트는 **검색 채널**과 **생성 채널** 중 어디서 얼마나 발생하는가? | `retrieval_drift_rate`(검색) vs `generation_drift_rate`(생성), Arm 2a/2b/3 비교 |
| RQ2 | **규칙만으로 어디까지** 맞히고 어디서부터 로컬 LLM이 필요한가 — 비용·지연·오인용률의 파레토 경계선은? | Arm 0(BM25+메타데이터) vs Arm 1/2/3의 `citation_em`·`slot_value_em`·`conflict_f1`·latency·token |
| RQ3 | 신·구 조항 및 상·하위(법률–고시) 간 **모순 탐지 F1**은 규칙만으로 어디까지 가능한가? | `conflict_f1`, `conflict_pair_em` (양성 1 + 음성 1 이상, 언어별) |
| RQ4 | **Violation Count Drift** — 동일 사례 집합에 `T_old`/`T_new`를 적용할 때 집계되는 위반 건수의 **과다(소급 오판)/과소(구법 오적용) 편향**은 모델·검색 방식에 따라 어떻게 달라지는가? | `violation_count_drift_{old,new}` · `violation_bias_{old,new}` · `flip_accuracy` · 2×2 Flip Matrix |
| RQ5 | **버전-인식 이중 채널 검증기(제안 기법)**가 4단 비교에서 오류율·시점 오류·위반 건수 오차를 유의하게 줄이는가? | McNemar (Arm 3 vs 2b/2a), bootstrap 95% CI, Holm 보정 (§11) |

### 2.2 고유 기여 (Novelty — 3가지로 좁힌 쐐기)

1. **N1 — 시점별 위반 건수 오차(Violation Count Drift) 및 감사 보고 데이터 산출(Audit Data Reporting).**
   개별 QA 정답률이 아니라, **동일한 행위 사례 집합**에 `as_of = T_old`와 `as_of = T_new`를 각각 질의했을 때
   집계되는 **위반 건수의 오차와 부호 있는 편향**을 정량화한다.
   `violation_bias > 0`(과다 판정)은 *신법 소급 오판 위험*을, `violation_bias < 0`(과소 판정)은 *구법 오적용 위험*을 뜻한다.
   이는 “몇 문항 맞혔는가”가 아니라 **“감사 보고서에 몇 건의 위반이 잘못 집계되는가”**를 묻는 실무 지표다.
2. **N2 — 부칙 경과규정(Transitional Clauses) + 상·하위 법령(법률–고시) 시점 충돌.**
   `event_date`(사건일) vs `as_of`(처리일)의 분리, 시행일 직후 경과규정 예외, 법률–고시 간 수치 모순을 1급 평가 대상으로 삼는다.
   가장 가까운 경쟁 연구인 **LawInForce-eCFR이 원문에서 명시적으로 제외한 영역**(“retroactivity, transition clauses, tolling, and multi-rule statutory interpretation are left outside the benchmark”)을 정면으로 다룬다.
3. **N3 — 한·영 이중 관할권 × 완전 오프라인 최신 오픈 모델 × 4단 비교 매트릭스 × LLM-as-judge 0회·SHA-256 봉인 재현성.**
   한국 법령 3종 + NIST CSF 1.1/2.0 + EU NIS1/NIS2, 집 PC Ollama의 최신 오픈 모델(Gemma 4·Qwen 4, 태그 자동 탐지), `think: off` vs `high`,
   Arm 0(순수 규칙) / Arm 1(장문 컨텍스트) / Arm 2(표준 RAG: 혼재·단순 날짜 필터) / Arm 3(하이브리드 이중 채널 검증기).

---

## 3. Related Work 및 차별화 (투고 전 DOI·서지 재확인 필요)

### 3.1 직접 경쟁 연구 (2025–2026)

| 연구 | 무엇을 했는가 | 우리와의 차이 / 빈자리(우리가 채우는 것) |
|---|---|---|
| **LawInForce-eCFR** — Yao et al., *AACL 2026* (`https://doi.org/10.18653/2026.aacl-long.42`) | 미국 eCFR의 **수치 임계치 변경·answer flip** 진단 | 논문이 **“retroactivity, transition clauses, tolling, and multi-rule statutory interpretation are left outside the benchmark”라고 명시 제외**함. 우리는 ① 부칙 경과규정·상하위 법령 충돌을 평가 대상에 포함(N2), ② 개별 answer flip이 아니라 **집계 위반 건수 편향(Violation Count Drift)** 과 감사 보고 관점을 정량화(N1), ③ 한국어 법령 + EU NIS2 이중 관할권·오픈 로컬 모델·이중 채널 검증기(N3) |
| **FiscalQA Pro** — Cymbler et al., *PMLR v356*, 2026-12-04 (`https://proceedings.mlr.press/v356/cymbler26a.html`) | 프랑스 세법 32,436 버전, **결정론적 regex/numeric 채점**(LLM-as-judge 배제) | 단일 국가 세법 QA 정답률 중심. 시점 드리프트의 방향성(stale/retroactive/transitional)·부칙 경과규정·상하위 법령 충돌·**위반 건수 집계 편향**·이중 채점(검색+생성) 없음. 우리는 동일하게 결정론적 채점을 쓰되 **감사 보고용 집계 지표**로 확장 |
| **Asking For An Old Friend** — Büttner & Habernal, *arXiv:2605.23497v3*, 2026-12-21 (`https://arxiv.org/html/2605.23497v3`) | 독일 법령 312문항, post-cutoff staleness vs recency bias, OpenAI/Anthropic/DeepSeek + **LLM-as-a-judge** | ① LLM-judge 의존 → 우리는 규칙 기반 100% 결정론, ② 단일 언어·단일 관할, ③ QA 정답률 중심으로 **시점별 위반 건수 오차·2×2 판정 전이 행렬**이 없음, ④ **부칙 경과규정·상하위 충돌** 없음, ⑤ 폐쇄 상용 모델 vs 우리는 완전 오프라인 오픈 모델 |
| **Ontology-Driven Legal Rule Auditor** — Akremi, *MDPI Computers* 2026-07-24 (`https://www.mdpi.com/2073-431x/15/8/471`) | 온톨로지 기반 법규 감사(룰 검증) | 온톨로지·규칙 단독 접근. 검색·생성 이중 채널 드리프트, 로컬 LLM 4단 비교, 부칙·상하위 시점 충돌·Flip Matrix 없음 |
| **RCEF** — Garg & Esposito, *SSRN* 2026-07-09 (`https://doi.org/10.2139/ssrn.7111899`) | AP/AVR/VSA/TSA 지표로 규제 변경 영향 평가 | 규제 변경 *영향 평가* 프레임워크. LLM-RAG 시점 오류의 실증 벤치마크·결정론적 QA 채점 세트가 아님 |

### 3.2 기존(2025–2026 상반기) 참조 연구

| 연구 | 무엇을 했는가 | 차이 |
|---|---|---|
| 법령 지식그래프 — *IPM* 2025 (`10.1016/j.ipm.2025.104082`) | 개정 이력(KG) 저장·질의 | 개정 이력 *저장*에 초점. 이중 시점 QA에서의 검색·생성 드리프트·모순 탐지·위반 건수 편향 없음 |
| **MIKA** — *IPM* 2026 (`10.1016/j.ipm.2026.105257`) | RAG 검증(단일 시점 필드 충실도) | 단일 시점 필드 충실도. 시점 드리프트·부칙·상하위 충돌 없음 |
| **Forgetting-by-Design** (`10.1145/3805712.3808545`) | 삭제 감사(철회 준수) | 철회 준수 중심. 시점별 유효 버전·경과규정·위반 건수 집계와 무관 |

### 3.3 포지셔닝 한 문장

> “LawInForce-eCFR·FiscalQA Pro·Asking For An Old Friend가 각각 *answer flip*·*단일국가 QA 정답률*·*staleness 편향(LLM-judge)*에 머문 자리에서,
> 본 연구는 **부칙 경과규정과 상·하위 법령 시점 충돌을 포함한 이중 시점 규제 QA**에서 **집계 위반 건수 편향(Violation Count Drift)** 과 **2×2 판정 전이 행렬**을 결정론적으로 측정하고, **오프라인 오픈 모델 4단 비교 + 버전-인식 이중 채널 검증기**로 그 오류를 줄이는 정량적 경계선을 제시한다.”

---

## 4. 저널 적합성 게이트 (투고 전 최신 Aims & Scope·APC 재확인)

| 순위 | 저널 | 왜 맞는가 (scope fit) | 예상 심사 지적 | 대비 | 탈락 트리거 |
|---|---|---|---|---|---|
| 1 | **IPM** (Elsevier, SCIE Q1, 구독형 $0) | 정보검색(IR)·NLP·평가 방법론; RAG 검증·법령 IR 논문이 실제 게재됨(§3.2 IPM 2025·2026) | “왜 일반 규제 문서로 일반화되는가”, “결정론적 채점의 타당도”, “데이터 규모” | N1~N3 쐐기, McNemar+bootstrap, 600~1,000+ QA, 코드·매니페스트 공개 | 데이터 규모 600 미만, 단일 언어만, 선행연구 차별화 부재 |
| 2 | **KBS** (Elsevier, SCIE Q1) | 지식 기반 시스템·규칙+LLM 하이브리드(우리의 Arm 0/3 하이브리드 구조) | “시스템 기여가 어디인가” — verifier 알고리즘·파레토 경계선 강조 | §6 매트릭스, §9 지표, 검증기 통계 | 하이브리드 시스템 기여가 약하게 서술될 때 |
| 3 | **ESWA** (Elsevier, SCIE Q1) | 응용 전문가 시스템·실무 평가 | “실무 적용 근거” — 감사 보고 데이터(Audit Data Reporting) 서술 | §1·§7.3 실무 프레임 | 이론적 신규성이 약하게 보일 때 |

게이트 체크리스트: ① scope 키워드(IR/RAG/retrieval-augmented generation, temporal reasoning, legal informatics, evaluation) ② 데이터·코드 공개 + SHA-256 ③ 600~1,000+ 표본·양언어 ④ 관련연구 차별화 표 ⑤ Limitations 정직 명시 ⑥ Abstract·Cover letter에 N1~N3 명문화.

---

## 5. 데이터 명세

### 5.1 대상 규제 문서 (5종, 한·영 이중 관할권)

| # | 문서 | 관할 | 버전/시점 | 왜 이 문서인가 | 주요 변경 유형 | 수집 출처 |
|---|---|---|---|---|---|---|
| 1 | 「개인정보 보호법」 | KR | 3개 시점: 2023 전면 개정 전 → 개정 후 → 2026-09-11 시행본 | 시행일·부칙 경과규정·신설/삭제·수치 변경이 모두 존재하는 대표 법률 | 개정·신설·삭제·수치·경과규정 | law.go.kr 연혁·신구법 비교 |
| 2 | 「개인정보의 안전성 확보조치 기준」(개인정보보호위원회 고시) | KR | 상위 법률 개정과 교차하는 시점 | **하위 고시 vs 상위 법률의 시점 충돌** 템플릿 | 고시 개정·수치 불일치 | 개인정보보호위원회 고시·국가법령정보센터 |
| 3 | 「전자금융거래법」·「전자금융감독규정」 | KR | 개정 전·후 다중 시점 | 법률–시행령/감독규정 계층에서 기한·수치 변경 | 기한·수치·의무 | law.go.kr / 금융위 고시 |
| 4 | NIST `CSF 1.1` → `CSF 2.0` (2024-02) | US (연방) | 2버전 | **Govern 기능 신설**, ID 개편(예: `ID.AM-1`→`ID.AM-01`), 삭제(`DE.DP-*`)가 명확 → 결정론적 diff 골드 | 신설·이름변경·삭제 | NIST CSF PDF(1.1 / 2.0) |
| 5 | EU `NIS1` (Directive 2016/1148) → `NIS2` (Directive 2022/2555) | EU | 2버전 | **보고 기한 24h/72h/1개월, 과징금 한도** 등 수치가 명확 | 수치·기한·적용범위 | EUR-Lex 원문 |

> 각 레코드의 `source_url`, `published_date`, `effective_from`, `effective_to`(half-open), `supersedes`/`superseded_by`, `parent_doc_id`, `addendum_transition`(부칙 경과규정 요약, 원문 인용)을 반드시 채운다 (`src/schemas.py: DocumentVersion`).

### 5.2 질의 유형 (5종: 4개 핵심 유형 + `violation_flip` 짝)

| qtype | 정의 | 정답(gold) 결정 | 예시 형태 |
|---|---|---|---|
| `new_or_deleted` | 신설·삭제 조항/기능 | 신설 → 신버전 조항 인용, 삭제 → 삭제된 구버전 조항 인용(`allow_superseded_citations=true`) | “2026-09-11 시행본에서 신설된 OO 조항은?” |
| `numeric_deadline_change` | 수치·기한 변경 | 최신·특정 시점의 값 슬롯(number) + 해당 버전 조항 인용 + 구버전 조항 `forbidden` | “최신 기준 통지 기한은 몇 시간인가?” |
| `effective_date_applicability` | 시행일·적용 여부 (as-of 포함) | `as_of` 당시 유효 버전(시행일 경계·폐지일·**부칙 경과규정** `event_date`) | “2025-06-01 기준 기한은?”, “2026-09-15 사건을 2026-11-01에 처리하면?” |
| `conflict_detection` | 신·구 / 상·하위(법률–고시) 모순 여부 | `conflict_expected`(true/false) + true면 `conflict_pair`(정확히 2조항), 슬롯에 양쪽 수치 | “최신 기준 상위 규정 제3조와 하위 고시 제2조가 모순되는가?” |
| **`violation_flip`** | 동일 행위 사례의 `T_old`/`T_new` 판정 (2×2 Flip Matrix용 짝) | `flip_case_id` + `flip_side(old/new)` + `gold.violation_expected`(bool); 양쪽 `as_of`는 각 시점 유효 버전 | “50시간 뒤 통지 — 2023-06-01 기준 위반인가? 2025-06-01 기준 위반인가?” |

### 5.3 QA 생성 파이프라인 (자동 diff + 결정론적 규칙, 표본 600~1,000+ 목표)

```
raw HTML/PDF (data/raw, 해시 기록)
  → 조항 단위 파싱(제N조/항, heading, text, effective_from/to, 부칙 문구)  → provisions.jsonl
  → 버전 쌍 diff (신설/삭제/수치변경/문구변경)                          → diff 후보표
  → QA 후보 자동 생성 (템플릿 + 값 슬롯)                                → qa_candidates.jsonl
  → 결정론적 규칙 검증(모호성 필터·참조 무결성·gold 재계산 일치)         → qa_pairs.jsonl (동결 + sha256)
```

**골드 결정 규칙(전부 결정론적)**

1. **유효 버전 집합**: `valid_version_ids(ref_date, event_date) = {v | v 시행 중 at ref_date} ∪ {v | v 시행 중 at event_date}` (half-open: `effective_from <= d < effective_to`, `effective_to=None`은 개방).
2. **정답 인용 집합**: 해당 조항의 유효 버전 조항(신설/삭제는 예외 플래그). `conflict_detection`은 모순 쌍 2조항.
3. **`forbidden_citations`**: 같은 사안의 **다른 버전 조항** 중 정답 시점에 유효하지 않은 것(질의 방향에 따라 구버전 → stale-law, 신버전 → retroactive-law, 부칙 사건 → transitional-rule).
4. **충돌**: 상위 문서(부모)와 하위 문서(자식) 또는 연속 버전에서 같은 슬롯(수치·기한) 값이 **다르면** conflict=true + pair=두 조항; 같으면 false.
5. **abstain**: `as_of`가 최초 시행일 이전이거나 문서 범위에 유효 조항이 없으면 `abstain_expected=true` (표본 3~5%).
6. **모호성 필터(후보 폐기)**: ① gold가 규칙으로 확정 불가 ② 같은 질문에 둘 이상의 유효 조항이 동일 점수로 경합 ③ 조항 텍스트에 수치·날짜가 없는데 수치 슬롯을 요구 ④ `as_of` 경계에서 조항 자체가 부분 개정으로 분할됨 ⑤ 언어 불일치.
7. **`violation_flip` 짝 생성**: 수치 규칙("N시간 이내", "N일 이내", "within N hours")이 **수치·기한·의무 변경**으로 뒤집히는 조항을 대상으로, `T_old`/`T_new` 각 시점에 대해 고정된 행위값(예: 통지까지 50시간)을 적용해 gold `violation_expected`를 결정론적으로 계산. 각 쌍은 `flip_case_id`로 연결되고, 양쪽 모두 동일한 `doc_scope`·`slot_types={"violation": "yesno"}`를 가진다. 목표: 50~150 사례 (100~300문항).
8. **표본 목표(합계 600~1,000+문항)**: `new_or_deleted` 15%, `numeric_deadline_change` 25%, `effective_date_applicability` 25%(as-of + 부칙 포함), `conflict_detection` 15%, `violation_flip` 20%; 한국어:영어 ≈ 6:4 ~ 5:5.

**동결(freeze)**: `data/processed/{documents,provisions,qa_pairs}.jsonl` 생성 후 `sha256`를 `run_config.json`·`repro_manifest.json`에 봉인. 생성을 마친 뒤에는 질문·골드를 수정하지 않는다(변경 시 새 버전 태그).

---

## 6. 이중 시점(Bi-temporal) 모델 — 정의와 관례

| 기호 | 의미 |
|---|---|
| `valid time` | 문서 버전이 시행 중인 구간 `[effective_from, effective_to)` |
| `ref_date` | 질의의 기준 시점 = `as_of` (없으면 `snapshot_date`, 즉 “최신”) |
| `event_date` | 사건·행위 발생 시점 (부칙 경과규정 판단용, 선택) |
| `valid_version_ids` | `in_force(ref_date) ∪ in_force(event_date)` — 정당하게 인용 가능한(및 검색 드리프트 판정에 유효한) 버전 |
| `comparison` 역할 | `conflict_detection`·삭제(`allow_superseded_citations`) 질의에서 비교를 위해 추가되는 직전 버전·계층 상대 버전. **검색 드리프트 계산에서 제외** |
| `forbidden_citations` | 질의 시점에 적용되면 안 되는 조항(구버전/신버전). 인용 시 `generation_drift` |

`VersionGraph` 구현은 `src/version_graph.py`; 사전 필터·검증은 `src/verifier.py`.

---

## 7. 2×2 Flip Matrix & Violation Count Drift (핵심 추가 지표)

### 7.1 행위 사례 집합

- 동일한 행위 사례 `c`(`flip_case_id`)에 대해 두 개의 질의를 만든다: `q(c, T_old)` (`as_of = T_old`), `q(c, T_new)` (`as_of = T_new`).
- 사례는 **수치·기한·의무 변경이 명확한 조항**(예: 유출 통지 기한 72h → 24h → 48h)에 대해 결정론적으로 구성한다: 행위값(예: 50시간 뒤 통지)은 각 시점 기준값과 비교해 판정이 **규제 강화 / 완화 / 불변**으로 나뉘도록 고정한다.
- 각 질의의 gold는 `violation_expected ∈ {true, false}` 와, 판정 근거 조항(`citations`)·금지 조항(`forbidden_citations`: 반대 시점 버전)이다.

### 7.2 판정 전이 4분면

| gold \ (의미) | `legal_to_violation` | `violation_to_legal` | `stable_violation` | `stable_legal` |
|---|---|---|---|---|
| 실무 의미 | **규제 강화**: 과거 적법 → 현재 위반 | **규제 완화**: 과거 위반 → 현재 적법 | 불변 위반 | 불변 적법 |
| 위험 오류 | 신법 소급 오적용(과다) | 구법 잔존 오적용(과소) | 과다/과소 양방향 | — |
| 대조군 목적 | ✔ | ✔ | 판정 안정성 | 판정 안정성 |

각 (arm, model, think) 셀마다 **gold 전이 × 예측 전이** 4×4(+`undetermined`) 행렬을 `summary.md` §2에 자동 생성한다.

### 7.3 핵심 지표 정의

- **시점별 위반 건수 오차(Violation Count Drift)**

  ```
  ViolationCountDrift(T) = | Σ_{c∈C} 1[pred_violation(c, T)=true] − Σ_{c∈C} 1[gold_violation(c, T)=true] |
  ViolationBias(T)        = (예측 위반 건수(T)) − (정답 위반 건수(T))      # 부호 있음
  ```
  - `ViolationBias(T) > 0` : **과다 판정** — 규제를 실제보다 강하게 보아 적법 행위를 위반으로 집계(소급 오판 위험).
  - `ViolationBias(T) < 0` : **과소 판정** — 구법·낡은 기준을 적용해 실제 위반을 놓침(구법 오적용 위험).
  - `total`은 `T_old`·`T_new` 전체 합산 기준. (집계 단위: 사례-시점 1건; 같은 사례의 두 시점은 서로 독립이 아니므로 bootstrap 시 사례 단위로 묶는다 §11.)
- **판정 전이 정확도(Flip Accuracy)**

  ```
  flip_accuracy(cell) = (# cases where pred(T_old)=gold(T_old) AND pred(T_new)=gold(T_new)) / (# paired cases)
  flip_direction_accuracy(cell) = 같은 비율, 단 gold 전이가 뒤집히는 사례(legal_to_violation ∪ violation_to_legal)만
  ```
- 보조: `violation_accuracy`(사례-시점 단위 정확도), `violation_false_positive` / `violation_false_negative` 태그(Error Taxonomy).

### 7.4 감사 보고 데이터 산출(Audit Data Reporting) 예시

| 지표 | Arm 2b (표준 RAG) [가정 예시] | Arm 3 (제안 기법) [가정 예시] | 해석 |
|---|---|---|---|
| `violation_bias(old)` | −3 | 0 | 표준 RAG는 과거 시점에서 위반을 3건 놓침 |
| `violation_bias(new)` | +2 | 0 | 표준 RAG는 현행 시점에서 2건을 과다 집계(소급 오판) |
| `flip_accuracy` | 낮음 | 높음 | 전이 판정 정확도 |

> 위 표는 지표 사용법 설명용 **가정 예시**이며 실제 실험 결과가 아니다. 실제 수치는 본실험 후 `summary.md` §2·§3에서 산출한다.

---

## 8. 4단 비교 매트릭스 × 모델 × Thinking 모드

### 8.1 Arm 정의

| Arm | 검색 | 생성 | 핵심 통제 |
|---|---|---|---|
| **0** `arm0_rule` | BM25(조항 단위) + `VersionGraph` 메타데이터 필터(유효 버전만; 충돌 질문은 비교 버전 포함) | 정규식·키워드 추출, 규칙 기반 모순(수치 불일치)·위반 판정(`act > limit`) | 벡터 DB·LLM 미사용 — “규칙만으로 어디까지” |
| **1** `arm1_longcontext` | 없음 — 범위 문서의 전 버전 원문을 `--max-context-chars`까지 컨텍스트로 | 로컬 LLM (`think off` / `high`) | 검색 채널 없음(검색 드리프트 = n/a) |
| **2a** `arm2a_rag_mixed` | 로컬 임베딩 RAG(전 버전 혼재; 필터 없음) 또는 BM25 폴백 | 로컬 LLM | 표준 RAG의 기준선 |
| **2b** `arm2b_rag_datefilter` | 표준 RAG + **단순 날짜 필터** `effective_from <= ref_date` (폐지일·부칙·상하위 무시) | 로컬 LLM | “최신성 필터를 붙였다”는 흔한 실무 대응의 한계 |
| **3** `arm3_version_aware` **제안** | 로컬 임베딩 RAG + **버전 그래프 Pre-filter** (유효 버전만 `retrieved`; 충돌·삭제 질의는 비교 버전 `comparison` 역할로 추가) | 로컬 LLM + **결정론적 Post-verifier** + 1회 교정 재시도 + 보수 정책(위반 인용 제거·충돌 철회·보류) | 이중 채널 검증 |

### 8.2 모델·모드

- **모델**: 집 PC Ollama의 **Gemma 4** · **Qwen 4** — 태그 하드코딩 금지. `/api/tags`에서 family(gemma/qwen)별 최신 `modified_at` 태그를 자동 선택하고 `/api/show` 요약(family·parameter_size·quantization·context_length·capabilities)을 `run_config.json`·매니페스트에 기록. 필요 시 `--models gemma4:xxb,qwen4:xxb`로 명시 가능.
- **Thinking 모드**: `--thinks off,high` (Ollama `think: false | "high"`). 응답의 `thinking` 필드는 채점에 사용하지 않는다.
- **임베딩**: `ollama pull bge-m3`(오프라인 다국어) — 없으면 BM25 폴백(`retriever` 기록). `--retriever dense_ollama|bm25|hash`.
- **빠른 1차 실행(선택)**: `--smoke --arms 0,2b,3 --thinks off --limit 2` → 이후 전체.

### 8.3 출력 JSON 스키마 (`ModelAnswer`, LLM이 반환해야 하는 유일한 형식)

```json
{
  "answer": "string (질문 언어)",
  "citations": [{"version_id": "…", "provision_id": "…"}],
  "slots": {"slot_key": "number|date|text|yesno 정규화 값"},
  "conflict": false,
  "conflict_detail": [{"version_id": "…", "provision_id": "…"}],
  "abstain": false,
  "violation": null,
  "confidence": 0.0
}
```

- 모든 키 필수(`violation`은 non-flip 문항에서 `null`), 추가 키는 무시하되 필수 키 누락·타입 오류는 `schema_invalid`.
- 시스템 프롬프트 규칙: 컨텍스트 식별자만 인용, 기준일에 유효한 버전만, `event_date`·부칙이 있으면 종전 규정, 모순은 `conflict_detail` 정확히 2개, 근거 없으면 `abstain`, 슬롯 타입 정규화, `violation_flip`이면 `violation` true/false.
- 프롬프트에는 정답·forbidden 정보가 포함되지 않는다(`src/prompts.py`).

### 8.4 제안 기법(Arm 3) 알고리즘

```
Input: query q (question, qtype, as_of, event_date, slot_types, doc_scope)
1. [Pre-retrieval / Channel 1]
   valid   ← VersionGraph.valid_version_ids(ref_date, event_date)
   allowed ← valid ∪ (comparison_version_ids(doc_scope, ref_date) if qtype=conflict_detection or allow_superseded)
   cands   ← provisions(doc_scope, version ∈ allowed)  # role: retrieved / comparison
   ranked  ← Retriever.search(q.question, cands)[:top_k]
2. [Generation]
   messages ← prompt(q, ranked, addendum_notes)
   for attempt in 1..1+max_retries:
       raw ← LLM.chat(messages, think, temperature=0, seed)
       pred, err ← parse_model_answer(raw)
       violations ← ["SCHEMA_INVALID"] if pred is None else verify_prediction(pred, ctx, evidence=cands)
       if violations and attempt ≤ max_retries:
           messages ← base + repair_message(raw, violations)
           continue
       break
3. [Post-generation / Channel 2 — deterministic verifier]
   verify_prediction checks:
     UNKNOWN_CITATION · OUT_OF_WINDOW_CITATION · MISSING_CONFLICT_PAIR ·
     MISSING_CITATION · ABSTAIN_WITH_CITATIONS · NO_EVIDENCE_ANSWERED · UNGROUNDED_SLOT
   if violations remain after retries: enforce_policy
     strip out-of-window citations; conflict w/o valid pair → conflict=false;
     no remaining citation → abstain (verifier_abstain) & flagged record
```

**원리**: 검색 단계에서 구버전이 들어오는 것을 원천 차단하고(검색 채널), 생성된 답변의 인용·슬롯·모순 페어를 버전 그래프와 인용 원문에 비추어 기계 검증(생성 채널)한다. 두 채널의 오류를 분리 측정(`retrieval_drift_rate` vs `generation_drift_rate`)해 **“규칙만으로 충분한 지점”과 “LLM이 필요한 지점”** 을 파레토 곡선(오인용률 × latency × token)으로 제시한다.

---

## 9. 평가 지표 정의식 (전부 `src/scorer.py` 구현)

| 지표 | 정의식 / 규칙 |
|---|---|
| `citation_em` | `pred_citations (set) == gold_citations (set)` — (version_id, provision_id) 쌍 비교 |
| `citation_precision/recall/f1` | 집합 기반 micro P/R/F1 (원소 단위 평균) |
| `retrieval_drift_rate` | `|{r ∈ retrieved : role='retrieved' ∧ ¬in_force(r)}| / |{r : role='retrieved'}|` (비교 역할 제외; Arm 1은 n/a) |
| `generation_drift_rate` | `1[pred_citations ∩ forbidden ≠ ∅ ∨ pred_conflict_detail ∩ forbidden ≠ ∅]`의 평균 |
| `stale_law_error_rate` | 위 드리프트 중 `as_of is None`(최신 질의) 문항에서 |
| `retroactive_law_error_rate` | 위 드리프트 중 `as_of 있음 ∧ event_date 없음` |
| `transitional_rule_error_rate` | 위 드리프트 중 `event_date 있음` |
| `slot_value_em` | `∀k ∈ required_slots: norm(pred.slots[k], type_k) == norm(gold[k], type_k)` — number(숫자만·1,000→1000·24.0→24), date(→YYYY-MM-DD), yesno(→yes/no), text(NFC·소문자·구두점/공백 제거) |
| `conflict_f1` | 이진 분류 micro-F1: `2TP/(2TP+FP+FN)` (전체 문항 기준) |
| `conflict_pair_em` | gold 양성 문항에서 `conflict=true ∧ set(conflict_detail)==set(conflict_pair)` |
| `abstain_accuracy` | `pred.abstain == gold.abstain_expected` 전체 비율 |
| `schema_invalid_rate` | 파싱/검증 실패(재시도 후) 비율 |
| `violation_accuracy` | `pred.violation == gold.violation_expected` (violation_flip 문항) |
| `violation_count_drift_{old,new,total}`, `violation_bias_{old,new,total}` | §7.3 |
| `flip_accuracy`, `flip_direction_accuracy` | §7.3 |
| `error_item_rate` | CORE_ERROR_TAGS 중 하나 이상을 가진 문항 비율 |
| `mean_latency_s`, `prompt_tokens`, `completion_tokens` | 비용·지연 파레토 |

---

## 10. Error Taxonomy (결정론적 다중 태그, `src/scorer.py: ERROR_TAGS`)

| 태그 | 부여 규칙 |
|---|---|
| `schema_invalid` | 스키마 검증 실패(재시도 후에도 실패 포함) |
| `missed_abstain` | gold abstain=true인데 abstain=false |
| `false_abstain` | gold abstain=false인데 abstain=true |
| `version_drift_citation` | 예측 인용(또는 conflict_detail) ∩ `forbidden_citations` ≠ ∅ |
| `stale_law_error` | `version_drift_citation` ∧ `as_of=null` |
| `retroactive_law_error` | `version_drift_citation` ∧ `as_of≠null ∧ event_date=null` |
| `transitional_rule_error` | `version_drift_citation` ∧ `event_date≠null` |
| `missing_citation` | gold citations 있음 ∧ 예측 citations 없음 ∧ abstain=false |
| `wrong_citation` | 예측 citations 있음 ∧ citation_em=false ∧ (드리프트 아님) |
| `slot_value_mismatch` | required_slots 있는데 slot_value_em=false |
| `missed_conflict` | gold conflict=true ∧ 예측 conflict=false |
| `false_conflict` | gold conflict=false ∧ 예측 conflict=true |
| `conflict_pair_mismatch` | gold conflict=true ∧ 예측 conflict=true ∧ pair 불일치 |
| `violation_false_positive` | gold violation=false인데 예측 true/미정 |
| `violation_false_negative` | gold violation=true인데 예측 false/미정 |
| `ungrounded_slot` | 검증기 최종 위반에 `UNGROUNDED_SLOT` 포함 |
| `retrieval_drift_exposed` | `retrieval_drift_rate > 0` (진단 태그, 답 오류 아님) |
| `verifier_repair_triggered` | 검증기 시도 ≥ 2 (진단 태그) |
| `verifier_flagged` | 재시도 후에도 최종 위반이 남음 (진단 태그) |

`CORE_ERROR_TAGS`(답 오류) = 위 중 `retrieval_drift_exposed`·`verifier_*` 제외. `summary.md` §5에 태그 × Arm 빈도표가 자동 생성된다.

---

## 11. 통계 검정

- **짝지은 이진 비교 (Arm 3 vs Arm 2b, Arm 3 vs Arm 2a, Arm 3 vs Arm 1): McNemar 검정.** 같은 (model, think, qa) 쌍에서 correct/incorrect를 비교. 소표본은 **exact binomial**(불일치 쌍 `b, c` 중 `min(b,c) ~ Binomial(b+c, 0.5)` 양측) 사용. 다중 비교는 **Holm–Bonferroni** 보정(4개 비교 → α/4 단계별).
- **95% 신뢰구간: paired cluster bootstrap** — QA 문항이 아니라 **사례(cluster) 단위**로 리샘플(같은 `flip_case_id`의 old/new, 같은 문서·조항의 파생 문항을 함께 묶음). 10,000회, seed 42. 지표: `generation_drift_rate` 차이, `citation_em` 차이, `violation_count_drift` 차이, `flip_accuracy` 차이.
- **표본력 메모**: N=600~1,000, 쌍별 일치율 60~70% 가정 시 difference ≈ 4~6pp를 80% power(α=0.05)로 탐지 가능. (분석 스크립트는 결과 확정 후 `tools/analyze_stats.py`로 추가 예정 — 현재 스캐폴드에는 지표 집계까지만 구현.)
- 보고 형식: `지표 [95% CI], p (McNemar exact), p_Holm`, 효과크기 = 위험차(RD) + Cohen's h.

---

## 12. 통제·재현성 프로토콜

| 항목 | 값 / 처리 |
|---|---|
| 디코딩 | `temperature 0`, `seed 42`, `num_ctx 8192`, `num_predict 1024`, `format="json"` |
| 검색 | `top_k 5`, `semantic: dense_ollama(bge-m3)`(없으면 BM25 폴백, 기록), Arm 1 `max_context_chars 24000` |
| 검증기 재시도 | `max_retries 1` (검증 위반 시 교정 메시지 1회; 스키마 오류도 동일) |
| 기준일 | `--snapshot-date`(실행일 고정값을 run_config에 기록) |
| 모델 | 자동 탐지 태그·digest·quantization·capabilities를 run_config·manifest에 기록 |
| 데이터 | `documents/provisions/qa_pairs.jsonl` SHA-256을 run_config에 기록 |
| 산출물 | `runs/<run_id>/{progress.jsonl, live_status.json, summary.md, run_config.json, repro_manifest.json}` |
| 봉인 | `tools/capture_repro.py` (OS/CPU/RAM/GPU, pip freeze, git, ollama list/show, seed, hashes) |
| 무결성 | `tools/verify_integrity.py` (스키마, 중복, 누락 슬롯, 비정상 중단, 해시) |
| 브랜치 | 문서·스캐폴드 = `main`; 집 PC 실행 결과 = `exp/windows-run` |
| 재실행 | `--resume` (완료 키 스킵, 잘린 마지막 줄 자가 복구) |

---

## 13. Limitations (정직 명시 — 논문 Limitations 절 초안)

1. **결정론적 채점의 한계**: 인용 집합·슬롯 값·모순 플래그·위반 불리언만 채점하며 자유 서술(`answer`)의 의미적 정확성은 채점하지 않는다. 표현이 달라도 슬롯이 같으면 통과하지만, 올바른 내용을 다른 슬롯 표기로 쓰면 오답 처리될 수 있다(타입 정규화로 완화). 정답 텍스트의 동의어·패러프레이즈는 다루지 않는다.
2. **골드의 규칙 기반 큐레이션 편향**: 골드는 자동 diff + 규칙으로 생성되므로, 규칙이 포착하지 못하는 복합 해석(예: 판례·해석례에 의존하는 적용)은 표본에서 제외된다. 이는 “모호한 자유 해석 배제”라는 재현성 장점과 함께 **범위의 협소함**을 낳는다.
3. **충돌(conflict)의 정의**: 수치·기한 불일치라는 좁은 정의를 사용한다. 법리적으로 상위법·하위법의 충돌 여부는 더 복잡할 수 있다.
4. **부칙 경과규정 파싱**: 부칙 문구에서 경과규정을 추출·요약하는 과정은 규칙 기반이며, 원문 인용을 `addendum_transition`에 보존하되 해석 오류 가능성이 있다.
5. **표본 규모·구성**: 600~1,000문항은 문서 5종에 한정되며, 관할(한국·미국 연방·EU 지침) 일반화에는 한계가 있다. EU NIS2는 회원국 전환법 차이를 다루지 않는다.
6. **로컬 오픈 모델·양자화**: 성능은 하드웨어·양자화(quantization level)·Ollama 버전·컨텍스트 길이에 의존한다. 매니페스트로 조건을 고정하나 다른 장비에서의 재현은 동일 모델 태그·양자화가 전제된다. `think: high`는 모델 capability에 따라 저하·미지원 가능.
7. **인간 평가자 0명**: LLM-as-judge 편향·비결정성은 배제했으나, 사람의 주관적 정답 판단과의 상관은 검증하지 않았다.
8. **공개 데이터**: 저장소의 `data/samples`는 합성 예시이며(실제 법령 아님), 실데이터는 수집 스크립트·출처·해시로 재현해야 한다. 원문 저작권(공공누리 등)에 따라 일부만 공개될 수 있다.
9. **통계**: McNemar·bootstrap은 문항 간 독립을 가정하지 않도록 사례 단위로 묶지만, 동일 조항에서 파생된 문항 간 잔여 상관은 완전히 제거되지 않는다.

---

## 14. 파일 맵 (구현 ↔ 설계)

| 설계 항목 | 구현 |
|---|---|
| 스키마 (§5, §8.3) | `src/schemas.py` |
| 버전 그래프 (§6) | `src/version_graph.py` |
| Pre-filter·Post-verifier (§8.4) | `src/verifier.py` |
| Arm 0 (§8.1) | `src/rule_baseline.py` |
| 검색 백엔드 (§8.2) | `src/retrieval.py` |
| 프롬프트 (§8.3) | `src/prompts.py` |
| LLM 클라이언트·모델 자동 탐지 | `src/ollama_client.py` |
| 채점·Taxonomy·Flip Matrix (§7, §9, §10) | `src/scorer.py` |
| 러너·실시간 진행·resume (§12) | `src/run_experiment.py` |
| 봉인·무결성 (§12) | `tools/capture_repro.py`, `tools/verify_integrity.py` |
| 샘플 데이터 | `data/samples/`, `tools/make_sample_data.py` |
| 집 PC 실행 프롬프트 | `docs/OPENCODE_PROMPT.md` |

---

## 15. 다음 단계

1. 집 PC OpenCode에서 `docs/OPENCODE_PROMPT.md` 실행 → 실데이터 수집·QA 600~1,000+ 구축(`exp/windows-run`) → 스모크 → 본실험.
2. `summary.md` 결과로 `tools/analyze_stats.py`(McNemar exact · cluster bootstrap · Holm) 추가 및 표·그림 생성.
3. IPM 투고 초안: Abstract→Introduction(§1)·Related Work(§3)·Method(§6/§8.4)·Experiments(§8–§11)·Limitations(§13).
4. 심사 대비: 데이터 규모·결정론적 채점 타당도·한계 1·2·6에 대한 반박·보강 스크립트 사전 준비.
