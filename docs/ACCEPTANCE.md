# Isolated full-server acceptance
The CI builds the pinned Slim candidate, then starts it with the original
upstream main.py mounted read-only for database bootstrap (no production
volumes). Two synthetic users are created via the native authentication API.
It stops the bootstrap server, runs the offline cutover on the disposable
SQLite volume and boots the unmodified candidate with the schema guard.
A local mock OpenAI provider emits deterministic NInfer-shaped usage and
timings. Real HTTP tests cover authenticated user/admin separation, nonstream
and SSE usage capture with include_usage, native lifetime tokens and account
reset. A deterministic energy fixture also checks the board total, idle
baseline, overlapping requests and user/admin visibility through actual HTTP.
This does not test the physical GPU, external services, actual NInfer,
all alternate routes or UI browser interactions. CI credentials are generated
locally and are only for disposable fixtures.
