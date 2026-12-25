import sqlite3
from pathlib import Path

import click
from flask import current_app, g
from werkzeug.security import generate_password_hash


def get_db():
    if "db" not in g:
        database_path = Path(current_app.config["DATABASE"])
        database_path.parent.mkdir(parents=True, exist_ok=True)
        g.db = sqlite3.connect(database_path)
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def init_db():
    schema_path = Path(__file__).resolve().parent / "database" / "energy.sql"
    db = get_db()
    db.executescript(schema_path.read_text(encoding="utf-8"))
    db.execute(
        """INSERT OR IGNORE INTO devices (device_id, name, status)
           VALUES (?, ?, ?)""",
        ("simulator-001", "Energy Monitor", "offline"),
    )
    db.commit()


def init_app(app):
    app.teardown_appcontext(close_db)
    with app.app_context():
        init_db()

    @app.cli.command("create-admin")
    def create_admin():
        """Create an administrator account using interactive prompts."""
        username = click.prompt("Admin username").strip()
        email = click.prompt("Admin email").strip().lower()
        password = click.prompt("Admin password", hide_input=True, confirmation_prompt=True)
        if len(username) < 3 or len(password) < 10 or "@" not in email:
            raise click.ClickException(
                "Use a username with at least 3 characters, a valid email, "
                "and a password with at least 10 characters."
            )
        db = get_db()
        try:
            db.execute(
                """INSERT INTO users (username, email, password_hash, role)
                   VALUES (?, ?, ?, 'admin')""",
                (username, email, generate_password_hash(password)),
            )
            db.commit()
        except sqlite3.IntegrityError as error:
            raise click.ClickException("That username or email is already registered.") from error
        click.echo("Administrator account created.")
