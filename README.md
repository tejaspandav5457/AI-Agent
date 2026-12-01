# HBV3 Device Monitoring & Notification System

An automated replacement for the manual **HBV3 Device Troubleshooting SOP**
(v1.2). It continuously syncs device status, classifies every device into
Online / Offline / Online-Stock / Offline-Stock, and — the moment a device
in a technician's custody goes offline — runs a WhatsApp → SMS → Voice-call
alert cascade, with full logging, 30-minute dedup, 2-hour escalation to
Team Leaders, a live dashboard, and a daily report.

See also: `docs/ARCHITECTURE.md` (system design) and `docs/WORKFLOW.md`
(end-to-end flow, including how it maps onto the original SOP).

---

## 1. What's included

```
hbv3-monitoring-system/
├── README.md                     <- you are here
├── docs/
│   ├── ARCHITECTURE.md
│   └── WORKFLOW.md
├── database/
│   └── schema.sql                 <- full DB schema (Postgres/MySQL/SQLite)
├── backend/
│   ├── requirements.txt
│   ├── .env.example
│   ├── app/
│   │   ├── main.py                 <- FastAPI entrypoint
│   │   ├── config.py                <- settings from environment
│   │   ├── database.py               <- SQLAlchemy engine/session
│   │   ├── models.py                  <- ORM models (mirrors schema.sql)
│   │   ├── schemas.py                  <- API request/response shapes
│   │   ├── scheduler.py                 <- APScheduler jobs (sync/escalate/report)
│   │   ├── services/
│   │   │   ├── device_sync.py            <- pulls status from FleetView / Excel
│   │   │   ├── status_classifier.py       <- ONLINE/OFFLINE/*_STOCK logic
│   │   │   ├── notification_service.py     <- WhatsApp -> SMS -> Voice cascade
│   │   │   ├── escalation_service.py        <- 2-hour Team Leader escalation
│   │   │   └── report_service.py             <- daily Excel report
│   │   └── routers/
│   │       ├── devices.py                     <- device list + technician breakdown
│   │       ├── dashboard.py                    <- summary counts for the UI
│   │       ├── reports.py                       <- list/download/generate reports
│   │       └── webhooks.py                       <- Twilio delivery + reply callbacks
│   └── scripts/
│       └── excel_import.py                        <- seed technicians/devices from Excel
└── frontend/
    └── dashboard.html                              <- live status board (open in a browser)
```

## 2. How it maps to your current process

| Your current manual step | Automated by |
|---|---|
| Open Google Sheet, collect Unit IDs | `device_sync.py` reads device IDs already in the DB (seeded once via `excel_import.py`) |
| Check battery/status portal, paste into sheet | `device_sync.fetch_from_portal()` calls the same FleetView endpoint automatically |
| Calculate `=NOW() - datetime` | `device_sync.sync_devices()` computes `diff_days` on every sync |
| Classify Online/Offline (0–3 / ≥4 days) | `status_classifier.py`, extended with your Stock/Deployed dimension |
| Manually message technician, escalate | `notification_service.py` + `escalation_service.py` — automatic |
| No structured log today | `notifications_log` table + dashboard "Technician Response" column |

## 3. Prerequisites

- Python 3.11+
- A Twilio account with **WhatsApp Business API**, **SMS**, and **Voice**
  enabled (a single account covers all three) — or swap the three
  `_try_*` functions in `notification_service.py` for another provider
- A server (or always-on machine) reachable at a public URL, so Twilio
  can call back your `/webhooks/twilio/...` endpoints with delivery
  status and technician replies. A tunnel like `ngrok` works for a pilot.
- Read access to the existing FleetView monitoring sheet / status portal

## 4. Step-by-step setup

