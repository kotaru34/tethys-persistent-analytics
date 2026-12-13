"""Read-only, content-free GPU ledger health summary."""
import argparse,json,time,math,sqlite3
from pathlib import Path
from contextlib import closing

def inspect(path,now=None,window=3600,stale=15):
    now=time.time() if now is None else now
    if not math.isfinite(now) or not 60<=window<=86400 or not 1<=stale<=300:raise ValueError("invalid diagnostic range")
    p=Path(path).resolve(strict=True)
    with closing(sqlite3.connect(p.as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
        db.row_factory=sqlite3.Row
        db.execute("BEGIN")
        if db.execute("SELECT version FROM energy_version").fetchone()[0]!=1:raise RuntimeError("unsupported schema")
        # Use complete UTC minute buckets only. Freshness is independent of
        # coverage, so recent startup cannot be mistaken for an outage.
        end=int(now//60)*60;start=end-window
        devices=[]
        for d in db.execute("SELECT gpu,last_end FROM energy_device ORDER BY gpu"):
            gpu=d["gpu"];age=now-d["last_end"]
            row=db.execute("""SELECT coalesce(sum(total),0) total,coalesce(sum(idle),0) idle,
                coalesce(sum(background),0) background,coalesce(sum(unassigned),0) unassigned,
                coalesce(sum(counter),0) counter,coalesce(sum(sampled),0) sampled,
                coalesce(sum(covered),0) covered FROM energy_minute WHERE gpu=? AND minute>=? AND minute<?""",(gpu,start,end)).fetchone()
            attributed=db.execute("SELECT coalesce(sum(joules),0) FROM energy_account_minute WHERE gpu=? AND minute>=? AND minute<?",(gpu,start,end)).fetchone()[0]
            zero_coverage=db.execute("""SELECT coalesce(sum(covered),0) FROM energy_minute
                WHERE gpu=? AND minute>=? AND minute<? AND total=0 AND covered>0""",(gpu,start,end)).fetchone()[0]
            total=row["total"];residual=total-row["idle"]-row["background"]-row["unassigned"]-attributed
            balanced=math.isclose(residual,0,abs_tol=max(1e-6,abs(total)*1e-9)) and math.isclose(total,row["counter"]+row["sampled"],rel_tol=1e-9,abs_tol=1e-6)
            devices.append({"gpu":gpu,"last_sample_age_s":round(age,3),"fresh":0<=age<=stale,
               "coverage_seconds":row["covered"],"window_seconds":window,"coverage_fraction":row["covered"]/window,
               "total_kwh":total/3600000,"counter_fraction":row["counter"]/total if total else None,
               "balanced":balanced,"residual_j":residual,
               "zero_energy_covered_seconds":zero_coverage,
               "measurement_valid":row["covered"]==0 or total>0})
        return {"healthy":bool(devices) and all(d["fresh"] and d["balanced"] and d["measurement_valid"] and 0<=d["coverage_fraction"]<=1.000001 for d in devices),"devices":devices,"window_end":end}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("database",type=Path)
    p.add_argument("--window",type=int,default=3600);p.add_argument("--stale",type=float,default=15)
    a=p.parse_args()
    try:result=inspect(a.database,window=a.window,stale=a.stale)
    except Exception as e:
        print(json.dumps({"healthy":False,"error_type":type(e).__name__}));raise SystemExit(2)
    print(json.dumps(result,indent=2));raise SystemExit(0 if result["healthy"] else 1)
if __name__=="__main__":main()
