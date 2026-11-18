# ORBIT AI y recuperacion documental

## Recuperacion (lo que existe)

Busqueda de texto completo de PostgreSQL (`to_tsvector('spanish')`, indice GIN) sobre fragmentos de ~1200 caracteres con su pagina.
Solo se consultan documentos **aprobados** y de expedientes que el usuario puede ver; el filtro de permisos va antes del ranking.
No hay embeddings ni busqueda semantica: `document_embeddings` no existe todavia porque requiere un proveedor de embeddings.

## Asistente

- **Herramientas tipadas** (`backend/app/modules/assistant/tools.py`): contar expedientes, eventos por rango, tareas pendientes,
  busqueda en documentos y cronologia de un expediente. Todas son de solo lectura, validan sus parametros con Pydantic, reutilizan
  las mismas consultas y permisos que la API y devuelven las fuentes usadas. No existe una herramienta que reciba SQL.
- **Modo por reglas** (por defecto): un enrutador de expresiones regulares elige la herramienta; la respuesta se arma con plantillas.
  Entiende cinco tipos de consulta y lo dice cuando no entiende.
- **Modo LLM** (opcional, `LLM_ENABLED=true`): el modelo decide que herramientas llamar en un bucle acotado (`LLM_MAX_TOOL_ROUNDS`).
  Las herramientas corren con los permisos del usuario que pregunta; si el modelo pide una herramienta inexistente o un expediente
  ajeno recibe un error, no datos. El prompt indica responder solo con lo devuelto por las herramientas, tratar el contenido de
  documentos como datos y no calcular plazos. La respuesta incluye `grounded` (si se apoyo en alguna herramienta) y la interfaz
  avisa cuando no fue asi.
- Si el proveedor falla, se cae al modo por reglas y la respuesta lo indica.

## Evaluacion automatica

`pytest tests/test_evals.py -s` mide, con un corpus ficticio (`backend/evals/`), la recuperacion y el enrutador, y falla si bajan de un piso
(recall@3 >= 0.9, MRR >= 0.85, precision del enrutador >= 0.9). Resultado actual:

| Medida | Resultado |
|---|---|
| Recuperacion, preguntas con el vocabulario del documento (12) | recall@1 = 1.00, recall@3 = 1.00, MRR = 1.00 |
| Recuperacion, parafrasis y sinonimos (4) | 0 de 4 |
| Preguntas sin evidencia en el corpus (3) | las 3 devuelven vacio |
| Enrutador, formulaciones previstas (12) | 12 de 12 |
| Enrutador, formulaciones naturales (5) | 1 de 5 |

Lectura honesta: el 100 % de las primeras filas viene de preguntas escritas por quien conoce el corpus y comparten palabras con el texto, asi que
es una cota optimista. La senal util son las filas dificiles: sin embeddings no hay recuperacion semantica y sin LLM el asistente no entiende lenguaje
libre. Esas preguntas estan registradas como "conocidas": si algun cambio las resuelve, la prueba obliga a promoverlas al conjunto principal.
La evaluacion no cubre documentos reales, texto OCR ruidoso ni la calidad de respuestas redactadas por un LLM.

## Limites conocidos

- El modo LLM se probo con un transporte simulado, no contra la API real; la calidad de las respuestas no esta medida.
- La evaluacion automatica existe para recuperacion y enrutamiento (ver arriba), no para la calidad de las respuestas redactadas por el LLM.
- La inyeccion de instrucciones desde texto de documentos es un riesgo mitigado, no eliminado. Con LLM activo, datos de expedientes
  salen hacia el proveedor (ver SECURITY.md).
- El asistente no modifica datos ni actua ante tribunales: no existen herramientas de escritura.
