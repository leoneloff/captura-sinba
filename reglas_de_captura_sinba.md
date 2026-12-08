# Reglas de Captura SINBA (Urgencias Médicas)

## 1. Extracción y Lectura de la Hoja
1. **Cero adivinanzas:** No adivinar ni completar datos ilegibles, borrosos, cortados o ambiguos. Si algo no es 100% claro, detenerse y avisar.
2. **Fidelidad de datos:** Copiar exactamente números, folios, fechas, horas, códigos y nombres sin reformatear. Apoyarse en `Folioejemplo.jpg` como guía de referencia.
3. **Observaciones:** Reportar cualquier letra difícil, campo vacío relevante o ambigüedad antes de continuar si impide la captura segura.
4. **Folio de 8 dígitos (dinámico para captura corriente y rezagada):** El campo `FOLIO:` impreso en el PDF pertenece a otro departamento y **siempre se ignora**. El folio de Estadística se construye con la fórmula dinámica `{MM}{AA}0{consecutivo}` usando el **Mes (`MM`)**, el **Año (`AA`)** de 2 dígitos y el **folio consecutivo inicial** seleccionados en la barra superior (ejemplos: `11` + `26` + `0` + `145` -> `11260145`; `10` + `26` + `0` + `604` -> `10260604`). Si cambian Mes, Año o Folio inicial antes de llenar los expedientes, se recalcula todo el lote pendiente.

## 2. Flujo de Captura y Control en el Navegador
5. **Orden de ejecución:** Verificar primero los datos de la hoja y luego capturar en la pestaña activa de SINBA.
6. **Validación estricta de catálogos:** Si el paciente, el profesional/médico o una opción de catálogo no coincide exactamente, detenerse de inmediato y avisar. Nunca elegir opciones parecidas al azar.
7. **Control de guardado:** **NUNCA** presionar el botón **Guardar** por cuenta propia. Solo guardarlo cuando reciba confirmación explícita (por ejemplo: *"lo aprobó la jefa"*).
8. **Un expediente a la vez:** Capturar y confirmar un solo expediente por ciclo antes de pasar al siguiente.

## 3. Secciones que Siempre se Omiten
9. **Procedimientos:** No se llena.
10. **Medicamentos:** No se llena.
11. **Médicos (Especialidad):** No se llena (ni siquiera con `99 - NINGUNA`).

## 4. Valores Fijos y Formato
12. **¿Es migrante retornado?:** `2 - NO` en todos los expedientes.
13. **Afiliación:** `99 - SE IGNORA`.
14. **Domicilio:** Si el domicilio exacto no aparece en el catálogo, no detenerse; usar las claves de "se ignora"/no especificado u omitir según corresponda (`99` Tipo de vialidad `NO ESPECIFICADO`, `45` Tipo de asentamiento `SE IGNORA`, `99` y `0`).
15. **Campos demográficos y traslado (`2 - NO`):**
    - ¿Se considera indígena?: `2 - NO`
    - ¿Se considera afromexicano?: `2 - NO`
    - ¿Recibió atención prehospitalaria?: `2 - NO`
    - ¿Se realiza traslado transitorio a otro hospital?: `2 - NO`
16. **Horas:** Capturar únicamente hora y minuto (`HH:MM`), sin segundos.
17. **Tipo de urgencia y cama:**
    - Tipo de urgencia: `Urgencia no calificada`
    - Tipo de cama: `Cama de observación`
18. **Profesional que dio la consulta:** Seleccionar siempre el registro más completo, nunca el incompleto.
19. **Mayúsculas:** Escribir todos los textos en **MAYÚSCULAS** (el sistema rechaza minúsculas).

## 5. Reglas de Causa Externa
20. **Condición de aplicación:** Solo se llena si el diagnóstico principal empieza con **S, T, U o V**.
21. **Descripción causa externa:** `SE DESCONOCE`.
22. **Código CIE causa externa:** `X589`.
23. **Folio de la hoja de violencia/lesión:** `9999`.
*(Si el diagnóstico empieza con cualquier otra letra, dejar vacía toda la sección de causa externa).*

## 6. Fecha y Hora de Alta
24. **Sin alta en la hoja (cama de observación):** Usar la misma fecha del ingreso y sumar exactamente **30 minutos** a la hora de ingreso.
25. **Con alta en la hoja:** Capturar exactamente la fecha y hora de alta indicadas en el documento (en formato `HH:MM`).

## 7. Regla de Comunicación
- Trabajar en silencio durante el llenado sin imprimir tablas largas ni explicaciones paso a paso.
- Detenerse y avisar **únicamente** si ocurre un bloqueo (dato ilegible o falta de coincidencia exacta) o al terminar el llenado (sin guardar) con una frase corta para revisión y visto bueno.
- Prioriza la informacion que te da la pagina para no sobrepensar ya que asi ah estado en el sistema