/*
 * Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
 * Sistema de Asistencia para Captura SINBA — Lógica de interfaz institucional v1.2.0.
 * Prohibida su reproducción, redistribución o apropiación no autorizada.
 */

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
  busyFillIds: new Set(),
  busyAuditId: null,
  updateInfo: null,
  mesFolio: "",
  anioFolio: "26",
  termsLoaded: false,
  termsMandatoryOpen: false,
  estadosFoliosDb: {},
  lastFolioCheck: null,
  pendingDupContext: null,
  canal: "estable",
  versionLocal: "1.3.0",
  dbArchivo: "historial_folios.db",
  featureMultiPestana: false,
  sinbaTabs: [],
  selectedTargetId: "",
  capturasActivas: 0,
  carpetaUrgencias: {
    ruta: "",
    existe: false,
    total_archivos: 0,
    total_registrados_db: 0,
  },
};

let _folioCheckTimer = null;
let _folioCheckSeq = 0;

const THEME_STORAGE_KEY = "sinba_theme";
const MES_FOLIO_STORAGE_KEY = "sinba_mes_folio";
const ANIO_FOLIO_STORAGE_KEY = "sinba_anio_folio";
const TERMS_STORAGE_KEY = "sinba_terminos_aceptados";

const $ = (id) => document.getElementById(id);

const ASSET_VERSION = (() => {
  try {
    const link = document.querySelector('link[href*="/static/styles.css"]');
    const href = link?.getAttribute("href") || "";
    const m = href.match(/[?&]v=([^&#]+)/);
    if (m && m[1]) return decodeURIComponent(m[1]);
  } catch {}
  return "1.3.0";
})();

function svgIcon(name, cls = "icon") {
  const size = cls.includes("icon-lg")
    ? 22
    : cls.includes("icon-md")
    ? 18
    : cls.includes("icon-sm")
    ? 14
    : 16;
  const v = encodeURIComponent(ASSET_VERSION);
  return `<svg class="${cls}" width="${size}" height="${size}" aria-hidden="true"><use href="/static/icons.svg?v=${v}#${name}"></use></svg>`;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function sanitizeStr(str, maxLen = 350) {
  return String(str ?? "")
    .replace(/[\x00-\x1F\x7F]/g, "")
    .trim()
    .slice(0, maxLen);
}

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
  const iconUse = $("icon-theme-toggle")?.querySelector("use");
  const textEl = $("text-theme-toggle");
  if (btn) {
    const iconHrefBase = `/static/icons.svg?v=${encodeURIComponent(ASSET_VERSION)}`;
    if (valid === "dark") {
      if (iconUse) iconUse.setAttribute("href", `${iconHrefBase}#icon-sun`);
      if (textEl) textEl.textContent = "Modo claro";
      btn.setAttribute("aria-label", "Cambiar a Modo claro");
    } else {
      if (iconUse) iconUse.setAttribute("href", `${iconHrefBase}#icon-moon`);
      if (textEl) textEl.textContent = "Modo oscuro";
      btn.setAttribute("aria-label", "Cambiar a Modo oscuro");
    }
  }
}

function initTheme() {
  let saved = null;
  try {
    saved = localStorage.getItem(THEME_STORAGE_KEY);
  } catch {}
  // Modo Claro institucional como tema predeterminado
  const initial = saved === "dark" ? "dark" : "light";
  applyTheme(initial, false);
}

function showToast(title, body = "", type = "info", items = [], durationMs = 6500) {
  const container = $("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  const iconName =
    type === "ok" ? "icon-check-circle" : type === "warn" || type === "err" ? "icon-alert" : "icon-info";
  const listHtml =
    items && items.length
      ? `<ul class="toast-list">${items.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>`
      : "";
  el.innerHTML = `
    <div class="toast-title">${svgIcon(iconName)}<span>${escapeHtml(title)}</span></div>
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
    let msg = data.detail || data.message || `Error HTTP ${resp.status}`;
    if (Array.isArray(msg)) {
      msg = msg.map((e) => e.msg || JSON.stringify(e)).join("; ");
    }
    throw new Error(String(msg));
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
  return String(new Date().getFullYear() % 100).padStart(2, "0");
}

function normalizeMesFolio(val) {
  const raw = String(val ?? "").trim();
  if (!/^\d{1,2}$/.test(raw)) return "";
  const num = Number(raw);
  if (num >= 1 && num <= 12) return String(num).padStart(2, "0");
  return "";
}

function normalizeAnioFolio(val) {
  const raw = String(val ?? "").trim();
  if (/^\d{2}$/.test(raw)) return raw;
  if (/^20\d{2}$/.test(raw)) return raw.slice(-2);
  return "";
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

function syncBuildChannelUI(versionStr, canalStr = "", dbArchivo = "") {
  const ver = String(versionStr || state.versionLocal || "1.3.0").trim();
  const canal = String(canalStr || (ver.toLowerCase().includes("beta") ? "beta" : "estable")).trim().toLowerCase();
  state.versionLocal = ver;
  state.canal = canal;
  if (dbArchivo) state.dbArchivo = dbArchivo;

  const verTxt = `v${ver}`;
  const pill = $("version-pill-text");
  if (pill) pill.textContent = verTxt;
  const footerVer = $("footer-version");
  if (footerVer) footerVer.textContent = verTxt;
  const updVer = $("upd-local-ver");
  if (updVer) updVer.textContent = verTxt;

  const betaTag = $("brand-beta-tag");
  if (betaTag) {
    if (canal === "beta" || ver.toLowerCase().includes("beta")) {
      betaTag.textContent = `BETA · ${verTxt}`;
      betaTag.title = `Compilación beta aislada · Base local ${state.dbArchivo || "historial_folios_beta.db"}`;
      betaTag.classList.remove("hidden");
    } else {
      betaTag.textContent = "";
      betaTag.classList.add("hidden");
    }
  }
}

function syncMultiTabVisibility() {
  const picker = $("sinba-tab-picker");
  if (!picker) return;
  if (state.featureMultiPestana) {
    picker.classList.remove("hidden");
  } else {
    picker.classList.add("hidden");
  }
}

async function verificarFolioEnServidor(mes, anio, consecutivo, registrarAlerta = false) {
  const mm = normalizeMesFolio(mes);
  const aa = normalizeAnioFolio(anio);
  const consecNum = Number(consecutivo);
  if (!mm || !aa || !Number.isInteger(consecNum) || consecNum < 1 || consecNum > 9999) {
    return null;
  }
  const qs = new URLSearchParams({
    mes: mm,
    anio: aa,
    consecutivo: String(consecNum),
    registrar_alerta: registrarAlerta ? "true" : "false",
  });
  return apiFetch(`/api/folios/verificar?${qs.toString()}`);
}

function renderInitialFolioDuplicateBanner(check) {
  const banner = $("folio-dup-banner");
  if (!banner) return;
  if (!check || !check.ocupado || !check.registro_existente) {
    banner.classList.add("hidden");
    return;
  }
  const reg = check.registro_existente;
  const fechaTexto =
    reg.actualizado_en && reg.actualizado_en !== reg.creado_en
      ? `registrado el ${reg.creado_en} (actualizado ${reg.actualizado_en})`
      : `registrado el ${reg.creado_en}`;
  $("folio-dup-title").textContent = `Aviso preventivo: el folio ${check.folio} ya existe localmente (${reg.estado})`;
  $("folio-dup-detail").textContent = `Este folio fue ${fechaTexto}. Verifique para evitar duplicar un folio en SINBA.`;

  const btnJump = $("btn-jump-next-folio");
  const btnJumpTxt = $("btn-jump-next-folio-text");
  if (check.siguiente_consecutivo && check.siguiente_folio) {
    btnJump.classList.remove("hidden");
    btnJump.disabled = false;
    btnJumpTxt.textContent = `Saltar al #${check.siguiente_consecutivo} (${check.siguiente_folio})`;
  } else {
    btnJump.classList.add("hidden");
  }
  banner.classList.remove("hidden");
}

async function checkInitialFolioDuplicate(registrarAlerta = true) {
  const folioVal = ($("input-folio-inicial")?.value || "").trim();
  const mm = getSelectedMesFolio();
  const aa = getSelectedAnioFolio();
  if (!/^\d{1,4}$/.test(folioVal) || Number(folioVal) < 1 || Number(folioVal) > 9999) {
    state.lastFolioCheck = null;
    renderInitialFolioDuplicateBanner(null);
    return null;
  }
  const seq = ++_folioCheckSeq;
  try {
    const res = await verificarFolioEnServidor(mm, aa, Number(folioVal), registrarAlerta);
    if (seq !== _folioCheckSeq) return null;
    state.lastFolioCheck = res;
    renderInitialFolioDuplicateBanner(res);
    return res;
  } catch {
    return null;
  }
}

function scheduleInitialFolioCheck(registrarAlerta = true) {
  clearTimeout(_folioCheckTimer);
  _folioCheckTimer = setTimeout(() => {
    checkInitialFolioDuplicate(registrarAlerta);
  }, 220);
}

async function registrarEstadoFolioSQLite(patient, estado) {
  if (!patient) return null;
  const mm = normalizeMesFolio(patient.mes_folio) || getSelectedMesFolio();
  const aa = normalizeAnioFolio(patient.anio_folio) || getSelectedAnioFolio();
  const consec = Number(patient.consecutivo || 0);
  if (!mm || !aa || !Number.isInteger(consec) || consec < 1 || consec > 9999) {
    showToast("Folio inválido", "El expediente debe contar con Mes, Año y Consecutivo válidos (1 a 9999).", "warn");
    return null;
  }
  const data = await apiFetch("/api/folios/registrar", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      mes: mm,
      anio: aa,
      consecutivo: consec,
      estado,
      patient_id: patient.id,
      hash_pdf: state.session.hash_pdf || "",
      pestana_edge: "Consola Captura SINBA",
    }),
  });
  if (data.estados_folios_db) {
    state.estadosFoliosDb = { ...state.estadosFoliosDb, ...data.estados_folios_db };
  } else if (data.registro?.folio) {
    state.estadosFoliosDb[data.registro.folio] = data.registro;
  }
  patient.estado_folio_db = estado;
  renderAll();
  scheduleInitialFolioCheck(false);
  showToast(
    `Folio ${data.registro?.folio || patient.folio} marcado como ${estado}`,
    `Guardado en el historial local (${data.db_archivo || state.dbArchivo}) sin datos clínicos.`,
    estado === "CONFIRMADO" ? "ok" : "warn",
    [],
    3800
  );
  return data;
}

function openDupFolioModal(patientId, reanudarDesdePaciente, check) {
  state.pendingDupContext = { patientId, reanudarDesdePaciente, check };
  const reg = check.registro_existente || {};
  $("dup-folio-summary").textContent =
    `El folio ${check.folio} ya fue registrado localmente con estado ${reg.estado || "PRELLENADO"} el ${reg.creado_en || "—"}.`;
  $("dup-modal-folio-actual").textContent = `${check.folio} (#${check.consecutivo})`;
  $("dup-modal-folio-siguiente").textContent = check.siguiente_folio
    ? `${check.siguiente_folio} (#${check.siguiente_consecutivo})`
    : "Sin folio libre";
  $("dup-modal-meta").textContent =
    reg.actualizado_en && reg.actualizado_en !== reg.creado_en
      ? `Última actualización local: ${reg.actualizado_en} · Base: ${check.db_archivo || state.dbArchivo}.`
      : `Registro local en ${check.db_archivo || state.dbArchivo} (sin datos personales).`;

  const btnJump = $("btn-dup-jump-folio");
  if (check.siguiente_consecutivo && check.siguiente_folio) {
    btnJump.classList.remove("hidden");
    $("btn-dup-jump-folio-text").textContent = `Saltar al folio #${check.siguiente_consecutivo} (${check.siguiente_folio})`;
  } else {
    btnJump.classList.add("hidden");
  }
  $("dup-folio-backdrop").classList.remove("hidden");
}

