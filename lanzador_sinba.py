# -*- coding: utf-8 -*-
# Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
# Sistema de Asistencia para Captura SINBA — Ventana de control local sin consola.
# Prohibida su reproducción, redistribución o apropiación no autorizada.

from __future__ import annotations

import ctypes
import fnmatch
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import webbrowser
import zipfile

import tkinter as tk
from tkinter import messagebox

import llenar_sinba

BASE_DIR = Path(__file__).resolve().parent
VERSION_PATH = BASE_DIR / "version.json"
LOG_PATH = BASE_DIR / "lanzador_sinba.log"

RESTART_EXIT_CODE = 42
SHUTDOWN_EXIT_CODE = 43
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
NOMBRE_CARPETA_URGENCIAS = "PDF_Hojas_Urgencias"

ZIP_CARPETAS_EXCLUIDAS = {
    ".git",
    "__pycache__",
    ".venv",
    "venv",
    "edge_perfil_sinba",
    "respaldo_en_caso_de_errores",
    ".pytest_cache",
    ".mypy_cache",
    ".vscode",
    ".idea",
    "node_modules",
}
ZIP_ARCHIVOS_EXCLUIDOS = {
    ".env",
    "sesion_actual.json",
    "expediente_actual.json",
    "lote_listo.json",
    "config_actualizacion.json",
    "folioejemplo.md",
    "modelfile",
    "modelfile-3b",
    "pdf_a_imagenes.py",
    "preparar_expediente.py",
}
ZIP_PATRONES_EXCLUIDOS = (
    ".*",
    "*.db",
    "*.db-wal",
    "*.db-shm",
    "*.sqlite",
    "*.sqlite3",
    "*.pdf",
    "*.log",
    "*.pyc",
    "*.pyo",
    "*.bak",
    "*.bak*.py",
    "*.tmp",
    "*.zip",
    "*.key",
    "*.pem",
    "expediente_*.json",
    "verify_*.py",
    "test_*.py",
)
ZIP_EXTS_RAIZ_PERMITIDAS = {".py", ".md"}
ZIP_NOMBRES_RAIZ_PERMITIDOS = {
    "requirements.txt",
    "version.json",
    "instalar_sinba.bat",
    "iniciar_sinba.bat",
}
ZIP_EXTS_STATIC_PERMITIDAS = {".html", ".css", ".js", ".svg", ".ico", ".png", ".json", ".woff2"}


def _leer_info_version_local(version_path: Path = VERSION_PATH) -> tuple[str, str]:
    try:
        if version_path.exists():
            data = json.loads(version_path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                ver = str(data.get("version") or "1.3.0").strip()
                canal_raw = str(data.get("canal") or "").strip().lower()
                canal = canal_raw if canal_raw in ("beta", "estable") else ("beta" if "beta" in ver.lower() else "estable")
                return ver, canal
    except Exception:
        pass
    return "1.3.0", "estable"


def _leer_version_local() -> str:
    return _leer_info_version_local()[0]


def _obtener_escritorio_usuario() -> Path:
    if sys.platform == "win32":
        try:
            buf = ctypes.create_unicode_buffer(260)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 0x0010, None, 0, buf) == 0 and buf.value:
                ruta = Path(buf.value)
                if ruta.exists():
                    return ruta
        except Exception:
            pass
    for candidato in (Path.home() / "Desktop", Path.home() / "Escritorio"):
        if candidato.exists():
            return candidato
    return Path.home() / "Desktop"


def _archivo_permitido_en_zip(rel_path: Path) -> bool:
    partes = rel_path.parts
    if not partes:
        return False
    for seg in partes[:-1]:
        if seg.lower() in ZIP_CARPETAS_EXCLUIDAS or seg.startswith("."):
            return False

    nombre_lower = partes[-1].lower()
    if nombre_lower in ZIP_ARCHIVOS_EXCLUIDOS:
        return False
    for pat in ZIP_PATRONES_EXCLUIDOS:
        if fnmatch.fnmatch(nombre_lower, pat):
            return False

    if len(partes) == 1:
        ext = Path(nombre_lower).suffix
        return ext in ZIP_EXTS_RAIZ_PERMITIDAS or nombre_lower in ZIP_NOMBRES_RAIZ_PERMITIDOS

    if partes[0].lower() == "static" and len(partes) == 2:
        ext = Path(nombre_lower).suffix
        return ext in ZIP_EXTS_STATIC_PERMITIDAS

    return False


