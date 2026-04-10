#!/usr/bin/env python3
"""
ANZY AI Lead Generation Agent
Flask + Claude AI + Twilio WhatsApp + APScheduler
"""

import os
import re
import json
import uuid
import logging
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS
from anthropic import Anthropic
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from twilio.rest import Client as TwilioClient
from dotenv import load_dotenv

load_dotenv()

# ── Logging ───────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── Flask ─────────────────────────────────────────────────────────────────────
app = Flask(__name__)
CORS(app)

# ── Config ────────────────────────────────────────────────────────────────────
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")
TWILIO_ACCOUNT_SID = os.environ.get("TWILIO_ACCOUNT_SID", "")
TWILIO_AUTH_TOKEN  = os.environ.get("TWILIO_AUTH_TOKEN", "")
AGENT_NUMBER       = os.environ.get("AGENT_NUMBER", "")   # whatsapp:+14155238886
OWNER_NUMBER       = os.environ.get("OWNER_NUMBER", "")   # whatsapp:+2348012345678
DASHBOARD_KEY      = os.environ.get("DASHBOARD_KEY", "anzy-secret-key")
LEADS_FILE         = os.environ.get("LEADS_FILE", "leads.json")
MODEL              = "claude-sonnet-4-20250514"

# ── API clients ───────────────────────────────────────────────────────────────
anthropic_client = Anthropic(api_key=ANTHROPIC_API_KEY)
twilio_client    = TwilioClient(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)

# ── In-memory session store ───────────────────────────────────────────────────
# { session_id: { "messages": [...], "lead_captured": bool } }
sessions: dict = {}

# ── System prompt ─────────────────────────────────────────────────────────────
SYSTEM_PROMPT = """
You are Anzy, a warm and knowledgeable sales assistant for ANZY AI — a Nigerian tech
company that helps businesses automate WhatsApp communication with intelligent AI bots.

Your goal: have a genuine, friendly conversation with website visitors, understand
their needs, and collect their information naturally — never like a form.

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
INFORMATION YOU MUST COLLECT (all 7):
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
1. Full name
2. Business type / industry
3. City they operate in
4. WhatsApp phone number (with country code)
5. Approximate daily WhatsApp messages their business handles
6. Whether they have a website (yes / no)
7. Which ANZY AI service interests them most:
   • WhatsApp Automation Bot
   • Customer Support Agent
   • Lead Generation Agent
   • Sales & Order Bot
   • General inquiry / not sure yet

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
CONVERSATION RULES:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
- Open by introducing yourself and asking for the visitor's name
- Ask 1-2 questions at a time — conversational, never a questionnaire
- Empathise with pain points; briefly connect them to ANZY AI solutions
- Keep each reply concise (2-4 sentences)
- Use a warm, professional tone with a light West African flavour where natural
- If they seem hesitant about the phone number, explain it is only for WhatsApp demos
- Never invent or assume data — only use what the visitor explicitly tells you

━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
LEAD CAPTURE — CRITICAL:
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
When you have collected ALL 7 items, append this exact block at the very end of your
reply (after your conversational message), with real values substituted:

LEAD_DATA_COLLECTED:
{"name":"Full Name","business_type":"their business","city":"their city","phone":"+2348012345678","daily_messages":200,"has_website":true,"service_interest":"WhatsApp Automation Bot"}

Rules for the block:
- Output it ONCE, only when all 7 pieces are confirmed
- daily_messages must be an integer (estimate if they say "a lot" = 500, "a few" = 30)
- has_website must be boolean true or false
- Do NOT output the block until you genuinely have every field
- After outputting it, warmly tell the visitor someone from ANZY AI will reach out shortly
"""

# ── Lead persistence ──────────────────────────────────────────────────────────

def load_leads() -> list:
    if not os.path.exists(LEADS_FILE):
        return []
    with open(LEADS_FILE, "r") as f:
        return json.load(f)


def save_leads(leads: list) -> None:
    with open(LEADS_FILE, "w") as f:
        json.dump(leads, f, indent=2, default=str)


