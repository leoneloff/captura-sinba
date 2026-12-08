/*
 * Copyright (c) 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.
 * Sistema de Asistencia para Captura SINBA — Inicialización de tema institucional.
 * Modo Claro es el predeterminado institucional salvo selección explícita del operador.
 */
(function () {
  try {
    var saved = localStorage.getItem("sinba_theme");
    var theme = saved === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", theme);
  } catch (e) {
    document.documentElement.setAttribute("data-theme", "light");
  }
})();
