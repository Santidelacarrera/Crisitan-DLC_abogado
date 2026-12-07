# Asistente por WhatsApp y voz: especificacion

Estado (2026-12-07): **version 1 implementada, sin probar con Meta.** Chats individuales (Plan B), solo texto, solo lectura, con el
mismo asistente, permisos y RLS que la web; numero vinculado con MFA; webhook con firma de Meta; historial cifrado 365 dias;
auditoria de cada consulta. Falta: la prueba con un numero real de Meta (seccion 2), el grupo (Plan A), la voz (seccion 6, necesita
un equipo con GPU) y el cifrado por organizacion (seccion 9.2; hoy se usa `FILE_KEY`). Configuracion en `infra/office/LEEME.md`.
Version: 3 (2026-12-03). Reemplaza las versiones 1 y 2.
Relacionado: `docs/SECURITY.md`, `docs/legal/INVENTARIO_DE_DATOS.md`, `docs/legal/RIESGOS.md`, `backend/app/modules/identity/permissions.py`, `backend/app/modules/assistant/` (memoria episodica, seudonimizacion, deteccion de inyeccion), `backend/evals/`, `backend/app/core/config.py` (`ASSISTANT_EPISODE_RETENTION_DAYS`).

## 0. Decisiones ya tomadas por el titular

- Canal: WhatsApp por **grupo** (abogado + secretaria + asistente). Pendiente comprobar con Meta que es posible (seccion 2).
- Permisos: **la secretaria tiene exactamente los mismos permisos que el abogado.** Razon: trabajan juntos hace mas de 20 anos.
- Borrado: definido en el glosario (seccion 11) y en la seccion 4. Pendiente confirmar.
- Voz: **local**, con Whisper large-v3 en un servicio propio.
- Razonamiento: LLM en la nube (Gemini, Grok u otro), con seudonimizacion y datos minimizados.
- Memoria: el asistente guarda el historial de cada chat y construye memoria de los casos.
- Cumplimiento: cumplir lo mas posible con la ley de proteccion de datos (Ley 21.719), sin prometer un cifrado total que el sistema no puede dar.

## 1. Objetivo y version 1

El abogado y la secretaria consultan ORBIT LEGAL desde un grupo de WhatsApp, con texto o audio. El asistente busca en expedientes, documentos y notas, responde citando la fuente y, si hay varias coincidencias, pregunta cual es la correcta.

> Abogado: que causas tengo con el nombre de Santiago de la Carrera
> Asistente: Encontre 2 expedientes con ese nombre: (1) Lo Barnechea, rol X-123-2025; (2) Las Condes, rol Y-456-2024. Cual quieres revisar?
> Abogado: el de Las Condes
> Asistente: En Las Condes, la ultima resolucion es ... [documento, pagina, fragmento]. Analisis (deduccion, no confirmado): ...

**La version 1 es solo lectura por WhatsApp.** Crear casos, subir archivos, editar o borrar se hacen en la plataforma web. Un audio mal entendido no puede modificar un expediente.

## 2. Canal WhatsApp y grupo

**Canal: WhatsApp Business Platform (Cloud API oficial de Meta).** Las pasarelas no oficiales (por ejemplo Evolution API) quedan descartadas: riesgo de bloqueo y sin garantias sobre el tratamiento de los mensajes.

**Grupo (Plan A, preferido).** Lo encontrado en la documentacion publica del 2026-12-03:

- Meta documenta una Groups API: la cuenta de negocio puede crear grupos, enviar mensajes al grupo y recibir eventos por webhook. Limite: 8 participantes por grupo y una sola cuenta de Cloud API por grupo.
- Fuentes de terceros dicen que un bot no puede unirse a un grupo que ya existe. No lo confirme en la documentacion oficial.

**Prueba obligatoria antes de construir:** numero de prueba, grupo con tres miembros, mensajes de texto y de audio, y medir si el asistente recibe las preguntas de ambos. Si no es posible, **Plan B**: un chat individual de cada uno con el asistente, con los mismos permisos. No se pierde capacidad; se pierde el contexto compartido en pantalla.

