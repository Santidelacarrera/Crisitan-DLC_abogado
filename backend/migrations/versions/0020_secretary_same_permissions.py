"""la secretaria recibe los mismos permisos que el abogado (decision del titular, 2026-12-03)

Revision ID: 0020
Revises: 0019
"""
from alembic import op

revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None

# Permisos que la secretaria tenia antes de esta migracion; el downgrade los restaura.
PREVIOUS_SECRETARY = [
    "clients:read",
    "clients:write",
    "cases:read",
    "cases:write",
    "documents:upload",
    "calendar:write",
]


def upgrade() -> None:
    op.execute("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r, permissions p
        WHERE r.name = 'secretaria'
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    codes = ", ".join(f"'{c}'" for c in PREVIOUS_SECRETARY)
    op.execute(f"""
        DELETE FROM role_permissions rp
        USING roles r, permissions p
        WHERE rp.role_id = r.id AND rp.permission_id = p.id
          AND r.name = 'secretaria' AND p.code NOT IN ({codes})
    """)
