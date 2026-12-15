import copy
import re

from shapely.geometry import LineString, Polygon, mapping, shape
from shapely.ops import split, unary_union


SPLIT_SUFFIXES = ("NE", "NW", "SE", "SW", "N", "S", "E", "W")


def split_plot_key(plot_no):
    text = str(plot_no or "").strip().upper()
    match = re.match(r"^(.+?)\s+(NE|NW|SE|SW|N|S|E|W)$", text)
    if match:
        return match.group(1).strip(), match.group(2)

    match = re.match(r"^(\d+)(NE|NW|SE|SW|N|S|E|W)$", text)
    if match:
        return match.group(1), match.group(2)

    match = re.match(r"^(\d+)\s*([A-Z])$", text)
    if match:
        return match.group(1), match.group(2)

    return None, None


def normalize_record_facing(value):
    return str(value or "").strip().upper()


def shlex_geometry(feature):
    return shape(feature["geometry"])


def largest_polygon(geometry):
    if geometry.geom_type == "Polygon":
        return geometry
    if geometry.geom_type == "MultiPolygon":
        polygons = [item for item in geometry.geoms if item.geom_type == "Polygon"]
        return max(polygons, key=lambda item: item.area) if polygons else geometry
    return geometry


def midpoint(point_a, point_b):
    return ((point_a[0] + point_b[0]) / 2, (point_a[1] + point_b[1]) / 2)


def opposite_edge_midpoints(geometry, cut_vertical):
    polygon = largest_polygon(geometry)
    if not isinstance(polygon, Polygon):
        return None

    segments = []
    ring = polygon.exterior
    for index, point_a in enumerate(ring.coords[:-1]):
        point_b = ring.coords[index + 1]
        dx = point_b[0] - point_a[0]
        dy = point_b[1] - point_a[1]
        length = (dx * dx + dy * dy) ** 0.5
        if length <= 1e-12:
            continue

        horizontal = abs(dy) <= abs(dx)
        segments.append({
            "a": point_a,
            "b": point_b,
            "mid": midpoint(point_a, point_b),
            "horizontal": horizontal,
        })

    # Vertical cut: join midpoints of the north and south horizontal edges.
    # Horizontal cut: join midpoints of the west and east vertical edges.
    selected = [segment for segment in segments if segment["horizontal"] == cut_vertical]
    if len(selected) < 2:
        return None

    if cut_vertical:
        selected.sort(key=lambda segment: segment["mid"][1])
        south = selected[0]
        north = selected[-1]
        return south["mid"], north["mid"]

    selected.sort(key=lambda segment: segment["mid"][0])
    west = selected[0]
    east = selected[-1]
    return west["mid"], east["mid"]


