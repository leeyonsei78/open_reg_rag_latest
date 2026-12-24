# open_reg_rag_latest

**Transitional-Provision-Aware Regulatory RAG — 부칙 경과규정·법률–고시 계층 충돌에서의 적용 버전 오류 벤치마크**

「시행일·폐지일·부칙 경과규정·상하위 법령이 얽힌 한국 규제 문서」에 대해 최신 시점·과거 기준일·사건일/처리일 분리 질의를 던지고,
로컬 오픈 LLM 기반 RAG가 **어느 버전을 적용하는지**를 결정론적으로 채점하는 연구 저장소입니다.

- 목표 저널: ① **Information Processing & Management (IPM)** ② **Artificial Intelligence and Law** ③ **Knowledge-Based Systems (KBS)** (구독형 경로·사분위는 투고 직전 재확인)
- 저자: 단독 저자, **Independent Researcher**
- 평가: 엄격한 JSON 출력 + 결정론적 규칙 채점, **정답은 2인 독립 검증**(경과규정·충돌 문항 전수 + 나머지 20%)
- 상태: **설계 v0.2** (브랜치 `docs/q1-redesign-v2`, 문서만 수정). 코드는 아직 v0.1 스캐폴드이며 v0.2 반영 항목은 [`EXPERIMENT_DESIGN.md` §14](EXPERIMENT_DESIGN.md)에 있습니다. 실제 법령 데이터와 본실험은 아직 없습니다.

> **v0.1 → v0.2 핵심 변경** (상세: `EXPERIMENT_DESIGN.md` §0)
> 1. 순환 제거: 제안 기법은 원문에서 **자동 추출한 메타데이터**로 주 결과를 내고, 정답 메타데이터(oracle)는 상한선으로만 사용
> 2. 기여를 **부칙 경과규정 + 법률–고시 계층 충돌 + 감사용 과다·과소 판정 지표**로 좁힘
> 3. 부칙을 유형(종전 규정 적용 / 신법 적용 / 유리한 규정 / 조항별 시행일 / 유예·특례)으로 구조화해 적용 버전을 하나로 결정
> 4. 정답 2인 검증과 κ 보고, 사전 등록 태그, 30분 파일럿 게이트
> 5. 2026년 경쟁 연구(FiscalQA Pro, LawInForce-eCFR, Asking For An Old Friend, NitiBench+, CALRK-Bench, Akremi 2026)를 반영한 Related Work

---

## 1. 실무 동기 — 시점 오류 세 가지

법무·컴플라이언스 현장의 흔한 다툼은 **"그 행위는 당시에는 위반이 아니었고 지금은 위반이다"** 유형입니다.
적용 기준은 행위 시점의 법령이며, 부칙 경과규정이 예외를 만듭니다.

| 오류 유형 | 발생 조건 | 실무 결과 | 코드 태그 |
|---|---|---|---|
| **Stale-Law Error (구법 오적용)** | 현재 시점 질의에 폐지·개정된 구버전 적용 | 현재 위반을 놓침 | `stale_law_error` |
| **Retroactive-Law Error (신법 소급 오적용)** | 과거 기준일 질의에 현행 규정 적용 | 당시 적법한 행위를 위반으로 오판 | `retroactive_law_error` |
| **Transitional-Rule Error (경과규정 오적용)** | 사건일과 처리일이 다를 때 부칙이 고른 버전이 아닌 버전 적용 | 적용 법령·과징금 기준 오판 | `transitional_rule_error` |

세 번째 오류는 2026년 버전형 법령 RAG 연구들이 다루지 않거나 명시적으로 제외한 영역이며, 본 연구의 중심입니다.

---

## 2. 연구 질문 (v0.2)

- **RQ1.** 부칙 경과규정이 걸린 문항에서 적용 버전 오류는 일반 개정 문항보다 얼마나 많고, 부칙 유형별로 다른가?
- **RQ2.** 그 오류는 검색 채널과 생성 채널 중 어디서 생기는가?
- **RQ3.** 메타데이터를 원문에서 **자동 추출**했을 때 버전 인식 파이프라인이 날짜 필터 RAG·다중 버전 인덱스 RAG보다 오류를 줄이는가? oracle 메타데이터와의 격차는 얼마인가?
- **RQ4.** 법률–고시 간 수치·기한 충돌을 얼마나 탐지하는가?
- **RQ5.** 위반 판정의 과다(FP)·과소(FN) 비율은 Arm·모델에 따라 어떻게 다른가?

---

## 3. 기여 (세 가지로 좁힘)

| # | 기여 | 선행연구와의 관계 |
|---|---|---|
| **C1** | 부칙 경과규정 유형 라벨이 붙은 한국 규제 이중 시점 벤치마크 (2인 검증) | LawInForce-eCFR은 transition clauses·retroactivity·tolling을 명시적으로 제외. FiscalQA Pro·Asking For An Old Friend·NitiBench+·CALRK-Bench도 경과규정을 다루지 않음 |
| **C2** | oracle vs 자동 추출 vs 없음 — 메타데이터 출처를 분리한 평가 | 기존 연구는 버전 메타데이터를 주어진 것으로 둠. "정답 메타데이터로 필터하면 이긴다"는 순환을 피함 |
| **C3** | 감사 보고 관점의 과다·과소 판정 지표와 2×2 판정 전이 행렬 | 같은 사실에 규정만 바뀌어 답이 뒤집히는 설계는 LawInForce-eCFR이 선행 → 감사용 FP/FN으로 확장 |

