# -*- coding: utf-8 -*-
# Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
# Sistema de Asistencia para Captura SINBA — Uso administrativo interno autorizado.
# Prohibida su reproducción, redistribución o apropiación no autorizada.

from __future__ import annotations

from datetime import datetime
import base64
import json
import os
from pathlib import Path
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from typing import Any
import unicodedata
from urllib.parse import urlparse
import urllib.request

from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
EXPEDIENTE_PATH = BASE_DIR / "expediente_actual.json"
EDGE_PROFILE_DIR = Path(os.environ.get("SINBA_EDGE_PROFILE_DIR", str(BASE_DIR / "edge_perfil_sinba")))
CDP_PORT = int(os.environ.get("SINBA_CDP_PORT", "9222"))
CDP_URL = f"http://localhost:{CDP_PORT}"
SINBA_URL = "https://sinba.salud.gob.mx/SIS-SEUL/08_Chihuahua"

# Bandera de característica multi-pestaña (oculta en producción v1.3.0)
FEATURE_MULTI_PESTANA = False

# Administrador de bloqueos independientes por pestaña (target_id) y locks auxiliares
MAX_CAPTURAS_PARALELAS = 2 if FEATURE_MULTI_PESTANA else 1
_EDGE_LAUNCH_LOCK = threading.Lock()
_EXP_FILE_LOCK = threading.Lock()


class PestanaOcupadaError(RuntimeError):
    """Se lanza cuando la pestaña destino de Edge ya ejecuta una captura en curso."""


class PestanaNoEncontradaError(RuntimeError):
    """Se lanza cuando el target_id solicitado ya fue cerrado o no corresponde a SINBA."""


class LimiteParaleloError(RuntimeError):
    """Se lanza si se intenta exceder el máximo permitido de capturas paralelas."""


class GestorBloqueosPestanas:
    """Administra bloqueos independientes por target_id de Microsoft Edge CDP."""

    def __init__(self, max_paralelas: int = MAX_CAPTURAS_PARALELAS) -> None:
        self._meta_lock = threading.Lock()
        self._locks: dict[str, threading.Lock] = {}
        self._activas: dict[str, dict[str, Any]] = {}
        self.max_paralelas = max_paralelas

    def adquirir(self, target_id: str, folio: str = "", indice_visual: str = "") -> None:
        tid = (target_id or "").strip()
        if not tid:
            raise PestanaNoEncontradaError("No se proporcionó un identificador válido de pestaña destino.")
        etiqueta = indice_visual or "la pestaña seleccionada"
        with self._meta_lock:
            if tid in self._activas:
                raise PestanaOcupadaError(
                    f"{etiqueta} ya tiene una captura en curso. Seleccione otra pestaña disponible o espere a que concluya."
                )
            if len(self._activas) >= self.max_paralelas:
                raise LimiteParaleloError(
                    f"Ya existen {self.max_paralelas} capturas simultáneas en ejecución. Espere a que finalice una pestaña."
                )
            lock = self._locks.get(tid)
            if lock is None:
                lock = threading.Lock()
                self._locks[tid] = lock
            if not lock.acquire(blocking=False):
                raise PestanaOcupadaError(
                    f"{etiqueta} ya se encuentra ocupada por otra captura en curso."
                )
            self._activas[tid] = {
                "target_id": tid,
                "indice_visual": indice_visual or "Pestaña SINBA",
                "folio": str(folio or "").strip(),
                "iniciado_en": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            }

    def liberar(self, target_id: str) -> None:
        tid = (target_id or "").strip()
        if not tid:
            return
        with self._meta_lock:
            self._activas.pop(tid, None)
            lock = self._locks.get(tid)
            if lock is not None and lock.locked():
                try:
                    lock.release()
                except RuntimeError:
                    pass

    def esta_ocupada(self, target_id: str) -> bool:
        with self._meta_lock:
            return (target_id or "").strip() in self._activas

    def obtener_info_activa(self, target_id: str) -> dict[str, Any] | None:
        with self._meta_lock:
            info = self._activas.get((target_id or "").strip())
            return dict(info) if info else None

    def cantidad_activas(self) -> int:
        with self._meta_lock:
            return len(self._activas)

    def hay_activas(self) -> bool:
        with self._meta_lock:
            return bool(self._activas)


_TAB_LOCKS = GestorBloqueosPestanas(max_paralelas=MAX_CAPTURAS_PARALELAS)


def hay_capturas_activas() -> bool:
    return _TAB_LOCKS.hay_activas()


def cantidad_capturas_activas() -> int:
    return _TAB_LOCKS.cantidad_activas()


def cargar_expediente(ruta: Path = EXPEDIENTE_PATH) -> dict[str, Any]:
    if not ruta.exists():
        raise FileNotFoundError(f"No se encontró {ruta}")
    return json.loads(ruta.read_text(encoding="utf-8"))


def normalizar_texto(texto: str) -> str:
    s = unicodedata.normalize("NFKD", (texto or "").strip().upper())
    return "".join(c for c in s if not unicodedata.combining(c))


def separar_fecha_hora(valor: str) -> tuple[str, str]:
    limpio = (valor or "").strip()
    if not limpio:
        return "", ""
    partes = limpio.split()
    if len(partes) == 2:
        return partes[0], partes[1][:5]
    if ":" in limpio:
        return "", limpio[:5]
    return limpio, ""


def extraer_mes_anio_de_fecha(fecha_str: str) -> tuple[str, str]:
    texto = (fecha_str or "").strip()
    if not texto:
        return "", ""
    separador = "/" if "/" in texto else ("-" if "-" in texto else "")
    if separador:
        partes = [p.strip() for p in texto.split(separador)]
        if len(partes) == 3 and all(p.isdigit() for p in partes):
            if len(partes[0]) == 4:
                return partes[1].zfill(2), partes[0][-2:]
            return partes[1].zfill(2), partes[2][-2:].zfill(2)
    digitos = "".join(c for c in texto if c.isdigit())
    if len(digitos) == 8:
        return digitos[2:4], digitos[6:8]
    return "", ""


def construir_folio(exp: dict[str, Any], fecha_ing: str = "") -> str:
    raw_folio = str(exp.get("consecutivo") or exp.get("folio_base") or exp.get("folio") or "").strip()
    digitos = "".join(c for c in raw_folio if c.isdigit())
    if not digitos:
        return ""

    mm = "".join(c for c in str(exp.get("mes_folio") or exp.get("mes") or "") if c.isdigit())
    aa = "".join(c for c in str(exp.get("anio_folio") or exp.get("anio") or "") if c.isdigit())
    if mm:
        mm = mm.zfill(2)[-2:]
    if aa:
        aa = aa[-2:].zfill(2)

    if not (mm and aa):
        candidatos_fecha = [
            fecha_ing,
            exp.get("fecha_ingreso", ""),
            exp.get("fecha", ""),
            separar_fecha_hora(exp.get("hora_ingreso", ""))[0],
            exp.get("fecha_alta", ""),
            separar_fecha_hora(exp.get("hora_alta", ""))[0],
        ]
        for cand in candidatos_fecha:
            m_f, a_f = extraer_mes_anio_de_fecha(cand)
            if m_f and a_f:
                mm, aa = m_f, a_f
                break

    if not (mm and aa) and len(digitos) == 8 and 1 <= int(digitos[:2]) <= 12:
        mm, aa = digitos[:2], digitos[2:4]

    if not (mm and aa):
        ahora = datetime.now()
        mm = f"{ahora.month:02d}"
        aa = f"{ahora.year % 100:02d}"

    if len(digitos) <= 3:
        return f"{mm}{aa}0{digitos.zfill(3)}"
    if len(digitos) == 4:
        if digitos.startswith("0"):
            return f"{mm}{aa}0{digitos[1:].zfill(3)}"
        return f"{mm}{aa}{digitos}"
    if len(digitos) == 8:
        cola = digitos[4:]
        if cola.startswith("0"):
            return f"{mm}{aa}0{cola[1:].zfill(3)}"
        return f"{mm}{aa}{cola}"
    return f"{mm}{aa}0{digitos[-3:].zfill(3)}"


def dividir_nombre_completo(nombre_completo: str) -> tuple[str, str, str]:
    partes_raw = [p for p in (nombre_completo or "").strip().upper().split() if p]
    if not partes_raw:
        return "", "", ""

    preposiciones = {"DE", "DEL", "LA", "LAS", "LOS", "Y", "SAN", "SANTA", "MC", "MAC"}
    tokens = []
    i = 0
    while i < len(partes_raw):
        bloque = [partes_raw[i]]
        while bloque[-1] in preposiciones and i + 1 < len(partes_raw):
            i += 1
            bloque.append(partes_raw[i])
        tokens.append(" ".join(bloque))
        i += 1

    if len(tokens) >= 4:
        nom, ap1, ap2 = " ".join(tokens[:-2]), tokens[-2], tokens[-1]
    elif len(tokens) == 3:
        nom, ap1, ap2 = tokens[0], tokens[1], tokens[2]
    elif len(tokens) == 2:
        nom, ap1, ap2 = tokens[0], tokens[1], ""
    else:
        nom, ap1, ap2 = tokens[0], "", ""

    # Segundo apellido "XX" indica sin segundo apellido en registros mexicanos
    if ap2 == "XX":
        ap2 = ""
    return nom, ap1, ap2


_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "0.0.0.0"}
_SCHEMES_EXCLUIDOS = ("edge://", "chrome://", "devtools://", "about:", "chrome-extension://", "extension://")


def _es_url_local_o_interna(url: str) -> bool:
    u = (url or "").strip().lower()
    if not u or u.startswith(_SCHEMES_EXCLUIDOS):
        return True
    try:
        parsed = urlparse(u)
        host = (parsed.hostname or "").strip().lower()
        if host in _LOCAL_HOSTS:
            return True
    except Exception:
        return True
    return False


def _es_pestana_sinba(tab_url: str, tab_title: str = "") -> bool:
    """Identifica pestañas del portal SINBA excluyendo la interfaz local de Captura SINBA."""
    if _es_url_local_o_interna(tab_url):
        return False
    u_low = (tab_url or "").strip().lower()
    t_low = (tab_title or "").strip().lower()
    if "sistema de asistencia para captura sinba" in t_low:
        return False
    if "sinba.salud.gob.mx" in u_low or "sis-seul" in u_low:
        return True
    if "sinba" in t_low or "sis-seul" in t_low or "seul" in t_low:
        return True
    return False


def _limpiar_titulo_pestana(titulo: str, indice_visual: str) -> str:
    limpio = " ".join((titulo or "").split()).strip()
    if not limpio:
        return f"SINBA-SEUL ({indice_visual})"
    return limpio[:72]


def listar_pestanas_sinba(cdp_url: str = CDP_URL, timeout: float = 1.2) -> dict[str, Any]:
    """
    Consulta http://127.0.0.1:<puerto>/json/list sin proxy y devuelve únicamente
    las pestañas (type == 'page') del portal SINBA, excluyendo la interfaz local.
    """
    _asegurar_no_proxy_loopback()
    endpoint = f"{cdp_url.rstrip('/')}/json/list".replace("://localhost:", "://127.0.0.1:")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(endpoint, timeout=timeout) as resp:
            tabs = json.loads(resp.read().decode("utf-8"))
        if not isinstance(tabs, list):
            tabs = []

        total_pages = sum(1 for t in tabs if isinstance(t, dict) and t.get("type") == "page")
        pestanas: list[dict[str, Any]] = []
        idx = 0
        for t in tabs:
            if not isinstance(t, dict) or t.get("type") != "page":
                continue
            url = str(t.get("url") or "").strip()
            titulo = str(t.get("title") or "").strip()
            if not _es_pestana_sinba(url, titulo):
                continue
            tid = str(t.get("id") or "").strip()
            if not tid:
                continue
            idx += 1
            indice_visual = f"Pestaña {idx}"
            info_activa = _TAB_LOCKS.obtener_info_activa(tid)
            ocupada = info_activa is not None
            pestanas.append(
                {
                    "target_id": tid,
                    "indice_visual": indice_visual,
                    "numero": idx,
                    "titulo": _limpiar_titulo_pestana(titulo, indice_visual),
                    "url": url,
                    "ocupada": ocupada,
                    "estado": "capturando" if ocupada else "libre",
                    "folio_activo": info_activa.get("folio", "") if info_activa else "",
                }
            )

        return {
            "conectado": True,
            "pestanas": pestanas,
            "total_sinba": len(pestanas),
            "total_pestanas": total_pages,
            "capturas_activas": _TAB_LOCKS.cantidad_activas(),
            "max_paralelas": MAX_CAPTURAS_PARALELAS,
            "error": "",
        }
    except Exception as exc:
        return {
            "conectado": False,
            "pestanas": [],
            "total_sinba": 0,
            "total_pestanas": 0,
            "capturas_activas": _TAB_LOCKS.cantidad_activas(),
            "max_paralelas": MAX_CAPTURAS_PARALELAS,
            "error": str(exc),
        }


