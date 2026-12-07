"use strict";
const $ = (id) => document.getElementById(id);
const state = { agents: [], connectionsChecked: false, response: null, report: null, busy: false, history: [], historyOffset: 0, historyLoaded: false, historyLoading: false };
const views = {
  panel: "Vista general",
  evaluar: "Nueva solicitud",
  flujos: "Flujos de trabajo",
  integracion: "Plan de integración",
  historial: "Historial",
};
const statuses = {
  registered: ["Sin comprobar", "muted"],
  not_configured: ["Sin configurar", "amber"],
  adapter_pending: ["Adaptador pendiente", "muted"],
  offline: ["Sin conexión", "red"],
  online: ["Contrato validado", "green"],
  degraded: ["Validación pendiente", "amber"],
  incompatible: ["Contrato incompatible", "red"],
  maintenance: ["En mantenimiento", "amber"],
  disabled: ["Desactivado", "muted"],
  sin_comprobar: ["Sin comprobar", "muted"],
  pendiente: ["Por integrar", "muted"],
  sin_configurar: ["Sin configurar", "amber"],
  responde: ["HTTP responde", "amber"],
  no_responde: ["No responde", "red"],
  error: ["Revisar conexión", "red"],
};
const sample =
  "Caso ficticio: una oficina universitaria comparte DNI y correos de estudiantes mediante un enlace público sin restricciones de acceso.";
