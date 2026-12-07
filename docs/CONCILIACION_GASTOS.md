# Conciliacion de gastos de notificacion vs. pagos y recuperos (HDI)

Cruza dos planillas Excel por numero de siniestro y muestra que gastos de notificacion tienen respaldo en
pagos/recuperos, cuales no, y donde hay diferencias de monto.

## Decisiones de diseno

- **Sin persistencia.** Los archivos se procesan en memoria y no se guardan ni en disco ni en la base; la respuesta
  es el resultado completo. La exportacion vuelve a enviar ambos archivos. Asi no queda una copia mas de datos de
  clientes que proteger, respaldar o suprimir. Si mas adelante se quiere historial de conciliaciones, se agrega
  una tabla con RLS por organizacion.
- **Sin servicios externos ni LLM.** Todo el parseo y cruce es deterministico y local (Python + `openpyxl`).
- **Permiso `cases:read`.** No se crea un permiso nuevo para no abrir una migracion que choque con la numeracion
  del PR 12 (0021/0022). Cuando ese PR se integre, se puede separar en `expenses:reconcile` con una migracion.
- **Auditoria.** Cada ejecucion y cada exportacion quedan en `audit_logs` (`reconciliation.run`,
  `reconciliation.exported`) con el SHA-256 de cada archivo, la tolerancia y los conteos; nunca el contenido.
- **Montos en `Decimal`.** La API los devuelve como texto (`"125000"`) para no perder exactitud.

## Archivos

| Ruta | Contenido |
|---|---|
| `backend/app/modules/reconciliation/schemas.py` | Contrato de datos (Pydantic). |
| `backend/app/modules/reconciliation/parsing.py` | Lectura de `.xlsx`, deteccion del encabezado y normalizacion. Funciones puras. |
| `backend/app/modules/reconciliation/engine.py` | Cruce por siniestro, estados, alertas y KPIs. Funcion pura. |
| `backend/app/modules/reconciliation/export.py` | Exportacion `.xlsx` (varias hojas) y `.csv`. |
| `backend/app/modules/reconciliation/router.py` | Endpoints, limites, permisos y auditoria. |
| `frontend/app/(app)/reconciliation/page.tsx` | Carga dual, KPIs, tabla con filtros, detalle y exportacion. |
| `frontend/lib/reconciliation.ts` | Tipos y filtrado/busqueda (funciones puras con pruebas). |

## API

`POST /api/v1/reconciliation/notification-expenses` (multipart)
- `notifications`: archivo de gastos de notificacion (`.xlsx`).
- `payments`: archivo de pagos/recuperos (`.xlsx`).
- `tolerance`: opcional, CLP, `>= 0`, por defecto `0`.
- Respuesta `200`: `ReconciliationResult` (ver `schemas.py`).
- Errores `422` con `detail = {"code": ..., "source": "notifications"|"payments", ...}`:
  `invalid_file` (no es un `.xlsx` legible), `file_too_large`, `header_not_found` (con `missing` = columnas que
  faltan), `too_many_rows`, `invalid_tolerance`.

`POST /api/v1/reconciliation/notification-expenses/export?format=xlsx|csv` (mismo multipart): descarga el
resultado. `xlsx` lleva las hojas Resumen, Conciliacion, Notificaciones, Pagos y Filas omitidas; `csv` es la hoja
Conciliacion (UTF-8 con BOM, separador `;`, como la abre Excel en Chile).

## Lectura y normalizacion

- **Hoja.** Se prefiere `Hoja1` (notificaciones) y `Export` (pagos); si no existe, se usa la primera hoja cuyo
  encabezado se encuentre. Solo se lee la primera hoja valida.
- **Encabezado dinamico.** Se recorren las primeras 50 filas buscando una que contenga las columnas obligatorias
  (comparadas sin tildes, sin mayusculas y con espacios colapsados). Notificaciones exige `SINIESTRO` y `MONTO`;
  pagos exige `NUMERO SINIESTRO` y `MONTO DEL CHEQUE`. Las demas columnas son opcionales.
- **Siniestro (`claim_id`).** Numeros enteros o decimales integrales pasan a texto sin `.0`; texto se limpia de
  espacios y de un `.0` final; mayusculas. Si es solo digitos se quitan los ceros a la izquierda, porque Excel los
  pierde al guardar el numero como celda numerica y el otro archivo puede tenerlo como texto.
  Filas sin siniestro, o cuyo siniestro repite el titulo de la columna o dice TOTAL, se omiten y se informan en
  `skipped` con su numero de fila y motivo. Filas completamente vacias se omiten sin informar.
- **Montos.** Numeros tal cual. Texto: se quitan `$`, `CLP` y espacios; `1.234.567` y `1,234,567` son miles;
  `1.234,50` y `1,234.50` usan el ultimo separador como decimal; `(1.000)` o `-1.000` es negativo. Un monto
  ilegible queda `null`, no suma, y marca el siniestro con `MONTO_INVALIDO`.
- **Fechas.** Celdas fecha, serial de Excel o texto `dd-mm-aaaa`, `dd/mm/aaaa`, `aaaa-mm-dd`. Si no se reconoce,
  queda `null` y el texto original en `*_raw`.
