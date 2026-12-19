"""SLA status, fair triage and capacity checks for a complaints operation."""
from __future__ import annotations

from datetime import date, timedelta

import pandas as pd

from .calendar_br import business_days_between, is_business_day


def sla_status(tickets: pd.DataFrame, today: date, at_risk_days: int = 2) -> pd.DataFrame:
    t = tickets.copy()
    t["business_days_left"] = [business_days_between(today, d) if d >= today else -business_days_between(d, today)
                               for d in t.deadline]
    open_ = t.status != "closed"
    t["sla"] = "closed"
    t.loc[open_ & (t.deadline < today), "sla"] = "breached"
    t.loc[open_ & (t.deadline >= today) & (t.business_days_left <= at_risk_days), "sla"] = "at risk"
    t.loc[open_ & (t.business_days_left > at_risk_days), "sla"] = "on track"
    return t


def on_leave(time_off: pd.DataFrame, day: date) -> set[str]:
    m = (time_off.start <= day) & (time_off.end >= day)
    return set(time_off.loc[m, "analyst"])


def triage(tickets: pd.DataFrame, analysts: pd.DataFrame, time_off: pd.DataFrame, today: date) -> pd.DataFrame:
    """Assign unassigned tickets, most urgent first, to the least-loaded available analyst of the squad.

    Each ticket is claimed exactly once (the function returns a new assignment column), which is the
    property a shared spreadsheet cannot guarantee when two analysts pick the same row.
    """
    t = tickets.copy()
    away = on_leave(time_off, today)
    load = t[t.status == "in_progress"].groupby("assignee").size().to_dict()
    cap = analysts.set_index("analyst").daily_capacity.to_dict()
    queue = t[t.status == "unassigned"].sort_values(["deadline", "priority"], ascending=[True, False])
    for idx, row in queue.iterrows():
        pool = [a for a in analysts.loc[analysts.squad == row.squad, "analyst"] if a not in away]
        pool = [a for a in pool if load.get(a, 0) < cap[a] * 2]  # never more than two days of work queued
        if not pool:
            continue
        chosen = min(pool, key=lambda a: (load.get(a, 0) / cap[a], a))
        t.at[idx, "assignee"], t.at[idx, "status"] = chosen, "in_progress"
        t.at[idx, "assigned_by"] = "triage"
        load[chosen] = load.get(chosen, 0) + 1
    return t


def capacity_alerts(analysts: pd.DataFrame, time_off: pd.DataFrame, start: date, days: int = 20,
                    max_share_off: float = 0.3) -> pd.DataFrame:
    """Business days in the next `days` where too many analysts of a squad are off at the same time."""
    rows = []
    for i in range(days):
        d = start + timedelta(days=i)
        if not is_business_day(d):
            continue
        away = on_leave(time_off, d)
        for squad, g in analysts.groupby("squad"):
            off = [a for a in g.analyst if a in away]
            share = len(off) / len(g)
            if share > max_share_off:
                rows.append({"date": d, "squad": squad, "off": ", ".join(off), "share_off": share,
                             "capacity_left": int(g[~g.analyst.isin(off)].daily_capacity.sum())})
    return pd.DataFrame(rows, columns=["date", "squad", "off", "share_off", "capacity_left"])
