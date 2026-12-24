#!/usr/bin/env python3
"""Seal a reproducibility manifest (repro_manifest.json).

Captures: OS / CPU / RAM / GPU (nvidia-smi if present), Python version,
``pip freeze``, git commit/branch/dirty state, ``ollama --version``,
``ollama list``, per-model ``ollama show`` summary, seed / run config, and
SHA-256 hashes of the dataset and run artefacts.

Usage:
    python tools/capture_repro.py --dataset-dir data/samples \
        --run-dir runs/<run_id> --models auto --seed 42 --out repro_manifest.json
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

RUN_FILES = ("progress.jsonl", "summary.md", "live_status.json", "run_config.json", "repro_manifest.json")
SKIP_DIRS = {"raw_cache", "__pycache__", ".git"}


def run_cmd(cmd: list[str], cwd: Path | None = None, timeout: int = 30) -> str | None:
    try:
        out = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True, timeout=timeout)
        if out.returncode != 0:
            return None
        return out.stdout.strip()
    except Exception:
        return None


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def rel_to_root(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve()))
    except Exception:
        return str(path)


def collect_platform() -> dict:
    cpu_model = platform.processor() or None
    if Path("/proc/cpuinfo").exists():
        for line in Path("/proc/cpuinfo").read_text(errors="ignore").splitlines():
            if line.lower().startswith("model name"):
                cpu_model = line.split(":", 1)[1].strip()
                break
    ram_gb = None
    try:
        if Path("/proc/meminfo").exists():
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    ram_gb = round(int(line.split()[1]) / (1024 * 1024), 2)
                    break
        if ram_gb is None:
            ram_gb = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / (1024 ** 3), 2)
    except Exception:
        pass
    return {
        "system": platform.system(),
        "node": platform.node(),
        "release": platform.release(),
        "version": platform.version(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "cpu_model": cpu_model,
        "cpu_count": os.cpu_count(),
        "ram_gb": ram_gb,
        "platform": platform.platform(),
    }


def collect_gpu() -> dict:
    nv = run_cmd(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"], timeout=20)
    if nv:
        gpus = []
        for line in nv.splitlines():
            parts = [p.strip() for p in line.split(",")]
            if parts and parts[0]:
                gpus.append({"name": parts[0], "memory_total": parts[1] if len(parts) > 1 else None, "driver": parts[2] if len(parts) > 2 else None})
        return {"available": True, "source": "nvidia-smi", "gpus": gpus}
    return {"available": False, "source": "nvidia-smi", "gpus": []}


def collect_python() -> dict:
    freeze = run_cmd([sys.executable, "-m", "pip", "freeze"], timeout=60) or ""
    packages = [ln for ln in freeze.splitlines() if ln.strip()]
    return {
        "version": platform.python_version(),
        "full_version": sys.version.splitlines()[0],
        "executable": sys.executable,
        "implementation": platform.python_implementation(),
        "packages_count": len(packages),
    }, packages


def collect_git() -> dict:
    top = run_cmd(["git", "rev-parse", "--show-toplevel"])
    repo = Path(top) if top else ROOT

    def git(*args: str) -> str | None:
        return run_cmd(["git", *args], cwd=repo)

    remote = git("remote", "get-url", "origin")
    if remote:
        remote = re.sub(r"://[^@/]*@", "://", remote)
    status = git("status", "--porcelain")
    dirty_files = [ln[3:].strip() for ln in (status or "").splitlines() if ln.strip()]
    return {
        "repo_dir": str(repo),
        "commit": git("rev-parse", "HEAD"),
        "branch": git("rev-parse", "--abbrev-ref", "HEAD"),
        "dirty": bool(dirty_files) if status is not None else None,
        "dirty_files": dirty_files[:50],
        "remote_url": remote,
        "last_commit_date": git("log", "-1", "--format=%cI"),
    }


def _http_get_json(url: str, timeout: float = 10.0):
    try:
        import requests

        r = requests.get(url, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def _http_post_json(url: str, payload: dict, timeout: float = 30.0):
    try:
        import requests

        r = requests.post(url, json=payload, timeout=timeout)
        r.raise_for_status()
        return r.json()
    except Exception:
        return None


def summarize_show(name: str, show: dict) -> dict:
    details = show.get("details", {}) or {}
    info = show.get("model_info", {}) or {}
    ctx = None
    for k, v in info.items():
        if k.endswith(".context_length"):
            ctx = v
            break
    return {
        "family": details.get("family"),
        "families": details.get("families"),
        "parameter_size": details.get("parameter_size"),
        "quantization_level": details.get("quantization_level"),
        "format": details.get("format"),
        "context_length": ctx,
        "capabilities": show.get("capabilities"),
        "modified_at": show.get("modified_at"),
        "digest": show.get("digest") or show.get("modelfile_digest"),
    }


def parse_show_text(txt: str) -> dict:
    """Best-effort parse of `ollama show <model>` CLI text output."""
    out: dict = {}
    for line in txt.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("Capabilities"):
            out["capabilities_text"] = line
        elif line.startswith("Model") and ":" not in line:
            out["header"] = line
        elif ":" in line and len(out) < 30:
            k, v = line.split(":", 1)
            out.setdefault(k.strip(), v.strip())
    ctx = re.search(r"context length\s+(\d+)", txt, re.I)
    if ctx:
        out["context_length"] = int(ctx.group(1))
    caps = re.search(r"Capabilities\s*(.+)", txt)
    if caps:
        out["capabilities"] = caps.group(1).split()
    return out


def collect_ollama(base_url: str, models_spec: str) -> dict:
    info: dict = {"base_url": base_url, "available": False}
    cli_ver = run_cmd(["ollama", "--version"], timeout=10)
    info["cli_version"] = cli_ver
    ver = _http_get_json(base_url.rstrip("/") + "/api/version")
    tags: list[dict] = []
    if ver is not None:
        info["available"] = True
        info["server_version"] = ver.get("version")
        t = _http_get_json(base_url.rstrip("/") + "/api/tags")
        tags = list((t or {}).get("models", []))
    elif cli_ver:
        listing = run_cmd(["ollama", "list"], timeout=15) or ""
        info["list_text"] = listing
    info["models"] = [
        {
            "name": m.get("name") or m.get("model"),
            "digest": m.get("digest"),
            "size": m.get("size"),
            "modified_at": m.get("modified_at"),
            "details": m.get("details"),
        }
        for m in tags
    ]
    # selection
    names = [str(m.get("name") or m.get("model")) for m in tags]
    if models_spec.strip() == "auto":
        selected: list[str] = []
        for fam in ("gemma", "qwen"):
            hits = [m for m in tags if fam in str(m.get("name") or "").lower()]
            if hits:
                hits.sort(key=lambda m: (str(m.get("modified_at", "")), str(m.get("name"))), reverse=True)
                selected.append(str(hits[0].get("name")))
        info["selected"] = selected
    else:
        selected = [m.strip() for m in models_spec.split(",") if m.strip()]
        info["selected"] = selected
    shows: dict[str, dict] = {}
    for name in selected:
        show = _http_post_json(base_url.rstrip("/") + "/api/show", {"model": name})
        if show is not None:
            shows[name] = summarize_show(name, show)
        else:
            txt = run_cmd(["ollama", "show", name], timeout=20)
            shows[name] = parse_show_text(txt) if txt else {"error": "show unavailable"}
    if selected:
        info["show"] = shows
    return info


def collect_experiment(run_dir: Path | None, seed: int | None) -> dict:
    exp: dict = {"seed": seed}
    if run_dir and (run_dir / "run_config.json").exists():
        try:
            cfg = json.loads((run_dir / "run_config.json").read_text(encoding="utf-8"))
            exp.update(
                {
                    "run_id": cfg.get("run_id"),
                    "mode": cfg.get("mode"),
                    "seed": cfg.get("seed", seed),
                    "temperature": cfg.get("temperature"),
                    "num_ctx": cfg.get("num_ctx"),
                    "top_k": cfg.get("top_k"),
                    "max_retries": cfg.get("max_retries"),
                    "snapshot_date": cfg.get("snapshot_date"),
                    "arms": cfg.get("arms"),
                    "models": cfg.get("models"),
                    "thinks": cfg.get("thinks"),
                    "langs": cfg.get("langs"),
                    "limit": cfg.get("limit"),
                    "retriever": cfg.get("retriever"),
                    "embed_model": cfg.get("embed_model"),
                    "llm_backend": cfg.get("llm_backend"),
                    "dataset_sha256": cfg.get("dataset_sha256"),
                    "argv": cfg.get("argv"),
                }
            )
        except Exception as exc:  # noqa: BLE001
            exp["run_config_error"] = str(exc)
    return exp


def collect_hashes(dataset_dir: Path | None, run_dir: Path | None) -> dict:
    files: dict[str, str] = {}
    if dataset_dir and dataset_dir.is_dir():
        for p in sorted(dataset_dir.glob("*.jsonl")):
            files[rel_to_root(p)] = sha256_file(p)
        for p in sorted(dataset_dir.glob("*.md")):
            files[rel_to_root(p)] = sha256_file(p)
    if run_dir and run_dir.is_dir():
        for name in RUN_FILES:
            p = run_dir / name
            if p.exists():
                files[rel_to_root(p)] = sha256_file(p)
        for p in sorted(run_dir.glob("*.md")):
            files.setdefault(rel_to_root(p), sha256_file(p))
    return files


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dataset-dir", default="data/samples")
    ap.add_argument("--run-dir", default=None)
    ap.add_argument("--models", default="auto", help="'auto' or comma list of Ollama tags")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    ap.add_argument("--out", default=str(ROOT / "repro_manifest.json"))
    ap.add_argument("--no-ollama", action="store_true", help="skip probing the Ollama server/CLI")
    args = ap.parse_args(argv)

    dataset_dir = Path(args.dataset_dir)
    if not dataset_dir.is_absolute():
        dataset_dir = ROOT / dataset_dir
    run_dir = None
    if args.run_dir:
        run_dir = Path(args.run_dir)
        if not run_dir.is_absolute():
            run_dir = ROOT / run_dir

    plat = collect_platform()
    py, packages = collect_python()
    now = dt.datetime.now(dt.timezone.utc)
    manifest = {
        "manifest_version": "1.0",
        "captured_at_utc": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "captured_at_local": now.astimezone().isoformat(timespec="seconds"),
        "command": " ".join([Path(sys.argv[0]).name, *sys.argv[1:]]),
        "platform": plat,
        "gpu": collect_gpu(),
        "python": py,
        "packages": {"count": len(packages), "pip_freeze": packages},
        "git": collect_git(),
        "ollama": {"available": False, "skipped": True} if args.no_ollama else collect_ollama(args.ollama_url, args.models),
        "experiment": collect_experiment(run_dir, args.seed),
        "files_sha256": collect_hashes(dataset_dir, run_dir),
    }
    out = Path(args.out)
    if not out.is_absolute():
        out = ROOT / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Saved reproducibility manifest: {out}")
    print(f"  platform   : {plat['system']} {plat['release']} / {plat['machine']} / CPU={plat['cpu_model']} / RAM={plat['ram_gb']}GB")
    print(f"  gpu        : {'available (' + str(len(manifest['gpu']['gpus'])) + ')' if manifest['gpu']['available'] else 'not available'}")
    print(f"  python     : {py['version']} / packages={len(packages)}")
    print(f"  git        : {manifest['git']['branch']} @ {(manifest['git']['commit'] or 'n/a')[:10]} dirty={manifest['git']['dirty']}")
    ol = manifest["ollama"]
    print(f"  ollama     : available={ol.get('available')} models={len(ol.get('models', []))} selected={ol.get('selected')}")
    print(f"  hashed     : {len(manifest['files_sha256'])} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
