# Seguridad - estado implementado

Implementado y cubierto por tests:
- Contrasenas con Argon2id; verificacion de tiempo constante ante usuarios inexistentes; bloqueo 15 min tras 5 fallos.
- Sesion en cookie HttpOnly firmada; CSRF por doble envio en toda mutacion. Cerrar sesion revoca el token en el servidor (y las demas sesiones del usuario), no solo borra la cookie.
- Cabeceras contra clickjacking y deteccion de tipo (`X-Frame-Options: DENY`, CSP `frame-ancestors 'none'`, `nosniff`, `no-referrer`) en la API y en las paginas.
- CSP de las paginas con nonce por peticion (`frontend/proxy.ts`): `script-src 'self' 'nonce-...' 'strict-dynamic'`, sin `unsafe-inline` ni `unsafe-eval` en produccion, asi un texto inyectado no ejecuta scripts. Exige render dinamico (el layout llama a `connection()`). Los estilos en linea siguen permitidos.
- Aislamiento por organizacion en dos capas: filtros en la aplicacion y Row Level Security en PostgreSQL (ver al final). Ademas: expedientes restringidos por `case_access`; documentos, eventos, tareas y busqueda heredan la visibilidad del expediente.
- Permisos por modulo (abogado_principal, secretaria); la secretaria solo crea borradores, no aprueba datos ni plazos, no usa el modulo judicial ni notas privadas.
- Archivos: tipo detectado por contenido (no por extension), limite 25 MB, deduplicacion SHA-256, cifrado Fernet en reposo, descarga como adjunto, DOCX con defusedxml y limite de tamano.
- MFA TOTP (secreto cifrado en reposo) con 8 codigos de respaldo de un solo uso guardados como HMAC, cambio y restablecimiento de contrasena que revocan sesiones anteriores (token_version), limite de 30 intentos de login por minuto y por IP (en memoria, un solo nodo).
- Recuperacion de contrasena: token aleatorio de 256 bits guardado solo como hash, un solo uso, vence en 30 min, una solicitud nueva invalida las anteriores, respuesta identica exista o no la cuenta; requiere SMTP configurado.
- Antivirus opcional con ClamAV en cada carga (falla cerrado si el escaner cae). Metrica y alerta de cola de documentos detenida; reglas de alerta probadas con promtool.
- Rotacion de `FILE_KEY` sin tiempo de inactividad (cifra con la nueva, descifra con las anteriores, recifra con un script idempotente y atomico).
- Correo de notificaciones sin datos de expedientes y con opt-out por usuario.
- Auditoria de acciones sensibles, incluidas consultas del asistente y versiones de documentos (con cuantas confirmaciones se descartaron).
- Logs JSON con `request_id`; no registran query strings ni cuerpos. `/api/metrics` solo existe con `METRICS_TOKEN` y expone contadores por ruta (plantilla, no URL real).
- Pruebas de guardia: solo seis endpoints pueden ser publicos y toda tabla nueva exige RLS.
- El conector judicial no contiene cliente HTTP ni navegador; no almacena credenciales.

No implementado (no asumir cobertura):
- Gestor de secretos/KMS (la clave de archivos viene de variable de entorno; su rotacion esta soportada con `scripts/rotate_file_key.py`, pero `SECRET_KEY` no se rota sin cerrar todas las sesiones), respaldos programados y fuera del servidor (los scripts existen, la programacion es del operador), TLS (se termina en el proxy), CSP.
- Cumplimiento Ley 19.628 / 21.719 y secreto profesional: requiere revision legal; los controles tecnicos no lo garantizan.
- Cerrar sesion solo borra las cookies; el token firmado sigue valido hasta expirar o hasta cambiar la contrasena.

## Revision manual del MFA (commit 9c4ad44)

Hallazgos corregidos: (1) un codigo TOTP podia reutilizarse dentro de su ventana; ahora se guarda el ultimo paso consumido y el codigo usado al activar MFA tampoco sirve para iniciar sesion; (2) desactivar MFA solo pedia el codigo, ahora tambien la contrasena; (3) cambio de contrasena y endpoints de MFA sin limite de intentos, ahora 10 por minuto por IP; (4) un usuario que perdia su dispositivo no tenia salida, ahora un administrador puede restablecer su MFA (queda auditado y cierra sus sesiones); (5) SECRET_KEY sin longitud minima y FILE_KEY sin validar, ahora la aplicacion no arranca con claves debiles o invalidas.

Riesgos aceptados y documentados:
- Responder `mfa_required` solo tras validar la contrasena confirma que la contrasena es correcta; es el compromiso habitual para poder pedir el segundo factor. Los intentos fallidos de contrasena y de codigo cuentan para el bloqueo.
- El bloqueo por intentos permite que un tercero bloquee temporalmente una cuenta conociendo su correo (15 min). Se prefirio frente a permitir fuerza bruta.
- El limite de intentos usa la IP del socket salvo que se configure `TRUSTED_PROXY_HOPS`: con N proxies de confianza se toma la N-esima entrada desde la derecha de `X-Forwarded-For` (las anteriores las controla el cliente y se ignoran). Con `REDIS_URL` el contador se comparte entre procesos y nodos (ventana fija de 60 s: en el cambio de minuto un cliente puede lograr hasta el doble del limite en un instante); sin ella es en memoria y por proceso, y si Redis cae se usa el local.
- Revision hecha por el mismo agente que escribio el codigo: no sustituye una auditoria independiente.

## Modo LLM (opcional)

