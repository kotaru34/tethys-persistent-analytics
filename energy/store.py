"""Independent, local SQLite energy ledger. One collector per GPU UUID.
No chat foreign keys, no message bodies. Store UTC-minute rollups in joules.
"""
import os
import sqlite3
import time
import re
from decimal import Decimal, localcontext
from pathlib import Path
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from .accounting import Request, allocate

SCHEMA="""
CREATE TABLE IF NOT EXISTS energy_version(version INTEGER PRIMARY KEY CHECK(version=1));
INSERT OR IGNORE INTO energy_version VALUES(1);
CREATE TABLE IF NOT EXISTS energy_request(
 id TEXT PRIMARY KEY, gpu TEXT NOT NULL, user_id TEXT, background INTEGER NOT NULL,
 started REAL NOT NULL, ended REAL, lease REAL NOT NULL);
CREATE INDEX IF NOT EXISTS energy_request_gpu_time ON energy_request(gpu,started,lease,ended);
CREATE TABLE IF NOT EXISTS energy_device(gpu TEXT PRIMARY KEY, last_end REAL NOT NULL);
CREATE TABLE IF NOT EXISTS energy_minute(
 gpu TEXT NOT NULL, minute INTEGER NOT NULL, total REAL NOT NULL, idle REAL NOT NULL,
 background REAL NOT NULL, unassigned REAL NOT NULL, counter REAL NOT NULL,
 sampled REAL NOT NULL, covered REAL NOT NULL, baseline_ws REAL NOT NULL,
 PRIMARY KEY(gpu,minute));
CREATE TABLE IF NOT EXISTS energy_account_minute(
 gpu TEXT NOT NULL, minute INTEGER NOT NULL, user_id TEXT NOT NULL, joules REAL NOT NULL,
 PRIMARY KEY(gpu,minute,user_id));
CREATE INDEX IF NOT EXISTS energy_account_time ON energy_account_minute(user_id,minute);
CREATE INDEX IF NOT EXISTS energy_minute_time ON energy_minute(minute);
"""
LEASE_SECONDS=30
TARIFF_SCHEMA="""CREATE TABLE IF NOT EXISTS energy_tariff(
 singleton INTEGER PRIMARY KEY CHECK(singleton=1),
 price_per_kwh TEXT NOT NULL, currency TEXT NOT NULL,
 updated_at INTEGER NOT NULL);"""

def validate_tariff(price, currency):
    if not isinstance(price,str) or not re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,6})?",price):
        raise ValueError("Invalid price per kWh")
    rate=Decimal(price)
    if not 0<=rate<=10000:
        raise ValueError("Invalid price per kWh")
    if currency not in ("EUR","USD","UAH","GBP","PLN","CZK","CHF","CAD","AUD","JPY","KZT"):
        raise ValueError("Unsupported currency")
    return format(rate,"f"),currency

