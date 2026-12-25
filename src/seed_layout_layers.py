import argparse
import json
import os
import time
from datetime import datetime, timezone

from dotenv import load_dotenv
from flask import Flask
from sqlalchemy import inspect

from app.models import LayoutLayer, db
from app.supabase_storage import DEFAULT_BUCKET, ensure_public_bucket, upload_geojson


PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SEED_DIR = os.path.join(PROJECT_ROOT, "seed")

LAYER_FILES = {
    "plots": "plots.geojson",
    "roads": "roads.geojson",
    "roads_surface": "roads_surface.geojson",
    "compound_wall": "compound_wall.geojson",
}


def ensure_layout_layers_schema():
    """Ensure layout_layers matches the bucket metadata schema (upgrading legacy jsonb table if present)."""
    inspector = inspect(db.engine)
    if "layout_layers" in inspector.get_table_names():
        columns = {col["name"] for col in inspector.get_columns("layout_layers")}
        if "geojson" in columns or "public_url" not in columns:
            LayoutLayer.__table__.drop(db.engine)
    db.create_all()


def seed_layers(project_phase="ParkTown_phase_1", assets_dir=SEED_DIR, bucket=None, layers=None):
    """Upload layout GeoJSON files to Supabase Storage and save metadata rows."""
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
    load_dotenv(os.path.join(PROJECT_ROOT, ".env"))
    database_url = os.getenv(
        "DATABASE_URL",
        f"sqlite:///{os.path.join(PROJECT_ROOT, 'parktown.db')}",
    )
    if database_url.startswith("postgres://"):
        database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
    elif database_url.startswith("postgresql://"):
        database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)

    target_bucket = bucket or os.getenv("SUPABASE_STORAGE_BUCKET") or DEFAULT_BUCKET
    ensure_public_bucket(target_bucket)

    app = Flask(__name__)
    engine_options = {}
    if ":6543" in database_url or "pooler." in database_url:
        engine_options["connect_args"] = {"prepare_threshold": None}
    app.config.from_mapping(
        SQLALCHEMY_DATABASE_URI=database_url,
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        SQLALCHEMY_ENGINE_OPTIONS=engine_options,
    )
    db.init_app(app)

    selected_layers = layers or [
        layer_name
        for layer_name, filename in LAYER_FILES.items()
        if layer_name != "compound_wall" or os.path.exists(os.path.join(assets_dir, filename))
    ]

    with app.app_context():
        ensure_layout_layers_schema()
        now = datetime.now(timezone.utc)
        version = str(time.time_ns())
        results = []

        for layer_name in selected_layers:
            if layer_name not in LAYER_FILES:
                raise ValueError(f"Unknown layer '{layer_name}'. Valid: {list(LAYER_FILES.keys())}")
            filename = LAYER_FILES[layer_name]
            file_path = os.path.join(assets_dir, filename)
            if not os.path.exists(file_path):
                raise FileNotFoundError(f"Missing GeoJSON file: {file_path}")

            with open(file_path, "r", encoding="utf-8") as handle:
                geojson_payload = json.load(handle)

            upload_meta = upload_geojson(
                project_phase,
                layer_name,
                geojson_payload,
                bucket=target_bucket,
            )

            row = LayoutLayer.query.filter_by(
                project_phase=project_phase,
                layer_name=layer_name,
            ).first()
            if row:
                row.storage_bucket = upload_meta["storage_bucket"]
                row.storage_path = upload_meta["storage_path"]
                row.public_url = upload_meta["public_url"]
                row.version = version
                row.feature_count = upload_meta["feature_count"]
                row.updated_at = now
                action = "updated"
            else:
                row = LayoutLayer(
                    project_phase=project_phase,
                    layer_name=layer_name,
                    storage_bucket=upload_meta["storage_bucket"],
                    storage_path=upload_meta["storage_path"],
                    public_url=upload_meta["public_url"],
                    version=version,
                    feature_count=upload_meta["feature_count"],
                    updated_at=now,
                )
                db.session.add(row)
                action = "inserted"

            results.append((layer_name, action, upload_meta["feature_count"], row.versioned_url()))

        db.session.commit()
        return results


def main():
    parser = argparse.ArgumentParser(description="Upload GeoJSON layout layers to a Supabase Storage bucket.")
    parser.add_argument("--phase", default="ParkTown_phase_1", help="Target project_phase (default: ParkTown_phase_1)")
    parser.add_argument("--dir", "--assets-dir", dest="assets_dir", default=SEED_DIR, help="Directory containing GeoJSON layer files (default: ../seed)")
    parser.add_argument("--bucket", default=None, help=f"Target Supabase Storage bucket (default: {DEFAULT_BUCKET})")
    parser.add_argument("--layers", nargs="+", default=None, help="Specific layers to upload (default: all)")
    args = parser.parse_args()

    results = seed_layers(
        project_phase=args.phase,
        assets_dir=os.path.abspath(args.assets_dir),
        bucket=args.bucket,
        layers=args.layers,
    )
    for layer_name, action, feature_count, url in results:
        print(f"{args.phase} / {layer_name}: {action} ({feature_count} features) -> {url}")


if __name__ == "__main__":
    main()
