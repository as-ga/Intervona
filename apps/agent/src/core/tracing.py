"""Local JSONL tracing for agent work."""

from __future__ import annotations

import contextlib
import json
import os
import threading
import time
import uuid
from collections.abc import Iterator
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .logging import get_logger

log = get_logger(__name__)


_write_lock = threading.Lock()


def _env_flag(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() not in {"0", "false", "no", "off", ""}


def is_enabled() -> bool:
    return _env_flag("TRACE_ENABLED", True)


def trace_dir() -> Path:
    return Path(os.environ.get("TRACE_DIR") or ".intervona/traces")


def _include_prompts() -> bool:
    return _env_flag("TRACE_INCLUDE_PROMPTS", False)


@dataclass
class _TraceInfo:
    trace_id: str
    name: str
    session_id: str | None
    start_ts: str
    start_perf: float


@dataclass
class _SpanInfo:
    span_id: str
    trace_id: str
    parent_id: str | None
    name: str
    start_perf: float


_current_trace: ContextVar[_TraceInfo |
                           None] = ContextVar("di_trace", default=None)
_span_stack: ContextVar[tuple[_SpanInfo, ...]
                        ] = ContextVar("di_spans", default=())


def _utc_now() -> str:
    return datetime.now(UTC).isoformat()


def _new_trace_id() -> str:
    return "tr_" + uuid.uuid4().hex[:12]


def _new_span_id() -> str:
    return "sp_" + uuid.uuid4().hex[:8]


def _trace_path(trace_id: str, *, directory: Path | None = None) -> Path:
    return (directory or trace_dir()) / f"{trace_id}.jsonl"


def _append_event(event: dict[str, Any], *, directory: Path | None = None) -> None:
    """Append one event line; creates the dir on first write. Never raises."""
    try:
        d = directory or trace_dir()
        d.mkdir(parents=True, exist_ok=True)
        line = json.dumps(event, default=str)
        with _write_lock, open(d / f"{event['trace_id']}.jsonl", "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception as exc:  # noqa: BLE001 - tracing must never break a run
        log.debug("tracing write failed (%s)", exc)


@contextlib.contextmanager
def start_trace(
    name: str, *, session_id: str | None = None, metadata: dict[str, Any] | None = None
) -> Iterator[str]:
    """Open a trace, reusing an active trace for nested work."""
    if not is_enabled():
        yield "tr_disabled"
        return
    outer = _current_trace.get()
    if outer is not None:
        # Nested traces reuse the outer trace.
        yield outer.trace_id
        return
    trace_id = _new_trace_id()
    info = _TraceInfo(
        trace_id=trace_id,
        name=name,
        session_id=session_id,
        start_ts=_utc_now(),
        start_perf=time.perf_counter(),
    )
    token = _current_trace.set(info)
    _append_event(
        {
            "type": "trace_start",
            "trace_id": trace_id,
            "name": name,
            "session_id": session_id,
            "ts": info.start_ts,
            "metadata": metadata or {},
        }
    )
    status, error = "ok", None
    try:
        yield trace_id
    except Exception as exc:
        status, error = "error", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        duration_ms = (time.perf_counter() - info.start_perf) * 1000
        _append_event(
            {
                "type": "trace_end",
                "trace_id": trace_id,
                "name": name,
                "session_id": session_id,
                "ts": _utc_now(),
                "duration_ms": round(duration_ms, 1),
                "status": status,
                **({"error": error[:500]} if error else {}),
            }
        )
        try:
            _current_trace.reset(token)
        except ValueError:
            # LiveKit may close a trace from another task, where its ContextVar token cannot reset.
            if _current_trace.get() is info:
                _current_trace.set(outer)


@contextlib.contextmanager
def start_span(name: str, **attrs: Any) -> Iterator[str]:
    """Open a span, creating a trace if necessary."""
    if not is_enabled():
        yield "sp_disabled"
        return
    if _current_trace.get() is None:
        with start_trace("auto"), start_span(name, **attrs) as span_id:
            yield span_id
        return
    trace = _current_trace.get()
    assert trace is not None
    stack = _span_stack.get()
    parent_id = stack[-1].span_id if stack else None
    span_id = _new_span_id()
    info = _SpanInfo(
        span_id=span_id,
        trace_id=trace.trace_id,
        parent_id=parent_id,
        name=name,
        start_perf=time.perf_counter(),
    )
    token = _span_stack.set(stack + (info,))
    _append_event(
        {
            "type": "span_start",
            "trace_id": trace.trace_id,
            "span_id": span_id,
            "parent_id": parent_id,
            "name": name,
            "ts": _utc_now(),
            "attrs": attrs,
        }
    )
    status, error = "ok", None
    try:
        yield span_id
    except Exception as exc:
        status, error = "error", f"{type(exc).__name__}: {exc}"
        raise
    finally:
        duration_ms = (time.perf_counter() - info.start_perf) * 1000
        _append_event(
            {
                "type": "span_end",
                "trace_id": trace.trace_id,
                "span_id": span_id,
                "name": name,
                "ts": _utc_now(),
                "duration_ms": round(duration_ms, 1),
                "status": status,
                **({"error": error[:500]} if error else {}),
            }
        )
        _span_stack.reset(token)


def add_event(name: str, attrs: dict[str, Any] | None = None) -> None:
    """Record a point-in-time event on the current span/trace (no-op offline)."""
    if not is_enabled():
        return
    trace = _current_trace.get()
    if trace is None:
        return
    stack = _span_stack.get()
    try:
        _append_event(
            {
                "type": "event",
                "trace_id": trace.trace_id,
                "span_id": stack[-1].span_id if stack else None,
                "name": name,
                "ts": _utc_now(),
                "attrs": attrs or {},
            }
        )
    except Exception:  # noqa: BLE001, S110 - tracing never raises
        pass


def record_llm_call(
    *,
    provider: str,
    model: str,
    method: str,
    schema: str = "",
    prompt_chars: int = 0,
    latency_ms: float = 0.0,
    ok: bool = True,
    error: str | None = None,
    prompt_preview: str = "",
) -> None:
    """Record one LLM completion (lengths always; prompt text only when opted in)."""
    if not is_enabled():
        return
    trace = _current_trace.get()
    if trace is None:
        return
    stack = _span_stack.get()
    try:
        event: dict[str, Any] = {
            "type": "llm_call",
            "trace_id": trace.trace_id,
            "span_id": stack[-1].span_id if stack else None,
            "ts": _utc_now(),
            "provider": provider,
            "model": model,
            "method": method,
            "schema": schema,
            "prompt_chars": prompt_chars,
            "latency_ms": round(latency_ms, 1),
            "ok": ok,
        }
        if error:
            event["error"] = error[:500]
        if prompt_preview and _include_prompts():
            event["prompt_preview"] = prompt_preview[:500]
        _append_event(event)
    except Exception:  # noqa: BLE001, S110 - tracing never raises
        pass


class TracedLLM:
    """Record model timing and outcomes without logging prompts by default."""

    def __init__(self, inner: Any, *, provider: str = "") -> None:
        self._inner = inner
        self._provider = provider or type(
            inner).__name__.replace("LLM", "").lower() or "mock"
        self._model = getattr(inner, "_model", "") or ""

    def __getattr__(self, item: str) -> Any:
        return getattr(self._inner, item)

    async def complete_text(self, *, system: str, user: str) -> str:
        t0 = time.perf_counter()
        with start_span("llm.complete_text", provider=self._provider, model=self._model):
            try:
                result = await self._inner.complete_text(system=system, user=user)
            except Exception as exc:
                record_llm_call(
                    provider=self._provider,
                    model=self._model,
                    method="complete_text",
                    prompt_chars=len(system) + len(user),
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    ok=False,
                    error=f"{type(exc).__name__}: {exc}",
                    prompt_preview=f"{system}\n{user}",
                )
                raise
            record_llm_call(
                provider=self._provider,
                model=self._model,
                method="complete_text",
                prompt_chars=len(system) + len(user),
                latency_ms=(time.perf_counter() - t0) * 1000,
                ok=True,
                prompt_preview=f"{system}\n{user}",
            )
            return result

    async def complete_json(self, *, system: str, user: str, schema: type) -> Any:
        schema_name = getattr(schema, "__name__", str(schema))
        t0 = time.perf_counter()
        with start_span(
            "llm.complete_json",
            provider=self._provider,
            model=self._model,
            schema=schema_name,
        ):
            try:
                result = await self._inner.complete_json(system=system, user=user, schema=schema)
            except Exception as exc:
                record_llm_call(
                    provider=self._provider,
                    model=self._model,
                    method="complete_json",
                    schema=schema_name,
                    prompt_chars=len(system) + len(user),
                    latency_ms=(time.perf_counter() - t0) * 1000,
                    ok=False,
                    error=f"{type(exc).__name__}: {exc}",
                    prompt_preview=f"{system}\n{user}",
                )
                raise
            record_llm_call(
                provider=self._provider,
                model=self._model,
                method="complete_json",
                schema=schema_name,
                prompt_chars=len(system) + len(user),
                latency_ms=(time.perf_counter() - t0) * 1000,
                ok=True,
                prompt_preview=f"{system}\n{user}",
            )
            return result


def _iter_events(trace_id: str, *, directory: Path | None = None) -> Iterator[dict[str, Any]]:
    path = _trace_path(trace_id, directory=directory)
    if not path.exists():
        return
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def read_trace(trace_id: str, *, directory: Path | None = None) -> dict[str, Any] | None:
    """Full event log for one trace (spans nested for display), or None."""
    if not trace_id or "/" in trace_id or trace_id.startswith("."):
        return None
    events = list(_iter_events(trace_id, directory=directory))
    if not events:
        return None
    summary = summarize_events(trace_id, events)
    spans: dict[str, dict[str, Any]] = {}
    order: list[str] = []
    for ev in events:
        if ev.get("type") == "span_start":
            spans[ev["span_id"]] = {
                "span_id": ev["span_id"],
                "parent_id": ev.get("parent_id"),
                "name": ev.get("name"),
                "started_at": ev.get("ts"),
                "attrs": ev.get("attrs", {}),
                "events": [],
                "llm_calls": [],
                "duration_ms": None,
                "status": "running",
            }
            order.append(ev["span_id"])
        elif ev.get("type") == "span_end" and ev.get("span_id") in spans:
            spans[ev["span_id"]].update(
                duration_ms=ev.get("duration_ms"),
                status=ev.get("status", "ok"),
                **({"error": ev["error"]} if ev.get("error") else {}),
            )
        elif ev.get("type") in {"event", "llm_call"}:
            sid = ev.get("span_id")
            if sid in spans:
                key = "llm_calls" if ev["type"] == "llm_call" else "events"
                spans[sid][key].append(ev)
    children: dict[str | None, list[dict[str, Any]]] = {}
    for sid in order:
        children.setdefault(spans[sid]["parent_id"], []).append(spans[sid])
    summary["spans"] = children.get(None, [])
    summary["all_spans_flat"] = [spans[sid] for sid in order]
    summary["events"] = [e for e in events if e.get(
        "type") == "event" and not e.get("span_id")]
    return summary


def summarize_events(trace_id: str, events: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate one event list into a header dict (shared by list + detail)."""
    name, session_id, started_at = trace_id, None, ""
    duration_ms: float | None = None
    status = "running"
    spans = llm_calls = errors = 0
    for ev in events:
        t = ev.get("type")
        if t == "trace_start":
            name = ev.get("name", name)
            session_id = ev.get("session_id")
            started_at = ev.get("ts", "")
        elif t == "trace_end":
            duration_ms = ev.get("duration_ms")
            status = ev.get("status", "ok")
            if ev.get("error"):
                errors += 1
        elif t == "span_start":
            spans += 1
        elif t == "span_end" and ev.get("status") == "error":
            errors += 1
        elif t == "llm_call":
            llm_calls += 1
            if not ev.get("ok", True):
                errors += 1
    return {
        "trace_id": trace_id,
        "name": name,
        "session_id": session_id,
        "started_at": started_at,
        "duration_ms": duration_ms,
        "spans": spans,
        "llm_calls": llm_calls,
        "errors": errors,
        "status": status,
    }


def list_traces(
    *, directory: Path | None = None, session_id: str | None = None, limit: int = 20
) -> list[dict[str, Any]]:
    """Newest-first trace headers (bounded scan; skips malformed files)."""
    d = directory or trace_dir()
    if not d.exists():
        return []
    try:
        files = sorted(d.glob("tr_*.jsonl"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return []
    out: list[dict[str, Any]] = []
    for path in files:
        try:
            with open(path, encoding="utf-8") as fh:
                events = [json.loads(line) for line in fh if line.strip()]
        except (OSError, json.JSONDecodeError):
            continue
        header = summarize_events(path.stem, events)
        if session_id and header["session_id"] != session_id:
            continue
        out.append(header)
        if len(out) >= max(1, limit):
            break
    return out


__all__ = [
    "TracedLLM",
    "add_event",
    "is_enabled",
    "list_traces",
    "read_trace",
    "record_llm_call",
    "start_span",
    "start_trace",
    "trace_dir",
]
