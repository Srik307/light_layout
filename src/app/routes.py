import json
import os

from flask import Blueprint, jsonify, request

from .models import db, ProjectSheet, PlotInventory
from .sheet_parser import extract_sheet_url, fetch_sheet_csv, parse_sheet_csv
from .split_geometry import apply_split_groups_to_geojson


api = Blueprint("api", __name__, url_prefix="/api")


def project_root():
    return os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def geojson_plot_areas():
    path = os.path.join(project_root(), "assets", "plots.geojson")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as file:
        payload = json.load(file)
    return {
        str(feature.get("properties", {}).get("plot_no", "")).strip().upper(): feature.get("properties", {}).get("sqft")
        for feature in payload.get("features", [])
        if feature.get("properties", {}).get("plot_no")
    }


def connected_sheets(project_phase):
    return ProjectSheet.query.filter_by(project_phase=project_phase).order_by(ProjectSheet.created_at.asc()).all()


@api.get("/health")
def health():
    return jsonify({"status": "ok"})


@api.get("/sheets")
def list_sheets():
    project_phase = request.args.get("project_phase", "ParkTown_phase_1")
    sheets = connected_sheets(project_phase)
    return jsonify({"project_phase": project_phase, "sheets": [sheet.to_dict() for sheet in sheets]})


@api.post("/sheets")
def create_sheet():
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
        db.session.commit()
        return jsonify({"sheet": sheet.to_dict(), "sync": {"error": sheet.error_message}}), 202

    db.session.commit()
    return jsonify({"sheet": sheet.to_dict(), "sync": sync_result})


@api.delete("/sheets/<sheet_id>")
def delete_sheet(sheet_id):
    sheet = db.session.get(ProjectSheet, sheet_id)
    if not sheet:
        return jsonify({"error": "Sheet not found"}), 404
    db.session.delete(sheet)
    db.session.commit()
    return jsonify({"deleted": True, "id": sheet_id})


@api.post("/sheets/<sheet_id>/sync")
def sync_sheet(sheet_id):
    sheet = db.session.get(ProjectSheet, sheet_id)
    if not sheet:
        return jsonify({"error": "Sheet not found"}), 404
    try:
        result = sync_one_sheet(sheet)
        db.session.commit()
        return jsonify({"sheet": sheet.to_dict(), "sync": result})
    except Exception:
        db.session.commit()
        return jsonify({"sheet": sheet.to_dict(), "sync": {"error": sheet.error_message}}), 502


@api.post("/sync")
def sync_all():
    project_phase = request.args.get("project_phase") or (request.get_json(silent=True) or {}).get("project_phase")
    query = ProjectSheet.query
    if project_phase:
        query = query.filter_by(project_phase=project_phase)

    results = []
    for sheet in query.all():
        try:
            results.append({"sheet_id": sheet.id, "result": sync_one_sheet(sheet)})
        except Exception:
            results.append({"sheet_id": sheet.id, "error": sheet.error_message})
    db.session.commit()
    return jsonify({"results": results})


@api.get("/inventory")
def inventory():
    project_phase = request.args.get("project_phase", "ParkTown_phase_1")
    rows = PlotInventory.query.filter_by(project_phase=project_phase).all()
    return jsonify({"project_phase": project_phase, "inventory": [row.to_dict() for row in rows]})


def sync_one_sheet(sheet):
    if not sheet.spreadsheet_id:
        sheet.sync_status = "error"
        sheet.error_message = "Enter a Google Sheets G-link, then save and sync."
        raise RuntimeError(sheet.error_message)

    sheet.sync_status = "syncing"
    sheet.error_message = None

    try:
        text = fetch_sheet_csv(sheet.spreadsheet_id, sheet.gid)
        parsed = parse_sheet_csv(text, None, None)
        fallbacks = geojson_plot_areas()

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

        if parsed.get("split_groups"):
            plot_path = os.path.join(project_root(), "assets", "plots.geojson")
            with open(plot_path, "r", encoding="utf-8") as plot_file:
                plot_geojson = json.load(plot_file)
            updated_geojson = apply_split_groups_to_geojson(plot_geojson, parsed["split_groups"])
            if updated_geojson.get("features") != plot_geojson.get("features"):
                with open(plot_path, "w", encoding="utf-8") as plot_file:
                    json.dump(updated_geojson, plot_file, ensure_ascii=False, separators=(",", ":"))

        sheet.as_on_label = parsed["as_on_label"]
        sheet.reported_vacant_count = parsed["reported_vacant_count"]
        sheet.sync_status = "synced"
        sheet.error_message = "; ".join(list(dict.fromkeys(duplicate_warnings + parsed["warnings"]))) or None
        sheet.last_synced_at = db.func.now()

        return {
            "record_count": len(best_by_plot),
            "as_on_label": sheet.as_on_label,
            "reported_vacant_count": sheet.reported_vacant_count,
            "warnings": duplicate_warnings + parsed["warnings"],
        }
    except Exception as error:
        sheet.sync_status = "error"
        sheet.error_message = str(error)
        raise
