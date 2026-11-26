# Borrador de solicitud a la Corporacion Administrativa del Poder Judicial

> **Es un borrador para que lo revise y firme el abogado responsable. No lo he enviado ni lo enviare.** Los datos entre corchetes los completa el firmante.
> Antes de enviarlo conviene que un abogado verifique el canal correcto (Oficina de Partes de la Corporacion, o el mecanismo vigente de solicitudes de interoperabilidad)
> y la normativa aplicable (por ejemplo, el acta de la Corte Suprema que regula la difusion de resoluciones y la tramitacion electronica).

---

[Ciudad], [fecha]

Senor
Director de la Corporacion Administrativa del Poder Judicial
Presente

**Ref.: Solicitud de informacion y, en su caso, de autorizacion para acceso de lectura a informacion de causas mediante un mecanismo oficial**

De mi consideracion:

Yo, [nombre completo], abogado, RUT [RUT], domiciliado en [domicilio], correo [correo], en representacion de [estudio / abogado independiente], me dirijo a usted para consultar lo siguiente.

**1. Antecedentes.** Desarrollamos para uso interno de nuestro estudio una herramienta de gestion de causas que registra expedientes y documentos de nuestros propios clientes. Hoy el abogado consulta la Oficina Judicial Virtual con su propia sesion y registra manualmente lo observado.
Respetamos las condiciones de uso de la Oficina Judicial Virtual y del portal pjud.cl, que restringen el uso a fines particulares y prohiben el tratamiento masivo de datos sin autorizacion del Consejo Superior. Por ello **no hemos automatizado ni automatizaremos el acceso con credenciales personales ni eludiremos controles de acceso**.

**2. Consultas.**
a) ¿Existe una API oficial, servicio de interoperabilidad o convenio mediante el cual un abogado pueda consultar, en modo de solo lectura, el estado y los movimientos de las causas en que es parte o patrocina, desde un sistema propio?
b) De existir, ¿cuales son los requisitos, el procedimiento de solicitud, el mecanismo de autenticacion, los limites de uso, las condiciones de almacenamiento de la informacion obtenida y los costos?
c) De no existir, ¿existe algun proveedor o mecanismo autorizado por la Corporacion para estos fines?
d) ¿Que alcance tiene la prohibicion de "tratamiento masivo" respecto de un abogado que consulta de forma periodica y limitada las causas de sus propios clientes?

**3. Compromisos.** Si se nos autoriza un acceso, nos comprometemos a: limitarlo a causas propias, mantenerlo estrictamente de solo lectura, respetar los limites de frecuencia, no almacenar credenciales de terceros, tratar la informacion conforme a la normativa de proteccion de datos personales y al secreto profesional, y mantener trazabilidad de cada consulta.

Agradeceremos su respuesta por escrito. Quedo a disposicion para entregar cualquier antecedente adicional.

Atentamente,

[firma]
[nombre, RUT, numero de contacto]

---

## Notas para quien lo revise (no forman parte de la carta)

- Lo investigado hasta ahora esta en `docs/JUDICIAL_INTEGRATION.md`: no se encontro API publica de consulta de expedientes; la OJV exige Clave Unica y prohibe sobrecargar el portal; pjud.cl restringe el uso a fines particulares o academicos y prohibe el tratamiento masivo sin autorizacion.
- Proveedores terceros revisados (2026-11-26) en `docs/JUDICIAL_INTEGRATION.md`: varios ofrecen API, ninguno publica con que autorizacion accede; conviene preguntar en la solicitud si alguno esta autorizado.
- Si la respuesta autoriza un acceso, repetir `docs/legal/RIESGOS.md` para esa integracion y agregarla como proveedor de solo lectura en `backend/app/modules/judicial/providers.py` (hoy `official_api` figura como no disponible).