def generar_paquete_zip_beta(
    origen_dir: Path = BASE_DIR,
    destino_dir: Path | None = None,
    version: str | None = None,
) -> dict[str, object]:
    """
    Genera un paquete .zip limpio en el Escritorio (captura-sinba-v<version>.zip),
    excluyendo .git, .env, __pycache__, *.db, sesion_actual.json y PDFs de prueba.
    """
    origen = Path(origen_dir).resolve()
    ver = (version or _leer_info_version_local(origen / "version.json")[0]).strip()
    carpeta_destino = Path(destino_dir).resolve() if destino_dir is not None else _obtener_escritorio_usuario()
    carpeta_destino.mkdir(parents=True, exist_ok=True)

    nombre_zip = f"captura-sinba-v{ver}.zip"
    prefijo_interno = f"captura-sinba-v{ver}"
    ruta_zip = carpeta_destino / nombre_zip

    incluidos: list[str] = []
    fd, tmp_name = tempfile.mkstemp(dir=str(carpeta_destino), prefix=".pkg_", suffix=".tmp")
    os.close(fd)
    try:
        with zipfile.ZipFile(tmp_name, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for root_str, dirs, files in os.walk(origen):
                # Podar directorios excluidos antes de descender
                dirs[:] = sorted(
                    d for d in dirs
                    if d.lower() not in ZIP_CARPETAS_EXCLUIDAS and not d.startswith(".")
                )
                root_path = Path(root_str)
                for fname in sorted(files):
                    fpath = root_path / fname
                    if fpath.is_symlink() or not fpath.is_file():
                        continue
                    rel = fpath.relative_to(origen)
                    if not _archivo_permitido_en_zip(rel):
                        continue
                    rel_posix = rel.as_posix()
                    zf.write(fpath, arcname=f"{prefijo_interno}/{rel_posix}")
                    incluidos.append(rel_posix)

        if not incluidos:
            raise RuntimeError("No se encontraron archivos válidos del proyecto para empaquetar.")
        os.replace(tmp_name, ruta_zip)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise

    return {
        "ok": True,
        "ruta_zip": str(ruta_zip),
        "nombre_zip": nombre_zip,
        "version": ver,
        "total_archivos": len(incluidos),
        "tamano_kb": round(ruta_zip.stat().st_size / 1024, 1),
        "archivos": sorted(incluidos),
    }


generar_paquete_zip = generar_paquete_zip_beta


def _localizar_python_servidor() -> str:
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        py_con = exe.with_name("python.exe")
        if py_con.exists():
            return str(py_con)
    return str(exe)


def _puerto_responde_tcp(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _servidor_sinba_activo(port: int, timeout: float = 0.8) -> bool:
    url = f"http://127.0.0.1:{port}/api/system/version"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _solicitar_apagado_http(
    port: int,
    cerrar_edge: bool = False,
    vaciar_carpeta_urgencias: bool = False,
    timeout: float = 1.2,
) -> bool:
    """Solicita cierre ordenado al servicio FastAPI antes de terminar el subproceso."""
    url = f"http://127.0.0.1:{port}/api/system/shutdown"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    payload = json.dumps(
        {
            "cerrar_edge": cerrar_edge,
            "detener_servidor": True,
            "vaciar_carpeta_urgencias": vaciar_carpeta_urgencias,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def _contar_pdfs_carpeta_urgencias() -> tuple[Path, int]:
    override = (os.environ.get("SINBA_URGENCIAS_DIR") or "").strip()
    urg_dir = Path(override).resolve() if override else (_obtener_escritorio_usuario() / NOMBRE_CARPETA_URGENCIAS)
    if not urg_dir.exists() or not urg_dir.is_dir():
        return urg_dir, 0
    urg_res = urg_dir.resolve()
    total = sum(
        1
        for p in urg_dir.glob("*.pdf")
        if not p.is_symlink() and p.is_file() and p.resolve().parent == urg_res
    )
    return urg_dir, total


def _vaciar_pdfs_carpeta_urgencias_local() -> int:
    urg_dir, _ = _contar_pdfs_carpeta_urgencias()
    if not urg_dir.exists():
        return 0
    urg_res = urg_dir.resolve()
    eliminados = 0
    for p in list(urg_dir.glob("*.pdf")):
        if p.is_symlink() or not p.is_file():
            continue
        try:
            if p.resolve().parent == urg_res:
                p.unlink()
                eliminados += 1
        except OSError:
            pass
    return eliminados


def _abrir_url_captura(app_url: str, edge_profile_dir: Path, preferir_edge: bool = True) -> None:
    if preferir_edge:
        edge_exe = llenar_sinba.localizar_edge_exe()
        if edge_exe:
            try:
                subprocess.Popen(
                    [
                        edge_exe,
                        f"--user-data-dir={edge_profile_dir}",
                        "--no-first-run",
                        app_url,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=CREATE_NO_WINDOW,
                )
                return
            except Exception:
                pass
    try:
        webbrowser.open(app_url)
    except Exception:
        pass


class LanzadorSinbaApp:
    def __init__(self) -> None:
        self.port = int(os.environ.get("SINBA_PORT", "8000"))
        self.cdp_port = int(os.environ.get("SINBA_CDP_PORT", str(llenar_sinba.CDP_PORT)))
        self.edge_profile_dir = Path(
            os.environ.get("SINBA_EDGE_PROFILE_DIR", str(llenar_sinba.EDGE_PROFILE_DIR))
        )
        self.no_edge = os.environ.get("SINBA_NO_EDGE", "0") == "1"
        self.no_browser = os.environ.get("SINBA_NO_BROWSER", "0") == "1"
        self.app_url = f"http://127.0.0.1:{self.port}"
        self.version, self.canal = _leer_info_version_local()
        self._vaciar_urgencias_al_salir = False

        self.stopping = False
        self._closing = False
        self.server_proc: subprocess.Popen | None = None
        self._proc_lock = threading.Lock()
        self._log_file = None

        # Si el servicio ya se encuentra activo en este puerto, abrir consola y salir
        if _servidor_sinba_activo(self.port, timeout=0.6):
            if not self.no_browser:
                _abrir_url_captura(self.app_url, self.edge_profile_dir, preferir_edge=not self.no_edge)
            sys.exit(0)

        self.root = tk.Tk()
        self.root.title("Sistema de Asistencia para Captura SINBA")
        self.root.resizable(False, False)
        self.root.configure(bg="#F8FAFC")
        self.root.protocol("WM_DELETE_WINDOW", self.confirmar_salida)

        self._construir_interfaz()
        self._centrar_ventana(496, 348)

        # Iniciar Microsoft Edge (puerto 9222) + servicio FastAPI + verificación de puerto
        threading.Thread(target=self._iniciar_edge_y_esperar, daemon=True).start()
        threading.Thread(target=self._supervisar_servidor, daemon=True).start()

    def _construir_interfaz(self) -> None:
        # Franja superior institucional en azul marino
        tk.Frame(self.root, bg="#0F2942", height=4).pack(fill="x")

        outer = tk.Frame(self.root, bg="#F8FAFC", padx=20, pady=16)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg="#F8FAFC")
        header.pack(fill="x")

        title_col = tk.Frame(header, bg="#F8FAFC")
        title_col.pack(side="left", fill="x", expand=True)

        tk.Label(
            title_col,
            text="Sistema de Asistencia para Captura SINBA",
            font=("Segoe UI", 11, "bold"),
            fg="#0F2942",
            bg="#F8FAFC",
            anchor="w",
        ).pack(fill="x")

        tk.Label(
            title_col,
            text="Precisión y agilidad en el registro estadístico de Urgencias.",
            font=("Segoe UI", 8, "italic"),
            fg="#475569",
            bg="#F8FAFC",
            anchor="w",
        ).pack(fill="x", pady=(1, 0))

        es_beta = self.canal == "beta" or "beta" in self.version.lower()
        tk.Label(
            header,
            text=f"BETA · v{self.version}" if es_beta else f"v{self.version}",
            font=("Consolas", 8, "bold"),
            fg="#92400E" if es_beta else "#0F2942",
            bg="#FEF3C7" if es_beta else "#EBF1F8",
            padx=8,
            pady=2,
        ).pack(side="right", anchor="n", padx=(8, 0))

        status_card = tk.Frame(
            outer,
            bg="#FFFFFF",
            highlightthickness=1,
            highlightbackground="#E2E8F0",
            padx=12,
            pady=10,
        )
        status_card.pack(fill="x", pady=(12, 12))

        status_row = tk.Frame(status_card, bg="#FFFFFF")
        status_row.pack(fill="x")

        self.lbl_dot = tk.Label(
            status_row,
            text="●",
            font=("Segoe UI", 10, "bold"),
            fg="#B45309",
            bg="#FFFFFF",
        )
        self.lbl_dot.pack(side="left", padx=(0, 7))

        self.lbl_status = tk.Label(
            status_row,
            text="Iniciando servicio local y Microsoft Edge...",
            font=("Segoe UI", 10, "bold"),
            fg="#0F2942",
            bg="#FFFFFF",
            anchor="w",
        )
        self.lbl_status.pack(side="left", fill="x", expand=True)

        tk.Label(
            status_card,
            text="Procesamiento 100% local · Ejecución institucional sin consola",
            font=("Segoe UI", 9),
            fg="#475569",
            bg="#FFFFFF",
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        btn_row = tk.Frame(outer, bg="#F8FAFC")
        btn_row.pack(fill="x")

        self.btn_abrir = tk.Button(
            btn_row,
            text="Abrir consola de captura",
            command=self.abrir_pantalla_captura,
            font=("Segoe UI", 10, "bold"),
            bg="#0F2942",
            fg="#FFFFFF",
            activebackground="#1E3A5F",
            activeforeground="#FFFFFF",
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=8,
        )
        self.btn_abrir.pack(fill="x", pady=(0, 8))

        self.btn_salir = tk.Button(
            btn_row,
            text="Finalizar sesión",
            command=self.confirmar_salida,
            font=("Segoe UI", 10, "bold"),
            bg="#FFF1F2",
            fg="#9F1239",
            activebackground="#BE123C",
            activeforeground="#FFFFFF",
            highlightthickness=1,
            highlightbackground="#FDA4AF",
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=7,
        )
        self.btn_salir.pack(fill="x")

        self.btn_empaquetar = tk.Button(
            btn_row,
            text="Empaquetar .zip beta (Escritorio)" if es_beta else f"Generar paquete .zip (v{self.version})",
            command=self.empaquetar_zip_beta,
            font=("Segoe UI", 9),
            bg="#F1F5F9",
            fg="#334155",
            activebackground="#E2E8F0",
            activeforeground="#0F2942",
            highlightthickness=1,
            highlightbackground="#CBD5E1",
            relief="flat",
            cursor="hand2",
            padx=10,
            pady=5,
        )
        self.btn_empaquetar.pack(fill="x", pady=(8, 0))

        # Aviso permanente de derechos de autor
        tk.Label(
            outer,
            text="© 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.",
            font=("Segoe UI", 8),
            fg="#475569",
            bg="#F8FAFC",
            anchor="center",
        ).pack(fill="x", pady=(12, 0))

    def _centrar_ventana(self, width: int, height: int) -> None:
        self.root.update_idletasks()
        eff_w = max(width, self.root.winfo_reqwidth())
        eff_h = max(height, self.root.winfo_reqheight())
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(20, sw - eff_w - 36)
        y = max(20, sh - eff_h - 80)
        self.root.geometry(f"{eff_w}x{eff_h}+{x}+{y}")

    def _actualizar_estado(self, texto: str, color_dot: str = "#0D9488") -> None:
        if self._closing:
            return
        try:
            self.root.after(0, lambda: self._aplicar_estado_ui(texto, color_dot))
        except Exception:
            pass

    def _aplicar_estado_ui(self, texto: str, color_dot: str) -> None:
        if self._closing:
            return
        try:
            self.lbl_status.config(text=texto)
            self.lbl_dot.config(fg=color_dot)
        except Exception:
            pass

    def abrir_pantalla_captura(self) -> None:
        _abrir_url_captura(self.app_url, self.edge_profile_dir, preferir_edge=not self.no_edge)

    def empaquetar_zip_beta(self) -> None:
        if self._closing:
            return
        try:
            self.btn_empaquetar.config(state="disabled", text="Generando paquete .zip limpio...")
        except Exception:
            pass

        def _worker() -> None:
            try:
                res = generar_paquete_zip_beta(origen_dir=BASE_DIR, version=self.version)
                self.root.after(0, lambda: self._fin_empaquetar_ok(res))
            except Exception as exc:
                err_msg = str(exc)
                self.root.after(0, lambda: self._fin_empaquetar_err(err_msg))

        threading.Thread(target=_worker, daemon=True).start()

    def _fin_empaquetar_ok(self, res: dict[str, object]) -> None:
        if self._closing:
            return
        es_beta = self.canal == "beta" or "beta" in self.version.lower()
        try:
            self.btn_empaquetar.config(
                state="normal",
                text="Empaquetar .zip beta (Escritorio)" if es_beta else f"Generar paquete .zip (v{self.version})",
            )
        except Exception:
            pass
        messagebox.showinfo(
            "Paquete .zip generado — Captura SINBA",
            (
                f"Se generó el paquete limpio en el Escritorio:\n\n"
                f"{res['ruta_zip']}\n\n"
                f"Archivos incluidos: {res['total_archivos']} ({res['tamano_kb']} KB)\n"
                "Excluidos automáticamente: .git, .env, __pycache__, *.db, sesion_actual.json y PDFs de prueba."
            ),
            parent=self.root,
        )

    def _fin_empaquetar_err(self, err_msg: str) -> None:
        if self._closing:
            return
        es_beta = self.canal == "beta" or "beta" in self.version.lower()
        try:
            self.btn_empaquetar.config(
                state="normal",
                text="Empaquetar .zip beta (Escritorio)" if es_beta else f"Generar paquete .zip (v{self.version})",
            )
        except Exception:
            pass
        messagebox.showerror(
            "Error al generar paquete .zip",
            f"No se pudo generar el paquete .zip:\n{err_msg}",
            parent=self.root,
        )

    def _iniciar_edge_y_esperar(self) -> None:
        if not self.no_edge:
            try:
                llenar_sinba.abrir_edge_depuracion(
                    url=llenar_sinba.SINBA_URL,
                    cdp_port=self.cdp_port,
                    profile_dir=self.edge_profile_dir,
                )
            except Exception:
                pass

        inicio = time.monotonic()
        listo = False
        while not self.stopping and (time.monotonic() - inicio) < 40.0:
            if _puerto_responde_tcp("127.0.0.1", self.port, timeout=0.35):
                listo = True
                break
            time.sleep(0.3)

        if self.stopping:
            return

        if listo:
            self._actualizar_estado(f"Servicio activo en {self.app_url}", "#0D9488")
            if not self.no_browser:
                time.sleep(0.25)
                _abrir_url_captura(self.app_url, self.edge_profile_dir, preferir_edge=not self.no_edge)
        else:
            self._actualizar_estado("No respondió el puerto local. Revise lanzador_sinba.log", "#BE123C")

    def _supervisar_servidor(self) -> None:
        python_exe = _localizar_python_servidor()
        app_script = str(BASE_DIR / "app.py")
        fallos_seguidos = 0

        try:
            self._log_file = open(LOG_PATH, "a", encoding="utf-8", buffering=1)
        except OSError:
            self._log_file = None

        while not self.stopping:
            env = os.environ.copy()
            env["SINBA_SUPERVISOR"] = "1"
            env["SINBA_PORT"] = str(self.port)
            env["SINBA_CDP_PORT"] = str(self.cdp_port)
            env["SINBA_EDGE_PROFILE_DIR"] = str(self.edge_profile_dir)
            env["PYTHONUNBUFFERED"] = "1"

            stdout_target = self._log_file if self._log_file is not None else subprocess.DEVNULL
            try:
                proc = subprocess.Popen(
                    [python_exe, app_script],
                    cwd=str(BASE_DIR),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout_target,
                    stderr=subprocess.STDOUT,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception as exc:
                self._actualizar_estado(f"Error al iniciar el servicio: {exc}", "#BE123C")
                break

            with self._proc_lock:
                self.server_proc = proc

            t_inicio = time.monotonic()
            exit_code = proc.wait()

            with self._proc_lock:
                if self.server_proc is proc:
                    self.server_proc = None

            if self.stopping:
                break

            if exit_code == RESTART_EXIT_CODE:
                fallos_seguidos = 0
                self._actualizar_estado("Actualización instalada · Reiniciando servicio...", "#1E3A5F")
                time.sleep(0.8)
                continue

            if exit_code in (0, SHUTDOWN_EXIT_CODE):
                self.stopping = True
                try:
                    self.root.after(0, self.cerrar_todo_sin_confirmar)
                except Exception:
                    pass
                break

            duracion = time.monotonic() - t_inicio
            fallos_seguidos = fallos_seguidos + 1 if duracion < 10.0 else 1
            if fallos_seguidos >= 3:
                self._actualizar_estado(f"Servicio detenido (código {exit_code}).", "#BE123C")
                break
            self._actualizar_estado(f"Restableciendo servicio tras error ({exit_code})...", "#B45309")
            time.sleep(1.2)

    def _detener_servidor(self) -> None:
        with self._proc_lock:
            proc = self.server_proc
        if proc is None or proc.poll() is not None:
            return
        # Solicitar cierre ordenado al servicio FastAPI antes de forzar terminación
        if _solicitar_apagado_http(
            self.port,
            cerrar_edge=False,
            vaciar_carpeta_urgencias=self._vaciar_urgencias_al_salir,
            timeout=1.2,
        ):
            try:
                proc.wait(timeout=3.5)
                return
            except Exception:
                pass
        if self._vaciar_urgencias_al_salir:
            try:
                _vaciar_pdfs_carpeta_urgencias_local()
            except Exception:
                pass
        try:
            proc.terminate()
            proc.wait(timeout=3.0)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass

    def confirmar_salida(self) -> None:
        if self._closing:
            return
        respuesta = messagebox.askyesno(
            "Finalizar sesión — Captura SINBA",
            "¿Desea finalizar la sesión y cerrar el Sistema de Asistencia para Captura SINBA junto con Microsoft Edge?",
            parent=self.root,
        )
        if not respuesta:
            return
        self._vaciar_urgencias_al_salir = False
        urg_dir, n_pdfs = _contar_pdfs_carpeta_urgencias()
        if n_pdfs > 0:
            limpiar = messagebox.askyesno(
                "Vaciar carpeta de Urgencias",
                f"Se encontraron {n_pdfs} archivo(s) PDF en:\n{urg_dir}\n\n¿Desea vaciar esos archivos PDF al finalizar la sesión?",
                parent=self.root,
            )
            self._vaciar_urgencias_al_salir = bool(limpiar)
        self.cerrar_todo_sin_confirmar()

    def cerrar_todo_sin_confirmar(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.stopping = True

        try:
            self.lbl_status.config(text="Finalizando servicio local y cerrando SINBA...")
            self.lbl_dot.config(fg="#BE123C")
            self.btn_abrir.config(state="disabled")
            self.btn_salir.config(state="disabled")
            self.btn_empaquetar.config(state="disabled")
        except Exception:
            pass

        def _cleanup() -> None:
            self._detener_servidor()
            if not self.no_edge:
                try:
                    llenar_sinba.cerrar_edge_sinba(
                        cdp_url=f"http://127.0.0.1:{self.cdp_port}",
                        profile_dir=self.edge_profile_dir,
                    )
                except Exception:
                    pass
            if self._log_file is not None:
                try:
                    self._log_file.close()
                except Exception:
                    pass
                self._log_file = None
            try:
                self.root.after(0, self._destruir_ventana)
            except Exception:
                pass

        threading.Thread(target=_cleanup, daemon=True).start()

    def _destruir_ventana(self) -> None:
        try:
            self.root.quit()
            self.root.destroy()
        except Exception:
            pass

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    app_launcher = LanzadorSinbaApp()
    app_launcher.run()


if __name__ == "__main__":
    main()