- **PAGO.** `SI`/`SÍ` -> `SI`; `OK` -> `OK`; vacio o `SIN MARCA` -> `SIN_MARCA`; cualquier otro valor -> `OTRO`
  (se conserva el original en `paid_raw`).
- **DESCRIPT.** Mayusculas, sin tildes, espacios colapsados; cada palabra se corrige contra un vocabulario corto
  (`REEMBOLSO`, `RECUPERO`, `HONORARIO`, `DEFENSA`, `INDEMNIZACION`, ...) con similitud >= 0,8, y plurales a singular.
  Si el resultado es un concepto conocido (`REEMBOLSO`, `REEMBOLSO RECUPERO`, `HONORARIO RECUPERO`,
  `HONORARIO DEFENSA`, `INDEMNIZACION DEFENSA`) se usa ese; si no, el texto normalizado. El original queda en
  `description_raw`.

## Reglas de cruce

Por cada `claim_id` presente en cualquiera de los dos archivos:
- `notifications_total` = suma de `MONTO` validos; `payments_total` = suma de `MONTO DEL CHEQUE` validos (todos los
  conceptos); `difference = payments_total - notifications_total`.
- Estado:
  - en ambos y `|difference| <= tolerancia` -> `CONCILIADO`;
  - en ambos y fuera de tolerancia -> `DIFERENCIA_MONTO`;
  - solo en notificaciones -> `SOLO_NOTIFICACIONES` (con `paid_marks` para distinguir `SI`/`OK` de `SIN_MARCA`);
  - solo en pagos -> `SOLO_PAGOS`.
- Alertas (`flags`): `MULTIPLES_NOTIFICACIONES` (mas de una fila), `MULTIPLES_PAGOS` (mas de un cheque/concepto),
  `POSIBLE_DUPLICADO` (dos notificaciones con mismo monto, fecha y ROL, o dos pagos con el mismo numero de
  documento y monto), `MONTO_INVALIDO`, `PAGO_MARCADO_SIN_RESPALDO` (solo en notificaciones con `SI`/`OK`).
- KPIs: siniestros por estado, solo-notificaciones marcadas y sin marca, sumas de ambos archivos, suma de
  `MONTO AFECTO` (informativa) y diferencia neta (`payments_amount - notifications_amount`).
- Orden de la tabla: `DIFERENCIA_MONTO`, `SOLO_NOTIFICACIONES`, `SOLO_PAGOS`, `CONCILIADO`; dentro, por
  `|difference|` descendente y luego `claim_id`.

## Limites y seguridad

- Cada archivo hasta 10 MB y 20.000 filas de datos; solo `.xlsx` (zip OOXML). `openpyxl` en modo solo lectura y
  `defusedxml` (ya en dependencias) contra XML malicioso.
- Exportacion: los textos que empiezan con `=`, `+`, `-`, `@` se escriben como texto (no formula) en `.xlsx` y con
  un apostrofo inicial en `.csv`, para evitar inyeccion de formulas.
- El resultado es una ayuda de revision: no marca pagos como confirmados ni modifica expedientes.

## Guía de uso

1. En el menú lateral, **Conciliación de gastos** (requiere el permiso `cases:read`).
2. Subir dos archivos `.xlsx`:
   - **Gastos de notificación** (`Hoja1` o la primera hoja válida). Obligatorias: `SINIESTRO`, `MONTO`. Opcionales: `CIA`, `CARPETA`, `JUZGADO`, `ROL`, `FECHA ENVIO`, `PAGO`.
   - **Pagos / recuperos** (`Export` o la primera hoja válida). Obligatorias: `NUMERO SINIESTRO`, `MONTO DEL CHEQUE`. Opcionales: `NOMBRE`, `RUT`, `FECHA DE PAGO`, `MONTO AFECTO`, `NUMERO DOCUMENTO`, `DESCRIPT`.
3. Indicar la **tolerancia** en CLP (por defecto 0). La diferencia es `pagos - notificaciones` por siniestro; si su valor absoluto supera la tolerancia, el siniestro no queda conciliado.
4. Pulsar **Conciliar**. Estados:
   - **Conciliado**: aparece en ambos archivos y la diferencia está dentro de la tolerancia.
   - **Con diferencia**: aparece en ambos, pero la diferencia supera la tolerancia.
   - **Solo notificaciones**: hay gasto notificado sin pago. Se distingue la marca de pago: `SI`/`OK` o sin marca.
   - **Solo pagos**: hay pago sin notificación registrada.
5. Alertas: varias notificaciones, varios pagos, posible duplicado (mismo monto, fecha y ROL, o mismo documento y monto), monto ilegible y marcado pagado sin respaldo. El filtro "Solo con alertas" las acota.
6. Al hacer clic en un siniestro se abre el panel de detalle con cada notificación y cada pago, con su fila de origen, el monto y la descripción originales.
7. Descargas: Excel (hojas Resumen, Conciliacion, Notificaciones, Pagos y Filas omitidas) o CSV (solo Conciliacion, separador `;`, UTF-8 con BOM).
8. Filas omitidas: sin numero de siniestro, o que repiten el titulo o dicen TOTAL. Se listan con su fila y motivo. Las filas completamente vacias se omiten sin informar.
9. Los archivos no se guardan: se procesan en memoria y la exportacion los vuelve a enviar. El resultado es una ayuda de revision: no marca pagos como confirmados ni modifica expedientes.
