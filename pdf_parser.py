# -*- coding: utf-8 -*-
# Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
# Sistema de Asistencia para Captura SINBA — Uso administrativo interno autorizado.
# Prohibida su reproducción, redistribución o apropiación no autorizada.

from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path
import re
import unicodedata
from typing import Any
import uuid

import pymupdf


CATALOGO_TIPO_URGENCIA = [
    "1 - URGENCIA CALIFICADA",
    "2 - URGENCIA NO CALIFICADA",
]

CATALOGO_MOTIVO_ATENCION = [
    "1 - ACCIDENTES, ENVENENAMIENTO Y VIOLENCIAS",
    "2 - MÉDICA",
    "3 - GINECO-OBSTÉTRICA",
    "4 - PEDIÁTRICA",
]

CATALOGO_TIPO_CAMA = [
    "1 - CAMA DE OBSERVACIÓN",
    "2 - CAMA DE CHOQUE",
    "3 - SIN CAMA",
]

CATALOGO_ALTA_POR = [
    "1 - HOSPITALIZACIÓN",
    "2 - CONSULTA EXTERNA",
    "3 - TRASLADO A OTRA UNIDAD",
    "4 - DOMICILIO",
    "5 - DEFUNCIÓN",
    "6 - FUGA",
    "7 - VOLUNTAD PROPIA",
    "8 - OTRO",
]

CATALOGO_SI_NO = [
    "1 - SI",
    "2 - NO",
]

CATALOGO_SEXO = [
    "1 - MASCULINO",
    "2 - FEMENINO",
    "9 - SE IGNORA",
]

CATALOGO_LGBT = [
    "1 - SI",
    "2 - NO",
    "8 - NO APLICA",
    "9 - SE IGNORA",
]

CATALOGO_DERECHOHABIENCIA = [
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
]

CATALOGO_MUJER_EDAD_FERTIL = [
    "1 - EMBARAZO",
    "2 - PUERPERIO",
    "3 - NO ESTABA EMBARAZADA NI EN EL PUERPERIO",
    "8 - NO APLICA",
    "9 - SE IGNORA",
]

ENTIDADES_MEXICO = {
    "01": "01 - AGUASCALIENTES",
    "02": "02 - BAJA CALIFORNIA",
    "03": "03 - BAJA CALIFORNIA SUR",
    "04": "04 - CAMPECHE",
    "05": "05 - COAHUILA DE ZARAGOZA",
    "06": "06 - COLIMA",
    "07": "07 - CHIAPAS",
    "08": "08 - CHIHUAHUA",
    "09": "09 - CIUDAD DE MÉXICO",
    "10": "10 - DURANGO",
    "11": "11 - GUANAJUATO",
    "12": "12 - GUERRERO",
    "13": "13 - HIDALGO",
    "14": "14 - JALISCO",
    "15": "15 - MÉXICO",
    "16": "16 - MICHOACÁN DE OCAMPO",
    "17": "17 - MORELOS",
    "18": "18 - NAYARIT",
    "19": "19 - NUEVO LEÓN",
    "20": "20 - OAXACA",
    "21": "21 - PUEBLA",
    "22": "22 - QUERÉTARO",
    "23": "23 - QUINTANA ROO",
    "24": "24 - SAN LUIS POTOSÍ",
    "25": "25 - SINALOA",
    "26": "26 - SONORA",
    "27": "27 - TABASCO",
    "28": "28 - TAMAULIPAS",
    "29": "29 - TLAXCALA",
    "30": "30 - VERACRUZ DE IGNACIO DE LA LLAVE",
    "31": "31 - YUCATÁN",
    "32": "32 - ZACATECAS",
    "88": "88 - EXTRANJERO",
    "99": "99 - SE IGNORA",
}

CATALOGOS = {
    "tipo_urgencia": CATALOGO_TIPO_URGENCIA,
    "motivo_atencion": CATALOGO_MOTIVO_ATENCION,
    "tipo_cama": CATALOGO_TIPO_CAMA,
    "alta_por": CATALOGO_ALTA_POR,
    "si_no": CATALOGO_SI_NO,
    "sexo": CATALOGO_SEXO,
    "lgbt": CATALOGO_LGBT,
    "derechohabiencia": CATALOGO_DERECHOHABIENCIA,
    "mujer_edad_fertil": CATALOGO_MUJER_EDAD_FERTIL,
}

CURP_VALIDA_RE = re.compile(
    r"^[A-Z][AEIOUX][A-Z]{2}\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[HMX][A-Z]{2}[A-Z]{3}[A-Z0-9]\d$"
)
FECHA_HORA_RE = re.compile(r"(\d{2}/\d{2}/\d{4})(?:\s+(\d{1,2}:\d{2})(?::\d{2})?)?")
CIE_PRINCIPAL_RE = re.compile(
    r"\b([A-Z]\d{2}(?:\.?[A-Z0-9])?)\s+(.+?)\s*\[PRINCIPAL\]",
    re.IGNORECASE | re.DOTALL,
)
CIE_FALLBACK_RE = re.compile(
    r"^\s*(?:\d+[\.\)\-]\s*)?(?:DX\.?\s*\d*\s*[:\-]?\s*)?([A-Z]\d{2}(?:\.?[A-Z0-9])?)\s*(?:[-–:]\s*|\s+)([A-ZÁÉÍÓÚÑ0-9 ,.;:()/\-\[\]]{3,})",
    re.IGNORECASE,
)
CIE_CODE_STRICT_RE = re.compile(r"^[A-Z]\d{2}[A-Z0-9]?$")
CIE_INLINE_SPLIT_RE = re.compile(
    r"(?=(?<![A-Z0-9])[A-Z]\d{2}(?:\.?[A-Z0-9])?\s+(?:[-–:]\s*)?[A-ZÁÉÍÓÚÑ]{3,})"
)

MAX_DIAGNOSTICOS_CIE = 5

_NN_NOMBRE_RE = re.compile(
    r"^(?:N\.?\s*N\.?|DESCONOCID[OA](?:\s+N\.?\s*N\.?)?|NO\s+IDENTIFICAD[OA]|SIN\s+IDENTIFICAR|"
    r"SIN\s+NOMBRE|SIN\s+DATOS|PACIENTE\s+DESCONOCID[OA]|PACIENTE\s+N\.?\s*N\.?|INCONSCIENTE|"
    r"IGNORAD[OA]|SE\s+IGNORA|X{2,}(?:\s+X{2,})*)$",
    re.IGNORECASE,
)

CAMPOS_PENDIENTES_NN_VALIDOS = {
    "paciente",
    "fecha_nacimiento",
    "edad",
    "sexo",
    "entidad_nacimiento",
    "derechohabiencia",
    "lgbt",
    "domicilio.entidad",
    "domicilio.municipio",
    "domicilio.localidad",
    "domicilio.nombre_vialidad",
    "domicilio.nombre_asentamiento",
    "fecha_ingreso",
    "hora_ingreso",
    "tipo_urgencia",
    "motivo_atencion",
    "tipo_cama",
    "alta_por",
    "medico",
    "cie10",
    "descripcion_cie",
}


def normalizar_texto(texto: str) -> str:
    s = unicodedata.normalize("NFKD", (texto or "").strip().upper())
    return "".join(c for c in s if not unicodedata.combining(c))


def limpiar_espacios(texto: str) -> str:
    return re.sub(r"\s+", " ", (texto or "")).strip()


def validar_curp_paciente(raw_curp: str) -> tuple[str, bool]:
    """
    Valida si la CURP del paciente es real o genérica/incompleta.
    Si está vacía, incompleta o contiene patrones de relleno (ej. XXXX999999XXXXXX99 / XXXX),
    devuelve ("", False).
    """
    limpia = re.sub(r"\s+", "", (raw_curp or "").strip().upper())
    if not limpia or len(limpia) != 18:
        return "", False
    if "XXXX" in limpia or "999999" in limpia or limpia.startswith("XXX") or limpia.endswith("XXXXXX99"):
        return "", False
    if not CURP_VALIDA_RE.match(limpia):
        return "", False
    return limpia, True


