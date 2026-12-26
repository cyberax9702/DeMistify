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
import threading
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from demistify.config import GCPConfig
from demistify.guardrails.crisis import detect_crisis
from demistify.feedback import BucketBackend, FeedbackStore, MemoryBackend
from demistify.limits import (
    DailyCalls,
    DailyLimitReached,
    DistinctPerDay,
    SlidingWindowRateLimiter,
    network,
    on_paid_call,
)
from demistify.testing import ScenarioTracker
from demistify.rag.pipeline import DemistifyPipeline
from demistify.rag.retriever import DEFAULT_MANIFEST_PATH, RetrievalError
from demistify.rag.synthesizer import SynthesisError

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PUBLIC_DIR = PROJECT_ROOT / "public"


class Body(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def _only_real_characters(cls, value: Any) -> Any:
        """Half an emoji, cut by a phone keyboard, can't be hashed or sent on."""
        return value.encode("utf-8", "ignore").decode() if isinstance(value, str) else value


class AskRequest(Body):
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


class Author(Body):
    """Who is asking to change a post: the browser that wrote it, or the site owner's code."""

    author: str = Field(default="", max_length=32, pattern=r"^([a-f0-9]{32})?$")  # kept in the browser
    code: str = Field(default="", max_length=40)


class FeedbackRequest(Author):
    kind: Literal["comment", "feature"] = "comment"
    name: str = Field(default="", max_length=40)
    text: str = Field(..., min_length=1, max_length=2000)


class ResultRequest(Body):
    code: str = Field(..., min_length=1, max_length=40)
    scenario: str = Field(..., max_length=8)
    verdict: Literal["pass", "fail"]
    note: str = Field(default="", max_length=500)


class RemoveRequest(Author):
    reply_id: str = Field(default="", max_length=32)


class ReplyRequest(Author):
    name: str = Field(default="", max_length=40)
    text: str = Field(..., min_length=1, max_length=2000)


class VoteRequest(Body):
    voter: str = Field(..., pattern=r"^[a-f0-9]{32}$")  # random code kept in the browser
    value: Literal[-1, 0, 1]
    reply_id: str = Field(default="", max_length=32)


def client_address(request: Request) -> str:
    """The caller's address, for the limits. Cloud Run appends it to X-Forwarded-For."""
    forwarded = request.headers.getlist("x-forwarded-for")
    if forwarded and os.environ.get("K_SERVICE"):
        return network(forwarded[-1].split(",")[-1].strip())
    return network(request.client.host) if request.client else "unknown"


def _switched_on(name: str) -> bool:
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _refuse_to_run_open(password: str, public: bool) -> None:
    """A server on the internet with no password must be meant that way.

    Before, a deploy that forgot the password opened the site to everyone without a word.
    """
    online = bool(os.environ.get("K_SERVICE")) or os.environ.get("APP_ENV", "").strip().lower() == "production"
    if online and not password and not public:
        raise RuntimeError(
            "SITE_PASSWORD is not set, so this site would be open to everyone. Set it, or set "
            "SITE_PUBLIC=true if the site is meant to be public."
        )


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


def _load_sources_summary(
    manifest_path: Path = DEFAULT_MANIFEST_PATH, *, editions: Sequence[Dict[str, Any]] = ()
) -> Dict[str, Any]:
    """What the site searches. editions: the federal tax guides by year, when those are the ones in use.

    An optional page may not have been loaded, so it isn't listed as one that is searched.
    """
    if not manifest_path.exists():
        return {"collections": []}
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))

        def documents(collection: Dict[str, Any]) -> List[Dict[str, Any]]:
            if collection.get("prefix") == "tax-fed/" and editions:
                return [
                    {"filename": e["path"], "title": e["title"], "source_url": e["official_url"]} for e in editions
                ]
            return [d for d in collection.get("documents", []) if not d.get("optional")]

        return {
            "collections": [
                {
                    "prefix": c.get("prefix"),
                    "jurisdiction": c.get("jurisdiction"),
                    "agency": c.get("agency"),
                    "status": c.get("status"),
                    "document_count": len(documents(c)),
                    "documents": documents(c),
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
        self._lock = threading.Lock()

    def _normalize_key(self, jurisdiction: str, question: str) -> Tuple[str, str]:
        normalized_q = " ".join(question.strip().lower().split())
        digest = hmac.new(self._secret, normalized_q.encode("utf-8"), hashlib.sha256).hexdigest()
        return (jurisdiction.strip().lower(), digest)

    def get(
        self, jurisdiction: str, question: str, *, now: Optional[float] = None
    ) -> Optional[Dict[str, Any]]:
        ts = time.monotonic() if now is None else now
        key = self._normalize_key(jurisdiction, question)
        with self._lock:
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
    tester_tabs: Optional[bool] = None,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    cfg = config or GCPConfig()
    site_password = os.environ.get("SITE_PASSWORD", "") if password is None else password
    public = _switched_on("SITE_PUBLIC")
    _refuse_to_run_open(site_password, public)
    # Feedback and test scenarios are for invited testers, so a public site goes without them
    if tester_tabs is None:
        tester_tabs = bool(site_password) or not public or _switched_on("SHOW_TESTER_TABS")
    bucket = os.environ.get("FEEDBACK_BUCKET", "")
    active_pipeline = pipeline or DemistifyPipeline(
        config=cfg,
        daily_calls=DailyCalls(
            int(os.environ.get("DAILY_SEARCH_LIMIT") or "1000"),
            BucketBackend(bucket, "usage", quick=True) if bucket else MemoryBackend(),
        ),
    )
    if feedback is None:
        feedback = FeedbackStore(BucketBackend(bucket) if bucket else MemoryBackend())
    tracker = ScenarioTracker(*(
        BucketBackend(bucket, folder) if bucket else MemoryBackend()
        for folder in ("testers", "results")))
    # Codes are 40 random bits, so this only has to make guessing hopeless
    wrong_codes = SlidingWindowRateLimiter(max_requests=30, window_seconds=300)
    wrong_passwords = SlidingWindowRateLimiter(max_requests=10, window_seconds=300)
    limit_per_min = int(os.environ.get("RATE_LIMIT_PER_MINUTE", "15"))
    limiter = rate_limiter or SlidingWindowRateLimiter(
        max_requests=limit_per_min, window_seconds=60
    )
    # Counts paid calls, not questions, so nobody can use up the site's day with costly questions
    per_day = SlidingWindowRateLimiter(
        max_requests=int(os.environ.get("DAILY_SEARCHES_PER_VISITOR") or "60"), window_seconds=86_400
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
        return _load_sources_summary(manifest_path, editions=active_pipeline.federal_editions())

    @app.post("/v1/ask")
    def ask_question(payload: AskRequest, request: Request) -> JSONResponse:
        def limited(status_code: int, detail: str) -> JSONResponse:
            crisis = detect_crisis(payload.question)
            if crisis is not None:  # costs nothing, and nobody in danger should be told to wait
                return JSONResponse(content=active_pipeline.crisis_response(
                    payload.question, crisis, language=payload.language, failed=not crisis.stop))
            raise HTTPException(status_code=status_code, detail=detail)

        visitor = client_address(request)
        if not limiter.allow(visitor):
            return limited(429, (
                "You've reached the temporary rate limit for this free public service. "
                "Please wait a minute and try again."
            ))

        try:
            # Serve repeat general-rule questions at $0 marginal cloud cost
            if payload.pii_mode == "block":
                cached = cache.get(f"{payload.language}:{payload.jurisdiction}", payload.question)
                if cached is not None:
                    return JSONResponse(
                        content=cached,
                        headers={"X-Demistify-Cache": "HIT"},
                    )

            if per_day.is_full(visitor):
                return limited(429, (
                    "You've reached today's limit for this free public service. Please try again tomorrow. "
                    "For help today, call 211."
                ))

            # Privacy guarantee: never log payload.question
            on_paid_call.set(lambda: per_day.allow(visitor))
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
        except HTTPException:
            raise
        except DailyLimitReached:
            logger.error("Daily search limit reached")
            return limited(503, (
                "This free service has answered as many questions as it can today. Please try again tomorrow. "
                "For help today, call 211."
            ))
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
        except Exception as exc:  # noqa: BLE001 - a crash must still give the page a plain sentence
            logger.error("Unexpected failure during /v1/ask: %s", _error_kind(exc))
            raise HTTPException(
                status_code=500, detail="Something went wrong looking up the official rules."
            ) from exc

    def for_testers() -> None:
        if not tester_tabs:
            raise HTTPException(status_code=404, detail="Not found.")

    testers_only = [Depends(for_testers)]

    @app.get("/v1/feedback", dependencies=testers_only)
    def list_feedback(request: Request) -> Dict[str, Any]:
        # The page shows the owner Edit and Remove on every post, and other testers only on their own
        code = request.headers.get("x-tester-code", "")[:40]
        return {"items": feedback.list(), "owner": _is_owner(code, request)}

    # Separate from the question limit, so discussing never blocks asking
    writes = SlidingWindowRateLimiter(max_requests=20, window_seconds=60)
    votes = SlidingWindowRateLimiter(max_requests=60, window_seconds=60)
    # A few browsers can share one address. A script inventing a new voter each time can't.
    voters = DistinctPerDay(3)

    def _is_owner(code: str, request: Request) -> bool:
        """True for the site owner's code, made with add_tester.py --admin."""
        if not code.strip() or wrong_codes.is_full(client_address(request)):
            return False
        person = tracker.tester(code)
        if person is None:
            wrong_codes.allow(client_address(request))
        return bool(person and person.get("admin"))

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
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        if item is None:
            raise HTTPException(status_code=404, detail="Feedback not found.")
        return item

    app.state.tracker = tracker

    @app.get("/v1/results", dependencies=testers_only)
    def test_results() -> Dict[str, Any]:
        return {"status": tracker.status()}

    @app.post("/v1/results", dependencies=testers_only)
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

    @app.post("/v1/feedback", dependencies=testers_only)
    def add_feedback(payload: FeedbackRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        try:
            return feedback.add(
                kind=payload.kind, name=payload.name, text=payload.text, author=payload.author)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.put("/v1/feedback/{item_id}", dependencies=testers_only)
    def edit_feedback(item_id: str, payload: FeedbackRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        return _saved(item_id, lambda: feedback.edit(
            item_id, kind=payload.kind, name=payload.name, text=payload.text,
            author=payload.author, owner=_is_owner(payload.code, request)))

    @app.post("/v1/feedback/{item_id}/replies", dependencies=testers_only)
    def reply_feedback(item_id: str, payload: ReplyRequest, request: Request) -> Dict[str, Any]:
        _limit(writes, request)
        return _saved(item_id, lambda: feedback.reply(
            item_id, name=payload.name, text=payload.text, author=payload.author))

    # A POST, because some networks drop the body of a DELETE and the author code is in it
    @app.post("/v1/feedback/{item_id}/remove", dependencies=testers_only)
    def remove_feedback(item_id: str, payload: RemoveRequest, request: Request) -> Dict[str, Any]:
        """Remove a post or a reply for good, earlier versions included."""
        _limit(writes, request)
        return _saved(item_id, lambda: feedback.remove(
            item_id, reply_id=payload.reply_id, author=payload.author,
            owner=_is_owner(payload.code, request)))

    @app.post("/v1/feedback/{item_id}/vote", dependencies=testers_only)
    def vote_feedback(item_id: str, payload: VoteRequest, request: Request) -> Dict[str, Any]:
        _limit(votes, request)
        if not voters.allow(client_address(request), payload.voter):
            raise HTTPException(status_code=429, detail="Too many different voters from one place today.")
        return _saved(item_id, lambda: feedback.vote(
            item_id, voter=payload.voter, value=payload.value, reply_id=payload.reply_id))

    if public_dir.exists():
        assets_dir = public_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/", include_in_schema=False)
        def serve_index() -> Response:
            index_file = public_dir / "index.html"
            if not index_file.exists():
                raise HTTPException(status_code=404, detail="Frontend not built yet.")
            if tester_tabs:
                return FileResponse(str(index_file))
            page = index_file.read_text(encoding="utf-8")
            return HTMLResponse(page.replace("<html ", '<html data-tester-tabs="off" ', 1))

    return app


app = create_app()
