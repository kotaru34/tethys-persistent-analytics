"""Read-only deployment inventory for Tethys Core.

No container starts, DB writes, credentials, raw Docker inspect or network
requests. Only explicit safe fields are emitted. Run on the Docker/GPU host.
"""
import argparse,csv,json,os,platform,shutil,subprocess
from pathlib import Path
from urllib.parse import urlsplit

def command(args,timeout=15):
    try:
        p=subprocess.run(args,capture_output=True,text=True,timeout=timeout,check=False)
        return p.stdout if p.returncode==0 else None
    except (OSError,subprocess.TimeoutExpired):return None

def database_kind(env):
    url=env.get("DATABASE_URL","")
    if not url:return "sqlite-default"
    scheme=url.split(":",1)[0].split("+",1)[0].lower()
    if scheme in ("postgresql","postgres"):return "postgresql"
    if scheme=="sqlite":return "sqlite"
    return "other"

def summarize(c):
    config=c.get("Config") or {};labels=config.get("Labels") or {}
    env=dict(s.split("=",1) for s in config.get("Env",[]) if "=" in s)
    kind=database_kind(env)
    data_dir=env.get("DATA_DIR") or "/app/backend/data"
    mounts=[]
    for m in c.get("Mounts",[]):
        dest=m.get("Destination")
        if dest not in (data_dir,"/app/backend/data","/var/lib/tethys-energy"):continue
        row={k:m.get(k) for k in ("Type","Source","Destination","RW","Name") if k in m}
        if kind.startswith("sqlite") and dest==data_dir and m.get("Source"):
            path=Path(m["Source"])/"webui.db"
            try:
                row["sqlite_file_present"]=path.is_file()
                if path.is_file():row["sqlite_bytes"]=path.stat().st_size
            except OSError:row["sqlite_file_present"]=None
        mounts.append(row)
    state=c.get("State") or {}
    return {"name":c.get("Name","").lstrip("/"),"image":config.get("Image"),
       "image_id":c.get("Image"),"running":state.get("Running"),
       "health":(state.get("Health") or {}).get("Status"),
       "container_user":config.get("User") or "default",
       "compose":{k:labels.get("com.docker.compose."+k) for k in ("project","service","project.working_dir","project.config_files")},
       "database_kind":kind,"default_data_dir":data_dir=="/app/backend/data",
       "default_sqlite_url":env.get("DATABASE_URL","") in ("","sqlite:////app/backend/data/webui.db"),
       "mounts":mounts,"energy_configured":bool(env.get("TETHYS_ENERGY_DB")),
       "instrumented_model_count":count_models(env.get("TETHYS_GPU_MODELS")),
       "image_revision":labels.get("org.opencontainers.image.revision"),
       "upstream_revision":labels.get("org.tethys.openwebui.revision")}

def count_models(raw):
    try:
        x=json.loads(raw or "{}")
        return len(x) if isinstance(x,dict) else None
    except (ValueError,TypeError):return None

def gpu_inventory():
    fields=["index","uuid","name","driver_version","power.draw","utilization.gpu","memory.used","memory.total"]
    raw=command(["nvidia-smi","--query-gpu="+",".join(fields),"--format=csv,noheader,nounits"])
    if raw is None:return {"available":False,"devices":[]}
    devices=[]
    for row in csv.reader(raw.splitlines(),skipinitialspace=True):
        if len(row)!=len(fields):continue
        item=dict(zip(fields,(x.strip() for x in row)))
        for key in ("power.draw","utilization.gpu","memory.used","memory.total"):
            try:item[key]=float(item[key])
            except (ValueError,TypeError):item[key]=None
        devices.append(item)
    return {"available":True,"devices":devices}

def collect(container=None):
    raw=command(["docker","ps","-aq","--no-trunc"])
    records=[]
    if raw is not None:
        ids=[container] if container else raw.split()
        for cid in ids:
            data=command(["docker","container","inspect",cid])
            if not data:continue
            for c in json.loads(data):
                cfg=c.get("Config") or {};labels=cfg.get("Labels") or {}
                identity=" ".join([c.get("Name",""),cfg.get("Image",""),labels.get("com.docker.compose.service","")]).lower()
                if container or any(x in identity for x in ("open-webui","open_webui","openwebui","owui")):
                    records.append(summarize(c))
    return {"format":1,"host":{"os":platform.system(),"arch":platform.machine(),
       "python":platform.python_version(),"uid":os.getuid(),"docker_access":raw is not None,
       "compose_available":command(["docker","compose","version"]) is not None,
       "systemd_available":shutil.which("systemctl") is not None},
       "owui_candidates":records,"nvidia":gpu_inventory(),
       "notes":["No environment values, database URLs, tokens or chat content emitted.",
                "Mount paths and GPU UUIDs are local infrastructure identifiers; share only privately.",
                "No writes or inference requests performed."]}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--container",help="Explicit OWUI container if autodiscovery misses it")
    a=p.parse_args();print(json.dumps(collect(a.container),indent=2))
if __name__=="__main__":main()
