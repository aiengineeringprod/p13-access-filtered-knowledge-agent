# Observability

## Traces

The API emits one OpenTelemetry span per agent node, named `agent.node.<name>`, plus the HTTP spans from FastAPI. Set `OTEL_EXPORTER_OTLP_ENDPOINT` to export them. Compose starts Jaeger at **http://127.0.0.1:16713**; search service `p13-access-filtered-knowledge-agent` and filter on operation `agent.node.retrieve_chunks` to see the retrieval span.

Span attributes carry error codes only (`error.code`, `error.type`). No document text, question text or denied content is attached.

## Metrics

Served at `GET /metrics`, steward identity only. Examples for a Prometheus scrape:

```promql
sum by (status) (p13_agent_runs_total)                       # runs by terminal status
histogram_quantile(0.95, sum by (le, node) (rate(p13_agent_node_seconds_bucket[5m])))   # node p95
histogram_quantile(0.5, sum by (le) (rate(p13_access_denied_chunks_bucket[5m])))        # denied-count distribution
sum by (code) (p13_access_denials_total)                     # refused identity, role and grant attempts
```

The denied-chunk histogram records counts only.

## Audit

`GET /api/v1/audit` (steward) returns the latest tenant events: `ingest`, `read_document` (outcome `not_visible` for an attempt on a document the caller cannot see), `delete`, and `agent_run` (outcome equal to the run status). Each row has the caller, resource, policy version and request ID.

## Logs

Structured enough for triage: `request_rejected code=...`, `pipeline_failed code=...`, `node_failed node=... type=...`, `validation_rejected request_id=...`. Logged values are codes, types and request IDs. Request bodies and messages from unexpected exceptions are not logged.