function el(tag, text, cls) {
  const n = document.createElement(tag);
  if (text !== undefined && text !== null) n.textContent = String(text);
  if (cls) n.className = cls;
  return n;
}
function link(label, url) {
  try {
    const u = new URL(url, location.origin);
    if (!["http:", "https:"].includes(u.protocol)) return el("span", label);
    const a = el("a", label);
    a.href = u.href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    return a;
  } catch {
    return el("span", label);
  }
}
function badge(agent) {
  const key =
    agent.state || (agent.integracion === "pendiente" ? "pendiente" : agent.conectividad);
  // Reachability alone never proves authentication or a working operation.
  let presentation = statuses[key] || statuses.sin_comprobar;
  if (key === "degraded") {
    presentation = agent.conectividad === "responde" ? ["HTTP responde", "amber"]
      : agent.conectividad === "error" ? ["Error HTTP", "red"]
      : ["Sin sonda HTTP", "amber"];
  }
  const [label, cls] = presentation;
  return el("span", label, "pill " + cls);
}
function activate(view, focus = true) {
  if (!views[view]) view = "panel";
  document
    .querySelectorAll(".view")
    .forEach((n) => (n.hidden = n.id !== "view-" + view));
  document.querySelectorAll(".nav-item").forEach((n) => {
    const yes = n.dataset.view === view;
    n.classList.toggle("active", yes);
    if (yes) n.setAttribute("aria-current", "page");
    else n.removeAttribute("aria-current");
  });
  $("breadcrumb").textContent = views[view];
  document.title = "PIMS · " + views[view];
  $("nav-toggle").setAttribute("aria-expanded", "false");
  document.querySelector(".masthead").dataset.open = "false";
  if (view === "historial" && !state.historyLoaded) loadHistory();
  if (location.hash !== "#" + view) history.replaceState(null, "", "#" + view);
  if (focus) {
    const h = $("view-" + view).querySelector("h1");
    h.tabIndex = -1;
    h.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "instant" });
  }
}
function choose(id) {
  $("operation").value = id;
  updateOperation();
  activate("evaluar");
}
const functions = {
  riesgos: "Evaluación y tratamiento de riesgos",
  incidentes: "Análisis de incidentes de privacidad",
  terceros: "Proveedores y acuerdos de tratamiento",
  evidencias: "Cobertura e integridad del expediente",
  dsar: "Análisis normativo de derechos",
  consentimientos: "Gestión de consentimientos",
  privacy_coach: "Orientación técnica de privacidad",
  soa_studio: "Declaración de aplicabilidad",
};
function renderAgents() {
  const grid = $("agent-grid");
  const rows = [];
  const ordered = [...state.agents].sort((a, b) =>
    a.id === "riesgos" ? -1 : b.id === "riesgos" ? 1 : 0,
  );
  for (const a of ordered) {
    const card = el("article", null, "agent-card");
    const info = el("div", null, "agent-info");
    const title = el("div", null, "agent-title");
    const icon = el("span", a.sigla || "—", "agent-icon");
    icon.setAttribute("aria-hidden", "true");
    title.append(icon, el("h3", a.nombre || a.id));
    info.append(title, el("p", functions[a.id] || a.descripcion || "Especialidad sin describir"));
    const status = el("div", null, "card-top");
    status.append(badge(a));
    const integration = a.adapter_implemented ? "Adaptador HTTP" : "Contrato local";
    status.append(el("small", integration + (a.configurado ? " · URL definida" : "")));
    if (a.last_operation_at) status.append(el("small", "Última operación: " + formatDate(a.last_operation_at)));
    const actions = el("div", null, "card-bottom");
    const more = el("button", "Ver detalle", "text-button");
    more.type = "button";
    more.setAttribute("aria-label", "Ver detalle de " + (a.nombre || a.id));
    more.addEventListener("click", () => detail(a));
    if (a.operacion) {
      const prepare = el("button", "Preparar solicitud →", "text-button");
      prepare.type = "button";
      prepare.setAttribute("aria-label", "Preparar solicitud para " + (a.nombre || a.id));
      prepare.addEventListener("click", () => choose(a.id));
      actions.append(prepare);
    }
    actions.append(more);
    card.append(info, status, actions);
    rows.push(card);
  }
  grid.replaceChildren(...(rows.length ? rows : [el("p", "No hay agentes registrados.", "empty-state")]));
  grid.setAttribute("aria-busy", "false");
  $("count-agents").textContent = String(state.agents.length);
  $("count-adapters").textContent = String(state.agents.filter(a => a.adapter_implemented).length);
  $("count-online").textContent = state.connectionsChecked ? String(state.agents.filter(a => a.conectividad === "responde").length) : "—";
  renderPlan();
}
function detail(a) {
  const root = $("agent-detail");
  root.replaceChildren(
    el("span", a.sigla, "agent-icon"),
    el("h2", a.nombre),
    badge(a),
    el("p", a.descripcion),
  );
  root.querySelector("h2").id = "agent-detail-title";
  const dl = el("dl");
  for (const [label, value] of [
    ["Integración", a.adapter_implemented ? "Adaptador implementado" : "Adaptador pendiente"],
    ["URL del servicio", a.configurado ? "Definida; no acredita disponibilidad" : "Pendiente de configurar"],
    ["Última comprobación", a.detalle || "Sin comprobación de conectividad en esta sesión"],
    ["Última operación", a.last_operation_at ? formatDate(a.last_operation_at) : "Sin observaciones"],
    ["Resultado observado", a.operation_succeeded === true ? "Operación satisfactoria observada" : a.operation_succeeded === false ? "Última operación sin éxito" : "Sin comprobar"],
    ["Recibe", a.entrada || "No especificado"],
    ["Devuelve", a.salida],
    ["Siguiente conexión", a.siguiente_paso],
    ["Capacidades declaradas", (a.capabilities || []).join(", ")],
    ["Contrato local", a.contract_version || "Pendiente"],
    ["Commit inspeccionado", a.source_commit || "Sin fijar"],
    ["Contrato remoto", a.contract_validated ? "Validado" : "No validado por la sonda HTTP"],
  ])
    dl.append(el("dt", label), el("dd", value || "No especificado"));
  root.append(dl, link("Revisar repositorio ↗", a.repositorio));
  $("agent-dialog").showModal();
}
function renderPlan() {
  const titles = {
    1: "01 · Consolidar Riesgos V3",
    2: "02 · Validar Incidentes y el primer flujo",
    3: "03 · Incorporar evidencias y proveedores",
    4: "04 · Derechos y consentimientos",
    5: "05 · Revisión técnica y aplicabilidad",
  };
  const root = $("integration-plan");
  root.replaceChildren();
  for (const phase of [1, 2, 3, 4, 5]) {
    const section = el("section", null, "plan-phase");
    section.append(el("h2", titles[phase]));
    for (const a of state.agents.filter((a) => a.fase === phase)) {
      const row = el("article", null, "plan-row");
      const title = el("div");
      title.append(el("h3", a.nombre), badge(a));
      row.append(
        title,
        el("p", a.siguiente_paso),
        link("Repositorio ↗", a.repositorio),
      );
      section.append(row);
    }
    root.append(section);
  }
}
async function loadCatalog() {
  try {
    const r = await fetch("/api/agentes");
    if (!r.ok) throw Error(httpError(r, "No se pudo consultar el catálogo."));
    state.agents = await r.json();
    renderAgents();
    $("server-dot").className = "ok";
    $("server-label").textContent = "Orquestador activo";
  } catch (error) {
    $("agent-grid").setAttribute("aria-busy", "false");
    $("agent-grid").replaceChildren(el("p", "Catálogo no disponible. Recarga para volver a consultar.", "empty-state"));
    $("server-dot").className = "error";
    $("server-label").textContent = "Catálogo no disponible";
    $("connection-notice").textContent =
      error.message || "No se pudo cargar el catálogo. Recarga para volver a consultar.";
  }
}
async function checkConnections() {
  const b = $("check-connections");
  b.disabled = true;
  b.textContent = "Comprobando…";
  try {
    const r = await fetch("/api/agentes/estado");
    if (!r.ok) throw Error(httpError(r, "No se pudo comprobar la conectividad."));
    const data = await r.json();
    state.agents = data.agentes;
    state.connectionsChecked = true;
    renderAgents();
    $("connection-notice").textContent =
      "Comprobado a las " +
      new Date(data.comprobado).toLocaleTimeString("es-PE") +
      ". HTTP responde confirma conectividad; prueba una evaluación para verificar modelo y persistencia.";
  } catch (error) {
    $("connection-notice").textContent =
      error.message || "No se pudo comprobar la conectividad. Verifica que el orquestador siga activo.";
  } finally {
    b.disabled = false;
    b.textContent = "Comprobar conexiones";
  }
}
function updateOperation() {
  const op = $("operation").value;
  $("description-error").textContent = "";
  $("description").removeAttribute("aria-invalid");
  $("description").setCustomValidity("");
  $("risk-fields").hidden = ["incidentes", "dsar"].includes(op);
  $("provider-fields").hidden = op !== "objetivo";
  $("provider-id").disabled = op !== "objetivo";
  $("flow-caution").hidden = !["flujo", "objetivo"].includes(op);
  $("description").maxLength = op === "riesgos" ? 5000 : op === "dsar" ? 4000 : 2000;
  const help = {
    dsar: "Consulta normativa con evidencias y citas. Requiere credencial de servicio; el análisis no aprueba una solicitud de derechos.",
    objetivo:
      "Una solicitud coordina Incidentes, Terceros, Evidencias y Riesgos. Los resultados se atribuyen a cada agente; las conexiones ausentes quedan pendientes.",
    riesgos:
      "Envía el caso a V3 y devuelve su evaluación. El agente conserva el resultado en su propia base.",
    incidentes:
      "Envía la descripción al servicio de Incidentes. Debe estar ejecutándose y configurado en el orquestador.",
    flujo:
      "Coordina Incidentes → Riesgos: la respuesta del primer agente se añade como contexto a la evaluación.",
  };
  $("operation-help").textContent = help[op];
  updateDescriptionCount();
  const routes = {
    dsar: [["Orquestador", "Valida el caso."], ["DSAR", "Recupera evidencia normativa y devuelve una respuesta para revisión."]],
    objetivo: [
      ["Incidentes", "Analiza el evento descrito."],
      ["Terceros", "Consulta proveedor, DPA y su matriz 4×4."],
      ["Evidencias", "Consulta cobertura e integridad del expediente UNSA."],
      [
        "Riesgos",
        "Usa las respuestas anteriores como contexto. Se consolida un informe.",
      ],
    ],
    riesgos: [
      ["Orquestador", "Valida y envía tu solicitud."],
      [
        "Riesgos V3",
        "Consulta fuentes, analiza y guarda la evaluación con IA.",
      ],
      ["Resultado", "Devuelve el análisis para tu revisión."],
    ],
    incidentes: [
      ["Orquestador", "Envía el escenario al servicio de Incidentes."],
      ["Incidentes", "Analiza el evento con sus propias herramientas."],
      ["Resultado", "Devuelve la respuesta del agente."],
    ],
    flujo: [
      ["Incidentes", "Primer análisis del evento."],
      ["Riesgos V3", "Recibe el escenario y el contexto de Incidentes."],
      ["Consolidación", "Reúne los resultados; se detiene si falla un paso."],
    ],
  };
  $("route-list").replaceChildren(
    ...routes[op].map(([title, subtitle]) => {
      const li = el("li", title);
      li.append(el("small", subtitle));
      return li;
    }),
  );
}
function addList(root, title, values) {
  if (!Array.isArray(values) || !values.length) return;
  const box = el("section", null, "result-block");
  box.append(el("h3", title));
  const ul = el("ul");
  values.forEach((v) =>
    ul.append(el("li", typeof v === "string" ? v : JSON.stringify(v))),
  );
  box.append(ul);
  root.append(box);
}
function renderResult(response, seconds) {
  state.response = response;
  state.report = null;
  const root = $("result-content");
  root.replaceChildren();
  $("result-panel").hidden = false;
  $("raw-result").textContent = JSON.stringify(response, null, 2);
  const steps = Array.isArray(response.pasos) ? response.pasos : [response];
  $("result-title").textContent =
    response.estado === "completado"
      ? "Solicitud completada"
      : response.estado === "parcial"
        ? "Informe parcial: revisa los pendientes"
        : "La solicitud necesita atención";
  root.append(
    el(
      "p",
      "Duración: " +
        seconds +
        " s" +
        (response.solicitud_id ? " · Solicitud " + response.solicitud_id : ""),
      "quiet",
    ),
  );
  const metadata = el("dl", null, "trace-meta");
  for (const [label, key] of [["Operación", "operation"], ["Actualización", "actualizado"], ["Estado", "status"], ["Solicitud", "request_id"], ["Ejecución", "execution_id"], ["Correlación", "correlation_id"]]) {
    if (response[key] !== undefined && response[key] !== null)
      metadata.append(el("dt", label), el("dd", key === "actualizado" ? formatDate(response[key]) : response[key]));
  }
  root.append(metadata);
  if (response.error) root.append(el("p", response.error, "result-alert"));
  addList(root, "Avisos de seguimiento", response.warnings);
  for (const s of steps) {
    const row = el("div", null, "trace-step");
    const a = state.agents.find((a) => a.id === s.agente);
    row.append(
      el("strong", a ? a.nombre : s.agente || "Servicio"),
      el(
        "span",
        s.estado || "error",
        "pill " + (s.estado === "completado" ? "green" : "red"),
      ),
    );
    root.append(row);
    if (s.error) root.append(el("p", s.error, "result-alert"));
  }
  if (response.objetivo) {
    const box = el("section", null, "result-block");
    box.append(el("h3", "Trabajo realizado en conjunto"));
    const total = (response.resumen?.agentes_con_resultado || []).length;
    box.append(
      el(
        "p",
        total +
          " de 4 agentes aportaron un resultado. " +
          (response.resumen?.colaboracion_efectiva
            ? "Riesgos recibió contexto de otros agentes."
            : "No se pudo completar el intercambio entre agentes."),
      ),
    );
    addList(
      box,
      "Información compartida",
      (response.intercambios || []).map(
        (x) => x.origen + " → " + x.destino + ": " + x.uso,
      ),
    );
    addList(
      box,
      "Acciones pendientes",
      (response.pendientes || []).map((x) => x.agente + ": " + x.accion),
    );
    root.append(box);
    for (const step of steps.filter(
      (x) =>
        ["terceros", "evidencias"].includes(x.agente) &&
        x.estado === "completado",
    )) {
      const d = el("details");
      d.append(
        el(
          "summary",
          step.agente === "terceros"
            ? "Ficha del proveedor y DPA consultados"
            : "Cobertura e integridad consultadas",
        ),
      );
      d.append(el("pre", JSON.stringify(step.resultado, null, 2)));
      root.append(d);
    }
  }
  if (response.mensaje) root.append(el("p", response.mensaje, "quiet"));
  const rs = steps.find(
    (s) => s.agente === "riesgos" && s.estado === "completado",
  );
  const q = rs && rs.resultado;
  if (q && typeof q === "object" && !Array.isArray(q)) {
    const summary = el("div", null, "result-summary");
    for (const [value, label] of [
      [
        q.puntaje !== undefined ? q.puntaje + "/25" : "Sin cifra",
        "Valoración inicial · " + (q.nivel || "Sin nivel"),
      ],
      [
        q.reporte_ia_generado ? "Generado con IA" : "Sin reporte IA",
        q.modelo || "Consulta la respuesta completa",
      ],
      [
        q.experimento_id ? "Guardada en V3" : "Sin ID de guardado",
        q.experimento_id || "Verifica la persistencia",
      ],
    ]) {
      const cell = el("div");
      cell.append(el("strong", value), el("span", label));
      summary.append(cell);
    }
    root.append(summary);
    const ia = q.analisis_ia || {};
    if (ia.justificacion) {
      const box = el("section", null, "result-block");
      box.append(el("h3", "Justificación"), el("p", ia.justificacion, "quiet"));
      root.append(box);
    }
    if (Array.isArray(ia.riesgos_identificados)) {
      const box = el("section", null, "result-block");
      box.append(el("h3", "Riesgos y medidas propuestas"));
      for (const risk of ia.riesgos_identificados) {
        const item = el("article", null, "finding");
        if (typeof risk === "string") item.append(el("strong", risk));
        else if (risk) {
          item.append(el("strong", risk.riesgo || "Riesgo identificado"));
          for (const [label, key] of [
            ["Hecho declarado", "evidencia"],
            ["Medida propuesta", "medida_concreta"],
            ["Verificación", "verificacion"],
          ])
            if (risk[key]) item.append(el("p", label + ": " + risk[key]));
        }
        box.append(item);
      }
      root.append(box);
    }
    addList(root, "Recomendaciones", ia.recomendaciones);
    addList(root, "Aspectos pendientes de revisión", q.avisos_revision);
    addList(root, "Alertas de contenido", q.alertas_contenido);
    root.append(
      el(
        "p",
        "Distingue hechos descritos de supuestos del modelo. Una cita cotejada acredita su procedencia textual, no confirma por sí sola un incumplimiento.",
        "result-alert",
      ),
    );
    if (Array.isArray(q.fuentes_rag) && q.fuentes_rag.length) {
      const d = el("details");
      d.append(el("summary", q.fuentes_rag.length + " fuentes recuperadas"));
      const ul = el("ul");
      q.fuentes_rag.forEach((f) =>
        ul.append(
          el(
            "li",
            (f.archivo || "Fuente") + (f.pagina ? " · página " + f.pagina : ""),
          ),
        ),
      );
      d.append(ul);
      root.append(d);
    }
    const a = state.agents.find((a) => a.id === "riesgos");
    if (a && a.interfaz_url)
      root.append(
        link(
          "Abrir V3 para consultar historial y editar planes ↗",
          a.interfaz_url,
        ),
      );
    if (typeof q.reporte_texto === "string" && q.reporte_texto)
      state.report = q.reporte_texto;
  } else if (steps.some((s) => s.estado === "completado"))
    root.append(
      el(
        "p",
        "El agente respondió. Su resultado especializado está disponible en la respuesta JSON completa y en la descarga.",
        "quiet",
      ),
    );
  if (response.informe_integrado) state.report = response.informe_integrado;
  $("download-report").hidden = !state.report;
}
async function execute(event) {
  event.preventDefault();
  if (state.busy) return;
  const op = $("operation").value;
  const description = $("description").value.trim();
  if (
    description.length < 10 ||
    description.length > $("description").maxLength
  ) {
    $("description-error").textContent = "Escribe entre 10 y " + $("description").maxLength + " caracteres.";
    $("description").setAttribute("aria-invalid", "true");
    $("description").setCustomValidity($("description-error").textContent);
    $("description").reportValidity();
    return;
  }
  $("description").setCustomValidity("");
  const risk = {
    descripcion: description,
    probabilidad: Number($("probability").value),
    impacto: Number($("impact").value),
    rol_privacidad: $("privacy-role").value,
    exigir_ia: $("require-ai").checked,
  };
  const url =
    op === "flujo"
      ? "/api/flujos/incidente-riesgo"
      : "/api/agentes/" + op + "/ejecutar";
  const payload =
    op === "flujo"
      ? risk
      : {
          entrada:
            op === "riesgos" ? risk : op === "dsar" ? {case: description, scope: "normativa"} : { descripcion_evento: description },
        };
  const signature = JSON.stringify({op, payload, provider: $("provider-id").value});
  if (!state.pendingRequest || state.pendingRequest.signature !== signature) {
    const bytes = new Uint8Array(16);
    crypto.getRandomValues(bytes);
    state.pendingRequest = {signature, key: Array.from(bytes, x => x.toString(16).padStart(2, "0")).join("")};
  }
  const requestHeaders = {"Content-Type": "application/json", "Idempotency-Key": state.pendingRequest.key};
  state.busy = true;
  $("request-form").setAttribute("aria-busy", "true");
  $("execute").disabled = true;
  $("execute").textContent = "Solicitud en curso…";
  $("result-panel").hidden = true;
  $("live-progress").hidden = true;
  const started = performance.now();
  const status = $("execution-status");
  status.hidden = false;
  status.className = "execution-status";
  const update = () => {
    status.textContent =
      "Solicitud enviada. Esperando respuesta " +
      (["flujo", "objetivo"].includes(op) ? "de los agentes" : "del agente") +
      "… " +
      Math.round((performance.now() - started) / 1000) +
      " s. No cierres esta página.";
  };
  update();
  status.focus({preventScroll: true});
  status.scrollIntoView({block: "nearest", behavior: "instant"});
  const ticker = setInterval(update, 1000);
  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(),
    ["flujo", "objetivo"].includes(op) ? 660000 : 310000,
  );
  try {
    let response;
    if (op === "objetivo") {
      const provider = $("provider-id").value.trim();
      const jobBody = {
        ...risk,
        proveedor_id: provider ? Number(provider) : null,
      };
      const r = await fetch("/api/ejecuciones", {
        method: "POST",
        headers: requestHeaders,
        body: JSON.stringify(jobBody),
        signal: controller.signal,
      });
      response = await r.json();
      if (!r.ok)
        throw Error(
          r.status === 429 ? httpError(r) : typeof response.detail === "string"
            ? response.detail
            : "No se pudo iniciar el objetivo.",
        );
      const id = response.solicitud_id;
      $("live-progress").hidden = false;
      while (["en_curso", "en_cola", "esperando_remoto"].includes(response.estado) || ["running", "waiting_remote_job"].includes(response.status)) {
        renderLive(response);
        await new Promise((resolve) => setTimeout(resolve, 2000));
        const poll = await fetch("/api/ejecuciones/" + encodeURIComponent(id), {
          signal: controller.signal,
        });
        const snapshot = await poll.json();
        if (!poll.ok)
          throw Error(
            poll.status === 429 ? httpError(poll) : typeof snapshot.detail === "string"
              ? snapshot.detail
              : "Se perdió la ejecución. Revisa los agentes antes de repetir.",
          );
        response = snapshot;
      }
      renderLive(response);
    } else {
      const r = await fetch(url, {
        method: "POST",
        headers: requestHeaders,
        body: JSON.stringify(payload),
        signal: controller.signal,
      });
      response = await r.json();
      if (!r.ok)
        throw Error(
          r.status === 429 ? httpError(r) : typeof response.detail === "string"
            ? response.detail
            : "El servidor rechazó la solicitud. Revisa los datos o la conexión.",
        );
      if (r.status === 202 && response.solicitud_id) {
        const id = response.solicitud_id;
        let retryMs = Math.max(2000, (Number(r.headers.get("Retry-After")) || 5) * 1000);
        while (["en_curso", "en_cola", "esperando_remoto"].includes(response.estado) || ["running", "waiting_remote_job"].includes(response.status)) {
          await new Promise((resolve) => setTimeout(resolve, Math.min(retryMs, 15000)));
          const poll = await fetch("/api/ejecuciones/" + encodeURIComponent(id), {
            signal: controller.signal,
          });
          const snapshot = await poll.json();
          if (!poll.ok)
            throw Error(
              poll.status === 429 ? httpError(poll) : typeof snapshot.detail === "string"
                ? snapshot.detail
                : "No se pudo consultar el estado del trabajo asíncrono.",
            );
          response = snapshot;
          const nextRetry = Number(poll.headers.get("Retry-After"));
          if (nextRetry > 0) retryMs = nextRetry * 1000;
        }
      }
    }
    const seconds = Math.round((performance.now() - started) / 1000);
    renderResult(response, seconds);
    state.pendingRequest = null;
    status.className =
      "execution-status" + (response.estado === "completado" ? "" : " error");
    status.textContent =
      response.estado === "completado"
        ? "Respuesta recibida en " +
          seconds +
          " s. Revisa el resultado antes de utilizarlo."
        : "La ejecución no se completó. Consulta el paso y el error que aparecen debajo.";
  } catch (error) {
    status.className = "execution-status error";
    status.textContent =
      error.name === "AbortError"
        ? "Se agotó la espera del navegador. El agente podría seguir procesando; revisa el historial de V3 antes de repetir la solicitud."
        : error instanceof TypeError
          ? "Se perdió la conexión con el orquestador. Revisa su terminal y el historial del agente antes de repetir."
          : error.message;
  } finally {
    clearInterval(ticker);
    clearTimeout(timeout);
    state.busy = false;
    $("request-form").setAttribute("aria-busy", "false");
    $("execute").disabled = false;
    $("execute").textContent = "Ejecutar solicitud →";
  }
}
function download(content, filename, type) {
  if (!content) return;
  const url = URL.createObjectURL(new Blob([content], { type }));
  const a = el("a");
  a.href = url;
  a.download = filename;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
document
  .querySelectorAll("[data-view]")
  .forEach((b) => b.addEventListener("click", () => activate(b.dataset.view)));
window.addEventListener("hashchange", () => activate(location.hash.slice(1)));
$("new-request").addEventListener("click", () => choose("objetivo"));
$("open-flow").addEventListener("click", () => choose("objetivo"));
$("operation").addEventListener("change", updateOperation);
$("example").addEventListener("click", () => {
  $("description").value = sample;
  $("description").setCustomValidity("");
  $("description").removeAttribute("aria-invalid");
  $("description-error").textContent = "";
  updateDescriptionCount();
});
$("description").addEventListener("input", () => {
  $("description").setCustomValidity("");
  $("description").removeAttribute("aria-invalid");
  $("description-error").textContent = "";
  updateDescriptionCount();
});
for (const id of ["description", "provider-id"]) $(id).addEventListener("invalid", () => {
  $(id).setAttribute("aria-invalid", "true");
  $(id === "description" ? "description-error" : "provider-error").textContent = id === "description"
    ? "Escribe entre 10 y " + $("description").maxLength + " caracteres."
    : "Introduce un ID entero mayor o igual a 1, o deja el campo vacío.";
});
$("provider-id").addEventListener("input", () => {
  $("provider-id").removeAttribute("aria-invalid"); $("provider-error").textContent = "";
});
$("nav-toggle").addEventListener("click", () => {
  const open = $("nav-toggle").getAttribute("aria-expanded") !== "true";
  $("nav-toggle").setAttribute("aria-expanded", String(open));
  document.querySelector(".masthead").dataset.open = String(open);
});
document.addEventListener("keydown", event => {
  if (event.key === "Escape" && $("nav-toggle").getAttribute("aria-expanded") === "true") {
    $("nav-toggle").setAttribute("aria-expanded", "false");
    document.querySelector(".masthead").dataset.open = "false";
    $("nav-toggle").focus();
  }
});
$("request-form").addEventListener("submit", execute);
$("check-connections").addEventListener("click", checkConnections);
$("close-dialog").addEventListener("click", () => $("agent-dialog").close());
$("download-result").addEventListener("click", () =>
  download(
    JSON.stringify(state.response, null, 2),
    "pims-resultado.json",
    "application/json;charset=utf-8",
  ),
);
$("download-report").addEventListener("click", () =>
  download(state.report, "pims-reporte.txt", "text/plain;charset=utf-8"),
);
activate(location.hash.slice(1), false);
updateOperation();
loadCatalog();

function renderLive(data) {
  const root = $("live-steps");
  root.replaceChildren();
  for (const p of data.pasos || []) {
    const row = el("div", null, "trace-step");
    row.append(
      el("strong", p.titulo || p.agente),
      el(
        "span",
        p.estado,
        "pill " +
          (p.estado === "completado"
            ? "green"
            : p.estado === "en_curso"
              ? "amber"
              : "muted"),
      ),
    );
    if (p.error) row.append(el("span", p.error, "quiet"));
    root.append(row);
  }
}
$("load-providers").addEventListener("click", async () => {
  const button = $("load-providers");
  button.disabled = true;
  try {
    const r = await fetch("/api/proveedores");
    const data = await r.json();
    if (!r.ok) throw Error(httpError(r, "No se pudo consultar el catálogo."));
    if (data.estado !== "completado") throw Error(data.error || "No se pudo consultar el catálogo.");
    const select = $("provider-list");
    select.replaceChildren(el("option", "Selecciona un proveedor"));
    select.firstChild.value = "";
    for (const p of data.resultado) {
      const o = el("option", p.nombre + " · ID " + p.id);
      o.value = p.id;
      select.append(o);
    }
    select.hidden = false;
    $("provider-help").textContent = data.resultado.length
      ? "Selecciona el proveedor del incidente. No se elige automáticamente por similitud de nombre."
      : "El grupo de Terceros todavía no tiene proveedores registrados.";
  } catch (e) {
    $("provider-help").textContent = e.message;
  } finally {
    button.disabled = false;
  }
});
$("provider-list").addEventListener("change", () => {
  $("provider-id").value = $("provider-list").value;
});

function httpError(response, fallback = "El servidor rechazó la solicitud.") {
  if (response.status === 429) {
    const retry = response.headers.get("Retry-After");
    return "Se alcanzó un límite temporal. " + (retry && /^\d+$/.test(retry) ? "Espera al menos " + retry + " s antes de volver a intentar." : "Espera y vuelve a intentar.") + " No se ha repetido la solicitud automáticamente.";
  }
  if (response.status === 401) return "Se requiere autenticación. Recarga la página e inicia sesión.";
  if (response.status === 403) return "Tu rol no permite esta acción o el origen no está autorizado.";
  return fallback;
}
function updateDescriptionCount() {
  $("description-count").textContent = $("description").value.length + " / " + $("description").maxLength;
}
function formatDate(value) {
  if (value === null || value === undefined || value === "") return "Sin fecha";
  const date = new Date(typeof value === "number" ? value * 1000 : value);
  return Number.isNaN(date.getTime()) ? "Fecha no disponible" : date.toLocaleString("es-PE", {dateStyle: "short", timeStyle: "short"});
}
const executionStates = {
  running: ["En curso", "amber"],
  waiting_remote_job: ["Esperando trabajo remoto", "amber"],
  waiting_for_human: ["Espera humana", "amber"],
  agent_unconfigured: ["Agente no configurado", "muted"],
  adapter_pending: ["Adaptador pendiente", "muted"],
  waiting_for_agent: ["Pendiente de agente (histórico)", "muted"],
  completed: ["Completada", "green"],
  partially_completed: ["Parcial", "amber"],
  failed: ["Con errores", "red"],
  interrupted: ["Interrumpida", "amber"],
  cancelled: ["Cancelada", "muted"],
};
function operationName(operation) {
  if (operation === "incidente_proveedor") return "Incidente con proveedor";
  if (operation === "incidente-riesgo") return "Incidentes → Riesgos";
  if (operation?.startsWith("agent:")) {
    const id = operation.slice(6);
    return state.agents.find(a => a.id === id)?.nombre || id;
  }
  return operation || "Operación sin especificar";
}
function confirmCancel() {
  const dialog = $("cancel-dialog");
  dialog.returnValue = "back";
  dialog.showModal();
  return new Promise(resolve => dialog.addEventListener("close", () => resolve(dialog.returnValue === "confirm"), {once: true}));
}
function renderHistory() {
  const root = $("history-list");
  const filter = $("history-status").value;
  const items = state.history.filter(item => filter === "all" || item.status === filter || item.estado_canonico === filter);
  $("history-count").textContent = items.length + " de " + state.history.length + " en esta página";
  if (!items.length) {
    root.replaceChildren(el("p", state.history.length ? "No hay solicitudes con este estado en esta página." : "Aún no hay ejecuciones. Crea una solicitud para comenzar.", "empty-state"));
    return;
  }
  const wrap = el("div", null, "table-scroll");
  const table = el("table");
  table.setAttribute("role", "table");
  table.append(el("caption", "Solicitudes · las fechas corresponden a la última actualización"));
  const head = el("thead"); const headRow = el("tr");
  for (const title of ["Solicitud / agente", "Estado", "Actualización", "Acciones"]) {
    const cell = el("th", title); cell.scope = "col"; headRow.append(cell);
  }
  head.append(headRow); table.append(head);
  const body = el("tbody");
  for (const item of items) {
    const row = el("tr");
    const cells = ["Solicitud / agente", "Estado", "Actualización", "Acciones"].map(label => {
      const cell = el("td"); cell.dataset.label = label; row.append(cell); return cell;
    });
    cells[0].append(el("strong", operationName(item.operation)), el("small", item.solicitud_id || "Sin identificador"));
    const canonical = item.estado_canonico || item.status;
    const [label, color] = executionStates[canonical] || executionStates[item.status] || [item.status || item.estado || "Sin estado", "muted"];
    cells[1].append(el("span", label, "pill " + color));
    const date = el("time", formatDate(item.actualizado));
    if (typeof item.actualizado === "number" && Number.isFinite(item.actualizado)) date.dateTime = new Date(item.actualizado * 1000).toISOString();
    cells[2].append(date);
    const open = el("button", "Ver resultado →", "text-button");
    open.type = "button";
    open.setAttribute("aria-label", "Ver resultado de " + operationName(item.operation) + " " + (item.solicitud_id || ""));
    open.addEventListener("click", async () => {
      open.disabled = true;
      try {
        const response = await fetch("/api/ejecuciones/" + encodeURIComponent(item.solicitud_id));
        if (!response.ok) throw Error(httpError(response, "Resultado no disponible. Actualiza el historial."));
        if (!state.busy) {
          $("execution-status").hidden = true;
          $("live-progress").hidden = true;
        }
        renderResult(await response.json(), "—");
        activate("evaluar", false);
        $("result-panel").focus({preventScroll: true});
        $("result-panel").scrollIntoView({block: "start", behavior: "instant"});
      } catch (error) { $("history-notice").textContent = error.message; }
      finally { open.disabled = false; }
    });
    cells[3].append(open);
    const actions = Array.isArray(item.acciones_disponibles)
      ? item.acciones_disponibles
      : (["running", "waiting_remote_job"].includes(item.status) ? ["ver", "cancelar"] : ["ver"]);
    if (actions.includes("conciliar")) {
      const reconcile = el("button", "Conciliar estado remoto", "text-button");
      reconcile.type = "button";
      reconcile.addEventListener("click", async () => {
        reconcile.disabled = true;
        try {
          const response = await fetch("/api/ejecuciones/" + encodeURIComponent(item.solicitud_id) + "/conciliar", {method: "POST"});
          const data = await response.json().catch(() => ({}));
          if (!response.ok) throw Error(typeof data.detail === "string" ? data.detail : httpError(response, "No se pudo conciliar el trabajo remoto."));
          await loadHistory();
          $("history-notice").textContent = "Conciliación completada. Estado actual: " + (executionStates[data.estado_canonico || data.status]?.[0] || data.status) + ".";
        } catch (error) { $("history-notice").textContent = error.message; }
        finally { reconcile.disabled = false; }
      });
      cells[3].append(reconcile);
    }
    if (actions.includes("cancelar")) {
      const cancelLabel = item.status === "waiting_remote_job" ? "Cancelar trabajo remoto" : "Detener espera local";
      const cancel = el("button", cancelLabel, "text-button");
      cancel.type = "button";
      cancel.addEventListener("click", async () => {
        if (!await confirmCancel()) return;
        cancel.disabled = true;
        try {
          const response = await fetch("/api/ejecuciones/" + encodeURIComponent(item.solicitud_id) + "/cancelar", {method: "POST"});
          const data = await response.json().catch(() => ({}));
          if (!response.ok) throw Error(typeof data.detail === "string" ? data.detail : httpError(response, "No se pudo cancelar; verifica permisos y estado."));
          await loadHistory();
          if (response.status === 202 || data.cancelacion_remota_confirmada === false) {
            $("history-notice").textContent = data.mensaje || "Cancelación solicitada, pero la inferencia remota ya estaba en curso. Sigue conciliando hasta estado terminal.";
          } else if (data.status === "cancelled") {
            $("history-notice").textContent = data.mensaje || "Solicitud cancelada correctamente.";
          } else {
            $("history-notice").textContent = data.mensaje || "Estado actualizado tras solicitar cancelación.";
          }
        } catch (error) { $("history-notice").textContent = error.message; }
        finally { cancel.disabled = false; }
      });
      cells[3].append(cancel);
    }
    body.append(row);
  }
  table.append(body); wrap.append(table); root.replaceChildren(wrap);
}
async function loadHistory() {
  if (state.historyLoading) return;
  state.historyLoading = true;
  const root = $("history-list");
  const previousOffset = state.historyDisplayedOffset || 0;
  root.setAttribute("aria-busy", "true");
  $("load-history").disabled = true;
  $("load-history").textContent = "Actualizando…";
  $("history-prev").disabled = true; $("history-next").disabled = true;
  try {
    const response = await fetch("/api/ejecuciones?limit=20&offset=" + state.historyOffset);
    if (!response.ok) throw Error(httpError(response, "No se pudo consultar el historial autorizado."));
    const data = await response.json();
    state.history = data.items;
    state.historyLoaded = true;
    state.historyDisplayedOffset = state.historyOffset;
    $("history-notice").textContent = data.persistence === "memory"
      ? "Historial temporal: se pierde al reiniciar. Filtro aplicado a la página actual."
      : "Historial persistente. Concilia ejecuciones interrumpidas antes de repetir. Filtro aplicado a la página actual.";
    renderHistory();
    $("history-page").textContent = "Página " + (state.historyOffset / 20 + 1);
    const flows = await fetch("/api/v1/flujos");
    if (flows.ok) $("configured-flows").replaceChildren(...(await flows.json()).map(f =>
      el("p", f.id + " · " + f.steps.map(step => step.agent).join(" → ") + " · paralelismo máximo " + f.max_parallel)));
  } catch (error) {
    state.historyOffset = previousOffset;
    $("history-notice").textContent = error.message;
  } finally {
    root.setAttribute("aria-busy", "false");
    $("load-history").disabled = false;
    $("load-history").textContent = "Actualizar historial";
    $("history-prev").disabled = state.historyOffset === 0;
    $("history-next").disabled = state.history.length < 20;
    state.historyLoading = false;
  }
}
$("load-history").addEventListener("click", loadHistory);
$("history-status").addEventListener("change", renderHistory);
$("history-prev").addEventListener("click", () => { state.historyOffset = Math.max(0, state.historyOffset - 20); loadHistory(); });
$("history-next").addEventListener("click", () => { state.historyOffset += 20; loadHistory(); });
