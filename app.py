from __future__ import annotations

import asyncio
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from typing import Any
import zipfile

import aiohttp
from fastapi import Body, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import llenar_sinba
import ollama_service
import pdf_parser

BASE_DIR = Path(__file__).resolve().parent
STATIC_DIR = BASE_DIR / "static"
SESION_PATH = BASE_DIR / "sesion_actual.json"
VERSION_PATH = BASE_DIR / "version.json"
UPDATE_CONFIG_PATH = BASE_DIR / "config_actualizacion.json"
TERMINOS_PATH = BASE_DIR / "TERMINOS_Y_CONDICIONES.md"

ARCHIVOS_EXCLUIDOS_UPDATE = {
    "sesion_actual.json",
    "expediente_actual.json",
    "lote_listo.json",
    "config_actualizacion.json",
}
CARPETAS_EXCLUIDAS_UPDATE = {
    "edge_perfil_sinba",
    "respaldo_en_caso_de_errores",
    "__pycache__",
    ".git",
    ".venv",
    "venv",
}
EXTS_RAIZ_PERMITIDAS = {".py", ".md"}
NOMBRES_RAIZ_PERMITIDOS = {
    "requirements.txt",
    "version.json",
    "instalar_sinba.bat",
    "iniciar_sinba.bat",
}
EXTS_STATIC_PERMITIDAS = {".html", ".css", ".js", ".svg", ".ico", ".png", ".json", ".woff2"}
RESTART_EXIT_CODE = 42
SHUTDOWN_EXIT_CODE = 43

app = FastAPI(
    title="SINBA Urgencias · Captura Directa PDF",
    version="1.1.0",
)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

_SESSION_LOCK = asyncio.Lock()


def _mes_anio_default() -> tuple[str, str]:
    ahora = datetime.now()
    return f"{ahora.month:02d}", f"{ahora.year % 100:02d}"


def _sesion_vacia(mes_folio: str | None = None, anio_folio: str | None = None) -> dict[str, Any]:
    mm_def, aa_def = _mes_anio_default()
    mm = pdf_parser.normalizar_mes_folio(mes_folio) or mm_def
    aa = pdf_parser.normalizar_anio_folio(anio_folio) or aa_def
    return {
        "archivo_pdf": "",
        "consecutivo_inicial": None,
        "mes_folio": mm,
        "anio_folio": aa,
        "total_paginas": 0,
        "fecha_carga": "",
        "registros": [],
    }


