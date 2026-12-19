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
    assert (new.assignee.map(squad_of) == new.squad).all()  # squad after routing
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


from tower.data import SUBJECTS  # noqa: E402
from tower.ops import analyst_messages, apply_routing, early_warnings, route, squad_mismatches  # noqa: E402


def test_router_sends_every_subject_to_its_squad():
    for squad, subjects in SUBJECTS.items():
        for s in subjects:
            assert route(s)[0] == squad, s
    assert route("Dúvida sobre o horário de atendimento")[0] is None


def test_mismatches_are_open_and_really_misrouted():
    tickets, _, _ = generate(CFG)
    mm = squad_mismatches(tickets, CFG.today)
    assert len(mm) > 0 and (mm.squad != mm.suggested_squad).all()
    assert set(mm.ticket_id) <= set(tickets[tickets.status != "closed"].ticket_id)
    fixed = apply_routing(tickets)
    assert squad_mismatches(fixed, CFG.today).empty
    moved = fixed[fixed.rerouted_from.notna()]
    assert (moved.status != "in_progress").all()


def test_early_warning_levels():
    t = pd.DataFrame({"ticket_id": ["a", "b", "c", "d"], "status": ["in_progress"] * 3 + ["closed"],
                      "assignee": ["AN01", None, "AN02", "AN01"], "squad": ["Cards"] * 4,
                      "subject": ["x"] * 4,
                      # 16 Dec 2026 (Wed): a received 7 business days earlier, b 10, c 3, d closed
                      "received": [date(2026, 12, 7), date(2026, 12, 2), date(2026, 12, 11), date(2026, 12, 1)],
                      "deadline": [date(2026, 12, 21), date(2026, 12, 16), date(2026, 12, 28), date(2026, 12, 15)]})
    w = early_warnings(t, date(2026, 12, 16)).set_index("ticket_id")
    assert set(w.index) == {"a", "b"}
    assert w.loc["a", "sla_day"] == 7 and w.loc["b", "level"].startswith("D10")
    assert w.loc["b", "owner"] == "fila sem dono · Cards"
    msgs = analyst_messages(w.reset_index())
    assert "AN01" in msgs and "a (x)" in msgs["AN01"]