def verificar_edge_cdp(cdp_url: str = CDP_URL, timeout: float = 0.8) -> dict[str, Any]:
    """Verifica rápidamente si Edge está escuchando en el puerto CDP y lista pestañas SINBA."""
    listado = listar_pestanas_sinba(cdp_url=cdp_url, timeout=timeout)
    if not listado["conectado"]:
        return {
            "conectado": False,
            "sinba_abierto": False,
            "url_sinba": "",
            "titulo_sinba": "",
            "total_pestanas": 0,
            "total_sinba": 0,
            "pestanas_sinba": [],
            "error": listado["error"],
        }
    pestanas = listado["pestanas"]
    primera = pestanas[0] if pestanas else None
    return {
        "conectado": True,
        "sinba_abierto": primera is not None,
        "url_sinba": primera["url"] if primera else "",
        "titulo_sinba": primera["titulo"] if primera else "",
        "total_pestanas": listado["total_pestanas"],
        "total_sinba": len(pestanas),
        "pestanas_sinba": pestanas,
        "error": "",
    }


def localizar_edge_exe() -> str | None:
    candidatos = [
        shutil.which("msedge"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
    ]
    return next((c for c in candidatos if c and Path(c).exists()), None)


def abrir_edge_depuracion(
    url: str = SINBA_URL,
    cdp_port: int | None = None,
    profile_dir: Path = EDGE_PROFILE_DIR,
) -> dict[str, Any]:
    """Inicia Microsoft Edge con --remote-debugging-port=9222 restringido a 127.0.0.1."""
    puerto = int(cdp_port or CDP_PORT)
    if not (1024 <= puerto <= 65535):
        return {"ok": False, "mensaje": f"Puerto CDP inválido: {puerto}."}
    cdp_url = f"http://127.0.0.1:{puerto}"

    with _EDGE_LAUNCH_LOCK:
        estado = verificar_edge_cdp(cdp_url=cdp_url)
        if estado["conectado"]:
            return {"ok": True, "mensaje": f"Microsoft Edge ya está activo en el puerto {puerto}.", "estado": estado}

        edge_exe = localizar_edge_exe()
        if not edge_exe:
            return {
                "ok": False,
                "mensaje": "No se encontró msedge.exe en las rutas habituales de Windows.",
            }

        profile_dir.mkdir(parents=True, exist_ok=True)
        cmd = [
            edge_exe,
            f"--remote-debugging-port={puerto}",
            f"--user-data-dir={profile_dir}",
            "--no-first-run",
            url,
        ]
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )

        # Esperar brevemente a que el puerto CDP responda para mayor estabilidad inicial
        estado_post = estado
        for _ in range(12):
            time.sleep(0.25)
            estado_post = verificar_edge_cdp(cdp_url=cdp_url, timeout=0.4)
            if estado_post["conectado"]:
                break

        return {
            "ok": True,
            "pid": proc.pid,
            "cdp_listo": bool(estado_post.get("conectado")),
            "estado": estado_post,
            "mensaje": (
                f"Microsoft Edge iniciado en 127.0.0.1:{puerto}. "
                "Inicie sesión en SINBA y abra el formulario de captura."
            ),
        }


def _resolver_cdp_ws_url(cdp_url: str = CDP_URL, timeout: float = 2.0) -> str:
    """Resuelve el endpoint ws:// de Edge CDP sin pasar por proxies HTTP corporativos."""
    version_url = f"{cdp_url.rstrip('/')}/json/version".replace("://localhost:", "://127.0.0.1:")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(version_url, timeout=timeout) as resp:
        info = json.loads(resp.read().decode("utf-8"))
    ws_url = str(info.get("webSocketDebuggerUrl") or "").strip()
    if not ws_url:
        raise RuntimeError("Microsoft Edge no devolvió webSocketDebuggerUrl en /json/version.")
    return ws_url.replace("://localhost:", "://127.0.0.1:")


def _asegurar_no_proxy_loopback() -> None:
    """Garantiza que Playwright/Node no envíe tráfico de 127.0.0.1 por un proxy corporativo."""
    actual = os.environ.get("NO_PROXY") or os.environ.get("no_proxy") or ""
    partes = [p.strip() for p in actual.split(",") if p.strip()]
    for host in ("127.0.0.1", "localhost", "::1"):
        if host not in partes:
            partes.append(host)
    nuevo = ",".join(partes)
    os.environ["NO_PROXY"] = nuevo
    os.environ["no_proxy"] = nuevo


def _enviar_cdp_browser_close(cdp_url: str, timeout: float = 1.5) -> bool:
    """Solicita cierre limpio de Edge vía Chrome DevTools Protocol (Browser.close)."""
    try:
        ws_url = _resolver_cdp_ws_url(cdp_url, timeout=timeout)
        if not ws_url:
            return False

        parsed = urlparse(ws_url)
        host = "127.0.0.1" if parsed.hostname in (None, "localhost") else parsed.hostname
        port = parsed.port or 9222
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        ws_key = base64.b64encode(os.urandom(16)).decode("ascii")
        handshake = (
            f"GET {path} HTTP/1.1\r\n"
            f"Host: {host}:{port}\r\n"
            "Upgrade: websocket\r\n"
            "Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {ws_key}\r\n"
            "Sec-WebSocket-Version: 13\r\n\r\n"
        ).encode("ascii")

        payload = json.dumps({"id": 1, "method": "Browser.close"}).encode("utf-8")
        mask = os.urandom(4)
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        length = len(payload)
        if length < 126:
            header = struct.pack("!BB", 0x81, 0x80 | length)
        elif length < 65536:
            header = struct.pack("!BBH", 0x81, 0x80 | 126, length)
        else:
            header = struct.pack("!BBQ", 0x81, 0x80 | 127, length)

        with socket.create_connection((host, port), timeout=timeout) as sock:
            sock.settimeout(timeout)
            sock.sendall(handshake)
            resp_hdr = sock.recv(1024)
            if b"101" not in resp_hdr:
                return False
            sock.sendall(header + mask + masked)
            try:
                sock.recv(512)
            except OSError:
                pass
        return True
    except Exception:
        return False


def cerrar_edge_sinba(
    cdp_url: str = CDP_URL,
    profile_dir: Path = EDGE_PROFILE_DIR,
) -> dict[str, Any]:
    """
    Cierra limpiamente únicamente la instancia de Microsoft Edge vinculada a
    edge_perfil_sinba y/o --remote-debugging-port=9222, sin afectar otras ventanas del usuario.
    """
    parsed = urlparse(cdp_url)
    puerto = parsed.port or CDP_PORT
    cdp_cerrado = _enviar_cdp_browser_close(cdp_url, timeout=1.5)

    if cdp_cerrado:
        for _ in range(20):
            if not verificar_edge_cdp(cdp_url=cdp_url, timeout=0.25)["conectado"]:
                break
            time.sleep(0.12)

    pids_terminados: list[int] = []
    if sys.platform == "win32":
        profile_abs = str(profile_dir.resolve())
        profile_name = profile_dir.name
        port_flag = f"--remote-debugging-port={puerto}"
        ps_script = (
            "$profAbs = $env:SINBA_TARGET_PROFILE_DIR; "
            "$profName = $env:SINBA_TARGET_PROFILE_NAME; "
            "$portFlag = $env:SINBA_TARGET_PORT_FLAG; "
            "$procs = Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" -ErrorAction SilentlyContinue | "
            "Where-Object { "
            "  $cl = $_.CommandLine; "
            "  $cl -and ( "
            "    ($profAbs -and $cl.IndexOf($profAbs, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) -or "
            "    ($profName -and $cl.IndexOf($profName, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) -or "
            "    ($portFlag -and $cl.IndexOf($portFlag, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) "
            "  ) "
            "}; "
            "$killed = @(); "
            "foreach ($p in $procs) { "
            "  try { Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue; $killed += $p.ProcessId } catch {} "
            "}; "
            "$killed | ConvertTo-Json -Compress"
        )
        try:
            ps_env = os.environ.copy()
            ps_env["SINBA_TARGET_PROFILE_DIR"] = profile_abs
            ps_env["SINBA_TARGET_PROFILE_NAME"] = profile_name
            ps_env["SINBA_TARGET_PORT_FLAG"] = port_flag
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=6,
                env=ps_env,
                creationflags=creation_flags,
            )
            out = (proc.stdout or "").strip()
            if out:
                parsed_pids = json.loads(out)
                if isinstance(parsed_pids, int):
                    pids_terminados = [parsed_pids]
                elif isinstance(parsed_pids, list):
                    pids_terminados = [int(x) for x in parsed_pids if str(x).isdigit()]
        except Exception:
            pass

    return {
        "ok": True,
        "cdp_cerrado": cdp_cerrado,
        "pids_terminados": pids_terminados,
    }


def llenar_input(frame, selector: str, valor: str) -> None:
    texto = (valor or "").strip().upper()
    if not texto:
        return
    campo = frame.locator(selector)
    campo.wait_for(state="visible", timeout=5000)
    campo.scroll_into_view_if_needed()
    try:
        campo.click(timeout=2000)
    except Exception:
        pass
    campo.fill("")
    campo.fill(texto)
    campo.evaluate(
        """(el) => {
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.dispatchEvent(new Event('blur', { bubbles: true }));
            if (window.jQuery) {
                window.jQuery(el).trigger('input').trigger('change').trigger('blur');
            }
        }"""
    )


def llenar_si_vacio(frame, selector: str, valor: str) -> bool:
    texto = (valor or "").strip().upper()
    if not texto:
        return False
    campo = frame.locator(selector)
    try:
        if campo.count() == 0 or not campo.first.is_visible() or not campo.first.is_editable():
            return False
        if not campo.first.input_value().strip():
            campo.first.scroll_into_view_if_needed()
            campo.first.fill(texto)
            campo.first.evaluate(
                """(el) => {
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: true }));
                    if (window.jQuery) {
                        window.jQuery(el).trigger('input').trigger('change').trigger('blur');
                    }
                }"""
            )
            return True
    except Exception:
        pass
    return False


def esperar_pantalla_carga(frame, timeout_ms: int = 8000) -> None:
    try:
        overlay = frame.locator("#pantalla_carga")
        if overlay.count() > 0 and overlay.is_visible():
            overlay.wait_for(state="hidden", timeout=timeout_ms)
    except Exception:
        pass


def cerrar_popups_calendario(frame, campo=None) -> None:
    try:
        if campo is not None:
            campo.press("Escape")
    except Exception:
        pass
    try:
        frame.locator("body").evaluate(
            """() => {
                if (window.jQuery) {
                    try { window.jQuery('.ui.calendar, .calendario').calendar('popup', 'hide'); } catch (e) {}
                }
                document.querySelectorAll('.ui.popup.calendar').forEach((p) => {
                    p.classList.remove('active', 'visible');
                    p.style.display = 'none';
                });
            }"""
        )
    except Exception:
        pass


def normalizar_fecha_ddmmyyyy(fecha_str: str) -> str:
    digitos = "".join(c for c in (fecha_str or "") if c.isdigit())
    if len(digitos) == 8:
        return f"{digitos[:2]}/{digitos[2:4]}/{digitos[4:]}"
    return (fecha_str or "").strip()


def llenar_fecha(frame, selector: str, fecha_ddmmyyyy: str, desbloquear_si_vacio: bool = False) -> None:
    texto = normalizar_fecha_ddmmyyyy(fecha_ddmmyyyy)
    if not texto:
        return
    campo = frame.locator(selector)
    campo.wait_for(state="visible", timeout=5000)
    campo.scroll_into_view_if_needed()

    if campo.is_disabled():
        if campo.input_value().strip() or not desbloquear_si_vacio:
            return
        campo.evaluate(
            """(el) => {
                el.removeAttribute('disabled');
                el.disabled = false;
                const field = el.closest('.field');
                if (field) field.classList.remove('disabled');
            }"""
        )

    try:
        campo.click(timeout=2000)
    except Exception:
        campo.click(force=True)
    campo.fill("")
    try:
        campo.press_sequentially(texto, delay=25)
    except Exception:
        campo.fill(texto)

    campo.evaluate(
        """(el, val) => {
            if (!el.value) el.value = val;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.dispatchEvent(new Event('blur', { bubbles: true }));
            if (window.jQuery) {
                const $el = window.jQuery(el);
                const $cal = $el.closest('.calendario, .ui.calendar');
                const partes = val.split('/');
                if ($cal.length && $cal.calendar && partes.length === 3) {
                    const dt = new Date(Number(partes[2]), Number(partes[1]) - 1, Number(partes[0]));
                    try { $cal.calendar('set date', dt, true, false); } catch (e) {}
                }
                $el.trigger('input').trigger('change').trigger('blur');
            }
        }""",
        texto,
    )
    cerrar_popups_calendario(frame, campo)
    time.sleep(0.15)

    try:
        actual = campo.input_value().strip()
        if actual != texto:
            campo.fill(texto)
            campo.evaluate(
                """(el, val) => {
                    el.value = val;
                    el.dispatchEvent(new Event('input', { bubbles: true }));
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                    el.dispatchEvent(new Event('blur', { bubbles: true }));
                }""",
                texto,
            )
            cerrar_popups_calendario(frame, campo)
        esperar_pantalla_carga(frame, timeout_ms=5000)
    except Exception:
        pass


