import os

from dotenv import load_dotenv
from flask import Flask, send_from_directory
from flask_cors import CORS
from apscheduler.schedulers.background import BackgroundScheduler

from .models import db

load_dotenv()


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
ASSETS_DIR = os.path.join(PROJECT_ROOT, "assets")


def create_app(test_config=None):
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=os.getenv("SECRET_KEY", "development-only-key"),
        SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", f"sqlite:///{os.path.join(PROJECT_ROOT, 'parktown.db')}"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
    )

    if test_config:
        app.config.update(test_config)

    CORS(app)
    db.init_app(app)

    from .routes import api
    app.register_blueprint(api)

    @app.route("/")
    @app.route("/team")
    def agent_home():
        return send_from_directory(ASSETS_DIR, "preview.html")

    @app.route("/team/sheets")
    def data_sheets():
        return send_from_directory(ASSETS_DIR, "data-sheets.html")

    @app.route("/<path:filename>")
    def assets(filename):
        return send_from_directory(ASSETS_DIR, filename)

    with app.app_context():
        db.create_all()

    if os.getenv("WERKZEUG_RUN_MAIN") == "true" or not app.debug:
        interval = int(os.getenv("SYNC_INTERVAL_SECONDS", "45"))

        def sync_all_project_sheets():
            with app.app_context():
                from .models import ProjectSheet
                from .routes import sync_one_sheet

                for sheet in ProjectSheet.query.all():
                    try:
                        sync_one_sheet(sheet)
                    except Exception:
                        pass
                db.session.commit()

        scheduler = BackgroundScheduler()
        scheduler.add_job(sync_all_project_sheets, "interval", seconds=interval, id="park-town-sheet-sync")
        scheduler.start()

    return app
