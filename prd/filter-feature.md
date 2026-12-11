# Filter Feature Specification (`filter-feature.md`)

## 1. Overview
The **Filter Feature** provides a slide-over filter sidebar and a removable active-filter pill bar directly beneath the search input on the Agent Home Screen (`{domain}.com/team`). It filters plot polygons, map styling/badges, and the `Active Plots` list based on plot area (`sqft`), live Google Sheet inventory status (`Available`, `Booked`, `Registered`), compass facing (`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`), and plot type (`Plantation` vs. `Non-Plantation`).

---

## 2. Plot Type Classification (`Plantation` vs. `Non-Plantation`)

### 2.1 Classification JSON (`p` Array)
Plot type is determined by checking whether a feature's normalized `plot_no` (`String(plot_no).trim().toUpperCase()`) exists in the `p` array. Plots in `p` are **Plantation**; all other plots are **Non-Plantation**.

```json
{
  "p": [
    "518", "519", "520", "521", "522", "523", "524", "525", "526", "527", "528", "529", "530", "531", "532", "533", "534", "535",
    "552", "553", "554", "555", "556", "557", "558",
    "579", "580", "581", "582", "583", "584", "585", "586", "587", "588", "589", "590", "591", "592",
    "605", "606", "607", "608", "609", "610", "611", "612", "613", "614", "615", "616", "617", "618",
    "619", "620", "621", "622", "623", "624", "625", "626", "627", "628", "629", "630", "631", "632",
    "633", "634", "635", "636", "637", "638", "639", "640", "641", "642", "643", "644", "645", "646",
    "709", "710", "711", "712", "713", "714", "715", "716", "717", "718", "719", "720", "721", "722", "723", "724", "725", "726", "727", "728",
    "729", "730", "731", "732", "733", "734", "735", "736", "737", "738", "739", "740", "SHOP 2",
    "741", "742", "743", "744", "745", "746", "747", "748", "749", "750", "751", "752", "753",
    "754", "755", "756", "757", "758", "759", "760", "761", "762", "763", "764", "765", "766",
    "767", "768", "769", "770", "771", "772", "773", "774", "775", "776", "777", "778", "779", "780", "781", "782",
    "783", "784", "785", "786", "787", "788", "789", "790", "791", "792", "793", "794", "795", "796", "797", "798", "799", "800", "801", "802",
    "803", "804", "805", "806", "807", "808", "809", "810", "811", "812", "813", "814", "815", "816", "817", "818", "819", "820", "821", "822",
    "823", "824", "825", "826", "827", "828", "829", "830", "831", "832"
  ]
}
```[cite: 15]

### 2.2 Base Map Styling & Non-Visual Filter Behavior
* **Default Map Styling:** On the map, plots present in `p` are rendered with green styling so plantation plots are visually recognizable on the layout.
* **No Separate Visual Effect on Filter Selection:** Selecting `Plantation` or `Non-Plantation` in the Filter Sidebar does **not** alter polygon fill colors or add map tags on its own. Instead, it acts purely as a data filter combined with `sqft`, `status`, and `facing` (for example, `1200 sq.ft` range + `Non-Plantation`).

---

## 3. Filter Sidebar Controls
Clicking the **Filter** button in the top header opens a slide-over sidebar with an **Apply** button (plus an optional **Reset** option) and four filter sections:

1. **Sq.ft Range Bar**
   * Range slider (min/max handles) and/or numeric inputs bound to each plot's `sqft` property.
   * Only plots whose `sqft` falls within the selected `[minSqft, maxSqft]` range match this criterion.

2. **Status (`Available`, `Booked`, `Registered`)**
   * Multi-select pills for `Available`, `Booked`, and `Registered`, each associated with its own distinct status color.
   * **Combination & Dimming Behavior:**
     * If `Available` alone is selected, `Available` plots appear in the `Available` color while all other plots (`Booked`, `Registered`, etc.) are dimmed.
     * If two or more statuses are selected (e.g., `Available` + `Booked`), each selected status renders in its own distinct color while unselected statuses are dimmed.
     * This rule applies across every possible subset/combination of the status pills.

3. **Facing (`N`, `NE`, `E`, `SE`, `S`, `SW`, `W`, `NW`)**
   * Multi-select pills covering all eight directions.
   * **Multi-Direction Tag Rule:** When **more than two (`> 2`)** facing directions are selected simultaneously, render a direction tag/label on top of matching plots on the map displaying that plot's facing direction.

4. **Type (`Plantation` or `Non-Plantation`)**
   * Selector/pills for `Plantation` (plot `plot_no` is in `p`) and `Non-Plantation` (plot `plot_no` is not in `p`).
   * Combines via logical AND with active `sqft` range, `status`, and `facing` filters without adding visual styling changes of its own.

---

## 4. Applying & Removing Filters (Active Filter Pills)
* **Apply Action:** Clicking **Apply** commits the sidebar selections, closes/updates the filter state, updates map colors/dimming/direction tags, and refreshes the `Active Plots` list.
* **Pills Under Search Bar:** Every active filter renders as a pill directly below the `Plot No` search input, each equipped with a close/remove `×` icon.
* **Individual Removal (`×`):** Clicking `×` on a pill removes that specific filter (or clears that filter group), immediately re-applies the remaining active filters, and updates the map and list.