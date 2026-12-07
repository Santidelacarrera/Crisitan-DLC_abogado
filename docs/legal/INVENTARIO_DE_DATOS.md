# Inventario de datos tratados por ORBIT LEGAL

Documento de trabajo para que un abogado o delegado de proteccion de datos revise el cumplimiento (Ley 19.628, Ley 21.719, secreto profesional).
Describe lo que el sistema hace; **no es una opinion juridica ni garantiza cumplimiento**. Las columnas "Base de licitud" y "Retencion" son hipotesis a validar por el responsable.

## Roles

| Rol | Quien |
|---|---|
| Responsable del tratamiento | El estudio o abogado que opera la instalacion (a confirmar). |
| Encargados / terceros | Proveedor de hosting, proveedor SMTP (si se activa), proveedor del modelo de lenguaje (si se activa), servicios de respaldo fuera del servidor. |
| Titulares de los datos | Clientes, contrapartes, terceros mencionados en documentos judiciales, usuarios del sistema. |

## Datos por categoria

| Categoria | Donde se guarda | Origen | Quien accede | Observaciones |
|---|---|---|---|---|
| Identificacion de clientes y contrapartes (nombre, RUT, contacto) | `clients`, `counterparties`, `case_parties` | Ingreso manual | Roles con `clients:read`; expedientes restringidos solo a autorizados | El RUT se valida y normaliza. |
| Datos de usuarios (correo, nombre, hash de contrasena, MFA) | `users`, `mfa_backup_codes` | Alta por el administrador | Administrador (sin ver secretos) | Contrasena con Argon2id; secreto MFA cifrado; codigos de respaldo con HMAC. |
| Expedientes, estados, notas privadas | `legal_cases`, `case_movements`, `private_notes` | Ingreso manual y documentos | Segun permisos; notas privadas solo su autor | El estado estrategico es interno y reservado al abogado. |
| Documentos judiciales y de clientes (pueden incluir datos sensibles) | Archivos cifrados (Fernet) + `documents`, `document_chunks` (texto extraido en claro en la base) | Carga por la secretaria o el abogado | Segun permisos y por expediente | El texto indexado esta **sin cifrar en la base de datos** para poder buscarlo. |
| Datos extraidos de documentos | `document_extractions` | Reglas, OCR o LLM | Revision humana obligatoria | Cada dato guarda pagina y fragmento de origen. |
| Informacion de fuentes judiciales | `judicial_*` | Ingreso manual del abogado | `judicial:query` (abogado) | Se marca como manual, no oficial. |
| Agenda y tareas | `calendar_events`, `tasks`, `notifications` | Ingreso manual y sugerencias | Segun permisos y expediente | Los plazos no se calculan automaticamente. |
| Registro de actividad | `audit_logs` | Automatico | `audit:read` | Incluye IP, accion y entidad; no guarda contenido de documentos. |
| Registros tecnicos | Logs JSON | Automatico | Operador | Sin query strings ni cuerpos; incluyen IP. |

Categorias especiales: los documentos de causas de familia, penales o laborales pueden contener datos sensibles o de menores. El sistema no los distingue ni los clasifica.

## Transferencias a terceros (solo si se activan)

| Funcion | Que sale | A quien | Como desactivarla |
|---|---|---|---|
| Asistente con LLM (`LLM_ENABLED`) | La pregunta del usuario y los resultados de las herramientas (fragmentos de documentos, cronologias, cifras) | Proveedor configurado (probado con Groq, EE. UU.) | `LLM_ENABLED=false` |
| Extraccion con LLM (`LLM_EXTRACTION_ENABLED`) | El texto completo del documento procesado | Mismo proveedor | `LLM_EXTRACTION_ENABLED=false` |
| Correo (`SMTP_HOST`) | Enlaces de recuperacion y conteo de notificaciones (sin datos de expedientes) | Proveedor SMTP | Quitar `SMTP_HOST` |
| Respaldos fuera del servidor | Base de datos y archivos, cifrados con GPG | Almacenamiento elegido por el operador | No configurar la copia externa |

Por defecto ninguna esta activa y el sistema funciona sin enviar datos fuera del servidor.

## Medidas tecnicas existentes (resumen)

Cifrado de archivos y secretos en reposo, TLS en el proxy (a configurar), aislamiento por organizacion en aplicacion y en la base de datos (RLS), permisos por rol y por expediente,
MFA, bloqueo por intentos, auditoria, respaldos cifrados con restauracion verificada, antivirus opcional, rotacion de claves. Detalle y limites en `docs/SECURITY.md`.

## Preguntas abiertas para la revision legal

1. ¿Quien es el responsable y quien el encargado si el estudio contrata hosting o un tercero opera el sistema?
2. ¿Basta el mandato con el cliente como base de licitud para procesar sus documentos con herramientas de IA, o se requiere consentimiento especifico?
3. ¿Se pueden enviar datos de clientes a un proveedor de IA fuera de Chile? ¿Con que contrato y garantias (Ley 21.719, transferencias internacionales)?
   Decision del titular (2026-12-07): se aprueba enviar datos de clientes a la IA externa (Gemini principal, Groq respaldo), con la
   seudonimizacion de RUT, correos y celulares que ya aplica el sistema. Quedan por documentar el contrato y las garantias.
4. Plazos de retencion y eliminacion: memoria del asistente 365 dias con borrado automatico (decision del titular, 2026-12-07); la
   auditoria se conserva en linea al menos 365 dias y despues puede archivarse cifrada a mano (`scripts/archive_audit.py`). Expedientes y documentos no
   caducan solos: se archivan o se suprimen a pedido.
5. Derechos de acceso, rectificacion, supresion y portabilidad: acceso y portabilidad con `GET /clients/{id}/export` (boton "Exportar datos",
   solo abogado, auditado): datos del cliente, expedientes, partes, movimientos, eventos, tareas, documentos y extracciones en JSON; excluye
   notas privadas, memoria del asistente y auditoria. Rectificacion: edicion normal. **Supresion:** `POST /clients/{id}/erase`, `/cases/{id}/erase` y
   `/documents/{id}/erase` (permiso `data:erase`, abogado y secretaria) borran definitivamente filas, texto, embeddings, versiones y
   archivos cifrados; exigen escribir el nombre de lo que se borra. La auditoria conserva solo ids y conteos, sin nombres. Los
   respaldos cifrados mantienen los datos hasta que caducan (30 dias). La retroalimentacion del asistente (`assistant_feedback`) no
   esta vinculada a un expediente y no se suprime con el. Antes de suprimir, el abogado debe evaluar si alguna obligacion de
   conservacion o el secreto profesional lo impiden: el sistema no lo decide.
6. Datos de menores y causas reservadas: ¿requieren controles adicionales?
7. Registro de actividades de tratamiento y evaluacion de impacto: este inventario es un punto de partida, no los sustituye.
8. Notificacion de incidentes: no existe un procedimiento escrito (ver `RIESGOS.md`).
