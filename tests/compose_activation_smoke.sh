#!/usr/bin/env bash
# Real Docker Compose integration, isolated fixture. No production service.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tag="${1:-tethys-owui:ci}"
work="$(mktemp -d)"
project="tethys-activation-ci-$RANDOM"
old_tag="$project:old"
compose="$work/compose.json"
override="$work/override.json"
cleanup(){
  docker compose -f "$compose" -f "$override" logs --tail=40 2>/dev/null || true
  docker compose -f "$compose" -f "$override" down 2>/dev/null || docker compose -f "$compose" down 2>/dev/null || true
  docker image rm "$old_tag" >/dev/null 2>&1 || true
  sudo rm -rf -- "$work"
}
trap cleanup EXIT
mkdir "$work/data" "$work/energy"
# A minimal base image is derived from the exact candidate solely for this
# test. The fixture healthcheck avoids running a second OWUI server.
docker tag "$tag" "$old_tag"
# Make the prior image ID distinct without modifying the candidate.
printf 'FROM %s\nLABEL org.tethys.fixture.old=true\n' "$tag" | docker build -q -t "$old_tag" -f - "$work"
PYTHONPATH="$root" python - "$work" "$project" "$old_tag" <<'PY'
import json,sqlite3,sys
from pathlib import Path
from energy import store
p=Path(sys.argv[1])
with sqlite3.connect(p/"data/webui.db") as db:
    db.executescript("""CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,created_at INTEGER);
     CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT,user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);
     INSERT INTO chat VALUES('c','u','{}',1700000000);
     INSERT INTO chat_message VALUES('m','c','u','assistant','a',1700000000,'{"input_tokens":10}',NULL,NULL);""")
store.init(p/"energy/energy.db")
(p/"models.json").write_text('{"a":"GPU-abcd"}')
(p/"compose.json").write_text(json.dumps({"name":sys.argv[2],"services":{"owui":{
    "image":sys.argv[3],"entrypoint":["python","-c","import time;time.sleep(3600)"],
    "healthcheck":{"test":["CMD","python","-c","print('ok')"],"interval":"1s","timeout":"3s","retries":5},
    "volumes":[{"type":"bind","source":str(p/"data"),"target":"/app/backend/data"}]
}}}))
PY
PYTHONPATH="$root" python -m ops.compose_candidate --service owui --image "$tag" --energy-dir "$work/energy" --models-file "$work/models.json" --include-usage a --output "$override"
docker compose -f "$compose" up -d --no-build --pull never
revision="$(docker image inspect "$tag" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')"
args=(--compose "$compose" --override "$override" --service owui --db "$work/data/webui.db" --revision "$revision")
PYTHONPATH="$root" python -m ops.compose_activate preflight "${args[@]}"
PYTHONPATH="$root" python -m ops.compose_activate activate "${args[@]}" --backup "$work/backup.db" --maintenance-confirmed --timeout 90
PYTHONPATH="$root" python -m ops.sqlite_maintenance restore "$work/backup.db" "$work/restore.db"
python - "$work" <<'PY'
import sqlite3,sys
from pathlib import Path
p=Path(sys.argv[1])
with sqlite3.connect(p/"data/webui.db") as db:
    db.execute("DELETE FROM chat_message")
    assert db.execute("SELECT count(*) FROM tethys_usage_record").fetchone()[0]==1
with sqlite3.connect(p/"restore.db") as db:
    assert db.execute("SELECT count(*) FROM chat_message").fetchone()[0]==1
assert (p/"backup.db.deployment.json").is_file()
print("PASS: actual Compose preflight, migration, candidate health and separate rollback copy")
PY
