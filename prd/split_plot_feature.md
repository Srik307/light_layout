# Split-Plot Midpoint Bisection Specification (`split-plots-logic.md`)

## 1. Objective
When a base plot polygon in `plots.geojson` is divided into two sub-plots with directional suffixes (such as `139 N` and `139 S`, or `834 E` and `834 W`), split the parent plot polygon cleanly into two child polygons using a straight line connecting the midpoints of two opposite edges, and update `plots.geojson` (preserving all other plots untouched).

---

## 2. Identifying Split Plot Pairs
* The existing detection logic identifies paired split plots sharing a base plot number and directional suffix pair (for example, `139 N` + `139 S`, or `834 E` + `834 W`).
* Each split pair maps back to its single parent/base plot feature in `plots.geojson` (e.g., `139`).

---

## 3. Edge-Midpoint Splitting Rule by Facing Road Orientation
Given the parent plot polygon (ordered/normalized around its perimeter):

### 3.1 East / West Facing Road (`E` or `W`)
* **Target Edges:** Identify the two **vertical-running edges** (primarily North–South / vertical span, i.e., West edge and East edge).
* **Midpoints:** Compute the center point (midpoint) of the first vertical edge and the center point (midpoint) of the second vertical edge.
* **Cut Line:** Draw a straight segment connecting those two edge center points (a horizontal-ish bisector running across the plot from the midpoint of one vertical edge to the midpoint of the opposite vertical edge).
* **Result:** Divides the parent plot into two child polygons—one on the North/top side (`... N`) and one on the South/bottom side (`... S`).

### 3.2 North / South Facing Road (`N` or `S`)
* **Target Edges:** Identify the two **horizontal-running edges** (primarily East–West / horizontal span, i.e., North edge and South edge).
* **Midpoints:** Compute the center point (midpoint) of the first horizontal edge and the center point (midpoint) of the second horizontal edge.
* **Cut Line:** Draw a straight segment connecting those two edge center points (a vertical-ish bisector running across the plot from the midpoint of one horizontal edge to the midpoint of the opposite horizontal edge).
* **Result:** Divides the parent plot into two child polygons—one on the West/left side (`... W`) and one on the East/right side (`... E`).

*(Note: If a plot polygon has more than 4 vertices—such as a chamfered or elbow plot—group or select the opposite boundary edges by dominant orientation—horizontal vs. vertical—before taking midpoints so the dividing line connects opposite sides cleanly without self-intersection.)*

---

## 4. Updating `plots.geojson` & Child Attributes
1. **Replace Parent Feature:** Remove the single unsplit parent feature (`139`) and insert the two newly constructed child polygon features (`139 N` and `139 S`, or matching `plot_no` labels) in `EPSG:4326` coordinates (6-decimal precision).
2. **Recompute Derived Properties for Each Child:**
   * Update `plot_no` to the exact child identifier (`"139 N"`, `"139 S"`).
   * Recompute `sqft` for each split half (from half-width/half-depth or measured polygon area in sq.ft).
   * Recompute interior centroid coordinates `cx` (longitude) and `cy` (latitude) for each child polygon so map labels, selection, and GPS navigation point to each individual sub-plot.
   * Update `n`, `s`, `e`, `w` dimensions where applicable and keep all unsplit features in `plots.geojson` unchanged.