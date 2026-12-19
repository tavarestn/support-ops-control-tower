"""Synthetic complaint-operations data: tickets, analysts and planned time off."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .calendar_br import add_business_days

SQUADS = ["Cards", "Pix & Accounts", "Loans", "Collections"]


@dataclass
class Config:
    today: date = date(2026, 12, 16)
    n_tickets: int = 420
    n_analysts: int = 16
    sla_business_days: int = 10
    seed: int = 3


def generate(cfg: Config | None = None):
    cfg = cfg or Config()
    rng = np.random.default_rng(cfg.seed)
    analysts = pd.DataFrame({
        "analyst": [f"AN{i:02d}" for i in range(1, cfg.n_analysts + 1)],
        "squad": [SQUADS[i % len(SQUADS)] for i in range(cfg.n_analysts)],
        "daily_capacity": rng.choice([5, 6, 7, 8], size=cfg.n_analysts),
    })
    received = [cfg.today - timedelta(days=int(d)) for d in rng.integers(0, 16, cfg.n_tickets)]
    tickets = pd.DataFrame({
        "ticket_id": [f"TK-{i:05d}" for i in range(cfg.n_tickets)],
        "squad": rng.choice(SQUADS, size=cfg.n_tickets, p=[0.3, 0.35, 0.2, 0.15]),
        "received": received,
        "priority": rng.choice(["Normal", "High"], size=cfg.n_tickets, p=[0.8, 0.2]),
    })
    tickets["deadline"] = [add_business_days(r, cfg.sla_business_days) for r in tickets.received]
    status = rng.choice(["closed", "in_progress", "unassigned"], size=cfg.n_tickets, p=[0.62, 0.23, 0.15])
    tickets["status"] = status
    tickets["assignee"] = [
        rng.choice(analysts.loc[analysts.squad == s, "analyst"]) if st != "unassigned" else None
        for s, st in zip(tickets.squad, status)
    ]
    time_off = []
    for a in analysts.analyst:
        if rng.random() < 0.45:
            start = cfg.today + timedelta(days=int(rng.integers(-3, 20)))
            time_off.append({"analyst": a, "start": start, "end": start + timedelta(days=int(rng.integers(1, 12)))})
    return tickets, analysts, pd.DataFrame(time_off, columns=["analyst", "start", "end"])
