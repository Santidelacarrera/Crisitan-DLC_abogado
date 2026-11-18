# ORBIT LEGAL - Reglas del proyecto

Plataforma de gestion juridica para abogados en Chile (FastAPI + Next.js + PostgreSQL/pgvector). Repo: Santidelacarrera/Crisitan-DLC_abogado. Idioma de trabajo: espanol; codigo, identificadores y commits en ingles tecnico donde sea idiomatico.

## Memoria (Obsidian por MCP)
- Al iniciar sesion o fase: leer `ORBIT LEGAL/` en el vault (servidor `obsidian`).
- Registrar ADRs, investigacion judicial y estado de fases. Sin secretos. No borrar ni sobrescribir notas sin confirmar; preferir `vault_append`.
- No tocar `_to_delete/` ni `mcp-bridge.js`.

## Orquestacion por modelo (omniroute)
- Opus: arquitectura, esquemas BD, contratos API, seguridad/cumplimiento (Ley 19.628 / 21.719), auditoria de RBAC, multi-tenancy y pipelines IA, cierre de fases.
- Sonnet: codigo de produccion (backend, frontend, OCR/RAG, migraciones, tests) segun contratos de Opus.
- Haiku: documentacion tecnica, resumenes, sincronizacion con Obsidian.
- Plugins: omniroute (enrutado), ponytail (flujo ordenado), graphify (grafos antes de refactorizar/cerrar fase), agentskill (rutinas repetitivas).

## Estandar de codigo
- Parecer escrito por ingeniero senior. Sin comentarios obvios; comentar solo el porque (reglas juridicas, workarounds).
- TypeScript estricto; Python con type hints + Pydantic. Sin docstrings redundantes.
- Monolito modular. Sin abstracciones prematuras ni factories de una sola implementacion.
- Cero emojis en codigo, logs, comentarios o errores.
- Conventional Commits atomicos (feat/fix/refactor/docs/test).

## Stack
Backend FastAPI + Pydantic, API REST versionada (`/api/v1`). PostgreSQL + pgvector. Celery + Redis. PyMuPDF + OCR. Almacenamiento S3-compatible privado cifrado. Frontend Next.js + TypeScript + Tailwind. Docker Compose en desarrollo.

## Reglas innegociables
1. Seguridad y confidencialidad sobre comodidad. Nada de informacion juridica inventada.
2. Distinguir dato confirmado / extraido por IA / pendiente de validacion; toda extraccion conserva documento, pagina, fragmento, confianza.
3. Consultas judiciales externas: solo lectura, tecnicamente impuesto. La IA nunca ejecuta actuaciones ni modifica datos criticos sin aprobacion.
4. PostgreSQL es la fuente de verdad administrativa; RAG solo recupera contenido documental. Sin SQL arbitrario generado por LLM.
5. Toda consulta filtrada por organizacion y permisos (multi-tenant desde el inicio), incluido RAG.
6. Toda accion sensible auditada.
7. Credenciales judiciales: nunca en repo, logs, prompts ni conversaciones; solo gestor de secretos. No evadir CAPTCHA, MFA ni controles de acceso. Sin automatizar mecanismos no autorizados.
8. No usar mocks como sustituto silencioso de integraciones: interfaz de proveedor + estado documentado.
9. Plazos procesales nunca se confirman automaticamente; los revisa el abogado.
10. Datos de prueba solo ficticios.
11. No afirmar una funcionalidad como terminada si solo existe la UI.

## Fase actual
Backend fases 1-6 implementado, fase 7 iniciada (ver ROADMAP.md para el estado real). Frontend base hecho (login, panel, expedientes, clientes, documentos, calendario, asistente). MFA (revisado), recuperacion por correo, OCR, modo LLM opcional, worker y pantallas de administracion hechos. RLS en PostgreSQL y codigos de respaldo MFA hechos. Versiones, respaldos, observabilidad, antivirus, rotacion de claves, alertas, cola con reclamo seguro, correo de notificaciones y evaluaciones automaticas hechos. Pendiente: validar OCR y LLM con datos reales, embeddings, E2E con navegador, auditoria externa, revision legal.
