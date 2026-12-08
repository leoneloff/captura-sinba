const state = {
  session: {
    archivo_pdf: "",
    consecutivo_inicial: null,
    mes_folio: "",
    anio_folio: "26",
    total_paginas: 0,
    fecha_carga: "",
    registros: [],
  },
  catalogos: {
    tipo_urgencia: ["1 - URGENCIA CALIFICADA", "2 - URGENCIA NO CALIFICADA"],
    motivo_atencion: [
      "1 - ACCIDENTES, ENVENENAMIENTO Y VIOLENCIAS",
      "2 - MÉDICA",
      "3 - GINECO-OBSTÉTRICA",
      "4 - PEDIÁTRICA",
    ],
    tipo_cama: ["1 - CAMA DE OBSERVACIÓN", "2 - CAMA DE CHOQUE", "3 - SIN CAMA"],
    alta_por: [
      "1 - HOSPITALIZACIÓN",
      "2 - CONSULTA EXTERNA",
      "3 - TRASLADO A OTRA UNIDAD",
      "4 - DOMICILIO",
      "5 - DEFUNCIÓN",
      "6 - FUGA",
      "7 - VOLUNTAD PROPIA",
      "8 - OTRO",
    ],
    si_no: ["1 - SI", "2 - NO"],
    sexo: ["1 - MASCULINO", "2 - FEMENINO", "9 - SE IGNORA"],
    lgbt: ["1 - SI", "2 - NO", "8 - NO APLICA", "9 - SE IGNORA"],
    derechohabiencia: [
      "0 - NINGUNO",
      "1 - IMSS",
      "2 - ISSSTE",
      "3 - PEMEX",
      "4 - SEDENA",
      "5 - SEMAR",
      "6 - OTRO",
      "8 - IMSS BIENESTAR",
      "9 - ISSFAM",
      "10 - SEGURO PRIVADO",
      "99 - SE IGNORA",
    ],
    mujer_edad_fertil: [
      "1 - EMBARAZO",
      "2 - PUERPERIO",
      "3 - NO ESTABA EMBARAZADA NI EN EL PUERPERIO",
      "8 - NO APLICA",
      "9 - SE IGNORA",
    ],
  },
  selectedFile: null,
  selectedPatientId: null,
  editingPatientId: null,
  filter: "todos",
  search: "",
  ollamaModel: "sinba-vl-fast",
  ollamaConnected: null,
  autoCollapsedChatOnce: false,
  chatMessages: [],
  busyFillId: null,
  busyAuditId: null,
  updateInfo: null,
  mesFolio: "",
  anioFolio: "26",
  termsLoaded: false,
  termsMandatoryOpen: false,
};

const THEME_STORAGE_KEY = "sinba_theme";
const MES_FOLIO_STORAGE_KEY = "sinba_mes_folio";
const ANIO_FOLIO_STORAGE_KEY = "sinba_anio_folio";
const TERMS_STORAGE_KEY = "sinba_terminos_aceptados";

function getCurrentTheme() {
  return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light";
}

function applyTheme(theme, persist = false) {
  const valid = theme === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", valid);
  if (persist) {
    try {
      localStorage.setItem(THEME_STORAGE_KEY, valid);
    } catch {}
  }
  const btn = $("btn-toggle-theme");
  if (btn) {
    if (valid === "dark") {
      btn.textContent = "☀️ Modo claro";
      btn.setAttribute("aria-label", "Cambiar a Modo claro");
    } else {
      btn.textContent = "🌙 Modo oscuro";
      btn.setAttribute("aria-label", "Cambiar a Modo oscuro");
    }
  }
}

function initTheme() {
  let saved = null;
  try {
    saved = localStorage.getItem(THEME_STORAGE_KEY);
  } catch {}
  const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
  const initial = saved === "light" || saved === "dark" ? saved : prefersDark ? "dark" : "light";
  applyTheme(initial, false);

  if (window.matchMedia) {
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onSystemChange = (e) => {
      try {
        const manual = localStorage.getItem(THEME_STORAGE_KEY);
        if (manual === "light" || manual === "dark") return;
      } catch {}
      applyTheme(e.matches ? "dark" : "light", false);
    };
    if (mq.addEventListener) mq.addEventListener("change", onSystemChange);
  }
}

const $ = (id) => document.getElementById(id);

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function showToast(title, body = "", type = "info", items = [], durationMs = 6500) {
  const container = $("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  const listHtml =
    items && items.length
      ? `<ul class="toast-list">${items.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>`
      : "";
  el.innerHTML = `
    <div class="toast-title">${escapeHtml(title)}</div>
    ${body ? `<div>${escapeHtml(body)}</div>` : ""}
    ${listHtml}
  `;
  container.appendChild(el);
  setTimeout(() => {
    el.style.opacity = "0";
    el.style.transition = "opacity 0.25s";
    setTimeout(() => el.remove(), 260);
  }, durationMs);
}

async function apiFetch(url, options = {}) {
  const resp = await fetch(url, options);
  const text = await resp.text();
  let data = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  if (!resp.ok) {
    throw new Error(data.detail || data.message || `Error HTTP ${resp.status}`);
  }
  return data;
}

function getPatientById(id) {
  return state.session.registros.find((r) => r.id === id) || null;
}

function getDefaultMesFolio() {
  return String(new Date().getMonth() + 1).padStart(2, "0");
}

function getDefaultAnioFolio() {
  return "26";
}

function normalizeMesFolio(val) {
  const dig = String(val ?? "").replace(/\D/g, "");
  if (!dig) return "";
  const num = Number(dig);
  if (num >= 1 && num <= 12) return String(num).padStart(2, "0");
  return "";
}

function normalizeAnioFolio(val) {
  const dig = String(val ?? "").replace(/\D/g, "");
  if (!dig) return "";
  return dig.length >= 4 ? dig.slice(-2) : dig.slice(-2).padStart(2, "0");
}

function getSelectedMesFolio() {
  const el = $("select-mes-folio");
  return normalizeMesFolio(el?.value) || state.mesFolio || getDefaultMesFolio();
}

function getSelectedAnioFolio() {
  const el = $("input-anio-folio");
  return normalizeAnioFolio(el?.value) || state.anioFolio || getDefaultAnioFolio();
}

function saveFolioPeriodToStorage(mm, aa) {
  try {
    if (mm) localStorage.setItem(MES_FOLIO_STORAGE_KEY, mm);
    if (aa) localStorage.setItem(ANIO_FOLIO_STORAGE_KEY, aa);
  } catch {}
}

function applyFolioPeriodUI(mm, aa, persist = false) {
  const mmClean = normalizeMesFolio(mm) || getDefaultMesFolio();
  const aaClean = normalizeAnioFolio(aa) || getDefaultAnioFolio();
  state.mesFolio = mmClean;
  state.anioFolio = aaClean;
  const selMes = $("select-mes-folio");
  const inpAnio = $("input-anio-folio");
  if (selMes) selMes.value = mmClean;
  if (inpAnio) inpAnio.value = aaClean;
  if (persist) saveFolioPeriodToStorage(mmClean, aaClean);
  updateFolioInitialPreview();
}

function initFolioPeriod() {
  let savedMes = "";
  let savedAnio = "";
  try {
    savedMes = normalizeMesFolio(localStorage.getItem(MES_FOLIO_STORAGE_KEY));
    savedAnio = normalizeAnioFolio(localStorage.getItem(ANIO_FOLIO_STORAGE_KEY));
  } catch {}
  applyFolioPeriodUI(savedMes || getDefaultMesFolio(), savedAnio || getDefaultAnioFolio(), true);
}

function calcularFolioPreview(consecutivo, mesFolio = null, anioFolio = null) {
  const mm = normalizeMesFolio(mesFolio) || getSelectedMesFolio();
  const aa = normalizeAnioFolio(anioFolio) || getSelectedAnioFolio();
  const dig = String(consecutivo ?? "").replace(/\D/g, "");
  if (!dig || Number(dig) <= 0) return `${mm}${aa}0...`;
  const num = Number(dig);
  const cola = num < 1000 ? `0${String(num).padStart(3, "0")}` : String(num).slice(-4).padStart(4, "0");
  return `${mm}${aa}${cola}`;
}

function updateFolioInitialPreview() {
  const val = $("input-folio-inicial")?.value || "";
  const mm = getSelectedMesFolio();
  const aa = getSelectedAnioFolio();
  const previewEl = $("folio-preview-val");
  if (previewEl) {
    previewEl.textContent = calcularFolioPreview(val, mm, aa);
  }
  const btnRecalc = $("btn-apply-folio-config");
  if (btnRecalc) {
    if ((state.session.registros || []).length > 0) {
      btnRecalc.classList.remove("hidden");
    } else {
      btnRecalc.classList.add("hidden");
    }
  }
}

function populateSelect(selectEl, options, currentVal = "") {
  selectEl.innerHTML = "";
  const emptyOpt = document.createElement("option");
  emptyOpt.value = "";
  emptyOpt.textContent = "— Seleccionar —";
  selectEl.appendChild(emptyOpt);

  const list = [...options];
  if (currentVal && !list.includes(currentVal)) {
    list.push(currentVal);
  }
  for (const opt of list) {
    const o = document.createElement("option");
    o.value = opt;
    o.textContent = opt;
    selectEl.appendChild(o);
  }
  selectEl.value = currentVal || "";
}

async function refreshStatus() {
  try {
    const data = await apiFetch("/api/status");
    if (data.catalogos) state.catalogos = data.catalogos;

    // Edge pill
    const pillEdge = $("pill-edge");
    const btnLaunch = $("btn-launch-edge");
    if (data.edge.conectado) {
      pillEdge.className = "status-pill ok";
      $("pill-edge-text").textContent = `Edge 9222 (${data.edge.total_pestanas} pestañas)`;
      btnLaunch.classList.add("hidden");
    } else {
      pillEdge.className = "status-pill err";
      $("pill-edge-text").textContent = "Edge 9222 desconectado";
      btnLaunch.classList.remove("hidden");
    }

    // SINBA tab pill
    const pillSinba = $("pill-sinba");
    if (data.edge.sinba_abierto) {
      pillSinba.className = "status-pill ok";
      $("pill-sinba-text").textContent = "SINBA abierto";
    } else if (data.edge.conectado) {
      pillSinba.className = "status-pill warn";
      $("pill-sinba-text").textContent = "Sin pestaña SINBA";
    } else {
      pillSinba.className = "status-pill";
      $("pill-sinba-text").textContent = "SINBA en espera";
    }

    // Ollama pill + models (100% opcional para PCs sin Ollama)
    const pillOllama = $("pill-ollama");
    const selModel = $("select-ollama-model");
    const prevModel = selModel.value;
    state.ollamaConnected = Boolean(data.ollama.conectado);
    if (data.ollama.conectado) {
      pillOllama.className = "status-pill ok";
      $("pill-ollama-text").textContent = `Ollama OK (${data.ollama.modelos.length})`;
      selModel.classList.remove("hidden");
      selModel.innerHTML = "";
      for (const m of data.ollama.modelos) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        selModel.appendChild(opt);
      }
      state.ollamaModel =
        prevModel && data.ollama.modelos.includes(prevModel)
          ? prevModel
          : data.ollama.modelo_default;
      selModel.value = state.ollamaModel;
      $("chat-model-label").textContent = `Modelo activo: ${state.ollamaModel}`;
    } else {
      pillOllama.className = "status-pill";
      $("pill-ollama-text").textContent = "Sin Ollama (opcional)";
      selModel.classList.add("hidden");
      $("chat-model-label").textContent = "Ollama no instalado en este equipo (opcional)";
      if (!state.autoCollapsedChatOnce) {
        $("workspace").classList.add("chat-collapsed");
        state.autoCollapsedChatOnce = true;
      }
    }

    // Local PDFs selector
    const selPdf = $("select-local-pdf");
    const prevPdf = selPdf.value;
    selPdf.innerHTML = `<option value="">— Seleccionar PDF local —</option>`;
    for (const p of data.pdfs_locales || []) {
      const opt = document.createElement("option");
      opt.value = p.nombre;
      opt.textContent = `${p.nombre} (${p.tamano_kb} KB)`;
      selPdf.appendChild(opt);
    }
    if (prevPdf) selPdf.value = prevPdf;
  } catch (err) {
    showToast("Error de estado", err.message, "err");
  }
}

