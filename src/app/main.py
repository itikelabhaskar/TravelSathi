"""HTTP API and pages. Only app/embedder.py talks to the model; user text is masked before it is stored or embedded."""

import hashlib
import json
import logging
import threading
import time
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Literal

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StrictBool, field_validator
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.gzip import GZipMiddleware

from app.config import MAX_TEXT, Settings, load_settings
from app.content import PASSAGE_KEYS, Content, load_content
from app.embedder import REVISION, Embedder, EmbedderError, make_embedder
from app.matching import CARD_INSTRUCTION, Matcher
from app.privacy import mask
from app.loop import NotReporter, WrongState
from app.ops import JobClosed, UnknownStaff
from app.rules import check
from app.search import LIKELY_SHARE, rank
from app.store import Store

log = logging.getLogger("travelsathi")
STATIC = Path(__file__).parent / "static"
CSP = "default-src 'self'; frame-ancestors 'self'"
RETRY_AFTER = 5.0   # seconds to wait after a failed matcher build
MODEL_DOWN = "The model is not available right now. Choose a card yourself or try again."


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TextIn(Strict):
    text: str

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        if len(value) > MAX_TEXT:
            raise ValueError("too long")
        if not value.strip():
            raise ValueError("blank")
        return value


class SuggestIn(TextIn):
    trip_id: str
    unit: str


class ReportIn(Strict):
    trip_id: str
    unit: str
    text: str
    lang: str
    reporter_id: str = Field(min_length=1, max_length=64)
    card_id: str | None
    urgent: bool
    client_id: str | None = Field(default=None, max_length=64)
    age_s: float | None = Field(default=None, ge=0, le=86400)

    @field_validator("text")
    @classmethod
    def _text(cls, value: str) -> str:
        if len(value) > MAX_TEXT:
            raise ValueError("too long")
        return value if value.strip() else ""   # blank is a "Me too" tap; the store decides if it is allowed


class ConfirmIn(Strict):
    reporter_id: str = Field(min_length=1, max_length=64)
    fixed: StrictBool


class StatusIn(Strict):
    status: Literal["accepted", "fixed"]


class AssignIn(Strict):
    staff_id: str = Field(min_length=1, max_length=64)


class SearchIn(TextIn):
    pass


class RuleSearchIn(TextIn):
    mode: Literal["rail", "air"]


class RuleCheckIn(Strict):
    rule_id: str
    facts: dict[str, Any]


FIELDS = {name for m in (SuggestIn, ReportIn, StatusIn, AssignIn, ConfirmIn, RuleSearchIn, RuleCheckIn) for name in m.model_fields}


def _fail(status: int, detail: str) -> HTTPException:
    return HTTPException(status_code=status, detail=detail)


def _rounded(score: float) -> float:
    return round(float(score), 4)


def _clean(text: str) -> str:
    """Mask, then keep within the limit (a mask tag can be longer than what it hides)."""
    return mask(text)[:MAX_TEXT]


def public_content(content: Content) -> dict:
    cards = [{k: c[k] for k in ("id", "mode", "label", "urgent", "desk", "due_min") if k in c} for c in content.cards.values()]
    keys = ("id", "mode", "title", "source", "clause", "checkable", "facts")
    rules = [{k: r[k] for k in keys} for r in content.rules.values()]
    return {"languages": content.languages, "strings": content.strings, "trips": content.trips, "cards": cards,
            "desks": content.desks, "facts": content.facts, "rules": rules,
            "passages": [{k: p[k] for k in PASSAGE_KEYS} for p in content.passages.values()]}


# Demo frames run the same matching and issue logic in a separate, ephemeral queue.
# ContextVar follows the request into FastAPI's worker thread.
_story_request: ContextVar[bool] = ContextVar("story_request", default=False)


