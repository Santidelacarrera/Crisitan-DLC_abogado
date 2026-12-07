# ORBIT LEGAL

Gestion juridica para abogados en Chile. Estado real de cada parte en [ROADMAP.md](ROADMAP.md).

## Desarrollo local

```powershell
docker compose up -d db redis
```

El rol sin privilegios `orbit_app` lo crea `infra/db-init/01-app-role.sql` al inicializar un volumen nuevo. Si tu volumen ya existia:

```powershell
Get-Content infra\db-init\01-app-role.sql | docker compose exec -T db psql -U orbit
```

```powershell
cd backend
python -m venv .venv; .\.venv\Scripts\pip install -c constraints.txt -e ".[dev]"
copy .env.example .env   # definir SECRET_KEY y FILE_KEY (Fernet)
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\uvicorn app.main:app --reload
```

Las migraciones corren con `MIGRATION_DATABASE_URL` (propietario) y la API con `DATABASE_URL` (orbit_app). Tests (requieren la base `orbit_test` y el rol `orbit_app`):

```powershell
docker compose exec db psql -U orbit -c "CREATE DATABASE orbit_test"
cd backend; .\.venv\Scripts\pytest -q
```

Frontend (otra terminal):

```powershell
cd frontend; npm install; npm run dev
```

Abrir http://localhost:3000; las llamadas a `/api` se redirigen al backend en el puerto 8000.

Worker de recordatorios (opcional): `docker compose --profile app up --build worker api` con `backend/.env` definido.

Variables opcionales en `backend/.env`: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `APP_URL` (recuperacion de contrasena por correo); `LLM_ENABLED`, `LLM_PROVIDER`, `LLM_API_KEY`, `LLM_BASE_URL`, `LLM_MODEL` (asistente con modelo de lenguaje; leer docs/SECURITY.md antes de activarlo); `ASSISTANT_EPISODE_RETENTION_DAYS` (memoria del asistente por expediente); `PUBLIC_SEARCH_ENABLED`, `PUBLIC_SEARCH_API_KEY` (busqueda opcional en fuentes juridicas publicas, ver docs/AI_RAG.md); `OCR_LANG`. El OCR requiere Tesseract (incluido en la imagen Docker del backend).

Documentacion de la API: `/api/docs`. Primer usuario: `POST /api/v1/auth/bootstrap` (solo mientras no exista ninguna organizacion).

## Documentos
[ARCHITECTURE](docs/ARCHITECTURE.md), [JUDICIAL_INTEGRATION](docs/JUDICIAL_INTEGRATION.md), [DEPLOYMENT](docs/DEPLOYMENT.md), [PERFORMANCE](docs/PERFORMANCE.md), [legal](docs/legal/INVENTARIO_DE_DATOS.md) ([riesgos](docs/legal/RIESGOS.md)), [solicitud judicial](docs/judicial/BORRADOR_SOLICITUD_CORPORACION_ADMINISTRATIVA.md), [API](docs/API.md), [DATABASE](docs/DATABASE.md), [DOCUMENT_PROCESSING](docs/DOCUMENT_PROCESSING.md), [AI_RAG](docs/AI_RAG.md), [SECURITY](docs/SECURITY.md), [CONTRIBUTING](CONTRIBUTING.md), [ROADMAP](ROADMAP.md).
