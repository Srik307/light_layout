# Navigation & Location Feature Specification (`navigation-feature.md`)

## 1. Overview & Permission Policy
The **Navigation Feature** provides on-site GPS awareness, shortest-roadway routing across the layout's road network (`roads.geojson`), real-time movement tracking, and turn-by-turn style navigation UI for the active project phase.

### 1.1 Lazy / Action-Triggered Location Access (No On-Load Prompt)
* **Strict Rule:** The application must **never** request geolocation permission (`navigator.geolocation.getCurrentPosition` or `watchPosition`) on initial page load or phase switch.
* **Authorized Triggers Only:** Location permission is requested **only** when the user explicitly triggers one of these three actions:
  1. Clicking the **Locate Me** crosshair button
  2. Clicking **Sort - Distance** in the `Active Plots` list
  3. Clicking **Navigate to** on a selected plot
* If permission is already granted from an earlier triggered action within the session, reuse/start tracking cleanly on that action without re-prompting unnecessarily. If denied or unavailable, display a clear, non-blocking message explaining how to enable location access in browser/device settings.

---

## 2. Site Boundary Check & `Locate Me` Behavior
When the user clicks the **Locate Me** crosshair button and obtains their current GPS position `(lat, lng)`:

### 2.1 Out-of-Bounds Dialog (`> 1 km` from Outermost Corners)
* Compute the layout's outer bounding box / outermost corners across the active phase's `plots.geojson` and `roads.geojson` (and measure distance from `(lat, lng)` to the layout bounds / nearest outer corner).
* If the user's location is **more than 1 km (`> 1000 m`)** outside the outermost corners of the layout boundaries:
  * Do **not** switch into active on-site navigation mode.
  * Display a modal/dialog with the message: **"Locate me can be used only inside the site location"** (with a dismiss/OK button, plus an optional external Google Maps directions link to the site if desired).

### 2.2 Inside-Site Flow -> Navigation UI
* If the user is within the site / within the `1 km` outer threshold:
  * Compute the **shortest roadway** path from the user's current position along the layout's road network (`roads.geojson`) to the target destination (the selected plot's `(cx, cy)` / nearest road access point when navigating to a plot, or nearest road/layout reference when using Locate Me).
  * Transition the screen UI into the **Navigation UI** (inspired by turn-by-turn navigation layouts).

---

## 3. Navigation UI & Facing Projection

### 3.1 Turn-by-Turn Style Navigation Screen Layout
When active, the Navigation UI presents:
* **Top Turn Banner:** Prominent directional maneuver card showing the next turn/direction arrow, upcoming road/way indicator (from `roads.geojson` / layout roads), distance to maneuver, and a secondary **"Then"** next-step indicator pill below it.
* **Route Highlight on Map:** Bold highlighted route polyline along the shortest roadway connecting the user's current position to the destination plot/point, layered cleanly above `roads.geojson` and `plots.geojson`.
* **Bottom Summary & Controls Card:**
  * Remaining distance (e.g., in meters / feet) and estimated walking/driving time or step summary.
  * **Re-center** button (locks camera back onto the user marker and resets map rotation/zoom if the user panned away manually).
  * **Exit Navigation** button to return cleanly to the standard Agent Home Screen (`{domain}.com/team`).

### 3.2 User Arrow & Facing Projection Cone
* Render the user's live position marker as a **directional arrow / chevron** (not a static plain dot).
* **Facing Projection:** Project a directional **facing cone / beam** extending forward from the user arrow along the user's heading so the agent can immediately tell which direction they are facing/looking on-site.
* **Heading Source:**
  * Use device compass / orientation heading (`deviceorientation` / `webkitCompassHeading` or `GeolocationCoordinates.heading` when moving).
  * When stationary or if compass heading is unavailable/noisy, derive or fall back smoothly to movement bearing between consecutive GPS samples and keep the arrow visible without jitter.

---

## 4. Shortest Roadway Routing & Real-Time Movement Tracking

### 4.1 Road Graph Construction from `roads.geojson`
* Build an in-memory navigable road graph from `roads.geojson` (extracting road centerline/skeleton segments or polygon connectivity/midlines across road corridors, snapping start and target plot `(cx, cy)` points to the nearest point on the road network).
* Compute shortest paths using **Dijkstra's algorithm** (or A* using Haversine distance in meters as edge weights).
* If a road polygon in `roads.geojson` has a split or disconnected segment due to auto-generation, bridge nearby endpoints/midlines within a small tolerance (e.g., a few meters) so routes across intersecting layout roads (`23'`, `30'`, `40'`, `60'`) stay connected.

### 4.2 Continuous Movement Tracking & Route Progression
* Track live position updates via `navigator.geolocation.watchPosition` with `{ enableHighAccuracy: true, maximumAge: 1000, timeout: 10000 }`.
* Filter out wild GPS jumps (e.g., implausible accuracy radius spikes or sudden teleportation beyond walking/site speed) while updating smoothly as the user walks.
* On each valid location update during active navigation:
  1. Update the user arrow position, accuracy ring, and facing projection cone.
  2. Re-evaluate remaining distance to the target plot and advance/update the active route & top turn banner as the user moves along the shortest roadway.
  3. If camera follow / re-center is active, smoothly pan/update the map view to keep the user and upcoming path clearly visible.
  4. Detect arrival when within arrival radius (e.g., `<= 8–10 m` of target plot `(cx, cy)`) and show an arrived state with an option to finish or pick another plot.
```[cite: 18]