class Service:
    """Holds the shared objects and the logic behind the routes."""

    def __init__(self, settings: Settings, embedder: Embedder, store: Store, content: Content):
        self.settings, self.embedder, self._store, self.content = settings, embedder, store, content
        self._story = Store(":memory:", content)
        self._matcher: Matcher | None = None
        self._lock = threading.Lock()
        self._clock = time.monotonic
        self._failed_at: float | None = None
        self.matcher()

    @property
    def store(self) -> Store:
        return self._story if _story_request.get() else self._store

    def reset_story(self) -> None:
        self._story.reset()

    def matcher(self) -> Matcher | None:
        with self._lock:
            if self._matcher is None and not self._cooling():
                try:
                    self._matcher = Matcher(self.embedder, self.content)
                except Exception as exc:  # the server must still start; log the type only
                    self._failed_at = self._clock()
                    log.warning("matcher not built: %s", type(exc).__name__)
            return self._matcher

    def _cooling(self) -> bool:
        return self._failed_at is not None and self._clock() - self._failed_at < RETRY_AFTER

    def need_matcher(self) -> Matcher:
        matcher = self.matcher()
        if matcher is None:
            raise _fail(503, MODEL_DOWN)
        return matcher

    def trip(self, trip_id: str, unit: str) -> dict:
        trip = self.content.trips.get(trip_id)
        if trip is None or unit not in trip["units"]:
            raise _fail(422, "unknown trip or unit")
        return trip

    def card(self, card_id: str | None, mode: str) -> dict | None:
        if card_id is None:
            return None
        card = self.content.cards.get(card_id)
        if card is None or card["mode"] != mode:
            raise _fail(422, "unknown card for this trip")
        return card

    def suggest(self, body: SuggestIn) -> dict:
        trip = self.trip(body.trip_id, body.unit)
        text = _clean(body.text)
        try:
            found = self.need_matcher().suggest(text, trip["mode"])
        except EmbedderError:
            raise _fail(503, MODEL_DOWN)
        return {"text": text, "sure": found.sure, "ask_urgent": found.ask_urgent,
                "suggestions": [{"card_id": s.id, "score": _rounded(s.score)} for s in found.top[:2]]}

    def embed_report(self, text: str) -> np.ndarray | None:
        try:
            return self.embedder.embed([text], CARD_INSTRUCTION, "report")[0]
        except EmbedderError:
            return None

    def report(self, body: ReportIn) -> dict:
        trip = self.trip(body.trip_id, body.unit)
        if body.lang not in self.content.languages:
            raise _fail(422, "unknown language")
        card = self.card(body.card_id, trip["mode"])
        urgent = body.urgent or bool(card and card["urgent"])
        text = _clean(body.text)
        if body.client_id and (first := self.store.by_client_id(body.client_id)):
            return {**first, "rule_ids": [] if urgent or card is None else list(card.get("rules", []))}
        vector = None if urgent or not text else self.embed_report(text)
        try:
            saved = self.store.add_report(
                trip_id=body.trip_id, unit=body.unit, text=text, lang=body.lang, reporter_id=body.reporter_id,
                card_id=body.card_id, urgent=urgent, vector=vector, client_id=body.client_id,
                age_s=body.age_s or 0)
        except ValueError:
            raise _fail(422, "the report was not accepted")
        rule_ids = [] if urgent or card is None else list(card.get("rules", []))
        return {**saved, "rule_ids": rule_ids}

    def confirm(self, job_id: int, body: ConfirmIn) -> dict:
        try:
            return self.store.confirm(job_id, body.reporter_id, body.fixed)
        except KeyError:
            raise _fail(404, "unknown job")
        except NotReporter:
            raise _fail(403, "only passengers who reported this job can answer")
        except WrongState:
            raise _fail(409, "staff have not said it is fixed yet")

    def coach(self, trip_id: str, unit: str) -> dict:
        self.trip(trip_id, unit)
        return {"jobs": self.store.coach(trip_id, unit)}

    def search(self, body: SearchIn) -> dict:
        text = _clean(body.text)
        try:
            query = self.embedder.embed([text], CARD_INSTRUCTION, "staff search")[0]
        except EmbedderError:
            raise _fail(503, MODEL_DOWN)
        matcher = self._matcher   # labels only: a search must not start a model build
        likely = {s.id for mode in ("rail", "air") for s in matcher.score_cards(query, mode) if s.score >= LIKELY_SHARE} if matcher else set()
        return {"matches": rank(query, text, self.store.recent_reports(), likely)}

    def why(self, job_id: int) -> dict:
        try:
            job = self.store.job(job_id)
        except KeyError:
            raise _fail(404, "unknown job")
        stored = self.store.vectors(job["trip_id"], job["unit"])
        mine = {v["report_id"]: v["vector"] for v in stored if v["job_id"] == job_id}
        mode = self.content.trips[job["trip_id"]]["mode"]
        matcher = self._matcher   # a read must not start a model build
        reports = [{"id": r["id"], "text": r["text"], "lang": r["lang"],
                    "scores": self._scores(matcher, mine.get(r["id"]), mode)} for r in job["reports"]]
        others = [v for v in stored if v["job_id"] != job_id]
        return {"reports": reports, "nearest_other": self._nearest(list(mine.values()), others)}

    @staticmethod
    def _scores(matcher: Matcher | None, vector: np.ndarray | None, mode: str) -> list[dict]:
        if matcher is None or vector is None:
            return []
        return [{"card_id": s.id, "score": _rounded(s.score)} for s in matcher.score_cards(vector, mode)[:3]]

    @staticmethod
    def _nearest(mine: list[np.ndarray], others: list[dict]) -> dict | None:
        if not mine or not others:
            return None
        sims = np.stack([o["vector"] for o in others]) @ np.stack(mine).T
        best = others[int(sims.max(axis=1).argmax())]
        return {"text": best["text"], "lang": best["lang"], "job_id": best["job_id"],
                "card_id": best["card_id"], "similarity": _rounded(sims.max())}

    def rules_search(self, body: RuleSearchIn) -> dict:
        try:
            found = self.need_matcher().search_rights(_clean(body.text), body.mode)
        except EmbedderError:
            raise _fail(503, MODEL_DOWN)
        return {"found": bool(found.rules or found.passages),
                "matches": [{"rule_id": s.id, "score": _rounded(s.score)} for s in found.rules],
                "passages": [{"id": s.id, "score": _rounded(s.score)} for s in found.passages]}

    def rules_check(self, body: RuleCheckIn) -> dict:
        if body.rule_id not in self.content.rules:
            raise _fail(422, "unknown rule")
        try:
            result = check(body.rule_id, body.facts)
        except ValueError:
            raise _fail(422, "a fact has the wrong value")
        steps_text = {s: self.content.steps[s] for s in result["steps"]}
        return {**result, "steps_text": steps_text}

    def health(self) -> dict:
        ready = self._matcher is not None and getattr(self.embedder, "available", True)
        return {"status": "ok" if ready else "degraded", "backend": self.settings.backend,
                "model": "param2-embedding", "revision": REVISION if self.settings.backend == "local" else None,
                "calls": getattr(self.embedder, "calls", 0), "texts": getattr(self.embedder, "texts", 0)}


