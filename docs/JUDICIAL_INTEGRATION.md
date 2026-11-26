# Integracion con el Poder Judicial de Chile - Informe de viabilidad (Fase 0)

Estado: investigacion preliminar, 2026-11-18. Lo marcado NO VERIFICADO requiere confirmacion directa con el proveedor antes de decidir.

## Hallazgos verificados (paginas oficiales, leidas el 2026-11-18)

### Oficina Judicial Virtual (OJV) - oficinajudicialvirtual.pjud.cl
- Servicios visibles: ingreso de causas y escritos, consulta de causas (consulta unificada), Tramite Facil, remates, ingreso como invitado, certificados de disponibilidad.
- Condiciones de uso (condicionesdeuso.php):
  - Usuario: mayor de 14 anos con Clave Unica.
  - Autenticacion con RUN + Clave Unica; el usuario es responsable de toda actividad hecha con su cuenta.
  - Prohibido usar el servicio de forma que pueda danar, inutilizar, sobrecargar o deteriorar el portal.
  - La Corporacion Administrativa puede modificar los terminos.
- No se encontro en el sitio publico documentacion de API, OAuth ni interoperabilidad para terceros.

### Portal pjud.cl - Condiciones de uso (act. 21-09-2026)
- Autoriza uso, almacenamiento y reproduccion solo para fines particulares o academicos, citando la fuente.
- Prohibido usar el portal y sus contenidos para fines de naturaleza diversa.
- Prohibido "el tratamiento masivo de datos y contenidos" sin autorizacion previa del Consejo Superior de la Corporacion Administrativa.
- Incumplimiento puede originar limitaciones de acceso y medidas legales.
- Resoluciones difundidas conforme al Acta 164-2024 de la Corte Suprema.

## Implicancias
1. Clave Unica es un mecanismo de identidad estatal con MFA/anti-automatizacion propios: automatizar el login con credenciales del abogado es incompatible con las reglas de este proyecto (no evadir controles, no almacenar contrasenas) y probablemente con las condiciones de uso. Descartado como diseno base.
2. Un producto SaaS que consulta y almacena datos de pjud.cl para muchos usuarios es, razonablemente, un uso distinto de "fines particulares" y puede ser "tratamiento masivo". Requiere autorizacion escrita del Consejo Superior o un proveedor autorizado. Esto es consulta legal, no tecnica.
3. No existe evidencia (publica) de una API oficial de consulta de expedientes. Las APIs/datos estadisticos del PJUD no sirven para consultar causas individuales.

## Alternativas

| Opcion | Descripcion | Viabilidad | Estado |
|---|---|---|---|
| A. API oficial | Convenio de interoperabilidad con la Corporacion Administrativa | Desconocida; ruta correcta para SaaS | NO VERIFICADO: solicitar por escrito |
| B. Proveedor autorizado | Tercero con acceso documentado y permitido | Depende del contrato y licencia del proveedor | NO VERIFICADO: identificar proveedores y revisar sus terminos |
| C. Flujo asistido | El abogado consulta en OJV con su propia sesion; ORBIT incorpora resultados (carga de PDF/captura, pegado de datos, importacion de la cartola) que pasan por el pipeline documental | Viable hoy, sin riesgo de terminos | RECOMENDADO para MVP |
| D. Automatizacion de navegador | Bot con sesion del abogado | Alto riesgo contractual y tecnico (Clave Unica, CAPTCHA) | NO implementar |

## Decision propuesta (ADR-004, pendiente de aprobacion)
- Implementar `JudicialProvider` como interfaz de solo lectura con proveedores: `ManualImportProvider` (opcion C, real desde Fase 5) y proveedores A/B solo cuando exista autorizacion documentada.
- Cada dato externo registra `source_kind` (official / third_party / manual / ai_extracted) y nunca se presenta como confirmacion oficial si no lo es.
- Monitoreo automatico (Fase 5) solo con fuente A/B autorizada; con opcion C, recordatorios al abogado para actualizar.

## Proveedores de terceros (opcion B), revision publica 2026-11-26

Fuente: solo sus sitios publicos. Ninguno declara en ellos con que autorizacion de la Corporacion Administrativa obtiene los datos;
todo lo que no este escrito aqui es NO VERIFICADO y se pregunta por escrito antes de contratar.

| Proveedor | Que ofrece publicamente | API para integrar | Origen de los datos segun su sitio |
|---|---|---|---|
| Nexulex (nexulex.com) | Seguimiento diario de causas en la OJV, descarga de resoluciones, avisos | Si: REST con llave por organizacion, OpenAPI publica, webhooks firmados, alcances (`causas:read`) | "Revisa cada dia tus causas en la OJV"; no dice si usa credenciales del abogado |
| Khipu (docs.khipu.com, servicio pjud.cl) | Consulta de causas por RUT o nombre | Si: REST por consulta | "Utilizando el sitio web de Poder Judicial" (consulta publica) |
| Emisso (connect.emisso.ai) | Consulta de actuaciones judiciales | Si: REST | NO VERIFICADO |
| AXIS (axis-legal.cl) | Due diligence penal para RR.HH. | Si, con webhooks | Orientado a antecedentes de personas: no aplica a causas propias |
| CausAlerta, SLAD, Clientia, Iterius, Sherlok, relCase, DeepCase, Atlas | Software de gestion con monitor de causas | No se encontro API publica | Atlas declara sincronizar desde la OJV |

Lectura:
- Tecnicamente encajan en `JudicialProvider` (solo lectura) Nexulex, Khipu y Emisso; Nexulex es el unico con webhooks y documentacion
  completa. Ninguno se integra sin el visto bueno legal: seria un encargado de tratamiento de datos de clientes (Ley 21.719).
- Descartar cualquier proveedor que pida la Clave Unica o la clave PJUD del abogado: contradice la regla 7 (credenciales judiciales solo en
  gestor de secretos, sin automatizar mecanismos no autorizados) y equivale a la opcion D por intermedio de un tercero.
- Preguntas por escrito a cada candidato: (1) base de su acceso al PJUD (convenio, consulta publica o credenciales del cliente); (2) si
  accede a causas reservadas; (3) donde almacena y por cuanto tiempo; (4) contrato de encargo de tratamiento y subencargados;
  (5) registro de accesos que pueda auditar el estudio; (6) que pasa con los datos al terminar el contrato.

## Pendiente de investigar (siguiente paso)
- Respuesta por escrito de los proveedores candidatos a las preguntas de arriba.
- Proyectos open source relacionados y su licencia/legalidad.
- Contacto formal con la Corporacion Administrativa del Poder Judicial.
- Revision legal: Ley 19.628, Ley 21.719 (vigencia progresiva), secreto profesional, causas reservadas.
