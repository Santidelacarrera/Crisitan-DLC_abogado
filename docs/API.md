# API

Generado con `python scripts/api_doc.py`; no editar a mano (una prueba falla si queda desactualizado).
Documentacion interactiva: `/api/docs`. Todas las rutas `/api/v1` usan cookie de sesion HttpOnly; las que modifican
datos exigen ademas el encabezado `x-csrf-token` con el valor de la cookie `orbit_csrf`.

"Sesion" significa usuario autenticado sin permiso adicional; "Publica" no requiere sesion. El permiso se aplica
ademas del aislamiento por organizacion y, cuando corresponde, por expediente.

| Metodo | Ruta | Acceso |
|---|---|---|
| GET | `/api/health` | Publica |
| POST | `/api/v1/assistant/chat` | `cases:read` |
| GET | `/api/v1/assistant/episodes` | `cases:read` |
| POST | `/api/v1/assistant/episodes` | `cases:read` |
| DELETE | `/api/v1/assistant/episodes/{episode_id}` | `cases:read` |
| GET | `/api/v1/assistant/feedback` | `audit:read` |
| POST | `/api/v1/assistant/feedback` | `cases:read` |
| GET | `/api/v1/assistant/tools` | `cases:read` |
| GET | `/api/v1/audit` | `audit:read` |
| POST | `/api/v1/auth/bootstrap` | Publica |
| GET | `/api/v1/auth/features` | Publica |
| POST | `/api/v1/auth/login` | Publica |
| POST | `/api/v1/auth/logout` | Sesion |
| GET | `/api/v1/auth/me` | Sesion |
| POST | `/api/v1/auth/mfa/backup-codes` | Sesion |
| POST | `/api/v1/auth/mfa/disable` | Sesion |
| POST | `/api/v1/auth/mfa/enable` | Sesion |
| POST | `/api/v1/auth/mfa/setup` | Sesion |
| POST | `/api/v1/auth/password` | Sesion |
| POST | `/api/v1/auth/password-reset/confirm` | Publica |
| POST | `/api/v1/auth/password-reset/request` | Publica |
| PATCH | `/api/v1/auth/preferences` | Sesion |
| GET | `/api/v1/cases` | `cases:read` |
| POST | `/api/v1/cases` | `cases:write` |
| GET | `/api/v1/cases/{case_id}` | `cases:read` |
| PATCH | `/api/v1/cases/{case_id}` | `cases:write` |
| GET | `/api/v1/cases/{case_id}/access` | `cases:approve` |
| POST | `/api/v1/cases/{case_id}/access` | `cases:approve` |
| DELETE | `/api/v1/cases/{case_id}/access/{user_id}` | `cases:approve` |
| POST | `/api/v1/cases/{case_id}/erase` | `data:erase` |
| GET | `/api/v1/cases/{case_id}/history` | `cases:read` |
| GET | `/api/v1/cases/{case_id}/movements` | `cases:read` |
| POST | `/api/v1/cases/{case_id}/movements` | `cases:write` |
| GET | `/api/v1/cases/{case_id}/notes` | `private_notes:write` |
| POST | `/api/v1/cases/{case_id}/notes` | `private_notes:write` |
| GET | `/api/v1/cases/{case_id}/parties` | `cases:read` |
| POST | `/api/v1/cases/{case_id}/parties` | `cases:write` |
| GET | `/api/v1/clients` | `clients:read` |
| POST | `/api/v1/clients` | `clients:write` |
| GET | `/api/v1/clients/{client_id}` | `clients:read` |
| PATCH | `/api/v1/clients/{client_id}` | `clients:write` |
| POST | `/api/v1/clients/{client_id}/erase` | `data:erase` |
| GET | `/api/v1/clients/{client_id}/export` | `clients:export` |
| GET | `/api/v1/counterparties` | `clients:read` |
| POST | `/api/v1/counterparties` | `clients:write` |
| GET | `/api/v1/courts` | `cases:read` |
| POST | `/api/v1/courts` | `cases:write` |
| GET | `/api/v1/dashboard` | `cases:read` |
| GET | `/api/v1/documents` | `cases:read` |
| POST | `/api/v1/documents` | `documents:upload` |
| GET | `/api/v1/documents/{document_id}` | `cases:read` |
| POST | `/api/v1/documents/{document_id}/approve` | `documents:approve` |
| POST | `/api/v1/documents/{document_id}/erase` | `data:erase` |
| PATCH | `/api/v1/documents/{document_id}/extractions/{extraction_id}` | `documents:upload` |
| POST | `/api/v1/documents/{document_id}/extractions/{extraction_id}/confirm` | `documents:approve` |
| POST | `/api/v1/documents/{document_id}/extractions/{extraction_id}/reject` | `documents:approve` |
| GET | `/api/v1/documents/{document_id}/file` | `cases:read` |
| POST | `/api/v1/documents/{document_id}/retry` | `documents:upload` |
| POST | `/api/v1/documents/{document_id}/suggest-case` | `documents:upload` |
| POST | `/api/v1/documents/{document_id}/suggest-events` | `calendar:write` |
| GET | `/api/v1/documents/{document_id}/versions` | `cases:read` |
| POST | `/api/v1/documents/{document_id}/versions` | `documents:upload` |
| GET | `/api/v1/events` | `cases:read` |
| POST | `/api/v1/events` | `calendar:write` |
| DELETE | `/api/v1/events/{event_id}` | `calendar:write` |
| PATCH | `/api/v1/events/{event_id}` | `calendar:write` |
| POST | `/api/v1/events/{event_id}/confirm` | `cases:approve` |
| GET | `/api/v1/judicial/cases/{case_id}/comparison` | `judicial:query` |
| POST | `/api/v1/judicial/cases/{case_id}/imports` | `judicial:query` |
| GET | `/api/v1/judicial/cases/{case_id}/movements` | `judicial:query` |
| GET | `/api/v1/judicial/providers` | `judicial:query` |
| GET | `/api/v1/judicial/queries` | `judicial:query` |
| GET | `/api/v1/notifications` | `cases:read` |
| POST | `/api/v1/notifications/{notification_id}/read` | `cases:read` |
| POST | `/api/v1/reconciliation/notification-expenses` | `cases:read` |
| POST | `/api/v1/reconciliation/notification-expenses/export` | `cases:read` |
| GET | `/api/v1/search` | `cases:read` |
| GET | `/api/v1/tasks` | `cases:read` |
| POST | `/api/v1/tasks` | `calendar:write` |
| POST | `/api/v1/tasks/{task_id}/complete` | `calendar:write` |
| GET | `/api/v1/users` | `users:manage` |
| POST | `/api/v1/users` | `users:manage` |
| PATCH | `/api/v1/users/{user_id}/deactivate` | `users:manage` |
| POST | `/api/v1/users/{user_id}/mfa/reset` | `users:manage` |
| PATCH | `/api/v1/users/{user_id}/password` | `users:manage` |
| PATCH | `/api/v1/users/{user_id}/role` | `users:manage` |
| DELETE | `/api/v1/whatsapp/link` | `cases:read` |
| POST | `/api/v1/whatsapp/link` | `cases:read` |
| GET | `/api/v1/whatsapp/webhook` | Publica |
| POST | `/api/v1/whatsapp/webhook` | Publica |
