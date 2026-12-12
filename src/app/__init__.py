import os
import re
import secrets

from dotenv import load_dotenv
from flask import Flask, send_from_directory
from flask_cors import CORS
from apscheduler.schedulers.background import BackgroundScheduler
from sqlalchemy import event

from .models import db

load_dotenv()


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")


def create_app(test_config=None):
    app = Flask(__name__)
    database_url = os.getenv("DATABASE_URL", f"sqlite:///{os.path.join(PROJECT_ROOT, 'parktown.db')}")
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://") and "+psycopg" not in database_url:
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    engine_options = {"connect_args": {"timeout": 30}} if database_url.startswith("sqlite") else {
        "pool_pre_ping": True,
        "pool_recycle": 280,
    }

    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "development-only-key"),
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS=engine_options,
    )

    if test_config:
        app.config.update(test_config)

    CORS(app)
    db.init_app(app)

    if str(app.config["SQLALCHEMY_DATABASE_URI"]).startswith("sqlite"):
        with app.app_context():
            engine = db.engine

            @event.listens_for(engine, "connect")
            def configure_sqlite(connection, _connection_record):
                cursor = connection.cursor()
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.close()

    from .routes import api
    app.register_blueprint(api)

    @app.route("/")
    def agent_home():
        return send_from_directory(ASSETS_DIR, "preview.html")

    @app.route("/team")
    def team_page():
        return send_from_directory(ASSETS_DIR, "team.html")

    @app.route("/p/<phase_slug>")
    def shared_map(phase_slug):
        return send_from_directory(ASSETS_DIR, "preview.html")

    @app.route("/team/sheets")
    def data_sheets():
        return send_from_directory(ASSETS_DIR, "data-sheets.html")

    @app.route("/<path:filename>")
    def assets(filename):
        return send_from_directory(ASSETS_DIR, filename)

    with app.app_context():
        db.create_all()

        from .models import Agent
        from werkzeug.security import generate_password_hash

        preset_accounts = os.getenv("AGENT_ACCOUNTS")
        if preset_accounts:
            try:
                import json
                accounts = json.loads(preset_accounts)
            except json.JSONDecodeError:
                accounts = []
        else:
            accounts = [{"name": "Kevin", "username": "kevin", "password": "kevin123"}]

        for account in accounts:
            username = str(account.get("username") or "").strip()
            if not username:
                continue
            existing = Agent.query.filter_by(username=username).first()
            if existing:
                continue
            db.session.add(Agent(
                name=str(account.get("name") or username).strip(),
                username=username,
                password_hash=generate_password_hash(str(account.get("password") or "")),
                is_active=True,
            ))
        db.session.commit()

        from .models import Client

        for client in Client.query.all():
            legacy_token = len(client.encrypted_token or "") > 32
            legacy_url = "/p/" in (client.share_url or "") and "?c=" in (client.share_url or "") and len((client.share_url or "").split("?c=", 1)[-1]) > 32
            if legacy_token or legacy_url:
                while True:
                    short_token = secrets.token_urlsafe(12)
                    if not Client.query.filter_by(encrypted_token=short_token).first():
                        break
                client.encrypted_token = short_token
                phase_slug = re.sub(r"[^a-z0-9]+", "-", client.project_phase.lower()).strip("-")
                client.share_url = f"/p/{phase_slug}?c={short_token}"
        db.session.commit()

    scheduler_enabled = os.getenv("ENABLE_SHEET_SCHEDULER") == "1"
    if scheduler_enabled and (os.getenv("WERKZEUG_RUN_MAIN") == "true" or not app.debug):
        interval = int(os.getenv("SYNC_INTERVAL_SECONDS", "45"))

        def sync_all_project_sheets():
            with app.app_context():
                from .models import ProjectSheet
                from .routes import sync_one_sheet

                sheet_ids = [sheet.id for sheet in ProjectSheet.query.all()]
                for sheet_id in sheet_ids:
                    try:
                        sheet = db.session.get(ProjectSheet, sheet_id)
                        if sheet:
                            sync_one_sheet(sheet)
                            db.session.commit()
                    except Exception:
                        db.session.rollback()
                    finally:
                        db.session.remove()

        scheduler = BackgroundScheduler()
        scheduler.add_job(sync_all_project_sheets, "interval", seconds=interval, id="park-town-sheet-sync")
        scheduler.start()

    return app
