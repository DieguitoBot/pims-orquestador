"""API central del PIMS: inicia un prototipo sin iniciar los agentes remotos."""
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .adapters import ejecutar_http
from .models import EvaluacionIncidente, LlamadaAgente, AnalisisIncidente, FlujoIncidente, ObjetivoProveedor
from .status import catalogo, comprobar_agentes
from .registry import AGENTS
from .workflows import flujo_incidente_riesgo

from . import executions
from .consultations import consultar
from .security import SecurityMiddleware, validate_security
from .storage import StorageError
from .config import production
from .flow_engine import FlowRequest, definitions, validate_inputs, run_flow


@asynccontextmanager
async def lifespan(app):
    validate_security()
    from .agent_specs import specs
    specs()
    definitions()
    executions.preparar()
    yield
    await executions.cerrar()


app = FastAPI(lifespan=lifespan,title="PIMS Orquestador UNSA", version="0.4.0",
              description="Coordinación externa de proyectos agénticos independientes.")
app.add_middleware(SecurityMiddleware)


@app.exception_handler(RequestValidationError)
async def invalid_request(request, exc):
    return JSONResponse({"detail": "Entrada inválida; revisa los campos y límites del contrato."}, status_code=422)


@app.exception_handler(StorageError)
async def unavailable_storage(request, exc):
    return JSONResponse({"detail": "Historial no disponible. Conciliar efectos remotos antes de repetir."}, status_code=503)


def execution_options(request):
    key = request.headers.get("Idempotency-Key")
    if production() and not key:
        raise HTTPException(400, "Idempotency-Key es obligatorio para ejecutar")
    return {"key": key, "actor": getattr(request.state, "actor", "local-development")}


@app.get("/health")
def health():
    return {"estado": "ok", "version": "0.4.0"}


@app.get("/api/admin/configuracion")
def configuracion_administrativa():
    from .agent_specs import specs
    return {"registry_version":"1.0", "single_worker":True,
            "persistence_configured":executions.STORE is not None,
            "agents":list(specs())}


@app.get("/api/agentes")
def listar_agentes():
    return catalogo()


@app.post("/api/agentes/{agente_id}/ejecutar")
async def ejecutar_agente(agente_id: str, body: LlamadaAgente, request: Request):
    from .agent_specs import specs
    if agente_id not in specs():
        raise HTTPException(404, "Agente no registrado. Usa su identificador exacto del catálogo; por ejemplo, riesgos (plural).")
    # Validar el contrato antes de llamar al servicio externo.
    from pydantic import ValidationError
    try:
        if agente_id == "riesgos":
            EvaluacionIncidente.model_validate(body.entrada)
        elif agente_id == "incidentes":
            AnalisisIncidente.model_validate(body.entrada)
        elif agente_id == "dsar":
            from .contracts import DSARInput
            DSARInput.model_validate(body.entrada)
    except ValidationError:
        raise HTTPException(422, "Revisa descripción y valoración: Riesgos requiere probabilidad e impacto 1–5; Incidentes recibe descripcion_evento (10–2000 caracteres).")
    async def run(data, notify):
        return await ejecutar_http(agente_id, data)
    try:
        return await executions.ejecutar_inline(body.entrada, runner=run,
            operation="agent:" + agente_id, **execution_options(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@app.post("/api/flujos/incidente-riesgo")
async def ejecutar_flujo(body: FlujoIncidente, request: Request):
    async def run(data, notify):
        return await flujo_incidente_riesgo(data)
    try:
        return await executions.ejecutar_inline(body, runner=run,
            operation="incidente-riesgo", **execution_options(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc))


WEB = Path(__file__).resolve().parent / "web"
app.mount("/assets", StaticFiles(directory=WEB), name="assets")


@app.get("/", include_in_schema=False)
def panel():
    return FileResponse(WEB / "index.html", headers={"Cache-Control": "no-store"})


@app.get("/api/agentes/estado")
async def estado_agentes():
    return await comprobar_agentes()


@app.post("/api/ejecuciones", status_code=202)
async def iniciar_objetivo(body: ObjetivoProveedor, request: Request):
    try:
        return await executions.iniciar(body, **execution_options(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc))


@app.get("/api/ejecuciones/{solicitud_id}")
def obtener_objetivo(solicitud_id: str):
    executions.limpiar()
    data = executions.obtener(solicitud_id)
    if data is None:
        raise HTTPException(404, "Ejecución no encontrada en el historial configurado. Consulta el historial remoto antes de repetir.")
    return data


@app.get("/api/proveedores")
async def listar_proveedores():
    return await consultar("terceros", {"operacion":"listar_proveedores"})


@app.get("/api/ejecuciones")
def historial(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0)):
    return {"persistence": "postgresql" if executions.STORE and not executions.STORE.sqlite_path else
            "sqlite_test" if executions.STORE else "memory", "items": executions.listar(limit, offset)}


@app.post("/api/ejecuciones/{solicitud_id}/cancelar")
async def cancelar_objetivo(solicitud_id: str):
    result = await executions.cancelar(solicitud_id)
    if result is None:
        raise HTTPException(404, "Ejecución no encontrada")
    return result


@app.get("/api/v1/flujos")
def flujos_configurables():
    return [f.model_dump() for f in definitions().values()]


@app.post("/api/v1/flujos/{flow_id}", status_code=202)
async def iniciar_flujo_configurable(flow_id: str, body: FlowRequest, request: Request):
    flow = definitions().get(flow_id)
    if not flow:
        raise HTTPException(404, "Flujo no registrado")
    try:
        validate_inputs(flow, body.inputs)
    except ValueError:
        raise HTTPException(422, "Entradas incompatibles con los pasos del flujo")
    async def runner(data, notify):
        return await run_flow(flow, data["inputs"], notify)
    try:
        return await executions.iniciar(body.model_dump(), runner=runner,
            operation="flow:" + flow_id, **execution_options(request))
    except ValueError as exc:
        raise HTTPException(409, str(exc))
