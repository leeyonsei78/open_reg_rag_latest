# open_reg_rag_latest

**Bi-temporal Regulatory-Document RAG — Temporal Drift & Version-Conflict Detection Benchmark**

「시행일·폐지일·부칙 경과규정이 얽힌 규제 문서」에 대해 **최신 시점(latest) 질의**와 **과거 기준일(as-of date) 질의**를
동시에 던지고, 로컬 오픈 LLM의 **양방향 시점 오류(Bidirectional Temporal Error)**, **시점별 위반 건수 오차(Violation Count Drift)**,
**신·구/상·하위 법령 모순 탐지**를 100% 결정론적으로 채점하는 연구 스캐폴드입니다.

- 목표 저널: ① **Information Processing & Management (IPM)** — Elsevier, SCIE Q1, 구독형($0) ② **Knowledge-Based Systems (KBS)** — SCIE Q1 ③ **Expert Systems with Applications (ESWA)** — SCIE Q1
- 저자: 단독 저자, **Independent Researcher**
- 평가: **인간 평가자 0명 · 심판 LLM 0회** — 엄격한 JSON 출력(Pydantic) + 결정론적 규칙 채점기
- 상태: `v0.1` 스캐폴드. 코드·샘플 데이터·드라이런 검증 완료. **실제 법령 데이터(`data/processed/`)와 본실험은 집 PC에서 `docs/OPENCODE_PROMPT.md`로 실행예정**

---

## 1. 실무 동기 — 양방향 시점 오류 (Bidirectional Temporal Error)

법무·컴플라이언스 현장에서 가장 흔한 딜레마는 **"그 행위는 당시에는 위반이 아니었고 지금은 위반이다"** 라는 유형의 다툼(분쟁·감사·제재 검토)입니다.
이때 적용해야 하는 기준은 *현재*의 규정이 아니라 **그 행위 시점의 법령**이며, 시행일 이후에도 종전 규정이 유지되는 **부칙 경과규정**이 예외를 만듭니다.
RAG·LLM 시스템이 규제 문서를 검색해 답할 때, 시점을 제대로 다루지 못하면 다음 세 가지 오류가 구조적으로 발생합니다.

| 오류 유형 | 발생 조건 | 실무 결과 | 코드 태그 |
|---|---|---|---|
| **Stale-Law Error (구법 오적용)** | 현재 시점 질의에 폐지·개정된 구버전 규정을 적용 | **현재의 위반을 적법으로 놓침** (제재·시정 기회 상실) | `stale_law_error` |
| **Retroactive-Law Error (신법 소급 오적용)** | 과거 행위 시점(`as_of date`) 질의에 현행 규정을 소급 적용 | **당시 적법했던 행위를 위반으로 오판** (분쟁·감사·제재 검토에서 치명적) | `retroactive_law_error` |
| **Transitional-Rule Error (부칙 경과규정 누락)** | 시행일 이후 처리하지만 사건은 시행 전에 발생 → 부칙이 종전 규정을 유지하는데 신규정 적용 | 경과규정을 놓쳐 적용 법령을 잘못 판단 | `transitional_rule_error` |

이 세 오류는 개별 QA 정답률 안에 숨어버립니다. 본 연구는 이를 **사례(case) 단위 2×2 판정 전이 행렬**과
**시점별 위반 건수 오차(Violation Count Drift)** 라는 감사·보고용 집계 지표로 끌어올립니다 (§5, `EXPERIMENT_DESIGN.md` §7).

---

## 2. 연구 질문

- **RQ1.** 규제 문서 RAG에서 시점 드리프트는 *검색 채널*(구버전 조항을 끌어옴)과 *생성 채널*(구버전 조항을 인용) 중 어디서 얼마나 발생하는가?
- **RQ2.** 시행일·폐지일·부칙 경과규정·상하위 법령이 얽힌 **이중 시점(bi-temporal) 질의**에서, 규칙만으로(BM25+메타데이터) 어디까지 맞히고 어디서부터 로컬 LLM이 필요한가 — 비용·지연·오인용률의 정량적 경계선은 어디인가?
- **RQ3.** 신·구 조항 및 법률–고시(상·하위) 간 **수치·기한 모순 탐지 F1**을 결정론적 규칙만으로 어디까지 달성할 수 있는가?
- **RQ4.** **시점별 위반 건수 오차(Violation Count Drift)** — 동일한 행위 사례 집합에 `T_old`와 `T_new`를 적용했을 때 집계되는 위반 건수의 **과다(소급 오판)/과소(구법 오적용) 편향**은 모델·검색 방식에 따라 어떻게 달라지는가?
- **RQ5.** **버전-인식 이중 채널 검증기(제안 기법: Pre-retrieval version graph filter + Post-generation deterministic verifier, abstention/conflict flagging)** 가 4단 비교 매트릭스에서 오류율·시점 오류·위반 건수 오차를 유의하게 줄이는가?