def seleccionar_dropdown(frame, selector_id: str, valor_texto: str) -> None:
    if not (valor_texto or "").strip():
        return
    campo = frame.locator(f"#{selector_id}").first
    obj_norm = normalizar_texto(valor_texto)
    val_num = obj_norm.split("-")[0].strip() if "-" in obj_norm else obj_norm.split()[0].strip()

    dropdown = campo.locator(
        "xpath=following-sibling::*[contains(@class,'dropdown')][1] | preceding-sibling::*[contains(@class,'dropdown')][1] | ancestor::*[contains(@class,'field')][1]//*[contains(@class,'dropdown')][1]"
    ).first
    if dropdown.count() > 0:
        dropdown.scroll_into_view_if_needed()
        try:
            dropdown.click(timeout=2000)
            menu = dropdown.locator(".menu").first
            menu.wait_for(state="visible", timeout=2500)

            if val_num:
                por_val = menu.locator(f".item[data-value='{val_num}']")
                if por_val.count() > 0:
                    por_val.first.click(force=True)
                    return

            items = menu.locator(".item")
            count = items.count()
            objetivo_item = None
            for i in range(count):
                it = items.nth(i)
                txt = normalizar_texto(it.inner_text())
                if not txt:
                    continue
                if txt == obj_norm or txt.startswith(f"{val_num} -") or txt.startswith(f"{val_num}-"):
                    objetivo_item = it
                    break
                if objetivo_item is None and obj_norm and obj_norm in txt:
                    objetivo_item = it

            if objetivo_item is not None:
                objetivo_item.scroll_into_view_if_needed()
                objetivo_item.click(force=True)
                return
        except Exception:
            pass

    campo.evaluate(
        """(el, args) => {
            const [valNum] = args;
            const dd = el.closest('.dropdown') || el.parentElement?.querySelector('.dropdown');
            if (window.jQuery && dd) {
                window.jQuery(dd).dropdown('set selected', valNum);
            }
            el.value = valNum;
            el.dispatchEvent(new Event('change', { bubbles: true }));
            if (window.jQuery) {
                window.jQuery(el).trigger('change');
            }
        }""",
        [val_num, valor_texto],
    )


def seleccionar_dropdown_por_texto_exacto(frame, hidden_id: str, texto_objetivo: str) -> bool:
    """
    Selecciona una opción en un dropdown Semantic UI buscando coincidencia exacta/limpia
    (ideal para Entidad, Municipio, Localidad, Código Postal). Nunca inyecta valores inventados.
    """
    objetivo = (texto_objetivo or "").strip()
    if not objetivo:
        return False
    campo = frame.locator(f"#{hidden_id}").first
    if campo.count() == 0:
        return False

    obj_norm = normalizar_texto(objetivo)
    partes_guion = [p.strip() for p in obj_norm.split("-", 1)]
    codigo_obj = partes_guion[0] if len(partes_guion) == 2 and partes_guion[0].isdigit() else ""
    nombre_obj = partes_guion[1] if len(partes_guion) == 2 else obj_norm

    dropdown = campo.locator(
        "xpath=following-sibling::*[contains(@class,'dropdown')][1] | preceding-sibling::*[contains(@class,'dropdown')][1] | ancestor::*[contains(@class,'field')][1]//*[contains(@class,'dropdown')][1]"
    ).first
    if dropdown.count() == 0:
        return False

    try:
        dropdown.scroll_into_view_if_needed()
        dropdown.click(timeout=2000)

        # Si el dropdown tiene campo de búsqueda interno, filtrar ligeramente
        search_inp = dropdown.locator("input.search")
        if search_inp.count() > 0 and search_inp.first.is_visible():
            try:
                search_inp.first.fill(nombre_obj or obj_norm)
                time.sleep(0.25)
            except Exception:
                pass

        menu = dropdown.locator(".menu").first
        menu.wait_for(state="visible", timeout=2500)

        if codigo_obj:
            por_val = menu.locator(f".item[data-value='{codigo_obj}']")
            if por_val.count() > 0:
                por_val.first.click(force=True)
                return True

        items = menu.locator(".item:not(.filtered)")
        count = items.count()
        mejor_exacto = None
        mejor_contiene = None
        for i in range(count):
            it = items.nth(i)
            txt = normalizar_texto(it.inner_text())
            if not txt:
                continue
            txt_sin_codigo = txt.split("-", 1)[1].strip() if "-" in txt else txt
            if (
                txt == obj_norm
                or txt_sin_codigo == nombre_obj
                or (codigo_obj and (txt.startswith(f"{codigo_obj} -") or txt.startswith(f"{codigo_obj}-")))
            ):
                mejor_exacto = it
                break
            if mejor_contiene is None and nombre_obj and nombre_obj in txt_sin_codigo:
                mejor_contiene = it

        elegido = mejor_exacto or mejor_contiene
        if elegido is not None:
            elegido.scroll_into_view_if_needed()
            elegido.click(force=True)
            return True

        # Cerrar menú si no hubo coincidencia real
        try:
            dropdown.press("Escape")
        except Exception:
            pass
    except Exception:
        pass
    return False


def dropdown_si_vacio(frame, hidden_id: str, opcion: str, solo_exacto: bool = False) -> bool:
    if not (opcion or "").strip():
        return False
    try:
        loc = frame.locator(f"#{hidden_id}")
        if loc.count() == 0:
            return False
        actual = loc.first.input_value().strip()
        if actual:
            return False
        if solo_exacto:
            return seleccionar_dropdown_por_texto_exacto(frame, hidden_id, opcion)
        seleccionar_dropdown(frame, hidden_id, opcion)
        return True
    except Exception:
        return False


def seleccionar_select_por_etiqueta(
    frame,
    etiqueta_objetivo: str,
    valor_objetivo: str,
    ids_respaldo: tuple[str, ...] = (),
    timeout_ms: int = 4500,
) -> tuple[bool, str]:
    """
    Busca un <select> (nativo o envuelto en .ui.dropdown de Semantic UI) asociado a la
    etiqueta indicada (ej. 'Mujer en edad fértil' o 'Semanas de gestación'), espera a que
    esté visible y habilitado con opciones cargadas, selecciona la opción coincidente y
    dispara eventos 'input' / 'change' (nativo y jQuery) para activar campos dependientes.
    """
    valor = (valor_objetivo or "").strip()
    if not valor:
        return False, "Valor vacío"

    etiq_norm = normalizar_texto(etiqueta_objetivo)
    val_norm = normalizar_texto(valor)
    val_num = val_norm.split("-")[0].strip() if "-" in val_norm else val_norm.split()[0].strip()

    js_select = """(_bodyEl, args) => {
        const doc = (_bodyEl && _bodyEl.ownerDocument) || document;
        const { etiqNorm, valNorm, valNum, idsRespaldo } = args;
        const norm = (s) => (s || '').normalize('NFKD').replace(/[\\u0300-\\u036f]/g, '').trim().toUpperCase().replace(/\\s+/g, ' ');
        const isVisible = (el) => {
            if (!el) return false;
            const style = window.getComputedStyle(el);
            if (style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
            const rect = el.getBoundingClientRect();
            return rect.width > 0 || rect.height > 0 || el.offsetParent !== null;
        };
        const isDisabled = (el) => {
            if (!el) return true;
            if (el.disabled || el.hasAttribute('disabled')) return true;
            const dd = el.closest('.ui.dropdown');
            if (dd && dd.classList.contains('disabled')) return true;
            const fld = el.closest('.field');
            if (fld && fld.classList.contains('disabled')) return true;
            return false;
        };

        // 1. Localizar <select> o dropdown Semantic UI asociado a la etiqueta
        let targetSelect = null;
        let targetDropdown = null;
        const labels = Array.from(doc.querySelectorAll('label'));
        for (const lbl of labels) {
            const txt = norm(lbl.textContent);
            if (!txt || !txt.includes(etiqNorm)) continue;

            if (lbl.htmlFor) {
                const byFor = doc.getElementById(lbl.htmlFor);
                if (byFor && byFor.tagName === 'SELECT') {
                    targetSelect = byFor;
                    break;
                }
            }
            const container = lbl.closest('.field') || lbl.parentElement;
            if (container) {
                const sel = container.querySelector('select');
                if (sel) {
                    targetSelect = sel;
                    break;
                }
                const dd = container.querySelector('.ui.dropdown');
                if (dd) {
                    targetDropdown = dd;
                    break;
                }
            }
        }

        // 2. Respaldo por IDs/names conocidos si no se ubicó por label
        if (!targetSelect && !targetDropdown && idsRespaldo && idsRespaldo.length) {
            for (const cand of idsRespaldo) {
                const el = doc.getElementById(cand) || doc.querySelector(`[name="${cand}"]`);
                if (!el) continue;
                if (el.tagName === 'SELECT') {
                    targetSelect = el;
                    break;
                }
                const dd = el.closest('.ui.dropdown') || el.parentElement?.querySelector('.ui.dropdown');
                if (dd) {
                    targetDropdown = dd;
                    break;
                }
            }
        }

        if (!targetSelect && !targetDropdown) {
            return { ready: false, reason: 'NO_ENCONTRADO' };
        }

        const matchTexto = (optVal, optTxt) => {
            const ov = norm(optVal);
            const ot = norm(optTxt);
            if (!ov && !ot) return 0;
            if (ot.includes('SELECCIONE') && !valNorm.includes('SELECCIONE')) return 0;

            // Prioridad 1: coincidencia exacta de value numérico o cadena
            if (valNum && ov === valNum) return 100;
            if (valNum && /^\\d+$/.test(valNum) && /^\\d+$/.test(ov) && Number(ov) === Number(valNum)) return 98;
            if (ot === valNorm) return 95;
            if (valNum && (ot.startsWith(valNum + ' -') || ot.startsWith(valNum + '-') || ot.startsWith(valNum + ' '))) return 90;
            if (valNum && /^\\d+$/.test(valNum) && ot === valNum) return 90;

            // Prioridad 2: palabra clave segura (evitando falso positivo 'NO ESTABA EMBARAZADA' al buscar 'EMBARAZO')
            const nombreVal = valNorm.includes('-') ? valNorm.split('-').slice(1).join('-').trim() : valNorm;
            if (nombreVal.length >= 4) {
                if (nombreVal.includes('EMBARAZ') && !nombreVal.includes('NO ESTABA') && ot.includes('NO ESTABA')) {
                    return 0;
                }
                if (nombreVal.includes('PUERPER') && !nombreVal.includes('NO ESTABA') && ot.includes('NO ESTABA')) {
                    return 0;
                }
                if (ot.includes(nombreVal)) return 80;
            }
            return 0;
        };

        // Caso A: <select> (nativo o envuelto en Semantic UI dropdown)
        if (targetSelect) {
            const dd = targetSelect.closest('.ui.dropdown');
            const vis = isVisible(targetSelect) || isVisible(dd);
            if (!vis) return { ready: false, reason: 'OCULTO' };
            if (isDisabled(targetSelect)) return { ready: false, reason: 'DESHABILITADO' };

            const opts = Array.from(targetSelect.options || []);
            if (opts.length === 0) return { ready: false, reason: 'SIN_OPCIONES' };

            let bestOpt = null;
            let bestScore = 0;
            for (const o of opts) {
                const sc = matchTexto(o.value, o.textContent || o.label || '');
                if (sc > bestScore) {
                    bestScore = sc;
                    bestOpt = o;
                }
            }
            if (!bestOpt) {
                return { ready: false, reason: 'OPCION_NO_COINCIDE', totalOpts: opts.length };
            }

            targetSelect.scrollIntoView({ block: 'center', behavior: 'instant' });
            if (window.jQuery && dd && window.jQuery(dd).dropdown) {
                try { window.jQuery(dd).dropdown('set selected', bestOpt.value); } catch (e) {}
            }
            targetSelect.value = bestOpt.value;
            bestOpt.selected = true;
            targetSelect.dispatchEvent(new Event('input', { bubbles: true }));
            targetSelect.dispatchEvent(new Event('change', { bubbles: true }));
            targetSelect.dispatchEvent(new Event('blur', { bubbles: true }));
            if (window.jQuery) {
                window.jQuery(targetSelect).trigger('input').trigger('change').trigger('blur');
            }
            return {
                ready: true,
                ok: targetSelect.value === bestOpt.value,
                selectedValue: targetSelect.value,
                selectedText: (bestOpt.textContent || '').trim(),
            };
        }

        // Caso B: Respaldo Semantic UI .ui.dropdown sin <select>
        if (!isVisible(targetDropdown)) return { ready: false, reason: 'OCULTO' };
        if (isDisabled(targetDropdown)) return { ready: false, reason: 'DESHABILITADO' };
        const items = Array.from(targetDropdown.querySelectorAll('.menu .item'));
        let bestItem = null;
        let bestScore = 0;
        for (const it of items) {
            const sc = matchTexto(it.getAttribute('data-value') || '', it.textContent || '');
            if (sc > bestScore) {
                bestScore = sc;
                bestItem = it;
            }
        }
        if (!bestItem) return { ready: false, reason: 'OPCION_NO_COINCIDE' };
        const dv = bestItem.getAttribute('data-value') || '';
        const hidden = targetDropdown.querySelector('input[type="hidden"]');
        if (window.jQuery && window.jQuery(targetDropdown).dropdown) {
            try { window.jQuery(targetDropdown).dropdown('set selected', dv); } catch (e) {}
        }
        if (hidden) {
            hidden.value = dv;
            hidden.dispatchEvent(new Event('change', { bubbles: true }));
            if (window.jQuery) window.jQuery(hidden).trigger('change');
        }
        bestItem.click();
        return { ready: true, ok: true, selectedValue: dv, selectedText: (bestItem.textContent || '').trim() };
    }"""

    inicio = time.monotonic()
    ultimo_motivo = "NO_ENCONTRADO"
    while (time.monotonic() - inicio) * 1000 < timeout_ms:
        try:
            res = frame.locator("body").evaluate(
                js_select,
                {
                    "etiqNorm": etiq_norm,
                    "valNorm": val_norm,
                    "valNum": val_num,
                    "idsRespaldo": list(ids_respaldo),
                },
            )
            if isinstance(res, dict) and res.get("ready") and res.get("ok"):
                esperar_pantalla_carga(frame, timeout_ms=4000)
                return True, f"{res.get('selectedText') or res.get('selectedValue')}"
            if isinstance(res, dict):
                ultimo_motivo = str(res.get("reason") or ultimo_motivo)
        except Exception as exc:
            ultimo_motivo = str(exc)
        time.sleep(0.18)

    return False, f"No se pudo seleccionar '{valor}' en '{etiqueta_objetivo}' ({ultimo_motivo})"


