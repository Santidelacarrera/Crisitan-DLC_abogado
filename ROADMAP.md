# Roadmap y estado real (2026-12-07)

**El CI de GitHub vuelve a estar detenido por facturacion:** corrio el 03-dic, pero el 07-dic GitHub no inicio los jobs ("recent
account payments have failed or your spending limit needs to be increased"). Las cifras de abajo salen de ejecuciones locales
equivalentes; `infra/ci-local.ps1` corre lo mismo en un equipo local.

## Pruebas (2026-12-07, entorno limpio, rama de la auditoria)

| Capa | Resultado | Notas |
|---|---|---|
| Backend (pytest) | 349 pasan, 17 omitidas | Incluye 6 nuevas de supresion y 11 del canal WhatsApp. Las omitidas necesitan un servicio externo (LLM real, embeddings, ClamAV, Redis). |
| Frontend unitarias (Vitest 5) | 20 pasan | |
| Frontend E2E (Playwright, Chromium) | 11 de 11 | Nueva: supresion de un cliente con nombre escrito. Incluye el control de desborde a 375 px. |
| Dependencias | `npm audit` (todo, incluso desarrollo): 0; `pip-audit` sobre `constraints.txt`: 0 | Python con versiones exactas desde `backend/constraints.txt`. |

**Nada se probo con documentos reales de clientes ni con escaneos reales:** el OCR, las extracciones y los embeddings se midieron con documentos ficticios o generados.

## Decisiones del titular (2026-12-07)

- La IA externa (Gemini como principal, Groq como respaldo) puede recibir datos de clientes. Sigue con seudonimizacion de RUT, correos y celulares.
- La secretaria tiene todos los permisos del abogado, incluida la gestion de usuarios (confirmado; decidido el 03-dic).
- Retencion: memoria del asistente 365 dias; auditoria en linea al menos 365 dias.
- Copia de respaldo fuera del PC: Google Drive para escritorio.

## Agregado en la auditoria del 2026-12-07

- **Supresion definitiva** (Ley 21.719) de clientes, expedientes y documentos, con nombre escrito como confirmacion, permiso `data:erase` y auditoria sin nombres. Antes no habia forma de borrar un documento subido por error.
- **Restauracion real**: `infra/backup/restore.sh` y `respaldo.ps1 -Restaurar`, con guia para un PC nuevo en `infra/office/LEEME.md`. Probado con PostgreSQL local; falta sobre Docker Desktop.
- El instalador de la oficina avisa si el disco no esta cifrado (la base no lo esta por si sola) y copia cada respaldo a Google Drive.
- **Asistente por WhatsApp, version 1** (solo lectura, solo texto, chats individuales): webhook firmado por Meta, numero vinculado con MFA, mismo asistente y permisos que la web, historial cifrado 365 dias. Sin probar con Meta: requiere cuenta de WhatsApp Business. La voz requiere un equipo con GPU.
- Versiones exactas de Python (`backend/constraints.txt`) para que reinstalar otro dia produzca la misma imagen; Vitest 5.

## Corregido en la revision del 2026-11-26

Encontrado al levantar el Compose de produccion completo en local (ver `docs/DEPLOYMENT.md`, "Ensayo de despliegue"):
- **Ninguna carga de documento habria funcionado en produccion:** el volumen de archivos no era escribible por el usuario de la API.
- **El respaldo diario omitia los documentos** (viven en un volumen Docker) y, sin `COMPOSE_FILE`, respaldaba la base de desarrollo.
- **Las alertas nunca se enviaban** (Prometheus sin Alertmanager; Alertmanager no arrancaba sin su archivo de clave SMTP) y no habia alerta de disco lleno.
- `/api/metrics` quedaba publicado a traves de Caddy; los logs de Docker crecian sin limite; los pools de conexiones podian superar las 100 de PostgreSQL.

Encontrado en la revision de codigo:
- 22 rutas respondian 500 con ids fuera de rango, `limit` negativo o bytes NUL: ahora 422, con una prueba que recorre todas las rutas.
- Cerrar sesion solo borraba la cookie: un token copiado seguia valido 8 horas. Ahora se revoca en el servidor.
- Las audiencias sugeridas desde documentos aparecian un dia antes (medianoche UTC en vez de Chile).
- Un escaneo de cientos de paginas podia detener la cola del worker por horas; una pagina gigante podia agotar la memoria: tope `OCR_MAX_PAGES` y limite de render.
- Nuevo: `MFA_REQUIRED` (activo en produccion) y exportacion de datos de un cliente para solicitudes de acceso y portabilidad (Ley 21.719).
- La ficha de un documento recien subido quedaba en "uploaded" hasta recargar la pagina (el E2E fallaba de forma intermitente por esto): ahora se actualiza mientras se procesa.
- Las paginas del frontend no enviaban cabeceras contra el enmarcado (clickjacking); la API si.
- La calculadora del asistente devolvia "Infinity" como cifra citable (`0**-1`, desbordes).
- La imagen del frontend fijaba la direccion de la API al construir sin recibirla (el comentario decia lo contrario), y sin `.dockerignore` un build desde un equipo de desarrollo copiaba su `node_modules`; la del backend podia incluir el cache de modelos (1 GB) y archivos de prueba.
- Los estados se mostraban como codigos en ingles (`needs_review`, `draft`); en el telefono el menu podia ocultar la seccion activa.
- La CSP de las paginas no limitaba los scripts: ahora lleva un nonce por peticion (`frontend/proxy.ts`), sin `unsafe-inline`.
- `verify-restore.sh` comparaba contra la base en vivo y podia marcar diferencias por el trabajo posterior al respaldo: ahora el respaldo guarda el conteo de filas de la misma instantanea que el volcado.
- Las fechas sin zona horaria se asumian en UTC (una "10:00" de Chile quedaba 3-4 horas corrida): ahora la API las rechaza con 422.
- El correo solo funcionaba con STARTTLS (587): ahora tambien TLS directo (465), nunca sin cifrar.
- La prueba E2E del calendario fallaba los sabados por la tarde (el evento caia en la semana siguiente).
- Nuevo: `scripts/archive_audit.py` (archivado cifrado y verificado de auditoria antigua, con restauracion), secretos desde archivos (`SECRETS_DIR`), `infra/ci-local.ps1`, revision publica de proveedores judiciales y decision documentada sobre el cifrado del texto extraido.

## Nuevo: conciliacion de gastos de notificacion vs. pagos/recuperos HDI (2026-12-07)

Carga de dos `.xlsx`, cruce por siniestro, estados, alertas, KPIs, detalle y exportacion (`docs/CONCILIACION_GASTOS.md`).
Probado solo con planillas ficticias: falta correrlo con los archivos reales y confirmar si todos los conceptos del cheque
deben sumarse contra el gasto de notificacion.

## Estado por fase

| Fase | Estado | Detalle |
|---|---|---|
| 0 Arquitectura e investigacion | Hecha (preliminar) | Borrador de solicitud a la Corporacion Administrativa en `docs/judicial/` (sin enviar). Proveedores terceros revisados en `docs/JUDICIAL_INTEGRATION.md`: varios tienen API, ninguno publica con que autorizacion accede al PJUD. |
| 1 Fundacion | Hecha | Auth, RBAC, auditoria, MFA con codigos de respaldo, recuperacion por correo (solo con SMTP), RLS en PostgreSQL. |
| 2 Legal core | Hecha | Clientes, expedientes (datos, partes, notas privadas, accesos), historial, panel con datos reales. |
| 3 Document intelligence | Hecha, falta validar con datos reales | Carga validada y cifrada, antivirus opcional, texto y OCR con orientacion y calidad medidas, extraccion por reglas y **opcional con LLM verificada por cita**, validacion humana, versiones, reintentos con espera, busqueda hibrida texto + semantica local. |
| 4 Workflow | Hecha | Eventos, tareas, notificaciones (app y correo generico), vistas lista/dia/semana/mes, plazos solo sugeridos. |
| 5 Judicial | Parcial por diseno | Solo importacion manual y comparacion. Sin fuente automatica: requiere autorizacion. |
| 6 ORBIT AI | Hecha con limites | Reglas por defecto; modo LLM opcional probado con Groq y datos ficticios: embeddings mpnet, fragmentos por seccion y fusion por rango, reranker opcional (apagado), seudonimizacion hacia el LLM, verificacion de cifras y citas, deteccion de instrucciones escondidas, memoria por expediente (a pedido, privada, 365 dias), fuentes juridicas publicas (apagada, requiere visto bueno legal) y comparacion de versiones. Ver `docs/AI_RAG.md`. |
| 7 Hardening | Parcial | Verificacion previa, rendimiento medido, metricas y alertas validadas, respaldos cifrados con restauracion verificada, rotacion de claves, archivado de auditoria, secretos por archivo. Respaldo diario programado y copia en Google Drive en la instalacion de oficina; restauracion completa con `restore.sh`. Faltan: auditoria independiente e instalar y probar en el PC real de la oficina. |

## Medidas con numeros (detalle y limites en los documentos enlazados)

- **Rendimiento** (`docs/PERFORMANCE.md`): 4 procesos, 20 usuarios simultaneos: 159-193 peticiones/s, p50 de 41-76 ms y p95 de 120-390 ms (variacion de hasta 2x entre corridas).
- **Asistente con LLM real**: consultas previstas 12/12, formulaciones naturales 3-4/5 (reglas: 1/5), parafrasis 3/4 (solo texto: 0/4).
- **Asistente sin LLM con preguntas libres** (`understand.py`, 20 preguntas de `ROUTING_NATURAL`): 17/20 con el modelo local; 20/20 por palabras comunes (ejemplos escritos viendo el banco: cota optimista).
- **Embeddings locales (mpnet)**: vocabulario del documento 12/12; parafrasis 4/4 en los 3 primeros (3/4 en el primero); una de tres preguntas sin evidencia devuelve un resultado semantico aproximado, marcado como tal.
- **Banco de analisis documental con LLM** (`gpt-oss-20b`): 7/11; 2 fallos son preguntas de aclaracion, 1 de contexto y 1 error real (suma de un anexo presentada como total del contrato).
- **Extraccion con LLM**: 16 de 17 datos esperados y 0 incorrectos tras las defensas, sobre 5 documentos ficticios.
- **OCR**: escaneo limpio ~96 % de confianza; giros de 90/180/270 grados corregidos; una imagen degradada se marca de calidad baja y una ilegible se rechaza.

## Pendiente, por quien lo puede hacer

**Tuyo (datos, cuentas, equipo)**
0. Regularizar la facturacion de GitHub (Settings > Billing and plans) para que el CI vuelva a ejecutarse.
1. Revocar la clave de Groq compartida en el chat y crear otra.
2. Instalar en el PC de la oficina (con cifrado de disco y Google Drive para escritorio) y probar una restauracion.
3. Escaneos reales de prueba (pueden ir anonimizados) para validar el OCR y las extracciones fuera del laboratorio.
4. Probar el asistente y la extraccion con Gemini real (`LLM_LIVE_TEST=1` con la clave en `backend/.env`); hoy solo con transporte simulado. Groq si se probo con la API real.
5. Cuenta SMTP para recuperacion de contrasena y avisos.
6. Revision legal con `docs/legal/` y una auditoria de seguridad independiente; enviar la solicitud a la Corporacion Administrativa.
7. Para el asistente por WhatsApp: cuenta de WhatsApp Business Platform (Meta) y la prueba de grupo de `docs/ASISTENTE_WHATSAPP_VOZ.md`.

**Tecnico que requiere cuentas o datos que no hay**
8. Probar el proveedor Anthropic real y la API real de Brave (solo con transporte simulado): requieren sus claves.
9. Medir reranker y modelos mayores con documentos reales; repetir la prueba de carga en el PC de la oficina.
10. Gestor de secretos con rotacion (KMS, Vault): hoy los secretos vienen de archivos protegidos, sin rotacion automatica.