결정론적 채점, 버전·날짜 필터 검색, 사전필터 + 사후검증 구조 자체는 선행연구에 이미 있으므로 기여로 주장하지 않습니다. 서지는 [`EXPERIMENT_DESIGN.md` §3](EXPERIMENT_DESIGN.md) 참고.

---

## 4. 대상 규제 문서 (한국 중심, 영어는 보조)

| # | 문서 | 관할 | 역할 |
|---|---|---|---|
| 1 | 「개인정보 보호법」 | KR | 주 대상. 2023년 전면 개정, 2026-09-11 시행 개정 포함 다중 시점, 부칙 경과규정 |
| 2 | 「개인정보의 안전성 확보조치 기준」(개인정보보호위원회 고시) | KR | 상위 법률과의 계층 충돌 |
| 3 | 「전자금융거래법」·「전자금융감독규정」 | KR | 법률–감독규정 계층, 기한·수치 변경 |
| 4 | NIST CSF 1.1 → 2.0 | US | 보조 (신설·삭제·수치 문항만; 위반 판정 없음) |
| 5 | EU NIS1 → NIS2 | EU | 보조 (신설·삭제·수치 문항만) |

> ⚠️ `data/samples/`는 **합성 샘플**(`is_sample=true`, 실제 법령 아님)입니다. 시행일·부칙은 실제 원문에서 확인해 수집합니다.

---

## 5. 비교 매트릭스 (v0.2)

| Arm | 이름 | 검색 | 생성 | 메타데이터 |
|---|---|---|---|---|
| **0** | `arm0_rule` 순수 규칙 | BM25 + 메타데이터 필터 | 정규식·규칙 판정 | 자동 추출 (주) / oracle (보조) |
| **1** | `arm1_longcontext` 장문 컨텍스트 | 없음 | 로컬 LLM | — (토큰 기준 예산, 잘림 기록) |
| **2a** | `arm2a_rag_mixed` 표준 RAG | 버전 필터 없음 | 로컬 LLM | 없음 |
| **2b** | `arm2b_rag_datefilter` 날짜 필터 RAG | `effective_from <= 기준일` | 로컬 LLM | 자동 추출 |
| **2c** | `arm2c_multiversion` 다중 버전 인덱스 RAG (신설) | 모든 버전 + 시행 구간 머리말 | 로컬 LLM | 자동 추출 |
| **3** | `arm3_version_aware` **제안 기법** | 적용 버전 사전 필터 | 로컬 LLM + 결정론적 사후 검증기 | **자동 추출 (주)** / oracle (상한) |

- 모델: 주 모델 1개(Gemma 계열 자동 탐지, think off)로 본실험. Qwen 계열과 think high는 200문항 층화 부분집합에서 강건성만 확인.
- 본실행 전 **30분 파일럿 게이트**(지연·ETA, 스키마 실패율, 문맥 잘림, 출력 육안 확인) 필수.

---

## 6. 평가 지표 (결정론적)

| 지표 | 정의 |
|---|---|
| `applicable_version_acc` (주) | 예측 인용의 버전이 부칙 규칙으로 정해진 적용 버전과 일치하는 비율 |
| `citation_em` | 예측 인용 집합 == 정답 인용 집합 |
| `retrieval_drift_rate` / `generation_drift_rate` | 검색 채널 / 생성 채널 드리프트 |
| `stale_law_error` / `retroactive_law_error` / `transitional_rule_error` | 방향별 분해 (경과규정은 부칙 유형별로도) |
| `conflict_f1` / `conflict_pair_em` | 계층 충돌·버전 충돌로 나눠 보고 |
| `violation_fp_rate` / `violation_fn_rate` (주) | 위반 과다·과소 판정 비율 |
| `violation_bias` (보조) | 예측 위반 건수 − 정답 위반 건수 (과다·과소가 상쇄될 수 있어 보조로만) |
| `flip_accuracy`, 2×2 Flip Matrix | 짝 사례 판정 전이 |
| `metadata_extraction_acc` | 자동 추출 메타데이터의 필드별 정확도 |

통계: 사전 지정 4개 비교(H1–H4)에 McNemar exact + Holm, 사례 단위 cluster bootstrap 95% CI. 상세는 `EXPERIMENT_DESIGN.md` §9–§11.

> 아래 §7 이후의 저장소 구조·빠른 시작·재현성 절은 **현재 코드(v0.1)** 기준입니다.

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
| `main` | 문서·스캐폴드·코드·샘플 데이터·드라이런 산출물 (v0.1) |
| `docs/q1-redesign-v2` | 설계 문서 v0.2 (README·EXPERIMENT_DESIGN·OPENCODE_PROMPT만 수정, 코드는 v0.1 그대로) |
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

- [`EXPERIMENT_DESIGN.md`](EXPERIMENT_DESIGN.md) — v0.2 설계: 변경 요약(§0), RQ·기여, 2026 선행연구 차별화, 부칙 유형 체계, 사람 검증, 메타데이터 조건(순환 제거), 비교 매트릭스, 파일럿 게이트, 통계·사전 등록, 코드 반영 TODO, 실행 순서
- [`docs/OPENCODE_PROMPT.md`](docs/OPENCODE_PROMPT.md) — 집 PC OpenCode용 단계별 프롬프트 (v0.2: 코드 반영 → 원문·부칙 수집 → 추출기 → QA·검증 패키지 → 통계 스크립트 → 파일럿 게이트 → 사전 등록 → 본실험, 단계마다 멈추고 보고)
- [`data/samples/README.md`](data/samples/README.md) — 합성 샘플 설명

---

**Author**: Independent Researcher (단독 저자). 문의·재현 요청은 GitHub Issues로.
