# -*- coding: utf-8 -*-
# Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
# Sistema de Asistencia para Captura SINBA — Uso administrativo interno autorizado.
# Prohibida su reproducción, redistribución o apropiación no autorizada.

from __future__ import annotations

import json
import os
from pathlib import Path
import re
from typing import Any
from urllib.parse import urlparse

import aiohttp

BASE_DIR = Path(__file__).resolve().parent
REGLAS_PATH = BASE_DIR / "reglas_de_captura_sinba.md"
OLLAMA_BASE_URL = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
MODELOS_PREFERIDOS = ("sinba-vl-fast", "sinba-vl", "qwen2.5vl:3b", "qwen2.5vl:7b")

CAMPOS_EDITABLES = {
    "consecutivo",
    "medico",
    "curp_medico",
    "fecha_ingreso",
    "hora_ingreso",
    "fecha_alta",
    "hora_alta",
    "tipo_urgencia",
    "motivo_atencion",
    "tipo_cama",
    "mujer_edad_fertil",
    "semanas_gestacion",
    "traslado_transitorio",
    "atencion_prehospitalaria",
    "alta_por",
    "indigena",
    "afromexicano",
    "cie10",
    "descripcion_cie",
    "hoja_violencia_lesion",
    "estado",
}

NOTA_FLUJO_PDF = """
REGLAS PRIORITARIAS DEL FLUJO PDF ACTUAL (prevalecen sobre valores fijos antiguos de fotos/OCR):
1. El campo FOLIO impreso en el PDF pertenece a otro departamento y SIEMPRE SE IGNORA. El folio válido de 8 dígitos es el de Estadística: fórmula dinámica {MM}{AA}0{consecutivo.zfill(3)} usando el Mes (mes_folio) y Año (anio_folio) seleccionados en la barra superior (admite folios rezagados de meses/años anteriores, ej. 11 + 26 + 0 + 145 = 11260145).
2. Tipo de urgencia, Motivo de atención, Tipo de cama, Traslado transitorio, Atención prehospitalaria y Alta por se toman EXACTAMENTE de lo que dice cada hoja PDF (ej. '1 - URGENCIA CALIFICADA' o '2 - URGENCIA NO CALIFICADA'; '1 - CAMA DE OBSERVACIÓN' o '3 - SIN CAMA'). NUNCA sugieras reemplazarlos por valores fijos obsoletos si ya vienen correctos en la hoja.
3. Si el código CIE-10 principal inicia con S, T, U o V: SIEMPRE aplica Causa Externa con código X589, descripción SE DESCONOCE y folio de hoja de violencia/lesión 9999. Si inicia con otra letra, Causa Externa queda vacía.
4. Apartado de Paciente (Beta):
   - Si curp_paciente es genérica (ej. XXXX999999XXXXXX99) o incompleta, se marca sin CURP válida y se busca por Nombre + Fecha de nacimiento.
   - Sexo biológico: se toma de la posición 11 de la CURP válida (H -> 1 - MASCULINO, M -> 2 - FEMENINO); si no hay CURP válida, del campo SEXO del PDF. LGBT+ se respeta tal cual viene en el PDF.
   - Si no aparece en SINBA o faltan datos críticos de domicilio, el bot se detiene para intervención humana sin inventar datos.
5. Siempre se omiten: Procedimientos, Medicamentos y Médicos (Especialidad).
6. Nunca se guarda automáticamente (#bt_guardar siempre es manual).
7. Todos los textos deben ir en MAYÚSCULAS y las horas en formato HH:MM (sin segundos).
""".strip()


def leer_reglas_sinba() -> str:
    if REGLAS_PATH.exists():
        return REGLAS_PATH.read_text(encoding="utf-8")
    return ""


def _elegir_modelo_default(modelos: list[str]) -> str:
    if not modelos:
        return "sinba-vl-fast"
    for pref in MODELOS_PREFERIDOS:
        for m in modelos:
            if m == pref or m.startswith(f"{pref}:"):
                return m
    return modelos[0]


def _get_ollama_base_url() -> str:
    """Restringe Ollama estrictamente a loopback local para proteger datos clínicos."""
    candidata = os.environ.get("OLLAMA_BASE_URL", OLLAMA_BASE_URL).strip().rstrip("/")
    try:
        parsed = urlparse(candidata)
        if parsed.scheme in ("http", "https") and parsed.hostname in ("127.0.0.1", "localhost", "::1"):
            return candidata
    except Exception:
        pass
    return "http://127.0.0.1:11434"


