"""Controlled SQLite Compose activation. Linux host only.

An explicit operator-controlled maintenance window is mandatory. No automatic
restore, no blind downgrade, no deletion of Docker volumes or images.
"""
import argparse,json,subprocess,time,os,fcntl
from pathlib import Path
from .sqlite_maintenance import migrate, sync

DATA="/app/backend/data"
UPSTREAM="f8e9e6cef585b4bb83029d717ac4bef47ddb2a28"

def run(args,capture=False):
    p=subprocess.run(args,check=False,text=True,stdout=subprocess.PIPE if capture else None,
                     stderr=subprocess.PIPE if capture else None)
    if p.returncode:raise RuntimeError("command failed: "+str(args[0])+" exit "+str(p.returncode))
    return p.stdout.strip() if capture else None

def one(args):
    ids=run(args,True).splitlines()
    if len(ids)!=1 or not ids[0]:raise RuntimeError("exactly one existing service container required")
    return ids[0]

def inspect(kind,obj):
    data=json.loads(run(["docker",kind,"inspect",obj],True))
    if len(data)!=1:raise RuntimeError("unexpected inspect result")
    return data[0]

def validate_db(config,container,db):
    # Both effective config and currently deployed container must use the
    # conventional SQLite data location. No guessed paths or remote mounts.
    env=config.get("environment") or {}
    old_env=dict(x.split("=",1) for x in container["Config"].get("Env",[]) if "=" in x)
    for e in (env,old_env):
        if e.get("DATA_DIR") not in (None,"",DATA):raise ValueError("nonstandard DATA_DIR")
        if e.get("DATABASE_URL") not in (None,"",f"sqlite:///{DATA}/webui.db"):
            raise ValueError("not a supported SQLite deployment")
    mounts=[m for m in container.get("Mounts",[]) if m["Destination"]==DATA and m.get("RW")]
    if len(mounts)!=1 or Path(mounts[0]["Source"],"webui.db").resolve()!=db.resolve(strict=True):
        raise ValueError("DB path does not match deployed writable data mount")
    target=[v for v in config.get("volumes",[]) if v.get("target")==DATA]
    if len(target)!=1:raise ValueError("candidate data mount missing or ambiguous")
    v=target[0];old=mounts[0]
    if v.get("read_only"):raise ValueError("candidate data mount is read-only")
    if v["type"]=="bind":
        if old["Type"]!="bind" or Path(v["source"]).resolve()!=Path(old["Source"]).resolve():raise ValueError("data mount changed")
    elif v["type"]=="volume":
        # The effective top-level volume mapping is checked by preflight.
        if old["Type"]!="volume":raise ValueError("data mount type changed")
    else:raise ValueError("unsupported mount type")
    return v,old

def preflight(base,combined,service,db,revision):
    original=json.loads(run(base+["config","--format","json"],True))
    config=json.loads(run(combined+["config","--format","json"],True))
    before=original["services"][service];after=config["services"][service]
    if original.get("name")!=config.get("name"):raise ValueError("Compose project changed")
    cid=one(base+["ps","-aq",service])
    container=inspect("container",cid)
    if not container["State"]["Running"]:raise ValueError("existing service must be running for preflight")
    if before.get("image")!=container["Config"].get("Image"):raise ValueError("base Compose image differs from deployed container")
    old_id=container["Image"]
    v,old=validate_db(after,container,db)
    if v["type"]=="volume":
        if config["volumes"][v["source"]]["name"]!=old.get("Name"):raise ValueError("named data volume changed")
    # Only expected modifications are allowed. Compose may add the energy mount.
    for key in set(before)|set(after):
        if key in ("image","pull_policy","environment","volumes"):continue
        if before.get(key)!=after.get(key):raise ValueError("unexpected service change: "+key)
    old_env=before.get("environment") or {};new_env=after.get("environment") or {}
    allowed={"TETHYS_ENERGY_DB","TETHYS_GPU_MODELS","TETHYS_INCLUDE_USAGE_MODELS"}
    if any(old_env.get(k)!=new_env.get(k) for k in set(old_env)|set(new_env) if k not in allowed):
        raise ValueError("unexpected environment change")
    other=lambda x:[v for v in x.get("volumes",[]) if v.get("target")!="/var/lib/tethys-energy"]
    if other(before)!=other(after):raise ValueError("unexpected volume changes")
    if after.get("pull_policy")!="never":raise ValueError("candidate must not pull mutable image")
    image=inspect("image",after["image"]);labels=image["Config"].get("Labels") or {}
    if labels.get("org.opencontainers.image.revision")!=revision or labels.get("org.tethys.openwebui.revision")!=UPSTREAM:
        raise ValueError("candidate image revision mismatch")
    if image["Id"]==old_id:raise ValueError("candidate and current image identical")
    return {"container":cid,"old_image":old_id,"candidate_image":image["Id"],"candidate_tag":after["image"]}

