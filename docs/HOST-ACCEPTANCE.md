# CP08 host acceptance
Do not deploy until the exact candidate has passed all CI. First run the
read-only inventory on the actual Docker/GPU host:
`python3 -m ops.host_preflight` from a checked-out revision. If Docker access
is denied, use the local Docker-authorized account (or sudo only if needed).
If discovery misses OWUI, pass --container with its exact name.
The output contains selected mount paths and GPU UUIDs, not secrets or
DATABASE_URL. Share only in the authorized private conversation, not GitHub.

Use the inventory to choose the correct path: standard Compose + SQLite,
PostgreSQL, or a separately reviewed deployment. Confirm the GPU model IDs
and volume ownership privately. No assumptions about the production DB engine,
container name, data volume or ingress. Preserve the existing custom theme,
MCP configuration, auth and provider endpoints. Verify full data-volume backup
and database snapshot before cutover. Retain the previous image.

## Acceptance checklist after installation
- Confirm health, login, existing chats, folders, archive and custom theme.
- Check normal model and MCP calls. Verify NInfer usage/timing counters with
  both streaming and nonstreaming requests and a controlled temporary chat.
- Create a clearly disposable chat, record its token/message totals, delete
  only that chat and confirm native lifetime totals do not decrease.
- Check a regeneration, interruption and background generation. Distinguish
  missing counters from measured zero. Do not reset a real user's statistics.
- Test ordinary-user scope and admin account selection with test accounts.
- Start the independent collector and verify freshness via ops.energy_health.
  Compare physical energy against an independent NVML counter difference or
  power readings; inspect baseline, coverage and unassigned energy.
- Check an idle interval, one request and two overlapping requests. Verify
  board energy conservation; account allocation is estimated, not a physical
  per-user meter. Stop/restart OWUI in an authorized window and confirm
  collector continues.
- Confirm native charts under the actual desktop/mobile theme.
- Record only sanitized PASS/FAIL and measured aggregates privately. No real
  prompts, tokens, credentials or user IDs in public CI or issues.

If any critical check fails, keep ingress isolated and preserve the current
state and backup. Do not blindly restore a historical DB over new writes.

## Standalone Docker (no Compose)
Use `sudo python3 -m ops.docker_standalone preflight --container open-webui`.
Reports network mode, published ports, mount destinations, relevant writable
layer changes, disk availability and configured model IDs (no model params).
Do not publish the output. The activation helper currently accepts a single
bridge/default/host network, the standard writable SQLite data mount and the
pinned upstream image. Unknown networking, anonymous mount differences or
application layer changes require review before any stop.
It stages a stopped candidate through the local Docker API, compares effective
configuration, stops the old container, disables its automatic restart,
archives the full data volume (tar with ACL/xattr metadata), takes a verified
SQLite snapshot, migrates, renames and starts the candidate. The original
container and image remain for recovery. No secrets are written to the
deployment record. Both ingress and other writers must be isolated by the
operator. On failure it does not restore an older DB or auto-start the old
container. Existing analytics installations need an upgrade-specific procedure.
Do not activate before the standalone Docker CI rehearsal passes.

Docker's diff reports changed ancestor directories when Python writes its
runtime bytecode cache. The guard ignores recognized CPython .pyc entries
under __pycache__ and their changed ancestors; actual source/frontend changes,
deletions and unfamiliar cache files remain blockers. The preflight separately
reports possible system-layer additions under /usr/local and /opt for review.

## Local static asset preservation
OWUI v0.14.0 regenerates its backend static directory from /app/build/static
on startup. Known static files are checked by SHA-256 against the candidate
source. Only differing approved files are copied to a private local image
layer; the compiled frontend and Python backend stay unchanged. Use
`python -m ops.static_assets --container open-webui --base BASE_TAG --tag LOCAL_TAG`
after building the base candidate. No static assets are uploaded to GitHub.
Activation compares the actual old served files and new source files both
before and after stopping the old container. Unknown files, deleted files
and real system-library changes still block activation. Preserve upstream
license/branding requirements; this process retains existing local assets,
not a new branding customization. Verify theme behavior in browser after boot.
