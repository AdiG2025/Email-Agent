# Email-Agent (Agent Hub)

A personal web dashboard for AI agents. Its first agent, the **Email Sorter**, finds promotions and newsletters in your Gmail inbox, queues them for your review, and flags senders worth unsubscribing from.

Built from scratch in Python by a beginner, using Claude as a tutor and pair programmer.

## What it does

- **Sorts new emails** into promo, newsletter or keep. Gmail's Promotions label is used first; Claude Haiku 5.5 handles the rest, seeing only the sender, subject and a short preview.
- **Never auto-deletes.** Promos and newsletters get an `Agent/To Trash` label; you approve **Trash** or **Keep** on the dashboard. Trashed emails stay recoverable in Gmail for 30 days.
- **Flags repeat senders** (3+ promos or newsletters in 14 days) with an **Unsubscribe** button.
- **Dashboard** with one-click runs, an always-keep safe list, recent activity, light/dark mode and a demo mode that blurs senders and subjects.

## Tech stack

Python 3.12 · FastAPI + Uvicorn · Jinja2 templates (HTML/CSS) · SQLite · Gmail API · Anthropic API (Claude Haiku 5.5) · designed in Figma Make

## Project structure

| File | Purpose |
| --- | --- |
| `main.py` | Web server and dashboard buttons |
| `sorter_agent.py` | The email sorting agent |
| `gmail_auth.py` | Gmail sign-in |
| `database.py` | SQLite tables |
| `config.py` | Settings (labels, flag rules, safe senders, model) |
| `templates/dashboard.html` | The dashboard page |
| `start_agent_hub.bat` | Double-click launcher for Windows |

## Setup

1. Create a virtual environment and install packages:
   ```
   python -m venv .venv
   .venv\Scripts\activate
   pip install -r requirements.txt
   ```
2. Add a `.env` file with your Anthropic key:
   ```
   ANTHROPIC_API_KEY=your-key-here
   ```
3. In Google Cloud, enable the Gmail API, create a **Desktop app** OAuth client, download it as `credentials.json` into the project folder, and add your Gmail address as a test user.
4. Start the dashboard:
   ```
   uvicorn main:app --reload
   ```
   Open http://127.0.0.1:8000 and click **Run email sorter**. The first run opens a browser to sign in to Gmail.

## Privacy

- Only sender, subject and a short preview are sent to Claude; full email bodies are never read.
- The Gmail permission can label and trash, but cannot permanently delete or send email.
- `.env`, `credentials.json`, `token.json` and the database are excluded from Git.

## Cost

About $0.01 per 50 emails on Claude Haiku 5.5. Emails in Gmail's Promotions tab skip Claude entirely.