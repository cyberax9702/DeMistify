"""Stateless, privacy-first FastAPI server for Demistify."""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
from collections import OrderedDict, defaultdict, deque
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Literal, Optional, Tuple

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from demistify.config import GCPConfig
from demistify.guardrails.crisis import detect_crisis
from demistify.feedback import BucketBackend, FeedbackStore, MemoryBackend
from demistify.testing import ScenarioTracker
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
    language: Literal["en", "es"] = "en"


class FeedbackRequest(BaseModel):
    kind: Literal["comment", "feature"] = "comment"
    name: str = Field(default="", max_length=40)
    text: str = Field(..., min_length=1, max_length=2000)


class ResultRequest(BaseModel):
    code: str = Field(..., min_length=1, max_length=40)
    scenario: str = Field(..., max_length=8)
    verdict: Literal["pass", "fail"]
    note: str = Field(default="", max_length=500)


class ReplyRequest(BaseModel):
    name: str = Field(default="", max_length=40)
    text: str = Field(..., min_length=1, max_length=2000)


class VoteRequest(BaseModel):
    voter: str = Field(..., pattern=r"^[a-f0-9]{32}$")  # random code kept in the browser
    value: Literal[-1, 0, 1]
    reply_id: str = Field(default="", max_length=32)


def client_address(request: Request) -> str:
    """The caller's address. Cloud Run appends it to X-Forwarded-For."""
    forwarded = request.headers.get("x-forwarded-for", "")
    if forwarded and os.environ.get("K_SERVICE"):
        return forwarded.split(",")[-1].strip()
    return request.client.host if request.client else "unknown"


def password_matches(header: str, password: str) -> bool:
    """Check an HTTP Basic header. Any username is accepted."""
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "basic":
        return False
    try:
        supplied = base64.b64decode(value, validate=True).decode("utf-8").partition(":")[2]
    except (binascii.Error, UnicodeDecodeError):
        return False
    return hmac.compare_digest(supplied.encode(), password.encode())


def _error_kind(exc: BaseException) -> str:
    cause = exc.__cause__
    return type(exc).__name__ + (f" ({type(cause).__name__})" if cause else "")