function closeDupFolioModal() {
  state.pendingDupContext = null;
  $("dup-folio-backdrop").classList.add("hidden");
}

async function loadBitacoraModal() {
  const tbody = $("bitacora-tbody");
  tbody.innerHTML = `<tr><td colspan="5" class="empty-state">Cargando bitácora técnica...</td></tr>`;
  try {
    const data = await apiFetch("/api/bitacora?limite=80");
    $("bitacora-subtitle").textContent =
      `Base local: ${data.db_archivo} · Canal: ${data.canal} · ${data.total} evento(s) operativos recientes (sin PII)`;
    const eventos = data.eventos || [];
    if (!eventos.length) {
      tbody.innerHTML = `<tr><td colspan="5" class="empty-state">No hay eventos técnicos registrados todavía en esta base local.</td></tr>`;
      return;
    }
    tbody.innerHTML = eventos
      .map((ev) => {
        const nivCls = ev.nivel === "ERROR" ? "badge-err" : ev.nivel === "WARN" ? "badge-warn" : "badge-navy";
        return `
          <tr>
            <td class="mono">${escapeHtml(ev.fecha_hora)}</td>
            <td><span class="badge ${nivCls}">${escapeHtml(ev.nivel)}</span></td>
            <td class="mono">${escapeHtml(ev.codigo_evento)}</td>
            <td class="mono">${escapeHtml(ev.folio_relacionado || "—")}</td>
            <td>${escapeHtml(ev.detalle_operativo || "")}</td>
          </tr>
        `;
      })
      .join("");
  } catch (err) {
    tbody.innerHTML = `<tr><td colspan="5" class="empty-state">Error al consultar bitácora: ${escapeHtml(err.message)}</td></tr>`;
  }
}

function formatSinbaTabOption(tab) {
  const estadoTxt = tab.ocupada ? "En captura" : "Disponible";
  const titCorto = (tab.titulo || "SINBA-SEUL").slice(0, 22);
  return `${tab.indice_visual} · ${titCorto} (${estadoTxt})`;
}

function updateSelectedTabStatusPill() {
  const pill = $("sinba-tab-state-pill");
  if (!pill) return;
  const tab = state.sinbaTabs.find((t) => t.target_id === state.selectedTargetId);
  if (!tab) {
    pill.className = "badge badge-neutral";
    pill.textContent = state.sinbaTabs.length ? "Sin selección" : "Sin SINBA";
    return;
  }
  if (tab.ocupada) {
    pill.className = "badge badge-warn";
    pill.textContent = tab.folio_activo ? `En captura (${tab.folio_activo})` : "En captura";
  } else {
    pill.className = "badge badge-done";
    pill.textContent = "Disponible";
  }
}

function renderSinbaTabsSelector(pestanas = null) {
  if (Array.isArray(pestanas)) {
    state.sinbaTabs = pestanas;
  }
  const sel = $("select-sinba-tab");
  if (!sel) return;

  const tabs = state.sinbaTabs || [];
  sel.innerHTML = "";
  if (!tabs.length) {
    const opt = document.createElement("option");
    opt.value = "";
    opt.textContent = "Sin pestañas SINBA abiertas";
    sel.appendChild(opt);
    state.selectedTargetId = "";
    updateSelectedTabStatusPill();
    return;
  }

  for (const t of tabs) {
    const opt = document.createElement("option");
    opt.value = t.target_id;
    opt.textContent = formatSinbaTabOption(t);
    sel.appendChild(opt);
  }

  const stillExists = tabs.some((t) => t.target_id === state.selectedTargetId);
  if (!stillExists) {
    const firstFree = tabs.find((t) => !t.ocupada);
    state.selectedTargetId = (firstFree || tabs[0]).target_id;
  }
  sel.value = state.selectedTargetId;
  updateSelectedTabStatusPill();
}

async function refreshSinbaTabs(showFeedback = false) {
  if (!state.featureMultiPestana) {
    syncMultiTabVisibility();
    return null;
  }
  const btn = $("btn-refresh-tabs");
  if (showFeedback && btn) btn.disabled = true;
  try {
    const data = await apiFetch("/api/edge/pestanas");
    state.capturasActivas = Number(data.capturas_activas || 0);
    renderSinbaTabsSelector(data.pestanas || []);

    const pillSinba = $("pill-sinba");
    if (data.conectado && data.total_sinba > 0) {
      pillSinba.className = "status-pill ok";
      $("pill-sinba-text").textContent =
        data.total_sinba > 1 ? `SINBA (${data.total_sinba} pestañas)` : "SINBA activo";
    } else if (data.conectado) {
      pillSinba.className = "status-pill warn";
      $("pill-sinba-text").textContent = "Sin pestaña SINBA";
    } else {
      pillSinba.className = "status-pill";
      $("pill-sinba-text").textContent = "SINBA en espera";
    }

    if (showFeedback) {
      showToast(
        "Pestañas SINBA actualizadas",
        data.total_sinba
          ? `${data.total_sinba} pestaña(s) de SINBA detectada(s) en Microsoft Edge.`
          : "No se detectaron pestañas abiertas del portal SINBA.",
        data.total_sinba ? "ok" : "warn",
        [],
        3200
      );
    }
    return data;
  } catch (err) {
    if (showFeedback) {
      showToast("Error al consultar pestañas SINBA", err.message, "err");
    }
    return null;
  } finally {
    if (showFeedback && btn) btn.disabled = false;
  }
}

function renderUrgenciasFolderBadge(info = null) {
  if (info && typeof info === "object") {
    state.carpetaUrgencias = {
      ruta: info.ruta || state.carpetaUrgencias.ruta || "",
      existe: Boolean(info.existe ?? true),
      total_archivos: Number(info.total_archivos || 0),
      total_registrados_db: Number(info.total_registrados_db || 0),
    };
  }
  const badge = $("urgencias-folder-count");
  const btn = $("btn-read-urgencias-folder");
  const n = state.carpetaUrgencias.total_archivos;
  if (badge) {
    badge.textContent = n === 1 ? "1 PDF" : `${n} PDFs`;
    badge.className = `badge mono ${n > 0 ? "badge-done" : "badge-neutral"}`;
  }
  if (btn && state.carpetaUrgencias.ruta) {
    btn.title = `Carpeta: ${state.carpetaUrgencias.ruta} (${n} archivo(s) PDF disponibles)`;
  }
}

async function refreshStatus() {
  try {
    const data = await apiFetch("/api/status");
    if (data.catalogos) state.catalogos = data.catalogos;
    if (data.version_info) {
      syncBuildChannelUI(data.version_info.version, data.version_info.canal, data.folio_db?.db_archivo);
    }
    if (data.carpeta_urgencias) {
      renderUrgenciasFolderBadge(data.carpeta_urgencias);
    }
    state.featureMultiPestana = Boolean(data.features?.multi_pestana);
    syncMultiTabVisibility();
    state.capturasActivas = Number(data.capturas_activas || 0);
    if (state.featureMultiPestana && Array.isArray(data.pestanas_sinba)) {
      renderSinbaTabsSelector(data.pestanas_sinba);
    }

    // Estado de Microsoft Edge CDP
    const pillEdge = $("pill-edge");
    const btnLaunch = $("btn-launch-edge");
    if (data.edge.conectado) {
      pillEdge.className = "status-pill ok";
      $("pill-edge-text").textContent = `Edge 9222 (${data.edge.total_pestanas} pestañas)`;
      btnLaunch.classList.add("hidden");
    } else {
      pillEdge.className = "status-pill err";
      $("pill-edge-text").textContent = "Edge 9222 inactivo";
      btnLaunch.classList.remove("hidden");
    }

    // Estado de pestaña SINBA
    const pillSinba = $("pill-sinba");
    const totalSinba = Number(data.edge.total_sinba || (data.pestanas_sinba || []).length || 0);
    if (data.edge.sinba_abierto) {
      pillSinba.className = "status-pill ok";
      $("pill-sinba-text").textContent =
        state.featureMultiPestana && totalSinba > 1 ? `SINBA (${totalSinba} pestañas)` : "SINBA activo";
    } else if (data.edge.conectado) {
      pillSinba.className = "status-pill warn";
      $("pill-sinba-text").textContent = "Sin pestaña SINBA";
    } else {
      pillSinba.className = "status-pill";
      $("pill-sinba-text").textContent = "SINBA en espera";
    }

    // Estado de Ollama local (100% opcional para equipos sin IA local)
    const pillOllama = $("pill-ollama");
    const selModel = $("select-ollama-model");
    const prevModel = selModel.value;
    const modelosLocales = Array.isArray(data.ollama?.modelos) ? data.ollama.modelos : [];
    state.ollamaConnected = Boolean(data.ollama?.conectado && modelosLocales.length > 0);
    if (state.ollamaConnected) {
      pillOllama.className = "status-pill ok";
      $("pill-ollama-text").textContent = `Ollama local (${modelosLocales.length})`;
      selModel.classList.remove("hidden");
      selModel.innerHTML = "";
      for (const m of modelosLocales) {
        const opt = document.createElement("option");
        opt.value = m;
        opt.textContent = m;
        selModel.appendChild(opt);
      }
      state.ollamaModel =
        prevModel && modelosLocales.includes(prevModel)
          ? prevModel
          : data.ollama.modelo_default;
      selModel.value = state.ollamaModel;
      $("chat-model-label").textContent = `Modelo local activo: ${state.ollamaModel}`;
    } else {
      pillOllama.className = "status-pill";
      $("pill-ollama-text").textContent = "Sin Ollama local (opcional)";
      selModel.classList.add("hidden");
      $("chat-model-label").textContent = "Asistente local no disponible en este equipo (opcional)";
      if (!state.autoCollapsedChatOnce) {
        $("workspace").classList.add("chat-collapsed");
        state.autoCollapsedChatOnce = true;
      }
    }

    // Selector de PDFs locales
    const selPdf = $("select-local-pdf");
    const prevPdf = selPdf.value;
    selPdf.innerHTML = `<option value="">— Seleccionar documento local —</option>`;
    for (const p of data.pdfs_locales || []) {
      const opt = document.createElement("option");
      opt.value = p.nombre;
      opt.textContent = `${p.nombre} (${p.tamano_kb} KB)`;
      selPdf.appendChild(opt);
    }
    if (prevPdf) selPdf.value = prevPdf;
  } catch (err) {
    showToast("Error al consultar el estado del servicio", err.message, "err");
  }
}

