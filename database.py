import sqlite3

DB_FILE = "agent_hub.db"


def get_connection():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row   # lets you read columns by name
    return conn


def setup_database():
    conn = get_connection()

    # Every email the agent has looked at
    conn.execute("""
        CREATE TABLE IF NOT EXISTS emails (
            id               TEXT PRIMARY KEY,
            sender_name      TEXT,
            sender_email     TEXT,
            subject          TEXT,
            category         TEXT,
            unsubscribe_link TEXT,
            received_at      TEXT,
            processed_at     TEXT,
            review_status    TEXT,
            reviewed_at      TEXT
        )
    """)

    # Older databases are missing the newer columns: add them
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(emails)")]
    if "review_status" not in columns:
        conn.execute("ALTER TABLE emails ADD COLUMN review_status TEXT")
        conn.execute("""
            UPDATE emails SET review_status = 'pending'
            WHERE category IN ('promo', 'newsletter')
        """)
    if "reviewed_at" not in columns:
        conn.execute("ALTER TABLE emails ADD COLUMN reviewed_at TEXT")

    # Senders that emailed too often and should be unsubscribed from
    conn.execute("""
        CREATE TABLE IF NOT EXISTS flagged_senders (
            sender_email     TEXT PRIMARY KEY,
            sender_name      TEXT,
            email_count      INTEGER,
            unsubscribe_link TEXT,
            flagged_at       TEXT,
            status           TEXT DEFAULT 'new'
        )
    """)

    # Senders you marked "always keep" on the dashboard
    conn.execute("""
        CREATE TABLE IF NOT EXISTS safe_senders (
            sender   TEXT PRIMARY KEY,
            added_at TEXT
        )
    """)

    # One row per agent run, so the dashboard can show "Last run: 10 min ago"
    conn.execute("""
        CREATE TABLE IF NOT EXISTS agent_runs (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            agent      TEXT,
            ran_at     TEXT,
            new_emails INTEGER
        )
    """)

    conn.commit()
    conn.close()


if __name__ == "__main__":
    setup_database()
    print("Database ready: agent_hub.db")