# Persistent native usage: CP01
The message projection is independent of chat/message foreign keys. Offline
SQLite migration seeds existing chat_message metadata once and installs insert
and update triggers. The projection preserves usage counters, IDs, dates, roles,
model names and tool names, not chat content. The native aggregate adapter reads
this projection; detail/message methods still read live chats.
The generation-event observer preserves individual calls, including potential
regenerations and background calls, independently of messages. It is not yet
wired into production. Never sum the message and generation totals: historical
token baseline and actual future provider usage require a quiescent cutover and
deduplication/reconciliation. Keep conversation/message counts distinct from
inference request counts. Missing measurements are unknown, not zero.
Before deployment: verify DB engine, backup, source hashes and image digest;
exercise native user/admin scope, archived chats, bulk deletes, model/user
deletion, regeneration, temporary chats, retries, tools, background calls,
stream disconnects and privacy. Explicit per-account reset must prevent old
messages from being resurrected by later updates. No production migration is
authorized by this development code. Historical stats already deleted may only
be recovered from backups or independent telemetry. PostgreSQL support pending.
