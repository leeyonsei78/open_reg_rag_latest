# EXPERIMENT_DESIGN v0.2 — open_reg_rag_latest

> **Transitional-Provision-Aware Regulatory RAG: Applicable-Version Errors under 부칙 경과규정 and Statute–Notice Hierarchies,
> with an Oracle-vs-Extracted Metadata Ablation**
>
> 목표 저널: ① **Information Processing & Management (IPM)** ② **Artificial Intelligence and Law** ③ **Knowledge-Based Systems (KBS)**
> (세 곳 모두 구독형 경로로 APC 없이 투고할 수 있는지, 최신 IF·JCR 사분위는 투고 직전에 저널 사이트에서 다시 확인)
> 저자: 단독 저자 · Independent Researcher
> 상태: **설계 v0.2 (이 브랜치는 문서만 고침 — 코드는 아직 v0.1)**. 코드 반영 항목은 §14, 실행 순서는 §15.

---

## 0. v0.1 → v0.2 변경 요약 (왜 바꿨는가)

v0.1을 Q1 투고 기준으로 검토한 결과, 그대로 실행하면 데스크 리젝트 위험이 높다고 판단해 아래 다섯 가지를 고쳤다.

| # | v0.1의 문제 | v0.2의 조치 | 해당 절 |
|---|---|---|---|
| D1 | **순환 설계**: 정답의 유효 버전·`forbidden_citations`와 Arm 0·Arm 3의 사전 필터가 같은 `VersionGraph` 메타데이터(시행일·폐지일)를 써서, 두 Arm의 시점 오류가 구조상 0%가 됨 | 메타데이터를 **세 조건**(oracle / 원문에서 자동 추출 / 없음)으로 나누고, 제안 기법의 주 결과는 **자동 추출 메타데이터**로 보고. oracle은 상한선(upper bound)으로만 사용 | §7 |
| D2 | **신규성 겹침**: 2026년 버전형 법령 RAG 연구(FiscalQA Pro, LawInForce-eCFR, Asking For An Old Friend, NitiBench+, CALRK-Bench, Akremi 2026)와 "결정론적 채점·버전 인식 검색·사전필터+사후검증" 주장이 겹침 | 기여를 **부칙 경과규정 + 법률–고시 계층 충돌 + 감사용 오판(FP/FN) 지표**로 좁힘. 결정론적 채점과 버전 필터 자체는 기여로 주장하지 않음 | §2, §3 |
| D3 | **부칙 처리 약함**: `valid_version_ids = in_force(as_of) ∪ in_force(event_date)`라 경과규정 문항에서 신·구 버전이 모두 "유효"로 계산되고, 정답의 `forbidden`과 지표가 서로 다른 규칙을 씀. 사람이 쓴 부칙 요약이 모든 LLM 프롬프트에 들어가 정답 힌트가 됨 | 부칙을 **유형 라벨**(종전 규정 적용 / 신법 적용 / 유리한 규정 / 조항별 시행일 / 유예·특례)로 구조화하고, 적용 버전을 그 규칙으로 하나만 결정. 프롬프트에는 **부칙 원문**만 넣고, 요약 제공은 별도 절제(ablation) 조건으로 분리 | §5.4, §6 |
| D4 | **사람 검증 0명**을 장점으로 제시 (경쟁 연구는 2인 검증·전문가 검토) | 경과규정·충돌 문항 **전수** + 나머지 **무작위 20%**를 2인이 독립 라벨링하고 κ 보고. 라벨은 실험 전 해시로 봉인 | §5.6 |
| D5 | 실행 계획이 PC 성능 대비 과대(LLM 호출 약 1.3만 회, think high 포함), Arm 1은 `max_context_chars 24000` vs `num_ctx 8192`로 문맥 잘림 위험, 통계 스크립트 미구현 | 주 모델 1개·think off로 본실험, 나머지는 층화 부분집합. **30분 파일럿 게이트**, 토큰 기준 문맥 예산, 사전 등록 태그, `analyze_stats.py` 먼저 구현 | §8.3, §11, §15 |

또한 v0.1 Related Work의 서지 오류(예: "Asking For An Old Friend"의 저자 표기)를 바로잡고, 확인하지 못한 인용은 따로 분리했다(§3).

---

## 1. 실무 동기와 문제 정의

규제 준수 검토·내부 감사·분쟁 대응에서 반복되는 질문은 **"그 행위가 행해진 시점의 규정에 비추어 위반이었는가, 지금 다시 판단하면 어떻게 되는가"** 이다.
적용 규칙은 세 가지다.

- **행위 시법**: 과거 행위의 적법성은 그 당시 시행 중이던 법령으로 판단한다.
- **부칙 경과규정**: 시행일 이후 처리하더라도, 부칙이 정한 조건(예: "이 법 시행 전에 발생한 위반행위에 대해서는 종전의 규정에 따른다")에 따라 종전 규정 또는 신법이 적용된다. 경과규정은 법마다, 조항마다 형태가 다르다.
- **현행 시점 기준**: 현재 진행 중인 의무는 현행 규정으로 판단한다.

시점을 다루지 못하는 RAG·LLM 시스템은 세 가지 오류를 낸다.