**Consecuencia de seguridad:** todo lo que responde el asistente lo ve todo el grupo. Como ambos tienen los mismos permisos, es coherente. Pero agregar a alguien al grupo equivale a darle acceso a todo lo consultable. Solo el abogado puede agregar o quitar miembros, y eso se audita.

**Mensajes iniciados por el sistema** (recordatorios, avisos de plazo) requieren plantillas aprobadas por Meta. Los plazos procesales nunca se confirman automaticamente (regla 9 de CLAUDE.md).

**Requisito previo del titular:** tener una cuenta de Meta Business verificada y un numero de telefono exclusivo para el asistente. Sin eso no se puede probar el Plan A.

## 3. Conversaciones simultaneas

- **Cola de peticiones** por chat: cada pregunta se procesa en orden de llegada y la respuesta indica para quien es.
- **Estado por persona**: una aclaracion pendiente ("cual de los dos casos?") pertenece a quien la hizo. "El de Las Condes" responde a la aclaracion de esa persona, no a la de la otra.
- **Contexto de sesion**: el asistente recuerda el expediente elegido durante la sesion, con expiracion (por ejemplo 30 minutos sin actividad).
- **Desambiguacion**: si hay varias coincidencias, lista las opciones con comuna, rol y tribunal, y pide elegir. No elige por su cuenta.
- **Mensajes con instrucciones dentro de documentos o de otros mensajes**: se tratan como datos, no como ordenes (el sistema ya tiene deteccion de inyeccion; se mantiene y se prueba con casos reales del tipo).

## 4. Identidad, permisos y borrado

### Identidad

- Cada numero se vincula a un usuario concreto mediante lista blanca. Un numero no vinculado no recibe respuestas.
- El numero no es autenticacion fuerte. Cambiar de numero o de dispositivo exige confirmacion desde la plataforma con MFA TOTP (ya existe).
- Desactivar un usuario corta el canal de inmediato.
- Toda entrada y salida se registra en auditoria. Es obligatorio por la regla 6 de CLAUDE.md, aunque el equipo confie entre si.

### Permisos (decision del titular)

La secretaria tiene los mismos permisos que el abogado. Hoy el codigo no lo permite (`SECRETARY_PERMISSIONS` no incluye aprobacion, notas privadas ni borrado). Al cambiarlo, los permisos nuevos que habria que crear son:

- `documents:delete` y `cases:delete` (borrado logico, seccion 4.2).
- `private_notes:read` (hoy existe solo `private_notes:write`).

Como el titular no quiere que se separen funciones, la proteccion queda en la **auditoria**: cada accion queda registrada con usuario, hora y expediente. Eso permite ver despues quien hizo que, sin restringir el trabajo diario.

### Borrado: que significa cada opcion

- **Borrado logico**: el documento o caso se marca como "eliminado". Deja de aparecer en la plataforma y en el asistente, pero los datos siguen en la base por un plazo. Se puede recuperar desde una papelera. Es el borrado que protege de errores ("le di a eliminar sin querer").
- **Borrado definitivo**: los datos se borran de la base, los archivos del almacenamiento y los respaldos (cuando vencen). No hay vuelta atras.

**Propuesta:** ambos pueden hacer borrado logico. Los elementos en papelera se borran definitivamente de forma automatica a los 30 dias, salvo que el abogado los restaure. El borrado definitivo inmediato solo lo hace el abogado. Todo borrado queda en auditoria.

## 5. Asistente: consulta, analisis y memoria

### 5.1 Consulta

- **Herramientas tipadas y de solo lectura** (`backend/app/modules/assistant/tools.py`). Ninguna herramienta acepta SQL libre generado por el modelo (regla 4).
- **Busqueda estructurada**: comuna, partes (nombre, RUT), materia, tribunal, rol, fechas. Hoy "casos en Las Condes" depende de que la comuna este en un campo estructurado. Verificar; si no existe, es el primer cambio de datos.
- **Filtro de permisos antes de buscar** (regla 5).
- **Respuesta en tres bloques**: documentos internos (documento, pagina, fragmento), fuentes publicas (si se activan) y analisis (deduccion marcada como tal).
- **Sin respuesta inventada**: si no encuentra la informacion, lo dice. Si una cifra o fecha no aparece en un documento, no la completa.
- **Verificacion de citas**: antes de enviar, cada afirmacion factual se contrasta con los fragmentos recuperados. Si una afirmacion no tiene fragmento que la respalde, se quita o se marca como no confirmada.

