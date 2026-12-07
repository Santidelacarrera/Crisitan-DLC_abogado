# Despliegue

Guia para una instalacion de un solo servidor (estudio individual o piloto). No hay despliegue SaaS multiempresa
validado: faltan auditoria externa, politica de retencion y revision legal (ver ROADMAP.md y SECURITY.md).

## Componentes

| Componente | Imagen / comando | Notas |
|---|---|---|
| PostgreSQL 16 + pgvector | `pgvector/pgvector:pg16` | Dos roles: propietario (migraciones) y `orbit_app` sin privilegios (la API). |
| API | `backend/Dockerfile` | Incluye Tesseract con idioma espanol. Puerto 8000. |
| Worker | misma imagen, `python -m app.workers.reminders` | Cola de documentos cada 3 s; recordatorios y reproceso de atascados cada 60 s. |
| Frontend | `npm run build && npm start` en `frontend/` | Next.js; reenvia `/api` al backend con `BACKEND_URL`. |
| Proxy inverso | Caddy, nginx u otro | Termina TLS. La aplicacion no sirve HTTPS. |
| ClamAV (opcional) | `clamav/clamav-debian:1.5` (perfil `av`; tambien arm64) | Escanea cada carga. Tarda unos minutos en descargar firmas la primera vez. |
| Prometheus (opcional) | `prom/prometheus` (perfil `monitoring`) | Usa `infra/monitoring/`: scrape de `/api/metrics` y 8 alertas (API caida, errores 5xx, latencia, fuerza bruta, limite de intentos, disco casi lleno, cola de documentos detenida). Conectar un Alertmanager para recibirlas. |
| Redis | `redis:7-alpine` | Limite de intentos compartido (`REDIS_URL`). Opcional con un solo proceso. |

## Archivos de ejemplo para produccion

`infra/prod/` trae un Compose de produccion (base, Redis, ClamAV, API con varios procesos, worker, frontend, Caddy con TLS automatico, Prometheus y Alertmanager),
un `Caddyfile` y `.env.prod.example`. `infra/monitoring/alertmanager.yml` es una plantilla de receptor de correo y `infra/backup/orbit-backup.{service,timer}` programan el respaldo diario con systemd.
Se validaron con `docker compose config`, `caddy validate`, `amtool check-config` y `promtool`, y las imagenes de API y frontend se construyen y arrancan; **no se desplego un servidor real con ellos**.
Rendimiento medido y recomendaciones de dimensionamiento en [PERFORMANCE.md](PERFORMANCE.md).

## Verificacion previa

Antes de recibir datos reales, con el mismo `.env` de produccion: `python -m app.preflight` (agrega `--strict` para tratar los avisos como errores). Revisa cookies seguras, claves y contrasenas que no sean de ejemplo, rol de base de datos sin privilegios, RLS en todas las tablas, migraciones al dia, carpeta de archivos escribible y los controles opcionales (Redis, antivirus, proxy, worker). Termina con codigo 1 si hay algun fallo.

## Pasos

1. **Base de datos.** Crear el rol de la aplicacion con una contrasena propia (no la de desarrollo):
   `CREATE ROLE orbit_app LOGIN PASSWORD '...' NOSUPERUSER NOBYPASSRLS;` (ver `infra/db-init/01-app-role.sql`).
2. **Secretos.** Generar `SECRET_KEY` (32 caracteres o mas) y `FILE_KEY` (`python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"`).
   Guardar `FILE_KEY` aparte de los respaldos: sin ella los documentos cifrados no se pueden leer.
   **Rotacion:** define `FILE_KEY` con la clave nueva y `FILE_KEY_PREVIOUS` con la anterior, haz un respaldo, ejecuta
   `PYTHONPATH=. python scripts/rotate_file_key.py` (acepta `--dry-run`) y, cuando confirme que todo se abre solo con la nueva, quita `FILE_KEY_PREVIOUS`.
