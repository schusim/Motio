-- Run after schema.sql. Only the PostgREST container needs login credentials.
\getenv password POSTGREST_DB_PASSWORD
BEGIN;

SELECT 'CREATE ROLE anon NOLOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'anon') \gexec

SELECT 'CREATE ROLE ingestion NOLOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ingestion') \gexec

SELECT format('CREATE ROLE authenticator NOINHERIT LOGIN PASSWORD %L', :'password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticator') \gexec

-- Keep the password in sync on existing volumes (e.g. after a .env change).
SELECT format('ALTER ROLE authenticator WITH LOGIN PASSWORD %L', :'password')
WHERE EXISTS (SELECT FROM pg_roles WHERE rolname = 'authenticator') \gexec

GRANT anon, ingestion TO authenticator;
GRANT USAGE ON SCHEMA public TO anon, ingestion;

-- Clear old grants, including anonymous device registration on existing volumes.
REVOKE ALL ON public.device, public.sensor, public.measurement, public.error, public.config FROM anon, ingestion;
GRANT SELECT ON public.device, public.sensor, public.measurement, public.error TO anon;
GRANT SELECT, INSERT ON public.device, public.sensor, public.measurement, public.error, public.config TO ingestion;
COMMIT;
