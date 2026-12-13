"""Read-only NVML and ledger diagnostic; no inference or writes."""
import argparse,json,time,sqlite3
from pathlib import Path
from contextlib import closing
from energy.nvml_source import NvidiaSource
from energy.accounting import measure

def ledger(path):
    with closing(sqlite3.connect(Path(path).resolve(strict=True).as_uri()+"?mode=ro",uri=True,timeout=10)) as db:
        db.row_factory=sqlite3.Row
        return [dict(r) for r in db.execute("""SELECT gpu,count(*) minutes,sum(total) total_j,
         sum(idle) idle_j,sum(counter) counter_j,sum(sampled) sampled_j,sum(covered) covered_s,
         sum(CASE WHEN total=0 THEN covered ELSE 0 END) zero_energy_covered_s
         FROM energy_minute GROUP BY gpu""")]
def probe(gpu,path,count=4,interval=2):
    if not 2<=count<=10 or not 1<=interval<=5:raise ValueError("invalid probe duration")
    src=NvidiaSource(gpu);samples=[]
    try:
        for i in range(count):
            if i:time.sleep(interval)
            s=src.read();row={"ts":s.ts,"watts":s.watts,"counter_mj":s.millijoules,"utilization":s.utilization}
            if samples:
                j,method=measure(previous,s);row.update(interval_j=j,method=method)
            samples.append(row);previous=s
    finally:src.close()
    positive=all(isinstance(r["watts"],(int,float)) and r["watts"]>0 for r in samples)
    counters=[r["counter_mj"] for r in samples]
    return {"samples":samples,"positive_power":positive,
            "counter_stalled":positive and counters[0] is not None and all(x==counters[0] for x in counters),
            "ledger":ledger(path)}
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--gpu",required=True);p.add_argument("--db",required=True)
    a=p.parse_args();print(json.dumps(probe(a.gpu,a.db),indent=2))
