# Procesamiento de documentos

Estado real del flujo. Lo que no esta implementado se indica; nada se simula.

## Flujo

1. **Carga** (`POST /documents`, permiso `documents:upload`). Se valida el contenido real (PDF, PNG, JPEG, DOCX o texto UTF-8; la
   extension no cuenta), limite de 25 MB y duplicados por SHA-256 en toda la organizacion, incluidas versiones anteriores.
   Con `CLAMAV_HOST` cada carga se escanea con clamd antes de guardarse: lo infectado se rechaza (422, auditado con la firma y el hash) y un escaner caido
   tambien rechaza (503) en lugar de aceptar sin revisar. Probado contra un ClamAV real con la firma de prueba estandar.
2. **Almacenamiento.** El original se cifra con Fernet (`FILE_KEY`) y se guarda por organizacion y hash. Se crea la version 1.
3. **Procesamiento.** Por defecto la API lo hace en segundo plano tras la carga. Con `PROCESS_INLINE=false` lo hace solo el worker, que reclama
   documentos con `FOR UPDATE SKIP LOCKED` (puede haber varios sin duplicar trabajo). Si un proceso cae, el worker reprocesa lo que lleva mas de
   `STUCK_MINUTES` en `uploaded` o `processing`; la metrica `orbit_documents_oldest_pending_seconds` alerta si la cola se detiene.
4. **Texto.** PDF con PyMuPDF; DOCX leyendo `word/document.xml` con `defusedxml` y limite de tamano; TXT directo.
5. **OCR** solo para paginas sin texto, con Tesseract (`OCR_LANG`, por defecto espanol). Sin Tesseract el documento queda en
   `needs_ocr` y nunca se inventa texto. Lo reconocido por OCR se marca (`method = ocr`) y su confianza se reduce un 20 %.
6. **Extraccion por reglas** (expresiones regulares, no IA): ROL, RIT, RUC, fecha del documento, fecha de audiencia, otras fechas y
   tribunal. Cada dato guarda valor, confianza, pagina y fragmento de respaldo. Si un campo de valor unico aparece con valores
   distintos, todos quedan `ambiguous` y bloquean la aprobacion.
   **Extraccion con LLM** (opcional, `LLM_ENABLED` y `LLM_EXTRACTION_ENABLED`): propone partes, cuantia, tipo de resolucion y materia. Cada propuesta exige una
   **cita copiada del documento**; se descarta todo lo que no aparezca textualmente, cuyo valor no este dentro de la cita, de un campo no permitido, o que este junto a lenguaje de
   instruccion ("ignora...", "devuelve...") en un radio de 200 caracteres. Quedan como `proposed`, con confianza fija de 0,5 (un modelo no entrega una confianza calibrada) y marcadas
   "Propuesta de IA"; las reglas mandan en lo que ellas cubren. Se envian trozos de `LLM_EXTRACTION_MAX_CHARS` (6000) caracteres, como maximo `LLM_EXTRACTION_MAX_WINDOWS` (1: solo el principio), con RUT, correos y celulares reemplazados por marcadores. Un fallo del proveedor no detiene el documento.
7. **Sugerencia de expediente** por coincidencia exacta de ROL/RIT/RUC con expedientes no restringidos; si hay mas de uno no se sugiere ninguno.
8. **Revision humana.** La secretaria puede corregir valores y proponer el expediente; confirmar, rechazar y aprobar es del abogado.
9. **Aprobacion** (`POST /documents/{id}/approve`): exige expediente, sin ambiguedades pendientes. Recien entonces el texto es
   buscable (busqueda de texto completo en espanol, filtrada por organizacion y permisos).

## Versiones

`POST /documents/{id}/versions` reemplaza el contenido vigente y conserva las versiones anteriores (descargables con `?version=n`).
Los datos extraidos y confirmados se descartan porque pertenecian al texto anterior, el documento vuelve a revision y, si estaba
aprobado, deja de aparecer en las busquedas hasta una nueva aprobacion. La secretaria no puede reemplazar un documento aprobado.
La auditoria registra cuantas confirmaciones se descartaron.

## No implementado

- La extraccion con LLM no analiza documentos largos completos (solo el principio) ni extrae fechas, plazos ni identificadores; la verificacion por cita prueba que el texto existe, no que sea cierto.
- Deteccion de rotacion o calidad en escaneos; reintentos con espera creciente y limite para documentos que fallan siempre (hoy quedan en `failed`).
- OCR validado con escaneos reales: solo se probo con texto generado, no con documentos judiciales fotografiados o manuscritos.
- Extraccion de cuantias, partes y tipo de resolucion.