async function loadSession() {
  try {
    const ses = await apiFetch("/api/session");
    state.session = ses;
    state.estadosFoliosDb = ses.estados_folios_db || {};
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
    scheduleInitialFolioCheck(false);
  } catch (err) {
    showToast("Error al cargar la sesión local", err.message, "err");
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
  $("batch-filename").textContent = state.session.archivo_pdf || "Sin documento cargado";
  $("batch-meta").textContent = state.session.archivo_pdf
    ? `Prefijo ${mm}${aa}0... · Consecutivo inicial: #${state.session.consecutivo_inicial || "—"} · Cargado ${state.session.fecha_carga || ""} · Folio PDF descartado`
    : `Prefijo activo ${mm}${aa}0... · Cargue una Hoja Diaria PDF para iniciar`;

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
  const ceTxt = p.requiere_causa_externa ? " · Causa Externa: X589/9999" : "";
  $("chat-context-value").textContent = `Pág. ${p.pagina} · Folio ${p.folio || "—"} · ${p.paciente || "SIN NOMBRE"} · ${p.cie10 || "SIN CIE"}${ceTxt}`;
}

function renderTable() {
  const tbody = $("patients-tbody");
  const allRegs = state.session.registros || [];
  if (!allRegs.length) {
    tbody.innerHTML = `
      <tr>
        <td colspan="8" class="empty-state">
          Capture el <strong>folio consecutivo inicial de Estadística</strong> (ej. 145) y seleccione una Hoja Diaria en formato PDF para generar el lote de expedientes.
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
    } else if (state.filter === "especiales") {
      const esEspecial = Boolean(r.tiene_multiples_diagnosticos || r.es_paciente_desconocido || r.posible_paciente_nn);
      if (!esEspecial) return false;
    } else if (state.filter !== "todos" && r.estado !== state.filter) {
      return false;
    }
    if (!q) return true;
    const extraDiags = (r.diagnosticos || []).map((d) => `${d.codigo || ""} ${d.descripcion || ""}`).join(" ");
    const hay = `${r.folio} ${r.consecutivo} ${r.paciente} ${r.medico} ${r.curp_medico} ${r.cie10} ${r.descripcion_cie} ${extraDiags} ${r.tipo_urgencia} ${r.tipo_cama} ${r.alta_por}`.toUpperCase();
    return hay.includes(q);
  });

  if (!filtered.length) {
    tbody.innerHTML = `<tr><td colspan="8" class="empty-state">No se encontraron expedientes que coincidan con el criterio de filtrado.</td></tr>`;
    return;
  }

  tbody.innerHTML = filtered
    .map((r) => {
      const globalIdx = allRegs.findIndex((x) => x.id === r.id);
      const isSelected = r.id === state.selectedPatientId;
      const isDup = dups.has(r.folio);
      const isFilled = r.estado === "Llenado";
      const isPausedManual = Boolean(r.pausado_en_paciente) || r.estado === "Requiere revisión manual";
      const isFilling = state.busyFillIds.has(r.id);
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
        : `<span class="badge badge-curp-no" title="Sin CURP válida${r.curp_paciente_raw ? ` (PDF: ${escapeHtml(r.curp_paciente_raw)})` : ""} · Búsqueda por Nombre y Fecha de nacimiento">Sin CURP</span>`;

      const domBadge = r.domicilio_completo
        ? ""
        : `<span class="badge badge-warn" title="Datos de domicilio incompletos en PDF: ${escapeHtml((r.domicilio_faltantes || []).join(", "))}">Dom. incompleto</span>`;

      const pendNN = Array.isArray(r.campos_pendientes_confirmar) ? r.campos_pendientes_confirmar : [];
      let nnBadgeHtml = "";
      if (r.es_paciente_desconocido) {
        nnBadgeHtml = `<span class="badge badge-warn" title="Perfil Paciente NN / Desconocido activo (${pendNN.length} campo(s) en amarillo por confirmar)">Paciente NN${pendNN.length ? ` · ${pendNN.length} por confirmar` : ""}</span>`;
      } else if (r.posible_paciente_nn) {
        nnBadgeHtml = `<button type="button" class="btn-mini-folio is-omit" data-act="apply-nn" data-id="${escapeHtml(r.id)}" title="Aplicar perfil administrativo estándar para paciente NN / inconsciente">Aplicar perfil NN</button>`;
      }
      const hashPrevBadge = r.ya_registrado_hash_db
        ? `<span class="badge badge-navy" title="Coincidencia hash_pdf en SQLite (folio previo ${escapeHtml(r.folio_previo_db || "—")})">Hash en SQLite (${escapeHtml(r.folio_previo_db || "previo")})</span>`
        : "";

      const diagsList = Array.isArray(r.diagnosticos) ? r.diagnosticos : [];
      const hasMultiDx = diagsList.length > 1;
      const multiDxBadgeHtml = hasMultiDx
        ? `<span class="badge badge-multi-dx" title="Expediente con ${diagsList.length} diagnósticos CIE-10. Capture todos en SINBA para no omitir secundarios.">⚠ ${diagsList.length} diagnósticos</span>`
        : "";
      const multiDxChipsHtml = hasMultiDx
        ? `<div class="multi-dx-chips">${diagsList
            .slice(1, 5)
            .map(
              (d, idxD) =>
                `<span class="dx-chip" title="Diagnóstico #${idxD + 2}: ${escapeHtml(d.codigo)} — ${escapeHtml(d.descripcion || "Sin descripción")}">+${idxD + 2} ${escapeHtml(d.codigo)}</span>`
            )
            .join("")}</div>`
        : "";

      const pauseHintHtml =
        isPausedManual && r.motivo_pausa_paciente
          ? `<div class="pause-snippet" title="${escapeHtml(r.motivo_pausa_paciente)}">${svgIcon("icon-alert", "icon-sm")}<span>${escapeHtml(r.motivo_pausa_paciente)}</span></div>`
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
        auditBadge = `<span class="badge ${cls}" title="${escapeHtml(r.auditoria_ia.resumen)}">Validación IA: ${escapeHtml(st)}</span>`;
      }

      const dbRec = state.estadosFoliosDb[r.folio] || null;
      const dbEstado = dbRec ? dbRec.estado : r.estado_folio_db || "";
      let dbBadge = "";
      if (dbEstado) {
        const dbCls = dbEstado === "CONFIRMADO" ? "badge-done" : dbEstado === "OMITIDO" ? "badge-warn" : "badge-navy";
        const pestInfo = dbRec?.pestana_edge ? ` · ${dbRec.pestana_edge}` : "";
        const dbTip = dbRec ? `Registrado: ${dbRec.creado_en} · Actualizado: ${dbRec.actualizado_en}${pestInfo}` : "Estado en historial SQLite local";
        dbBadge = `<span class="badge ${dbCls}" title="${escapeHtml(dbTip)}">SQLite: ${escapeHtml(dbEstado)}</span>`;
      }
      const dbQuickHtml =
        dbEstado || isFilled
          ? `<div class="folio-db-quick-row">
               ${
                 dbEstado !== "CONFIRMADO"
                   ? `<button type="button" class="btn-mini-folio is-confirm" data-act="folio-confirm" data-id="${escapeHtml(r.id)}" title="Marcar folio como CONFIRMADO en historial local">Confirmar</button>`
                   : ""
               }
               ${
                 dbEstado !== "OMITIDO"
                   ? `<button type="button" class="btn-mini-folio is-omit" data-act="folio-omit" data-id="${escapeHtml(r.id)}" title="Marcar folio como OMITIDO en historial local">Omitir</button>`
                   : ""
               }
             </div>`
          : "";

      const ceBadge = r.requiere_causa_externa
        ? `<span class="badge badge-warn" title="CIE-10 inicia con S, T, U o V">C. Ext.: ${escapeHtml(r.causa_externa?.codigo_cie || "X589")} / ${escapeHtml(r.causa_externa?.folio_lesion || "9999")}</span>`
        : "";
      const hvBadge = `<span class="badge badge-neutral" title="Llenado de hoja violencia/lesión en PDF">Lesión PDF: ${escapeHtml(r.hoja_violencia_lesion || "NO")}</span>`;

      const resumeBtnHtml = isPausedManual
        ? `<button type="button" class="btn btn-xs btn-amber" data-act="resume" data-id="${escapeHtml(r.id)}" ${isFilling ? "disabled" : ""} title="Continuar la captura de Urgencia tras completar al Paciente en SINBA">
             ${svgIcon("icon-refresh")}
             <span>${isFilling ? "Reanudando..." : "Reanudar captura"}</span>
           </button>`
        : "";

      return `
        <tr data-id="${escapeHtml(r.id)}" class="${isSelected ? "selected-row" : ""} ${isFilled ? "row-filled" : ""} ${isPausedManual ? "row-manual" : ""} ${r.es_paciente_desconocido && pendNN.length ? "row-nn-pending" : ""} ${hasMultiDx ? "row-multi-dx" : ""}">
          <td class="mono">${escapeHtml(r.pagina)}</td>
          <td>
            <div class="folio-cell">
              <div class="consec-edit-row">
                <input
                  type="number"
                  class="consec-inline-input"
                  data-consec-id="${escapeHtml(r.id)}"
                  value="${escapeHtml(r.consecutivo || "")}"
                  min="1"
                  max="9999"
                  aria-label="Consecutivo de Estadística página ${escapeHtml(r.pagina)}"
                  title="Modificar consecutivo de Estadística"
                />
                <button
                  type="button"
                  class="btn-cascade"
                  data-cascade-idx="${globalIdx}"
                  data-cascade-id="${escapeHtml(r.id)}"
                  aria-label="Continuar secuencia hacia abajo"
                  title="Aplicar secuencia consecutiva (+1) desde este expediente hacia abajo"
                >${svgIcon("icon-arrow-down", "icon-sm")}</button>
              </div>
              <span class="folio-pill ${isDup ? "dup" : ""}" title="${isDup ? "Folio duplicado en el lote" : "Folio de Estadística (8 dígitos)"}">
                ${escapeHtml(r.folio || "SIN FOLIO")}${isDup ? svgIcon("icon-alert", "icon-sm") : ""}
              </span>
            </div>
          </td>
          <td>
            <div class="person-name">${escapeHtml(r.paciente || "SIN NOMBRE")}</div>
            <div class="patient-meta-row">
              ${curpBadge}
              ${r.tiene_curp_valida ? `<span class="curp-tag">${escapeHtml(r.curp_paciente)}</span>` : ""}
              ${domBadge}
              ${nnBadgeHtml}
              ${hashPrevBadge}
            </div>
            <div class="doctor-line">
              <span>Médico: ${escapeHtml(r.medico || "NO REGISTRADO")}</span>
              ${r.curp_medico ? `<span class="curp-tag" title="CURP del médico responsable">${escapeHtml(r.curp_medico)}</span>` : `<span class="badge badge-warn">Sin CURP médico</span>`}
            </div>
            ${pauseHintHtml}
          </td>
          <td>
            <div class="time-stack">
              <div><span class="time-lbl">Ing.:</span>${escapeHtml(r.fecha_ingreso)} ${escapeHtml(r.hora_ingreso)}</div>
              <div><span class="time-lbl">Alt.:</span>${escapeHtml(r.fecha_alta)} ${escapeHtml(r.hora_alta)} ${r.alta_calculada_auto ? `<span class="badge badge-navy">+30m</span>` : ""}</div>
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
                ${multiDxBadgeHtml}
                ${ceBadge}
                ${hvBadge}
              </div>
              <div class="cie-desc" title="${escapeHtml(r.descripcion_cie || "")}">${escapeHtml(r.descripcion_cie || "Sin descripción")}</div>
              ${multiDxChipsHtml}
            </div>
          </td>
          <td>
            <div class="status-stack">
              <span class="badge ${estadoClass}">${escapeHtml(r.estado)}</span>
              ${dbBadge}
              ${dbQuickHtml}
              ${errCount ? `<span class="badge badge-err">${errCount} error${errCount > 1 ? "es" : ""}</span>` : ""}
              ${warnCount ? `<span class="badge badge-warn">${warnCount} observación${warnCount > 1 ? "es" : ""}</span>` : ""}
              ${auditBadge}
            </div>
          </td>
          <td>
            <div class="actions-cell">
              <button type="button" class="btn btn-xs btn-secondary" data-act="edit" data-id="${escapeHtml(r.id)}" title="Editar campos del expediente">
                ${svgIcon("icon-edit")}
                <span>Editar</span>
              </button>
              <button type="button" class="btn btn-xs btn-accent" data-act="audit" data-id="${escapeHtml(r.id)}" ${isAuditing ? "disabled" : ""} title="Validar expediente con asistente local">
                ${svgIcon("icon-check-circle")}
                <span>${isAuditing ? "Validando..." : "Validar"}</span>
              </button>
              ${resumeBtnHtml}
              <button type="button" class="btn btn-xs btn-emerald" data-act="fill" data-id="${escapeHtml(r.id)}" ${isFilling ? "disabled" : ""} title="Iniciar captura asistida en SINBA (detenido antes de guardar)">
                ${svgIcon("icon-play")}
                <span>${isFilling ? "Capturando..." : "Iniciar captura en SINBA"}</span>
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

/* PROCESAMIENTO DE HOJA DIARIA PDF */
async function handleProcessPdf() {
  const errBox = $("loader-error");
  errBox.classList.add("hidden");

  const mesVal = normalizeMesFolio($("select-mes-folio").value);
  const anioVal = normalizeAnioFolio($("input-anio-folio").value);
  if (!mesVal || !anioVal) {
    errBox.textContent = "Seleccione un Mes (01 a 12) y un Año de 2 dígitos válido (ej. 26 o 25) para construir el folio.";
    errBox.classList.remove("hidden");
    return;
  }
  applyFolioPeriodUI(mesVal, anioVal, true);

  const folioVal = $("input-folio-inicial").value.trim();
  const folioNum = Number(folioVal);
  const folioBox = document.querySelector(".folio-required-box");
  if (!/^\d{1,4}$/.test(folioVal) || folioNum < 1 || folioNum > 9999) {
    folioBox.classList.add("shake");
    errBox.textContent =
      "Capture obligatoriamente un folio consecutivo inicial válido entre 1 y 9999 antes de procesar el documento PDF.";
    errBox.classList.remove("hidden");
    $("input-folio-inicial").focus();
    setTimeout(() => folioBox.classList.remove("shake"), 1200);
    return;
  }

  const localPdf = $("select-local-pdf").value;
  if (!state.selectedFile && !localPdf) {
    errBox.textContent = "Seleccione o arrastre un documento PDF de Hoja Diaria (o elija uno de la carpeta local).";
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
  btn.innerHTML = `${svgIcon("icon-file-pdf")}<span>Procesando documento...</span>`;
  try {
    const ses = await apiFetch("/api/upload", { method: "POST", body: formData });
    state.session = ses;
    state.estadosFoliosDb = ses.estados_folios_db || {};
    state.selectedPatientId = ses.registros[0]?.id || null;
    applyFolioPeriodUI(ses.mes_folio || mesVal, ses.anio_folio || anioVal, true);
    renderAll();
    scheduleInitialFolioCheck(false);
    showToast(
      `Documento cargado: ${ses.archivo_pdf}`,
      `${ses.total_paginas} página(s) procesadas con prefijo ${ses.mes_folio}${ses.anio_folio}0... desde consecutivo #${ses.consecutivo_inicial}. El folio impreso en el PDF fue descartado.`,
      "ok"
    );
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
    btn.innerHTML = `${svgIcon("icon-file-pdf")}<span>Procesar PDF y generar folios</span>`;
  }
}

/* CARPETA LOCAL OPCIONAL DE URGENCIAS (Escritorio\PDF_Hojas_Urgencias) */
async function handleReadUrgenciasFolder() {
  const errBox = $("loader-error");
  errBox.classList.add("hidden");

  const mesVal = normalizeMesFolio($("select-mes-folio").value);
  const anioVal = normalizeAnioFolio($("input-anio-folio").value);
  if (!mesVal || !anioVal) {
    errBox.textContent = "Seleccione un Mes (01 a 12) y un Año de 2 dígitos válido (ej. 26 o 25) para construir el folio.";
    errBox.classList.remove("hidden");
    return;
  }
  applyFolioPeriodUI(mesVal, anioVal, true);

  const folioVal = $("input-folio-inicial").value.trim();
  const folioNum = Number(folioVal);
  const folioBox = document.querySelector(".folio-required-box");
  if (!/^\d{1,4}$/.test(folioVal) || folioNum < 1 || folioNum > 9999) {
    folioBox.classList.add("shake");
    errBox.textContent =
      "Capture obligatoriamente un folio consecutivo inicial válido entre 1 y 9999 antes de leer la carpeta de Urgencias.";
    errBox.classList.remove("hidden");
    $("input-folio-inicial").focus();
    setTimeout(() => folioBox.classList.remove("shake"), 1200);
    return;
  }

  const modoDuplicados = $("chk-urgencias-omitir-dup")?.checked ? "omitir" : "marcar";
  const btn = $("btn-read-urgencias-folder");
  btn.disabled = true;
  try {
    const ses = await apiFetch("/api/urgencias/leer", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        folio_inicial: folioNum,
        mes_folio: mesVal,
        anio_folio: anioVal,
        modo_duplicados: modoDuplicados,
      }),
    });
    state.session = ses;
    state.estadosFoliosDb = ses.estados_folios_db || {};
    state.selectedPatientId = ses.registros[0]?.id || null;
    applyFolioPeriodUI(ses.mes_folio || mesVal, ses.anio_folio || anioVal, true);
    renderAll();
    scheduleInitialFolioCheck(false);

    const res = ses.resumen_carpeta || {};
    const banner = $("urgencias-summary-banner");
    const txt = $("urgencias-summary-text");
    const extraDup =
      res.paginas_omitidas_hash > 0
        ? ` · ${res.paginas_omitidas_hash} omitida(s) por hash_pdf ya registrado en SQLite`
        : res.paginas_marcadas_hash > 0
        ? ` · ${res.paginas_marcadas_hash} marcada(s) por coincidencia hash_pdf en SQLite`
        : "";
    if (banner && txt) {
      txt.textContent = `Carpeta Urgencias (${res.ruta || "Escritorio\\PDF_Hojas_Urgencias"}): ${res.archivos_leidos || 0} PDF(s), ${res.paginas_totales || 0} página(s) leídas, ${res.paginas_cargadas || 0} expediente(s) en lote${extraDup}.`;
      banner.classList.remove("hidden");
    }

    showToast(
      `Carpeta de Urgencias leída (${res.archivos_leidos || 0} PDF)`,
      `${res.paginas_cargadas || 0} expediente(s) cargados de ${res.paginas_totales || 0} página(s)${extraDup}.`,
      res.paginas_cargadas > 0 ? "ok" : "warn",
      [],
      7000
    );
    await refreshStatus();
  } catch (err) {
    errBox.textContent = err.message;
    errBox.classList.remove("hidden");
  } finally {
    btn.disabled = false;
  }
}

async function applyQuickNNProfile(patientId, activar = true, confirmarCampos = null) {
  const payload = { activar };
  if (Array.isArray(confirmarCampos)) {
    payload.confirmar_campos = confirmarCampos;
  }
  const data = await apiFetch(`/api/patients/${encodeURIComponent(patientId)}/perfil-nn`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.session.registros = data.registros;
  if (data.estados_folios_db) state.estadosFoliosDb = data.estados_folios_db;
  renderAll();
  if (Array.isArray(confirmarCampos)) {
    showToast("Campos NN confirmados", "Se limpiaron las marcas amarillas pendientes de confirmación.", "ok", [], 3800);
  } else if (activar) {
    const pend = data.patient?.campos_pendientes_confirmar?.length || 0;
    showToast(
      "Perfil rápido Paciente NN activado",
      `Se prellenaron campos administrativos estándar y se marcaron ${pend} campo(s) en amarillo para confirmar.`,
      "warn",
      [],
      5500
    );
  } else {
    showToast("Perfil NN desactivado", "El expediente volvió a captura ordinaria.", "info", [], 3200);
  }
  return data.patient;
}

async function createNewNNPatient() {
  const mm = getSelectedMesFolio();
  const aa = getSelectedAnioFolio();
  const folioInputVal = Number($("input-folio-inicial")?.value || 0);
  const payload = { mes_folio: mm, anio_folio: aa };
  if (!(state.session.registros || []).length && Number.isInteger(folioInputVal) && folioInputVal >= 1 && folioInputVal <= 9999) {
    payload.consecutivo = folioInputVal;
  }
  const data = await apiFetch("/api/session/paciente-nn", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.session = data;
  state.estadosFoliosDb = data.estados_folios_db || {};
  const created = data.patient;
  if (created?.id) {
    state.selectedPatientId = created.id;
    renderAll();
    openEditor(created.id);
    showToast(
      `Paciente NN agregado · Folio ${created.folio || "—"}`,
      "Campos administrativos estándar prellenados. Revise y confirme en amarillo los datos pendientes.",
      "warn",
      [],
      6000
    );
  } else {
    renderAll();
  }
}

/* ACTUALIZACIÓN Y RENUMERACIÓN EN LOTE */
async function updatePatientFields(patientId, patch, silent = false) {
  const data = await apiFetch(`/api/patients/${encodeURIComponent(patientId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  state.session.registros = data.registros;
  if (data.estados_folios_db) state.estadosFoliosDb = data.estados_folios_db;
  renderAll();
  if (!silent) {
    showToast("Expediente actualizado", `Folio ${data.patient.folio || "—"} guardado localmente.`, "ok", [], 3200);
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
  if (ses.estados_folios_db) state.estadosFoliosDb = ses.estados_folios_db;
  applyFolioPeriodUI(ses.mes_folio || mm, ses.anio_folio || aa, true);
  renderAll();
  scheduleInitialFolioCheck(false);
  const detalle = payload.folio_inicial
    ? `Prefijo ${mm}${aa}0... y secuencia desde #${payload.folio_inicial} (página ${desdeIndice + 1} en adelante).`
    : `Prefijo actualizado a ${mm}${aa}0... en los expedientes pendientes de captura.`;
  showToast("Folios recalculados", detalle, "ok", [], 3500);
}

async function syncFolioPeriodToSession(includeFolioInicial = false, silent = false) {
  const mm = normalizeMesFolio($("select-mes-folio")?.value);
  const aa = normalizeAnioFolio($("input-anio-folio")?.value);
  if (!mm || !aa) {
    if (!silent) {
      showToast("Periodo de folio inválido", "Verifique que Mes esté entre 01 y 12 y Año tenga 2 dígitos (ej. 26 o 25).", "warn");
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
  if (includeFolioInicial && folioVal > 0 && folioVal <= 9999) {
    payload.folio_inicial = folioVal;
  }

  const ses = await apiFetch("/api/session/resequence", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  state.session = ses;
  if (ses.estados_folios_db) state.estadosFoliosDb = ses.estados_folios_db;
  renderAll();
  scheduleInitialFolioCheck(false);
  if (!silent && (ses.registros || []).length > 0) {
    const noLlenados = ses.registros.filter((r) => r.estado !== "Llenado").length;
    showToast(
      `Folios recalculados (${mm}${aa}0...)`,
      includeFolioInicial && folioVal > 0
        ? `${noLlenados} expediente(s) actualizados desde el consecutivo #${folioVal}.`
        : `${noLlenados} expediente(s) pendientes actualizados al prefijo ${mm}${aa}0...`,
      "ok",
      [],
      3600
    );
  }
}

/* VALIDACIÓN LOCAL CON OLLAMA */
async function auditSinglePatient(patientId) {
  state.busyAuditId = patientId;
  renderTable();
  const btnEd = $("btn-editor-audit");
  if (btnEd) btnEd.disabled = true;

  try {
    const data = await apiFetch(`/api/patients/${encodeURIComponent(patientId)}/audit`, {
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
        `Validación de expediente (${aud.estado_auditoria}) · ${data.patient.folio}`,
        aud.resumen,
        aud.estado_auditoria === "APROBADO" ? "ok" : "warn",
        aud.alertas || []
      );
    } else {
      showToast("Validación local no disponible", aud.resumen || aud.error, "err");
    }
  } catch (err) {
    showToast("Error en validación local", err.message, "err");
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
  btn.innerHTML = `${svgIcon("icon-clipboard-check")}<span>Validando lote...</span>`;
  try {
    const data = await apiFetch("/api/session/audit-all", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ model: state.ollamaModel }),
    });
    state.session.registros = data.registros;
    renderAll();
    showToast(
      "Validación de lote concluida",
      `${data.auditados} de ${data.total} expedientes validados con ${state.ollamaModel}.`,
      data.errores ? "warn" : "ok"
    );
  } catch (err) {
    showToast("No se pudo validar el lote", err.message, "err");
  } finally {
    btn.disabled = false;
    btn.innerHTML = `${svgIcon("icon-clipboard-check")}<span>Validar lote</span>`;
  }
}

/* CAPTURA ASISTIDA EN SINBA (MICROSOFT EDGE CDP MULTI-PESTAÑA) */
async function fillPatientInEdge(patientId, reanudarDesdePaciente = false, omitirVerificacionDuplicado = false) {
  const patient = getPatientById(patientId);
  if (!omitirVerificacionDuplicado && patient && !reanudarDesdePaciente) {
    try {
      const mm = normalizeMesFolio(patient.mes_folio) || getSelectedMesFolio();
      const aa = normalizeAnioFolio(patient.anio_folio) || getSelectedAnioFolio();
      const consec = Number(patient.consecutivo || 0);
      if (mm && aa && Number.isInteger(consec) && consec >= 1 && consec <= 9999) {
        const check = await verificarFolioEnServidor(mm, aa, consec, true);
        if (check && check.ocupado) {
          openDupFolioModal(patientId, reanudarDesdePaciente, check);
          return;
        }
      }
    } catch {
      // Si falla la consulta preventiva, no bloquear captura legítima
    }
  }

  const targetIdElegido = state.featureMultiPestana
    ? ($("select-sinba-tab")?.value || state.selectedTargetId || "").trim() || null
    : null;

  state.busyFillIds.add(patientId);
  if (targetIdElegido) {
    state.sinbaTabs = state.sinbaTabs.map((t) =>
      t.target_id === targetIdElegido
        ? { ...t, ocupada: true, estado: "capturando", folio_activo: patient?.folio || "" }
        : t
    );
    renderSinbaTabsSelector();
  }
  renderTable();

  const btnEdFill = $("btn-editor-fill");
  const btnEdResume = $("btn-editor-resume");
  if (btnEdFill && state.editingPatientId === patientId) {
    btnEdFill.disabled = true;
    btnEdFill.innerHTML = `${svgIcon("icon-play")}<span>${reanudarDesdePaciente ? "Reanudando..." : "Capturando en SINBA..."}</span>`;
  }
  if (btnEdResume && state.editingPatientId === patientId) btnEdResume.disabled = true;

  const forzarProfesional = $("chk-force-prof").checked;
  const incluirPaciente = $("chk-include-patient").checked;
  const endpoint = reanudarDesdePaciente
    ? `/api/patients/${encodeURIComponent(patientId)}/resume`
    : `/api/patients/${encodeURIComponent(patientId)}/fill`;

  const payload = {
    forzar_profesional: forzarProfesional,
    incluir_paciente: incluirPaciente,
    reanudar_desde_paciente: reanudarDesdePaciente,
  };
  if (targetIdElegido) {
    payload.target_id = targetIdElegido;
  }

  try {
    const data = await apiFetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    state.session.registros = data.registros;
    if (data.estados_folios_db) state.estadosFoliosDb = data.estados_folios_db;
    state.selectedPatientId = patientId;
    renderAll();
    scheduleInitialFolioCheck(false);

    const r = data.resultado;
    const pestLbl = state.featureMultiPestana ? data.indice_visual || r.indice_visual || "SINBA" : "SINBA";
    if (data.pausado_en_paciente) {
      showToast(
        `Captura detenida en Paciente (${pestLbl}) · Revisión manual`,
        r.motivo_pausa || r.mensaje,
        "warn",
        r.campos_faltantes || [],
        12000
      );
    } else {
      showToast(
        `Folio ${r.folio_aplicado} capturado en ${pestLbl} (sin guardar)`,
        `Paciente: ${r.paciente_cabecera || r.paciente_detalle || "Omitido"} · Profesional: ${r.profesional_cabecera || r.profesional_detalle} · Detenido antes de #bt_guardar.`,
        r.revision_manual && r.revision_manual.length ? "warn" : "ok",
        r.revision_manual || [],
        10000
      );
    }
  } catch (err) {
    const isBusyConflict = /ocupada|captura en curso|en paralelo|cerrada/i.test(err.message || "");
    showToast(
      isBusyConflict ? "Pestaña SINBA ocupada o no disponible" : "Error durante la captura en SINBA",
      err.message,
      isBusyConflict ? "warn" : "err",
      [],
      9000
    );
  } finally {
    state.busyFillIds.delete(patientId);
    if (btnEdFill && state.editingPatientId === patientId) {
      btnEdFill.disabled = false;
      btnEdFill.innerHTML = `${svgIcon("icon-play")}<span>Iniciar captura en SINBA</span>`;
    }
    if (btnEdResume && state.editingPatientId === patientId) btnEdResume.disabled = false;
    await refreshSinbaTabs(false);
    renderTable();
  }
}

function updateEditorMultiDxUI() {
  const principalCode = sanitizeStr($("ed-cie10")?.value || "", 16).toUpperCase();
  const codes = [];
  if (principalCode) codes.push(principalCode);
  for (let i = 2; i <= 5; i++) {
    const c = sanitizeStr($(`ed-dx${i}-code`)?.value || "", 16).toUpperCase();
    if (c && !codes.includes(c)) codes.push(c);
  }
  const total = codes.length;
  const banner = $("ed-multi-dx-banner");
  const box = $("ed-secondary-dx-box");
  const countBadge = $("ed-dx-count-badge");
  if (countBadge) {
    countBadge.textContent = `${total} / 5`;
    countBadge.className = `badge mono ${total > 1 ? "badge-multi-dx" : "badge-neutral"}`;
  }
  if (box) {
    box.classList.toggle("has-multiple", total > 1);
  }
  if (banner) {
    if (total > 1) {
      $("ed-multi-dx-title").textContent = `Alerta clínica: ${total} diagnósticos CIE-10 detectados (${codes.join(", ")})`;
      $("ed-multi-dx-detail").textContent =
        "SINBA solo prellena automáticamente el diagnóstico principal. Capture los diagnósticos adicionales (#2 a #5) manualmente antes de guardar.";
      banner.classList.remove("hidden");
    } else {
      banner.classList.add("hidden");
    }
  }
}

/* PANEL DESLIZABLE DE EDICIÓN */
function populateEditor(p) {
  $("editor-title").textContent = `Expediente página ${p.pagina} · Folio ${p.folio || "—"}`;
  $("editor-subtitle").textContent = `${p.paciente || "SIN NOMBRE"} · ${p.archivo_pdf || ""}`;

  // Perfil rápido Paciente NN / Desconocido y resaltado amarillo de campos pendientes
  const nnBar = $("editor-nn-bar");
  const nnBadge = $("ed-nn-badge");
  const nnMeta = $("ed-nn-meta");
  const btnApplyNN = $("btn-ed-apply-nn");
  const btnConfirmNN = $("btn-ed-confirm-nn");
  const btnClearNN = $("btn-ed-clear-nn");
  const pendSet = new Set(Array.isArray(p.campos_pendientes_confirmar) ? p.campos_pendientes_confirmar : []);

  if (nnBar) {
    nnBar.classList.toggle("active", Boolean(p.es_paciente_desconocido));
    if (p.es_paciente_desconocido) {
      nnBadge.className = "badge badge-warn";
      nnBadge.textContent = pendSet.size
        ? `Paciente NN activo · ${pendSet.size} campo(s) por confirmar`
        : "Paciente NN activo · Campos confirmados";
      nnMeta.textContent = pendSet.size
        ? "Los campos resaltados en amarillo fueron prellenados o están vacíos y requieren confirmación humana antes de guardar en SINBA."
        : "Todos los campos administrativos marcados fueron confirmados por el operador.";
      if (btnApplyNN) btnApplyNN.classList.toggle("hidden", pendSet.size > 0);
      if (btnConfirmNN) btnConfirmNN.classList.toggle("hidden", pendSet.size === 0);
      if (btnClearNN) btnClearNN.classList.remove("hidden");
    } else {
      nnBadge.className = p.posible_paciente_nn ? "badge badge-warn" : "badge badge-neutral";
      nnBadge.textContent = p.posible_paciente_nn ? "Posible Paciente NN detectado" : "Caso especial · Paciente NN";
      nnMeta.textContent =
        "Prellene campos administrativos estándar para pacientes desconocidos o inconscientes y resalte en amarillo lo pendiente de confirmar.";
      if (btnApplyNN) btnApplyNN.classList.remove("hidden");
      if (btnConfirmNN) btnConfirmNN.classList.add("hidden");
      if (btnClearNN) btnClearNN.classList.add("hidden");
    }
  }

  document.querySelectorAll("#editor-form [data-nn-field]").forEach((fg) => {
    const key = fg.dataset.nnField;
    fg.classList.toggle("field-pending-confirm", Boolean(p.es_paciente_desconocido && pendSet.has(key)));
  });

  $("ed-consecutivo").value = p.consecutivo || "";
  $("ed-folio").value = p.folio || "";
  $("ed-estado").value = p.estado || "Pendiente";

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
  const diagsSec = Array.isArray(p.diagnosticos) ? p.diagnosticos.slice(1, 5) : [];
  for (let i = 0; i < 4; i++) {
    const num = i + 2;
    const item = diagsSec[i] || {};
    const codeEl = $(`ed-dx${num}-code`);
    const descEl = $(`ed-dx${num}-desc`);
    if (codeEl) codeEl.value = item.codigo || "";
    if (descEl) descEl.value = item.descripcion || "";
  }
  updateEditorMultiDxUI();
  $("ed-hoja-violencia").value = p.hoja_violencia_lesion || "NO";
  $("ed-causa-pdf").value = p.causa_externa_pdf || "";

  const ceBox = $("ed-ce-rule-box");
  if (p.requiere_causa_externa) {
    ceBox.classList.add("active");
    $("ed-ce-status").textContent = `Causa Externa ACTIVA (CIE-10 '${p.cie10}' corresponde a S, T, U o V)`;
    $("ed-ce-codigo").value = p.causa_externa?.codigo_cie || "X589";
    $("ed-ce-desc").value = p.causa_externa?.descripcion || "SE DESCONOCE";
    $("ed-ce-folio").value = p.causa_externa?.folio_lesion || "9999";
  } else {
    ceBox.classList.remove("active");
    $("ed-ce-status").textContent = "Causa Externa NO aplicable (CIE-10 fuera de S, T, U, V — permanecerá vacía)";
    $("ed-ce-codigo").value = "";
    $("ed-ce-desc").value = "";
    $("ed-ce-folio").value = "";
  }

  $("ed-patient-ref").innerHTML = `
    <strong>Estrategia de identificación de Paciente:</strong> ${escapeHtml(p.estrategia_paciente || "—")} ·
    Domicilio: <strong>${p.domicilio_completo ? "Completo" : `Incompleto (faltantes: ${escapeHtml((p.domicilio_faltantes || []).join(", "))})`}</strong>
  `;

  // Banner de pausa manual
  const pauseBox = $("editor-pause-box");
  const btnEdResume = $("btn-editor-resume");
  if (p.pausado_en_paciente || p.estado === "Requiere revisión manual") {
    pauseBox.classList.remove("hidden");
    pauseBox.innerHTML = `
      <div class="pause-box-title">${svgIcon("icon-alert")}<span>Requiere verificación en módulo de Paciente (proceso detenido en SINBA)</span></div>
      <div>${escapeHtml(p.motivo_pausa_paciente || "Complete o seleccione al paciente en Microsoft Edge y accione 'Reanudar captura'.")}</div>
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

  // Barra de control operativo de folio en SQLite
  const folioDbBar = $("editor-folio-db-bar");
  const edDbBadge = $("ed-folio-db-badge");
  const edDbMeta = $("ed-folio-db-meta");
  if (folioDbBar) {
    folioDbBar.classList.remove("hidden");
    const dbRec = state.estadosFoliosDb[p.folio] || null;
    if (dbRec) {
      const cls =
        dbRec.estado === "CONFIRMADO" ? "badge-done" : dbRec.estado === "OMITIDO" ? "badge-warn" : "badge-navy";
      edDbBadge.className = `badge ${cls}`;
      edDbBadge.textContent = `Historial SQLite: ${dbRec.estado}`;
      const pestTxt = dbRec.pestana_edge ? ` · ${dbRec.pestana_edge}` : "";
      edDbMeta.textContent = `Folio ${dbRec.folio} · Creado ${dbRec.creado_en}${dbRec.actualizado_en !== dbRec.creado_en ? ` · Actualizado ${dbRec.actualizado_en}` : ""}${pestTxt}`;
    } else {
      edDbBadge.className = "badge badge-neutral";
      edDbBadge.textContent = "Folio sin registro previo";
      edDbMeta.textContent = `Disponible en historial local (${state.dbArchivo}). Al iniciar captura se registrará como PRELLENADO.`;
    }
  }

  // Alertas de validación
  const alertsBox = $("editor-alerts-box");
  alertsBox.innerHTML = (p.alertas || [])
    .map((a) => `<div class="alert-item alert-${escapeHtml(a.nivel)}">${escapeHtml(a.mensaje)}</div>`)
    .join("");

  // Resultado de validación local Ollama
  const auditBox = $("editor-audit-box");
  if (p.auditoria_ia && p.auditoria_ia.ok) {
    const aud = p.auditoria_ia;
    const sugEntries = Object.entries(aud.sugerencias || {});
    auditBox.classList.remove("hidden");
    auditBox.innerHTML = `
      <div class="toast-title">${svgIcon("icon-check-circle")}<span>Validación local (${escapeHtml(aud.modelo)}) · ${escapeHtml(aud.estado_auditoria)}</span></div>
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
                 Aplicar sugerencias de validación (${sugEntries.length})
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

  // Historial de último llenado en SINBA
  const fillBox = $("editor-fill-box");
  if (p.ultimo_llenado && p.ultimo_llenado.ok) {
    const fl = p.ultimo_llenado;
    fillBox.classList.remove("hidden");
    fillBox.innerHTML = `
      <div class="toast-title">${svgIcon("icon-check-circle")}<span>Última captura en SINBA (${escapeHtml(fl.timestamp)}) — Folio <span class="mono">${escapeHtml(fl.folio_aplicado)}</span></span></div>
      <div style="margin-top:3px;">Profesional: ${escapeHtml(fl.profesional_cabecera || fl.profesional_detalle)}</div>
      ${
        fl.revision_manual?.length
          ? `<div style="margin-top:4px;"><strong>Verificación manual previa al guardado:</strong>
               <ul class="toast-list">${fl.revision_manual.map((x) => `<li>${escapeHtml(x)}</li>`).join("")}</ul>
             </div>`
          : `<div style="margin-top:3px;">Sin observaciones pendientes. Detenido antes de #bt_guardar.</div>`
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
  const cie = sanitizeStr($("ed-cie10").value, 16).toUpperCase().replace(/\./g, "");
  const descCie = sanitizeStr($("ed-descripcion-cie").value, 350).toUpperCase();
  const esStuv = /^[STUV]/.test(cie);
  const diagnosticos = [];
  const vistosCie = new Set();
  if (cie) {
    diagnosticos.push({ codigo: cie, descripcion: descCie, principal: true });
    vistosCie.add(cie);
  }
  for (let i = 2; i <= 5; i++) {
    const c = sanitizeStr($(`ed-dx${i}-code`)?.value || "", 16).toUpperCase().replace(/\./g, "");
    const d = sanitizeStr($(`ed-dx${i}-desc`)?.value || "", 350).toUpperCase();
    if (c && !vistosCie.has(c)) {
      diagnosticos.push({ codigo: c, descripcion: d, principal: diagnosticos.length === 0 });
      vistosCie.add(c);
    }
  }
  return {
    consecutivo: Number($("ed-consecutivo").value || 0),
    estado: sanitizeStr($("ed-estado").value, 40),
    paciente: sanitizeStr($("ed-paciente").value, 200).toUpperCase(),
    curp_paciente: sanitizeStr($("ed-curp-paciente").value, 24).toUpperCase(),
    fecha_nacimiento: sanitizeStr($("ed-fecha-nac").value, 20),
    sexo: sanitizeStr($("ed-sexo").value, 50),
    edad: sanitizeStr($("ed-edad").value, 30),
    entidad_nacimiento: sanitizeStr($("ed-entidad-nac").value, 100).toUpperCase(),
    derechohabiencia: sanitizeStr($("ed-derechohabiencia").value, 80),
    lgbt: sanitizeStr($("ed-lgbt").value, 50),
    domicilio: {
      entidad: sanitizeStr($("ed-dom-entidad").value, 150).toUpperCase(),
      municipio: sanitizeStr($("ed-dom-municipio").value, 150).toUpperCase(),
      localidad: sanitizeStr($("ed-dom-localidad").value, 150).toUpperCase(),
      codigo_postal: sanitizeStr($("ed-dom-cp").value, 10),
      nombre_vialidad: sanitizeStr($("ed-dom-vialidad").value, 200).toUpperCase(),
      numero_exterior: sanitizeStr($("ed-dom-numext").value, 40).toUpperCase(),
      nombre_asentamiento: sanitizeStr($("ed-dom-asentamiento").value, 200).toUpperCase(),
      telefono: sanitizeStr($("ed-dom-telefono").value, 30),
    },
    medico: sanitizeStr($("ed-medico").value, 200).toUpperCase(),
    curp_medico: sanitizeStr($("ed-curp-medico").value, 24).toUpperCase(),
    fecha_ingreso: sanitizeStr($("ed-fecha-ingreso").value, 20),
    hora_ingreso: sanitizeStr($("ed-hora-ingreso").value, 12),
    fecha_alta: sanitizeStr($("ed-fecha-alta").value, 20),
    hora_alta: sanitizeStr($("ed-hora-alta").value, 12),
    tipo_urgencia: sanitizeStr($("ed-tipo-urgencia").value, 100),
    motivo_atencion: sanitizeStr($("ed-motivo-atencion").value, 120),
    tipo_cama: sanitizeStr($("ed-tipo-cama").value, 100),
    alta_por: sanitizeStr($("ed-alta-por").value, 100),
    mujer_edad_fertil: sanitizeStr($("ed-mujer-edad-fertil").value, 120),
    semanas_gestacion: sanitizeStr($("ed-semanas-gestacion").value, 4),
    atencion_prehospitalaria: sanitizeStr($("ed-atencion-prehosp").value, 50),
    traslado_transitorio: sanitizeStr($("ed-traslado").value, 50),
    indigena: sanitizeStr($("ed-indigena").value, 50),
    afromexicano: sanitizeStr($("ed-afromexicano").value, 50),
    cie10: cie,
    descripcion_cie: descCie,
    diagnosticos,
    hoja_violencia_lesion: sanitizeStr($("ed-hoja-violencia").value, 10).toUpperCase(),
    causa_externa_pdf: sanitizeStr($("ed-causa-pdf").value, 300).toUpperCase(),
    causa_externa: esStuv
      ? {
          aplica: true,
          codigo_cie: sanitizeStr($("ed-ce-codigo").value, 16).toUpperCase() || "X589",
          descripcion: sanitizeStr($("ed-ce-desc").value, 200).toUpperCase() || "SE DESCONOCE",
          folio_lesion: sanitizeStr($("ed-ce-folio").value, 40).toUpperCase() || "9999",
        }
      : { aplica: false, codigo_cie: "", descripcion: "", folio_lesion: "" },
  };
}

/* ASISTENTE ESTADÍSTICO LOCAL (OLLAMA) */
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
            btn.innerHTML = `${svgIcon("icon-check-circle")}<span>Ajustes aplicados</span>`;
          } catch (err) {
            btn.disabled = false;
            showToast("Error al aplicar ajustes", err.message, "err");
          }
        });
      }
    }, 0);
  }

  div.innerHTML = `
    <div class="msg-role">${role === "user" ? "Operador" : `Asistente Local · ${escapeHtml(state.ollamaModel)}`}</div>
    <div class="msg-body">${escapeHtml(content)}</div>
    ${patchHtml}
  `;
  wrap.appendChild(div);
  wrap.scrollTop = wrap.scrollHeight;
  return div;
}

