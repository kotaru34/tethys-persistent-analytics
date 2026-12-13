"""Standalone Docker deployment for the pinned OWUI candidate.

Read-only preflight by default. Activation requires root, an isolated
maintenance window and a verified local candidate. Never deletes the old
container or overwrites a database with an old backup.
"""
import argparse,copy,fcntl,http.client,json,os,re,socket,subprocess,time,sqlite3,shutil
from pathlib import Path
from urllib.parse import quote
from .sqlite_maintenance import migrate,secure_new,sync,digest,write_manifest
from .compose_activate import inspect,run,UPSTREAM
from .static_assets import split_static,verify_assets
DATA="/app/backend/data"
ENERGY="/var/lib/tethys-energy"

class UnixHTTP(http.client.HTTPConnection):
    def connect(self):
        self.sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect("/var/run/docker.sock")

def create(name,payload):
    client=UnixHTTP("localhost",timeout=60)
    try:
        client.request("POST","/containers/create?name="+quote(name,safe=""),
                       body=json.dumps(payload),headers={"Content-Type":"application/json"})
        response=client.getresponse();raw=response.read()
        if response.status!=201:raise RuntimeError("Docker create failed: HTTP "+str(response.status))
        return json.loads(raw)["Id"]
    finally:client.close()

def mounts(c):
    return {m["Destination"]:(m["Type"],m.get("Source"),m.get("RW"),m.get("Name") or "")
            for m in c.get("Mounts",[])}

def env(c):
    return dict(x.split("=",1) for x in c["Config"].get("Env",[]) if "=" in x)

def application_changes(changes,roots=("/app",)):
    """Ignore only added CPython cache artifacts and changed ancestors of
    those artifacts. A source change, deletion or unknown file is retained.
    Directory C entries in Docker diff often reflect descendant changes."""
    entries=[]
    for line in changes:
        action,sep,path=line.partition(" ")
        if not sep or action not in ("A","C","D"):continue
        if not any(path==root or path.startswith(root+"/") for root in roots):continue
        if path==DATA or path.startswith(DATA+"/"):continue
        entries.append((action,path,line))
    cache=set()
    for action,path,line in entries:
        # Never ignore deleted cache files or arbitrary files in __pycache__.
        if action in ("A","C") and re.search(r"/__pycache__/[^/]+\.cpython-\d+(?:\.opt-\d+)?\.pyc$",path):
            cache.add(path)
    for action,path,line in entries:
        if action in ("A","C") and path.endswith("/__pycache__") and any(x.startswith(path+"/") for x in cache):
            cache.add(path)
    remaining=[];ignored=[]
    for action,path,line in entries:
        if path in cache and action in ("A","C"):
            ignored.append(line)
        elif action=="C" and (path in ("/app","/app/backend") or any(x.startswith(path+"/") for x in cache)):
            ignored.append(line)
        else:
            remaining.append(line)
    return remaining,ignored

def inventory(c,changes):
    h=c["HostConfig"];e=env(c)
    data=mounts(c).get(DATA)
    problems=[]
    if not c["State"]["Running"]:problems.append("original container not running")
    if h.get("AutoRemove"):problems.append("auto-remove container unsupported")
    if h.get("ContainerIDFile"):problems.append("cidfile unsupported")
    if e.get("DATA_DIR") not in (None,"",DATA) or e.get("DATABASE_URL") not in (None,"","sqlite:////app/backend/data/webui.db"):
        problems.append("nonstandard SQLite configuration")
    if not data or data[0] not in ("bind","volume") or not data[2]:problems.append("standard writable data mount required")
    if any(k.startswith(DATA+"/") for k in mounts(c)):problems.append("nested data mounts require review")
    mode=h.get("NetworkMode","default")
    networks=c.get("NetworkSettings",{}).get("Networks") or {}
    if mode not in ("default","bridge","host"):
        problems.append("custom network requires explicit review")
    if len(networks)>1:problems.append("multiple networks require review")
    if any((v.get("IPAMConfig") or {}) for v in networks.values()):problems.append("static network address requires review")
    if h.get("Links"):problems.append("legacy links require review")
    app_changes,cache_changes=application_changes(changes)
    assets,app_changes=split_static(app_changes)
    system_changes,system_cache=application_changes(changes,("/usr/local","/opt"))
    if app_changes:problems.append("application writable-layer changes require review")
    if system_changes:problems.append("system writable-layer changes require review")
    return {"container":c["Name"].lstrip("/"),"image_id":c["Image"],
            "network_mode":mode,"networks":sorted(networks),"port_bindings":h.get("PortBindings") or {},
            "restart_policy":h.get("RestartPolicy"),"data_mount":data,
            "mount_destinations":sorted(mounts(c)),"app_layer_change_count":len(app_changes),
            "app_layer_changes":app_changes[:100],"static_assets":assets,"ignored_runtime_cache_count":len(cache_changes)+len(system_cache),
            "system_layer_changes":system_changes[:100],
            "problems":problems}