3. **Migraciones**, con el propietario: `alembic upgrade head` y `MIGRATION_DATABASE_URL` apuntando a el. La 0016 descarta los vectores (el worker los recalcula) y la 0017 agrega la seccion a los fragmentos; para darsela a los documentos ya procesados, sin releer archivos ni rehacer OCR: `PYTHONPATH=. python scripts/rechunk_sections.py` (acepta `--dry-run`).
4. **Primer usuario:** `POST /api/v1/auth/bootstrap` solo funciona mientras no exista ninguna organizacion.
   Despues crear la cuenta de la secretaria desde la pantalla Usuarios y activar MFA para el abogado.
5. **Proxy inverso** con TLS y `COOKIE_SECURE=true`. Fijar `TRUSTED_PROXY_HOPS=1` para que el limite de intentos y la
   auditoria vean la IP real del cliente; con 0 se usa la IP del socket (la del proxy).

Ejemplo de Caddy:

```
orbit.ejemplo.cl {
    encode gzip
    reverse_proxy /api/* api:8000
    reverse_proxy frontend:3000
}
```

## Ensayo de despliegue (2026-11-26)

El Compose de `infra/prod/` se levanto completo en un equipo local (Docker Desktop, `DOMAIN=localhost` con certificado interno de Caddy)
siguiendo los pasos de arriba: rol `orbit_app`, migraciones, `python -m app.preflight` (0 fallos, 0 avisos), creacion de organizacion,
ingreso con cookie `Secure`, carga de un PDF procesado por el worker con ClamAV activo, descarga, respaldo con documentos y
`verify-restore.sh`, y reinicio de la base con la API recuperandose sola. El ensayo encontro y corrigio: el volumen de documentos no era
escribible por la API (toda carga habria fallado), `/api/metrics` quedaba publicado a traves de Caddy, el respaldo omitia los documentos
y Prometheus no enviaba alertas. No cubre: un servidor Linux real (node-exporter no corre en Docker Desktop), un dominio publico con
certificado de Let's Encrypt, ni carga real.

## Variables de entorno

Todas se leen de `backend/.env` o del entorno. Una prueba falla si se agrega una variable sin documentarla aqui.

Los secretos tambien pueden venir de archivos (Docker o Kubernetes secrets): uno por variable, con el nombre en minusculas
(`secret_key`, `file_key`, `smtp_password`...) dentro de `SECRETS_DIR` (por defecto `/run/secrets`). Asi no aparecen en
`docker inspect` ni en el entorno del proceso. Si la variable de entorno existe, gana ella: no definir ambas. Ejemplo en compose:
`secrets: { file_key: { file: /etc/orbit/file_key } }` y `secrets: [file_key]` en `api` y `worker`. No reemplaza un gestor de
secretos con rotacion y registro de accesos (KMS, Vault): solo saca las claves del entorno.

