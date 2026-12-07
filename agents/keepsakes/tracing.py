"""OpenTelemetry -> Application Insights. Hosted agents inject APPLICATIONINSIGHTS_CONNECTION_STRING."""
import os

_done = False


def setup(service_name: str):
    global _done
    if _done:
        return
    _done = True
    os.environ.setdefault("OTEL_SERVICE_NAME", service_name)
    from opentelemetry import trace
    already = type(trace.get_tracer_provider()).__name__ not in ("ProxyTracerProvider", "NoOpTracerProvider")
    if os.environ.get("APPLICATIONINSIGHTS_CONNECTION_STRING") and not already:
        from azure.monitor.opentelemetry import configure_azure_monitor
        configure_azure_monitor(logger_name="keepsakes")
    try:
        from agent_framework.observability import enable_instrumentation
        enable_instrumentation(enable_sensitive_data=False)
    except Exception:
        pass
