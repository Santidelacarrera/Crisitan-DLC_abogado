# Asistente por WhatsApp y voz: especificacion de partida

Estado: PROPUESTO, sin implementar. Requiere revision de arquitectura y seguridad antes de codificar (ver seccion 9).
Fecha: 2026-12-03. Relacionado: `docs/SECURITY.md`, `docs/legal/INVENTARIO_DE_DATOS.md`, `docs/legal/RIESGOS.md`, `backend/app/modules/identity/permissions.py`, `backend/app/modules/assistant/`.

## 1. Objetivo

El abogado titular y la secretaria consultan y operan ORBIT LEGAL desde WhatsApp, con texto o audio, en un chat individual o en un grupo de oficina con el asistente. El asistente busca en expedientes, documentos y notas dentro de los permisos de cada persona, responde citando la fuente y, si la accion lo requiere, pide confirmacion antes de escribir.

Ejemplo de consulta: "que causas tengo en Las Condes con el nombre de Juan Perez y cual es la ultima resolucion". El asistente filtra por comuna y nombre, identifica el expediente, lee el documento y responde indicando documento y pagina.

## 2. Canal WhatsApp

**Recomendacion: WhatsApp Business Platform (Cloud API oficial de Meta).** Evolution API y otras pasarelas no oficiales quedan descartadas para datos de clientes: riesgo de bloqueo del numero y sin garantia contractual sobre donde pasan los mensajes.

Puntos a verificar antes de comprometer diseno (no confirmados aqui):

- **Grupos.** La Cloud API oficial no permite, en general, que un bot se una a un grupo ordinario de WhatsApp como un miembro mas. Confirmar en la documentacion vigente de Meta si existe una modalidad de grupos disponible para cuentas Business. Si no existe, alternativas: (a) un grupo donde el asistente recibe mensajes solo si se le menciona por un numero intermedio autorizado, o (b) el grupo se reemplaza por un chat individual de cada persona con el asistente mas una lista de difusion. Esta decision cambia el diseno de la seccion 4.
- **Numero propio.** Usar un numero exclusivo para el asistente, no el personal de nadie.
- **Plantillas.** Mensajes iniciados por el sistema (avisos de plazo, recordatorios) requieren plantillas aprobadas por Meta. Los plazos procesales nunca se confirman automaticamente (regla 9 de CLAUDE.md).

## 3. Riesgo de confidencialidad de WhatsApp (decision del titular)

WhatsApp cifra de extremo a extremo entre el telefono y el servidor de la plataforma, pero el asistente es un destinatario mas: el contenido llega en claro a ORBIT LEGAL. Ademas, en un grupo **toda respuesta del asistente la lee todo miembro del grupo**.

Consecuencias:

- Un grupo de oficina solo puede recibir respuestas que los dos miembros tengan permiso de ver. Hoy la secretaria tiene `cases:read` pero no `private_notes:write` ni aprobacion; si el grupo recibe una nota privada del abogado, la secretaria la ve.
- Recomendacion: **respuestas con datos de expedientes o clientes solo en chat individual**. El grupo sirve para coordinacion (agenda, avisos generales sin nombres ni RUT) y para pedir al asistente algo que no revele datos sensibles.
- Politica escrita para el estudio: no enviar RUT, rol, RIT ni datos de clientes en el chat por voz ni texto salvo en el chat individual.

## 4. Identidad y permisos por canal

- Cada numero de WhatsApp se vincula a un usuario concreto de la organizacion mediante una lista blanca creada por el abogado titular. Un numero no vinculado no recibe respuestas, ni siquiera un "no autorizado" con datos.
- El numero no es un factor de autenticacion fuerte por si solo. Para consultas sensibles o acciones de escritura, el asistente envia un enlace a la plataforma o pide confirmacion con MFA TOTP (ya existe en el sistema).
- Sesion del canal: expira por inactividad. Revocar un usuario corta el canal al instante.
- Todo mensaje entrante y saliente se registra en auditoria (regla 6). Los audios se guardan solo el tiempo necesario para transcribir.

### Permisos propuestos (a confirmar)

Hoy existen en `permissions.py`:

| Permiso | Abogado | Secretaria actual |
|---|---|---|
| clients:read / write / export | si | read, write (no export) |
| cases:read / write / approve | si | read, write (no approve) |
| documents:upload / approve | si | upload (no approve) |
| calendar:write | si | si |
| private_notes:write | si | no |
| judicial:query, audit:read, users:manage, integrations:manage | si | no |

Lo que pidio el titular y **no existe aun** en el sistema:

- `documents:delete` y `cases:delete`: la secretaria debe poder eliminar archivos. Hoy no hay ningun permiso de borrado. Propuesta: crear `documents:delete` solo para la secretaria y el abogado, con borrado logico (papelera recuperable) y registro en auditoria. Borrado definitivo solo para el abogado.
- `private_notes:read`: el abogado debe leer notas privadas de todos los casos. Hoy solo hay escritura.
- Permiso de cases:approve para la secretaria: el titular dice "casi los mismos poderes"; hay que decidir cuales de los permisos de aprobacion y notas privadas quedan fuera. Propuesta de partida: secretaria sin notas privadas ni aprobacion; con todo lo demas.

**Decision pendiente:** confirmar la lista exacta de permisos de la secretaria antes de tocar `SECRETARY_PERMISSIONS`.

## 5. Asistente que consulta, analiza y decide

