import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

from fastapi import FastAPI, Form, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates
from googleapiclient.errors import HttpError

from config import REVIEW_LABEL, FLAG_COUNT, FLAG_DAYS
from database import get_connection, setup_database
from gmail_auth import get_gmail_service
from sorter_agent import run_agent, get_or_create_label

app = FastAPI(title="Agent Hub")
templates = Jinja2Templates(directory="templates")
setup_database()


# ---------- Display helpers for the page ----------

def friendly_time(iso_text):
    """'Today, 9:42 AM', 'Yesterday, 4:20 PM' or 'Mar 18, 2:34 PM', in your local time."""
    if not iso_text:
        return ""
    when = datetime.fromisoformat(iso_text).astimezone()
    now = datetime.now().astimezone()
    clock = f"{when.hour % 12 or 12}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"
    if when.date() == now.date():
        return f"Today, {clock}"
    if when.date() == (now - timedelta(days=1)).date():
        return f"Yesterday, {clock}"
    if when.year == now.year:
        return f"{when.strftime('%b')} {when.day}, {clock}"
    return f"{when.strftime('%b')} {when.day}, {when.year}"


def time_ago(iso_text):
    """'just now', '10 min ago', '3 hr ago', '2 days ago'."""
    if not iso_text:
        return "never"
    seconds = (datetime.now(timezone.utc) - datetime.fromisoformat(iso_text)).total_seconds()
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)} min ago"
    if seconds < 86400:
        return f"{int(seconds // 3600)} hr ago"
    days = int(seconds // 86400)
    return f"{days} day{'s' if days != 1 else ''} ago"


def initials(text):
    """'The New York Times' -> 'TN', 'everlane' -> 'EV'."""
    words = re.findall(r"[A-Za-z0-9]+", text or "")
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def avatar_color(text):
    """Pick one of 6 avatar colors, always the same one for the same sender."""
    return f"c{sum(ord(ch) for ch in (text or '')) % 6}"


templates.env.filters["friendly_time"] = friendly_time
templates.env.filters["time_ago"] = time_ago
templates.env.filters["initials"] = initials
templates.env.filters["avatar_color"] = avatar_color

connected_email = None


def get_connected_email():
    """The Gmail address the agent uses, looked up once. None if not signed in."""
    global connected_email
    if connected_email is None and os.path.exists("token.json"):
        try:
            profile = get_gmail_service().users().getProfile(userId="me").execute()
            connected_email = profile["emailAddress"]
        except Exception:
            return None
    return connected_email


# ---------- Helpers ----------

def now_iso():
    return datetime.now(timezone.utc).isoformat()


def go_home(message=""):
    """Send the browser back to the dashboard, with an optional message."""
    url = "/?msg=" + quote(message) if message else "/"
    return RedirectResponse(url, status_code=303)


def trash_in_gmail(service, email_id):
    """Move an email to Gmail's Trash (recoverable for 30 days)."""
    try:
        service.users().messages().trash(userId="me", id=email_id).execute()
    except HttpError as error:
        if error.resp.status != 404:   # 404 = already gone from Gmail, that's fine
            raise


def keep_in_gmail(service, email_id, label_id):
    """Take the review label off an email so it stays in your inbox untouched."""
    try:
        service.users().messages().modify(
            userId="me", id=email_id, body={"removeLabelIds": [label_id]}
        ).execute()
    except HttpError as error:
        if error.resp.status != 404:
            raise


# ---------- Dashboard page ----------

@app.get("/")
def dashboard(request: Request, msg: str = "", activity: str = ""):
    show_all = activity == "all"
    conn = get_connection()
    pending = conn.execute("""
        SELECT * FROM emails WHERE review_status = 'pending'
        ORDER BY received_at DESC
    """).fetchall()
    flagged = conn.execute("""
        SELECT * FROM flagged_senders WHERE status = 'new'
        ORDER BY email_count DESC
    """).fetchall()
    recent = conn.execute("""
        SELECT *, COALESCE(reviewed_at, processed_at) AS activity_at FROM emails
        ORDER BY activity_at DESC, received_at DESC LIMIT ?
    """, (500 if show_all else 8,)).fetchall()
    last_run = conn.execute(
        "SELECT * FROM agent_runs WHERE agent = 'email_sorter' ORDER BY ran_at DESC LIMIT 1"
    ).fetchone()
    stats = conn.execute("""
        SELECT COUNT(*)                                AS total,
               COALESCE(SUM(review_status = 'trashed'), 0) AS trashed,
               COALESCE(SUM(category = 'keep'), 0)         AS kept
        FROM emails
    """).fetchone()
    conn.close()

    return templates.TemplateResponse(request, "dashboard.html", {
        "msg": msg,
        "pending": pending,
        "flagged": flagged,
        "recent": recent,
        "show_all": show_all,
        "stats": stats,
        "last_run": last_run,
        "connected_email": get_connected_email(),
        "flag_count": FLAG_COUNT,
        "flag_days": FLAG_DAYS,
    })


# ---------- Buttons ----------

@app.post("/run")
def run_sorter_now():
    counts = run_agent()
    new = counts["promo"] + counts["newsletter"] + counts["keep"]
    to_review = counts["promo"] + counts["newsletter"]
    return go_home(f"Sorted {new} new emails. {to_review} sent to review.")


@app.post("/emails/trash")
def trash_one(email_id: str = Form(...)):
    trash_in_gmail(get_gmail_service(), email_id)
    conn = get_connection()
    conn.execute(
        "UPDATE emails SET review_status = 'trashed', reviewed_at = ? WHERE id = ?",
        (now_iso(), email_id),
    )
    conn.commit()
    conn.close()
    return go_home("Moved 1 email to Trash.")


@app.post("/emails/trash-all")
def trash_all():
    service = get_gmail_service()
    conn = get_connection()
    rows = conn.execute("SELECT id FROM emails WHERE review_status = 'pending'").fetchall()
    for row in rows:
        trash_in_gmail(service, row["id"])
        conn.execute(
            "UPDATE emails SET review_status = 'trashed', reviewed_at = ? WHERE id = ?",
            (now_iso(), row["id"]),
        )
        conn.commit()
    conn.close()
    return go_home(f"Moved {len(rows)} emails to Trash.")


@app.post("/emails/keep")
def keep_one(email_id: str = Form(...)):
    service = get_gmail_service()
    keep_in_gmail(service, email_id, get_or_create_label(service, REVIEW_LABEL))
    conn = get_connection()
    conn.execute(
        "UPDATE emails SET review_status = 'kept', category = 'keep', reviewed_at = ? WHERE id = ?",
        (now_iso(), email_id),
    )
    conn.commit()
    conn.close()
    return go_home("Kept 1 email.")


@app.post("/senders/safe")
def mark_sender_safe(sender_email: str = Form(...)):
    """Always keep this sender: keep their waiting emails and never flag them."""
    service = get_gmail_service()
    label_id = get_or_create_label(service, REVIEW_LABEL)
    conn = get_connection()
    conn.execute(
        "INSERT OR IGNORE INTO safe_senders (sender, added_at) VALUES (?, ?)",
        (sender_email, now_iso()),
    )
    rows = conn.execute(
        "SELECT id FROM emails WHERE sender_email = ? AND review_status = 'pending'",
        (sender_email,),
    ).fetchall()
    for row in rows:
        keep_in_gmail(service, row["id"], label_id)
        conn.execute(
            "UPDATE emails SET review_status = 'kept', category = 'keep', reviewed_at = ? WHERE id = ?",
            (now_iso(), row["id"]),
        )
    conn.execute(
        "UPDATE flagged_senders SET status = 'dismissed' WHERE sender_email = ?",
        (sender_email,),
    )
    conn.commit()
    conn.close()
    return go_home(f"{sender_email} will always be kept.")


@app.post("/flagged/update")
def update_flagged(sender_email: str = Form(...), status: str = Form(...)):
    """Mark a flagged sender as unsubscribed or dismissed."""
    if status not in ("unsubscribed", "dismissed"):
        return go_home("Unknown action.")
    conn = get_connection()
    conn.execute(
        "UPDATE flagged_senders SET status = ? WHERE sender_email = ?",
        (status, sender_email),
    )
    conn.commit()
    conn.close()
    return go_home(f"{sender_email} marked as {status}.")


# ---------- Raw data (handy for testing at /docs) ----------

@app.get("/api/emails")
def list_emails(category: str | None = None, limit: int = 50):
    conn = get_connection()
    if category:
        rows = conn.execute(
            "SELECT * FROM emails WHERE category = ? ORDER BY received_at DESC LIMIT ?",
            (category, limit),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM emails ORDER BY received_at DESC LIMIT ?", (limit,)
        ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


@app.get("/api/flagged")
def list_flagged():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM flagged_senders ORDER BY email_count DESC").fetchall()
    conn.close()
    return [dict(row) for row in rows]