| Variable | Obligatoria | Descripcion |
|---|---|---|
| `MFA_REQUIRED` | No | `true`: sin MFA activo el usuario solo accede a su perfil para activarlo (403 `mfa_setup_required`). Activo en `infra/prod`. |
| `SECRETS_DIR` | No | Carpeta con un archivo por secreto (`/run/secrets`). Se ignora si no existe. |
| `DATABASE_URL` | Si | Conexion de la API con el rol `orbit_app`. |
| `MIGRATION_DATABASE_URL` | Para migrar | Conexion del propietario del esquema; si falta se usa `DATABASE_URL` (fallaran las migraciones de RLS). |
| `SECRET_KEY` | Si | Firma de sesiones y HMAC de codigos de respaldo. Minimo 32 caracteres. |
| `FILE_KEY` | Si | Clave Fernet que cifra archivos y secretos MFA. Ver el procedimiento de rotacion. |
| `FILE_KEY_PREVIOUS` | Durante rotacion | Claves anteriores separadas por comas, solo para descifrar mientras corre `scripts/rotate_file_key.py`. Quitarla al terminar. |
| `CLAMAV_HOST` | No | Activa el escaneo antivirus de cada carga con clamd. Con el configurado, un escaner caido rechaza la carga (503) en lugar de aceptarla sin revisar. |
| `CLAMAV_PORT` | No | Puerto de clamd (3310). |
| `PROCESS_INLINE` | No | `true` (por defecto): la API procesa el documento tras subirlo. `false`: solo el worker lo hace (recomendado en produccion; el worker reclama documentos con `FOR UPDATE SKIP LOCKED`, asi que puede haber varios). |
| `EMBEDDINGS_ENABLED` | No | Activa la busqueda semantica local (pgvector + un modelo que corre en el propio servidor; ningun texto sale). Requiere instalar con `pip install ".[embeddings]"` (o `INSTALL_EXTRAS=[embeddings]` en la imagen) y la extension `vector` en PostgreSQL. La primera carga descarga el modelo (~1 GB); el arranque lo precalienta. |
| `EMBEDDINGS_MODEL` | No | Modelo de fastembed (por defecto `sentence-transformers/paraphrase-multilingual-mpnet-base-v2`, 768 dimensiones; elegido con `python -m evals.compare_embeddings`). Otro modelo con distinta dimension exige cambiar la columna `document_chunks.embedding` con una migracion y recalcular todo. |
| `EMBEDDINGS_CACHE_DIR` | No | Carpeta del modelo descargado (montar un volumen para no descargarlo en cada despliegue). |
| `SEMANTIC_MIN_SIMILARITY` | No | Similitud coseno minima para mostrar un resultado semantico (0,38; calibrada con el corpus de evaluacion, revisar con documentos reales). |
| `RERANKER_ENABLED` | No | Reordena los candidatos de busqueda (texto y semantica) con un cross-encoder local (false). Requiere `pip install '.[embeddings]'`; descarga ~1,1 GB la primera vez y usa CPU en cada busqueda. Ver `docs/AI_RAG.md` antes de activarlo. |
| `RERANKER_MODEL` | No | Modelo de reranking de fastembed (`jinaai/jina-reranker-v2-base-multilingual`). |
| `RERANKER_MIN_SCORE` | No | Relevancia minima para conservar un resultado (vacio: no filtra). Sin calibrar con documentos reales: en el corpus ficticio ningun umbral separa bien parafrasis correctas de resultados ajenos. |
| `ASSISTANT_EPISODE_RETENTION_DAYS` | No | Dias que se conservan los resumenes de memoria del asistente (365); el worker borra los mas antiguos. Decision del titular (2026-12-07): 365. |
| `WHATSAPP_ENABLED` | No | Canal WhatsApp de solo lectura (Cloud API de Meta). Exige `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN` y `WHATSAPP_PHONE_NUMBER_ID`. El webhook `/api/v1/whatsapp/webhook` debe ser publico (en la oficina, Tailscale Funnel solo para esa ruta) y rechaza todo lo que no venga firmado por Meta. Ver `docs/ASISTENTE_WHATSAPP_VOZ.md`. |
| `WHATSAPP_API_BASE` | No | Base de la Graph API con su version (`https://graph.facebook.com/v26.0`); actualizarla cuando Meta retire la version. |
| `WHATSAPP_SESSION_MINUTES` / `WHATSAPP_RETENTION_DAYS` | No | Minutos sin actividad tras los que el asistente olvida el contexto de la conversacion (30) y dias que se guarda el historial cifrado (365). |
| `PUBLIC_SEARCH_ENABLED` | No | Ofrece al asistente la busqueda en fuentes juridicas publicas (false). Las consultas salen a Brave Search: requiere visto bueno legal (Ley 19.628 / 21.719). Sin clave el arranque falla. |
| `PUBLIC_SEARCH_API_KEY` | Si se activa | Clave de Brave Search API. Secreto: solo en el gestor de secretos, nunca en el repositorio ni en logs. |
| `PUBLIC_SEARCH_DOMAINS` | No | Dominios permitidos, como lista JSON (`["bcn.cl","pjud.cl"]`). Por defecto BCN/LeyChile, Poder Judicial, Tribunal Constitucional, Contraloria y Diario Oficial; lo que venga de otro dominio se descarta. |
| `STORAGE_DIR` | No | Carpeta de archivos cifrados (por defecto `storage`). Montar un volumen persistente y respaldarlo. |
| `MAX_UPLOAD_BYTES` | No | Tamano maximo de carga (25 MB). |
| `COOKIE_SECURE` | No | `true` en produccion (por defecto `true`). |
| `SESSION_MINUTES` | No | Duracion de la sesion (480). |
| `ALLOW_ORG_SIGNUP` | No | Permite registrar mas organizaciones. Dejar en `false` salvo que se opere como SaaS. |
| `MAX_FAILED_LOGINS` | No | Intentos antes del bloqueo (5). |
| `LOCKOUT_MINUTES` | No | Duracion del bloqueo (15). |
| `APP_URL` | Con SMTP | URL publica del frontend, usada en el enlace de recuperacion. |
| `SMTP_HOST` | No | Activa la recuperacion de contrasena por correo; sin el queda deshabilitada. |
| `SMTP_PORT` | No | 587 (STARTTLS, por defecto) o 465 (TLS directo). Nunca se envia sin cifrar. |
| `SMTP_USER` | No | Usuario SMTP. |
| `SMTP_PASSWORD` | No | Contrasena SMTP; guardarla como secreto. |
| `SMTP_FROM` | No | Remitente. |
| `NOTIFY_EMAIL` | No | Con SMTP configurado, el worker envia a cada usuario un correo con la cantidad de notificaciones sin leer (sin titulos ni datos de expedientes). Cada usuario puede desactivarlo en Mi cuenta. |
| `RESET_TOKEN_MINUTES` | No | Vigencia del enlace de recuperacion (30). |
| `OCR_LANG` | No | Idioma de Tesseract (`spa`). |
| `OCR_MAX_PAGES` | No | Paginas escaneadas que se pasan por OCR en un documento (200); las siguientes quedan informadas en el documento. Evita que un escaneo enorme detenga la cola. |
| `DB_POOL_SIZE` | No | Conexiones permanentes a la base por proceso (10). |
| `DB_MAX_OVERFLOW` | No | Conexiones extra temporales por proceso (20). Con N procesos, el maximo total es N x (pool + overflow): debe quedar bajo `max_connections` de PostgreSQL. |
| `MAX_PROCESSING_ATTEMPTS` | No | Intentos de procesamiento por documento antes de marcarlo `failed` (4). Entre intentos se espera `RETRY_BASE_SECONDS` x 2^n. Un documento fallido puede reintentarse a mano desde su pantalla. Requiere el worker. |
| `RETRY_BASE_SECONDS` | No | Espera base entre reintentos (30 s, luego 60, 120...). |
| `STUCK_MINUTES` | No | Minutos antes de que el worker reprocese un documento atascado (5). |
| `REDIS_URL` | No | Comparte el limite de intentos entre procesos y nodos (`redis://host:6379/0`). Sin ella el limite es local a cada proceso; si Redis falla se usa el local. |
| `TRUSTED_PROXY_HOPS` | Tras proxy | Numero de proxies de confianza delante de la API (0). |
| `METRICS_TOKEN` | No | Habilita `/api/metrics` (Prometheus) con `Authorization: Bearer <token>`; sin el responde 404. |
| `LLM_ENABLED` | No | Activa el asistente con modelo de lenguaje. Lee la seccion de SECURITY.md antes. |
| `LLM_PROVIDER` | No | `anthropic` (por defecto) u `openai_compatible` (Groq, OpenAI u otra API con formato chat/completions). |
| `LLM_API_KEY` | Con LLM | Clave del proveedor; guardarla como secreto. |
| `ANTHROPIC_API_KEY` | No | Alias de `LLM_API_KEY` para el proveedor `anthropic`. |
| `LLM_BASE_URL` | Con `openai_compatible` | URL base, por ejemplo `https://api.groq.com/openai/v1`. |
| `LLM_MODEL` | Con `openai_compatible` | Modelo; debe soportar llamadas a herramientas (probado: `openai/gpt-oss-120b` en Groq). Para `anthropic` el valor por defecto es `claude-sonnet-5-5`. |
| `LLM_EXTRACTION_ENABLED` | No | Ademas de `LLM_ENABLED`, permite que el modelo proponga datos al procesar un documento (partes, cuantia, tipo de resolucion). Envia el texto completo del documento al proveedor; cada propuesta exige una cita textual verificable y la confirma el abogado. |
| `LLM_EXTRACTION_MAX_CHARS` | No | Caracteres del documento enviados al modelo para la extraccion (6000): acota el costo y la cuota por minuto del proveedor; el resto no se analiza. |
| `LLM_EXTRACTION_MAX_WINDOWS` | No | Cuantos trozos de `LLM_EXTRACTION_MAX_CHARS` se envian por documento (1). Subirlo analiza documentos largos completos a cambio de mas datos enviados y mas cuota. |
| `LLM_PSEUDONYMIZE_PII` | No | Reemplaza RUT, correos y celulares por marcadores (`[RUT_1]`) antes de enviar texto al proveedor del LLM y los restituye en la respuesta (true). Desactivarlo envia esos datos al tercero. |
| `LLM_MAX_TOOL_ROUNDS` | No | Maximo de rondas de herramientas por pregunta (20). |
| `LLM_REASONING_EFFORT` | No | Solo `openai_compatible`: `low`, `medium` o `high`. Con valor, no se envia `temperature` (los modelos que razonan, como Gemini 3 o superior, se degradan con temperatura 0). |
| `LLM_MAX_OUTPUT_TOKENS` | No | Tope de tokens de salida del proveedor principal (4096); en Gemini incluye el razonamiento, por eso la oficina usa 16000. El respaldo usa 4096 (Groq gratis cuenta el tope contra su limite por minuto). |
| `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY`, `LLM_FALLBACK_MODEL` | No | Segundo proveedor `openai_compatible` que responde si el principal falla o agota su cuota (asistente y extraccion). Los datos van al respaldo con las mismas reglas que al principal. |