async function sendChatPrompt(text) {
  const limpio = sanitizeStr(text, 4000);
  if (!limpio) return;

  const targetId = state.selectedPatientId;
  state.chatMessages.push({ role: "user", content: limpio });
  appendChatMessage("user", limpio);
  $("chat-input").value = "";

  const btn = $("btn-send-chat");
  btn.disabled = true;
  const thinkingEl = appendChatMessage("assistant", "Procesando consulta en servicio local...");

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
    const reply = data.respuesta || "Sin respuesta del servicio local.";
    state.chatMessages.push({ role: "assistant", content: reply });
    appendChatMessage("assistant", reply, data.cambios_sugeridos, targetId);
  } catch (err) {
    thinkingEl.remove();
    appendChatMessage("assistant", `Error: ${err.message}`);
  } finally {
    btn.disabled = false;
  }
}

/* TÉRMINOS DE USO, SEGURIDAD Y AUTORÍA */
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

/* VACIADO DE LOTE Y OFERTA DE LIMPIEZA DE CARPETA URGENCIAS */
async function openClearBatchModal() {
  const box = $("clear-batch-urgencias-box");
  const chk = $("chk-clear-urgencias-folder");
  const lbl = $("clear-batch-urgencias-label");
  if (chk) chk.checked = false;
  if (box) box.classList.add("hidden");

  try {
    const info = await apiFetch("/api/urgencias/carpeta");
    renderUrgenciasFolderBadge(info);
    if (info.total_archivos > 0 && box && lbl) {
      lbl.textContent = `Vaciar también ${info.total_archivos} archivo(s) PDF de ${info.ruta || "Escritorio\\PDF_Hojas_Urgencias"}`;
      box.classList.remove("hidden");
    }
  } catch {}
  $("clear-batch-backdrop").classList.remove("hidden");
}

