# Roadmap y estado real (2026-11-18)

Backend: 102 tests (98 en el contenedor con Tesseract, sin los 4 de documentacion que necesitan el repositorio, y 101 en el equipo local, donde se omite el de OCR). Frontend: 13 tests (Vitest), `tsc` y `next build` pasan; el recorrido en navegador se verifico a mano, sin pruebas E2E automatizadas. **Nada ha sido probado con documentos reales ni con la API real del LLM.**

| Fase | Estado | Detalle |
|---|---|---|
| 0 Arquitectura/investigacion | Hecha (preliminar) | Falta contactar al Poder Judicial y evaluar proveedores. Revision legal pendiente. |
| 1 Fundacion | Backend hecho | Auth por cookie + CSRF, RBAC, auditoria, bloqueo por intentos. MFA TOTP, cambio de contrasena con revocacion de sesiones, restablecimiento por el administrador y limite de intentos de login. Recuperacion por correo (enlace de un solo uso, 30 min) solo si se configura SMTP; sin SMTP queda deshabilitada y la UI lo indica. Row Level Security en PostgreSQL en todas las tablas de negocio (docs/SECURITY.md). Codigos de respaldo de MFA. |
| 2 Legal core | Backend hecho | Clientes, expedientes, acceso por expediente, historial, dashboard real. |
| 3 Document intelligence | Parcial | Carga validada y cifrada, texto de PDF/DOCX/TXT, OCR con Tesseract (espanol; verificado en el contenedor con texto sintetico, no con escaneos reales; sin Tesseract el documento queda `needs_ocr`), extraccion por reglas con pagina, fragmento y confianza reducida si viene de OCR, validacion humana, busqueda de texto completo. El worker reprocesa documentos atascados. Versiones de documento (reemplazan el contenido vigente, conservan el historial y obligan a revisar y aprobar de nuevo). **Falta**: extraccion con LLM, embeddings, antivirus, cola dedicada (hoy `BackgroundTasks` + recuperacion por el worker). |
| 4 Workflow | Backend hecho | Eventos, tareas, notificaciones, plazos sugeridos hasta que el abogado confirma. Un worker (`python -m app.workers.reminders`, servicio `worker` de Compose) genera recordatorios cada 60 s; verificado contra la base, sin prueba de larga duracion. Notificaciones solo dentro de la app (sin correo ni push). |
| 5 Judicial | Parcial por diseno | Solo importacion manual (flujo asistido), snapshots, deteccion de novedades, comparacion. Sin fuente automatica: ver JUDICIAL_INTEGRATION. Sin monitoreo programado. |
| 6 ORBIT AI | Parcial | Herramientas tipadas con permisos y fuentes. Modo por reglas (5 intenciones) por defecto. Modo LLM opcional (`LLM_ENABLED=true` + `ANTHROPIC_API_KEY`): bucle de herramientas con los permisos del usuario, probado con transporte simulado; **no probado contra la API real**. Desactivado por defecto porque envia datos de expedientes a un tercero. No resume ni compara documentos por si solo. |
| 7 Hardening | Parcial | Cabeceras, RLS, IP real tras proxy, logs JSON con `request_id`, metricas Prometheus con token, respaldos cifrados con restauracion verificada, guia de despliegue, pruebas que impiden endpoints publicos o tablas sin RLS accidentales, CI con OCR. Faltan: auditoria de seguridad externa, programar respaldos y copiarlos fuera del servidor, alertas, rate limiting distribuido, despliegue SaaS validado. |

## Siguiente trabajo, por prioridad
1. Frontend: pruebas E2E con navegador y revision en movil. El calendario ya tiene vistas lista, dia, semana y mes. La ficha de expediente ya permite editar datos, partes, notas privadas y accesos.
2. Validar OCR con escaneos reales (calidad, rotacion, manuscritos) y probar el modo LLM con una clave real; extraccion de datos con LLM y embeddings.
3. Cola de trabajos (Celery/Redis) y rate limiting en Redis para varios nodos.
4. Notificaciones por correo, gestor de secretos/KMS y rotacion de claves, evaluacion automatica de recuperacion y respuestas del asistente.
5. Fuente judicial autorizada (decision de negocio/legal, no tecnica).
