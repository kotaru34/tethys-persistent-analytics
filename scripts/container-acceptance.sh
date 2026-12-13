#!/usr/bin/env bash
# GitHub runner only; all state is disposable. Uses the exact upstream main
# during bootstrap, then the untouched candidate for live acceptance.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
build="${1:?build directory required}"
tag="${2:-tethys-owui:ci}"
work="$(mktemp -d)"
name="tethys-ci-$RANDOM"
provider=""
cleanup(){
  docker logs "$name" > "$work/container.log" 2>&1 || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  [[ -z "$provider" ]] || kill "$provider" 2>/dev/null || true
  if [[ "${1:-0}" != 0 ]]; then tail -n 100 "$work/container.log" || true; fi
  rm -rf "$work"
}
trap 'cleanup $?' EXIT
mkdir "$work/data"
git -C "$build/upstream" show HEAD:backend/open_webui/main.py > "$work/upstream-main.py"
chmod 644 "$work/upstream-main.py"
secret="$(python -c 'import secrets;print(secrets.token_hex(32))')"
python "$root/tests/mock_provider.py" > "$work/provider.log" 2>&1 &
provider=$!
opts=(--name "$name" --network host -v "$work/data:/app/backend/data"
      -e HOST=127.0.0.1 -e PORT=18080 -e OFFLINE_MODE=true -e ENABLE_OLLAMA_API=false
      -e ENABLE_OPENAI_API=true -e OPENAI_API_BASE_URLS=http://127.0.0.1:18081/v1
      -e OPENAI_API_KEYS=ci-only -e WEBUI_SECRET_KEY="$secret" -e ENABLE_ADMIN_ANALYTICS=true
      -e BYPASS_MODEL_ACCESS_CONTROL=true -e 'TETHYS_INCLUDE_USAGE_MODELS=["tethys-ci-model"]')
ready(){
  for i in $(seq 1 90); do
    if curl -fsS http://127.0.0.1:18080/health >/dev/null 2>&1; then return; fi
    if [[ "$(docker inspect -f '{{.State.Running}}' "$name" 2>/dev/null)" != true ]]; then return 1; fi
    sleep 2
  done
  return 1
}
# Bootstrap with exact upstream main (no custom lifespan guard).
docker run -d "${opts[@]}" -v "$work/upstream-main.py:/app/backend/open_webui/main.py:ro" "$tag"
ready
python - <<'PY'
import json,urllib.request
def post(path,body,token=None):
    h={"Content-Type":"application/json"}
    if token:h["Authorization"]="Bearer "+token
    req=urllib.request.Request("http://127.0.0.1:18080"+path,data=json.dumps(body).encode(),headers=h)
    return json.load(urllib.request.urlopen(req,timeout=30))
a=post("/api/v1/auths/signup",{"name":"Fixture Admin","email":"admin@example.test","password":"Fixture-Only-Password42!"})
post("/api/v1/auths/add",{"name":"Fixture User","email":"user@example.test","password":"Fixture-Only-Password42!","role":"user"},a["token"])
PY
docker stop "$name" >/dev/null
docker rm "$name" >/dev/null
# Run cutover inside the image as root, against the disposable volume only.
docker run --rm --entrypoint python -v "$work/data:/fixture" -v "$root/open_webui_extension:/tmp/open_webui_extension:ro" \
  -e PYTHONPATH=/tmp "$tag" -m open_webui_extension.cutover /fixture/webui.db --backup /fixture/backup.db --offline-confirmed
docker run -d "${opts[@]}" "$tag"
ready
python "$root/tests/container_acceptance.py"
