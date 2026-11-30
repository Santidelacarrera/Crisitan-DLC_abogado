"""Preguntas con respuesta esperada. `acceptable` son las claves de documento que cuentan como acierto."""

RETRIEVAL = [
    ("pagare cobro de pesos", {"demanda_cobro"}),
    ("excepcion de prescripcion", {"contestacion"}),
    ("audiencia de conciliacion", {"resolucion_conciliacion"}),
    ("restituir inmueble Los Olmos", {"sentencia_arriendo"}),
    ("contrato de arrendamiento comprobantes", {"escrito_documentos"}),
    ("divorcio unilateral", {"demanda_divorcio"}),
    ("pension de alimentos", {"acuerdo_familia"}),
    ("despido injustificado indemnizacion", {"demanda_laboral"}),
    ("peritaje contable", {"resolucion_prueba", "informe_pericial"}),
    ("mandato judicial poder", {"poder"}),
    ("cotizaciones previsionales", {"informe_pericial"}),
    ("cuidado personal hijos menores", {"acuerdo_familia"}),
]

# Preguntas con sinonimos o parafrasis: la busqueda textual no las resuelve; miden la brecha frente a una busqueda semantica.
RETRIEVAL_HARD = [
    ("arrendatario moroso", {"sentencia_arriendo", "escrito_documentos"}),
    ("deuda impaga sin pagar a tiempo", {"demanda_cobro"}),
    ("terminar la relacion de pareja", {"demanda_divorcio"}),
    ("trabajador echado sin motivo", {"demanda_laboral"}),
]

# No deben devolver nada: no existe evidencia en el corpus.
RETRIEVAL_NO_EVIDENCE = ["criptomonedas blockchain", "contrato de compraventa de vehiculo", "querella por homicidio"]

# (pregunta, herramienta esperada)
ROUTING = [
    ("Cuantas causas tengo activas?", "count_cases"),
    ("cuantos expedientes civiles tengo", "count_cases"),
    ("Que audiencias tengo esta semana?", "list_events"),
    ("que tengo mañana", "list_events"),
    ("Muestrame los vencimientos de hoy", "list_events"),
    ("tengo reuniones esta semana", "list_events"),
    ("Cuales son mis tareas pendientes", "pending_tasks"),
    ("muestrame las tareas", "pending_tasks"),
    ("busca el documento donde se menciona el pagare", "search_documents"),
    ("busca peritaje contable", "search_documents"),
    ("busca audiencia de conciliacion", "search_documents"),
    ("cronologia de la causa 1", "case_chronology"),
    ("hazme la cronologia del expediente 2", "case_chronology"),
]

# Formulaciones naturales que las reglas fijas (planner.py) no entienden; las resuelve understand.py (sin LLM) o el modo LLM.
ROUTING_HARD = [
    ("Resumeme el estado general de mis causas", "count_cases"),
    ("En que fecha es mi proxima audiencia?", "list_events"),
    ("Que me falta hacer?", "pending_tasks"),
    ("Donde dice algo sobre peritos?", "search_documents"),
    ("Que ha pasado en la causa de los Olmos?", "case_chronology"),
]

# Preguntas libres para understand.py: la accion esperada, sin depender de frases fijas. "unsupported" = lo que el modo sin
# LLM no hace (redactar, opinar) y debe decirlo en vez de elegir una herramienta parecida.
ROUTING_NATURAL = [
    ("como va lo de perez", "case_overview"),
    ("en que esta el juicio de la constructora", "case_overview"),
    ("quienes son las partes en el caso soto", "case_overview"),
    ("muestrame los papeles que tenemos de rojas", "list_documents"),
    ("que escritos hay en la causa de munoz", "list_documents"),
    ("leeme la sentencia", "read_document"),
    ("que dice el contrato de arriendo", "read_document"),
    ("cuanta plata le deben a gonzalez segun el contrato", "extract_numbers"),
    ("cual es el monto del finiquito", "extract_numbers"),
    ("cuanto hay que pagar por la indemnizacion", "extract_numbers"),
    ("que ha pasado en la causa de los olmos", "case_chronology"),
    ("historial de movimientos del expediente C-1234-2023", "case_chronology"),
    ("tengo algo manana", "list_events"),
    ("cuando es mi proxima audiencia", "list_events"),
    ("que me falta por hacer", "pending_tasks"),
    ("cuantos juicios laborales tenemos", "count_cases"),
    ("donde dice algo sobre peritos", "search_documents"),
    ("en que documento aparece la clausula de multa", "search_documents"),
    ("redacta un escrito de apelacion", "unsupported"),
    ("que estrategia me recomiendas para este caso", "unsupported"),
]
