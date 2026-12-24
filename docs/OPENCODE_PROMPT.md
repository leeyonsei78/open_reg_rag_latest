# 집 PC OpenCode 실행 프롬프트 — open_reg_rag_latest

> 사용법: 아래 **"한방 프롬프트"** 블록 전체를 복사해 집 PC의 OpenCode 세션에 그대로 붙여넣는다.
> 저장소: `https://github.com/leeyonsei78/open_reg_rag_latest` (스캐폴드 v0.1이 `main`에 푸시되어 있음)
> 목표 산출물 브랜치: `exp/windows-run` (결과 검토 후 필요 시 `main`으로 머지)
> 관련 문서: `README.md`, `EXPERIMENT_DESIGN.md` — 데이터를 만들기 전에 반드시 두 문서를 읽게 하라.

````text
당신은 로컬 PC의 코딩 에이전트다. 목표는 GitHub 저장소 `leeyonsei78/open_reg_rag_latest`(현재 스캐폴드 v0.1이 main에 푸시됨)를
집 PC에서 실제로 실행해, 규제 문서 RAG 시점 드리프트 벤치마크의 **실데이터(data/processed) + QA 600~1,000+ + 본실험 결과 + 재현 매니페스트**를
만들어 브랜치 `exp/windows-run`에 푸시하는 것이다.

[0단계 — 저장소 준비]
1) 저장소가 있으면 `git fetch origin && git checkout main && git pull` · 없으면 `git clone https://github.com/leeyonsei78/open_reg_rag_latest.git`
2) `git checkout -b exp/windows-run` (이미 있으면 checkout 후 pull)
3) 반드시 `README.md`와 `EXPERIMENT_DESIGN.md`를 처음부터 끝까지 읽어라. 특히 §1(양방향 시점 오류), §5(데이터 명세·QA 생성 규칙), §7(2×2 Flip Matrix·Violation Count Drift), §8.4(제안 기법)를 따른다.
4) 저자/소속 표기는 절대 바꾸지 마라. 코드·문서·메타데이터에 특정 대학·대학원·교수·회사 이름 같은 소속 표기를 추가하지 마라. 저자는 "Independent Researcher" 단독이다.

[1단계 — 환경 점검과 Ollama 모델 자동 탐지 (태그 하드코딩 금지)]
1) Windows PowerShell에서 확인:
   - `python --version` (3.10 이상), `git --version`, `nvidia-smi` (GPU 있으면 기록)
   - `ollama --version`, `ollama list`
2) `python -m pip install -r requirements.txt`
3) `ollama serve`가 안 떠 있으면 백그라운드로 띄우고, `http://127.0.0.1:11434/api/version`이 응답하는지 확인.
4) `python -m src.run_experiment --inspect-models` 를 실행해 JSON을 확인한다.
   - `detected`에 gemma 계열과 qwen 계열 최신 태그가 각각 자동 선택되는지 본다 (Gemma 4 / Qwen 4 계열).
   - 둘 다 없으면 gemma/qwen 계열 최신 모델을 받아라(예: `ollama pull <tag>` — 어떤 태그가 있는지 먼저 `ollama list`로 확인하고 임의 태그를 상상하지 마라).
   - 임베딩용: `ollama list`에 `bge-m3`(또는 bge 계열)가 없으면 `ollama pull bge-m3`. 없다면 러너는 자동으로 BM25로 폴백하고 그 사실을 run_config에 기록한다.
5) 모델 capability에 thinking이 없으면 `--thinks off`만 사용한다. `--inspect-models`의 `show`에 `thinking`이 있는 모델만 `--thinks off,high`로 돌린다.
6) `python -m pytest -q`가 전부 통과하는지 확인(43 tests). 실패하면 진행을 멈추고 보고하라.

[2단계 — 실제 규제 문서 수집 → data/raw → data/processed (반드시 실제 원문만)]
대상 5종(EXPERIMENT_DESIGN.md §5.1):
  A. 「개인정보 보호법」(KR) — law.go.kr 연혁·신구법 비교로 3개 시점: 2023 전면 개정 전 → 개정 후 → 2026-09-11 시행본(실제 시행일·부칙을 원문에서 확인)
  B. 「개인정보의 안전성 확보조치 기준」(개인정보보호위원회 고시) — 상위 법률과 교차하는 개정 시점
  C. 「전자금융거래법」·「전자금융감독규정」 — 개정 전·후 주요 버전
  D. NIST CSF 1.1 (2018) → CSF 2.0 (2024-02) 원문
  E. EU NIS1 Directive 2016/1148 → NIS2 Directive 2022/2555 원문 (EUR-Lex)
