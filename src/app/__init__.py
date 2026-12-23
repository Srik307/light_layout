import json
import mimetypes
import os
import re
import secrets
from datetime import timedelta

mimetypes.add_type("model/gltf-binary", ".glb")
mimetypes.add_type("application/geo+json", ".geojson")

from dotenv import load_dotenv
from flask import Flask, request, send_from_directory
from flask_cors import CORS
from sqlalchemy import event
from sqlalchemy.pool import NullPool
from werkzeug.security import generate_password_hash

from .models import db

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
PUBLIC_DIR = os.path.join(PROJECT_ROOT, "public")

load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
load_dotenv(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env")))
load_dotenv()



def create_app(test_config=None):
    app = Flask(__name__)

    database_url = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(PROJECT_ROOT, 'parktown.db')}",
    )
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    is_sqlite = database_url.startswith("sqlite")
    is_vercel = bool(os.getenv("VERCEL"))
    if is_sqlite:
        engine_options = {"connect_args": {"timeout": 30}}
    else:
        engine_options = (
            {"poolclass": NullPool, "pool_pre_ping": True}
            if is_vercel
            else {"pool_pre_ping": True, "pool_recycle": 300}
        )
        if ":6543" in database_url or "pooler." in database_url:
            engine_options["connect_args"] = {"prepare_threshold": None}

    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "development-only-key"),
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS=engine_options,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_SECURE=is_vercel or os.getenv("FLASK_ENV") == "production",
        PERMANENT_SESSION_LIFETIME=timedelta(days=30),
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

    from .routes import api, build_layer_response

    app.register_blueprint(api)

    @app.route("/")
    @app.route("/preview")
    def agent_home():
        return send_from_directory(PUBLIC_DIR, "preview.html")

    @app.route("/2d")
    @app.route("/preview-2d")
    def legacy_2d():
        return send_from_directory(PUBLIC_DIR, "preview-2d.html")

    @app.route("/team")
    def team_page():
        return send_from_directory(PUBLIC_DIR, "team.html")

    @app.route("/p/<phase_slug>")
    def shared_map(phase_slug):
        return send_from_directory(PUBLIC_DIR, "preview.html")

    @app.route("/team/sheets")
    def data_sheets():
        return send_from_directory(PUBLIC_DIR, "data-sheets.html")

    @app.route("/plots.geojson")
    def plots_geojson_alias():
        return build_layer_response(request.args.get("phase", "ParkTown_phase_1"), "plots")

    @app.route("/roads.geojson")
    def roads_geojson_alias():
        return build_layer_response(request.args.get("phase", "ParkTown_phase_1"), "roads")

    @app.route("/roads_surface.geojson")
    def roads_surface_geojson_alias():
        return build_layer_response(request.args.get("phase", "ParkTown_phase_1"), "roads_surface")

    @app.route("/compound_wall.geojson")
    def compound_wall_geojson_alias():
        return build_layer_response(request.args.get("phase", "ParkTown_phase_1"), "compound_wall")

    @app.route("/<path:filename>")
    def assets(filename):
        response = send_from_directory(PUBLIC_DIR, filename)
        if filename.endswith(".glb"):
            response.headers["Content-Type"] = "model/gltf-binary"
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response

    run_startup_migrations = (not is_vercel) or os.getenv("RUN_STARTUP_MIGRATIONS") == "1"
    if run_startup_migrations:
        with app.app_context():
            db.create_all()

            from .models import Agent, Client

            preset_accounts = os.getenv("AGENT_ACCOUNTS")
            if preset_accounts:
                try:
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
                db.session.add(
                    Agent(
                        name=str(account.get("name") or username).strip(),
                        username=username,
                        password_hash=generate_password_hash(str(account.get("password") or "")),
                        is_active=True,
                    )
                )
            db.session.commit()

            for client in Client.query.all():
                legacy_token = len(client.encrypted_token or "") > 32
                legacy_url = (
                    "/p/" in (client.share_url or "")
                    and "?c=" in (client.share_url or "")
                    and len((client.share_url or "").split("?c=", 1)[-1]) > 32
                )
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
    is_debug = app.debug or os.getenv("FLASK_DEBUG") == "1"
    should_start_scheduler = (
        scheduler_enabled
        and not os.getenv("VERCEL")
        and (os.getenv("WERKZEUG_RUN_MAIN") == "true" or not is_debug)
    )
    if should_start_scheduler:
        from apscheduler.schedulers.background import BackgroundScheduler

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
        scheduler.add_job(
            sync_all_project_sheets,
            "interval",
            seconds=interval,
            id="park-town-sheet-sync",
            coalesce=True,
            max_instances=1,
            misfire_grace_time=30,
        )
        scheduler.start()

    return app