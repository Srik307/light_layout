import hmac
import os
import re
import secrets
import threading
import time
from datetime import datetime, timezone

from flask import Blueprint, jsonify, redirect, request, session
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import func
from werkzeug.security import check_password_hash, generate_password_hash

from .models import db, ProjectSheet, PlotInventory, Agent, Client, ClientWishlist, LayoutLayer
from .sheet_parser import extract_sheet_url, fetch_sheet_csv, parse_sheet_csv
from .split_geometry import apply_split_groups_to_geojson
from .supabase_storage import download_geojson, upload_geojson


api = Blueprint("api", __name__, url_prefix="/api")


@api.after_request
def prevent_api_cache(response):
    response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
    response.headers["Pragma"] = "no-cache"
    return response


SHARE_TOKEN_SALT = "parktown-client-share-v1"
SYNC_LOCK = threading.RLock()


def normalize_plot(value):
    return str(value or "").strip().upper()


def phase_slug(project_phase):
    return re.sub(r"[^a-z0-9]+", "-", str(project_phase).lower()).strip("-")


def share_serializer():
    from flask import current_app
    return URLSafeSerializer(current_app.config["SECRET_KEY"], salt=SHARE_TOKEN_SALT)


def agent_from_session():
    agent_id = session.get("agent_id")
    if not agent_id:
        return None
    agent = db.session.get(Agent, agent_id)
    return agent if agent and agent.is_active else None


def require_agent():
    agent = agent_from_session()
    if not agent:
        return None, (jsonify({"error": "Authentication required"}), 401)
    return agent, None


def require_agent_or_cron():
    agent = agent_from_session()
    if agent:
        return None
    cron_secret = str(os.getenv("CRON_SECRET") or "").strip()
    auth_header = str(request.headers.get("Authorization") or "")
    if cron_secret and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if hmac.compare_digest(token, cron_secret):
            return None
    return (jsonify({"error": "Authentication required"}), 401)


def public_client_from_token(token):
    client = Client.query.filter_by(encrypted_token=token).first()
    if not client:
        try:
            payload = share_serializer().loads(token)
        except (BadSignature, ValueError, TypeError):
            return None, "This shared map link is invalid"
        client_id = payload.get("client_id") if isinstance(payload, dict) else None
        project_phase = payload.get("project_phase") if isinstance(payload, dict) else None
        client = db.session.get(Client, client_id) if client_id else None
        if not client or project_phase != client.project_phase:
            return None, "This shared map link is invalid"

    if not client.is_link_active:
        return None, "This shared map link is no longer active"
    return client, None


VALID_LAYER_NAMES = ("plots", "roads", "roads_surface", "compound_wall")
_PLOTS_AREA_CACHE = {}


def get_layout_layer_row(project_phase, layer_name):
    return LayoutLayer.query.filter_by(
        project_phase=project_phase,
        layer_name=layer_name,
    ).first()


def build_layer_response(project_phase, layer_name):
    if layer_name not in VALID_LAYER_NAMES:
        return jsonify({"error": "Layer not found"}), 404

    row = get_layout_layer_row(project_phase, layer_name)
    if not row or not row.public_url:
        return jsonify({"error": f"Layer '{layer_name}' not found for phase '{project_phase}'"}), 404

    return redirect(row.versioned_url(), code=307)


def _extract_plot_areas(payload):
    return {
        str(feature.get("properties", {}).get("plot_no", "")).strip().upper(): feature.get("properties", {}).get("sqft")
        for feature in (payload or {}).get("features", [])
        if feature.get("properties", {}).get("plot_no")
    }


def geojson_plot_areas(project_phase="ParkTown_phase_1", plots_geojson=None, plots_row=None):
    if plots_geojson is not None:
        return _extract_plot_areas(plots_geojson)

    row = plots_row or get_layout_layer_row(project_phase, "plots")
    if not row:
        return {}

    cached = _PLOTS_AREA_CACHE.get(row.id)
    if cached and cached["version"] == row.version:
        return cached["areas"]

    payload = download_geojson(row)
    areas = _extract_plot_areas(payload)
    _PLOTS_AREA_CACHE[row.id] = {"version": row.version, "areas": areas}
    return areas


