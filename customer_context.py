"""Local, per-profile context. Never send profile fields or archived text to model APIs."""
import json
import re
import sqlite3
from contextlib import closing


def redact(text):
    """Best-effort masking for demo transcripts, not a general PII detector."""
    text = re.sub(r"(?i)\b(?:hsk_|gsk_|sk-)[\w-]+", "[key removed]", text)
    text = re.sub(r"(?i)\b[\w.+-]+@[\w.-]+\.\w+", "[email removed]", text)
    text = re.sub(r"(?i)\b(password|passcode|otp|pin|api key)\s*(?:is\b|[:=])\s*\S+",
                  r"\1 [removed]", text)
    return re.sub(r"\b(?:\d[ -]?){12,18}\d\b", "[number removed]", text)


class Context:
    def __init__(self, path):
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS setup (
                    customer TEXT PRIMARY KEY, device TEXT NOT NULL, os TEXT NOT NULL,
                    network TEXT NOT NULL, version TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS transcript (
                    id INTEGER PRIMARY KEY, customer TEXT NOT NULL,
                    chat TEXT NOT NULL, topic TEXT, contents TEXT NOT NULL,
                    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                );
                CREATE INDEX IF NOT EXISTS by_chat ON transcript(customer, chat, id);
            """)

    def setup(self, customer):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            row = db.execute("SELECT device, os, network, version FROM setup WHERE customer=?",
                             (customer,)).fetchone()
        return dict(row) if row else dict(device="", os="", network="", version="")

    def save_setup(self, customer, device, os, network, version):
        values = [redact(value.strip())[:60] for value in (device, os, network, version)]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT OR REPLACE INTO setup VALUES (?, ?, ?, ?, ?)", (customer, *values))

    def append(self, customer, chat, topic, lines):
        clean = [[role, redact(text)] for role, text in lines if text]
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO transcript(customer,chat,topic,contents) VALUES(?,?,?,?)",
                       (customer, chat, topic, json.dumps(clean)))

    def threads(self, customer):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) for row in db.execute("""
                SELECT chat, MAX(created) AS updated, COUNT(*) AS entries FROM transcript
                WHERE customer=? GROUP BY chat ORDER BY MAX(id) DESC""", (customer,))]

    def transcript(self, customer, chat):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return [dict(row) | {"lines": json.loads(row["contents"])} for row in db.execute(
                "SELECT * FROM transcript WHERE customer=? AND chat=? ORDER BY id", (customer, chat))]

    def forget(self, customer, chat):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("DELETE FROM transcript WHERE customer=? AND chat=?", (customer, chat))

    def tones(self, customer, topic=None):
        """Most recent five labels, optionally limited to the current unresolved issue."""
        with closing(sqlite3.connect(self.path)) as db:
            rows = db.execute("""
                SELECT sentiment FROM support_events WHERE kind='message' AND customer=:customer
                AND (:topic IS NULL OR (topic=:topic AND id > COALESCE((
                    SELECT MAX(id) FROM support_events WHERE customer=:customer
                    AND topic=:topic AND kind IN ('worked','closed')),0)))
                ORDER BY id DESC LIMIT 5""", {"customer": customer, "topic": topic})
            return [r[0] for r in rows]

    def needs_attention(self, customer, topic):
        return bool(topic) and self.tones(customer, topic)[:3].count("Negative") >= 2


def setup_tip(topic, setup):
    device, os, network, version = (setup[k] for k in ("device", "os", "network", "version"))
    platform = " · ".join(filter(None, (device, os)))
    if topic == "Wi-Fi" and (network or platform):
        path = "Settings → Wi-Fi" if "ios" in os.lower() else (
            "Settings → Network & internet" if "android" in os.lower() else "network settings")
        return f"{platform or 'Your device'} · Check {path} and test on {network or 'your usual network'}."
    if topic == "Sign-in" and platform:
        browser = "Safari" if any(x in os.lower() for x in ("ios", "macos")) else "your browser"
        return f"{platform} · Use {browser} to test the official sign-in page."
    if topic == "App crash" and (platform or version):
        store = "Google Play" if "android" in os.lower() else (
            "the App Store" if "ios" in os.lower() else "the official app store")
        build = f"version {version}" if version else "your installed version"
        return f"{platform or 'Your device'} · Compare {build} with the release listed in {store}."
    if topic == "Payment" and network:
        return f"On {network}, confirm the existing transaction status before retrying."
    return ""
