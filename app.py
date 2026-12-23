
import os
import sqlite3
import secrets
from datetime import datetime

from flask import (
    Flask,
    request,
    jsonify,
    render_template,
    redirect,
    url_for,
    session,
    flash,
    g,
)
from werkzeug.utils import secure_filename

from ai_engine import analyze


# --------------------------------------------------
# APP CONFIGURATION
# --------------------------------------------------

app = Flask(__name__)

app.secret_key = os.environ.get(
    "SECRET_KEY",
    "development-only-change-this-secret"
)

BASE = os.path.dirname(os.path.abspath(__file__))

# Railway persistent storage
DATA_DIR = "/app/data"
os.makedirs(DATA_DIR, exist_ok=True)

DB = os.path.join(DATA_DIR, "civicai.db")

DB_DIR = os.path.dirname(DB)
os.makedirs(DB_DIR, exist_ok=True)

UPLOADS = os.path.join(DATA_DIR, "uploads")
os.makedirs(UPLOADS, exist_ok=True)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "admin123")


# --------------------------------------------------
# DATABASE SCHEMA
# --------------------------------------------------

SCHEMA = """
CREATE TABLE IF NOT EXISTS complaints (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tracking_code TEXT UNIQUE,
    name TEXT,
    email TEXT,
    phone TEXT,
    category TEXT,
    description TEXT,
    location TEXT,
    image TEXT,
    priority TEXT,
    sentiment TEXT,
    status TEXT DEFAULT 'Submitted',
    created_at TEXT,
    updated_at TEXT
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    complaint_id INTEGER,
    message TEXT,
    created_at TEXT,
    FOREIGN KEY (complaint_id) REFERENCES complaints(id)
);
"""


# --------------------------------------------------
# DATABASE CONNECTION
# --------------------------------------------------

def db():
    if "db" not in g:
        # Ensure the database directory exists.
        os.makedirs(os.path.dirname(DB), exist_ok=True)

        g.db = sqlite3.connect(DB, timeout=30)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
        g.db.execute("PRAGMA journal_mode = WAL")
        g.db.executescript(SCHEMA)

    return g.db


@app.teardown_appcontext
def close_db(error=None):
    database = g.pop("db", None)

    if database is not None:
        database.close()


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


def generate_tracking_code():
    return "CIVIC-" + secrets.token_hex(4).upper()


def current_time():
    return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")


def save_uploaded_image(file):
    if not file or not file.filename:
        return None

    if not allowed_file(file.filename):
        return None

    filename = secure_filename(file.filename)
    extension = filename.rsplit(".", 1)[1].lower()

    unique_filename = (
        f"{secrets.token_hex(8)}.{extension}"
    )

    file_path = os.path.join(UPLOADS, unique_filename)
    file.save(file_path)

    # Store a relative path for use by the frontend.
    return f"uploads/{unique_filename}"


def admin_required():
    return session.get("admin_logged_in") is True


# --------------------------------------------------
# HOME PAGE
# --------------------------------------------------

@app.route("/")
def index():
    database = db()

    total = database.execute(
        "SELECT COUNT(*) FROM complaints"
    ).fetchone()[0]

    resolved = database.execute(
        "SELECT COUNT(*) FROM complaints WHERE status = 'Resolved'"
    ).fetchone()[0]

    pending = database.execute(
        "SELECT COUNT(*) FROM complaints WHERE status != 'Resolved'"
    ).fetchone()[0]

    recent = database.execute(
        """
        SELECT *
        FROM complaints
        ORDER BY id DESC
        LIMIT 5
        """
    ).fetchall()

    return render_template(
    "index.html",
    stats={
        "total": total,
        "resolved": resolved,
        "pending": pending
    },
    total=total,
    resolved=resolved,
    pending=pending,
    recent=recent
)


# --------------------------------------------------
# AI ANALYSIS API
# --------------------------------------------------

@app.route("/api/analyze", methods=["POST"])
def api_analyze():
    data = request.get_json(silent=True) or {}

    description = data.get("description", "").strip()

    if not description:
        return jsonify({
            "success": False,
            "error": "Please provide a complaint description."
        }), 400

    try:
        result = analyze(description)

        return jsonify({
            "success": True,
            "analysis": result
        })

    except Exception as error:
        app.logger.exception("AI analysis failed")

        return jsonify({
            "success": False,
            "error": "AI analysis is temporarily unavailable."
        }), 500


# --------------------------------------------------
# SUBMIT COMPLAINT
# --------------------------------------------------

