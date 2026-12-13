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
builder="${TETHYS_BUILDER:-auto}"
case "$builder" in
  auto)
    if [[ "${DOCKER_BUILDKIT:-}" == 0 ]] || ! docker buildx version >/dev/null 2>&1; then
      builder=legacy
    else
      builder=buildkit
    fi ;;
  legacy|buildkit) ;;
  *) echo "Invalid TETHYS_BUILDER" >&2; exit 1 ;;
esac
dockerfile="$work/upstream/Dockerfile"
if [[ "$builder" == legacy ]]; then
  [[ "$(uname -m)" == x86_64 ]] || { echo "Legacy fallback is native amd64 only" >&2; exit 1; }
  dockerfile="$work/upstream/Dockerfile.tethys-legacy"
  python3 "$root/ops/legacy_dockerfile.py" "$work/upstream/Dockerfile" "$dockerfile"
  export DOCKER_BUILDKIT=0
else
  export DOCKER_BUILDKIT=1
fi
echo "TETHYS_BUILDER=$builder"
docker build -f "$dockerfile" --build-arg UID=0 --build-arg GID=0 --build-arg USE_SLIM=true --build-arg USE_CUDA=false --build-arg USE_OLLAMA=false \
  --build-arg "BUILD_HASH=$revision" --build-arg BUILD_CHANNEL=tethys \
  --label "org.opencontainers.image.revision=$revision" \
  --label "org.tethys.openwebui.revision=$upstream" \
  -t "$tag" "$work/upstream"
docker image inspect "$tag" --format '{{.Id}}'
echo "Candidate built; no deployment performed."
