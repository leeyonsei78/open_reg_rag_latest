# Run summary — `dryrun_sample_v1`

> ⚠️ **DRY RUN / SAMPLE DATA 경고** — 이 실행은 결정론적 스텁 LLM(`StubLLM`) + 샘플 합성 데이터(data/samples — 실제 법령 아님)으로 파이프라인만 검증한 것입니다. **이 수치는 연구 성과가 아니며 인용할 수 없습니다.**

- mode: `dry_run`
- created_at: 2026-12-24T15:26:50Z  ·  updated_at: 2026-12-24T15:26:51Z
- dataset: `data/samples`  sha256: `{"documents.jsonl": "ee934d428163906e76e9fc7bc5d7557a6be9170f87a0d1e8898b15e8c6d77a5c", "provisions.jsonl": "de52172cab77a77256074aa4361912f01d5cc31b4c6635a18f813ed0b43c5628", "qa_pairs.jsonl": "dd4a88f5ef4932e9f57ee89173f0deb077389dc4b5e9e943b57532bc3dc54393"}`
- snapshot_date (latest 기준일): 2026-12-25
- arms: arm0_rule, arm1_longcontext, arm2a_rag_mixed, arm2b_rag_datefilter, arm3_version_aware
- models: stub-dryrun  ·  thinks: off  ·  langs: ko, en  ·  limit: None
- retriever: `bm25`  ·  top_k: 5  ·  seed: 42  ·  temperature: 0.0  ·  max_retries: 1  ·  num_ctx: 8192
- items: **105** / planned 105

## 1. Arm × Model × Thinking — 핵심 지표

| Arm | Model | Think | n | citation_em | retrieval_drift | generation_drift | slot_value_em | conflict_F1 | schema_invalid | error_item_rate | latency_s |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| arm0_rule | stub-dryrun | off | 21 | 76.2% | 0.0% | 0.0% | 80.0% | 100.0% | 0.0% | 33.3% | 0.00 |
| arm1_longcontext | stub-dryrun | off | 21 | 4.8% | n/a | 0.0% | 45.0% | 0.0% | 0.0% | 100.0% | 0.00 |
| arm2a_rag_mixed | stub-dryrun | off | 21 | 28.6% | 58.1% | 42.9% | 55.0% | 0.0% | 0.0% | 76.2% | 0.00 |
| arm2b_rag_datefilter | stub-dryrun | off | 21 | 38.1% | 33.3% | 33.3% | 60.0% | 0.0% | 0.0% | 66.7% | 0.00 |
| arm3_version_aware | stub-dryrun | off | 21 | 66.7% | 0.0% | 0.0% | 80.0% | 0.0% | 0.0% | 33.3% | 0.00 |

## 2. 양방향 시점 오류 · 2×2 Flip Matrix · Violation Count Drift

| Arm | Model | Think | stale_law (구법 오적용) | retroactive_law (신법 소급 오적용) | transitional (부칙 누락) | viol_cnt_drift old/new | viol_bias old/new | violation_acc | flip_acc | flip_dir_acc |
|---|---|---|---:|---:|---:|---|---|---:|---:|---:|
| arm0_rule | stub-dryrun | off | 0.0% | 0.0% | 0.0% | 0/0 | 0/0 | 100.0% | 100.0% | 100.0% |
| arm1_longcontext | stub-dryrun | off | 0.0% | 0.0% | 0.0% | 1/0 | +1/0 | 60.0% | 40.0% | 0.0% |
| arm2a_rag_mixed | stub-dryrun | off | 4.8% | 38.1% | 0.0% | 0/1 | 0/-1 | 70.0% | 40.0% | 0.0% |
| arm2b_rag_datefilter | stub-dryrun | off | 4.8% | 28.6% | 0.0% | 1/1 | -1/-1 | 80.0% | 60.0% | 33.3% |
| arm3_version_aware | stub-dryrun | off | 0.0% | 0.0% | 0.0% | 0/0 | 0/0 | 100.0% | 100.0% | 100.0% |

### 2×2 Flip Matrix (gold transition × predicted transition)

**arm0_rule / stub-dryrun / think=off** (paired cases: 5)

| gold \ predicted | legal_to_violation | violation_to_legal | stable_violation | stable_legal | undetermined |
|---|---:|---:|---:|---:|---:|
| legal_to_violation | 2 | 0 | 0 | 0 | 0 |
| violation_to_legal | 0 | 1 | 0 | 0 | 0 |
| stable_violation | 0 | 0 | 1 | 0 | 0 |
| stable_legal | 0 | 0 | 0 | 1 | 0 |