def _es_modelo_remoto_o_nube(nombre: str, meta: dict[str, Any] | None = None) -> bool:
    if meta and (meta.get("remote_host") or meta.get("remote_model")):
        return True
    low = (nombre or "").strip().lower()
    return ":cloud" in low or low.endswith("-cloud")


async def obtener_estado_ollama(timeout_sec: float = 3.0) -> dict[str, Any]:
    url = f"{_get_ollama_base_url()}/api/tags"
    timeout = aiohttp.ClientTimeout(total=timeout_sec)
    try:
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            async with session.get(url) as resp:
                if resp.status != 200:
                    return {
                        "conectado": False,
                        "modelos": [],
                        "modelo_default": "sinba-vl-fast",
                        "error": f"HTTP {resp.status}",
                    }
                data = await resp.json()
                modelos = [
                    m.get("name", "")
                    for m in data.get("models", [])
                    if m.get("name") and not _es_modelo_remoto_o_nube(m.get("name", ""), m)
                ]
                return {
                    "conectado": True,
                    "modelos": modelos,
                    "modelo_default": _elegir_modelo_default(modelos),
                    "error": "",
                }
    except Exception as exc:
        return {
            "conectado": False,
            "modelos": [],
            "modelo_default": "sinba-vl-fast",
            "error": str(exc),
        }


def _resumen_expediente_para_ia(registro: dict[str, Any]) -> dict[str, Any]:
    claves = [
        "pagina",
        "consecutivo",
        "mes_folio",
        "anio_folio",
        "folio",
        "paciente",
        "curp_paciente",
        "tiene_curp_valida",
        "fecha_nacimiento",
        "entidad_nacimiento",
        "edad",
        "sexo",
        "sexo_fuente",
        "derechohabiencia",
        "lgbt",
        "domicilio",
        "domicilio_completo",
        "domicilio_faltantes",
        "estrategia_paciente",
        "pausado_en_paciente",
        "motivo_pausa_paciente",
        "medico",
        "curp_medico",
        "fecha_ingreso",
        "hora_ingreso",
        "fecha_alta",
        "hora_alta",
        "alta_calculada_auto",
        "tipo_urgencia",
        "motivo_atencion",
        "tipo_cama",
        "mujer_edad_fertil",
        "semanas_gestacion",
        "traslado_transitorio",
        "atencion_prehospitalaria",
        "alta_por",
        "indigena",
        "afromexicano",
        "cie10",
        "descripcion_cie",
        "causa_externa_pdf",
        "hoja_violencia_lesion",
        "requiere_causa_externa",
        "causa_externa",
        "estado",
        "alertas",
    ]
    return {k: registro.get(k) for k in claves if k in registro}


def _limpiar_sugerencias(sugerencias: Any) -> dict[str, Any]:
    if not isinstance(sugerencias, dict):
        return {}
    limpio: dict[str, Any] = {}
    for k, v in sugerencias.items():
        if k in CAMPOS_EDITABLES and v is not None and str(v).strip() != "":
            limpio[k] = v.strip().upper() if isinstance(v, str) else v
    return limpio


def _parsear_json_seguro(texto: str) -> dict[str, Any]:
    raw = (texto or "").strip()
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else {}
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", raw, re.DOTALL)
        if m:
            try:
                obj = json.loads(m.group(0))
                return obj if isinstance(obj, dict) else {}
            except json.JSONDecodeError:
                pass
    return {}


