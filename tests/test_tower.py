from datetime import date

import pandas as pd

from tower.dashboard import render
from tower.data import Config, generate
from tower.ops import capacity_alerts, on_leave, sla_status, triage

CFG = Config()


def test_sla_buckets():
    t = pd.DataFrame({"ticket_id": ["a", "b", "c", "d"], "status": ["in_progress"] * 3 + ["closed"],
                      "deadline": [date(2026, 12, 15), date(2026, 12, 17), date(2026, 12, 30), date(2026, 12, 1)]})
    s = sla_status(t, date(2026, 12, 16)).set_index("ticket_id").sla
    assert s.to_dict() == {"a": "breached", "b": "at risk", "c": "on track", "d": "closed"}


def test_triage_assigns_each_ticket_once_to_available_same_squad_analyst():
    tickets, analysts, off = generate(CFG)
    out = triage(tickets, analysts, off, CFG.today)
    new = out[out.get("assigned_by") == "triage"]
    assert len(new) > 0 and new.ticket_id.is_unique
    squad_of = analysts.set_index("analyst").squad
    assert (new.assignee.map(squad_of) == new.squad).all()
    assert not set(new.assignee) & on_leave(off, CFG.today)


def test_triage_prioritises_earliest_deadline():
    tickets, analysts, off = generate(CFG)
    out = triage(tickets, analysts, off, CFG.today)
    left = out[out.status == "unassigned"]
    done = out[out.get("assigned_by") == "triage"]
    for squad in left.squad.unique():
        if squad in set(done.squad):
            assert done[done.squad == squad].deadline.min() <= left[left.squad == squad].deadline.min()


def test_capacity_alerts_respect_threshold():
    _, analysts, off = generate(CFG)
    a = capacity_alerts(analysts, off, CFG.today)
    assert (a.share_off > 0.3).all()


def test_dashboard_renders():
    html = render(CFG)
    assert "Complaints control tower" in html and "<table>" in html