Proveedores: `anthropic` y `openai_compatible` (probado con Groq). La clave va solo en `backend/.env` o en el gestor de secretos; las pruebas normales la vacian a proposito para no heredarla ni mostrarla en errores, y las pruebas reales (`LLM_LIVE_TEST=1`) leen el `.env` directamente y usan solo datos ficticios. Una clave compartida en una conversacion o chat debe considerarse expuesta: revocarla y crear otra al terminar las pruebas.

Con `LLM_ENABLED=true` las consultas del usuario y los resultados de las herramientas (datos de expedientes, fragmentos de documentos) se envian al proveedor del modelo. Eso es un tratamiento de datos por un tercero que el estudio debe evaluar (secreto profesional, Ley 19.628 y 21.719, contrato con el proveedor) antes de activarlo. Las herramientas del modelo son solo de lectura, usan los permisos del usuario que pregunta y no incluyen credenciales. El contenido de documentos se trata como datos, no como instrucciones, pero la inyeccion de instrucciones en texto de documentos es un riesgo conocido que no esta eliminado.

## Extraccion con LLM (opcional)

La extraccion envia el principio del texto de cada documento al proveedor del LLM (`LLM_EXTRACTION_ENABLED`, ademas de `LLM_ENABLED`) y debe evaluarse legalmente aparte del asistente. Defensas: cita textual verificada, descarte de citas con lenguaje de instruccion cercano, confianza baja fija, todo como propuesta con confirmacion del abogado y auditoria de cada corrida (sin contenido). Con el modelo real se observo que obedece instrucciones escondidas y la verificacion por cita sola no basta; la defensa por contexto es heuristica.

## Embeddings (opcional)

El modelo corre localmente y ningun texto sale del servidor. Los vectores se guardan en `document_chunks.embedding` bajo las mismas politicas RLS que el texto, y las consultas semanticas aplican el filtro de organizacion, expediente restringido y estado aprobado antes de ordenar. Un vector no permite reconstruir el texto exacto, pero conserva informacion semantica: se trata como dato personal igual que el texto. La descarga del modelo no se verifica (ver `docs/legal/RIESGOS.md`).

## Row Level Security (implementado, migracion 0008)

- La aplicacion se conecta con el rol `orbit_app` (sin superusuario ni BYPASSRLS); las migraciones usan el propietario del esquema. El rol lo crea `infra/db-init/01-app-role.sql`; la contrasena de desarrollo debe reemplazarse por un secreto en produccion.
- Cada transaccion fija `app.org_id` desde el token firmado antes de la primera consulta (`bind_org`); el valor es local a la transaccion, asi una conexion del pool nunca hereda la organizacion de otra peticion. Sin organizacion, ninguna fila es visible.
- Las politicas cubren todas las tablas de negocio (directas por `organization_id`, hijas por su tabla padre) y tienen `WITH CHECK`, por lo que tampoco se puede escribir en otra organizacion. Una prueba falla si se agrega una tabla sin RLS.
- Excepcion controlada: el contexto de sistema (`app.system`) existe solo para inicio de sesion, registro, recuperacion de contrasena, el worker y las tareas en segundo plano, que no tienen una organizacion de antemano. Quien ejecute codigo con ese contexto ve todo; hay que mantenerlo restringido a esas rutas.
- Los intentos de login fallidos se guardan sin organizacion y ningun tenant los ve.
- Limite: RLS protege contra consultas que olviden su filtro; no sustituye los permisos por rol ni por expediente, que siguen en la aplicacion. Un administrador de la base de datos (o el propietario del esquema) sigue viendo todo.
- Verificado con pruebas contra PostgreSQL real, con el esquema creado por las migraciones y la aplicacion conectada como `orbit_app`.

## Texto extraido en la base (decision 2026-11-26: no cifrarlo en la aplicacion por ahora)

Quedan en claro en PostgreSQL: el texto de los fragmentos (`document_chunks.text`), su indice de busqueda (`tsv`) y sus vectores,
los valores extraidos, los resumenes de la memoria del asistente y las preguntas y respuestas valoradas. Los archivos originales si
van cifrados (Fernet) y los respaldos van cifrados con GPG.

Opciones evaluadas:
- **Cifrar el texto en la aplicacion y conservar `tsv`:** no protege mucho; `tsv` guarda las palabras del documento (lexemas) y los
  vectores permiten aproximar el contenido. Cifrar tambien `tsv` y los vectores elimina la busqueda, que es el uso principal.
- **Indices ciegos (HMAC por palabra):** solo sirven para coincidencia exacta; pierden raices, frases, ranking y busqueda semantica.
- **Cifrado del volumen o del servicio de base de datos (LUKS, cifrado en reposo del proveedor):** protege discos, instantaneas y
  copias robadas sin cambiar la aplicacion; no protege de quien tenga acceso a la base en ejecucion.

Decision: exigir cifrado del volumen de la base y de sus respaldos en el despliegue (`python -m app.preflight` no puede comprobarlo:
lo verifica el operador) y mantener el acceso a la base restringido al rol de la aplicacion con RLS. Reabrir si la revision legal o
la auditoria piden proteccion frente a administradores de la base: entonces la alternativa es PostgreSQL con TDE o un servicio
gestionado con claves del cliente (BYOK), no cifrado casero en la aplicacion.

## Dependencias

El CI corre `pip-audit` (backend) y `npm audit --omit=dev` con corte en severidad alta (frontend). Estado al 2026-11-26: 0 vulnerabilidades en dependencias de produccion tras subir a Next 16.4.6 (cerro el `postcss` anidado de Next 15). Las alertas de vitest/vite/esbuild afectan solo al entorno de desarrollo.
