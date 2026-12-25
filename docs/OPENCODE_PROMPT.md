# 집 PC OpenCode 실행 프롬프트 — open_reg_rag_latest (v0.2)

> 사용법: 아래 프롬프트를 **단계별로 하나씩** 집 PC의 OpenCode 세션에 붙여넣는다. 각 단계는 끝나면 멈추고 보고한다. 보고를 확인한 뒤 다음 단계를 붙여넣는다.
> 설계 문서: 브랜치 `docs/q1-redesign-v2`의 `README.md`, `EXPERIMENT_DESIGN.md` (v0.2)
> 작업·결과 브랜치: `exp/windows-run` (main 직접 푸시·머지·force-push 금지)
> **스모크 1차 이후에는 [`OPENCODE_PROMPT_v0.2_run.md`](OPENCODE_PROMPT_v0.2_run.md)를 쓴다** (현재 상태 보존, 임베딩·스키마 수정, 축소 규칙, 파일럿 게이트, 사전 등록, 본실험 큐).
> v0.1의 "한방 프롬프트"는 폐기했다. 이유: 순환 설계·부칙 처리·사람 검증·파일럿 게이트가 빠져 있었고, 계산량이 PC 성능 대비 과대했다(`EXPERIMENT_DESIGN.md` §0).

---

## 공통 규칙 (모든 단계 프롬프트 앞에 함께 붙인다)

````text
[공통 규칙]
- 저장소: leeyonsei78/open_reg_rag_latest. 작업 브랜치는 exp/windows-run. 처음이면 `git fetch origin && git checkout -b exp/windows-run origin/docs/q1-redesign-v2`, 이미 있으면 checkout 후 pull.
- 반드시 EXPERIMENT_DESIGN.md(v0.2)를 처음부터 끝까지 읽고 그 설계를 따른다. 설계와 다르게 해야 하면 멈추고 이유를 보고한다.
- 저자 표기는 "Independent Researcher" 단독. 코드·문서·커밋 메시지·메타데이터에 대학·회사 등 소속 이름을 넣지 않는다.
- 결과 수치를 꾸며내지 않는다. 실행하지 않은 것은 실행하지 않았다고 보고한다.
- 정답(gold)과 검증 라벨을 손으로 고치지 않는다. 고칠 때는 생성 규칙을 고치고 다시 생성한다.
- data/raw/, 모델 가중치, 임베딩 캐시, *.log는 커밋하지 않는다.
- main에 푸시·머지하지 않는다. force-push 금지.
- 장시간 실행은 OpenCode 셸이 아닌 별도 PowerShell 창에서 돌린다(OpenCode 종료 시 같이 죽지 않도록). 두 개의 장시간 실행을 동시에 띄우지 않는다.
- 각 단계가 끝나면 멈추고: (1) 한 일 (2) 커밋 해시 (3) 테스트 결과 (4) 확인이 필요한 점 을 보고한다.
````

---

## 단계 1 — 코드 v0.2 반영 (설계 §14)

````text
[단계 1] EXPERIMENT_DESIGN.md §14의 코드 반영 항목을 구현한다.
1) src/schemas.py: TransitionRule 레코드(transition_type ∈ {old_rule_applies, new_rule_applies, favorable_rule, staggered_effect, grace_or_special}, applies_to, trigger, effective_from, source_text, source_url), QAPair에 transition_rule_id·conflict_scope 추가. qtype에 transitional_application 추가.
2) src/version_graph.py: applicable_version(family, as_of, event_date, rules) 구현(§5.5 정답 규칙 1). 기존 valid_version_ids는 하위 호환용으로만 남긴다.
3) 정답·검색 드리프트·검증기 OUT_OF_WINDOW가 모두 applicable_version을 쓰도록 scorer/verifier/run_experiment를 고친다(§6).
4) run_experiment: --metadata oracle|extracted|none, --addendum raw|summary|none(기본 raw), Arm 2c(arm2c_multiversion) 추가. 메타데이터 extracted 조건은 data/processed/metadata_extracted.jsonl을 읽는다(없으면 명확한 오류).
5) 문맥 예산을 토큰 기준으로 바꾸고, 응답의 prompt_eval_count를 progress.jsonl에 기록, num_ctx를 넘으면 context_truncated 태그.
6) scorer: applicable_version_acc, violation_fp_rate, violation_fn_rate, 새 태그(§10). violation_bias는 보조로 유지.
7) tools/analyze_stats.py: 사전 지정 비교 H1–H4(§11.1)에 McNemar exact + Holm, 사례 단위 cluster bootstrap 95% CI(10,000회, seed 42), FP/FN 분리. stats_report.md 생성.
8) 합성 샘플(tools/make_sample_data.py)에 부칙 유형별 사례와 계층 충돌 사례를 추가하고, 각 항목에 단위 테스트를 쓴다. 기존 43개 테스트도 통과해야 한다.
9) 드라이런(--dry-run)으로 전 Arm × 메타데이터 조건이 도는지 확인하고, analyze_stats.py를 드라이런 결과에 돌려 본다(성과 아님, 동작 확인만).
10) 커밋·푸시(exp/windows-run) 후 멈추고 보고한다.
````

