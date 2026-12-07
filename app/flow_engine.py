"""DAG declarativo acotado; los flujos históricos conservan su coordinación."""
import asyncio
import json
import os
from pathlib import Path
from typing import Literal
from pydantic import Field, model_validator
from .contracts import StrictModel, DSARInput
from .models import EvaluacionIncidente, AnalisisIncidente
from .adapters import ejecutar_http
from .agent_specs import specs


class Step(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    agent: str
    depends_on: list[str] = Field(default_factory=list)
    requires_success: bool = True


class Flow(StrictModel):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]{0,39}$")
    contract_version: Literal["1.0"] = "1.0"
    max_parallel: int = Field(default=1, ge=1, le=2)
    steps: list[Step] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def acyclic(self):
        ids = {s.id for s in self.steps}
        if len(ids) != len(self.steps):
            raise ValueError("Paso duplicado")
        seen = set()
        while len(seen) < len(ids):
            ready = {s.id for s in self.steps if set(s.depends_on) <= seen}
            if ready <= seen:
                raise ValueError("Ciclo o dependencia desconocida")
            seen |= ready
        if any(s.agent not in specs() for s in self.steps):
            raise ValueError("Agente desconocido")
        return self


class FlowRequest(StrictModel):
    contract_version: Literal["1.0"] = "1.0"
    inputs: dict[str, dict] = Field(default_factory=dict)


def definitions():
    path = Path(os.getenv("PIMS_FLOWS_FILE", str(Path(__file__).resolve().parents[1] / "config/flows.json")))
    items = [Flow.model_validate(f) for f in json.loads(path.read_text())["flows"]]
    if len({f.id for f in items}) != len(items):
        raise ValueError("Flujo duplicado")
    return {f.id: f for f in items}


def validate_inputs(flow, inputs):
    if set(inputs) - {s.id for s in flow.steps}:
        raise ValueError("Entrada para paso desconocido")
    for step in flow.steps:
        data = inputs.get(step.id, {})
        model = {"riesgos": EvaluacionIncidente, "incidentes": AnalisisIncidente, "dsar": DSARInput}.get(step.agent)
        if model:
            model.model_validate(data)


async def run_flow(flow, inputs, notify, client=None):
    results = {}
    semaphore = asyncio.Semaphore(flow.max_parallel)
    async def run(step):
        async with semaphore:
            deps = [results[d] for d in step.depends_on]
            if step.requires_success and any(d["estado"] != "completado" for d in deps):
                results[step.id] = {"agente":step.agent, "estado":"waiting_for_agent",
                                    "error":"Dependencia sin resultado válido; paso no ejecutado"}
            else:
                result = await ejecutar_http(step.agent, inputs.get(step.id, {}), client, step_id=step.id)
                results[step.id] = result.model_dump(mode="json")
            await notify([{"step_id":s.id, **results.get(s.id, {"agente":s.agent, "estado":"pendiente"})} for s in flow.steps])
    while len(results) < len(flow.steps):
        ready = [s for s in flow.steps if s.id not in results and set(s.depends_on) <= results.keys()]
        await asyncio.gather(*(run(s) for s in ready))
    completed = sum(r["estado"] == "completado" for r in results.values())
    interrupted = any(r["estado"] == "interrumpido" for r in results.values())
    estados = {r["estado"] for r in results.values()}
    if completed == len(results):
        estado_final, status_final = "completado", "completed"
    elif completed:
        estado_final, status_final = "parcial", "partially_completed"
    elif interrupted:
        estado_final, status_final = "interrumpido", "interrupted"
    elif estados == {"no_configurado"}:
        estado_final, status_final = "no_configurado", "agent_unconfigured"
    elif estados <= {"adapter_pending", "no_integrado"}:
        estado_final, status_final = "adapter_pending", "adapter_pending"
    elif estados <= {"no_configurado", "adapter_pending", "no_integrado", "maintenance", "disabled", "waiting_for_agent"}:
        estado_final, status_final = "error", "waiting_for_agent"
    else:
        estado_final, status_final = "error", "failed"
    return {"estado": estado_final,
            "status": status_final,
            "pasos":[{"step_id":s.id, **results[s.id]} for s in flow.steps],
            "pendientes":[{"agente":"revision_humana", "accion":"Revisar resultados; ninguna aprobación institucional emitida"}],
            "flow_id":flow.id}
