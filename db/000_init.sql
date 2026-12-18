-- 000_init.sql - tworzy uzytkownikow i bazy dla n8n i oferty.
-- Wykonywany jako user `postgres` w bazie `postgres` przy pierwszym starcie kontenera.

-- User dla n8n (oddzielny, zeby ograniczyc uprawnienia)
CREATE USER n8n WITH PASSWORD 'n8n-demo';
CREATE DATABASE n8n OWNER n8n;
GRANT ALL PRIVILEGES ON DATABASE n8n TO n8n;

-- User dla aplikacji ofert (schemat + dane demo w 001/002 ida tu)
CREATE USER oferty WITH PASSWORD 'oferty-demo';
CREATE DATABASE oferty OWNER oferty;
GRANT ALL PRIVILEGES ON DATABASE oferty TO oferty;