## 단계 2 — 원문 수집과 부칙 구조화 (설계 §5.1, §5.4)

````text
[단계 2] 실제 규제 문서를 수집하고 조항·부칙을 구조화한다.
대상: ① 개인정보 보호법(2023년 전면 개정 전·후, 2026-09-11 시행본 포함 다중 시점) ② 개인정보의 안전성 확보조치 기준(개인정보보호위원회 고시) ③ 전자금융거래법·전자금융감독규정 ④ NIST CSF 1.1/2.0(보조) ⑤ EU NIS1/NIS2(보조).
- 조문·부칙·시행일은 반드시 출처(국가법령정보센터 연혁·신구법 비교, 개인정보보호위원회, EUR-Lex, NIST)에서 직접 가져온다. 기억이나 추측으로 쓰지 않는다. 못 얻은 것은 넣지 말고 목록으로 보고한다.
- data/raw/에 원본 저장 + data/raw/SHA256SUMS.txt (data/raw는 커밋 안 함).
- data/processed/documents.jsonl, provisions.jsonl, transition_rules.jsonl 작성(스키마 준수, is_sample=false).
- 각 부칙 조항을 §5.4 유형 중 하나로 라벨하되, 원문만으로 유형이 확정되지 않으면 "undetermined"로 두고 이유를 적는다(이후 문항 생성에서 제외).
- data/processed/README.md에 문서별 출처 URL, 수집일, 시행일 근거 문장, 부칙 원문 위치, 출처 표시 문구를 적는다.
- tools/verify_integrity.py --dataset data/processed --no-manifest 통과.
- 커밋·푸시 후 멈추고 보고: 문서별 버전 수·조항 수·부칙 규칙 수(유형별), undetermined 목록, 수집 실패 목록.
````

## 단계 3 — dev/test 분할과 메타데이터 자동 추출기 (설계 §5.5-7, §7)

````text
[단계 3] 메타데이터 자동 추출기를 만든다. 순환을 막는 핵심 단계다.
1) dev/test 분할을 문서군 단위로 정해 data/processed/split.json에 기록하고 커밋한다(분할 이유도 기록). 이후 test 문서로는 아무것도 조정하지 않는다.
2) tools/extract_metadata.py: 원문(data/raw 또는 provisions 텍스트와 부칙 원문)만 입력으로 받아 시행일·폐지일·부칙 유형·applies_to를 추출한다. 규칙 파서 + 로컬 LLM(엄격 JSON) 조합. documents.jsonl의 effective_* 필드와 transition_rules.jsonl의 정답 라벨은 읽지 않는다(코드에서 경로 접근 자체를 하지 않도록).
3) dev에서만 개발·조정하고, 추출기 커밋을 고정한 뒤 test에 한 번 실행한다.
4) data/processed/metadata_extracted.jsonl 생성, dev와 test 각각의 필드별 정확도와 부칙 유형 분류 F1을 reports/metadata_extraction.md에 기록.
5) 커밋·푸시 후 멈추고 보고.
````

## 단계 4 — QA 생성과 사람 검증 패키지 (설계 §5.3, §5.5, §5.6)

````text
[단계 4] QA를 규칙으로 생성하고 사람 검증용 패키지를 만든다.
1) tools/build_qa.py: §5.5 정답 규칙(적용 버전은 applicable_version 하나, 합집합 금지), 모호성 필터, 유형 비율 가이드, 한국어 70% 이상. transitional_application 최소 120문항. violation_flip은 한국 문서만. 결정론적(같은 입력 → 같은 출력).
2) data/processed/qa_pairs.jsonl 생성 + verify_integrity 통과.
3) tools/make_annotation_sheet.py: 검증 대상(transitional_application·conflict_detection 전수 + 나머지 층화 무작위 20%, seed 기록)을 평가자 2명용 시트 2개로 만든다. 각 시트는 문항 순서를 다르게 섞고, 원문 조항·부칙 원문·질문·제안 정답을 보여 주며, 라벨 칸(맞음/틀림/판단불가, 올바른 값)을 둔다. 평가자에게 다른 평가자의 라벨이 보이지 않게 한다.
4) tools/score_agreement.py: 두 시트를 받아 항목별 Cohen's κ·일치율, 불일치 목록을 출력한다.
5) 시트 파일과 순서 파일의 SHA-256을 기록하고 커밋·푸시 후 멈추고 보고한다. (라벨링은 사람이 한다. 에이전트는 라벨을 채우지 않는다.)
````

