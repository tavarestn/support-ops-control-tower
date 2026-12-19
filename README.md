# Support Ops Control Tower

![tests](https://github.com/tavarestn/support-ops-control-tower-/actions/workflows/ci.yml/badge.svg)
![python](https://img.shields.io/badge/python-3.12-blue)
![output](https://img.shields.io/badge/output-single--file%20HTML-163300)

**One screen for a complaints operation under regulatory deadlines: which tickets are about to breach,
which ones are in the wrong squad, who should be warned before D10, who has capacity, and which days
the team will be short-staffed.**

Complaint teams often run on spreadsheets exported from the ticketing tool every morning. Two analysts
pick the same ticket, a ticket sits for days in the wrong squad before anyone notices, nobody sees the
deadline until it is too late, and holiday overlaps are discovered on the day. I built live tooling for exactly this situation; this project rebuilds the idea from scratch
with synthetic data.

![Dashboard](docs/screenshot.png)

> Synthetic tickets and analysts only. Personal project, not affiliated with any employer.

## What it does

| Module | Detail |
|---|---|
| **SLA status** | Business-day countdown with the Brazilian national calendar; each open ticket is on track, at risk (2 business days or fewer) or breached |
| **Fair triage** | Unassigned tickets, earliest deadline first, go to the least-loaded analyst of the right squad who is not on leave, capped at two days of queued work. Each ticket is claimed once |
| **Wrong-squad check** | Reads each open ticket's subject, routes it with a keyword table (accent-insensitive) and lists the ones sitting in another squad, most urgent first, with the keyword that decided it. Misrouted tickets go back to the right queue before triage |
| **Early warning before D10** | The regulatory deadline is 10 business days. From D7 on, every open ticket gets a level (D7, D8, D9 = last business day, D10 = due today, then overdue) and an owner; tickets with no owner are flagged to the squad queue |
| **Analyst messages** | One short message per analyst, in Portuguese, ready for Slack or Teams: their cases near the deadline and any ticket that looks like it belongs to another squad |
| **Capacity alerts** | Flags the business days in the next 20 when more than 30% of a squad is off at the same time |
| **Dashboard** | A single self-contained HTML file: open it locally or host it on GitHub Pages, no server |

## Run it

```bash
git clone https://github.com/tavarestn/support-ops-control-tower-.git
cd support-ops-control-tower
pip install -r requirements.txt
PYTHONPATH=src python -m tower.dashboard --out docs/index.html
pytest -q
```

Swap [`data.py`](src/tower/data.py) for an export or API call from your ticketing tool and the rest stays the same.

---
Built by **Antonio Tavares**: KYC, financial crime, data and AI automation.
