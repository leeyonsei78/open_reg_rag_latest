# 집 PC OpenCode 프롬프트 — v0.2 실행 (스모크 1차 결과 반영)

> 사용법: 아래 블록 전체를 OpenCode에 한 번 붙여넣는다. 에이전트는 각 **[멈춤]** 지점에서 보고하고 기다린다. 보고를 확인한 뒤 "계속"이라고 답하면 다음 단계로 간다.
> 근거: `EXPERIMENT_DESIGN.md` v0.2 (브랜치 `docs/q1-redesign-v2`), 스모크 1차 보고(12/12 완료, 실제 호출 8건 약 309초, 전체 17,000셀 약 145시간 예상, 임베딩 오류로 BM25 폴백, Qwen이 `slots` 누락으로 schema-invalid 1/12).

````text
당신은 집 PC의 코딩 에이전트다. 저장소 leeyonsei78/open_reg_rag_latest의 실험을 설계 v0.2(브랜치 docs/q1-redesign-v2의 EXPERIMENT_DESIGN.md)에 맞게 다시 준비하고 실행한다.
1차 스모크 결과: 12/12 완료, 모델 gemma4:12b·qwen4:latest, 임베딩은 Ollama 오류로 BM25 폴백, schema-invalid 1/12(Qwen이 slots 누락), 실제 호출 8건 약 309초 → v0.1 전체 매트릭스 17,000셀은 약 145시간 예상.
이번 목표: v0.1 전체 매트릭스를 그대로 돌리지 않고, 설계 v0.2의 주 실험을 원칙에 따라 정한 범위로 줄여 36시간 안에 끝나게 준비한다. 줄이는 기준은 아래 [축소 규칙]으로 미리 정해 두고, 사전 등록 문서에 이탈(deviation)로 기록한다.

[공통 규칙]
- 각 [멈춤]에서 반드시 멈추고 보고한 뒤 사용자의 "계속"을 기다린다. 보고 형식: (1) 한 일 (2) 커밋 해시·브랜치 (3) 테스트 결과 (4) 숫자 근거 (5) 확인이 필요한 점.
- main에 푸시·머지하지 않는다. force-push 금지. 작업 브랜치는 exp/windows-run.
- EXPERIMENT_DESIGN.md(v0.2)를 처음부터 끝까지 읽고 따른다. 설계와 다르게 해야 하면 멈추고 이유를 보고한다.
- 결과 수치를 꾸며내지 않는다. 실행하지 않은 것은 실행하지 않았다고 쓴다.
- 정답(gold)·검증 라벨을 손으로 고치지 않는다. 생성 규칙을 고치고 다시 생성한다.
- 조용한 폴백 금지: 임베딩·모델·스키마 설정이 의도와 다르게 바뀌면 실행을 멈추고 오류로 끝낸다.
- 저자 표기는 "Independent Researcher" 단독. 소속 이름(대학·회사)을 코드·문서·커밋에 넣지 않는다.
- data/raw/, 모델 가중치, 임베딩 캐시, *.log는 커밋하지 않는다.
- 10분 넘게 걸리는 실행은 OpenCode 셸에서 돌리지 않는다(OpenCode가 끝나면 함께 죽는다). 별도 PowerShell 창에서 스크립트로 돌리고, 한 번에 하나만 돌린다.
- 이 PC는 다른 실험과 GPU(RTX 3050 6GB)를 같이 쓴다. 장시간 실행 전에 `ollama ps`와 `nvidia-smi`를 확인해, 이 저장소가 아닌 프로세스가 GPU를 쓰고 있으면 시작하지 말고 보고한다.

