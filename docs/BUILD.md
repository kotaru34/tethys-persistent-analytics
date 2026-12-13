# Candidate image build
The preview targets the exact upstream v0.14.0 commit
f8e9e6cef585b4bb83029d717ac4bef47ddb2a28, and source overlays additionally verify
Git blob hashes. Keep upstream branding and license notices unchanged.
Build locally with `bash scripts/build-preview.sh /path/to/new-work-dir`.
The GitHub workflow builds a Slim candidate without publishing it or touching
any server. A later upgrade must explicitly review new upstream commits and
adapt the hashes/anchors, run tests and build again; never auto-apply to unknown
sources.

The candidate refuses to start without the SQLite or PostgreSQL cutover and required retention
triggers. For a fresh test database first initialize it using official OWUI
v0.14.0, stop that instance, back up and apply the offline cutover; then run
the candidate on that test volume. Do not mount production data into a CI
runner. A successful image build is not proof of end-to-end startup or GPU
acceptance. Keep the prior image and verified backups until a real migration
and rollback rehearsal has passed. Rolling back to an uninstrumented server
after cutover creates an accounting gap; reconciliation must be planned.

## Legacy Docker builder
The pinned upstream Dockerfile requires BuildKit automatic platform arguments
and RUN --mount. On native x86_64 hosts without the buildx plugin, the build
script automatically generates a hash-guarded legacy-compatible Dockerfile:
the same pinned uv image is a separate stage, and COPY transfers its binary
instead of RUN --mount. Dependencies and the Slim configuration are unchanged.
This fallback is restricted to the original root UID/GID and native amd64;
it does retain the uv binary in the image. No host package installation or
Docker daemon restart is performed. Set TETHYS_BUILDER=legacy to force this
path, or TETHYS_BUILDER=buildkit to require BuildKit. CI runs both builders
and the same acceptance tests. The original source Dockerfile stays intact.