def asegurar_dropdown_valor(frame, selector_id: str, valor_texto: str) -> None:
    if not (valor_texto or "").strip():
        return
    seleccionar_dropdown(frame, selector_id, valor_texto)
    esperado_num = normalizar_texto(valor_texto).split("-")[0].strip().split()[0]
    if not esperado_num.isdigit():
        return
    try:
        actual = frame.locator(f"#{selector_id}").input_value().strip()
        if actual != esperado_num:
            frame.locator(f"#{selector_id}").evaluate(
                """(el, valNum) => {
                    const dd = el.closest('.dropdown') || el.parentElement?.querySelector('.dropdown');
                    if (window.jQuery && dd) {
                        window.jQuery(dd).dropdown('set selected', valNum);
                    }
                    el.value = valNum;
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                    if (window.jQuery) window.jQuery(el).trigger('change');
                }""",
                esperado_num,
            )
    except Exception:
        pass


def seleccionar_cie(frame, selector: str, codigo: str) -> bool:
    texto = (codigo or "").strip().upper()
    if not texto:
        return False
    campo = frame.locator(selector)
    campo.wait_for(state="visible", timeout=5000)
    campo.scroll_into_view_if_needed()
    try:
        campo.click(timeout=2000)
    except Exception:
        pass
    campo.fill("")
    campo.fill(texto)
    campo.evaluate(
        """(el) => {
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new KeyboardEvent('keyup', { bubbles: true, key: 'Enter' }));
        }"""
    )
    resultados = campo.locator("xpath=ancestor::div[contains(@class,'search')]").locator(".results .result")
    try:
        resultados.first.wait_for(state="visible", timeout=4000)
        count = resultados.count()
        for i in range(count):
            res = resultados.nth(i)
            txt = normalizar_texto(res.inner_text())
            if txt.startswith(f"{texto} ") or txt.startswith(f"{texto}-") or txt == texto:
                res.click()
                return True
        resultados.first.click()
        return True
    except Exception:
        return False


def _obtener_target_id_pagina(context, page) -> str:
    """Obtiene el targetId CDP exacto asociado a una Page de Playwright sin cambiar el foco."""
    cdp_session = None
    try:
        cdp_session = context.new_cdp_session(page)
        info = cdp_session.send("Target.getTargetInfo")
        target_info = info.get("targetInfo") if isinstance(info, dict) else {}
        return str((target_info or {}).get("targetId") or "").strip()
    except Exception:
        return ""
    finally:
        if cdp_session is not None:
            try:
                cdp_session.detach()
            except Exception:
                pass


def buscar_pagina_sinba(browser, target_id: str | None = None):
    """
    Localiza exactamente la página de Playwright asociada al target_id elegido
    (o la primera pestaña SINBA abierta si target_id es None), sin alterar el foco
    de otras pestañas ni depender de pages[0].
    """
    tid_buscado = (target_id or "").strip()
    for context in browser.contexts:
        for page in context.pages:
            try:
                url = page.url or ""
            except Exception:
                continue
            if _es_url_local_o_interna(url):
                continue
            if tid_buscado:
                page_tid = _obtener_target_id_pagina(context, page)
                if page_tid == tid_buscado:
                    return page
            else:
                try:
                    titulo = page.title() or ""
                except Exception:
                    titulo = ""
                if _es_pestana_sinba(url, titulo):
                    return page

    if tid_buscado:
        raise PestanaNoEncontradaError(
            "La pestaña de SINBA seleccionada ya no existe o fue cerrada en Microsoft Edge. "
            "Actualice el selector de pestañas y elija otra pestaña disponible."
        )
    raise PestanaNoEncontradaError(
        "No se encontró ninguna pestaña abierta del portal SINBA en Microsoft Edge (puerto 9222)."
    )


TEXTOS_ESPERA_TABLA = (
    "SIN RESULTADOS",
    "BUSCANDO",
    "ESPERE UN MOMENTO",
    "CARGANDO",
    "LOADING",
    "ALCANZO SU LIMITE",
    "LIMITE DE BUSQUEDA",
)


def es_fila_placeholder(texto_norm: str) -> bool:
    if not texto_norm:
        return True
    return any(p in texto_norm for p in TEXTOS_ESPERA_TABLA)


def hay_alerta_limite_busqueda(frame) -> bool:
    try:
        txt = normalizar_texto(frame.locator("#modal_buscar_paciente").inner_text())
        if "ALCANZO SU LIMITE" in txt or ("LIMITE" in txt and "BUSQUEDA" in txt):
            return True
    except Exception:
        pass
    return False


def esperar_resultados_tabla(tbody, timeout_ms: int = 12000) -> bool:
    time.sleep(0.6)
    inicio = time.monotonic()
    vio_sin_resultados_en = None
    while (time.monotonic() - inicio) * 1000 < timeout_ms:
        try:
            filas = tbody.locator("tr")
            count = filas.count()
            if count > 0:
                primer_texto = normalizar_texto(filas.first.inner_text())
                if "ALCANZO SU LIMITE" in primer_texto:
                    return False
                if primer_texto and not es_fila_placeholder(primer_texto):
                    return True
                if "SIN RESULTADOS" in primer_texto:
                    if vio_sin_resultados_en is None:
                        vio_sin_resultados_en = time.monotonic()
                    elif (time.monotonic() - vio_sin_resultados_en) > 1.5:
                        return False
                else:
                    vio_sin_resultados_en = None
        except Exception:
            pass
        time.sleep(0.35)
    return False


def seleccionar_fila_tabla(tbody, objetivo_busqueda: str, permitir_parcial: bool = False) -> bool:
    tokens = [t for t in normalizar_texto(objetivo_busqueda).split() if len(t) > 1 and t != "XX"]
    filas = tbody.locator("tr")
    count = filas.count()

    mejor_exacta = None
    puntaje_exacta = -1
    mejor_parcial = None
    puntaje_parcial = -1

    for i in range(count):
        fila = filas.nth(i)
        texto_raw = fila.inner_text().strip()
        texto = normalizar_texto(texto_raw)
        if es_fila_placeholder(texto):
            continue

        coincidencias = sum(1 for tok in tokens if tok in texto)
        if coincidencias == len(tokens) and len(tokens) > 0:
            puntaje = len(texto)
            if puntaje > puntaje_exacta:
                puntaje_exacta = puntaje
                mejor_exacta = fila
        elif permitir_parcial and coincidencias > 0:
            puntaje = coincidencias * 1000 + len(texto)
            if puntaje > puntaje_parcial:
                puntaje_parcial = puntaje
                mejor_parcial = fila

    objetivo = mejor_exacta or (mejor_parcial if permitir_parcial else None)
    if objetivo is None and permitir_parcial and count == 1:
        texto_unico = normalizar_texto(filas.first.inner_text())
        if not es_fila_placeholder(texto_unico):
            objetivo = filas.first

    if objetivo is not None:
        objetivo.scroll_into_view_if_needed()
        try:
            objetivo.click(timeout=3000)
        except Exception:
            try:
                objetivo.locator("td").first.click(force=True, timeout=2000)
            except Exception:
                objetivo.evaluate("el => el.click()")
        return True
    return False


def cerrar_modales_y_dimmer(frame) -> None:
    try:
        frame.locator("body").evaluate(
            """() => {
                if (window.jQuery) {
                    try { window.jQuery('.ui.modal.active').modal('hide'); } catch (e) {}
                    try { window.jQuery('.ui.dimmer.modals').dimmer('hide'); } catch (e) {}
                }
                document.querySelectorAll('.ui.modal.active, .ui.modal.visible').forEach((m) => {
                    m.classList.remove('active', 'visible');
                    m.style.display = 'none';
                });
                document.querySelectorAll('.ui.dimmer.modals').forEach((d) => {
                    d.classList.remove('active', 'visible');
                    d.style.display = 'none';
                });
            }"""
        )
    except Exception:
        pass


# ============================================================================
# FLUJO INTELIGENTE DE PACIENTE (BETA) — PASOS A, B, C, D CON PARADA SEGURA
# ============================================================================

def _leer_label_paciente(frame) -> str:
    try:
        return frame.locator("#label_paciente").inner_text().strip()
    except Exception:
        return ""


def _hay_paciente_asignado_en_cabecera(frame) -> tuple[bool, str]:
    label = _leer_label_paciente(frame)
    norm = normalizar_texto(label)
    if not norm or "SELECCIONE UN PACIENTE" in norm:
        return False, label
    return True, label


def _paciente_ya_coincide(frame, curp_valida: str, tiene_curp_valida: bool, paciente: str) -> tuple[bool, str]:
    asignado, label = _hay_paciente_asignado_en_cabecera(frame)
    if not asignado:
        return False, label
    norm_label = normalizar_texto(label)
    if tiene_curp_valida and curp_valida and curp_valida in norm_label:
        return True, label
    tokens = [t for t in normalizar_texto(paciente).split() if len(t) > 1 and t != "XX"]
    if tokens and all(tok in norm_label for tok in tokens):
        return True, label
    return False, label