### 5.2 Memoria del asistente

Lo que pidio el titular: que guarde cada chat y cada mensaje, y que construya memoria fuerte. Lo propongo en **tres capas**, separadas por tipo de dato:

1. **Historial crudo**: cada mensaje (texto y transcripcion, con quien lo envio y cuando). Cifrado, con retencion configurable (propuesta: 365 dias, la misma que ya existe para la memoria episodica). Sirve para auditoria, para que el asistente retome una conversacion y para que el abogado revise lo que se dijo.
2. **Memoria episodica por expediente**: resumenes de lo consultado y de las conclusiones de cada sesion, por usuario y expediente (la tabla `assistant_episodes` ya existe, con RLS, retencion y marca "generado por IA, no confirmado"). Se consulta con la herramienta `recall_previous_work`.
3. **Hechos del expediente**: datos extraidos de documentos (fechas, montos, partes) que aparecen con su fuente. **Nunca se confirman solos**: quedan como propuesta hasta que el abogado los valide, en linea con la regla 2 y el ADR de extracciones.

Reglas de la memoria:

- Lo que dice una persona en el grupo se guarda como "dicho por X", no como hecho. Si alguien escribe algo falso o una instruccion, la memoria no lo convierte en verdad.
- Nada de la memoria entra a un LLM externo sin seudonimizacion (seccion 7).
- Borrar un expediente borra o desvincula sus memorias. Un titular puede pedir la supresion de sus datos (seccion 8).

**Consulta de la memoria**: antes de responder, el asistente busca en las tres capas. Si el resultado viene de memoria, lo indica ("segun la sesion del 2 de diciembre, dicho por ..., no confirmado").

### 5.3 Razonamiento

Se implementa como agente con herramientas y un paso de verificacion:

1. Planificar: que se necesita para responder (buscar expediente, leer documento, comparar).
2. Ejecutar herramientas de solo lectura, con limite de pasos.
3. Verificar: citas presentes, sin contradicciones con la memoria, nada confirmado sin fuente.
4. Responder en tres bloques.

**Como medir que "razona bien":** un banco de preguntas tipo con **datos ficticios** (regla 10), en `backend/evals/`, que cubra: casos con nombres repetidos, preguntas sin respuesta, documentos contradictorios, intentos de inyeccion, y preguntas de un usuario sin permiso. El criterio de aprobacion se fija antes de medir.

## 6. Voz en espanol chileno

### 6.1 Motor

- **Whisper large-v3** en un servicio propio (seccion 9 explica que significa "local" y que se necesita).
- Ajustes: decodificacion con busqueda por haces (beam search), y un **prompt inicial con glosario juridico** (tribunales, tipos de causa, comunas, "cachai", "po", "wena") para orientar al modelo.
- Normalizacion despues: numeros hablados a formato (dos mil veinticinco -> 2025), RUT y rol con formato estandar, y fechas.
- Post-correccion con LLM **restringida a un glosario**: solo puede corregir terminos que estan en el glosario y no reescribe el texto. Se guardan la transcripcion original y la corregida.

### 6.2 Confirmacion

- RUT, rol, RIT, nombres propios y fechas con baja confianza: el asistente los repite y pide confirmacion antes de buscar.
- Cada nota de voz llega con quien la envio (WhatsApp lo identifica), asi que no hace falta separar hablantes salvo que dos personas hablen en un mismo audio.

### 6.3 Medicion

Sin medicion no se sabe si funciona. Plan:

- 30 a 50 audios reales de la oficina, con consentimiento de quien habla, guardados fuera del repositorio.
- Medir el error por tipo de dato (nombres, RUT, rol, palabras comunes) y por calidad de audio (ruido, velocidad).
- Repetir la medicion cada vez que cambie el motor, el glosario o la normalizacion.
- Si el error en RUT o rol supera un umbral que el titular fije, la busqueda por esos datos exige confirmacion siempre.

### 6.4 Lo que no se puede prometer