## Operacion

- **Salud:** `GET /api/health`. **Metricas:** `/api/metrics` con token. **Logs:** JSON por linea en la salida estandar, con
  `request_id` (tambien se devuelve en `X-Request-ID`), ruta, estado, duracion e IP; nunca incluyen query strings ni cuerpos.
- **Respaldos:** `BACKUP_PASSPHRASE=... infra/backup/backup.sh` (base de datos y archivos, cifrados con GPG AES256 y
  manifiesto sha256). Verificar periodicamente con `infra/backup/verify-restore.sh`, que restaura en una base temporal y
  compara filas por tabla contra `counts-<marca>.txt`, el conteo tomado al respaldar en la misma instantanea que el volcado
  (asi no marca diferencias por el trabajo hecho despues del respaldo). Programar el respaldo y copiarlo fuera del servidor; el script no lo programa.
- **Programar el respaldo:** el script no se programa solo. Ejemplo con cron (diario 03:00, conserva 30 dias):
  `0 3 * * * cd /opt/orbit && BACKUP_PASSPHRASE="$(cat /etc/orbit/backup.pass)" KEEP_DAYS=30 COMPOSE_FILE=infra/prod/docker-compose.prod.yml FILES_SERVICE=api FILES_DIR=/data/storage infra/backup/backup.sh /var/backups/orbit`.
  En produccion los documentos estan en el volumen del contenedor: sin `FILES_SERVICE` y `FILES_DIR` el respaldo no los incluiria, y sin
  `COMPOSE_FILE` respaldaria la base de desarrollo. `verify-restore.sh` necesita el mismo `COMPOSE_FILE`.
  La purga ocurre solo despues de crear y verificar el respaldo nuevo y solo toca archivos con el patron de respaldos.
  Copiarlo fuera del servidor (por ejemplo `rclone sync /var/backups/orbit remoto:orbit`; no probado aqui) y verificar la restauracion con `verify-restore.sh` periodicamente.