def _cargar_sesion() -> dict[str, Any]:
    if not SESION_PATH.exists():
        return _sesion_vacia()
    try:
        data = json.loads(SESION_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("registros"), list):
            mm_def, aa_def = _mes_anio_default()
            data["mes_folio"] = pdf_parser.normalizar_mes_folio(data.get("mes_folio")) or mm_def
            data["anio_folio"] = pdf_parser.normalizar_anio_folio(data.get("anio_folio")) or aa_def
            regs = data["registros"]
            if regs and any(
                "tiene_curp_valida" not in r or "mujer_edad_fertil" not in r or "mes_folio" not in r or "anio_folio" not in r
                for r in regs
            ):
                data["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(regs)
            return data
    except Exception:
        pass
    return _sesion_vacia()


def _guardar_sesion(sesion: dict[str, Any]) -> None:
    SESION_PATH.write_text(json.dumps(sesion, indent=2, ensure_ascii=False), encoding="utf-8")


def _listar_pdfs_locales() -> list[dict[str, Any]]:
    pdfs = []
    for p in sorted(BASE_DIR.glob("*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True):
        pdfs.append({
            "nombre": p.name,
            "tamano_kb": round(p.stat().st_size / 1024, 1),
        })
    return pdfs


def _buscar_registro(sesion: dict[str, Any], patient_id: str) -> tuple[int, dict[str, Any]]:
    for idx, reg in enumerate(sesion.get("registros", [])):
        if reg.get("id") == patient_id:
            return idx, reg
    raise HTTPException(status_code=404, detail=f"No se encontró el expediente '{patient_id}'.")


class ResequenceRequest(BaseModel):
    folio_inicial: int | None = None
    desde_indice: int = 0
    mes_folio: str | None = None
    anio_folio: str | None = None
    incluir_llenados: bool = False


class ShutdownRequest(BaseModel):
    cerrar_edge: bool = True
    detener_servidor: bool = True


class AuditRequest(BaseModel):
    model: str | None = None


class FillRequest(BaseModel):
    forzar_profesional: bool = False
    incluir_paciente: bool = True
    reanudar_desde_paciente: bool = False


class ChatMessage(BaseModel):
    role: str
    content: str


class ChatRequest(BaseModel):
    messages: list[ChatMessage]
    patient_id: str | None = None
    model: str | None = None


@app.get("/")
async def root():
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.get("/api/status")
async def api_status():
    edge, ollama = await asyncio.gather(
        asyncio.to_thread(llenar_sinba.verificar_edge_cdp),
        ollama_service.obtener_estado_ollama(),
    )
    return {
        "edge": edge,
        "ollama": ollama,
        "catalogos": pdf_parser.CATALOGOS,
        "pdfs_locales": _listar_pdfs_locales(),
    }


@app.post("/api/edge/launch")
async def api_edge_launch():
    res = await asyncio.to_thread(llenar_sinba.abrir_edge_depuracion)
    if not res.get("ok"):
        raise HTTPException(status_code=500, detail=res.get("mensaje", "No se pudo abrir Edge."))
    return res


@app.get("/api/reglas")
async def api_reglas():
    return {"contenido": ollama_service.leer_reglas_sinba()}


@app.get("/api/terminos")
async def api_terminos():
    contenido = ""
    if TERMINOS_PATH.exists():
        contenido = TERMINOS_PATH.read_text(encoding="utf-8")
    return {
        "contenido": contenido,
        "version": _leer_version_local()["version"],
    }


def _leer_version_local() -> dict[str, Any]:
    default = {"version": "1.0.0", "fecha": "", "notas": ""}
    if not VERSION_PATH.exists():
        return default
    try:
        data = json.loads(VERSION_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {
                "version": str(data.get("version") or "1.0.0").strip(),
                "fecha": str(data.get("fecha") or "").strip(),
                "notas": str(data.get("notas") or "").strip(),
            }
    except Exception:
        pass
    return default


def _leer_config_actualizacion() -> dict[str, Any]:
    default = {
        "version_url": "",
        "zip_url": "",
        "timeout_segundos": 3,
        "verificar_al_iniciar": True,
    }
    if not UPDATE_CONFIG_PATH.exists():
        return default
    try:
        data = json.loads(UPDATE_CONFIG_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            default.update(data)
    except Exception:
        pass
    return default


def _es_url_configurada(url: str) -> bool:
    limpia = (url or "").strip()
    if not limpia.startswith(("http://", "https://")):
        return False
    if "USUARIO/" in limpia or "/TU_USUARIO/" in limpia or "example.com" in limpia:
        return False
    return True


def _parsear_semver(version_str: str) -> tuple[int, ...]:
    nums = [int(n) for n in re.findall(r"\d+", str(version_str or ""))]
    return tuple(nums) if nums else (0, 0, 0)


def _es_version_mayor(remota: str, local: str) -> bool:
    r = _parsear_semver(remota)
    l = _parsear_semver(local)
    max_len = max(len(r), len(l))
    r_pad = r + (0,) * (max_len - len(r))
    l_pad = l + (0,) * (max_len - len(l))
    return r_pad > l_pad


def _extraer_ruta_relativa_permitida(member_name: str, prefijo_comun: str) -> Path | None:
    rel = member_name.replace("\\", "/")
    if prefijo_comun and rel.startswith(prefijo_comun):
        rel = rel[len(prefijo_comun):]
    rel = rel.lstrip("/")
    if not rel or rel.endswith("/"):
        return None

    partes = [p for p in rel.split("/") if p]
    if not partes or any(p in ("..", ".") or ":" in p for p in partes):
        return None

    primera_lower = partes[0].lower()
    if primera_lower in CARPETAS_EXCLUIDAS_UPDATE:
        return None

    if len(partes) == 1:
        nombre_lower = partes[0].lower()
        if nombre_lower in ARCHIVOS_EXCLUIDOS_UPDATE:
            return None
        ext = Path(nombre_lower).suffix
        if ext in EXTS_RAIZ_PERMITIDAS or nombre_lower in NOMBRES_RAIZ_PERMITIDOS:
            return Path(partes[0])
        return None

    if primera_lower == "static":
        ext = Path(partes[-1].lower()).suffix
        if ext in EXTS_STATIC_PERMITIDAS:
            return Path(*partes)
        return None

    return None


def aplicar_actualizacion_zip(zip_bytes: bytes) -> dict[str, Any]:
    """
    Reemplaza únicamente archivos de código permitidos (.py, .md, requirements.txt,
    version.json, .bat de arranque y static/), preservando sesion_actual.json,
    config_actualizacion.json y edge_perfil_sinba/.
    """
    version_anterior = _leer_version_local()["version"]
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("El archivo recibido no es un .zip válido.") from exc

    with zf:
        nombres = [i.filename.replace("\\", "/") for i in zf.infolist() if not i.is_dir()]
        if not nombres:
            raise ValueError("El archivo .zip está vacío.")

        # Detectar carpeta raíz única (típico de GitHub archive/refs/heads/main.zip)
        primeros_segmentos = {n.split("/", 1)[0] for n in nombres if "/" in n}
        todos_con_barra = all("/" in n for n in nombres)
        prefijo_comun = f"{next(iter(primeros_segmentos))}/" if (todos_con_barra and len(primeros_segmentos) == 1) else ""

        candidatos: list[tuple[zipfile.ZipInfo, Path]] = []
        for info in zf.infolist():
            if info.is_dir():
                continue
            rel_path = _extraer_ruta_relativa_permitida(info.filename, prefijo_comun)
            if rel_path is None:
                continue
            destino = (BASE_DIR / rel_path).resolve()
            if BASE_DIR != destino and BASE_DIR not in destino.parents:
                continue
            candidatos.append((info, destino))

        if not candidatos:
            raise ValueError(
                "El archivo .zip no contiene archivos de código válidos (.py, .md, requirements.txt o static/)."
            )

        actualizados: list[str] = []
        for info, destino in candidatos:
            contenido = zf.read(info)
            destino.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(dir=str(destino.parent), prefix=".upd_", suffix=".tmp")
            try:
                with os.fdopen(fd, "wb") as f_tmp:
                    f_tmp.write(contenido)
                os.replace(tmp_name, destino)
            except Exception:
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
                raise
            actualizados.append(str(destino.relative_to(BASE_DIR)).replace("\\", "/"))

    version_nueva = _leer_version_local()["version"]
    return {
        "version_anterior": version_anterior,
        "version_nueva": version_nueva,
        "archivos_actualizados": sorted(actualizados),
        "total_archivos": len(actualizados),
    }


async def _programar_reinicio_servidor(delay_sec: float = 0.8) -> None:
    await asyncio.sleep(delay_sec)
    if os.environ.get("SINBA_SUPERVISOR") == "1":
        os._exit(RESTART_EXIT_CODE)

    # Reinicio autónomo si no fue lanzado bajo el bucle de Iniciar_SINBA.bat
    helper_code = (
        "import os, subprocess, sys, time; "
        "time.sleep(1.3); "
        f"subprocess.Popen([sys.executable, {str(BASE_DIR / 'app.py')!r}], cwd={str(BASE_DIR)!r})"
    )
    creation_flags = 0
    if sys.platform == "win32":
        creation_flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(
        [sys.executable, "-c", helper_code],
        cwd=str(BASE_DIR),
        env=os.environ.copy(),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )
    os._exit(0)


@app.get("/api/system/version")
async def api_system_version(force: bool = False):
    local_info = _leer_version_local()
    cfg = _leer_config_actualizacion()
    version_url = str(cfg.get("version_url") or "").strip()
    zip_url = str(cfg.get("zip_url") or "").strip()
    timeout_sec = min(max(float(cfg.get("timeout_segundos") or 3), 1.0), 5.0)
    configurada = _es_url_configurada(version_url)

    respuesta = {
        "version_local": local_info["version"],
        "fecha_local": local_info["fecha"],
        "notas_local": local_info["notas"],
        "actualizacion_disponible": False,
        "version_remota": None,
        "fecha_remota": "",
        "notas_remota": "",
        "version_url": version_url,
        "zip_url": zip_url,
        "configurada": configurada,
        "estado_check": "sin_configurar",
        "error_check": "",
    }

    if not configurada or (not cfg.get("verificar_al_iniciar", True) and not force):
        return respuesta

    try:
        timeout = aiohttp.ClientTimeout(total=timeout_sec)
        async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
            async with session.get(version_url, headers={"Cache-Control": "no-cache"}) as resp:
                if resp.status != 200:
                    respuesta["estado_check"] = "sin_conexion"
                    respuesta["error_check"] = f"HTTP {resp.status}"
                    return respuesta
                remoto = await resp.json(content_type=None)
        if not isinstance(remoto, dict) or not remoto.get("version"):
            respuesta["estado_check"] = "sin_conexion"
            respuesta["error_check"] = "Formato de version.json remoto inválido."
            return respuesta

        ver_rem = str(remoto.get("version")).strip()
        respuesta["version_remota"] = ver_rem
        respuesta["fecha_remota"] = str(remoto.get("fecha") or "").strip()
        respuesta["notas_remota"] = str(remoto.get("notas") or "").strip()
        if remoto.get("zip_url"):
            respuesta["zip_url"] = str(remoto["zip_url"]).strip()

        if _es_version_mayor(ver_rem, local_info["version"]):
            respuesta["actualizacion_disponible"] = True
            respuesta["estado_check"] = "disponible"
        else:
            respuesta["estado_check"] = "actualizado"
    except Exception as exc:
        respuesta["estado_check"] = "sin_conexion"
        respuesta["error_check"] = str(exc)

    return respuesta


@app.post("/api/system/update")
async def api_system_update(
    file: UploadFile | None = File(default=None),
    zip_url: str = Form(default=""),
    reiniciar: bool = Form(default=True),
):
    zip_bytes = b""
    origen = ""

    if file is not None and file.filename:
        if not file.filename.lower().endswith(".zip"):
            raise HTTPException(status_code=400, detail="Solo se permiten paquetes de actualización en formato .zip.")
        zip_bytes = await file.read()
        if not zip_bytes:
            raise HTTPException(status_code=400, detail="El archivo .zip subido está vacío.")
        origen = f"zip_manual ({file.filename})"
    else:
        cfg = _leer_config_actualizacion()
        url_descarga = (zip_url or str(cfg.get("zip_url") or "")).strip()
        if not _es_url_configurada(url_descarga):
            raise HTTPException(
                status_code=400,
                detail=(
                    "No hay una URL de GitHub válida configurada en config_actualizacion.json. "
                    "Configura 'zip_url' o utiliza la opción 'Cargar .zip manual'."
                ),
            )
        try:
            timeout = aiohttp.ClientTimeout(total=25.0)
            async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
                async with session.get(url_descarga) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"HTTP {resp.status} al descargar {url_descarga}")
                    zip_bytes = await resp.read()
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"No se pudo descargar la actualización desde GitHub ({exc}). Puedes usar 'Cargar .zip manual'.",
            ) from exc
        origen = url_descarga

    try:
        resultado = await asyncio.to_thread(aplicar_actualizacion_zip, zip_bytes)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error al aplicar la actualización: {exc}") from exc

    if reiniciar:
        asyncio.create_task(_programar_reinicio_servidor(0.8))

    return {
        "ok": True,
        "origen": origen,
        "reiniciando": bool(reiniciar),
        **resultado,
        "mensaje": (
            f"Actualización aplicada ({resultado['total_archivos']} archivo(s): "
            f"v{resultado['version_anterior']} → v{resultado['version_nueva']}). "
            + ("Reiniciando servidor..." if reiniciar else "Reinicio omitido.")
        ),
    }


async def _programar_apagado_completo(
    cerrar_edge: bool = True,
    detener_servidor: bool = True,
    delay_sec: float = 0.35,
) -> None:
    await asyncio.sleep(delay_sec)
    if cerrar_edge:
        try:
            await asyncio.to_thread(llenar_sinba.cerrar_edge_sinba)
        except Exception:
            pass
    if detener_servidor:
        exit_code = SHUTDOWN_EXIT_CODE if os.environ.get("SINBA_SUPERVISOR") == "1" else 0
        os._exit(exit_code)


@app.post("/api/system/shutdown")
async def api_system_shutdown(req: ShutdownRequest | None = Body(default=None)):
    cfg = req or ShutdownRequest()
    asyncio.create_task(
        _programar_apagado_completo(
            cerrar_edge=cfg.cerrar_edge,
            detener_servidor=cfg.detener_servidor,
            delay_sec=0.35,
        )
    )
    return {
        "ok": True,
        "cerrando_edge": bool(cfg.cerrar_edge),
        "deteniendo_servidor": bool(cfg.detener_servidor),
        "mensaje": "Cerrando la ventana de SINBA en Microsoft Edge y deteniendo Captura SINBA...",
    }


@app.get("/api/session")
async def api_get_session():
    async with _SESSION_LOCK:
        return _cargar_sesion()


@app.delete("/api/session")
async def api_clear_session():
    async with _SESSION_LOCK:
        actual = _cargar_sesion()
        vacio = _sesion_vacia(actual.get("mes_folio"), actual.get("anio_folio"))
        _guardar_sesion(vacio)
        return vacio


@app.post("/api/pdf/parse")
@app.post("/api/upload")
async def api_parse_pdf(
    folio_inicial: str = Form(default=""),
    mes_folio: str = Form(default=""),
    anio_folio: str = Form(default=""),
    local_filename: str = Form(default=""),
    file: UploadFile | None = File(default=None),
):
    digitos = "".join(c for c in (folio_inicial or "").strip() if c.isdigit())
    if not digitos or int(digitos) <= 0:
        raise HTTPException(
            status_code=400,
            detail="Debes capturar obligatoriamente el folio consecutivo inicial de Estadística (número mayor a 0) antes de procesar el PDF.",
        )
    consec_inicial = int(digitos)

    mm_param = (mes_folio or "").strip()
    aa_param = (anio_folio or "").strip()
    mm_norm = pdf_parser.normalizar_mes_folio(mm_param) if mm_param else ""
    aa_norm = pdf_parser.normalizar_anio_folio(aa_param) if aa_param else ""
    if mm_param and not mm_norm:
        raise HTTPException(status_code=400, detail="El mes de folio (MM) debe estar entre 01 y 12.")
    if aa_param and not aa_norm:
        raise HTTPException(status_code=400, detail="El año de folio (AA) debe ser un valor numérico de 2 dígitos (ej. 26).")

    if not mm_norm or not aa_norm:
        async with _SESSION_LOCK:
            ses_prev = _cargar_sesion()
        if not mm_norm:
            mm_norm = ses_prev.get("mes_folio", "")
        if not aa_norm:
            aa_norm = ses_prev.get("anio_folio", "")

    if file is not None and file.filename:
        if not file.filename.lower().endswith(".pdf"):
            raise HTTPException(status_code=400, detail="Solo se permiten archivos PDF (.pdf).")
        contenido = await file.read()
        if not contenido:
            raise HTTPException(status_code=400, detail="El archivo PDF está vacío.")
        try:
            sesion = await asyncio.to_thread(
                pdf_parser.extraer_pdf_hojas_urgencias,
                contenido,
                consec_inicial,
                file.filename,
                mm_norm,
                aa_norm,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Error al procesar PDF: {exc}") from exc
    elif local_filename.strip():
        candidato = (BASE_DIR / Path(local_filename).name).resolve()
        if candidato.parent != BASE_DIR or not candidato.exists() or candidato.suffix.lower() != ".pdf":
            raise HTTPException(status_code=404, detail=f"No se encontró el PDF local '{local_filename}'.")
        try:
            sesion = await asyncio.to_thread(
                pdf_parser.extraer_pdf_hojas_urgencias,
                candidato,
                consec_inicial,
                candidato.name,
                mm_norm,
                aa_norm,
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Error al procesar PDF: {exc}") from exc
    else:
        raise HTTPException(status_code=400, detail="Selecciona o arrastra un archivo PDF de Hoja Diaria.")

    async with _SESSION_LOCK:
        _guardar_sesion(sesion)
    return sesion


@app.post("/api/session/resequence")
async def api_resequence(req: ResequenceRequest):
    if req.folio_inicial is not None and req.folio_inicial <= 0:
        raise HTTPException(status_code=400, detail="El consecutivo inicial debe ser mayor a 0.")

    mm_param = (req.mes_folio or "").strip() if req.mes_folio is not None else ""
    aa_param = (req.anio_folio or "").strip() if req.anio_folio is not None else ""
    mm_norm = pdf_parser.normalizar_mes_folio(mm_param) if mm_param else ""
    aa_norm = pdf_parser.normalizar_anio_folio(aa_param) if aa_param else ""
    if mm_param and not mm_norm:
        raise HTTPException(status_code=400, detail="El mes de folio (MM) debe estar entre 01 y 12.")
    if aa_param and not aa_norm:
        raise HTTPException(status_code=400, detail="El año de folio (AA) debe ser un valor numérico de 2 dígitos (ej. 26).")

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        registros = sesion.get("registros", [])

        if mm_norm:
            sesion["mes_folio"] = mm_norm
        if aa_norm:
            sesion["anio_folio"] = aa_norm

        if not registros:
            if mm_norm or aa_norm:
                if req.folio_inicial is not None and req.desde_indice == 0:
                    sesion["consecutivo_inicial"] = req.folio_inicial
                _guardar_sesion(sesion)
                return sesion
            raise HTTPException(status_code=400, detail="No hay expedientes cargados en la sesión.")

        inicio = max(0, min(req.desde_indice, len(registros) - 1))
        mm_activo = sesion.get("mes_folio")
        aa_activo = sesion.get("anio_folio")

        offset_consec = 0
        for idx in range(inicio, len(registros)):
            reg = registros[idx]
            ya_llenado = reg.get("estado") == "Llenado"
            if ya_llenado and not req.incluir_llenados:
                continue
            if req.folio_inicial is not None:
                reg["consecutivo"] = req.folio_inicial + offset_consec
                offset_consec += 1
            if mm_activo:
                reg["mes_folio"] = mm_activo
            if aa_activo:
                reg["anio_folio"] = aa_activo

        if req.folio_inicial is not None and inicio == 0:
            sesion["consecutivo_inicial"] = req.folio_inicial

        sesion["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(registros)
        _guardar_sesion(sesion)
        return sesion


@app.patch("/api/patients/{patient_id}")
async def api_update_patient(patient_id: str, payload: dict[str, Any]):
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, patient_id)

        campos_simples = {
            "consecutivo",
            "mes_folio",
            "anio_folio",
            "paciente",
            "curp_paciente",
            "fecha_nacimiento",
            "entidad_nacimiento",
            "edad",
            "sexo",
            "derechohabiencia",
            "lgbt",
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
            "causa_externa_pdf",
            "hoja_violencia_lesion",
            "estado",
        }

        for k, v in payload.items():
            if k in campos_simples:
                if k == "estado":
                    reg["estado"] = str(v)
                    reg["_estado_manual"] = True
                    if reg["estado"] != "Requiere revisión manual":
                        reg["pausado_en_paciente"] = False
                elif k == "sexo":
                    reg["sexo"] = str(v or "").strip()
                    reg["sexo_pdf"] = str(v or "").strip()
                elif k in ("fecha_alta", "hora_alta"):
                    reg[k] = str(v or "").strip()
                    reg["alta_calculada_auto"] = False
                elif k == "consecutivo":
                    dig = "".join(c for c in str(v or "") if c.isdigit())
                    reg["consecutivo"] = int(dig) if dig else 0
                elif k == "mes_folio":
                    mm_v = pdf_parser.normalizar_mes_folio(v)
                    if mm_v:
                        reg["mes_folio"] = mm_v
                elif k == "anio_folio":
                    aa_v = pdf_parser.normalizar_anio_folio(v)
                    if aa_v:
                        reg["anio_folio"] = aa_v
                else:
                    reg[k] = v

        # Domicilio editable
        if isinstance(payload.get("domicilio"), dict):
            dom_actual = reg.get("domicilio") if isinstance(reg.get("domicilio"), dict) else {}
            dom_actual.update(payload["domicilio"])
            reg["domicilio"] = dom_actual

        # Campos opcionales de causa externa
        if isinstance(payload.get("causa_externa"), dict):
            ce_actual = reg.get("causa_externa") if isinstance(reg.get("causa_externa"), dict) else {}
            ce_actual.update(payload["causa_externa"])
            reg["causa_externa"] = ce_actual

        sesion["registros"][idx] = reg
        sesion["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(sesion["registros"])
        _guardar_sesion(sesion)
        return {
            "patient": sesion["registros"][idx],
            "registros": sesion["registros"],
        }


@app.post("/api/patients/{patient_id}/audit")
async def api_audit_patient(patient_id: str, req: AuditRequest):
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        _, reg = _buscar_registro(sesion, patient_id)
        copia_reg = dict(reg)

    auditoria = await ollama_service.auditar_expediente_ollama(copia_reg, modelo=req.model)

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, patient_id)
        reg["auditoria_ia"] = auditoria
        sesion["registros"][idx] = reg
        _guardar_sesion(sesion)
        return {"auditoria": auditoria, "patient": reg}


@app.post("/api/session/audit-all")
async def api_audit_all(req: AuditRequest):
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        ids = [r["id"] for r in sesion.get("registros", [])]
        copias = {r["id"]: dict(r) for r in sesion.get("registros", [])}

    if not ids:
        raise HTTPException(status_code=400, detail="No hay expedientes cargados para auditar.")

    estado_ollama = await ollama_service.obtener_estado_ollama()
    if not estado_ollama["conectado"]:
        raise HTTPException(
            status_code=503,
            detail="Ollama local no responde en http://localhost:11434.",
        )

    auditados = 0
    errores = 0
    for pid in ids:
        aud = await ollama_service.auditar_expediente_ollama(copias[pid], modelo=req.model)
        if aud.get("ok"):
            auditados += 1
        else:
            errores += 1
        async with _SESSION_LOCK:
            sesion = _cargar_sesion()
            try:
                idx, reg = _buscar_registro(sesion, pid)
                reg["auditoria_ia"] = aud
                sesion["registros"][idx] = reg
                _guardar_sesion(sesion)
            except HTTPException:
                pass

    async with _SESSION_LOCK:
        sesion_final = _cargar_sesion()
    return {
        "total": len(ids),
        "auditados": auditados,
        "errores": errores,
        "registros": sesion_final.get("registros", []),
    }


async def _ejecutar_llenado_edge(patient_id: str, req: FillRequest) -> dict[str, Any]:
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        _, reg = _buscar_registro(sesion, patient_id)
        copia_reg = dict(reg)

    if not copia_reg.get("folio") or len(str(copia_reg["folio"])) != 8:
        raise HTTPException(
            status_code=400,
            detail="El folio de Estadística debe tener exactamente 8 dígitos antes de llenar en Edge.",
        )

    try:
        resultado = await asyncio.to_thread(
            llenar_sinba.llenar_expediente_en_edge,
            copia_reg,
            llenar_sinba.CDP_URL,
            req.forzar_profesional,
            req.incluir_paciente,
            req.reanudar_desde_paciente,
            True,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, patient_id)
        if resultado.get("pausado_en_paciente"):
            reg["estado"] = "Requiere revisión manual"
            reg["_estado_manual"] = False
            reg["pausado_en_paciente"] = True
            reg["motivo_pausa_paciente"] = resultado.get("motivo_pausa", "")
            reg["campos_faltantes_paciente"] = resultado.get("campos_faltantes", [])
            reg["ultimo_llenado"] = resultado
        else:
            reg["estado"] = "Llenado"
            reg["_estado_manual"] = False
            reg["pausado_en_paciente"] = False
            reg["motivo_pausa_paciente"] = ""
            reg["campos_faltantes_paciente"] = []
            reg["ultimo_llenado"] = resultado
        sesion["registros"][idx] = reg
        _guardar_sesion(sesion)
        return {
            "ok": bool(resultado.get("ok")),
            "pausado_en_paciente": bool(resultado.get("pausado_en_paciente")),
            "resultado": resultado,
            "patient": reg,
            "registros": sesion["registros"],
        }


@app.post("/api/patients/{patient_id}/fill")
async def api_fill_patient(patient_id: str, req: FillRequest):
    return await _ejecutar_llenado_edge(patient_id, req)


@app.post("/api/patients/{patient_id}/resume")
async def api_resume_patient(patient_id: str, req: FillRequest):
    req_reanudar = FillRequest(
        forzar_profesional=req.forzar_profesional,
        incluir_paciente=True,
        reanudar_desde_paciente=True,
    )
    return await _ejecutar_llenado_edge(patient_id, req_reanudar)


@app.post("/api/ollama/chat")
async def api_ollama_chat(req: ChatRequest):
    registro_activo = None
    if req.patient_id:
        async with _SESSION_LOCK:
            sesion = _cargar_sesion()
            for r in sesion.get("registros", []):
                if r.get("id") == req.patient_id:
                    registro_activo = dict(r)
                    break

    mensajes = [{"role": m.role, "content": m.content} for m in req.messages]
    res = await ollama_service.chat_con_ollama(
        mensajes=mensajes,
        registro_activo=registro_activo,
        modelo=req.model,
    )
    return res


if __name__ == "__main__":
    import uvicorn

    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    port = int(os.environ.get("SINBA_PORT", "8000"))
    print(f"\n  SINBA Urgencias · Captura PDF activo en: http://127.0.0.1:{port}\n", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=port, reload=False)
