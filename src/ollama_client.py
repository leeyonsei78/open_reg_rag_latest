"""Local Ollama HTTP client (chat with think option, embeddings, model inventory)
plus a deterministic ``StubLLM`` used only for ``--dry-run`` pipeline checks.

Nothing about the model tags is hard-coded: models are discovered at run time
from ``/api/tags`` + ``/api/show`` (tag, digest, family, parameter size,
quantization, context length, capabilities) and recorded in the run config.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

import requests

from .parsing import parse_model_answer


class LLMError(RuntimeError):
    pass


@dataclass
class ChatResult:
    text: str
    thinking: str | None
    latency_s: float
    tokens: dict[str, Any] = field(default_factory=dict)
    model: str = ""


def think_to_option(think: str) -> bool | str:
    """Map CLI think level ('off' / 'on' / 'low' / 'medium' / 'high') to Ollama's `think`."""
    t = str(think).strip().lower()
    if t in ("off", "false", "0", "no"):
        return False
    if t in ("on", "true", "1", "yes"):
        return True
    if t in ("low", "medium", "high"):
        return t
    raise ValueError(f"unknown think level: {think!r}")


class OllamaClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:11434",
        timeout: float = 300.0,
        max_retries: int = 2,
        backoff_s: float = 2.0,
        session: requests.Session | None = None,
    ):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.max_retries = max_retries
        self.backoff_s = backoff_s
        self.session = session or requests.Session()

    # ------------------------------------------------------------- plumbing
    def _request(self, method: str, path: str, payload: dict | None = None, timeout: float | None = None) -> dict:
        url = self.base_url + path
        last: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                if method == "GET":
                    r = self.session.get(url, timeout=timeout or self.timeout)
                else:
                    r = self.session.post(url, json=payload, timeout=timeout or self.timeout)
                if r.status_code >= 500:
                    raise LLMError(f"HTTP {r.status_code} on {path}: {r.text[:200]}")
                if r.status_code >= 400:
                    # 4xx is not retried (e.g. model not found)
                    raise LLMError(f"HTTP {r.status_code} on {path}: {r.text[:400]}")
                return r.json()
            except LLMError as exc:
                last = exc
                if "HTTP 4" in str(exc):
                    break
                if attempt < self.max_retries:
                    time.sleep(self.backoff_s * (2 ** attempt))
            except (requests.ConnectionError, requests.Timeout) as exc:
                last = exc
                if attempt < self.max_retries:
                    time.sleep(self.backoff_s * (2 ** attempt))
        raise LLMError(f"Ollama request failed ({method} {path}): {last}")

    # ---------------------------------------------------------------- probe
    def version(self) -> dict:
        return self._request("GET", "/api/version", timeout=10)

    def ping(self) -> bool:
        try:
            self.version()
            return True
        except LLMError:
            return False

    def list_models(self) -> list[dict]:
        data = self._request("GET", "/api/tags", timeout=30)
        return list(data.get("models", []))

    def show_model(self, name: str) -> dict:
        return self._request("POST", "/api/show", {"model": name}, timeout=60)

    def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        try:
            data = self._request("POST", "/api/embed", {"model": model, "input": texts}, timeout=self.timeout)
            return list(data.get("embeddings", []))
        except LLMError as exc:
            if "HTTP 404" not in str(exc):
                raise
            # very old Ollama: /api/embeddings one prompt at a time
            out = []
            for t in texts:
                d = self._request("POST", "/api/embeddings", {"model": model, "prompt": t}, timeout=self.timeout)
                out.append(list(d.get("embedding", [])))
            return out

    # ----------------------------------------------------------------- chat
    def chat(
        self,
        model: str,
        messages: list[dict],
        think: str | bool = "off",
        temperature: float = 0.0,
        seed: int = 42,
        num_ctx: int = 8192,
        num_predict: int = 1024,
        fmt: str = "json",
        keep_alive: str = "30m",
    ) -> ChatResult:
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": False,
            "format": fmt,
            "think": think if isinstance(think, bool) else think_to_option(think),
            "options": {"temperature": temperature, "seed": seed, "num_ctx": num_ctx, "num_predict": num_predict},
            "keep_alive": keep_alive,
        }
        t0 = time.perf_counter()
        data = self._request("POST", "/api/chat", payload, timeout=self.timeout)
        latency = time.perf_counter() - t0
        msg = data.get("message", {}) or {}
        tokens = {
            k: data.get(k)
            for k in (
                "prompt_eval_count",
                "eval_count",
                "total_duration",
                "load_duration",
                "prompt_eval_duration",
                "eval_duration",
            )
            if data.get(k) is not None
        }
        if data.get("done_reason"):
            tokens["done_reason"] = data["done_reason"]
        return ChatResult(
            text=msg.get("content") or "",
            thinking=msg.get("thinking") or None,
            latency_s=latency,
            tokens=tokens,
            model=data.get("model", model),
        )


