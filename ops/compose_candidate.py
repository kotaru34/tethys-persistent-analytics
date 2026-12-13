"""Generate a private, minimal Compose override for an existing service.

Does not start/stop containers, inspect secrets or alter the original Compose
file. Supply a locally built revision-tagged image and actual GPU mapping.
"""
import argparse,json,os,re
from pathlib import Path

def plan(service,image,energy_dir,models,include_usage=()):
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*",service):raise ValueError("invalid service")
    # Use an immutable local tag with a revision suffix, or a registry digest.
    # Compose 'image' cannot reliably use a bare Docker image ID.
    if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]*(?:@sha256:[a-f0-9]{64})?",image) or ":" not in image or image.endswith((":latest",":main")):
        raise ValueError("explicit pinned candidate tag or digest required")
    p=Path(energy_dir).resolve(strict=True)
    if not p.is_dir() or not (p/"energy.db").is_file():raise ValueError("initialized local energy directory required")
    if not isinstance(models,dict) or not models or any(not isinstance(k,str) or not k or not isinstance(v,str) or not re.fullmatch(r"GPU-[a-fA-F0-9-]+",v) for k,v in models.items()):
        raise ValueError("exact model-to-GPU UUID mapping required")
    if any(m not in models for m in include_usage):raise ValueError("usage allowlist must be a subset of GPU models")
    if any("$" in m for m in models) or "$" in str(p):raise ValueError("Compose interpolation not supported in these values")
    # Mount whole directory: SQLite WAL and SHM must be shared, not just db file.
    return {"services":{service:{"image":image,"pull_policy":"never",
        "volumes":[{"type":"bind","source":str(p),"target":"/var/lib/tethys-energy"}],
        "environment":{"TETHYS_ENERGY_DB":"/var/lib/tethys-energy/energy.db",
                       "TETHYS_GPU_MODELS":json.dumps(models,separators=(",",":")),
                       "TETHYS_INCLUDE_USAGE_MODELS":json.dumps(list(include_usage),separators=(",",":"))}}}}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--service",required=True);p.add_argument("--image",required=True)
    p.add_argument("--energy-dir",required=True);p.add_argument("--models-file",type=Path,required=True)
    p.add_argument("--include-usage",action="append",default=[],help="Exact compatible model ID; repeat as needed")
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    result=plan(a.service,a.image,a.energy_dir,json.loads(a.models_file.read_text()),a.include_usage)
    fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,"w") as f:json.dump(result,f,indent=2);f.write("\n")
    print("Override written. Inspect effective Compose config privately before deploying.")
if __name__=="__main__":main()
