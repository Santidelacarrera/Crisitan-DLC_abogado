# ORBIT LEGAL - Arquitectura propuesta (Fase 0)

## Decisiones (ADRs propuestos, pendientes de aprobacion)
- ADR-001 Monolito modular: un backend FastAPI con modulos por dominio; Next.js separado. Sin microservicios.
- ADR-002 Multi-tenancy: columna `organization_id` en toda tabla de negocio + Row Level Security de PostgreSQL como segunda barrera; la sesion fija `app.org_id`.
- ADR-003 RAG en PostgreSQL: pgvector + `tsvector` (busqueda hibrida) filtrada por org y permisos de expediente antes de recuperar.
- ADR-004 Conector judicial por interfaz de proveedor de solo lectura (ver JUDICIAL_INTEGRATION.md).
- ADR-005 Extracciones IA como filas propias (`document_extractions`) con estado `proposed -> confirmed/rejected`; nunca escriben directo en `legal_cases`.
- ADR-006 Secretos: cifrado de aplicacion con clave en gestor de secretos (KMS/Vault); en desarrollo, variables de entorno no versionadas.
- ADR-007 LLM detras de una interfaz `LlmClient` (extraccion estructurada, embeddings, chat); el asistente usa herramientas tipadas, sin SQL libre.

## Estructura del monolito
```
backend/app/
  core/            config, db, seguridad, auditoria, permisos
  modules/
    identity/      organizations, users, roles, permissions, sesiones/MFA
    clients/       clients, counterparties
    cases/         legal_cases, courts, case_parties, case_movements, private_notes
    documents/     upload, versiones, hash, storage S3
    extraction/    OCR, extracciones, validacion humana, asociacion a causa
    rag/           chunks, embeddings, recuperacion hibrida
    calendar/      events, tasks, notifications
    judicial/      JudicialProvider, queries, snapshots, monitoreo
    assistant/     router de herramientas, conversaciones
    audit/         audit_logs
  workers/         tareas Celery
  api/v1/          routers
backend/migrations/  Alembic
backend/tests/
frontend/          Next.js (app router)
docs/  infra/(docker-compose, CI)
```
Regla de dependencia: los modulos se comunican por servicios publicos de cada modulo, no por tablas ajenas.

## Flujo documental
upload -> validacion (tipo real, tamano, antivirus) -> original cifrado en S3 + SHA-256 -> job Celery -> texto (PyMuPDF) u OCR -> clasificacion -> extraccion estructurada (schema Pydantic, con pagina y fragmento) -> sugerencia de causa -> revision humana -> confirmacion -> persistencia + indexacion RAG.

## Modelo de datos (resumen)
Toda tabla de negocio lleva `organization_id`, `created_at`, `updated_at`.
- identity: organizations; users(org, email, mfa); roles; permissions; user_roles; case_access(user, case, level) para permisos por expediente.
- clients, counterparties; case_parties(case, party_type, party_id, rol).
- courts(code, name, tipo, competencia); legal_cases(org, client, responsible_user, court, materia, procedimiento, rol, rit, ruc, anio, caratula, external_id, source_kind, procedural_state, admin_state, strategic_state, archived_at). Identificadores nullable, unicos por (org, court, tipo, valor) cuando existen.
- case_movements; private_notes(owner_user, case).
- documents(case nullable, sha256 unico por org); document_versions; document_extractions(field, value, confidence, page, snippet, status, confirmed_by, confirmed_at); document_chunks(tsvector); document_embeddings(vector).
- calendar_events (origen: manual/ai_suggested, confirmed_by); tasks; notifications.
- judicial_connections (secreto referenciado, no almacenado); judicial_queries; judicial_snapshots; judicial_movements (source_kind, source_ref).
- audit_logs (append-only: actor, accion, entidad, antes/despues, ip); integrations.
Indices: (organization_id, ...) como prefijo en todos; GIN en tsvector; HNSW en embeddings.

## Seguridad base
TLS, Argon2id, MFA TOTP para abogado, sesiones con cookie HttpOnly + CSRF, RBAC por modulo + acceso por expediente, auditoria append-only, subida con validacion de contenido, SSRF controlado en conector, backups cifrados.

## Estimacion de complejidad (relativa)
| Fase | Complejidad | Riesgo principal |
|---|---|---|
| 1 Fundacion | Media | RLS + RBAC correctos |
| 2 Legal core | Media | Modelo flexible de identificadores |
| 3 Document intelligence | Alta | Calidad OCR de escaneos chilenos, extraccion fiable |
| 4 Workflow | Media | Plazos: solo sugerencias |
| 5 Judicial | Alta/incierta | Autorizacion de fuente, no tecnica |
| 6 ORBIT AI | Alta | Permisos en herramientas, alucinacion |
| 7 Hardening | Media | Cumplimiento Ley 21.719 |

Dependencias externas: proveedor LLM/embeddings, motor OCR (Tesseract local vs servicio), S3, fuente judicial autorizada.

## Roadmap
Fases 0-7 segun el documento maestro; recomendacion: construir 1 -> 2 -> 3 y usar el flujo asistido judicial (opcion C) antes de invertir en la Fase 5 automatica.
