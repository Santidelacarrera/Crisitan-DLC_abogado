# Seguridad - estado implementado

Implementado y cubierto por tests:
- Contrasenas con Argon2id; verificacion de tiempo constante ante usuarios inexistentes; bloqueo 15 min tras 5 fallos.
- Sesion en cookie HttpOnly firmada; CSRF por doble envio en toda mutacion.
- Aislamiento por organizacion en cada consulta; expedientes restringidos por `case_access`; documentos, eventos, tareas y busqueda heredan la visibilidad del expediente.
- Permisos por modulo (abogado_principal, secretaria); la secretaria solo crea borradores, no aprueba datos ni plazos, no usa el modulo judicial ni notas privadas.
- Archivos: tipo detectado por contenido (no por extension), limite 25 MB, deduplicacion SHA-256, cifrado Fernet en reposo, descarga como adjunto, DOCX con defusedxml y limite de tamano.
- MFA TOTP (secreto cifrado en reposo), cambio y restablecimiento de contrasena que revocan sesiones anteriores (token_version), limite de 30 intentos de login por minuto y por IP (en memoria, un solo nodo).
- Recuperacion de contrasena: token aleatorio de 256 bits guardado solo como hash, un solo uso, vence en 30 min, una solicitud nueva invalida las anteriores, respuesta identica exista o no la cuenta; requiere SMTP configurado.
- Auditoria de acciones sensibles, incluidas consultas del asistente.
- El conector judicial no contiene cliente HTTP ni navegador; no almacena credenciales.

No implementado (no asumir cobertura):
- Codigos de respaldo MFA (si se pierde el dispositivo, un administrador restablece el MFA), RLS de PostgreSQL (defensa en profundidad), rate limiting distribuido, antivirus, gestor de secretos/KMS (la clave de archivos viene de variable de entorno), rotacion de claves, backups, TLS (se termina en el proxy), CSP.
- Cumplimiento Ley 19.628 / 21.719 y secreto profesional: requiere revision legal; los controles tecnicos no lo garantizan.
- Cerrar sesion solo borra las cookies; el token firmado sigue valido hasta expirar o hasta cambiar la contrasena.

## Revision manual del MFA (commit 9c4ad44)

Hallazgos corregidos: (1) un codigo TOTP podia reutilizarse dentro de su ventana; ahora se guarda el ultimo paso consumido y el codigo usado al activar MFA tampoco sirve para iniciar sesion; (2) desactivar MFA solo pedia el codigo, ahora tambien la contrasena; (3) cambio de contrasena y endpoints de MFA sin limite de intentos, ahora 10 por minuto por IP; (4) un usuario que perdia su dispositivo no tenia salida, ahora un administrador puede restablecer su MFA (queda auditado y cierra sus sesiones); (5) SECRET_KEY sin longitud minima y FILE_KEY sin validar, ahora la aplicacion no arranca con claves debiles o invalidas.

Riesgos aceptados y documentados:
- Responder `mfa_required` solo tras validar la contrasena confirma que la contrasena es correcta; es el compromiso habitual para poder pedir el segundo factor. Los intentos fallidos de contrasena y de codigo cuentan para el bloqueo.
- El bloqueo por intentos permite que un tercero bloquee temporalmente una cuenta conociendo su correo (15 min). Se prefirio frente a permitir fuerza bruta.
- El limite de intentos usa la IP del socket: detras de un proxy inverso todos los usuarios compartirian IP; hay que configurar el proxy para reenviar la IP real y adaptar el limitador antes de desplegar.
- Revision hecha por el mismo agente que escribio el codigo: no sustituye una auditoria independiente.

## Modo LLM (opcional)

Con `LLM_ENABLED=true` las consultas del usuario y los resultados de las herramientas (datos de expedientes, fragmentos de documentos) se envian al proveedor del modelo. Eso es un tratamiento de datos por un tercero que el estudio debe evaluar (secreto profesional, Ley 19.628 y 21.719, contrato con el proveedor) antes de activarlo. Las herramientas del modelo son solo de lectura, usan los permisos del usuario que pregunta y no incluyen credenciales. El contenido de documentos se trata como datos, no como instrucciones, pero la inyeccion de instrucciones en texto de documentos es un riesgo conocido que no esta eliminado.

## Row Level Security (no implementado)

Se decidio no activarlo a medias. Una RLS correcta exige un rol de base de datos sin privilegios de superusuario, fijar la organizacion por transaccion y excepciones controladas para el inicio de sesion; una version parcial daria una falsa sensacion de proteccion. El aislamiento actual esta en la capa de aplicacion y cubierto por pruebas de aislamiento entre organizaciones.
