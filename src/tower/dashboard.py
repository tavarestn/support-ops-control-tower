"""Render a single-file HTML control tower (no server needed; open it in a browser or host it anywhere).

    python -m tower.dashboard --out ../docs/index.html
"""
from __future__ import annotations

import argparse
import html
from pathlib import Path

import pandas as pd

from .data import Config, generate
from .ops import (analyst_messages, apply_routing, capacity_alerts, early_warnings, sla_status,
                  squad_mismatches, triage)

CSS = """
body{font-family:Inter,system-ui,sans-serif;margin:0;background:#f6f8f4;color:#1b1b1b}
header{background:#163300;color:#fff;padding:20px 28px}header h1{margin:0;font-size:20px}
header p{margin:4px 0 0;color:#cfe9b8;font-size:13px}main{padding:20px 28px;max-width:1150px}
.kpis{display:grid;grid-template-columns:repeat(5,1fr);gap:12px;margin-bottom:20px}
.kpi{background:#fff;border-radius:10px;padding:14px;border-left:5px solid #9FE870}
.kpi b{display:block;font-size:26px}.kpi span{font-size:12px;color:#555}
.kpi.red{border-color:#c0392b}.kpi.amber{border-color:#e0a030}
h2{font-size:15px;margin:22px 0 8px}table{border-collapse:collapse;width:100%;background:#fff;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid #e6ebe1;text-align:left}th{background:#eef4e8}
.breached{color:#c0392b;font-weight:600}.atrisk{color:#b06d00;font-weight:600}
.bar{height:10px;background:#9FE870;border-radius:5px}
footer{font-size:11px;color:#777;padding:10px 28px 30px}
"""


def table(df: pd.DataFrame, cls_col: str | None = None) -> str:
    df = df.astype(object).where(df.notna(), "—")
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    rows = []
    for _, r in df.iterrows():
        cls = {"breached": "breached", "at risk": "atrisk"}.get(r.get(cls_col, ""), "") if cls_col else ""
        rows.append("<tr>" + "".join(f"<td class='{cls}'>{html.escape(str(v))}</td>" for v in r) + "</tr>")
    return f"<table><tr>{head}</tr>{''.join(rows) or '<tr><td>None</td></tr>'}</table>"


def render(cfg: Config | None = None) -> str:
    cfg = cfg or Config()
    tickets, analysts, time_off = generate(cfg)
    mismatches = squad_mismatches(tickets, cfg.today)
    warnings = early_warnings(tickets, cfg.today, cfg.sla_business_days)
    messages = analyst_messages(warnings, mismatches)
    routed = apply_routing(tickets)
    after = sla_status(triage(routed, analysts, time_off, cfg.today), cfg.today)
    open_ = after[after.status != "closed"]
    counts = open_.sla.value_counts()
    assigned_now = int((after.get("assigned_by") == "triage").sum()) if "assigned_by" in after else 0
    alerts = capacity_alerts(analysts, time_off, cfg.today)

    by_squad = (open_.groupby("squad").sla.value_counts().unstack(fill_value=0)
                .reindex(columns=["on track", "at risk", "breached"], fill_value=0).reset_index())
    load = (open_.groupby("assignee").size().rename("open").reset_index()
            .merge(analysts, left_on="assignee", right_on="analyst").sort_values("open", ascending=False))
    load["days_of_work"] = (load.open / load.daily_capacity).round(1)
    urgent = (open_[open_.sla.isin(["breached", "at risk"])]
              .sort_values("deadline")[["ticket_id", "squad", "priority", "deadline", "business_days_left",
                                        "assignee", "sla"]].head(25))
    if not alerts.empty:
        alerts = alerts.assign(share_off=(alerts.share_off * 100).round().astype(int).astype(str) + "%")

    kpi = lambda v, label, c="": f"<div class='kpi {c}'><b>{v}</b><span>{label}</span></div>"  # noqa: E731
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Complaints control tower</title>
<style>{CSS}</style></head><body>
<header><h1>Complaints control tower</h1><p>Snapshot {cfg.today} · synthetic data · SLA {cfg.sla_business_days} business days</p></header>
<main>
<div class="kpis">
{kpi(len(open_), "open tickets")}{kpi(counts.get("at risk", 0), "at risk (≤2 business days)", "amber")}
{kpi(counts.get("breached", 0), "past deadline", "red")}{kpi(assigned_now, "assigned by triage just now")}
{kpi(int((after.status == "unassigned").sum()), "still unassigned (no capacity)", "amber" if (after.status == "unassigned").any() else "")}
</div>
<div class="kpis">
{kpi(len(mismatches), "open tickets in the wrong squad", "amber" if len(mismatches) else "")}
{kpi(int((warnings.sla_day.between(7, 9)).sum()), "early warnings, D7 to D9 (still time to act)", "amber")}
{kpi(int((warnings.sla_day == cfg.sla_business_days).sum()), "due today (D10)", "red")}
{kpi(warnings.owner.nunique(), "analysts and queues notified")}
{kpi(int((warnings.owner.str.startswith("fila")).sum()), "warnings with no owner yet", "red")}
</div>
<h2>Tickets in the wrong squad (routing check on the subject)</h2>{table(mismatches.head(20))}
<h2>Early warnings before the D10 deadline</h2>{table(warnings.head(25))}
<h2>Example message sent to one analyst</h2><pre style="background:#fff;padding:12px;border-radius:8px;font-size:13px;white-space:pre-wrap">{html.escape(next(iter(messages.values()), ""))}</pre>
<h2>Open tickets by squad</h2>{table(by_squad)}
<h2>Most urgent tickets</h2>{table(urgent, "sla")}
<h2>Analyst load (open tickets ÷ daily capacity)</h2>{table(load[["analyst", "squad", "open", "daily_capacity", "days_of_work"]])}
<h2>Capacity alerts, next 20 days (more than 30% of a squad off)</h2>{table(alerts)}
</main><footer>Built by Antonio Tavares · github.com/tavarestn/support-ops-control-tower</footer></body></html>"""


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--out", default="docs/index.html")
    out = Path(ap.parse_args().out); out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render())
    print(f"Dashboard written to {out}")