def activate(base,combined,service,db,backup,revision,timeout):
    state=preflight(base,combined,service,db,revision)
    if backup.exists() or Path(str(backup)+".json").exists():raise FileExistsError("backup destination exists")
    record=Path(str(backup)+".deployment.json")
    fd=os.open(record,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:
        json.dump({"format":1,"service":service,"revision":revision,**state},f,indent=2)
        f.write("\n");f.flush();os.fsync(f.fileno())
    sync(record)
    # No automatic restore: once a new instance starts, real writes might
    # occur. Failure leaves the service stopped and the snapshot intact.
    run(base+["stop",service])
    try:
        if inspect("container",state["container"])["State"]["Running"]:raise RuntimeError("old service still running")
        migrate(db,backup)
        if inspect("image",state["candidate_tag"])["Id"]!=state["candidate_image"]:raise RuntimeError("candidate tag changed")
        run(combined+["up","-d","--no-deps","--no-build","--pull","never","--force-recreate",service])
        cid=one(combined+["ps","-aq",service])
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            c=inspect("container",cid)
            if c["Image"]!=state["candidate_image"] or not c["State"]["Running"]:raise RuntimeError("candidate not running")
            status=c["State"].get("Health",{}).get("Status")
            if status=="healthy":return state
            if status is None:raise RuntimeError("candidate has no Docker healthcheck")
            time.sleep(2)
        raise RuntimeError("candidate healthcheck timeout")
    except BaseException:
        try:run(combined+["stop",service])
        except Exception:pass
        raise RuntimeError("activation failed; inspect service state and retain backup, do not restore blindly") from None

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("preflight","activate"))
    p.add_argument("--compose",type=Path,required=True);p.add_argument("--override",type=Path,required=True)
    p.add_argument("--service",required=True);p.add_argument("--db",type=Path,required=True)
    p.add_argument("--revision",required=True);p.add_argument("--backup",type=Path)
    p.add_argument("--maintenance-confirmed",action="store_true");p.add_argument("--timeout",type=int,default=240)
    a=p.parse_args()
    base=["docker","compose","-f",str(a.compose.resolve(strict=True))]
    combined=base+["-f",str(a.override.resolve(strict=True))]
    if a.action=="preflight":print(json.dumps(preflight(base,combined,a.service,a.db,a.revision),indent=2));return
    if not a.maintenance_confirmed or a.backup is None:p.error("activation requires backup and confirmed isolated maintenance window")
    if not 30<=a.timeout<=900:p.error("invalid health timeout")
    # Local lock prevents concurrent invocations for the same database.
    lock=Path(str(a.db.resolve(strict=True))+".tethys-maintenance.lock")
    fd=os.open(lock,os.O_CREAT|os.O_RDWR,0o600)
    with os.fdopen(fd,"w") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        print(json.dumps(activate(base,combined,a.service,a.db,a.backup,a.revision,a.timeout),indent=2))
if __name__=="__main__":main()