def connected_sheets(project_phase):
    return ProjectSheet.query.filter_by(project_phase=project_phase).order_by(ProjectSheet.created_at.asc()).all()


@api.get("/health")
def health():
    return jsonify({"status": "ok"})


@api.get("/layers")
def list_layers():
    project_phase = request.args.get("project_phase", "ParkTown_phase_1")
    rows = LayoutLayer.query.filter_by(project_phase=project_phase).order_by(LayoutLayer.layer_name.asc()).all()
    urls = {row.layer_name: row.versioned_url() for row in rows if row.public_url}
    return jsonify({
        "project_phase": project_phase,
        "urls": urls,
        "layers": [row.to_dict() for row in rows],
    })


@api.get("/layers/<layer_name>")
def get_layer(layer_name):
    project_phase = request.args.get("project_phase", "ParkTown_phase_1")
    return build_layer_response(project_phase, layer_name)


@api.post("/auth/login")
def agent_login():
    body = request.get_json(silent=True) or {}
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    agent = Agent.query.filter(func.lower(Agent.username) == username.lower()).first()
    if not agent or not agent.is_active or not check_password_hash(agent.password_hash, password):
        return jsonify({"error": "Invalid username or password"}), 401

    session.clear()
    session.permanent = True
    session["agent_id"] = agent.id
    session["agent_name"] = agent.name
    session["agent_username"] = agent.username
    return jsonify({"agent": agent.to_dict()})


@api.post("/auth/logout")
def agent_logout():
    session.clear()
    return jsonify({"logged_out": True})


@api.get("/auth/me")
def auth_me():
    agent = agent_from_session()
    if not agent:
        return jsonify({"agent": None}), 401
    return jsonify({"agent": agent.to_dict()})


@api.get("/clients")
def list_clients():
    agent, error = require_agent()
    if error:
        return error
    project_phase = request.args.get("project_phase")
    query = Client.query.filter_by(agent_id=agent.id)
    if project_phase:
        query = query.filter_by(project_phase=project_phase)
    clients = query.order_by(Client.updated_at.desc()).all()
    return jsonify({"clients": [client.to_dict(include_wishlist=True) for client in clients]})


@api.post("/clients")
def create_client():
    agent, error = require_agent()
    if error:
        return error

    body = request.get_json(silent=True) or {}
    internal_name = str(body.get("internal_name") or "").strip()
    display_name = str(body.get("display_name") or "").strip()
    project_phase = str(body.get("project_phase") or "ParkTown_phase_1").strip()
    if not internal_name or not display_name:
        return jsonify({"error": "Internal name and display name are required"}), 400

    duplicate = Client.query.filter(
        Client.agent_id == agent.id,
        func.lower(Client.internal_name) == internal_name.lower(),
    ).first()
    if duplicate:
        return jsonify({"error": f"A client named '{internal_name}' already exists. Use a unique reference."}), 409

    client = Client(
        agent_id=agent.id,
        project_phase=project_phase,
        internal_name=internal_name,
        display_name=display_name,
        encrypted_token="pending",
        share_url="pending",
    )
    db.session.add(client)
    db.session.flush()

    token = secrets.token_urlsafe(12)
    client.encrypted_token = token
    share_url = f"/p/{phase_slug(project_phase)}?c={token}"
    client.share_url = share_url
    db.session.commit()
    return jsonify({"client": client.to_dict(include_wishlist=True)}), 201


@api.delete("/clients/<client_id>")
def delete_client(client_id):
    agent, error = require_agent()
    if error:
        return error
    client = db.session.get(Client, client_id)
    if not client or client.agent_id != agent.id:
        return jsonify({"error": "Client not found"}), 404
    db.session.delete(client)
    db.session.commit()
    return jsonify({"deleted": True, "id": client_id})


@api.get("/clients/<client_id>")
def get_client(client_id):
    agent, error = require_agent()
    if error:
        return error
    client = db.session.get(Client, client_id)
    if not client or client.agent_id != agent.id:
        return jsonify({"error": "Client not found"}), 404
    return jsonify({"client": client.to_dict(include_wishlist=True)})


