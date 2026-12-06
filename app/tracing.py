"""Identidad de una ejecución propagada a todos sus adaptadores."""
from contextvars import ContextVar

trace = ContextVar("pims_trace", default=None)


def trace_headers():
    data = trace.get() or {}
    return {name: data[key] for name, key in (
        ("X-Request-ID", "request_id"), ("X-Correlation-ID", "correlation_id"),
        ("X-Execution-ID", "execution_id")) if key in data}
