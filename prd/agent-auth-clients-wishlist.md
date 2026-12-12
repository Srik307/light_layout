# Agent Auth, Clients & Wishlist Feature Specification (`clients-wishlist-auth.md`)

## 1. Overview & Role Separation
This specification defines:
1. **Agent Authentication:** Preset credential login (`username` + `password`) stored in the database, isolating each agent's clients, shared links, and wishlists strictly to that agent (`agent_id` row-level isolation—zero cross-agent visibility).
2. **Client Management (`Your Clients` & `Client Details`):** Agent-scoped client creation with duplicate internal-name checks, separate client-facing display name, auto-generated non-editable project-phase share links (with `Disable Link` toggle), and client wishlist review.
3. **Client Shared Map & Wishlist System:** Project-phase-locked map view for clients with real-time plot liking/unliking, heart markers on wishlisted plots, a top-bar **Wishlist** priority filter toggle, and a minimal profile drawer showing the client's display name and `"Shared by {Agent Name}"`.

---

## 2. Database Schema (Supabase / PostgreSQL)

### 2.1 `agents` (Preset Agent Accounts)
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `uuid` | Primary Key (`gen_random_uuid()`) |
| `name` | `text` | Not Null — Agent's display name (e.g., `"Kevin"`) |
| `username` | `text` | Unique, Not Null — Preset login username |
| `password_hash` | `text` | Not Null — Hashed preset password (verified via auth RPC/edge function) |
| `is_active` | `boolean` | Default `true` |
| `created_at` | `timestamptz` | Default `now()` |

### 2.2 `clients` (Strictly Scoped to `agent_id`)
* **Privacy Rule:** No mobile number field is stored or required. Only `internal_name` and `display_name` are collected.
* **Isolation Rule:** All queries/RLS policies filter strictly by `agent_id = current_agent_id`.

| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `uuid` | Primary Key (`gen_random_uuid()`) |
| `agent_id` | `uuid` | Not Null, FK -> `agents.id` (`ON DELETE CASCADE`) |
| `project_phase` | `text` | Not Null — Locked to the active project phase when created (e.g., `"ParkTown_phase_2"`) |
| `internal_name` | `text` | Not Null — Agent's internal identifier (e.g., `"John-Kodambakkam"`); Unique per `(agent_id, lower(internal_name))` |
| `display_name` | `text` | Not Null — Name visible to the client on their shared map profile (e.g., `"John"`) |
| `encrypted_token` | `text` | Unique, Not Null — Encrypted/signed URL-safe token encoding `client.id` + `project_phase` |
| `share_url` | `text` | Not Null — Pre-generated full share URL containing readable project/phase slug + `encrypted_token` |
| `is_link_active` | `boolean` | Default `true` — Toggled via **Disable Link** on Client Details |
| `created_at` | `timestamptz` | Default `now()` |
| `updated_at` | `timestamptz` | Default `now()` |

### 2.3 `client_wishlists` (Liked Plots per Client)
| Column | Type | Constraints / Notes |
| :--- | :--- | :--- |
| `id` | `uuid` | Primary Key (`gen_random_uuid()`) |
| `client_id` | `uuid` | Not Null, FK -> `clients.id` (`ON DELETE CASCADE`) |
| `project_phase` | `text` | Not Null (e.g., `"ParkTown_phase_2"`) |
| `plot_no` | `text` | Not Null — Normalized uppercase plot ID (`"839"`, `"834 E"`); Unique composite `(client_id, project_phase, plot_no)` |
| `added_by` | `text` | `'client' | 'agent'` (default `'client'`) |
| `created_at` | `timestamptz` | Default `now()` |

---

## 3. Agent Authentication (`{domain}.com/team`)
* **Login Gate:** Accessing `{domain}.com/team` checks for a valid agent session token. If unauthenticated, render the **Agent Login Screen** with `Username` and `Password` inputs.
* **Session State:** On valid login against preset `agents` records, store the authenticated session (`agent.id`, `agent.name`, `agent.username`) and load only data belonging to `agent.id`.
* **Profile Drawer (`Homepage - Agent`):**
  * Top displays the logged-in agent's `name`.
  * Menu items: **Clients**, **Sheets**, **Account** (with Logout action).

---

## 4. Screen: `Your Clients` (Agent Sidebar -> `Clients`)

### 4.1 Header & Live On-Type Search
* **Header:** Back arrow (`←` to Agent Home Screen), Title **`Your Clients`**, and **`Add`** button on the top-right.
* **Search Input:** Placeholder `"Search client name..."`.
  * Performs immediate **on-type client-side/indexed filtering** against the logged-in agent's clients (matching both `internal_name` and `display_name`).
  * Renders matching client cards in a scrollable list below; tapping any client card opens **Client Details**.

### 4.2 `Add Client` Modal
* **Scope:** Binds automatically to the logged-in `agent_id` and the currently active `project_phase` selected on the Agent Home Screen.
* **Mandatory Fields:**
  1. **Client Name (Internal Reference):** e.g., `"John"` or `"John-Kodambakkam"`.
  2. **Name Visible on Client Map (Mandatory):** e.g., `"John"` — shown to the client inside their shared map profile sidebar so they never see the agent's internal disambiguated tag (`"John-Kodambakkam"`).
* **Duplicate Name Check on Save:**
  * When the agent clicks **Save**, check if `internal_name` (case-insensitive) already exists under this `agent_id`.
  * If a match exists, block submission and show an inline validation prompt (e.g., *"A client named 'John' already exists. Use a unique reference like 'John-Kodambakkam'."*) so the agent can adjust `internal_name` while keeping `display_name` as `"John"`.