async function loadSession() {
  try {
    const ses = await apiFetch("/api/session");
    state.session = ses;
    if (ses.registros && ses.registros.length > 0) {
      const sesMes = normalizeMesFolio(ses.mes_folio);
      const sesAnio = normalizeAnioFolio(ses.anio_folio);
      if (sesMes && sesAnio) {
        applyFolioPeriodUI(sesMes, sesAnio, true);
      }
    } else {
      const curMes = getSelectedMesFolio();
      const curAnio = getSelectedAnioFolio();
      if (ses.mes_folio !== curMes || ses.anio_folio !== curAnio) {
        syncFolioPeriodToSession(false, true).catch(() => {});
      }
    }
    if (ses.consecutivo_inicial && !$("input-folio-inicial").value) {
      $("input-folio-inicial").value = ses.consecutivo_inicial;
    }
    updateFolioInitialPreview();
    if (ses.registros.length && !getPatientById(state.selectedPatientId)) {
      state.selectedPatientId = ses.registros[0].id;
    }
    renderAll();
  } catch (err) {
    showToast("Error al cargar sesión", err.message, "err");
  }
}

function getDuplicateFoliosSet() {
  const counts = {};
  for (const r of state.session.registros) {
    if (r.folio) counts[r.folio] = (counts[r.folio] || 0) + 1;
  }
  return new Set(Object.keys(counts).filter((f) => counts[f] > 1));
}

function renderBatchHeader() {
  const regs = state.session.registros || [];
  const mm = normalizeMesFolio(state.session.mes_folio) || getSelectedMesFolio();
  const aa = normalizeAnioFolio(state.session.anio_folio) || getSelectedAnioFolio();
  $("batch-filename").textContent = state.session.archivo_pdf || "Sin PDF cargado";
  $("batch-meta").textContent = state.session.archivo_pdf
    ? `Prefijo ${mm}${aa}0... · Inicio Estadística: #${state.session.consecutivo_inicial || "—"} · Cargado ${state.session.fecha_carga || ""} · Folio PDF ignorado`
    : `Prefijo activo ${mm}${aa}0... · Carga un PDF para iniciar`;

  $("kpi-total").textContent = regs.length;
  $("kpi-listos").textContent = regs.filter((r) => r.estado === "Listo").length;
  $("kpi-pendientes").textContent = regs.filter((r) => r.estado === "Pendiente").length;
  $("kpi-manual").textContent = regs.filter((r) => r.estado === "Requiere revisión manual" || r.pausado_en_paciente).length;
  $("kpi-llenados").textContent = regs.filter((r) => r.estado === "Llenado").length;
  updateFolioInitialPreview();
}

function renderChatContext() {
  const p = getPatientById(state.selectedPatientId);
  if (!p) {
    $("chat-context-value").textContent = "Ningún expediente seleccionado";
    return;
  }
  const ceTxt = p.requiere_causa_externa ? " · Causa Ext: X589/9999" : "";
  $("chat-context-value").textContent = `Pág ${p.pagina} · Folio ${p.folio || "—"} · ${p.paciente || "SIN NOMBRE"} · ${p.cie10 || "SIN CIE"}${ceTxt}`;
}