[단계 0 — 현재 상태 보존과 진단]
1) `git status`, `git branch -vv`, `git log --oneline -10`으로 지금 로컬 브랜치·커밋·변경 파일을 확인한다.
2) 지금까지 만든 것(data/processed/*.jsonl, data/processed/README.md, 수집·QA 생성 스크립트, runs/win-smoke-*/)을 현재 브랜치에 커밋하고 원격 브랜치 exp/windows-run-v01-smoke로 푸시해 보존한다(이 브랜치는 기록용, 이후 수정하지 않음).
3) 새 작업 브랜치: `git fetch origin && git checkout -b exp/windows-run origin/docs/q1-redesign-v2`. 그다음 보존 브랜치에서 데이터와 수집 도구만 가져온다: `git checkout exp/windows-run-v01-smoke -- data/processed tools/<수집·QA 생성 스크립트들>` (러너·src 코드는 가져오지 않는다).
4) 진단해서 보고한다:
   a. QA 현황: 총 문항 수, qtype별·언어별 수, event_date가 있는 문항 수, violation_flip 사례 수, 문서별 버전·조항 수.
   b. 정답 생성 방식: event_date 문항의 정답이 v0.1 합집합 규칙(in_force(as_of) ∪ in_force(event_date))으로 만들어졌는지, 부칙 원문을 근거로 하나의 버전을 골랐는지. 부칙 원문(addendum_transition)이 실제로 수집됐는지.
   c. 임베딩 오류: 정확한 오류 메시지, `ollama list`의 임베딩 모델 이름·태그, `ollama --version`, /api/embed 직접 호출 결과(짧은 문장 1개, 실패 시 상태 코드와 본문).
   d. schema-invalid 1건: progress.jsonl의 raw_output 원문과 error, 그 호출의 think 설정과 응답의 thinking 필드 길이.
   e. 스모크 호출 8건의 모델·arm·think별 지연(초)과 prompt_eval_count·eval_count 표.
[멈춤 0]

[단계 1 — 코드 v0.2 핵심 반영]
EXPERIMENT_DESIGN.md §14 중 아래를 구현하고 단위 테스트를 쓴다. 기존 43개 테스트도 통과해야 한다.
1) 부칙·적용 버전: schemas.py에 TransitionRule(transition_type ∈ {old_rule_applies, new_rule_applies, favorable_rule, staggered_effect, grace_or_special, undetermined}, applies_to, trigger, effective_from, source_text, source_url), QAPair에 transition_rule_id·conflict_scope, qtype transitional_application. version_graph.py에 applicable_version(...)(§5.5 규칙 1; 합집합 금지). 정답·retrieval_drift·verifier OUT_OF_WINDOW가 모두 applicable_version을 쓰게 한다.
2) 메타데이터 조건: --metadata oracle|extracted|none, --addendum raw|summary|none(기본 raw). extracted는 data/processed/metadata_extracted.jsonl만 읽고, 없으면 오류로 끝낸다.
3) Arm 2c(arm2c_multiversion): 모든 버전을 시행 구간 머리말과 함께 인덱싱, 필터 없이 검색.
4) 스키마 강제: Ollama chat의 format에 "json" 대신 ModelAnswer의 JSON 스키마(pydantic model_json_schema)를 넣는다. 파싱·검증 실패 시 같은 프롬프트로 1회만 재요청(schema_retry)하고, 모든 LLM arm에 똑같이 적용한다. Arm 3 검증기의 교정 재시도와는 따로 센다. progress.jsonl에 schema_retry 여부와 최종 schema_invalid를 기록한다.
5) think 확인: think off 호출에서 응답 thinking 필드가 비었는지 기록하고(thinking_chars), off인데 thinking이 나오면 그 호출을 오류로 표시한다. 모델이 thinking capability가 없으면 think high 조건을 만들지 않는다.
6) 임베딩: --retriever dense_ollama를 지정하면 임베딩 모델이 없거나 호출이 실패할 때 BM25로 바꾸지 말고 오류로 끝낸다(auto 모드의 조용한 폴백 제거). 조항 임베딩과 모든 질문의 임베딩을 본실행 전에 한 번에 미리 계산해 캐시(npz, 해시 기록)하는 서브커맨드 --precompute-embeddings를 추가한다. 본실행 중에는 임베딩 모델을 부르지 않는다(6GB GPU에서 LLM과 임베딩 모델이 번갈아 올라가며 느려지는 것을 막음).
7) 문맥 예산: 토큰 기준으로 자르고, 응답 prompt_eval_count가 num_ctx의 95% 이상이면 context_truncated 태그.
8) 실행 범위 지정: --qa-ids <파일>(문항 ID 목록)과 --plan <yaml>(조건별 모델·think·arm·문항 목록)을 받는 실행 방식 추가. 계획 파일의 SHA-256을 run_config에 기록한다.
9) 지표: applicable_version_acc, violation_fp_rate, violation_fn_rate, 부칙 유형별 transitional_rule_error, conflict_scope별 conflict_f1.
10) tools/analyze_stats.py: H1–H4(§11.1)에 McNemar exact + Holm, 사례 단위 cluster bootstrap 95% CI(10,000회, seed 42), FP/FN 분리, stats_report.md 출력. 그리고 --power 모드: 파일럿에서 관측한 불일치 비율 p_d와 최소 관심 차이 δ(기본 0.15)로 McNemar 표본 수를 계산한다(n ≈ (z_{α/2}·√p_d + z_β·√(p_d − δ²))² / δ², α=0.05/4(Holm 최악), 검정력 0.8).
11) 합성 샘플에 부칙 유형별 사례·계층 충돌 사례를 추가하고, --dry-run으로 모든 arm × 메타데이터 조건이 도는지, analyze_stats.py가 도는지 확인한다(성과 아님).
커밋·푸시(exp/windows-run).
[멈춤 1]

