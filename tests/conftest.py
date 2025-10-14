import sys
import types

import pytest


def _ensure_python_a2a():
    if "python_a2a" in sys.modules:
        return
    try:
        __import__("python_a2a")
    except ModuleNotFoundError:
        module = types.ModuleType("python_a2a")

        class TaskState:
            COMPLETED = "completed"
            FAILED = "failed"

        class TaskStatus:
            def __init__(self, *, state: str) -> None:
                self.state = state

        class A2AServer:
            def __init__(self, **_: object) -> None:
                pass

        module.TaskState = TaskState
        module.TaskStatus = TaskStatus
        module.A2AServer = A2AServer
        sys.modules["python_a2a"] = module


def _ensure_langchain():
    if "langchain" in sys.modules:
        return
    try:
        __import__("langchain")
    except ModuleNotFoundError:
        langchain_module = types.ModuleType("langchain")

        tools_module = types.ModuleType("langchain.tools")

        class Tool:  # minimal stub
            pass

        class BaseTool:
            pass

        class StructuredTool:
            def __init__(self, *, name: str, description: str, func, return_direct: bool = False):
                self.name = name
                self.description = description
                self.func = func
                self.return_direct = return_direct

            @classmethod
            def from_function(cls, *, name: str, description: str, func, return_direct: bool = False):
                return cls(name=name, description=description, func=func, return_direct=return_direct)

        tools_module.Tool = Tool
        tools_module.BaseTool = BaseTool
        tools_module.StructuredTool = StructuredTool

        chat_models_module = types.ModuleType("langchain.chat_models")

        def init_chat_model(*args, **kwargs):  # pragma: no cover - default should be patched per test
            raise RuntimeError("Stub init_chat_model called without monkeypatch.")

        chat_models_module.init_chat_model = init_chat_model

        schema_module = types.ModuleType("langchain.schema")

        class _Message:
            def __init__(self, content: str):
                self.content = content

        class HumanMessage(_Message):
            pass

        class SystemMessage(_Message):
            pass

        schema_module.HumanMessage = HumanMessage
        schema_module.SystemMessage = SystemMessage

        langchain_module.tools = tools_module
        langchain_module.chat_models = chat_models_module
        sys.modules["langchain"] = langchain_module
        sys.modules["langchain.tools"] = tools_module
        sys.modules["langchain.chat_models"] = chat_models_module
        sys.modules["langchain.schema"] = schema_module

    if "langchain_core.language_models.chat_models" not in sys.modules:
        core_module = types.ModuleType("langchain_core.language_models.chat_models")

        class BaseChatModel:  # pragma: no cover - structural stub
            pass

        core_module.BaseChatModel = BaseChatModel
        sys.modules["langchain_core.language_models.chat_models"] = core_module


def _ensure_langgraph():
    if "langgraph.errors" not in sys.modules:
        errors_module = types.ModuleType("langgraph.errors")

        class GraphRecursionError(RuntimeError):
            pass

        errors_module.GraphRecursionError = GraphRecursionError
        sys.modules["langgraph.errors"] = errors_module

    if "langgraph.prebuilt" not in sys.modules:
        prebuilt_module = types.ModuleType("langgraph.prebuilt")

        def create_react_agent(*, model, tools, prompt):  # pragma: no cover - patched per test
            raise RuntimeError("Stub create_react_agent called without monkeypatch.")

        prebuilt_module.create_react_agent = create_react_agent
        sys.modules["langgraph.prebuilt"] = prebuilt_module


def _ensure_opentelemetry():
    if "torusflow.telemetry" in sys.modules:
        return

    try:
        __import__("opentelemetry")
    except ModuleNotFoundError:
        telemetry_module = types.ModuleType("torusflow.telemetry")

        def configure_telemetry(*, service_name: str = "torusflow", enable_console_exporter: bool = True):
            return True

        def get_tracer(name: str | None = None):
            return None

        def get_meter(name: str | None = None):
            return None

        def record_event(name: str, attributes=None):
            return None

        def inject_trace_headers():
            return {}

        def extract_trace_context(carrier=None):
            return {}

        telemetry_module.configure_telemetry = configure_telemetry
        telemetry_module.get_tracer = get_tracer
        telemetry_module.get_meter = get_meter
        telemetry_module.record_event = record_event
        telemetry_module.inject_trace_headers = inject_trace_headers
        telemetry_module.extract_trace_context = extract_trace_context
        telemetry_module.__all__ = [
            "configure_telemetry",
            "get_tracer",
            "get_meter",
            "record_event",
            "inject_trace_headers",
            "extract_trace_context",
        ]
        sys.modules["torusflow.telemetry"] = telemetry_module


def pytest_sessionstart(session):  # pragma: no cover - setup hook
    _ensure_python_a2a()
    _ensure_langchain()
    _ensure_langgraph()
    _ensure_opentelemetry()
    try:
        from torusflow.telemetry import disable_telemetry

        disable_telemetry(reason="pytest session")
    except Exception:  # pragma: no cover - defensive
        pass


@pytest.fixture(autouse=True)
def _no_network(monkeypatch):
    """Avoid accidental real network/tool calls during tests."""

    class DummyNetworkClient:
        def __init__(self, *args, **kwargs):
            self.invocations = []

        def list_agents(self):
            return {}

        def invoke_agent(self, agent_name, payload):
            self.invocations.append((agent_name, payload))
            return types.SimpleNamespace(agent=agent_name, payload="stubbed", metadata={})

        def log_feedback(self, agent_name, message, *, source):
            self.invocations.append(("feedback", agent_name, message, source))

    from torusflow import network as network_module

    monkeypatch.setattr(network_module, "TorusNetworkClient", DummyNetworkClient)
    yield
