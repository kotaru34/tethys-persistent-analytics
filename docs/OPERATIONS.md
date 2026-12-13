# CP07 operations (candidate; do not deploy before acceptance)
## Preconditions
The production configuration is not assumed. Inspect the existing deployment
privately (Compose project/service, image ID, exact DB engine and volume paths,
GPU UUID, exact OWUI model IDs, UID/GID). Record immutable image IDs and retain
the prior image. Do not copy Docker inspect output or environment secrets into
the public repo. Build a clean, revision-tagged Slim candidate with
scripts/build-preview.sh. For each new upstream version, review anchors and
hashes, run all CI and acceptance tests; unknown versions fail closed.

## Independent GPU collector
Install a clean checkout in /opt/tethys-analytics and create its venv with
nvidia-ml-py. Use a dedicated local user/group (or override User/Group to match
the existing container's effective filesystem UID). Make /var/lib/tethys-energy
writable by that identity; initialize energy.db with energy.collector --init
as that user, never overwrite an existing DB. The DB is mode 0600, so OWUI
must run as the same numeric UID or have suitable root access. WAL and SHM
require the whole directory mounted read-write. No network filesystem.
Copy deploy/tethys-energy@.service to /etc/systemd/system and deploy/gpu.env.example
to /etc/tethys-analytics/v100.env; set actual GPU UUID and idle policy.
Verify NVML permissions before enabling tethys-energy@v100.service. It runs
independently of OWUI; no GPU privilege or clock changes are needed.
Use python -m ops.energy_health /var/lib/tethys-energy/energy.db for freshness,
measured coverage, counter fraction and energy conservation. Low coverage
after startup is expected, missing intervals are not zero.

## Compose activation (SQLite only, one existing service)
Generate a private override with ops.compose_candidate. It preserves the
existing service settings, adds the energy directory mount and explicit model
mapping. Enable stream usage only for known compatible model IDs using
--include-usage. Supply a revision-tagged image; never latest/main.
Run ops.compose_activate preflight with --compose, --override, --service,
--db (actual host DB path), --revision (candidate repo commit). It checks the
current container, effective config, exact writable data mount and candidate
image labels. It does not expose environment values or change anything.
Before activate: block external ingress and all other writers, drain requests,
disable background producers if necessary, back up the full data volume
(including attachments/config) and keep the original Compose file. The tool
only backs up the SQLite database. Use activate with the same arguments,
--backup NEW_PRIVATE_PATH and --maintenance-confirmed. It stops only the
specified service, creates and verifies the DB snapshot, migrates, recreates
only that service and requires Docker health. The ingress remains blocked
until the operator checks actual Usage/Analytics and model inference. This
tool cannot verify external ingress isolation or absence of other writers.
Do not use it for docker run or a different database layout. PostgreSQL uses ops.pg_maintenance migrate: a verified custom-format archive,
a real restore into an explicitly named empty scratch database, matching
chat/message counts, and only then transactional cutover. Supply libpq PG*
settings privately; never pass a DSN on the command line. The scratch DB
remains for inspection; the tool never drops it. The restored rehearsal
skips ownership/ACL changes; the original archive retains them.

## Rollback
Never restore an old DB after admitting new writes: this would lose chats
and new analytics. The activation script stops the candidate on failure and
never replaces the live DB automatically. Use ops.sqlite_maintenance restore
BACKUP NEW_DB to verify a separate recovery copy. Before any restore, preserve
the current DB plus WAL/SHM via a fresh verified snapshot, verify all writers
are stopped and explicitly choose the recovery point. Restore/restart the
previous image only during isolated maintenance, with matching schema and
volume; retain current state for reconciliation. A post-cutover downgrade to
unmodified OWUI creates an accounting gap. Keep the collector running unless
the energy directory itself is under maintenance. Snapshot GPU ledger
separately with ops.sqlite_maintenance backup; its physical history is never
rolled back together with a chat DB.
