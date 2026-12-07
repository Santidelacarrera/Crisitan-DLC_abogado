# Base de datos

Diagrama generado desde los modelos con `python scripts/er_diagram.py`; no editar a mano.
Las migraciones estan en `backend/migrations/versions`. Toda tabla de negocio lleva `organization_id` (o hereda de su tabla padre)
y esta protegida con Row Level Security (migracion 0008): sin organizacion fijada en la transaccion no se ve ninguna fila.
Ademas, la aplicacion filtra por organizacion y permisos. Las unicas tablas sin RLS son `permissions` y `alembic_version`.

Decisiones relevantes:
- `document_chunks.tsv` es una columna generada (`to_tsvector('spanish', text)`) con indice GIN: la busqueda es textual.
  No hay tabla de embeddings todavia (requiere un proveedor de embeddings).
- `case_access` habilita expedientes restringidos; `audit_logs` es solo de insercion desde la aplicacion.
- Los secretos (MFA) se guardan cifrados; no hay tabla de credenciales judiciales porque no existe una integracion que las requiera.

```mermaid
erDiagram
    assistant_episodes {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER user_id FK
        INTEGER case_id FK
        TEXT summary
        VARCHAR method
        DATETIME created_at
        DATETIME updated_at
    }
    assistant_feedback {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER user_id FK
        SMALLINT rating
        TEXT question
        TEXT answer
        VARCHAR comment
        VARCHAR mode
        JSONB sources
        DATETIME created_at
        DATETIME updated_at
    }
    audit_logs {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER actor_id FK
        VARCHAR action
        VARCHAR entity
        VARCHAR entity_id
        JSONB detail
        VARCHAR ip
        DATETIME created_at
    }
    calendar_events {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        VARCHAR kind
        VARCHAR title
        TEXT description
        DATETIME starts_at
        BOOLEAN all_day
        DATETIME ends_at
        VARCHAR status
        INTEGER source_document_id FK
        INTEGER created_by_id FK
        INTEGER confirmed_by_id FK
        INTEGER remind_minutes_before
        DATETIME created_at
        DATETIME updated_at
    }
    case_access {
        INTEGER case_id PK
        INTEGER user_id PK
    }
    case_movements {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        DATE occurred_on
        TEXT description
        VARCHAR source_kind
        INTEGER created_by_id FK
        DATETIME created_at
    }
    case_parties {
        INTEGER id PK
        INTEGER case_id FK
        INTEGER counterparty_id FK
        VARCHAR role
    }
    clients {
        INTEGER id PK
        INTEGER organization_id FK
        VARCHAR name
        VARCHAR rut
        VARCHAR email
        VARCHAR phone
        VARCHAR address
        VARCHAR status
        TEXT notes
        DATETIME created_at
        DATETIME updated_at
    }
    counterparties {
        INTEGER id PK
        INTEGER organization_id FK
        VARCHAR name
        VARCHAR rut
        DATETIME created_at
        DATETIME updated_at
    }
    courts {
        INTEGER id PK
        INTEGER organization_id FK
        VARCHAR name
        VARCHAR kind
        VARCHAR competence
        DATETIME created_at
        DATETIME updated_at
    }
    document_chunks {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER document_id FK
        INTEGER page
        TEXT text
        VARCHAR section
        TSVECTOR tsv
        VECTOR embedding
    }
    document_extractions {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER document_id FK
        VARCHAR field
        VARCHAR value
        FLOAT confidence
        INTEGER page
        VARCHAR snippet
        VARCHAR status
        VARCHAR method
        DATETIME extracted_at
        INTEGER confirmed_by_id FK
        DATETIME confirmed_at
    }
    document_versions {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER document_id FK
        INTEGER number
        VARCHAR filename
        VARCHAR mime
        INTEGER size
        VARCHAR sha256
        VARCHAR storage_key
        INTEGER uploaded_by_id FK
        DATETIME created_at
    }
    documents {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        INTEGER suggested_case_id FK
        VARCHAR filename
        VARCHAR mime
        INTEGER size
        VARCHAR sha256
        VARCHAR storage_key
        VARCHAR status
        VARCHAR status_detail
        INTEGER page_count
        INTEGER attempts
        DATETIME retry_at
        INTEGER uploaded_by_id FK
        INTEGER approved_by_id FK
        DATETIME approved_at
        DATETIME created_at
        DATETIME updated_at
    }
    judicial_movements {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        INTEGER first_snapshot_id FK
        DATE occurred_on
        TEXT description
        VARCHAR fingerprint
        VARCHAR source_kind
    }
    judicial_queries {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        INTEGER user_id FK
        VARCHAR provider
        VARCHAR identifier
        VARCHAR status
        VARCHAR error
        DATETIME created_at
    }
    judicial_snapshots {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        INTEGER query_id FK
        VARCHAR provider
        VARCHAR source_kind
        VARCHAR source_ref
        DATETIME observed_at
        VARCHAR state
        VARCHAR caratula
        JSONB payload
    }
    legal_cases {
        INTEGER id PK
        INTEGER organization_id FK
        VARCHAR name
        INTEGER client_id FK
        INTEGER responsible_user_id FK
        INTEGER created_by_id FK
        INTEGER court_id FK
        VARCHAR materia
        VARCHAR procedure_type
        VARCHAR rol
        VARCHAR rit
        VARCHAR ruc
        INTEGER year
        VARCHAR caratula
        VARCHAR external_id
        VARCHAR source_kind
        VARCHAR procedural_state
        VARCHAR admin_state
        VARCHAR strategic_state
        TEXT description
        BOOLEAN is_restricted
        DATETIME archived_at
        DATETIME created_at
        DATETIME updated_at
    }
    mfa_backup_codes {
        INTEGER id PK
        INTEGER user_id FK
        VARCHAR code_hash
        DATETIME used_at
    }
    notifications {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER user_id FK
        VARCHAR kind
        VARCHAR message
        VARCHAR entity
        INTEGER entity_id
        BOOLEAN read
        DATETIME emailed_at
        DATETIME created_at
    }
    organizations {
        INTEGER id PK
        VARCHAR name
        DATETIME created_at
        DATETIME updated_at
    }
    password_reset_tokens {
        INTEGER id PK
        INTEGER user_id FK
        VARCHAR token_hash
        DATETIME expires_at
        DATETIME used_at
    }
    permissions {
        INTEGER id PK
        VARCHAR code
    }
    private_notes {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        INTEGER owner_id FK
        TEXT body
        DATETIME created_at
        DATETIME updated_at
    }
    role_permissions {
        INTEGER role_id PK
        INTEGER permission_id PK
    }
    roles {
        INTEGER id PK
        INTEGER organization_id FK
        VARCHAR name
        DATETIME created_at
        DATETIME updated_at
    }
    tasks {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER case_id FK
        VARCHAR title
        DATETIME due_at
        INTEGER assignee_id FK
        INTEGER created_by_id FK
        BOOLEAN done
        DATETIME created_at
        DATETIME updated_at
    }
    user_roles {
        INTEGER user_id PK
        INTEGER role_id PK
    }
    users {
        INTEGER id PK
        INTEGER organization_id FK
        VARCHAR email
        VARCHAR full_name
        VARCHAR password_hash
        BOOLEAN is_active
        INTEGER failed_logins
        INTEGER token_version
        BOOLEAN email_notifications
        BOOLEAN mfa_enabled
        VARCHAR mfa_secret_enc
        BIGINT mfa_last_step
        DATETIME locked_until
        VARCHAR whatsapp_number
        DATETIME created_at
        DATETIME updated_at
    }
    whatsapp_messages {
        INTEGER id PK
        INTEGER organization_id FK
        INTEGER user_id FK
        VARCHAR direction
        VARCHAR kind
        VARCHAR wamid
        TEXT body_enc
        DATETIME created_at
    }
    legal_cases ||--o{ assistant_episodes : "case_id"
    users ||--o{ assistant_episodes : "user_id"
    organizations ||--o{ assistant_episodes : "organization_id"
    users ||--o{ assistant_feedback : "user_id"
    organizations ||--o{ assistant_feedback : "organization_id"
    users ||--o{ audit_logs : "actor_id"
    organizations ||--o{ audit_logs : "organization_id"
    documents ||--o{ calendar_events : "source_document_id"
    users ||--o{ calendar_events : "created_by_id"
    users ||--o{ calendar_events : "confirmed_by_id"
    organizations ||--o{ calendar_events : "organization_id"
    legal_cases ||--o{ calendar_events : "case_id"
    users ||--o{ case_access : "user_id"
    legal_cases ||--o{ case_access : "case_id"
    users ||--o{ case_movements : "created_by_id"
    organizations ||--o{ case_movements : "organization_id"
    legal_cases ||--o{ case_movements : "case_id"
    counterparties ||--o{ case_parties : "counterparty_id"
    legal_cases ||--o{ case_parties : "case_id"
    organizations ||--o{ clients : "organization_id"
    organizations ||--o{ counterparties : "organization_id"
    organizations ||--o{ courts : "organization_id"
    documents ||--o{ document_chunks : "document_id"
    organizations ||--o{ document_chunks : "organization_id"
    documents ||--o{ document_extractions : "document_id"
    users ||--o{ document_extractions : "confirmed_by_id"
    organizations ||--o{ document_extractions : "organization_id"
    users ||--o{ document_versions : "uploaded_by_id"
    documents ||--o{ document_versions : "document_id"
    organizations ||--o{ document_versions : "organization_id"
    legal_cases ||--o{ documents : "case_id"
    organizations ||--o{ documents : "organization_id"
    legal_cases ||--o{ documents : "suggested_case_id"
    users ||--o{ documents : "uploaded_by_id"
    users ||--o{ documents : "approved_by_id"
    legal_cases ||--o{ judicial_movements : "case_id"
    organizations ||--o{ judicial_movements : "organization_id"
    judicial_snapshots ||--o{ judicial_movements : "first_snapshot_id"
    legal_cases ||--o{ judicial_queries : "case_id"
    users ||--o{ judicial_queries : "user_id"
    organizations ||--o{ judicial_queries : "organization_id"
    legal_cases ||--o{ judicial_snapshots : "case_id"
    judicial_queries ||--o{ judicial_snapshots : "query_id"
    organizations ||--o{ judicial_snapshots : "organization_id"
    users ||--o{ legal_cases : "created_by_id"
    organizations ||--o{ legal_cases : "organization_id"
    users ||--o{ legal_cases : "responsible_user_id"
    clients ||--o{ legal_cases : "client_id"
    courts ||--o{ legal_cases : "court_id"
    users ||--o{ mfa_backup_codes : "user_id"
    users ||--o{ notifications : "user_id"
    organizations ||--o{ notifications : "organization_id"
    users ||--o{ password_reset_tokens : "user_id"
    users ||--o{ private_notes : "owner_id"
    legal_cases ||--o{ private_notes : "case_id"
    organizations ||--o{ private_notes : "organization_id"
    permissions ||--o{ role_permissions : "permission_id"
    roles ||--o{ role_permissions : "role_id"
    organizations ||--o{ roles : "organization_id"
    organizations ||--o{ tasks : "organization_id"
    users ||--o{ tasks : "created_by_id"
    users ||--o{ tasks : "assignee_id"
    legal_cases ||--o{ tasks : "case_id"
    roles ||--o{ user_roles : "role_id"
    users ||--o{ user_roles : "user_id"
    organizations ||--o{ users : "organization_id"
    users ||--o{ whatsapp_messages : "user_id"
    organizations ||--o{ whatsapp_messages : "organization_id"
```
