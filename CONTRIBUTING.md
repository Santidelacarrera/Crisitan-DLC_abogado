# Contribuir

Reglas de fondo en [CLAUDE.md](CLAUDE.md); aqui lo practico.

## Entorno

Ver README. Backend: Python 3.12, FastAPI, SQLAlchemy 2, Alembic. Frontend: Next.js 15, TypeScript estricto, Tailwind.
Las pruebas del backend necesitan PostgreSQL con el rol `orbit_app` (ver README); las de OCR solo corren donde hay Tesseract
(la imagen Docker del backend lo incluye).

## Estilo

- Sin comentarios que narren lo obvio; comenta el porque (reglas juridicas, decisiones no evidentes, atajos con su limite).
- Tipos en vez de docstrings redundantes. Sin abstracciones para una sola implementacion. Sin emojis.
- Commits atomicos en estilo Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`, `refactor:`).

## Antes de enviar cambios

```powershell
cd backend; $env:SECRET_KEY="..."; $env:FILE_KEY="..."; .\.venv\Scripts\pytest -q
cd ..\frontend; npm run typecheck; npm test; npm run build
```

Pruebas de extremo a extremo (usan tu Chrome instalado, no descargan un navegador; crean la base `orbit_e2e` y usan los puertos 8300 y 3300):

```powershell
docker compose up -d db
cd frontend; npm run e2e
```

Todo lo que corre el CI de GitHub, en un solo comando (`-Container` agrega OCR y ClamAV reales; `-SkipE2E` omite el navegador):

```powershell
powershell -File infra/ci-local.ps1 -Container
```

Si una corrida se interrumpe, puede quedar un servidor ocupando el puerto: liberar 8300 y 3300 antes de repetir. Pruebas con servicios reales, opcionales: `LLM_LIVE_TEST=1` (proveedor del LLM, consume cuota), `EMBEDDINGS_TESTS=1` (descarga ~220 MB la primera vez), contenedor `clamav` levantado, Redis en el puerto 6380, y Tesseract (la imagen Docker del backend lo trae).

## Reglas que las pruebas hacen cumplir

- **Tabla nueva:** debe tener `organization_id` (o heredar de su tabla padre), politica RLS en una migracion y estar en
  `docs/DATABASE.md` (`scripts/er_diagram.py`). Si no, `test_rls.py` y `test_docs.py` fallan.
- **Endpoint nuevo:** declara su permiso con `require("...")`; regenera `docs/API.md` (`scripts/api_doc.py`). Un endpoint sin
  sesion solo puede agregarse a la lista de publicos de `tests/test_docs.py`, de forma explicita.
- **Interfaz:** los controles necesitan etiqueta accesible (`aria-label`); los E2E los buscan por etiqueta, no por posicion. Un formulario nunca debe reiniciarse por una recarga de datos que no cambio su contenido.
- **Cambios en recuperacion o en el enrutador del asistente:** corre `pytest tests/test_evals.py -s` y mira el informe; si mejora una pregunta dificil, muevela al conjunto principal.
- **Dependencia nueva o actualizada:** edita `backend/pyproject.toml` y regenera `backend/constraints.txt` (versiones exactas que usan
  Docker y el CI): `uv pip compile pyproject.toml --extra dev --extra embeddings --python-version 3.12 --universal --no-header -o constraints.txt`.
- **Variable de entorno nueva:** documentala en `docs/DEPLOYMENT.md`.
- **Migraciones:** nunca editar una ya aplicada; agregar una nueva. Probar con datos existentes (ver el patron de la 0010).
- **Datos de prueba:** solo ficticios. Nada de informacion real de clientes ni credenciales.
- **Integraciones sin servicio real:** interfaz de proveedor y estado documentado, no un doble que parezca funcionar.