def _etag_match(header: str | None, etag: str) -> bool:
    """If-None-Match can be a list, and a weak tag (W/"x") matches the strong one."""
    if not header:
        return False
    tags = [t.strip() for t in header.split(",")]
    return "*" in tags or any(t.removeprefix("W/") == etag for t in tags)


def _page(request: Request, name: str, extra: dict[str, str] | None = None) -> Response:
    path = STATIC / name
    info = path.stat()
    etag = f'"{info.st_mtime_ns:x}-{info.st_size:x}"'
    headers = {"ETag": etag, **(extra or {})}
    if _etag_match(request.headers.get("if-none-match"), etag):
        return Response(status_code=304, headers=headers)
    return FileResponse(path, headers=headers)


def _page_route(name: str, extra: dict[str, str] | None = None):
    def route(request: Request) -> Response:
        return _page(request, name, extra)

    return route


def _invalid(exc: RequestValidationError) -> str:
    names = {str(e["loc"][-1]) for e in exc.errors() if e["loc"] and str(e["loc"][-1]) in FIELDS}
    return "invalid request: " + ", ".join(sorted(names)) if names else "invalid request"


def create_app(settings: Settings | None = None, embedder: Embedder | None = None, store: Store | None = None) -> FastAPI:
    settings = settings or load_settings()
    content = load_content()
    embedder = embedder or make_embedder(settings)
    store = store or Store(settings.db_path, content)
    service = Service(settings, embedder, store, content)
    app = FastAPI(title="TravelSathi", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store
    app.state.service = service
    app.add_middleware(GZipMiddleware, minimum_size=500)
    _add_errors(app)
    _add_headers(app)
    _add_routes(app, service)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


def _add_errors(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    def validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": _invalid(exc)}, status_code=422)

    @app.exception_handler(StarletteHTTPException)
    def http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        return JSONResponse({"detail": str(exc.detail)}, status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(Exception)
    def unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.error("unhandled %s", type(exc).__name__)
        return JSONResponse({"detail": "something went wrong"}, status_code=500)


def _add_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def headers(request: Request, call_next):
        token = _story_request.set(request.headers.get("X-TravelSathi-Demo") == "1")
        try:
            response = await call_next(request)
        finally:
            _story_request.reset(token)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        if "cache-control" not in response.headers:
            response.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api/") else "no-cache"
        return response


def _add_routes(app: FastAPI, service: Service) -> None:
    body = json.dumps(public_content(service.content), ensure_ascii=False).encode()
    etag = '"' + hashlib.sha1(body).hexdigest()[:20] + '"'

    @app.get("/api/health")
    def health() -> dict:
        return service.health()

    @app.get("/api/content")
    def content(request: Request) -> Response:
        headers = {"ETag": etag, "Cache-Control": "no-cache"}
        if _etag_match(request.headers.get("if-none-match"), etag):
            return Response(status_code=304, headers=headers)
        return Response(body, media_type="application/json", headers=headers)

    @app.post("/api/suggest")
    def suggest(req: SuggestIn) -> dict:
        return service.suggest(req)

    @app.post("/api/reports")
    def reports(req: ReportIn) -> dict:
        return service.report(req)

    @app.get("/api/coach")
    def coach(trip_id: str, unit: str) -> dict:
        return service.coach(trip_id, unit)

    @app.get("/api/updates")
    def updates(reporter_id: str = Query(min_length=1, max_length=64)) -> dict:
        return {"jobs": service.store.updates(reporter_id)}

    @app.post("/api/jobs/search")
    def search(req: SearchIn) -> dict:
        return service.search(req)

    @app.post("/api/jobs/{job_id}/confirm")
    def confirm(job_id: int, req: ConfirmIn) -> dict:
        return service.confirm(job_id, req)

    @app.get("/api/jobs")
    def jobs() -> dict:
        return {"jobs": service.store.jobs()}

    @app.post("/api/jobs/{job_id}/status")
    def status(job_id: int, req: StatusIn) -> dict:
        try:
            return service.store.set_status(job_id, req.status)
        except KeyError:
            raise _fail(404, "unknown job")
        except ValueError:
            raise _fail(409, "a fixed job cannot change")

    @app.post("/api/jobs/{job_id}/assign")
    def assign(job_id: int, req: AssignIn) -> dict:
        try:
            return service.store.assign(job_id, req.staff_id)
        except KeyError:
            raise _fail(404, "unknown job")
        except UnknownStaff:
            raise _fail(400, "unknown staff")
        except JobClosed:
            raise _fail(409, "the job is closed")

    @app.post("/api/jobs/{job_id}/escalate")
    def escalate(job_id: int) -> dict:
        try:
            return service.store.escalate(job_id)
        except KeyError:
            raise _fail(404, "unknown job")
        except JobClosed:
            raise _fail(409, "the job is closed")

    @app.get("/api/staff")
    def staff() -> dict:
        return {"staff": service.store.staff()}

    @app.get("/api/control")
    def control(trip_id: str) -> dict:
        if trip_id not in service.content.trips:
            raise _fail(404, "unknown trip")
        return service.store.control(trip_id)

    @app.get("/api/analytics")
    def analytics() -> dict:
        return service.store.analytics()

    @app.get("/api/jobs/{job_id}/why")
    def why(job_id: int) -> dict:
        return service.why(job_id)

    @app.post("/api/rules/search")
    def rules_search(req: RuleSearchIn) -> dict:
        return service.rules_search(req)

    @app.post("/api/rules/check")
    def rules_check(req: RuleCheckIn) -> dict:
        return service.rules_check(req)

    @app.post("/api/demo/reset")
    def reset() -> dict:
        service.reset_story()
        return {"ok": True}

    @app.get("/staff", include_in_schema=False)
    def staff_redirect() -> RedirectResponse:
        return RedirectResponse("/rail/queue", status_code=302)

    for path, name in (("/", "index.html"), ("/demo", "demo.html"), ("/welcome", "welcome.html"),
                       ("/rail", "desk.html"), ("/rail/queue", "desk.html"), ("/rail/analytics", "desk.html"),
                       ("/rail/crew", "crew.html")):
        app.add_api_route(path, _page_route(name), methods=["GET"], include_in_schema=False)
    # The worker must sit at the root to control "/", and must never be served from a stale cache.
    app.add_api_route("/sw.js", _page_route("sw.js", {"Cache-Control": "no-cache"}), methods=["GET"], include_in_schema=False)
    app.add_api_route("/manifest.webmanifest", _page_route("manifest.webmanifest", {"Content-Type": "application/manifest+json"}),
                      methods=["GET"], include_in_schema=False)