def _evaluar_filas_paciente(
    tbody,
    curp_objetivo: str = "",
    nombre_objetivo: str = "",
) -> tuple[str, Any, list[str]]:
    """
    Evalúa estrictamente los resultados de #contenido_buscar_paciente.
    Devuelve (estado, fila_locator_o_None, textos_filas):
      - 'ENCONTRADO': coincidencia única y exacta.
      - 'AMBIGUO': múltiples coincidencias o filas que no coinciden exactamente (no adivinar).
      - 'NO_ENCONTRADO': 0 filas reales.
    """
    filas = tbody.locator("tr")
    count = filas.count()
    reales: list[tuple[Any, str, str]] = []
    for i in range(count):
        f = filas.nth(i)
        raw = f.inner_text().strip()
        norm = normalizar_texto(raw)
        if not es_fila_placeholder(norm):
            reales.append((f, raw, norm))

    if not reales:
        return "NO_ENCONTRADO", None, []

    textos = [r[1] for r in reales]

    if curp_objetivo:
        exactas = [r for r in reales if curp_objetivo in r[2]]
        if len(exactas) == 1:
            return "ENCONTRADO", exactas[0][0], textos
        if len(exactas) > 1:
            return "AMBIGUO", None, textos
        return "AMBIGUO", None, textos

    tokens = [t for t in normalizar_texto(nombre_objetivo).split() if len(t) > 1 and t != "XX"]
    exactas = [r for r in reales if tokens and all(tok in r[2] for tok in tokens)]
    if len(exactas) == 1:
        return "ENCONTRADO", exactas[0][0], textos
    if len(exactas) > 1:
        return "AMBIGUO", None, textos
    # Hay filas devueltas pero ninguna coincide exactamente -> detenerse por ambigüedad (posible error de captura en SINBA)
    return "AMBIGUO", None, textos


def _clic_fila_paciente(frame, fila) -> bool:
    fila.scroll_into_view_if_needed()
    try:
        fila.click(timeout=3000)
    except Exception:
        try:
            fila.locator("td").first.click(force=True, timeout=2000)
        except Exception:
            fila.evaluate("el => el.click()")
    try:
        frame.locator("#modal_buscar_paciente").wait_for(state="hidden", timeout=6000)
        return True
    except Exception:
        try:
            fila.dblclick(force=True, timeout=2000)
            frame.locator("#modal_buscar_paciente").wait_for(state="hidden", timeout=4000)
            return True
        except Exception:
            return False


def _buscar_por_nombre_en_modal(frame, tbody, paciente: str, fecha_nacimiento: str) -> tuple[str, Any, list[str], str]:
    if not fecha_nacimiento:
        return (
            "SIN_FECHA_NACIMIENTO",
            None,
            [],
            "Falta la fecha de nacimiento en el expediente para buscar al paciente por nombre en SINBA.",
        )

    try:
        radio_nombre = frame.locator("#busqueda_paciente_nombre").locator(
            "xpath=ancestor::div[contains(@class,'radio')]"
        )
        radio_nombre.click()
        time.sleep(0.45)
        if not frame.locator("#nombre_paciente_busqueda").is_editable():
            frame.locator("label[for='busqueda_paciente_nombre']").click(force=True)
            time.sleep(0.35)
    except Exception:
        pass

    fn_busq = frame.locator("#fecha_nacimiento_busqueda")
    if fn_busq.is_visible() and fn_busq.is_editable():
        llenar_fecha(frame, "#fecha_nacimiento_busqueda", fecha_nacimiento)

    nombre, ap1, ap2 = dividir_nombre_completo(paciente)
    primer_nombre = nombre.split()[0] if nombre else ""
    intentos = [(nombre, ap1, ap2)]
    if primer_nombre and primer_nombre != nombre:
        intentos.append((primer_nombre, ap1, ap2))

    ultimo_estado = "NO_ENCONTRADO"
    ultimos_textos: list[str] = []

    for idx, (nom_i, ap1_i, ap2_i) in enumerate(intentos):
        if idx > 0:
            if hay_alerta_limite_busqueda(frame):
                return (
                    "LIMITE_BUSQUEDA",
                    None,
                    ultimos_textos,
                    "SINBA reportó límite de búsqueda en el modal; selecciona o registra al paciente manualmente.",
                )
            time.sleep(1.2)

        for sel, val in (
            ("#nombre_paciente_busqueda", nom_i),
            ("#primer_apellido_paciente_busqueda", ap1_i),
            ("#segundo_apellido_paciente_busqueda", ap2_i),
        ):
            campo = frame.locator(sel)
            if campo.count() > 0 and campo.is_editable():
                campo.fill(val)

        time.sleep(0.3)
        frame.locator("button[onclick='buscarPaciente()']").click()
        esperar_pantalla_carga(frame)
        esperar_resultados_tabla(tbody, timeout_ms=12000)

        if hay_alerta_limite_busqueda(frame):
            return (
                "LIMITE_BUSQUEDA",
                None,
                [],
                "SINBA reportó límite de búsqueda; selecciona o registra al paciente manualmente.",
            )

        estado, fila, textos = _evaluar_filas_paciente(tbody, nombre_objetivo=paciente)
        ultimo_estado = estado
        ultimos_textos = textos
        if estado in ("ENCONTRADO", "AMBIGUO"):
            return estado, fila, textos, ""

    return ultimo_estado, None, ultimos_textos, ""


def _prellenar_modal_datos_paciente_con_pdf(frame, exp: dict[str, Any]) -> None:
    """
    Paso C: Prellena #modal_datos_paciente usando ÚNICAMENTE datos reales del PDF.
    NUNCA inventa valores genéricos para campos críticos faltantes (domicilio, CP, etc.).
    """
    dom = exp.get("domicilio") if isinstance(exp.get("domicilio"), dict) else {}
    tiene_curp = bool(exp.get("tiene_curp_valida"))
    curp_pac = (exp.get("curp_paciente") or "").strip().upper()
    paciente = (exp.get("paciente") or "").strip().upper()

    if tiene_curp and curp_pac:
        llenar_si_vacio(frame, "#curpPaciente", curp_pac)

    if paciente:
        nombre, ap1, ap2 = dividir_nombre_completo(paciente)
        llenar_si_vacio(frame, "#nombre", nombre)
        llenar_si_vacio(frame, "#primerApellido", ap1)
        if ap2:
            llenar_si_vacio(frame, "#segundoApellido", ap2)

    if exp.get("fecha_nacimiento"):
        try:
            fn = frame.locator("#fechaNacimiento")
            if fn.count() > 0 and fn.is_visible() and not fn.input_value().strip():
                llenar_fecha(frame, "#fechaNacimiento", exp.get("fecha_nacimiento", ""), desbloquear_si_vacio=True)
        except Exception:
            pass

    edad_num = str(exp.get("edad_numero") or "").strip()
    if edad_num:
        llenar_si_vacio(frame, "#edad", edad_num)
    if exp.get("edad_unidad"):
        dropdown_si_vacio(frame, "claveEdad_seleccionado", exp.get("edad_unidad", "AÑOS"), solo_exacto=True)

    # Sexo biológico (ya priorizó posición 11 de CURP válida en pdf_parser)
    if exp.get("sexo"):
        dropdown_si_vacio(frame, "sexo_seleccionado", exp.get("sexo", ""))

    # Entidad de nacimiento (solo si viene una entidad real, no 99 - SE IGNORA)
    ent_nac = (exp.get("entidad_nacimiento") or "").strip()
    if ent_nac and not ent_nac.startswith("99"):
        dropdown_si_vacio(frame, "entidadNacimiento_seleccionado", ent_nac, solo_exacto=True)

    # Reglas fijas / exactas del PDF
    seleccionar_dropdown(frame, "esMigranteRetornado_seleccionado", "2 - NO")
    if exp.get("lgbt"):
        seleccionar_dropdown(frame, "seIdentificaLgbt_seleccionado", exp.get("lgbt", "2 - NO"))
    if exp.get("derechohabiencia"):
        dropdown_si_vacio(frame, "afiliacion_seleccionado", exp.get("derechohabiencia", ""))

    # Domicilio: SOLO datos reales de la hoja PDF (sin inventar datos faltantes)
    if dom.get("entidad"):
        if dropdown_si_vacio(frame, "entidadResidencia_seleccionado", dom["entidad"], solo_exacto=True):
            esperar_pantalla_carga(frame, timeout_ms=5000)
            time.sleep(0.5)
    if dom.get("municipio"):
        if dropdown_si_vacio(frame, "municipioResidencia_seleccionado", dom["municipio"], solo_exacto=True):
            esperar_pantalla_carga(frame, timeout_ms=5000)
            time.sleep(0.55)
    if dom.get("localidad"):
        if dropdown_si_vacio(frame, "localidadResidencia_seleccionado", dom["localidad"], solo_exacto=True):
            esperar_pantalla_carga(frame, timeout_ms=5000)
            time.sleep(0.45)
    if dom.get("codigo_postal"):
        dropdown_si_vacio(frame, "codigoPostal_seleccionado", dom["codigo_postal"], solo_exacto=True)

    # Tipo de vialidad / asentamiento (regla 14) SOLO cuando la hoja SÍ trae calle/colonia reales
    if dom.get("nombre_vialidad"):
        dropdown_si_vacio(frame, "tipoVialidad_seleccionado", "99")
        llenar_si_vacio(frame, "#nombreVialidad", dom["nombre_vialidad"])
    if dom.get("numero_exterior"):
        llenar_si_vacio(frame, "#numeroExterior", dom["numero_exterior"])
    if dom.get("nombre_asentamiento"):
        dropdown_si_vacio(frame, "tipoAsentamiento_seleccionado", "45")
        llenar_si_vacio(frame, "#nombreAsentamiento", dom["nombre_asentamiento"])
    if dom.get("telefono"):
        llenar_si_vacio(frame, "#telefono", dom["telefono"])


def _detectar_faltantes_en_modal_paciente(frame) -> list[str]:
    """Inspecciona los campos obligatorios dentro de #modal_datos_paciente antes de guardar."""
    campos_requeridos = [
        ("#nombre", "Nombre"),
        ("#primerApellido", "Primer apellido"),
        ("#fechaNacimiento", "Fecha de nacimiento"),
        ("#sexo_seleccionado", "Sexo"),
        ("#entidadResidencia_seleccionado", "Entidad de residencia"),
        ("#municipioResidencia_seleccionado", "Municipio de residencia"),
        ("#localidadResidencia_seleccionado", "Localidad de residencia"),
        ("#nombreVialidad", "Nombre de vialidad"),
        ("#nombreAsentamiento", "Nombre de asentamiento"),
    ]
    faltantes: list[str] = []
    for sel, etiqueta in campos_requeridos:
        try:
            loc = frame.locator(sel)
            if loc.count() > 0:
                val = loc.first.input_value().strip()
                if not val:
                    faltantes.append(etiqueta)
        except Exception:
            pass

    # Verificar Código Postal (faltante solo si vacío y 'Se ignora CP' no está marcado ya)
    try:
        cp_loc = frame.locator("#codigoPostal_seleccionado")
        chk_cp = frame.locator("#seIgnoraCP")
        cp_ignorado = chk_cp.count() > 0 and chk_cp.first.is_checked()
        if cp_loc.count() > 0 and not cp_loc.first.input_value().strip() and not cp_ignorado:
            faltantes.append("Código Postal")
    except Exception:
        pass

    return faltantes


