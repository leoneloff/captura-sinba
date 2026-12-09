# -*- coding: utf-8 -*-
# Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
# Sistema de Asistencia para Captura SINBA — Módulo SQLite local de historial de folios y bitácora técnica.
# Prohibida su reproducción, redistribución o apropiación no autorizada.
#
# REGLA ESTRICTA DE PRIVACIDAD:
# Este módulo almacena EXCLUSIVAMENTE metadatos operativos de folios y eventos técnicos.
# Queda estrictamente prohibido almacenar nombres de pacientes, CURP, domicilios,
# fechas de nacimiento, diagnósticos CIE-10 o cualquier dato personal/clínico.

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
VERSION_PATH = BASE_DIR / "version.json"

DB_FILENAME_PROD = "historial_folios.db"
DB_FILENAME_BETA = "historial_folios_beta.db"

ESTADOS_FOLIO_VALIDOS = ("PRELLENADO", "CONFIRMADO", "OMITIDO")
NIVELES_BITACORA_VALIDOS = ("INFO", "WARN", "ERROR")
MAX_CONSECUTIVO = 9999

_HEX_HASH_RE = re.compile(r"^[a-fA-F0-9]{0,16}$")
_FOLIO_8_RE = re.compile(r"^\d{8}$")
_EVENT_CODE_RE = re.compile(r"^[A-Z0-9_]{3,64}$")
# Filtro defensivo anti-PII: enmascara cualquier cadena con patrón CURP si se intentara escribir en texto técnico
_CURP_PATTERN_RE = re.compile(
    r"\b[A-Z]{4}\d{6}[HMX][A-Z]{2}[A-Z]{3}[A-Z0-9]\d\b",
    re.IGNORECASE,
)


