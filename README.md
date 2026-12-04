# Sample Superstore – Sales Performance Dashboard

**English** | [简体中文](README.zh-CN.md)

A single-file, interactive HTML dashboard built from the **Sample - Superstore** Excel workbook. It reproduces the layout and interactions of the Tableau Public viz [Sample Superstore - Sales Performance](https://public.tableau.com/app/profile/pradeepkumar.g/viz/SampleSuperstore-SalesPerformance/viz_) by Pradeep Kumar G. An independent audit proves that every number on the page matches the workbook.

![Dashboard preview](dashboard_preview.png)

Open `dashboard.html` in any browser. It has no external dependencies and works offline.

## What the dashboard shows

| Section | Content |
|---|---|
| Banner | Weekly sales for the current filters |
| Sales by Region | Total, change vs. the previous year, and a monthly sparkline with the min and max month marked |
| Sales by State | US states and Canadian provinces shaded and sized by sales; tiles for the top 4 |
| Sales by Category | Ranked bars with share of total and year-over-year change |
| Sales Trend by Category | Monthly sales per category on one shared scale; each category's peak month highlighted |
| Sales by Sub-Category | Month-by-month dot matrix plus ranked totals |
| Sales by Segment | Grand total and the three segments with share and year-over-year change |
| Top Manufacturers | Top 10 manufacturers by sales |

## Interactions (as in the Tableau viz)

| Tableau feature | Here |
|---|---|
| Year buttons | Click a year to show only that year. Ctrl/⌘-click adds or removes years. Clicking the only selected year again shows all years. |
| Filter actions | Click any region, state, category, sub-category, segment, manufacturer, month or week to filter **every other chart**. The chart you clicked keeps all its marks and dims the unselected ones. Ctrl/⌘-click selects several marks. Click empty space in a chart, press Esc, or use the filter chips to clear. |
| Viz in tooltip | Hover a state to see its top 5 cities, or a manufacturer to see its top 5 products, as small bar charts. |
| Collapsible container | The list button opens **Order Details**: every order line for the current filters, newest first, with customer search, paging and a CSV download (the crosstab download). |
| Download buttons | The image button saves the dashboard as a PNG. The PDF button opens the print dialog, where you can save as PDF. |
| Info icon | Explains the controls and links to the original viz. |

Also:

- **Table view** (in the footer) lists every number on the page as tables, so no value depends on hovering.
- Deep links work, for example `dashboard.html#years=2025,2026&tables=1&orders=1&sel={"state":[{"state":"California"}]}`. The `sel` value is URL-encoded JSON.
- Every % change compares the **latest selected year** with the calendar year before it. It uses every filter except dates, so a selected month or week doesn't turn it into a month-on-month figure. If there is no earlier year in the data, the page shows "no prior year".

### Differences from the Tableau original

- In the original, the % change is fixed to the latest year vs. the year before, whatever years are selected. Here it follows the latest *selected* year.
- Canadian provinces are drawn on the map, because the workbook includes Canadian orders.
- The Twitter and LinkedIn icons (links to the original author's profiles) are left out. The info icon links to the original viz instead.

## Quick start

The workbook is **not** included in this repository. Put your copy at:

```
data/Sample - Superstore.xlsx
```

Then build the dashboard:

```bash
python3 build_dashboard.py
```

This needs only the Python 3 standard library. Options:

```bash
python3 build_dashboard.py --xlsx path/to/workbook.xlsx --out dashboard.html
```

The build validates the data first and refuses to write the dashboard if anything would make a number wrong. It prints a summary like this:

```
rows        10,194  (Canada 200, United States 9,994)
order dates 2023-01-03 .. 2026-12-30
total sales $2,326,534.35
checks      columns, missing values, types, dates, key consistency, exact row export: all passed
```

## Verifying the numbers

`verify.sh` rebuilds the dashboard and audits it end to end:

```bash
# one-time setup
python3 -m venv tools/.venv
tools/.venv/bin/pip install -r tools/requirements.txt
(cd tools/node_env && npm ci)

# rebuild + audit
./verify.sh                              # or: ./verify.sh path/to/workbook.xlsx
```

The audit runs in two steps:

1. `tools/render_check.mjs` loads `dashboard.html` in jsdom and renders it for **130 filter scenarios**:
   - every combination of years;
   - every single region, category, sub-category, segment, state and top manufacturer;
   - month and week selections, multi-selections and combined filters across charts;
   - customer search, paging, a filter combination with no results, and invalid input.

   It triggers every hover handler, records what the page displays, and fails on any script error. It also drives the controls with real click and key events (year buttons, mark clicks, Ctrl-click, clearing, Esc, filter chips, customer search, paging) and checks 19 resulting states.
2. `tools/verify_dashboard.py` re-reads the workbook with pandas. It re-implements the filtering rules independently and recomputes every figure in exact integer arithmetic. For every scenario it compares:
   - the order lines embedded in the page, row by row;
   - the numbers the page calculates;
   - the labels, tables, order-detail rows and CSV the page shows;
   - mark counts and which marks are dimmed.

The audit shares no code with the build script or the page. The current build passes with **762,033 values compared and 0 mismatches**.

As negative controls, a single corrupted sale is caught. So is a deliberately broken page in which each chart is also filtered by its own selection: it fails both the click checks and the numeric audit (2,169 mismatches).

### Checks performed at build time

- The `Orders` sheet has exactly the expected 21 columns. No cell is missing and no cell holds an Excel error value.
- Sales are positive, quantities are positive integers, and discounts are between 0 and 1.
- Dates are whole-day serials, ship date is never before order date, and the year in each Order ID matches its order date.
- Row ID is unique. Each state maps to exactly one region and one country, and each sub-category maps to exactly one category. No label appears with two different capitalisations.
- Sales are exported as whole numbers of 1/100 cent, so every sum the page makes is exact. The build checks that no sale has more than 4 decimal places, and that the exported rows add back to the workbook total.
- Every state or province with sales has a shape on the map.

## Data notes

- **Years.** The workbook covers orders from 2023-01-03 to 2026-12-30.
- **Canada.** The workbook has 200 Canadian order lines ($29.3K). They are included, so the map shows Canadian provinces too.
- **Duplicate rows.** Two rows are exact copies of another row apart from Row ID. They are part of the published sample and are **kept**, not removed.
- **Manufacturer.** The workbook has no manufacturer column. The dashboard uses the manufacturer group from the original Tableau workbook (`assets/manufacturer_groups.json`). It maps 1,871 product names to 173 groups, one of which is "Other". Ten product names in this workbook are not in that group. They are assigned to the group named by their first word if one exists ("Xerox 1971" → Xerox), otherwise to "Other". The build prints this list.
- **Data in the page.** To filter in the browser, `dashboard.html` contains every order line: order ID, customer name, segment, dates, state, city, postal code, sub-category, product, quantity and sales. Treat it like the workbook itself when you share it.
- Nothing is filtered, de-duplicated or imputed: every source row is counted exactly once.

## Repository layout

```
build_dashboard.py         Reads the workbook, validates, exports order lines, writes dashboard.html (stdlib only)
dashboard_template.html    Page layout, filtering / calculation and rendering code; data is injected at build time
dashboard.html             The built dashboard (self-contained)
dashboard_preview.png      Screenshot of the built dashboard
assets/na_map.json         Pre-projected map shapes for US states and Canadian provinces
assets/manufacturer_groups.json  Product name -> manufacturer, from the original Tableau workbook
verify.sh                  Rebuild + full audit
tools/
  render_check.mjs         Renders the page in jsdom for 130 filter scenarios and tests the controls
  verify_dashboard.py      Independent pandas audit
  make_map.mjs             Regenerates assets/na_map.json
  requirements.txt         Python packages for the audit
  node_env/                Node packages for the audit and map generator
```

## Regenerating the map

`assets/na_map.json` is committed, so you only need this step to change the map. It uses the Natural Earth 1:50m admin-1 states and provinces file, which is public domain:

```bash
mkdir -p tools/geo
curl -L -o tools/geo/ne_50m_admin_1_states_provinces.geojson \
  https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_1_states_provinces.geojson
(cd tools/node_env && npm ci)
node tools/make_map.mjs tools/geo/ne_50m_admin_1_states_provinces.geojson assets/na_map.json
```

Alaska and Hawaii are left out because they have no sales in the data.

## Credits

- Layout, interactions and the manufacturer grouping come from the Tableau Public viz "Sample Superstore - Sales Performance" by Pradeep Kumar G. The author allows downloading that workbook.
- Map geometry comes from [Natural Earth](https://www.naturalearthdata.com/), which is public domain.
- Data comes from the Sample - Superstore dataset.