function renderTable() {
  const tbody = $("patients-tbody");
  const allRegs = state.session.registros || [];
  if (!allRegs.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="empty-state">
          Ingresa el <strong>folio consecutivo inicial de Estadística</strong> (ej. 172) y selecciona un PDF de Hoja Diaria para extraer los registros.
        </td>
      </tr>
    `;
    return;
  }

  const dups = getDuplicateFoliosSet();
  const q = state.search.trim().toUpperCase();
  const filtered = allRegs.filter((r) => {
    if (state.filter === "alertas") {
      const hasWarnOrErr = (r.alertas || []).some((a) => a.nivel === "error" || a.nivel === "warning");
      if (!hasWarnOrErr) return false;
    } else if (state.filter !== "todos" && r.estado !== state.filter) {
      return false;
    }
    if (!q) return true;
    const hay = `${r.folio} ${r.consecutivo} ${r.paciente} ${r.medico} ${r.curp_medico} ${r.cie10} ${r.descripcion_cie} ${r.tipo_urgencia} ${r.tipo_cama} ${r.alta_por}`.toUpperCase();
    return hay.includes(q);
  });

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">Sin resultados para el filtro actual.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((r) => {
      const globalIdx = allRegs.findIndex((x) => x.id === r.id);
      const isSelected = r.id === state.selectedPatientId;
      const isDup = dups.has(r.folio);
      const isFilled = r.estado === "Llenado";
      const isPausedManual = Boolean(r.pausado_en_paciente) || r.estado === "Requiere revisión manual";
      const isFilling = state.busyFillId === r.id;
      const isAuditing = state.busyAuditId === r.id;

      const errCount = (r.alertas || []).filter((a) => a.nivel === "error").length;
      const warnCount = (r.alertas || []).filter((a) => a.nivel === "warning").length;

      let estadoClass = "badge-warn";
      if (r.estado === "Listo") estadoClass = "badge-ready";
      if (r.estado === "Llenado") estadoClass = "badge-done";
      if (isPausedManual) estadoClass = "badge-manual";
      if (errCount > 0) estadoClass = "badge-err";

      const curpBadge = r.tiene_curp_valida
        ? `<span class="badge badge-curp-ok" title="CURP válida (${escapeHtml(r.curp_paciente)}) · Sexo: ${escapeHtml(r.sexo)} (${escapeHtml(r.sexo_fuente || "CURP")})">Con CURP</span>`
        : `<span class="badge badge-curp-no" title="Sin CURP válida${r.curp_paciente_raw ? ` (PDF: ${escapeHtml(r.curp_paciente_raw)})` : ""} · Buscará por Nombre + F. Nac.">Sin CURP</span>`;

      const domBadge = r.domicilio_completo
        ? ""
        : `<span class="badge badge-warn" title="Faltan datos de domicilio en PDF: ${escapeHtml((r.domicilio_faltantes || []).join(", "))}">Dom. incompleto</span>`;

      const pauseHintHtml = isPausedManual && r.motivo_pausa_paciente
        ? `<div class="pause-snippet" title="${escapeHtml(r.motivo_pausa_paciente)}">⚠ ${escapeHtml(r.motivo_pausa_paciente)}</div>`
        : "";

      const urgCal = (r.tipo_urgencia || "").startsWith("1");
      const sinCama = (r.tipo_cama || "").startsWith("3");
      const esEmb = (r.mujer_edad_fertil || "").startsWith("1");
      const mefTagHtml = r.mujer_edad_fertil
        ? `<span class="mini-tag ${esEmb ? "emb-tag" : ""}" title="Mujer en edad fértil${r.semanas_gestacion ? ` · ${escapeHtml(r.semanas_gestacion)} semanas` : ""}">
             ${escapeHtml(r.mujer_edad_fertil)}${esEmb && r.semanas_gestacion ? ` (${escapeHtml(r.semanas_gestacion)} sem)` : ""}
           </span>`
        : "";

      let auditBadge = "";
      if (r.auditoria_ia && r.auditoria_ia.ok) {
        const st = r.auditoria_ia.estado_auditoria;
        const cls = st === "APROBADO" ? "badge-done" : st === "ALERTA" ? "badge-err" : "badge-violet";
        auditBadge = `<span class="badge ${cls}" title="${escapeHtml(r.auditoria_ia.resumen)}">IA: ${escapeHtml(st)}</span>`;
      }

      const ceBadge = r.requiere_causa_externa
        ? `<span class="badge badge-warn" title="CIE-10 inicia con S/T/U/V">C.Ext: ${escapeHtml(r.causa_externa?.codigo_cie || "X589")} / ${escapeHtml(r.causa_externa?.folio_lesion || "9999")}</span>`
        : "";
      const hvBadge = `<span class="badge badge-neutral" title="Llenado hoja violencia/lesión en PDF">Lesión PDF: ${escapeHtml(r.hoja_violencia_lesion || "NO")}</span>`;

      const resumeBtnHtml = isPausedManual
        ? `<button type="button" class="btn btn-xs btn-amber" data-act="resume" data-id="${r.id}" ${isFilling ? "disabled" : ""} title="Continuar llenando Urgencia tras resolver Paciente en Edge">
             ${isFilling ? "Reanudando..." : "↻ Reanudar Urgencia"}
           </button>`
        : "";

      return `
        <tr data-id="${r.id}" class="${isSelected ? "selected-row" : ""} ${isFilled ? "row-filled" : ""} ${isPausedManual ? "row-manual" : ""}">
          <td class="mono">${r.pagina}</td>
          <td>
            <div class="folio-cell">
              <div class="consec-edit-row">
                <input
                  type="number"
                  class="consec-inline-input"
                  data-consec-id="${r.id}"
                  value="${r.consecutivo || ""}"
                  min="1"
                  max="9999"
                  title="Editar consecutivo de Estadística"
                />
                <button
                  type="button"
                  class="btn-cascade"
                  data-cascade-idx="${globalIdx}"
                  data-cascade-id="${r.id}"
                  title="Continuar secuencia (+1) hacia abajo desde este consecutivo"
                >↓</button>
              </div>
              <span class="folio-pill ${isDup ? "dup" : ""}" title="${isDup ? "FOLIO DUPLICADO" : "Folio Estadística 8 dígitos"}">
                ${escapeHtml(r.folio || "SIN FOLIO")}${isDup ? " ⚠" : ""}
              </span>
            </div>
          </td>
          <td>
            <div class="person-name">${escapeHtml(r.paciente || "SIN NOMBRE")}</div>
            <div class="patient-meta-row">
              ${curpBadge}
              ${r.tiene_curp_valida ? `<span class="curp-tag">${escapeHtml(r.curp_paciente)}</span>` : ""}
              ${domBadge}
            </div>
            <div class="doctor-line">
              <span>Dr: ${escapeHtml(r.medico || "SIN MÉDICO")}</span>
              ${r.curp_medico ? `<span class="curp-tag" title="CURP del médico (prioridad en SINBA)">${escapeHtml(r.curp_medico)}</span>` : `<span class="badge badge-warn">Sin CURP méd.</span>`}
            </div>
            ${pauseHintHtml}
          </td>
          <td>
            <div class="time-stack">
              <div><span class="time-lbl">Ing:</span>${escapeHtml(r.fecha_ingreso)} ${escapeHtml(r.hora_ingreso)}</div>
              <div><span class="time-lbl">Alt:</span>${escapeHtml(r.fecha_alta)} ${escapeHtml(r.hora_alta)} ${r.alta_calculada_auto ? `<span class="badge badge-cyan">+30m</span>` : ""}</div>
            </div>
          </td>
          <td>
            <div class="tag-list">
              <span class="mini-tag ${urgCal ? "urg-cal" : ""}" title="Tipo de urgencia">${escapeHtml(r.tipo_urgencia || "—")}</span>
              <span class="mini-tag" title="Motivo de atención">${escapeHtml(r.motivo_atencion || "—")}</span>
              <span class="mini-tag ${sinCama ? "cama-sin" : ""}" title="Tipo de cama">${escapeHtml(r.tipo_cama || "—")}</span>
              <span class="mini-tag" title="Alta por">${escapeHtml(r.alta_por || "—")}</span>
              ${mefTagHtml}
            </div>
          </td>
          <td>
            <div class="cie-cell">
              <div class="cie-top">
                <span class="cie-code ${r.requiere_causa_externa ? "stuv" : ""}">${escapeHtml(r.cie10 || "—")}</span>
                ${ceBadge}
                ${hvBadge}
              </div>
              <div class="cie-desc" title="${escapeHtml(r.descripcion_cie || "")}">${escapeHtml(r.descripcion_cie || "Sin descripción")}</div>
            </div>
          </td>
          <td>
            <div class="status-stack">
              <span class="badge ${estadoClass}">${escapeHtml(r.estado)}</span>
              ${errCount ? `<span class="badge badge-err">${errCount} error${errCount > 1 ? "es" : ""}</span>` : ""}
              ${warnCount ? `<span class="badge badge-warn">${warnCount} aviso${warnCount > 1 ? "s" : ""}</span>` : ""}
              ${auditBadge}
            </div>
          </td>
          <td>
            <div class="actions-cell">
              <button type="button" class="btn btn-xs btn-secondary" data-act="edit" data-id="${r.id}">Editar</button>
              <button type="button" class="btn btn-xs btn-accent" data-act="audit" data-id="${r.id}" ${isAuditing ? "disabled" : ""}>
                ${isAuditing ? "..." : "✦ IA"}
              </button>
              ${resumeBtnHtml}
              <button type="button" class="btn btn-xs btn-emerald" data-act="fill" data-id="${r.id}" ${isFilling ? "disabled" : ""}>
                ${isFilling ? "Llenando..." : "▶ Llenar en Edge"}
              </button>
            </div>
          </td>
        </tr>
      `;
    })
    .join("");
}

function renderAll() {
  renderBatchHeader();
  renderTable();
  renderChatContext();
  if (state.editingPatientId) {
    const p = getPatientById(state.editingPatientId);
    if (p) populateEditor(p);
  }
}

/* PDF PARSING */
async function handleProcessPdf() {
  const errBox = $("loader-error");
  errBox.classList.add("hidden");

  const mesVal = normalizeMesFolio($("select-mes-folio").value);
  const anioVal = normalizeAnioFolio($("input-anio-folio").value);
  if (!mesVal || !anioVal) {
    errBox.textContent = "Selecciona un Mes (01 a 12) y un Año de 2 dígitos válido (ej. 26 o 25) para construir el folio.";
    errBox.classList.remove("hidden");
    return;
  }
  applyFolioPeriodUI(mesVal, anioVal, true);

  const folioVal = $("input-folio-inicial").value.trim();
  const folioBox = document.querySelector(".folio-required-box");
  if (!folioVal || Number(folioVal) <= 0) {
    folioBox.classList.add("shake");
    errBox.textContent =
      "Debes capturar obligatoriamente el folio consecutivo inicial de Estadística (por ejemplo: 145) antes de generar los folios.";
    errBox.classList.remove("hidden");
    $("input-folio-inicial").focus();
    setTimeout(() => folioBox.classList.remove("shake"), 1200);
    return;
  }

  const localPdf = $("select-local-pdf").value;
  if (!state.selectedFile && !localPdf) {
    errBox.textContent = "Selecciona o arrastra un archivo PDF de Hoja Diaria (o elige uno local).";
    errBox.classList.remove("hidden");
    return;
  }

  const formData = new FormData();
  formData.append("folio_inicial", folioVal);
  formData.append("mes_folio", mesVal);
  formData.append("anio_folio", anioVal);
  if (state.selectedFile) {
    formData.append("file", state.selectedFile);
  } else {
    formData.append("local_filename", localPdf);
  }

  const btn = $("btn-process-pdf");
  btn.disabled = true;
  btn.textContent = "Procesando PDF...";
  try {
    const ses = await apiFetch("/api/upload", { method: "POST", body: formData });
    state.session = ses;
    state.selectedPatientId = ses.registros[0]?.id || null;
    applyFolioPeriodUI(ses.mes_folio || mesVal, ses.anio_folio || anioVal, true);
    renderAll();
    showToast(
      `PDF cargado: ${ses.archivo_pdf}`,
      `${ses.total_paginas} página(s) extraídas con prefijo ${ses.mes_folio}${ses.anio_folio}0... desde consecutivo #${ses.consecutivo_inicial}. Folio impreso del PDF ignorado.`,
      "ok"
    );
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.textContent = "Procesar PDF y Generar Folios";
  }
}

