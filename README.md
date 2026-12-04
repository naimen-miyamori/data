# Sample Superstore – Sales Performance Dashboard

**English** | [简体中文](README.zh-CN.md)

A single-file, interactive HTML dashboard built from the **Sample - Superstore** Excel workbook, together with an independent audit that proves every number on the page matches the workbook.

![Dashboard preview](dashboard_preview.png)

Open `dashboard.html` in any browser. It has no external dependencies and works offline.

## What the dashboard shows

| Section | Content |
|---|---|
| Banner | Weekly sales over the whole period |
| Sales by Region | Total, change vs. the previous year, and a monthly sparkline with the min and max month marked |
| Sales by State | US states and Canadian provinces shaded and sized by sales; hover shows the top cities; tiles for the top 4 |
| Sales by Category | Ranked bars with share of total and year-over-year change |
| Sales Trend by Category | Monthly sales per category on one shared scale; each category's peak month highlighted |
| Sales by Sub-Category | Month-by-month dot matrix plus ranked totals |
| Sales by Segment | Grand total and the three segments with share and year-over-year change |
| Top Manufacturers | Top 10 manufacturers by sales |

Controls:

- **Order year** buttons filter every section at once. Any combination of years can be selected.
- **Table view** lists every number on the page as tables, so no value depends on hovering.
- **Print / PDF** prints the page.
- Deep links work, for example `dashboard.html#years=2025,2026&tables=1`.

Every % change compares the **latest selected year** with the calendar year before it. If there is no earlier year in the data, the page shows "no prior year".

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
checks      columns, missing values, types, dates, key consistency, 9 reconciliations: all passed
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

1. `tools/render_check.mjs` loads `dashboard.html` in jsdom, renders it for **every combination of years** (15 for four years), and triggers every hover handler. It records the text the page actually displays and fails on any script error.
2. `tools/verify_dashboard.py` re-reads the workbook with pandas, recomputes every figure in exact decimal arithmetic, and compares three things for every year combination:
   - the data embedded in the page,
   - the numbers the page calculates,
   - the labels and tables the page renders.

The audit shares no code with the build script or the page. The current build passes with **62,349 values compared and 0 mismatches**.

### Checks performed at build time

- The `Orders` sheet has exactly the expected 21 columns. No cell is missing and no cell holds an Excel error value.
- Sales are positive, quantities are positive integers, and discounts are between 0 and 1.
- Dates are whole-day serials, ship date is never before order date, and the year in each Order ID matches its order date.
- Row ID is unique. Each state maps to exactly one region and one country, and each sub-category maps to exactly one category. No label appears with two different capitalisations.
- Every aggregate (region, category, sub-category, segment, state, city, manufacturer, weekly) adds back to the grand total within half a cent. Sub-categories reconcile to their category every month, and cities reconcile to their state every year.
- Every state or province with sales has a shape on the map.

## Data notes

- **Years.** The workbook covers orders from 2023-01-03 to 2026-12-30.
- **Canada.** The workbook has 200 Canadian order lines ($29.3K). They are included, so the map shows Canadian provinces too.
- **Duplicate rows.** Two rows are exact copies of another row apart from Row ID. They are part of the published sample and are **kept**, not removed.
- **Manufacturer.** The workbook has no manufacturer column. Manufacturer is the first word of the product name, case-insensitive. "HP", "Hewlett Packard" and "Hewlett-Packard" are merged into Hewlett-Packard. A few products that name a brand later in the name (for example "… Covers by GBC") are therefore not counted under that brand.
- Nothing is filtered, de-duplicated or imputed: every source row is counted exactly once.

## Repository layout

```
build_dashboard.py         Reads the workbook, validates, aggregates, writes dashboard.html (stdlib only)
dashboard_template.html    Page layout, styling and rendering code; data is injected at build time
dashboard.html             The built dashboard (self-contained)
dashboard_preview.png      Screenshot of the built dashboard
assets/na_map.json         Pre-projected map shapes for US states and Canadian provinces
verify.sh                  Rebuild + full audit
tools/
  render_check.mjs         Renders the page in jsdom for every year combination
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

- Layout is modelled on the "Sample Superstore – Sales Performance" Tableau design by Pradeep Kumar G.
- Map geometry comes from [Natural Earth](https://www.naturalearthdata.com/), which is public domain.
- Data comes from the Sample - Superstore dataset.
