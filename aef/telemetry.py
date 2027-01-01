"""JSON logs on stderr and OpenTelemetry spans. Spans leave the process only when you set an OTLP endpoint."""

from __future__ import annotations

import functools
import json
import logging
import os
import sys
import time
from collections.abc import Callable
from typing import Any

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

log = logging.getLogger("aef")
tracer = trace.get_tracer("aef")


class _Json(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        return json.dumps({"at": self.formatTime(record), "level": record.levelname.lower(), "event": record.getMessage(), **getattr(record, "fields", {})})


def setup() -> None:
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(_Json())
        log.addHandler(handler)
        log.propagate = False
        log.setLevel(os.environ.get("AEF_LOG", "WARNING").upper())
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        provider = TracerProvider(resource=Resource.create({"service.name": "aef"}))
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
        trace.set_tracer_provider(provider)


def traced[**P, R](function: Callable[P, R]) -> Callable[P, R]:
    @functools.wraps(function)
    def run(*args: P.args, **kwargs: P.kwargs) -> R:
        started = time.perf_counter()
        fields: dict[str, Any] = {}
        with tracer.start_as_current_span(f"aef.{function.__name__}"):
            try:
                return function(*args, **kwargs)
            except Exception as error:
                fields["error"] = type(error).__name__
                raise
            finally:
                log.info(function.__name__, extra={"fields": {**fields, "ms": round((time.perf_counter() - started) * 1000)}})

    return run
