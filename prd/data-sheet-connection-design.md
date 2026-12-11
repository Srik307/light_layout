# Data Sheets Feature Specification (`data-sheets-feature.md`)

## 1. Overview & Navigation Flow
The **Data Sheets** feature enables agents to connect, manage, and sync multiple Google Sheets per project phase directly into the live 2D map and database.

### 1.1 Entry Navigation
1. **Agent Profile Drawer:** Tapping the **Profile (Agent)** icon in the top-right header of the Agent Home Screen (`{domain}.com/team`) opens the Agent Slide-Over Drawer displaying:
   * **Agent Name / Avatar** at the top
   * **Clients**
   * **Sheets** *(navigates to the Data Sheets screen)*
   * **Accounts**
2. **Project-Phase Context (No Nested Phase Layer):**
   * The active project phase (e.g., `ParkTown_phase_1`, `ParkTown_phase_2`) is already selected by the agent via the top-left dropdown on the Agent Home Screen.
   * Therefore, the **Data Sheets** screen does **not** render an extra "Phases" grouping/modal layer—it directly displays and manages the connected Google Sheets belonging to the currently active project phase.

---

## 2. Data Sheets Screen UI (`Data Sheets`)

### 2.1 Header Bar
* **Left:** Back arrow (`←`) returning to the Agent Home Screen + Screen Title **`Data Sheets`** (with active project-phase badge/subtitle, e.g., `ParkTown_phase_2`).
* **Right / Section Header:** **`Sheet (+)`** action button to add a new Google Sheet connection to the active project phase (since a single phase can span 2 or more Google Sheets, e.g., split by plot number ranges).