def _read_tariff(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='energy_tariff'").fetchone():
        return None
    row=db.execute("SELECT price_per_kwh,currency,updated_at FROM energy_tariff WHERE singleton=1").fetchone()
    return dict(row) if row else None

def get_tariff(path):
    with connect(path) as db:
        return _read_tariff(db)

def set_tariff(path,price,currency):
    price,currency=validate_tariff(price,currency)
    with connect(path,True) as db:
        db.execute(TARIFF_SCHEMA)
        db.execute("""INSERT INTO energy_tariff VALUES(1,?,?,?)
            ON CONFLICT(singleton) DO UPDATE SET price_per_kwh=excluded.price_per_kwh,
            currency=excluded.currency,updated_at=excluded.updated_at""",(price,currency,int(time.time())))
        return _read_tariff(db)

def calculate_billing(total_kwh,tariff):
    if tariff is None:return None
    with localcontext() as ctx:
        ctx.prec=32
        amount=Decimal(str(total_kwh))*Decimal(tariff["price_per_kwh"])
        return {**tariff,"amount":format(amount,"f"),"basis":"current_tariff"}


@contextmanager
def connect(path, write=False):
    if not Path(path).is_file():
        raise FileNotFoundError("energy ledger is not initialized")
    db=sqlite3.connect(path,timeout=10)
    db.row_factory=sqlite3.Row
    try:
        if write: db.execute("BEGIN IMMEDIATE")
        yield db
        if write: db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()

def init(path):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(SCHEMA)

def begin(path, event, gpu, user, background, now=None):
    now=time.time() if now is None else now
    with connect(path,True) as db:
        db.execute("INSERT INTO energy_request VALUES(?,?,?,?,?,NULL,?)",
                   (event,gpu,user,int(background),now,now+LEASE_SECONDS))

def heartbeat(path,event,now=None):
    now=time.time() if now is None else now
    with connect(path,True) as db:
        db.execute("UPDATE energy_request SET lease=? WHERE id=? AND ended IS NULL AND lease>=?",
                   (now+LEASE_SECONDS,event,now))

def finish(path,event,now=None):
    now=time.time() if now is None else now
    with connect(path,True) as db:
        db.execute("UPDATE energy_request SET ended=min(?,lease) WHERE id=? AND ended IS NULL",
                   (now,event))

def windows(db,gpu,start,end):
    return [Request(r["id"],r["user_id"],r["started"],r["stop"],bool(r["background"]))
            for r in db.execute("""SELECT *,coalesce(ended,lease) AS stop FROM energy_request
                WHERE gpu=? AND started<? AND coalesce(ended,lease)>? AND coalesce(ended,lease)>started""",
                (gpu,end,start))]

def has_activity(path,gpu,start,end):
    with connect(path) as db:
        return bool(windows(db,gpu,start,end))

def record(path,gpu,start,end,joules,method,baseline):
    # Reject overlap, including replay after process restart. Gaps remain missing.
    if method not in ("counter","trapezoid"): raise ValueError("invalid method")
    if not 0 < end-start <= 10: raise ValueError("invalid sample interval")
    with connect(path,True) as db:
        last=db.execute("SELECT last_end FROM energy_device WHERE gpu=?",(gpu,)).fetchone()
        if last and start < last[0]: return False
        req=windows(db,gpu,start,end)
        lo=start
        while lo<end:
            minute=int(lo//60)*60
            hi=min(end,minute+60)
            share=joules*(hi-lo)/(end-start)
            a=allocate(lo,hi,share,baseline,req)
            values=(gpu,minute,share,a["idle_j"],a["background_j"],a["unassigned_j"],
                    share if method=="counter" else 0,share if method=="trapezoid" else 0,
                    hi-lo,baseline*(hi-lo))
            db.execute("""INSERT INTO energy_minute VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(gpu,minute) DO UPDATE SET total=total+excluded.total,
                idle=idle+excluded.idle,background=background+excluded.background,
                unassigned=unassigned+excluded.unassigned,counter=counter+excluded.counter,
                sampled=sampled+excluded.sampled,covered=covered+excluded.covered,
                baseline_ws=baseline_ws+excluded.baseline_ws""",values)
            for user,j in a["users_j"].items():
                db.execute("""INSERT INTO energy_account_minute VALUES(?,?,?,?)
                    ON CONFLICT(gpu,minute,user_id) DO UPDATE SET joules=joules+excluded.joules""",
                    (gpu,minute,user,j))
            lo=hi
        db.execute("""INSERT INTO energy_device VALUES(?,?)
            ON CONFLICT(gpu) DO UPDATE SET last_end=excluded.last_end""",(gpu,end))
        # Expired raw request spans are not needed after rollup. Retain one day for diagnostics.
        db.execute("DELETE FROM energy_request WHERE gpu=? AND coalesce(ended,lease)<?",(gpu,end-86400))
        return True

def accounts(path):
    with connect(path) as db:
        return [r[0] for r in db.execute("SELECT DISTINCT user_id FROM energy_account_minute ORDER BY user_id")]

def report(path,start,end,tz,granularity,user=None,board=False):
    """start/end are local date strings, end inclusive. Maximum 366 days."""
    zone=ZoneInfo(tz)
    a=datetime.strptime(start,"%Y-%m-%d").replace(tzinfo=zone)
    b=datetime.strptime(end,"%Y-%m-%d").replace(tzinfo=zone)+timedelta(days=1)
    if not 0 < (b.date()-a.date()).days <=366: raise ValueError("invalid date range")
    if granularity not in ("day","week","month"): raise ValueError("invalid granularity")
    if not board and not user: raise ValueError("account required")
    # UTC minute buckets; timezone offsets are assumed minute-aligned in contemporary dates.
    lo,hi=int(a.timestamp()),int(b.timestamp())
    result={}
    def key(ts):
        day=datetime.fromtimestamp(ts,zone).date()
        if granularity=="week": day-=timedelta(days=day.weekday())
        if granularity=="month": day=day.replace(day=1)
        return day.isoformat()
    def entry(ts):
        return result.setdefault(key(ts),{"date":key(ts),"covered_seconds":0,"device_count":0,
            "wh":0,"idle_wh":0,"background_wh":0,"unassigned_wh":0,"counter_wh":0,
            "sampled_wh":0,"baseline_ws":0})
    with connect(path) as db:
        # The account view exposes coverage, not other users' energy or device power.
        for r in db.execute("""SELECT minute,sum(covered) covered,count(*) devices,
                sum(total) total,sum(idle) idle,sum(background) background,
                sum(unassigned) unassigned,sum(counter) counter,sum(sampled) sampled,
                sum(baseline_ws) baseline_ws FROM energy_minute
                WHERE minute>=? AND minute<? GROUP BY minute""",(lo,hi)):
            e=entry(r["minute"]);e["covered_seconds"]+=r["covered"]
            e["device_count"]=max(e["device_count"],r["devices"])
            if board:
                for field in ("idle","background","unassigned","counter","sampled"):
                    e[field+"_wh"]+=r[field]/3600
                e["wh"]+=r["total"]/3600
                e["baseline_ws"]+=r["baseline_ws"]
        if not board:
            for r in db.execute("""SELECT minute,sum(joules) j FROM energy_account_minute
                    WHERE user_id=? AND minute>=? AND minute<? GROUP BY minute""",(user,lo,hi)):
                entry(r["minute"])["wh"]+=r["j"]/3600
    data=[]
    for e in sorted(result.values(),key=lambda x:x["date"]):
        item={k:e[k] for k in ("date","wh","covered_seconds")}
        if board:
            item.update({k:e[k] for k in ("idle_wh","background_wh","unassigned_wh","counter_wh","sampled_wh")})
            item["baseline_w"]=e["baseline_ws"]/e["covered_seconds"] if e["covered_seconds"] else None
        data.append(item)
    total_kwh=sum(x["wh"] for x in data)/1000
    return {"buckets":data,"total_kwh":total_kwh,
            "coverage_device_seconds":sum(x["covered_seconds"] for x in data),
            "mode":"board" if board else "account","timezone":tz,
            "billing":calculate_billing(total_kwh,get_tariff(path))}

def reset_account(path,user):
    """Erase personal attribution, never erase measured board energy.

    Atomically transfer past attributed joules to unassigned; anonymize existing
    spans so ongoing requests cannot recreate that account's previous history.
    Newly registered requests remain measurable.
    """
    if not isinstance(user,str) or not user:raise ValueError("account required")
    with connect(path,True) as db:
        rows=db.execute("""SELECT a.gpu,a.minute,a.joules,m.gpu AS board_gpu
            FROM energy_account_minute a LEFT JOIN energy_minute m
            ON a.gpu=m.gpu AND a.minute=m.minute WHERE a.user_id=?""",(user,)).fetchall()
        if any(row["board_gpu"] is None for row in rows):
            raise RuntimeError("energy ledger inconsistent; reset refused")
        db.execute("""UPDATE energy_minute SET unassigned=unassigned+
          (SELECT a.joules FROM energy_account_minute a
           WHERE a.user_id=? AND a.gpu=energy_minute.gpu AND a.minute=energy_minute.minute)
          WHERE EXISTS (SELECT 1 FROM energy_account_minute a
           WHERE a.user_id=? AND a.gpu=energy_minute.gpu AND a.minute=energy_minute.minute)""",(user,user))
        db.execute("DELETE FROM energy_account_minute WHERE user_id=?",(user,))
        db.execute("UPDATE energy_request SET user_id=NULL WHERE user_id=?",(user,))
        return sum(row["joules"] for row in rows)
