-- Volumen grande sobre la organizacion de carga: 3000 clientes, 20000 expedientes y 500000 filas de auditoria (datos ficticios).
INSERT INTO clients (organization_id, name, status, created_at, updated_at)
SELECT 1, 'Cliente masivo ' || g, 'active', now(), now() FROM generate_series(1, 3000) g;

INSERT INTO legal_cases (organization_id, name, client_id, created_by_id, source_kind, admin_state, is_restricted, materia, rol, created_at, updated_at)
SELECT 1, 'Causa masiva ' || g, (SELECT min(id) FROM clients) + (g % 3000), 1, 'manual',
       (ARRAY['active','active','closed'])[1 + g % 3], false, (ARRAY['civil','familia','laboral'])[1 + g % 3],
       'C-' || g || '-2025', now() - (g || ' minutes')::interval, now()
FROM generate_series(1, 20000) g;

INSERT INTO audit_logs (organization_id, actor_id, action, entity, entity_id, created_at)
SELECT 1, 1, (ARRAY['case.updated','document.viewed','case.created','client.created'])[1 + g % 4],
       (ARRAY['case','document','case','client'])[1 + g % 4], (g % 20000)::text, now() - (g || ' seconds')::interval
FROM generate_series(1, 500000) g;

ANALYZE;