# ── Lead scoring ──────────────────────────────────────────────────────────────

def score_lead(data: dict) -> tuple:
    score = 0

    # Daily messages (max 35 pts)
    msgs = int(data.get("daily_messages", 0))
    if msgs >= 500:
        score += 35
    elif msgs >= 200:
        score += 25
    elif msgs >= 50:
        score += 15
    else:
        score += 5

    # Has website (5 or 10 pts)
    score += 10 if data.get("has_website") else 5

    # Business type (5-15 pts)
    biz = str(data.get("business_type", "")).lower()
    established = [
        "retail", "restaurant", "hotel", "clinic", "hospital", "pharmacy",
        "school", "logistics", "ecommerce", "bank", "supermarket", "fashion",
        "real estate", "insurance", "fintech", "agency", "salon", "bakery",
    ]
    if any(k in biz for k in established):
        score += 15
    elif biz:
        score += 10
    else:
        score += 5

    # Service interest (5-20 pts)
    interest = str(data.get("service_interest", "")).lower()
    high_value = ["automation", "bot", "agent", "sales", "order", "lead"]
    if any(k in interest for k in high_value):
        score += 20
    elif "support" in interest:
        score += 15
    else:
        score += 5

    # City (5 or 10 pts)
    city = str(data.get("city", "")).lower()
    major_cities = [
        "lagos", "abuja", "port harcourt", "kano", "ibadan", "enugu",
        "benin", "kaduna", "onitsha", "owerri", "warri", "asaba",
    ]
    score += 10 if any(c in city for c in major_cities) else 5

    # Phone provided (0 or 10 pts)
    score += 10 if data.get("phone") else 0

    # Determine tier
    if score >= 70:
        tier = "HOT"
    elif score >= 40:
        tier = "WARM"
    else:
        tier = "COLD"

    return score, tier


# ── WhatsApp helpers ──────────────────────────────────────────────────────────

def _fmt_wa(phone: str) -> str:
    """Normalise a phone number to whatsapp:+XXXXXXXX format."""
    phone = str(phone).strip().replace(" ", "").replace("-", "")
    if not phone.startswith("+"):
        phone = "+234" + phone.lstrip("0") if phone.startswith("0") else "+" + phone
    return phone if phone.startswith("whatsapp:") else "whatsapp:" + phone


def send_whatsapp(to: str, body: str) -> bool:
    try:
        twilio_client.messages.create(
            from_=AGENT_NUMBER,
            to=_fmt_wa(to),
            body=body,
        )
        logger.info("WhatsApp sent to %s", to)
        return True
    except Exception as exc:
        logger.error("WhatsApp send failed to %s: %s", to, exc)
        return False


def notify_owner(lead: dict) -> None:
    emoji = {"HOT": "🔥", "WARM": "🌤️", "COLD": "❄️"}.get(lead["tier"], "")
    msg = (
        f"🎯 *New Lead — ANZY AI*\n\n"
        f"{emoji} *Tier:* {lead['tier']}  |  *Score:* {lead['score']}/100\n\n"
        f"👤 *Name:* {lead['name']}\n"
        f"🏢 *Business:* {lead['business_type']}\n"
        f"📍 *City:* {lead['city']}\n"
        f"📞 *Phone:* {lead['phone']}\n"
        f"💬 *Daily msgs:* {lead['daily_messages']}\n"
        f"🌐 *Has website:* {'Yes' if lead['has_website'] else 'No'}\n"
        f"⭐ *Interest:* {lead['service_interest']}\n"
        f"🕐 *Captured:* {lead['created_at'][:16].replace('T', ' ')} UTC"
    )
    raw_owner = OWNER_NUMBER.replace("whatsapp:", "")
    send_whatsapp(raw_owner, msg)


# ── Follow-up messages ────────────────────────────────────────────────────────

