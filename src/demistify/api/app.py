"""Stateless, privacy-first FastAPI server for Demistify."""

from __future__ import annotations

import json
import logging
import os
import time
from collections import OrderedDict, defaultdict, deque
from pathlib import Path
from typing import Any, Deque, Dict, List, Literal, Optional, Tuple

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from demistify.config import GCPConfig
from demistify.rag.pipeline import DemistifyPipeline
from demistify.rag.retriever import DEFAULT_MANIFEST_PATH, RetrievalError
from demistify.rag.synthesizer import SynthesisError

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PUBLIC_DIR = PROJECT_ROOT / "public"


class AskRequest(BaseModel):
    """Input payload for /v1/ask."""

    question: str = Field(..., min_length=3, max_length=1500)
    jurisdiction: str = Field(
        default="both",
        min_length=2,
        max_length=40,
        pattern=r"^[a-z0-9_-]+$",
    )
    pii_mode: Literal["block", "redact"] = "block"


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter (zero PII persistence)."""

    def __init__(self, *, max_requests: int = 15, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def allow(self, client_key: str, *, now: Optional[float] = None) -> bool:
        ts = time.monotonic() if now is None else now
        bucket = self._hits[client_key]
        cutoff = ts - self.window_seconds
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= self.max_requests:
            return False
        bucket.append(ts)
        return True


def _load_sources_summary(manifest_path: Path = DEFAULT_MANIFEST_PATH) -> Dict[str, Any]:
    if not manifest_path.exists():
        return {"collections": []}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return {
            "collections": [
                {
                    "prefix": c.get("prefix"),
                    "jurisdiction": c.get("jurisdiction"),
                    "agency": c.get("agency"),
                    "status": c.get("status"),
                    "document_count": len(c.get("documents", [])),
                    "documents": c.get("documents", []),
                }
                for c in data.get("collections", [])
            ]
        }
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Failed to read manifest %s: %s", manifest_path, exc)
        return {"collections": []}


class PublicRuleCache:
    """Privacy-safe LRU+TTL cache for general-rule answers (zero PII, zero user IDs).

    Only caches responses where status == 'answered', intent_category ==
    'general_rule_explanation', and pii_warning is None.
    """

    def __init__(self, *, max_entries: int = 256, ttl_seconds: int = 3600) -> None:
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._store: "OrderedDict[Tuple[str, str], Tuple[float, Dict[str, Any]]]" = OrderedDict()

    @staticmethod
    def _normalize_key(jurisdiction: str, question: str) -> Tuple[str, str]:
        normalized_q = " ".join(question.strip().lower().split())
        return (jurisdiction.strip().lower(), normalized_q)

    def get(
        self, jurisdiction: str, question: str, *, now: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        ts = time.monotonic() if now is None else now
        key = self._normalize_key(jurisdiction, question)
        entry = self._store.get(key)
        if entry is None:
            return None
        expires_at, payload = entry
        if ts >= expires_at:
            self._store.pop(key, None)
            return None
        self._store.move_to_end(key)
        return dict(payload)

    def put_if_cacheable(
        self,
        jurisdiction: str,
        question: str,
        payload: Dict[str, Any],
        *,
        now: Optional[float] = None,
    ) -> bool:
        if (
            payload.get("status") != "answered"
            or payload.get("intent_category") != "general_rule_explanation"
            or payload.get("pii_warning") is not None
        ):
            return False
        ts = time.monotonic() if now is None else now
        key = self._normalize_key(jurisdiction, question)
        self._store[key] = (ts + self.ttl_seconds, dict(payload))
        self._store.move_to_end(key)
        while len(self._store) > self.max_entries:
            self._store.popitem(last=False)
        return True


def create_app(
    *,
    pipeline: Optional[DemistifyPipeline] = None,
    config: Optional[GCPConfig] = None,
    rate_limiter: Optional[SlidingWindowRateLimiter] = None,
    rule_cache: Optional[PublicRuleCache] = None,
    manifest_path: Path = DEFAULT_MANIFEST_PATH,
    public_dir: Path = PUBLIC_DIR,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = config or GCPConfig()
    active_pipeline = pipeline or DemistifyPipeline(config=cfg)
    limit_per_min = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "15"))
    limiter = rate_limiter or SlidingWindowRateLimiter(
        max_requests=limit_per_min, window_seconds=60
    )
    cache = rule_cache or PublicRuleCache(
        max_entries=int(os.environ.get("FAQ_CACHE_MAX_ENTRIES", "256")),
        ttl_seconds=int(os.environ.get("FAQ_CACHE_TTL_SECONDS", "3600")),
    )

    app = FastAPI(
        title="Demistify API",
        version="0.1.0",
        description=(
            "Stateless, privacy-first API translating official government rules "
            "into plain English with strict primary-source citations."
        ),
    )

    @app.middleware("http")
    async def add_privacy_and_security_headers(request: Request, call_next: Any) -> Response:
        response: Response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/v1/ask"):
            response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    @app.get("/v1/health")
    def health() -> Dict[str, Any]:
        sources = _load_sources_summary(manifest_path)
        indexed = [
            c["prefix"]
            for c in sources.get("collections", [])
            if c.get("status") == "indexed"
        ]
        return {
            "status": "ok",
            "project_id": cfg.project_id,
            "engine_id": cfg.engine_id,
            "synthesis_backend": active_pipeline.synthesis_backend,
            "indexed_collections": indexed,
            "stateless_privacy": True,
        }

    @app.get("/v1/sources")
    def list_sources() -> Dict[str, Any]:
        return _load_sources_summary(manifest_path)

    @app.post("/v1/ask")
    def ask_question(payload: AskRequest, request: Request) -> JSONResponse:
        client_host = request.client.host if request.client else "unknown"
        if not limiter.allow(client_host):
            raise HTTPException(
                status_code=429,
                detail=(
                    "You've reached the temporary rate limit for this free public service. "
                    "Please wait a minute and try again."
                ),
            )

        try:
            # Serve repeat general-rule questions at $0 marginal cloud cost
            if payload.pii_mode == "block":
                cached = cache.get(payload.jurisdiction, payload.question)
                if cached is not None:
                    return JSONResponse(
                        content=cached,
                        headers={"X-Demistify-Cache": "HIT"},
                    )

            # Privacy guarantee: never log payload.question
            result = active_pipeline.ask(
                payload.question,
                jurisdiction=payload.jurisdiction,
                pii_mode=payload.pii_mode,
            )
            cache.put_if_cacheable(payload.jurisdiction, payload.question, result)
            return JSONResponse(
                content=result,
                headers={"X-Demistify-Cache": "MISS"},
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RetrievalError as exc:
            logger.error("Retrieval failure during /v1/ask: %s", exc)
            raise HTTPException(
                status_code=502,
                detail=(
                    "Demistify couldn't reach the official document search index right now. "
                    "Please try again in a moment."
                ),
            ) from exc
        except SynthesisError as exc:
            logger.error("Synthesis failure during /v1/ask: %s", exc)
            raise HTTPException(
                status_code=502,
                detail=(
                    "Demistify couldn't finish translating the official passages right now. "
                    "Please try again in a moment."
                ),
            ) from exc

    if public_dir.exists():
        assets_dir = public_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            index_file = public_dir / "index.html"
            if not index_file.exists():
                raise HTTPException(status_code=404, detail="Frontend not built yet.")
            return FileResponse(str(index_file))

    return app


app = create_app()