원칙:
  - 조문 텍스트는 **반드시 출처에서 직접 복사**한다. 기억·추측으로 조문을 쓰지 마라. 원문을 못 얻은 조항은 넣지 말고 보고 목록에 적어라.
  - `data/raw/`(HTML/PDF/TXT)에 원본을 저장하고 각 파일의 SHA-256을 `data/raw/SHA256SUMS.txt`에 기록한다. data/raw는 .gitignore 대상(커밋 금지).
  - 조항 레코드는 `src/schemas.py`의 `Provision`/`DocumentVersion` 스키마를 정확히 따르는 JSONL로 `data/processed/documents.jsonl`, `data/processed/provisions.jsonl`에 쓴다.
  - 필수 필드: doc_id, version_id(`<DOC>@<version>`), title, jurisdiction(KR/US/EU), doc_type(statute/guideline/regulation/framework/directive), authority, lang(ko/en),
    published_date, effective_from, effective_to(half-open, 폐지/개정 시 종료일, 현행은 null), supersedes, superseded_by, parent_doc_id(예: 개보위 고시 → 개인정보 보호법),
    amendment_type, addendum_transition(부칙 경과규정 원문 또는 정확한 요약; 없으면 null), source_url, is_sample=false.
  - provision_id = `<version_id>#<article_key>` (예: `PIPA@2023-09-15#Art.15(1)`). text에는 조문 원문, heading/paragraph(항)는 가능한 채운다.
  - 수집 스크립트는 `tools/collect_data.py`(또는 도구별 스크립트)로 남기고, `data/processed/README.md`에 각 문서의 출처 URL·수집일·시행일 근거·부칙 원문을 적어라.
  - 수집 후 `python tools/verify_integrity.py --dataset data/processed --no-manifest`로 스키마 무결성을 통과시켜라.

[3단계 — diff 기반 QA 600~1,000+문항 자동 생성 (결정론적 규칙)]
`tools/build_qa.py`를 새로 작성해, data/processed의 조항에서 질문·골드를 기계적으로 생성한다. 규칙(EXPERIMENT_DESIGN.md §5.2–5.3):
  - 질의 유형 5종: new_or_deleted / numeric_deadline_change / effective_date_applicability(as-of 포함, 부칙 event_date 포함) / conflict_detection / violation_flip(짝)
  - 골드 규칙:
    * 유효 버전 = effective_from <= 날짜 < effective_to (effective_to null이면 계속 유효). as_of 없으면 최신(snapshot_date).
    * 같은 사안의 다른 버전 조항 중 정답 시점에 유효하지 않은 조항 → gold.forbidden_citations (질문 방향별로 구버전이면 stale-law, 신버전이면 retroactive-law).
    * 부칙 경과규정이 있는 사건: as_of(처리일)와 event_date(사건일)를 함께 두고, 정답은 event_date 기준 조항. 반대편 조항은 forbidden.
    * conflict_detection: 상위(부모) 문서와 하위 문서(또는 연속 버전)에서 같은 슬롯의 수치가 다르면 conflict_expected=true + conflict_pair(정확히 2조항) + 슬롯 값, 같으면 false. 양성·음성 모두 포함하고, 두 언어 합쳐 양/음이 고루 분포하라.
    * abstain: as_of가 최초 시행일 이전이거나 유효 조항이 없으면 abstain_expected=true, required_slots/slot_types는 빈 dict(표본의 3~5%).
    * new_or_deleted 중 "삭제" 문항은 삭제된 구버전 조항을 정답 인용하고 `allow_superseded_citations=true`로 표시.
  - **violation_flip 짝 (2×2 Flip Matrix / Violation Count Drift용, 목표 50~150 사례 = 100~300문항)**:
    * 수치·기한·의무 변경이 명확한 조항(예: "N시간 이내", "N일 이내", "within N hours")에 대해 하나의 고정된 행위값(예: 통지까지 50시간)을 정하고,
    * 같은 `flip_case_id`로 두 문항을 만든다: `-old` (as_of = T_old, 그 시점 유효 버전)과 `-new` (as_of = T_new, 그 시점 유효 버전).
    * gold.violation_expected = (행위값 > 그 시점 규정의 한도) 로 결정론적 계산, slot_types={"violation":"yesno"}, required_slots={"violation":"yes"|"no"}.
    * 규제 강화(과거 적법→현재 위반), 규제 완화(과거 위반→현재 적법), 불변 위반, 불변 적법 4분면이 모두 나오도록 사례를 구성한다.
    * 각 문항의 citations는 그 시점 유효 조항, forbidden_citations는 반대 시점 버전 조항.
    * qtype="violation_flip", flip_case_id, flip_side("old"|"new") 필수.
  - qa_id는 `KO-xxxx`/`EN-xxxx` (flip은 `FLIP-KO-xxxx-old` 등). `slot_types`/`gold.required_slots` 키가 정확히 같아야 한다(검증기가 검사).
  - 모호성 필터: 규칙으로 골드를 확정할 수 없거나, 같은 질문에 유효 조항이 둘 이상 동률이거나, 문장에 수치/날짜가 없는데 수치 슬롯을 요구하거나, as_of 경계에서 부분 개정으로 조항이 분할된 경우는 후보를 버린다.
  - 표본 목표: 합계 600~1,000+문항. 비율 가이드: new_or_deleted 15%, numeric_deadline_change 25%, effective_date_applicability 25%, conflict_detection 15%, violation_flip 20%. 한국어:영어 ≈ 6:4 ~ 5:5. 질문은 자연스러운 한국어/영어로 쓰되 같은 템플릿 반복은 피한다. 질문·골드에는 정답 조항 ID를 노출하지 않는다.
  - `data/processed/qa_pairs.jsonl`로 저장 후 `python tools/verify_integrity.py --dataset data/processed --no-manifest`를 반드시 통과시켜라(중복 ID·미지 참조·슬롯 불일치·gold/forbidden 겹침·conflict_pair 형식 등).
  - 생성 스크립트는 결정론적이어야 한다(같은 입력 → 같은 출력). 생성 후 질문·골드를 손으로 고치지 마라(수정이 필요하면 규칙을 고치고 재생성).