/* INLINE UPDATE & CASCADE */
async function updatePatientFields(patientId, patch, silent = false) {
  const data = await apiFetch(`/api/patients/${patientId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  state.session.registros = data.registros;
  renderAll();
  if (!silent) {
    showToast("Expediente actualizado", `Folio ${data.patient.folio || "—"} guardado.`, "ok", [], 3200);
  }
  return data.patient;
}

async function resequenceFrom(folioInicial, desdeIndice = 0, mesFolio = null, anioFolio = null) {
  const mm = normalizeMesFolio(mesFolio) || getSelectedMesFolio();
  const aa = normalizeAnioFolio(anioFolio) || getSelectedAnioFolio();
  const payload = {
    desde_indice: desdeIndice,
    mes_folio: mm,
    anio_folio: aa,
  };
  if (folioInicial !== null && folioInicial !== undefined && Number(folioInicial) > 0) {
    payload.folio_inicial = Number(folioInicial);
  }
  const ses = await apiFetch("/api/session/resequence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.session = ses;
  applyFolioPeriodUI(ses.mes_folio || mm, ses.anio_folio || aa, true);
  renderAll();
  const detalle = payload.folio_inicial
    ? `Prefijo ${mm}${aa}0... y secuencia desde #${payload.folio_inicial} (página ${desdeIndice + 1} en adelante).`
    : `Prefijo actualizado a ${mm}${aa}0... en los expedientes pendientes de llenado.`;
  showToast("Folios recalculados", detalle, "ok", [], 3500);
}

async function syncFolioPeriodToSession(includeFolioInicial = false, silent = false) {
  const mm = normalizeMesFolio($("select-mes-folio")?.value);
  const aa = normalizeAnioFolio($("input-anio-folio")?.value);
  if (!mm || !aa) {
    if (!silent) {
      showToast("Mes o Año inválido", "Verifica que Mes sea 01-12 y Año tenga 2 dígitos (ej. 26 o 25).", "warn");
    }
    return;
  }
  applyFolioPeriodUI(mm, aa, true);

  const folioVal = Number($("input-folio-inicial")?.value || 0);
  const payload = {
    desde_indice: 0,
    mes_folio: mm,
    anio_folio: aa,
  };
  if (includeFolioInicial && folioVal > 0) {
    payload.folio_inicial = folioVal;
  }

  const ses = await apiFetch("/api/session/resequence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.session = ses;
  renderAll();
  if (!silent && (ses.registros || []).length > 0) {
    const noLlenados = ses.registros.filter((r) => r.estado !== "Llenado").length;
    showToast(
      `Folios recalculados (${mm}${aa}0...)`,
      includeFolioInicial && folioVal > 0
        ? `${noLlenados} expediente(s) actualizado(s) desde consecutivo #${folioVal}.`
        : `${noLlenados} expediente(s) pendiente(s) actualizado(s) al prefijo ${mm}${aa}0...`,
      "ok",
      [],
      3600
    );
  }
}

/* OLLAMA AUDIT */
async function auditSinglePatient(patientId) {
  state.busyAuditId = patientId;
  renderTable();
  const btnEd = $("btn-editor-audit");
  if (btnEd) btnEd.disabled = true;

  try {
    const data = await apiFetch(`/api/patients/${patientId}/audit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: state.ollamaModel }),
    });
    const idx = state.session.registros.findIndex((r) => r.id === patientId);
    if (idx >= 0) state.session.registros[idx] = data.patient;
    renderAll();

    const aud = data.auditoria;
    if (aud.ok) {
      showToast(
        `Auditoría IA (${aud.estado_auditoria}) · ${data.patient.folio}`,
        aud.resumen,
        aud.estado_auditoria === "APROBADO" ? "ok" : "warn",
        aud.alertas || []
      );
    } else {
      showToast("Error en auditoría Ollama", aud.resumen || aud.error, "err");
    }
  } catch (err) {
    showToast("Error en auditoría Ollama", err.message, "err");
  } finally {
    state.busyAuditId = null;
    if (btnEd) btnEd.disabled = false;
    renderTable();
  }
}

async function auditAllPatients() {
  if (!state.session.registros.length) return;
  const btn = $("btn-audit-all");
  btn.disabled = true;
  btn.textContent = "Auditando lote...";
  try {
    const data = await apiFetch("/api/session/audit-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: state.ollamaModel }),
    });
    state.session.registros = data.registros;
    renderAll();
    showToast(
      "Auditoría de lote completada",
      `${data.auditados} de ${data.total} expedientes auditados con ${state.ollamaModel}.`,
      data.errores ? "warn" : "ok"
    );
  } catch (err) {
    showToast("No se pudo auditar el lote", err.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "✦ Auditar lote IA";
  }
}

/* FILL IN EDGE (WITH BETA PATIENT & RESUME SUPPORT) */
async function fillPatientInEdge(patientId, reanudarDesdePaciente = false) {
  state.busyFillId = patientId;
  renderTable();
  const btnEdFill = $("btn-editor-fill");
  const btnEdResume = $("btn-editor-resume");
  if (btnEdFill) {
    btnEdFill.disabled = true;
    btnEdFill.textContent = reanudarDesdePaciente ? "Reanudando..." : "Llenando en Edge...";
  }
  if (btnEdResume) btnEdResume.disabled = true;

  const forzarProfesional = $("chk-force-prof").checked;
  const incluirPaciente = $("chk-include-patient").checked;
  const endpoint = reanudarDesdePaciente
    ? `/api/patients/${patientId}/resume`
    : `/api/patients/${patientId}/fill`;

  try {
    const data = await apiFetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        forzar_profesional: forzarProfesional,
        incluir_paciente: incluirPaciente,
        reanudar_desde_paciente: reanudarDesdePaciente,
      }),
    });
    state.session.registros = data.registros;
    state.selectedPatientId = patientId;
    renderAll();

    const r = data.resultado;
    if (data.pausado_en_paciente) {
      showToast(
        `⚠ Detenido en Paciente · Requiere revisión manual`,
        r.motivo_pausa || r.mensaje,
        "warn",
        r.campos_faltantes || [],
        12000
      );
    } else {
      showToast(
        `✓ Folio ${r.folio_aplicado} llenado en Edge (SIN GUARDAR)`,
        `Paciente: ${r.paciente_cabecera || r.paciente_detalle || "Omitido"} · Profesional: ${r.profesional_cabecera || r.profesional_detalle} · Detenido antes de #bt_guardar.`,
        r.revision_manual && r.revision_manual.length ? "warn" : "ok",
        r.revision_manual || [],
        10000
      );
    }
  } catch (err) {
    showToast("Error al llenar en Edge", err.message, "err", [], 9000);
  } finally {
    state.busyFillId = null;
    if (btnEdFill) {
      btnEdFill.disabled = false;
      btnEdFill.textContent = "▶ Llenar en Edge (sin guardar)";
    }
    if (btnEdResume) btnEdResume.disabled = false;
    renderTable();
  }
}

/* EDITOR DRAWER */
function populateEditor(p) {
  $("editor-title").textContent = `Página ${p.pagina} · Folio ${p.folio || "—"}`;
  $("editor-subtitle").textContent = `${p.paciente || "SIN NOMBRE"} · ${p.archivo_pdf || ""}`;

  $("ed-consecutivo").value = p.consecutivo || "";
  $("ed-folio").value = p.folio || "";
  $("ed-estado").value = p.estado || "Pendiente";

  // Datos demográficos y domicilio del paciente (Beta)
  $("ed-paciente").value = p.paciente || "";
  $("ed-curp-paciente").value = p.curp_paciente || "";
  const curpBadge = $("ed-curp-badge");
  if (p.tiene_curp_valida) {
    curpBadge.className = "badge badge-curp-ok";
    curpBadge.textContent = "Con CURP";
  } else {
    curpBadge.className = "badge badge-curp-no";
    curpBadge.textContent = "Sin CURP";
  }
  $("ed-fecha-nac").value = p.fecha_nacimiento || "";
  populateSelect($("ed-sexo"), state.catalogos.sexo || ["1 - MASCULINO", "2 - FEMENINO", "9 - SE IGNORA"], p.sexo);
  const sexoF = $("ed-sexo-fuente");
  sexoF.className = p.sexo_fuente === "CURP" ? "badge badge-curp-ok" : "badge badge-neutral";
  sexoF.textContent = p.sexo_fuente === "CURP" ? "Desde CURP" : "Desde PDF";
  $("ed-edad").value = p.edad || "";
  $("ed-entidad-nac").value = p.entidad_nacimiento || "";
  populateSelect($("ed-derechohabiencia"), state.catalogos.derechohabiencia || ["0 - NINGUNO", "99 - SE IGNORA"], p.derechohabiencia);
  populateSelect($("ed-lgbt"), state.catalogos.lgbt || ["1 - SI", "2 - NO", "8 - NO APLICA", "9 - SE IGNORA"], p.lgbt || "2 - NO");

  const dom = p.domicilio || {};
  $("ed-dom-entidad").value = dom.entidad || "";
  $("ed-dom-municipio").value = dom.municipio || "";
  $("ed-dom-localidad").value = dom.localidad || "";
  $("ed-dom-cp").value = dom.codigo_postal || "";
  $("ed-dom-vialidad").value = dom.nombre_vialidad || "";
  $("ed-dom-numext").value = dom.numero_exterior || "";
  $("ed-dom-asentamiento").value = dom.nombre_asentamiento || "";
  $("ed-dom-telefono").value = dom.telefono || "";

  $("ed-medico").value = p.medico || "";
  $("ed-curp-medico").value = p.curp_medico || "";
  $("ed-fecha-ingreso").value = p.fecha_ingreso || "";
  $("ed-hora-ingreso").value = p.hora_ingreso || "";
  $("ed-fecha-alta").value = p.fecha_alta || "";
  $("ed-hora-alta").value = p.hora_alta || "";

  populateSelect($("ed-tipo-urgencia"), state.catalogos.tipo_urgencia, p.tipo_urgencia);
  populateSelect($("ed-motivo-atencion"), state.catalogos.motivo_atencion, p.motivo_atencion);
  populateSelect($("ed-tipo-cama"), state.catalogos.tipo_cama, p.tipo_cama);
  populateSelect($("ed-alta-por"), state.catalogos.alta_por, p.alta_por);
  populateSelect(
    $("ed-mujer-edad-fertil"),
    state.catalogos.mujer_edad_fertil || [
      "1 - EMBARAZO",
      "2 - PUERPERIO",
      "3 - NO ESTABA EMBARAZADA NI EN EL PUERPERIO",
      "8 - NO APLICA",
      "9 - SE IGNORA",
    ],
    p.mujer_edad_fertil || ""
  );
  $("ed-semanas-gestacion").value = p.semanas_gestacion || "";
  populateSelect($("ed-atencion-prehosp"), state.catalogos.si_no, p.atencion_prehospitalaria || "2 - NO");
  populateSelect($("ed-traslado"), state.catalogos.si_no, p.traslado_transitorio || "2 - NO");
  populateSelect($("ed-indigena"), state.catalogos.si_no, p.indigena || "2 - NO");
  populateSelect($("ed-afromexicano"), state.catalogos.si_no, p.afromexicano || "2 - NO");

  $("ed-cie10").value = p.cie10 || "";
  $("ed-descripcion-cie").value = p.descripcion_cie || "";
  $("ed-hoja-violencia").value = p.hoja_violencia_lesion || "NO";
  $("ed-causa-pdf").value = p.causa_externa_pdf || "";

  const ceBox = $("ed-ce-rule-box");
  if (p.requiere_causa_externa) {
    ceBox.classList.add("active");
    $("ed-ce-status").textContent = `Causa Externa ACTIVA (CIE-10 '${p.cie10}' inicia con S, T, U o V)`;
    $("ed-ce-codigo").value = p.causa_externa?.codigo_cie || "X589";
    $("ed-ce-desc").value = p.causa_externa?.descripcion || "SE DESCONOCE";
    $("ed-ce-folio").value = p.causa_externa?.folio_lesion || "9999";
  } else {
    ceBox.classList.remove("active");
    $("ed-ce-status").textContent = "Causa Externa NO aplica (CIE-10 no inicia con S, T, U o V — dejar vacía)";
    $("ed-ce-codigo").value = "";
    $("ed-ce-desc").value = "";
    $("ed-ce-folio").value = "";
  }

  $("ed-patient-ref").innerHTML = `
    <strong>Estrategia Paciente (Beta):</strong> ${escapeHtml(p.estrategia_paciente || "—")} ·
    Domicilio: <strong>${p.domicilio_completo ? "Completo" : `Incompleto (faltan: ${escapeHtml((p.domicilio_faltantes || []).join(", "))})`}</strong>
  `;

  // Pause banner & Resume button in editor
  const pauseBox = $("editor-pause-box");
  const btnEdResume = $("btn-editor-resume");
  if (p.pausado_en_paciente || p.estado === "Requiere revisión manual") {
    pauseBox.classList.remove("hidden");
    pauseBox.innerHTML = `
      <div class="pause-box-title">⚠ Requiere atención en Paciente (Proceso detenido en Edge)</div>
      <div>${escapeHtml(p.motivo_pausa_paciente || "Completa o selecciona al paciente en Edge y presiona 'Reanudar Urgencia'.")}</div>
      ${
        p.campos_faltantes_paciente?.length
          ? `<div style="margin-top:5px;"><strong>Campos faltantes:</strong> ${escapeHtml(p.campos_faltantes_paciente.join(", "))}</div>`
          : ""
      }
    `;
    btnEdResume.classList.remove("hidden");
  } else {
    pauseBox.classList.add("hidden");
    btnEdResume.classList.add("hidden");
  }

  // Alerts
  const alertsBox = $("editor-alerts-box");
  alertsBox.innerHTML = (p.alertas || [])
    .map((a) => `<div class="alert-item alert-${escapeHtml(a.nivel)}">${escapeHtml(a.mensaje)}</div>`)
    .join("");

  // Ollama audit box
  const auditBox = $("editor-audit-box");
  if (p.auditoria_ia && p.auditoria_ia.ok) {
    const aud = p.auditoria_ia;
    const sugEntries = Object.entries(aud.sugerencias || {});
    auditBox.classList.remove("hidden");
    auditBox.innerHTML = `
      <div><strong>✦ Auditoría Ollama (${escapeHtml(aud.modelo)}) · ${escapeHtml(aud.estado_auditoria)}</strong></div>
      <div style="margin-top:4px;">${escapeHtml(aud.resumen)}</div>
      ${
        aud.alertas?.length
          ? `<ul class="toast-list">${aud.alertas.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>`
          : ""
      }
      ${
        sugEntries.length
          ? `<div style="margin-top:8px;">
               <button type="button" class="btn btn-xs btn-emerald" id="btn-apply-audit-sug">
                 Aplicar sugerencias de auditoría (${sugEntries.length})
               </button>
             </div>`
          : ""
      }
    `;
    const btnApply = $("btn-apply-audit-sug");
    if (btnApply) {
      btnApply.addEventListener("click", async () => {
        await updatePatientFields(p.id, aud.sugerencias);
      });
    }
  } else {
    auditBox.classList.add("hidden");
  }

  // Last fill box
  const fillBox = $("editor-fill-box");
  if (p.ultimo_llenado && p.ultimo_llenado.ok) {
    const fl = p.ultimo_llenado;
    fillBox.classList.remove("hidden");
    fillBox.innerHTML = `
      <div><strong>✓ Último llenado en Edge (${escapeHtml(fl.timestamp)})</strong> — Folio <span class="mono">${escapeHtml(fl.folio_aplicado)}</span></div>
      <div style="margin-top:3px;">Profesional: ${escapeHtml(fl.profesional_cabecera || fl.profesional_detalle)}</div>
      ${
        fl.revision_manual?.length
          ? `<div style="margin-top:4px;"><strong>Revisión manual antes de guardar:</strong>
               <ul class="toast-list">${fl.revision_manual.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
             </div>`
          : `<div style="margin-top:3px;">Sin pendientes adicionales. Detenido antes de #bt_guardar.</div>`
      }
    `;
  } else {
    fillBox.classList.add("hidden");
  }
}

function openEditor(patientId) {
  const p = getPatientById(patientId);
  if (!p) return;
  state.selectedPatientId = patientId;
  state.editingPatientId = patientId;
  populateEditor(p);
  $("editor-backdrop").classList.remove("hidden");
  renderTable();
  renderChatContext();
}

function closeEditor() {
  state.editingPatientId = null;
  $("editor-backdrop").classList.add("hidden");
}

function collectEditorPayload() {
  const cie = $("ed-cie10").value.trim().toUpperCase();
  const esStuv = /^[STUV]/.test(cie);
  return {
    consecutivo: Number($("ed-consecutivo").value || 0),
    estado: $("ed-estado").value,
    paciente: $("ed-paciente").value.trim().toUpperCase(),
    curp_paciente: $("ed-curp-paciente").value.trim().toUpperCase(),
    fecha_nacimiento: $("ed-fecha-nac").value.trim(),
    sexo: $("ed-sexo").value,
    edad: $("ed-edad").value.trim(),
    entidad_nacimiento: $("ed-entidad-nac").value.trim().toUpperCase(),
    derechohabiencia: $("ed-derechohabiencia").value,
    lgbt: $("ed-lgbt").value,
    domicilio: {
      entidad: $("ed-dom-entidad").value.trim().toUpperCase(),
      municipio: $("ed-dom-municipio").value.trim().toUpperCase(),
      localidad: $("ed-dom-localidad").value.trim().toUpperCase(),
      codigo_postal: $("ed-dom-cp").value.trim(),
      nombre_vialidad: $("ed-dom-vialidad").value.trim().toUpperCase(),
      numero_exterior: $("ed-dom-numext").value.trim().toUpperCase(),
      nombre_asentamiento: $("ed-dom-asentamiento").value.trim().toUpperCase(),
      telefono: $("ed-dom-telefono").value.trim(),
    },
    medico: $("ed-medico").value.trim().toUpperCase(),
    curp_medico: $("ed-curp-medico").value.trim().toUpperCase(),
    fecha_ingreso: $("ed-fecha-ingreso").value.trim(),
    hora_ingreso: $("ed-hora-ingreso").value.trim(),
    fecha_alta: $("ed-fecha-alta").value.trim(),
    hora_alta: $("ed-hora-alta").value.trim(),
    tipo_urgencia: $("ed-tipo-urgencia").value,
    motivo_atencion: $("ed-motivo-atencion").value,
    tipo_cama: $("ed-tipo-cama").value,
    alta_por: $("ed-alta-por").value,
    mujer_edad_fertil: $("ed-mujer-edad-fertil").value,
    semanas_gestacion: $("ed-semanas-gestacion").value.trim(),
    atencion_prehospitalaria: $("ed-atencion-prehosp").value,
    traslado_transitorio: $("ed-traslado").value,
    indigena: $("ed-indigena").value,
    afromexicano: $("ed-afromexicano").value,
    cie10: cie,
    descripcion_cie: $("ed-descripcion-cie").value.trim().toUpperCase(),
    hoja_violencia_lesion: $("ed-hoja-violencia").value,
    causa_externa_pdf: $("ed-causa-pdf").value.trim().toUpperCase(),
    causa_externa: esStuv
      ? {
          aplica: true,
          codigo_cie: $("ed-ce-codigo").value.trim().toUpperCase() || "X589",
          descripcion: $("ed-ce-desc").value.trim().toUpperCase() || "SE DESCONOCE",
          folio_lesion: $("ed-ce-folio").value.trim().toUpperCase() || "9999",
        }
      : { aplica: false, codigo_cie: "", descripcion: "", folio_lesion: "" },
  };
}

/* CHAT WITH OLLAMA */
function appendChatMessage(role, content, cambiosSugeridos = null, targetPatientId = null) {
  const wrap = $("chat-messages");
  const div = document.createElement("div");
  div.className = `msg ${role === "user" ? "msg-user" : "msg-assistant"}`;

  let patchHtml = "";
  const entries = cambiosSugeridos ? Object.entries(cambiosSugeridos) : [];
  if (entries.length && targetPatientId) {
    const patchId = `patch_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
    patchHtml = `
      <div class="patch-card">
        <div class="patch-card-title">Ajustes sugeridos para el expediente</div>
        <ul class="patch-list">
          ${entries.map(([k, v]) => `<li><strong>${escapeHtml(k)}</strong>: ${escapeHtml(v)}</li>`).join("")}
        </ul>
        <button type="button" class="btn btn-xs btn-emerald" id="${patchId}">
          Aplicar ajustes al expediente
        </button>
      </div>
    `;
    setTimeout(() => {
      const btn = $(patchId);
      if (btn) {
        btn.addEventListener("click", async () => {
          btn.disabled = true;
          try {
            await updatePatientFields(targetPatientId, cambiosSugeridos);
            btn.textContent = "✓ Ajustes aplicados";
          } catch (err) {
            btn.disabled = false;
            showToast("Error al aplicar ajustes", err.message, "err");
          }
        });
      }
    }, 0);
  }

  div.innerHTML = `
    <div class="msg-role">${role === "user" ? "Tú" : `Ollama · ${escapeHtml(state.ollamaModel)}`}</div>
    <div class="msg-body">${escapeHtml(content)}</div>
    ${patchHtml}
  `;
  wrap.appendChild(div);
  wrap.scrollTop = wrap.scrollHeight;
  return div;
}

async function sendChatPrompt(text) {
  const limpio = (text || "").trim();
  if (!limpio) return;

  const targetId = state.selectedPatientId;
  state.chatMessages.push({ role: "user", content: limpio });
  appendChatMessage("user", limpio);
  $("chat-input").value = "";

  const btn = $("btn-send-chat");
  btn.disabled = true;
  const thinkingEl = appendChatMessage("assistant", "Consultando a Ollama...");

  try {
    const data = await apiFetch("/api/ollama/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        messages: state.chatMessages,
        patient_id: targetId,
        model: state.ollamaModel,
      }),
    });
    thinkingEl.remove();
    const reply = data.respuesta || "Sin respuesta.";
    state.chatMessages.push({ role: "assistant", content: reply });
    appendChatMessage("assistant", reply, data.cambios_sugeridos, targetId);
  } catch (err) {
    thinkingEl.remove();
    appendChatMessage("assistant", `Error: ${err.message}`);
  } finally {
    btn.disabled = false;
  }
}

