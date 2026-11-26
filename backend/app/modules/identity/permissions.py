ALL_PERMISSIONS = [
    "users:manage",
    "audit:read",
    "integrations:manage",
    "judicial:query",
    "clients:read",
    "clients:write",
    "clients:export",
    "cases:read",
    "cases:write",
    "cases:approve",
    "documents:upload",
    "documents:approve",
    "calendar:write",
    "private_notes:write",
]

# La secretaria crea borradores y sube documentos; aprobar y notas privadas quedan reservadas al abogado.
SECRETARY_PERMISSIONS = [
    "clients:read",
    "clients:write",
    "cases:read",
    "cases:write",
    "documents:upload",
    "calendar:write",
]

DEFAULT_ROLES = {
    "abogado_principal": ALL_PERMISSIONS,
    "secretaria": SECRETARY_PERMISSIONS,
}