Ningun sistema entiende todo el habla rapida y cortada. La calidad depende del audio (ruido de calle, dos personas a la vez, micrófono lejano). La promesa realista es: entiende la mayoria, pide confirmacion en lo critico y nunca inventa un dato que no escucho.

**Mejora a futuro:** afinar Whisper con transcripciones corregidas por el equipo, cuando haya suficientes audios. Es un trabajo posterior, con su propia medicion.

## 7. Razonamiento con LLM en la nube y datos

### 7.1 Estado actual del repo

- El asistente ya seudonimiza RUT, correo y celular antes de enviar datos al proveedor (segun las notas del proyecto en el vault).
- La capa LLM esta preparada, pero `LLM_ENABLED` esta apagado en el `.env`, porque envia datos a un tercero. Ese interruptor sigue en manos del titular.
- Modelo configurado en las notas: `openai/gpt-oss-120b`. Confirmar si se sirve desde Groq u otro proveedor.

### 7.2 Recomendacion

- **Proveedor de LLM en la nube con plan de pago y contrato de tratamiento de datos** (DPA): que no use los datos para entrenar y que fije plazo de retencion. Los planes gratuitos no sirven para datos de clientes.
- **Donde se procesan los datos**: el proveedor decide la region. Si sale de Chile, es una transferencia internacional, que la ley regula. Anotar la region de cada proveedor antes de usarlo.
- **Seudonimizacion**: nombres, RUT y roles se reemplazan por identificadores antes de enviar; la respuesta se restituye localmente. Mejorar: tratar tambien direcciones, montos y datos de terceros (contraparte, testigos).
- **Minimizacion**: el modelo recibe solo los fragmentos necesarios, no expedientes completos.
- **Interfaz de proveedor** (ADR 7): cambiar de proveedor, o usar un modelo local para casos sensibles, sin reescribir el asistente.

### 7.3 Gemini, Grok y Groq

- El titular dice que Gemini y Grok ya estan conectados. El repo tiene claves de **Gemini y Groq**, no de Grok (commit `f909bca`). **Groq no es Grok**: Groq aloja modelos; Grok es de xAI. Confirmar cual esta conectado y con que plan.
- Antes de usar cualquiera con datos de clientes: revisar sus condiciones de datos, region y DPA.

### 7.4 Modelo local (alternativa)

Un modelo abierto en un servidor propio no manda datos fuera. Requiere GPU y tiene menos capacidad de razonamiento que los grandes. Se usa para casos muy sensibles si se mide que responde bien con `backend/evals/`.

## 8. Ley de proteccion de datos (Ley 21.719) y lo que implica

### 8.1 Fechas: lo que se sabe y lo que falta

- La ley se publico en diciembre de 2024. Su vigencia estaba prevista para el 1 de diciembre de 2026.
- Segun reportes de noviembre de 2026, una ley posterior (n.o 21.855) aplazo las modificaciones al **15 de octubre de 2027**. No pude leer el texto oficial.
- **Confirmar la fecha vigente en la BCN antes de decidir plazos.** Mientras tanto, cumplir ya lo esencial es mas barato que cambiarlo despues.

### 8.2 Lo que hay que cumplir (principios y obligaciones, a confirmar con el texto)

Principios de tratamiento: licitud, finalidad, proporcionalidad (guardar solo lo necesario), calidad de los datos, seguridad, transparencia y responsabilidad.

Aplicado a este caso:

- **Finalidad y base legal**: justificar por que se tratan datos de clientes (gestion del encargo juridico). Documentarlo.
- **Informacion a clientes**: aviso de privacidad que diga que hay un asistente de IA que procesa sus datos, con que proveedores y donde.
- **Derechos de los titulares**: acceso, rectificacion, supresion, oposicion y portabilidad. Hay que poder responder a una solicitud en un plazo, y el sistema debe permitir borrar o exportar los datos de una persona (incluidas sus memorias y transcripciones).
- **Datos sensibles**: los expedientes pueden incluir datos de salud, infracciones penales u otros que la ley trata con mas cuidado. Identificarlos en el inventario de datos.
- **Retencion**: plazos definidos por tipo de dato (audios, transcripciones, historial, memoria) y borrado automatico al vencer.
- **Encargados y transferencias**: contrato con cada proveedor (Google, Groq/xAI, proveedor de nube). Registrar la region y las transferencias internacionales.
- **Brechas de seguridad**: procedimiento para detectarlas, registrarlas y notificarlas en el plazo que fije la ley. El plazo exacto no se verifico en esta revision; confirmar en el texto.
- **Responsable y registro**: designar a quien responde por el tratamiento, y mantener un registro de actividades de tratamiento. Si la ley exige delegado de proteccion de datos, designarlo. No se verifico en esta revision.
- **Evaluacion de impacto**: para tratamientos de alto riesgo (datos sensibles, IA sobre personas). Recomiendo hacerla igual, antes de operar.