/* TÉRMINOS DE USO Y SEGURIDAD */
function isTermsAccepted() {
  try {
    return localStorage.getItem(TERMS_STORAGE_KEY) === "true";
  } catch {
    return false;
  }
}

async function ensureTermsContentLoaded() {
  if (state.termsLoaded) return;
  try {
    const data = await apiFetch("/api/terminos");
    $("terminos-raw-content").textContent = data.contenido || "Documento TERMINOS_Y_CONDICIONES.md no disponible.";
    state.termsLoaded = true;
  } catch (err) {
    $("terminos-raw-content").textContent = `No se pudo cargar TERMINOS_Y_CONDICIONES.md: ${err.message}`;
  }
}

function openTermsModal(mandatory = false) {
  state.termsMandatoryOpen = Boolean(mandatory);
  ensureTermsContentLoaded();

  const backdrop = $("terminos-backdrop");
  const btnClose = $("btn-close-terminos");
  const footerAccept = $("terminos-footer-accept");
  const footerAccepted = $("terminos-footer-accepted");
  const chk = $("chk-accept-terminos");
  const btnAccept = $("btn-accept-terminos");

  if (mandatory) {
    btnClose.classList.add("hidden");
    footerAccept.classList.remove("hidden");
    footerAccepted.classList.add("hidden");
    chk.checked = false;
    btnAccept.disabled = true;
  } else {
    btnClose.classList.remove("hidden");
    footerAccept.classList.add("hidden");
    footerAccepted.classList.remove("hidden");
  }
  backdrop.classList.remove("hidden");
}