| 오류 | 질의 | 무엇이 잘못됐는가 | 실무 결과 | 태그 |
|---|---|---|---|---|
| Stale-Law Error (구법 오적용) | 최신 시점 | 폐지·개정된 구버전 조항 적용 | 현재 위반을 놓침 | `stale_law_error` |
| Retroactive-Law Error (신법 소급 오적용) | 과거 기준일(`as_of`) | 기준일에 시행되지 않던 조항 적용 | 당시 적법한 행위를 위반으로 오판 | `retroactive_law_error` |
| Transitional-Rule Error (경과규정 오적용) | 처리일(`as_of`) + 사건일(`event_date`) | 부칙이 고른 버전이 아닌 버전 적용 | 적용 법령·과징금 기준 등 오판 | `transitional_rule_error` |

이 중 **세 번째 오류는 2026년 경쟁 연구들이 다루지 않거나 명시적으로 제외한 영역**이며(§3), 본 연구의 중심이다.

---

## 2. 연구 질문과 기여

### 2.1 연구 질문 (v0.2)

| RQ | 질문 | 주 지표 |
|---|---|---|
| RQ1 | 로컬 오픈 LLM 기반 RAG는 **부칙 경과규정이 걸린 문항**에서 일반 개정 문항보다 적용 버전을 얼마나 더 자주 틀리는가? 부칙 유형별로 다른가? | 적용 버전 정확도(`applicable_version_acc`), `transitional_rule_error_rate` (부칙 유형별) |
| RQ2 | 그 오류는 **검색 채널**(틀린 버전을 가져옴)과 **생성 채널**(맞는 버전을 받고도 틀린 버전을 인용) 중 어디서 생기는가? | `retrieval_drift_rate` vs `generation_drift_rate` |
| RQ3 | 시점 메타데이터를 **원문에서 자동 추출**했을 때, 버전 인식 파이프라인은 날짜 필터 RAG·다중 버전 인덱스 RAG보다 오류를 줄이는가? **oracle 메타데이터와의 격차(metadata gap)**는 얼마인가? | Arm 3-ext vs Arm 2b/2c (McNemar), Arm 3-oracle − Arm 3-ext |
| RQ4 | **법률–고시(상·하위) 간 수치·기한 충돌**을 시스템이 얼마나 탐지하는가? | `conflict_f1`, `conflict_pair_em` (계층 충돌 문항) |
| RQ5 | 감사 관점에서 위반 판정의 **과다 판정(FP)·과소 판정(FN) 비율**은 Arm·모델에 따라 어떻게 다른가? | `violation_fp_rate`, `violation_fn_rate` (주), 집계 편향 `violation_bias` (보조) |

### 2.2 기여 (v0.2 — 세 가지로 좁힘)

1. **C1 — 부칙 경과규정 유형 라벨이 붙은 한국 규제 이중 시점 벤치마크.**
   개인정보 보호법·개인정보의 안전성 확보조치 기준(고시)·전자금융거래법·전자금융감독규정의 실제 개정 이력에서 부칙을 유형별로 구조화하고(§5.4), 사건일·처리일 분리 문항과 법률–고시 계층 충돌 문항을 만든다. 정답은 규칙으로 생성하되 **2인 독립 검증**을 거친다(§5.6).
2. **C2 — 메타데이터 출처를 분리한 평가 (oracle vs 자동 추출 vs 없음).**
   "버전 필터가 정답 메타데이터를 쓰면 이기는 게 당연하다"는 순환을 피하기 위해, 같은 파이프라인을 세 메타데이터 조건에서 돌려 **메타데이터 추출 오류**와 **버전 선택 오류**를 분리한다(§7). §3.1의 연구들은 버전 메타데이터를 주어진 것으로 두고 평가한다.
3. **C3 — 감사 보고 관점의 오판 지표.**
   같은 행위 사례에 두 시점을 적용했을 때의 판정 전이(2×2 Flip Matrix)와 **과다·과소 판정 비율**을 보고한다. 집계 위반 건수 차이(`violation_bias`)는 과다와 과소가 상쇄될 수 있으므로 보조 지표로만 쓴다.

**기여로 주장하지 않는 것**: 결정론적 채점(FiscalQA Pro가 이미 사용), 버전·날짜 필터 검색 자체(FiscalQA Pro, Asking For An Old Friend, LawInForce-eCFR), 사전필터 + 사후검증 구조 자체(Akremi 2026), 같은 사실에 규정만 바뀌어 답이 뒤집히는 문항 설계(LawInForce-eCFR). 이들은 방법 구성 요소이자 비교 대상으로 쓴다.

---

## 3. Related Work 및 차별화

### 3.1 직접 경쟁 연구 (2026, 서지와 핵심 내용 확인함)