# ---------------------------------------------------------------------------
# Model inventory / auto-detection (never hard-code tags)
# ---------------------------------------------------------------------------

FAMILY_PATTERNS: dict[str, re.Pattern] = {
    "gemma": re.compile(r"gemma", re.I),
    "qwen": re.compile(r"qwen", re.I),
}


def summarize_show(name: str, show: dict) -> dict:
    """Compress /api/show output into the fields worth recording."""
    details = show.get("details", {}) or {}
    info = show.get("model_info", {}) or {}
    ctx_len = None
    for k, v in info.items():
        if k.endswith(".context_length"):
            ctx_len = v
            break
    return {
        "model": name,
        "family": details.get("family"),
        "families": details.get("families"),
        "parameter_size": details.get("parameter_size"),
        "quantization_level": details.get("quantization_level"),
        "format": details.get("format"),
        "context_length": ctx_len,
        "capabilities": list(show.get("capabilities", []) or []),
        "modified_at": show.get("modified_at"),
        "digest": show.get("digest") or show.get("modelfile_digest"),
    }


def detect_family_models(tags: list[dict], families: tuple[str, ...] = ("gemma", "qwen")) -> dict[str, str]:
    """Pick the most recently modified model tag per requested family."""
    out: dict[str, str] = {}
    for fam in families:
        pat = FAMILY_PATTERNS.get(fam)
        if pat is None:
            continue
        matches = [
            m for m in tags if pat.search(str(m.get("name") or m.get("model") or ""))
        ]
        if matches:
            matches.sort(key=lambda m: (str(m.get("modified_at", "")), str(m.get("name"))), reverse=True)
            out[fam] = str(matches[0].get("name") or matches[0].get("model"))
    return out


def collect_model_inventory(client: OllamaClient, families: tuple[str, ...] = ("gemma", "qwen")) -> dict:
    """List tags + per-family detection + /api/show summary (best effort)."""
    try:
        tags = client.list_models()
    except LLMError as exc:
        return {"available": False, "error": str(exc)}
    detected = detect_family_models(tags, families)
    chosen = list(dict.fromkeys(list(detected.values())))
    shows: dict[str, dict] = {}
    for name in chosen or [str(t.get("name")) for t in tags[:10]]:
        try:
            shows[name] = summarize_show(name, client.show_model(name))
        except LLMError as exc:
            shows[name] = {"model": name, "error": str(exc)}
    return {
        "available": True,
        "tags": tags,
        "detected": detected,
        "show": shows,
    }


# ---------------------------------------------------------------------------
# Deterministic dry-run stub (NOT a model — validates pipeline plumbing only)
# ---------------------------------------------------------------------------