async def auditar_expediente_ollama(
    registro: dict[str, Any],
    modelo: str | None = None,
    timeout_sec: float = 90.0,
) -> dict[str, Any]:
    estado_ollama = await obtener_estado_ollama()
    if not estado_ollama["conectado"]:
        return {
            "ok": False,
            "modelo": modelo or "sinba-vl-fast",
            "estado_auditoria": "ERROR",
            "resumen": f"Ollama local no responde en {_get_ollama_base_url()}.",
            "alertas": [],
            "sugerencias": {},
            "error": estado_ollama.get("error", "Sin conexión con Ollama"),
        }

    modelo_usar = modelo or estado_ollama["modelo_default"]
    if _es_modelo_remoto_o_nube(modelo_usar):
        modelo_usar = estado_ollama["modelo_default"]
    if not estado_ollama.get("modelos") or _es_modelo_remoto_o_nube(modelo_usar):
        return {
            "ok": False,
            "modelo": modelo_usar,
            "estado_auditoria": "ERROR",
            "resumen": "No hay un modelo local offline disponible en Ollama (los modelos en la nube están bloqueados por privacidad clínica).",
            "alertas": [],
            "sugerencias": {},
            "error": "Modelo remoto bloqueado por política de privacidad local.",
        }
    reglas = leer_reglas_sinba()
    resumen_exp = _resumen_expediente_para_ia(registro)

    prompt = (
        "Eres un auditor experto de captura SINBA (Urgencias Médicas, Chihuahua).\n"
        "Audita el expediente extraído de la Hoja Diaria PDF contra las reglas.\n\n"
        f"{NOTA_FLUJO_PDF}\n\n"
        f"--- REGLAS SINBA (@reglas_de_captura_sinba.md) ---\n{reglas}\n\n"
        f"--- EXPEDIENTE A AUDITAR (JSON) ---\n{json.dumps(resumen_exp, ensure_ascii=False, indent=2)}\n\n"
        "Responde ÚNICAMENTE con un objeto JSON válido con exactamente esta estructura:\n"
        "{\n"
        '  "estado_auditoria": "APROBADO" | "REVISAR" | "ALERTA",\n'
        '  "resumen": "Explicación breve en español (máximo 2 oraciones)",\n'
        '  "causa_externa_requerida": true | false,\n'
        '  "alertas": ["Lista concisa de hallazgos o vacía si todo está bien"],\n'
        '  "sugerencias": {"nombre_campo_si_requiere_ajuste": "VALOR_EN_MAYUSCULAS"}\n'
        "}\n"
        "Si todo es correcto, devuelve estado_auditoria='APROBADO', alertas=[] y sugerencias={}."
    )

    payload = {
        "model": modelo_usar,
        "stream": False,
        "format": "json",
        "options": {"temperature": 0.1},
        "messages": [
            {"role": "user", "content": prompt},
        ],
    }

    timeout = aiohttp.ClientTimeout(total=timeout_sec)
    try:
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            async with session.post(f"{_get_ollama_base_url()}/api/chat", json=payload) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise RuntimeError(f"Ollama HTTP {resp.status}: {body[:250]}")
                data = await resp.json()
    except Exception as exc:
        return {
            "ok": False,
            "modelo": modelo_usar,
            "estado_auditoria": "ERROR",
            "resumen": f"Error al auditar con Ollama ({modelo_usar}): {exc}",
            "alertas": [],
            "sugerencias": {},
            "error": str(exc),
        }

    contenido = data.get("message", {}).get("content", "")
    parsed = _parsear_json_seguro(contenido)

    cie10 = (registro.get("cie10") or "").strip().upper()
    ce_regla = cie10.startswith(("S", "T", "U", "V"))

    estado_aud = str(parsed.get("estado_auditoria") or "REVISAR").strip().upper()
    if estado_aud not in {"APROBADO", "REVISAR", "ALERTA"}:
        estado_aud = "REVISAR"

    alertas_raw = parsed.get("alertas")
    if isinstance(alertas_raw, list):
        alertas = [str(a).strip() for a in alertas_raw if str(a).strip()]
    elif isinstance(alertas_raw, str) and alertas_raw.strip():
        alertas = [alertas_raw.strip()]
    else:
        alertas = []

    resumen = str(parsed.get("resumen") or "").strip() or (
        "Expediente auditado correctamente según reglas SINBA."
        if estado_aud == "APROBADO"
        else "Se detectaron puntos a verificar antes de llenar en Edge."
    )

    sugerencias = _limpiar_sugerencias(parsed.get("sugerencias"))

    return {
        "ok": True,
        "modelo": modelo_usar,
        "estado_auditoria": estado_aud,
        "resumen": resumen,
        "causa_externa_requerida": bool(parsed.get("causa_externa_requerida", ce_regla)),
        "alertas": alertas,
        "sugerencias": sugerencias,
    }


