# ANZY AI — Lead Generation Agent

A production-ready conversational lead generation agent built with **Flask**, **Claude AI** (claude-sonnet-4-20250514), and **Twilio WhatsApp**. Deployed on Railway.

---

## Features

- **AI Conversation** — Claude holds a warm, natural conversation to collect lead info
- **Lead Scoring** — Automatic HOT / WARM / COLD tier based on a 100-point scoring system
- **Owner Alerts** — Instant WhatsApp notification when a new lead is captured
- **Auto Follow-ups** — WhatsApp message to the lead at 24 h and 48 h after capture
- **Daily Report** — WhatsApp summary sent to the owner every morning at 08:00 WAT
- **Lead Dashboard** — Protected REST endpoint to query all leads and stats
- **Persistent Storage** — Leads saved to `leads.json` (swap for a database as needed)

---

## Lead Scoring Breakdown

| Signal | Points |
|---|---|
| Daily WhatsApp messages ≥ 500 | 35 |
| Daily WhatsApp messages 200–499 | 25 |
| Daily WhatsApp messages 50–199 | 15 |
| Daily WhatsApp messages < 50 | 5 |
| Has a website | 10 |
| No website | 5 |
| Established business type | 15 |
| Generic business type | 10 |
| High-value service interest (bot / automation) | 20 |
| Customer support interest | 15 |
| General inquiry | 5 |
| Major city (Lagos, Abuja, PH …) | 10 |
| Other city | 5 |
| Phone number provided | 10 |
| **Max total** | **100** |

**HOT** = 70+ &nbsp;|&nbsp; **WARM** = 40–69 &nbsp;|&nbsp; **COLD** = below 40

---

## Quick Start (local)

```bash
# 1. Clone and enter the project
git clone <repo-url>
cd lead-gen-agent

# 2. Create virtual environment
python -m venv venv
source venv/bin/activate   # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
cp .env.example .env
# Edit .env and fill in your real keys

# 5. Run
python app.py
```

The server starts at `http://localhost:5000`.

---

## API Reference

### `POST /lead-chat`

Send a visitor message. Start a new conversation by omitting `session_id`; pass it back on every subsequent turn.

**Request body**
```json
{
  "session_id": "optional-uuid-from-previous-response",
  "message": "Hi, I want to learn more about ANZY AI"
}
```

**Response**
```json
{
  "session_id": "550e8400-e29b-41d4-a716-446655440000",
  "reply": "Hello! I am Anzy from ANZY AI ...",
  "lead_captured": false,
  "lead_id": null
}
```

Once all 7 fields are collected `lead_captured` becomes `true` and `lead_id` is set.

---

### `GET /leads?key=DASHBOARD_KEY`

Returns all leads and summary stats. Requires the `DASHBOARD_KEY` value as a query param or `X-Dashboard-Key` header.

**Response**
```json
{
  "stats": { "total": 42, "today": 3, "hot": 12, "warm": 20, "cold": 10 },
  "leads": [ { "id": "...", "name": "...", "tier": "HOT", "score": 85, ... } ]
}
```

---

### `GET /test-report?key=DASHBOARD_KEY`

Immediately triggers the daily WhatsApp report to the owner. Useful for testing your Twilio setup.

---

### `GET /`

HTML status dashboard — shows agent health, scheduler status, and endpoint list.

---

## Deploying to Railway

1. Push this repo to GitHub.
2. Create a new project on [Railway](https://railway.app) → **Deploy from GitHub repo**.
3. Set the following environment variables in Railway's **Variables** tab:

| Variable | Value |
|---|---|
| `ANTHROPIC_API_KEY` | Your Anthropic key |
| `TWILIO_ACCOUNT_SID` | From Twilio console |
| `TWILIO_AUTH_TOKEN` | From Twilio console |
| `AGENT_NUMBER` | `whatsapp:+14155238886` |
| `OWNER_NUMBER` | `whatsapp:+2348012345678` |
| `DASHBOARD_KEY` | A long random secret string |

Railway auto-injects `PORT` — do not set it manually.

4. Railway detects the `Procfile` and deploys automatically. Done!

---

## Twilio WhatsApp Setup

**Sandbox (testing)**
1. Go to Twilio Console → Messaging → Try it out → Send a WhatsApp message
2. Follow the join instructions from your phone
3. Set `AGENT_NUMBER=whatsapp:+14155238886` (Twilio sandbox number)

**Production**
1. Apply for a WhatsApp Business number through Twilio
2. Update `AGENT_NUMBER` to your approved number
3. Create message templates for follow-up messages (required by WhatsApp for outbound)

---

## Collected Lead Fields

| Field | Type | Description |
|---|---|---|
| `name` | string | Visitor's full name |
| `business_type` | string | Their industry / business category |
| `city` | string | City of operation |
| `phone` | string | WhatsApp number with country code |
| `daily_messages` | integer | Approx. daily WhatsApp messages handled |
| `has_website` | boolean | Whether they have a website |
| `service_interest` | string | Which ANZY AI service they want |
| `score` | integer | Calculated lead score (0–100) |
| `tier` | string | HOT / WARM / COLD |
| `created_at` | ISO string | UTC timestamp of capture |
| `followup_24h_sent` | boolean | Whether 24h follow-up was sent |
| `followup_48h_sent` | boolean | Whether 48h follow-up was sent |

---

## Scheduler Jobs

| Job | Schedule | Description |
|---|---|---|
| `run_followups` | Every hour | Checks all leads; sends 24h and 48h WhatsApp follow-ups |
| `send_daily_report` | 08:00 WAT daily | Sends lead summary to owner via WhatsApp |

> **Note:** The scheduler runs in-process. Railway keeps the dyno alive so scheduled jobs run reliably. With `--workers 1` in the Procfile there is no duplicate execution risk.

---

## Project Structure

```
lead-gen-agent/
├── app.py            # Main Flask application
├── requirements.txt  # Python dependencies
├── Procfile          # Railway / Heroku process definition
├── .env.example      # Environment variable template
├── README.md         # This file
└── leads.json        # Auto-created at runtime
```

---

*Powered by ANZY AI 🤖*