> 사람 작업: 저자와 실무자 1인이 각자 시트를 채운다 → `score_agreement.py`로 κ 계산 → 불일치 조정·제외 → 검증 라벨과 `qa_pairs.jsonl` 해시 봉인 커밋.

## 단계 5 — 30분 파일럿 게이트 (설계 §8.3)

````text
[단계 5] 본실행 전에 파일럿을 돌리고 게이트를 판정한다.
- dev 세트 20문항 × 모든 Arm(0, 1, 2a, 2b, 2c, 3) × 메타데이터 조건(Arm 0·3은 extracted와 oracle), 주 모델(Gemma 계열 자동 탐지), think off.
- 먼저 `python -m src.run_experiment --inspect-models`로 모델·digest·quantization·capabilities를 기록하고, `ollama ps`로 다른 모델이 GPU를 쓰고 있지 않은지 확인한다.
- powercfg로 수면 해제(원래 값을 먼저 기록해 두고, 끝난 뒤 원복 명령을 보고).
- 게이트(하나라도 실패하면 본실행 금지, 멈추고 보고):
  1) 호출당 평균·최대 지연과 본실험 ETA(평가 세트 전체 기준) ≤ 36시간
  2) 스키마 실패율 ≤ 5%
  3) context_truncated 0건(Arm 1 포함) — prompt_eval_count와 num_ctx 비교표 첨부
  4) Arm별 출력 3건 원문 첨부(정답 노출·형식 이상 여부)
  5) 중간에 프로세스를 죽였다가 --resume으로 이어지는지 확인
- 파일럿 결과를 reports/pilot.md로 커밋·푸시하고 멈춘다.
````

## 단계 6 — 사전 등록 태그 (설계 §11.4)

````text
[단계 6] 사전 등록 문서 prereg/PREREG_v1.md를 작성하고 태그를 만든다.
- 포함: 동결된 qa_pairs.jsonl·검증 라벨·metadata_extracted.jsonl의 SHA-256, 추출기 커밋 해시, H1–H4 정의, 표본 크기(파일럿에서 추정한 불일치 비율 근거 포함), 제외 규칙, 파일럿 결과 요약, 실행 명령.
- 커밋 후 annotated tag `prereg-v1` 생성·푸시. 태그 이후에는 정답·추출기·분석 계획을 바꾸지 않는다(바꾸면 새 태그와 사유).
- 멈추고 보고.
````

## 단계 7 — 본실험과 분석

````text
[단계 7] 본실험을 별도 PowerShell 창에서 실행한다.
- 주 실험: 평가 세트 전체, 주 모델, think off, Arm 0·1·2a·2b·2c·3, Arm 0·3은 --metadata extracted와 oracle 각각. run-id 예: win-main-01. 로그는 Tee-Object로 파일에 남긴다. 중단 시 같은 명령에 --resume.
- 30분마다 live_status.json의 진행률·ETA를 요약 보고한다.
- 끝나면 verify_integrity(누락·중복·해시) → capture_repro로 매니페스트 봉인 → analyze_stats.py로 stats_report.md 생성.
- 강건성(별도 run-id, 주 실험이 끝난 뒤에만): 200문항 층화 부분집합에서 Qwen 계열 think off, 주 모델 think high.
- 커밋·푸시 후 보고: 실행 시간, 완료/계획 수, H1–H4 결과 표(지표 [95% CI], p, p_Holm), 메타데이터 격차, 부칙 유형별 오류, FP/FN, 검증기 개입 통계, 실패·한계.
````

---

## 부록 — 수동 확인용 명령

```powershell
git fetch origin
git checkout -b exp/windows-run origin/docs/q1-redesign-v2
python -m pip install -r requirements.txt
python -m pytest -q
ollama --version; ollama list; ollama ps
python -m src.run_experiment --inspect-models
python tools/verify_integrity.py --dataset data/processed --no-manifest
```
