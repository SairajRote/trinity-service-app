import os, math, sqlite3, secrets, threading, time, re
from datetime import datetime, timedelta, timezone
from flask import Flask, request, jsonify, send_from_directory, g

BASE = os.path.dirname(os.path.abspath(__file__))
DB_FILE = os.environ.get("DB_FILE", os.path.join(BASE, "trinity.db"))
ADMIN_KEY = os.environ.get("ADMIN_KEY", "change-me")
RESPONSE_TIMEOUT_MIN = 5          # technician must accept within this time
ACTIVE = ("assigned", "accepted", "on_the_way", "in_progress")

app = Flask(__name__, static_folder=os.path.join(BASE, "..", "frontend"), static_url_path="")

SCHEMA = """
CREATE TABLE IF NOT EXISTS technicians (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL, phone TEXT NOT NULL UNIQUE, pin TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'off_duty',
  lat REAL, lng REAL, location_at TEXT);
CREATE TABLE IF NOT EXISTS tickets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE, company TEXT NOT NULL, contact_name TEXT NOT NULL, phone TEXT NOT NULL,
  machine_type TEXT NOT NULL, machine_details TEXT, problem TEXT NOT NULL,
  urgency TEXT NOT NULL DEFAULT 'normal',
  address TEXT, lat REAL, lng REAL,
  status TEXT NOT NULL DEFAULT 'open',
  technician_id INTEGER REFERENCES technicians(id),
  assigned_at TEXT, notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS ticket_declines (
  ticket_id INTEGER NOT NULL, technician_id INTEGER NOT NULL, PRIMARY KEY (ticket_id, technician_id));
"""

def connect():
    c = sqlite3.connect(DB_FILE, timeout=10)
    c.row_factory = sqlite3.Row
    return c

def init_db():
    c = connect()
    c.execute("PRAGMA journal_mode=WAL")
    c.executescript(SCHEMA)
    if c.execute("SELECT COUNT(*) FROM technicians").fetchone()[0] == 0:
        c.executemany("INSERT INTO technicians (name, phone, pin, status, lat, lng) VALUES (?,?,?,?,?,?)", [
            ("Demo Technician - Chakan", "9000000001", "1234", "available", 18.7603, 73.8630),
            ("Demo Technician - Bhosari", "9000000002", "1234", "available", 18.6298, 73.8467),
            ("Demo Technician - Hadapsar", "9000000003", "1234", "available", 18.5089, 73.9260)])
    c.commit(); c.close()

def db():
    if "db" not in g:
        g.db = connect()
    return g.db

@app.teardown_appcontext
def close_db(_):
    c = g.pop("db", None)
    if c: c.close()

def km(a, b, c, d):               # distance in km between two GPS points
    r = math.radians
    h = math.sin(r(c - a) / 2) ** 2 + math.cos(r(a)) * math.cos(r(c)) * math.sin(r(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))

def touch(conn, ticket_id, **fields):
    sets = ",".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE tickets SET {sets}, updated_at=datetime('now') WHERE id=?", (*fields.values(), ticket_id))

def now_iso():
    return datetime.now(timezone.utc).isoformat()

def assign(conn, ticket_id):
    """Give the ticket to the nearest free technician."""
    t = conn.execute("SELECT * FROM tickets WHERE id=?", (ticket_id,)).fetchone()
    if not t or t["lat"] is None:
        return None
    techs = conn.execute(f"""
        SELECT * FROM technicians
        WHERE status='available' AND lat IS NOT NULL
          AND id NOT IN (SELECT technician_id FROM ticket_declines WHERE ticket_id=?)
          AND id NOT IN (SELECT technician_id FROM tickets WHERE technician_id IS NOT NULL
                         AND status IN ({','.join('?' * len(ACTIVE))}))""", (ticket_id, *ACTIVE)).fetchall()
    if not techs:
        touch(conn, ticket_id, status="open", technician_id=None)
        conn.commit(); return None
    best = min(techs, key=lambda x: km(t["lat"], t["lng"], x["lat"], x["lng"]))
    touch(conn, ticket_id, status="assigned", technician_id=best["id"], assigned_at=now_iso())
    conn.commit()
    # TODO: send WhatsApp / SMS / push notification to `best` here
    return best

def assign_all_open(conn):
    for r in conn.execute("SELECT id FROM tickets WHERE status='open' AND lat IS NOT NULL ORDER BY id").fetchall():
        assign(conn, r["id"])

