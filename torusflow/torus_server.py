"""Minimal Torus registry and emissions server."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException

from torusflow.models import utcnow
from torusflow.telemetry import configure_telemetry, get_tracer


@dataclass(slots=True)
class AgentRecord:
    name: str
    description: str
    capabilities: List[str] = field(default_factory=list)
    endpoint: Optional[str] = None
    extra: Dict[str, Any] = field(default_factory=dict)
    weight: float = 1.0
    registered_at: str = field(default_factory=utcnow)
    updated_at: str = field(default_factory=utcnow)

    def to_dict(self) -> Dict[str, Any]:
        payload: Dict[str, Any] = {
            "description": self.description,
            "capabilities": list(self.capabilities),
            "weight": float(self.weight),
        }
        if self.endpoint is not None:
            payload["endpoint"] = self.endpoint
        if self.extra:
            payload["extra"] = dict(self.extra)
        payload["registered_at"] = self.registered_at
        payload["updated_at"] = self.updated_at
        return payload


class TorusRegistry:
    def __init__(self) -> None:
        self._agents: Dict[str, AgentRecord] = {}
        self._emissions: Dict[str, float] = {}
        self._emission_distributions: Dict[str, Dict[str, float]] = {}
        self._feedback_log: List[Dict[str, Any]] = []
        self._lock = asyncio.Lock()

    async def list_agents(self) -> Dict[str, Dict[str, Any]]:
        async with self._lock:
            return {name: record.to_dict() for name, record in self._agents.items()}

    async def get_agent(self, name: str) -> AgentRecord:
        async with self._lock:
            record = self._agents.get(name)
            if not record:
                raise KeyError(name)
            return record

    async def register_agent(self, payload: Dict[str, Any]) -> AgentRecord:
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ValueError("Agent registration requires a name")
        description = str(payload.get("description", ""))
        capabilities = list(payload.get("capabilities") or [])
        endpoint = payload.get("endpoint")
        extra = dict(payload.get("extra") or {})
        weight = payload.get("weight")
        async with self._lock:
            record = self._agents.get(name)
            if record:
                record.description = description
                record.capabilities = capabilities
                record.endpoint = endpoint
                record.extra = extra
                if weight is not None:
                    record.weight = float(weight)
                record.updated_at = utcnow()
            else:
                record = AgentRecord(
                    name=name,
                    description=description,
                    capabilities=capabilities,
                    endpoint=endpoint,
                    extra=extra,
                    weight=float(weight) if weight is not None else 1.0,
                )
                self._agents[name] = record
            return record

    async def set_weight(self, name: str, weight: float) -> AgentRecord:
        async with self._lock:
            record = self._agents.get(name)
            if not record:
                raise KeyError(name)
            record.weight = float(weight)
            record.updated_at = utcnow()
            return record

    async def record_feedback(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        message = str(payload.get("message") or "").strip()
        if not message:
            raise ValueError("Feedback message is required")
        entry = {
            "agent": str(payload.get("agent", "")),
            "message": message,
            "source": str(payload.get("source", "")),
            "created_at": utcnow(),
        }
        async with self._lock:
            self._feedback_log.append(entry)
        return entry

    async def feedback_log(self) -> List[Dict[str, Any]]:
        async with self._lock:
            return list(self._feedback_log)

    async def get_emissions(self, agent_id: str) -> float:
        async with self._lock:
            return float(self._emissions.get(agent_id, 0.0))

    async def get_emissions_distribution(self, agent_id: str) -> Dict[str, float]:
        async with self._lock:
            return dict(self._emission_distributions.get(agent_id, {}))

    async def update_emissions_distribution(self, agent_id: str, distribution: Dict[str, Any]) -> None:
        cleaned = {str(k): float(v) for k, v in (distribution or {}).items()}
        async with self._lock:
            self._emission_distributions[agent_id] = cleaned
            self._emissions[agent_id] = float(sum(cleaned.values()))


def create_app() -> FastAPI:
    configure_telemetry()
    tracer = get_tracer("torusflow.torus_server")
    registry = TorusRegistry()

    app = FastAPI(title="Torus Registry", version="0.1.0")

    @app.get("/health")
    async def health() -> Dict[str, str]:
        return {"status": "ok"}

    @app.get("/agents")
    async def list_agents() -> Dict[str, Dict[str, Any]]:
        with tracer.start_as_current_span("torus_server.list_agents"):
            return await registry.list_agents()

    @app.get("/agents/{agent_name}")
    async def get_agent(agent_name: str) -> Dict[str, Any]:
        with tracer.start_as_current_span("torus_server.get_agent") as span:
            span.set_attribute("agent", agent_name)
            try:
                record = await registry.get_agent(agent_name)
            except KeyError as exc:
                raise HTTPException(status_code=404, detail="agent not found") from exc
            return {"name": record.name, **record.to_dict()}

    @app.post("/agents/register")
    async def register_agent(payload: Dict[str, Any]) -> Dict[str, Any]:
        with tracer.start_as_current_span("torus_server.register_agent") as span:
            span.set_attribute("agent", str(payload.get("name", "")))
            try:
                record = await registry.register_agent(payload)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            return {"name": record.name, **record.to_dict()}

    @app.patch("/agents/{agent_name}/weight")
    async def set_agent_weight(agent_name: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        weight = payload.get("weight")
        if weight is None:
            raise HTTPException(status_code=400, detail="weight is required")
        with tracer.start_as_current_span("torus_server.set_weight") as span:
            span.set_attribute("agent", agent_name)
            span.set_attribute("weight", float(weight))
            try:
                record = await registry.set_weight(agent_name, float(weight))
            except KeyError as exc:
                raise HTTPException(status_code=404, detail="agent not found") from exc
            return {"name": record.name, **record.to_dict()}

    @app.post("/feedback")
    async def record_feedback(payload: Dict[str, Any]) -> Dict[str, Any]:
        with tracer.start_as_current_span("torus_server.record_feedback"):
            try:
                return await registry.record_feedback(payload)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/feedback")
    async def feedback_log() -> List[Dict[str, Any]]:
        with tracer.start_as_current_span("torus_server.feedback_log"):
            return await registry.feedback_log()

    @app.get("/emissions/{agent_id}")
    async def get_emissions(agent_id: str) -> Dict[str, Any]:
        with tracer.start_as_current_span("torus_server.get_emissions") as span:
            span.set_attribute("agent", agent_id)
            total = await registry.get_emissions(agent_id)
            return {"agent_id": agent_id, "total": total}

    @app.get("/emissions/{agent_id}/distribution")
    async def get_emission_distribution(agent_id: str) -> Dict[str, Any]:
        with tracer.start_as_current_span("torus_server.get_emission_distribution") as span:
            span.set_attribute("agent", agent_id)
            distribution = await registry.get_emissions_distribution(agent_id)
            return {"agent_id": agent_id, "distribution": distribution}

    @app.put("/emissions/{agent_id}/distribution")
    async def update_emission_distribution(agent_id: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        distribution = payload.get("distribution")
        if distribution is None:
            raise HTTPException(status_code=400, detail="distribution is required")
        with tracer.start_as_current_span("torus_server.update_emission_distribution") as span:
            span.set_attribute("agent", agent_id)
            await registry.update_emissions_distribution(agent_id, distribution)
            updated = await registry.get_emissions_distribution(agent_id)
            return {"agent_id": agent_id, "distribution": updated}

    return app


app = create_app()


def run(*, host: str = "127.0.0.1", port: int = 7300) -> None:
    try:
        import uvicorn
    except ModuleNotFoundError as exc:  # pragma: no cover - runtime dependency
        raise RuntimeError("uvicorn is required to run the Torus server") from exc
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    import os

    host = os.getenv("TORUSFLOW_TORUS_HOST", "127.0.0.1")
    port = int(os.getenv("TORUSFLOW_TORUS_PORT", "7300"))
    run(host=host, port=port)
