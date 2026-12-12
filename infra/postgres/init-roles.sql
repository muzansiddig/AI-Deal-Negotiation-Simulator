-- Create dedicated non-superuser application role so PostgreSQL Row-Level Security (RLS) is strictly enforced.
-- Migrations run as the owner role (nexa_admin); the FastAPI runtime connects as nexa_app (NOBYPASSRLS).
DO $$
BEGIN
  IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'nexa_app') THEN
    CREATE ROLE nexa_app LOGIN PASSWORD 'nexa_app_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
END
$$;

GRANT CONNECT ON DATABASE nexanegotiation TO nexa_app;
GRANT USAGE ON SCHEMA public TO nexa_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nexa_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO nexa_app;