function closeTermsModal() {
  if (state.termsMandatoryOpen && !isTermsAccepted()) return;
  state.termsMandatoryOpen = false;
  $("terminos-backdrop").classList.add("hidden");
}

function checkFirstUseTerms() {
  if (!isTermsAccepted()) {
    openTermsModal(true);
  }
}

/* SALIDA DE SESIÓN */
function openExitModal() {
  $("exit-backdrop").classList.remove("hidden");
}

function closeExitModal() {
  $("exit-backdrop").classList.add("hidden");
}

async function confirmShutdownSession() {
  const btnConfirm = $("btn-confirm-exit");
  const btnCancel = $("btn-cancel-exit");
  btnConfirm.disabled = true;
  btnCancel.disabled = true;

  closeExitModal();
  const overlay = $("restart-overlay");
  $("restart-title").textContent = "Cerrando Captura SINBA...";
  $("restart-msg").textContent = "Cerrando la ventana de SINBA en Microsoft Edge y deteniendo el servidor local...";
  overlay.classList.remove("hidden");

  try {
    await apiFetch("/api/system/shutdown", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ cerrar_edge: true, detener_servidor: true }),
    });
  } catch {
    // Si el servidor cerró inmediatamente la conexión, continuar con el cierre de pantalla
  }

  $("restart-title").textContent = "Sesión cerrada correctamente";
  $("restart-msg").textContent =
    "Se cerraron la pantalla de captura y la ventana de SINBA. Ya puedes cerrar esta pestaña.";
  setTimeout(() => {
    try {
      window.open("", "_self");
      window.close();
    } catch {}
  }, 450);
}