function closeClearBatchModal() {
  $("clear-batch-backdrop").classList.add("hidden");
}

async function confirmClearBatch() {
  const vaciarCarpeta = Boolean($("chk-clear-urgencias-folder")?.checked);
  const btn = $("btn-confirm-clear-batch");
  if (btn) btn.disabled = true;
  try {
    const qs = vaciarCarpeta ? "?vaciar_carpeta_urgencias=true" : "";
    const ses = await apiFetch(`/api/session${qs}`, { method: "DELETE" });
    state.session = ses;
    state.estadosFoliosDb = ses.estados_folios_db || {};
    state.selectedPatientId = null;
    closeEditor();
    closeClearBatchModal();
    $("urgencias-summary-banner")?.classList.add("hidden");
    renderAll();

    const extra = ses.carpeta_urgencias_vaciada
      ? ` Además se eliminaron ${ses.carpeta_urgencias_vaciada.eliminados || 0} PDF(s) de PDF_Hojas_Urgencias.`
      : "";
    showToast(
      "Lote vaciado",
      `La sesión quedó limpia para procesar un nuevo documento PDF.${extra}`,
      "info",
      [],
      4500
    );
    await refreshStatus();
  } catch (err) {
    showToast("Error al vaciar el lote", err.message, "err");
  } finally {
    if (btn) btn.disabled = false;
  }
}

