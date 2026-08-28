import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import requests
from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)
from opentelemetry.trace import SpanKind, Status, StatusCode


def configure_tracing() -> None:
    service_name = os.getenv("SERVICE_NAME", "service-a")
    exporter_name = os.getenv("OTEL_TRACES_EXPORTER", "otlp").lower()
    provider = TracerProvider(resource=Resource.create({"service.name": service_name}))

    if exporter_name == "console":
        provider.add_span_processor(SimpleSpanProcessor(ConsoleSpanExporter()))
    elif exporter_name != "none":
        endpoint = os.getenv(
            "OTEL_EXPORTER_OTLP_ENDPOINT",
            "http://simplest-collector:4318",
        ).rstrip("/")
        provider.add_span_processor(
            BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{endpoint}/v1/traces"))
        )

    trace.set_tracer_provider(provider)


configure_tracing()
tracer = trace.get_tracer("service-a")


def safe_error(exc: Exception) -> str:
    return exc.__class__.__name__[:80]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        query = parse_qs(urlparse(self.path).query)
        order_id = self.headers.get("X-Order-Id") or query.get("order_id", ["demo-order-1"])[0]
        incoming_context = propagate.extract(dict(self.headers))

        with tracer.start_as_current_span(
            "GET / service-a",
            context=incoming_context,
            kind=SpanKind.SERVER,
        ) as span:
            span.set_attribute("order.id", order_id)
            span.set_attribute("order.source", self.headers.get("X-Order-Source", "demo"))
            span.set_attribute("http.route", "/")

            service_b_url = os.getenv("SERVICE_B_URL", "http://localhost:8081")
            outgoing_headers = {"X-Order-Id": order_id}
            propagate.inject(outgoing_headers)

            try:
                with tracer.start_as_current_span(
                    "call service-b",
                    kind=SpanKind.CLIENT,
                ) as client_span:
                    client_span.set_attribute("peer.service", "service-b")
                    response = requests.get(service_b_url, headers=outgoing_headers, timeout=5)
                    client_span.set_attribute("http.status_code", response.status_code)
                    response.raise_for_status()

                service_b_payload = response.json()
                trace_id = format(span.get_span_context().trace_id, "032x")
                self.send_json(
                    200,
                    {
                        "service": "service-a",
                        "order_id": order_id,
                        "trace_id": trace_id,
                        "traceparent_sent": outgoing_headers.get("traceparent"),
                        "service_b": service_b_payload,
                    },
                )
            except Exception as exc:
                error_type = safe_error(exc)
                span.set_attribute("error.type", error_type)
                span.set_status(Status(StatusCode.ERROR, error_type))
                self.send_json(502, {"service": "service-a", "error": error_type})

    def log_message(self, format: str, *args: object) -> None:
        return

    def send_json(self, status_code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.serve_forever()


if __name__ == "__main__":
    main()
