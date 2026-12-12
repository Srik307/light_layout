import csv
import io
import re
import time
from urllib.parse import parse_qs, urlparse

import requests


def normalize_key(value):
    return str(value or "").strip().upper()


def extract_sheet_url(url):
    value = str(url or "").strip()
    gid = "0"

    if "docs.google.com/spreadsheets/d/" in value:
        match = re.search(r"/spreadsheets/d/([a-zA-Z0-9-_]+)", value)
        if not match:
            raise ValueError("Invalid Google Sheets URL")
        spreadsheet_id = match.group(1)
        gid_match = re.search(r"[?#&]gid=(\d+)", value)
        if gid_match:
            gid = gid_match.group(1)
        return spreadsheet_id, gid

    if "gid=" in value:
        gid_match = re.search(r"[?#&]gid=(\d+)", value)
        if gid_match:
            gid = gid_match.group(1)

    parsed = urlparse(value)
    if "google" in parsed.netloc and "spreadsheets" in parsed.path:
        match = re.search(r"/d/([a-zA-Z0-9-_]+)", parsed.path)
        if match:
            return match.group(1), gid

    raise ValueError("G-link must be a Google Sheets URL or published sheet URL")


def build_fetch_urls(spreadsheet_id, gid="0"):
    cache_buster = time.time_ns()
    export_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv&gid={gid}&t={cache_buster}"
    gviz_url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/gviz/tq?tqx=out:json&gid={gid}&t={cache_buster}"
    return export_url, gviz_url


def fetch_sheet_csv(spreadsheet_id, gid="0"):
    if gid == "0":
        try:
            workbook = requests.get(
                f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/edit",
                timeout=20,
                headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
            )
            if workbook.status_code == 200:
                discovered_gids = list(dict.fromkeys(re.findall(r"[?&#]gid=(\\d+)", workbook.text)))
                if discovered_gids:
                    texts = []
                    for tab_gid in discovered_gids:
                        tab_text = fetch_sheet_csv(spreadsheet_id, tab_gid)
                        if tab_text:
                            texts.append(tab_text)
                    if texts:
                        return "\n".join(texts)
        except Exception:
            pass

    export_url, gviz_url = build_fetch_urls(spreadsheet_id, gid)
    headers = {"Cache-Control": "no-cache", "Pragma": "no-cache"}
    response = requests.get(export_url, timeout=20, headers=headers)
    if response.status_code in (401, 403):
        raise RuntimeError("Google Sheet is private or not published. Share it with the server account or publish it to the web.")
    if response.status_code == 200:
        text = response.text
        lowered = text.lower()
        if "accounts.google.com" in lowered or "signin" in lowered or "sign in" in lowered or "requestor not found" in lowered or "login required" in lowered:
            raise RuntimeError("Google Sheet is private or not published. Share it with the server account or publish it to the web.")
        return text

    response = requests.get(gviz_url, timeout=20, headers=headers)
    if response.status_code == 200:
        text = response.text
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end >= start:
            import json
            payload = json.loads(text[start:end + 1])
            rows = []
            for table_row in payload.get("table", {}).get("rows", []):
                row = []
                for cell in table_row.get("c", []):
                    if cell is None:
                        row.append("")
                    else:
                        row.append(str(cell.get("f") if cell.get("f") is not None else cell.get("v", "")))
                rows.append(row)
            stream = io.StringIO()
            csv.writer(stream).writerows(rows)
            return stream.getvalue()

    if response.status_code in (401, 403):
        raise RuntimeError("Google Sheet is private or not published. Share it with the server account or publish it to the web.")
    raise RuntimeError(f"Google Sheet fetch failed with status {response.status_code}")


def parse_number(value):
    match = re.search(r"[0-9]+(?:\.[0-9]+)?", str(value or "").replace(",", ""))
    return float(match.group(0)) if match else None


def parse_status(value):
    status = normalize_key(value)
    if status == "":
        return "Available"
    if status == "REGISTERED":
        return "Registered"
    if status == "BOOKED":
        return "Booked"
    if status in ("AVAILABLE", "BLOCKED", "BLOCKED/HOLD", "HOLD"):
        return "Booked" if status != "AVAILABLE" else "Available"
    raise ValueError(f"Unknown status value: {value}")