/* FINALIZACIÓN SEGURA DE SESIÓN */
async function openExitModal() {
  const box = $("exit-urgencias-box");
  const chk = $("chk-exit-clear-urgencias");
  const lbl = $("exit-urgencias-label");
  if (chk) chk.checked = false;
  if (box) box.classList.add("hidden");
  $("exit-backdrop").classList.remove("hidden");

  try {
    const info = await apiFetch("/api/urgencias/carpeta");
    renderUrgenciasFolderBadge(info);
    if (info.total_archivos > 0 && box && lbl) {
      lbl.textContent = `Vaciar también ${info.total_archivos} archivo(s) PDF de ${info.ruta || "Escritorio\\PDF_Hojas_Urgencias"} al salir`;
      box.classList.remove("hidden");
    }
  } catch {}
}

function closeExitModal() {
  $("exit-backdrop").classList.add("hidden");
}

async function confirmShutdownSession() {
  const btnConfirm = $("btn-confirm-exit");
  const btnCancel = $("btn-cancel-exit");
  const vaciarCarpeta = Boolean($("chk-exit-clear-urgencias")?.checked);
  btnConfirm.disabled = true;
  btnCancel.disabled = true;

  closeExitModal();
  const overlay = $("restart-overlay");
  $("restart-title").textContent = "Finalizando sesión...";
  $("restart-msg").textContent = vaciarCarpeta
    ? "Vaciando PDFs de PDF_Hojas_Urgencias, cerrando Microsoft Edge y deteniendo el servicio local de forma segura."
    : "Cerrando la ventana de SINBA en Microsoft Edge y deteniendo el servicio local de forma segura.";
  overlay.classList.remove("hidden");

  try {
    await apiFetch("/api/system/shutdown", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        cerrar_edge: true,
        detener_servidor: true,
        vaciar_carpeta_urgencias: vaciarCarpeta,
      }),
    });
  } catch {
    // Si el servidor concluyó la conexión al instante, continuar con el cierre de pestaña
  }

  $("restart-title").textContent = "Sesión finalizada correctamente";
  $("restart-msg").textContent =
    "Se cerraron de forma segura la consola de captura y la ventana de SINBA. Puede cerrar esta pestaña.";
  setTimeout(() => {
    try {
      window.open("", "_self");
      window.close();
    } catch {}
  }, 500);
}

