-- Rol de la aplicacion: sin superusuario ni BYPASSRLS, para que las politicas de aislamiento le apliquen.
-- Solo para desarrollo; en produccion usar una contrasena propia y gestionada como secreto.
DO $$ BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'orbit_app') THEN
        CREATE ROLE orbit_app LOGIN PASSWORD 'orbit_app_dev' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
    END IF;
END $$;