def payload(old,old_image,candidate,energy_dir,models,usage_models):
    cfg=copy.deepcopy(old["Config"]);h=copy.deepcopy(old["HostConfig"])
    cfg["Image"]=candidate["Id"]
    # Preserve user-supplied labels without presenting old upstream image metadata
    # as the candidate's metadata.
    inherited=(old_image["Config"].get("Labels") or {})
    labels={k:v for k,v in (cfg.get("Labels") or {}).items() if inherited.get(k)!=v}
    cfg["Labels"]={**(candidate["Config"].get("Labels") or {}),**labels}
    e=env(old)
    e.update(TETHYS_ENERGY_DB=ENERGY+"/energy.db",TETHYS_GPU_MODELS=json.dumps(models,separators=(",",":")),
             TETHYS_INCLUDE_USAGE_MODELS=json.dumps(usage_models,separators=(",",":")))
    cfg["Env"]=[k+"="+v for k,v in e.items()]
    # Do not reuse the original randomly assigned hostname.
    if cfg.get("Hostname")==old["Id"][:12]:cfg["Hostname"]=""
    h["Binds"]=(h.get("Binds") or [])+[str(energy_dir)+":"+ENERGY+":rw"]
    cfg["HostConfig"]=h
    return cfg

def verify_created(old,new,energy_dir,candidate_id):
    if new["Image"]!=candidate_id:raise RuntimeError("candidate image mismatch")
    expected=mounts(old);expected[ENERGY]=("bind",str(energy_dir),True,"")
    if mounts(new)!=expected:raise RuntimeError("candidate mount mismatch (including anonymous volumes)")
    for k in ("NetworkMode","PortBindings","RestartPolicy","ExtraHosts","Dns","DnsSearch","Devices","DeviceRequests",
              "Privileged","SecurityOpt","CapAdd","CapDrop","Ulimits","Memory","NanoCpus","ShmSize"):
        if old["HostConfig"].get(k)!=new["HostConfig"].get(k):raise RuntimeError("candidate HostConfig mismatch: "+k)
    for k in ("Entrypoint","Cmd","User","WorkingDir","Healthcheck"):
        if old["Config"].get(k)!=new["Config"].get(k):raise RuntimeError("candidate Config mismatch: "+k)
    if any(env(new).get(k)!=v for k,v in env(old).items() if not k.startswith("TETHYS_")):
        raise RuntimeError("candidate environment mismatch")

def archive_data(data,target):
    secure_new(target)
    try:
        # GNU tar, preserve owner/mode, ACLs and xattrs. Writers must be stopped.
        run(["tar","--numeric-owner","--acls","--xattrs","-C",str(data),"-cpf",str(target),"."])
        run(["tar","-tf",str(target)],True)
        sync(target)
        write_manifest(target,{"kind":"owui-data-tar","sha256":digest(target),"bytes":target.stat().st_size,"created_at":int(time.time())})
    except BaseException:
        target.unlink(missing_ok=True);raise

