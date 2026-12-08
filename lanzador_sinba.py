from __future__ import annotations

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

import tkinter as tk
from tkinter import messagebox

import llenar_sinba

BASE_DIR = Path(__file__).resolve().parent
VERSION_PATH = BASE_DIR / "version.json"
LOG_PATH = BASE_DIR / "lanzador_sinba.log"

RESTART_EXIT_CODE = 42
SHUTDOWN_EXIT_CODE = 43
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def _leer_version_local() -> str:
    try:
        if VERSION_PATH.exists():
            data = json.loads(VERSION_PATH.read_text(encoding="utf-8"))
            if isinstance(data, dict) and data.get("version"):
                return str(data["version"]).strip()
    except Exception:
        pass
    return "1.1.0"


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
        self.version = _leer_version_local()

        self.stopping = False
        self._closing = False
        self.server_proc: subprocess.Popen | None = None
        self._proc_lock = threading.Lock()
        self._log_file = None

        # Si el servidor ya está activo en este puerto, solo abrir la pantalla y salir
        if _servidor_sinba_activo(self.port, timeout=0.6):
            if not self.no_browser:
                _abrir_url_captura(self.app_url, self.edge_profile_dir, preferir_edge=not self.no_edge)
            sys.exit(0)

        self.root = tk.Tk()
        self.root.title("Captura SINBA - Activo")
        self.root.resizable(False, False)
        self.root.configure(bg="#f1f5f9")
        self.root.protocol("WM_DELETE_WINDOW", self.confirmar_salida)

        self._construir_interfaz()
        self._centrar_ventana(380, 226)

        # Arrancar Edge (puerto 9222) + servidor FastAPI + espera puerto 8000 en segundo plano
        threading.Thread(target=self._iniciar_edge_y_esperar, daemon=True).start()
        threading.Thread(target=self._supervisar_servidor, daemon=True).start()

    def _construir_interfaz(self) -> None:
        outer = tk.Frame(self.root, bg="#f1f5f9", padx=18, pady=16)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg="#f1f5f9")
        header.pack(fill="x")

        tk.Label(
            header,
            text="Captura SINBA Urgencias",
            font=("Segoe UI", 12, "bold"),
            fg="#0f172a",
            bg="#f1f5f9",
        ).pack(side="left")

        tk.Label(
            header,
            text=f"v{self.version}",
            font=("Consolas", 9, "bold"),
            fg="#0369a1",
            bg="#e0f2fe",
            padx=7,
            pady=2,
        ).pack(side="right")

        status_card = tk.Frame(
            outer,
            bg="#ffffff",
            highlightthickness=1,
            highlightbackground="#cbd5e1",
            padx=12,
            pady=10,
        )
        status_card.pack(fill="x", pady=(12, 14))

        status_row = tk.Frame(status_card, bg="#ffffff")
        status_row.pack(fill="x")

        self.lbl_dot = tk.Label(
            status_row,
            text="●",
            font=("Segoe UI", 11, "bold"),
            fg="#d97706",
            bg="#ffffff",
        )
        self.lbl_dot.pack(side="left", padx=(0, 6))

        self.lbl_status = tk.Label(
            status_row,
            text="Iniciando servidor local y Microsoft Edge...",
            font=("Segoe UI", 10, "bold"),
            fg="#0f172a",
            bg="#ffffff",
            anchor="w",
        )
        self.lbl_status.pack(side="left", fill="x", expand=True)

        tk.Label(
            status_card,
            text="Procesamiento 100% local · Ejecución silenciosa sin consola",
            font=("Segoe UI", 9),
            fg="#475569",
            bg="#ffffff",
            anchor="w",
        ).pack(fill="x", pady=(4, 0))

        btn_row = tk.Frame(outer, bg="#f1f5f9")
        btn_row.pack(fill="x")

        self.btn_abrir = tk.Button(
            btn_row,
            text="Abrir pantalla de captura",
            command=self.abrir_pantalla_captura,
            font=("Segoe UI", 10, "bold"),
            bg="#0284c7",
            fg="#ffffff",
            activebackground="#0369a1",
            activeforeground="#ffffff",
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=8,
        )
        self.btn_abrir.pack(fill="x", pady=(0, 8))

        self.btn_salir = tk.Button(
            btn_row,
            text="🚪 Salir de la sesión",
            command=self.confirmar_salida,
            font=("Segoe UI", 10, "bold"),
            bg="#ffe4e6",
            fg="#be123c",
            activebackground="#e11d48",
            activeforeground="#ffffff",
            relief="flat",
            cursor="hand2",
            padx=12,
            pady=7,
        )
        self.btn_salir.pack(fill="x")

    def _centrar_ventana(self, width: int, height: int) -> None:
        self.root.update_idletasks()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        x = max(20, sw - width - 36)
        y = max(20, sh - height - 80)
        self.root.geometry(f"{width}x{height}+{x}+{y}")

    def _actualizar_estado(self, texto: str, color_dot: str = "#059669") -> None:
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

        # Esperar a que el puerto 8000 responda antes de abrir http://127.0.0.1:8000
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
            self._actualizar_estado(f"Activo en {self.app_url}", "#059669")
            if not self.no_browser:
                time.sleep(0.25)
                _abrir_url_captura(self.app_url, self.edge_profile_dir, preferir_edge=not self.no_edge)
        else:
            self._actualizar_estado("No respondió el puerto local. Revisa lanzador_sinba.log", "#e11d48")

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
                self._actualizar_estado(f"Error al iniciar servidor: {exc}", "#e11d48")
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
                self._actualizar_estado("Actualización instalada · Reiniciando servidor...", "#0284c7")
                time.sleep(0.8)
                continue

            if exit_code in (0, SHUTDOWN_EXIT_CODE):
                # Apagado limpio solicitado desde la interfaz web (/api/system/shutdown)
                self.stopping = True
                try:
                    self.root.after(0, self.cerrar_todo_sin_confirmar)
                except Exception:
                    pass
                break

            # Error inesperado
            duracion = time.monotonic() - t_inicio
            fallos_seguidos = fallos_seguidos + 1 if duracion < 10.0 else 1
            if fallos_seguidos >= 3:
                self._actualizar_estado(f"Servidor detenido (código {exit_code}).", "#e11d48")
                break
            self._actualizar_estado(f"Reiniciando servidor tras error ({exit_code})...", "#d97706")
            time.sleep(1.2)

    def _detener_servidor(self) -> None:
        with self._proc_lock:
            proc = self.server_proc
        if proc is None or proc.poll() is not None:
            return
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
            "Salir de Captura SINBA",
            "¿Desea salir de la sesión y cerrar Captura SINBA?",
            parent=self.root,
        )
        if not respuesta:
            return
        self.cerrar_todo_sin_confirmar()

    def cerrar_todo_sin_confirmar(self) -> None:
        if self._closing:
            return
        self._closing = True
        self.stopping = True

        try:
            self.lbl_status.config(text="Cerrando servidor y ventana de SINBA...")
            self.lbl_dot.config(fg="#e11d48")
            self.btn_abrir.config(state="disabled")
            self.btn_salir.config(state="disabled")
        except Exception:
            pass

        def _cleanup() -> None:
            self._detener_servidor()
            if not self.no_edge:
                try:
                    llenar_sinba.cerrar_edge_sinba(
                        cdp_url=f"http://localhost:{self.cdp_port}",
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
