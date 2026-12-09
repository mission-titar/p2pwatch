-- catalog.db, migration 0016: source_variants.contact_point takes the code's name, server.
-- RENAME COLUMN rewrites the schema, its triggers and CHECKs, and no row: no copy before it.

ALTER TABLE source_variants RENAME COLUMN contact_point TO server;
