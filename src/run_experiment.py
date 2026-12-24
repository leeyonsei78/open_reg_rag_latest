#!/usr/bin/env python3
"""Experiment runner for open_reg_rag_latest.

Real-time progress logging (one line per finished item, flushed):
    [완료/전체 | %] arm=… model=… think=… lang=… | 경과=…s | ETA=…s |
        누적 drift=…% cite_em=…% conflict_f1=…% invalid=…%

Artifacts in ``runs/{run_id}/``:
    progress.jsonl   one JSON line per finished item, appended + fsync'd
    live_status.json progress / ETA / metric snapshot, rewritten each item
    summary.md       Arm × Model × Thinking comparison table + error taxonomy
    run_config.json  configuration, dataset SHA-256, model inventory
    repro_manifest.json (via tools/capture_repro.py, unless --no-manifest)

Modes:
    --dry-run  sample dataset + deterministic StubLLM (no Ollama needed) —
               validates the pipeline; results are NOT research findings.
    --smoke    real Ollama models, tiny limit per cell.
    (default)  full run on data/processed.

Use --resume to continue an interrupted run (completed keys are skipped).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from .dataset import Dataset, dataset_hashes, load_dataset
from .ollama_client import (
    LLMError,
    OllamaClient,
    StubLLM,
    collect_model_inventory,
)
from .parsing import parse_model_answer
from .prompts import build_answer_messages, build_repair_message
from .retrieval import BM25Index, DenseIndex, HashEmbedder, OllamaEmbedder
from .rule_baseline import RuleBaseline
from .schemas import (
    ModelAnswer,
    ProgressItem,
    Provision,
    QAPair,
    RetrievalRecord,
    RunConfig,
    VerificationRecord,
)
from .scorer import aggregate, score_prediction
from .verifier import (
    Candidate,
    VerifyContext,
    all_scope_provisions,
    build_verify_context,
    enforce_policy,
    naive_date_filter_provisions,
    prefilter_candidates,
    verify_prediction,
)
from .version_graph import VersionGraph

ARM_ORDER = [
    "arm0_rule",
    "arm1_longcontext",
    "arm2a_rag_mixed",
    "arm2b_rag_datefilter",
    "arm3_version_aware",
]
ARM_ALIASES = {
    "0": "arm0_rule",
    "1": "arm1_longcontext",
    "2a": "arm2a_rag_mixed",
    "2b": "arm2b_rag_datefilter",
    "3": "arm3_version_aware",
    **{a: a for a in ARM_ORDER},
}
ARM_LABELS = {
    "arm0_rule": "Arm 0 · Pure rule (BM25 + metadata filter, no LLM)",
    "arm1_longcontext": "Arm 1 · Local LLM long-context (no RAG)",
    "arm2a_rag_mixed": "Arm 2a · Local LLM + standard RAG (all versions mixed)",
    "arm2b_rag_datefilter": "Arm 2b · Local LLM + standard RAG (naive date filter)",
    "arm3_version_aware": "Arm 3 · Hybrid — version-aware dual-channel verifier (proposed)",
}


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="open_reg_rag_latest experiment runner")
    p.add_argument("--dataset", default=None, help="dataset dir (default: data/samples for --dry-run, else data/processed)")
    p.add_argument("--run-id", default=None)
    p.add_argument("--runs-dir", default="runs")
    p.add_argument("--dry-run", action="store_true", help="sample data + deterministic StubLLM (pipeline validation only)")
    p.add_argument("--smoke", action="store_true", help="tiny real-model smoke run (default limit 2 per cell, think=off)")
    p.add_argument("--limit", type=int, default=None, help="max QA items per (arm, model, think, lang) cell")
    p.add_argument("--arms", default=None, help="comma list: 0,1,2a,2b,3 (default all)")
    p.add_argument("--models", default="auto", help="'auto' or comma list of Ollama tags (ignored in --dry-run)")
    p.add_argument("--thinks", default=None, help="comma list: off,on,low,medium,high (default: dry-run off; else off,high)")
    p.add_argument("--langs", default="ko,en")
    p.add_argument("--top-k", type=int, default=5)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--max-retries", type=int, default=1, help="Arm 3 corrective retries on verification violation")
    p.add_argument("--snapshot-date", default=None, help="date treated as 'latest' (default: today)")
    p.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    p.add_argument("--timeout", type=float, default=300.0)
    p.add_argument("--num-ctx", type=int, default=8192)
    p.add_argument("--max-context-chars", type=int, default=24000)
    p.add_argument("--retriever", default="auto", choices=["auto", "bm25", "dense_ollama", "hash"])
    p.add_argument("--embed-model", default="bge-m3")
    p.add_argument("--resume", action="store_true")
    p.add_argument("--no-manifest", action="store_true", help="skip tools/capture_repro.py at the end")
    p.add_argument("--inspect-models", action="store_true", help="print Ollama model inventory JSON and exit")
    return p.parse_args(argv)


def expand_arms(spec: str) -> list[str]:
    out: list[str] = []
    for tok in spec.split(","):
        tok = tok.strip()
        if not tok:
            continue
        if tok not in ARM_ALIASES:
            raise SystemExit(f"unknown arm '{tok}'. valid: {sorted(set(ARM_ALIASES))}")
        name = ARM_ALIASES[tok]
        if name not in out:
            out.append(name)
    out.sort(key=ARM_ORDER.index)
    return out


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def add_tokens(acc: dict, tokens: dict | None) -> None:
    for k, v in (tokens or {}).items():
        if isinstance(v, bool):
            acc[k] = v
        elif isinstance(v, (int, float)) and (k.endswith("count") or k.endswith("duration")):
            acc[k] = acc.get(k, 0) + v
        else:
            acc[k] = v


def addendum_notes(graph: VersionGraph, qa: QAPair) -> list[str]:
    notes: list[str] = []
    for doc in sorted(graph.related_doc_ids(qa.doc_scope)):
        for v in graph.versions_by_doc.get(doc, []):
            if v.addendum_transition:
                notes.append(f"{v.version_id} (시행 {v.effective_from}): {v.addendum_transition}")
    return notes


def long_context_chunks(graph: VersionGraph, qa: QAPair, max_chars: int) -> list[Provision]:
    """Arm 1: every version of the scope docs, concatenated up to max_chars."""
    out: list[Provision] = []
    used = 0
    for p in all_scope_provisions(graph, qa):
        block = len(p.text) + 160
        if out and used + block > max_chars:
            break
        out.append(p)
        used += block
    return out


def to_retrieved(
    ranked: Sequence[tuple[str, float]],
    graph: VersionGraph,
    valid_version_ids: set[str],
    role_by_pid: dict[str, str] | None = None,
) -> list[RetrievalRecord]:
    out: list[RetrievalRecord] = []
    for i, (pid, score) in enumerate(ranked):
        p = graph.provisions[pid]
        role = role_by_pid.get(pid, "retrieved") if role_by_pid is not None else "retrieved"
        out.append(
            RetrievalRecord(
                provision_id=pid,
                version_id=p.version_id,
                role=role,  # type: ignore[arg-type]
                in_force=p.version_id in valid_version_ids,
                rank=i + 1,
                score=round(float(score), 6),
            )
        )
    return out


@dataclass
class ExpContext:
    dataset: Dataset
    graph: VersionGraph
    args: argparse.Namespace
    mode: str
    run_id: str
    snapshot_date: str
    llm: Any
    retriever_name: str
    retriever: Any
    rule: RuleBaseline
    models: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# One evaluation
# ---------------------------------------------------------------------------


def evaluate(ctx: ExpContext, arm: str, model: str, think: str, qa: QAPair, seq: int) -> ProgressItem:
    t0 = time.perf_counter()
    g = ctx.graph
    ref = qa.as_of or ctx.snapshot_date
    notes = addendum_notes(g, qa)

    retrieved: list[RetrievalRecord] = []
    verification: VerificationRecord | None = None
    retrieval_enabled = True
    schema_invalid = False
    raw_out: str | None = None
    tokens_acc: dict[str, Any] = {}
    prediction: ModelAnswer | None = None
    error: str | None = None

    def call_llm(messages: list[dict]):
        res = ctx.llm.chat(
            model=model,
            messages=messages,
            think=think,
            temperature=ctx.args.temperature,
            seed=ctx.args.seed,
            num_ctx=ctx.args.num_ctx,
        )
        add_tokens(tokens_acc, res.tokens)
        return res.text

    def one_shot(messages: list[dict]):
        raw = call_llm(messages)
        pred, perr = parse_model_answer(raw)
        if pred is None:
            return raw, None, True, perr
        return raw, pred, False, None

    if arm == "arm0_rule":
        prediction, retrieved = ctx.rule.predict(qa)
        retrieval_enabled = True

    elif arm == "arm1_longcontext":
        retrieval_enabled = False
        chunks = long_context_chunks(g, qa, ctx.args.max_context_chars)
        tokens_acc["context_chars"] = sum(len(p.text) for p in chunks)
        messages = build_answer_messages(qa, ref, chunks, ["context"] * len(chunks), notes)
        raw_out, prediction, schema_invalid, error = one_shot(messages)

    elif arm in ("arm2a_rag_mixed", "arm2b_rag_datefilter"):
        vctx = build_verify_context(g, qa, ref)
        if arm == "arm2a_rag_mixed":
            cands = all_scope_provisions(g, qa)
        else:
            cands = naive_date_filter_provisions(g, qa, ref)
        cand_ids = [p.provision_id for p in cands]
        ranked = ctx.retriever.search(qa.question, qa.lang, cand_ids, ctx.args.top_k)
        chunks = [g.provisions[pid] for pid, _ in ranked]
        retrieved = to_retrieved(ranked, g, vctx.valid_version_ids)
        messages = build_answer_messages(qa, ref, chunks, ["retrieved"] * len(chunks), notes)
        raw_out, prediction, schema_invalid, error = one_shot(messages)

    elif arm == "arm3_version_aware":
        vctx = build_verify_context(g, qa, ref)
        cands = prefilter_candidates(g, qa, ref)
        role_by_pid = {c.provision.provision_id: c.role for c in cands}
        ranked = ctx.retriever.search(qa.question, qa.lang, list(role_by_pid), ctx.args.top_k)
        chunks = [g.provisions[pid] for pid, _ in ranked]
        roles = [role_by_pid[pid] for pid, _ in ranked]
        retrieved = to_retrieved(ranked, g, vctx.valid_version_ids, role_by_pid)

        base_messages = build_answer_messages(qa, ref, chunks, roles, notes)
        messages = base_messages
        attempts = 0
        initial_violations: list[str] = []
        final_violations: list[str] = []
        last_raw = ""
        last_pred: ModelAnswer | None = None
        last_err: str | None = None
        while True:
            attempts += 1
            raw = call_llm(messages)
            pred, perr = parse_model_answer(raw)
            last_raw, last_pred, last_err = raw, pred, perr
            if pred is None:
                violations = ["SCHEMA_INVALID"]
            else:
                violations = verify_prediction(pred, vctx, evidence=cands)
            if attempts == 1:
                initial_violations = list(violations)
            if violations and attempts <= ctx.args.max_retries:
                messages = base_messages + build_repair_message(
                    raw, violations, last_err if pred is None else None
                )
                continue
            final_violations = list(violations)
            break

        raw_out = last_raw
        policy_applied = False
        verifier_abstain = False
        repaired = attempts > 1 and not final_violations
        if last_pred is not None and final_violations:
            last_pred, final_violations, verifier_abstain = enforce_policy(last_pred, vctx)
            policy_applied = True
        if last_pred is None:
            schema_invalid = True
            error = last_err
        prediction = last_pred
        verification = VerificationRecord(
            attempts=attempts,
            initial_violations=initial_violations,
            final_violations=final_violations,
            repaired=repaired,
            policy_applied=policy_applied,
            flagged=bool(final_violations),
            verifier_abstain=verifier_abstain,
            notes="; ".join(vctx.notes) or None,
        )
    else:  # pragma: no cover
        raise ValueError(f"unknown arm {arm}")

    score = score_prediction(
        qa,
        prediction,
        retrieved=retrieved,
        retrieval_enabled=retrieval_enabled,
        schema_invalid=schema_invalid,
        verification=verification,
    )
    latency = time.perf_counter() - t0
    return ProgressItem(
        seq=seq,
        ts=now_iso(),
        run_id=ctx.run_id,
        mode=ctx.mode,  # type: ignore[arg-type]
        arm=arm,
        model=model,
        think=think,
        lang=qa.lang,
        qa_id=qa.qa_id,
        qtype=qa.qtype,
        flip_case_id=qa.flip_case_id,
        flip_side=qa.flip_side,
        prediction=prediction,
        raw_output=(raw_out[:8000] if raw_out else None),
        retrieved=retrieved,
        verification=verification,
        score=score,
        latency_s=round(latency, 4),
        tokens=tokens_acc or None,
        error=error,
    )


# ---------------------------------------------------------------------------
# Progress / status / summary rendering
# ---------------------------------------------------------------------------


def pct(x: float | None) -> str:
    return "n/a" if x is None else f"{100.0 * x:.1f}%"


def num(x: float | None, nd: int = 2) -> str:
    return "n/a" if x is None else f"{x:.{nd}f}"


def progress_line(done: int, total: int, arm: str, model: str, think: str, lang: str,
                  elapsed: float, eta: float | None, agg: dict) -> str:
    p = (100.0 * done / total) if total else 100.0
    eta_s = f"{eta:.1f}s" if eta is not None else "n/a"
    return (
        f"[{done:>4}/{total} | {p:5.1f}%] arm={arm} model={model} think={think} lang={lang} "
        f"| 경과={elapsed:.1f}s | ETA={eta_s} | 누적 drift={pct(agg['generation_drift_rate'])} "
        f"cite_em={pct(agg['citation_em'])} conflict_f1={pct(agg['conflict_f1'])} "
        f"invalid={pct(agg['schema_invalid_rate'])}"
    )


def brief_metrics(agg: dict) -> dict:
    keys = [
        "n", "citation_em", "citation_f1", "retrieval_drift_rate", "generation_drift_rate",
        "stale_law_error_rate", "retroactive_law_error_rate", "transitional_rule_error_rate",
        "slot_value_em", "conflict_f1", "schema_invalid_rate", "abstain_accuracy", "error_item_rate",
        "violation_accuracy", "violation_count_drift_old", "violation_count_drift_new",
        "violation_bias_old", "violation_bias_new", "flip_accuracy", "flip_direction_accuracy",
        "mean_latency_s",
    ]
    return {k: agg.get(k) for k in keys}


def group_by(items: Iterable[ProgressItem], keyfn) -> dict:
    out: dict = {}
    for it in items:
        out.setdefault(keyfn(it), []).append(it)
    return out


def atomic_write_json(path: Path, data: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def build_live_status(items: list[ProgressItem], total: int, elapsed: float, done_new: int,
                      current: dict | None, config: RunConfig, status: str) -> dict:
    agg = aggregate(items)
    remaining = max(total - len(items), 0)
    eta = (elapsed / done_new * remaining) if (done_new > 0 and remaining > 0) else (0.0 if remaining == 0 else None)
    by_cell = {}
    for (arm, model, think), group in group_by(items, lambda it: (it.arm, it.model, it.think)).items():
        by_cell[f"{arm}|{model}|{think}"] = brief_metrics(aggregate(group))
    return {
        "updated_at": now_iso(),
        "run_id": config.run_id,
        "mode": config.mode,
        "status": status,
        "total": total,
        "completed": len(items),
        "pct": round(100.0 * len(items) / total, 2) if total else 100.0,
        "elapsed_s": round(elapsed, 2),
        "eta_s": None if eta is None else round(eta, 2),
        "items_per_s": round(done_new / elapsed, 4) if elapsed > 0 and done_new else None,
        "current": current,
        "metrics": {"overall": brief_metrics(agg), "by_cell": by_cell},
    }


def render_summary(items: list[ProgressItem], config: RunConfig, dataset_is_sample: bool) -> str:
    lines: list[str] = []
    mode = config.mode
    lines.append(f"# Run summary — `{config.run_id}`")
    lines.append("")
    if mode == "dry_run" or dataset_is_sample:
        parts = []
        if mode == "dry_run":
            parts.append("결정론적 스텁 LLM(`StubLLM`)")
        else:
            parts.append(f"로컬 LLM ({', '.join(config.models)})")
        if dataset_is_sample:
            parts.append("샘플 합성 데이터(data/samples — 실제 법령 아님)")
        lines.append(
            "> ⚠️ **"
            + ("DRY RUN / " if mode == "dry_run" else "")
            + "SAMPLE DATA 경고** — 이 실행은 "
            + " + ".join(parts)
            + "으로 파이프라인만 검증한 것입니다. **이 수치는 연구 성과가 아니며 인용할 수 없습니다.**"
        )
        lines.append("")
    lines.append(f"- mode: `{mode}`")
    lines.append(f"- created_at: {config.created_at}  ·  updated_at: {config.updated_at}")
    lines.append(f"- dataset: `{config.dataset_dir}`  sha256: `{json.dumps(config.dataset_sha256, ensure_ascii=False)}`")
    lines.append(f"- snapshot_date (latest 기준일): {config.snapshot_date}")
    lines.append(f"- arms: {', '.join(config.arms)}")
    lines.append(f"- models: {', '.join(config.models)}  ·  thinks: {', '.join(config.thinks)}  ·  langs: {', '.join(config.langs)}  ·  limit: {config.limit}")
    lines.append(f"- retriever: `{config.retriever}`  ·  top_k: {config.top_k}  ·  seed: {config.seed}  ·  temperature: {config.temperature}  ·  max_retries: {config.max_retries}  ·  num_ctx: {config.num_ctx}")
    lines.append(f"- items: **{len(items)}** / planned {config.total_items}")
    lines.append("")

    lines.append("## 1. Arm × Model × Thinking — 핵심 지표")
    lines.append("")
    lines.append("| Arm | Model | Think | n | citation_em | retrieval_drift | generation_drift | slot_value_em | conflict_F1 | schema_invalid | error_item_rate | latency_s |")
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for (arm, model, think), group in group_by(items, lambda it: (it.arm, it.model, it.think)).items():
        a = aggregate(group)
        lines.append(
            f"| {arm} | {model} | {think} | {a['n']} | {pct(a['citation_em'])} | {pct(a['retrieval_drift_rate'])} | "
            f"{pct(a['generation_drift_rate'])} | {pct(a['slot_value_em'])} | {pct(a['conflict_f1'])} | "
            f"{pct(a['schema_invalid_rate'])} | {pct(a['error_item_rate'])} | {num(a['mean_latency_s'])} |"
        )
    lines.append("")

    lines.append("## 2. 양방향 시점 오류 · 2×2 Flip Matrix · Violation Count Drift")
    lines.append("")
    lines.append("| Arm | Model | Think | stale_law (구법 오적용) | retroactive_law (신법 소급 오적용) | transitional (부칙 누락) | viol_cnt_drift old/new | viol_bias old/new | violation_acc | flip_acc | flip_dir_acc |")
    lines.append("|---|---|---|---:|---:|---:|---|---|---:|---:|---:|")
    for (arm, model, think), group in group_by(items, lambda it: (it.arm, it.model, it.think)).items():
        a = aggregate(group)
        cd = f"{a['violation_count_drift_old'] if a['violation_count_drift_old'] is not None else 'n/a'}/{a['violation_count_drift_new'] if a['violation_count_drift_new'] is not None else 'n/a'}"
        vb = f"{'+' if (a['violation_bias_old'] or 0) > 0 else ''}{a['violation_bias_old'] if a['violation_bias_old'] is not None else 'n/a'}/{'+' if (a['violation_bias_new'] or 0) > 0 else ''}{a['violation_bias_new'] if a['violation_bias_new'] is not None else 'n/a'}"
        lines.append(
            f"| {arm} | {model} | {think} | {pct(a['stale_law_error_rate'])} | {pct(a['retroactive_law_error_rate'])} | "
            f"{pct(a['transitional_rule_error_rate'])} | {cd} | {vb} | {pct(a['violation_accuracy'])} | "
            f"{pct(a['flip_accuracy'])} | {pct(a['flip_direction_accuracy'])} |"
        )
    lines.append("")

    # 2x2 flip matrices
    lines.append("### 2×2 Flip Matrix (gold transition × predicted transition)")
    lines.append("")
    for (arm, model, think), group in group_by(items, lambda it: (it.arm, it.model, it.think)).items():
        a = aggregate(group)
        matrix = a.get("flip_matrix")
        if not matrix:
            continue
        lines.append(f"**{arm} / {model} / think={think}** (paired cases: {a['flip_cases_n']})")
        lines.append("")
        lines.append("| gold \\ predicted | " + " | ".join(["legal_to_violation", "violation_to_legal", "stable_violation", "stable_legal", "undetermined"]) + " |")
        lines.append("|---|" + "---:|" * 5)
        for gtr in ("legal_to_violation", "violation_to_legal", "stable_violation", "stable_legal"):
            row = matrix.get(gtr, {})
            lines.append(f"| {gtr} | " + " | ".join(str(row.get(p, 0)) for p in ("legal_to_violation", "violation_to_legal", "stable_violation", "stable_legal", "undetermined")) + " |")
        lines.append("")

    lines.append("## 3. 질의 유형별 (Arm 통합)")
    lines.append("")
    lines.append("| Arm | qtype | n | citation_em | generation_drift | slot_value_em | conflict_F1 |")
    lines.append("|---|---|---:|---:|---:|---:|---:|")
    for (arm, qtype), group in group_by(items, lambda it: (it.arm, it.qtype)).items():
        a = aggregate(group)
        lines.append(f"| {arm} | {qtype} | {a['n']} | {pct(a['citation_em'])} | {pct(a['generation_drift_rate'])} | {pct(a['slot_value_em'])} | {pct(a['conflict_f1'])} |")
    lines.append("")

    lines.append("## 4. 언어별 (Arm 통합)")
    lines.append("")
    lines.append("| Arm | lang | n | citation_em | generation_drift | slot_value_em |")
    lines.append("|---|---|---:|---:|---:|---:|")
    for (arm, lang), group in group_by(items, lambda it: (it.arm, it.lang)).items():
        a = aggregate(group)
        lines.append(f"| {arm} | {lang} | {a['n']} | {pct(a['citation_em'])} | {pct(a['generation_drift_rate'])} | {pct(a['slot_value_em'])} |")
    lines.append("")

    lines.append("## 5. Error Taxonomy")
    lines.append("")
    arms = [a for a in ARM_ORDER if any(it.arm == a for it in items)]
    lines.append("| tag | count (all arms) | " + " | ".join(arms) + " |")
    lines.append("|---|---:|" + "---:|" * len(arms))
    all_counts = aggregate(items)["error_tag_counts"]
    for tag, cnt in all_counts.items():
        per_arm = []
        for arm in arms:
            per_arm.append(sum(1 for it in items if it.arm == arm and tag in it.score.error_tags))
        lines.append(f"| {tag} | {cnt} | " + " | ".join(str(x) for x in per_arm) + " |")
    lines.append("")

    lines.append("## 6. Arm 3 검증기 동작 통계")
    lines.append("")
    ver_items = [it for it in items if it.verification is not None]
    if ver_items:
        a = aggregate(ver_items)
        lines.append(f"- items with verifier: {a['n']}  ·  mean attempts: {num(a['mean_attempts'])}  ·  repair rate: {pct(a['repair_rate'])}  ·  flagged rate: {pct(a['flagged_rate'])}  ·  verifier abstain rate: {pct(a['verifier_abstain_rate'])}")
        viols: dict[str, int] = {}
        for it in ver_items:
            for v in it.verification.initial_violations:  # type: ignore[union-attr]
                viols[v] = viols.get(v, 0) + 1
        if viols:
            lines.append(f"- initial violations: " + ", ".join(f"{k}={v}" for k, v in sorted(viols.items())))
    else:
        lines.append("- (no verifier records in this run)")
    lines.append("")

    lines.append("## 7. 재현 명령")
    lines.append("")
    lines.append("```bash")
    lines.append("python -m src.run_experiment " + " ".join(config.argv))
    lines.append("python tools/verify_integrity.py --run-dir " + f"runs/{config.run_id} --manifest runs/{config.run_id}/repro_manifest.json")
    lines.append("```")
    lines.append("")
    lines.append("지표 정의는 `EXPERIMENT_DESIGN.md` §7(Flip Matrix·Violation Count Drift)·§9(지표)·§10(오류 분류) 참고. 이 파일은 `src/run_experiment.py`가 자동 생성했다.")
    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Retriever selection
# ---------------------------------------------------------------------------


def build_retriever(args, ds: Dataset, client: OllamaClient | None, cache_dir: Path, mode: str):
    choice = "bm25" if mode == "dry_run" else args.retriever
    embed_model = args.embed_model
    if choice == "auto":
        if client is not None:
            try:
                names = [str(m.get("name") or m.get("model")) for m in client.list_models()]
            except LLMError:
                names = []
            if any(embed_model.split(":")[0] in n for n in names):
                choice = "dense_ollama"
            else:
                print(f"[retriever] embed model '{embed_model}' not found in Ollama tags {names}; falling back to bm25 (run `ollama pull {embed_model}` for dense retrieval)", flush=True)
                choice = "bm25"
        else:
            choice = "bm25"
    if choice == "bm25":
        return "bm25", BM25Index(ds.provisions), None
    if choice == "dense_ollama":
        if client is None:
            raise SystemExit("dense_ollama retriever requires an Ollama server")
        emb = OllamaEmbedder(client, embed_model)
        cache = cache_dir / f"embeddings_{embed_model.replace(':', '_')}.npz"
        return emb.name, DenseIndex(ds.provisions, emb, cache_path=cache), embed_model
    if choice == "hash":
        emb = HashEmbedder()
        cache = cache_dir / "embeddings_hash256.npz"
        return emb.name, DenseIndex(ds.provisions, emb, cache_path=cache), None
    raise SystemExit(f"unknown retriever: {args.retriever}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main(argv: Sequence[str] | None = None) -> int:
    args = parse_args(argv)
    mode = "dry_run" if args.dry_run else ("smoke" if args.smoke else "full")
    client: OllamaClient | None = None

    if args.inspect_models:
        client = OllamaClient(args.ollama_url, timeout=min(args.timeout, 60.0))
        inv = collect_model_inventory(client, ("gemma", "qwen"))
        print(json.dumps(inv, ensure_ascii=False, indent=2))
        return 0 if inv.get("available") else 2

    dataset_dir = Path(args.dataset) if args.dataset else Path("data/samples" if mode == "dry_run" else "data/processed")
    ds = load_dataset(dataset_dir)
    graph = VersionGraph(ds.versions, ds.provisions)
    snapshot_date = args.snapshot_date or dt.date.today().isoformat()

    arms = expand_arms(args.arms if args.arms is not None else "0,1,2a,2b,3")
    langs = [x.strip() for x in args.langs.split(",") if x.strip()]
    if args.thinks is not None:
        thinks = [x.strip() for x in args.thinks.split(",") if x.strip()]
    elif mode == "dry_run":
        thinks = ["off"]
    else:
        thinks = ["off", "high"]
    limit = args.limit if args.limit is not None else (2 if mode == "smoke" else None)

    if mode == "dry_run":
        models = ["stub-dryrun"]
        llm: Any = StubLLM()
        llm_backend = "stub-dryrun"
    else:
        client = OllamaClient(args.ollama_url, timeout=args.timeout)
        if not client.ping():
            print(f"[error] Ollama server not reachable at {args.ollama_url}. Start Ollama (`ollama serve`) or pass --ollama-url.", file=sys.stderr)
            return 2
        if args.models.strip() == "auto":
            inv = collect_model_inventory(client, ("gemma", "qwen"))
            detected = inv.get("detected", {})
            if not detected:
                tags = [m.get("name") for m in inv.get("tags", [])]
                print(f"[error] no gemma/qwen model found in Ollama tags: {tags}. Pull a model or pass --models.", file=sys.stderr)
                return 2
            models = list(detected.values())
            print(f"[models] auto-detected: {json.dumps(detected, ensure_ascii=False)}", flush=True)
        else:
            models = [m.strip() for m in args.models.split(",") if m.strip()]
        llm = client
        llm_backend = "ollama"

    run_id = args.run_id or f"{dt.datetime.now().strftime('%Y%m%d-%H%M%S')}_{mode}"
    run_dir = Path(args.runs_dir) / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    progress_path = run_dir / "progress.jsonl"
    status_path = run_dir / "live_status.json"
    config_path = run_dir / "run_config.json"
    summary_path = run_dir / "summary.md"

    if progress_path.exists() and progress_path.stat().st_size > 0 and not args.resume:
        print(f"[error] run '{run_id}' already has progress ({progress_path}). Use --resume or a new --run-id.", file=sys.stderr)
        return 2

    # ----- plan
    qas_by_lang: dict[str, list[QAPair]] = {}
    for lang in langs:
        qlist = ds.qas_for_lang(lang)
        if limit is not None:
            qlist = qlist[:limit]
        qas_by_lang[lang] = qlist
    qa_index = {q.qa_id: q for q in ds.qas}

    planned: list[tuple[str, str, str, str, str]] = []
    planned_by_cell: dict[str, int] = {}
    for arm in arms:
        for model in models:
            for think in thinks:
                for lang in langs:
                    for qa in qas_by_lang[lang]:
                        planned.append((arm, model, think, lang, qa.qa_id))
                        ck = f"{arm}|{model}|{think}|{lang}"
                        planned_by_cell[ck] = planned_by_cell.get(ck, 0) + 1
    total = len(planned)
    if total == 0:
        print("[error] nothing planned — check --langs/--limit/--arms/dataset", file=sys.stderr)
        return 2

    # ----- resume state
    prior_items: list[ProgressItem] = []
    done_keys: set[str] = set()
    if progress_path.exists() and progress_path.stat().st_size > 0:
        raw_lines = progress_path.read_text(encoding="utf-8").splitlines()
        for lineno, line in enumerate(raw_lines, 1):
            if not line.strip():
                continue
            try:
                it = ProgressItem.model_validate_json(line)
            except Exception as exc:  # noqa: BLE001
                if lineno == len(raw_lines):  # crash-truncated trailing line: drop it
                    print(f"[resume] dropping truncated trailing progress line {lineno}: {exc}", flush=True)
                    progress_path.write_text("\n".join(raw_lines[: lineno - 1]) + "\n", encoding="utf-8")
                    break
                print(f"[error] corrupt progress line {lineno}: {exc}", file=sys.stderr)
                return 2
            prior_items.append(it)
            done_keys.add(it.key)

    now = now_iso()
    if config_path.exists():
        config = RunConfig.model_validate_json(config_path.read_text(encoding="utf-8"))
        if not args.resume:
            print(f"[error] {config_path} exists without --resume", file=sys.stderr)
            return 2
        config.updated_at = now
    else:
        config = RunConfig(
            run_id=run_id,
            mode=mode,  # type: ignore[arg-type]
            created_at=now,
            updated_at=now,
            dataset_dir=str(dataset_dir),
            dataset_sha256=dataset_hashes(dataset_dir),
            snapshot_date=snapshot_date,
            arms=arms,
            models=models,
            thinks=thinks,
            langs=langs,
            limit=limit,
            top_k=args.top_k,
            seed=args.seed,
            temperature=args.temperature,
            max_retries=args.max_retries,
            num_ctx=args.num_ctx,
            max_context_chars=args.max_context_chars,
            llm_backend=llm_backend,
            ollama_url=args.ollama_url if mode != "dry_run" else None,
            total_items=total,
            planned_by_cell=planned_by_cell,
            argv=argv if argv is not None else sys.argv[1:],  # type: ignore[arg-type]
        )

    retriever_name, retriever, embed_model = build_retriever(args, ds, client, run_dir / "raw_cache", mode)
    config.retriever = retriever_name
    config.embed_model = embed_model
    rule = RuleBaseline(graph, ds.provisions, snapshot_date=snapshot_date, top_k=args.top_k)

    exp_ctx = ExpContext(
        dataset=ds, graph=graph, args=args, mode=mode, run_id=run_id, snapshot_date=snapshot_date,
        llm=llm, retriever_name=retriever_name, retriever=retriever, rule=rule, models=models,
    )
    atomic_write_json(config_path, config.model_dump(mode="json"))

    if mode == "dry_run" or ds.is_sample:
        print(
            f"[banner] mode={mode} dataset={dataset_dir} is_sample={ds.is_sample} — "
            + ("DRY RUN (스텁 LLM): 파이프라인 검증용, 연구 성과 아님" if mode == "dry_run" else "샘플 데이터 포함"),
            flush=True,
        )
    print(
        f"[plan] run_id={run_id} total={total} arms={arms} models={models} thinks={thinks} langs={langs} "
        f"limit={limit} retriever={retriever_name} snapshot={snapshot_date} resume={'on' if args.resume else 'off'}",
        flush=True,
    )

    items_all: list[ProgressItem] = list(prior_items)
    start = time.monotonic()
    done_new = 0
    last_current: dict | None = None
    fingerprint = progress_path.stat().st_size if progress_path.exists() else 0

    with progress_path.open("a", encoding="utf-8") as pf:
        # truncate a partially written trailing line on resume
        if fingerprint > 0:
            with progress_path.open("rb") as rf:
                rf.seek(-1, os.SEEK_END)
                if rf.read(1) != b"\n":
                    pf.write("\n")
        for arm, model, think, lang, qa_id in planned:
            key = f"{arm}|{model}|{think}|{qa_id}"
            if key in done_keys:
                continue
            qa = qa_index[qa_id]
            item = evaluate(exp_ctx, arm, model, think, qa, seq=len(items_all) + 1)
            pf.write(json.dumps(item.model_dump(mode="json"), ensure_ascii=False) + "\n")
            pf.flush()
            os.fsync(pf.fileno())
            items_all.append(item)
            done_keys.add(key)
            done_new += 1

            elapsed = time.monotonic() - start
            remaining = max(total - len(items_all), 0)
            eta = (elapsed / done_new * remaining) if done_new > 0 else None
            agg = aggregate(items_all)
            print(progress_line(len(items_all), total, arm, model, think, lang, elapsed, eta, agg), flush=True)

            last_current = {"arm": arm, "model": model, "think": think, "lang": lang, "qa_id": qa_id, "qtype": qa.qtype}
            status = build_live_status(items_all, total, elapsed, done_new, last_current, config, "running")
            atomic_write_json(status_path, status)

    elapsed = time.monotonic() - start
    status = build_live_status(items_all, total, elapsed, done_new, last_current, config, "completed" if len(items_all) >= total else "interrupted")
    atomic_write_json(status_path, status)
    config.updated_at = now_iso()
    atomic_write_json(config_path, config.model_dump(mode="json"))

    summary = render_summary(items_all, config, ds.is_sample)
    summary_path.write_text(summary, encoding="utf-8")

    print("", flush=True)
    print(f"[done] completed={len(items_all)}/{total} in {elapsed:.1f}s (new={done_new})", flush=True)
    print(f"[done] summary: {summary_path}", flush=True)
    print(f"[done] status : {status_path}", flush=True)

    # console recap (same table as summary §1)
    recap = ["", "=== Arm × Model × Think recap ==="]
    for (arm, model, think), group in group_by(items_all, lambda it: (it.arm, it.model, it.think)).items():
        a = aggregate(group)
        recap.append(
            f"  {arm:<22} model={model:<14} think={think:<5} n={a['n']:<3} citation_em={pct(a['citation_em'])} "
            f"retr_drift={pct(a['retrieval_drift_rate'])} gen_drift={pct(a['generation_drift_rate'])} "
            f"slot_em={pct(a['slot_value_em'])} conflict_f1={pct(a['conflict_f1'])} invalid={pct(a['schema_invalid_rate'])}"
        )
    print("\n".join(recap), flush=True)
    if mode == "dry_run":
        print("[note] DRY RUN 결과는 스텁 LLM·샘플 데이터 기반 파이프라인 검증값이며 연구 성과가 아니다.", flush=True)

    if not args.no_manifest:
        capture = Path(__file__).resolve().parent.parent / "tools" / "capture_repro.py"
        if capture.exists():
            cmd = [
                sys.executable, str(capture),
                "--dataset-dir", str(dataset_dir),
                "--run-dir", str(run_dir),
                "--models", args.models,
                "--seed", str(args.seed),
                "--ollama-url", args.ollama_url,
                "--out", str(run_dir / "repro_manifest.json"),
            ]
            print(f"[manifest] {' '.join(cmd)}", flush=True)
            subprocess.run(cmd, check=False)
    return 0 if len(items_all) >= total else 1


if __name__ == "__main__":
    raise SystemExit(main())