/* REGISTRO DE EVENTOS */
function initEvents() {
  $("input-folio-inicial").addEventListener("input", () => {
    updateFolioInitialPreview();
    scheduleInitialFolioCheck(true);
  });
  $("input-folio-inicial").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (state.session.registros || []).length > 0) {
      e.preventDefault();
      syncFolioPeriodToSession(true, false).catch((err) => showToast("Error al recalcular folios", err.message, "err"));
    }
  });

  $("select-mes-folio").addEventListener("change", () => {
    scheduleInitialFolioCheck(true);
    syncFolioPeriodToSession(false, false).catch((err) => showToast("Error al recalcular folios", err.message, "err"));
  });

  $("input-anio-folio").addEventListener("input", () => {
    const raw = $("input-anio-folio").value.replace(/\D/g, "");
    if (raw.length > 2) {
      $("input-anio-folio").value = raw.slice(-2);
    }
    updateFolioInitialPreview();
    scheduleInitialFolioCheck(false);
  });

  $("input-anio-folio").addEventListener("change", () => {
    const aa = normalizeAnioFolio($("input-anio-folio").value);
    if (!aa) {
      $("input-anio-folio").value = state.anioFolio || getDefaultAnioFolio();
      updateFolioInitialPreview();
      return;
    }
    $("input-anio-folio").value = aa;
    scheduleInitialFolioCheck(true);
    syncFolioPeriodToSession(false, false).catch((err) => showToast("Error al recalcular folios", err.message, "err"));
  });

  // Salto de un clic al siguiente folio disponible desde alerta en tarjeta de carga
  $("btn-jump-next-folio").addEventListener("click", async () => {
    const chk = state.lastFolioCheck;
    if (!chk || !chk.siguiente_consecutivo) return;
    $("input-folio-inicial").value = String(chk.siguiente_consecutivo);
    updateFolioInitialPreview();
    renderInitialFolioDuplicateBanner(null);
    if ((state.session.registros || []).length > 0) {
      try {
        await syncFolioPeriodToSession(true, false);
      } catch (err) {
        showToast("Error al aplicar el siguiente folio", err.message, "err");
      }
    } else {
      showToast(
        "Siguiente folio disponible aplicado",
        `Consecutivo actualizado a #${chk.siguiente_consecutivo} (${chk.siguiente_folio}).`,
        "ok",
        [],
        3500
      );
    }
    await checkInitialFolioDuplicate(false);
  });

  // Modal preventivo de folio duplicado antes de capturar
  $("btn-close-dup-modal").addEventListener("click", closeDupFolioModal);
  $("btn-dup-cancel").addEventListener("click", closeDupFolioModal);
  $("dup-folio-backdrop").addEventListener("click", (e) => {
    if (e.target === $("dup-folio-backdrop")) closeDupFolioModal();
  });
  $("btn-dup-proceed-anyway").addEventListener("click", async () => {
    const ctx = state.pendingDupContext;
    closeDupFolioModal();
    if (ctx) {
      await fillPatientInEdge(ctx.patientId, ctx.reanudarDesdePaciente, true);
    }
  });
  $("btn-dup-jump-folio").addEventListener("click", async () => {
    const ctx = state.pendingDupContext;
    if (!ctx || !ctx.check?.siguiente_consecutivo) return;
    const nextConsec = ctx.check.siguiente_consecutivo;
    const nextFolio = ctx.check.siguiente_folio;
    closeDupFolioModal();
    try {
      await updatePatientFields(ctx.patientId, { consecutivo: nextConsec }, true);
      showToast(
        `Folio actualizado a ${nextFolio}`,
        `Se asignó el siguiente consecutivo disponible (#${nextConsec}). Ahora puede iniciar la captura en SINBA.`,
        "ok",
        [],
        5000
      );
    } catch (err) {
      showToast("Error al actualizar el folio", err.message, "err");
    }
  });

  // Bitácora técnica local
  $("btn-open-bitacora").addEventListener("click", () => {
    $("bitacora-backdrop").classList.remove("hidden");
    loadBitacoraModal();
  });
  $("btn-refresh-bitacora").addEventListener("click", loadBitacoraModal);
  $("btn-close-bitacora").addEventListener("click", () => $("bitacora-backdrop").classList.add("hidden"));
  $("bitacora-backdrop").addEventListener("click", (e) => {
    if (e.target === $("bitacora-backdrop")) $("bitacora-backdrop").classList.add("hidden");
  });

  // Botones de estado operativo SQLite dentro del editor
  $("btn-ed-mark-confirmado").addEventListener("click", async () => {
    const p = getPatientById(state.editingPatientId);
    if (!p) return;
    try {
      await registrarEstadoFolioSQLite(p, "CONFIRMADO");
    } catch (err) {
      showToast("Error al confirmar folio", err.message, "err");
    }
  });
  $("btn-ed-mark-omitido").addEventListener("click", async () => {
    const p = getPatientById(state.editingPatientId);
    if (!p) return;
    try {
      await registrarEstadoFolioSQLite(p, "OMITIDO");
    } catch (err) {
      showToast("Error al omitir folio", err.message, "err");
    }
  });

  $("btn-apply-folio-config").addEventListener("click", () => {
    const folioVal = Number($("input-folio-inicial").value || 0);
    syncFolioPeriodToSession(folioVal > 0, false).catch((err) =>
      showToast("Error al recalcular folios", err.message, "err")
    );
  });

  // Términos de uso, privacidad y propiedad intelectual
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
      "Puede consultar la política de uso, privacidad y autoría en cualquier momento desde el pie de página.",
      "ok",
      [],
      4500
    );
  });

  // Modal de vaciado de lote y finalización de sesión
  $("btn-close-clear-batch").addEventListener("click", closeClearBatchModal);
  $("btn-cancel-clear-batch").addEventListener("click", closeClearBatchModal);
  $("clear-batch-backdrop").addEventListener("click", (e) => {
    if (e.target === $("clear-batch-backdrop")) closeClearBatchModal();
  });
  $("btn-confirm-clear-batch").addEventListener("click", confirmClearBatch);

  $("btn-open-exit").addEventListener("click", openExitModal);
  $("btn-close-exit").addEventListener("click", closeExitModal);
  $("btn-cancel-exit").addEventListener("click", closeExitModal);
  $("exit-backdrop").addEventListener("click", (e) => {
    if (e.target === $("exit-backdrop")) closeExitModal();
  });
  $("btn-confirm-exit").addEventListener("click", confirmShutdownSession);

  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    if (!$("clear-batch-backdrop").classList.contains("hidden")) closeClearBatchModal();
    if (!$("exit-backdrop").classList.contains("hidden")) closeExitModal();
    if (!$("dup-folio-backdrop").classList.contains("hidden")) closeDupFolioModal();
    if (!$("bitacora-backdrop").classList.contains("hidden")) $("bitacora-backdrop").classList.add("hidden");
    if (!$("reglas-backdrop").classList.contains("hidden")) $("reglas-backdrop").classList.add("hidden");
    if (!$("updates-backdrop").classList.contains("hidden")) $("updates-backdrop").classList.add("hidden");
    if (!$("terminos-backdrop").classList.contains("hidden")) closeTermsModal();
  });

  // Dropzone de PDF
  const dz = $("pdf-dropzone");
  const fileInput = $("input-pdf-file");
  dz.addEventListener("click", () => fileInput.click());
  dz.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      fileInput.click();
    }
  });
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
      $("selected-pdf-label").textContent = `Documento local: ${$("select-local-pdf").value}`;
    }
  });

  $("btn-process-pdf").addEventListener("click", handleProcessPdf);
  $("btn-read-urgencias-folder").addEventListener("click", handleReadUrgenciasFolder);
  $("btn-dismiss-urgencias-summary").addEventListener("click", () => {
    $("urgencias-summary-banner").classList.add("hidden");
  });
  $("btn-new-nn-patient").addEventListener("click", () => {
    createNewNNPatient().catch((err) => showToast("Error al crear Paciente NN", err.message, "err"));
  });

  // Botones de perfil rápido Paciente NN dentro del editor
  $("btn-ed-apply-nn").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await applyQuickNNProfile(state.editingPatientId, true);
    } catch (err) {
      showToast("Error al aplicar perfil NN", err.message, "err");
    }
  });
  $("btn-ed-confirm-nn").addEventListener("click", async () => {
    const p = getPatientById(state.editingPatientId);
    if (!p) return;
    try {
      await updatePatientFields(p.id, collectEditorPayload(), true);
      await applyQuickNNProfile(p.id, true, p.campos_pendientes_confirmar || []);
    } catch (err) {
      showToast("Error al confirmar campos NN", err.message, "err");
    }
  });
  $("btn-ed-clear-nn").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await applyQuickNNProfile(state.editingPatientId, false);
    } catch (err) {
      showToast("Error al desactivar perfil NN", err.message, "err");
    }
  });

  // Selector de pestaña SINBA destino
  $("select-sinba-tab").addEventListener("change", (e) => {
    state.selectedTargetId = e.target.value || "";
    updateSelectedTabStatusPill();
  });
  $("btn-refresh-tabs").addEventListener("click", () => {
    refreshSinbaTabs(true);
  });

  // Controles de barra superior
  $("btn-refresh-status").addEventListener("click", refreshStatus);
  $("select-ollama-model").addEventListener("change", (e) => {
    state.ollamaModel = e.target.value;
    $("chat-model-label").textContent = `Modelo local activo: ${state.ollamaModel}`;
  });
  $("btn-launch-edge").addEventListener("click", async () => {
    try {
      const res = await apiFetch("/api/edge/launch", { method: "POST" });
      showToast("Microsoft Edge iniciado", res.mensaje, "ok", [], 7000);
      setTimeout(refreshStatus, 2200);
    } catch (err) {
      showToast("No se pudo iniciar Microsoft Edge", err.message, "err");
    }
  });
  $("btn-toggle-chat").addEventListener("click", () => {
    $("workspace").classList.toggle("chat-collapsed");
  });

  $("btn-toggle-theme").addEventListener("click", () => {
    const next = getCurrentTheme() === "dark" ? "light" : "dark";
    applyTheme(next, true);
  });

  // Actualizaciones del sistema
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

  // Lineamientos SINBA
  $("btn-open-reglas").addEventListener("click", async () => {
    $("reglas-backdrop").classList.remove("hidden");
    try {
      const data = await apiFetch("/api/reglas");
      $("reglas-content").textContent = data.contenido || "No se encontró el archivo reglas_de_captura_sinba.md.";
    } catch (err) {
      $("reglas-content").textContent = err.message;
    }
  });
  $("btn-close-reglas").addEventListener("click", () => $("reglas-backdrop").classList.add("hidden"));
  $("reglas-backdrop").addEventListener("click", (e) => {
    if (e.target === $("reglas-backdrop")) $("reglas-backdrop").classList.add("hidden");
  });

  // Filtros y barra de lote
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
    if (!Number.isInteger(v) || v < 1 || v > 9999) {
      showToast("Consecutivo requerido", "Capture un número entero entre 1 y 9999 en el campo 'Desde #'.", "warn");
      return;
    }
    try {
      await resequenceFrom(v, 0);
      $("input-folio-inicial").value = v;
      updateFolioInitialPreview();
    } catch (err) {
      showToast("Error al renumerar folios", err.message, "err");
    }
  });

  $("btn-audit-all").addEventListener("click", auditAllPatients);

  $("btn-clear-session").addEventListener("click", async () => {
    if (!state.session.registros.length && !(state.carpetaUrgencias.total_archivos > 0)) {
      showToast("Sin lote activo", "No hay expedientes cargados ni archivos PDF en la carpeta de Urgencias.", "info", [], 3000);
      return;
    }
    await openClearBatchModal();
  });

  // Delegación de eventos en tabla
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
      else if (act === "folio-confirm") {
        const p = getPatientById(id);
        if (p) registrarEstadoFolioSQLite(p, "CONFIRMADO").catch((err) => showToast("Error al confirmar folio", err.message, "err"));
      } else if (act === "folio-omit") {
        const p = getPatientById(id);
        if (p) registrarEstadoFolioSQLite(p, "OMITIDO").catch((err) => showToast("Error al omitir folio", err.message, "err"));
      } else if (act === "apply-nn") {
        applyQuickNNProfile(id, true)
          .then(() => openEditor(id))
          .catch((err) => showToast("Error al aplicar perfil NN", err.message, "err"));
      }
      return;
    }

    const cascadeBtn = e.target.closest("button[data-cascade-idx]");
    if (cascadeBtn) {
      e.stopPropagation();
      const idx = Number(cascadeBtn.dataset.cascadeIdx);
      const id = cascadeBtn.dataset.cascadeId;
      const input = tbody.querySelector(`input[data-consec-id="${CSS.escape(id)}"]`);
      const val = Number(input?.value || 0);
      if (Number.isInteger(val) && val >= 1 && val <= 9999) {
        resequenceFrom(val, idx).catch((err) => showToast("Error al renumerar", err.message, "err"));
      } else {
        showToast("Consecutivo inválido", "El consecutivo debe estar entre 1 y 9999.", "warn");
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
    if (Number.isInteger(val) && val >= 1 && val <= 9999) {
      updatePatientFields(id, { consecutivo: val }, true).catch((err) =>
        showToast("Error al actualizar consecutivo", err.message, "err")
      );
    } else {
      showToast("Consecutivo inválido", "El consecutivo debe ser un entero entre 1 y 9999.", "warn");
      renderTable();
    }
  });

  // Eventos del panel de edición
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
      $("ed-ce-status").textContent = `Causa Externa ACTIVA (CIE-10 '${cie}' corresponde a S, T, U o V)`;
      if (!$("ed-ce-codigo").value) $("ed-ce-codigo").value = "X589";
      if (!$("ed-ce-desc").value) $("ed-ce-desc").value = "SE DESCONOCE";
      if (!$("ed-ce-folio").value) $("ed-ce-folio").value = "9999";
    } else {
      ceBox.classList.remove("active");
      $("ed-ce-status").textContent = "Causa Externa NO aplicable (CIE-10 fuera de S, T, U, V — permanecerá vacía)";
    }
    updateEditorMultiDxUI();
  });

  for (let i = 2; i <= 5; i++) {
    const el = $(`ed-dx${i}-code`);
    if (el) el.addEventListener("input", updateEditorMultiDxUI);
  }

  $("btn-editor-save").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload());
    } catch (err) {
      showToast("Error al guardar cambios", err.message, "err");
    }
  });

  $("btn-editor-audit").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload(), true);
      await auditSinglePatient(state.editingPatientId);
    } catch (err) {
      showToast("Error al validar expediente", err.message, "err");
    }
  });

  $("chk-include-patient").addEventListener("change", (e) => {
    const desc = $("safety-mode-desc");
    if (e.target.checked) {
      desc.innerHTML =
        "Valida al Paciente con detención segura ante ausencia o datos incompletos, selecciona al profesional por CURP, omite Procedimientos/Medicamentos/Especialidades y <strong>se detiene siempre antes de <code>#bt_guardar</code></strong>.";
    } else {
      desc.innerHTML =
        "Omite el módulo de Paciente, selecciona al profesional por CURP, omite Procedimientos/Medicamentos/Especialidades y <strong>se detiene siempre antes de <code>#bt_guardar</code></strong>.";
    }
  });

  $("btn-editor-resume").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload(), true);
      await fillPatientInEdge(state.editingPatientId, true);
    } catch (err) {
      showToast("Error al reanudar captura", err.message, "err");
    }
  });

  $("btn-editor-fill").addEventListener("click", async () => {
    if (!state.editingPatientId) return;
    try {
      await updatePatientFields(state.editingPatientId, collectEditorPayload(), true);
      await fillPatientInEdge(state.editingPatientId, false);
    } catch (err) {
      showToast("Error al iniciar captura en SINBA", err.message, "err");
    }
  });

  // Eventos del asistente local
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
    appendChatMessage(
      "assistant",
      "Historial reiniciado. Seleccione un expediente de la tabla para validar lineamientos o consultar observaciones."
    );
  });
}