---

## 3. 선행연구 대비 고유 기여 (Novelty — 3가지로 좁힌 쐐기)

| # | 고유 기여 | 선행연구의 빈자리 |
|---|---|---|
| **N1** | **Violation Count Drift & 감사 보고 데이터 산출** — 개별 QA 정답률이 아니라, 동일 사례 집합에 `T_old` vs `T_new`를 적용해 집계되는 **위반 건수의 과다(소급 오판)/과소(구법 오적용) 편향**과 **판정 전이(2×2 Flip Matrix)** 를 정량화 | LawInForce-eCFR(AACL 2026)은 eCFR 수치 임계치의 *answer flip* 진단에 머묾(집계 위반 건수 편향·감사 보고 관점 없음). FiscalQA Pro(PMLR v356)는 세법 단일 국가 QA 정답 채점. Asking For An Old Friend(arXiv 2026-12)는 독일 법령 staleness/recency 편향을 QA 정답률·LLM-judge로 측정 |
| **N2** | **부칙 경과규정(Transitional Clauses) + 상·하위 법령(법률–고시) 시점 충돌**을 1급 평가 대상으로 포함 — `event_date` 기준 행위 시법, 시행일 직후 경과규정 예외, 법률–고시 간 수치 모순 | **LawInForce-eCFR 원문이 “retroactivity, transition clauses, tolling, and multi-rule statutory interpretation are left outside the benchmark”라고 명시적으로 제외** |
| **N3** | **한·영 이중 관할권**(한국 법령 3종 + NIST CSF·EU NIS2) × **완전 오프라인 최신 오픈 모델(Gemma 4·Qwen 4, 자동 탐지)** × **4단 비교(순수 규칙 vs 장문 컨텍스트 vs 표준 RAG vs 하이브리드 이중 채널 검증기)** × **LLM-as-a-judge 0회 + SHA-256 봉인 재현성** | 단일 국가·단일 언어, 상용 모델·LLM-judge 의존(Asking For An Old Friend), 또는 규칙 단독/Fine-tune 단일 비교(Ontology-Driven Legal Rule Auditor, RCEF) |

상세한 Related Work 표(DOI·URL 포함)는 [`EXPERIMENT_DESIGN.md` §3](EXPERIMENT_DESIGN.md) 참고.

---

## 4. 대상 규제 문서 (한국 3종 + 영어 2종)

| # | 문서 | 관할 | 버전·시점 | 핵심 변경 / 템플릿 역할 |
|---|---|---|---|---|
| 1 | 「개인정보 보호법」 | KR | 3개 시점 (2023 전면 개정 전 → 후 → 2026-09-11 시행본) | 시행일·부칙 경과규정, 신설/삭제, 수치 변경 |
| 2 | 「개인정보의 안전성 확보조치 기준」(개보위 고시) | KR | 상위 법률과 교차하는 시점 | **상·하위 법령 시점 충돌** |
| 3 | 「전자금융거래법」·「전자금융감독규정」 | KR | 개정 전·후 | 법률–시행령/규정 계층, 기한·수치 변경 |
| 4 | NIST `CSF 1.1` → `CSF 2.0` (2024-02) | US | 2버전 | Govern 기능 신설·ID 개편·삭제 명확 |
| 5 | EU `NIS1` (Dir. 2016/1148) → `NIS2` (Dir. 2022/2555) | EU | 2버전 | 보고 기한 24h/72h/1m, 과징금 한도 명확 |

> ⚠️ `data/samples/`는 **합성 샘플**(`is_sample=true`, 실제 법령 아님)입니다. 실제 원문 데이터는 집 PC에서 `docs/OPENCODE_PROMPT.md`로 수집합니다.

---

## 5. 4단 비교 매트릭스 × 모델 × Thinking 모드

