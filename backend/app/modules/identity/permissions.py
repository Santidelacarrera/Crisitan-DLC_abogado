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
    "data:erase",
]

# Decision del titular (2026-12-03): la secretaria tiene los mismos permisos que el abogado.
# La separacion de funciones queda en la auditoria, no en los permisos.
DEFAULT_ROLES = {
    "abogado_principal": ALL_PERMISSIONS,
    "secretaria": ALL_PERMISSIONS,
}
