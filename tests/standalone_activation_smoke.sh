#!/usr/bin/env bash
# Real Docker API rehearsal; isolated fixture, no real user data.
set -euo pipefail
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
tag="${1:-tethys-owui:ci}"
work="$(mktemp -d)"
name="tethys-standalone-ci-$RANDOM"
old_tag="$name:old"
cleanup(){
  docker ps -aq --filter "name=$name" | xargs -r docker rm -f >/dev/null 2>&1 || true
  docker image rm "$name:custom" "$old_tag" >/dev/null 2>&1 || true
  sudo rm -rf -- "$work"
}
trap cleanup EXIT
mkdir "$work/data" "$work/energy"
upstream=f8e9e6cef585b4bb83029d717ac4bef47ddb2a28
printf 'FROM %s\nLABEL org.opencontainers.image.revision=%s\n' "$tag" "$upstream" | docker build -q -t "$old_tag" -f - "$work"
PYTHONPATH="$root" python - "$work" <<'PY'
import sqlite3,sys
from pathlib import Path
from energy import store
p=Path(sys.argv[1])
with sqlite3.connect(p/"data/webui.db") as db:
    db.executescript("""CREATE TABLE chat(id TEXT PRIMARY KEY,user_id TEXT,meta JSON,created_at INTEGER);
     CREATE TABLE chat_message(id TEXT PRIMARY KEY,chat_id TEXT,user_id TEXT,role TEXT,model_id TEXT,created_at INTEGER,usage JSON,meta JSON,output JSON);
     INSERT INTO chat VALUES('c','u','{}',1700000000);
     INSERT INTO chat_message VALUES('m','c','u','assistant','a',1700000000,'{"input_tokens":10}',NULL,NULL);""")
store.init(p/"energy/energy.db")
(p/"data/custom.js").write_text("fixture theme")
(p/"models.json").write_text('{"a":"GPU-abcd"}')
PY
docker run -d --name "$name" --restart unless-stopped --network bridge \
  -v "$work/data:/app/backend/data" -e TEST_SECRET=fixture-only \
  --health-cmd 'true' --health-interval 1s --health-timeout 3s \
  --entrypoint python "$old_tag" -c 'import time;time.sleep(3600)'
# Simulate a live customized static asset, preserve it in the source dir
# from which OWUI copies assets at startup.
docker exec "$name" sh -c 'printf "/* local fixture theme */" > /app/backend/open_webui/static/custom.css'
local_tag="$name:custom"
PYTHONPATH="$root" python -m ops.static_assets --container "$name" --base "$tag" --tag "$local_tag"
tag="$local_tag"
revision="$(docker image inspect "$tag" --format '{{index .Config.Labels "org.opencontainers.image.revision"}}')"
sudo env PYTHONPATH="$root" python3 -m ops.docker_standalone preflight --container "$name"
sudo env PYTHONPATH="$root" python3 -m ops.docker_standalone activate --container "$name" --image "$tag" --revision "$revision" \
  --energy-dir "$work/energy" --models-file "$work/models.json" --include-usage a \
  --backup-dir "$work/backup" --maintenance-confirmed --timeout 90
sudo python3 - "$work" <<'PY'
import sqlite3,sys,json,tarfile,subprocess
from pathlib import Path
p=Path(sys.argv[1]);record=json.loads((p/"backup/deployment.json").read_text())
def inspect(cid):
    return json.loads(subprocess.check_output(["docker","inspect",cid]))[0]
old=inspect(record["old_id"]);new=inspect(record["name"])
assert not old["State"]["Running"] and old["HostConfig"]["RestartPolicy"]["Name"]=="no"
assert new["State"]["Running"] and new["Image"]==record["candidate_image"]
assert subprocess.check_output(["docker","exec",record["name"],"cat","/app/build/static/custom.css"])==b"/* local fixture theme */"
assert "TEST_SECRET=fixture-only" in new["Config"]["Env"]
assert new["HostConfig"]["RestartPolicy"]["Name"]=="unless-stopped"
with tarfile.open(p/"backup/owui-data.tar") as t:
    assert t.extractfile("./custom.js").read()==b"fixture theme"
with sqlite3.connect(p/"data/webui.db") as db:
    db.execute("DELETE FROM chat_message")
    assert db.execute("SELECT count(*) FROM tethys_usage_record").fetchone()[0]==1
assert (p/"data/custom.js").read_text()=="fixture theme"
print("PASS: standalone Docker config, stopped rollback container, full volume backup and retained usage")
PY