| Arm | 이름 | 검색 | 생성 | 비고 |
|---|---|---|---|---|
| **0** | `arm0_rule` Pure rule (Non-LLM) | BM25 + 조항·시행일 메타데이터 필터 | 정규식 추출 + 규칙 판정 | 벡터 DB·LLM 미사용. "규칙만으로 어디까지" 경계선 |
| **1** | `arm1_longcontext` Local LLM Long-context | 없음 (개정 전·후 원문 통째 입력) | 로컬 LLM, `think: off` vs `high` | RAG 없음 |
| **2a** | `arm2a_rag_mixed` Standard RAG (전 버전 혼재) | 로컬 임베딩(bge-m3 등) / BM25, 버전 필터 없음 | 로컬 LLM | 표준 RAG의 시점 드리프트 노출 |
| **2b** | `arm2b_rag_datefilter` Standard RAG (단순 날짜 필터) | `effective_from <= 기준일` 만 적용 | 로컬 LLM | 폐지일·부칙·상하위 무시 → 구버전/미래 버전 누수 |
| **3** | `arm3_version_aware` **Hybrid (제안 기법)** | 벡터 검색 + **버전 그래프 Pre-filter** (유효 버전만, 충돌 질문은 비교 버전 `comparison` 역할로 추가) | 로컬 LLM + **결정론적 Post-verifier** (구버전 인용 차단·충돌 페어 검증·슬롯 근거 검증·1회 교정 재시도·보류/플래그) | 논문의 제안 기법 |

- 모델: 집 PC Ollama의 **Gemma 4 · Qwen 4** — 태그를 하드코딩하지 않고 `ollama list`/`ollama show`로 실행 시 자동 탐지·기록 (`--models auto`, `--inspect-models`)
- Thinking 모드: `--thinks off,high` (그 외 `on/low/medium` 허용)
- 옵션: `temperature 0`, `seed 42`, `top_k 5`, `max_retries 1`, `num_ctx 8192` — 모두 `run_config.json`에 기록

---

## 6. 평가 지표 (전부 결정론적 · 규칙 기반)

| 지표 | 정의 |
|---|---|
| `citation_em` | 예측 인용 집합 == 정답 인용 집합 (버전 포함) |
| `retrieval_drift_rate` | 검색된(비-`comparison`) 조항 중 기준시점에 유효하지 않은 비율 (**검색 채널** 드리프트) |
| `generation_drift_rate` | `forbidden_citations`(구버전/소급/부칙 위반 조항)을 인용한 답변 비율 (**생성 채널** 구버전 오인용률) |
| `stale_law_error` / `retroactive_law_error` / `transitional_rule_error` | 위 드리프트를 질의 방향(latest / as-of / event_date)별로 분해 |
| `slot_value_em` | 요구 슬롯 전부 일치 (number/date/text/yesno 타입 정규화 후) |
| `conflict_f1` / `conflict_pair_em` | 모순 탐지 이진 F1 / 모순 쌍 정확 일치 |
| `abstain_accuracy` | 답 불가(as-of 시행 전 등) 문항의 보류 정확도 |
| `schema_invalid_rate` | 엄격 JSON 스키마 검증 실패율 |
| **`violation_count_drift`** | `|예측 위반 건수(T) − 정답 위반 건수(T)|` (T = old / new / total) + 부호 있는 편향 `violation_bias` (**+ 과다=소급 오판, − 과소=구법 오적용**) |
| **`flip_accuracy`** | 강화/완화로 판정이 뒤집혀야 하는 (또는 불변이어야 하는) 쌍을 **양 시점 모두** 맞힌 비율 (`flip_direction_accuracy`는 실제로 뒤집히는 쌍만) |
| `error_taxonomy` | 아래 태그를 결정론적으로 다중 부여 |

**Error Taxonomy**(19종): `schema_invalid`, `missed_abstain`, `false_abstain`, `version_drift_citation`, `stale_law_error`, `retroactive_law_error`, `transitional_rule_error`, `missing_citation`, `wrong_citation`, `slot_value_mismatch`, `missed_conflict`, `false_conflict`, `conflict_pair_mismatch`, `violation_false_positive`, `violation_false_negative`, `ungrounded_slot`, `retrieval_drift_exposed`, `verifier_repair_triggered`, `verifier_flagged`
(정의·부여 규칙은 `EXPERIMENT_DESIGN.md` §10, 구현은 `src/scorer.py`)