def _extraer_cambios_de_respuesta(texto: str) -> tuple[str, dict[str, Any]]:
    """Extrae un bloque opcional ```cambios_sinba { ... } ``` para aplicar ajustes con 1 clic."""
    patron = re.compile(r"```(?:cambios_sinba|json_cambios)\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)
    m = patron.search(texto or "")
    if not m:
        return (texto or "").strip(), {}
    cambios = _limpiar_sugerencias(_parsear_json_seguro(m.group(1)))
    texto_limpio = patron.sub("", texto).strip()
    return texto_limpio, cambios


async def chat_con_ollama(
    mensajes: list[dict[str, str]],
    registro_activo: dict[str, Any] | None = None,
    modelo: str | None = None,
    timeout_sec: float = 120.0,
) -> dict[str, Any]:
    estado_ollama = await obtener_estado_ollama()
    if not estado_ollama["conectado"]:
        return {
            "ok": False,
            "modelo": modelo or "sinba-vl-fast",
            "respuesta": f"No pude conectar con Ollama en {_get_ollama_base_url()}. Verifica que el servicio local de Ollama esté activo.",
            "cambios_sugeridos": {},
            "error": estado_ollama.get("error", ""),
        }

    modelo_usar = modelo or estado_ollama["modelo_default"]
    if _es_modelo_remoto_o_nube(modelo_usar):
        modelo_usar = estado_ollama["modelo_default"]
    if not estado_ollama.get("modelos") or _es_modelo_remoto_o_nube(modelo_usar):
        return {
            "ok": False,
            "modelo": modelo_usar,
            "respuesta": "No hay un modelo local offline disponible en Ollama. Los modelos en la nube están deshabilitados para proteger la confidencialidad clínica.",
            "cambios_sugeridos": {},
            "error": "Modelo remoto bloqueado por política de privacidad local.",
        }
    reglas = leer_reglas_sinba()

    contexto_exp = (
        json.dumps(_resumen_expediente_para_ia(registro_activo), ensure_ascii=False, indent=2)
        if registro_activo
        else "Ningún expediente seleccionado todavía."
    )

    system_prompt = (
        "Eres el copiloto local de Estadística para captura SINBA-SEUL (Urgencias Médicas, Chihuahua).\n"
        "Responde en español, de forma directa, práctica y concisa.\n\n"
        f"{NOTA_FLUJO_PDF}\n\n"
        f"--- REGLAS SINBA (@reglas_de_captura_sinba.md) ---\n{reglas}\n\n"
        f"--- EXPEDIENTE SELECCIONADO ACTUALMENTE ---\n{contexto_exp}\n\n"
        "Si el usuario pide modificar o ajustar algún campo del expediente seleccionado, además de tu explicación "
        "puedes incluir AL FINAL un bloque exacto con los campos a actualizar usando estas claves válidas "
        f"({', '.join(sorted(CAMPOS_EDITABLES))}):\n"
        "```cambios_sinba\n"
        '{"campo": "VALOR_EN_MAYUSCULAS"}\n'
        "```\n"
        "Incluye ese bloque únicamente cuando el usuario solicite un cambio o corrección concreta."
    )

    historial_limpio = [{"role": "system", "content": system_prompt}]
    for msg in mensajes[-16:]:
        rol = msg.get("role", "user")
        if rol not in ("user", "assistant"):
            continue
        contenido = str(msg.get("content") or "").strip()
        if contenido:
            historial_limpio.append({"role": rol, "content": contenido})

    payload = {
        "model": modelo_usar,
        "stream": False,
        "options": {"temperature": 0.2},
        "messages": historial_limpio,
    }

    timeout = aiohttp.ClientTimeout(total=timeout_sec)
    try:
        async with aiohttp.ClientSession(timeout=timeout, trust_env=False) as session:
            async with session.post(f"{_get_ollama_base_url()}/api/chat", json=payload) as resp:
                if resp.status != 200:
                    body = await resp.text()
                    raise RuntimeError(f"Ollama HTTP {resp.status}: {body[:250]}")
                data = await resp.json()
    except Exception as exc:
        return {
            "ok": False,
            "modelo": modelo_usar,
            "respuesta": f"Error al consultar Ollama ({modelo_usar}): {exc}",
            "cambios_sugeridos": {},
            "error": str(exc),
        }

    raw_reply = data.get("message", {}).get("content", "")
    respuesta_limpia, cambios = _extraer_cambios_de_respuesta(raw_reply)
    return {
        "ok": True,
        "modelo": modelo_usar,
        "respuesta": respuesta_limpia or "Listo.",
        "cambios_sugeridos": cambios,
    }
