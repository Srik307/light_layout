import json

from shapely.geometry import shape

from app.split_geometry import apply_split_groups_to_geojson


with open("../assets/plots.geojson", "r", encoding="utf-8") as plot_file:
    plots = json.load(plot_file)

pairs = [
    ("834", ("834 W", "834 E"), "S", ("W", "E")),
    ("893", ("893 A", "893 B"), "E", ("A", "B")),
    ("1014", ("1014 A", "1014 B"), "E", ("A", "B")),
]

for base, names, facing, suffixes in pairs:
    existing = [
        feature for feature in plots["features"]
        if feature["properties"].get("plot_no") in names
    ]
    records = [
        {
            "plot_no": names[0],
            "sqft": 1200,
            "facing": facing,
            "status": "Booked",
            "suffix": suffixes[0],
        },
        {
            "plot_no": names[1],
            "sqft": 1200,
            "facing": facing,
            "status": "Booked",
            "suffix": suffixes[1],
        },
    ]

    result = apply_split_groups_to_geojson({"features": existing}, {base: records})
    first = shape(result["features"][0]["geometry"])
    second = shape(result["features"][1]["geometry"])

    assert first.is_valid and second.is_valid
    assert not first.is_empty and not second.is_empty
    assert first.area > 1e-18 and second.area > 1e-18
    assert first.intersection(second).area == 0
    print(base, [feature["properties"]["plot_no"] for feature in result["features"]], first.bounds, second.bounds)
