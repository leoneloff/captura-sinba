# Política de Uso, Términos y Condiciones y Aviso de Seguridad Institucional

**Aplicación:** Captura SINBA Urgencias (Extracción Directa PDF + Asistencia Local en Edge)  
**Versión:** 1.1.0  
**Fecha de vigencia:** 8 de diciembre de 2026

---

## 1. Propósito Exclusivamente Administrativo

**Captura SINBA Urgencias** es una herramienta interna de apoyo administrativo creada exclusivamente para optimizar y agilizar la transcripción de hojas diarias de urgencias hacia el sistema oficial **SINBA-SEUL**, reduciendo errores de captura manual y tiempos de operación en el área de Estadística.

- Esta aplicación **no constituye software malicioso**, no elude controles de autenticación institucionales ni modifica de forma directa las bases de datos de la Secretaría de Salud.
- Su operación se limita a leer el texto estructurado de documentos PDF seleccionados por el operador y asistir el llenado visual de los campos del formulario web oficial de SINBA abierto por el propio usuario.

## 2. Procesamiento 100% Local y Privacidad de Datos Clínicos

La lectura de archivos PDF, el cálculo de folios consecutivos, las validaciones de reglas de captura y el llenado asistido en Microsoft Edge se ejecutan **100% de manera local** en el equipo de cómputo del operador.

- **Cero envío de datos de pacientes a la nube:** Ningún nombre, CURP, fecha de nacimiento, domicilio, diagnóstico CIE-10 ni cualquier otro dato personal o clínico sensible de los pacientes se transmite a servidores externos, servicios en la nube ni terceros.
- **Asistente IA opcional y local:** Si el equipo cuenta con Ollama instalado en `127.0.0.1:11434`, la auditoría se ejecuta completamente de manera local y sin salida a internet. En equipos del hospital sin Ollama, la aplicación funciona de forma íntegra sin requerir dicho servicio.
- **Uso limitado de red:** La conexión opcional al repositorio remoto de código fuente se utiliza **únicamente** para consultar el archivo `version.json` y descargar paquetes de actualización de código fuente (`.py`, `.md`, `static/`), sin enviar jamás información de sesiones, perfiles de navegador ni expedientes locales.

## 3. Supervisión Humana Obligatoria

La herramienta opera estrictamente bajo el principio de **control y validación humana obligatoria**:

- El sistema **nunca guarda ni envía registros de forma autónoma** en SINBA (el proceso se detiene siempre antes del botón oficial de guardado `#bt_guardar`).
- El personal autorizado mantiene el control absoluto de la sesión y tiene la responsabilidad de **revisar y validar visualmente cada campo** en la pantalla oficial de SINBA (paciente, folio de Estadística, médico responsable, fechas, horas, estancia, diagnóstico CIE-10 y causa externa) antes de presionar el botón oficial de guardado.
- Cuando se detecta información incompleta, ambigua o un paciente que requiere alta o verificación manual, el asistente detiene automáticamente el flujo para intervención directa del operador.

## 4. Uso Autorizado y Confidencialidad

El uso de esta herramienta está destinado **únicamente a personal autorizado** que cuente con credenciales vigentes de acceso al sistema oficial SINBA.

- Toda persona operadora deberá apegarse estrictamente a la normativa vigente en materia de confidencialidad, secreto profesional y protección de datos personales en salud (incluyendo la Ley General de Protección de Datos Personales en Posesión de Sujetos Obligados y la normatividad aplicable de expediente clínico).
- Al finalizar su jornada o turno, el operador deberá cerrar la sesión mediante el botón **«Salir»** para finalizar de forma segura tanto la interfaz local como la ventana de Microsoft Edge vinculada al perfil de captura.
