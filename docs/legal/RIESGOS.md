# Analisis de riesgos de seguridad y privacidad

Elaborado por quien construyo el sistema, a partir del codigo y las pruebas. No es una auditoria independiente. Sirve para orientar la revision de un tercero.
Probabilidad e impacto son estimaciones cualitativas (B/M/A) para un estudio pequeno con un servidor propio.

| # | Riesgo | Prob. | Impacto | Controles existentes | Riesgo residual / pendiente |
|---|---|---|---|---|---|
| 1 | Acceso no autorizado a cuentas (fuerza bruta, credenciales filtradas) | M | A | Argon2id, bloqueo por intentos, limite por IP (Redis opcional), MFA TOTP con codigos de respaldo y anti-repeticion | El MFA es opcional: no se obliga. Un tercero puede bloquear una cuenta conociendo el correo. |
| 2 | Robo de sesion | B | A | Cookie HttpOnly, CSRF, revocacion al cambiar la contrasena | Cerrar sesion no invalida el token firmado hasta que expire (8 h). |
| 3 | Un usuario ve datos de otra organizacion | B | A | Filtros en aplicacion + RLS en PostgreSQL con rol sin privilegios; pruebas de aislamiento y una que exige RLS en toda tabla nueva | El contexto "sistema" (login, worker) ve todo: es codigo a mantener acotado. Un administrador de la base ve todo. |
| 4 | La secretaria accede a lo reservado al abogado | M | M | Permisos por rol y por expediente restringido; notas privadas por autor | Los permisos son los de dos roles predefinidos; no hay editor de roles. |
| 5 | Filtracion del servidor o de un respaldo | B | A | Archivos y secretos MFA cifrados; respaldos cifrados con GPG | **El texto extraido de los documentos esta en claro en la base de datos**; quien obtenga un volcado de la base lee el contenido de los documentos. |
| 6 | Perdida de datos | M | A | Respaldos con restauracion verificada, retencion | Hay que programar el respaldo y copiarlo fuera del servidor (lo hace el operador). La clave `FILE_KEY` debe guardarse aparte: sin ella los archivos respaldados no se leen. |
| 7 | Carga de archivos maliciosos | M | M | Validacion por contenido, limite de tamano, antivirus opcional (ClamAV, falla cerrado), descarga como adjunto | Sin ClamAV configurado no hay escaneo. DOCX con defusedxml; PDFs se procesan con PyMuPDF (superficie de ataque de un parser). |
| 8 | Datos enviados a un proveedor de IA | M | A | Desactivado por defecto; interruptores separados para asistente y extraccion; herramientas de solo lectura con permisos del usuario | Con LLM activo salen datos de clientes. Contrato, ubicacion y retencion del proveedor no evaluados. Inyeccion de instrucciones en documentos mitigada, no eliminada. |
| 9 | Respuesta incorrecta del asistente o de la extraccion (alucinacion o instruccion escondida en un documento) | M | A | Respuestas con fuentes; extracciones como propuestas con cita verificable y confirmacion humana; el asistente no escribe datos ni calcula plazos | Un abogado puede confiar en exceso. Los plazos y fechas siempre deben verificarse. |
| 10 | Error en un plazo procesal | M | A | Los plazos no se calculan; lo sugerido requiere confirmacion del abogado | No hay alertas de plazos proximos por correo con contenido (solo conteo). |
| 11 | Uso de credenciales judiciales del abogado | B | A | No se almacenan; la integracion es de solo lectura y manual | Si se automatizara una fuente, repetir este analisis. |
| 12 | Configuracion insegura en produccion | A | A | `python -m app.preflight` rechaza claves y contrasenas de ejemplo, cookies inseguras, rol con privilegios | Es una verificacion manual: no impide arrancar. |
| 13 | Dependencias vulnerables (supply chain) | M | M | Versiones fijadas en el frontend; imagenes oficiales | No hay escaneo automatico de vulnerabilidades ni SBOM. El modelo de embeddings (opcional) se descarga de internet la primera vez (HuggingFace/Qdrant via fastembed) sin verificacion de integridad propia: fijar la version y copiarlo a un volumen propio en produccion. |
| 14 | Indisponibilidad | M | M | Reintentos, metricas y alertas, restauracion probada | Un solo servidor sin alta disponibilidad. |
| 15 | Incidente sin respuesta definida | M | A | Auditoria y logs con `request_id` | **No existe un procedimiento de respuesta a incidentes ni de notificacion a afectados y a la autoridad.** |

## Pruebas de seguridad que hacen cumplir controles

Aislamiento entre organizaciones (API y base de datos), permisos por rol, CSRF, bloqueo y limite de intentos, MFA y codigos de respaldo, revocacion de sesiones,
rotacion de claves, cifrado de archivos, antivirus, validacion de archivos, ausencia de datos en logs, lista cerrada de endpoints publicos, RLS obligatorio en toda tabla.

## Que no cubre este analisis

Pruebas de penetracion, revision de la configuracion del servidor y de la red, seguridad fisica, ingenieria social, cumplimiento contractual con proveedores.
