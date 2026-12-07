"""OpenTelemetry for the BFF: spans to App Insights, preset span ids, and Foundry end-user trace annotations.

Annotation shape (Foundry "Log end user feedback", ms.date 2026-09-03, and azure-ai-projects
samples/evaluations/sample_human_evaluations.py): a `gen_ai.evaluation.result` log record routed to the App Insights
`customEvents` table by the `microsoft.custom_event.name` attribute, emitted inside the annotated trace context so
operation_Id = trace id and operation_ParentId = span id. Binary type (thumbs up/down) with
`gen_ai.evaluation.name = task_completion`, the default scoring template the portal renders.
"""
import contextlib, contextvars, hashlib, json, logging, threading, time

from . import config, identity

log = logging.getLogger("keepsakes.web")

_state = {"cs": None, "tracing": False, "exporter": None, "logger": None, "setup": False, "error": None}
_lock = threading.Lock()
_preset: contextvars.ContextVar = contextvars.ContextVar("ks_preset_ids", default=None)


def hex_id(seed: str, n: int) -> str:
    """Deterministic non-zero trace (n=32) or span (n=16) id from a seed such as a turn id."""
    h = hashlib.sha256(seed.encode()).hexdigest()[:n]
    return h if int(h, 16) else "1".rjust(n, "0")


def connection_string():
    if _state["cs"]:
        return _state["cs"]
    cs = config.APPI_CONNECTION_STRING
    if not cs:
        try:
            from azure.ai.projects import AIProjectClient
            cs = AIProjectClient(endpoint=config.PROJECT_ENDPOINT, credential=identity.credential()) \
                .telemetry.get_application_insights_connection_string()
        except Exception as e:  # noqa: BLE001
            _state["error"] = f"no connection string: {type(e).__name__}"
            return None
    _state["cs"] = cs
    return cs


def setup():
    """Call once at startup, before the FastAPI app is created (so request spans are instrumented)."""
    with _lock:
        if _state["setup"]:
            return
        _state["setup"] = True
    import os
    os.environ.setdefault("OTEL_SERVICE_NAME", "keepsakes-web")
    os.environ.setdefault("OTEL_PYTHON_FASTAPI_EXCLUDED_URLS", "healthz")  # probes every few seconds: not worth a span
    cs = connection_string()
    if not cs:
        return
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
        from opentelemetry import trace
        kw = {"credential": identity.credential()} if config.APPI_ENTRA else {}
        configure_azure_monitor(connection_string=cs, logger_name="keepsakes.web", enable_live_metrics=False, **kw)
        provider = trace.get_tracer_provider()
        if hasattr(provider, "id_generator"):
            provider.id_generator = _PresetIds()
        _state["tracing"] = True
    except Exception as e:  # noqa: BLE001
        _state["error"] = f"tracing: {type(e).__name__}: {str(e)[:120]}"


def status():
    return {"tracing": _state["tracing"], "annotations": bool(connection_string()), "entra_ingestion": config.APPI_ENTRA,
            "error": _state["error"]}


# ------------------------------------------------------------------ preset ids (so a stored turn id maps to its span)
try:
    from opentelemetry.sdk.trace.id_generator import RandomIdGenerator as _Base
except Exception:  # pragma: no cover
    _Base = object


class _PresetIds(_Base):
    def generate_trace_id(self):
        p = _preset.get()
        if p and p.get("trace"):
            v = p.pop("trace")
            return v
        return super().generate_trace_id()

    def generate_span_id(self):
        p = _preset.get()
        if p and p.get("span"):
            return p.pop("span")
        return super().generate_span_id()


def tracer():
    from opentelemetry import trace
    return trace.get_tracer("keepsakes.web")


@contextlib.contextmanager
def span(name, trace_id: str, span_id: str, parent_span_id: str | None = None, attributes=None):
    """A real span with the given ids (root of a new trace, or child of a known span in an existing trace).
    Yields the W3C traceparent to send downstream. Works (ids still propagate) when tracing isn't configured."""
    from opentelemetry import context as otel_context, trace
    from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags, TraceState
    parent_ctx = otel_context.Context()
    if parent_span_id:
        parent_ctx = trace.set_span_in_context(NonRecordingSpan(SpanContext(
            int(trace_id, 16), int(parent_span_id, 16), is_remote=True, trace_flags=TraceFlags(TraceFlags.SAMPLED),
            trace_state=TraceState())), parent_ctx)
    tok = _preset.set({"trace": int(trace_id, 16), "span": int(span_id, 16)})
    try:
        sp = tracer().start_span(name, context=parent_ctx, attributes=attributes or {})
    finally:
        _preset.reset(tok)
    # Make it current so auto-instrumented HTTP clients (urllib) continue this trace instead of starting a new one.
    ctx_tok = otel_context.attach(trace.set_span_in_context(sp))
    try:
        yield sp, f"00-{trace_id}-{span_id}-01"
    finally:
        otel_context.detach(ctx_tok)
        sp.end()


