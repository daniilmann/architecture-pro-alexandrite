import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from opentelemetry import propagate, trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import (
    BatchSpanProcessor,
    ConsoleSpanExporter,
    SimpleSpanProcessor,
)
from opentelemetry.trace import SpanKind


def configure_tracing() -> None:
    service_name = os.getenv("SERVICE_NAME", "service-b")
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
tracer = trace.get_tracer("service-b")


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        incoming_context = propagate.extract(dict(self.headers))
        order_id = self.headers.get("X-Order-Id", "unknown")

        with tracer.start_as_current_span(
            "GET / service-b",
            context=incoming_context,
            kind=SpanKind.SERVER,
        ) as span:
            span.set_attribute("order.id", order_id)
            span.set_attribute("order.status", "PRICE_CALCULATED")
            trace_id = format(span.get_span_context().trace_id, "032x")
            self.send_json(
                200,
                {
                    "service": "service-b",
                    "order_id": order_id,
                    "status": "PRICE_CALCULATED",
                    "trace_id": trace_id,
                },
            )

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