def normalizar_sexo(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return ""
    if re.match(r"^1\b", norm) or "MASCULIN" in norm or norm == "H":
        return "1 - MASCULINO"
    if re.match(r"^2\b", norm) or "FEMENIN" in norm or norm == "M":
        return "2 - FEMENINO"
    if re.match(r"^9\b", norm) or "IGNORA" in norm or "NO ESPECIF" in norm:
        return "9 - SE IGNORA"
    return limpiar_espacios(raw).upper()


def resolver_sexo_biologico(curp_valida: str, tiene_curp_valida: bool, sexo_pdf_raw: str) -> tuple[str, str]:
    """
    Regla de sexo biológico:
    - Si existe curp_paciente válida, toma la posición 11 (índice 10): H -> 1 - MASCULINO, M -> 2 - FEMENINO.
    - Si no hay CURP válida, usa el campo SEXO del PDF.
    """
    if tiene_curp_valida and len(curp_valida) >= 11:
        letra = curp_valida[10].upper()
        if letra == "H":
            return "1 - MASCULINO", "CURP"
        if letra == "M":
            return "2 - FEMENINO", "CURP"
    return normalizar_sexo(sexo_pdf_raw), "PDF"


def normalizar_entidad(raw: str) -> str:
    limpio = limpiar_espacios(raw)
    if not limpio:
        return ""
    norm = normalizar_texto(limpio)
    m_code = re.match(r"^(\d{1,2})\b", norm)
    if m_code:
        clave = m_code.group(1).zfill(2)
        if clave in ENTIDADES_MEXICO:
            return ENTIDADES_MEXICO[clave]
    for clave, etiqueta in ENTIDADES_MEXICO.items():
        nombre_ent = normalizar_texto(etiqueta.split("-", 1)[1])
        if norm == nombre_ent or norm in nombre_ent or nombre_ent in norm:
            return etiqueta
    return limpio.upper()


def normalizar_derechohabiencia(raw: str) -> str:
    limpio = limpiar_espacios(raw)
    if not limpio:
        return ""
    norm = normalizar_texto(limpio)
    reglas = [
        (r"^0\b", "NINGUN", "0 - NINGUNO"),
        (r"^1\b", "IMSS BIENESTAR", "8 - IMSS BIENESTAR"),
        (r"^8\b", "BIENESTAR", "8 - IMSS BIENESTAR"),
        (r"^1\b", "IMSS", "1 - IMSS"),
        (r"^2\b", "ISSSTE", "2 - ISSSTE"),
        (r"^3\b", "PEMEX", "3 - PEMEX"),
        (r"^4\b", "SEDENA", "4 - SEDENA"),
        (r"^5\b", "SEMAR", "5 - SEMAR"),
        (r"^99\b", "IGNORA", "99 - SE IGNORA"),
    ]
    # Evaluar primero IMSS BIENESTAR antes de IMSS
    if "BIENESTAR" in norm or re.match(r"^8\b", norm):
        return "8 - IMSS BIENESTAR"
    for pat, palabra, etiqueta in reglas:
        if palabra == "IMSS BIENESTAR":
            continue
        if re.search(pat, norm) or palabra in norm:
            return etiqueta
    # Formato estándar "N - TEXTO" si viene como "N TEXTO"
    m = re.match(r"^(\d+)\s*[- ]+\s*(.+)$", limpio.upper())
    if m:
        return f"{m.group(1)} - {limpiar_espacios(m.group(2))}"
    return limpio.upper()


def normalizar_lgbt(raw: str) -> str:
    limpio = limpiar_espacios(raw)
    if not limpio:
        return "2 - NO"
    norm = normalizar_texto(limpio)
    if re.match(r"^8\b", norm) or "NO APLICA" in norm:
        return "8 - NO APLICA"
    if re.match(r"^1\b", norm) or norm == "SI" or norm.startswith("SI "):
        return "1 - SI"
    if re.match(r"^2\b", norm) or norm == "NO" or norm.startswith("NO "):
        return "2 - NO"
    if re.match(r"^9\b", norm) or "IGNORA" in norm:
        return "9 - SE IGNORA"
    return limpio.upper()


def parsear_edad(raw: str) -> tuple[str, str, str]:
    limpio = limpiar_espacios(raw)
    if not limpio:
        return "", "", "AÑOS"
    m = re.match(r"^(\d+)\s*([a-zA-ZñÑ]+)?", limpio)
    if not m:
        return limpio, "", "AÑOS"
    num = m.group(1)
    suf = (m.group(2) or "A").upper()
    if suf.startswith("M"):
        unidad = "MESES"
    elif suf.startswith("D"):
        unidad = "DÍAS"
    elif suf.startswith("H"):
        unidad = "HORAS"
    else:
        unidad = "AÑOS"
    return limpio, num, unidad


def limpiar_vialidad_y_numero(raw: str) -> tuple[str, str]:
    """
    Limpia el formato CE@SSCH '<VIALIDAD> <NUM_EXT> - ,' o '<VIALIDAD> <NUM_EXT> - .'.
    Elimina únicamente el sufijo basura final ('- .', '- ,', '- <num_int> ,', '-', '.', ',')
    sin descartar ni truncar el nombre de la calle. Si solo hay signos, devuelve ('', '').
    """
    texto = limpiar_espacios(raw)
    if not texto:
        return "", ""

    # 1. Eliminar sufijo basura típico al final: '- .', '- ,', '- ..', '-'
    sin_cola = re.sub(r"\s*-\s*[.,;]*\s*$", "", texto)
    # 2. Si traía número interior seguido de coma/punto al final (ej. '403 - 403 ,' o '403 - 403 .')
    sin_cola = re.sub(r"\s*-\s*\d+[A-Z]?\s*[.,;]+\s*$", "", sin_cola, flags=re.IGNORECASE)
    sin_cola = sin_cola.rstrip(" .,;-").strip().upper()
    if not sin_cola or not re.search(r"[A-Z0-9]", sin_cola):
        return "", ""

    # Separar número exterior al final si existe (ej. 'C PRESERVERANCIA 1110' -> calle + '1110')
    m_num = re.match(r"^(.+?)\s+(\d+[A-Z]?|S/N)$", sin_cola)
    if m_num and re.search(r"[A-Z]", m_num.group(1)):
        return limpiar_espacios(m_num.group(1)), m_num.group(2).strip()
    return sin_cola, ""


def limpiar_codigo_postal(raw: str) -> str:
    dig = "".join(c for c in (raw or "") if c.isdigit())
    if len(dig) == 5 and dig != "00000":
        return dig
    return ""


def limpiar_telefono(raw: str) -> str:
    dig = "".join(c for c in (raw or "") if c.isdigit())
    if len(dig) >= 7 and set(dig) != {"0"}:
        return dig
    return ""


def limpiar_campo_domicilio(raw: str) -> str:
    texto = limpiar_espacios(raw)
    if not texto:
        return ""
    # Limpiar sufijos basura finales ('- .', '- ,') sin descartar texto válido como 'COL PROGRESO'
    texto = re.sub(r"\s*-\s*[.,;]*\s*$", "", texto)
    limpio = texto.rstrip(" .,;-").strip().upper()
    if not limpio or limpio in {"NINGUNO", "NINGUNA", "N/A", "S/N"}:
        return ""
    if not re.search(r"[A-Z0-9]", limpio):
        return ""
    return limpio


def extraer_mes_anio_de_fecha(fecha_str: str) -> tuple[str, str]:
    texto = (fecha_str or "").strip()
    if not texto:
        return "", ""
    sep = "/" if "/" in texto else ("-" if "-" in texto else "")
    if sep:
        partes = [p.strip() for p in texto.split(sep)]
        if len(partes) == 3 and all(p.isdigit() for p in partes):
            if len(partes[0]) == 4:
                return partes[1].zfill(2), partes[0][-2:]
            return partes[1].zfill(2), partes[2][-2:].zfill(2)
    digitos = "".join(c for c in texto if c.isdigit())
    if len(digitos) == 8:
        return digitos[2:4], digitos[6:8]
    return "", ""


def normalizar_mes_folio(mes: Any) -> str:
    dig = "".join(c for c in str(mes or "").strip() if c.isdigit())
    if not dig:
        return ""
    num = int(dig)
    if 1 <= num <= 12:
        return f"{num:02d}"
    return ""


def normalizar_anio_folio(anio: Any) -> str:
    dig = "".join(c for c in str(anio or "").strip() if c.isdigit())
    if not dig:
        return ""
    if len(dig) >= 4:
        return dig[-2:]
    return dig[-2:].zfill(2)


def resolver_mes_anio_folio(
    mes_folio: Any = None,
    anio_folio: Any = None,
    fecha_ingreso: str = "",
) -> tuple[str, str]:
    mm = normalizar_mes_folio(mes_folio)
    aa = normalizar_anio_folio(anio_folio)
    if not mm or not aa:
        f_mm, f_aa = extraer_mes_anio_de_fecha(fecha_ingreso)
        if not mm and f_mm:
            mm = f_mm
        if not aa and f_aa:
            aa = f_aa
    if not mm or not aa:
        ahora = datetime.now()
        if not mm:
            mm = f"{ahora.month:02d}"
        if not aa:
            aa = f"{ahora.year % 100:02d}"
    return mm, aa


def calcular_folio_estadistica(
    fecha_ingreso: str,
    consecutivo: int | str,
    mes_folio: str | int | None = None,
    anio_folio: str | int | None = None,
) -> str:
    """
    Calcula el folio de 8 dígitos para Estadística:
    {MM}{AA}0{consecutivo.zfill(3)} usando Mes (MM) y Año (AA) seleccionados
    (o fecha_ingreso / fecha actual como respaldo).
    Si consecutivo >= 1000, usa los 4 dígitos para mantener longitud de 8.
    NUNCA utiliza el folio impreso dentro del PDF.
    """
    digitos = "".join(c for c in str(consecutivo or "").strip() if c.isdigit())
    if not digitos:
        return ""
    num = int(digitos)
    if num <= 0:
        return ""

    mm, aa = resolver_mes_anio_folio(mes_folio, anio_folio, fecha_ingreso)

    if num < 1000:
        return f"{mm}{aa}0{str(num).zfill(3)}"
    return f"{mm}{aa}{str(num)[-4:].zfill(4)}"


def normalizar_hora_hhmm(hora_str: str) -> str:
    texto = (hora_str or "").strip()
    if not texto:
        return ""
    m = re.search(r"(\d{1,2}):(\d{2})", texto)
    if not m:
        return ""
    hh, mm = int(m.group(1)), int(m.group(2))
    if 0 <= hh <= 23 and 0 <= mm <= 59:
        return f"{hh:02d}:{mm:02d}"
    return ""


def calcular_alta_mas_30(fecha_ing: str, hora_ing: str) -> tuple[str, str]:
    hora_norm = normalizar_hora_hhmm(hora_ing)
    if not fecha_ing or not hora_norm:
        return fecha_ing, ""
    try:
        dt = datetime.strptime(f"{fecha_ing} {hora_norm}", "%d/%m/%Y %H:%M")
        dt_alta = dt + timedelta(minutes=30)
        return dt_alta.strftime("%d/%m/%Y"), dt_alta.strftime("%H:%M")
    except ValueError:
        return fecha_ing, ""


def normalizar_si_no(raw: str, default: str = "2 - NO") -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return default
    if re.match(r"^1\b", norm) or norm == "SI" or " SI" in norm or norm.startswith("SI "):
        return "1 - SI"
    if re.match(r"^2\b", norm) or norm == "NO" or " NO" in norm or norm.startswith("NO "):
        return "2 - NO"
    return default


def normalizar_tipo_urgencia(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return ""
    if "NO CALIFICADA" in norm or re.match(r"^2\b", norm):
        return "2 - URGENCIA NO CALIFICADA"
    if "CALIFICADA" in norm or re.match(r"^1\b", norm):
        return "1 - URGENCIA CALIFICADA"
    return limpiar_espacios(raw).upper()


def normalizar_motivo_atencion(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return ""
    if re.match(r"^1\b", norm) or "ACCIDENT" in norm or "VIOLENC" in norm or "ENVENEN" in norm:
        return "1 - ACCIDENTES, ENVENENAMIENTO Y VIOLENCIAS"
    if re.match(r"^2\b", norm) or "MEDICA" in norm:
        return "2 - MÉDICA"
    if re.match(r"^3\b", norm) or "GINECO" in norm or "OBSTET" in norm or "OBTETR" in norm:
        return "3 - GINECO-OBSTÉTRICA"
    if re.match(r"^4\b", norm) or "PEDIATR" in norm:
        return "4 - PEDIÁTRICA"
    return limpiar_espacios(raw).upper()


def normalizar_mujer_edad_fertil(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return ""
    if re.match(r"^3\b", norm) or "NO ESTABA" in norm:
        return "3 - NO ESTABA EMBARAZADA NI EN EL PUERPERIO"
    if re.match(r"^1\b", norm) or "EMBARAZ" in norm:
        return "1 - EMBARAZO"
    if re.match(r"^2\b", norm) or "PUERPER" in norm:
        return "2 - PUERPERIO"
    if re.match(r"^8\b", norm) or "NO APLICA" in norm:
        return "8 - NO APLICA"
    if re.match(r"^9\b", norm) or "IGNORA" in norm:
        return "9 - SE IGNORA"
    return limpiar_espacios(raw).upper()


def normalizar_semanas_gestacion(raw: str, mujer_edad_fertil: str = "") -> str:
    dig = "".join(c for c in str(raw or "") if c.isdigit())
    if not dig:
        return ""
    num = int(dig)
    if num <= 0:
        return ""
    mef_norm = normalizar_texto(mujer_edad_fertil)
    if mef_norm and not (mef_norm.startswith("1") or ("EMBARAZ" in mef_norm and "NO ESTABA" not in mef_norm)):
        # Si explícitamente no es embarazo, no arrastrar semanas residuales
        return ""
    return str(num)


def normalizar_tipo_cama(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return ""
    if re.match(r"^1\b", norm) or "OBSERVA" in norm:
        return "1 - CAMA DE OBSERVACIÓN"
    if re.match(r"^2\b", norm) or "CHOQUE" in norm:
        return "2 - CAMA DE CHOQUE"
    if re.match(r"^3\b", norm) or "SIN CAMA" in norm:
        return "3 - SIN CAMA"
    return limpiar_espacios(raw).upper()


def normalizar_alta_por(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return ""
    reglas = [
        (r"^1\b", "HOSPITALIZ", "1 - HOSPITALIZACIÓN"),
        (r"^2\b", "CONSULTA EXTERNA", "2 - CONSULTA EXTERNA"),
        (r"^3\b", "TRASLADO", "3 - TRASLADO A OTRA UNIDAD"),
        (r"^4\b", "DOMICILIO", "4 - DOMICILIO"),
        (r"^5\b", "DEFUNC", "5 - DEFUNCIÓN"),
        (r"^6\b", "FUGA", "6 - FUGA"),
        (r"^7\b", "VOLUNTAD", "7 - VOLUNTAD PROPIA"),
        (r"^8\b", "OTRO", "8 - OTRO"),
    ]
    for pat, palabra, etiqueta in reglas:
        if re.search(pat, norm) or palabra in norm:
            return etiqueta
    return limpiar_espacios(raw).upper()


def normalizar_hoja_violencia(raw: str) -> str:
    norm = normalizar_texto(raw)
    if not norm:
        return "NO"
    if norm.startswith("SI") or re.match(r"^1\b", norm):
        return "SI"
    if norm.startswith("NO") or re.match(r"^2\b", norm):
        return "NO"
    return norm


def _valor_en_bloques(blocks: list[tuple], patron: str, y_min: float = 0.0, y_max: float = 9999.0) -> str:
    rx = re.compile(patron, re.IGNORECASE | re.DOTALL)
    for b in blocks:
        y0 = b[1]
        if not (y_min <= y0 <= y_max):
            continue
        m = rx.search(b[4])
        if m:
            return limpiar_espacios(m.group(1))
    return ""


def normalizar_codigo_cie(raw: Any) -> str:
    texto = re.sub(r"\s+", "", str(raw or "").strip().upper()).replace(".", "")
    return texto[:10]


def _limpiar_descripcion_cie(raw: str) -> str:
    desc = str(raw or "")
    desc = re.sub(r"\s*NOTAS\s*:.*$", "", desc, flags=re.IGNORECASE | re.DOTALL)
    desc = re.sub(
        r"\s*\[(?:PRINCIPAL|SECUNDARI[OA]|OTR[OA]|ADICIONAL|COMORBILIDAD)\]\s*",
        " ",
        desc,
        flags=re.IGNORECASE,
    )
    desc = re.sub(r"\s+[-–:]\s*$", "", desc)
    return limpiar_espacios(desc).upper()[:350]


def normalizar_diagnosticos(
    raw_list: Any,
    cie_principal: str = "",
    desc_principal: str = "",
) -> list[dict[str, Any]]:
    """
    Normaliza hasta 5 diagnósticos CIE-10 deduplicados manteniendo sincronizado
    el diagnóstico principal en la posición 0.
    """
    cie_p = normalizar_codigo_cie(cie_principal)
    desc_p = _limpiar_descripcion_cie(desc_principal)

    items: list[dict[str, Any]] = []
    vistos: set[str] = set()

    if isinstance(raw_list, list):
        for entry in raw_list:
            if not isinstance(entry, dict):
                continue
            cod = normalizar_codigo_cie(entry.get("codigo") or entry.get("cie10") or "")
            desc = _limpiar_descripcion_cie(entry.get("descripcion") or entry.get("descripcion_cie") or "")
            if not cod or cod in vistos:
                continue
            vistos.add(cod)
            items.append(
                {
                    "codigo": cod,
                    "descripcion": desc,
                    "principal": bool(entry.get("principal")),
                }
            )
            if len(items) >= MAX_DIAGNOSTICOS_CIE:
                break

    # Mover diagnóstico marcado como principal a índice 0 si existe
    for idx, it in enumerate(items):
        if it.get("principal") and idx > 0:
            items.insert(0, items.pop(idx))
            break

    # Sincronizar con cie_principal / desc_principal si fueron provistos o editados
    if cie_p:
        if not items:
            items.append({"codigo": cie_p, "descripcion": desc_p, "principal": True})
        elif items[0]["codigo"] == cie_p:
            if desc_p:
                items[0]["descripcion"] = desc_p
        else:
            # Si cie_p ya estaba en otro índice, promoverlo; si es nuevo, actualizar posición 0
            existente_idx = next((i for i, it in enumerate(items) if it["codigo"] == cie_p), None)
            if existente_idx is not None:
                promovido = items.pop(existente_idx)
                if desc_p:
                    promovido["descripcion"] = desc_p
                items.insert(0, promovido)
            else:
                items[0] = {"codigo": cie_p, "descripcion": desc_p or items[0].get("descripcion", ""), "principal": True}
    elif items and desc_p and not items[0].get("descripcion"):
        items[0]["descripcion"] = desc_p

    items = items[:MAX_DIAGNOSTICOS_CIE]
    for i, it in enumerate(items):
        it["principal"] = i == 0
    return items


def _extraer_diagnosticos_de_texto(texto: str) -> list[dict[str, Any]]:
    if not (texto or "").strip():
        return []

    ruido_exacto = {
        "NINGUNA",
        "NINGUNO",
        "X",
        "AFECCIONES",
        "TRATADAS",
        "AFECCIONES TRATADAS",
        "NOTAS",
        "NOTAS:",
        "NO SOBRES",
        "NO SOBRES:",
        "IRAS",
        "IRAS:",
        "EDAS",
        "EDAS:",
    }
    prefijos_ignorar = (
        "CLUES",
        "CURP",
        "FOLIO",
        "SINBA",
        "NOMBRE",
        "FECHA",
        "MUJER EN EDAD",
        "SEMANAS DE GEST",
        "CAUSA EXTERNA",
        "LLENADO DE HOJA",
        "ENTIDAD FEDERATIVA",
        "MUNICIPIO",
        "LOCALIDAD",
        "CODIGO POSTAL",
        "TELEFONO",
        "MEDICO RESPONSABLE",
        "CEDULA PROFESIONAL",
        "ESPECIALIDAD",
        "PROCEDIMIENTOS",
        "MEDICAMENTOS",
    )
    med_re = re.compile(r"^\d+\s+[A-Z]{4,}.*\b(?:TABLETA|CAPSULA|SOLUCION|AMPOLLETA|JARABE|SUSPENSION|MG|ML)\b", re.IGNORECASE)

    candidatos: list[dict[str, Any]] = []
    vistos: set[str] = set()

    # Pre-segmentar por saltos de línea y separadores explícitos ; o |
    lineas_raw = re.split(r"[\r\n;|]+", texto)
    segmentos: list[str] = []
    for ln in lineas_raw:
        ln_clean = limpiar_espacios(ln)
        if not ln_clean:
            continue
        # Si vienen varios diagnósticos concatenados en una misma línea, dividir antes de cada nuevo código CIE-10
        partes = [limpiar_espacios(p) for p in CIE_INLINE_SPLIT_RE.split(ln_clean) if limpiar_espacios(p)]
        if len(partes) > 1:
            segmentos.extend(partes)
        else:
            segmentos.append(ln_clean)

    for seg in segmentos:
        seg_norm = normalizar_texto(seg)
        if not seg_norm or seg_norm in ruido_exacto:
            continue
        if any(seg_norm.startswith(pref) for pref in prefijos_ignorar):
            continue
        if med_re.match(seg_norm):
            continue

        es_principal = bool(re.search(r"\[PRINCIPAL\]", seg, re.IGNORECASE))
        m = CIE_FALLBACK_RE.match(seg)
        if not m:
            continue
        codigo = normalizar_codigo_cie(m.group(1))
        if not CIE_CODE_STRICT_RE.fullmatch(codigo):
            continue
        desc = _limpiar_descripcion_cie(m.group(2))
        if len(desc) < 3:
            continue
        if codigo in vistos:
            if es_principal:
                for prev in candidatos:
                    if prev["codigo"] == codigo:
                        prev["principal"] = True
                        if len(desc) > len(prev["descripcion"]):
                            prev["descripcion"] = desc
                        break
            continue
        vistos.add(codigo)
        candidatos.append(
            {
                "codigo": codigo,
                "descripcion": desc,
                "principal": es_principal,
            }
        )
        if len(candidatos) >= MAX_DIAGNOSTICOS_CIE:
            break

    # Promover el diagnóstico marcado [PRINCIPAL] a la posición 0 si existe
    for idx, it in enumerate(candidatos):
        if it.get("principal") and idx > 0:
            candidatos.insert(0, candidatos.pop(idx))
            break
    for i, it in enumerate(candidatos):
        it["principal"] = i == 0
    return candidatos


def _extraer_diagnosticos(blocks: list[tuple], full_text: str) -> list[dict[str, Any]]:
    """
    Extrae hasta 5 códigos CIE-10 (principal + hasta 4 adicionales) de la zona
    'AFECCIONES TRATADAS' de la Hoja Diaria de Urgencias.
    """
    y_causa = 434.0
    for b in blocks:
        if "CAUSA EXTERNA" in normalizar_texto(b[4]):
            y_causa = b[1]
            break

    y_inicio = 350.0
    for b in blocks:
        bn = normalizar_texto(b[4])
        if ("MUJER EN EDAD FERTIL" in bn or "SEMANAS DE GESTACION" in bn) and 280.0 <= b[1] < y_causa:
            y_inicio = max(y_inicio, b[3] - 2.0)

    candidatos_afeccion = [
        b[4]
        for b in blocks
        if y_inicio <= b[1] < y_causa and b[0] >= 40.0
    ]
    zona_texto = "\n".join(candidatos_afeccion)
    diags = _extraer_diagnosticos_de_texto(zona_texto)

    # Respaldo para hojas con coordenadas desplazadas o PDFs simplificados
    if not diags and full_text:
        texto_norm_idx = normalizar_texto(full_text)
        corte_fin = len(full_text)
        for marcador in ("CAUSA EXTERNA", "LLENADO DE HOJA", "MEDICAMENTOS", "PROCEDIMIENTOS", "MEDICO RESPONSABLE"):
            pos = texto_norm_idx.find(marcador)
            if pos >= 0:
                corte_fin = min(corte_fin, pos)
        corte_ini = 0
        for marcador_ini in ("NO SOBRES:", "AFECCIONES", "DIAGNOSTICO"):
            pos_i = texto_norm_idx.find(marcador_ini)
            if 0 <= pos_i < corte_fin:
                corte_ini = max(corte_ini, pos_i)
        recorte = full_text[corte_ini:corte_fin]
        diags = _extraer_diagnosticos_de_texto(recorte)

        if not diags:
            m = CIE_PRINCIPAL_RE.search(full_text)
            if m:
                codigo = normalizar_codigo_cie(m.group(1))
                desc = _limpiar_descripcion_cie(m.group(2))
                if codigo:
                    diags = [{"codigo": codigo, "descripcion": desc, "principal": True}]

    return diags[:MAX_DIAGNOSTICOS_CIE]


def _extraer_cie_principal(blocks: list[tuple], full_text: str) -> tuple[str, str]:
    diags = _extraer_diagnosticos(blocks, full_text)
    if diags:
        return diags[0]["codigo"], diags[0]["descripcion"]
    return "", ""


def detectar_paciente_desconocido(registro: dict[str, Any]) -> bool:
    """Detecta si el expediente corresponde a un paciente desconocido/inconsciente ('NN' / sin datos)."""
    if registro.get("es_paciente_desconocido"):
        return True
    nombre = normalizar_texto(str(registro.get("paciente") or ""))
    if not nombre:
        return not bool(registro.get("tiene_curp_valida")) and not bool(registro.get("fecha_nacimiento"))
    if _NN_NOMBRE_RE.fullmatch(nombre):
        return True
    tokens = set(re.findall(r"[A-Z]+", nombre))
    if "DESCONOCIDO" in tokens or "DESCONOCIDA" in tokens or "INCONSCIENTE" in tokens:
        return True
    if nombre in {"NN", "N N", "N.N", "N.N."} or nombre.startswith("NN ") or nombre.endswith(" NN"):
        return True
    return False


def aplicar_perfil_paciente_desconocido(
    registro: dict[str, Any],
    activar: bool = True,
    confirmar_campos: list[str] | None = None,
) -> dict[str, Any]:
    """
    Activa o desactiva el perfil rápido para pacientes desconocidos/inconscientes ('NN' / sin datos):
    - Prellena campos administrativos estándar según lineamientos SINBA.
    - Marca en campos_pendientes_confirmar (amarillo en UI) los campos que el personal debe confirmar.
    """
    reg = dict(registro)

    if confirmar_campos is not None:
        confirmados = {str(c).strip() for c in confirmar_campos if str(c).strip()}
        prev_pend = [
            c for c in (reg.get("campos_pendientes_confirmar") or [])
            if c in CAMPOS_PENDIENTES_NN_VALIDOS and c not in confirmados
        ]
        reg["campos_pendientes_confirmar"] = prev_pend
        return aplicar_reglas_y_validar(reg)

    if not activar:
        reg["es_paciente_desconocido"] = False
        reg["campos_pendientes_confirmar"] = []
        return aplicar_reglas_y_validar(reg)

    reg["es_paciente_desconocido"] = True
    pendientes: list[str] = []

    def _marcar(clave: str) -> None:
        if clave in CAMPOS_PENDIENTES_NN_VALIDOS and clave not in pendientes:
            pendientes.append(clave)

    # Identificación administrativa estándar para paciente NN / inconsciente
    nombre_act = limpiar_espacios(str(reg.get("paciente") or "")).upper()
    if not nombre_act or detectar_paciente_desconocido({"paciente": nombre_act}):
        reg["paciente"] = "DESCONOCIDO NN"
    _marcar("paciente")

    # Sin CURP válida para NN
    curp_limpia, curp_ok = validar_curp_paciente(reg.get("curp_paciente", ""))
    if not curp_ok:
        reg["curp_paciente"] = ""
        reg["tiene_curp_valida"] = False

    if not limpiar_espacios(str(reg.get("fecha_nacimiento") or "")):
        _marcar("fecha_nacimiento")
    if not limpiar_espacios(str(reg.get("edad") or "")):
        _marcar("edad")

    if not limpiar_espacios(str(reg.get("sexo") or "")):
        reg["sexo"] = "9 - SE IGNORA"
        reg["sexo_pdf"] = "9 - SE IGNORA"
        _marcar("sexo")
    elif str(reg.get("sexo") or "").startswith("9"):
        _marcar("sexo")

    if not limpiar_espacios(str(reg.get("entidad_nacimiento") or "")):
        reg["entidad_nacimiento"] = "99 - SE IGNORA"
        _marcar("entidad_nacimiento")
    elif str(reg.get("entidad_nacimiento") or "").startswith("99"):
        _marcar("entidad_nacimiento")

    dh_act = limpiar_espacios(str(reg.get("derechohabiencia") or "")).upper()
    if not dh_act or dh_act.startswith("0") or dh_act.startswith("99"):
        reg["derechohabiencia"] = "99 - SE IGNORA"
        _marcar("derechohabiencia")

    reg["lgbt"] = "9 - SE IGNORA"
    _marcar("lgbt")

    if not limpiar_espacios(str(reg.get("indigena") or "")):
        reg["indigena"] = "2 - NO"
    if not limpiar_espacios(str(reg.get("afromexicano") or "")):
        reg["afromexicano"] = "2 - NO"
    if not limpiar_espacios(str(reg.get("atencion_prehospitalaria") or "")):
        reg["atencion_prehospitalaria"] = "2 - NO"
    if not limpiar_espacios(str(reg.get("traslado_transitorio") or "")):
        reg["traslado_transitorio"] = "2 - NO"

    # Domicilio administrativo estándar ("SE IGNORA") marcando cada dato pendiente de confirmar
    dom = dict(reg.get("domicilio") or {})
    defaults_dom = {
        "entidad": ("99 - SE IGNORA", "domicilio.entidad"),
        "municipio": ("SE IGNORA", "domicilio.municipio"),
        "localidad": ("SE IGNORA", "domicilio.localidad"),
        "nombre_vialidad": ("SE IGNORA", "domicilio.nombre_vialidad"),
        "nombre_asentamiento": ("SE IGNORA", "domicilio.nombre_asentamiento"),
    }
    for campo_d, (val_def, clave_pend) in defaults_dom.items():
        actual_d = limpiar_espacios(str(dom.get(campo_d) or "")).upper()
        if not actual_d or "IGNORA" in actual_d:
            dom[campo_d] = val_def
            _marcar(clave_pend)
    if not limpiar_espacios(str(dom.get("numero_exterior") or "")):
        dom["numero_exterior"] = "S/N"
    reg["domicilio"] = dom

    # Estancia: prellenar solo si faltan y marcar en amarillo para confirmación clínica
    ahora = datetime.now()
    if not limpiar_espacios(str(reg.get("fecha_ingreso") or "")):
        reg["fecha_ingreso"] = ahora.strftime("%d/%m/%Y")
        _marcar("fecha_ingreso")
    if not limpiar_espacios(str(reg.get("hora_ingreso") or "")):
        reg["hora_ingreso"] = ahora.strftime("%H:%M")
        _marcar("hora_ingreso")
    if (not reg.get("fecha_alta") or not reg.get("hora_alta")) and reg.get("fecha_ingreso") and reg.get("hora_ingreso"):
        reg["fecha_alta"], reg["hora_alta"] = calcular_alta_mas_30(reg["fecha_ingreso"], reg["hora_ingreso"])
        reg["alta_calculada_auto"] = True

    if not limpiar_espacios(str(reg.get("tipo_urgencia") or "")):
        reg["tipo_urgencia"] = "1 - URGENCIA CALIFICADA"
        _marcar("tipo_urgencia")
    if not limpiar_espacios(str(reg.get("motivo_atencion") or "")):
        reg["motivo_atencion"] = "2 - MÉDICA"
        _marcar("motivo_atencion")
    if not limpiar_espacios(str(reg.get("tipo_cama") or "")):
        reg["tipo_cama"] = "1 - CAMA DE OBSERVACIÓN"
        _marcar("tipo_cama")
    if not limpiar_espacios(str(reg.get("alta_por") or "")):
        _marcar("alta_por")
    if not limpiar_espacios(str(reg.get("medico") or "")):
        _marcar("medico")
    if not limpiar_espacios(str(reg.get("cie10") or "")):
        _marcar("cie10")
    if not limpiar_espacios(str(reg.get("descripcion_cie") or "")):
        _marcar("descripcion_cie")

    reg["campos_pendientes_confirmar"] = pendientes
    return aplicar_reglas_y_validar(reg)


def crear_registro_paciente_nn(
    consecutivo: int,
    mes_folio: str | int | None = None,
    anio_folio: str | int | None = None,
    numero_pagina: int = 1,
) -> dict[str, Any]:
    """Crea un expediente rápido nuevo con el perfil administrativo estándar de Paciente NN."""
    mm, aa = resolver_mes_anio_folio(mes_folio, anio_folio)
    base = {
        "id": f"nn{numero_pagina}_{uuid.uuid4().hex[:8]}",
        "pagina": numero_pagina,
        "archivo_pdf": "Perfil rápido Paciente NN",
        "consecutivo": int(consecutivo),
        "mes_folio": mm,
        "anio_folio": aa,
        "folio": "",
        "paciente": "DESCONOCIDO NN",
        "curp_paciente": "",
        "curp_paciente_raw": "",
        "tiene_curp_valida": False,
        "fecha_nacimiento": "",
        "entidad_nacimiento": "99 - SE IGNORA",
        "edad": "",
        "edad_numero": "",
        "edad_unidad": "AÑOS",
        "sexo": "9 - SE IGNORA",
        "sexo_pdf": "9 - SE IGNORA",
        "sexo_fuente": "PDF",
        "derechohabiencia": "99 - SE IGNORA",
        "lgbt": "9 - SE IGNORA",
        "domicilio": {
            "entidad": "99 - SE IGNORA",
            "municipio": "SE IGNORA",
            "localidad": "SE IGNORA",
            "codigo_postal": "",
            "nombre_vialidad": "SE IGNORA",
            "numero_exterior": "S/N",
            "nombre_asentamiento": "SE IGNORA",
            "telefono": "",
        },
        "medico": "",
        "curp_medico": "",
        "cedula_medico": "",
        "fecha_ingreso": "",
        "hora_ingreso": "",
        "fecha_alta": "",
        "hora_alta": "",
        "alta_calculada_auto": False,
        "tipo_urgencia": "",
        "motivo_atencion": "",
        "tipo_cama": "",
        "mujer_edad_fertil": "",
        "semanas_gestacion": "",
        "traslado_transitorio": "2 - NO",
        "atencion_prehospitalaria": "2 - NO",
        "alta_por": "",
        "indigena": "2 - NO",
        "afromexicano": "2 - NO",
        "cie10": "",
        "descripcion_cie": "",
        "diagnosticos": [],
        "causa_externa_pdf": "",
        "hoja_violencia_lesion": "NO",
        "estado": "Pendiente",
        "es_paciente_desconocido": True,
        "campos_pendientes_confirmar": [],
        "auditoria_ia": None,
        "ultimo_llenado": None,
    }
    return aplicar_perfil_paciente_desconocido(base, activar=True)


def _extraer_medico_y_curp(blocks: list[tuple], full_text: str) -> tuple[str, str, str]:
    medico = ""
    curp_medico = ""
    cedula = ""

    bloques_pie = [
        b for b in blocks
        if "MEDICO RESPONSABLE" in normalizar_texto(b[4]) or b[1] >= 700.0
    ]
    texto_pie = "\n".join(b[4] for b in bloques_pie)

    m_med = re.search(r"M[ÉE]DICO\s+RESPONSABLE\s*:\s*([^\n]+)", texto_pie, re.IGNORECASE)
    if not m_med:
        m_med = re.search(r"M[ÉE]DICO\s+RESPONSABLE\s*:\s*([^\n]+)", full_text, re.IGNORECASE)
    if m_med:
        medico = limpiar_espacios(m_med.group(1)).upper()

    m_curp = re.search(r"CURP\s*:\s*([A-Z0-9]{10,18})", texto_pie, re.IGNORECASE)
    if m_curp:
        curp_medico = m_curp.group(1).strip().upper()
    else:
        pos_causa = normalizar_texto(full_text).find("CAUSA EXTERNA")
        cola = full_text[pos_causa:] if pos_causa >= 0 else ""
        m_curp2 = re.search(r"CURP\s*:\s*([A-Z0-9]{10,18})", cola, re.IGNORECASE)
        if m_curp2:
            curp_medico = m_curp2.group(1).strip().upper()

    m_ced = re.search(r"C[ÉE]DULA\s+PROFESIONAL\s*:\s*([A-Z0-9\-]+)", texto_pie, re.IGNORECASE)
    if m_ced:
        cedula = m_ced.group(1).strip().upper()

    return medico, curp_medico, cedula


def evaluar_domicilio(dom: dict[str, Any]) -> tuple[list[str], bool]:
    etiquetas = [
        ("entidad", "Entidad de residencia"),
        ("municipio", "Municipio"),
        ("localidad", "Localidad"),
        ("codigo_postal", "Código Postal"),
        ("nombre_vialidad", "Nombre de vialidad"),
        ("nombre_asentamiento", "Nombre de asentamiento"),
    ]
    faltantes = [et for clave, et in etiquetas if not limpiar_espacios(str(dom.get(clave) or ""))]
    return faltantes, len(faltantes) == 0


def aplicar_reglas_y_validar(
    registro: dict[str, Any],
    folios_duplicados: set[str] | None = None,
    mes_folio: str | int | None = None,
    anio_folio: str | int | None = None,
) -> dict[str, Any]:
    """
    Normaliza campos demográficos, domicilio y estancia; valida CURP del paciente,
    aplica regla de sexo biológico (prioridad CURP pos. 11), recalcula folio Estadística
    con la fórmula dinámica {MM}{AA}0{consecutivo} (ignorando FOLIO del PDF),
    aplica regla Causa Externa (S/T/U/V) y genera alertas.
    """
    reg = dict(registro)

    # Textos en MAYÚSCULAS
    for campo in ("paciente", "medico", "curp_medico", "cie10", "descripcion_cie", "causa_externa_pdf"):
        if isinstance(reg.get(campo), str):
            reg[campo] = limpiar_espacios(reg[campo]).upper()

    # Validación de CURP del paciente (limpia genéricas tipo XXXX999999XXXXXX99)
    curp_pac_limpia, tiene_curp_valida = validar_curp_paciente(reg.get("curp_paciente", ""))
    reg["curp_paciente"] = curp_pac_limpia
    reg["tiene_curp_valida"] = tiene_curp_valida

    # Regla de sexo biológico: prioridad posición 11 de CURP válida; si no, campo SEXO del PDF
    sexo_resuelto, sexo_fuente = resolver_sexo_biologico(
        curp_pac_limpia,
        tiene_curp_valida,
        reg.get("sexo_pdf") or reg.get("sexo") or "",
    )
    reg["sexo"] = sexo_resuelto
    reg["sexo_fuente"] = sexo_fuente

    # Demográficos del paciente
    reg["entidad_nacimiento"] = normalizar_entidad(reg.get("entidad_nacimiento", ""))
    reg["derechohabiencia"] = normalizar_derechohabiencia(reg.get("derechohabiencia", "")) or "99 - SE IGNORA"
    reg["lgbt"] = normalizar_lgbt(reg.get("lgbt", "2 - NO"))
    edad_raw, edad_num, edad_uni = parsear_edad(reg.get("edad", ""))
    reg["edad"] = edad_raw
    reg["edad_numero"] = edad_num
    reg["edad_unidad"] = edad_uni

    # Domicilio estructurado (sin inventar valores faltantes)
    dom_in = reg.get("domicilio") if isinstance(reg.get("domicilio"), dict) else {}
    dom = {
        "entidad": normalizar_entidad(dom_in.get("entidad", "")),
        "municipio": limpiar_campo_domicilio(dom_in.get("municipio", "")),
        "localidad": limpiar_campo_domicilio(dom_in.get("localidad", "")),
        "codigo_postal": limpiar_codigo_postal(dom_in.get("codigo_postal", "")),
        "nombre_vialidad": limpiar_campo_domicilio(dom_in.get("nombre_vialidad", "")),
        "numero_exterior": limpiar_espacios(str(dom_in.get("numero_exterior") or "")).upper(),
        "nombre_asentamiento": limpiar_campo_domicilio(dom_in.get("nombre_asentamiento", "")),
        "telefono": limpiar_telefono(dom_in.get("telefono", "")),
    }
    dom_faltantes, dom_completo = evaluar_domicilio(dom)
    reg["domicilio"] = dom
    reg["domicilio_faltantes"] = dom_faltantes
    reg["domicilio_completo"] = dom_completo

    # Estrategia esperada del flujo Paciente (Beta)
    if tiene_curp_valida:
        reg["estrategia_paciente"] = "Búsqueda por CURP (respaldo Nombre + F. Nac.)"
    else:
        reg["estrategia_paciente"] = "Búsqueda directa por Nombre + F. Nac. (sin CURP válida)"

    # Normalizar dropdowns de estancia
    reg["tipo_urgencia"] = normalizar_tipo_urgencia(reg.get("tipo_urgencia", ""))
    reg["motivo_atencion"] = normalizar_motivo_atencion(reg.get("motivo_atencion", ""))
    reg["tipo_cama"] = normalizar_tipo_cama(reg.get("tipo_cama", ""))
    reg["alta_por"] = normalizar_alta_por(reg.get("alta_por", ""))
    reg["mujer_edad_fertil"] = normalizar_mujer_edad_fertil(reg.get("mujer_edad_fertil", ""))
    reg["semanas_gestacion"] = normalizar_semanas_gestacion(
        reg.get("semanas_gestacion", ""),
        reg["mujer_edad_fertil"],
    )
    reg["traslado_transitorio"] = normalizar_si_no(reg.get("traslado_transitorio", ""), "2 - NO")
    reg["atencion_prehospitalaria"] = normalizar_si_no(reg.get("atencion_prehospitalaria", ""), "2 - NO")
    reg["indigena"] = normalizar_si_no(reg.get("indigena", ""), "2 - NO")
    reg["afromexicano"] = normalizar_si_no(reg.get("afromexicano", ""), "2 - NO")
    reg["hoja_violencia_lesion"] = normalizar_hoja_violencia(reg.get("hoja_violencia_lesion", "NO"))

    reg["hora_ingreso"] = normalizar_hora_hhmm(reg.get("hora_ingreso", ""))
    reg["hora_alta"] = normalizar_hora_hhmm(reg.get("hora_alta", ""))

    # Folio de Estadística ({MM}{AA}0{consecutivo.zfill(3)})
    consec_raw = reg.get("consecutivo")
    consec_digits = "".join(c for c in str(consec_raw or "") if c.isdigit())
    reg["consecutivo"] = int(consec_digits) if consec_digits else 0
    mm_eff, aa_eff = resolver_mes_anio_folio(
        mes_folio if mes_folio not in (None, "") else reg.get("mes_folio"),
        anio_folio if anio_folio not in (None, "") else reg.get("anio_folio"),
        reg.get("fecha_ingreso", ""),
    )
    reg["mes_folio"] = mm_eff
    reg["anio_folio"] = aa_eff
    reg["folio"] = calcular_folio_estadistica(
        reg.get("fecha_ingreso", ""),
        reg["consecutivo"],
        mes_folio=mm_eff,
        anio_folio=aa_eff,
    )

    # Normalización de múltiples diagnósticos (hasta 5 códigos CIE-10)
    diags_norm = normalizar_diagnosticos(
        reg.get("diagnosticos"),
        cie_principal=reg.get("cie10", ""),
        desc_principal=reg.get("descripcion_cie", ""),
    )
    reg["diagnosticos"] = diags_norm
    reg["total_diagnosticos"] = len(diags_norm)
    reg["tiene_multiples_diagnosticos"] = len(diags_norm) > 1
    if diags_norm:
        reg["cie10"] = diags_norm[0]["codigo"]
        if diags_norm[0]["descripcion"]:
            reg["descripcion_cie"] = diags_norm[0]["descripcion"]

    # Detección y metadatos de paciente desconocido / inconsciente ("NN")
    es_nn = bool(reg.get("es_paciente_desconocido"))
    reg["es_paciente_desconocido"] = es_nn
    reg["posible_paciente_nn"] = detectar_paciente_desconocido(reg)
    pend_raw = reg.get("campos_pendientes_confirmar")
    if isinstance(pend_raw, list):
        reg["campos_pendientes_confirmar"] = [
            str(c).strip()
            for c in dict.fromkeys(pend_raw)
            if str(c).strip() in CAMPOS_PENDIENTES_NN_VALIDOS
        ]
    else:
        reg["campos_pendientes_confirmar"] = []

    # Regla de Causa Externa (Capítulos S, T, U, V)
    cie10 = reg.get("cie10", "")
    es_stuv = cie10.startswith(("S", "T", "U", "V"))
    ce_actual = reg.get("causa_externa") if isinstance(reg.get("causa_externa"), dict) else {}
    if es_stuv:
        reg["requiere_causa_externa"] = True
        reg["causa_externa"] = {
            "aplica": True,
            "codigo_cie": (ce_actual.get("codigo_cie") or "X589").strip().upper(),
            "descripcion": (ce_actual.get("descripcion") or "SE DESCONOCE").strip().upper(),
            "folio_lesion": (ce_actual.get("folio_lesion") or "9999").strip().upper(),
            "texto_pdf": reg.get("causa_externa_pdf", ""),
        }
    else:
        reg["requiere_causa_externa"] = False
        reg["causa_externa"] = {
            "aplica": False,
            "codigo_cie": "",
            "descripcion": "",
            "folio_lesion": "",
            "texto_pdf": reg.get("causa_externa_pdf", ""),
        }

    # Validaciones y alertas
    alertas: list[dict[str, str]] = []
    faltantes: list[str] = []

    obligatorios = [
        ("folio", "Folio de Estadística (8 dígitos)"),
        ("medico", "Médico responsable"),
        ("fecha_ingreso", "Fecha de ingreso"),
        ("hora_ingreso", "Hora de ingreso"),
        ("fecha_alta", "Fecha de alta"),
        ("hora_alta", "Hora de alta"),
        ("tipo_urgencia", "Tipo de urgencia"),
        ("motivo_atencion", "Motivo de atención"),
        ("tipo_cama", "Tipo de cama"),
        ("alta_por", "Alta por (enviado a)"),
        ("cie10", "Código CIE-10 principal"),
        ("descripcion_cie", "Descripción de la afección principal"),
    ]
    for clave, etiqueta in obligatorios:
        val = str(reg.get(clave) or "").strip()
        if not val:
            faltantes.append(etiqueta)
            alertas.append({
                "nivel": "error",
                "codigo": f"FALTA_{clave.upper()}",
                "mensaje": f"Falta campo obligatorio: {etiqueta}.",
            })

    if reg["folio"] and (len(reg["folio"]) != 8 or not reg["folio"].isdigit()):
        faltantes.append("Folio de 8 dígitos válido")
        alertas.append({
            "nivel": "error",
            "codigo": "FOLIO_INVALIDO",
            "mensaje": f"El folio calculado '{reg['folio']}' no tiene 8 dígitos.",
        })

    if folios_duplicados and reg["folio"] and reg["folio"] in folios_duplicados:
        alertas.append({
            "nivel": "error",
            "codigo": "FOLIO_DUPLICADO",
            "mensaje": f"Folio duplicado ({reg['folio']}): ajusta el consecutivo para evitar colisión.",
        })

    # Alertas del apartado de Paciente (CURP / Domicilio)
    if not tiene_curp_valida:
        raw_orig = reg.get("curp_paciente_raw", "")
        detalle = f" (en PDF venía genérica '{raw_orig}')" if raw_orig else ""
        alertas.append({
            "nivel": "warning",
            "codigo": "PACIENTE_SIN_CURP",
            "mensaje": f"Paciente sin CURP válida{detalle}: se buscará por Nombre + Fecha de nacimiento ({reg.get('fecha_nacimiento') or 'sin fecha'}).",
        })

    if not dom_completo:
        alertas.append({
            "nivel": "warning",
            "codigo": "DOMICILIO_INCOMPLETO",
            "mensaje": (
                f"Faltan datos de domicilio en el PDF ({', '.join(dom_faltantes)}). "
                "Si el paciente es nuevo o SINBA los pide, el bot se detendrá para captura manual sin inventarlos."
            ),
        })

    if not reg.get("curp_medico"):
        alertas.append({
            "nivel": "warning",
            "codigo": "SIN_CURP_MEDICO",
            "mensaje": "No se detectó CURP del médico; se buscará por nombre en SINBA.",
        })

    if reg.get("mujer_edad_fertil") == "1 - EMBARAZO" and not reg.get("semanas_gestacion"):
        alertas.append({
            "nivel": "warning",
            "codigo": "EMBARAZO_SIN_SEMANAS",
            "mensaje": "Mujer en edad fértil marcada como '1 - EMBARAZO', pero faltan las Semanas de gestación.",
        })

    if reg.get("alta_calculada_auto"):
        alertas.append({
            "nivel": "info",
            "codigo": "ALTA_AUTO_30M",
            "mensaje": "Sin fecha/hora de alta en el PDF: se calculó ingreso + 30 min según regla SINBA.",
        })

    if reg.get("fecha_ingreso") and reg.get("hora_ingreso") and reg.get("fecha_alta") and reg.get("hora_alta"):
        try:
            dt_ing = datetime.strptime(f"{reg['fecha_ingreso']} {reg['hora_ingreso']}", "%d/%m/%Y %H:%M")
            dt_alt = datetime.strptime(f"{reg['fecha_alta']} {reg['hora_alta']}", "%d/%m/%Y %H:%M")
            if dt_alt < dt_ing:
                alertas.append({
                    "nivel": "warning",
                    "codigo": "ALTA_ANTERIOR_INGRESO",
                    "mensaje": "La fecha/hora de alta es anterior a la fecha/hora de ingreso.",
                })
        except ValueError:
            alertas.append({
                "nivel": "warning",
                "codigo": "FECHA_FORMATO",
                "mensaje": "Revisa el formato de fecha/hora (esperado DD/MM/AAAA y HH:MM).",
            })

    if es_stuv:
        alertas.append({
            "nivel": "info",
            "codigo": "CAUSA_EXTERNA_ACTIVA",
            "mensaje": (
                f"CIE-10 '{cie10}' inicia con {cie10[0]}: Causa Externa activada "
                f"({reg['causa_externa']['codigo_cie']} / {reg['causa_externa']['descripcion']} / {reg['causa_externa']['folio_lesion']})."
            ),
        })
        if reg.get("motivo_atencion") == "2 - MÉDICA":
            alertas.append({
                "nivel": "warning",
                "codigo": "STUV_CON_MOTIVO_MEDICA",
                "mensaje": (
                    f"Diagnóstico de lesión ({cie10}) registrado con Motivo '2 - MÉDICA' en la hoja. "
                    "Verifica si corresponde '1 - ACCIDENTES, ENVENENAMIENTO Y VIOLENCIAS'."
                ),
            })
        if reg.get("hoja_violencia_lesion") == "NO":
            alertas.append({
                "nivel": "warning",
                "codigo": "STUV_HOJA_LESION_NO",
                "mensaje": (
                    f"La hoja marca 'Violencia/Lesión: NO', pero CIE-10 '{cie10}' exige Causa Externa en SINBA (X589 / SE DESCONOCE / 9999)."
                ),
            })
    elif reg.get("hoja_violencia_lesion") == "SI":
        alertas.append({
            "nivel": "warning",
            "codigo": "LESION_SI_SIN_STUV",
            "mensaje": (
                f"La hoja marca 'Violencia/Lesión: SI', pero el CIE-10 '{cie10}' no empieza con S, T, U o V."
            ),
        })

    if reg.get("tiene_multiples_diagnosticos"):
        cods_str = ", ".join(d["codigo"] for d in reg["diagnosticos"])
        alertas.append({
            "nivel": "warning",
            "codigo": "MULTIPLES_DIAGNOSTICOS",
            "mensaje": (
                f"Múltiples diagnósticos detectados ({len(reg['diagnosticos'])} códigos CIE-10: {cods_str}). "
                "Capture los diagnósticos adicionales manualmente en SINBA para no registrar solo el primero."
            ),
        })

    if reg.get("es_paciente_desconocido"):
        n_pend = len(reg.get("campos_pendientes_confirmar") or [])
        alertas.append({
            "nivel": "warning",
            "codigo": "PACIENTE_DESCONOCIDO_NN",
            "mensaje": (
                f"Perfil Paciente NN / Desconocido activo ({n_pend} campo(s) marcados en amarillo para confirmar). "
                "Verifique identidad, edad/sexo, domicilio y egreso antes de guardar en SINBA."
            ),
        })
    elif reg.get("posible_paciente_nn"):
        alertas.append({
            "nivel": "warning",
            "codigo": "POSIBLE_PACIENTE_NN",
            "mensaje": (
                "Expediente detectado como posible paciente desconocido/inconsciente ('NN'). "
                "Puede activar el perfil rápido NN para prellenar campos administrativos estándar."
            ),
        })

    if reg.get("ya_registrado_hash_db"):
        fol_prev = reg.get("folio_previo_db") or "previo"
        est_prev = reg.get("estado_previo_db") or "REGISTRADO"
        alertas.append({
            "nivel": "info",
            "codigo": "HASH_PDF_YA_REGISTRADO",
            "mensaje": (
                f"Este documento coincide con un hash_pdf ya registrado en SQLite "
                f"(folio {fol_prev}, estado {est_prev})."
            ),
        })

    reg["faltantes"] = faltantes
    reg["alertas"] = alertas

    # Actualizar estado preservando 'Llenado' y 'Requiere revisión manual'
    estado_prev = reg.get("estado", "")
    tiene_errores = any(a["nivel"] == "error" for a in alertas)
    tiene_advertencias_urgencia = any(
        a["nivel"] == "warning" and a["codigo"] not in {"PACIENTE_SIN_CURP", "DOMICILIO_INCOMPLETO"}
        for a in alertas
    )
    if tiene_errores:
        reg["estado"] = "Pendiente"
    elif reg.get("pausado_en_paciente") and estado_prev == "Requiere revisión manual":
        reg["estado"] = "Requiere revisión manual"
    elif reg.get("_estado_manual") and estado_prev in ("Pendiente", "Listo", "Llenado", "Requiere revisión manual"):
        reg["estado"] = estado_prev
    elif estado_prev == "Llenado":
        reg["estado"] = "Llenado"
    elif tiene_advertencias_urgencia:
        reg["estado"] = "Pendiente"
    else:
        reg["estado"] = "Listo"

    return reg


def recalcular_duplicados_y_validar_lote(
    registros: list[dict[str, Any]],
    mes_folio: str | int | None = None,
    anio_folio: str | int | None = None,
) -> list[dict[str, Any]]:
    conteo: dict[str, int] = {}
    for reg in registros:
        mm_r = mes_folio if mes_folio not in (None, "") else reg.get("mes_folio")
        aa_r = anio_folio if anio_folio not in (None, "") else reg.get("anio_folio")
        folio = calcular_folio_estadistica(
            reg.get("fecha_ingreso", ""),
            reg.get("consecutivo", 0),
            mes_folio=mm_r,
            anio_folio=aa_r,
        )
        if folio:
            conteo[folio] = conteo.get(folio, 0) + 1
    duplicados = {f for f, n in conteo.items() if n > 1}
    return [
        aplicar_reglas_y_validar(
            reg,
            folios_duplicados=duplicados,
            mes_folio=mes_folio,
            anio_folio=anio_folio,
        )
        for reg in registros
    ]


def extraer_pagina(page: pymupdf.Page, numero_pagina: int, consecutivo: int, archivo_pdf: str) -> dict[str, Any]:
    blocks = sorted(page.get_text("blocks"), key=lambda b: (round(b[1], 1), round(b[0], 1)))
    full_text = page.get_text("text")

    # 1. Datos demográficos del paciente (zona superior y <= 235)
    paciente = _valor_en_bloques(blocks, r"NOMBRE\s*:\s*([^\n]+)", y_min=45.0, y_max=95.0)
    curp_pac_raw = _valor_en_bloques(blocks, r"CURP\s*:\s*([A-Z0-9]{10,20})", y_min=55.0, y_max=110.0)
    f_nac = _valor_en_bloques(blocks, r"F\.\s*NACIMIENTO\s*:\s*(\d{2}/\d{2}/\d{4})", y_min=55.0, y_max=110.0)
    ent_nac_raw = _valor_en_bloques(blocks, r"ENT\.?\s*DE\s+NACIMIENTO\s*:\s*([^\n]+)", y_min=55.0, y_max=110.0)
    edad_raw = _valor_en_bloques(blocks, r"EDAD\s+CUMPLIDA\s*:\s*([^\n]+)", y_min=65.0, y_max=120.0)
    sexo_raw = _valor_en_bloques(blocks, r"SEXO\s*:\s*([^\n]+)", y_min=65.0, y_max=120.0)
    afiliacion_raw = _valor_en_bloques(
        blocks,
        r"AFILIACI[ÓO]N\s+A\s+LOS\s+SERVICIOS\s+DE\s+SALUD\s*:\s*([^\n]+)",
        y_min=85.0,
        y_max=135.0,
    )

    # Domicilio del paciente (zona y ~ 105..200 con respaldo en full_text)
    dom_entidad_raw = _valor_en_bloques(blocks, r"ENTIDAD\s+FEDERATIVA/PA[ÍI]S\s*:\s*([^\n]*)", y_min=100.0, y_max=165.0)
    dom_municipio_raw = _valor_en_bloques(blocks, r"MUNICIPIO\s+O\s+ALCALD[ÍI]A\s*:\s*([^\n]*)", y_min=100.0, y_max=165.0)
    dom_localidad_raw = _valor_en_bloques(blocks, r"LOCALIDAD\s*:\s*([^\n]*)", y_min=115.0, y_max=175.0)
    dom_cp_raw = _valor_en_bloques(blocks, r"C[ÓO]DIGO\s+POSTAL\s*:\s*([^\n]*)", y_min=115.0, y_max=175.0)
    dom_vialidad_raw = _valor_en_bloques(blocks, r"NOMBRE\s+DE\s+LA\s+VIALIDAD\s*:\s*([^\n]*)", y_min=130.0, y_max=190.0)
    dom_asentamiento_raw = _valor_en_bloques(blocks, r"NOMBRE\s+DE\s+ASENTAMIENTO\s*:\s*([^\n]*)", y_min=140.0, y_max=200.0)
    dom_telefono_raw = _valor_en_bloques(blocks, r"TEL[ÉE]FONO\s*:\s*([^\n]*)", y_min=145.0, y_max=205.0)

    if not dom_vialidad_raw:
        m_v = re.search(r"NOMBRE\s+DE\s+LA\s+VIALIDAD\s*:\s*([^\n]*)", full_text, re.IGNORECASE)
        dom_vialidad_raw = limpiar_espacios(m_v.group(1)) if m_v else ""
    if not dom_asentamiento_raw:
        m_a = re.search(r"NOMBRE\s+DE\s+ASENTAMIENTO\s*:\s*([^\n]*)", full_text, re.IGNORECASE)
        dom_asentamiento_raw = limpiar_espacios(m_a.group(1)) if m_a else ""

    vialidad_limpia, num_exterior = limpiar_vialidad_y_numero(dom_vialidad_raw)

    # Identidad / demográficos (y ~ 170..235)
    indigena_raw = _valor_en_bloques(blocks, r"IND[ÍI]GENA\??\s*:\s*([^\n]*)", y_min=160.0, y_max=235.0)
    afromex_raw = _valor_en_bloques(blocks, r"AFROMEXICANO\??\s*:\s*([^\n]*)", y_min=160.0, y_max=235.0)
    lgbt_raw = _valor_en_bloques(blocks, r"LGBT\+?\??\s*:?\s*([^\n]*)", y_min=195.0, y_max=240.0)

    # 2. Estancia y atención (y ~ 225..365)
    atencion_prehosp_raw = _valor_en_bloques(blocks, r"ATENCI[ÓO]N\s+PREHOSP\.?\s*:\s*([^\n]*)", y_min=220.0, y_max=340.0)
    traslado_trans_raw = _valor_en_bloques(blocks, r"TRASLADO\s+TRANS\.?\s*:\s*([^\n]*)", y_min=220.0, y_max=340.0)
    tipo_urg_raw = _valor_en_bloques(blocks, r"TIPO\s+DE\s+URG\.?\s*:\s*([^\n]*)", y_min=220.0, y_max=340.0)
    motivo_raw = _valor_en_bloques(blocks, r"MOTIVO\s+DE\s+ATENCI[ÓO]N\s*:\s*([^\n]*)", y_min=220.0, y_max=340.0)
    tipo_cama_raw = _valor_en_bloques(blocks, r"TIPO\s+DE\s+CAMA\s*:\s*([^\n]*)", y_min=220.0, y_max=340.0)
    alta_por_raw = _valor_en_bloques(blocks, r"ALTA\s+POR\s*\(ENVIADO\s+A\)\s*:\s*([^\n]*)", y_min=240.0, y_max=360.0)
    mujer_fertil_raw = _valor_en_bloques(blocks, r"MUJER\s+EN\s+EDAD\s+F[ÉE]RTIL\s*:\s*([^\n]*)", y_min=315.0, y_max=380.0)
    if not mujer_fertil_raw:
        m_mf = re.search(r"MUJER\s+EN\s+EDAD\s+F[ÉE]RTIL\s*:\s*([^\n]*)", full_text, re.IGNORECASE)
        mujer_fertil_raw = limpiar_espacios(m_mf.group(1)) if m_mf else ""
    semanas_gest_raw = _valor_en_bloques(blocks, r"SEMANAS\s+DE\s+GESTACI[ÓO]N\s*:\s*([^\n]*)", y_min=315.0, y_max=380.0)
    if not semanas_gest_raw:
        m_sg = re.search(r"SEMANAS\s+DE\s+GESTACI[ÓO]N\s*:\s*([^\n]*)", full_text, re.IGNORECASE)
        semanas_gest_raw = limpiar_espacios(m_sg.group(1)) if m_sg else ""

    # Fecha y hora de ingreso
    ingreso_raw = _valor_en_bloques(blocks, r"FECHA\s+DE\s+INGRESO\s*:\s*([^\n]+)", y_min=220.0, y_max=340.0)
    if not ingreso_raw:
        m_ing = re.search(r"FECHA\s+DE\s+INGRESO\s*:\s*([^\n]+)", full_text, re.IGNORECASE)
        ingreso_raw = limpiar_espacios(m_ing.group(1)) if m_ing else ""
    fecha_ingreso, hora_ingreso = "", ""
    m_fh_ing = FECHA_HORA_RE.search(ingreso_raw)
    if m_fh_ing:
        fecha_ingreso = m_fh_ing.group(1)
        hora_ingreso = normalizar_hora_hhmm(m_fh_ing.group(2) or "")

    # Fecha y hora de alta
    alta_raw = _valor_en_bloques(blocks, r"FECHA\s+Y\s+HORA\s+DE\s+ALTA\s*:\s*(.+)", y_min=240.0, y_max=360.0)
    if not alta_raw:
        m_alt = re.search(r"FECHA\s+Y\s+HORA\s+DE\s+ALTA\s*:\s*\n?\s*([^\n]+)", full_text, re.IGNORECASE)
        alta_raw = limpiar_espacios(m_alt.group(1)) if m_alt else ""
    fecha_alta, hora_alta = "", ""
    m_fh_alt = FECHA_HORA_RE.search(alta_raw)
    if m_fh_alt:
        fecha_alta = m_fh_alt.group(1)
        hora_alta = normalizar_hora_hhmm(m_fh_alt.group(2) or "")

    alta_calculada_auto = False
    if (not fecha_alta or not hora_alta) and fecha_ingreso and hora_ingreso:
        fecha_alta, hora_alta = calcular_alta_mas_30(fecha_ingreso, hora_ingreso)
        alta_calculada_auto = True

    # 3. Diagnóstico principal y secundarios CIE-10 (hasta 5 códigos)
    diagnosticos = _extraer_diagnosticos(blocks, full_text)
    cie10 = diagnosticos[0]["codigo"] if diagnosticos else ""
    descripcion_cie = diagnosticos[0]["descripcion"] if diagnosticos else ""

    # 4. Causa externa y Hoja de violencia/lesión
    causa_externa_pdf = _valor_en_bloques(
        blocks,
        r"CAUSA\s+EXTERNA\s*\([^)]*\)\s*:\s*(.*)",
        y_min=380.0,
        y_max=510.0,
    )
    if not causa_externa_pdf:
        m_ce = re.search(
            r"CAUSA\s+EXTERNA\s*\([^)]*\)\s*:\s*(.*?)(?=LLENADO\s+DE\s+HOJA|$)",
            full_text,
            re.IGNORECASE | re.DOTALL,
        )
        if m_ce:
            causa_externa_pdf = limpiar_espacios(m_ce.group(1))

    hoja_violencia_raw = _valor_en_bloques(
        blocks,
        r"LLENADO\s+DE\s+HOJA\s+DE\s+ATENCI[ÓO]N\s+POR\s+VIOLENCIA\s+Y/O\s+LESI[ÓO]N\s*:\s*([A-ZÁÉÍÓÚ]+)",
        y_min=400.0,
        y_max=530.0,
    )
    if not hoja_violencia_raw:
        m_hv = re.search(
            r"LLENADO\s+DE\s+HOJA\s+DE\s+ATENCI[ÓO]N\s+POR\s+VIOLENCIA\s+Y/O\s+LESI[ÓO]N\s*:\s*([A-ZÁÉÍÓÚ]+)",
            full_text,
            re.IGNORECASE,
        )
        hoja_violencia_raw = m_hv.group(1).strip() if m_hv else "NO"

    # 5. Médico responsable y CURP del médico (separada de la del paciente)
    medico, curp_medico, cedula_medico = _extraer_medico_y_curp(blocks, full_text)

    # NOTA CRÍTICA: El campo "FOLIO:" impreso en el PDF se ignora deliberadamente.
    registro = {
        "id": f"p{numero_pagina}_{uuid.uuid4().hex[:8]}",
        "pagina": numero_pagina,
        "archivo_pdf": archivo_pdf,
        "consecutivo": consecutivo,
        "folio": "",
        "paciente": paciente.upper(),
        "curp_paciente": curp_pac_raw.upper(),
        "curp_paciente_raw": curp_pac_raw.upper(),
        "tiene_curp_valida": False,
        "fecha_nacimiento": f_nac,
        "entidad_nacimiento": normalizar_entidad(ent_nac_raw),
        "edad": edad_raw,
        "edad_numero": "",
        "edad_unidad": "AÑOS",
        "sexo": normalizar_sexo(sexo_raw),
        "sexo_pdf": normalizar_sexo(sexo_raw),
        "sexo_fuente": "PDF",
        "derechohabiencia": normalizar_derechohabiencia(afiliacion_raw),
        "lgbt": normalizar_lgbt(lgbt_raw),
        "domicilio": {
            "entidad": normalizar_entidad(dom_entidad_raw),
            "municipio": limpiar_campo_domicilio(dom_municipio_raw),
            "localidad": limpiar_campo_domicilio(dom_localidad_raw),
            "codigo_postal": limpiar_codigo_postal(dom_cp_raw),
            "nombre_vialidad": vialidad_limpia,
            "numero_exterior": num_exterior,
            "nombre_asentamiento": limpiar_campo_domicilio(dom_asentamiento_raw),
            "telefono": limpiar_telefono(dom_telefono_raw),
        },
        "domicilio_faltantes": [],
        "domicilio_completo": False,
        "estrategia_paciente": "",
        "pausado_en_paciente": False,
        "motivo_pausa_paciente": "",
        "campos_faltantes_paciente": [],
        "medico": medico,
        "curp_medico": curp_medico,
        "cedula_medico": cedula_medico,
        "fecha_ingreso": fecha_ingreso,
        "hora_ingreso": hora_ingreso,
        "fecha_alta": fecha_alta,
        "hora_alta": hora_alta,
        "alta_calculada_auto": alta_calculada_auto,
        "tipo_urgencia": normalizar_tipo_urgencia(tipo_urg_raw),
        "motivo_atencion": normalizar_motivo_atencion(motivo_raw),
        "tipo_cama": normalizar_tipo_cama(tipo_cama_raw),
        "mujer_edad_fertil": normalizar_mujer_edad_fertil(mujer_fertil_raw),
        "semanas_gestacion": normalizar_semanas_gestacion(semanas_gest_raw, normalizar_mujer_edad_fertil(mujer_fertil_raw)),
        "traslado_transitorio": normalizar_si_no(traslado_trans_raw, "2 - NO"),
        "atencion_prehospitalaria": normalizar_si_no(atencion_prehosp_raw, "2 - NO"),
        "alta_por": normalizar_alta_por(alta_por_raw),
        "indigena": normalizar_si_no(indigena_raw, "2 - NO"),
        "afromexicano": normalizar_si_no(afromex_raw, "2 - NO"),
        "cie10": cie10,
        "descripcion_cie": descripcion_cie,
        "diagnosticos": diagnosticos,
        "total_diagnosticos": len(diagnosticos),
        "tiene_multiples_diagnosticos": len(diagnosticos) > 1,
        "es_paciente_desconocido": False,
        "posible_paciente_nn": False,
        "campos_pendientes_confirmar": [],
        "causa_externa_pdf": causa_externa_pdf.upper(),
        "hoja_violencia_lesion": normalizar_hoja_violencia(hoja_violencia_raw),
        "requiere_causa_externa": False,
        "causa_externa": {},
        "estado": "Pendiente",
        "alertas": [],
        "faltantes": [],
        "auditoria_ia": None,
        "ultimo_llenado": None,
        "valores_extraidos_raw": {
            "tipo_urgencia": tipo_urg_raw,
            "motivo_atencion": motivo_raw,
            "tipo_cama": tipo_cama_raw,
            "alta_por": alta_por_raw,
            "traslado_transitorio": traslado_trans_raw,
            "atencion_prehospitalaria": atencion_prehosp_raw,
            "lgbt": lgbt_raw,
            "derechohabiencia": afiliacion_raw,
            "domicilio_vialidad": dom_vialidad_raw,
            "mujer_edad_fertil": mujer_fertil_raw,
            "semanas_gestacion": semanas_gest_raw,
        },
    }
    return registro


def extraer_pdf_hojas_urgencias(
    fuente: bytes | str | Path,
    consecutivo_inicial: int,
    nombre_archivo: str = "",
    mes_folio: str | int | None = None,
    anio_folio: str | int | None = None,
) -> dict[str, Any]:
    """
    Extrae todas las páginas de un PDF de 'Hoja Diaria del Servicio de Urgencias'
    (1 página = 1 registro). Requiere obligatoriamente consecutivo_inicial (> 0),
    aplica el prefijo dinámico {MM}{AA}0{consecutivo} según mes_folio y anio_folio,
    e ignora por completo el campo FOLIO impreso en el PDF.
    """
    if consecutivo_inicial is None or int(consecutivo_inicial) <= 0:
        raise ValueError("El folio consecutivo inicial de Estadística es obligatorio y debe ser mayor a 0.")

    consec_base = int(consecutivo_inicial)
    mm_norm = normalizar_mes_folio(mes_folio)
    aa_norm = normalizar_anio_folio(anio_folio)

    if isinstance(fuente, (bytes, bytearray)):
        doc = pymupdf.open(stream=fuente, filetype="pdf")
        archivo_nombre = nombre_archivo or "documento.pdf"
    else:
        ruta = Path(fuente)
        if not ruta.exists():
            raise FileNotFoundError(f"No se encontró el archivo PDF: {ruta}")
        doc = pymupdf.open(str(ruta))
        archivo_nombre = nombre_archivo or ruta.name

    try:
        total_paginas = len(doc)
        if total_paginas == 0:
            raise ValueError("El archivo PDF no contiene páginas.")

        registros = []
        for idx in range(total_paginas):
            page = doc[idx]
            consec_pagina = consec_base + idx
            reg = extraer_pagina(page, idx + 1, consec_pagina, archivo_nombre)
            if mm_norm:
                reg["mes_folio"] = mm_norm
            if aa_norm:
                reg["anio_folio"] = aa_norm
            registros.append(reg)
    finally:
        doc.close()

    registros_validados = recalcular_duplicados_y_validar_lote(
        registros,
        mes_folio=mm_norm or None,
        anio_folio=aa_norm or None,
    )
    mm_sesion, aa_sesion = resolver_mes_anio_folio(
        mm_norm or (registros_validados[0].get("mes_folio") if registros_validados else None),
        aa_norm or (registros_validados[0].get("anio_folio") if registros_validados else None),
    )
    return {
        "archivo_pdf": archivo_nombre,
        "consecutivo_inicial": consec_base,
        "mes_folio": mm_sesion,
        "anio_folio": aa_sesion,
        "total_paginas": len(registros_validados),
        "fecha_carga": datetime.now().strftime("%d/%m/%Y %H:%M"),
        "registros": registros_validados,
    }