def gestionar_paciente_en_edge(
    frame,
    exp: dict[str, Any],
    reanudar_desde_paciente: bool = False,
) -> dict[str, Any]:
    """
    Ejecuta Pasos A, B, C y D del flujo Beta de Paciente con parada segura:
      - Paso A: Si #label_paciente ya coincide, omite el modal.
      - Paso B: Busca en #modal_buscar_paciente (CURP válida primero con respaldo Nombre+F.Nac.;
                si sin CURP válida, directo por Nombre+F.Nac.). Si no aparece o hay ambigüedad,
                DETIENE dejando el modal abierto.
      - Paso C: Prellena #modal_datos_paciente SOLO con datos reales del PDF. Si faltan campos
                críticos obligatorios (ej. domicilio), DETIENE dejando el formulario abierto.
      - Paso D: En modo reanudar, verifica que #label_paciente ya esté asignado y continúa.
    """
    paciente = (exp.get("paciente") or "").strip().upper()
    tiene_curp = bool(exp.get("tiene_curp_valida"))
    curp_pac = (exp.get("curp_paciente") or "").strip().upper() if tiene_curp else ""
    fecha_nac = (exp.get("fecha_nacimiento") or "").strip()

    # Paso D: Reanudación explícita después de intervención humana
    if reanudar_desde_paciente:
        modal_busq_vis = False
        modal_dat_vis = False
        try:
            modal_busq_vis = frame.locator("#modal_buscar_paciente").is_visible()
        except Exception:
            pass
        try:
            modal_dat_vis = frame.locator("#modal_datos_paciente").is_visible()
        except Exception:
            pass

        if modal_busq_vis or modal_dat_vis:
            return {
                "ok": False,
                "pausado_en_paciente": True,
                "paso": "MODAL_ABIERTO",
                "estado_paciente": "Requiere atención en Paciente",
                "motivo": (
                    "El modal de Paciente sigue abierto en Edge. Termina de seleccionar o guardar "
                    "al paciente en SINBA (hasta que aparezca su nombre en la barra superior) y vuelve a presionar 'Reanudar Urgencia'."
                ),
                "campos_faltantes": [],
            }

        asignado, label_actual = _hay_paciente_asignado_en_cabecera(frame)
        if not asignado:
            return {
                "ok": False,
                "pausado_en_paciente": True,
                "paso": "SIN_PACIENTE_EN_CABECERA",
                "estado_paciente": "Requiere atención en Paciente",
                "motivo": (
                    "Aún no hay un paciente seleccionado en la barra superior de SINBA (#label_paciente). "
                    "Búscalo o regístralo manualmente en Edge y presiona 'Reanudar Urgencia'."
                ),
                "campos_faltantes": [],
            }

        return {
            "ok": True,
            "pausado_en_paciente": False,
            "paso": "REANUDADO_MANUAL",
            "detalle": f"Reanudado con paciente asignado en cabecera: {label_actual}",
            "label_paciente": label_actual,
        }

    # Paso A: Si #label_paciente ya muestra al paciente correcto, omitir modal
    ya_ok, label_actual = _paciente_ya_coincide(frame, curp_pac, tiene_curp, paciente)
    if ya_ok:
        return {
            "ok": True,
            "pausado_en_paciente": False,
            "paso": "YA_SELECCIONADO",
            "detalle": f"Paciente ya activo en cabecera: {label_actual}",
            "label_paciente": label_actual,
        }

    # Abrir modal de datos y búsqueda de paciente
    cerrar_modales_y_dimmer(frame)
    btn_paciente = frame.locator("#col_paciente button, button[onclick*='modal_datos_paciente']").first
    try:
        btn_paciente.click(timeout=3000)
    except Exception:
        cerrar_modales_y_dimmer(frame)
        btn_paciente.evaluate("el => el.click()")

    frame.locator("#modal_datos_paciente").wait_for(state="visible", timeout=5000)
    time.sleep(0.45)

    frame.locator("#bt_buscar_paciente").click()
    frame.locator("#modal_buscar_paciente").wait_for(state="visible", timeout=5000)
    time.sleep(0.45)
    tbody = frame.locator("#contenido_buscar_paciente")

    # Paso B: Búsqueda inteligente en #modal_buscar_paciente
    estado_busq = "NO_ENCONTRADO"
    fila_match = None
    metodo_busq = ""
    detalle_err = ""

    if tiene_curp and curp_pac:
        try:
            radio_curp = frame.locator("#busqueda_paciente_curp")
            if radio_curp.count() > 0:
                radio_curp.locator("xpath=ancestor::div[contains(@class,'radio')]").click()
                time.sleep(0.2)
        except Exception:
            pass
        llenar_input(frame, "#curp_paciente_busqueda", curp_pac)
        time.sleep(0.25)
        frame.locator("button[onclick='buscarPaciente()']").click()
        esperar_pantalla_carga(frame)
        esperar_resultados_tabla(tbody, timeout_ms=12000)

        if hay_alerta_limite_busqueda(frame):
            return {
                "ok": False,
                "pausado_en_paciente": True,
                "paso": "LIMITE_BUSQUEDA",
                "estado_paciente": "Requiere atención en Paciente",
                "motivo": "SINBA reportó límite de búsqueda al buscar por CURP. Selecciona o registra al paciente manualmente y presiona 'Reanudar Urgencia'.",
                "campos_faltantes": [],
            }

        estado_busq, fila_match, _ = _evaluar_filas_paciente(tbody, curp_objetivo=curp_pac)
        if estado_busq == "ENCONTRADO":
            metodo_busq = f"CURP ({curp_pac})"
        elif estado_busq == "AMBIGUO":
            # Detener dejando el modal abierto
            return {
                "ok": False,
                "pausado_en_paciente": True,
                "paso": "AMBIGUO_CURP",
                "estado_paciente": "Requiere atención en Paciente",
                "motivo": (
                    f"Se encontraron resultados ambiguos para la CURP '{curp_pac}' ({paciente}). "
                    "El modal quedó abierto en Edge: elige el registro correcto manualmente y presiona 'Reanudar Urgencia'."
                ),
                "campos_faltantes": [],
            }
        else:
            # Respaldo: intentar búsqueda por Nombre + Apellidos + Fecha de nacimiento
            estado_busq, fila_match, _, detalle_err = _buscar_por_nombre_en_modal(frame, tbody, paciente, fecha_nac)
            if estado_busq == "ENCONTRADO":
                metodo_busq = f"Nombre + F. Nac. (respaldo tras CURP {curp_pac})"
    else:
        # Sin CURP válida: directo por Nombre + Apellidos + Fecha de nacimiento
        estado_busq, fila_match, _, detalle_err = _buscar_por_nombre_en_modal(frame, tbody, paciente, fecha_nac)
        if estado_busq == "ENCONTRADO":
            metodo_busq = f"Nombre + F. Nac. ({fecha_nac})"

    # Regla de parada en Paso B si NO aparece o hay ambigüedad (dejar modal ABIERTO)
    if estado_busq != "ENCONTRADO" or fila_match is None:
        if detalle_err:
            motivo_pausa = detalle_err
        elif estado_busq == "AMBIGUO":
            motivo_pausa = (
                f"Resultados ambiguos o sin coincidencia exacta para '{paciente}' en SINBA. "
                "El modal de búsqueda quedó abierto en Edge: selecciona o registra al paciente manualmente y presiona 'Reanudar Urgencia'."
            )
        else:
            motivo_pausa = (
                f"Paciente '{paciente}' no encontrado en SINBA"
                + (f" (CURP: {curp_pac} / F. Nac.: {fecha_nac})" if curp_pac else f" (Sin CURP válida · F. Nac.: {fecha_nac or 'N/D'})")
                + ". El modal quedó abierto en Edge: búscalo o regístralo manualmente y presiona 'Reanudar Urgencia'."
            )
        return {
            "ok": False,
            "pausado_en_paciente": True,
            "paso": estado_busq,
            "estado_paciente": "Requiere atención en Paciente",
            "motivo": motivo_pausa,
            "campos_faltantes": exp.get("domicilio_faltantes") or [],
        }

    # Seleccionar fila única exacta y pasar a #modal_datos_paciente
    if not _clic_fila_paciente(frame, fila_match):
        return {
            "ok": False,
            "pausado_en_paciente": True,
            "paso": "ERROR_SELECCION_FILA",
            "estado_paciente": "Requiere atención en Paciente",
            "motivo": (
                f"Se localizó a '{paciente}', pero el modal de búsqueda no se cerró automáticamente. "
                "Selecciónalo manualmente en Edge y presiona 'Reanudar Urgencia'."
            ),
            "campos_faltantes": [],
        }

    frame.locator("#modal_datos_paciente").wait_for(state="visible", timeout=5000)
    time.sleep(0.55)

    # Paso C: Completar campos faltantes ÚNICAMENTE con datos reales del PDF
    _prellenar_modal_datos_paciente_con_pdf(frame, exp)
    time.sleep(0.35)

    # Regla de parada por datos insuficientes: NO inventar campos críticos
    faltantes_modal = _detectar_faltantes_en_modal_paciente(frame)
    if faltantes_modal:
        return {
            "ok": False,
            "pausado_en_paciente": True,
            "paso": "DATOS_INSUFICIENTES",
            "estado_paciente": "Requiere atención en Paciente",
            "motivo": (
                f"Faltan campos obligatorios en los datos del paciente '{paciente}' "
                f"({', '.join(faltantes_modal)}). El formulario quedó prellenado y abierto en Edge sin inventar datos; "
                "complétalos manualmente, guarda el paciente y presiona 'Reanudar Urgencia'."
            ),
            "campos_faltantes": faltantes_modal,
        }

    # Guardar paciente en sesión de SINBA (solo si no hubo faltantes)
    btn_guardar_pac = frame.locator("#modal_datos_paciente button[onclick*='guardarPacienteSesion']").first
    btn_guardar_pac.scroll_into_view_if_needed()
    try:
        btn_guardar_pac.click(timeout=3000)
    except Exception:
        btn_guardar_pac.evaluate("el => el.click()")

    try:
        frame.locator("#modal_datos_paciente").wait_for(state="hidden", timeout=4500)
    except Exception:
        # Si SINBA mostró errores de validación, NO cerrar el modal: pausar para revisión humana
        errores_sinba: list[str] = []
        try:
            errores_sinba = [
                e.strip()
                for e in frame.locator("#modal_datos_paciente .field.error label").all_inner_texts()
                if e.strip()
            ]
        except Exception:
            pass
        return {
            "ok": False,
            "pausado_en_paciente": True,
            "paso": "VALIDACION_SINBA_PACIENTE",
            "estado_paciente": "Requiere atención en Paciente",
            "motivo": (
                f"SINBA solicitó completar o corregir campos obligatorios en el modal de Paciente para '{paciente}'"
                + (f": {', '.join(errores_sinba)}." if errores_sinba else ".")
                + " El modal quedó abierto en Edge; corrígelos, guarda el paciente y presiona 'Reanudar Urgencia'."
            ),
            "campos_faltantes": errores_sinba,
        }

    cerrar_modales_y_dimmer(frame)
    asignado, label_final = _hay_paciente_asignado_en_cabecera(frame)
    if not asignado:
        return {
            "ok": False,
            "pausado_en_paciente": True,
            "paso": "NO_CONFIRMADO_CABECERA",
            "estado_paciente": "Requiere atención en Paciente",
            "motivo": (
                f"No se confirmó al paciente '{paciente}' en la barra superior de SINBA. "
                "Verifica en Edge y presiona 'Reanudar Urgencia'."
            ),
            "campos_faltantes": [],
        }

    return {
        "ok": True,
        "pausado_en_paciente": False,
        "paso": "SELECCIONADO_AUTO",
        "detalle": f"Seleccionado por {metodo_busq}: {label_final}",
        "label_paciente": label_final,
    }


# ============================================================================
# PROFESIONAL Y HOJA DE URGENCIAS
# ============================================================================

def _profesional_ya_coincide(frame, curp: str, medico: str) -> bool:
    try:
        label_prof = frame.locator("#label_profesional").inner_text().strip()
        norm_label = normalizar_texto(label_prof)
        if not norm_label or "SELECCIONE UN PROFESIONAL" in norm_label:
            return False
        if curp and curp in norm_label:
            return True
        tokens_med = [t for t in normalizar_texto(medico).split() if len(t) > 1]
        if tokens_med and all(tok in norm_label for tok in tokens_med):
            return True
    except Exception:
        pass
    return False


