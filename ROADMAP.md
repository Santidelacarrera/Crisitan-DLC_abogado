# Roadmap y estado real (2026-12-01)

**El CI de GitHub no se esta ejecutando:** desde el 18-nov (sigue igual el 01-dic) GitHub no inicia los jobs por un problema de facturacion de la cuenta
(pago fallido o limite de gasto). Mientras tanto, `powershell -File infra/ci-local.ps1 -Container` corre lo mismo en el equipo local;
las cifras de abajo salen de esas ejecuciones locales. Al revisarlo aparecio que el job de frontend nunca podia pasar (`npm test` no
existia): corregido.

## Pruebas (2026-12-01, locales, sobre `main` en dde9378)

| Capa | Resultado | Notas |
|---|---|---|
| Backend (pytest) | 327 pasan, 21 omitidas | Las omitidas necesitan algo externo y se corrieron aparte, abajo. La clave del LLM (`LLM_LIVE_TEST=1`) es la unica que consume cuota. |
| Servicios reales | Redis 4/4; embeddings mpnet 13/13 y reranker 2/2; contenedor con Tesseract 5.5 y ClamAV real 37/37 (OCR, antivirus, documentos, versiones) | Ejecutadas por separado: comparten la base `orbit_test` y no pueden correr a la vez. |
| Frontend unitarias (Vitest) | 20 pasan | API (sesion vencida, MFA exigido), ingreso con MFA, rangos del calendario, formulario de expediente. |
| Frontend E2E (Playwright + Chrome) | 10 de 10 | Cabeceras (anti-enmarcado y CSP con nonce, sin violaciones), ingreso, exportacion de datos de un cliente, redireccion por MFA exigido, flujo completo del abogado, calendario, MFA con codigos de respaldo, restricciones de la secretaria, tablet y sin desborde a 375 px. Corre contra el build de produccion. |
| Dependencias | `npm audit --omit=dev`: 0; `pip-audit`: 0 | Next 16.4.6 cerro el `postcss` anidado de Next 15. |

**Nada se probo con documentos reales de clientes ni con escaneos reales:** el OCR, las extracciones y los embeddings se midieron con documentos ficticios o generados.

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
| 7 Hardening | Parcial | Verificacion previa, rendimiento medido, metricas y alertas validadas, respaldos cifrados con restauracion verificada, rotacion de claves, archivado de auditoria, secretos por archivo. Faltan: auditoria independiente, desplegar y probar en un servidor real, programar respaldos y copias externas. |

## Medidas con numeros (detalle y limites en los documentos enlazados)

- **Rendimiento** (`docs/PERFORMANCE.md`): 4 procesos, 20 usuarios simultaneos: 159-193 peticiones/s, p50 de 41-76 ms y p95 de 120-390 ms (variacion de hasta 2x entre corridas).
- **Asistente con LLM real**: consultas previstas 12/12, formulaciones naturales 3-4/5 (reglas: 1/5), parafrasis 3/4 (solo texto: 0/4).
- **Asistente sin LLM con preguntas libres** (`understand.py`, 20 preguntas de `ROUTING_NATURAL`): 17/20 con el modelo local; 20/20 por palabras comunes (ejemplos escritos viendo el banco: cota optimista).
- **Embeddings locales (mpnet)**: vocabulario del documento 12/12; parafrasis 4/4 en los 3 primeros (3/4 en el primero); una de tres preguntas sin evidencia devuelve un resultado semantico aproximado, marcado como tal.
- **Banco de analisis documental con LLM** (`gpt-oss-20b`): 7/11; 2 fallos son preguntas de aclaracion, 1 de contexto y 1 error real (suma de un anexo presentada como total del contrato).
- **Extraccion con LLM**: 16 de 17 datos esperados y 0 incorrectos tras las defensas, sobre 5 documentos ficticios.
- **OCR**: escaneo limpio ~96 % de confianza; giros de 90/180/270 grados corregidos; una imagen degradada se marca de calidad baja y una ilegible se rechaza.

## Pendiente, por quien lo puede hacer

**Tuyo (datos, decisiones, cuentas)**
1. Regularizar la facturacion de GitHub para que el CI vuelva a ejecutarse.
2. Escaneos reales de prueba (pueden ir anonimizados) para validar el OCR y las extracciones fuera del laboratorio.
3. Probar el asistente y la extraccion con Gemini real (`gemini-4-hydrogen` por la API compatible con OpenAI): hoy solo esta probado con transporte simulado; Groq si se probo con la API real. Para medirlo: `LLM_LIVE_TEST=1` con `LLM_BASE_URL`/`LLM_MODEL` de Gemini en `backend/.env`.
3b. Decidir, con asesoria legal, si el modo LLM, la extraccion con LLM y la busqueda en fuentes publicas pueden usarse con datos de clientes; el plazo de retencion de la memoria del asistente y de la auditoria; y como atender solicitudes de supresion de datos (el acceso y la portabilidad ya existen). Hoy el LLM y la busqueda publica estan apagados.
4. Revocar la clave de Groq compartida en el chat y crear otra.
5. Enviar (tras revisarla) la solicitud a la Corporacion Administrativa; si se considera un proveedor tercero, enviarle las preguntas de `docs/JUDICIAL_INTEGRATION.md`.
6. Revision legal con `docs/legal/` y una auditoria de seguridad independiente.

**Del operador del servidor**
7. Desplegar con `infra/prod/` sobre un volumen cifrado, correr `python -m app.preflight`, programar el respaldo (`infra/backup/`), copiarlo fuera del servidor y conectar un Alertmanager.
8. Repetir la prueba de carga en ese servidor (la actual es de un portatil con el generador en la misma maquina).

**Tecnico que requiere cuentas o datos que no hay**
9. Probar el proveedor Anthropic real y la API real de Brave (solo con transporte simulado).
10. Medir reranker y modelos mayores con documentos reales; revision en un telefono real (la emulada a 375 px ya se hizo).
11. Gestor de secretos con rotacion y registro de accesos (KMS, Vault); hoy los secretos pueden venir de archivos, sin rotacion automatica.
