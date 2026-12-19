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


# --- Routing check: is the ticket in the right squad? -------------------------------------------
import re  # noqa: E402
import unicodedata  # noqa: E402

ROUTING = {  # keyword (accent-free, lower case) -> squad that owns it
    "Cards": ["cartao", "fatura", "anuidade"],
    "Pix & Accounts": ["pix", "chave pix", "conta encerrada", "saldo"],
    "Loans": ["emprestimo", "juros", "consignado", "portabilidade", "credito"],
    "Collections": ["divida", "negativad", "ligacoes de cobranca", "renegociacao"],
}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()


def route(subject: str) -> tuple[str | None, str]:
    """Suggested squad for a subject and the keyword that decided it. None when no rule or a tie."""
    text = _fold(subject)
    hits = {sq: [k for k in kws if re.search(rf"\b{re.escape(k)}", text)] for sq, kws in ROUTING.items()}
    scored = sorted(((len(v), sq) for sq, v in hits.items() if v), reverse=True)
    if not scored or (len(scored) > 1 and scored[0][0] == scored[1][0]):
        return None, ""
    best = scored[0][1]
    return best, ", ".join(hits[best])


def squad_mismatches(tickets: pd.DataFrame, today: date) -> pd.DataFrame:
    """Open tickets whose subject belongs to another squad, most urgent first.

    Each one costs days: the analyst who opens it has to send it on, and the deadline keeps running.
    """
    t = tickets[tickets.status != "closed"].copy()
    routed = t.subject.map(route)
    t["suggested_squad"] = [r[0] for r in routed]
    t["keyword"] = [r[1] for r in routed]
    m = t.suggested_squad.notna() & (t.suggested_squad != t.squad)
    t = t[m]
    t["business_days_left"] = [business_days_between(today, d) if d >= today else -business_days_between(d, today)
                               for d in t.deadline]
    cols = ["ticket_id", "subject", "squad", "suggested_squad", "keyword", "assignee", "deadline", "business_days_left"]
    return t.sort_values("deadline")[cols].reset_index(drop=True)


def apply_routing(tickets: pd.DataFrame) -> pd.DataFrame:
    """Move open misrouted tickets to the suggested squad; an assigned one goes back to the queue."""
    t = tickets.copy()
    routed = t.subject.map(lambda s: route(s)[0])
    m = (t.status != "closed") & routed.notna() & (routed != t.squad)
    t.loc[m, "rerouted_from"] = t.loc[m, "squad"]
    t.loc[m, "squad"] = routed[m]
    t.loc[m & (t.status == "in_progress"), ["status", "assignee"]] = ["unassigned", None]
    return t


# --- Early warning before the D10 deadline -------------------------------------------------------
LEVELS = [  # (business day of the SLA reached, label)
    (7, "D7 · 3 dias úteis para o prazo"),
    (8, "D8 · 2 dias úteis para o prazo"),
    (9, "D9 · último dia útil antes do vencimento"),
    (10, "D10 · vence hoje"),
]


def early_warnings(tickets: pd.DataFrame, today: date, sla_days: int = 10, alert_from: int = 7) -> pd.DataFrame:
    """Open tickets that reached business day `alert_from` of the SLA, with the alert level and owner.

    The point is to warn the analyst while there is still time to act, not on the day it breaches.
    """
    t = tickets[tickets.status != "closed"].copy()
    t["sla_day"] = [business_days_between(r, today) for r in t.received]
    t = t[t.sla_day >= alert_from].copy()
    label = dict(LEVELS)
    t["level"] = [label.get(d, f"D{d} · vencido há {d - sla_days} dia(s) útil(eis)") if d > sla_days or d in label
                  else label[alert_from] for d in t.sla_day]
    t["owner"] = t.assignee.fillna("fila sem dono · " + t.squad)
    cols = ["ticket_id", "owner", "squad", "subject", "received", "deadline", "sla_day", "level"]
    return t.sort_values(["sla_day", "deadline"], ascending=[False, True])[cols].reset_index(drop=True)


def analyst_messages(warnings: pd.DataFrame, mismatches: pd.DataFrame | None = None) -> dict[str, str]:
    """One short message per owner, ready to post in a chat tool (Slack, Teams)."""
    msgs: dict[str, str] = {}
    for owner, g in warnings.groupby("owner"):
        lines = [f"Bom dia, {owner}! Você tem {len(g)} caso(s) perto do prazo:"]
        for _, r in g.iterrows():
            when = "venceu" if r.sla_day > 10 else "vence"
            lines.append(f"• {r.ticket_id} ({r.subject}): {r.level}, {when} {r.deadline:%d/%m}")
        if mismatches is not None:
            wrong = mismatches[mismatches.assignee == owner]
            for _, r in wrong.iterrows():
                lines.append(f"• {r.ticket_id} parece ser de {r.suggested_squad} (palavra: {r.keyword}); "
                             "repasse antes de trabalhar")
        msgs[owner] = "\n".join(lines)
    return msgs
