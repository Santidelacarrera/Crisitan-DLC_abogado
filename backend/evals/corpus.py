"""Corpus ficticio para evaluar la recuperacion. Ninguna persona, rol ni hecho es real."""

# clave -> (expediente, paginas)
DOCUMENTS = {
    "demanda_cobro": ("cobro", ["Demanda de cobro de pesos\nEl demandado suscribio un pagare por 5.000.000 de pesos\nvencido en marzo de 2025 y no pagado."]),
    "contestacion": ("cobro", ["Contesta la demanda\nSe oponen las excepciones de pago y de prescripcion de la accion\nejecutiva por el transcurso del tiempo."]),
    "resolucion_conciliacion": ("cobro", ["Resolucion\nSe tiene por contestada la demanda.", "Se cita a las partes a audiencia de conciliacion\npara el 20 de mayo de 2025 a las 10 horas."]),
    "sentencia_arriendo": ("arriendo", ["Sentencia definitiva\nSe acoge la demanda y se ordena restituir el inmueble\nubicado en calle Los Olmos 123, y pagar las rentas adeudadas."]),
    "escrito_documentos": ("arriendo", ["Escrito acompana documentos\nSe acompana el contrato de arrendamiento y los comprobantes\nde pago de los meses de enero a junio."]),
    "demanda_divorcio": ("familia", ["Demanda de divorcio unilateral\nSe solicita el divorcio por cese de convivencia\ndurante mas de tres anos."]),
    "acuerdo_familia": ("familia", ["Acuerdo de regulacion\nCuidado personal de los hijos menores a cargo de la madre\ny pension de alimentos mensual."]),
    "demanda_laboral": ("laboral", ["Demanda laboral\nDespido injustificado del trabajador y cobro de la\nindemnizacion por anos de servicio."]),
    "resolucion_prueba": ("laboral", ["Resolucion que recibe la causa a prueba\nSe fija prueba testimonial y un peritaje contable\nsobre las remuneraciones."]),
    "informe_pericial": ("laboral", ["Informe pericial\nEl perito contable concluye que se adeudan\ncotizaciones previsionales del periodo."]),
    "poder": ("laboral", ["Mandato judicial\nEl cliente confiere poder al abogado para representarlo\nen todas las instancias del juicio."]),
    "transaccion_reservada": ("reservada", ["Acuerdo extrajudicial confidencial\nLas partes celebran una transaccion para poner termino al conflicto."]),
}

CASES = {"cobro": False, "arriendo": False, "familia": False, "laboral": False, "reservada": True}