/* GESTIÓN DE VERSIONES Y ACTUALIZACIONES */
function renderUpdateModal() {
  const info = state.updateInfo;
  if (!info) return;
  $("upd-local-ver").textContent = `v${info.version_local || "1.2.0"}`;
  $("upd-remote-ver").textContent = info.version_remota ? `v${info.version_remota}` : "—";

  const statusEl = $("upd-status-msg");
  const btnNow = $("btn-modal-update-now");

  if (info.actualizacion_disponible) {
    statusEl.className = "alert-item alert-info";
    statusEl.textContent = `Nueva versión v${info.version_remota} disponible.${info.notas_remota ? " " + info.notas_remota : ""}`;
    btnNow.classList.remove("hidden");
  } else if (info.estado_check === "actualizado") {
    statusEl.className = "alert-item alert-info";
    statusEl.textContent = `El equipo cuenta con la versión vigente más reciente (v${info.version_local}).`;
    btnNow.classList.add("hidden");
  } else if (info.estado_check === "sin_configurar") {
    statusEl.className = "alert-item alert-warning";
    statusEl.textContent =
      "URL remota pendiente de configurar en config_actualizacion.json. Puede actualizar de forma local mediante 'Cargar paquete .zip'.";
    btnNow.classList.add("hidden");
  } else {
    statusEl.className = "alert-item alert-warning";
    statusEl.textContent =
      "No fue posible consultar el repositorio remoto (sin conexión o red restringida). Puede aplicar una actualización local con 'Cargar paquete .zip'.";
    btnNow.classList.add("hidden");
  }
}

async function checkForUpdates(manual = false) {
  const btnCheck = $("btn-modal-check-updates");
  if (manual && btnCheck) {
    btnCheck.disabled = true;
    btnCheck.innerHTML = `${svgIcon("icon-refresh")}<span>Verificando...</span>`;
  }
  try {
    const info = await apiFetch(`/api/system/version${manual ? "?force=true" : ""}`);
    state.updateInfo = info;
    syncBuildChannelUI(info.version_local || "1.3.0", info.canal || "");
    const verTxt = `v${info.version_local || "1.3.0"}`;

    const pillBtn = $("btn-open-updates");
    const banner = $("update-banner");
    if (info.actualizacion_disponible) {
      pillBtn.classList.add("has-update");
      $("update-banner-ver").textContent = `Nueva versión v${info.version_remota} (actual v${info.version_local})`;
      $("update-banner-notes").textContent =
        info.notas_remota || "Se encuentran disponibles mejoras institucionales para Captura SINBA.";
      banner.classList.remove("hidden");
    } else {
      pillBtn.classList.remove("has-update");
      banner.classList.add("hidden");
    }
    renderUpdateModal();
    if (manual && !info.actualizacion_disponible) {
      showToast(
        `Versión instalada ${verTxt}`,
        info.estado_check === "actualizado"
          ? "No existen versiones nuevas pendientes."
          : "Sin respuesta remota; puede utilizar 'Cargar paquete .zip'.",
        "info",
        [],
        4000
      );
    }
  } catch {
    // Nunca interrumpir la operación por falla de consulta remota
  } finally {
    if (manual && btnCheck) {
      btnCheck.disabled = false;
      btnCheck.innerHTML = `${svgIcon("icon-refresh")}<span>Verificar actualizaciones</span>`;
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
        $("restart-title").textContent = "Actualización completada";
        $("restart-msg").textContent = "Recargando el sistema...";
        setTimeout(() => window.location.reload(), 500);
        return;
      }
    } catch {}
    await new Promise((r) => setTimeout(r, 1100));
  }
  $("restart-title").textContent = "Reinicio pendiente";
  $("restart-msg").textContent =
    "Actualización aplicada. Recargue manualmente la vista si el servicio local tardó en restablecerse.";
}

async function runSystemUpdate(zipFile = null) {
  const overlay = $("restart-overlay");
  $("restart-title").textContent = zipFile
    ? `Instalando ${zipFile.name}...`
    : "Descargando actualización...";
  $("restart-msg").textContent =
    "Reemplazando archivos de código autorizado (se preservan sesion_actual.json y edge_perfil_sinba).";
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
    $("restart-msg").textContent = `${res.total_archivos} archivo(s) actualizados. Reiniciando el servicio local...`;
    if (res.reiniciando) {
      waitForServerAndReload();
    } else {
      overlay.classList.add("hidden");
      showToast("Actualización aplicada", res.mensaje, "ok");
      checkForUpdates(false);
    }
  } catch (err) {
    overlay.classList.add("hidden");
    showToast("No se pudo aplicar la actualización", err.message, "err", [], 8000);
  }
}

function syncTopbarHeightVar() {
  const topbar = document.querySelector(".topbar");
  if (!topbar) return;
  const update = () => {
    document.documentElement.style.setProperty("--topbar-h", `${Math.ceil(topbar.getBoundingClientRect().height)}px`);
  };
  update();
  if (typeof ResizeObserver !== "undefined") {
    new ResizeObserver(update).observe(topbar);
  } else {
    window.addEventListener("resize", update);
  }
}

(async function bootstrap() {
  initTheme();
  syncTopbarHeightVar();
  syncMultiTabVisibility();
  initFolioPeriod();
  initEvents();
  checkFirstUseTerms();
  await refreshStatus();
  await loadSession();
  checkForUpdates(false);
  setInterval(refreshStatus, 25000);
})();