# ------------------------------------------------------------------ annotations
def _annotation_logger():
    if _state["logger"] is not None:
        return _state["logger"]
    cs = connection_string()
    if not cs:
        return None
    from azure.monitor.opentelemetry.exporter import AzureMonitorLogExporter
    from opentelemetry.sdk._logs import LoggerProvider, LogRecordProcessor, ReadableLogRecord
    from opentelemetry.sdk.resources import Resource

    kw = {"credential": identity.credential()} if config.APPI_ENTRA else {}
    exporter = AzureMonitorLogExporter(connection_string=cs, disable_offline_storage=True, **kw)

    class SyncExport(LogRecordProcessor):
        """Export each annotation synchronously so the caller knows whether App Insights accepted it."""
        result = None

        def on_emit(self, rec):
            from opentelemetry.context import _SUPPRESS_INSTRUMENTATION_KEY, attach, detach, set_value
            t = attach(set_value(_SUPPRESS_INSTRUMENTATION_KEY, True))
            try:
                ro = ReadableLogRecord(log_record=rec.log_record, resource=rec.resource or Resource.create({}),
                                       instrumentation_scope=rec.instrumentation_scope, limits=rec.limits)
                self.result = exporter.export((ro,))
            except Exception as e:  # noqa: BLE001
                self.result = e
            finally:
                detach(t)

        def shutdown(self):
            exporter.shutdown()

        def force_flush(self, timeout_millis=30000):
            return True

    proc = SyncExport()
    provider = LoggerProvider(resource=Resource.create({"service.name": "keepsakes-web"}))
    provider.add_log_record_processor(proc)
    _state["logger"] = (provider.get_logger("keepsakes.annotations"), proc)
    return _state["logger"]


_alock = threading.Lock()


def annotate(*, evaluation_id: str, passed: bool, trace_id: str | None, span_id: str | None, explanation=None,
             response_id=None, conversation_id=None, enduser=None, tags=None) -> str:
    """Emit one end-user annotation. Returns 'written', 'skipped' or 'failed:<reason>' (fits NVARCHAR(32))."""
    if not trace_id or len(trace_id) != 32:
        return "skipped"
    try:
        got = _annotation_logger()
    except Exception as e:  # noqa: BLE001
        return ("failed:" + type(e).__name__)[:32]
    if not got:
        return "failed:no_appi"
    logger_, proc = got
    from opentelemetry import trace
    from opentelemetry.trace import NonRecordingSpan, SpanContext, TraceFlags, TraceState
    internal = {"gen_ai.evaluation.threshold": "1.0", "gen_ai.evaluation.min_value": "0.0",
                "gen_ai.evaluation.max_value": "1.0", "gen_ai.evaluation.desirable_direction": "increase",
                "gen_ai.evaluation.type": "boolean"}
    if config.PROJECT_RESOURCE_ID:
        internal["gen_ai.azure_ai_project.id"] = config.PROJECT_RESOURCE_ID
    attrs = {
        "microsoft.custom_event.name": "gen_ai.evaluation.result",
        "gen_ai.evaluation.name": "task_completion",
        "gen_ai.evaluation.score.value": 1.0 if passed else 0.0,
        "gen_ai.evaluation.score.label": "pass" if passed else "fail",
        "microsoft.gen_ai.human_evaluation.source": "end_user",
        "microsoft.gen_ai.evaluation.actor.type": "human",
        "microsoft.gen_ai.human_evaluation.id": evaluation_id,
        "gen_ai.agent.name": config.ANALYST_AGENT,
        "internal_properties": json.dumps(internal),
    }
    if explanation:
        attrs["gen_ai.evaluation.explanation"] = explanation[:2000]
    if response_id:
        attrs["gen_ai.response.id"] = response_id
    if conversation_id:
        attrs["gen_ai.conversation.id"] = conversation_id
    if enduser:  # pseudonymous: no UPN or role in telemetry
        attrs["enduser.pseudo.id"] = hashlib.sha256(enduser.lower().encode()).hexdigest()[:16]
    for k, v in (tags or {}).items():
        if v not in (None, ""):
            attrs[f"microsoft.gen_ai.evaluation.tags.{k}"] = str(v)[:256]
    ctx = trace.set_span_in_context(NonRecordingSpan(SpanContext(
        int(trace_id, 16), int(span_id or hex_id(evaluation_id, 16), 16), is_remote=True,
        trace_flags=TraceFlags(TraceFlags.SAMPLED), trace_state=TraceState())))
    from opentelemetry._logs import SeverityNumber
    with _alock:
        proc.result = None
        try:
            logger_.emit(timestamp=time.time_ns(), context=ctx, severity_number=SeverityNumber.INFO, severity_text="INFO",
                         body="gen_ai.evaluation.result", attributes=attrs)
        except Exception as e:  # noqa: BLE001
            return ("failed:" + type(e).__name__)[:32]
        res = proc.result
    name = getattr(res, "name", str(res))
    if name == "SUCCESS":
        return "written"
    return ("failed:" + (type(res).__name__ if isinstance(res, Exception) else name.lower()))[:32]