class StubLLM:
    """A deterministic stand-in for a chat model used by ``--dry-run`` only.

    It reads the context blocks that the arm put into the prompt and returns a
    crude extractive answer in the strict JSON schema. Its scores must never
    be read as model performance — the run mode is ``dry_run`` and every
    summary carries a DRY RUN banner.
    """

    name = "stub-dryrun"

    _BLOCK_RE = re.compile(r"^\[(?P<pid>[^|\]]+)\| version=(?P<ver>[^|\]]+)\| role=(?P<role>[^|\]]+)\|", re.M)
    _SLOT_RE = re.compile(r"slot_types: (\{.*?\})")

    def chat(
        self,
        model: str,
        messages: list[dict],
        think: str | bool = "off",
        **kwargs: Any,
    ) -> ChatResult:
        t0 = time.perf_counter()
        text = self._respond(messages)
        latency = time.perf_counter() - t0
        return ChatResult(
            text=text,
            thinking=None,
            latency_s=latency,
            tokens={"prompt_eval_count": sum(len(m.get("content", "")) // 4 for m in messages), "eval_count": len(text) // 4, "stub": True},
            model=model,
        )

    def _respond(self, messages: list[dict]) -> str:
        user = next((m["content"] for m in reversed(messages) if m.get("role") == "user"), "")
        # corrective retry -> the stub conservatively abstains
        if user.startswith("[검증 위반]"):
            ans = {"answer": "[stub] 검증 위반 알림을 받아 보류합니다.", "citations": [], "slots": {}, "conflict": False,
                   "conflict_detail": [], "abstain": True, "violation": None}
            return json.dumps(ans, ensure_ascii=False)
        if "[컨텍스트]\n(제공된 조항 없음" in user:
            ans = {"answer": "[stub] 유효한 컨텍스트가 없어 답변을 보류합니다.", "citations": [], "slots": {}, "conflict": False,
                   "conflict_detail": [], "abstain": True, "violation": None}
            return json.dumps(ans, ensure_ascii=False)
        blocks = list(self._BLOCK_RE.finditer(user))
        if not blocks:
            ans = {"answer": "[stub] 컨텍스트 블록을 찾지 못했습니다.", "citations": [], "slots": {}, "conflict": False,
                   "conflict_detail": [], "abstain": True, "violation": None}
            return json.dumps(ans, ensure_ascii=False)
        m0 = blocks[0]
        pid = m0.group("pid").strip()
        ver = m0.group("ver").strip()
        line_end = user.find("\n", m0.start())
        body = user[m0.end(): line_end if line_end != -1 else len(user)]
        # drop the rest of the block header ("| role=… | effective … | article]")
        if "]" in body:
            body = body.split("]", 1)[1]
        sm = self._SLOT_RE.search(user)
        slot_types = {}
        if sm:
            try:
                slot_types = json.loads(sm.group(1))
            except Exception:
                slot_types = {}
        slots: dict[str, str] = {}
        for key, stype in slot_types.items():
            slots[key] = self._extract(body, stype)
        question = user.split("[질문]\n")[1].split("\n\n")[0] if "[질문]\n" in user else user
        qtype = "violation_flip" if "qtype: violation_flip" in user else ""
        violation = None
        if qtype:
            m = re.search(r"(\d+(?:\.\d+)?)\s*(?:시간|hours?)", question)
            nums = re.findall(r"\d+(?:\.\d+)?", re.sub(r"[A-Za-z]+[.\-][A-Za-z0-9.\-]+|제\s*\d+\s*조", " ", body))
            if m and nums:
                violation = float(m.group(1)) > float(nums[0])
                if "violation" in slot_types:
                    slots["violation"] = "yes" if violation else "no"
        ans = {
            "answer": body.strip()[:200],
            "citations": [{"version_id": ver, "provision_id": pid}],
            "slots": slots,
            "conflict": False,
            "conflict_detail": [],
            "abstain": False,
            "violation": violation,
            "confidence": 0.5,
        }
        return json.dumps(ans, ensure_ascii=False)

    @staticmethod
    def _extract(body: str, stype: str) -> str:
        if stype == "number":
            m = re.search(r"(\d+(?:\.\d+)?)", body)
            return m.group(1) if m else ""
        if stype == "date":
            m = re.search(r"\d{4}[-./]\d{1,2}[-./]\d{1,2}", body)
            return m.group(0) if m else ""
        if stype == "yesno":
            return "no"
        m = re.search(r"제\s*\d+\s*조", body)
        if m:
            return re.sub(r"\s+", "", m.group(0))
        m = re.search(r"[A-Z][A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)*", body)
        return m.group(0) if m else (body.strip().split(" ")[0] if body.strip() else "")
