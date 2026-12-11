# Product Requirements Document (PRD)
**Project:** Park Town — Interactive 2D Real-Time Plot Map & Site Navigation App  
**Status:** Draft v1.0 (Scope Locked through Screen 1: Agent Home Screen)  

---

## 1. Product Overview & Objective
Build a mobile-first, interactive 2D real-time web application for **Park Town**, a plotted real estate layout. The app merges pre-digitized WGS 84 (`EPSG:4326`) spatial data with live inventory data from Google Sheets to enable real-time plot discovery, customer sharing, and on-site GPS pedestrian navigation.

### User Roles
1. **Agent (`{domain}.com/team`):** Field sales agents and team members conducting site visits, checking live availability, navigating clients to specific plots on-site, and sharing plot snapshot cards via WhatsApp.
2. **Client (`{domain}.com` — *next phase*):** Prospective buyers viewing shared layouts or plot links with curated public attributes.

---

## 2. Existing Assets & Spatial Data Schema
The implementation builds directly upon the existing Leaflet prototype (`preview.html`) and two `EPSG:4326` GeoJSON datasets:

### 2.1 `plots.geojson` (~905 polygons)
Each feature represents an individual plot, shop, or layout amenity with the following properties:
| Property | Type | Description |
| :--- | :--- | :--- |
| `plot_no` | `string` (max 15) | Unique plot or unit identifier (e.g., `"839"`, `"936"`, `"SHOP 2"`, `"Commercial 1"`, `"Primary School 1"`, `"Health"`). |
| `n`, `s`, `e`, `w` | `number` | North, South, East, and West boundary dimensions in feet (`0` or `null` for non-rectangular amenities). |
| `sqft` | `number` | Calculated plot area in sq.ft. |
| `cx`, `cy` | `number` | Precomputed interior label/navigation coordinates (`cx` = WGS 84 longitude, `cy` = WGS 84 latitude). |

### 2.2 `roads.geojson`
Polygon geometries representing the internal and perimeter road corridors (`23'`, `30'`, `40'`, `60'` roads) rendered beneath `plots.geojson` for layout context.

---

## 3. Data Architecture & Google Sheets Integration
### 3.1 Single Source of Truth
* **Static Geometry:** Served from `plots.geojson` and `roads.geojson`.
* **Live Business State:** Fetched from a connected **Google Sheet** and joined client-side to GeoJSON features using normalized `plot_no` (`String(plot_no).trim().toUpperCase()`).

### 3.2 Expected Google Sheet Schema
| Column | Type | Notes |
| :--- | :--- | :--- |
| `plot_no` | `string` | Primary join key matching `plots.geojson`. |
| `status` | `enum` | `Available`, `Blocked/Hold`, `Sold`, `Booked`, `Amenity` (default fallback if missing: `Available`). |
| `facing` | `string` | `North`, `South`, `East`, `West`, or `Corner`. |
| `road_width` | `string` | Abutting road width (e.g., `23'`, `30'`, `40'`, `60'`). |
| `price_per_sqft` | `number` | Rate per sq.ft (optional / agent-visible). |
| `total_price` | `number` | Total plot value (optional / agent-visible). |
| `remarks` | `string` | Agent notes / hold details. |

### 3.3 Sync & Offline Resilience
* **Read Pipeline:** Fetch via Google Sheets published CSV or GViz JSON endpoint on load, with a manual refresh trigger and background polling (every 45–60s).
* **Caching:** Persist the latest successful sheet payload in `localStorage` so on-site agents retain inventory data during spotty mobile connectivity.
* **Color Coding:** Dynamically style plot polygons on the map by `status` (e.g., Green = Available, Amber = Hold/Blocked, Red = Sold, Muted Slate/Purple = Shops & Amenities).

---

## 4. Screen 1: Agent Home Screen (`{domain}.com/team`)
Designed as a mobile-first, full-viewport map workspace with a top utility header, floating map actions, and a bottom sheet listing active plots.

### 4.1 Top Header & Search Bar
1. **Layout Selector (`Parktown`):** Top-left brand/project pill or dropdown switcher.
2. **Filter Button:** Funnel/grid icon next to the layout selector; opens a filter drawer/popover to filter plots by `status`, `facing`, `sqft` range, and `road_width`.
3. **Share to Client Button:** Top-right share icon; generates/copies or shares a clean client-facing link (`{domain}.com/...`) with current filters or view state.
4. **Profile (Agent) Icon:** Far top-right profile button; opens agent profile/session details and manual sheet sync status.
5. **Plot No Search Bar:** Full-width input positioned directly beneath the top bar; typing and submitting a `plot_no` (with autocomplete suggestions) selects, highlights, and zooms to that plot on the map.

### 4.2 Interactive 2D Map Canvas & Floating Controls
* **Base Rendering:** Renders `roads.geojson` + color-coded `plots.geojson` + zoom-adaptive `plot_no` labels (`zoom >= 17`), with an optional toggleable Satellite imagery overlay.
* **Live GPS Blue Dot:** Uses `navigator.geolocation.watchPosition({ enableHighAccuracy: true })` to display the agent's real-time position and accuracy radius on-site.
* **Bottom-Right Floating Action Stack (Vertical):**
  1. **Navigate to** *(contextual — visible when a plot is selected)*: Draws a live dashed bearing line from the agent's current GPS position to the selected plot's `(cx, cy)` target, displaying real-time distance (in feet and meters) and direction as the agent walks.
  2. **Share** *(contextual — visible when a plot is selected)*: Generates a **WhatsApp Plot Snapshot Card** (rendered image snapshot of the highlighted plot + formatted text with `Plot No`, `Sqft`, `Facing`, `Dimensions`, `Status`, and deep link) and triggers WhatsApp share (`navigator.share` / `wa.me`).
  3. **Locate Me (Crosshair Button):** Always visible at the bottom-right above the bottom sheet; centers/follows the map on the agent's live GPS coordinates.

### 4.3 Bottom Sheet — `Active Plots`
* **Header Bar:**
  * Left: Title **`Active Plots`** (with live count badge).
  * Right: **`Sort - Distance`** toggle/pill — sorts the visible/filtered plots by Haversine distance from the agent's live GPS location (`cy, cx`) ascending (falls back to `plot_no` order if GPS permission is not granted).
* **Always-Expanded Plot Cards (No Collapse / No Dismiss `X` Button):**
  * Each card in the scrollable list is **always expanded** by default to display its concise attributes without requiring an extra tap or having a close (`X`) button:
    * **Plot No** (e.g., `839`, `936`)
    * **Sqft** (e.g., `2,400 sq.ft`)
    * **Facing** (e.g., `North` / `East`)
    * **Status** badge (e.g., `Available`, `Hold`)
    * *(Optional live distance tag when GPS is active, e.g., `45m away`)*
* **Card Selection Interaction:**
  * Tapping any plot card:
    1. Marks that card as active/selected.
    2. Smoothly pans/zooms the map above to center and highlight that plot polygon.
    3. Reveals the contextual **Navigate to** and **Share** floating buttons directly above the **Locate Me** crosshair button on the map.
  * Tapping a plot polygon directly on the map performs the same selection, highlighting its card in the list and activating the floating **Navigate to** and **Share** controls.

---

## 5. Upcoming Screens (To Be Added)
* **Screen 2:** Filter Modal & Agent Profile Drawer
* **Screen 3:** WhatsApp Plot Snapshot Card Generator Specs
* **Screen 4:** Client View (`{domain}.com`)