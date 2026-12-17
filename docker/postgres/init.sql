-- =============================================================
-- PostgreSQL Initialisierungs-Script
-- KI-gestütztes Förderdaten-System · Technisches Konzept v1.0
--
-- Läuft automatisch beim ersten Container-Start.
-- =============================================================

-- pgvector + Hilfs-Extensions in der Hauptdatenbank aktivieren
\c foerderdb;
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Separate Datenbank für n8n-Workflows
CREATE DATABASE n8n
    WITH
    OWNER = foerder
    ENCODING = 'UTF8';

GRANT ALL PRIVILEGES ON DATABASE n8n TO foerder;

-- Separate Datenbank für Metabase-Interna (Dashboards, Fragen, Benutzer)
CREATE DATABASE metabase
    WITH
    OWNER = foerder
    ENCODING = 'UTF8';

GRANT ALL PRIVILEGES ON DATABASE metabase TO foerder;

\echo 'pgvector, uuid-ossp, pg_trgm aktiviert in foerderdb'
\echo 'n8n-Datenbank erstellt'
\echo 'metabase-Datenbank erstellt'