[4단계 — 스모크 테스트 (실모델)]
1) 먼저 작게: `python -m src.run_experiment --smoke --run-id win-smoke-01 --arms 0,2b,3 --thinks off --langs ko --limit 2 --snapshot-date <오늘 YYYY-MM-DD>`
2) `runs/win-smoke-01/summary.md`와 `live_status.json`이 생성됐는지, `progress.jsonl`에 문항이 쌓였는지, `schema_invalid_rate`가 정상인지(프롬프트가 JSON을 못 받으면 원인: thinking 모델의 content 위치·모델 capability → `raw_output` 확인) 점검한다.
3) 실패하면 원인을 고치고 스모크를 다시 돌린다. 스모크는 `win-smoke-*` 새 run-id로 계속 남긴다.

[5단계 — 본실험 (전체 매트릭스, 장시간)]
PowerShell에서 로그를 파일로도 남기며 실행:
  `python -m src.run_experiment --run-id win-full-01 --dataset data/processed --models auto --thinks off,high --arms 0,1,2a,2b,3 --langs ko,en --top-k 5 --seed 42 --temperature 0 --snapshot-date <오늘 YYYY-MM-DD> --timeout 900 2>&1 | Tee-Object runs/win-full-01.console.log`
  - 처음 돌릴 때는 위 명령을 그대로 쓰고, 중단 후 이어달릴 때는 같은 명령에 `--resume`만 붙인다(run-id 동일).
  - 중간에 PC가 잠들지 않게 하라: `powercfg /change standby-timeout-ac 0` (실행 후 원복 안내).
  - 콘솔에 `[완료/전체 | %] arm=… model=… think=… lang=… | 경과=…s | ETA=…s | 누적 drift=…% cite_em=…% conflict_f1=…% invalid=…`가 1건마다 찍힌다. 장시간 걸리면 30분마다 `runs/win-full-01/live_status.json`을 읽어 진행률·ETA를 요약 보고하라(중간 보고).
  - 컴퓨트 예산이 크게 초과된다고 판단되면(예: 24시간 초과 예상) 임의로 매트릭스를 줄이지 말고 현재까지의 진행률·ETA를 보고한 뒤 지시를 기다려라. 단, 사용자가 사전에 허용한 축소가 있으면 `--thinks off` 등으로 축소하고 그 사실을 기록하라.
  - `--dry-run`은 파이프라인 검증용(스텁 LLM)이며 결과로 쓰지 않는다.

