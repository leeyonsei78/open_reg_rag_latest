#!/usr/bin/env python3
"""Verify dataset schemas, run-log integrity and SHA-256 manifests.

Checks
------
1. Dataset (documents/provisions/qa_pairs.jsonl): strict Pydantic schemas,
   duplicate IDs, unknown references, overlapping version windows, gold
   citation consistency, slot_types/required_slots consistency.
2. Run directory (runs/<id>): progress.jsonl schema, contiguous seq, unique
   (arm, model, think, qa_id) keys, no missing slots versus the planned cells,
   summary.md and live_status.json presence → flags an abnormally interrupted run.
3. Manifest (repro_manifest.json): SHA-256 match for every recorded file.

Exit code 0 = all checks passed.

Usage:
    python tools/verify_integrity.py --dataset data/samples
    python tools/verify_integrity.py --dataset data/samples --run-dir runs/<id> \
        --manifest runs/<id>/repro_manifest.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.dataset import load_dataset, validate_dataset  # noqa: E402
from src.schemas import ProgressItem, RunConfig  # noqa: E402


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def planned_keys(cfg: RunConfig, dataset_dir: Path | None) -> set[str] | None:
    if dataset_dir is None or not (dataset_dir / "qa_pairs.jsonl").exists():
        return None
    ds = load_dataset(dataset_dir)
    qas_by_lang = {}
    for lang in cfg.langs:
        qs = ds.qas_for_lang(lang)
        if cfg.limit is not None:
            qs = qs[: cfg.limit]
        qas_by_lang[lang] = [q.qa_id for q in qs]
    keys: set[str] = set()
    for arm in cfg.arms:
        for model in cfg.models:
            for think in cfg.thinks:
                for lang in cfg.langs:
                    for qid in qas_by_lang.get(lang, []):
                        keys.add(f"{arm}|{model}|{think}|{qid}")
    return keys


def check_dataset(dataset_dir: Path) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    notes: list[str] = []
    info: dict = {"dir": str(dataset_dir)}
    try:
        ds = load_dataset(dataset_dir)
    except Exception as exc:  # noqa: BLE001
        return [f"dataset load failed: {exc}"], notes, info
    errs = validate_dataset(ds)
    errors.extend(f"dataset: {e}" for e in errs)
    info.update(
        versions=len(ds.versions),
        documents=len({v.doc_id for v in ds.versions}),
        provisions=len(ds.provisions),
        qa_pairs=len(ds.qas),
        qa_by_type={},
        qa_by_lang={},
        is_sample=ds.is_sample,
        sha256=ds.sha256,
    )
    for q in ds.qas:
        info["qa_by_type"][q.qtype] = info["qa_by_type"].get(q.qtype, 0) + 1
        info["qa_by_lang"][q.lang] = info["qa_by_lang"].get(q.lang, 0) + 1
    if ds.is_sample:
        notes.append("dataset carries is_sample=true (synthetic sample data — not real law)")
    return errors, notes, info


def check_run(run_dir: Path, dataset_dir: Path | None) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    notes: list[str] = []
    info: dict = {"run_dir": str(run_dir)}
    progress = run_dir / "progress.jsonl"
    if not progress.exists():
        return [f"run: missing {progress}"], notes, info
    items: list[ProgressItem] = []
    for lineno, line in enumerate(progress.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            items.append(ProgressItem.model_validate_json(line))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"run: progress.jsonl:{lineno} schema error: {str(exc).splitlines()[0][:200]}")
    info["items"] = len(items)
    if items:
        seqs = [it.seq for it in items]
        if seqs != list(range(1, len(items) + 1)):
            errors.append("run: seq is not contiguous 1..N (duplicate or missing line?)")
        keys = [it.key for it in items]
        if len(set(keys)) != len(keys):
            dups = sorted({k for k in keys if keys.count(k) > 1})[:10]
            errors.append(f"run: duplicate (arm,model,think,qa_id) keys: {dups}")
        run_ids = {it.run_id for it in items}
        if len(run_ids) > 1:
            errors.append(f"run: mixed run_id values: {sorted(run_ids)}")
        modes = {it.mode for it in items}
        if len(modes) > 1:
            errors.append(f"run: mixed modes: {sorted(modes)}")

    cfg_path = run_dir / "run_config.json"
    if cfg_path.exists():
        try:
            cfg = RunConfig.model_validate_json(cfg_path.read_text(encoding="utf-8"))
            info["run_id"] = cfg.run_id
            info["mode"] = cfg.mode
            info["planned_total"] = cfg.total_items
            pk = planned_keys(cfg, dataset_dir)
            if pk is not None:
                done = {it.key for it in items}
                missing = sorted(pk - done)
                extra = sorted(done - pk)
                info["planned_slots"] = len(pk)
                info["completed_slots"] = len(pk & done)
                if missing:
                    errors.append(f"run: {len(missing)} missing slots of {len(pk)} (e.g. {missing[:3]})")
                if extra:
                    errors.append(f"run: {len(extra)} completed slots not in plan (e.g. {extra[:3]})")
            if cfg.total_items and len(items) < cfg.total_items:
                errors.append(f"run: abnormal interruption — completed {len(items)}/{cfg.total_items}")
            if dataset_dir is not None and cfg.dataset_sha256:
                cur = load_dataset(dataset_dir).sha256 if (dataset_dir / "qa_pairs.jsonl").exists() else {}
                for fname, digest in cfg.dataset_sha256.items():
                    if fname in cur and cur[fname] != digest:
                        errors.append(f"run: dataset file {fname} changed since run_config was written")
                if cfg.dataset_sha256.get("qa_pairs.jsonl") not in (None, cur.get("qa_pairs.jsonl")):
                    pass
        except Exception as exc:  # noqa: BLE001
            errors.append(f"run: run_config.json invalid: {exc}")
    else:
        notes.append("run: no run_config.json found (cannot verify planned slot coverage)")

    for name in ("summary.md", "live_status.json", "repro_manifest.json"):
        if not (run_dir / name).exists():
            msg = f"run: missing {name}"
            (notes if name == "repro_manifest.json" else errors).append(msg)
    ls = run_dir / "live_status.json"
    if ls.exists():
        try:
            st = json.loads(ls.read_text(encoding="utf-8"))
            info["live_status"] = {
                "status": st.get("status"),
                "completed": st.get("completed"),
                "total": st.get("total"),
                "pct": st.get("pct"),
                "elapsed_s": st.get("elapsed_s"),
            }
            if st.get("status") != "completed":
                errors.append(f"run: live_status.status = {st.get('status')!r} (not completed)")
            if st.get("completed") != len(items):
                errors.append("run: live_status.completed != progress.jsonl line count")
        except Exception as exc:  # noqa: BLE001
            errors.append(f"run: live_status.json invalid: {exc}")
    return errors, notes, info


def check_manifest(manifest_path: Path) -> tuple[list[str], list[str], dict]:
    errors: list[str] = []
    notes: list[str] = []
    info: dict = {"manifest": str(manifest_path)}
    if not manifest_path.exists():
        return [], [f"manifest not found: {manifest_path} (skipped)"], info
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"manifest: invalid JSON: {exc}"], notes, info
    files = manifest.get("files_sha256", {})
    ok = mismatched = missing = 0
    for rel, expected in files.items():
        p = Path(rel)
        if not p.is_absolute():
            p = ROOT / rel
        if not p.exists():
            missing += 1
            errors.append(f"manifest: missing file {rel}")
            continue
        actual = sha256_file(p)
        if actual != expected:
            mismatched += 1
            errors.append(f"manifest: sha256 mismatch {rel}: expected {expected[:12]}… got {actual[:12]}…")
        else:
            ok += 1
    info.update(files=len(files), verified=ok, mismatched=mismatched, missing=missing,
                captured_at_utc=manifest.get("captured_at_utc"))
    return errors, notes, info


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset", default="data/samples")
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--predictions", default=None, help="progress.jsonl path (alternative to --run-dir for run checks)")
    ap.add_argument("--manifest", default=None, help="default: ./repro_manifest.json if it exists")
    ap.add_argument("--no-manifest", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)

    dataset_dir = Path(args.dataset)
    if not dataset_dir.is_absolute():
        dataset_dir = ROOT / dataset_dir
    run_dir = None
    if args.run_dir:
        run_dir = Path(args.run_dir)
        if not run_dir.is_absolute():
            run_dir = ROOT / run_dir
    elif args.predictions:
        run_dir = Path(args.predictions).resolve().parent

    manifest_path = None
    if not args.no_manifest:
        if args.manifest:
            manifest_path = Path(args.manifest)
            if not manifest_path.is_absolute():
                manifest_path = ROOT / manifest_path
        elif (ROOT / "repro_manifest.json").exists():
            manifest_path = ROOT / "repro_manifest.json"

    report: dict = {"ok": True, "dataset": None, "run": None, "manifest": None, "notes": []}
    all_errors: list[str] = []

    if dataset_dir.exists():
        e, n, i = check_dataset(dataset_dir)
        report["dataset"] = i
        all_errors += e
        report["notes"] += n
    else:
        all_errors.append(f"dataset dir not found: {dataset_dir}")

    if run_dir is not None:
        e, n, i = check_run(run_dir, dataset_dir if dataset_dir.exists() else None)
        report["run"] = i
        all_errors += e
        report["notes"] += n

    if manifest_path is not None:
        e, n, i = check_manifest(manifest_path)
        report["manifest"] = i
        all_errors += e
        report["notes"] += n
    elif not args.no_manifest:
        report["notes"].append("no repro_manifest.json found (manifest check skipped)")

    report["errors"] = all_errors
    report["ok"] = not all_errors

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        for section in ("dataset", "run", "manifest"):
            info = report.get(section)
            if info:
                print(f"[{section}] {json.dumps(info, ensure_ascii=False)}")
        for n in report["notes"]:
            print(f"  note: {n}")
        if all_errors:
            print(f"FAILED — {len(all_errors)} error(s):")
            for e in all_errors:
                print(f"  ✗ {e}")
        else:
            print("OK — all integrity checks passed ✓")
    return 0 if not all_errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
