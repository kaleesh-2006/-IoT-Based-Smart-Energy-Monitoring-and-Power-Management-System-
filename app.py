import hmac
import math
import random
import secrets
import sqlite3
from functools import wraps

from flask import (
    Flask,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from database import get_db, init_app as init_database


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)
    init_database(app)

    @app.before_request
    def load_user_and_check_csrf():
        user_id = session.get("user_id")
        g.user = (
            get_db().execute(
                "SELECT id, username, email, role, active FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if user_id
            else None
        )
        if g.user is not None and not g.user["active"]:
            session.clear()
            g.user = None
        if request.method == "POST" and request.endpoint != "receive_reading":
            submitted = request.form.get("csrf_token", "")
            expected = session.get("csrf_token", "")
            if not expected or not hmac.compare_digest(submitted, expected):
                abort(400, description="The form expired or its security token was invalid. Please try again.")

    @app.context_processor
    def template_context():
        if "csrf_token" not in session:
            session["csrf_token"] = secrets.token_urlsafe(32)
        return {
            "csrf_token": session["csrf_token"],
            "electricity_rate": app.config["ELECTRICITY_RATE"],
        }

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.user is None:
                flash("Please sign in to continue.", "info")
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)
        return wrapped

    def admin_required(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if g.user["role"] != "admin":
                abort(403)
            return view(*args, **kwargs)
        return wrapped

    def insert_alert(alert_type, message, severity="warning", device_id="simulator-001"):
        db = get_db()
        recent = db.execute(
            """SELECT id FROM alerts WHERE device_id = ? AND alert_type = ? AND message = ?
               AND created_at >= strftime('%Y-%m-%d %H:%M:%S', 'now', '-5 minutes')
               LIMIT 1""",
            (device_id, alert_type, message),
        ).fetchone()
        if recent is None:
            db.execute(
                """INSERT INTO alerts (device_id, alert_type, message, severity)
                   VALUES (?, ?, ?, ?)""",
                (device_id, alert_type, message, severity),
            )

    def record_reading(values, source="simulator", device_id="simulator-001"):
        db = get_db()
        db.execute(
            """INSERT OR IGNORE INTO devices (device_id, name, status)
               VALUES (?, ?, 'offline')""",
            (device_id, device_id),
        )
        db.execute(
            "UPDATE devices SET status = 'online', last_seen = strftime('%Y-%m-%d %H:%M:%S', 'now') WHERE device_id = ?",
            (device_id,),
        )
        reading_cursor = db.execute(
            """INSERT INTO energy_readings
               (device_id, voltage, current, power, energy_kwh, source)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                device_id,
                values["voltage"],
                values["current"],
                values["power"],
                values["energy_kwh"],
                source,
            ),
        )
        if values["power"] > 2000:
            insert_alert(
                "high_power", f"High power consumption: {values['power']:.0f} W", "critical", device_id
            )
        if not 207 <= values["voltage"] <= 253:
            insert_alert(
                "abnormal_voltage",
                f"Abnormal voltage detected: {values['voltage']:.1f} V",
                "warning",
                device_id,
            )
        if values["current"] > 10:
            insert_alert(
                "overload", f"Possible overload: current reached {values['current']:.1f} A", "critical", device_id
            )
        db.commit()
        row = db.execute(
            "SELECT * FROM energy_readings WHERE id = ?",
            (reading_cursor.lastrowid,),
        ).fetchone()
        return dict(row)

    def simulated_reading():
        voltage = round(random.uniform(218, 242), 1)
        current = round(random.uniform(0.35, 7.8), 2)
        power = round(voltage * current, 1)
        db = get_db()
        latest = db.execute(
            "SELECT energy_kwh FROM energy_readings ORDER BY id DESC LIMIT 1"
        ).fetchone()
        energy = (latest["energy_kwh"] if latest else 0.0) + power * (3 / 3600) / 1000
        return record_reading(
            {"voltage": voltage, "current": current, "power": power, "energy_kwh": round(energy, 6)}
        )

    def bill_for_kwh(energy_kwh):
        return round(energy_kwh * app.config["ELECTRICITY_RATE"], 2)

    def today_energy():
        row = get_db().execute(
            """WITH daily AS (
                   SELECT device_id, MIN(energy_kwh) AS first_energy,
                          MAX(energy_kwh) AS last_energy
                   FROM energy_readings WHERE date(created_at) = date('now')
                   GROUP BY device_id
               )
               SELECT COALESCE(SUM(MAX(0, last_energy - COALESCE(
                   (SELECT energy_kwh FROM energy_readings prior
                    WHERE prior.device_id = daily.device_id
                      AND date(prior.created_at) < date('now')
                    ORDER BY id DESC LIMIT 1),
                   first_energy))), 0) AS energy
               FROM daily"""
        ).fetchone()
        return max(0.0, row["energy"])

    def current_reading():
        if app.config["SIMULATE_SENSOR"]:
            return simulated_reading()
        row = get_db().execute(
            "SELECT * FROM energy_readings ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return dict(row) if row else None

    def connected_device():
        db = get_db()
        db.execute(
            """UPDATE devices SET status = 'offline'
               WHERE last_seen IS NULL OR last_seen < datetime('now', '-1 minute')"""
        )
        db.commit()
        row = db.execute("SELECT * FROM devices ORDER BY last_seen DESC, id DESC LIMIT 1").fetchone()
        return dict(row) if row else None

    @app.get("/")
    def index():
        return render_template("index.html")

    @app.route("/register", methods=["GET", "POST"])
    def register():
        if g.user is not None:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            username = request.form.get("username", "").strip()
            email = request.form.get("email", "").strip().lower()
            password = request.form.get("password", "")
            if len(username) < 3 or len(username) > 40:
                flash("Username must be between 3 and 40 characters.", "danger")
            elif len(email) > 254 or "@" not in email or "." not in email.rsplit("@", 1)[-1]:
                flash("Enter a valid email address.", "danger")
            elif len(password) < 10:
                flash("Password must be at least 10 characters.", "danger")
            else:
                db = get_db()
                try:
                    db.execute(
                        "INSERT INTO users (username, email, password_hash) VALUES (?, ?, ?)",
                        (username, email, generate_password_hash(password)),
                    )
                    db.commit()
                except sqlite3.IntegrityError:
                    flash("That username or email is already registered.", "danger")
                else:
                    flash("Account created. You can now sign in.", "success")
                    return redirect(url_for("login"))
        return render_template("register.html")

    @app.route("/login", methods=["GET", "POST"])
    def login():
        if g.user is not None:
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            identity = request.form.get("identity", "").strip()
            user = get_db().execute(
                "SELECT * FROM users WHERE username = ? OR email = ?",
                (identity, identity.lower()),
            ).fetchone()
            if user is None or not user["active"] or not check_password_hash(
                user["password_hash"], request.form.get("password", "")
            ):
                flash("Invalid credentials or inactive account.", "danger")
            else:
                session.clear()
                session["user_id"] = user["id"]
                session["csrf_token"] = secrets.token_urlsafe(32)
                destination = request.args.get("next", "")
                if not destination.startswith("/") or destination.startswith("//"):
                    destination = url_for("dashboard")
                return redirect(destination)
        return render_template("login.html")

    @app.post("/logout")
    @login_required
    def logout():
        session.clear()
        flash("You have been signed out.", "success")
        return redirect(url_for("index"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        reading = current_reading()
        db = get_db()
        total = today_energy()
        device = connected_device()
        alerts = db.execute(
            "SELECT * FROM alerts ORDER BY id DESC LIMIT 5"
        ).fetchall()
        return render_template(
            "dashboard.html",
            reading=reading,
            daily_energy=round(total, 3),
            estimated_bill=bill_for_kwh(total),
            device=device,
            alerts=alerts,
        )

    @app.get("/monitoring")
    @login_required
    def monitoring():
        return render_template("monitoring.html", reading=current_reading())

    @app.get("/reports")
    @login_required
    def reports():
        db = get_db()
        daily = db.execute(
            """WITH periods AS (
                   SELECT device_id, date(created_at) AS period, MIN(energy_kwh) AS first_energy,
                          MAX(energy_kwh) AS last_energy
                   FROM energy_readings WHERE created_at >= datetime('now', '-13 days')
                       GROUP BY device_id, date(created_at)
               )
                   SELECT period, ROUND(SUM(MAX(0, last_energy - COALESCE(
                   (SELECT energy_kwh FROM energy_readings prior
                        WHERE prior.device_id = periods.device_id
                          AND date(prior.created_at) < periods.period ORDER BY id DESC LIMIT 1),
                       first_energy))), 4) AS energy_kwh
                   FROM periods GROUP BY period ORDER BY period"""
        ).fetchall()
        monthly = db.execute(
            """WITH periods AS (
                   SELECT device_id, strftime('%Y-%m', created_at) AS period,
                          MIN(energy_kwh) AS first_energy, MAX(energy_kwh) AS last_energy
                   FROM energy_readings WHERE created_at >= datetime('now', '-11 months')
                   GROUP BY device_id, strftime('%Y-%m', created_at)
               )
               SELECT period, ROUND(SUM(MAX(0, last_energy - COALESCE(
                   (SELECT energy_kwh FROM energy_readings prior
                    WHERE prior.device_id = periods.device_id
                      AND strftime('%Y-%m', prior.created_at) < periods.period
                    ORDER BY id DESC LIMIT 1), first_energy))), 4) AS energy_kwh
               FROM periods GROUP BY period ORDER BY period"""
        ).fetchall()
        return render_template(
            "reports.html",
            daily=[dict(row) for row in daily],
            monthly=[dict(row) for row in monthly],
        )

    @app.route("/alerts", methods=["GET", "POST"])
    @login_required
    def alerts():
        db = get_db()
        if request.method == "POST":
            alert_id = request.form.get("alert_id", type=int)
            if alert_id is None:
                abort(400, description="A valid alert ID is required.")
            db.execute("UPDATE alerts SET acknowledged = 1 WHERE id = ?", (alert_id,))
            db.commit()
            flash("Alert marked as acknowledged.", "success")
            return redirect(url_for("alerts"))
        history = db.execute(
            "SELECT * FROM alerts ORDER BY id DESC LIMIT 100"
        ).fetchall()
        return render_template("alerts.html", alerts=history)

    @app.get("/admin")
    @admin_required
    def admin():
        db = get_db()
        users = db.execute(
            "SELECT id, username, email, role, active, created_at FROM users ORDER BY id"
        ).fetchall()
        stats = {
            "users": db.execute("SELECT COUNT(*) FROM users").fetchone()[0],
            "readings": db.execute("SELECT COUNT(*) FROM energy_readings").fetchone()[0],
            "alerts": db.execute("SELECT COUNT(*) FROM alerts WHERE acknowledged = 0").fetchone()[0],
        }
        return render_template("admin.html", users=users, stats=stats)

    @app.post("/admin/users/<int:user_id>/update")
    @admin_required
    def update_user(user_id):
        role = request.form.get("role", "")
        active = request.form.get("active", "")
        target = get_db().execute("SELECT id FROM users WHERE id = ?", (user_id,)).fetchone()
        if target is None:
            abort(404)
        if role not in {"user", "admin"} or active not in {"0", "1"}:
            abort(400, description="Invalid user role or account status.")
        if user_id == g.user["id"] and (role != "admin" or active != "1"):
            flash("You cannot demote or deactivate your own administrator account.", "warning")
        else:
            db = get_db()
            db.execute("UPDATE users SET role = ?, active = ? WHERE id = ?", (role, int(active), user_id))
            db.commit()
            flash("User account updated.", "success")
        return redirect(url_for("admin"))

    @app.get("/api/readings")
    @login_required
    def api_readings():
        reading = current_reading()
        history = get_db().execute(
            """SELECT voltage, current, power, energy_kwh, created_at
               FROM energy_readings ORDER BY id DESC LIMIT 30"""
        ).fetchall()
        return jsonify(
            reading=reading,
            history=[dict(row) for row in reversed(history)],
            electricity_rate=app.config["ELECTRICITY_RATE"],
            daily_energy_kwh=round(today_energy(), 3),
            bill=bill_for_kwh(today_energy()),
        )

    @app.post("/api/readings")
    def receive_reading():
        api_token = app.config.get("API_TOKEN", "")
        supplied_token = request.headers.get("X-API-Key", "")
        if not (
            api_token and hmac.compare_digest(supplied_token, api_token)
        ) and not (g.user is not None and g.user["role"] == "admin"):
            return jsonify(error="Provide a valid X-API-Key or sign in as an administrator."), 401
        payload = request.get_json(silent=True)
        if not isinstance(payload, dict):
            return jsonify(error="Request body must be a JSON object."), 400
        try:
            voltage = float(payload["voltage"])
            current = float(payload["current"])
            if not math.isfinite(voltage) or not math.isfinite(current):
                raise ValueError
            power = float(payload.get("power", voltage * current))
            energy = float(payload["energy_kwh"])
            if not all(math.isfinite(value) for value in (power, energy)):
                raise ValueError
        except (KeyError, TypeError, ValueError):
            return jsonify(error="Provide finite numeric voltage, current, and energy_kwh values."), 400
        if not (0 <= voltage <= 1000 and 0 <= current <= 500 and 0 <= power <= 500000 and 0 <= energy <= 1e9):
            return jsonify(error="One or more sensor values are outside the supported range."), 400
        device_id = str(payload.get("device_id", "esp32-001")).strip()
        if not device_id or len(device_id) > 80:
            return jsonify(error="device_id must be between 1 and 80 characters."), 400
        try:
            reading = record_reading(
                {
                    "voltage": voltage,
                    "current": current,
                    "power": power,
                    "energy_kwh": energy,
                },
                source="esp32",
                device_id=device_id,
            )
        except sqlite3.Error:
            app.logger.exception("Could not store the incoming sensor reading.")
            return jsonify(error="The sensor reading could not be stored."), 500
        return jsonify(reading=reading), 201

    @app.get("/api/status")
    @login_required
    def api_status():
        return jsonify(connected_device() or {"status": "offline"})

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    def handle_http_error(error):
        if request.path.startswith("/api/"):
            return jsonify(error=error.description or error.name), error.code
        return render_template("error.html", error=error), error.code

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=True)