| 연구 | 한 것 | 본 연구와의 관계 |
|---|---|---|
| **FiscalQA Pro** — R. Cymbler, D. Guez, L. Fabre, "Temporal Misgrounding in Legal RAG: A Versioned-Corpus Benchmark for French Tax Law", *Proc. AI for Law Workshop at ICML 2026*, PMLR 356:137–149 (https://proceedings.mlr.press/v356/cymbler26a.html) | 프랑스 조세법전 32,436개 조문 버전(1938–2031), 전문가 검토 209문항(33개 조문), 11개 모델. 정적 현행 RAG 약 2.7% vs 다중 버전 인덱스 검색 약 98.3%(엄격 정답률). 정규식·수치 허용오차로 결정론적 채점, LLM 심판 배제 | 다중 버전 인덱스 검색을 **Arm 2c 비교 기법**으로 재현. 부칙 경과규정·상하위 계층 충돌·메타데이터 추출 오류는 다루지 않음 |
| **LawInForce-eCFR** — Y. Yao, Y. Hu, K. Zhang, Y. Su, J. Ge, Y. Liu, "When the Correct Law Still Fails: A Diagnostic Benchmark for Law-in-Force Retrieval in Versioned Legal RAG", *Proc. IJCNLP-AACL 2026* (Long Papers), pp. 879–893 (https://aclanthology.org/2026.aacl-long.42/) | 사람 검증 805개 eCFR/CFR 개정 쌍(2인 독립 검토, 일치율 95.28%, 3인째 조정), 3,220개 예/아니오 문항(같은 사실값에 규정만 바뀌어 답이 뒤집힘). 오픈 가중치 모델만 사용. AuthorityFirst-RAG로 Recall@1 2.80%→30.90% | 원문 §2.4·§3.4·§10에서 **transition clauses, retroactivity, tolling을 제외**한다고 명시 → 본 연구 C1이 채우는 빈자리. 답 뒤집힘 설계는 선행이므로 우리는 감사용 FP/FN으로 확장 |
| **Asking For An Old Friend** — M. Prior, A. Schultz, M. Grabmair (TU Munich), "Asking For An Old Friend: Diagnosing and Mitigating Temporal Failure Modes in LLM-based Statutory Question Answering", arXiv:2605.23497 (ICAIL 2026) | 독일 법령 312문항, post-cutoff staleness와 recency bias 진단. 질문에서 as-of 날짜를 정규식으로 뽑아 검색을 그 날짜 유효 버전으로 제한(RAG-kNN, RAG-ToC). 대부분 상용 모델, LLM 심판(전문가 1인과 κ 0.751) | 날짜 필터 RAG를 **Arm 2b 비교 기법**으로 사용. 경과규정은 명시적으로 다루지 않음 |
| **NitiBench+** — P. Akarajaradwong, S. Nutanong, C. Chaksangchaichot, "NitiBench+: A Temporal Thai Legal Question Answering Benchmark Across 17 Domains", arXiv:2611.03576 | 태국 판결 기반 1,670문항, 판결일 기준 시행 버전으로 정답 해석, 개정·폐지 구간별 분석, LLM 심판 3인 중앙값 | 시점 기준 법령 QA의 대규모 선행. 경과규정은 다루지 않음 |
| **CALRK-Bench** — J. Jung, T. Yoon, H. Cho, "CALRK-Bench: Evaluating Context-Aware Legal Reasoning in Korean Law", arXiv:2603.26332 | 한국 법체계에서 규범의 시간적 유효성 인식(TCR), 정보 충분성(ISR), 판단 변화 원인(JSA) 과제 | **한국 법령 시점 평가의 직접 선행**. RAG 파이프라인·부칙 유형·상하위 계층 충돌·감사 지표는 없음. 원고에서 명시적으로 인용하고 차별화할 것 |
| **Ontology-Driven Legal Rule Auditor** — A. Akremi, "Ontology-Driven Legal Rule Auditor for Secure, Trustworthy, and Governed RAG Systems", *Computers* 15(8):471, 2026 (https://doi.org/10.3390/computers15080471) | 법률 온톨로지로 관할·주제·수명 상태·**시간적 유효성**을 검색 전에 필터링하고, 생성 답변을 검증 규칙으로 점검, 감사 기록 유지 | **Arm 3의 "사전필터 + 사후검증" 구조와 거의 같음** → 구조 자체를 기여로 주장하지 않음. 우리 차이는 메타데이터 자동 추출 조건과 부칙 유형별 평가 |

### 3.2 투고 전 확인이 필요한 참고문헌

v0.1 문서에 있었지만 이번 검토에서 서지 또는 내용을 확인하지 못한 항목이다. **원문을 직접 읽기 전에는 원고에 인용하지 않는다.**

- 법령 지식그래프 — *IPM* 2025, DOI 10.1016/j.ipm.2025.104082 (내용 미확인)
- MIKA — *IPM* 2026, DOI 10.1016/j.ipm.2026.105257 (검색에서 찾지 못함)
- RCEF — Garg & Esposito, SSRN, DOI 10.2139/ssrn.7111899 (페이지 미확인)
- Forgetting-by-Design — DOI 10.1145/3805712.3808545 (미확인)
- "Detecting Transitional Provisions in EU Legislation" (Università di Bologna 기관 저장소) — 경과규정 자동 탐지 선행 연구로 보이며, §7의 자동 추출기와 직접 관련. 원문을 읽고 관계를 서술할 것

### 3.3 포지셔닝 한 문장

> 버전형 법령 RAG 연구들(FiscalQA Pro, LawInForce-eCFR, Asking For An Old Friend, NitiBench+, CALRK-Bench)은 개정·폐지에 따른 시점 오류를 진단하고 버전·날짜 필터로 완화해 왔지만, **부칙 경과규정**과 **법률–고시 계층 충돌**은 제외되거나 다뤄지지 않았고, 버전 메타데이터는 주어진 것으로 두었다. 본 연구는 한국 규제 문서에서 부칙 유형별 이중 시점 벤치마크를 만들고, 메타데이터를 원문에서 자동 추출하는 조건과 oracle 조건을 비교해 남은 오류가 어디서 오는지 분리한다.

---

## 4. 저널 적합성 게이트 (투고 직전 Aims & Scope·APC·사분위 재확인)

| 순위 | 저널 | 맞는 이유 | 예상 지적 | 대비 |
|---|---|---|---|---|
| 1 | **IPM** (Elsevier) | 검색·RAG 평가 방법론, 법령 정보 검색 | "경쟁 벤치마크 대비 새로운 점", "정답 타당도", "데이터 규모" | §3 차별화 표, §5.6 2인 검증·κ, §7 메타데이터 조건 분리, 600문항 이상 |
| 2 | **Artificial Intelligence and Law** (Springer) | 부칙·법령 계층·시간적 법 적용은 이 저널의 핵심 주제 | "법리적 정확성", "부칙 유형 분류의 근거" | 부칙 유형 체계(§5.4)의 법리 근거 서술, 실무자 검증 |
| 3 | **KBS** (Elsevier) | 규칙 + LLM 하이브리드, 메타데이터 추출기 | "시스템 기여" | 추출기·검증기 알고리즘과 절제 실험 |

- ESWA는 이번 투고 대상에서 제외한다.
- 게이트 체크리스트: ① 실데이터 본실험 완료 ② 2인 검증 κ 보고 ③ oracle/추출 메타데이터 비교 ④ 강한 비교 기법(Arm 2b·2c) 포함 ⑤ 사전 등록 태그 ⑥ 데이터·코드 공개 ⑦ Limitations 정직 명시.

---

## 5. 데이터 명세

### 5.1 대상 문서 (한국 규제 중심, 영어 문서는 보조)

| # | 문서 | 관할 | 역할 | 쓰는 문항 유형 |
|---|---|---|---|---|
| 1 | 「개인정보 보호법」 | KR | **주 대상**. 2023년 전면 개정, 2026-09-11 시행 개정 포함 다중 시점. 부칙 경과규정 다수 | 전 유형 |
| 2 | 「개인정보의 안전성 확보조치 기준」(개인정보보호위원회 고시) | KR | 상위 법률과의 **계층 충돌** 템플릿 | conflict_detection, effective_date_applicability |
| 3 | 「전자금융거래법」·「전자금융감독규정」 | KR | 법률–감독규정 계층, 기한·수치 변경 | 전 유형 |
| 4 | NIST CSF 1.1 → 2.0 | US | **보조**. 자발적 프레임워크라 "위반" 판정이 없음 | new_or_deleted, numeric_deadline_change만 |
| 5 | EU NIS1 (Dir. 2016/1148) → NIS2 (Dir. 2022/2555) | EU | **보조**. 지침이라 실제 의무는 회원국 전환법에 있음 | new_or_deleted, numeric_deadline_change만 |

- 각 버전의 시행일·폐지일·부칙은 **원문(국가법령정보센터 연혁·신구법 비교, EUR-Lex, NIST 원문)에서 직접 확인**하고, 출처 URL·수집일·근거 문장을 `data/processed/README.md`에 남긴다. 기억으로 날짜를 쓰지 않는다.
- `violation_flip`은 한국 문서에만 만든다(4·5번은 위반 개념이 맞지 않음).

### 5.2 데이터 공개

- 한국 법령과 고시·훈령은 저작권법 제7조에 따라 보호 대상이 아니고, NIST 문서는 미국 연방정부 저작물, EUR-Lex 문서는 출처 표시 조건으로 재사용이 허용된다. 따라서 **조문 원문 전체 공개를 기본**으로 하되, 투고 전에 국가법령정보센터 이용약관과 EUR-Lex 재사용 조건을 다시 확인하고 출처 표시를 README에 넣는다.

### 5.3 질의 유형

| qtype | 정의 | 비고 |
|---|---|---|
| `new_or_deleted` | 신설·삭제 조항 | 삭제 문항은 `allow_superseded_citations=true` |
| `numeric_deadline_change` | 수치·기한 변경 (최신 또는 특정 시점) | |
| `effective_date_applicability` | as-of 기준 적용 버전 | 일반 개정 문항 |
| **`transitional_application`** (신설) | 처리일(`as_of`)과 사건일(`event_date`)이 다르고 **부칙 경과규정이 적용 버전을 결정**하는 문항 | 부칙 유형(§5.4) 라벨 필수. RQ1의 핵심 |
| `conflict_detection` | 신·구 버전 또는 **법률–고시** 간 같은 슬롯 값 충돌 여부 | 계층 충돌(`conflict_scope=hierarchy`)과 버전 간(`conflict_scope=version`) 구분 |
| `violation_flip` | 같은 행위 사례를 두 시점에 판정 (짝) | 한국 문서만. 경과규정이 걸린 사례 포함 |

### 5.4 부칙 경과규정 유형 체계 (v0.2 신설)

각 개정 버전의 부칙을 조항 단위로 구조화한다(`TransitionRule` 레코드, §14).

| `transition_type` | 의미 | 적용 버전 결정 규칙 |
|---|---|---|
| `old_rule_applies` | 시행 전 사건·행위에는 종전 규정 적용 | `event_date < 시행일` → 종전 버전 (문형 예: "이 법 시행 전에 발생한 …에 대해서는 종전의 규정에 따른다") |
| `new_rule_applies` | 시행 전 사건에도 신법 적용(적용례) | 처리일 기준 신버전 |
| `favorable_rule` | 신·구 중 유리한 규정 적용 (과징금·벌칙 경과조치 등) | 두 버전의 값 비교로 결정; 비교 기준이 문면에 없으면 **문항에서 제외** |
| `staggered_effect` | 조항별 시행일이 다름 | 조항 단위 시행일로 판단 |
| `grace_or_special` | 유예·특례 기간 | 기간 안/밖으로 판단 |

- 각 규칙은 `applies_to`(대상 조항), `trigger`(사건일·처리일·행위 시점 중 무엇이 기준인지), `source_text`(부칙 원문)를 가진다.
- 유형이 원문만으로 확정되지 않는 부칙은 **문항 생성에서 제외**하고 제외 사유를 기록한다.

### 5.5 QA 생성 (자동 diff + 결정론적 규칙)

```
raw HTML/PDF (data/raw, SHA-256 기록, 커밋 안 함)
 → 조항 단위 파싱                         → provisions.jsonl
 → 부칙 구조화 (§5.4)                     → transition_rules.jsonl
 → 버전 쌍 diff (신설/삭제/수치/문구)       → diff 후보
 → QA 후보 생성 (템플릿 + 값 슬롯)          → qa_candidates.jsonl
 → 모호성 필터 + 2인 검증(§5.6)            → qa_pairs.jsonl (동결 + SHA-256)
```

**정답 규칙 (v0.2)**

1. 적용 버전 `applicable_version(provision_family, as_of, event_date)`:
   - `event_date`가 없으면 `as_of`(없으면 snapshot_date)에 시행 중인 버전 하나.
   - `event_date`가 있으면 그 조항군에 걸린 `TransitionRule`로 **하나의 버전**을 고른다(§5.4). 합집합을 쓰지 않는다.
2. 정답 인용 = 적용 버전의 조항. `forbidden_citations` = 같은 조항군의 다른 버전 조항 전부.
3. 충돌: 상위·하위 문서(또는 연속 버전)에서 같은 슬롯 값이 다르면 `conflict_expected=true` + 정확히 2조항.
4. abstain: as_of가 최초 시행일 이전이거나 유효 조항이 없을 때(표본의 3~5%).
5. 모호성 필터: 규칙으로 정답이 확정되지 않음 / 유효 조항 동률 / 수치 없는데 수치 슬롯 요구 / 경계일에 조항 분할 / 부칙 유형 미확정.
6. 표본 목표: 합계 **600문항 이상**(가능하면 800). 비율 가이드: `transitional_application` 20%, `effective_date_applicability` 20%, `numeric_deadline_change` 20%, `conflict_detection` 15%(그중 계층 충돌 절반 이상), `violation_flip` 15%, `new_or_deleted` 10%. 한국어 문항 70% 이상.
7. **개발/평가 분할**: 메타데이터 추출기(§7)와 프롬프트를 조정할 개발 세트와 평가 세트를 **문서군 단위로** 나눈다. 평가 세트로는 아무것도 조정하지 않는다.

### 5.6 사람 검증 (v0.2 신설)

- **대상**: `transitional_application`·`conflict_detection` 문항 전수 + 나머지 유형에서 층화 무작위 20%.
- **평가자**: 저자 + 법무·컴플라이언스 실무자 1인(저자 아님, 감사의 글에 표기). 서로 결과를 보지 않고, **다른 순서로** 라벨링한다.
- **라벨**: 문항별 정답 버전·정답 조항·슬롯 값·충돌 여부·부칙 유형이 맞는지(맞음/틀림/판단불가) + 틀리면 올바른 값.
- **보고**: 항목별 Cohen's κ와 단순 일치율. 불일치는 원문 재확인 후 조정하거나 문항 제외(제외 수 보고). 검증 불통과 비율이 5%를 넘는 유형은 생성 규칙을 고친 뒤 다시 생성·검증한다.
- **봉인**: 검증 완료 라벨과 `qa_pairs.jsonl`의 SHA-256을 사전 등록 태그(§11.4) 전에 커밋한다.

---

## 6. 이중 시점 모델 (v0.2 수정)

| 기호 | 의미 |
|---|---|
| valid time | 버전 시행 구간 `[effective_from, effective_to)` |
| `ref_date` | `as_of` (없으면 snapshot_date) |
| `event_date` | 사건·행위 시점 (경과규정 판단용) |
| `applicable_version` | **부칙 규칙으로 정해진 단 하나의 적용 버전** (v0.1의 합집합 `valid_version_ids`를 대체) |
| `comparison` 역할 | 충돌·삭제 질의에서 비교용으로 추가되는 버전. 검색 드리프트 계산에서 제외 |
| `forbidden_citations` | 적용 버전이 아닌 같은 조항군의 다른 버전 |

- 정답 생성, 검색 드리프트 계산, 검증기의 `OUT_OF_WINDOW` 판정이 **모두 같은 `applicable_version` 규칙**을 쓰도록 맞춘다(v0.1에서는 정답만 경과규정을 반영하고 지표·검증기는 합집합을 써서 어긋났다. 예: 합성 샘플 KO-S05).
- 단, 제안 기법(Arm 3)이 이 규칙을 계산할 때 쓰는 메타데이터는 §7의 조건에 따라 달라진다.

---

## 7. 메타데이터 조건 — 순환 제거 (v0.2 핵심)

| 조건 | 시행일·폐지일·부칙 규칙의 출처 | 용도 |
|---|---|---|
| **M-oracle** | 사람 검증을 거친 정답 메타데이터 | 상한선(upper bound). 주 결과로 쓰지 않음 |
| **M-extracted** | 원문에서 **자동 추출**: 규칙 파서(시행일·공포일·부칙 문형) + 로컬 LLM 추출(엄격 JSON). 정답 파일에 접근하지 않음 | **제안 기법의 주 결과** |
| **M-none** | 메타데이터 없음 (조문 텍스트만) | 하한선 |

- 추출기(`tools/extract_metadata.py`)는 **개발 세트에서만** 만들고 조정한 뒤 동결하고, 평가 세트에서는 한 번만 실행한다.
- 추출 정확도를 따로 보고한다: 필드별 정확도(시행일, 폐지일, 부칙 유형, `applies_to`), 부칙 유형 분류 F1.
- 프롬프트의 부칙 정보: 기본은 **부칙 원문**을 그대로 제공한다. v0.1처럼 사람이 쓴 요약을 넣는 것은 별도 절제 조건(`--addendum summary`)으로만 돌리고 주 결과에 섞지 않는다.
- 보고: Arm 3-oracle − Arm 3-extracted = **메타데이터 격차**. 격차가 크면 "남은 문제는 버전 선택이 아니라 메타데이터 추출"이라는 결론이 되며, 이 자체가 실무적으로 의미 있는 결과다.

---

## 8. 비교 매트릭스

### 8.1 Arm 정의 (v0.2)

| Arm | 검색 | 생성 | 메타데이터 조건 | 비고 |
|---|---|---|---|---|
| **0** `arm0_rule` | BM25 + 메타데이터 필터 | 정규식·규칙 판정 | M-extracted (주), M-oracle (보조) | LLM 미사용 |
| **1** `arm1_longcontext` | 없음 (범위 문서 전 버전 원문) | 로컬 LLM | 해당 없음 | 문맥은 **토큰 기준**으로 자르고 잘림 여부 기록 |
| **2a** `arm2a_rag_mixed` | 임베딩/BM25, 버전 필터 없음 | 로컬 LLM | M-none | 표준 RAG |
| **2b** `arm2b_rag_datefilter` | `effective_from <= ref_date` 날짜 필터 | 로컬 LLM | M-extracted | Asking For An Old Friend의 날짜 필터 RAG에 해당 |
| **2c** `arm2c_multiversion` (신설) | 모든 버전을 시행 구간 머리말과 함께 인덱싱, 필터 없이 검색 | 로컬 LLM | M-extracted (머리말) | FiscalQA Pro의 다중 버전 인덱스 검색에 해당 |
| **3** `arm3_version_aware` (제안) | `applicable_version` 사전 필터 + 비교 버전 | 로컬 LLM + 결정론적 사후 검증기 + 1회 교정 | **M-extracted (주)** / M-oracle (상한) | |

### 8.2 모델·모드

- **주 모델 1개**: 집 PC Ollama에서 자동 탐지한 Gemma 계열 최신 모델, `think: off`. 모든 Arm × 평가 세트 전체.
- **강건성 점검**: Qwen 계열 모델과 `think: high`는 **층화 부분집합 200문항**에서만 실행.
- 임베딩: `bge-m3` (없으면 BM25 폴백, 기록).
- 디코딩: `temperature 0`, `seed 42`, `format=json`.

### 8.3 계산 예산과 30분 파일럿 게이트

- 예상 호출 수(주 실험): LLM Arm 5개(1, 2a, 2b, 2c, 3) × 약 600문항 ≈ 3,000회(+ 교정 재시도, + Arm 3-oracle 약 600회). 강건성 점검: 2개 설정 × 5 Arm × 200문항 ≈ 2,000회.
- **파일럿 게이트 (본실행 전 필수, 약 30분)**: 개발 세트 20문항 × 모든 Arm으로 다음을 확인하고, 하나라도 실패하면 본실행을 시작하지 않고 보고한다.
  1. 호출당 평균·최대 지연과 예상 종료 시각(ETA ≤ 36시간)
  2. 스키마 실패율 ≤ 5%
  3. 문맥 잘림 0건: 응답의 `prompt_eval_count`가 `num_ctx`보다 충분히 작은지(Arm 1 포함)
  4. Arm별 출력 3건 육안 확인(정답 노출·형식 이상 없음)
  5. 수면 모드 해제, 재시작(`--resume`) 동작
- Arm 1은 `num_ctx`를 메모리가 허락하는 만큼 늘리거나, 문맥을 토큰 기준 예산으로 잘라 `truncated` 플래그를 기록한다(v0.1은 24,000자 vs 8,192토큰으로 잘림 위험).

### 8.4 출력 JSON 스키마

v0.1의 `ModelAnswer` 스키마를 유지한다(`answer`, `citations`, `slots`, `conflict`, `conflict_detail`, `abstain`, `violation`, `confidence`). 프롬프트에는 정답·forbidden 정보를 넣지 않는다.

### 8.5 제안 기법(Arm 3) — v0.2 변경점

v0.1의 알고리즘(사전 필터 → 생성 → 결정론적 사후 검증 → 1회 교정 → 보수 정책)을 유지하되 다음을 바꾼다.

1. 사전 필터의 유효 버전 = 메타데이터 조건(§7)에서 계산한 `applicable_version` (합집합 아님).
2. 프롬프트의 부칙 정보 = 부칙 원문.
3. 사후 검증기의 `OUT_OF_WINDOW_CITATION`도 같은 `applicable_version` 기준.
4. 검증기 개입 통계(교정 시도·보류·플래그 비율)를 Arm 3-extracted와 Arm 3-oracle에서 따로 보고.

---

## 9. 평가 지표 (v0.2)

| 지표 | 정의 | 위치 |
|---|---|---|
| `applicable_version_acc` (신설) | 예측 인용의 버전이 적용 버전과 일치하는 비율 | **주 지표** (RQ1, RQ3) |
| `citation_em` | 예측 인용 집합 == 정답 인용 집합 | 주 지표 |
| `retrieval_drift_rate` | 검색된(비교 역할 제외) 조항 중 적용 버전이 아닌 비율 | RQ2 |
| `generation_drift_rate` | `forbidden_citations`를 인용한 답변 비율 | RQ2 |
| `stale_law_error` / `retroactive_law_error` / `transitional_rule_error` | 드리프트의 방향별 분해. 경과규정 오류는 **부칙 유형별**로도 보고 | RQ1 |
| `slot_value_em` | 요구 슬롯 전부 일치(타입 정규화) | 보조 |
| `conflict_f1`, `conflict_pair_em` | 충돌 이진 F1 / 쌍 일치. `hierarchy`와 `version`으로 나눠 보고 | RQ4 |
| `violation_fp_rate`, `violation_fn_rate` (신설) | 위반 판정 과다(정답 적법인데 위반) / 과소(정답 위반인데 적법) 비율 | **RQ5 주 지표** |
| `violation_bias` | 예측 위반 건수 − 정답 위반 건수 (부호 있음) | 보조 (과다·과소가 상쇄될 수 있음을 본문에 명시) |
| `flip_accuracy`, 2×2 Flip Matrix | 짝 사례 양 시점 모두 맞힌 비율, 전이 행렬 | 보조 |
| `metadata_extraction_acc` (신설) | M-extracted 필드별 정확도, 부칙 유형 분류 F1 | RQ3 |
| `abstain_accuracy`, `schema_invalid_rate`, latency, tokens | | 보조 |

---

## 10. Error Taxonomy

v0.1의 19개 태그(`src/scorer.py: ERROR_TAGS`)를 유지하고 다음을 추가한다.

| 태그 | 부여 규칙 |
|---|---|
| `transitional_type_<유형>` | `transitional_rule_error`가 난 문항의 부칙 유형(§5.4)을 함께 기록 |
| `hierarchy_conflict_missed` | `conflict_scope=hierarchy`인 양성 문항에서 충돌 미탐지 |
| `metadata_error_induced` | M-oracle에서는 맞고 M-extracted에서만 틀린 문항 (Arm 3·Arm 0) |
| `context_truncated` | 프롬프트가 `num_ctx`를 넘어 잘린 호출 (진단 태그) |

---

## 11. 통계 검정과 사전 등록

### 11.1 사전 지정 주 비교 (평가 세트, 주 모델, think off)

| # | 비교 | 지표 | 대상 문항 |
|---|---|---|---|
| H1 | Arm 3-extracted vs Arm 2b | `applicable_version_acc` | `transitional_application` |
| H2 | Arm 3-extracted vs Arm 2c | `applicable_version_acc` | `transitional_application` |
| H3 | Arm 3-extracted vs Arm 2b | `citation_em` | 전체 |
| H4 | Arm 3-oracle vs Arm 3-extracted | `applicable_version_acc` | 전체 (메타데이터 격차 추정) |

- 검정: 짝지은 이진 결과에 **McNemar exact**, Holm–Bonferroni(4개 비교).
- 효과 크기: 위험차(RD)와 **사례 단위 cluster bootstrap 95% CI**(10,000회, seed 42; 같은 `flip_case_id`·같은 조항군 문항을 한 묶음으로).
- 나머지(부칙 유형별, 계층 충돌, FP/FN, 강건성 부분집합)는 탐색적 분석으로 명시한다.

### 11.2 표본 크기

- `transitional_application`을 최소 **120문항** 확보한다. 불일치 쌍 비율과 기대 차이는 파일럿(개발 세트)에서 추정해 사전 등록 문서에 적고, 부족하면 문항을 늘린 뒤 등록한다.

### 11.3 분석 스크립트

- `tools/analyze_stats.py`를 **본실험 전에** 구현하고 합성 샘플 결과로 테스트한다(McNemar exact, Holm, cluster bootstrap, FP/FN 분리). 결과 표는 `stats_report.md`로 생성한다.

### 11.4 사전 등록

- 본실험 전에 git 태그(예: `prereg-v1`)를 만든다. 포함: 동결된 `qa_pairs.jsonl`·검증 라벨의 SHA-256, 동결된 추출기 커밋, H1–H4, 표본 크기, 제외 규칙, 파일럿 결과. 이후 변경은 새 태그와 변경 사유로 남긴다.

---

## 12. 통제·재현성 프로토콜

v0.1의 프로토콜(디코딩 고정, `run_config.json`, `tools/capture_repro.py` 봉인, `tools/verify_integrity.py`, `--resume`)을 유지하고 다음을 추가한다.

| 항목 | 값 / 처리 |
|---|---|
| 메타데이터 조건 | `--metadata oracle|extracted|none`을 run_config에 기록 |
| 부칙 제공 방식 | `--addendum raw|summary|none` 기록 (주 결과는 raw) |
| 문맥 예산 | 토큰 기준 예산, 잘림 플래그를 progress.jsonl에 기록 |
| 분할 | dev/test 문서군 목록과 해시 |
| 사람 검증 | 라벨 파일 해시, κ 결과 |
| 브랜치 | 설계 문서 = `docs/q1-redesign-v2`, 코드 반영·실험 결과 = `exp/windows-run` |

---

## 13. Limitations (논문 초안용)

1. **결정론적 채점의 범위**: 인용·슬롯·충돌·위반 불리언만 채점하며 자유 서술의 의미적 정확성은 채점하지 않는다.
2. **부칙 유형 체계의 범위**: §5.4 유형으로 확정되지 않는 경과규정(해석례·판례 의존)은 제외되며, 이는 범위를 좁힌다.
3. **충돌의 정의**: 수치·기한 불일치로 좁게 정의한다. 법리적 상하위 충돌 판단은 더 복잡할 수 있다.
4. **관할 일반화**: 한국 규제 문서 중심이며, 영어 문서는 보조 유형만 다룬다. NIS2 회원국 전환법은 다루지 않는다.
5. **사람 검증의 한계**: 평가자 2인 중 1인이 저자다. 다른 순서·독립 라벨링·κ 보고로 완화하지만 완전히 없애지는 못한다.
6. **로컬 모델·양자화 의존**: 결과는 모델 태그·양자화·Ollama 버전·문맥 길이에 의존한다. 강건성은 부분집합으로만 확인한다.
7. **메타데이터 추출기의 개발 세트 의존**: 추출기는 개발 문서군에서 만들어져 다른 법령 체계로의 일반화는 보장되지 않는다.
8. **통계**: cluster bootstrap으로 묶어도 같은 조항군 파생 문항 간 잔여 상관은 남을 수 있다.

---

## 14. 코드 반영 항목 (이 브랜치는 설계만 — v0.2 구현 TODO)

| 항목 | 파일 | 내용 |
|---|---|---|
| 부칙 레코드 | `src/schemas.py` | `TransitionRule`(transition_type, applies_to, trigger, effective_from, source_text, source_url) 추가; `QAPair`에 `transition_rule_id`, `conflict_scope` 추가 |
| 적용 버전 | `src/version_graph.py` | `applicable_version(family, as_of, event_date, rules)` 구현; 기존 합집합 `valid_version_ids`는 하위 호환용으로만 유지 |
| 지표·검증기 정합 | `src/scorer.py`, `src/verifier.py`, `src/run_experiment.py` | 드리프트·OUT_OF_WINDOW·정답이 같은 `applicable_version`을 쓰도록; `applicable_version_acc`, `violation_fp_rate/fn_rate`, 새 태그(§10) |
| 메타데이터 조건 | `src/run_experiment.py` | `--metadata oracle|extracted|none`, `--addendum raw|summary|none`, Arm `2c` 추가 |
| 문맥 예산 | `src/run_experiment.py`, `src/ollama_client.py` | 토큰 기준 예산, `prompt_eval_count` 기록, `context_truncated` 태그 |
| 추출기 | `tools/extract_metadata.py` (신규) | 규칙 파서 + 로컬 LLM 추출, 개발 세트에서만 조정 |
| QA 생성 | `tools/build_qa.py` (신규) | §5.5 규칙, dev/test 분할 |
| 사람 검증 | `tools/make_annotation_sheet.py`, `tools/score_agreement.py` (신규) | 라벨 시트 생성(순서 무작위화), κ 계산 |
| 통계 | `tools/analyze_stats.py` (신규) | §11 |
| 테스트 | `tests/` | 위 항목별 단위 테스트, 합성 샘플에 부칙 유형별 사례 추가 |

---

## 15. 실행 순서 (게이트 포함)

1. **코드 v0.2 반영**(§14) + 테스트 통과 + 합성 샘플 드라이런.
2. **원문 수집**과 조항·부칙 구조화 → `verify_integrity` 통과.
3. **dev/test 분할** 확정.
4. **메타데이터 추출기**를 dev에서 개발·동결 → test에서 1회 실행, 추출 정확도 기록.
5. **QA 생성**(600문항 이상) → **사람 검증**(§5.6) → κ 보고, 라벨 봉인.
6. **`analyze_stats.py`** 구현·테스트.
7. **파일럿 게이트**(§8.3) 통과 확인.
8. **사전 등록 태그** `prereg-v1`.
9. **본실험**(주 모델, think off, 전 Arm, M-extracted + M-oracle) → 봉인·무결성 검사.
10. **강건성 부분집합**(Qwen 계열, think high).
11. **통계 분석** → 원고(IPM 형식). 리젝트되면 Artificial Intelligence and Law.

---

## 16. 파일 맵

| 설계 항목 | 구현 (v0.1 기준 / v0.2 TODO) |
|---|---|
| 스키마 | `src/schemas.py` (TransitionRule 추가 예정) |
| 버전 그래프 | `src/version_graph.py` (applicable_version 추가 예정) |
| 사전필터·사후검증 | `src/verifier.py` |
| Arm 0 | `src/rule_baseline.py` |
| 검색 | `src/retrieval.py` |
| 프롬프트 | `src/prompts.py` (부칙 원문 제공으로 변경 예정) |
| LLM 클라이언트 | `src/ollama_client.py` |
| 채점·Taxonomy·Flip | `src/scorer.py` |
| 러너 | `src/run_experiment.py` |
| 봉인·무결성 | `tools/capture_repro.py`, `tools/verify_integrity.py` |
| 샘플 데이터 | `data/samples/`, `tools/make_sample_data.py` |
| 집 PC 실행 프롬프트 | `docs/OPENCODE_PROMPT.md` (v0.2 순서로 갱신) |