def seleccionar_profesional(frame, exp: dict[str, Any], forzar: bool = False) -> tuple[bool, str]:
    medico = (exp.get("medico") or "").strip().upper()
    curp = (exp.get("curp_medico") or "").strip().upper()
    if not medico and not curp:
        return False, "Sin médico ni CURP en el expediente"

    if not forzar and _profesional_ya_coincide(frame, curp, medico):
        actual = frame.locator("#label_profesional").inner_text().strip()
        return True, f"Ya activo en cabecera: {actual}"

    cerrar_modales_y_dimmer(frame)
    btn_prof = frame.locator("#col_profesional button, button[onclick*='modal_datos_profesional']").first
    try:
        btn_prof.click(timeout=3000)
    except Exception:
        cerrar_modales_y_dimmer(frame)
        btn_prof.evaluate("el => el.click()")

    frame.locator("#modal_datos_profesional").wait_for(state="visible", timeout=5000)
    frame.locator("#bt_buscar_profesional").click()
    frame.locator("#modal_buscar_profesional").wait_for(state="visible", timeout=5000)

    tbody = frame.locator("#contenido_buscar_profesional")
    seleccionado = False
    metodo_usado = ""

    # 1. Priorizar búsqueda por CURP del médico
    if curp:
        try:
            radio_curp = frame.locator("#busqueda_profesional_curp")
            if radio_curp.count() > 0:
                radio_curp.locator("xpath=ancestor::div[contains(@class,'radio')]").click()
                time.sleep(0.25)
        except Exception:
            pass
        llenar_input(frame, "#curp_profesional_busqueda", curp)
        frame.locator("button[onclick='buscarProfesional()']").click()
        esperar_pantalla_carga(frame, timeout_ms=7000)
        esperar_resultados_tabla(tbody, timeout_ms=7000)
        seleccionado = seleccionar_fila_tabla(tbody, curp, permitir_parcial=True)
        if seleccionado:
            metodo_usado = f"CURP ({curp})"

    # 2. Respaldo por nombre si no había CURP o no hubo resultado por CURP
    if not seleccionado and medico:
        try:
            frame.locator("#busqueda_profesional_nombre").locator(
                "xpath=ancestor::div[contains(@class,'radio')]"
            ).click()
            time.sleep(0.3)
        except Exception:
            pass
        nombre, ap1, ap2 = dividir_nombre_completo(medico)
        llenar_input(frame, "#nombre_profesional_busqueda", nombre)
        llenar_input(frame, "#primer_apellido_profesional_busqueda", ap1)
        if ap2:
            llenar_input(frame, "#segundo_apellido_profesional_busqueda", ap2)
        frame.locator("button[onclick='buscarProfesional()']").click()
        esperar_pantalla_carga(frame, timeout_ms=7000)
        esperar_resultados_tabla(tbody, timeout_ms=7000)
        seleccionado = seleccionar_fila_tabla(tbody, medico, permitir_parcial=True)
        if seleccionado:
            metodo_usado = f"Nombre ({medico})"

    if seleccionado:
        frame.locator("#modal_datos_profesional").wait_for(state="visible", timeout=5000)
        btn_guardar_prof = frame.locator("#modal_datos_profesional button[onclick*='guardarProfesionalSesion']").first
        btn_guardar_prof.scroll_into_view_if_needed()
        try:
            btn_guardar_prof.click(timeout=3000)
        except Exception:
            btn_guardar_prof.evaluate("el => el.click()")
        try:
            frame.locator("#modal_datos_profesional").wait_for(state="hidden", timeout=5000)
        except Exception:
            pass
        cerrar_modales_y_dimmer(frame)
        label_prof = frame.locator("#label_profesional").inner_text().strip()
        if label_prof and "SELECCIONE UN PROFESIONAL" not in normalizar_texto(label_prof):
            return True, f"Seleccionado por {metodo_usado}: {label_prof}"

    try:
        frame.locator("#modal_buscar_profesional button[onclick*='cerrarModal']").first.click(timeout=2000)
    except Exception:
        pass
    try:
        btn_cerrar_prof = frame.locator("#modal_datos_profesional button[onclick*='cerrarProfesionalSesion']")
        if btn_cerrar_prof.count() > 0 and btn_cerrar_prof.first.is_visible():
            btn_cerrar_prof.first.click(timeout=2000)
    except Exception:
        pass
    cerrar_modales_y_dimmer(frame)
    return False, f"No se pudo confirmar al profesional '{medico}' ({curp or 'sin CURP'})."


def intentar_llenar_causa_externa(frame, exp: dict[str, Any]) -> tuple[bool, list[str]]:
    ce = exp.get("causa_externa") if isinstance(exp.get("causa_externa"), dict) else {}
    desc = (ce.get("descripcion") or "SE DESCONOCE").strip().upper()
    codigo_ce = (ce.get("codigo_cie") or "X589").strip().upper()
    folio_les = (ce.get("folio_lesion") or "9999").strip().upper()

    llenados: list[str] = []
    time.sleep(0.4)

    for sel in ("#descripcionCausaExterna", "#causaExternaDescripcion", "#descripcion_causa_externa"):
        try:
            loc = frame.locator(sel)
            if loc.count() > 0 and loc.first.is_visible() and loc.first.is_editable():
                llenar_input(frame, sel, desc)
                llenados.append(f"Descripción ({desc})")
                break
        except Exception:
            pass

    for sel in ("#codigoCIECausaExterna", "#codigoCieCausaExterna", "#cieCausaExterna"):
        try:
            loc = frame.locator(sel)
            if loc.count() > 0 and loc.first.is_visible() and loc.first.is_editable():
                seleccionar_cie(frame, sel, codigo_ce)
                llenados.append(f"CIE Causa Ext ({codigo_ce})")
                break
        except Exception:
            pass

    for sel in ("#folioHojaLesion", "#folioLesion", "#folio_hoja_lesiones", "#folioLesiones"):
        try:
            loc = frame.locator(sel)
            if loc.count() > 0 and loc.first.is_visible() and loc.first.is_editable():
                llenar_input(frame, sel, folio_les)
                llenados.append(f"Folio Lesión ({folio_les})")
                break
        except Exception:
            pass

    return len(llenados) >= 2, llenados


def _resolver_alta_por(valor_raw: str) -> str:
    alta_norm = normalizar_texto(valor_raw)
    if not alta_norm:
        return ""
    mapa_alta_por = [
        ("1", "HOSPITALIZ", "1 - HOSPITALIZACIÓN"),
        ("2", "CONSULTA EXTERNA", "2 - CONSULTA EXTERNA"),
        ("3", "TRASLADO", "3 - TRASLADO A OTRA UNIDAD"),
        ("4", "DOMICILIO", "4 - DOMICILIO"),
        ("5", "DEFUNC", "5 - DEFUNCIÓN"),
        ("6", "FUGA", "6 - FUGA"),
        ("7", "VOLUNTAD", "7 - VOLUNTAD PROPIA"),
        ("8", "OTRO", "8 - OTRO"),
    ]
    for clave, palabra, opcion in mapa_alta_por:
        if alta_norm == clave or alta_norm.startswith(f"{clave} -") or alta_norm.startswith(f"{clave}-") or palabra in alta_norm:
            return opcion
    return valor_raw.strip().upper()


def resolver_pestana_destino(
    cdp_url: str = CDP_URL,
    target_id: str | None = None,
) -> dict[str, Any]:
    """
    Valida conectividad CDP y determina la pestaña SINBA exacta a utilizar.
    Si target_id no se especifica, selecciona automáticamente la primera pestaña SINBA libre.
    """
    listado = listar_pestanas_sinba(cdp_url=cdp_url, timeout=1.5)
    if not listado["conectado"]:
        raise RuntimeError(
            "No se pudo conectar a Microsoft Edge en http://127.0.0.1:9222. "
            "Inicie Microsoft Edge con depuración remota e ingrese a SINBA."
        )
    pestanas = listado["pestanas"]
    if not pestanas:
        raise PestanaNoEncontradaError(
            "Microsoft Edge está activo en el puerto 9222, pero no se encontró ninguna pestaña abierta de SINBA."
        )

    tid = (target_id or "").strip()
    if tid:
        for p in pestanas:
            if p["target_id"] == tid:
                if p["ocupada"]:
                    raise PestanaOcupadaError(
                        f"{p['indice_visual']} ya está ejecutando una captura en curso. "
                        "Seleccione otra pestaña disponible o espere a que finalice."
                    )
                return p
        raise PestanaNoEncontradaError(
            "La pestaña de SINBA seleccionada ya fue cerrada o no está disponible. "
            "Actualice la lista y seleccione otra pestaña."
        )

    # Sin target_id explícito: priorizar la primera pestaña SINBA libre
    for p in pestanas:
        if not p["ocupada"]:
            return p

    raise PestanaOcupadaError(
        "Todas las pestañas abiertas de SINBA se encuentran actualmente en captura. "
        "Espere a que termine una o abra una pestaña adicional de SINBA."
    )


