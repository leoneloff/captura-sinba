# Política de Uso, Términos y Condiciones, Seguridad Institucional y Propiedad Intelectual

**Aplicación:** Sistema de Asistencia para Captura SINBA (Extracción Directa PDF y Asistencia Local en Microsoft Edge)  
**Lema institucional:** *Precisión y agilidad en el registro estadístico de Urgencias.*  
**Autor y titular de derechos:** Leonel Antonio Parra Guzmán  
**Versión:** 1.2.0  
**Fecha de vigencia:** 8 de diciembre de 2026  
**Aviso de derechos:** © 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.

---

## 1. Propósito Exclusivamente Administrativo

El **Sistema de Asistencia para Captura SINBA** es una herramienta interna de apoyo administrativo creada exclusivamente para optimizar y agilizar el registro estadístico de hojas diarias de urgencias hacia el sistema oficial **SINBA-SEUL**, reduciendo errores de transcripción manual y tiempos de operación en el área de Estadística.

- Esta aplicación **no constituye software malicioso**, no elude controles de autenticación institucionales ni modifica de forma directa las bases de datos de la Secretaría de Salud.
- Su operación se limita a leer el texto estructurado de documentos PDF seleccionados por el operador y asistir el llenado visual de los campos del formulario web oficial de SINBA abierto por el propio usuario.

## 2. Procesamiento 100% Local y Privacidad de Datos Clínicos

La lectura de archivos PDF, el cálculo de folios consecutivos de Estadística, las validaciones de lineamientos de captura y el llenado asistido en Microsoft Edge se ejecutan **100% de manera local** en el equipo de cómputo del operador.

- **Cero envío de datos de pacientes a la nube:** Ningún nombre, CURP, fecha de nacimiento, domicilio, diagnóstico CIE-10 ni cualquier otro dato personal o clínico sensible de los pacientes se transmite a servidores externos, servicios en la nube ni terceros.
- **Asistente IA estrictamente local y opcional:** Si el equipo cuenta con Ollama instalado en `127.0.0.1:11434`, la validación se ejecuta exclusivamente con modelos locales sin conexión externa (los modelos remotos o en la nube permanecen bloqueados por política de seguridad). En equipos del hospital sin Ollama, la aplicación funciona de forma íntegra sin requerir dicho servicio.
- **Uso limitado de red:** La conexión opcional al repositorio remoto de código fuente se utiliza **únicamente** para consultar `version.json` y descargar paquetes de actualización de código fuente autorizado (`.py`, `.md`, `static/`), sin enviar jamás información de sesiones, perfiles de navegador ni expedientes locales.

## 3. Supervisión Humana Obligatoria

La herramienta opera estrictamente bajo el principio de **control y validación humana obligatoria**:

- El sistema **nunca guarda ni envía registros de forma autónoma** en SINBA (el proceso se detiene siempre antes del botón oficial de guardado `#bt_guardar`).
- El personal autorizado mantiene el control absoluto de la sesión y tiene la responsabilidad de **revisar y validar visualmente cada campo** en la pantalla oficial de SINBA (paciente, folio de Estadística, médico responsable, fechas, horas, estancia, diagnóstico CIE-10 y causa externa) antes de accionar el botón oficial de guardado.
- Cuando se detecta información incompleta, ambigua o un paciente que requiere alta o verificación manual, el sistema detiene automáticamente el flujo para intervención directa del operador.

## 4. Uso Autorizado y Confidencialidad

El uso de esta herramienta está destinado **únicamente a personal autorizado** que cuente con credenciales vigentes de acceso al sistema oficial SINBA.

- Toda persona operadora deberá apegarse estrictamente a la normativa vigente en materia de confidencialidad, secreto profesional y protección de datos personales en salud (incluyendo la Ley General de Protección de Datos Personales en Posesión de Sujetos Obligados y la normatividad aplicable de expediente clínico).
- Al concluir su jornada o turno, el operador deberá finalizar la sesión mediante el botón **«Finalizar sesión»** para cerrar de forma segura tanto el servicio local como la ventana de Microsoft Edge vinculada al perfil de captura.

## 5. Propiedad Intelectual, Reserva de Derechos y Prohibición de Redistribución o Apropiación No Autorizada

**© 2026 Leonel Antonio Parra Guzmán. Todos los derechos reservados.**

El software **Sistema de Asistencia para Captura SINBA**, incluyendo de manera enunciativa mas no limitativa su código fuente (`.py`, `.js`, `.html`, `.css`, `.svg`), arquitectura técnica, algoritmos de extracción y validación, diseño de interfaz institucional, marca de agua, guiones de automatización y documentación asociada, es una obra original protegida por la **Ley Federal del Derecho de Autor (LFDA)** y los tratados internacionales aplicables en materia de propiedad intelectual, cuyo titular exclusivo de derechos morales y patrimoniales es **Leonel Antonio Parra Guzmán**.

- **Prohibición de redistribución no autorizada:** Queda estrictamente prohibido copiar, reproducir, distribuir, publicar, sublicenciar, arrendar, comercializar o transferir el software o cualquiera de sus componentes a terceros, instituciones externas o repositorios ajenos sin autorización previa, expresa y por escrito del titular de los derechos.
- **Prohibición de apropiación indebida y alteración de autoría:** Queda estrictamente prohibido eliminar, ocultar, deshabilitar o alterar los avisos de derechos de autor, encabezados de código fuente, pie de página institucional o la marca de agua de autoría, así como atribuirse la creación, autoría o titularidad del sistema de manera total o parcial.
- **Licencia de uso interno restringido:** El permiso de operación otorgado al área usuaria se limita exclusivamente al uso interno administrativo no exclusivo y revocable, sin que ello transfiera derecho alguno de propiedad intelectual sobre el software ni sobre sus obras derivadas.
- **Responsabilidad legal:** Cualquier reproducción, distribución, modificación o apropiación no autorizada constituirá una infracción a la legislación vigente en materia de derechos de autor y propiedad intelectual, reservándose el titular el ejercicio de las acciones administrativas, civiles o penales que correspondan.