- **Recuperar el sistema:** `BACKUP_PASSPHRASE=... COMPOSE_FILE=... FILES_SERVICE=api FILES_DIR=/data/storage infra/backup/restore.sh
  <dir>/db-<marca>.dump.gpg` detiene API y worker, reemplaza la base `orbit` y los documentos, compara filas contra el conteo del
  respaldo y vuelve a arrancar. Se niega si la base tiene estudios (`FORCE=1` para reemplazarla). Necesita el mismo `FILE_KEY` con que se
  respaldaron los documentos. Probado con PostgreSQL local (2026-12-07), aun no sobre el Compose de produccion. En la oficina:
  `respaldo.ps1 -Restaurar` (ver `infra/office/LEEME.md`).
- **Alertas:** Prometheus envia a Alertmanager (`alertmanager:9093`); completar el receptor de `infra/monitoring/alertmanager.yml` y crear
  `infra/monitoring/alertmanager_smtp_password` (chmod 600) antes del primer arranque. `node-exporter` aporta disco y memoria del servidor
  (alerta con menos de 10 % de disco libre). Los logs de cada contenedor rotan a 5 archivos de 20 MB.
  `promtool check config` y `promtool test rules infra/monitoring/alerts.test.yml` validan la configuracion y simulan cada alerta;
  `amtool check-config` valida Alertmanager.