class SlidingWindowRateLimiter:
    """In-memory per-client sliding-window rate limiter (zero PII persistence)."""

    def __init__(self, *, max_requests: int = 15, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: Dict[str, Deque[float]] = defaultdict(deque)

    def is_full(self, client_key: str, *, now: Optional[float] = None) -> bool:
        """True when the client has used up the limit. Does not count as another try."""
        ts = time.monotonic() if now is None else now
        cutoff = ts - self.window_seconds
        return sum(1 for hit in list(self._hits.get(client_key, ())) if hit > cutoff) >= self.max_requests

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
    'general_rule_explanation', and pii_warning is None. The question itself is never kept: the
    key is a keyed hash, and its secret lives only in this process, so nobody can read a question
    back out of the cache or test a guess against it later.
    """

    def __init__(self, *, max_entries: int = 256, ttl_seconds: int = 3600) -> None:
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._store: "OrderedDict[Tuple[str, str], Tuple[float, Dict[str, Any]]]" = OrderedDict()
        self._secret = secrets.token_bytes(32)

    def _normalize_key(self, jurisdiction: str, question: str) -> Tuple[str, str]:
        normalized_q = " ".join(question.strip().lower().split())
        digest = hmac.new(self._secret, normalized_q.encode("utf-8"), hashlib.sha256).hexdigest()
        return (jurisdiction.strip().lower(), digest)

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
            or payload.get("crisis_notice") is not None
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
    feedback: Optional[FeedbackStore] = None,
    password: Optional[str] = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = config or GCPConfig()
    active_pipeline = pipeline or DemistifyPipeline(config=cfg)
    site_password = os.environ.get("SITE_PASSWORD", "") if password is None else password
    if feedback is None:
        bucket = os.environ.get("FEEDBACK_BUCKET", "")
        feedback = FeedbackStore(BucketBackend(bucket) if bucket else MemoryBackend())
    bucket = os.environ.get("FEEDBACK_BUCKET", "")
    tracker = ScenarioTracker(*(
        BucketBackend(bucket, folder) if bucket else MemoryBackend()
        for folder in ("testers", "results")))
    wrong_passwords = SlidingWindowRateLimiter(max_requests=10, window_seconds=300)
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
        response: Response
        header = request.headers.get("authorization", "")
        # The limit comes before the password. Checking the password first would tell someone who
        # is locked out when a guess is right.
        if site_password and wrong_passwords.is_full(client_address(request)):
            response = Response(
                "Too many attempts. Try again in a few minutes.",
                429,
                {"Retry-After": str(wrong_passwords.window_seconds)},
            )
        elif site_password and not password_matches(header, site_password):
            if header:  # only actual guesses count against the limit, not the first visit
                wrong_passwords.allow(client_address(request))
            response = Response(
                "Password required.",
                401,
                {"WWW-Authenticate": 'Basic realm="Demistify", charset="UTF-8"'},
            )
        else:
            response = await call_next(request)
        if site_password:
            response.headers["X-Robots-Tag"] = "noindex, nofollow"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        # Answers are never stored. Everything else is rechecked, so a new page never runs old scripts.
        response.headers["Cache-Control"] = (
            "no-store, max-age=0" if request.url.path.startswith("/v1/ask")
            else response.headers.get("Cache-Control", "no-cache"))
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
        if not limiter.allow(client_address(request)):
            crisis = detect_crisis(payload.question)
            if crisis is not None:  # costs nothing, and nobody in danger should be told to wait
                return JSONResponse(content=active_pipeline.crisis_response(
                    payload.question, crisis, language=payload.language, failed=not crisis.stop))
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
                cached = cache.get(f"{payload.language}:{payload.jurisdiction}", payload.question)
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
                language=payload.language,
            )
            cache.put_if_cacheable(
                f"{payload.language}:{payload.jurisdiction}", payload.question, result
            )
            return JSONResponse(
                content=result,
                headers={"X-Demistify-Cache": "MISS"},
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RetrievalError as exc:
            # Only the kind of error: Google's message can repeat the question
            logger.error("Retrieval failure during /v1/ask: %s", _error_kind(exc))
            raise HTTPException(
                status_code=502,
                detail=(
                    "Demistify couldn't reach the official document search index right now. "
                    "Please try again in a moment."
                ),
            ) from exc
        except SynthesisError as exc:
            logger.error("Synthesis failure during /v1/ask: %s", _error_kind(exc))
            raise HTTPException(
                status_code=502,
                detail=(
                    "Demistify couldn't finish translating the official passages right now. "
                    "Please try again in a moment."
                ),
            ) from exc

    @app.get("/v1/feedback")
    def list_feedback() -> Dict[str, Any]:
        return {"items": feedback.list()}

    # Separate from the question limit, so discussing never blocks asking
    writes = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
    votes = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)

    def _limit(window: SlidingWindowRateLimiter, request: Request) -> None:
        if not window.allow(client_address(request)):
            raise HTTPException(status_code=429, detail="Please wait a minute and try again.")

    def _saved(item_id: str, save: Callable[[], Optional[Dict[str, Any]]]) -> Dict[str, Any]:
        item = None
        if len(item_id) == 32 and item_id.isalnum():
            try:
                item = save()
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
        if item is None:
            raise HTTPException(status_code=404, detail="Feedback not found.")
        return item

    app.state.tracker = tracker

    @app.get("/v1/results")
    def test_results() -> Dict[str, Any]:
        return {"status": tracker.status()}

    @app.post("/v1/results")
    def add_result(payload: ResultRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        try:
            tracker.record(code=payload.code, scenario=payload.scenario,
                           verdict=payload.verdict, note=payload.note)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"status": tracker.status()}

    @app.post("/v1/feedback")
    def add_feedback(payload: FeedbackRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        try:
            return feedback.add(kind=payload.kind, name=payload.name, text=payload.text)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/v1/feedback/{item_id}")
    def edit_feedback(item_id: str, payload: FeedbackRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        return _saved(item_id, lambda: feedback.edit(
            item_id, kind=payload.kind, name=payload.name, text=payload.text))

    @app.post("/v1/feedback/{item_id}/replies")
    def reply_feedback(item_id: str, payload: ReplyRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        return _saved(item_id, lambda: feedback.reply(item_id, name=payload.name, text=payload.text))

    @app.post("/v1/feedback/{item_id}/vote")
    def vote_feedback(item_id: str, payload: VoteRequest, request: Request) -> Dict[str, Any]:
        _limit(votes, request)
        return _saved(item_id, lambda: feedback.vote(
            item_id, voter=payload.voter, value=payload.value, reply_id=payload.reply_id))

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
