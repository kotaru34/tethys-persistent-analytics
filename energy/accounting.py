"""Measured board energy and estimated request allocation. No chat content."""
from dataclasses import dataclass
from math import isfinite
from statistics import median

@dataclass(frozen=True)
class Sample:
    ts: float
    watts: float | None
    millijoules: int | None = None
    utilization: int | None = None

@dataclass(frozen=True)
class Request:
    event_id: str
    user_id: str | None
    start: float
    end: float
    background: bool = False

def valid(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and isfinite(x) and x >= 0

def measure(a, b, max_gap=10, *, prefer_counter=True):
    """Return joules, method. Prefer advancing counter; otherwise integrate positive power. Never fill gaps."""
    dt = b.ts - a.ts
    if not 0 < dt <= max_gap:
        return None, "gap"
    if prefer_counter and valid(a.millijoules) and valid(b.millijoules) and b.millijoules > a.millijoules:
        return (b.millijoules - a.millijoules) / 1000, "counter"
    # Some NVML implementations return a constant counter instead of NOT_SUPPORTED.
    # A non-advancing counter is not evidence of zero board energy.
    if valid(a.watts) and valid(b.watts) and a.watts + b.watts > 0:
        return (a.watts + b.watts) * dt / 2, "trapezoid"
    return None, "gap"

def allocate(start, end, joules, idle_watts, requests):
    """Partition an interval at request boundaries; divide excess equally among
    concurrent requests. Power within a measured interval is approximated uniform.
    Results conserve board joules and never assign idle power to an account.
    """
    if not (isfinite(start) and isfinite(end) and end > start and valid(joules) and valid(idle_watts)):
        raise ValueError("invalid interval")
    idle = min(joules, idle_watts * (end-start))
    excess = joules - idle
    rate = excess / (end-start)
    seen = set()
    windows = []
    for r in requests:
        if r.event_id in seen:
            raise ValueError("duplicate event")
        seen.add(r.event_id)
        if not (isfinite(r.start) and isfinite(r.end) and r.start < r.end):
            raise ValueError("invalid request window")
        if r.start < end and r.end > start:
            windows.append(r)
    edges = sorted({start, end, *(max(start,r.start) for r in windows), *(min(end,r.end) for r in windows)})
    users = {}
    background = unassigned = 0.0
    by_request = {}
    for lo,hi in zip(edges,edges[1:]):
        energy = rate * (hi-lo)
        active = [r for r in windows if r.start < hi and r.end > lo]
        if not active:
            unassigned += energy
            continue
        share = energy/len(active)
        for r in active:
            by_request[r.event_id] = by_request.get(r.event_id,0.0) + share
            if r.background:
                background += share
            elif r.user_id:
                users[r.user_id] = users.get(r.user_id,0.0) + share
            else:
                unassigned += share
    return dict(total_j=joules, idle_j=idle, background_j=background, unassigned_j=unassigned,
                users_j=users, requests_j=by_request)

class Baseline:
    """Fixed by default. Adaptive median of externally verified idle readings.
    Only update after continuous verified idle for cooldown seconds.
    """
    def __init__(self, fixed=28.0, adaptive=False, cooldown=60, capacity=120):
        if not valid(fixed) or cooldown < 0 or capacity < 1:
            raise ValueError("invalid idle policy")
        self.fixed=fixed; self.adaptive=adaptive; self.cooldown=cooldown
        self.capacity=capacity; self.values=[]; self.since=None; self.last=None
    def observe(self, sample, verified_idle=False, max_gap=10):
        if not verified_idle or sample.utilization != 0 or not valid(sample.watts):
            self.since=None; self.last=None
            return
        if self.last is None or not 0 < sample.ts-self.last <= max_gap:
            self.since=sample.ts
        self.last=sample.ts
        if self.adaptive and sample.ts-self.since >= self.cooldown:
            self.values=(self.values+[sample.watts])[-self.capacity:]
    @property
    def watts(self):
        return median(self.values) if self.adaptive and self.values else self.fixed
