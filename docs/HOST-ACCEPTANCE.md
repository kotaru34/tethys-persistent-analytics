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