def watchdog():
    """Every 30s: re-route tickets nobody responded to, and retry waiting tickets."""
    while True:
        time.sleep(30)
        try:
            c = connect()
            cutoff = (datetime.now(timezone.utc) - timedelta(minutes=RESPONSE_TIMEOUT_MIN)).isoformat()
            for r in c.execute("SELECT id, technician_id FROM tickets WHERE status='assigned' AND assigned_at < ?", (cutoff,)).fetchall():
                c.execute("INSERT OR IGNORE INTO ticket_declines VALUES (?,?)", (r["id"], r["technician_id"]))
                c.commit(); assign(c, r["id"])
            assign_all_open(c); c.close()
        except Exception as e:
            print("watchdog error:", e)

def err(msg, code=400):
    return jsonify(error=msg), code

def num(v):
    try:
        return float(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None

@app.route("/")
def home():
    return send_from_directory(app.static_folder, "index.html")

# ---------- customer API ----------
@app.post("/api/tickets")
def create_ticket():
    b = request.get_json(silent=True) or {}
    if any(not str(b.get(k, "")).strip() for k in ("company", "contact_name", "phone", "machine_type", "problem")):
        return err("Please fill all required fields.")
    if not re.fullmatch(r"\d{10}", str(b["phone"]).strip()):
        return err("Enter a 10-digit mobile number.")
    code = "TES-" + secrets.token_hex(3).upper()
    urgency = b.get("urgency") if b.get("urgency") in ("normal", "high", "line_stopped") else "normal"
    conn = db()
    cur = conn.execute(
        """INSERT INTO tickets (code, company, contact_name, phone, machine_type, machine_details, problem, urgency, address, lat, lng)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (code, b["company"].strip(), b["contact_name"].strip(), b["phone"].strip(), b["machine_type"],
         str(b.get("machine_details", "")).strip(), b["problem"].strip(), urgency,
         str(b.get("address", "")).strip(), num(b.get("lat")), num(b.get("lng"))))
    conn.commit()
    tech = assign(conn, cur.lastrowid)
    return jsonify(code=code, assigned=bool(tech))

@app.get("/api/tickets/<code>")
def track_ticket(code):
    t = db().execute("""SELECT t.code, t.status, t.machine_type, t.problem, t.created_at, t.updated_at, t.phone,
        x.name AS tech_name, x.phone AS tech_phone FROM tickets t
        LEFT JOIN technicians x ON x.id=t.technician_id WHERE t.code=?""", (code.upper(),)).fetchone()
    if not t or t["phone"] != request.args.get("phone", ""):
        return err("No ticket found for that code and phone.", 404)
    d = dict(t); d.pop("phone")
    if d["status"] not in ("accepted", "on_the_way", "in_progress", "completed"):
        d["tech_name"] = d["tech_phone"] = None
    return jsonify(d)

# ---------- technician API ----------
SESSIONS = {}   # login token -> technician id (cleared when server restarts)

def need_tech(fn):
    def wrapper(*a, **k):
        tid = SESSIONS.get(request.headers.get("Authorization", "").replace("Bearer ", ""))
        if not tid:
            return err("Please log in again.", 401)
        return fn(tid, *a, **k)
    wrapper.__name__ = fn.__name__
    return wrapper

@app.post("/api/tech/login")
def tech_login():
    b = request.get_json(silent=True) or {}
    t = db().execute("SELECT * FROM technicians WHERE phone=? AND pin=?", (str(b.get("phone", "")), str(b.get("pin", "")))).fetchone()
    if not t:
        return err("Wrong phone number or PIN.", 401)
    token = secrets.token_hex(24)
    SESSIONS[token] = t["id"]
    return jsonify(token=token, name=t["name"], status=t["status"])

@app.post("/api/tech/status")
@need_tech
def tech_status(tid):
    s = (request.get_json(silent=True) or {}).get("status")
    if s not in ("available", "off_duty"):
        return err("Invalid status")
    conn = db()
    conn.execute("UPDATE technicians SET status=? WHERE id=? AND status!='busy'", (s, tid)); conn.commit()
    if s == "available":
        assign_all_open(conn)
    return jsonify(ok=True)

@app.post("/api/tech/location")
@need_tech
def tech_location(tid):
    b = request.get_json(silent=True) or {}
    lat, lng = num(b.get("lat")), num(b.get("lng"))
    if lat is None or lng is None:
        return err("Bad location")
    conn = db()
    conn.execute("UPDATE technicians SET lat=?, lng=?, location_at=datetime('now') WHERE id=?", (lat, lng, tid)); conn.commit()
    return jsonify(ok=True)

@app.get("/api/tech/me")
@need_tech
def tech_me(tid):
    conn = db()
    me = conn.execute("SELECT name, status FROM technicians WHERE id=?", (tid,)).fetchone()
    jobs = conn.execute(f"SELECT * FROM tickets WHERE technician_id=? AND status IN ({','.join('?' * len(ACTIVE))}) ORDER BY id DESC",
                        (tid, *ACTIVE)).fetchall()
    return jsonify(name=me["name"], status=me["status"], jobs=[dict(j) for j in jobs])

@app.post("/api/tech/jobs/<int:job_id>/respond")
@need_tech
def tech_respond(tid, job_id):
    conn = db()
    t = conn.execute("SELECT * FROM tickets WHERE id=? AND technician_id=? AND status='assigned'", (job_id, tid)).fetchone()
    if not t:
        return err("Job not found", 404)
    if (request.get_json(silent=True) or {}).get("action") == "accept":
        touch(conn, job_id, status="accepted")
        conn.execute("UPDATE technicians SET status='busy' WHERE id=?", (tid,)); conn.commit()
    else:
        conn.execute("INSERT OR IGNORE INTO ticket_declines VALUES (?,?)", (job_id, tid)); conn.commit()
        assign(conn, job_id)
    return jsonify(ok=True)

@app.post("/api/tech/jobs/<int:job_id>/update")
@need_tech
def tech_update(tid, job_id):
    b = request.get_json(silent=True) or {}
    if b.get("status") not in ("on_the_way", "in_progress", "completed"):
        return err("Invalid status")
    conn = db()
    t = conn.execute("SELECT * FROM tickets WHERE id=? AND technician_id=? AND status IN ('accepted','on_the_way','in_progress')",
                     (job_id, tid)).fetchone()
    if not t:
        return err("Job not found", 404)
    touch(conn, job_id, status=b["status"], notes=b.get("notes") or t["notes"])
    if b["status"] == "completed":
        conn.execute("UPDATE technicians SET status='available' WHERE id=?", (tid,)); conn.commit()
        assign_all_open(conn)
    conn.commit()
    return jsonify(ok=True)

# ---------- admin API (needs header x-admin-key) ----------
def need_admin(fn):
    def wrapper(*a, **k):
        if request.headers.get("x-admin-key") != ADMIN_KEY:
            return err("Wrong admin key", 401)
        return fn(*a, **k)
    wrapper.__name__ = fn.__name__
    return wrapper

@app.get("/api/admin/overview")
@need_admin
def admin_overview():
    conn = db()
    tickets = conn.execute("""SELECT t.*, x.name AS tech_name FROM tickets t
                              LEFT JOIN technicians x ON x.id=t.technician_id ORDER BY t.id DESC LIMIT 200""").fetchall()
    techs = conn.execute("SELECT id, name, phone, status, lat, lng, location_at FROM technicians").fetchall()
    return jsonify(tickets=[dict(r) for r in tickets], technicians=[dict(r) for r in techs])

@app.post("/api/admin/technicians")
@need_admin
def admin_add_tech():
    b = request.get_json(silent=True) or {}
    if not b.get("name") or not re.fullmatch(r"\d{10}", b.get("phone", "")) or not re.fullmatch(r"\d{4}", b.get("pin", "")):
        return err("Need name, 10-digit phone, 4-digit PIN")
    try:
        conn = db()
        conn.execute("INSERT INTO technicians (name, phone, pin) VALUES (?,?,?)", (b["name"], b["phone"], b["pin"])); conn.commit()
    except sqlite3.IntegrityError:
        return err("That phone number is already registered")
    return jsonify(ok=True)

@app.post("/api/admin/tickets/<int:ticket_id>/assign")      # manual assignment
@need_admin
def admin_assign(ticket_id):
    conn = db()
    touch(conn, ticket_id, status="assigned", technician_id=int(request.get_json(silent=True)["technician_id"]), assigned_at=now_iso())
    conn.commit()
    return jsonify(ok=True)

init_db()
threading.Thread(target=watchdog, daemon=True).start()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 3000)))