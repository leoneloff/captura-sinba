# -*- coding: utf-8 -*-
# Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
# Sistema de Asistencia para Captura SINBA — Uso administrativo interno autorizado.
# Prohibida su reproducción, redistribución o apropiación no autorizada.

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import ctypes
from datetime import datetime
import io
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
from typing import Annotated, Any, Literal
from urllib.parse import quote, urlparse
import zipfile

import aiohttp
from fastapi import Body, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
import pymupdf
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

import folio_db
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
    "historial_folios.db",
    "historial_folios_beta.db",
    ".env",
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

# Banderas de características de producción
FEATURE_MULTI_PESTANA = False

# Límites de seguridad y validación
MAX_FOLIO = 9999
MAX_PDF_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_ZIP_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_ZIP_UNCOMPRESSED_BYTES = 100 * 1024 * 1024  # 100 MB (anti zip-bomb)
MAX_ZIP_FILES = 500
MAX_ARCHIVOS_CARPETA_URGENCIAS = 200
MAX_PAGINAS_CARPETA_URGENCIAS = 400
NOMBRE_CARPETA_URGENCIAS = "PDF_Hojas_Urgencias"
PDF_MAGIC = b"%PDF-"

# Timeouts acotados para estabilidad Edge CDP
CDP_STATUS_TIMEOUT = 4.0
CDP_LAUNCH_TIMEOUT = 10.0
CDP_FILL_TIMEOUT = 90.0
CDP_SHUTDOWN_TIMEOUT = 6.0

PATIENT_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,64}$")
SAFE_UPDATE_SEGMENT_RE = re.compile(r"^[\w\-. ]+$")
SAFE_PDF_NAME_RE = re.compile(r"^[\w\-. ()áéíóúÁÉÍÓÚñÑüÜ]+$")
ESTADOS_PERMITIDOS = {"Pendiente", "Requiere revisión manual", "Listo", "Llenado"}
DOMICILIO_KEYS = {
    "entidad",
    "municipio",
    "localidad",
    "codigo_postal",
    "nombre_vialidad",
    "numero_exterior",
    "nombre_asentamiento",
    "telefono",
}
CAUSA_EXTERNA_KEYS = {"aplica", "codigo_cie", "descripcion", "folio_lesion"}

BLOCKED_NETWORKS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fc00::/7"),
)

_SESSION_LOCK = asyncio.Lock()
_SHUTDOWN_LOCK = asyncio.Lock()
_shutdown_in_progress = False
_server_ref: Any = None
_exit_code_override: int | None = None


def _leer_version_local() -> dict[str, Any]:
    default = {"version": "1.3.0", "canal": "estable", "fecha": "", "notas": ""}
    if not VERSION_PATH.exists():
        return default
    try:
        data = json.loads(VERSION_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            ver = str(data.get("version") or "1.3.0").strip()
            canal_raw = str(data.get("canal") or "").strip().lower()
            canal = canal_raw if canal_raw in ("beta", "estable") else ("beta" if "beta" in ver.lower() else "estable")
            return {
                "version": ver,
                "canal": canal,
                "fecha": str(data.get("fecha") or "").strip(),
                "notas": str(data.get("notas") or "").strip(),
            }
    except Exception:
        pass
    return default


def _obtener_escritorio_usuario() -> Path:
    """Resuelve la carpeta Escritorio real del usuario en Windows (compatible con OneDrive)."""
    if sys.platform == "win32":
        try:
            buf = ctypes.create_unicode_buffer(260)
            # CSIDL_DESKTOPDIRECTORY = 0x0010
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
                ruta_win = Path(buf.value)
                if ruta_win.exists():
                    return ruta_win
        except Exception:
            pass
    for candidato in (Path.home() / "Desktop", Path.home() / "Escritorio"):
        if candidato.exists():
            return candidato
    return Path.home() / "Desktop"


def _obtener_carpeta_urgencias(crear: bool = True) -> Path:
    """Devuelve Escritorio\\PDF_Hojas_Urgencias (o SINBA_URGENCIAS_DIR en pruebas) y la crea si falta."""
    override = (os.environ.get("SINBA_URGENCIAS_DIR") or "").strip()
    ruta = Path(override).resolve() if override else (_obtener_escritorio_usuario() / NOMBRE_CARPETA_URGENCIAS)
    if crear:
        ruta.mkdir(parents=True, exist_ok=True)
    return ruta


@asynccontextmanager
async def _lifespan(_app: FastAPI):
    # Inicializar base SQLite operativa local (WAL, aislada por canal) y carpeta opcional de Urgencias
    await asyncio.to_thread(folio_db.get_db)
    try:
        await asyncio.to_thread(_obtener_carpeta_urgencias, True)
    except Exception:
        pass
    yield
    # Asegurar persistencia limpia de buffers al terminar el ciclo de vida
    try:
        if sys.stdout and not sys.stdout.closed:
            sys.stdout.flush()
        if sys.stderr and not sys.stderr.closed:
            sys.stderr.flush()
    except Exception:
        pass


app = FastAPI(
    title="Sistema de Asistencia para Captura SINBA",
    version=_leer_version_local()["version"],
    lifespan=_lifespan,
)


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        resp: Response = await call_next(request)
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "connect-src 'self'; "
            "font-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "object-src 'none'"
        )
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store, max-age=0, must-revalidate"
            resp.headers["Pragma"] = "no-cache"
        return resp


app.add_middleware(SecurityHeadersMiddleware)

STATIC_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ---------------------------------------------------------------------------
# Utilidades de sanitización y validación estricta
# ---------------------------------------------------------------------------


def _sanitizar_texto(valor: Any, max_len: int = 300) -> str:
    texto = str(valor if valor is not None else "")
    limpio = "".join(ch for ch in texto if ch >= " " or ch == "\t").strip()
    return limpio[:max_len]


def _validar_mes_folio_estricto(raw: Any, permitir_vacio: bool = True) -> str:
    texto = str(raw if raw is not None else "").strip()
    if not texto:
        if permitir_vacio:
            return ""
        raise HTTPException(status_code=400, detail="El mes de folio (MM) es obligatorio (01 a 12).")
    if not re.fullmatch(r"\d{1,2}", texto):
        raise HTTPException(
            status_code=400,
            detail="El mes de folio (MM) debe ser numérico entre 01 y 12.",
        )
    num = int(texto)
    if not (1 <= num <= 12):
        raise HTTPException(
            status_code=400,
            detail="El mes de folio (MM) debe estar entre 01 y 12.",
        )
    return f"{num:02d}"


def _validar_anio_folio_estricto(raw: Any, permitir_vacio: bool = True) -> str:
    texto = str(raw if raw is not None else "").strip()
    if not texto:
        if permitir_vacio:
            return ""
        raise HTTPException(
            status_code=400,
            detail="El año de folio (AA) es obligatorio (2 dígitos, ej. 26).",
        )
    if re.fullmatch(r"\d{2}", texto):
        return texto
    if re.fullmatch(r"20\d{2}", texto):
        return texto[-2:]
    raise HTTPException(
        status_code=400,
        detail="El año de folio (AA) debe ser un valor numérico de 2 dígitos (ej. 26) o 4 dígitos (ej. 2026).",
    )


def _validar_folio_inicial_estricto(raw: Any, obligatorio: bool = True) -> int | None:
    texto = str(raw if raw is not None else "").strip()
    if not texto:
        if obligatorio:
            raise HTTPException(
                status_code=400,
                detail="Debe capturar el folio consecutivo inicial de Estadística (entero entre 1 y 9999) antes de procesar el PDF.",
            )
        return None
    if not re.fullmatch(r"\d{1,4}", texto):
        raise HTTPException(
            status_code=400,
            detail=f"El folio consecutivo inicial debe ser un número entero entre 1 y {MAX_FOLIO}.",
        )
    valor = int(texto)
    if not (1 <= valor <= MAX_FOLIO):
        raise HTTPException(
            status_code=400,
            detail=f"El folio consecutivo inicial debe estar entre 1 y {MAX_FOLIO}.",
        )
    return valor


def _validar_patient_id(patient_id: str) -> str:
    limpio = (patient_id or "").strip()
    if not PATIENT_ID_RE.fullmatch(limpio):
        raise HTTPException(status_code=400, detail="Identificador de expediente inválido.")
    return limpio


def _validar_nombre_archivo_pdf_subido(nombre: str) -> str:
    limpio = Path((nombre or "").replace("\\", "/")).name.strip()
    if (
        not limpio
        or "\x00" in limpio
        or limpio.startswith(".")
        or not limpio.lower().endswith(".pdf")
        or len(limpio) > 220
    ):
        raise HTTPException(status_code=400, detail="Nombre de archivo PDF inválido. Solo se permiten archivos .pdf.")
    return _sanitizar_texto(limpio, max_len=220)