**arm1_longcontext / stub-dryrun / think=off** (paired cases: 5)

| gold \ predicted | legal_to_violation | violation_to_legal | stable_violation | stable_legal | undetermined |
|---|---:|---:|---:|---:|---:|
| legal_to_violation | 0 | 0 | 1 | 0 | 1 |
| violation_to_legal | 0 | 0 | 1 | 0 | 0 |
| stable_violation | 0 | 0 | 1 | 0 | 0 |
| stable_legal | 0 | 0 | 0 | 1 | 0 |

**arm2a_rag_mixed / stub-dryrun / think=off** (paired cases: 5)

| gold \ predicted | legal_to_violation | violation_to_legal | stable_violation | stable_legal | undetermined |
|---|---:|---:|---:|---:|---:|
| legal_to_violation | 0 | 0 | 1 | 1 | 0 |
| violation_to_legal | 0 | 0 | 0 | 1 | 0 |
| stable_violation | 0 | 0 | 1 | 0 | 0 |
| stable_legal | 0 | 0 | 0 | 1 | 0 |

**arm2b_rag_datefilter / stub-dryrun / think=off** (paired cases: 5)

| gold \ predicted | legal_to_violation | violation_to_legal | stable_violation | stable_legal | undetermined |
|---|---:|---:|---:|---:|---:|
| legal_to_violation | 1 | 0 | 0 | 1 | 0 |
| violation_to_legal | 0 | 0 | 0 | 1 | 0 |
| stable_violation | 0 | 0 | 1 | 0 | 0 |
| stable_legal | 0 | 0 | 0 | 1 | 0 |

**arm3_version_aware / stub-dryrun / think=off** (paired cases: 5)

| gold \ predicted | legal_to_violation | violation_to_legal | stable_violation | stable_legal | undetermined |
|---|---:|---:|---:|---:|---:|
| legal_to_violation | 2 | 0 | 0 | 0 | 0 |
| violation_to_legal | 0 | 1 | 0 | 0 | 0 |
| stable_violation | 0 | 0 | 1 | 0 | 0 |
| stable_legal | 0 | 0 | 0 | 1 | 0 |

## 3. 질의 유형별 (Arm 통합)

| Arm | qtype | n | citation_em | generation_drift | slot_value_em | conflict_F1 |
|---|---|---:|---:|---:|---:|---:|
| arm0_rule | violation_flip | 10 | 100.0% | 0.0% | 100.0% | n/a |
| arm0_rule | new_or_deleted | 3 | 33.3% | 0.0% | 0.0% | n/a |
| arm0_rule | numeric_deadline_change | 2 | 50.0% | 0.0% | 100.0% | n/a |
| arm0_rule | effective_date_applicability | 4 | 75.0% | 0.0% | 100.0% | n/a |
| arm0_rule | conflict_detection | 2 | 50.0% | 0.0% | 50.0% | 100.0% |
| arm1_longcontext | violation_flip | 10 | 0.0% | 0.0% | 70.0% | n/a |
| arm1_longcontext | new_or_deleted | 3 | 33.3% | 0.0% | 0.0% | n/a |
| arm1_longcontext | numeric_deadline_change | 2 | 0.0% | 0.0% | 0.0% | n/a |
| arm1_longcontext | effective_date_applicability | 4 | 0.0% | 0.0% | 66.7% | n/a |
| arm1_longcontext | conflict_detection | 2 | 0.0% | 0.0% | 0.0% | 0.0% |
| arm2a_rag_mixed | violation_flip | 10 | 40.0% | 60.0% | 70.0% | n/a |
| arm2a_rag_mixed | new_or_deleted | 3 | 33.3% | 0.0% | 0.0% | n/a |
| arm2a_rag_mixed | numeric_deadline_change | 2 | 0.0% | 50.0% | 50.0% | n/a |
| arm2a_rag_mixed | effective_date_applicability | 4 | 25.0% | 50.0% | 66.7% | n/a |
| arm2a_rag_mixed | conflict_detection | 2 | 0.0% | 0.0% | 50.0% | 0.0% |
| arm2b_rag_datefilter | violation_flip | 10 | 50.0% | 50.0% | 80.0% | n/a |
| arm2b_rag_datefilter | new_or_deleted | 3 | 33.3% | 0.0% | 0.0% | n/a |
| arm2b_rag_datefilter | numeric_deadline_change | 2 | 0.0% | 50.0% | 50.0% | n/a |
| arm2b_rag_datefilter | effective_date_applicability | 4 | 50.0% | 25.0% | 66.7% | n/a |
| arm2b_rag_datefilter | conflict_detection | 2 | 0.0% | 0.0% | 50.0% | 0.0% |
| arm3_version_aware | violation_flip | 10 | 100.0% | 0.0% | 100.0% | n/a |
| arm3_version_aware | new_or_deleted | 3 | 0.0% | 0.0% | 0.0% | n/a |
| arm3_version_aware | numeric_deadline_change | 2 | 50.0% | 0.0% | 100.0% | n/a |
| arm3_version_aware | effective_date_applicability | 4 | 75.0% | 0.0% | 100.0% | n/a |
| arm3_version_aware | conflict_detection | 2 | 0.0% | 0.0% | 50.0% | 0.0% |

