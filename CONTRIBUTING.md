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

## Reglas que las pruebas hacen cumplir

- **Tabla nueva:** debe tener `organization_id` (o heredar de su tabla padre), politica RLS en una migracion y estar en
  `docs/DATABASE.md` (`scripts/er_diagram.py`). Si no, `test_rls.py` y `test_docs.py` fallan.
- **Endpoint nuevo:** declara su permiso con `require("...")`; regenera `docs/API.md` (`scripts/api_doc.py`). Un endpoint sin
  sesion solo puede agregarse a la lista de publicos de `tests/test_docs.py`, de forma explicita.
- **Cambios en recuperacion o en el enrutador del asistente:** corre `pytest tests/test_evals.py -s` y mira el informe; si mejora una pregunta dificil, muevela al conjunto principal.
- **Variable de entorno nueva:** documentala en `docs/DEPLOYMENT.md`.
- **Migraciones:** nunca editar una ya aplicada; agregar una nueva. Probar con datos existentes (ver el patron de la 0010).
- **Datos de prueba:** solo ficticios. Nada de informacion real de clientes ni credenciales.
- **Integraciones sin servicio real:** interfaz de proveedor y estado documentado, no un doble que parezca funcionar.
