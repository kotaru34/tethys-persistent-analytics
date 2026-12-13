#!/usr/bin/env bash
# Build a local candidate. Never starts or replaces a production container.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
work="${1:?Usage: bash scripts/build-preview.sh NEW_WORK_DIRECTORY [LOCAL_IMAGE_TAG]}"
tag="${2:-tethys-owui:0.14.0-cp07-preview}"
upstream=f8e9e6cef585b4bb83029d717ac4bef47ddb2a28
if [[ -e "$work" ]]; then echo "Work directory must not exist" >&2; exit 1; fi
mkdir -p "$work"
work="$(cd "$work" && pwd)"
git clone --depth=1 --branch v0.14.0 https://github.com/open-webui/open-webui.git "$work/upstream"
[[ "$(git -C "$work/upstream" rev-parse HEAD)" == "$upstream" ]] || { echo "Unexpected upstream commit" >&2; exit 1; }
python3 "$root/patch_v2.py" "$work/upstream" "$work/overlay"
cp -a "$work/overlay/." "$work/upstream/"
python3 -m compileall -q "$work/overlay"
revision="$(git -C "$root" rev-parse HEAD)"
[[ -z "$(git -C "$root" status --porcelain --untracked-files=normal)" ]] || { echo "Build requires clean repository" >&2; exit 1; }
docker build --build-arg USE_SLIM=true --build-arg USE_CUDA=false --build-arg USE_OLLAMA=false \
  --label "org.opencontainers.image.revision=$revision" \
  --label "org.tethys.openwebui.revision=$upstream" \
  -t "$tag" "$work/upstream"
docker image inspect "$tag" --format '{{.Id}}'
echo "Candidate built; no deployment performed."
