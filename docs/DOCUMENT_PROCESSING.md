# Procesamiento de documentos

Estado real del flujo. Lo que no esta implementado se indica; nada se simula.

## Flujo

1. **Carga** (`POST /documents`, permiso `documents:upload`). Se valida el contenido real (PDF, PNG, JPEG, DOCX o texto UTF-8; la
   extension no cuenta), limite de 25 MB y duplicados por SHA-256 en toda la organizacion, incluidas versiones anteriores.
2. **Almacenamiento.** El original se cifra con Fernet (`FILE_KEY`) y se guarda por organizacion y hash. Se crea la version 1.
3. **Procesamiento** en segundo plano (`BackgroundTasks`). Si el proceso cae, el worker reprocesa los documentos que llevan mas de
   `STUCK_MINUTES` en `uploaded` o `processing`.
4. **Texto.** PDF con PyMuPDF; DOCX leyendo `word/document.xml` con `defusedxml` y limite de tamano; TXT directo.
5. **OCR** solo para paginas sin texto, con Tesseract (`OCR_LANG`, por defecto espanol). Sin Tesseract el documento queda en
   `needs_ocr` y nunca se inventa texto. Lo reconocido por OCR se marca (`method = ocr`) y su confianza se reduce un 20 %.
6. **Extraccion por reglas** (expresiones regulares, no IA): ROL, RIT, RUC, fecha del documento, fecha de audiencia, otras fechas y
   tribunal. Cada dato guarda valor, confianza, pagina y fragmento de respaldo. Si un campo de valor unico aparece con valores
   distintos, todos quedan `ambiguous` y bloquean la aprobacion.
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

- Extraccion con modelo de lenguaje y embeddings (la busqueda es solo textual).
- Antivirus sobre las cargas; cola dedicada de trabajos; deteccion de rotacion o calidad en escaneos.
- OCR validado con escaneos reales: solo se probo con texto generado, no con documentos judiciales fotografiados o manuscritos.
- Extraccion de cuantias, partes y tipo de resolucion.