def llenar_expediente_en_edge(
    exp: dict[str, Any],
    cdp_url: str = CDP_URL,
    forzar_profesional: bool = False,
    incluir_paciente: bool = True,
    reanudar_desde_paciente: bool = False,
    guardar_json_actual: bool = True,
    target_id: str | None = None,
    on_pestana_adquirida: Any = None,
) -> dict[str, Any]:
    """
    Llena el formulario activo de SINBA en la pestaña exacta (target_id) de Microsoft Edge:
      - Bloqueo independiente por target_id (permite hasta 2 capturas simultáneas en pestañas distintas).
      - No cambia el foco de otras pestañas abiertas ni depende de pages[0].
      - Si incluir_paciente=True: ejecuta Pasos A/B/C/D con parada segura si faltan datos.
      - Usa el folio de Estadística calculado (MM+AA+0+consecutivo.zfill(3)), nunca el del PDF.
      - OMITE Procedimientos, Medicamentos y Médicos (Especialidad).
      - NUNCA presiona #bt_guardar.
    """
    if guardar_json_actual:
        with _EXP_FILE_LOCK:
            try:
                data_bytes = json.dumps(exp, indent=2, ensure_ascii=False).encode("utf-8")
                fd, tmp_name = tempfile.mkstemp(dir=str(BASE_DIR), prefix=".exp_", suffix=".tmp")
                try:
                    with os.fdopen(fd, "wb") as f_tmp:
                        f_tmp.write(data_bytes)
                        f_tmp.flush()
                    os.replace(tmp_name, EXPEDIENTE_PATH)
                except Exception:
                    try:
                        os.unlink(tmp_name)
                    except OSError:
                        pass
            except Exception:
                pass

    fijos = exp.get("valores_fijos") if isinstance(exp.get("valores_fijos"), dict) else {}
    revision_manual: list[str] = []

    folio_prelim = str(exp.get("folio") or "").strip()
    tid_solicitado = (target_id or "").strip()
    if tid_solicitado:
        pestana_dest = resolver_pestana_destino(cdp_url=cdp_url, target_id=tid_solicitado)
        resolved_tid = pestana_dest["target_id"]
        indice_visual = pestana_dest["indice_visual"]
        _TAB_LOCKS.adquirir(resolved_tid, folio=folio_prelim, indice_visual=indice_visual)
    else:
        # Sin target_id explícito: intentar adquirir de forma atómica la primera pestaña SINBA libre
        listado_tabs = listar_pestanas_sinba(cdp_url=cdp_url, timeout=1.5)
        if not listado_tabs["conectado"]:
            raise RuntimeError(
                "No se pudo conectar a Microsoft Edge en http://127.0.0.1:9222. "
                "Inicie Microsoft Edge con depuración remota e ingrese a SINBA."
            )
        pestanas_disp = listado_tabs["pestanas"]
        if not pestanas_disp:
            raise PestanaNoEncontradaError(
                "Microsoft Edge está activo en el puerto 9222, pero no se encontró ninguna pestaña abierta de SINBA."
            )
        pestana_dest = None
        for cand in pestanas_disp:
            if cand.get("ocupada"):
                continue
            try:
                _TAB_LOCKS.adquirir(
                    cand["target_id"],
                    folio=folio_prelim,
                    indice_visual=cand["indice_visual"],
                )
                pestana_dest = cand
                break
            except PestanaOcupadaError:
                continue
        if pestana_dest is None:
            raise PestanaOcupadaError(
                "Todas las pestañas abiertas de SINBA se encuentran actualmente en captura. "
                "Espere a que termine una o abra una pestaña adicional de SINBA."
            )
        resolved_tid = pestana_dest["target_id"]
        indice_visual = pestana_dest["indice_visual"]

    pestana_etiqueta = f"{indice_visual} [{resolved_tid[:8]}]"
    try:
        if callable(on_pestana_adquirida):
            try:
                on_pestana_adquirida(pestana_dest, pestana_etiqueta)
            except Exception:
                pass
        cdp_directo = cdp_url.replace("://localhost:", "://127.0.0.1:")
        _asegurar_no_proxy_loopback()
        with sync_playwright() as p:
            browser = None
            ultimo_error: Exception | None = None
            for intento in range(2):
                try:
                    ws_endpoint = _resolver_cdp_ws_url(cdp_directo, timeout=2.5)
                    browser = p.chromium.connect_over_cdp(ws_endpoint, timeout=15000)
                    break
                except Exception as exc:
                    ultimo_error = exc
                    if intento == 0:
                        time.sleep(0.45)
            if browser is None:
                raise RuntimeError(
                    f"No se pudo establecer conexión CDP estable con Microsoft Edge: {ultimo_error}"
                ) from ultimo_error

            # Operar exactamente sobre el target_id seleccionado sin robar el foco de otras pestañas
            page = buscar_pagina_sinba(browser, target_id=resolved_tid)
            frame = page.frame_locator("iframe").first

            # 0. Apartado de Paciente (Beta) o Reanudación tras intervención humana
            paciente_res: dict[str, Any] = {
                "ok": True,
                "pausado_en_paciente": False,
                "paso": "OMITIDO",
                "detalle": "Modal de paciente omitido por configuración.",
            }
            if incluir_paciente or reanudar_desde_paciente:
                paciente_res = gestionar_paciente_en_edge(
                    frame,
                    exp,
                    reanudar_desde_paciente=reanudar_desde_paciente,
                )
                if paciente_res.get("pausado_en_paciente"):
                    # PARADA SEGURA: NO cerrar modal ni llenar Urgencias todavía
                    return {
                        "ok": False,
                        "pausado_en_paciente": True,
                        "target_id": resolved_tid,
                        "indice_visual": indice_visual,
                        "pestana_edge": pestana_etiqueta,
                        "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
                        "estado_paciente": paciente_res.get("estado_paciente", "Requiere atención en Paciente"),
                        "paso_paciente": paciente_res.get("paso", ""),
                        "motivo_pausa": paciente_res.get("motivo", ""),
                        "campos_faltantes": paciente_res.get("campos_faltantes", []),
                        "mensaje": paciente_res.get("motivo", "Detenido en apartado de Paciente."),
                    }

            # 1. Profesional en barra superior (prioriza CURP del médico)
            prof_ok, prof_detalle = seleccionar_profesional(frame, exp, forzar=forzar_profesional)
            if not prof_ok:
                revision_manual.append(f"Profesional que dio la consulta ({prof_detalle})")

            # Fechas y horas de ingreso
            fecha_ing, hora_ing = separar_fecha_hora(exp.get("hora_ingreso", ""))
            fecha_ing = (exp.get("fecha_ingreso") or fecha_ing or "").strip()

            # 2. Folio de Estadística (8 dígitos) y demográficos
            folio_final = (exp.get("folio") or "").strip()
            if not (len(folio_final) == 8 and folio_final.isdigit()):
                folio_final = construir_folio(exp, fecha_ing)

            if folio_final:
                llenar_input(frame, "#folio", folio_final)
            else:
                revision_manual.append("Folio de Estadística (no calculado)")

            indigena = exp.get("indigena") or fijos.get("indigena") or "2 - NO"
            afromex = exp.get("afromexicano") or fijos.get("afromexicano") or "2 - NO"
            seleccionar_dropdown(frame, "seConsideraIndigena_seleccionado", indigena)
            seleccionar_dropdown(frame, "seConsideraAfromexicano_seleccionado", afromex)

            # 3. Estancia y atención (#form_estancia_1) — valores REALES del PDF
            at_prehosp = exp.get("atencion_prehospitalaria") or fijos.get("atencion_prehospitalaria") or "2 - NO"
            seleccionar_dropdown(frame, "atencionPreHospitalaria_seleccionado", at_prehosp)

            if hora_ing:
                llenar_input(frame, "#horaIngreso", hora_ing)
            else:
                revision_manual.append("Hora de ingreso")

            if fecha_ing:
                llenar_fecha(frame, "#fechaIngreso", fecha_ing)
            else:
                revision_manual.append("Fecha de ingreso")

            tipo_urgencia = (exp.get("tipo_urgencia") or "").strip()
            if tipo_urgencia:
                asegurar_dropdown_valor(frame, "tipoUrgencia_seleccionado", tipo_urgencia)
            else:
                revision_manual.append("Tipo de urgencia (vacío en el registro)")

            motivo = (exp.get("motivo_atencion") or "").strip()
            if motivo:
                asegurar_dropdown_valor(frame, "motivoAtencion_seleccionado", motivo)
            else:
                motivo = "1 - ACCIDENTES, ENVENENAMIENTO Y VIOLENCIAS" if exp.get("requiere_causa_externa") else "2 - MÉDICA"
                asegurar_dropdown_valor(frame, "motivoAtencion_seleccionado", motivo)
                revision_manual.append(f"Motivo de atención (asignado por defecto: {motivo})")

            tipo_cama = (exp.get("tipo_cama") or "").strip()
            if tipo_cama:
                asegurar_dropdown_valor(frame, "tipoCama_seleccionado", tipo_cama)
            else:
                revision_manual.append("Tipo de cama (vacío en el registro)")

            # Mujer en edad fértil y Semanas de gestación (<select> dinámicos en SINBA)
            mujer_ef = (exp.get("mujer_edad_fertil") or "").strip()
            semanas_gest = str(exp.get("semanas_gestacion") or "").strip()
            mef_norm = normalizar_texto(mujer_ef)
            es_embarazo = bool(
                mef_norm
                and (mef_norm.startswith("1") or ("EMBARAZ" in mef_norm and "NO ESTABA" not in mef_norm))
            )
            if mujer_ef:
                mef_ok, mef_det = seleccionar_select_por_etiqueta(
                    frame,
                    "MUJER EN EDAD FERTIL",
                    mujer_ef,
                    ids_respaldo=("mujerEdadFertil", "mujerEdadFertil_seleccionado", "condicionEmbarazo", "edadFertil"),
                    timeout_ms=3500,
                )
                if not mef_ok:
                    revision_manual.append(f"Mujer en edad fértil ({mujer_ef}): {mef_det}")
                elif es_embarazo and semanas_gest:
                    time.sleep(0.35)
                    esperar_pantalla_carga(frame, timeout_ms=5000)
                    sem_ok, sem_det = seleccionar_select_por_etiqueta(
                        frame,
                        "SEMANAS DE GESTACION",
                        semanas_gest,
                        ids_respaldo=("semanasGestacion", "semanasGestacion_seleccionado", "semanasEmbarazo", "semanas"),
                        timeout_ms=5000,
                    )
                    if not sem_ok:
                        revision_manual.append(f"Semanas de gestación ({semanas_gest}): {sem_det}")
                elif es_embarazo and not semanas_gest:
                    revision_manual.append("Semanas de gestación (embarazo sin semanas registradas en el expediente)")

            traslado = exp.get("traslado_transitorio") or fijos.get("traslado_transitorio") or "2 - NO"
            seleccionar_dropdown(frame, "trasladoTransitorio_seleccionado", traslado)

            fecha_alt, hora_alt = separar_fecha_hora(exp.get("hora_alta", ""))
            fecha_alt = (exp.get("fecha_alta") or fecha_alt or fecha_ing).strip()
            if hora_alt:
                llenar_input(frame, "#horaAlta", hora_alt)
            else:
                revision_manual.append("Hora de alta")

            if fecha_alt:
                llenar_fecha(frame, "#fechaAlta", fecha_alt)
            else:
                revision_manual.append("Fecha de alta")

            alta_por = _resolver_alta_por(exp.get("alta_por", ""))
            if alta_por:
                asegurar_dropdown_valor(frame, "altaPor_seleccionado", alta_por)
            else:
                revision_manual.append("Alta por / enviado a (vacío en el registro)")

            # 4. Diagnóstico principal (CIE-10) y reselección (#form_estancia_2)
            descripcion_cie = (exp.get("descripcion_cie") or "").strip()
            if descripcion_cie:
                llenar_input(frame, "#descripcionAfeccionPrincipal", descripcion_cie)
            else:
                revision_manual.append("Descripción de la afección principal")

            cie10 = (exp.get("cie10") or "").strip().upper()
            cie_ok = seleccionar_cie(frame, "#codigoCIEAfeccionPrincipal", cie10)
            if not cie_ok and cie10:
                revision_manual.append(f"Confirmar selección de CIE-10 '{cie10}' en el autocompletado")

            try:
                if frame.locator("#afeccionPrincipalReseleccionada").is_visible():
                    seleccionar_cie(frame, "#afeccionPrincipalReseleccionada", cie10)
            except Exception:
                pass

            # Aviso de diagnósticos adicionales (hasta 5 códigos CIE-10) para captura manual
            diags_exp = exp.get("diagnosticos") if isinstance(exp.get("diagnosticos"), list) else []
            if len(diags_exp) > 1:
                extras_cie = [
                    f"{str(d.get('codigo') or '').strip().upper()}"
                    + (f" ({str(d.get('descripcion') or '').strip()[:45]})" if d.get("descripcion") else "")
                    for d in diags_exp[1:5]
                    if isinstance(d, dict) and str(d.get("codigo") or "").strip()
                ]
                if extras_cie:
                    revision_manual.append(
                        f"Múltiples diagnósticos ({len(diags_exp)} códigos): capturar manualmente en SINBA "
                        f"los diagnósticos adicionales -> {'; '.join(extras_cie)}."
                    )

            # Aviso si se trata de paciente desconocido/inconsciente ("NN") con campos pendientes
            if exp.get("es_paciente_desconocido"):
                pend_nn = exp.get("campos_pendientes_confirmar") or []
                if pend_nn:
                    revision_manual.append(
                        f"Perfil Paciente NN / Desconocido activo: confirmar manualmente ({len(pend_nn)} campo(s) marcados en amarillo) antes de guardar."
                    )
                else:
                    revision_manual.append(
                        "Perfil Paciente NN / Desconocido activo: verificar datos administrativos en SINBA antes de guardar."
                    )

            # 5. Causa externa (solo si CIE-10 inicia con S, T, U o V)
            causa_externa_aplicada = False
            ce_llenados: list[str] = []
            if exp.get("requiere_causa_externa") or cie10.startswith(("S", "T", "U", "V")):
                ce_cfg = exp.get("causa_externa") if isinstance(exp.get("causa_externa"), dict) else {}
                ce_cod = ce_cfg.get("codigo_cie") or "X589"
                ce_desc = ce_cfg.get("descripcion") or "SE DESCONOCE"
                ce_fol = ce_cfg.get("folio_lesion") or "9999"
                causa_externa_aplicada, ce_llenados = intentar_llenar_causa_externa(frame, exp)
                if causa_externa_aplicada:
                    revision_manual.append(
                        f"Causa externa prellenada ({', '.join(ce_llenados)}): verificar {ce_cod} / {ce_desc} / {ce_fol}."
                    )
                else:
                    revision_manual.append(
                        f"Causa externa requerida ({cie10}): verificar/capturar {ce_cod} / {ce_desc} / {ce_fol} en la sección correspondiente."
                    )

            # Se omiten Procedimientos, Medicamentos y Médicos (Especialidad) según reglas_de_captura_sinba.md
            # NUNCA se presiona #bt_guardar automáticamente.
            try:
                prof_cabecera = frame.locator("#label_profesional").inner_text().strip()
            except Exception:
                prof_cabecera = ""
            pac_cabecera = _leer_label_paciente(frame)

            return {
                "ok": True,
                "pausado_en_paciente": False,
                "target_id": resolved_tid,
                "indice_visual": indice_visual,
                "pestana_edge": pestana_etiqueta,
                "timestamp": datetime.now().strftime("%d/%m/%Y %H:%M:%S"),
                "folio_aplicado": folio_final,
                "paciente_paso": paciente_res.get("paso", "OMITIDO"),
                "paciente_detalle": paciente_res.get("detalle", ""),
                "paciente_cabecera": pac_cabecera,
                "profesional_ok": prof_ok,
                "profesional_detalle": prof_detalle,
                "profesional_cabecera": prof_cabecera,
                "ingreso": f"{fecha_ing} {hora_ing}".strip(),
                "alta": f"{fecha_alt} {hora_alt}".strip(),
                "tipo_urgencia": tipo_urgencia,
                "motivo_atencion": motivo,
                "tipo_cama": tipo_cama,
                "mujer_edad_fertil": mujer_ef,
                "semanas_gestacion": semanas_gest if es_embarazo else "",
                "alta_por": alta_por,
                "cie10": cie10,
                "causa_externa_aplicada": causa_externa_aplicada,
                "revision_manual": revision_manual,
                "mensaje": (
                    f"Folio {folio_final} capturado en {indice_visual} (detenido antes de #bt_guardar). "
                    "Revise el formulario en SINBA y guarde manualmente."
                ),
            }
    finally:
        _TAB_LOCKS.liberar(resolved_tid)


def main():
    exp = cargar_expediente()
    res = llenar_expediente_en_edge(exp, guardar_json_actual=False)
    if res.get("pausado_en_paciente"):
        print("\n=== DETENIDO EN APARTADO DE PACIENTE (REQUIERE INTERVENCIÓN HUMANA) ===")
        print(f"Motivo: {res['motivo_pausa']}")
        if res.get("campos_faltantes"):
            print(f"Campos faltantes: {', '.join(res['campos_faltantes'])}")
        return

    print("\n=== RESUMEN DE LLENADO SINBA (SIN GUARDAR) ===")
    print(f"Folio aplicado: {res['folio_aplicado']}")
    print(f"Paciente en cabecera: {res['paciente_cabecera']} ({res['paciente_detalle']})")
    print(f"Profesional en cabecera: {res['profesional_cabecera']} ({res['profesional_detalle']})")
    print(f"Ingreso: {res['ingreso']} | Alta: {res['alta']}")
    print(f"Urgencia: {res['tipo_urgencia']} | Motivo: {res['motivo_atencion']} | Cama: {res['tipo_cama']} | Alta por: {res['alta_por']}")
    print(f"CIE-10: {res['cie10']}")
    if res["revision_manual"]:
        print("Campos para revisión manual antes de presionar Guardar:")
        for item in res["revision_manual"]:
            print(f"  - {item}")
    else:
        print("Todos los campos principales quedaron listos para revisión.")
    print("Detenido antes de #bt_guardar. Revisa el formulario en Edge y guarda manualmente.")


if __name__ == "__main__":
    main()