def _ahora_iso() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def detectar_canal_actual(version_path: Path = VERSION_PATH) -> str:
    """Determina el canal activo ('beta' o 'estable') desde env o version.json."""
    env_canal = (os.environ.get("SINBA_CANAL") or "").strip().lower()
    if env_canal in ("beta", "estable", "prod", "produccion"):
        return "beta" if env_canal == "beta" else "estable"
    try:
        if version_path.exists():
            data = json.loads(version_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                canal = str(data.get("canal") or "").strip().lower()
                if canal == "beta":
                    return "beta"
                ver = str(data.get("version") or "").strip().lower()
                if "beta" in ver:
                    return "beta"
    except Exception:
        pass
    return "estable"


def resolver_ruta_db(canal: str | None = None, base_dir: Path = BASE_DIR) -> tuple[Path, str]:
    """Devuelve (ruta_sqlite, canal_efectivo) aislando beta de producción."""
    canal_eff = (canal or detectar_canal_actual()).strip().lower()
    if canal_eff == "beta":
        return base_dir / DB_FILENAME_BETA, "beta"
    return base_dir / DB_FILENAME_PROD, "estable"


def calcular_hash_pdf(contenido: bytes) -> str:
    """Genera huella operativa SHA-256 truncada a 16 caracteres hexadecimales."""
    if not contenido:
        return ""
    return hashlib.sha256(contenido).hexdigest()[:16].lower()


def calcular_hash_pagina_pdf(hash_archivo: str, numero_pagina: int, total_paginas: int = 1) -> str:
    """
    Devuelve la huella operativa SHA-256 (16 hex) por expediente/página:
    - En PDFs de 1 página coincide exactamente con el hash del archivo.
    - En PDFs multipágina deriva una huella determinística única por página.
    """
    base = _sanitizar_hash_pdf(hash_archivo)
    if not base:
        return ""
    if int(total_paginas) <= 1:
        return base
    return hashlib.sha256(f"{base}|p{int(numero_pagina)}".encode("utf-8")).hexdigest()[:16].lower()


def validar_mes(mes: Any) -> str:
    texto = str(mes if mes is not None else "").strip()
    if not re.fullmatch(r"\d{1,2}", texto):
        raise ValueError("El mes debe ser numérico entre 01 y 12.")
    num = int(texto)
    if not (1 <= num <= 12):
        raise ValueError("El mes debe estar entre 01 y 12.")
    return f"{num:02d}"


def validar_anio(anio: Any) -> str:
    texto = str(anio if anio is not None else "").strip()
    if re.fullmatch(r"\d{2}", texto):
        return texto
    if re.fullmatch(r"20\d{2}", texto):
        return texto[-2:]
    raise ValueError("El año debe tener 2 dígitos (ej. 26) o 4 dígitos (ej. 2026).")


def validar_consecutivo(consecutivo: Any) -> int:
    if isinstance(consecutivo, bool):
        raise ValueError("El consecutivo debe ser un número entero entre 1 y 9999.")
    texto = str(consecutivo if consecutivo is not None else "").strip()
    if not re.fullmatch(r"\d{1,4}", texto):
        raise ValueError(f"El consecutivo debe ser un número entero entre 1 y {MAX_CONSECUTIVO}.")
    val = int(texto)
    if not (1 <= val <= MAX_CONSECUTIVO):
        raise ValueError(f"El consecutivo debe estar entre 1 y {MAX_CONSECUTIVO}.")
    return val


def construir_folio_operativo(mes: Any, anio: Any, consecutivo: Any) -> tuple[str, str, int, str]:
    """Valida mes, año y consecutivo y construye el folio estadístico de 8 dígitos."""
    mm = validar_mes(mes)
    aa = validar_anio(anio)
    consec = validar_consecutivo(consecutivo)
    cola = f"0{consec:03d}" if consec < 1000 else f"{consec:04d}"
    return mm, aa, consec, f"{mm}{aa}{cola}"


def _sanitizar_hash_pdf(raw: Any) -> str:
    texto = str(raw if raw is not None else "").strip().lower()
    if not texto:
        return ""
    if not _HEX_HASH_RE.fullmatch(texto):
        raise ValueError("hash_pdf debe ser una cadena hexadecimal de máximo 16 caracteres.")
    return texto


def _sanitizar_texto_operativo(raw: Any, max_len: int = 200) -> str:
    texto = str(raw if raw is not None else "")
    limpio = "".join(ch for ch in texto if ch >= " ").strip()
    limpio = _CURP_PATTERN_RE.sub("[OMITIDO]", limpio)
    return limpio[:max_len]


def _sanitizar_codigo_evento(raw: Any) -> str:
    codigo = re.sub(r"[^A-Z0-9_]", "_", str(raw or "").strip().upper())
    codigo = re.sub(r"_+", "_", codigo).strip("_")[:64]
    if not _EVENT_CODE_RE.fullmatch(codigo):
        return "EVENTO_OPERATIVO"
    return codigo


class FolioDB:
    """Almacenamiento SQLite local (modo WAL) para control de folios y bitácora técnica sin PII."""

    def __init__(self, db_path: Path | None = None, canal: str | None = None) -> None:
        if db_path is not None:
            self.db_path = Path(db_path).resolve()
            self.canal = (canal or detectar_canal_actual()).strip().lower()
        else:
            self.db_path, self.canal = resolver_ruta_db(canal=canal)

        self._lock = threading.Lock()
        self._ultima_alerta_dup: dict[str, float] = {}
        self._inicializar_esquema()

    def _conectar(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=5.0,
            isolation_level=None,  # autocommit / transacciones explícitas controladas
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA synchronous=NORMAL;")
        conn.execute("PRAGMA busy_timeout=5000;")
        conn.execute("PRAGMA foreign_keys=ON;")
        return conn

    def _inicializar_esquema(self) -> None:
        with self._lock:
            conn = self._conectar()
            try:
                conn.execute("BEGIN;")
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS historial_folios (
                        folio TEXT PRIMARY KEY,
                        mes TEXT NOT NULL,
                        anio TEXT NOT NULL,
                        consecutivo INTEGER NOT NULL CHECK(consecutivo BETWEEN 1 AND 9999),
                        estado TEXT NOT NULL CHECK(estado IN ('PRELLENADO', 'CONFIRMADO', 'OMITIDO')),
                        hash_pdf TEXT NOT NULL DEFAULT '',
                        pestana_edge TEXT NOT NULL DEFAULT '',
                        creado_en TEXT NOT NULL,
                        actualizado_en TEXT NOT NULL
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_historial_folios_periodo
                    ON historial_folios (mes, anio, consecutivo);
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_historial_folios_estado
                    ON historial_folios (estado);
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_historial_folios_hash_pdf
                    ON historial_folios (hash_pdf);
                    """
                )
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS bitacora_tecnica (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        fecha_hora TEXT NOT NULL,
                        nivel TEXT NOT NULL CHECK(nivel IN ('INFO', 'WARN', 'ERROR')),
                        codigo_evento TEXT NOT NULL,
                        folio_relacionado TEXT NOT NULL DEFAULT '',
                        detalle_operativo TEXT NOT NULL DEFAULT ''
                    );
                    """
                )
                conn.execute(
                    """
                    CREATE INDEX IF NOT EXISTS idx_bitacora_tecnica_fecha
                    ON bitacora_tecnica (id DESC);
                    """
                )
                conn.execute("COMMIT;")
            except Exception:
                conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()

    def _calcular_siguiente_disponible(
        self,
        conn: sqlite3.Connection,
        mm: str,
        aa: str,
        consec_base: int,
    ) -> tuple[int | None, str]:
        rows = conn.execute(
            "SELECT consecutivo FROM historial_folios WHERE mes = ? AND anio = ? ORDER BY consecutivo ASC;",
            (mm, aa),
        ).fetchall()
        ocupados = {int(r["consecutivo"]) for r in rows}

        # Buscar primer consecutivo libre estrictamente mayor que consec_base
        for cand in range(consec_base + 1, MAX_CONSECUTIVO + 1):
            if cand not in ocupados:
                _, _, _, fol = construir_folio_operativo(mm, aa, cand)
                return cand, fol

        # Respaldo: buscar si queda alguno libre anterior en el mismo periodo
        for cand in range(1, consec_base):
            if cand not in ocupados:
                _, _, _, fol = construir_folio_operativo(mm, aa, cand)
                return cand, fol

        return None, ""

    def _insertar_evento_en_conn(
        self,
        conn: sqlite3.Connection,
        nivel: str,
        codigo_evento: str,
        folio_relacionado: str = "",
        detalle_operativo: str = "",
    ) -> dict[str, Any]:
        niv = (nivel or "INFO").strip().upper()
        if niv not in NIVELES_BITACORA_VALIDOS:
            niv = "INFO"
        cod = _sanitizar_codigo_evento(codigo_evento)
        fol = str(folio_relacionado or "").strip()
        if fol and not _FOLIO_8_RE.fullmatch(fol):
            fol = "".join(c for c in fol if c.isdigit())[:8]
        det = _sanitizar_texto_operativo(detalle_operativo, max_len=240)
        ahora = _ahora_iso()

        cur = conn.execute(
            """
            INSERT INTO bitacora_tecnica (fecha_hora, nivel, codigo_evento, folio_relacionado, detalle_operativo)
            VALUES (?, ?, ?, ?, ?);
            """,
            (ahora, niv, cod, fol, det),
        )
        return {
            "id": int(cur.lastrowid or 0),
            "fecha_hora": ahora,
            "nivel": niv,
            "codigo_evento": cod,
            "folio_relacionado": fol,
            "detalle_operativo": det,
        }

    def verificar_folio(
        self,
        mes: Any,
        anio: Any,
        consecutivo: Any,
        registrar_alerta: bool = False,
    ) -> dict[str, Any]:
        """
        Verifica al instante si el folio ya existe en el historial local y calcula
        el siguiente consecutivo disponible para el mismo mes/año.
        """
        mm, aa, consec, folio = construir_folio_operativo(mes, anio, consecutivo)
        with self._lock:
            conn = self._conectar()
            try:
                row = conn.execute(
                    """
                    SELECT folio, mes, anio, consecutivo, estado, hash_pdf, pestana_edge, creado_en, actualizado_en
                    FROM historial_folios
                    WHERE folio = ?;
                    """,
                    (folio,),
                ).fetchone()

                ocupado = row is not None
                registro_existente = dict(row) if row is not None else None
                sig_consec, sig_folio = self._calcular_siguiente_disponible(conn, mm, aa, consec)

                total_periodo_row = conn.execute(
                    "SELECT COUNT(*) AS total FROM historial_folios WHERE mes = ? AND anio = ?;",
                    (mm, aa),
                ).fetchone()
                total_periodo = int(total_periodo_row["total"]) if total_periodo_row else 0

                if ocupado and registrar_alerta:
                    ahora_mono = time.monotonic()
                    prev_mono = self._ultima_alerta_dup.get(folio, 0.0)
                    if (ahora_mono - prev_mono) >= 15.0:
                        self._ultima_alerta_dup[folio] = ahora_mono
                        conn.execute("BEGIN;")
                        self._insertar_evento_en_conn(
                            conn,
                            nivel="WARN",
                            codigo_evento="FOLIO_DUPLICADO_DETECTADO",
                            folio_relacionado=folio,
                            detalle_operativo=(
                                f"Verificación preventiva: folio ya registrado ({registro_existente['estado']}) "
                                f"desde {registro_existente['creado_en']}. Sugerido: #{sig_consec or 'N/A'}."
                            ),
                        )
                        conn.execute("COMMIT;")

                return {
                    "folio": folio,
                    "mes": mm,
                    "anio": aa,
                    "consecutivo": consec,
                    "ocupado": ocupado,
                    "registro_existente": registro_existente,
                    "siguiente_consecutivo": sig_consec,
                    "siguiente_folio": sig_folio,
                    "total_periodo": total_periodo,
                    "canal": self.canal,
                    "db_archivo": self.db_path.name,
                }
            finally:
                conn.close()

    def registrar_folio(
        self,
        mes: Any,
        anio: Any,
        consecutivo: Any,
        estado: str = "PRELLENADO",
        hash_pdf: str = "",
        pestana_edge: str = "",
        detalle_operativo: str = "",
    ) -> dict[str, Any]:
        """
        Registra o actualiza el estado operativo de un folio (PRELLENADO, CONFIRMADO u OMITIDO)
        y deja rastro técnico sin datos personales en bitacora_tecnica.
        """
        mm, aa, consec, folio = construir_folio_operativo(mes, anio, consecutivo)
        est = str(estado or "").strip().upper()
        if est not in ESTADOS_FOLIO_VALIDOS:
            raise ValueError(f"Estado de folio inválido: '{estado}'. Permitidos: {', '.join(ESTADOS_FOLIO_VALIDOS)}.")

        h_pdf = _sanitizar_hash_pdf(hash_pdf)
        pestana = _sanitizar_texto_operativo(pestana_edge, max_len=80)
        det_extra = _sanitizar_texto_operativo(detalle_operativo, max_len=160)
        ahora = _ahora_iso()

        with self._lock:
            conn = self._conectar()
            try:
                conn.execute("BEGIN;")
                prev_row = conn.execute(
                    """
                    SELECT folio, estado, hash_pdf, pestana_edge, creado_en, actualizado_en
                    FROM historial_folios
                    WHERE folio = ?;
                    """,
                    (folio,),
                ).fetchone()

                ya_existia = prev_row is not None
                estado_anterior = str(prev_row["estado"]) if prev_row is not None else None
                h_pdf_final = h_pdf or (str(prev_row["hash_pdf"]) if prev_row is not None else "")
                pestana_final = pestana or (str(prev_row["pestana_edge"]) if prev_row is not None else "")

                conn.execute(
                    """
                    INSERT INTO historial_folios
                        (folio, mes, anio, consecutivo, estado, hash_pdf, pestana_edge, creado_en, actualizado_en)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(folio) DO UPDATE SET
                        estado = excluded.estado,
                        hash_pdf = CASE WHEN excluded.hash_pdf <> '' THEN excluded.hash_pdf ELSE historial_folios.hash_pdf END,
                        pestana_edge = CASE WHEN excluded.pestana_edge <> '' THEN excluded.pestana_edge ELSE historial_folios.pestana_edge END,
                        actualizado_en = excluded.actualizado_en;
                    """,
                    (folio, mm, aa, consec, est, h_pdf_final, pestana_final, ahora, ahora),
                )

                # Registrar evento técnico operativo sin PII
                if est == "PRELLENADO":
                    if ya_existia and estado_anterior in ("PRELLENADO", "CONFIRMADO"):
                        nivel_ev = "WARN"
                        cod_ev = "FOLIO_DUPLICADO_PRELLENADO"
                        det_ev = (
                            f"Reutilización de folio previamente en estado {estado_anterior} "
                            f"(creado {prev_row['creado_en']})."
                        )
                    else:
                        nivel_ev = "INFO"
                        cod_ev = "FOLIO_PRELLENADO"
                        det_ev = "Folio prellenado en Microsoft Edge (detenido antes de guardado manual)."
                elif est == "CONFIRMADO":
                    nivel_ev = "INFO"
                    cod_ev = "FOLIO_CONFIRMADO"
                    det_ev = "Operador confirmó guardado manual del folio en SINBA."
                else:
                    nivel_ev = "WARN"
                    cod_ev = "FOLIO_OMITIDO"
                    det_ev = "Folio marcado como OMITIDO por el operador."

                if det_extra:
                    det_ev = f"{det_ev} {det_extra}".strip()

                evento = self._insertar_evento_en_conn(
                    conn,
                    nivel=nivel_ev,
                    codigo_evento=cod_ev,
                    folio_relacionado=folio,
                    detalle_operativo=det_ev,
                )

                row_actual = conn.execute(
                    """
                    SELECT folio, mes, anio, consecutivo, estado, hash_pdf, pestana_edge, creado_en, actualizado_en
                    FROM historial_folios
                    WHERE folio = ?;
                    """,
                    (folio,),
                ).fetchone()

                sig_consec, sig_folio = self._calcular_siguiente_disponible(conn, mm, aa, consec)
                conn.execute("COMMIT;")

                return {
                    "ok": True,
                    "registro": dict(row_actual) if row_actual else None,
                    "ya_existia": ya_existia,
                    "estado_anterior": estado_anterior,
                    "siguiente_consecutivo": sig_consec,
                    "siguiente_folio": sig_folio,
                    "evento": evento,
                    "canal": self.canal,
                    "db_archivo": self.db_path.name,
                }
            except Exception:
                conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()

    def registrar_evento_bitacora(
        self,
        nivel: str,
        codigo_evento: str,
        folio_relacionado: str = "",
        detalle_operativo: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            conn = self._conectar()
            try:
                conn.execute("BEGIN;")
                ev = self._insertar_evento_en_conn(
                    conn,
                    nivel=nivel,
                    codigo_evento=codigo_evento,
                    folio_relacionado=folio_relacionado,
                    detalle_operativo=detalle_operativo,
                )
                conn.execute("COMMIT;")
                return ev
            except Exception:
                conn.execute("ROLLBACK;")
                raise
            finally:
                conn.close()

    def obtener_bitacora_reciente(self, limite: int = 50) -> list[dict[str, Any]]:
        lim = max(1, min(int(limite), 200))
        with self._lock:
            conn = self._conectar()
            try:
                rows = conn.execute(
                    """
                    SELECT id, fecha_hora, nivel, codigo_evento, folio_relacionado, detalle_operativo
                    FROM bitacora_tecnica
                    ORDER BY id DESC
                    LIMIT ?;
                    """,
                    (lim,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def obtener_estados_folios(self, folios: list[str]) -> dict[str, dict[str, Any]]:
        limpios = sorted({str(f).strip() for f in folios if _FOLIO_8_RE.fullmatch(str(f or "").strip())})
        if not limpios:
            return {}
        with self._lock:
            conn = self._conectar()
            try:
                placeholders = ",".join("?" for _ in limpios)
                rows = conn.execute(
                    f"""
                    SELECT folio, mes, anio, consecutivo, estado, hash_pdf, pestana_edge, creado_en, actualizado_en
                    FROM historial_folios
                    WHERE folio IN ({placeholders});
                    """,
                    tuple(limpios),
                ).fetchall()
                return {str(r["folio"]): dict(r) for r in rows}
            finally:
                conn.close()

    def obtener_registros_por_hashes(self, hashes: list[str]) -> dict[str, dict[str, Any]]:
        """Consulta coincidencias operativas por hash_pdf (16 hex, cero PII)."""
        limpios = sorted(
            {
                str(h or "").strip().lower()
                for h in hashes
                if str(h or "").strip() and _HEX_HASH_RE.fullmatch(str(h or "").strip().lower())
            }
        )
        if not limpios:
            return {}
        with self._lock:
            conn = self._conectar()
            try:
                placeholders = ",".join("?" for _ in limpios)
                rows = conn.execute(
                    f"""
                    SELECT folio, mes, anio, consecutivo, estado, hash_pdf, pestana_edge, creado_en, actualizado_en
                    FROM historial_folios
                    WHERE hash_pdf IN ({placeholders})
                    ORDER BY
                        CASE estado
                            WHEN 'CONFIRMADO' THEN 1
                            WHEN 'PRELLENADO' THEN 2
                            ELSE 3
                        END,
                        actualizado_en DESC,
                        creado_en DESC;
                    """,
                    tuple(limpios),
                ).fetchall()
                resultado: dict[str, dict[str, Any]] = {}
                for r in rows:
                    h_key = str(r["hash_pdf"] or "").strip().lower()
                    if h_key and h_key not in resultado:
                        resultado[h_key] = dict(r)
                return resultado
            finally:
                conn.close()


_DEFAULT_DB_LOCK = threading.Lock()
_DEFAULT_DB: FolioDB | None = None


def get_db() -> FolioDB:
    global _DEFAULT_DB
    with _DEFAULT_DB_LOCK:
        if _DEFAULT_DB is None:
            _DEFAULT_DB = FolioDB()
        return _DEFAULT_DB


def verificar_folio(
    mes: Any,
    anio: Any,
    consecutivo: Any,
    registrar_alerta: bool = False,
) -> dict[str, Any]:
    return get_db().verificar_folio(mes, anio, consecutivo, registrar_alerta=registrar_alerta)


def registrar_folio(
    mes: Any,
    anio: Any,
    consecutivo: Any,
    estado: str = "PRELLENADO",
    hash_pdf: str = "",
    pestana_edge: str = "",
    detalle_operativo: str = "",
) -> dict[str, Any]:
    return get_db().registrar_folio(
        mes=mes,
        anio=anio,
        consecutivo=consecutivo,
        estado=estado,
        hash_pdf=hash_pdf,
        pestana_edge=pestana_edge,
        detalle_operativo=detalle_operativo,
    )


def obtener_bitacora_reciente(limite: int = 50) -> list[dict[str, Any]]:
    return get_db().obtener_bitacora_reciente(limite=limite)


def obtener_estados_folios(folios: list[str]) -> dict[str, dict[str, Any]]:
    return get_db().obtener_estados_folios(folios)


def obtener_registros_por_hashes(hashes: list[str]) -> dict[str, dict[str, Any]]:
    return get_db().obtener_registros_por_hashes(hashes)


def registrar_evento_bitacora(
    nivel: str,
    codigo_evento: str,
    folio_relacionado: str = "",
    detalle_operativo: str = "",
) -> dict[str, Any]:
    return get_db().registrar_evento_bitacora(
        nivel=nivel,
        codigo_evento=codigo_evento,
        folio_relacionado=folio_relacionado,
        detalle_operativo=detalle_operativo,
    )
