"""indices para volumen alto: panel de expedientes y actividad reciente

Revision ID: 0014
Revises: 0013

Medido con 20.000 expedientes y 500.000 filas de auditoria: la consulta de actividad reciente pasaba de 49 ms a
0,4 ms cuando la entidad es poco frecuente, y el conteo del panel de 11 ms a 3 ms (solo indice).
"""
import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index("ix_audit_org_entity_id", "audit_logs", ["organization_id", "entity", sa.text("id DESC")])
    op.create_index("ix_cases_org_state_materia", "legal_cases", ["organization_id", "admin_state", "materia"])
    op.drop_index("ix_cases_org_state", table_name="legal_cases")


def downgrade() -> None:
    op.create_index("ix_cases_org_state", "legal_cases", ["organization_id", "admin_state"])
    op.drop_index("ix_cases_org_state_materia", table_name="legal_cases")
    op.drop_index("ix_audit_org_entity_id", table_name="audit_logs")
