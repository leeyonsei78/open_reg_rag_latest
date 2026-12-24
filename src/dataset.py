"""Dataset loading, hashing and lightweight consistency checks."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, TypeVar

from pydantic import BaseModel

from .schemas import DocumentVersion, Provision, QAPair

T = TypeVar("T", bound=BaseModel)

DATASET_FILES = ("documents.jsonl", "provisions.jsonl", "qa_pairs.jsonl")


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def read_jsonl(path: Path, model: type[T]) -> list[T]:
    if not path.exists():
        raise FileNotFoundError(f"missing dataset file: {path}")
    rows: list[T] = []
    with path.open("r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(model.model_validate_json(line))
            except Exception as exc:  # re-raise with location context
                raise ValueError(f"{path}:{lineno}: schema error: {exc}") from exc
    return rows


def write_jsonl(path: Path, records: Iterable[BaseModel]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with path.open("w", encoding="utf-8") as f:
        for rec in records:
            f.write(json.dumps(rec.model_dump(mode="json"), ensure_ascii=False) + "\n")
            n += 1
    return n


def dataset_hashes(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in DATASET_FILES:
        p = root / name
        if p.exists():
            out[name] = file_sha256(p)
    return out


@dataclass
class Dataset:
    root: Path
    versions: list[DocumentVersion] = field(default_factory=list)
    provisions: list[Provision] = field(default_factory=list)
    qas: list[QAPair] = field(default_factory=list)
    sha256: dict[str, str] = field(default_factory=dict)

    @property
    def versions_by_id(self) -> dict[str, DocumentVersion]:
        return {v.version_id: v for v in self.versions}

    @property
    def provisions_by_id(self) -> dict[str, Provision]:
        return {p.provision_id: p for p in self.provisions}

    @property
    def is_sample(self) -> bool:
        return any(v.is_sample for v in self.versions) or any(q.is_sample for q in self.qas)

    def qas_for_lang(self, lang: str) -> list[QAPair]:
        return sorted([q for q in self.qas if q.lang == lang], key=lambda q: q.qa_id)


def load_dataset(root: str | Path) -> Dataset:
    root = Path(root)
    if not root.is_dir():
        raise FileNotFoundError(f"dataset directory not found: {root}")
    return Dataset(
        root=root,
        versions=read_jsonl(root / "documents.jsonl", DocumentVersion),
        provisions=read_jsonl(root / "provisions.jsonl", Provision),
        qas=read_jsonl(root / "qa_pairs.jsonl", QAPair),
        sha256=dataset_hashes(root),
    )


def validate_dataset(ds: Dataset) -> list[str]:
    """Return a list of integrity error strings (empty = valid)."""
    errors: list[str] = []
    versions = {}
    for v in ds.versions:
        if v.version_id in versions:
            errors.append(f"duplicate version_id: {v.version_id}")
        versions[v.version_id] = v

    # no overlapping windows inside one doc
    by_doc: dict[str, list[DocumentVersion]] = {}
    for v in ds.versions:
        by_doc.setdefault(v.doc_id, []).append(v)
    for doc_id, vs in by_doc.items():
        vs_sorted = sorted(vs, key=lambda x: x.effective_from)
        for a, b in zip(vs_sorted, vs_sorted[1:]):
            if a.effective_to is None or a.effective_to > b.effective_from:
                errors.append(f"overlapping version windows in {doc_id}: {a.version_id} / {b.version_id}")
    for v in ds.versions:
        if v.supersedes and v.supersedes not in versions:
            errors.append(f"{v.version_id}: supersedes unknown version {v.supersedes}")
        if v.superseded_by and v.superseded_by not in versions:
            errors.append(f"{v.version_id}: superseded_by unknown version {v.superseded_by}")
        if v.parent_doc_id and v.parent_doc_id not in by_doc:
            errors.append(f"{v.version_id}: parent_doc_id {v.parent_doc_id} not found in documents")

    provs: dict[str, Provision] = {}
    for p in ds.provisions:
        if p.provision_id in provs:
            errors.append(f"duplicate provision_id: {p.provision_id}")
        provs[p.provision_id] = p
        if p.version_id not in versions:
            errors.append(f"{p.provision_id}: version_id {p.version_id} not declared in documents.jsonl")
        else:
            v = versions[p.version_id]
            if p.doc_id != v.doc_id:
                errors.append(f"{p.provision_id}: doc_id {p.doc_id} != version doc_id {v.doc_id}")

    qa_ids: set[str] = set()
    for q in ds.qas:
        if q.qa_id in qa_ids:
            errors.append(f"duplicate qa_id: {q.qa_id}")
        qa_ids.add(q.qa_id)
        for cite in list(q.gold.citations) + list(q.gold.forbidden_citations) + list(q.gold.conflict_pair or []):
            if cite.provision_id not in provs:
                errors.append(f"{q.qa_id}: citation references unknown provision {cite.provision_id}")
            elif provs[cite.provision_id].version_id != cite.version_id:
                errors.append(f"{q.qa_id}: citation version mismatch for {cite.provision_id}")
        gset = {(c.version_id, c.provision_id) for c in q.gold.citations}
        fset = {(c.version_id, c.provision_id) for c in q.gold.forbidden_citations}
        if gset & fset:
            errors.append(f"{q.qa_id}: gold citations and forbidden_citations overlap")
        for d in q.doc_scope:
            if d not in by_doc:
                errors.append(f"{q.qa_id}: doc_scope references unknown doc {d}")
        if not q.gold.abstain_expected and not q.gold.citations and q.qtype != "conflict_detection":
            errors.append(f"{q.qa_id}: answerable QA has no gold citations")
        if q.gold.abstain_expected and (q.slot_types or q.gold.required_slots):
            errors.append(f"{q.qa_id}: abstain QA must not define required slots")
    return errors