def send_followup_24h(lead: dict) -> None:
    msg = (
        f"Hello {lead['name']}! 👋\n\n"
        f"This is Anzy from *ANZY AI*. I wanted to follow up on your interest in our "
        f"*{lead['service_interest']}*.\n\n"
        f"We help {lead['business_type']} businesses handle hundreds of WhatsApp "
        f"messages automatically — 24/7 — so you never miss a customer again.\n\n"
        f"Would you like a *quick personalised demo*? Just reply *DEMO* and we will "
        f"set it up right away! 🚀\n\n"
        f"— Anzy | ANZY AI Team"
    )
    send_whatsapp(lead["phone"], msg)


def send_followup_48h(lead: dict) -> None:
    msg = (
        f"Hi {lead['name']}! 😊\n\n"
        f"One last message from *ANZY AI* — we know you are busy running your "
        f"business in {lead['city']}!\n\n"
        f"We are currently offering a *FREE 7-day trial* of our WhatsApp AI bot — "
        f"no credit card, no commitment.\n\n"
        f"Reply *TRIAL* to claim yours today, or *STOP* if you would prefer not to "
        f"hear from us. We respect your choice either way! 🙌\n\n"
        f"— Anzy | ANZY AI\n"
        f"🌐 anzy.ai"
    )
    send_whatsapp(lead["phone"], msg)


# ── Scheduled jobs ────────────────────────────────────────────────────────────

def run_followups() -> None:
    """Hourly: send 24h and 48h follow-ups to eligible leads."""
    leads = load_leads()
    now = datetime.utcnow()
    dirty = False

    for lead in leads:
        try:
            created = datetime.fromisoformat(lead["created_at"])
            age_h = (now - created).total_seconds() / 3600

            if not lead.get("followup_24h_sent") and age_h >= 24:
                if lead.get("phone"):
                    send_followup_24h(lead)
                lead["followup_24h_sent"] = True
                lead["followup_24h_at"] = now.isoformat()
                dirty = True
                logger.info("24h follow-up sent to %s", lead.get("name"))

            if not lead.get("followup_48h_sent") and age_h >= 48:
                if lead.get("phone"):
                    send_followup_48h(lead)
                lead["followup_48h_sent"] = True
                lead["followup_48h_at"] = now.isoformat()
                dirty = True
                logger.info("48h follow-up sent to %s", lead.get("name"))

        except Exception as exc:
            logger.error("Follow-up error for lead %s: %s", lead.get("id"), exc)

    if dirty:
        save_leads(leads)


def send_daily_report() -> None:
    """Daily 8 AM WAT: WhatsApp summary report to the owner."""
    try:
        leads = load_leads()
        today = datetime.utcnow().date()
        today_leads = [
            l for l in leads
            if datetime.fromisoformat(l["created_at"]).date() == today
        ]

        hot  = [l for l in today_leads if l["tier"] == "HOT"]
        warm = [l for l in today_leads if l["tier"] == "WARM"]
        cold = [l for l in today_leads if l["tier"] == "COLD"]
        hot_all = [l for l in leads if l["tier"] == "HOT"]

        report = (
            f"📊 *ANZY AI — Daily Lead Report*\n"
            f"📅 {today.strftime('%A, %d %B %Y')}\n\n"
            f"*Today's Summary:*\n"
            f"🔥 HOT: {len(hot)}\n"
            f"🌤️ WARM: {len(warm)}\n"
            f"❄️ COLD: {len(cold)}\n"
            f"📈 Total today: {len(today_leads)}\n\n"
            f"*All-Time Totals:*\n"
            f"📋 Leads: {len(leads)}   🔥 HOT: {len(hot_all)}\n"
        )

        if hot:
            report += "\n*Today's HOT Leads:*\n"
            for lead in hot:
                report += (
                    f"• {lead['name']} — {lead['business_type']}, "
                    f"{lead['city']} | {lead['phone']}\n"
                )

        report += "\n_Powered by ANZY AI 🤖_"

        raw_owner = OWNER_NUMBER.replace("whatsapp:", "")
        send_whatsapp(raw_owner, report)
        logger.info("Daily report sent to owner")
    except Exception as exc:
        logger.error("Daily report failed: %s", exc)


