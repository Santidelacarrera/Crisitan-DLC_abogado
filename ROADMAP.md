# Roadmap y estado real (2026-11-18)

Backend: 49 tests automatizados pasan. Frontend Next.js: compila (`tsc` y `next build`) y se verifico manualmente el flujo login, panel, carga de PDF, revision de extracciones y asistente en el navegador; **no tiene tests automatizados**. Nada ha sido probado con documentos reales ni con un LLM.

| Fase | Estado | Detalle |
|---|---|---|
| 0 Arquitectura/investigacion | Hecha (preliminar) | Falta contactar al Poder Judicial y evaluar proveedores. Revision legal pendiente. |
| 1 Fundacion | Backend hecho | Auth por cookie + CSRF, RBAC, auditoria, bloqueo por intentos. Sin MFA, sin RLS de Postgres, sin recuperacion de contrasena. |
| 2 Legal core | Backend hecho | Clientes, expedientes, acceso por expediente, historial, dashboard real. |
| 3 Document intelligence | Parcial | Carga validada y cifrada, texto de PDF/DOCX/TXT, extraccion por reglas con pagina y fragmento, validacion humana, busqueda de texto completo. **Falta**: OCR real (imagenes y PDF escaneados quedan en `needs_ocr`), extraccion con LLM, embeddings, versiones de documento, antivirus, procesamiento por Celery (hoy `BackgroundTasks`). |
| 4 Workflow | Backend hecho | Eventos, tareas, notificaciones, plazos sugeridos hasta que el abogado confirma. El generador de recordatorios existe pero **no hay worker que lo ejecute periodicamente**. Notificaciones solo dentro de la app. |
| 5 Judicial | Parcial por diseno | Solo importacion manual (flujo asistido), snapshots, deteccion de novedades, comparacion. Sin fuente automatica: ver JUDICIAL_INTEGRATION. Sin monitoreo programado. |
| 6 ORBIT AI | Parcial | Herramientas tipadas con permisos y fuentes; enrutador por reglas (5 intenciones). **No hay LLM**: no entiende lenguaje libre, no resume ni compara documentos. |
| 7 Hardening | Inicio | Cabeceras, Dockerfile, CI. Faltan: auditoria de seguridad externa, backups, observabilidad, rate limiting global, despliegue, MFA, RLS. |

## Siguiente trabajo, por prioridad
1. Frontend pendiente: usuarios y permisos, auditoria, Judicial Intelligence (importacion manual), vista de calendario mensual/semanal, tests E2E, notificaciones en la interfaz.
2. OCR (Tesseract u otro) y proveedor LLM tras interfaces existentes.
3. Worker Celery: procesamiento de documentos y recordatorios.
4. MFA TOTP, RLS, recuperacion de contrasena.
5. Fuente judicial autorizada (decision de negocio/legal, no tecnica).