/* EVENT WIRING */
function initEvents() {
  $("input-folio-inicial").addEventListener("input", updateFolioInitialPreview);
  $("input-folio-inicial").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (state.session.registros || []).length > 0) {
      e.preventDefault();
      syncFolioPeriodToSession(true, false).catch((err) => showToast("Error al recalcular", err.message, "err"));
    }
  });

  $("select-mes-folio").addEventListener("change", () => {
    syncFolioPeriodToSession(false, false).catch((err) => showToast("Error al recalcular folios", err.message, "err"));
  });

  $("input-anio-folio").addEventListener("input", () => {
    const raw = $("input-anio-folio").value.replace(/\D/g, "");
    if (raw.length > 2) {
      $("input-anio-folio").value = raw.slice(-2);
    }
    updateFolioInitialPreview();
  });

  $("input-anio-folio").addEventListener("change", () => {
    const aa = normalizeAnioFolio($("input-anio-folio").value);
    if (!aa) {
      $("input-anio-folio").value = state.anioFolio || getDefaultAnioFolio();
      updateFolioInitialPreview();
      return;
    }
    $("input-anio-folio").value = aa;
    syncFolioPeriodToSession(false, false).catch((err) => showToast("Error al recalcular folios", err.message, "err"));
  });

  $("btn-apply-folio-config").addEventListener("click", () => {
    const folioVal = Number($("input-folio-inicial").value || 0);
    syncFolioPeriodToSession(folioVal > 0, false).catch((err) =>
      showToast("Error al recalcular folios", err.message, "err")
    );
  });

  // Términos de uso y seguridad
  const onOpenTermsClick = () => openTermsModal(!isTermsAccepted());
  $("btn-open-terminos").addEventListener("click", onOpenTermsClick);
  const btnTermsTop = $("btn-open-terminos-top");
  if (btnTermsTop) btnTermsTop.addEventListener("click", onOpenTermsClick);
  $("btn-close-terminos").addEventListener("click", closeTermsModal);
  $("btn-ok-terminos").addEventListener("click", closeTermsModal);
  $("terminos-backdrop").addEventListener("click", (e) => {
    if (e.target === $("terminos-backdrop")) closeTermsModal();
  });
  $("chk-accept-terminos").addEventListener("change", (e) => {
    $("btn-accept-terminos").disabled = !e.target.checked;
  });
  $("btn-accept-terminos").addEventListener("click", () => {
    if (!$("chk-accept-terminos").checked) return;
    try {
      localStorage.setItem(TERMS_STORAGE_KEY, "true");
    } catch {}
    state.termsMandatoryOpen = false;
    $("terminos-backdrop").classList.add("hidden");
    showToast(
      "Términos aceptados",
      "Puedes consultar la política de uso y seguridad en cualquier momento desde el enlace inferior.",
      "ok",
      [],
      4500
    );
  });

  // Modal de salida
  $("btn-open-exit").addEventListener("click", openExitModal);
  $("btn-close-exit").addEventListener("click", closeExitModal);
  $("btn-cancel-exit").addEventListener("click", closeExitModal);
  $("exit-backdrop").addEventListener("click", (e) => {
    if (e.target === $("exit-backdrop")) closeExitModal();
  });
  $("btn-confirm-exit").addEventListener("click", confirmShutdownSession);

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("exit-backdrop").classList.contains("hidden")) closeExitModal();
    if (!$("reglas-backdrop").classList.contains("hidden")) $("reglas-backdrop").classList.add("hidden");
    if (!$("updates-backdrop").classList.contains("hidden")) $("updates-backdrop").classList.add("hidden");
    if (!$("terminos-backdrop").classList.contains("hidden")) closeTermsModal();
  });

  // Dropzone
  const dz = $("pdf-dropzone");
  const fileInput = $("input-pdf-file");
  dz.addEventListener("click", () => fileInput.click());
  fileInput.addEventListener("change", () => {
    if (fileInput.files && fileInput.files[0]) {
      state.selectedFile = fileInput.files[0];
      $("selected-pdf-label").textContent = `Seleccionado: ${state.selectedFile.name}`;
      $("select-local-pdf").value = "";
    }
  });
  dz.addEventListener("dragover", (e) => {
    e.preventDefault();
    dz.classList.add("dragover");
  });
  dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
  dz.addEventListener("drop", (e) => {
    e.preventDefault();
    dz.classList.remove("dragover");
    const f = e.dataTransfer?.files?.[0];
    if (f) {
      state.selectedFile = f;
      $("selected-pdf-label").textContent = `Seleccionado: ${f.name}`;
      $("select-local-pdf").value = "";
    }
  });

  $("select-local-pdf").addEventListener("change", () => {
    if ($("select-local-pdf").value) {
      state.selectedFile = null;
      fileInput.value = "";
      $("selected-pdf-label").textContent = `Local: ${$("select-local-pdf").value}`;
    }
  });

  $("btn-process-pdf").addEventListener("click", handleProcessPdf);

  // Status & topbar
  $("btn-refresh-status").addEventListener("click", refreshStatus);
  $("select-ollama-model").addEventListener("change", (e) => {
    state.ollamaModel = e.target.value;
    $("chat-model-label").textContent = `Modelo activo: ${state.ollamaModel}`;
  });
  $("btn-launch-edge").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/edge/launch", { method: "POST" });
      showToast("Microsoft Edge iniciado", res.mensaje, "ok", [], 7000);
      setTimeout(refreshStatus, 2500);
    } catch (err) {
      showToast("No se pudo abrir Edge", err.message, "err");
    }
  });
  $("btn-toggle-chat").addEventListener("click", () => {
    $("workspace").classList.toggle("chat-collapsed");
  });

  $("btn-toggle-theme").addEventListener("click", () => {
    const next = getCurrentTheme() === "dark" ? "light" : "dark";
    applyTheme(next, true);
  });

  // Updates modal & banner controls
  const triggerManualZip = () => {
    const zipInput = $("input-update-zip");
    zipInput.value = "";
    zipInput.click();
  };
  $("btn-open-updates").addEventListener("click", () => {
    $("updates-backdrop").classList.remove("hidden");
    renderUpdateModal();
  });
  $("btn-close-updates").addEventListener("click", () => $("updates-backdrop").classList.add("hidden"));
  $("updates-backdrop").addEventListener("click", (e) => {
    if (e.target === $("updates-backdrop")) $("updates-backdrop").classList.add("hidden");
  });
  $("btn-dismiss-update").addEventListener("click", () => $("update-banner").classList.add("hidden"));
  $("btn-modal-check-updates").addEventListener("click", () => checkForUpdates(true));
  $("btn-update-now").addEventListener("click", () => runSystemUpdate(null));
  $("btn-modal-update-now").addEventListener("click", () => runSystemUpdate(null));
  $("btn-banner-upload-zip").addEventListener("click", triggerManualZip);
  $("btn-modal-upload-zip").addEventListener("click", triggerManualZip);
  $("input-update-zip").addEventListener("change", () => {
    const inp = $("input-update-zip");
    if (inp.files && inp.files[0]) {
      runSystemUpdate(inp.files[0]);
    }
  });

  // Reglas modal
  $("btn-open-reglas").addEventListener("click", async () => {
    $("reglas-backdrop").classList.remove("hidden");
    try {
      const data = await apiFetch("/api/reglas");
      $("reglas-content").textContent = data.contenido || "No se encontró reglas_de_captura_sinba.md";
    } catch (err) {
      $("reglas-content").textContent = err.message;
    }
  });
  $("btn-close-reglas").addEventListener("click", () => $("reglas-backdrop").classList.add("hidden"));
  $("reglas-backdrop").addEventListener("click", (e) => {
    if (e.target === $("reglas-backdrop")) $("reglas-backdrop").classList.add("hidden");
  });

  // Filters & toolbar
  document.querySelectorAll(".chip[data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".chip[data-filter]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.filter = btn.dataset.filter;
      renderTable();
    });
  });

  $("input-search").addEventListener("input", (e) => {
    state.search = e.target.value;
    renderTable();
  });

  $("btn-reseq-all").addEventListener("click", async () => {
    const v = Number($("input-reseq-base").value);
    if (!v || v <= 0) {
      showToast("Consecutivo requerido", "Escribe un número mayor a 0 en 'Desde #'.", "warn");
      return;
    }
    try {
      await resequenceFrom(v, 0);
      $("input-folio-inicial").value = v;
      updateFolioInitialPreview();
    } catch (err) {
      showToast("Error al renumerar", err.message, "err");
    }
  });

  $("btn-audit-all").addEventListener("click", auditAllPatients);

  $("btn-clear-session").addEventListener("click", async () => {
    if (!state.session.registros.length) return;
    const ses = await apiFetch("/api/session", { method: "DELETE" });
    state.session = ses;
    state.selectedPatientId = null;
    closeEditor();
    renderAll();
    showToast("Lote limpiado", "Puedes cargar un nuevo PDF cuando gustes.", "info", [], 3000);
  });

  // Table delegation (row select, inline consecutivo, cascade, actions)
  const tbody = $("patients-tbody");
  tbody.addEventListener("click", (e) => {
    const actBtn = e.target.closest("button[data-act]");
    if (actBtn) {
      e.stopPropagation();
      const id = actBtn.dataset.id;
      const act = actBtn.dataset.act;
      if (act === "edit") openEditor(id);
      else if (act === "audit") auditSinglePatient(id);
      else if (act === "fill") fillPatientInEdge(id, false);
      else if (act === "resume") fillPatientInEdge(id, true);
      return;
    }

    const cascadeBtn = e.target.closest("button[data-cascade-idx]");
    if (cascadeBtn) {
      e.stopPropagation();
      const idx = Number(cascadeBtn.dataset.cascadeIdx);
      const id = cascadeBtn.dataset.cascadeId;
      const input = tbody.querySelector(`input[data-consec-id="${id}"]`);
      const val = Number(input?.value || 0);
      if (val > 0) {
        resequenceFrom(val, idx).catch((err) => showToast("Error", err.message, "err"));
      }
      return;
    }

    if (e.target.closest("input")) {
      e.stopPropagation();
      return;
    }

    const row = e.target.closest("tr[data-id]");
    if (row) {
      state.selectedPatientId = row.dataset.id;
      renderTable();
      renderChatContext();
    }
  });

  tbody.addEventListener("dblclick", (e) => {
    if (e.target.closest("input, button")) return;
    const row = e.target.closest("tr[data-id]");
    if (row) openEditor(row.dataset.id);
  });

  tbody.addEventListener("change", (e) => {
    const inp = e.target.closest("input[data-consec-id]");
    if (!inp) return;
    const id = inp.dataset.consecId;
    const val = Number(inp.value || 0);
    if (val > 0) {
      updatePatientFields(id, { consecutivo: val }, true).catch((err) =>
        showToast("Error al actualizar consecutivo", err.message, "err")
      );
    }
  });

  // Editor events
  $("btn-close-editor").addEventListener("click", closeEditor);
  $("editor-backdrop").addEventListener("click", (e) => {
    if (e.target === $("editor-backdrop")) closeEditor();
  });

  const syncEditorFolio = () => {
    const p = getPatientById(state.editingPatientId);
    const mm = normalizeMesFolio(p?.mes_folio) || getSelectedMesFolio();
    const aa = normalizeAnioFolio(p?.anio_folio) || getSelectedAnioFolio();
    $("ed-folio").value = calcularFolioPreview($("ed-consecutivo").value, mm, aa);
  };
  $("ed-consecutivo").addEventListener("input", syncEditorFolio);
  $("ed-fecha-ingreso").addEventListener("input", syncEditorFolio);

  $("ed-mujer-edad-fertil").addEventListener("change", () => {
    const val = $("ed-mujer-edad-fertil").value;
    if (val && !val.startsWith("1")) {
      $("ed-semanas-gestacion").value = "";
    }
  });

  $("ed-cie10").addEventListener("input", () => {
    const cie = $("ed-cie10").value.trim().toUpperCase();
    const esStuv = /^[STUV]/.test(cie);
    const ceBox = $("ed-ce-rule-box");
    if (esStuv) {
      ceBox.classList.add("active");
      $("ed-ce-status").textContent = `Causa Externa ACTIVA (CIE-10 '${cie}' inicia con S, T, U o V)`;
      if (!$("ed-ce-codigo").value) $("ed-ce-codigo").value = "X589";
      if (!$("ed-ce-desc").value) $("ed-ce-desc").value = "SE DESCONOCE";
      if (!$("ed-ce-folio").value) $("ed-ce-folio").value = "9999";
    } else {
      ceBox.classList.remove("active");
      $("ed-ce-status").textContent = "Causa Externa NO aplica (CIE-10 no inicia con S, T, U o V — dejar vacía)";
    }
  });

  $("btn-editor-save").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload());
    } catch (err) {
      showToast("Error al guardar", err.message, "err");
    }
  });

  $("btn-editor-audit").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    await updatePatientFields(state.editingPatientId, collectEditorPayload(), true);
    await auditSinglePatient(state.editingPatientId);
  });

  $("chk-include-patient").addEventListener("change", (e) => {
    const desc = $("safety-mode-desc");
    if (e.target.checked) {
      desc.innerHTML =
        "Busca/valida Paciente con parada segura si no aparece o faltan datos, selecciona médico por CURP, omite Procedimientos/Medicamentos/Especialidades y <strong>se detiene siempre antes de <code>#bt_guardar</code></strong>.";
    } else {
      desc.innerHTML =
        "Omite por completo el modal de Paciente, selecciona médico por CURP, omite Procedimientos/Medicamentos/Especialidades y <strong>se detiene siempre antes de <code>#bt_guardar</code></strong>.";
    }
  });

  $("btn-editor-resume").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload(), true);
      await fillPatientInEdge(state.editingPatientId, true);
    } catch (err) {
      showToast("Error al reanudar en Edge", err.message, "err");
    }
  });

  $("btn-editor-fill").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload(), true);
      await fillPatientInEdge(state.editingPatientId, false);
    } catch (err) {
      showToast("Error al llenar en Edge", err.message, "err");
    }
  });

  // Chat events
  $("chat-form").addEventListener("submit", (e) => {
    e.preventDefault();
    sendChatPrompt($("chat-input").value);
  });

  $("chat-input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendChatPrompt($("chat-input").value);
    }
  });

  document.querySelectorAll(".quick-btn[data-prompt]").forEach((btn) => {
    btn.addEventListener("click", () => sendChatPrompt(btn.dataset.prompt));
  });

  $("btn-clear-chat").addEventListener("click", () => {
    state.chatMessages = [];
    $("chat-messages").innerHTML = "";
    appendChatMessage("assistant", "Conversación reiniciada. Selecciona cualquier expediente y pregúntame lo que necesites.");
  });
}