[단계 2 — 데이터 v0.2: 부칙 구조화, QA 재생성, 분할, 메타데이터 추출기]
1) 수집된 부칙 원문으로 data/processed/transition_rules.jsonl을 만든다. 각 규칙에 유형을 붙이되 원문만으로 확정되지 않으면 undetermined와 이유를 적는다. 부칙 원문이 수집되지 않은 버전은 원문을 다시 수집한다(출처에서 직접, 추측 금지).
2) QA를 v0.2 규칙으로 다시 생성한다(tools/build_qa.py): event_date 문항은 applicable_version 하나만 정답, undetermined 부칙에 걸린 문항은 제외, transitional_application 최소 150문항(아래 검정력 계산의 기본값), violation_flip은 한국 문서만, 영어 문서는 new_or_deleted·numeric_deadline_change만. 결정론적 생성.
3) dev/test 분할을 문서군 단위로 정해 data/processed/split.json에 이유와 함께 기록·커밋한다. 이후 test로는 아무것도 조정하지 않는다.
4) tools/extract_metadata.py(규칙 파서 + 로컬 LLM 엄격 JSON): 원문만 입력, 정답 메타데이터 파일에 접근하지 않는다. dev에서만 개발·조정 → 커밋 고정 → test에 1회 실행 → data/processed/metadata_extracted.jsonl, reports/metadata_extraction.md(필드별 정확도, 부칙 유형 F1; dev와 test 따로).
5) verify_integrity 통과. 보고: v0.1 QA 대비 바뀐 문항 수(정답이 달라진 문항 수 포함), qtype·언어·부칙 유형별 문항 수, 제외 문항과 사유.
커밋·푸시.
[멈춤 2]

[단계 3 — 사람 검증 패키지]
tools/make_annotation_sheet.py와 tools/score_agreement.py를 만들고(설계 §5.6), 평가자 2명용 시트를 만든다: transitional_application·conflict_detection 전수 + 나머지 층화 무작위 20%(seed 기록), 시트마다 다른 순서, 원문 조항·부칙 원문·질문·제안 정답·라벨 칸(맞음/틀림/판단불가, 올바른 값). 에이전트는 라벨을 채우지 않는다. 시트와 순서 파일의 SHA-256을 커밋.
[멈춤 3] (사람이 라벨링하는 동안 단계 4 파일럿은 진행해도 된다)

[단계 4 — 30분 파일럿 게이트와 실행 계획 확정]
1) 시작 전: `ollama ps`, `nvidia-smi`로 다른 실험이 GPU를 쓰지 않는지 확인. powercfg의 현재 수면 설정 값을 먼저 기록해 두고 수면을 끈다(끝난 뒤 원래 값으로 되돌리는 명령을 보고).
2) --precompute-embeddings 실행 → 임베딩 모델 이름·digest·차원·캐시 해시 기록. 실패하면 멈추고 보고(BM25로 진행하지 않는다).
3) 파일럿: dev 세트에서 qtype 층화 30문항 × 아래 모든 조건. (별도 PowerShell 창, run-id pilot-v02-01)
   - gemma4:12b think off: arm 1, 2a, 2b, 2c, 3(extracted), 3(oracle)
   - qwen4:latest think off: arm 2b, 2c, 3(extracted)
   - gemma4:12b think high: arm 2b, 3(extracted) (thinking capability가 있을 때만)
   - arm 0(extracted, oracle): LLM 없음
4) 게이트 판정(하나라도 실패하면 본실험 금지, 원인과 함께 보고):
   G1 schema_invalid(재요청 후) ≤ 2% (모델별)
   G2 think off 호출의 thinking_chars 전부 0
   G3 context_truncated 0건 (prompt_eval_count/num_ctx 표 첨부)
   G4 임베딩: 본실행 중 임베딩 모델 호출 0회, 검색기 dense_ollama로 기록
   G5 arm별 출력 3건 원문 확인(정답 노출·형식 이상 없음)
   G6 프로세스를 강제 종료했다가 --resume으로 이어지는지
