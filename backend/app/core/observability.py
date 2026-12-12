"""OpenTelemetry request tracing and Prometheus text exposition (`/metrics`).

Design notes:
- Uses `opentelemetry-api` (already pinned in `requirements.lock`) so request spans are created
  for every HTTP request with standard attributes (`http.method`, `http.route`, `http.status_code`,
  `nexa.request_id`, `nexa.organization_id`). If `opentelemetry-sdk` + an OTLP exporter are
  installed and `OTEL_EXPORTER_OTLP_ENDPOINT` is configured, an OTLP TracerProvider is configured
  automatically; otherwise the OpenTelemetry API operates safely with zero network overhead.
- Thread-safe Prometheus registry renders valid OpenMetrics/Prometheus text format 0.0.4:
  - `nexa_http_requests_total{method,path,status}` (counter)
  - `nexa_http_request_duration_seconds` (histogram with standard buckets + `_sum` + `_count`)
  - `nexa_rate_limit_rejections_total{path}` (counter)
  - `nexa_process_uptime_seconds` (gauge)
- Path normalization replaces UUIDs and long numeric IDs with `{id}` to prevent label cardinality
  explosion.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import contextmanager
import logging
import re
import threading
import time
from typing import Iterator

from opentelemetry import trace

logger = logging.getLogger("nexanegotiation.observability")

UUID_SEGMENT_RE = re.compile(
    r"/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}(?=/|$)"
)
NUMERIC_SEGMENT_RE = re.compile(r"/\d{2,}(?=/|$)")

DURATION_BUCKETS: tuple[float, ...] = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)


def normalize_metric_path(path: str) -> str:
    """Replace dynamic UUID/numeric path parameters with `{id}` to bound Prometheus cardinality."""
    cleaned = UUID_SEGMENT_RE.sub("/{id}", path or "/")
    cleaned = NUMERIC_SEGMENT_RE.sub("/{id}", cleaned)
    return cleaned


def _escape_label(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def configure_opentelemetry(*, service_name: str, otlp_endpoint: str = "") -> str:
    """Optionally attach an OTLP TracerProvider when SDK/exporter + endpoint are present."""
    if not otlp_endpoint.strip():
        return "noop-api"
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor

        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=otlp_endpoint.strip())))
        trace.set_tracer_provider(provider)
        logger.info("Configured OpenTelemetry OTLP exporter for %s", service_name)
        return "otlp-http"
    except Exception as exc:
        logger.warning("OTLP exporter requested but unavailable (%s); continuing with OTel API.", type(exc).__name__)
        return "api-only"


class PrometheusRegistry:
    """Thread-safe in-process Prometheus exposition registry (format 0.0.4)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._started_at = time.monotonic()
        self._requests_total: dict[tuple[str, str, str], int] = defaultdict(int)
        self._duration_buckets: dict[tuple[str, str], list[int]] = {}
        self._duration_sum: dict[tuple[str, str], float] = defaultdict(float)
        self._duration_count: dict[tuple[str, str], int] = defaultdict(int)
        self._rate_limit_rejections: dict[str, int] = defaultdict(int)

    def observe_http_request(
        self,
        *,
        method: str,
        path: str,
        status_code: int,
        duration_seconds: float,
    ) -> None:
        norm_path = normalize_metric_path(path)
        m = method.upper()
        status_str = str(status_code)
        dur = max(0.0, float(duration_seconds))
        with self._lock:
            self._requests_total[(m, norm_path, status_str)] += 1
            key = (m, norm_path)
            if key not in self._duration_buckets:
                self._duration_buckets[key] = [0] * len(DURATION_BUCKETS)
            buckets = self._duration_buckets[key]
            for idx, bound in enumerate(DURATION_BUCKETS):
                if dur <= bound:
                    buckets[idx] += 1
            self._duration_sum[key] += dur
            self._duration_count[key] += 1

    def record_rate_limit_rejection(self, *, path: str) -> None:
        norm_path = normalize_metric_path(path)
        with self._lock:
            self._rate_limit_rejections[norm_path] += 1

    def render_prometheus_text(self) -> str:
        lines: list[str] = []
        uptime = max(0.0, time.monotonic() - self._started_at)
        with self._lock:
            lines.append("# HELP nexa_process_uptime_seconds Process uptime in seconds.")
            lines.append("# TYPE nexa_process_uptime_seconds gauge")
            lines.append(f"nexa_process_uptime_seconds {uptime:.3f}")

            lines.append("# HELP nexa_http_requests_total Total HTTP requests handled by NexaNegotiation API.")
            lines.append("# TYPE nexa_http_requests_total counter")
            for (method, path, status_code), count in sorted(self._requests_total.items()):
                lines.append(
                    f'nexa_http_requests_total{{method="{_escape_label(method)}",'
                    f'path="{_escape_label(path)}",status="{_escape_label(status_code)}"}} {count}'
                )

            lines.append("# HELP nexa_http_request_duration_seconds HTTP request duration histogram in seconds.")
            lines.append("# TYPE nexa_http_request_duration_seconds histogram")
            for (method, path), buckets in sorted(self._duration_buckets.items()):
                m_esc = _escape_label(method)
                p_esc = _escape_label(path)
                for idx, bound in enumerate(DURATION_BUCKETS):
                    lines.append(
                        f'nexa_http_request_duration_seconds_bucket{{method="{m_esc}",'
                        f'path="{p_esc}",le="{bound}"}} {buckets[idx]}'
                    )
                total_count = self._duration_count[(method, path)]
                total_sum = self._duration_sum[(method, path)]
                lines.append(
                    f'nexa_http_request_duration_seconds_bucket{{method="{m_esc}",'
                    f'path="{p_esc}",le="+Inf"}} {total_count}'
                )
                lines.append(
                    f'nexa_http_request_duration_seconds_sum{{method="{m_esc}",'
                    f'path="{p_esc}"}} {total_sum:.6f}'
                )
                lines.append(
                    f'nexa_http_request_duration_seconds_count{{method="{m_esc}",'
                    f'path="{p_esc}"}} {total_count}'
                )

            lines.append("# HELP nexa_rate_limit_rejections_total Total HTTP 429 rate-limit rejections.")
            lines.append("# TYPE nexa_rate_limit_rejections_total counter")
            for path, count in sorted(self._rate_limit_rejections.items()):
                lines.append(f'nexa_rate_limit_rejections_total{{path="{_escape_label(path)}"}} {count}')

        return "\n".join(lines) + "\n"


metrics_registry = PrometheusRegistry()
_tracer = trace.get_tracer("nexanegotiation.api")


@contextmanager
def start_http_span(*, method: str, path: str, request_id: str) -> Iterator[trace.Span]:
    norm_path = normalize_metric_path(path)
    with _tracer.start_as_current_span(f"{method.upper()} {norm_path}") as span:
        span.set_attribute("http.method", method.upper())
        span.set_attribute("http.route", norm_path)
        span.set_attribute("nexa.request_id", request_id)
        yield span
