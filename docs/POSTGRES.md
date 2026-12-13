# PostgreSQL preview
CP06 adds a transactional offline cutover for OWUI's PostgreSQL database
(public schema only). Requires PostgreSQL 15+ for tested deployment, psycopg 3
and an existing initialized OWUI DB. Do not point CI at production.
Stop all OWUI writers, take a complete pg_dump and verify a restore to a
separate test DB. With a dedicated migration connection, set
TETHYS_MIGRATION_DSN privately and run
`python -m open_webui_extension.postgres --offline-confirmed --backup-verified`.
The flags are operator assertions; the script does not perform the backup.
Triggers retain only content-free metadata; the cutover freezes legacy tokens
once. PostgreSQL uses per-account transaction advisory locks for reset, capture
and retention triggers. A late finalize cannot recreate a deleted event.
The startup guard checks the expected schema and enabled triggers.
GPU storage remains a separate local SQLite ledger; this is support for the
OWUI PostgreSQL database, not distributed GPU collection. A remote PostgreSQL
energy backend would be a separate feature. No real user database was accessed.

## CP07 guarded backup and migration
Use `python -m ops.pg_maintenance migrate /private/new-backup.dump --scratch EMPTY_SCRATCH_DB --scratch-confirmed-empty --offline-confirmed`
with private libpq PG* environment and PostgreSQL client tools of a suitable
version. Requires a separate precreated empty scratch DB on the same selected
server. The archive is checked and actually restored before activation; chat
and message counts must match. This does not verify external attachments or
all possible PostgreSQL objects, and the operator must stop other writers.
Never restore a historical archive over the live database. For existing
installations, the backup contains the analytics tables as well.

Use pg_dump and pg_restore of the same major version as the target server. The maintenance tool refuses mismatched clients and archives before migration.