### 8.3 Secreto profesional

Aparte de la ley de datos, el abogado tiene deber de secreto profesional. Antes de enviar informacion de clientes a un proveedor de IA, confirmar con el Colegio de Abogados o con asesoria si se requiere consentimiento del cliente y si el contrato de tratamiento basta. No se verifico en esta revision.

### 8.4 Lo que esta seccion no es

Es un mapa de lo que hay que cumplir, no asesoria legal. Antes de operar con datos reales: revision de un abogado con experiencia en datos personales.

## 9. Cifrado y nube

### 9.1 Lo que hay que entender primero

- **Cifrado en transito**: los datos cifrados mientras viajan (HTTPS/TLS). Obligatorio.
- **Cifrado en reposo**: los datos cifrados mientras estan guardados en disco o base. El disco del servidor se cifra con el proveedor (o con LUKS). Los archivos se cifran a nivel de aplicacion (Fernet, ya existe).
- **Cifrado de extremo a extremo**: solo el emisor y el receptor pueden leer. **No aplica aqui**: el asistente tiene que leer los mensajes para responder, asi que no puede ser extremo a extremo. Lo que si se puede es limitar quien accede a esos datos en el servidor.

### 9.2 Propuesta de cifrado

- **TLS** en todo el recorrido, incluido el webhook de WhatsApp, con verificacion de la firma de Meta.
- **Discos cifrados** en el servidor y en la base.
- **Archivos cifrados a nivel de aplicacion** (Fernet, existente), con clave en gestor de secretos.
- **Historial, transcripciones y memoria cifrados a nivel de aplicacion**, con clave por organizacion (cada estudio tiene su clave). Asi, aunque alguien acceda a la base, no ve el contenido sin la clave del estudio.
- **Texto de documentos (`document_chunks`)**: hoy va en claro para poder buscarlo (`docs/legal/RIESGOS.md`, riesgo 5). Propongo: version 1 con base cifrada en disco y RLS, riesgo aceptado por escrito; version posterior con cifrado a nivel de aplicacion e indice de busqueda derivado (blind index).
- **Claves**: en un gestor de secretos (Google Cloud KMS si el despliegue sigue en Google Cloud, como en el ensayo de `docs/DEPLOYMENT.md`). Rotacion periodica. Las claves nunca van al repositorio, a los logs ni a los prompts.
- **Respaldos**: cifrados (GPG ya existe) y con el mismo plazo de retencion que los datos originales.
- **Logs**: nunca contenido de mensajes, transcripciones ni nombres de clientes. Solo identificadores y metricas.

### 9.3 Region, proveedor y "local" o "nube"

- **Voz local** (lo elegido): el motor corre en un servidor del estudio o uno alquilado que el estudio controla. El audio no sale a un proveedor de transcripcion. Requiere un equipo con GPU (tarjeta grafica NVIDIA con suficiente memoria; Whisper large-v3 necesita varios gigas de VRAM).
- **Nube**: el servicio corre en un datacenter de un proveedor (Google, Amazon, Microsoft, Groq...). Es mas facil de escalar, pero los datos pasan por ese proveedor.
- **Region**: el pais o ciudad donde esta el datacenter. Importa por la ley: si los datos salen de Chile, hay que regularlo.
- **Proveedor**: la empresa que opera el servidor o el modelo.

## 10. Preguntas abiertas y pendientes (lo que necesito del titular)