@api.put("/clients/<client_id>")
def update_client(client_id):
    agent, error = require_agent()
    if error:
        return error
    client = db.session.get(Client, client_id)
    if not client or client.agent_id != agent.id:
        return jsonify({"error": "Client not found"}), 404

    body = request.get_json(silent=True) or {}
    if "internal_name" in body:
        internal_name = str(body.get("internal_name") or "").strip()
        if not internal_name:
            return jsonify({"error": "Internal name is required"}), 400
        duplicate = Client.query.filter(
            Client.agent_id == agent.id,
            Client.id != client.id,
            func.lower(Client.internal_name) == internal_name.lower(),
        ).first()
        if duplicate:
            return jsonify({"error": f"A client named '{internal_name}' already exists. Use a unique reference."}), 409
        client.internal_name = internal_name

    if "display_name" in body:
        display_name = str(body.get("display_name") or "").strip()
        if not display_name:
            return jsonify({"error": "Display name is required"}), 400
        client.display_name = display_name

    db.session.commit()
    return jsonify({"client": client.to_dict(include_wishlist=True)})


@api.post("/clients/<client_id>/link")
def toggle_client_link(client_id):
    agent, error = require_agent()
    if error:
        return error
    client = db.session.get(Client, client_id)
    if not client or client.agent_id != agent.id:
        return jsonify({"error": "Client not found"}), 404
    body = request.get_json(silent=True) or {}
    if "is_link_active" in body:
        client.is_link_active = bool(body["is_link_active"])
    else:
        client.is_link_active = not client.is_link_active
    db.session.commit()
    return jsonify({"client": client.to_dict(include_wishlist=True)})


@api.get("/clients/<client_id>/wishlist")
def get_client_wishlist(client_id):
    agent, error = require_agent()
    if error:
        return error
    client = db.session.get(Client, client_id)
    if not client or client.agent_id != agent.id:
        return jsonify({"error": "Client not found"}), 404
    items = ClientWishlist.query.filter_by(client_id=client.id).order_by(ClientWishlist.created_at.desc()).all()
    return jsonify({"wishlist": [item.to_dict() for item in items]})


@api.delete("/clients/<client_id>/wishlist/<path:plot_no>")
def agent_remove_wishlist_plot(client_id, plot_no):
    agent, error = require_agent()
    if error:
        return error
    client = db.session.get(Client, client_id)
    if not client or client.agent_id != agent.id:
        return jsonify({"error": "Client not found"}), 404
    item = ClientWishlist.query.filter_by(client_id=client.id, plot_no=normalize_plot(plot_no)).first()
    if not item:
        return jsonify({"deleted": False}), 404
    db.session.delete(item)
    db.session.commit()
    return jsonify({"deleted": True, "plot_no": item.plot_no})


@api.post("/shared/<token>/wishlist")
def shared_add_wishlist(token):
    client, error_message = public_client_from_token(token)
    if error_message:
        return jsonify({"error": error_message}), 404
    body = request.get_json(silent=True) or {}
    plot_no = normalize_plot(body.get("plot_no"))
    if not plot_no:
        return jsonify({"error": "Plot number is required"}), 400
    item = ClientWishlist.query.filter_by(client_id=client.id, project_phase=client.project_phase, plot_no=plot_no).first()
    if not item:
        item = ClientWishlist(client_id=client.id, project_phase=client.project_phase, plot_no=plot_no, added_by="client")
        db.session.add(item)
        db.session.commit()
    return jsonify({"item": item.to_dict()})


@api.delete("/shared/<token>/wishlist/<path:plot_no>")
def shared_remove_wishlist(token, plot_no):
    client, error_message = public_client_from_token(token)
    if error_message:
        return jsonify({"error": error_message}), 404
    item = ClientWishlist.query.filter_by(client_id=client.id, project_phase=client.project_phase, plot_no=normalize_plot(plot_no)).first()
    if item:
        db.session.delete(item)
        db.session.commit()
    return jsonify({"deleted": True, "plot_no": normalize_plot(plot_no)})