def _validar_y_leer_pdf_local(local_filename: str) -> tuple[bytes, str]:
    raw = (local_filename or "").strip()
    if (
        not raw
        or "/" in raw
        or "\\" in raw
        or ".." in raw
        or ":" in raw
        or "\x00" in raw
        or raw.startswith(".")
        or len(raw) > 220
        or not SAFE_PDF_NAME_RE.fullmatch(raw)
        or not raw.lower().endswith(".pdf")
    ):
        raise HTTPException(status_code=400, detail="Nombre de archivo PDF local inválido.")

    candidato_raw = BASE_DIR / raw
    if candidato_raw.is_symlink():
        raise HTTPException(status_code=400, detail="No se permiten enlaces simbólicos como origen de PDF.")

    candidato = candidato_raw.resolve()
    if candidato.parent != BASE_DIR or not candidato.is_file() or candidato.suffix.lower() != ".pdf":
        raise HTTPException(status_code=404, detail=f"No se encontró el archivo PDF local '{raw}'.")

    size = candidato.stat().st_size
    if size <= 0:
        raise HTTPException(status_code=400, detail="El archivo PDF local está vacío.")
    if size > MAX_PDF_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"El archivo PDF local excede el tamaño máximo permitido ({MAX_PDF_BYTES // (1024 * 1024)} MB).",
        )

    contenido = candidato.read_bytes()
    if not contenido.startswith(PDF_MAGIC):
        raise HTTPException(
            status_code=400,
            detail="El archivo local no cuenta con firma binaria PDF válida (%PDF-).",
        )
    return contenido, candidato.name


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
                "tiene_curp_valida" not in r
                or "mujer_edad_fertil" not in r
                or "mes_folio" not in r
                or "anio_folio" not in r
                or "diagnosticos" not in r
                or "es_paciente_desconocido" not in r
                for r in regs
            ):
                data["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(regs)
            return data
    except Exception:
        pass
    return _sesion_vacia()


def _guardar_sesion_atomico(sesion: dict[str, Any]) -> None:
    payload = json.dumps(sesion, indent=2, ensure_ascii=False).encode("utf-8")
    fd, tmp_name = tempfile.mkstemp(dir=str(BASE_DIR), prefix=".sesion_", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f_tmp:
            f_tmp.write(payload)
            f_tmp.flush()
            try:
                os.fsync(f_tmp.fileno())
            except OSError:
                pass
        os.replace(tmp_name, SESION_PATH)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _guardar_sesion(sesion: dict[str, Any]) -> None:
    _guardar_sesion_atomico(sesion)


def _listar_pdfs_locales() -> list[dict[str, Any]]:
    pdfs = []
    for p in sorted(BASE_DIR.glob("*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True):
        if p.is_symlink() or not p.is_file():
            continue
        pdfs.append(
            {
                "nombre": p.name,
                "tamano_kb": round(p.stat().st_size / 1024, 1),
            }
        )
    return pdfs


def _buscar_registro(sesion: dict[str, Any], patient_id: str) -> tuple[int, dict[str, Any]]:
    pid = _validar_patient_id(patient_id)
    for idx, reg in enumerate(sesion.get("registros", [])):
        if reg.get("id") == pid:
            return idx, reg
    raise HTTPException(status_code=404, detail=f"No se encontró el expediente '{pid}'.")


# ---------------------------------------------------------------------------
# Modelos Pydantic estrictos
# ---------------------------------------------------------------------------


class ResequenceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    folio_inicial: Annotated[int | None, Field(ge=1, le=MAX_FOLIO)] = None
    desde_indice: Annotated[int, Field(ge=0, le=10000)] = 0
    mes_folio: Annotated[str | None, Field(max_length=4)] = None
    anio_folio: Annotated[str | None, Field(max_length=4)] = None
    incluir_llenados: bool = False


class ShutdownRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cerrar_edge: bool = True
    detener_servidor: bool = True
    vaciar_carpeta_urgencias: bool = False


class ClearSessionQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    vaciar_carpeta_urgencias: bool = False


class LeerCarpetaUrgenciasRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    folio_inicial: Annotated[int, Field(ge=1, le=MAX_FOLIO)]
    mes_folio: Annotated[str | None, Field(default=None, max_length=4)] = None
    anio_folio: Annotated[str | None, Field(default=None, max_length=4)] = None
    modo_duplicados: Literal["omitir", "marcar"] = "omitir"


class VaciarCarpetaUrgenciasRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmar: bool = True


class PerfilNNRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    activar: bool = True
    confirmar_campos: Annotated[list[Annotated[str, Field(max_length=64)]] | None, Field(default=None, max_length=40)] = None


class NuevoPacienteNNRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mes_folio: Annotated[str | None, Field(default=None, max_length=4)] = None
    anio_folio: Annotated[str | None, Field(default=None, max_length=4)] = None
    consecutivo: Annotated[int | None, Field(default=None, ge=1, le=MAX_FOLIO)] = None


class DiagnosticoItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    codigo: Annotated[str, Field(min_length=1, max_length=16)]
    descripcion: Annotated[str, Field(default="", max_length=350)] = ""
    principal: bool = False


class AuditRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model: Annotated[str | None, Field(max_length=120)] = None


class FillRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    forzar_profesional: bool = False
    incluir_paciente: bool = True
    reanudar_desde_paciente: bool = False
    target_id: Annotated[str | None, Field(default=None, max_length=128, pattern=r"^[A-Za-z0-9_-]{4,128}$")] = None


class CapturarRequest(FillRequest):
    model_config = ConfigDict(extra="forbid")

    patient_id: Annotated[str, Field(min_length=3, max_length=64)]


class ChatMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Annotated[str, Field(pattern=r"^(user|assistant|system)$")]
    content: Annotated[str, Field(min_length=1, max_length=4000)]


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    messages: Annotated[list[ChatMessage], Field(min_length=1, max_length=30)]
    patient_id: Annotated[str | None, Field(max_length=64)] = None
    model: Annotated[str | None, Field(max_length=120)] = None


class FolioVerificarQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mes: Annotated[str, Field(pattern=r"^\d{1,2}$")]
    anio: Annotated[str, Field(pattern=r"^(\d{2}|20\d{2})$")]
    consecutivo: Annotated[int, Field(ge=1, le=MAX_FOLIO)]
    registrar_alerta: bool = False


class FolioRegistrarRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mes: Annotated[str, Field(pattern=r"^\d{1,2}$")]
    anio: Annotated[str, Field(pattern=r"^(\d{2}|20\d{2})$")]
    consecutivo: Annotated[int, Field(ge=1, le=MAX_FOLIO)]
    estado: Literal["PRELLENADO", "CONFIRMADO", "OMITIDO"] = "PRELLENADO"
    hash_pdf: Annotated[str, Field(default="", max_length=16, pattern=r"^[a-fA-F0-9]{0,16}$")]
    pestana_edge: Annotated[str, Field(default="", max_length=80)]
    patient_id: Annotated[str | None, Field(default=None, max_length=64)]
    detalle_operativo: Annotated[str, Field(default="", max_length=160)]


class BitacoraQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    limite: Annotated[int, Field(default=50, ge=1, le=200)]


class PatientPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    consecutivo: Annotated[int | str | None, Field()] = None
    mes_folio: Annotated[str | None, Field(max_length=4)] = None
    anio_folio: Annotated[str | None, Field(max_length=4)] = None
    paciente: Annotated[str | None, Field(max_length=200)] = None
    curp_paciente: Annotated[str | None, Field(max_length=24)] = None
    fecha_nacimiento: Annotated[str | None, Field(max_length=20)] = None
    entidad_nacimiento: Annotated[str | None, Field(max_length=100)] = None
    edad: Annotated[str | None, Field(max_length=30)] = None
    sexo: Annotated[str | None, Field(max_length=50)] = None
    derechohabiencia: Annotated[str | None, Field(max_length=80)] = None
    lgbt: Annotated[str | None, Field(max_length=50)] = None
    medico: Annotated[str | None, Field(max_length=200)] = None
    curp_medico: Annotated[str | None, Field(max_length=24)] = None
    fecha_ingreso: Annotated[str | None, Field(max_length=20)] = None
    hora_ingreso: Annotated[str | None, Field(max_length=12)] = None
    fecha_alta: Annotated[str | None, Field(max_length=20)] = None
    hora_alta: Annotated[str | None, Field(max_length=12)] = None
    tipo_urgencia: Annotated[str | None, Field(max_length=100)] = None
    motivo_atencion: Annotated[str | None, Field(max_length=120)] = None
    tipo_cama: Annotated[str | None, Field(max_length=100)] = None
    mujer_edad_fertil: Annotated[str | None, Field(max_length=120)] = None
    semanas_gestacion: Annotated[str | int | None, Field()] = None
    traslado_transitorio: Annotated[str | None, Field(max_length=50)] = None
    atencion_prehospitalaria: Annotated[str | None, Field(max_length=50)] = None
    alta_por: Annotated[str | None, Field(max_length=100)] = None
    indigena: Annotated[str | None, Field(max_length=50)] = None
    afromexicano: Annotated[str | None, Field(max_length=50)] = None
    cie10: Annotated[str | None, Field(max_length=16)] = None
    descripcion_cie: Annotated[str | None, Field(max_length=350)] = None
    diagnosticos: Annotated[list[DiagnosticoItem] | None, Field(default=None, max_length=5)] = None
    es_paciente_desconocido: bool | None = None
    campos_pendientes_confirmar: Annotated[list[Annotated[str, Field(max_length=64)]] | None, Field(default=None, max_length=40)] = None
    causa_externa_pdf: Annotated[str | None, Field(max_length=300)] = None
    hoja_violencia_lesion: Annotated[str | None, Field(max_length=10)] = None
    estado: Annotated[str | None, Field(max_length=40)] = None
    domicilio: dict[str, Any] | None = None
    causa_externa: dict[str, Any] | None = None

    @field_validator("domicilio")
    @classmethod
    def _validar_domicilio(cls, v: dict[str, Any] | None) -> dict[str, str] | None:
        if v is None:
            return None
        limpio: dict[str, str] = {}
        for k, val in v.items():
            if k in DOMICILIO_KEYS:
                limpio[k] = _sanitizar_texto(val, max_len=200)
        return limpio

    @field_validator("causa_externa")
    @classmethod
    def _validar_causa_externa(cls, v: dict[str, Any] | None) -> dict[str, Any] | None:
        if v is None:
            return None
        limpio: dict[str, Any] = {}
        for k, val in v.items():
            if k not in CAUSA_EXTERNA_KEYS:
                continue
            if k == "aplica":
                limpio[k] = bool(val)
            else:
                limpio[k] = _sanitizar_texto(val, max_len=200)
        return limpio


# ---------------------------------------------------------------------------
# Helpers de estabilidad Edge CDP
# ---------------------------------------------------------------------------


async def _run_cdp_with_timeout(func, *args, timeout_sec: float = CDP_FILL_TIMEOUT, **kwargs):
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(func, *args, **kwargs),
            timeout=timeout_sec,
        )
    except TimeoutError as exc:
        raise HTTPException(
            status_code=504,
            detail="Tiempo de espera agotado al comunicarse con Microsoft Edge (puerto CDP 9222).",
        ) from exc


# ---------------------------------------------------------------------------
# Endpoints principales
# ---------------------------------------------------------------------------


_STATIC_ASSET_URL_RE = re.compile(
    r"(/static/(?:styles\.css|app\.js|theme-init\.js|icons\.svg))(?:\?v=[^\"'#\s>]+)?"
)


@app.get("/")
async def root():
    index_path = STATIC_DIR / "index.html"
    ver_tag = quote(_leer_version_local()["version"], safe=".-_")
    html = index_path.read_text(encoding="utf-8")
    html = _STATIC_ASSET_URL_RE.sub(rf"\1?v={ver_tag}", html)
    return HTMLResponse(
        content=html,
        headers={
            "Cache-Control": "no-store, no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


async def _adjuntar_estados_folios_db(sesion: dict[str, Any]) -> dict[str, Any]:
    """Enriquece la respuesta de sesión con estados operativos SQLite sin PII."""
    respuesta = dict(sesion)
    folios = [str(r.get("folio") or "").strip() for r in sesion.get("registros", []) if r.get("folio")]
    estados = await asyncio.to_thread(folio_db.obtener_estados_folios, folios)
    respuesta["estados_folios_db"] = estados
    return respuesta


@app.get("/api/status")
async def api_status():
    async def _check_edge_seguro() -> dict[str, Any]:
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(llenar_sinba.verificar_edge_cdp),
                timeout=CDP_STATUS_TIMEOUT,
            )
        except TimeoutError:
            return {
                "conectado": False,
                "sinba_abierto": False,
                "url_sinba": "",
                "titulo_sinba": "",
                "total_pestanas": 0,
                "error": "Tiempo de espera agotado al consultar Microsoft Edge CDP.",
            }
        except Exception as exc:
            return {
                "conectado": False,
                "sinba_abierto": False,
                "url_sinba": "",
                "titulo_sinba": "",
                "total_pestanas": 0,
                "error": str(exc),
            }

    edge, ollama, db, urg_info = await asyncio.gather(
        _check_edge_seguro(),
        ollama_service.obtener_estado_ollama(),
        asyncio.to_thread(folio_db.get_db),
        asyncio.to_thread(_inspeccionar_carpeta_urgencias),
    )
    return {
        "edge": edge,
        "ollama": ollama,
        "catalogos": pdf_parser.CATALOGOS,
        "pdfs_locales": _listar_pdfs_locales(),
        "carpeta_urgencias": {
            "ruta": urg_info["ruta"],
            "existe": urg_info["existe"],
            "total_archivos": urg_info["total_archivos"],
            "total_registrados_db": urg_info["total_registrados_db"],
        },
        "captura_en_curso": llenar_sinba.hay_capturas_activas(),
        "capturas_activas": llenar_sinba.cantidad_capturas_activas(),
        "pestanas_sinba": edge.get("pestanas_sinba", []) if FEATURE_MULTI_PESTANA else [],
        "features": {
            "multi_pestana": FEATURE_MULTI_PESTANA,
        },
        "version_info": _leer_version_local(),
        "folio_db": {
            "canal": db.canal,
            "db_archivo": db.db_path.name,
        },
    }


@app.get("/api/edge/pestanas")
async def api_edge_pestanas():
    try:
        return await asyncio.wait_for(
            asyncio.to_thread(llenar_sinba.listar_pestanas_sinba, llenar_sinba.CDP_URL),
            timeout=CDP_STATUS_TIMEOUT,
        )
    except TimeoutError:
        return {
            "conectado": False,
            "pestanas": [],
            "total_sinba": 0,
            "total_pestanas": 0,
            "capturas_activas": llenar_sinba.cantidad_capturas_activas(),
            "max_paralelas": llenar_sinba.MAX_CAPTURAS_PARALELAS,
            "error": "Tiempo de espera agotado al listar pestañas de Microsoft Edge CDP.",
        }
    except Exception as exc:
        return {
            "conectado": False,
            "pestanas": [],
            "total_sinba": 0,
            "total_pestanas": 0,
            "capturas_activas": llenar_sinba.cantidad_capturas_activas(),
            "max_paralelas": llenar_sinba.MAX_CAPTURAS_PARALELAS,
            "error": str(exc),
        }


@app.post("/api/edge/launch")
async def api_edge_launch():
    res = await _run_cdp_with_timeout(
        llenar_sinba.abrir_edge_depuracion,
        timeout_sec=CDP_LAUNCH_TIMEOUT,
    )
    if not res.get("ok"):
        raise HTTPException(status_code=500, detail=res.get("mensaje", "No se pudo iniciar Microsoft Edge."))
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


# ---------------------------------------------------------------------------
# Actualizaciones del sistema (protegidas contra Zip Slip, Zip Bomb y SSRF)
# ---------------------------------------------------------------------------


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
    try:
        parsed = urlparse(limpia)
        if not parsed.hostname:
            return False
        if parsed.port and parsed.port not in (80, 443):
            return False
    except Exception:
        return False
    return True


def _ip_es_bloqueada(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local or ip_obj.is_multicast or ip_obj.is_reserved:
        return True
    return any(ip_obj in net for net in BLOCKED_NETWORKS)


def _validar_url_externa_sin_ssrf(url: str) -> tuple[bool, str]:
    if not _es_url_configurada(url):
        return False, "URL de actualización no configurada o con esquema/puerto no permitido."
    parsed = urlparse(url.strip())
    host = (parsed.hostname or "").strip()
    try:
        ip_directa = ipaddress.ip_address(host)
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            return False, f"Sin resolución DNS ({exc})"
        if not infos:
            return False, "No se pudo resolver el servidor remoto."
        for _, _, _, _, sockaddr in infos:
            ip_res = ipaddress.ip_address(sockaddr[0])
            if _ip_es_bloqueada(ip_res):
                return False, "Dirección de red interna o reservada bloqueada por política de seguridad."
        return True, ""
    else:
        if _ip_es_bloqueada(ip_directa):
            return False, "Dirección IP local o privada bloqueada por política de seguridad."
        return True, ""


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


def _es_symlink_zip(info: zipfile.ZipInfo) -> bool:
    return ((info.external_attr >> 16) & 0o170000) == 0o120000


def _extraer_ruta_relativa_permitida(member_name: str, prefijo_comun: str) -> Path | None:
    rel = (member_name or "").replace("\\", "/")
    if "\x00" in rel or "%" in rel:
        return None
    if prefijo_comun and rel.startswith(prefijo_comun):
        rel = rel[len(prefijo_comun):]
    if os.path.isabs(rel) or rel.startswith(("/", "\\")):
        return None
    rel = rel.lstrip("/")
    if not rel or rel.endswith("/"):
        return None

    partes = [p for p in rel.split("/") if p]
    if not partes:
        return None
    for p in partes:
        if p in ("..", ".") or p.startswith(".") or ":" in p or len(p) > 255 or not SAFE_UPDATE_SEGMENT_RE.fullmatch(p):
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

    if primera_lower == "static" and len(partes) == 2:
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
    if len(zip_bytes) > MAX_ZIP_BYTES:
        raise ValueError(f"El paquete de actualización excede el límite de {MAX_ZIP_BYTES // (1024 * 1024)} MB.")

    version_anterior = _leer_version_local()["version"]
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as exc:
        raise ValueError("El archivo recibido no es un paquete .zip válido.") from exc

    with zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_FILES:
            raise ValueError(f"El paquete .zip excede el máximo de {MAX_ZIP_FILES} entradas permitidas.")

        nombres = [i.filename.replace("\\", "/") for i in infos if not i.is_dir()]
        if not nombres:
            raise ValueError("El archivo .zip está vacío.")

        primeros_segmentos = {n.split("/", 1)[0] for n in nombres if "/" in n}
        todos_con_barra = all("/" in n for n in nombres)
        prefijo_comun = (
            f"{next(iter(primeros_segmentos))}/"
            if (todos_con_barra and len(primeros_segmentos) == 1)
            else ""
        )

        candidatos: list[tuple[zipfile.ZipInfo, Path]] = []
        total_uncompressed = 0
        for info in infos:
            if info.is_dir() or _es_symlink_zip(info):
                continue
            rel_path = _extraer_ruta_relativa_permitida(info.filename, prefijo_comun)
            if rel_path is None:
                continue
            total_uncompressed += max(0, int(info.file_size))
            if total_uncompressed > MAX_ZIP_UNCOMPRESSED_BYTES:
                raise ValueError("El paquete .zip excede el tamaño descomprimido máximo permitido.")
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
                    f_tmp.flush()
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


def _activar_watchdog_salida(exit_code: int, timeout_sec: float = 6.5) -> None:
    """Respaldo acotado en caso de que el bucle HTTP quede bloqueado tras should_exit."""
    def _watch() -> None:
        threading.Event().wait(timeout_sec)
        os._exit(exit_code)

    threading.Thread(target=_watch, daemon=True).start()


async def _solicitar_salida_servidor_limpia(
    exit_code: int,
    cerrar_edge: bool = True,
) -> None:
    global _exit_code_override
    # Esperar brevemente si hay capturas Edge activas en alguna pestaña (máx. 2.5s)
    for _ in range(10):
        if not llenar_sinba.hay_capturas_activas():
            break
        await asyncio.sleep(0.25)

    if cerrar_edge:
        try:
            await asyncio.wait_for(
                asyncio.to_thread(llenar_sinba.cerrar_edge_sinba),
                timeout=CDP_SHUTDOWN_TIMEOUT,
            )
        except Exception:
            pass

    # Persistir estado limpio antes de terminar
    try:
        async with _SESSION_LOCK:
            if SESION_PATH.exists():
                _guardar_sesion_atomico(_cargar_sesion())
    except Exception:
        pass

    _exit_code_override = exit_code
    if _server_ref is not None:
        _server_ref.should_exit = True
        _activar_watchdog_salida(exit_code, timeout_sec=6.0)
    else:
        os._exit(exit_code)


async def _programar_reinicio_servidor(delay_sec: float = 0.8) -> None:
    await asyncio.sleep(delay_sec)
    if os.environ.get("SINBA_SUPERVISOR") == "1":
        await _solicitar_salida_servidor_limpia(RESTART_EXIT_CODE, cerrar_edge=False)
        return

    # Reinicio autónomo si no fue lanzado bajo el lanzador supervisado
    helper_code = (
        "import subprocess, sys, time; "
        "time.sleep(1.5); "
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
    await _solicitar_salida_servidor_limpia(0, cerrar_edge=False)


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
        "canal": local_info.get("canal", "estable"),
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

    es_segura, motivo_ssrf = await asyncio.to_thread(_validar_url_externa_sin_ssrf, version_url)
    if not es_segura:
        respuesta["estado_check"] = "sin_conexion"
        respuesta["error_check"] = motivo_ssrf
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
        if remoto.get("zip_url") and _es_url_configurada(str(remoto["zip_url"])):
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
        nombre_zip = Path(file.filename.replace("\\", "/")).name
        if not nombre_zip.lower().endswith(".zip") or "\x00" in nombre_zip:
            raise HTTPException(status_code=400, detail="Solo se permiten paquetes de actualización en formato .zip.")
        zip_bytes = await file.read(MAX_ZIP_BYTES + 1)
        if not zip_bytes:
            raise HTTPException(status_code=400, detail="El archivo .zip cargado está vacío.")
        if len(zip_bytes) > MAX_ZIP_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"El paquete .zip excede el tamaño máximo permitido ({MAX_ZIP_BYTES // (1024 * 1024)} MB).",
            )
        origen = f"zip_manual ({nombre_zip})"
    else:
        cfg = _leer_config_actualizacion()
        url_descarga = (zip_url or str(cfg.get("zip_url") or "")).strip()
        es_segura, motivo = await asyncio.to_thread(_validar_url_externa_sin_ssrf, url_descarga)
        if not es_segura:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"URL de actualización no válida o bloqueada por seguridad ({motivo}). "
                    "Verifique config_actualizacion.json o utilice 'Cargar paquete .zip'."
                ),
            )
        try:
            timeout = aiohttp.ClientTimeout(total=25.0)
            async with aiohttp.ClientSession(timeout=timeout, trust_env=True) as session:
                async with session.get(url_descarga) as resp:
                    if resp.status != 200:
                        raise RuntimeError(f"HTTP {resp.status} al descargar el paquete.")
                    chunks: list[bytes] = []
                    total_leido = 0
                    async for chunk in resp.content.iter_chunked(65536):
                        total_leido += len(chunk)
                        if total_leido > MAX_ZIP_BYTES:
                            raise ValueError("El paquete remoto excede el límite máximo permitido (50 MB).")
                        chunks.append(chunk)
                    zip_bytes = b"".join(chunks)
        except ValueError as exc:
            raise HTTPException(status_code=413, detail=str(exc)) from exc
        except Exception as exc:
            raise HTTPException(
                status_code=502,
                detail=f"No se pudo descargar la actualización desde el repositorio remoto ({exc}). Puede utilizar 'Cargar paquete .zip'.",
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
            + ("Reiniciando servicio local..." if reiniciar else "Reinicio omitido.")
        ),
    }


async def _programar_apagado_completo(
    cerrar_edge: bool = True,
    detener_servidor: bool = True,
    delay_sec: float = 0.4,
) -> None:
    await asyncio.sleep(delay_sec)
    if detener_servidor:
        exit_code = SHUTDOWN_EXIT_CODE if os.environ.get("SINBA_SUPERVISOR") == "1" else 0
        await _solicitar_salida_servidor_limpia(exit_code, cerrar_edge=cerrar_edge)
    elif cerrar_edge:
        try:
            await asyncio.wait_for(
                asyncio.to_thread(llenar_sinba.cerrar_edge_sinba),
                timeout=CDP_SHUTDOWN_TIMEOUT,
            )
        except Exception:
            pass


@app.post("/api/system/shutdown")
async def api_system_shutdown(req: ShutdownRequest | None = Body(default=None)):
    global _shutdown_in_progress
    cfg = req or ShutdownRequest()
    carpeta_vaciada = None
    if cfg.vaciar_carpeta_urgencias:
        try:
            carpeta_vaciada = await asyncio.to_thread(_vaciar_carpeta_urgencias)
        except Exception as exc:
            carpeta_vaciada = {"ok": False, "eliminados": 0, "error": str(exc)}

    async with _SHUTDOWN_LOCK:
        if not _shutdown_in_progress:
            _shutdown_in_progress = True
            asyncio.create_task(
                _programar_apagado_completo(
                    cerrar_edge=cfg.cerrar_edge,
                    detener_servidor=cfg.detener_servidor,
                    delay_sec=0.4,
                )
            )
    return {
        "ok": True,
        "cerrando_edge": bool(cfg.cerrar_edge),
        "deteniendo_servidor": bool(cfg.detener_servidor),
        "carpeta_urgencias_vaciada": carpeta_vaciada,
        "mensaje": "Finalizando sesión: cerrando la ventana de SINBA en Microsoft Edge y deteniendo el servicio local.",
    }


# ---------------------------------------------------------------------------
# Historial local de folios (SQLite WAL) y bitácora técnica operativa sin PII
# ---------------------------------------------------------------------------


@app.get("/api/folios/verificar")
async def api_folios_verificar(request: Request):
    try:
        params = FolioVerificarQuery(**dict(request.query_params))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    mm = _validar_mes_folio_estricto(params.mes, permitir_vacio=False)
    aa = _validar_anio_folio_estricto(params.anio, permitir_vacio=False)
    try:
        return await asyncio.to_thread(
            folio_db.verificar_folio,
            mm,
            aa,
            params.consecutivo,
            params.registrar_alerta,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/folios/registrar")
async def api_folios_registrar(req: FolioRegistrarRequest):
    mm = _validar_mes_folio_estricto(req.mes, permitir_vacio=False)
    aa = _validar_anio_folio_estricto(req.anio, permitir_vacio=False)

    hash_pdf = req.hash_pdf
    pid_validado: str | None = None
    if req.patient_id:
        pid_validado = _validar_patient_id(req.patient_id)

    if not hash_pdf:
        async with _SESSION_LOCK:
            ses_actual = _cargar_sesion()
            if pid_validado:
                for r_act in ses_actual.get("registros", []):
                    if r_act.get("id") == pid_validado:
                        hash_pdf = str(r_act.get("hash_pdf") or "")[:16]
                        break
            if not hash_pdf:
                hash_pdf = str(ses_actual.get("hash_pdf") or "")[:16]

    try:
        res = await asyncio.to_thread(
            folio_db.registrar_folio,
            mm,
            aa,
            req.consecutivo,
            req.estado,
            hash_pdf,
            req.pestana_edge or "Consola Captura SINBA",
            req.detalle_operativo,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    estados_db: dict[str, Any] = {}
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        if pid_validado:
            for idx, reg in enumerate(sesion.get("registros", [])):
                if reg.get("id") == pid_validado:
                    reg["estado_folio_db"] = req.estado
                    sesion["registros"][idx] = reg
                    _guardar_sesion_atomico(sesion)
                    break
        folios_lote = [str(r.get("folio") or "").strip() for r in sesion.get("registros", []) if r.get("folio")]
    if folios_lote:
        estados_db = await asyncio.to_thread(folio_db.obtener_estados_folios, folios_lote)
    elif res.get("registro"):
        estados_db[res["registro"]["folio"]] = res["registro"]

    return {
        **res,
        "estados_folios_db": estados_db,
    }


@app.get("/api/bitacora")
async def api_bitacora(request: Request):
    try:
        params = BitacoraQuery(**dict(request.query_params))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    db = await asyncio.to_thread(folio_db.get_db)
    eventos = await asyncio.to_thread(db.obtener_bitacora_reciente, params.limite)
    return {
        "canal": db.canal,
        "db_archivo": db.db_path.name,
        "total": len(eventos),
        "eventos": eventos,
    }


@app.get("/api/session")
async def api_get_session():
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
    return await _adjuntar_estados_folios_db(sesion)


@app.delete("/api/session")
async def api_clear_session(request: Request):
    try:
        params = ClearSessionQuery(**dict(request.query_params))
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors()) from exc

    async with _SESSION_LOCK:
        actual = _cargar_sesion()
        vacio = _sesion_vacia(actual.get("mes_folio"), actual.get("anio_folio"))
        _guardar_sesion_atomico(vacio)

    carpeta_vaciada = None
    if params.vaciar_carpeta_urgencias:
        carpeta_vaciada = await asyncio.to_thread(_vaciar_carpeta_urgencias)

    resp = await _adjuntar_estados_folios_db(vacio)
    if carpeta_vaciada is not None:
        resp["carpeta_urgencias_vaciada"] = carpeta_vaciada
    return resp


# ---------------------------------------------------------------------------
# Carpeta local opcional de Urgencias (Escritorio\PDF_Hojas_Urgencias)
# ---------------------------------------------------------------------------


def _inspeccionar_carpeta_urgencias() -> dict[str, Any]:
    urg_dir = _obtener_carpeta_urgencias(crear=True)
    urg_resolved = urg_dir.resolve()
    archivos_raw: list[dict[str, Any]] = []
    hashes_consulta: list[str] = []

    candidatos = sorted(urg_dir.glob("*.pdf"), key=lambda x: x.name.lower())[:MAX_ARCHIVOS_CARPETA_URGENCIAS]
    for p in candidatos:
        if p.is_symlink() or not p.is_file():
            continue
        try:
            if p.resolve().parent != urg_resolved:
                continue
            st = p.stat()
            if st.st_size <= 0 or st.st_size > MAX_PDF_BYTES:
                continue
            contenido = p.read_bytes()
            if not contenido.startswith(PDF_MAGIC):
                continue
            h_archivo = folio_db.calcular_hash_pdf(contenido)
            hashes_consulta.append(h_archivo)
            archivos_raw.append(
                {
                    "nombre": p.name,
                    "tamano_kb": round(st.st_size / 1024, 1),
                    "hash_pdf": h_archivo,
                }
            )
        except Exception:
            continue

    coincidencias = folio_db.obtener_registros_por_hashes(hashes_consulta) if hashes_consulta else {}
    archivos_out: list[dict[str, Any]] = []
    total_registrados = 0
    for item in archivos_raw:
        match = coincidencias.get(item["hash_pdf"])
        ya_reg = match is not None
        if ya_reg:
            total_registrados += 1
        archivos_out.append(
            {
                **item,
                "ya_registrado_db": ya_reg,
                "folio_previo_db": match["folio"] if match else "",
                "estado_previo_db": match["estado"] if match else "",
            }
        )

    return {
        "ruta": str(urg_dir),
        "existe": urg_dir.exists(),
        "total_archivos": len(archivos_out),
        "total_registrados_db": total_registrados,
        "archivos": archivos_out,
    }


def _vaciar_carpeta_urgencias() -> dict[str, Any]:
    urg_dir = _obtener_carpeta_urgencias(crear=True)
    urg_resolved = urg_dir.resolve()
    eliminados = 0
    errores = 0
    for p in list(urg_dir.iterdir()):
        if p.is_symlink() or not p.is_file() or p.suffix.lower() != ".pdf":
            continue
        try:
            if p.resolve().parent != urg_resolved:
                continue
            p.unlink()
            eliminados += 1
        except OSError:
            errores += 1

    try:
        folio_db.registrar_evento_bitacora(
            "INFO",
            "CARPETA_URGENCIAS_VACIADA",
            "",
            f"Limpieza manual de carpeta PDF_Hojas_Urgencias: {eliminados} archivo(s) PDF eliminado(s), {errores} error(es).",
        )
    except Exception:
        pass

    return {
        "ok": errores == 0,
        "ruta": str(urg_dir),
        "eliminados": eliminados,
        "errores": errores,
    }


def _leer_carpeta_urgencias_sync(
    consec_inicial: int,
    mm_norm: str,
    aa_norm: str,
    modo_duplicados: str = "omitir",
) -> tuple[dict[str, Any], dict[str, Any]]:
    urg_dir = _obtener_carpeta_urgencias(crear=True)
    urg_resolved = urg_dir.resolve()

    archivos_pdf = [
        p
        for p in sorted(urg_dir.glob("*.pdf"), key=lambda x: x.name.lower())[:MAX_ARCHIVOS_CARPETA_URGENCIAS]
        if not p.is_symlink() and p.is_file() and p.resolve().parent == urg_resolved
    ]
    if not archivos_pdf:
        raise ValueError(
            f"No se encontraron archivos PDF en '{urg_dir}'. "
            "Coloque una o varias Hojas Diarias en esa carpeta e intente de nuevo."
        )

    archivos_validos: list[tuple[str, bytes, str, int]] = []
    archivos_invalidos: list[str] = []
    hashes_candidatos: list[str] = []
    total_paginas_acum = 0

    for ruta_pdf in archivos_pdf:
        try:
            st = ruta_pdf.stat()
            if st.st_size <= 0 or st.st_size > MAX_PDF_BYTES:
                archivos_invalidos.append(ruta_pdf.name)
                continue
            contenido = ruta_pdf.read_bytes()
            if not contenido.startswith(PDF_MAGIC):
                archivos_invalidos.append(ruta_pdf.name)
                continue
            doc_probe = pymupdf.open(stream=contenido, filetype="pdf")
            try:
                num_pags = len(doc_probe)
            finally:
                doc_probe.close()
            if num_pags <= 0:
                archivos_invalidos.append(ruta_pdf.name)
                continue
            if total_paginas_acum + num_pags > MAX_PAGINAS_CARPETA_URGENCIAS:
                raise ValueError(
                    f"La carpeta supera el límite operativo de {MAX_PAGINAS_CARPETA_URGENCIAS} páginas por lote."
                )
            total_paginas_acum += num_pags
            h_archivo = folio_db.calcular_hash_pdf(contenido)
            hashes_candidatos.append(h_archivo)
            if num_pags > 1:
                for p_idx in range(1, num_pags + 1):
                    hashes_candidatos.append(folio_db.calcular_hash_pagina_pdf(h_archivo, p_idx, num_pags))
            archivos_validos.append((ruta_pdf.name, contenido, h_archivo, num_pags))
        except ValueError:
            raise
        except Exception:
            archivos_invalidos.append(ruta_pdf.name)

    if not archivos_validos:
        raise ValueError(
            f"Ninguno de los archivos en '{urg_dir}' es un documento PDF válido (%PDF-)."
        )

    coincidencias_db = folio_db.obtener_registros_por_hashes(hashes_candidatos)

    registros: list[dict[str, Any]] = []
    consec_actual = int(consec_inicial)
    pagina_global = 0
    paginas_totales = 0
    paginas_omitidas_hash = 0
    paginas_marcadas_hash = 0
    omitidos_detalle: list[dict[str, Any]] = []

    for nombre_arch, contenido, h_archivo, num_pags in archivos_validos:
        doc = pymupdf.open(stream=contenido, filetype="pdf")
        try:
            for idx in range(len(doc)):
                paginas_totales += 1
                num_pag_archivo = idx + 1
                h_pagina = folio_db.calcular_hash_pagina_pdf(h_archivo, num_pag_archivo, num_pags)
                match_db = coincidencias_db.get(h_pagina) or coincidencias_db.get(h_archivo)

                if match_db is not None and modo_duplicados == "omitir":
                    paginas_omitidas_hash += 1
                    omitidos_detalle.append(
                        {
                            "pagina_en_archivo": num_pag_archivo,
                            "hash_pdf": h_pagina,
                            "folio_previo_db": match_db["folio"],
                            "estado_previo_db": match_db["estado"],
                        }
                    )
                    continue

                if consec_actual > MAX_FOLIO:
                    raise ValueError(
                        f"La secuencia de folios desde #{consec_inicial} excede el máximo permitido ({MAX_FOLIO})."
                    )

                pagina_global += 1
                reg = pdf_parser.extraer_pagina(doc[idx], pagina_global, consec_actual, nombre_arch)
                reg["pagina_en_archivo"] = num_pag_archivo
                reg["total_paginas_archivo"] = num_pags
                reg["hash_pdf"] = h_pagina
                reg["hash_pdf_archivo"] = h_archivo
                reg["origen_carpeta_urgencias"] = True
                if mm_norm:
                    reg["mes_folio"] = mm_norm
                if aa_norm:
                    reg["anio_folio"] = aa_norm

                if match_db is not None and modo_duplicados == "marcar":
                    paginas_marcadas_hash += 1
                    reg["ya_registrado_hash_db"] = True
                    reg["folio_previo_db"] = match_db["folio"]
                    reg["estado_previo_db"] = match_db["estado"]
                    reg["estado_folio_db"] = match_db["estado"]
                    reg["estado"] = "Llenado"
                    reg["_estado_manual"] = True

                registros.append(reg)
                consec_actual += 1
        finally:
            doc.close()

    registros_validados = pdf_parser.recalcular_duplicados_y_validar_lote(
        registros,
        mes_folio=mm_norm or None,
        anio_folio=aa_norm or None,
    )
    mm_sesion, aa_sesion = pdf_parser.resolver_mes_anio_folio(
        mm_norm or (registros_validados[0].get("mes_folio") if registros_validados else None),
        aa_norm or (registros_validados[0].get("anio_folio") if registros_validados else None),
    )

    if len(archivos_validos) == 1:
        etiqueta_origen = f"{archivos_validos[0][0]} (Carpeta Urgencias)"
    else:
        etiqueta_origen = f"Carpeta Urgencias ({len(archivos_validos)} PDFs · {paginas_totales} págs.)"

    sesion = {
        "archivo_pdf": etiqueta_origen,
        "consecutivo_inicial": consec_inicial,
        "mes_folio": mm_sesion,
        "anio_folio": aa_sesion,
        "total_paginas": len(registros_validados),
        "fecha_carga": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "hash_pdf": archivos_validos[0][2] if len(archivos_validos) == 1 else "",
        "origen_carpeta_urgencias": True,
        "ruta_carpeta_urgencias": str(urg_dir),
        "total_archivos_carpeta": len(archivos_validos),
        "paginas_omitidas_hash": paginas_omitidas_hash,
        "paginas_marcadas_hash": paginas_marcadas_hash,
        "registros": registros_validados,
    }
    resumen = {
        "ruta": str(urg_dir),
        "archivos_leidos": len(archivos_validos),
        "archivos_invalidos": len(archivos_invalidos),
        "paginas_totales": paginas_totales,
        "paginas_cargadas": len(registros_validados),
        "paginas_omitidas_hash": paginas_omitidas_hash,
        "paginas_marcadas_hash": paginas_marcadas_hash,
        "modo_duplicados": modo_duplicados,
        "omitidos_detalle": omitidos_detalle[:100],
    }
    return sesion, resumen


@app.get("/api/urgencias/carpeta")
async def api_urgencias_carpeta():
    return await asyncio.to_thread(_inspeccionar_carpeta_urgencias)


@app.post("/api/urgencias/leer")
async def api_urgencias_leer(req: LeerCarpetaUrgenciasRequest):
    mm_norm = _validar_mes_folio_estricto(req.mes_folio, permitir_vacio=True)
    aa_norm = _validar_anio_folio_estricto(req.anio_folio, permitir_vacio=True)
    if not mm_norm or not aa_norm:
        async with _SESSION_LOCK:
            ses_prev = _cargar_sesion()
        if not mm_norm:
            mm_norm = ses_prev.get("mes_folio", "")
        if not aa_norm:
            aa_norm = ses_prev.get("anio_folio", "")

    try:
        sesion, resumen = await asyncio.to_thread(
            _leer_carpeta_urgencias_sync,
            req.folio_inicial,
            mm_norm,
            aa_norm,
            req.modo_duplicados,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Error al leer carpeta de Urgencias: {exc}") from exc

    async with _SESSION_LOCK:
        _guardar_sesion_atomico(sesion)

    try:
        _, _, _, primer_folio = folio_db.construir_folio_operativo(
            sesion.get("mes_folio") or mm_norm,
            sesion.get("anio_folio") or aa_norm,
            req.folio_inicial,
        )
        await asyncio.to_thread(
            folio_db.registrar_evento_bitacora,
            "WARN" if (resumen["paginas_omitidas_hash"] or resumen["paginas_marcadas_hash"]) else "INFO",
            "CARPETA_URGENCIAS_LEIDA",
            primer_folio,
            (
                f"Carpeta PDF_Hojas_Urgencias: {resumen['archivos_leidos']} PDF(s), "
                f"{resumen['paginas_totales']} pág(s) totales, {resumen['paginas_cargadas']} cargadas, "
                f"{resumen['paginas_omitidas_hash']} omitidas por hash_pdf, "
                f"{resumen['paginas_marcadas_hash']} marcadas por hash_pdf."
            ),
        )
    except Exception:
        pass

    resp = await _adjuntar_estados_folios_db(sesion)
    resp["resumen_carpeta"] = resumen
    return resp


@app.post("/api/urgencias/vaciar")
async def api_urgencias_vaciar(req: VaciarCarpetaUrgenciasRequest | None = Body(default=None)):
    cfg = req or VaciarCarpetaUrgenciasRequest()
    if not cfg.confirmar:
        raise HTTPException(status_code=400, detail="Se requiere confirmación explícita para vaciar la carpeta de Urgencias.")
    return await asyncio.to_thread(_vaciar_carpeta_urgencias)


@app.post("/api/pdf/parse")
@app.post("/api/upload")
async def api_parse_pdf(
    folio_inicial: str = Form(default=""),
    mes_folio: str = Form(default=""),
    anio_folio: str = Form(default=""),
    local_filename: str = Form(default=""),
    file: UploadFile | None = File(default=None),
):
    consec_inicial = _validar_folio_inicial_estricto(folio_inicial, obligatorio=True)
    assert consec_inicial is not None
    mm_norm = _validar_mes_folio_estricto(mes_folio, permitir_vacio=True)
    aa_norm = _validar_anio_folio_estricto(anio_folio, permitir_vacio=True)

    if not mm_norm or not aa_norm:
        async with _SESSION_LOCK:
            ses_prev = _cargar_sesion()
        if not mm_norm:
            mm_norm = ses_prev.get("mes_folio", "")
        if not aa_norm:
            aa_norm = ses_prev.get("anio_folio", "")

    if file is not None and file.filename:
        nombre_pdf = _validar_nombre_archivo_pdf_subido(file.filename)
        contenido = await file.read(MAX_PDF_BYTES + 1)
        if not contenido:
            raise HTTPException(status_code=400, detail="El archivo PDF seleccionado está vacío.")
        if len(contenido) > MAX_PDF_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"El archivo PDF excede el límite permitido de {MAX_PDF_BYTES // (1024 * 1024)} MB.",
            )
        if not contenido.startswith(PDF_MAGIC):
            raise HTTPException(
                status_code=400,
                detail="El archivo cargado no corresponde a un documento PDF válido (%PDF-).",
            )
        pdf_bytes = contenido
        origen_nombre = nombre_pdf
    elif local_filename.strip():
        pdf_bytes, origen_nombre = _validar_y_leer_pdf_local(local_filename)
    else:
        raise HTTPException(status_code=400, detail="Seleccione o arrastre un archivo PDF de Hoja Diaria.")

    hash_pdf = folio_db.calcular_hash_pdf(pdf_bytes)
    try:
        sesion = await asyncio.to_thread(
            pdf_parser.extraer_pdf_hojas_urgencias,
            pdf_bytes,
            consec_inicial,
            origen_nombre,
            mm_norm,
            aa_norm,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"Error al procesar el archivo PDF: {exc}") from exc

    sesion["hash_pdf"] = hash_pdf
    total_pags = len(sesion.get("registros", []))
    for r_item in sesion.get("registros", []):
        pag_num = int(r_item.get("pagina") or 1)
        r_item["hash_pdf"] = folio_db.calcular_hash_pagina_pdf(hash_pdf, pag_num, total_pags)
        r_item["hash_pdf_archivo"] = hash_pdf
    async with _SESSION_LOCK:
        _guardar_sesion_atomico(sesion)

    try:
        _, _, _, primer_folio = folio_db.construir_folio_operativo(
            sesion.get("mes_folio") or mm_norm,
            sesion.get("anio_folio") or aa_norm,
            consec_inicial,
        )
        await asyncio.to_thread(
            folio_db.registrar_evento_bitacora,
            "INFO",
            "SESION_PDF_CARGADA",
            primer_folio,
            f"Lote procesado: {sesion.get('total_paginas', 0)} página(s), hash_pdf={hash_pdf}, inicio=#{consec_inicial}.",
        )
    except Exception:
        pass

    return await _adjuntar_estados_folios_db(sesion)


@app.post("/api/session/resequence")
async def api_resequence(req: ResequenceRequest):
    mm_norm = _validar_mes_folio_estricto(req.mes_folio, permitir_vacio=True)
    aa_norm = _validar_anio_folio_estricto(req.anio_folio, permitir_vacio=True)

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
                _guardar_sesion_atomico(sesion)
                return await _adjuntar_estados_folios_db(sesion)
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
                nuevo_consec = req.folio_inicial + offset_consec
                if nuevo_consec > MAX_FOLIO:
                    raise HTTPException(
                        status_code=400,
                        detail=f"La secuencia de folios excede el máximo permitido ({MAX_FOLIO}).",
                    )
                reg["consecutivo"] = nuevo_consec
                offset_consec += 1
            if mm_activo:
                reg["mes_folio"] = mm_activo
            if aa_activo:
                reg["anio_folio"] = aa_activo

        if req.folio_inicial is not None and inicio == 0:
            sesion["consecutivo_inicial"] = req.folio_inicial

        sesion["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(registros)
        _guardar_sesion_atomico(sesion)
    return await _adjuntar_estados_folios_db(sesion)


@app.patch("/api/patients/{patient_id}")
async def api_update_patient(patient_id: str, payload: PatientPatch):
    pid = _validar_patient_id(patient_id)
    datos = payload.model_dump(exclude_unset=True)

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, pid)

        for k, v in datos.items():
            if k == "domicilio" and isinstance(v, dict):
                dom_actual = reg.get("domicilio") if isinstance(reg.get("domicilio"), dict) else {}
                dom_actual.update(v)
                reg["domicilio"] = dom_actual
            elif k == "causa_externa" and isinstance(v, dict):
                ce_actual = reg.get("causa_externa") if isinstance(reg.get("causa_externa"), dict) else {}
                ce_actual.update(v)
                reg["causa_externa"] = ce_actual
            elif k == "estado":
                est_limpio = _sanitizar_texto(v, max_len=40)
                if est_limpio not in ESTADOS_PERMITIDOS:
                    raise HTTPException(status_code=400, detail=f"Estado de expediente no permitido: '{est_limpio}'.")
                reg["estado"] = est_limpio
                reg["_estado_manual"] = True
                if reg["estado"] != "Requiere revisión manual":
                    reg["pausado_en_paciente"] = False
            elif k == "sexo":
                sx = _sanitizar_texto(v, max_len=50)
                reg["sexo"] = sx
                reg["sexo_pdf"] = sx
            elif k in ("fecha_alta", "hora_alta"):
                reg[k] = _sanitizar_texto(v, max_len=20)
                reg["alta_calculada_auto"] = False
            elif k == "consecutivo":
                reg["consecutivo"] = _validar_folio_inicial_estricto(v, obligatorio=True)
            elif k == "mes_folio":
                mm_v = _validar_mes_folio_estricto(v, permitir_vacio=False)
                reg["mes_folio"] = mm_v
            elif k == "anio_folio":
                aa_v = _validar_anio_folio_estricto(v, permitir_vacio=False)
                reg["anio_folio"] = aa_v
            elif k == "semanas_gestacion":
                sem_txt = _sanitizar_texto(v, max_len=4)
                if sem_txt and not re.fullmatch(r"\d{1,2}", sem_txt):
                    raise HTTPException(status_code=400, detail="Las semanas de gestación deben ser numéricas (1 a 45).")
                if sem_txt and not (1 <= int(sem_txt) <= 45):
                    raise HTTPException(status_code=400, detail="Las semanas de gestación deben estar entre 1 y 45.")
                reg["semanas_gestacion"] = sem_txt
            elif k == "hoja_violencia_lesion":
                hv = _sanitizar_texto(v, max_len=10).upper()
                if hv not in {"SI", "NO", ""}:
                    raise HTTPException(status_code=400, detail="Hoja de violencia/lesión solo acepta SI o NO.")
                reg["hoja_violencia_lesion"] = hv or "NO"
            elif k == "diagnosticos" and isinstance(v, list):
                diags_limpios = []
                for idx_d, item_d in enumerate(v[: pdf_parser.MAX_DIAGNOSTICOS_CIE]):
                    cod_d = pdf_parser.normalizar_codigo_cie(item_d.get("codigo", ""))
                    desc_d = _sanitizar_texto(item_d.get("descripcion", ""), max_len=350).upper()
                    if cod_d:
                        diags_limpios.append(
                            {
                                "codigo": cod_d,
                                "descripcion": desc_d,
                                "principal": bool(item_d.get("principal")) or idx_d == 0,
                            }
                        )
                reg["diagnosticos"] = diags_limpios
                if diags_limpios:
                    reg["cie10"] = diags_limpios[0]["codigo"]
                    if diags_limpios[0]["descripcion"]:
                        reg["descripcion_cie"] = diags_limpios[0]["descripcion"]
            elif k == "es_paciente_desconocido":
                reg["es_paciente_desconocido"] = bool(v)
                if not reg["es_paciente_desconocido"]:
                    reg["campos_pendientes_confirmar"] = []
            elif k == "campos_pendientes_confirmar" and isinstance(v, list):
                reg["campos_pendientes_confirmar"] = [
                    str(c).strip()
                    for c in v
                    if str(c).strip() in pdf_parser.CAMPOS_PENDIENTES_NN_VALIDOS
                ]
            else:
                reg[k] = _sanitizar_texto(v, max_len=350)

        # Si el usuario editó manualmente campos que estaban marcados en amarillo, mantener coherencia
        if "diagnosticos" not in datos and ("cie10" in datos or "descripcion_cie" in datos):
            reg["diagnosticos"] = pdf_parser.normalizar_diagnosticos(
                reg.get("diagnosticos"),
                cie_principal=reg.get("cie10", ""),
                desc_principal=reg.get("descripcion_cie", ""),
            )

        sesion["registros"][idx] = reg
        sesion["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(sesion["registros"])
        _guardar_sesion_atomico(sesion)
        patient_out = dict(sesion["registros"][idx])
        regs_out = list(sesion["registros"])
        folios_lote = [str(r.get("folio") or "").strip() for r in regs_out if r.get("folio")]
    estados_db = await asyncio.to_thread(folio_db.obtener_estados_folios, folios_lote)
    return {
        "patient": patient_out,
        "registros": regs_out,
        "estados_folios_db": estados_db,
    }


@app.post("/api/patients/{patient_id}/perfil-nn")
async def api_aplicar_perfil_nn(patient_id: str, req: PerfilNNRequest):
    pid = _validar_patient_id(patient_id)
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, pid)
        reg_actualizado = pdf_parser.aplicar_perfil_paciente_desconocido(
            reg,
            activar=req.activar,
            confirmar_campos=req.confirmar_campos,
        )
        sesion["registros"][idx] = reg_actualizado
        sesion["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(sesion["registros"])
        _guardar_sesion_atomico(sesion)
        patient_out = dict(sesion["registros"][idx])
        regs_out = list(sesion["registros"])
        folios_lote = [str(r.get("folio") or "").strip() for r in regs_out if r.get("folio")]

    try:
        folio_rel = str(patient_out.get("folio") or "")
        if req.confirmar_campos is not None:
            cod_ev = "PERFIL_NN_CAMPOS_CONFIRMADOS"
            det_ev = f"Confirmados {len(req.confirmar_campos)} campo(s) del perfil NN; pendientes: {len(patient_out.get('campos_pendientes_confirmar') or [])}."
        elif req.activar:
            cod_ev = "PERFIL_NN_ACTIVADO"
            det_ev = f"Perfil administrativo estándar NN activado ({len(patient_out.get('campos_pendientes_confirmar') or [])} campo(s) marcados en amarillo para confirmar)."
        else:
            cod_ev = "PERFIL_NN_DESACTIVADO"
            det_ev = "Perfil rápido NN desactivado por el operador."
        await asyncio.to_thread(
            folio_db.registrar_evento_bitacora,
            "WARN" if req.activar and req.confirmar_campos is None else "INFO",
            cod_ev,
            folio_rel,
            det_ev,
        )
    except Exception:
        pass

    estados_db = await asyncio.to_thread(folio_db.obtener_estados_folios, folios_lote)
    return {
        "patient": patient_out,
        "registros": regs_out,
        "estados_folios_db": estados_db,
    }


@app.post("/api/session/paciente-nn")
async def api_crear_paciente_nn(req: NuevoPacienteNNRequest):
    mm_norm = _validar_mes_folio_estricto(req.mes_folio, permitir_vacio=True)
    aa_norm = _validar_anio_folio_estricto(req.anio_folio, permitir_vacio=True)

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        registros = list(sesion.get("registros", []))
        mm_use = mm_norm or sesion.get("mes_folio") or _mes_anio_default()[0]
        aa_use = aa_norm or sesion.get("anio_folio") or _mes_anio_default()[1]

        consec_nuevo = req.consecutivo
        if consec_nuevo is None:
            max_lote = max((int(r.get("consecutivo") or 0) for r in registros), default=0)
            base_cand = max_lote + 1 if max_lote > 0 else int(sesion.get("consecutivo_inicial") or 1)
            if base_cand > MAX_FOLIO:
                raise HTTPException(status_code=400, detail=f"No hay consecutivo disponible menor o igual a {MAX_FOLIO}.")
            verif = await asyncio.to_thread(folio_db.verificar_folio, mm_use, aa_use, base_cand, False)
            if verif.get("ocupado") and verif.get("siguiente_consecutivo"):
                consec_nuevo = int(verif["siguiente_consecutivo"])
            else:
                consec_nuevo = base_cand

        num_pag = len(registros) + 1
        nuevo_reg = pdf_parser.crear_registro_paciente_nn(
            consecutivo=consec_nuevo,
            mes_folio=mm_use,
            anio_folio=aa_use,
            numero_pagina=num_pag,
        )
        registros.append(nuevo_reg)
        sesion["mes_folio"] = mm_use
        sesion["anio_folio"] = aa_use
        if not sesion.get("consecutivo_inicial"):
            sesion["consecutivo_inicial"] = consec_nuevo
        if not sesion.get("archivo_pdf"):
            sesion["archivo_pdf"] = "Captura rápida (Paciente NN)"
            sesion["fecha_carga"] = datetime.now().strftime("%d/%m/%Y %H:%M")
        sesion["registros"] = pdf_parser.recalcular_duplicados_y_validar_lote(registros)
        sesion["total_paginas"] = len(sesion["registros"])
        _guardar_sesion_atomico(sesion)
        patient_out = dict(sesion["registros"][-1])

    try:
        await asyncio.to_thread(
            folio_db.registrar_evento_bitacora,
            "WARN",
            "PACIENTE_NN_CREADO",
            str(patient_out.get("folio") or ""),
            f"Expediente rápido Paciente NN creado (pendientes por confirmar: {len(patient_out.get('campos_pendientes_confirmar') or [])}).",
        )
    except Exception:
        pass

    resp = await _adjuntar_estados_folios_db(sesion)
    resp["patient"] = patient_out
    return resp


@app.post("/api/patients/{patient_id}/audit")
async def api_audit_patient(patient_id: str, req: AuditRequest):
    pid = _validar_patient_id(patient_id)
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        _, reg = _buscar_registro(sesion, pid)
        copia_reg = dict(reg)

    auditoria = await ollama_service.auditar_expediente_ollama(copia_reg, modelo=req.model)

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, pid)
        reg["auditoria_ia"] = auditoria
        sesion["registros"][idx] = reg
        _guardar_sesion_atomico(sesion)
        return {"auditoria": auditoria, "patient": reg}


@app.post("/api/session/audit-all")
async def api_audit_all(req: AuditRequest):
    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        ids = [r["id"] for r in sesion.get("registros", [])]
        copias = {r["id"]: dict(r) for r in sesion.get("registros", [])}

    if not ids:
        raise HTTPException(status_code=400, detail="No hay expedientes cargados para validar.")

    estado_ollama = await ollama_service.obtener_estado_ollama()
    if not estado_ollama["conectado"]:
        raise HTTPException(
            status_code=503,
            detail="El servicio local de Ollama no está disponible en http://127.0.0.1:11434.",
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
                _guardar_sesion_atomico(sesion)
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
    pid = _validar_patient_id(patient_id)
    if _shutdown_in_progress:
        raise HTTPException(status_code=503, detail="El servicio está finalizando la sesión.")

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        _, reg = _buscar_registro(sesion, pid)
        copia_reg = dict(reg)
        hash_pdf_sesion = str(reg.get("hash_pdf") or sesion.get("hash_pdf") or "")[:16]

    folio_str = str(copia_reg.get("folio") or "").strip()
    if not re.fullmatch(r"\d{8}", folio_str):
        raise HTTPException(
            status_code=400,
            detail="El folio de Estadística debe tener exactamente 8 dígitos numéricos antes de iniciar la captura en SINBA.",
        )

    mm_reg = str(copia_reg.get("mes_folio") or folio_str[:2])
    aa_reg = str(copia_reg.get("anio_folio") or folio_str[2:4])
    consec_reg = int(copia_reg.get("consecutivo") or int(folio_str[4:]))
    pestana_captura_info: dict[str, Any] = {
        "pestana_edge": "",
        "indice_visual": "",
        "target_id": "",
        "folio_db_res": None,
    }

    def _on_pestana_adquirida(pestana_dest: dict[str, Any], pestana_etiqueta: str) -> None:
        """Registra en SQLite el inicio operativo por pestaña (cero PII) al adquirir el bloqueo."""
        pestana_captura_info["pestana_edge"] = pestana_etiqueta
        pestana_captura_info["indice_visual"] = str(pestana_dest.get("indice_visual") or "")
        pestana_captura_info["target_id"] = str(pestana_dest.get("target_id") or "")
        try:
            pestana_captura_info["folio_db_res"] = folio_db.registrar_folio(
                mes=mm_reg,
                anio=aa_reg,
                consecutivo=consec_reg,
                estado="PRELLENADO",
                hash_pdf=hash_pdf_sesion,
                pestana_edge=pestana_etiqueta,
                detalle_operativo=f"Captura iniciada en {pestana_etiqueta}.",
            )
        except Exception:
            pass

    # Bloqueo independiente por target_id administrado en llenar_sinba._TAB_LOCKS
    target_id_efectivo = req.target_id if FEATURE_MULTI_PESTANA else None
    try:
        resultado = await _run_cdp_with_timeout(
            llenar_sinba.llenar_expediente_en_edge,
            copia_reg,
            llenar_sinba.CDP_URL,
            req.forzar_profesional,
            req.incluir_paciente,
            req.reanudar_desde_paciente,
            True,
            target_id_efectivo,
            _on_pestana_adquirida,
            timeout_sec=CDP_FILL_TIMEOUT,
        )
    except HTTPException:
        raise
    except (
        llenar_sinba.PestanaOcupadaError,
        llenar_sinba.LimiteParaleloError,
        llenar_sinba.PestanaNoEncontradaError,
    ) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except RuntimeError as exc:
        msg = str(exc)
        low = msg.lower()
        if "no se pudo conectar" in low or "puerto" in low or "cdp" in low:
            raise HTTPException(status_code=503, detail=msg) from exc
        if "pestaña" in low and "sinba" in low:
            raise HTTPException(status_code=409, detail=msg) from exc
        raise HTTPException(status_code=400, detail=msg) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    pestana_edge_final = str(resultado.get("pestana_edge") or pestana_captura_info.get("pestana_edge") or "")

    async with _SESSION_LOCK:
        sesion = _cargar_sesion()
        idx, reg = _buscar_registro(sesion, pid)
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
            reg["estado_folio_db"] = "PRELLENADO"
            if pestana_edge_final:
                reg["pestana_edge"] = pestana_edge_final
        sesion["registros"][idx] = reg
        _guardar_sesion_atomico(sesion)
        folios_lote = [str(r.get("folio") or "").strip() for r in sesion.get("registros", []) if r.get("folio")]
        reg_resp = dict(reg)
        regs_resp = list(sesion["registros"])

    folio_db_res = pestana_captura_info.get("folio_db_res")
    if resultado.get("pausado_en_paciente"):
        try:
            await asyncio.to_thread(
                folio_db.registrar_evento_bitacora,
                "WARN",
                "CAPTURA_PAUSADA_PACIENTE",
                folio_str,
                f"Captura detenida en módulo Paciente en {pestana_edge_final or 'Edge'}.",
            )
        except Exception:
            pass
    else:
        try:
            if folio_db_res is None:
                folio_db_res = await asyncio.to_thread(
                    folio_db.registrar_folio,
                    mm_reg,
                    aa_reg,
                    consec_reg,
                    "PRELLENADO",
                    hash_pdf_sesion,
                    pestana_edge_final or f"SINBA-SEUL (Edge {llenar_sinba.CDP_PORT})",
                    f"Prellenado completo en {pestana_edge_final or 'Edge'} (detenido antes de #bt_guardar).",
                )
            else:
                await asyncio.to_thread(
                    folio_db.registrar_evento_bitacora,
                    "INFO",
                    "CAPTURA_COMPLETADA_PESTANA",
                    folio_str,
                    f"Prellenado finalizado en {pestana_edge_final or 'Edge'} (detenido antes de #bt_guardar).",
                )
        except Exception:
            pass

    estados_db = await asyncio.to_thread(folio_db.obtener_estados_folios, folios_lote)
    return {
        "ok": bool(resultado.get("ok")),
        "pausado_en_paciente": bool(resultado.get("pausado_en_paciente")),
        "target_id": resultado.get("target_id", pestana_captura_info.get("target_id", "")),
        "indice_visual": resultado.get("indice_visual", pestana_captura_info.get("indice_visual", "")),
        "pestana_edge": pestana_edge_final,
        "resultado": resultado,
        "folio_db": folio_db_res,
        "estados_folios_db": estados_db,
        "patient": reg_resp,
        "registros": regs_resp,
    }


@app.post("/api/capturar")
async def api_capturar(req: CapturarRequest):
    fill_req = FillRequest(
        forzar_profesional=req.forzar_profesional,
        incluir_paciente=req.incluir_paciente,
        reanudar_desde_paciente=req.reanudar_desde_paciente,
        target_id=req.target_id,
    )
    return await _ejecutar_llenado_edge(req.patient_id, fill_req)


@app.post("/api/patients/{patient_id}/fill")
async def api_fill_patient(patient_id: str, req: FillRequest):
    return await _ejecutar_llenado_edge(patient_id, req)


@app.post("/api/patients/{patient_id}/resume")
async def api_resume_patient(patient_id: str, req: FillRequest):
    req_reanudar = FillRequest(
        forzar_profesional=req.forzar_profesional,
        incluir_paciente=True,
        reanudar_desde_paciente=True,
        target_id=req.target_id,
    )
    return await _ejecutar_llenado_edge(patient_id, req_reanudar)


@app.post("/api/ollama/chat")
async def api_ollama_chat(req: ChatRequest):
    registro_activo = None
    if req.patient_id:
        pid = _validar_patient_id(req.patient_id)
        async with _SESSION_LOCK:
            sesion = _cargar_sesion()
            for r in sesion.get("registros", []):
                if r.get("id") == pid:
                    registro_activo = dict(r)
                    break

    mensajes = [{"role": m.role, "content": _sanitizar_texto(m.content, max_len=4000)} for m in req.messages]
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
    print(
        f"\n  Sistema de Asistencia para Captura SINBA v{_leer_version_local()['version']} activo en: http://127.0.0.1:{port}\n",
        flush=True,
    )
    config = uvicorn.Config(app, host="127.0.0.1", port=port, reload=False, lifespan="on")
    server = uvicorn.Server(config)
    _server_ref = server
    server.run()
    if _exit_code_override is not None:
        sys.exit(_exit_code_override)