def extended_cut_line(geometry, first_point, second_point):
    dx = second_point[0] - first_point[0]
    dy = second_point[1] - first_point[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-12:
        return None

    scale = 4
    start = (first_point[0] - dx * scale, first_point[1] - dy * scale)
    end = (second_point[0] + dx * scale, second_point[1] + dy * scale)
    return LineString([start, end])


def split_at_edge_midpoints(geometry, cut_vertical):
    polygon = largest_polygon(geometry)
    edge_midpoints = opposite_edge_midpoints(polygon, cut_vertical)
    if not edge_midpoints:
        return []

    cut_line = extended_cut_line(polygon, edge_midpoints[0], edge_midpoints[1])
    if cut_line is None:
        return []

    result = split(polygon, cut_line)
    pieces = [item for item in result.geoms if item.geom_type == "Polygon" and not item.is_empty and item.area > 1e-18]
    if len(pieces) != 2:
        return []

    if cut_vertical:
        pieces.sort(key=lambda item: item.representative_point().x)
    else:
        pieces.sort(key=lambda item: item.representative_point().y, reverse=True)
    return pieces


def split_feature(feature, split_records):
    geometry = shlex_geometry(feature)
    if geometry.is_empty:
        return []

    if len(split_records) < 2:
        return [copy.deepcopy(feature)]

    suffixes = [str(record.get("suffix") or "").upper() for record in split_records]
    facing_values = {normalize_record_facing(record.get("facing")) for record in split_records}

    has_n_s = bool(facing_values & {"N", "S", "NE", "NW", "SE", "SW"})
    has_e_w = bool(facing_values & {"E", "W", "NE", "NW", "SE", "SW"})

    if has_n_s:
        cut_vertical = True
    elif has_e_w:
        cut_vertical = False
    elif set(suffixes) & {"N", "S", "NE", "NW", "SE", "SW"}:
        cut_vertical = True
    else:
        cut_vertical = False

    pieces = split_at_edge_midpoints(geometry, cut_vertical)
    if len(pieces) != 2:
        return [copy.deepcopy(feature)]

    if cut_vertical:
        pieces.sort(key=lambda item: item.representative_point().x)
        ordered = sorted(
            split_records,
            key=lambda record: ({"W": 0, "A": 0, "N": 0, "E": 1, "B": 1, "S": 1}.get(str(record.get("suffix") or "").upper(), 99)),
        )
    else:
        pieces.sort(key=lambda item: item.representative_point().y, reverse=True)
        ordered = sorted(
            split_records,
            key=lambda record: ({"N": 0, "A": 0, "E": 0, "S": 1, "B": 1, "W": 1}.get(str(record.get("suffix") or "").upper(), 99)),
        )

    first_record = copy.deepcopy(ordered[0])
    second_record = copy.deepcopy(ordered[1])

    return [
        make_split_feature(feature, first_record, pieces[0]),
        make_split_feature(feature, second_record, pieces[1]),
    ]


def _json_geometry(geometry):
    def to_lists(obj):
        if isinstance(obj, tuple):
            return [to_lists(item) for item in obj]
        if isinstance(obj, list):
            return [to_lists(item) for item in obj]
        return obj

    mapped = mapping(geometry)
    return {key: to_lists(value) for key, value in mapped.items()}


def make_split_feature(feature, record, geometry):
    output = copy.deepcopy(feature)
    base = feature["properties"]
    properties = copy.deepcopy(base)
    suffix = record["suffix"]
    plot_no = record["plot_no"]

    properties.update({
        "plot_no": plot_no,
        "sqft": float(record["sqft"] or properties.get("sqft") or 0),
        "facing": record["facing"] or properties.get("facing") or "",
        "status": record["status"],
    })

    centroid = geometry.representative_point()
    properties["cx"] = round(centroid.x, 6)
    properties["cy"] = round(centroid.y, 6)

    if suffix in ("N", "NE", "NW"):
        properties["n"] = base.get("n")
        properties["s"] = 0
    elif suffix in ("S", "SE", "SW"):
        properties["n"] = 0
        properties["s"] = base.get("s")

    if suffix in ("E", "NE", "SE"):
        properties["e"] = base.get("e")
        properties["w"] = 0
    elif suffix in ("W", "NW", "SW"):
        properties["e"] = 0
        properties["w"] = base.get("w")

    output["properties"] = properties
    output["geometry"] = _json_geometry(geometry)
    return output


def apply_split_groups_to_geojson(geojson, split_groups):
    if not split_groups:
        return geojson

    features = geojson.get("features", [])

    base_areas = {
        str(feature.get("properties", {}).get("plot_no", "")).strip().upper(): float(feature.get("properties", {}).get("sqft") or 0)
        for feature in features
        if not split_plot_key(str(feature.get("properties", {}).get("plot_no", "")).strip().upper())[1]
    }

    existing_parts = {}
    for feature in features:
        plot_no = str(feature.get("properties", {}).get("plot_no", "")).strip().upper()
        base_key, suffix = split_plot_key(plot_no)
        if base_key and suffix:
            existing_parts.setdefault(base_key, []).append(feature)

    for base_key, records in list(split_groups.items()):
        duplicate_area = sum(float(record.get("sqft") or 0) for record in records)
        base_area = base_areas.get(base_key)

        if not base_area:
            existing_geometries = existing_parts.get(base_key, [])
            if existing_geometries:
                base_area = sum(float(feature["properties"].get("sqft") or 0) for feature in existing_geometries)

        if base_area and abs(duplicate_area - base_area) > 100:
            split_groups.pop(base_key, None)

    rebuilt_keys = set()
    output = []

    for base_key, records in split_groups.items():
        source_feature = None
        if base_key in base_areas:
            source_feature = next(
                (feature for feature in features if str(feature.get("properties", {}).get("plot_no", "")).strip().upper() == base_key),
                None,
            )

        if not source_feature:
            existing_geometries = existing_parts.get(base_key, [])
            if existing_geometries:
                geometries = [shlex_geometry(feature) for feature in existing_geometries]
                union_geometry = unary_union(geometries)
                source_feature = copy.deepcopy(existing_geometries[0])
                source_feature["properties"] = copy.deepcopy(existing_geometries[0]["properties"])
                source_feature["properties"]["plot_no"] = base_key
                source_feature["properties"]["sqft"] = sum(float(record.get("sqft") or 0) for record in records)
                source_feature["geometry"] = _json_geometry(union_geometry)

        if source_feature:
            output.extend(split_feature(source_feature, records))
            rebuilt_keys.add(base_key)

    for feature in features:
        plot_no = str(feature.get("properties", {}).get("plot_no", "")).strip().upper()
        base_key, suffix = split_plot_key(plot_no)

        if base_key and suffix and base_key in rebuilt_keys:
            continue
        if base_key is None and plot_no in rebuilt_keys:
            continue
        if plot_no in rebuilt_keys:
            continue

        output.append(feature)

    result = copy.deepcopy(geojson)
    result["features"] = output
    return result
