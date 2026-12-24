# data/samples — ⚠️ SYNTHETIC SAMPLE DATA (합성 샘플 데이터)

> **이 폴더의 모든 문서·조문·수치·날짜·기관명은 `tools/make_sample_data.py`가 만든 가상의 합성 데이터입니다.**
> `is_sample: true`가 모든 레코드에 붙어 있습니다. **실제 법령·NIST CSF·EU NIS2 원문이 아니며, 어떤 경우에도 인용하면 안 됩니다.**
> 본 실험 데이터(`data/processed/`)는 집 PC에서 실제 원문(law.go.kr 연혁·신구법, 개인정보보호위원회 고시,
> NIST CSF 1.1/2.0, Directive 2016/1148 / 2022/2555)으로 별도 구축합니다 — `docs/OPENCODE_PROMPT.md` 참고.

이 샘플의 목적은 스모크 테스트·`--dry-run`·단위 테스트가 실제 코드 경로(버전 그래프, 메타데이터 프리필터,
결정론적 검증기, 채점기, 2×2 Flip Matrix)를 그대로 통과하는지 확인하는 것입니다.

## 구성

| 파일 | 내용 |
|---|---|
| `documents.jsonl` | 8개 버전(4개 문서): `SAMPLE-KR-LAW` v1.0→v2.0→v3.0 (시행 2021-01-01 / 2025-01-01 / 2026-10-01, v2·v3에 부칙 경과규정), 하위 고시 `SAMPLE-KR-GUIDE` v1.0→v2.0 (상위 v3.0과 48시간 vs 72시간 충돌), `SAMPLE-EN-FW` v1.0→v2.0 (Govern 신설·ID 개편·DE.DP-1 삭제·보고 기한 72→24시간), `SAMPLE-EN-NOTE` v1.0 (상위와 24시간 일치) |
| `provisions.jsonl` | 23개 조항 (조항별 `effective_from`/`effective_to`, `provision_id = <version_id>#<article>`) |
| `qa_pairs.jsonl` | 21문항: 4개 질의 유형(신설/삭제·수치/기한 변경·시행일/적용 여부(as-of 포함)·충돌 여부) + 시행 전 기준일 abstain 1문항 + 부칙 경과규정(event_date) 1문항 + **violation_flip 짝 5사례×2시점 = 10문항** (2×2 Flip Matrix용: 규제 강화 2, 완화 1, 불변 위반 1, 불변 적법 1) |

## 재생성

```bash
python tools/make_sample_data.py
python tools/verify_integrity.py --dataset data/samples --no-manifest
```