/* SYSTEM UPDATES */
function renderUpdateModal() {
  const info = state.updateInfo;
  if (!info) return;
  $("upd-local-ver").textContent = `v${info.version_local || "1.0.0"}`;
  $("upd-remote-ver").textContent = info.version_remota ? `v${info.version_remota}` : "—";

  const statusEl = $("upd-status-msg");
  const btnNow = $("btn-modal-update-now");

  if (info.actualizacion_disponible) {
    statusEl.className = "alert-item alert-info";
    statusEl.textContent = `Nueva versión v${info.version_remota} disponible.${info.notas_remota ? " " + info.notas_remota : ""}`;
    btnNow.classList.remove("hidden");
  } else if (info.estado_check === "actualizado") {
    statusEl.className = "alert-item alert-info";
    statusEl.textContent = `Tu equipo ya cuenta con la versión más reciente (v${info.version_local}).`;
    btnNow.classList.add("hidden");
  } else if (info.estado_check === "sin_configurar") {
    statusEl.className = "alert-item alert-warning";
    statusEl.textContent =
      "URL de GitHub pendiente de configurar en config_actualizacion.json. Puedes actualizar en cualquier momento usando 'Cargar .zip manual'.";
    btnNow.classList.add("hidden");
  } else {
    statusEl.className = "alert-item alert-warning";
    statusEl.textContent =
      "No se pudo consultar GitHub (sin conexión o red restringida). Puedes aplicar una actualización offline con 'Cargar .zip manual'.";
    btnNow.classList.add("hidden");
  }
}

async function checkForUpdates(manual = false) {
  const btnCheck = $("btn-modal-check-updates");
  if (manual && btnCheck) {
    btnCheck.disabled = true;
    btnCheck.textContent = "Comprobando...";
  }
  try {
    const info = await apiFetch(`/api/system/version${manual ? "?force=true" : ""}`);
    state.updateInfo = info;
    $("version-pill-text").textContent = `v${info.version_local || "1.0.0"}`;

    const pillBtn = $("btn-open-updates");
    const banner = $("update-banner");
    if (info.actualizacion_disponible) {
      pillBtn.classList.add("has-update");
      $("update-banner-ver").textContent = `Nueva versión v${info.version_remota} (actual v${info.version_local})`;
      $("update-banner-notes").textContent = info.notas_remota || "Hay mejoras disponibles para Captura SINBA.";
      banner.classList.remove("hidden");
    } else {
      pillBtn.classList.remove("has-update");
      banner.classList.add("hidden");
    }
    renderUpdateModal();
    if (manual && !info.actualizacion_disponible) {
      showToast(
        `Versión actual v${info.version_local}`,
        info.estado_check === "actualizado"
          ? "No hay versiones nuevas pendientes."
          : "Sin respuesta remota; puedes usar 'Cargar .zip manual'.",
        "info",
        [],
        4000
      );
    }
  } catch {
    // Nunca trabar la app si falla la comprobación en segundo plano
  } finally {
    if (manual && btnCheck) {
      btnCheck.disabled = false;
      btnCheck.textContent = "↻ Buscar actualizaciones";
    }
  }
}

async function waitForServerAndReload() {
  const start = Date.now();
  await new Promise((r) => setTimeout(r, 1500));
  while (Date.now() - start < 30000) {
    try {
      const resp = await fetch("/api/system/version", { cache: "no-store" });
      if (resp.ok) {
        $("restart-title").textContent = "¡Actualización completada!";
        $("restart-msg").textContent = "Recargando la aplicación...";
        setTimeout(() => window.location.reload(), 500);
        return;
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 1100));
  }
  $("restart-title").textContent = "Reinicio pendiente";
  $("restart-msg").textContent = "Actualización aplicada. Recarga la página manualmente si el servidor tardó en iniciar.";
}

async function runSystemUpdate(zipFile = null) {
  const overlay = $("restart-overlay");
  $("restart-title").textContent = zipFile
    ? `Instalando ${zipFile.name}...`
    : "Descargando actualización...";
  $("restart-msg").textContent =
    "Reemplazando archivos de código (sin tocar sesion_actual.json ni edge_perfil_sinba).";
  overlay.classList.remove("hidden");
  $("updates-backdrop").classList.add("hidden");

  try {
    const fd = new FormData();
    if (zipFile) {
      fd.append("file", zipFile);
    }
    fd.append("reiniciar", "true");
    const res = await apiFetch("/api/system/update", { method: "POST", body: fd });
    $("restart-title").textContent = `Actualizado a v${res.version_nueva}`;
    $("restart-msg").textContent = `${res.total_archivos} archivo(s) actualizados. Reiniciando servidor local...`;
    if (res.reiniciando) {
      waitForServerAndReload();
    } else {
      overlay.classList.add("hidden");
      showToast("Actualización aplicada", res.mensaje, "ok");
      checkForUpdates(false);
    }
  } catch (err) {
    overlay.classList.add("hidden");
    showToast("No se pudo actualizar", err.message, "err", [], 8000);
  }
}

(async function bootstrap() {
  initTheme();
  initFolioPeriod();
  initEvents();
  checkFirstUseTerms();
  await refreshStatus();
  await loadSession();
  checkForUpdates(false);
  setInterval(refreshStatus, 25000);
})();