### 2.2 Connected Sheet Cards (e.g., `Sheet 1`, `Sheet 2`, ...)
Each connected sheet for the active project phase is rendered as a card with:
* **Card Header:** Sheet label/title (e.g., `Sheet 1`, `Sheet 2`) + sync status badge (`Synced`, `Syncing`, or `Error`), last synced timestamp (plus sheet's `AS ON` metadata), manual **Sync Now** trigger, and **Edit / Delete** action.
* **Plot Range Inputs (`Start` & `End`):**
  * Two side-by-side numeric/string inputs defining the plot number range covered by that sheet (e.g., `Start: 001` | `End: 365`, or `Start: 833` | `End: 1400`).
  * Used for validation, conflict detection across multiple sheets in the same phase, and scoping plot updates.
* **Sheet Link Input (`G-link`):**
  * Input field accepting a standard Google Sheets URL (`https://docs.google.com/spreadsheets/d/{SHEET_ID}/edit...`) or published CSV/GViz URL.
  * Automatically extracts the `spreadsheetId` (and optional `gid` tab ID) on save.

---

## 3. Google Sheet Table Pattern & Extraction Logic

### 3.1 Standard Sheet Layout Structure
All connected Google Sheets follow a uniform 4-column (`A`–`D`) header-banner + tabular layout:

| Row(s) | Column A | Column B | Column C | Column D | Purpose |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Row 1** | *(blank)* | `PARK TOWN - 2 @ VENGAL` | *(merged)* | *(merged)* | Project / Phase Banner Title |
| **Row 2** | *(blank)* | `VACANT LIST` | *(merged)* | *(merged)* | Sheet Subtitle |
| **Row 3** | `AS ON` | `11/12/2026` *(Date)* | *(merged)* | `9:51 PM` *(Time)* | Sheet Snapshot Timestamp |
| **Row 4** | *(blank)* | `TOTAL VACANT PLOTS` | *(merged)* | `40` *(Count)* | Summary Metric |
| **Row 5** | `PLOT NO` | `SQ.FT` | `FACING` | `STATUS` | **Table Column Headers** |
| **Row 6+** | `833`, `834 E`, `834 W`, `835`, `836`... | `1800`, `1200`, `2400`... | `SE`, `S`... | `REGISTERED`, `BOOKED`, or *(blank)* | **Plot Data Rows** |

### 3.2 Exact Parsing & Normalization Rules
When fetching a connected Google Sheet (via GViz JSON `https://docs.google.com/spreadsheets/d/{ID}/gviz/tq?tqx=out:json` or CSV export `.../export?format=csv`), apply the following deterministic parser:

1. **Metadata Extraction (Rows 1–4):**
   * Extract `as_on_date` from Row 3, Col B (e.g., `"11/12/2026"`) and `as_on_time` from Row 3, Col D (e.g., `"9:51 PM"`).
   * Extract `reported_vacant_count` from Row 4, Col D (e.g., `40`).
2. **Dynamic Header Row Detection:**
   * Scan rows (typically Row 5, index `4`) until finding the header row where normalized Col A == `"PLOT NO"` and Col D == `"STATUS"`. Begin reading data rows immediately on the next row (`headerRowIndex + 1`).
3. **Row-by-Row Field Mapping & Normalization:**
   * **`plot_no` (Col A):** Trim whitespace and uppercase (`String(colA).trim().toUpperCase()`).
     * *Important:* Support alphanumeric/directional split plot IDs present in the sheet (e.g., `"833"`, `"834 E"`, `"834 W"`, `"SHOP 2"`). Skip rows where `plot_no` is empty or non-plot footer text.
   * **`sqft` (Col B):** Parse numeric value (`Number(String(colB).replace(/[^0-9.]/g, ""))`). If empty/invalid in the sheet, retain the `sqft` from `plots.geojson`.
   * **`facing` (Col C):** Trim and uppercase (`String(colC).trim().toUpperCase()`, e.g., `"N"`, `"NE"`, `"E"`, `"SE"`, `"S"`, `"SW"`, `"W"`, `"NW"`).
   * **`status` (Col D — Crucial Blank Rule):**
     * If Col D is **empty / blank / whitespace**, map status to **`"Available"`** (in this sheet pattern, blank status cells represent vacant/available plots—e.g., rows `836`, `837`).
     * Normalize non-empty values case-insensitively:
       * `"REGISTERED"` -> `"Registered"`
       * `"BOOKED"` -> `"Booked"`
       * `"AVAILABLE"` or `""` -> `"Available"`
4. **Range Filtering & Multi-Sheet Merging:**
   * If `start_plot` and `end_plot` are configured on the sheet card, validate/scope numeric base plot numbers (`parseInt(plot_no, 10)`) against `[start_plot, end_plot]`.
   * Merge records across all connected sheets (`Sheet 1`, `Sheet 2`, ...) for the active `project_phase`. If duplicate `plot_no` entries exist across sheets, the later sheet or most recent `as_on` timestamp takes precedence and logs a non-blocking warning in the sheet card.

---

## 4. Database Schema & Sync Architecture

### 4.1 Database Tables (Supabase / PostgreSQL)

#### `project_sheets` (Stores connected sheet configurations per phase)
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `uuid` | Primary Key (`gen_random_uuid()`) |
| `project_phase` | `text` | Indexed; matches Home Screen dropdown key (e.g., `"ParkTown_phase_1"`, `"ParkTown_phase_2"`) |
| `sheet_label` | `text` | Display name (e.g., `"Sheet 1"`, `"Sheet 2"`) |
| `start_plot` | `text` | Start plot identifier (e.g., `"001"`, `"833"`) |
| `end_plot` | `text` | End plot identifier (e.g., `"365"`, `"1400"`) |
| `sheet_url` | `text` | Full Google Sheet URL entered by agent |
| `spreadsheet_id` | `text` | Extracted Google Sheet ID |
| `gid` | `text` | Optional tab `gid` (default `"0"`) |
| `as_on_label` | `text` | Last parsed `"AS ON"` date + time from Row 3 |
| `last_synced_at` | `timestamptz` | Timestamp of last successful sync |
| `sync_status` | `text` | `'synced' | 'syncing' | 'error'` |
| `error_message` | `text` | Nullable error detail if fetch/parse failed |
| `created_by` | `uuid` | Reference to agent user ID |
| `created_at` | `timestamptz` | Default `now()` |

#### `plot_inventory` (Stores normalized live plot states joined with `plots.geojson`)
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `uuid` | Primary Key (`gen_random_uuid()`) |
| `project_phase` | `text` | Not Null (e.g., `"ParkTown_phase_2"`) |
| `plot_no` | `text` | Normalized uppercase join key (`"833"`, `"834 E"`); Unique composite `(project_phase, plot_no)` |
| `sqft` | `numeric` | Parsed area from Col B (or fallback from GeoJSON) |
| `facing` | `text` | Normalized direction (`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`) |
| `status` | `text` | `'Available' | 'Booked' | 'Registered'` (blank Col D stored as `'Available'`) |
| `source_sheet_id` | `uuid` | Foreign Key -> `project_sheets.id` (`ON DELETE CASCADE`) |
| `updated_at` | `timestamptz` | Default `now()` |

### 4.2 End-to-End Sync & Real-Time Update Flow
1. **Adding / Updating a Sheet:**
   * Agent clicks **`Sheet (+)`**, enters `Start` plot, `End` plot, and pastes the `G-link`, then saves.
   * App writes/updates the row in `project_sheets` and immediately triggers a sync.
2. **Sync Execution:**
   * Fetch sheet rows from Google Sheets (using extracted `spreadsheet_id` and `gid`), run the Row 5+ parser (Section 3.2), and upsert parsed rows into `plot_inventory` keyed on `(project_phase, plot_no)`.
   * Update `project_sheets` with `last_synced_at`, `as_on_label`, and `sync_status = 'synced'`.
3. **Real-Time Map & UI Propagation:**
   * Subscribe to `plot_inventory` changes (via Supabase Realtime channel filtered by `project_phase` + periodic background sync / manual refresh).
   * Whenever `plot_inventory` updates, immediately re-join with `plots.geojson` in memory so map polygon colors (`Available`, `Booked`, `Registered`), `Active Plots` cards, and active filters update in real time without a page reload.
   * Cache the latest `plot_inventory` snapshot per `project_phase` in `localStorage` for offline resilience during on-site visits.