**2×2 Flip Matrix**: 동일 사례에 `as_of = T_old` / `T_new`를 각각 질의한 짝(`violation_flip` 유형, `flip_case_id`로 연결)을
`{legal_to_violation(규제 강화), violation_to_legal(규제 완화), stable_violation, stable_legal}` 전이로 분류해
gold 전이 × 예측 전이 행렬을 집계합니다 (`EXPERIMENT_DESIGN.md` §7.3).

---

## 7. 저장소 구조

```
open_reg_rag_latest/
├── README.md                     ← 이 문서
├── EXPERIMENT_DESIGN.md          ← 연구 설계·선행연구·지표·통계·한계
├── docs/OPENCODE_PROMPT.md       ← 집 PC OpenCode에 붙여넣는 한국어 한방 프롬프트
├── requirements.txt · .gitignore
├── src/
│   ├── schemas.py                엄격한 Pydantic 스키마 (문서/버전/조항/QA/예측/진행로그)
│   ├── dataset.py                데이터 로더·해시·무결성 규칙
│   ├── version_graph.py          이중 시점 유효성(시행일 half-open, event_date, 비교 버전, 계층)
│   ├── retrieval.py              BM25 / Dense(로컬 Ollama 임베딩) / 해시 임베딩(오프라인)
│   ├── prompts.py                제공 프롬프트(정답 미포함) + 검증 위반 교정 메시지
│   ├── parsing.py                엄격 JSON 파서 (ModelAnswer 검증)
│   ├── scorer.py                 100% 결정론적 채점기 + Error Taxonomy + Flip Matrix
│   ├── verifier.py               제안 기법: Pre-filter + Post-verifier + 보수적 정책
│   ├── rule_baseline.py          Arm 0 순수 규칙 베이스라인
│   ├── ollama_client.py          로컬 Ollama HTTP 클라이언트 + 모델 자동 탐지 + StubLLM(드라이런 전용)
│   └── run_experiment.py         실시간 진행 로그 러너 (--dry-run/--smoke/--resume)
├── tools/
│   ├── capture_repro.py          환경·Ollama·Git·SHA-256 봉인 → repro_manifest.json
│   ├── verify_integrity.py       스키마·슬롯 누락·중복·비정상 중단·매니페스트 검증
│   └── make_sample_data.py       data/samples 합성 데이터 생성기
├── data/samples/                 ⚠️ 합성 샘플 데이터 (실제 법령 아님, is_sample=true)
├── tests/                        pytest 단위·E2E (43 tests)
└── runs/<run_id>/                진행/결과 산출물 (progress.jsonl · live_status.json · summary.md · run_config.json · repro_manifest.json)
```

---

## 8. 빠른 시작

```bash
pip install -r requirements.txt

# 1) 파이프라인 드라이런 (Ollama 불필요 · 샘플 합성 데이터 · 스텁 LLM — 연구 성과 아님!)
python -m src.run_experiment --dry-run --run-id dryrun_sample_v1 --snapshot-date 2026-12-25

# 2) 테스트
python -m pytest -q

# 3) 무결성 점검 / 재현 매니페스트
python tools/verify_integrity.py --dataset data/samples --run-dir runs/dryrun_sample_v1 --manifest runs/dryrun_sample_v1/repro_manifest.json
python tools/capture_repro.py --dataset-dir data/samples --run-dir runs/dryrun_sample_v1 --models auto --seed 42 --out repro_manifest.json
```

집 PC(실제 데이터·로컬 모델 보유)에서는:

```bash
# 0) Ollama 준비 확인 + 모델 자동 탐지(태그 비하드코딩)
ollama list
python -m src.run_experiment --inspect-models

# 1) 스모크 (실모델, 셀당 2문항, think=off)
python -m src.run_experiment --smoke --run-id win-smoke-01 --snapshot-date 2026-12-25

# 2) 본실험 (전체 매트릭스; 중단 시 --resume 으로 이어달리기)
python -m src.run_experiment --run-id win-full-01 --models auto --thinks off,high \
  --arms 0,1,2a,2b,3 --langs ko,en --top-k 5 --seed 42 --temperature 0 \
  --snapshot-date 2026-12-25 --resume
```

### 실시간 진행 로그 & 이어달리기

러너는 1건이 끝날 때마다 즉시(flush) 콘솔에 찍고, `progress.jsonl`에 append + `fsync` 하며, `live_status.json`(진행률·ETA·누적 지표)을 원자적으로 갱신합니다.