## 4. 언어별 (Arm 통합)

| Arm | lang | n | citation_em | generation_drift | slot_value_em |
|---|---|---:|---:|---:|---:|
| arm0_rule | ko | 14 | 92.9% | 0.0% | 84.6% |
| arm0_rule | en | 7 | 42.9% | 0.0% | 71.4% |
| arm1_longcontext | ko | 14 | 0.0% | 0.0% | 61.5% |
| arm1_longcontext | en | 7 | 14.3% | 0.0% | 14.3% |
| arm2a_rag_mixed | ko | 14 | 28.6% | 57.1% | 53.8% |
| arm2a_rag_mixed | en | 7 | 28.6% | 14.3% | 57.1% |
| arm2b_rag_datefilter | ko | 14 | 35.7% | 50.0% | 53.8% |
| arm2b_rag_datefilter | en | 7 | 42.9% | 0.0% | 71.4% |
| arm3_version_aware | ko | 14 | 78.6% | 0.0% | 84.6% |
| arm3_version_aware | en | 7 | 42.9% | 0.0% | 71.4% |

## 5. Error Taxonomy

| tag | count (all arms) | arm0_rule | arm1_longcontext | arm2a_rag_mixed | arm2b_rag_datefilter | arm3_version_aware |
|---|---:|---:|---:|---:|---:|---:|
| schema_invalid | 0 | 0 | 0 | 0 | 0 | 0 |
| missed_abstain | 2 | 0 | 1 | 1 | 0 | 0 |
| false_abstain | 3 | 0 | 0 | 0 | 0 | 3 |
| version_drift_citation | 16 | 0 | 0 | 9 | 7 | 0 |
| stale_law_error | 2 | 0 | 0 | 1 | 1 | 0 |
| retroactive_law_error | 14 | 0 | 0 | 8 | 6 | 0 |
| transitional_rule_error | 0 | 0 | 0 | 0 | 0 | 0 |
| missing_citation | 0 | 0 | 0 | 0 | 0 | 0 |
| wrong_citation | 41 | 5 | 20 | 6 | 6 | 4 |
| slot_value_mismatch | 36 | 4 | 11 | 9 | 8 | 4 |
| missed_conflict | 4 | 0 | 1 | 1 | 1 | 1 |
| false_conflict | 0 | 0 | 0 | 0 | 0 | 0 |
| conflict_pair_mismatch | 0 | 0 | 0 | 0 | 0 | 0 |
| violation_false_positive | 4 | 0 | 3 | 1 | 0 | 0 |
| violation_false_negative | 5 | 0 | 1 | 2 | 2 | 0 |
| ungrounded_slot | 0 | 0 | 0 | 0 | 0 | 0 |
| retrieval_drift_exposed | 36 | 0 | 0 | 21 | 15 | 0 |
| verifier_repair_triggered | 3 | 0 | 0 | 0 | 0 | 3 |
| verifier_flagged | 0 | 0 | 0 | 0 | 0 | 0 |

## 6. Arm 3 검증기 동작 통계

- items with verifier: 21  ·  mean attempts: 1.14  ·  repair rate: 14.3%  ·  flagged rate: 0.0%  ·  verifier abstain rate: 0.0%
- initial violations: UNGROUNDED_SLOT=3

## 7. 재현 명령

```bash
python -m src.run_experiment --dry-run --run-id dryrun_sample_v1 --snapshot-date 2026-12-25
python tools/verify_integrity.py --run-dir runs/dryrun_sample_v1 --manifest runs/dryrun_sample_v1/repro_manifest.json
```

지표 정의는 `EXPERIMENT_DESIGN.md` §7(Flip Matrix·Violation Count Drift)·§9(지표)·§10(오류 분류) 참고. 이 파일은 `src/run_experiment.py`가 자동 생성했다.