@api.get("/shared/<token>")
def get_shared_map(token):
    client, error_message = public_client_from_token(token)
    if error_message:
        return jsonify({"error": error_message}), 404
    agent = db.session.get(Agent, client.agent_id)
    items = ClientWishlist.query.filter_by(client_id=client.id, project_phase=client.project_phase).all()
    return jsonify({
        "client": {"display_name": client.display_name, "project_phase": client.project_phase},
        "agent": {"name": agent.name if agent else "Agent"},
        "wishlist": [item.plot_no for item in items],
    })


@api.get("/sheets")
def list_sheets():
    _, error = require_agent()
    if error:
        return error
    project_phase = request.args.get("project_phase", "ParkTown_phase_1")
    sheets = connected_sheets(project_phase)
    return jsonify({"project_phase": project_phase, "sheets": [sheet.to_dict() for sheet in sheets]})


@api.post("/sheets")
def create_sheet():
    agent, error = require_agent()
    if error:
        return error
    body = request.get_json(silent=True) or {}
    project_phase = str(body.get("project_phase") or "ParkTown_phase_1").strip()
    sheet_label = str(body.get("sheet_label") or "Sheet").strip()
    start_plot = ""
    end_plot = ""
    sheet_url = str(body.get("sheet_url") or "").strip()

    spreadsheet_id = ""
    gid = "0"

    if sheet_url:
        try:
            spreadsheet_id, gid = extract_sheet_url(sheet_url)
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    sheet = ProjectSheet(
        project_phase=project_phase,
        sheet_label=sheet_label,
        start_plot=start_plot,
        end_plot=end_plot,
        sheet_url=sheet_url,
        spreadsheet_id=spreadsheet_id,
        gid=gid,
        sync_status="syncing",
        created_by=agent.id,
    )
    db.session.add(sheet)
    db.session.commit()

    if sheet_url:
        try:
            sync_result = sync_one_sheet(sheet)
        except Exception:
            db.session.commit()
            return jsonify({"sheet": sheet.to_dict(), "sync": {"error": sheet.error_message}}), 202
    else:
        sheet.sync_status = "error"
        sheet.error_message = "Enter a Google Sheets G-link, then save and sync."
        sync_result = {"error": sheet.error_message}

    db.session.commit()
    return jsonify({"sheet": sheet.to_dict(), "sync": sync_result}), 201


@api.put("/sheets/<sheet_id>")
def update_sheet(sheet_id):
    _, error = require_agent()
    if error:
        return error
    sheet = db.session.get(ProjectSheet, sheet_id)
    if not sheet:
        return jsonify({"error": "Sheet not found"}), 404

    body = request.get_json(silent=True) or {}
    for field in ("project_phase", "sheet_label", "start_plot", "end_plot", "sheet_url"):
        if field in body:
            setattr(sheet, field, str(body[field]).strip())

    if "sheet_url" in body:
        if sheet.sheet_url:
            try:
                sheet.spreadsheet_id, sheet.gid = extract_sheet_url(sheet.sheet_url)
            except ValueError as error:
                return jsonify({"error": str(error)}), 400
        else:
            sheet.spreadsheet_id = ""
            sheet.gid = "0"
            sheet.sync_status = "error"
            sheet.error_message = "Enter a Google Sheets G-link, then save and sync."

    db.session.commit()
    try:
        sync_result = sync_one_sheet(sheet)
    except Exception:
        db.session.rollback()
        sheet = db.session.get(ProjectSheet, sheet_id)
        if sheet:
            return jsonify({"sheet": sheet.to_dict(), "sync": {"error": sheet.error_message}}), 202
        return jsonify({"error": "Sheet not found"}), 404

    db.session.commit()
    return jsonify({"sheet": sheet.to_dict(), "sync": sync_result})


@api.delete("/sheets/<sheet_id>")
def delete_sheet(sheet_id):
    _, error = require_agent()
    if error:
        return error
    sheet = db.session.get(ProjectSheet, sheet_id)
    if not sheet:
        return jsonify({"error": "Sheet not found"}), 404
    db.session.delete(sheet)
    db.session.commit()
    return jsonify({"deleted": True, "id": sheet_id})


