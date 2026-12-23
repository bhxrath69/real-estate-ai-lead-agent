"""SQLite layer using Python's built-in sqlite3. All data is fabricated."""
import json
import sqlite3
from datetime import datetime, timedelta

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    phone TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    language TEXT,
    source_ad TEXT,
    budget TEXT,
    timeline TEXT,
    purpose TEXT,
    status TEXT NOT NULL DEFAULT 'new'
);
CREATE TABLE IF NOT EXISTS visit_slots (
    id INTEGER PRIMARY KEY,
    starts_at TEXT NOT NULL,
    capacity INTEGER NOT NULL DEFAULT 2,
    booked INTEGER NOT NULL DEFAULT 0,
    CHECK (booked >= 0 AND booked <= capacity)
);
CREATE TABLE IF NOT EXISTS visits (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL UNIQUE REFERENCES leads(phone),
    slot_id INTEGER NOT NULL REFERENCES visit_slots(id),
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL REFERENCES leads(phone),
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'queued'
);
CREATE TABLE IF NOT EXISTS handoffs (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL REFERENCES leads(phone),
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_records (
    id INTEGER PRIMARY KEY,
    phone TEXT NOT NULL REFERENCES leads(phone),
    record_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

FAKE_LEADS = [
    ("+910000000001", "Asha Rao", "en", "meta_ad_1", "60-80 lakh", "3 months", "own_use"),
    ("+910000000002", "Vikram Shah", "en", "google_ad_2", "1-1.5 crore", "6 months", "investment"),
    ("+910000000003", "Priya Nair", "en", "meta_ad_1", None, None, "unknown"),
    ("+910000000004", "Rahul Mehta", "hi-en", "meta_ad_3", "40-50 lakh", "1 month", "own_use"),
    ("+910000000005", "Sneha Iyer", "en", "google_ad_2", None, "1 year", "unknown"),
    ("+910000000006", "Arjun Das", "en", "meta_ad_3", "80 lakh-1 crore", "2 months", "investment"),
    ("+910000000007", "Meena Pillai", "ta", "meta_ad_1", "50 lakh", "4 months", "own_use"),
    ("+910000000008", "Karan Singh", "hi", "meta_ad_3", None, None, "unknown"),
    ("+910000000009", "Divya Menon", "en", "google_ad_2", "70 lakh", "3 months", "own_use"),
    ("+910000000010", "Sanjay Gupta", "en", "meta_ad_1", "2 crore", "1 year", "investment"),
    ("+910000000011", "Lakshmi Rao", "te", "meta_ad_3", "45 lakh", "2 months", "own_use"),
    ("+910000000012", "Imran Khan", "hi-en", "google_ad_2", "60 lakh", None, "unknown"),
    ("+910000000013", "Neha Verma", "en", "meta_ad_1", "90 lakh", "5 months", "own_use"),
    ("+910000000014", "Ravi Kumar", "en", "google_ad_2", None, "6 months", "investment"),
    ("+910000000015", "Anita Joseph", "en", "meta_ad_3", "35-40 lakh", "3 months", "own_use"),
    ("+910000000016", "Deepak Jain", "hi", "meta_ad_1", "1 crore", "8 months", "investment"),
    ("+910000000017", "Kavya Reddy", "te-en", "google_ad_2", "55 lakh", "2 months", "own_use"),
    ("+910000000018", "Suresh Babu", "ta", "meta_ad_3", None, None, "unknown"),
    ("+910000000019", "Ritu Sharma", "hi-en", "meta_ad_1", "70-75 lakh", "4 months", "own_use"),
    ("+910000000020", "Mohan Pillai", "en", "google_ad_2", "1.2 crore", "1 year", "investment"),
]


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _now():
    return datetime.now().isoformat(timespec="seconds")


def init_db():
    """Create tables; seed fake leads and slots only on an empty database."""
    conn = connect()
    try:
        conn.executescript(SCHEMA)
        if conn.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 0:
            _seed(conn)
        conn.commit()
    finally:
        conn.close()


def _seed(conn):
    conn.executemany(
        "INSERT INTO leads (phone, name, language, source_ad, budget, timeline, purpose) VALUES (?, ?, ?, ?, ?, ?, ?)",
        FAKE_LEADS,
    )
    midnight = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    rows = []
    for day in range(1, 8):
        for hour in (10, 15):
            starts = (midnight + timedelta(days=day, hours=hour)).isoformat(timespec="minutes")
            if (day + hour) % 4 == 0:
                booked = 2
            elif day % 3 == 0:
                booked = 1
            else:
                booked = 0
            rows.append((starts, 2, booked))
    conn.executemany("INSERT INTO visit_slots (starts_at, capacity, booked) VALUES (?, ?, ?)", rows)


def list_leads():
    conn = connect()
    try:
        rows = conn.execute("SELECT phone, name FROM leads ORDER BY name").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_lead(phone):
    conn = connect()
    try:
        row = conn.execute("SELECT * FROM leads WHERE phone = ?", (phone,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


def update_qualification(phone, budget=None, timeline=None, purpose=None):
    conn = connect()
    try:
        conn.execute(
            "UPDATE leads SET budget = COALESCE(?, budget), timeline = COALESCE(?, timeline), purpose = COALESCE(?, purpose), status = 'in_progress' WHERE phone = ?",
            (budget, timeline, purpose, phone),
        )
        conn.commit()
    finally:
        conn.close()


def open_slots(days_ahead=7):
    days_ahead = max(1, min(7, int(days_ahead)))
    now = datetime.now()
    cutoff = now + timedelta(days=days_ahead)
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, starts_at, capacity - booked AS seats_left FROM visit_slots WHERE starts_at >= ? AND starts_at <= ? AND booked < capacity ORDER BY starts_at",
            (now.isoformat(timespec="minutes"), cutoff.isoformat(timespec="minutes")),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def full_slots(days_ahead=7):
    """Return full appointment slots in the upcoming window (for demo/testing only)."""
    days_ahead = max(1, min(7, int(days_ahead)))
    now = datetime.now()
    cutoff = now + timedelta(days=days_ahead)
    conn = connect()
    try:
        rows = conn.execute(
            "SELECT id, starts_at, capacity, booked FROM visit_slots WHERE starts_at >= ? AND starts_at <= ? AND booked >= capacity ORDER BY starts_at",
            (now.isoformat(timespec="minutes"), cutoff.isoformat(timespec="minutes")),
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def first_unbooked_lead_phone():
    """Return a fabricated lead with no visit yet, for the full-slot demo check."""
    conn = connect()
    try:
        row = conn.execute("SELECT phone FROM leads WHERE phone NOT IN (SELECT phone FROM visits) ORDER BY name LIMIT 1").fetchone()
        return row["phone"] if row else None
    finally:
        conn.close()


def book_visit(phone, slot_id):
    """Book one seat atomically and return the actual visit date/time."""
    conn = connect()
    try:
        slot = conn.execute("SELECT starts_at FROM visit_slots WHERE id = ?", (slot_id,)).fetchone()
        if not slot:
            return {"ok": False, "error": "unknown_slot", "message": "The selected site-visit slot does not exist."}
        existing_visit = conn.execute("SELECT slot_id FROM visits WHERE phone = ?", (phone,)).fetchone()
        if existing_visit:
            return {"ok": False, "error": "already_booked", "existing_slot_id": existing_visit["slot_id"], "message": "This lead already has a site visit booked."}
        cur = conn.execute("UPDATE visit_slots SET booked = booked + 1 WHERE id = ? AND booked < capacity", (slot_id,))
        if cur.rowcount == 0:
            conn.rollback()
            return {"ok": False, "error": "slot_full", "message": "The selected site-visit slot is full."}
        conn.execute("INSERT INTO visits (phone, slot_id, created_at) VALUES (?, ?, ?)", (phone, slot_id, _now()))
        conn.execute("UPDATE leads SET status = 'visit_booked' WHERE phone = ?", (phone,))
        conn.commit()
        return {"ok": True, "slot_id": slot_id, "starts_at": slot["starts_at"]}
    except sqlite3.IntegrityError:
        conn.rollback()
        return {"ok": False, "error": "already_booked", "message": "This lead already has a site visit booked."}
    finally:
        conn.close()


def queue_outbox(phone, kind):
    conn = connect()
    try:
        conn.execute("INSERT INTO outbox (phone, kind, created_at) VALUES (?, ?, ?)", (phone, kind, _now()))
        conn.commit()
    finally:
        conn.close()


def add_handoff(phone, reason):
    conn = connect()
    try:
        conn.execute("INSERT INTO handoffs (phone, reason, created_at) VALUES (?, ?, ?)", (phone, reason, _now()))
        conn.execute("UPDATE leads SET status = 'transferred' WHERE phone = ?", (phone,))
        conn.commit()
    finally:
        conn.close()


def save_record(phone, record):
    conn = connect()
    try:
        conn.execute("INSERT INTO conversation_records (phone, record_json, created_at) VALUES (?, ?, ?)", (phone, json.dumps(record), _now()))
        conn.commit()
    finally:
        conn.close()


def dashboard_leads():
    """One row per lead, including any site visit and latest handoff reason."""
    conn = connect()
    try:
        rows = conn.execute("""
            SELECT l.name, l.phone, COALESCE(l.budget, '') AS budget,
                   COALESCE(l.timeline, '') AS timeline,
                   COALESCE(l.purpose, '') AS purpose, l.status,
                   COALESCE(vs.starts_at, '') AS visit_time,
                   COALESCE((SELECT h.reason FROM handoffs h WHERE h.phone=l.phone ORDER BY h.id DESC LIMIT 1), '') AS latest_handoff
            FROM leads l
            LEFT JOIN visits v ON v.phone=l.phone
            LEFT JOIN visit_slots vs ON vs.id=v.slot_id
            ORDER BY l.name
        """).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def dashboard_slots(days_ahead=7):
    """Return all upcoming slots, including full ones, with live capacity counts."""
    days_ahead = max(1, min(7, int(days_ahead)))
    now = datetime.now()
    cutoff = now + timedelta(days=days_ahead)
    conn = connect()
    try:
        rows = conn.execute("""
            SELECT id, starts_at, capacity, booked, capacity-booked AS remaining,
                   CASE WHEN booked >= capacity THEN 'FULL' ELSE 'Available' END AS status
            FROM visit_slots WHERE starts_at >= ? AND starts_at <= ? ORDER BY starts_at
        """, (now.isoformat(timespec="minutes"), cutoff.isoformat(timespec="minutes"))).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def dashboard_lead_detail(phone):
    """Return the selected lead with visit and most recent handoff details."""
    if not phone:
        return None
    conn = connect()
    try:
        row = conn.execute("""
            SELECT l.*, vs.starts_at AS visit_time,
                   (SELECT h.reason FROM handoffs h WHERE h.phone=l.phone ORDER BY h.id DESC LIMIT 1) AS handoff_reason,
                   (SELECT h.created_at FROM handoffs h WHERE h.phone=l.phone ORDER BY h.id DESC LIMIT 1) AS handoff_time
            FROM leads l
            LEFT JOIN visits v ON v.phone=l.phone
            LEFT JOIN visit_slots vs ON vs.id=v.slot_id
            WHERE l.phone=?
        """, (phone,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()