def activate(name,image,revision,energy_dir,models,usage_models,backup_dir,timeout):
    if os.geteuid()!=0:raise ValueError("activation requires root for full-volume backup")
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*",name):raise ValueError("invalid container name")
    old=inspect("container",name);changes=run(["docker","diff",old["Id"]],True).splitlines()
    report=inventory(old,changes)
    if report["problems"]:raise RuntimeError("; ".join(report["problems"]))
    if ENERGY in mounts(old):raise ValueError("existing energy mount requires upgrade-specific review")
    energy_dir=Path(energy_dir).resolve(strict=True)
    if ":" in str(energy_dir) or not (energy_dir/"energy.db").is_file():raise ValueError("initialized local energy directory required")
    if not isinstance(models,dict) or not models or any(not isinstance(k,str) or not k or not isinstance(v,str) or not re.fullmatch(r"GPU-[a-fA-F0-9-]+",v) for k,v in models.items()):
        raise ValueError("explicit exact model-to-GPU mapping required")
    if any(m not in models for m in usage_models):raise ValueError("invalid usage allowlist")
    data=Path(report["data_mount"][1]).resolve(strict=True)
    backup_dir=Path(backup_dir).absolute()
    if backup_dir.resolve().is_relative_to(data) or backup_dir.resolve().is_relative_to(energy_dir):raise ValueError("backup must be outside data volumes")
    candidate=inspect("image",image);previous=inspect("image",old["Image"])
    labels=candidate["Config"].get("Labels") or {}
    if labels.get("org.opencontainers.image.revision")!=revision or labels.get("org.tethys.openwebui.revision")!=UPSTREAM:
        raise ValueError("candidate revision mismatch")
    if candidate["Id"]==old["Image"]:raise ValueError("same image")
    if (previous["Config"].get("Labels") or {}).get("org.opencontainers.image.revision")!=UPSTREAM:
        raise ValueError("current upstream revision unsupported")
    backup_dir.mkdir(mode=0o700,parents=False,exist_ok=False)
    suffix=str(int(time.time()))
    staged=name+"-candidate-"+suffix;retained=name+"-previous-"+suffix
    record=backup_dir/"deployment.json"
    secure_new(record)
    record.write_text(json.dumps({"format":1,"old_id":old["Id"],"old_image":old["Image"],"candidate_image":candidate["Id"],
        "name":name,"retained_name":retained,"staged_name":staged,"restart_policy":old["HostConfig"].get("RestartPolicy")},indent=2))
    sync(record)
    cid=None;stopped=False
    try:
        # Create stopped container first, compare actual mounts/config, then stop
        # the original. No new writer starts before successful migration.
        cid=create(staged,payload(old,previous,candidate,energy_dir,models,usage_models))
        verify_created(old,inspect("container",cid),energy_dir,candidate["Id"])
        verify_assets(old["Id"],cid,report["static_assets"])
        run(["docker","stop",old["Id"]]);stopped=True
        if inspect("container",old["Id"])["State"]["Running"]:raise RuntimeError("old still running")
        run(["docker","update","--restart=no",old["Id"]])
        # Recheck after stopping to close the preflight-to-stop asset race.
        final=inventory({**old,"State":{"Running":True}},run(["docker","diff",old["Id"]],True).splitlines())
        if final["problems"]:raise RuntimeError("new writable-layer changes after staging")
        verify_assets(old["Id"],cid,final["static_assets"])
        archive_data(data,backup_dir/"owui-data.tar")
        migrate(data/"webui.db",backup_dir/"webui.db")
        run(["docker","rename",old["Id"],retained])
        run(["docker","rename",cid,name])
        run(["docker","start",cid])
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            c=inspect("container",cid)
            if not c["State"]["Running"]:raise RuntimeError("candidate exited")
            if c["State"].get("Health",{}).get("Status")=="healthy":
                return {"healthy":True,"candidate":cid,"retained":retained,"backup":str(backup_dir)}
            time.sleep(2)
        raise RuntimeError("candidate health timeout")
    except BaseException:
        if cid:
            try:run(["docker","stop",cid])
            except Exception:pass
            try:run(["docker","update","--restart=no",cid])
            except Exception:pass
        raise RuntimeError("activation failed; inspect retained containers and backup; no automatic restore") from None

def local_details(report):
    data=report.get("data_mount")
    if not data:return {}
    path=Path(data[1])/"webui.db"
    result={"sqlite_readable":False,"models":[]}
    try:
        # Read-only SQLite connection; do not dump model params or meta.
        with sqlite3.connect(path.resolve(strict=True).as_uri()+"?mode=ro",uri=True,timeout=5) as db:
            cols={r[1] for r in db.execute("PRAGMA table_info(model)")}
            if {"id","base_model_id"}<=cols:
                result["models"]=[{"id":r[0],"base_model_id":r[1]} for r in db.execute("SELECT id,base_model_id FROM model ORDER BY id")]
            result["sqlite_readable"]=True
            result["sqlite_bytes"]=path.stat().st_size
    except (OSError,sqlite3.Error):pass
    for target,label in [(data[1],"data_filesystem"),("/var/lib/docker","docker_filesystem"),("/","root_filesystem")]:
        try:result[label+"_free_bytes"]=shutil.disk_usage(target).free
        except OSError:pass
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("action",choices=("preflight","activate"));p.add_argument("--container",default="open-webui")
    p.add_argument("--image");p.add_argument("--revision");p.add_argument("--energy-dir",type=Path)
    p.add_argument("--models-file",type=Path);p.add_argument("--include-usage",action="append",default=[])
    p.add_argument("--backup-dir",type=Path);p.add_argument("--maintenance-confirmed",action="store_true")
    p.add_argument("--timeout",type=int,default=240)
    a=p.parse_args()
    if a.action=="preflight":
        c=inspect("container",a.container)
        r=inventory(c,run(["docker","diff",c["Id"]],True).splitlines())
        r["local"]=local_details(r)
        print(json.dumps(r,indent=2));return
    if not a.maintenance_confirmed or not all((a.image,a.revision,a.energy_dir,a.models_file,a.backup_dir)):
        p.error("explicit maintenance confirmation and all activation parameters required")
    if not 30<=a.timeout<=900:p.error("invalid timeout")
    fd=os.open("/run/lock/tethys-owui-maintenance.lock",os.O_CREAT|os.O_RDWR,0o600)
    with os.fdopen(fd,"w") as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        print(json.dumps(activate(a.container,a.image,a.revision,a.energy_dir,json.loads(a.models_file.read_text()),
                                  a.include_usage,a.backup_dir,a.timeout),indent=2))
if __name__=="__main__":main()