- Herramientas tipadas y de solo lectura por defecto (`backend/app/modules/assistant/tools.py`). Ninguna herramienta acepta SQL libre generado por el modelo (regla 4).
- Busqueda estructurada: comuna, partes, materia, fechas. Para "casos en Las Condes" la comuna debe ser un campo estructurado del tribunal o del expediente. Si hoy no existe, es el primer cambio de datos a hacer; no se debe depender de que el LLM interprete texto libre.
- Todo resultado se filtra por organizacion y por acceso al expediente antes de recuperarlo, no despues (regla 5).
- Respuesta en tres bloques, como ya define el ADR de agente de conocimiento: **documentos internos** (con documento, pagina y fragmento), **fuentes publicas** (si estan activadas) y **analisis** (deduccion del asistente, marcada como tal).
- Acciones que escriben (crear caso, subir archivo, modificar, eliminar): el asistente muestra un resumen de la accion y espera un "si" explicito. Nunca ejecuta actuaciones judiciales ni confirma plazos.
- Si no encuentra informacion, lo dice. No completa datos inventados.

## 6. Voz (espanol chileno, habla rapida)

Requisitos de precision: "cachai", "po", "wena", palabras cortadas o comidas, cambios de tema en una misma nota de voz, nombres propios, RUT, rol y RIT dictados en numeros.

Pipeline propuesto:

1. Audio de WhatsApp (ogg/opus) -> normalizacion a wav mono 16 kHz.
2. Transcripcion con un motor que soporte espanol chileno. Candidatos a comparar con audios reales del estudio: Whisper (`large-v3`) local en el servidor, que mantiene los audios dentro del sistema; un servicio en la nube con region controlada. **Preferencia por modelo local** si el rendimiento es aceptable, por confidencialidad.
3. Post-correccion con glosario juridico: tribunales, tipos de causa, nombres de comunas, formato de RUT y rol. Sin enviar el audio a un LLM externo.
4. Si la transcripcion tiene baja confianza en un nombre, RUT o numero de rol, el asistente lo repite y pide confirmacion antes de buscar o escribir.

Medicion obligatoria antes de confiar en el sistema: reunir 30 a 50 audios reales de la oficina (con permiso y sin usar datos reales en repositorio; el benchmark se guarda fuera del repo) y medir error de palabras por tipo de dato (nombres, RUT, roles). Sin esa medicion no se puede afirmar que "entiende todo".

## 7. Nube y cifrado

Lo que ya existe (`docs/SECURITY.md`): archivos con Fernet en reposo, secretos MFA cifrados, respaldos cifrados con GPG, rotacion de claves.

Lo que falta o debe decidirse:

- **Texto extraido en claro.** `document_chunks` guarda el texto en la base sin cifrar para poder buscarlo (`docs/legal/RIESGOS.md`, riesgo 5). Con el asistente por WhatsApp el riesgo crece: el texto llega a mas canales. Decidir si se cifra con clave de aplicacion (buscable solo por indice derivado) o si se mantiene el cifrado del volumen de base como unica capa.
- **Audios y transcripciones.** Cifrados en almacenamiento, con borrado automatico tras la transcripcion (los audios) y con retencion definida (las transcripciones).
- **Proveedor de nube.** Region en Chile o en la mas cercana posible; contrato con encargado de tratamiento; BYOK o clave gestionada fuera del proveedor. Las claves (WhatsApp, STT, LLM) van al gestor de secretos, nunca al repo ni a los logs.
- **TLS** en el proxy para el webhook de WhatsApp, con verificacion de firma de Meta en cada peticion.
- **Ley 21.719** de proteccion de datos personales: la vigencia de sus obligaciones principales es desde el 1 de diciembre de 2026, segun lo que se ha publicado; verificar con asesoria legal antes de operar. Esto afecta a finalidad, retencion, derechos de los titulares y encargados.

## 8. LLM y datos de clientes

La decision legal sobre enviar datos de clientes a un LLM externo sigue pendiente (ver `ORBIT LEGAL/00_Estado_Fases.md` en el vault). Hasta resolverla:

- Pseudonimizar antes de cualquier llamada externa (nombres, RUT, roles reemplazados por identificadores).
- O usar un modelo local para la parte que procesa texto de expedientes.

## 9. Fases de trabajo propuestas

1. **Decisiones del titular** (seccion 10).
2. **Arquitectura y seguridad** (Opus): contrato del canal, modelo de permisos nuevos, cifrado de `document_chunks`, política de grupo.
3. **Permisos y datos**: `documents:delete`, `private_notes:read`, campo comuna estructurado. Migraciones con RLS y pruebas.
4. **Canal WhatsApp** con lista blanca, webhook firmado, auditoria. Sin voz todavia.
5. **Voz**: pipeline de transcripcion y medicion con audios reales.
6. **Acciones de escritura** con confirmacion.
7. **Validacion**: pruebas de permisos (un numero de secretaria nunca recibe datos de notas privadas), prueba de grupo, medicion de voz, revision legal.

Cada fase cierra con verificacion real. No marcar nada como terminado si solo existe la interfaz o una simulacion (regla 8 y 11).

## 10. Decisiones pendientes del titular

1. ¿Existe grupo WhatsApp o se usa chat individual mas lista? (depende de lo que permita Meta; ver seccion 2).
2. ¿Que puede borrar la secretaria exactamente, y con borrado logico o definitivo?
3. ¿Que permisos de aprobacion y notas privadas quedan fuera para la secretaria?
4. ¿Se aceptan respuestas con datos de clientes en el grupo, o solo en chat individual?
5. ¿Motor de voz: modelo local (mas privado, requiere servidor con GPU o CPU potente) o servicio en nube?
6. ¿Se autoriza enviar datos pseudonimizados a un LLM externo?
7. Proveedor de nube y region.
