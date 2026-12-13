"""Exact OWUI v0.14.0 native amd64 legacy-builder compatibility.

Do not change dependencies or runtime settings. Replace only BuildKit-specific
syntax and use the original root UID/GID for COPY ownership.
"""
import argparse
import hashlib
from pathlib import Path
EXPECTED="63afcd5040c1dfc9637f6651476479870acacc0c"
UV="ghcr.io/astral-sh/uv:0.12.10"
FRONTEND="FROM --platform=$BUILDPLATFORM node:22-alpine3.20 AS build"
MOUNT="RUN --mount=from="+UV+",source=/uv,target=/bin/uv"
def git_blob(data):
    return hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()
def transform(data):
    if git_blob(data)!=EXPECTED:raise ValueError("unsupported upstream Dockerfile")
    s=data.decode()
    if s.count(FRONTEND)!=1 or s.count(MOUNT)!=1:raise ValueError("unexpected build anchors")
    s=s.replace(FRONTEND,"FROM "+UV+" AS tethys_uv\n\nFROM node:22-alpine3.20 AS build")
    s=s.replace(MOUNT,"COPY --from=tethys_uv /uv /bin/uv\nRUN")
    # Legacy builder variable expansion in COPY --chown varies by version.
    # This fallback is strictly the upstream root (UID=GID=0) build.
    s=s.replace("COPY --chown=$UID:$GID","COPY --chown=0:0")
    if "--platform=$BUILDPLATFORM" in s or "RUN --mount=" in s:raise ValueError("unhandled BuildKit syntax")
    return s
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("source",type=Path);p.add_argument("output",type=Path)
    a=p.parse_args()
    result=transform(a.source.read_bytes())
    with a.output.open("x") as f:f.write(result)
if __name__=="__main__":main()