def split_suffix(plot_no):
    text = normalize_key(plot_no)
    match = re.match(r"^(.+?)\s+(NE|NW|SE|SW|N|S|E|W)$", text)
    if match:
        return (match.group(1).strip(), match.group(2))

    match = re.match(r"^(\d+)(NE|NW|SE|SW|N|S|E|W)$", text)
    if match:
        return (match.group(1), match.group(2))

    match = re.match(r"^(\d+)\s*([A-Z])$", text)
    if match:
        return (match.group(1), match.group(2))

    return (text, None)


def numeric_plot_number(plot_no):
    match = re.match(r"(\d+)", str(plot_no or "").strip())
    return int(match.group(1)) if match else None


def in_configured_range(plot_no, start_plot, end_plot):
    number = numeric_plot_number(plot_no)
    if number is None:
        return True

    start = int(re.match(r"(\d+)", str(start_plot or "") or "0").group(1)) if re.match(r"(\d+)", str(start_plot or "") or "0") else None
    end = int(re.match(r"(\d+)", str(end_plot or "") or "999999999").group(1)) if re.match(r"(\d+)", str(end_plot or "") or "999999999") else None
    if start is None or end is None:
        return True
    return start <= number <= end


def parse_sheet_csv(text, start_plot=None, end_plot=None):
    rows = list(csv.reader(io.StringIO(text)))
    if not rows:
        raise ValueError("Google Sheet returned no rows")

    as_on_date = ""
    as_on_time = ""
    reported_vacant_count = None

    if len(rows) >= 3:
        third = rows[2]
        if len(third) > 1:
            as_on_date = str(third[1]).strip()
        if len(third) > 3:
            as_on_time = str(third[3]).strip()

    if len(rows) >= 4:
        fourth = rows[3]
        if len(fourth) > 3:
            reported_vacant_count = int(parse_number(fourth[3])) if parse_number(fourth[3]) is not None else None

    header_index = None
    for index, row in enumerate(rows):
        padded = (row + [""] * 4)[:4]
        if normalize_key(padded[0]) == "PLOT NO" and normalize_key(padded[3]) == "STATUS":
            header_index = index
            break

    if header_index is None:
        raise ValueError("Could not find the PLOT NO / STATUS header row")

    records = []
    split_groups = {}
    warnings = []
    header_indexes = [
        index for index, row in enumerate(rows)
        if len(row) >= 4
        and normalize_key(row[0]) == "PLOT NO"
        and normalize_key(row[3]) == "STATUS"
    ]
    for block_index, current_header in enumerate(header_indexes):
        block_end = header_indexes[block_index + 1] if block_index + 1 < len(header_indexes) else len(rows)
        for row in rows[current_header + 1:block_end]:
            padded = (row + [""] * 4)[:4]
            plot_no = normalize_key(padded[0])
            if not plot_no:
                continue

            if numeric_plot_number(plot_no) is None and not any(plot_no.startswith(prefix) for prefix in ("SHOP", "COMMERCIAL", "PRIMARY", "HEALTH")):
                continue
            sqft = parse_number(padded[1])
            facing = normalize_key(padded[2])
            try:
                status = parse_status(padded[3])
            except ValueError as error:
                warnings.append(str(error))
                continue

            records.append({
                "plot_no": plot_no,
                "sqft": sqft,
                "facing": facing,
                "status": status,
            })

            base_plot, suffix = split_suffix(plot_no)
            if suffix:
                split_groups.setdefault(base_plot, []).append({
                    "plot_no": plot_no,
                    "sqft": sqft,
                    "facing": facing,
                    "status": status,
                    "suffix": suffix,
                })

    duplicate_counts = {}
    for record in records:
        duplicate_counts[record["plot_no"]] = duplicate_counts.get(record["plot_no"], 0) + 1

    for plot_no, count in duplicate_counts.items():
        if count == 2:
            duplicate_records = [record for record in records if record["plot_no"] == plot_no]
            split_groups.setdefault(plot_no, []).extend({
                "plot_no": f"{plot_no} A" if index == 0 else f"{plot_no} B",
                "sqft": record["sqft"],
                "facing": record["facing"],
                "status": record["status"],
                "suffix": "A" if index == 0 else "B",
            } for index, record in enumerate(duplicate_records))

    as_on_parts = [part for part in (as_on_date, as_on_time) if part]
    return {
        "records": records,
        "as_on_label": " · ".join(as_on_parts) if as_on_parts else None,
        "reported_vacant_count": reported_vacant_count,
        "split_groups": split_groups,
        "warnings": warnings,
    }
