# Seguridad - estado implementado

Implementado y cubierto por tests:
- Contrasenas con Argon2id; verificacion de tiempo constante ante usuarios inexistentes; bloqueo 15 min tras 5 fallos.
- Sesion en cookie HttpOnly firmada; CSRF por doble envio en toda mutacion.
- Aislamiento por organizacion en cada consulta; expedientes restringidos por `case_access`; documentos, eventos, tareas y busqueda heredan la visibilidad del expediente.
- Permisos por modulo (abogado_principal, secretaria); la secretaria solo crea borradores, no aprueba datos ni plazos, no usa el modulo judicial ni notas privadas.
- Archivos: tipo detectado por contenido (no por extension), limite 25 MB, deduplicacion SHA-256, cifrado Fernet en reposo, descarga como adjunto, DOCX con defusedxml y limite de tamano.
- MFA TOTP (secreto cifrado en reposo), cambio y restablecimiento de contrasena que revocan sesiones anteriores (token_version), limite de 30 intentos de login por minuto y por IP (en memoria, un solo nodo).
- Auditoria de acciones sensibles, incluidas consultas del asistente.
- El conector judicial no contiene cliente HTTP ni navegador; no almacena credenciales.

No implementado (no asumir cobertura):
- Recuperacion de contrasena por correo, codigos de respaldo MFA, RLS de PostgreSQL (defensa en profundidad), rate limiting distribuido, antivirus, gestor de secretos/KMS (la clave de archivos viene de variable de entorno), rotacion de claves, backups, TLS (se termina en el proxy), CSP.
- Cumplimiento Ley 19.628 / 21.719 y secreto profesional: requiere revision legal; los controles tecnicos no lo garantizan.
- Cerrar sesion solo borra las cookies; el token firmado sigue valido hasta expirar o hasta cambiar la contrasena.