5) 실행 계획 계산(tools/plan_budget.py로 자동 계산, 결과 reports/budget.md):
   - 조건별 평균 지연(초/문항, schema_retry·Arm 3 교정 포함)을 파일럿에서 측정.
   - analyze_stats.py --power로 H1(transitional_application, Arm 3-extracted vs Arm 2b)의 필요 표본 수 n_req를 파일럿 불일치 비율로 계산. n_req가 test의 transitional_application 문항 수보다 크면 멈추고 보고(문항 추가 필요).
   - 아래 [축소 규칙]을 순서대로 적용해 Tier 1 ETA가 30시간 이하가 되는 첫 계획을 고른다. 각 Tier의 문항 목록(qa_ids 파일, seed 42 층화 추출)과 plan yaml을 만들고 SHA-256을 기록한다.
[멈춤 4] — 계획표(Tier별 조건·문항 수·예상 시간·검정력)를 보고하고 승인을 기다린다.

[축소 규칙] (미리 정한 순서. 이 순서 밖의 축소는 하지 않는다)
- Tier 1 (확증, H1–H4): gemma4:12b, think off. arm 0(extracted·oracle), 1, 2a, 2b, 2c, 3-extracted, 3-oracle. test 전체.
  · R1: ETA > 30시간이면 new_or_deleted·numeric_deadline_change 문항을 유형 내 층화로 50%까지 줄인다.
  · R2: 그래도 넘으면 arm 1과 arm 2a를 test의 층화 300문항으로 줄인다(H1–H4에 쓰이지 않는 arm).
  · R3: 그래도 넘으면 effective_date_applicability·violation_flip을 층화로 50%까지 줄인다.
  · 절대 줄이지 않는 것: transitional_application·conflict_detection 전체, arm 2b·2c·3-extracted·3-oracle.
  · R3 후에도 30시간을 넘으면 멈추고 보고한다.
- Tier 2 (강건성, 탐색적): qwen4:latest, think off, arm 2b·2c·3-extracted, test 층화 200문항(transitional_application 60문항 포함). 목표 12시간 이하, 넘으면 문항 수를 줄이고 기록.
- Tier 3 (탐색적): gemma4:12b think high, arm 2b·3-extracted, test 층화 100문항. 목표 8시간 이하. thinking capability가 없으면 생략하고 기록.
- 모든 축소는 prereg/DEVIATIONS.md에 "v0.1 전체 매트릭스(약 17,000셀, 약 145시간) 대비" 무엇을 왜 뺐는지 적는다. 실행 순서는 Tier 1 → Tier 2 → Tier 3, 한 번에 하나씩.

[단계 5 — 사전 등록]
사람 검증이 끝나 κ·조정 결과와 봉인 해시가 커밋된 뒤에만 진행한다. prereg/PREREG_v1.md: 동결 해시(qa_pairs, 검증 라벨, metadata_extracted, split, plan yaml, qa_ids 파일), 추출기 커밋, H1–H4, n_req 계산 근거, Tier 계획, 제외 규칙, 파일럿 요약, DEVIATIONS.md 링크, 실행 명령. 커밋 후 annotated tag prereg-v1 생성·푸시.
[멈춤 5]

[단계 6 — 본실험]
- scripts/run_queue.ps1: Tier 1 → Tier 2 → Tier 3을 순서대로 실행하는 큐. 각 Tier는 같은 run-id로 --resume 가능, 로그는 runs/queue.log. 별도 PowerShell 창에서 실행한다(예: Start-Process powershell -ArgumentList '-NoExit','-ExecutionPolicy','Bypass','-File','scripts\run_queue.ps1'). 시작 후 PID를 보고한다.
- 30분마다 live_status.json의 진행률·ETA를 요약해 보고할 수 있게 scripts/status.ps1을 만든다.
- 각 Tier가 끝나면 verify_integrity → capture_repro 매니페스트 봉인 → analyze_stats.py(Tier 1만 확증, 나머지는 탐색적 표기).
- 커밋·푸시 후 보고: 실행 시간, 완료/계획 수, H1–H4 표(지표 [95% CI], p, p_Holm), 메타데이터 격차(3-oracle − 3-extracted), 부칙 유형별 오류, FP/FN, schema_invalid·schema_retry 비율, 검증기 개입 통계, 수면 설정 원복 명령, 실패·한계.
[멈춤 6]
````
