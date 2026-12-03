"""OpenTelemetry spans per agent node and Prometheus metrics. No document text is ever emitted."""

import os

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from prometheus_client import Counter, Histogram

SERVICE = "p13-access-filtered-knowledge-agent"
tracer = trace.get_tracer(SERVICE, "1.0.0")

agent_runs = Counter("p13_agent_runs", "Agent runs by terminal status", ["status"])
node_seconds = Histogram(
    "p13_agent_node_seconds",
    "Duration of each LangGraph node",
    ["node"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10),
)
denied_chunks = Histogram(
    "p13_access_denied_chunks",
    "Chunks excluded by the access filter per retrieval (counts only)",
    buckets=(0, 1, 2, 5, 10, 25, 50, 100, 500),
)
access_denials = Counter("p13_access_denials", "Requests refused by the access policy", ["code"])


def configure_tracing() -> TracerProvider:
    provider = TracerProvider(resource=Resource.create({"service.name": SERVICE}))
    trace.set_tracer_provider(provider)
    endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT")
    if not endpoint:
        return provider
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint.rstrip('/')}/v1/traces")))
    return provider