```
[  42/105 |  40.0%] arm=arm3_version_aware model=<auto-detected> think=high lang=ko | 경과=812.4s | ETA=1218.6s | 누적 drift=8.6% cite_em=71.4% conflict_f1=66.7% invalid=0.0%
```

- `--resume`: 완료된 `(arm, model, think, qa_id)` 키는 건너뛰고 이어서 실행 (마지막 줄이 잘려 있으면 자동으로 버립니다)
- `runs/{run_id}/summary.md`: 완료 시 Arm × Model × Thinking 비교표 · 양방향 시점 오류 · 2×2 Flip Matrix · 질의유형/언어별 · Error Taxonomy · 검증기 통계 자동 생성
- `--dry-run` 출력에는 항상 **DRY RUN 경고 배너**가 붙습니다 (샘플 데이터 + 스텁 LLM의 파이프라인 검증값이며 성과가 아님)

---

## 9. 재현성 · 무결성

- **`tools/capture_repro.py`** → `repro_manifest.json` 봉인: OS/CPU/RAM/GPU(`nvidia-smi`), Python·`pip freeze`, Git commit/branch/dirty, `ollama --version`, `/api/tags`(digest·family·parameter_size·quantization), 선택 모델별 `/api/show` 요약(capabilities·context_length), seed·실험 설정, 데이터셋·결과 파일 SHA-256
- **`tools/verify_integrity.py`** → ① 데이터셋 Pydantic 스키마·중복 ID·참조 무결성·버전 창 겹침 ② `progress.jsonl` 스키마·`seq` 연속성·키 중복·**계획 대비 누락 슬롯(비정상 중단)**·`live_status` 일관성 ③ 매니페스트 SHA-256 일치 — 하나라도 실패하면 exit 1
- 커밋된 `repro_manifest.json`(루트)은 **샘플 드라이런 기준** 봉인이며, 각 실험 실행은 `runs/<run_id>/repro_manifest.json`에 자기 매니페스트를 남깁니다.

### 브랜치 전략

| 브랜치 | 내용 |
|---|---|
| `main` | 문서·스캐폴드·코드·샘플 데이터·드라이런 산출물 |
| `exp/windows-run` (집 PC 실행 결과) | `data/processed/*.jsonl`(수집 데이터), `runs/win-*/`(본실험 산출물·매니페스트), QA 생성 스크립트 |
| 머지 | 결과 검토 후 필요 시 `main`으로 머지. `data/raw/`·모델·임베딩 캐시는 커밋 금지(`.gitignore`) |

---

## 10. 데이터 주의사항

- **`data/samples/`는 합성 샘플입니다.** 실제 법령이 아니며 인용 금지.
- 실제 데이터(`data/processed/`)는 `law.go.kr`(연혁·신구법 비교), 개인정보보호위원회 고시, 국가법령정보센터, NIST(CSF 1.1/2.0), EUR-Lex(NIS1/NIS2) 원문에서 수집하며, 각 레코드에 `source_url`과 수집 시점을 기록합니다.
- 정답(gold)은 자동 diff + 결정론적 규칙으로만 생성하며, 모호하거나 규칙으로 확정할 수 없는 후보는 **표본에서 제외**합니다 (`EXPERIMENT_DESIGN.md` §5.3).
- 공개 저장소에는 원문 저작권·이용약관(공공누리 등)을 준수해 필요한 경우 요약·식별자만 커밋할 수 있습니다.

---

## 11. 관련 문서

- [`EXPERIMENT_DESIGN.md`](EXPERIMENT_DESIGN.md) — RQ, 선행연구 차별화 표(DOI), 저널 게이트, 5종 데이터 명세, 4단 매트릭스, JSON 스키마, 지표 정의식, Error Taxonomy, 통계 검정(McNemar·bootstrap CI), Limitations
- [`docs/OPENCODE_PROMPT.md`](docs/OPENCODE_PROMPT.md) — 집 PC OpenCode에 그대로 붙여넣는 한국어 "한방 프롬프트" (환경·Ollama 자동 탐지 → 데이터 수집 → diff QA 600~1,000+ 구축 → 스모크 → 본실험 → 매니페스트 봉인 → `exp/windows-run` 푸시)
- [`data/samples/README.md`](data/samples/README.md) — 합성 샘플 설명

---

**Author**: Independent Researcher (단독 저자). 문의·재현 요청은 GitHub Issues로.
