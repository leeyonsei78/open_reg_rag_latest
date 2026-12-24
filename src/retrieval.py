"""Retrieval backends: BM25 lexical index, dense index (Ollama embeddings or a
deterministic hash embedder for offline dry-runs).

All backends share the interface::

    search(query, lang, candidate_ids, top_k) -> list[(provision_id, score)]

and are fully deterministic for a fixed corpus and query.
"""
from __future__ import annotations

import hashlib
import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Sequence

import numpy as np

from .schemas import Provision

TOKEN_RE = re.compile(r"[0-9a-z가-힣]+")


def tokenize(text: str, lang: str = "ko") -> list[str]:
    t = unicodedata.normalize("NFC", text).casefold()
    out: list[str] = []
    for tok in TOKEN_RE.findall(t):
        if len(tok) >= 2:
            out.append(tok)
            if lang == "ko":  # character bigrams help Korean without a morphological analyser
                out.extend(tok[i : i + 2] for i in range(len(tok) - 1))
        elif tok.isdigit():
            out.append(tok)
    return out


def provision_doc_text(p: Provision) -> str:
    return f"{p.article_no} {p.heading or ''} {p.text}"


class BM25Index:
    def __init__(self, provisions: Sequence[Provision], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.ids: list[str] = [p.provision_id for p in provisions]
        self.tf: dict[str, Counter] = {}
        self.dl: dict[str, int] = {}
        df: Counter = Counter()
        for p in provisions:
            toks = tokenize(provision_doc_text(p), p.lang)
            c = Counter(toks)
            self.tf[p.provision_id] = c
            self.dl[p.provision_id] = len(toks)
            for term in c:
                df[term] += 1
        self.N = len(self.ids)
        self.avgdl = (sum(self.dl.values()) / self.N) if self.N else 1.0
        self.idf = {
            term: float(np.log(1.0 + (self.N - n + 0.5) / (n + 0.5))) for term, n in df.items()
        }

    def score(self, query: str, lang: str, pid: str) -> float:
        q_terms = tokenize(query, lang)
        dl = self.dl[pid]
        tf = self.tf[pid]
        s = 0.0
        for term in q_terms:
            f = tf.get(term, 0)
            if f == 0:
                continue
            idf = self.idf.get(term, 0.0)
            denom = f + self.k1 * (1 - self.b + self.b * dl / self.avgdl)
            s += idf * (f * (self.k1 + 1)) / denom
        return s

    def search(
        self, query: str, lang: str, candidate_ids: Sequence[str], top_k: int
    ) -> list[tuple[str, float]]:
        scored = [(pid, self.score(query, lang, pid)) for pid in candidate_ids if pid in self.tf]
        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored[:top_k]


class HashEmbedder:
    """Deterministic bag-of-token hashing embedder (offline fallback / dry-run)."""

    name = "hash-embedding-256d"

    def __init__(self, dim: int = 256):
        self.dim = dim

    def embed(self, texts: Sequence[str], langs: Sequence[str] | None = None) -> np.ndarray:
        vecs = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, text in enumerate(texts):
            lang = langs[i] if langs is not None else "ko"
            for tok in tokenize(text, lang):
                h = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
                idx = int.from_bytes(h[:4], "little") % self.dim
                sign = 1.0 if (h[4] & 1) else -1.0
                vecs[i, idx] += sign
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vecs / norms


class OllamaEmbedder:
    """Offline multilingual embeddings served by a local Ollama (e.g. bge-m3)."""

    def __init__(self, client, model: str = "bge-m3"):
        self.client = client
        self.model = model
        self.name = f"ollama:{model}"

    def embed(self, texts: Sequence[str], langs: Sequence[str] | None = None) -> np.ndarray:
        vecs = np.asarray(self.client.embed(self.model, list(texts)), dtype=np.float32)
        norms = np.linalg.norm(vecs, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vecs / norms


class DenseIndex:
    def __init__(self, provisions: Sequence[Provision], embedder, cache_path: str | Path | None = None):
        self.provisions = list(provisions)
        self.embedder = embedder
        self.name = f"dense:{getattr(embedder, 'name', embedder.__class__.__name__)}"
        self.ids = [p.provision_id for p in self.provisions]
        self.pos = {pid: i for i, pid in enumerate(self.ids)}
        texts = [provision_doc_text(p) for p in self.provisions]
        langs = [p.lang for p in self.provisions]
        vecs = None
        if cache_path is not None and Path(cache_path).exists():
            try:
                npz = np.load(cache_path, allow_pickle=False)
                cached_ids = [str(x) for x in npz["ids"]]
                if cached_ids == self.ids and npz["vectors"].shape[0] == len(self.ids):
                    vecs = npz["vectors"].astype(np.float32)
            except Exception:
                vecs = None
        if vecs is None:
            vecs = embedder.embed(texts, langs) if len(texts) else np.zeros((0, 1), dtype=np.float32)
            if cache_path is not None:
                Path(cache_path).parent.mkdir(parents=True, exist_ok=True)
                np.savez(cache_path, ids=np.asarray(self.ids), vectors=vecs)
        self.vecs = np.asarray(vecs, dtype=np.float32)

    def search(
        self, query: str, lang: str, candidate_ids: Sequence[str], top_k: int
    ) -> list[tuple[str, float]]:
        qv = self.embedder.embed([query], [lang])[0]
        cand = [pid for pid in candidate_ids if pid in self.pos]
        if not cand:
            return []
        idx = np.asarray([self.pos[pid] for pid in cand])
        sims = self.vecs[idx] @ qv
        scored = [(pid, float(s)) for pid, s in zip(cand, sims.tolist())]
        scored.sort(key=lambda x: (-x[1], x[0]))
        return scored[:top_k]
