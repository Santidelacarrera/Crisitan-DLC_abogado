"""permiso data:erase para la supresion definitiva de clientes, expedientes y documentos (Ley 21.719)

Revision ID: 0021
Revises: 0020
"""
from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("INSERT INTO permissions (code) VALUES ('data:erase') ON CONFLICT (code) DO NOTHING")
    # Abogado y secretaria tienen los mismos permisos (decision del titular, 2026-12-03).
    op.execute("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r, permissions p
        WHERE r.name IN ('abogado_principal', 'secretaria') AND p.code = 'data:erase'
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'data:erase')")
    op.execute("DELETE FROM permissions WHERE code = 'data:erase'")