### Step 1 — Install dependencies
```bash
cd backend
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### Step 2 — Configure environment
```bash
cp .env.example .env
```
Edit `.env`:
- `DATABASE_URL` — leave as SQLite for a quick pilot, or point at Postgres
  for production (multiple concurrent users, e.g. the dashboard + API).
- `TWILIO_*` — from your Twilio console.
- `PUBLIC_BASE_URL` — the URL Twilio can reach (e.g. your ngrok URL or
  production domain) so delivery-status webhooks work.
- `SYNC_SOURCE` — `portal` to call FleetView directly, or `excel` to read
  a CSV/Excel export you drop at `MONITORING_EXPORT_PATH` on a schedule.
- Business rules (`DEDUP_WINDOW_MINUTES`, `ESCALATION_THRESHOLD_MINUTES`,
  `OFFLINE_THRESHOLD_DAYS`, `SYNC_INTERVAL_MINUTES`, `DAILY_REPORT_TIME`)
  — tune to match your operations.

### Step 3 — Create the database
```bash
# Option A: let SQLAlchemy create tables automatically (dev/pilot)
#   -> happens automatically on first app startup, nothing to do here.

# Option B: apply the schema explicitly (recommended for Postgres/MySQL)
psql "$DATABASE_URL" -f ../database/schema.sql
```

### Step 4 — Seed master data (technicians, team leaders, devices)
Export your current monitoring sheet to Excel with these columns:
`Device ID | Device Name | Technician Name | Technician Mobile | Location |
Current Status | Stock Status | Team Leader Name | Team Leader Mobile`

```bash
python scripts/excel_import.py /path/to/master_sheet.xlsx
```
Re-run this any time you onboard a new technician or device — it upserts,
it won't duplicate existing records.

### Step 5 — Run the backend
```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```
This starts the API **and** the background scheduler (sync every
`SYNC_INTERVAL_MINUTES`, escalation check every 15 min, daily report at
`DAILY_REPORT_TIME`). Visit `http://localhost:8000/health` to confirm it's up,
and `http://localhost:8000/docs` for interactive API docs (auto-generated
by FastAPI).

### Step 6 — Register Twilio webhooks
In the Twilio console, point your WhatsApp sender, SMS number, and voice
number's status callbacks / inbound webhook at:
```
{PUBLIC_BASE_URL}/webhooks/twilio/whatsapp-status
{PUBLIC_BASE_URL}/webhooks/twilio/sms-status
{PUBLIC_BASE_URL}/webhooks/twilio/call-status
{PUBLIC_BASE_URL}/webhooks/twilio/inbound-reply
```

### Step 7 — Open the dashboard
Open `frontend/dashboard.html` directly in a browser (or serve it via any
static file host / nginx). If the API isn't on `localhost:8000`, set the
API base before the script runs:
```html
<script>window.HBV3_API_BASE = "https://your-api-domain.com";</script>
```
It auto-refreshes every 30 seconds.

### Step 8 — Test the cascade end-to-end
1. In the DB (or via `/docs` → a small `PATCH` endpoint you can add), set
   one test device's `stock_status = WITH_TECHNICIAN` and push its
   `last_comm_datetime` back beyond `OFFLINE_THRESHOLD_DAYS`.
2. Wait for the next `sync_job` run (or trigger it manually — see below).
3. Confirm: `notifications_log` gets a `WHATSAPP` row, the technician
   receives the message, and the dashboard shows it as `OFFLINE_STOCK`.
4. To test escalation quickly, temporarily set
   `ESCALATION_THRESHOLD_MINUTES=1` in `.env` and restart.

To trigger jobs manually without waiting for the schedule, open a Python
shell in the `backend` folder:
```python
from app.scheduler import sync_job, escalation_job, daily_report_job
sync_job()
escalation_job()
daily_report_job()
```

## 5. Extending this pilot

- **Swap Twilio** for another provider (Meta Cloud API, Gupshup, etc.) by
  rewriting only the three `_try_whatsapp` / `_try_sms` / `_try_voice_call`
  functions in `notification_service.py` — nothing else needs to change.
- **Multi-user auth** — this pilot has no login; add an auth layer
  (e.g. FastAPI's OAuth2 password flow, or SSO) before exposing it beyond
  your internal network.
- **Manual status override / device detail page** — add a `PATCH
  /api/devices/{id}` endpoint and a device-detail view in the dashboard.
- **Email daily report** — `report_service.py` already writes an `.xlsx`;
  add an SMTP or SendGrid call at the end of `daily_report_job()`.

## 6. Original SOP

The manual procedure this system automates is `HBV3_Troubleshooting_SOP_V1_2_02_July_2026.pdf`
(Transworld Technologies / FleetView), included in this repo for reference
alongside `docs/WORKFLOW.md`, which shows exactly which SOP step each
service replaces.
