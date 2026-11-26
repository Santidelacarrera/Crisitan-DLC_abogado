"""permiso clients:export para atender solicitudes de acceso y portabilidad (Ley 21.719)

Revision ID: 0019
Revises: 0018
"""
from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("INSERT INTO permissions (code) VALUES ('clients:export') ON CONFLICT (code) DO NOTHING")
    # Las organizaciones existentes lo reciben en su rol de abogado; las nuevas, desde DEFAULT_ROLES.
    op.execute("""
        INSERT INTO role_permissions (role_id, permission_id)
        SELECT r.id, p.id FROM roles r, permissions p
        WHERE r.name = 'abogado_principal' AND p.code = 'clients:export'
        ON CONFLICT DO NOTHING
    """)


def downgrade() -> None:
    op.execute("DELETE FROM role_permissions WHERE permission_id IN (SELECT id FROM permissions WHERE code = 'clients:export')")
    op.execute("DELETE FROM permissions WHERE code = 'clients:export'")
