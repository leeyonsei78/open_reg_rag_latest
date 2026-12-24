"""End-to-end dry-run tests: runner CLI, progress artifacts, resume, integrity tool."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_cmd(args: list[str], cwd: Path = ROOT) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *args], cwd=str(cwd), capture_output=True, text=True, timeout=300)


def test_dry_run_creates_artifacts_and_resume_is_idempotent(tmp_path):
    runs_dir = tmp_path / "runs"
    base = [
        "-m", "src.run_experiment", "--dry-run", "--run-id", "e2e", "--runs-dir", str(runs_dir),
        "--no-manifest", "--limit", "2", "--arms", "0,2a,3", "--langs", "ko", "--snapshot-date", "2026-12-25",
    ]
    r1 = run_cmd(base)
    assert r1.returncode == 0, r1.stderr
    assert "DRY RUN" in r1.stdout
    run_dir = runs_dir / "e2e"
    lines = [ln for ln in (run_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 6  # 3 arms × 2 QA
    items = [json.loads(ln) for ln in lines]
    assert [it["seq"] for it in items] == list(range(1, 7))
    assert len({(it["arm"], it["model"], it["think"], it["qa_id"]) for it in items}) == 6
    assert all(it["mode"] == "dry_run" for it in items)
    # progress line format
    import re

    prog = [ln for ln in r1.stdout.splitlines() if re.match(r"^\[\s*\d+/\d+", ln)]
    assert len(prog) == 6 and "ETA=" in prog[0] and "arm=arm0_rule" in prog[0]

    status = json.loads((run_dir / "live_status.json").read_text(encoding="utf-8"))
    assert status["status"] == "completed"
    assert status["completed"] == 6 and status["total"] == 6
    assert status["metrics"]["overall"]["n"] == 6

    summary = (run_dir / "summary.md").read_text(encoding="utf-8")
    assert "DRY RUN" in summary
    assert "2×2 Flip Matrix" in summary
    assert "Error Taxonomy" in summary

    cfg = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
    assert cfg["total_items"] == 6 and cfg["mode"] == "dry_run"
    assert set(cfg["dataset_sha256"]) == {"documents.jsonl", "provisions.jsonl", "qa_pairs.jsonl"}

    # verify_integrity passes on this run
    v = run_cmd(["tools/verify_integrity.py", "--dataset", "data/samples", "--run-dir", str(run_dir), "--no-manifest"])
    assert v.returncode == 0, v.stdout + v.stderr
    assert "OK" in v.stdout

    # without --resume the same run_id is refused
    r_dup = run_cmd(base)
    assert r_dup.returncode == 2
    assert "already has progress" in r_dup.stderr

    # with --resume: nothing to do, no new lines
    r2 = run_cmd(base + ["--resume"])
    assert r2.returncode == 0, r2.stderr
    lines2 = [ln for ln in (run_dir / "progress.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines2) == 6
    assert "[done] completed=6/6" in r2.stdout


def test_dry_run_en_and_flip_metrics_present(tmp_path):
    runs_dir = tmp_path / "runs"
    r = run_cmd([
        "-m", "src.run_experiment", "--dry-run", "--run-id", "e2e_en", "--runs-dir", str(runs_dir),
        "--no-manifest", "--arms", "0", "--langs", "en", "--snapshot-date", "2026-12-25",
    ])
    assert r.returncode == 0, r.stderr
    run_dir = runs_dir / "e2e_en"
    status = json.loads((run_dir / "live_status.json").read_text(encoding="utf-8"))
    m = status["metrics"]["overall"]
    assert m["n"] == 7  # 5 EN-STD + FLIP-EN-01 old/new
    # flip metrics must be computed for the EN flip pair
    assert m["flip_accuracy"] is not None
    assert m["violation_count_drift_old"] == 0
    assert m["violation_count_drift_new"] == 0


def test_capture_repro_manifest_roundtrip(tmp_path):
    out = tmp_path / "repro_manifest.json"
    r = run_cmd([
        "tools/capture_repro.py", "--dataset-dir", "data/samples", "--models", "auto",
        "--seed", "42", "--out", str(out), "--no-ollama",
    ])
    assert r.returncode == 0, r.stderr
    manifest = json.loads(out.read_text(encoding="utf-8"))
    assert manifest["experiment"]["seed"] == 42
    assert manifest["files_sha256"]
    assert any(k.endswith("qa_pairs.jsonl") for k in manifest["files_sha256"])
    # verify the hashes we just wrote
    v = run_cmd(["tools/verify_integrity.py", "--dataset", "data/samples", "--manifest", str(out)])
    assert v.returncode == 0, v.stdout + v.stderr
    # tamper detection: corrupt one recorded hash
    manifest["files_sha256"]["data/samples/qa_pairs.jsonl"] = "0" * 64
    out.write_text(json.dumps(manifest), encoding="utf-8")
    v2 = run_cmd(["tools/verify_integrity.py", "--dataset", "data/samples", "--manifest", str(out)])
    assert v2.returncode == 1
    assert "sha256 mismatch" in v2.stdout
