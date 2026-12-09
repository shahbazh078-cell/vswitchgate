-- Run once as the postgres superuser:
--   Linux:   sudo -u postgres psql -f scripts/setup_postgres.sql
--   Windows: psql -U postgres -f scripts\setup_postgres.sql
-- Then put the same password into DATABASE_URL in .env.
-- (Replace CHANGE_ME_DB_PASSWORD below first. Do not commit the edited file.)

CREATE ROLE vswitch WITH LOGIN PASSWORD 'CHANGE_ME_DB_PASSWORD';
CREATE DATABASE vswitchgate OWNER vswitch;

-- PostgreSQL must listen on loopback only. In postgresql.conf:
--   listen_addresses = 'localhost'
--   port = 5432
-- Check it from psql:   SHOW listen_addresses;
-- Check it from shell:  ss -tlnp | grep 5432      (should show 127.0.0.1:5432 only)
