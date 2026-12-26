from __future__ import annotations

import time
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any, Iterator


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_span_id: str | None
    name: str
    start_ms: float
    end_ms: float | None = None
    duration_ms: float | None = None
    status: str = "OK"
    attributes: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_span_id": self.parent_span_id,
            "name": self.name,
            "start_ms": self.start_ms,
            "end_ms": self.end_ms,
            "duration_ms": self.duration_ms,
            "status": self.status,
            "attributes": self.attributes,
        }


class Tracer:
    def __init__(self, name: str = "agentcore-studio") -> None:
        self.name = name
        self.trace_id = uuid.uuid4().hex
        self.spans: list[Span] = []
        self._stack: list[str] = []

    @contextmanager
    def span(self, name: str, **attributes: Any) -> Iterator[Span]:
        span = Span(
            trace_id=self.trace_id,
            span_id=uuid.uuid4().hex[:16],
            parent_span_id=self._stack[-1] if self._stack else None,
            name=name,
            start_ms=time.time() * 1000,
            attributes=dict(attributes),
        )
        self._stack.append(span.span_id)
        started = time.perf_counter()
        try:
            yield span
        except Exception as exc:
            span.status = "ERROR"
            span.attributes["error"] = str(exc)
            raise
        finally:
            span.duration_ms = round((time.perf_counter() - started) * 1000, 3)
            span.end_ms = span.start_ms + span.duration_ms
            self._stack.pop()
            self.spans.append(span)

    def export(self) -> list[dict[str, Any]]:
        return [span.to_dict() for span in self.spans]