1. **Meta**: ¿tienen cuenta de Meta Business verificada y un numero de telefono exclusivo para el asistente? Sin eso no puedo probar el grupo (Plan A) ni el canal.
2. **Equipo para voz local**: ¿hay un computador con tarjeta NVIDIA en la oficina o en casa que pueda servir de servidor 24/7? Si no, hay que alquilar una maquina con GPU (en Chile o cerca) y el costo cambia.
3. **"Punto NB"**: dijiste que Gemini y Grok estan conectados al "punto NB". ¿A que te refieres? Necesito saber si es la clave de API, un servicio o un proveedor, y cual esta activo (el repo solo tiene Gemini y Groq).
4. **Region y proveedor de nube** para el servidor de ORBIT LEGAL: ¿sigue siendo Google Cloud? ¿En que region?
5. **Retencion**: propuesta de 365 dias para el historial y la memoria, con borrado automatico. ¿Confirmas?
6. **Borrado**: propuesta de papelera de 30 dias y borrado definitivo automatico despues. ¿Confirmas?
7. **Aceptar el texto en claro** en la base para la version 1 (seccion 9.2), con fecha para cifrarlo a nivel de aplicacion. ¿Lo aceptas?

Lo demas (permisos iguales, voz local, LLM en nube con seudonimizacion, memoria en tres capas) lo tomo como decidido y lo sigo.

## 11. Glosario

- **Borrado logico**: se oculta, se puede recuperar.
- **Borrado definitivo**: se borra de verdad, sin vuelta atras.
- **Voz local**: el reconocimiento de voz corre en un servidor que controla el estudio.
- **Nube**: el servicio corre en el datacenter de un proveedor externo.
- **Region**: donde esta fisicamente el datacenter.
- **Proveedor**: la empresa que opera el servidor o el modelo.
- **Seudonimizacion**: reemplazar datos personales por identificadores antes de enviarlos a un tercero.
- **Cifrado en reposo**: datos cifrados mientras estan guardados.
- **Cifrado en transito**: datos cifrados mientras viajan por la red (TLS).
- **Blind index**: un indice que permite buscar sobre datos cifrados sin revelarlos.
- **DPA (contrato de tratamiento de datos)**: contrato con un proveedor que dice como trata tus datos.
- **Transferencia internacional**: datos que salen del pais.
- **Memoria episodica**: resumenes de sesiones por expediente.

## 12. Fases de trabajo

1. **Preguntas de la seccion 10** (las que bloquean: 1, 2 y 3).
2. **Prueba de Meta**: numero de prueba, grupo de tres, webhook de prueba. Decide Plan A o B. Sin codigo de produccion.
3. **Arquitectura y seguridad** (Opus): contrato del canal, modelo de permisos, cifrado por organizacion, interfaz del LLM y del motor de voz, memoria en tres capas.
4. **Permisos y datos**: secretaria igual al abogado, `documents:delete`, `cases:delete` logico, `private_notes:read`, campo comuna estructurado, papelera, migraciones con RLS y pruebas.
5. **Canal de texto**: webhook firmado, lista blanca, cola, desambiguacion, auditoria, historial crudo cifrado.
6. **Voz**: Whisper large-v3 local, glosario, normalizacion, confirmacion, medicion con audios reales.
7. **Memoria y razonamiento**: episodica, hechos con validacion, agente con verificacion de citas, banco de evals con datos ficticios.
8. **Validacion**: permisos (numero no vinculado no recibe nada), preguntas simultaneas, medicion de voz, evals, revision legal y de datos personales.

Cada fase cierra con verificacion real. No marcar nada como terminado si solo existe la interfaz o una simulacion (reglas 8 y 11).

## 13. Fuentes (busqueda del 2026-12-03, a verificar)

- Meta, Groups API (documentacion oficial): https://developers.facebook.com/documentation/business-messaging/whatsapp/groups.md
- Meta, Groups management API: https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-phone-number/groups-management-api
- Tercero, WhatsApp Group API (no oficial): https://www.unipile.com/whatsapp-group-api/
- Tercero, bots en grupos (no oficial): https://botpenguin.com/blogs/how-to-add-whatsapp-bot-to-group-chat
- Ley 21.719, BCN: https://www.bcn.cl/balance-legislativo/detalle/ficha_LEY_21719_2024-12-13
- Ley 21.719 y postergacion, Garrigues: https://www.garrigues.com/node/16427