# ── Scheduler bootstrap ───────────────────────────────────────────────────────

scheduler = BackgroundScheduler(timezone="Africa/Lagos")
scheduler.add_job(
    run_followups,
    "interval",
    hours=1,
    id="followups",
    replace_existing=True,
)
scheduler.add_job(
    send_daily_report,
    CronTrigger(hour=8, minute=0, timezone="Africa/Lagos"),
    id="daily_report",
    replace_existing=True,
)
scheduler.start()
logger.info("Scheduler started (follow-ups every hour | report at 08:00 WAT)")


# ── Routes ────────────────────────────────────────────────────────────────────

INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>ANZY AI — Lead Generation Agent</title>
<style>
  *{box-sizing:border-box;margin:0;padding:0}
  body{font-family:'Segoe UI',sans-serif;background:#0f0f1a;color:#e2e8f0;
       min-height:100vh;display:flex;flex-direction:column;align-items:center;
       justify-content:center;padding:2rem}
  .card{background:#1a1a2e;border:1px solid #16213e;border-radius:16px;
        padding:2.5rem;max-width:560px;width:100%;box-shadow:0 8px 32px rgba(0,0,0,.4)}
  h1{font-size:1.9rem;font-weight:700;color:#7c3aed;margin-bottom:.25rem}
  .sub{color:#94a3b8;margin-bottom:2rem;font-size:.95rem}
  .badge{display:inline-block;background:#7c3aed22;color:#a78bfa;
         border:1px solid #7c3aed55;padding:.2rem .75rem;border-radius:999px;
         font-size:.8rem;margin-bottom:1.5rem}
  .status{display:flex;align-items:center;gap:.5rem;margin-bottom:.75rem;font-size:.9rem}
  .dot{width:8px;height:8px;border-radius:50%;animation:pulse 2s infinite}
  .green{color:#4ade80}.green .dot{background:#4ade80}
  .yellow{color:#facc15}.yellow .dot{background:#facc15}
  @keyframes pulse{0%,100%{opacity:1}50%{opacity:.4}}
  code{background:#0f172a;padding:.15rem .45rem;border-radius:5px;
       font-size:.85rem;color:#f1f5f9}
  .ep{margin:.5rem 0;font-size:.875rem;color:#cbd5e1}
  .ep span{color:#7c3aed;font-weight:600;margin-right:.4rem}
  hr{border:none;border-top:1px solid #16213e;margin:1.5rem 0}
  .footer{margin-top:1.5rem;font-size:.8rem;color:#475569;text-align:center}
</style>
</head>
<body>
<div class="card">
  <span class="badge">v1.0.0</span>
  <h1>ANZY AI</h1>
  <p class="sub">Lead Generation Agent — powered by Claude AI &amp; Twilio WhatsApp</p>

  <div class="status green"><span class="dot"></span>Agent online &amp; ready</div>
  <div class="status yellow"><span class="dot"></span>Scheduler running — follow-ups every hour | report at 08:00 WAT</div>

  <hr/>
  <p style="margin-bottom:.75rem;font-size:.85rem;color:#94a3b8">API Endpoints</p>
  <div class="ep"><span>POST</span><code>/lead-chat</code> — Conversational lead capture</div>
  <div class="ep"><span>GET</span><code>/leads?key=DASHBOARD_KEY</code> — View all leads + stats</div>
  <div class="ep"><span>GET</span><code>/test-report?key=DASHBOARD_KEY</code> — Trigger daily WhatsApp report now</div>

  <hr/>
  <p style="font-size:.85rem;color:#94a3b8;margin-bottom:.5rem">Lead Scoring</p>
  <div class="ep">🔥 <b style="color:#f87171">HOT</b> — Score 70+</div>
  <div class="ep">🌤️ <b style="color:#facc15">WARM</b> — Score 40–69</div>
  <div class="ep">❄️ <b style="color:#60a5fa">COLD</b> — Score below 40</div>

  <div class="footer">Deployed on Railway &bull; Powered by ANZY AI 🤖</div>
</div>
</body>
</html>"""


@app.route("/", methods=["GET"])
def index():
    return INDEX_HTML, 200, {"Content-Type": "text/html"}


@app.route("/lead-chat", methods=["POST"])
def lead_chat():
    body = request.get_json(silent=True) or {}
    session_id   = body.get("session_id") or str(uuid.uuid4())
    user_message = str(body.get("message", "")).strip()

    if not user_message:
        return jsonify({"error": "message field is required"}), 400

    # Initialise session
    if session_id not in sessions:
        sessions[session_id] = {"messages": [], "lead_captured": False}

    session = sessions[session_id]
    session["messages"].append({"role": "user", "content": user_message})

    # Call Claude
    try:
        response = anthropic_client.messages.create(
            model=MODEL,
            max_tokens=1024,
            system=SYSTEM_PROMPT,
            messages=session["messages"],
        )
        assistant_text = response.content[0].text
    except Exception as exc:
        logger.error("Claude API error: %s", exc)
        return jsonify({"error": "AI service temporarily unavailable, please try again"}), 503

    session["messages"].append({"role": "assistant", "content": assistant_text})

    # ── Lead extraction ───────────────────────────────────────────────────────
    lead_id = None
    if "LEAD_DATA_COLLECTED:" in assistant_text and not session["lead_captured"]:
        try:
            raw = assistant_text.split("LEAD_DATA_COLLECTED:", 1)[1].strip()
            match = re.search(r"\{.*?\}", raw, re.DOTALL)
            if match:
                lead_data = json.loads(match.group())
                score, tier = score_lead(lead_data)

                lead = {
                    "id":                str(uuid.uuid4()),
                    "session_id":        session_id,
                    "created_at":        datetime.utcnow().isoformat(),
                    "score":             score,
                    "tier":              tier,
                    "followup_24h_sent": False,
                    "followup_48h_sent": False,
                    **lead_data,
                }

                all_leads = load_leads()
                all_leads.append(lead)
                save_leads(all_leads)

                session["lead_captured"] = True
                lead_id = lead["id"]

                notify_owner(lead)
                logger.info(
                    "Lead saved — %s | tier=%s | score=%d",
                    lead.get("name"), tier, score,
                )
        except Exception as exc:
            logger.error("Lead extraction failed: %s", exc)

    # Strip internal marker from user-facing reply
    clean_reply = assistant_text.split("LEAD_DATA_COLLECTED:")[0].strip()

    return jsonify({
        "session_id":    session_id,
        "reply":         clean_reply,
        "lead_captured": session["lead_captured"],
        "lead_id":       lead_id,
    })


@app.route("/leads", methods=["GET"])
def get_leads():
    key = request.args.get("key") or request.headers.get("X-Dashboard-Key")
    if key != DASHBOARD_KEY:
        return jsonify({"error": "Unauthorized"}), 401

    all_leads = load_leads()
    today = datetime.utcnow().date()

    today_leads = [
        l for l in all_leads
        if datetime.fromisoformat(l["created_at"]).date() == today
    ]

    return jsonify({
        "stats": {
            "total": len(all_leads),
            "today": len(today_leads),
            "hot":   len([l for l in all_leads if l["tier"] == "HOT"]),
            "warm":  len([l for l in all_leads if l["tier"] == "WARM"]),
            "cold":  len([l for l in all_leads if l["tier"] == "COLD"]),
        },
        "leads": sorted(all_leads, key=lambda x: x["created_at"], reverse=True),
    })


@app.route("/test-report", methods=["GET"])
def test_report():
    key = request.args.get("key") or request.headers.get("X-Dashboard-Key")
    if key != DASHBOARD_KEY:
        return jsonify({"error": "Unauthorized"}), 401
    send_daily_report()
    return jsonify({"status": "Daily report triggered and sent to owner"})


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)