@app.route("/report", methods=["GET", "POST"])
def report():
    if request.method == "GET":
        return render_template("report.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip()
    phone = request.form.get("phone", "").strip()
    category = request.form.get("category", "").strip()
    description = request.form.get("description", "").strip()
    location = request.form.get("location", "").strip()

    if not name or not description:
        flash("Please provide your name and complaint description.", "error")
        return redirect(url_for("report"))

    image_file = request.files.get("image")
    image_path = save_uploaded_image(image_file)

    try:
        analysis = analyze(description)

        if not isinstance(analysis, dict):
            analysis = {}

    except Exception:
        app.logger.exception("Complaint AI analysis failed")
        analysis = {}

    priority = analysis.get("priority", "Medium")
    sentiment = analysis.get("sentiment", "Neutral")

    tracking_code = generate_tracking_code()
    timestamp = current_time()

    database = db()

    try:
        cursor = database.execute(
            """
            INSERT INTO complaints (
                tracking_code,
                name,
                email,
                phone,
                category,
                description,
                location,
                image,
                priority,
                sentiment,
                status,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                tracking_code,
                name,
                email,
                phone,
                category,
                description,
                location,
                image_path,
                priority,
                sentiment,
                "Submitted",
                timestamp,
                timestamp
            )
        )

        complaint_id = cursor.lastrowid

        database.execute(
            """
            INSERT INTO notifications (
                complaint_id,
                message,
                created_at
            )
            VALUES (?, ?, ?)
            """,
            (
                complaint_id,
                "Your complaint has been successfully submitted.",
                timestamp
            )
        )

        database.commit()

    except Exception:
        database.rollback()
        app.logger.exception("Complaint submission failed")

        flash("Unable to submit your complaint. Please try again.", "error")
        return redirect(url_for("report"))

    return render_template(
        "track.html",
        complaint=database.execute(
            "SELECT * FROM complaints WHERE id = ?",
            (complaint_id,)
        ).fetchone()
    )


# --------------------------------------------------
# TRACK COMPLAINT
# --------------------------------------------------

@app.route("/track", methods=["GET", "POST"])
def track():
    if request.method == "POST":
        tracking_code = request.form.get(
            "tracking_code", ""
        ).strip().upper()

        return redirect(
            url_for("track_complaint", code=tracking_code)
        )

    return render_template("track.html")


@app.route("/track/<code>")
def track_complaint(code):
    complaint = db().execute(
        "SELECT * FROM complaints WHERE tracking_code = ?",
        (code.upper(),)
    ).fetchone()

    if complaint is None:
        flash("No complaint found with that tracking code.", "error")
        return redirect(url_for("track"))

    notifications = db().execute(
        """
        SELECT *
        FROM notifications
        WHERE complaint_id = ?
        ORDER BY id DESC
        """,
        (complaint["id"],)
    ).fetchall()

    return render_template(
        "track.html",
        complaint=complaint,
        notifications=notifications
    )


# --------------------------------------------------
# MAP PAGE
# --------------------------------------------------

@app.route("/map")
def map_page():
    return render_template("map.html")


# --------------------------------------------------
# COMPLAINTS API
# --------------------------------------------------

@app.route("/api/complaints")
def api_complaints():
    complaints = db().execute(
        """
        SELECT
            id,
            tracking_code,
            category,
            location,
            priority,
            status,
            created_at
        FROM complaints
        ORDER BY id DESC
        """
    ).fetchall()

    return jsonify([
        dict(complaint) for complaint in complaints
    ])


# --------------------------------------------------
# ADMIN LOGIN
# --------------------------------------------------

@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        username = request.form.get("username", "")
        password = request.form.get("password", "")

        if username == ADMIN_USER and password == ADMIN_PASS:
            session.clear()
            session["admin_logged_in"] = True

            return redirect(url_for("admin_dashboard"))

        flash("Invalid username or password.", "error")

    return render_template("admin_login.html")


@app.route("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("index"))


# --------------------------------------------------
# ADMIN DASHBOARD
# --------------------------------------------------

@app.route("/admin")
def admin_dashboard():
    if not admin_required():
        return redirect(url_for("admin_login"))

    complaints = db().execute(
        """
        SELECT *
        FROM complaints
        ORDER BY id DESC
        """
    ).fetchall()

    return render_template(
        "admin.html",
        complaints=complaints
    )


# --------------------------------------------------
# UPDATE COMPLAINT STATUS
# --------------------------------------------------

@app.route("/admin/update/<int:cid>", methods=["POST"])
def admin_update(cid):
    if not admin_required():
        return redirect(url_for("admin_login"))

    status = request.form.get("status", "").strip()

    allowed_statuses = {
        "Submitted",
        "In Progress",
        "Resolved",
        "Rejected"
    }

    if status not in allowed_statuses:
        flash("Invalid complaint status.", "error")
        return redirect(url_for("admin_dashboard"))

    database = db()
    timestamp = current_time()

    complaint = database.execute(
        "SELECT id FROM complaints WHERE id = ?",
        (cid,)
    ).fetchone()

    if complaint is None:
        flash("Complaint not found.", "error")
        return redirect(url_for("admin_dashboard"))

    database.execute(
        """
        UPDATE complaints
        SET status = ?, updated_at = ?
        WHERE id = ?
        """,
        (status, timestamp, cid)
    )

    database.execute(
        """
        INSERT INTO notifications (
            complaint_id,
            message,
            created_at
        )
        VALUES (?, ?, ?)
        """,
        (
            cid,
            f"Your complaint status has been updated to {status}.",
            timestamp
        )
    )

    database.commit()

    flash("Complaint status updated successfully.", "success")

    return redirect(url_for("admin_dashboard"))


# --------------------------------------------------
# HEALTH CHECK
# --------------------------------------------------

@app.route("/health")
def health():
    try:
        db().execute("SELECT 1").fetchone()

        return jsonify({
            "status": "healthy",
            "database": "connected"
        }), 200

    except Exception:
        app.logger.exception("Health check failed")

        return jsonify({
            "status": "unhealthy",
            "database": "error"
        }), 500


# --------------------------------------------------
# APPLICATION START
# --------------------------------------------------

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))

    app.run(
        host="0.0.0.0",
        port=port,
        debug=False
    )
