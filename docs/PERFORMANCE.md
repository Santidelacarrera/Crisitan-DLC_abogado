# Rendimiento

Mediciones reales de este repositorio, con sus limites. Reproducir: `bash infra/loadtest/run.sh [procesos] [concurrencia] [segundos]`
(servidor y generador en contenedores Linux; crea una base `orbit_load` aparte) y `scripts/profile_requests.py` para ver el costo por consulta.

## Condiciones

Un portatil con Docker Desktop (VM de 12 CPU y 6 GB), servidor, base de datos y generador de carga en la **misma maquina**, 300 expedientes y 300 clientes
sembrados, trafico sintetico: 45 % panel, 20 % listado de expedientes, 15 % busqueda de documentos, 10 % agenda, 5 % cliente nuevo, 5 % expediente nuevo.
No incluye carga de documentos ni OCR (es trabajo del worker, no de la API), ni mide el frontend ni la latencia de internet. Los numeros dependen de la maquina:
sirven para comparar antes y despues y para ver el orden de magnitud, no como garantia de capacidad.

## Resultados (20 usuarios concurrentes, 20 s, 0 errores)

| Configuracion | Peticiones/s | Lecturas p50 | Lecturas p95 | Escrituras p95 |
|---|---|---|---|---|
| 1 proceso, antes de optimizar | 46 | 340-430 ms | 500-650 ms | 2,1 s |
| 1 proceso, optimizado | 60 | 255-340 ms | 400-540 ms | 0,8 s |
| 4 procesos, antes de optimizar | 84 | 34-51 ms | 520-650 ms | 1,7-2,2 s |
| 4 procesos, optimizado (corrida A) | **193** | **51-76 ms** | **120-170 ms** | 1,1-1,5 s (no reproducido, ver abajo) |
| 4 procesos, optimizado (corrida B, repeticion) | 159 | 41-56 ms | 280-390 ms | 360-400 ms |
| 4 procesos, 60 usuarios concurrentes | 117 | 380-460 ms | 800-930 ms | 1,0-1,1 s |

## Que se encontro y que se hizo

- El costo estaba en la aplicacion, no en la base de datos (consultas de menos de 1 ms con estos volumenes). Cada peticion autenticada gastaba ~5 ms de pila HTTP,
  ~5,5 ms de autenticacion y ~1,5 ms por consulta adicional; el panel hacia 12 consultas.
- **Autenticacion:** el usuario, sus roles y sus permisos se cargan en una consulta (antes 3) y la organizacion de RLS se fija sin una ida y vuelta extra.
- **Panel:** de 7 consultas a 5 agrupando cifras por tema.
- **Middlewares:** reescritos como ASGI puro; `BaseHTTPMiddleware` es el mas lento de Starlette.
- **Pool de conexiones:** configurable (`DB_POOL_SIZE`, `DB_MAX_OVERFLOW`); antes estaba fijo en 15 por proceso.
- Con 20 usuarios simultaneos y un solo proceso la mediana de lectura era de ~300 ms: un solo proceso Python esta limitado por CPU. **Usar un proceso por nucleo.**

## Lo que no se resolvio

- **Escrituras:** una primera corrida dio p95 de 1,1-1,5 s y la documente como problema. Investigado despues: el disco no es el cuello (`pgbench`: commits de 1,5 ms con un cliente y 4,7 ms con 20 en paralelo), con solo escrituras el p95 es de 300 ms con 20 usuarios y 65 ms con 4, y al repetir la mezcla completa las escrituras quedaron en 360-400 ms, como las lecturas. El tail de 1 s no se reprodujo y se atribuye a ruido de la primera corrida (maquina compartida con el generador de carga). **Entre corridas hay una variacion de hasta 2x**: tomar las cifras como orden de magnitud.
- **Saturacion:** con mas usuarios concurrentes que procesos las peticiones hacen cola y la latencia sube de forma pareja en lecturas y escrituras (60 usuarios sobre 4 procesos: 117 peticiones/s): conviene mas procesos o cachear el panel antes de crecer.
- Sin particionado de `audit_logs`; con millones de filas se archivan las antiguas con `scripts/archive_audit.py` (ver DEPLOYMENT.md). El particionado no se hizo: con los indices actuales 500.000 filas no lo justifican. La busqueda de expedientes por texto (`ILIKE '%...%'`) recorre la tabla: 11 ms con 20.000 expedientes, y un indice trigram solo se justificaria con muchos mas.

## Volumen alto (`SCALE=1 bash infra/loadtest/run.sh 4 20 20`)

Siembra por SQL (`infra/loadtest/scale.sql`, datos ficticios) 20.000 expedientes, 3.000 clientes y 500.000 filas de auditoria.

| Version | Peticiones/s | Panel p50 / p95 |
|---|---|---|
| Sin volumen (referencia, misma sesion) | 166 | 150 / 240 ms |
| Con volumen, sin indices nuevos | 80 | 261 / 398 ms |
| Con volumen, migracion 0014 | 151 | 191 / 278 ms |

La migracion 0014 agrega `(organization_id, entity, id DESC)` en `audit_logs` (la actividad reciente del panel pasa de 49 a 0,4 ms cuando la entidad es poco frecuente) y reemplaza el indice de estado de expedientes por uno que incluye la materia, de modo que el conteo del panel se resuelve solo con el indice (11 a 3 ms). Misma variacion entre corridas que arriba: orden de magnitud.

## Orden de magnitud para dimensionar

Un estudio de 10 personas genera unas pocas peticiones por segundo en horas punta; la API con 4 procesos tiene un margen grande. Ajustar: procesos = nucleos de CPU, y
`procesos x (DB_POOL_SIZE + DB_MAX_OVERFLOW)` por debajo del `max_connections` de PostgreSQL (100 por defecto).