* **Auto-Generated Share Link:**
  * On successful creation, generate an encrypted customer identifier (`encrypted_token`) and construct a human-readable URL clearly showing the project and phase (e.g., `{domain}/p/parktown-phase-2?c={encrypted_token}`).
  * Save and display the generated link immediately on the Client Details screen.

---

## 5. Screen: `Client Details` & Agent Wishlist View

### 5.1 Editable Client Card & Link Controls
* **Header:** Back arrow (`←` to `Your Clients`) + **`Client Details`**.
* **Editable Fields:**
  * **Client Name (`internal_name`):** Editable (retains duplicate check on save).
  * **Name Visible on Client Map (`display_name`):** Mandatory, editable.
* **Link Shared Box (Read-Only):**
  * Pre-populated with `share_url` (e.g., `https://{domain}/p/parktown-phase-2?c=...`).
  * Strictly read-only: cannot be manually edited, removed, or replaced by another URL; includes a one-tap **Copy Link** / **Share on WhatsApp** helper button.
* **Disable Link Control:**
  * Button/toggle labeled **`Disable Link`** (switches to **`Enable Link`** when inactive).
  * Sets `clients.is_link_active = false`. When disabled, opening that URL shows a friendly *"This shared map link is no longer active"* notice instead of loading the map.

### 5.2 Wishlisted Plots Section & `Show in map` Flow
* **Wishlist List:** Below the link controls, display **`Wishlist Plots`** listing every plot liked by this client (using the same always-expanded plot card format: `Plot No`, `Sqft`, `Facing`, `Status`), each featuring a **`Show in map`** button.
* **Tapping `Show in map` on a Wishlist Card:**
  * Transitions to the Agent Map view scoped to this client's wishlist inspection mode:
    * **Header:** Shows back navigation arrow (`←` returning to `Client Details`) and title **`{Client Internal Name}'s Wishlist`** (e.g., `"John-Kodambakkam's Wishlist"`).
    * **Hidden Controls:** Hide the project-phase switcher dropdown and top Share button. Keep all other Agent Home Screen features (Search, Filter sidebar, `Active Plots` list, `Locate Me`, and `Navigate to`).
    * **Map Visuals (No Dimming):** Do **not** dim non-wishlisted plots. Render a small **heart icon badge** on top of all plots in this client's wishlist, and pan/zoom to **focus/highlight** the specific plot whose `Show in map` button was clicked.
* **Agent Removal of a Wishlisted Plot (Confirmation Required):**
  * Inside the plot card while viewing a client's wishlist, the active heart/like button allows the agent to remove that plot from the client's wishlist.
  * Clicking the active heart button on the **Agent side** must open a confirmation dialog: **"You are removing this plot from the wishlist of this client"** with **Cancel** and **Remove** actions before deleting from `client_wishlists`.

---

## 6. Screen: Client Shared Map (`{domain}/p/{project-phase-slug}?c={encrypted_token}`)

### 6.1 Link Validation & Phase Locking
* On load, decrypt/verify `encrypted_token` and fetch the client record + `agent.name`.
* If invalid or `is_link_active === false`, block map access and display an inactive-link message.
* Lock the map strictly to `client.project_phase` (`plots.geojson` + `roads.geojson` + live sheet inventory for that phase).

### 6.2 Client Map UI Differences vs. Agent Home Screen
1. **Top Header:**
   * **Project-Phase Dropdown:** Disabled / locked to the shared project phase label (non-switchable).
   * **Top-Right Wishlist Toggle Button (Replaces Agent Share Button):** The Share button is removed and replaced with a **Wishlist** toggle button (showing a heart icon + wishlist count badge).
   * **Profile Icon:** Opening the right-hand profile drawer displays **only**:
     * The client's `display_name` (e.g., `"John"` — **never** `internal_name`)
     * Subtitle: **`Shared by {Agent Name}`** (e.g., `"Shared by Kevin"`)
     * **No** menu items below (`Clients`, `Sheets`, `Account` are completely omitted).
2. **Plot Cards & Instant Like / Unlike:**
   * Every plot card in the bottom `Active Plots` list includes a **Heart (Like) button**.
   * **Client Single-Click Toggle (No Confirmation Dialog):** Clicking the heart button immediately adds/removes the plot in `client_wishlists` (`added_by = 'client'`) with zero confirmation popup, and immediately shows/hides a **small heart badge** on that plot polygon on the map.

### 6.3 Client Top-Bar `Wishlist` Toggle & Filter Priority Rule
* **Default State (`Wishlist` Toggle OFF):**
  * All plots render normally according to standard base/status styling, with a **small heart icon** overlaid on any plot currently in the client's wishlist.
* **Active State (`Wishlist` Toggle ON):**
  * Wishlisted plots render **lit / full brightness**, and **all non-wishlisted plots are dimmed**.
  * **Priority Over Standard Filters:** The Wishlist toggle acts as the top-priority scope gate:
    * Example: If the client has **10 plots** in their wishlist and toggles **Wishlist ON**, and also applies filters (e.g., `1200 sq.ft` or `North` facing), **filtering runs strictly within those 10 wishlisted plots only**.
    * Non-wishlisted plots **remain dimmed** regardless of whether they match the `sqft`/`facing`/`status` filter criteria, preventing any visual or state conflict between the Wishlist toggle and the Filter sidebar.
  * Toggling **Wishlist OFF** restores normal map visibility (retaining any active sidebar filter pills across the full phase map).