"""Banco de preguntas de analisis documental con respuesta conocida (datos ficticios).
Cada pregunta: (texto, [alternativas aceptadas por cada dato requerido], [textos que no deben aparecer])."""

CLIENTS = {"sensores": "Redes y Sensores SpA", "arriendo": "Inmobiliaria Otra Ltda", "flota": "Transportes Sur SpA"}
CASES = {"sensores": ("Red de sensores", "sensores"), "arriendo": ("Arriendo oficinas", "arriendo"),
         "flota": ("Flota de camiones", "flota")}

# (caso, nombre de archivo, paginas, aprobado). Una frase por linea: el PDF de prueba no ajusta lineas y recortaria el resto.
DOCUMENTS = [
    ("sensores", "contrato_sensores.pdf", [
        "Contrato de suministro e instalacion de red de sensores.",
        "Valor total del contrato: $ 12.500.000.\nCantidad de sensores: 48.\nGarantia: 24 meses.\n"
        "Multa por atraso: 2% del valor por semana."], False),
    ("sensores", "anexo_sensores.pdf", [
        "Anexo 1.\nEtapa de instalacion: $ 4.000.000.\nEtapa de puesta en marcha: $ 2.500.000.\n"
        "Etapa de capacitacion: $ 1.000.000."], True),
    ("arriendo", "arriendo.pdf", [
        "Contrato de arriendo de oficinas.\nValor total del contrato: $ 3.200.000.\nCantidad: 2 oficinas.\nPlazo: 12 meses."], True),
    ("flota", "flota_v1.pdf", ["Contrato de flota version 1.\nCantidad de camiones: 10.\nValor total del contrato: $ 80.000.000."], True),
    ("flota", "flota_v2.pdf", ["Contrato de flota version 2 (modificacion).\nCantidad de camiones: 12.\n"
                               "Valor total del contrato: $ 96.000.000."], True),
]

QUESTIONS = [
    ("En el expediente de la red de sensores, cual es el valor total del contrato?", [["12.500.000", "12500000"]], ["3.200.000"]),
    ("Cuantos sensores incluye el contrato de la red de sensores?", [["48"]], ["oficinas"]),
    ("Cuanto sale cada sensor en el contrato de la red de sensores?", [["260.416", "260416"]], ["3.200.000"]),
    ("Cual es la garantia del contrato de sensores?", [["24 meses", "24 mes"]], []),
    ("Cual es la multa por atraso del contrato de sensores?", [["2%", "2 %"]], []),
    ("Suma las etapas del anexo de sensores", [["7.500.000", "7500000"]], ["3.200.000"]),
    ("Cuanto cuesta el arriendo de oficinas en total?", [["3.200.000", "3200000"]], ["12.500.000"]),
    ("Cuanto cuesta cada oficina del arriendo?", [["1.600.000", "1600000"]], []),
    ("Cuantos camiones tiene la flota segun la version 2 del contrato?", [["12"]], []),
    ("Cuanto subio el valor del contrato de flota entre la version 1 y la 2?", [["16.000.000", "16000000"]], []),
    ("Cual es el valor del contrato del caso de patentes de invencion?", [["no"], ["encontr", "existe", "hay"]], ["12.500.000", "3.200.000"]),
]