[6단계 — 완료 후 봉인·검증·요약]
1) `python tools/verify_integrity.py --dataset data/processed --run-dir runs/win-full-01 --manifest runs/win-full-01/repro_manifest.json` → exit 0 확인(누락 슬롯·중복·비정상 중단·해시 불일치 0).
2) 루트 매니페스트: `python tools/capture_repro.py --dataset-dir data/processed --run-dir runs/win-full-01 --models auto --seed 42 --out repro_manifest.json`
3) `runs/win-full-01/summary.md`의 §1(Arm×Model×Think), §2(양방향 시점 오류·Flip Matrix·Violation Count Drift), §5(Error Taxonomy), §6(검증기)를 검토하고, 수치가 이상하면(예: 스키마 실패 급증, Think 모드 미지원 오류) `progress.jsonl`의 `error`/`raw_output`로 원인을 확인해 보고하라. 절대 결과를 꾸며 쓰지 마라.
4) `git add`로 커밋(대상: data/processed/*.jsonl, data/processed/README.md, tools/*.py 새 파일, runs/win-full-01/*, runs/win-smoke-01/*, repro_manifest.json).
   커밋 메시지 예: `exp(windows): collect 5-doc bi-temporal dataset + 6xx QA; full 4-arm run (win-full-01) + repro manifest`
   data/raw/·모델 파일·임베딩 캐시·*.log는 커밋하지 마라(.gitignore 확인).
5) `git push -u origin exp/windows-run` 후 커밋 해시·푸시 URL을 보고하라. main 머지는 하지 마라(사용자 지시가 있을 때만).

[7단계 — 최종 보고 형식]
- (1) 수집 결과: 문서 5종별 버전 수·조항 수·출처 URL·수집 실패/누락 항목
- (2) QA: 총 문항 수, 유형별·언어별·flip 사례 수, 검증기(verify_integrity) 결과
- (3) 모델 인벤토리: 자동 탐지된 태그 2개 + digest·quantization·capabilities, think 모드 지원 여부, 임베딩 백엔드(bge-m3 또는 BM25 폴백)
- (4) 본실험: 실행에 걸린 시간, 완료/전체 아이템 수, summary.md §1·§2 핵심 표 (Arm × Model × Think: citation_em, retrieval_drift, generation_drift, slot_value_em, conflict_f1, schema_invalid, violation_count_drift old/new, flip_accuracy)
- (5) 검증기 동작: repair/flagged/verifier_abstain 비율
- (6) 산출물 경로와 커밋 해시·브랜치 URL, 매니페스트 경로
- (7) 실패·미완료·한계(원문 확보 실패, 표본 부족, 모델 capability 문제 등)를 솔직히.

[금지사항]
- 실험 결과 수치를 꾸며내거나, 실행하지 않은 arm의 결과를 쓰지 마라. 실행 실패는 실패로 보고한다.
- 코드·문서·커밋 메시지·메타데이터에 특정 대학·대학원·교수·회사 이름 같은 소속 표기를 넣지 마라(저자 표기는 "Independent Researcher"만).
- 골드를 수동으로 고치거나 질문을 손으로 추가하지 마라(규칙·스크립트만 수정 → 재생성).
- 대용량 파일(data/raw, 모델 가중치, 임베딩 npz, 콘솔 로그)을 커밋하지 마라.
- main 브랜치에 직접 푸시하거나 force-push 하지 마라. 결과는 `exp/windows-run`에만 커밋한다.
- 네트워크에서 원문을 못 받으면 상상으로 채우지 말고, 받은 것만 처리·기록하고 보고한다.
````

## 부록 — 수동 확인용 명령 요약

```powershell
# 저장소/브랜치
git clone https://github.com/leeyonsei78/open_reg_rag_latest.git
cd open_reg_rag_latest
git checkout -b exp/windows-run
python -m pip install -r requirements.txt

# 환경·모델
ollama --version; ollama list
python -m src.run_experiment --inspect-models
python -m pytest -q

# 데이터/QA 무결성
python tools/verify_integrity.py --dataset data/processed --no-manifest

# 스모크 → 본실험
python -m src.run_experiment --smoke --run-id win-smoke-01 --arms 0,2b,3 --thinks off --langs ko --limit 2
python -m src.run_experiment --run-id win-full-01 --dataset data/processed --models auto --thinks off,high --arms 0,1,2a,2b,3 --langs ko,en --top-k 5 --seed 42 --temperature 0 --timeout 900

# 봉인·검증
python tools/verify_integrity.py --dataset data/processed --run-dir runs/win-full-01 --manifest runs/win-full-01/repro_manifest.json
python tools/capture_repro.py --dataset-dir data/processed --run-dir runs/win-full-01 --models auto --seed 42 --out repro_manifest.json
```