- **Archivar auditoria:** `PYTHONPATH=. python scripts/archive_audit.py --before AAAA-MM-DD --out /ruta/segura` (con
  `MIGRATION_DATABASE_URL`; acepta `--dry-run`) exporta las filas anteriores al corte a un archivo cifrado con `FILE_KEY`, lo relee
  y solo entonces las borra, dejando `audit.archived` con cantidad y sha256. Exige un corte de al menos 365 dias; el plazo real lo
  decide el estudio. `--restore <archivo>` las devuelve sin duplicar. El archivo pasa a ser la unica copia una vez que los respaldos
  antiguos se purgan: guardarlo fuera del servidor junto con la clave.
- **Actualizar:** `infra/prod/deploy.sh deploy@<servidor>` sube `origin/main` con `git archive`, construye, respalda, migra,
  reinicia y corre `app.preflight`. No toca `.env.prod` ni `alertmanager.yml` del servidor.

## Ensayo en Google Cloud (2026-11-30, servidor ya borrado)

Primera instalacion en un servidor real; se borro despues por costo (~US$158/mes + IVA en Santiago). Los pasos sirven para cualquier VM con Ubuntu 24.04:

1. Proyecto dedicado con facturacion y la API de Compute. VM `e2-standard-4` (4 vCPU, 16 GB) en `southamerica-west1-a` (Santiago),
   Ubuntu 24.04, disco `pd-balanced` de 100 GB (Google lo cifra en reposo), Shielded VM, proteccion contra borrado, IP externa fija y
   `block-project-ssh-keys`. Firewall de la nube: 22, 80 y 443; se borro `default-allow-rdp`.
2. `sudo bash infra/prod/server-setup.sh deploy`: actualizaciones automaticas de seguridad, Docker oficial, ufw, fail2ban, SSH solo con llave.
3. Codigo con `git archive` en `/opt/orbit` (el servidor no tiene acceso al repositorio). Secretos generados en el servidor, nunca
   copiados desde un equipo: `infra/prod/.env.prod` (600), `/etc/orbit/backup.env` (600, root), `infra/monitoring/metrics_token`
   y `alertmanager_smtp_password` (640, grupo 65534: Prometheus y Alertmanager corren como `nobody`).
4. Rol `orbit_app` creado con su contrasena antes de las migraciones (la 0008 le da los permisos), `alembic upgrade head`, `up -d`,
   `app.preflight`: 0 fallos, 0 avisos.
5. Respaldo con `orbit-backup.timer` (necesita `COMPOSE_PROJECT_NAME`, `COMPOSE_FILE` y `COMPOSE_ENV_FILES`, ya en el `.service`)
   y `verify-restore.sh` correcto.

Sin dominio propio se uso `<ip-con-guiones>.sslip.io` (resuelve a la IP; Let's Encrypt emitio el certificado). Al tener el dominio:
registro A a la IP, cambiar `DOMAIN` en `.env.prod` y `docker compose ... up -d caddy api worker`.

## Antes de usarlo con datos reales

Lista minima, no exhaustiva: contrasenas y claves propias, TLS, `COOKIE_SECURE=true`, MFA activo para el abogado,
respaldos probados, volumen de PostgreSQL cifrado (el texto extraido se guarda en claro para buscarlo, ver SECURITY.md),
`ALLOW_ORG_SIGNUP=false`, `LLM_ENABLED=false` salvo decision informada, revision legal del tratamiento
de datos (Ley 19.628 y 21.719, secreto profesional) y una auditoria de seguridad independiente.
