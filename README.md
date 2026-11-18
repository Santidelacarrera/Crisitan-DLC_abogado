# ORBIT LEGAL

Gestion juridica para abogados en Chile. Estado real de cada parte en [ROADMAP.md](ROADMAP.md).

## Desarrollo local

```powershell
docker compose up -d db redis
cd backend
python -m venv .venv; .\.venv\Scripts\pip install -e ".[dev]"
copy .env.example .env   # definir SECRET_KEY y FILE_KEY (Fernet)
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\uvicorn app.main:app --reload
```

Tests (requieren la base `orbit_test` en el Postgres de compose):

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

Variables opcionales en `backend/.env`: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`, `APP_URL` (recuperacion de contrasena por correo); `LLM_ENABLED`, `ANTHROPIC_API_KEY`, `LLM_MODEL` (asistente con modelo de lenguaje; leer docs/SECURITY.md antes de activarlo); `OCR_LANG`. El OCR requiere Tesseract (incluido en la imagen Docker del backend).

Documentacion de la API: `/api/docs`. Primer usuario: `POST /api/v1/auth/bootstrap` (solo mientras no exista ninguna organizacion).

## Documentos
[ARCHITECTURE](docs/ARCHITECTURE.md), [JUDICIAL_INTEGRATION](docs/JUDICIAL_INTEGRATION.md), [DATABASE](docs/DATABASE.md), [SECURITY](docs/SECURITY.md), [ROADMAP](ROADMAP.md).
