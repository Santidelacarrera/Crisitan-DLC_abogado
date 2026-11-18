"""row level security por organizacion

Revision ID: 0008
Revises: 0007

El rol de la aplicacion (orbit_app) no es propietario ni superusuario, por lo que las politicas se le aplican.
Sin organizacion fijada en la transaccion (app.org_id vacio) no ve ninguna fila.
"""
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

APP_ROLE = "orbit_app"

# Tablas con organization_id propio.
DIRECT = [
    "roles", "users", "clients", "counterparties", "courts", "legal_cases", "case_movements",
    "private_notes", "documents", "document_extractions", "document_chunks", "calendar_events",
    "tasks", "notifications", "judicial_queries", "judicial_snapshots", "judicial_movements",
]
# Tablas hijas: heredan la visibilidad de su tabla padre (que ya tiene RLS).
CHILD = {
    "role_permissions": ("roles", "role_id"),
    "user_roles": ("users", "user_id"),
    "case_access": ("legal_cases", "case_id"),
    "case_parties": ("legal_cases", "case_id"),
    "password_reset_tokens": ("users", "user_id"),
}


def upgrade() -> None:
    op.execute("""
        CREATE FUNCTION app_org() RETURNS integer LANGUAGE sql STABLE AS
        $$ SELECT nullif(current_setting('app.org_id', true), '')::integer $$
    """)
    op.execute("""
        CREATE FUNCTION app_system() RETURNS boolean LANGUAGE sql STABLE AS
        $$ SELECT coalesce(current_setting('app.system', true), '') = 'on' $$
    """)

    for table in DIRECT:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} "
            f"USING (organization_id = app_org() OR app_system()) "
            f"WITH CHECK (organization_id = app_org() OR app_system())"
        )

    op.execute("ALTER TABLE organizations ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant ON organizations USING (id = app_org() OR app_system()) "
               "WITH CHECK (id = app_org() OR app_system())")

    # Los intentos de login fallidos se registran sin organizacion; esas filas no las ve ningun tenant.
    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute("CREATE POLICY tenant_read ON audit_logs FOR SELECT USING (organization_id = app_org() OR app_system())")
    op.execute("CREATE POLICY tenant_write ON audit_logs FOR INSERT "
               "WITH CHECK (organization_id = app_org() OR organization_id IS NULL OR app_system())")

    for table, (parent, column) in CHILD.items():
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant ON {table} "
            f"USING (EXISTS (SELECT 1 FROM {parent} p WHERE p.id = {table}.{column})) "
            f"WITH CHECK (EXISTS (SELECT 1 FROM {parent} p WHERE p.id = {table}.{column}))"
        )

    op.execute(f"""
        DO $$ BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
                GRANT USAGE ON SCHEMA public TO {APP_ROLE};
                GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE};
                GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE};
                GRANT EXECUTE ON FUNCTION app_org(), app_system() TO {APP_ROLE};
                ALTER DEFAULT PRIVILEGES IN SCHEMA public
                    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE};
                ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE};
            ELSE
                RAISE NOTICE 'El rol {APP_ROLE} no existe: crealo y concede privilegios antes de usar la aplicacion.';
            END IF;
        END $$
    """)


def downgrade() -> None:
    for table, _ in CHILD.items():
        op.execute(f"DROP POLICY IF EXISTS tenant ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP POLICY IF EXISTS tenant_read ON audit_logs")
    op.execute("DROP POLICY IF EXISTS tenant_write ON audit_logs")
    op.execute("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY")
    for table in ["organizations", *DIRECT]:
        op.execute(f"DROP POLICY IF EXISTS tenant ON {table}")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
    op.execute("DROP FUNCTION app_system()")
    op.execute("DROP FUNCTION app_org()")