@api.post("/sheets/<sheet_id>/sync")
def sync_sheet(sheet_id):
    _, error = require_agent()
    if error:
        return error
    sheet = db.session.get(ProjectSheet, sheet_id)
    if not sheet:
        return jsonify({"error": "Sheet not found"}), 404
    try:
        result = sync_one_sheet(sheet)
        db.session.commit()
        return jsonify({"sheet": sheet.to_dict(), "sync": result})
    except Exception:
        db.session.rollback()
        sheet = db.session.get(ProjectSheet, sheet_id)
        if sheet:
            return jsonify({"sheet": sheet.to_dict(), "sync": {"error": sheet.error_message}}), 502
        return jsonify({"error": "Sheet not found"}), 404


@api.route("/sync", methods=["GET", "POST"])
def sync_all():
    error = require_agent_or_cron()
    if error:
        return error
    project_phase = request.args.get("project_phase") or (request.get_json(silent=True) or {}).get("project_phase")
    query = ProjectSheet.query
    if project_phase:
        query = query.filter_by(project_phase=project_phase)

    results = []
    with SYNC_LOCK:
        for sheet in query.all():
            try:
                results.append({"sheet_id": sheet.id, "result": sync_one_sheet(sheet)})
            except Exception:
                db.session.rollback()
                sheet = db.session.get(ProjectSheet, sheet.id)
                results.append({"sheet_id": sheet.id, "error": sheet.error_message if sheet else str("Sheet sync failed")})
        db.session.commit()
    return jsonify({"results": results})


@api.get("/inventory")
def inventory():
    project_phase = request.args.get("project_phase", "ParkTown_phase_1")
    rows = PlotInventory.query.filter_by(project_phase=project_phase).all()
    return jsonify({"project_phase": project_phase, "inventory": [row.to_dict() for row in rows]})


def sync_one_sheet(sheet):
    with SYNC_LOCK:
        return _sync_one_sheet(sheet)


