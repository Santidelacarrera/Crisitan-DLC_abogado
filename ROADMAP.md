# Roadmap y estado real (2026-11-18)

## Pruebas

| Capa | Resultado | Notas |
|---|---|---|
| Backend (pytest) | 199 pasan, 16 omitidas en el equipo local | Las omitidas necesitan algo externo: Tesseract (OCR, corre en el contenedor), ClamAV real, la clave del LLM (`LLM_LIVE_TEST=1`), el modelo de embeddings (`EMBEDDINGS_TESTS=1`). Cada una se ejecuto al menos una vez con su servicio real. |
| Frontend unitarias (Vitest) | 17 pasan | API, ingreso con MFA, rangos del calendario, formulario de expediente. |
| Frontend E2E (Playwright + Chrome) | 7 de 7 | Ingreso, flujo completo del abogado, calendario, MFA con codigos de respaldo, restricciones de la secretaria, diseno en tablet y sin desborde horizontal a 375 px en todas las pantallas. Base y puertos aislados; corre contra el build de produccion (`next build` + `next start`), porque `next dev` compilaba cada pagina al vuelo y hacia fallar por tiempo. Un job de CI esta definido **pero no se ejecuto en CI**. |
| Contenedor (OCR, documentos, cola) | 26 pasan | Con Tesseract 5.5 en espanol. |

**Nada se probo con documentos reales de clientes ni con escaneos reales:** el OCR, las extracciones y los embeddings se midieron con documentos ficticios o generados.

## Estado por fase

| Fase | Estado | Detalle |
|---|---|---|
| 0 Arquitectura e investigacion | Hecha (preliminar) | Borrador de solicitud a la Corporacion Administrativa en `docs/judicial/` (sin enviar). Falta evaluar proveedores terceros. |
| 1 Fundacion | Hecha | Auth, RBAC, auditoria, MFA con codigos de respaldo, recuperacion por correo (solo con SMTP), RLS en PostgreSQL. |
| 2 Legal core | Hecha | Clientes, expedientes (datos, partes, notas privadas, accesos), historial, panel con datos reales. |
| 3 Document intelligence | Hecha, falta validar con datos reales | Carga validada y cifrada, antivirus opcional, texto y OCR con orientacion y calidad medidas, extraccion por reglas y **opcional con LLM verificada por cita**, validacion humana, versiones, reintentos con espera, **busqueda hibrida texto + semantica local**. |
| 4 Workflow | Hecha | Eventos, tareas, notificaciones (app y correo generico), vistas lista/dia/semana/mes, plazos solo sugeridos. |
| 5 Judicial | Parcial por diseno | Solo importacion manual y comparacion. Sin fuente automatica: requiere autorizacion. |
| 6 ORBIT AI | Hecha con limites | Reglas por defecto; modo LLM opcional probado con Groq (`gpt-oss-120b`) y datos ficticios. Ver `docs/AI_RAG.md` para cifras y limites. |
| 7 Hardening | Parcial | Verificacion previa, rendimiento medido y optimizado, metricas y alertas validadas, respaldos cifrados con restauracion verificada, rotacion de claves, archivos de produccion validados con sus herramientas. Faltan: auditoria independiente, desplegar y probar en un servidor real, programar respaldos y copias externas. |

## Medidas con numeros (detalle y limites en los documentos enlazados)

- **Rendimiento** (`docs/PERFORMANCE.md`): 4 procesos, 20 usuarios simultaneos: 159-193 peticiones/s, p50 de 41-76 ms y p95 de 120-390 ms (variacion de hasta 2x entre corridas). La sospecha de escrituras lentas no se confirmo: el disco no es el cuello y el tail de 1 s no se reprodujo.
- **Asistente con LLM real**: consultas previstas 12/12, formulaciones naturales 3-4/5 (reglas: 1/5), parafrasis 3/4 (solo texto: 0/4).
- **Embeddings locales**: vocabulario del documento 12/12; parafrasis 2/4; una de tres preguntas sin evidencia devuelve un resultado semantico aproximado marcado como tal.
- **Extraccion con LLM**: 16 de 17 datos esperados y 0 incorrectos tras las defensas, sobre 5 documentos ficticios. Sin la defensa por contexto, el modelo obedecio una instruccion escondida en un documento.
- **OCR**: escaneo limpio ~96 % de confianza; giros de 90/180/270 grados corregidos; una imagen degradada se marca de calidad baja y una ilegible se rechaza en vez de aceptarse.

## Pendiente, por quien lo puede hacer

**Tuyo (datos, decisiones, cuentas)**
1. Escaneos reales de prueba para validar el OCR y las extracciones fuera del laboratorio.
2. Decidir, con asesoria legal, si el modo LLM y la extraccion con LLM pueden usarse con datos de clientes. Hoy estan apagados.
3. Revocar la clave de Groq compartida en el chat y crear otra.
4. Enviar (tras revisarla) la solicitud a la Corporacion Administrativa; conseguir una fuente judicial autorizada.
5. Revision legal con `docs/legal/` y una auditoria de seguridad independiente.

**Del operador del servidor**
6. Desplegar con `infra/prod/`, correr `python -m app.preflight`, programar el respaldo (`infra/backup/`), copiarlo fuera del servidor y conectar un Alertmanager.

**Tecnico, sin bloqueo externo**
   Dependencias (2026-11-18): Next 15.5.29 y React 19.2.9 corrigen las vulnerabilidades criticas; `npm audit --omit=dev` deja 2 (postcss anidado en Next, requiere Next 16) y las de vitest/vite son solo de desarrollo.
7. Repetir la prueba de carga en un servidor real (la medida actual es de un portatil con el generador en la misma maquina).
8. Modelos de embeddings mayores (mpnet 1 GB, e5-large 2,2 GB) para mejorar las parafrasis; no se probaron.
9. Gestor de secretos / KMS; archivado o particionado de `audit_logs` (la prueba con 500.000 filas y 20.000 expedientes ya se hizo: ver `docs/PERFORMANCE.md`); cifrado del texto extraido en la base (hoy en claro para poder buscarlo).
10. Probar el proveedor Anthropic real (solo se probo con transporte simulado); revision visual en un telefono real (solo se verifica que no haya desborde, no la ergonomia); ejecutar el job E2E en CI.