def _sync_one_sheet(sheet):
    if not sheet.spreadsheet_id:
        sheet.sync_status = "error"
        sheet.error_message = "Enter a Google Sheets G-link, then save and sync."
        raise RuntimeError(sheet.error_message)

    try:
        text = fetch_sheet_csv(sheet.spreadsheet_id, sheet.gid)
        parsed = parse_sheet_csv(text, None, None)
        sheet.sync_status = "syncing"
        sheet.error_message = None

        sheet_numeric_plot_numbers = []
        for record in parsed["records"]:
            numeric_match = re.search(r"^(\d+)", str(record.get("plot_no") or "").strip())
            if numeric_match:
                sheet_numeric_plot_numbers.append(int(numeric_match.group(1)))

        merged_records = []
        duplicate_warnings = []
        project_sheets = connected_sheets(sheet.project_phase)

        for candidate in project_sheets:
            if candidate.id == sheet.id:
                candidate_records = list(parsed["records"])
                split_part_records = [
                    split_record
                    for split_records in parsed.get("split_groups", {}).values()
                    for split_record in split_records
                ]
                split_part_keys = {record["plot_no"] for record in split_part_records}
                split_base_keys = set(parsed.get("split_groups", {}).keys())

                candidate_records = [
                    record for record in candidate_records
                    if record["plot_no"] not in split_base_keys
                    or record["plot_no"] in split_part_keys
                ]
                candidate_records.extend(split_part_records)
            else:
                try:
                    candidate_text = fetch_sheet_csv(candidate.spreadsheet_id, candidate.gid)
                    candidate_parsed = parse_sheet_csv(candidate_text, None, None)
                    candidate_records = list(candidate_parsed["records"])
                    split_part_records = [
                        split_record
                        for split_records in candidate_parsed.get("split_groups", {}).values()
                        for split_record in split_records
                    ]
                    split_base_keys = set(candidate_parsed.get("split_groups", {}).keys())
                    candidate_records = [
                        record for record in candidate_records
                        if record["plot_no"] not in split_base_keys
                    ]
                    candidate_records.extend(split_part_records)
                except Exception:
                    candidate_records = []
            merged_records.extend((candidate.id, record) for record in candidate_records)

        best_by_plot = {}
        for source_id, record in merged_records:
            plot_no = record["plot_no"]
            if plot_no in best_by_plot:
                duplicate_warnings.append(f"Duplicate plot {plot_no}; later sheet record took precedence")
            best_by_plot[plot_no] = (source_id, record)

        needs_sqft_fallback = any(record["sqft"] is None for _, record in best_by_plot.values())
        split_groups = parsed.get("split_groups") or {}
        plots_row = get_layout_layer_row(sheet.project_phase, "plots") if (needs_sqft_fallback or split_groups) else None
        plots_geojson = None
        fallbacks = {}
        pending_split_groups = {}

        if plots_row:
            cached = _PLOTS_AREA_CACHE.get(plots_row.id)
            if cached and cached["version"] == plots_row.version:
                fallbacks = cached["areas"]
            else:
                plots_geojson = download_geojson(plots_row)
                fallbacks = _extract_plot_areas(plots_geojson)
                _PLOTS_AREA_CACHE[plots_row.id] = {"version": plots_row.version, "areas": fallbacks}

            known_plot_nos = set(fallbacks.keys())
            pending_split_groups = {
                base_key: records
                for base_key, records in split_groups.items()
                if any(normalize_plot(record.get("plot_no")) not in known_plot_nos for record in records)
            }
            if pending_split_groups and plots_geojson is None:
                plots_geojson = download_geojson(plots_row)

        existing = PlotInventory.query.filter_by(project_phase=sheet.project_phase).all()
        existing_by_plot = {row.plot_no: row for row in existing}

        for plot_no, (source_id, record) in best_by_plot.items():
            sqft = record["sqft"] if record["sqft"] is not None else fallbacks.get(plot_no)
            row = existing_by_plot.get(plot_no)
            if row:
                row.sqft = sqft
                row.facing = record["facing"]
                row.status = record["status"]
                row.source_sheet_id = source_id
            else:
                db.session.add(PlotInventory(
                    project_phase=sheet.project_phase,
                    plot_no=plot_no,
                    sqft=sqft,
                    facing=record["facing"],
                    status=record["status"],
                    source_sheet_id=source_id,
                ))

        for plot_no, row in existing_by_plot.items():
            if plot_no not in best_by_plot:
                db.session.delete(row)

        if pending_split_groups and plots_row and plots_geojson:
            updated_geojson = apply_split_groups_to_geojson(plots_geojson, pending_split_groups)
            if updated_geojson.get("features") != plots_geojson.get("features"):
                upload_meta = upload_geojson(
                    sheet.project_phase,
                    "plots",
                    updated_geojson,
                    bucket=plots_row.storage_bucket,
                )
                plots_row.public_url = upload_meta["public_url"]
                plots_row.feature_count = upload_meta["feature_count"]
                plots_row.version = str(time.time_ns())
                plots_row.updated_at = datetime.now(timezone.utc)
                _PLOTS_AREA_CACHE[plots_row.id] = {
                    "version": plots_row.version,
                    "areas": _extract_plot_areas(updated_geojson),
                }

        sheet.as_on_label = parsed["as_on_label"]
        sheet.reported_vacant_count = parsed["reported_vacant_count"]
        sheet.start_plot = str(min(sheet_numeric_plot_numbers)) if sheet_numeric_plot_numbers else ""
        sheet.end_plot = str(max(sheet_numeric_plot_numbers)) if sheet_numeric_plot_numbers else ""
        sheet.sync_status = "synced"
        sheet.error_message = "; ".join(list(dict.fromkeys(duplicate_warnings + parsed["warnings"]))) or None
        sheet.last_synced_at = db.func.now()

        source_record_count = sum(
            1 for _, record in merged_records
            if record.get("plot_no")
        )
        return {
            "record_count": len(best_by_plot),
            "source_record_count": source_record_count,
            "as_on_label": sheet.as_on_label,
            "reported_vacant_count": sheet.reported_vacant_count,
            "warnings": duplicate_warnings + parsed["warnings"],
        }
    except Exception as error:
        sheet.sync_status = "error"
        sheet.error_message = str(error)
        raise
