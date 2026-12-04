#!/usr/bin/env python3
"""Build the Superstore "Sales Performance" dashboard from the Excel workbook.

    python3 build_dashboard.py                      # uses the defaults below
    python3 build_dashboard.py --xlsx data/other.xlsx --out dashboard.html

Standard library only (no pandas / openpyxl needed).  The script

  1. reads the "Orders" sheet straight from the .xlsx (zip + XML),
  2. validates every row and stops on anything that would make a number wrong,
  3. exports every order line in compact columns (sales as exact integers of 1/100 cent),
  4. checks the export reproduces the source exactly,
  5. writes one self-contained, interactive HTML file that filters and aggregates in the browser.

Nothing is filtered, de-duplicated, or imputed: every source row is counted once.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import math
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
RNS = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"

EXPECTED_COLUMNS = [
    "Row ID", "Order ID", "Order Date", "Ship Date", "Ship Mode", "Customer ID", "Customer Name",
    "Segment", "Country/Region", "City", "State/Province", "Postal Code", "Region", "Product ID",
    "Category", "Sub-Category", "Product Name", "Sales", "Quantity", "Discount", "Profit",
]
TOLERANCE = 0.005  # dollars; reconciliation tolerance for floating-point sums


class DataError(Exception):
    pass


# ----------------------------------------------------------------------------- xlsx reader
def _col_index(ref: str) -> int:
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def read_sheet(xlsx: Path, sheet_name: str) -> list[list[str | None]]:
    """Return the sheet as rows of raw cell strings (numbers exactly as stored)."""
    with zipfile.ZipFile(xlsx) as z:
        wb = ET.fromstring(z.read("xl/workbook.xml"))
        if wb.find(f"{NS}workbookPr") is not None and wb.find(f"{NS}workbookPr").get("date1904") in ("1", "true"):
            raise DataError("workbook uses the 1904 date system; date conversion below assumes 1900")
        rid = next((s.get(f"{RNS}id") for s in wb.iter(f"{NS}sheet") if s.get("name") == sheet_name), None)
        if rid is None:
            raise DataError(f"sheet {sheet_name!r} not found")
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        target = next(r.get("Target") for r in rels if r.get("Id") == rid)
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall(f"{NS}si"):
                shared.append("".join(t.text or "" for t in si.iter(f"{NS}t")))
        rows = []
        for row in ET.fromstring(z.read("xl/" + target.lstrip("/").removeprefix("xl/"))).iter(f"{NS}row"):
            cells: dict[int, str | None] = {}
            for c in row.findall(f"{NS}c"):
                kind, v = c.get("t"), c.find(f"{NS}v")
                if kind == "e":
                    raise DataError(f"cell {c.get('r')} holds an Excel error value")
                if kind == "inlineStr":
                    val = "".join(t.text or "" for t in c.iter(f"{NS}t"))
                elif v is None:
                    val = None
                elif kind == "s":
                    val = shared[int(v.text)]
                else:
                    val = v.text
                cells[_col_index(c.get("r"))] = val
            if cells:
                rows.append([cells.get(i) for i in range(max(cells) + 1)])
        return rows


def excel_date(serial: str, where: str) -> dt.date:
    try:
        f = float(serial)
    except (TypeError, ValueError):
        raise DataError(f"{where}: {serial!r} is not an Excel date serial") from None
    if f != int(f) or not 36526 <= f <= 73050:  # 2000-01-01 .. 2099-12-31
        raise DataError(f"{where}: date serial {serial!r} is out of range or has a time part")
    return dt.date(1899, 12, 30) + dt.timedelta(days=int(f))


# ----------------------------------------------------------------------------- load + validate
def load_orders(xlsx: Path) -> tuple[list[dict], list[str]]:
    raw = read_sheet(xlsx, "Orders")
    header = [h.strip() if h else h for h in raw[0]]
    if header != EXPECTED_COLUMNS:
        raise DataError(f"unexpected columns: {header}")
    notes: list[str] = []
    orders = []
    for n, r in enumerate(raw[1:], start=2):
        r = r + [None] * (len(header) - len(r))
        rec = dict(zip(header, r))
        missing = [k for k, v in rec.items() if v is None or str(v).strip() == ""]
        if missing:
            raise DataError(f"row {n}: missing value(s) in {missing}")
        for k in ("Segment", "Country/Region", "City", "State/Province", "Region", "Category", "Sub-Category", "Product Name"):
            rec[k] = rec[k].strip()
        try:
            rec["Sales"] = float(rec["Sales"])
            rec["Quantity"] = float(rec["Quantity"])
            rec["Discount"] = float(rec["Discount"])
            rec["Profit"] = float(rec["Profit"])
        except ValueError as e:
            raise DataError(f"row {n}: non-numeric measure ({e})") from None
        if not (math.isfinite(rec["Sales"]) and rec["Sales"] > 0):
            raise DataError(f"row {n}: Sales must be a positive number, got {rec['Sales']}")
        if rec["Quantity"] <= 0 or rec["Quantity"] != int(rec["Quantity"]):
            raise DataError(f"row {n}: Quantity must be a positive integer, got {rec['Quantity']}")
        if not 0 <= rec["Discount"] <= 1:
            raise DataError(f"row {n}: Discount outside 0..1")
        rec["order_date"] = excel_date(rec["Order Date"], f"row {n} Order Date")
        rec["ship_date"] = excel_date(rec["Ship Date"], f"row {n} Ship Date")
        if rec["ship_date"] < rec["order_date"]:
            raise DataError(f"row {n}: ship date precedes order date")
        m = re.fullmatch(r"[A-Z]{2}-(\d{4})-\d+", rec["Order ID"])
        if not m or int(m.group(1)) != rec["order_date"].year:
            raise DataError(f"row {n}: Order ID {rec['Order ID']!r} disagrees with order year {rec['order_date'].year}")
        orders.append(rec)

    if len({o["Row ID"] for o in orders}) != len(orders):
        raise DataError("Row ID is not unique")

    def single_valued(key: str, dep: str) -> dict[str, str]:
        seen: dict[str, set] = defaultdict(set)
        for o in orders:
            seen[o[key]].add(o[dep])
        bad = {k: sorted(v) for k, v in seen.items() if len(v) > 1}
        if bad:
            raise DataError(f"{key} maps to more than one {dep}: {bad}")
        return {k: next(iter(v)) for k, v in seen.items()}

    single_valued("State/Province", "Region")
    single_valued("State/Province", "Country/Region")
    single_valued("Sub-Category", "Category")
    for col in ("Region", "Segment", "Category", "Sub-Category", "State/Province", "City"):
        variants: dict[str, set] = defaultdict(set)
        for o in orders:
            variants[o[col].lower()].add(o[col])
        bad = [sorted(v) for v in variants.values() if len(v) > 1]
        if bad:
            raise DataError(f"{col}: same label with different capitalisation {bad}")

    dup = Counter(tuple(str(o[c]) for c in EXPECTED_COLUMNS[1:]) for o in orders)
    extra = sum(v - 1 for v in dup.values() if v > 1)
    if extra:
        notes.append(f"{extra} row(s) are exact copies of another row apart from Row ID "
                     f"(part of the published sample data); they are kept, not removed.")
    return orders, notes


# ----------------------------------------------------------------------------- export rows
UNITS = 10_000  # sales are exported as integers of 1/100 cent so every sum in the page is exact


def manufacturer_mapper(groups: dict[str, str]):
    """Product name -> manufacturer, using the reference workbook's group.

    Names the group does not list fall back to a group whose name equals the first word of the
    product name (case-insensitive), otherwise to "Other".  Returns (function, fallback log).
    """
    norm = lambda s: " ".join(s.split())
    exact = {norm(k): v for k, v in groups.items()}
    by_word = {g.lower(): g for g in set(groups.values()) if g != "Other"}
    fallback: dict[str, str] = {}

    def lookup(name: str) -> str:
        key = norm(name)
        if key in exact:
            return exact[key]
        group = by_word.get(key.split()[0].lower(), "Other")
        fallback[name] = group
        return group
    return lookup, fallback


def build_data(orders: list[dict], notes: list[str], xlsx: Path, map_asset: dict, groups: dict) -> dict:
    first, last = min(o["order_date"] for o in orders), max(o["order_date"] for o in orders)
    years = list(range(first.year, last.year + 1))
    mfr_of, fallback = manufacturer_mapper(groups)

    def index(values) -> tuple[list[str], dict[str, int]]:
        names = sorted(set(values))
        return names, {n: i for i, n in enumerate(names)}

    states, st_i = index(o["State/Province"] for o in orders)
    regions, rg_i = index(o["Region"] for o in orders)
    countries, ct_i = index(o["Country/Region"] for o in orders)
    cities, cy_i = index(o["City"] for o in orders)
    segments, sg_i = index(o["Segment"] for o in orders)
    categories, ca_i = index(o["Category"] for o in orders)
    subcats, sb_i = index(o["Sub-Category"] for o in orders)
    products, pr_i = index(o["Product Name"] for o in orders)
    customers, cu_i = index(o["Customer Name"] for o in orders)
    order_ids, oi_i = index(o["Order ID"] for o in orders)
    zips, zp_i = index(str(o["Postal Code"]) for o in orders)
    mfrs, mf_i = index(mfr_of(p) for p in products)
    state_of = {o["State/Province"]: o for o in orders}
    sub_cat = {o["Sub-Category"]: o["Category"] for o in orders}

    epoch = dt.date(1970, 1, 1)
    cols: dict[str, list] = {k: [] for k in ("od", "ship", "st", "city", "seg", "sub", "prod", "cust", "oid", "zip", "qty", "s")}
    for o in orders:
        units = round(o["Sales"] * UNITS)
        if abs(units / UNITS - o["Sales"]) > 1e-9:
            raise DataError(f"Sales {o['Sales']!r} has more than 4 decimal places")
        cols["od"].append((o["order_date"] - epoch).days)
        cols["ship"].append((o["ship_date"] - o["order_date"]).days)
        cols["st"].append(st_i[o["State/Province"]])
        cols["city"].append(cy_i[o["City"]])
        cols["seg"].append(sg_i[o["Segment"]])
        cols["sub"].append(sb_i[o["Sub-Category"]])
        cols["prod"].append(pr_i[o["Product Name"]])
        cols["cust"].append(cu_i[o["Customer Name"]])
        cols["oid"].append(oi_i[o["Order ID"]])
        cols["zip"].append(zp_i[str(o["Postal Code"])])
        cols["qty"].append(int(o["Quantity"]))
        cols["s"].append(units)

    # ---- reconciliation: the exported rows must reproduce the source exactly
    total = math.fsum(o["Sales"] for o in orders)
    if abs(sum(cols["s"]) / UNITS - total) > TOLERANCE:
        raise DataError("exported sales do not add up to the workbook total")
    for k, v in cols.items():
        if len(v) != len(orders):
            raise DataError(f"column {k} has {len(v)} values for {len(orders)} rows")
    not_on_map = sorted(set(states) - {r["name"] for r in map_asset["regions"]})
    if not_on_map:
        raise DataError(f"states/provinces with sales but no map shape: {not_on_map}")

    if fallback:
        moved = Counter(fallback.values())
        notes.append(f"{len(fallback)} product name(s) are not in the reference manufacturer group; assigned by first word: "
                     + ", ".join(f"{g} {n}" for g, n in sorted(moved.items())) + ".")
    today = dt.date.today()
    if last > today:
        notes.append(f"Order dates run to {last.isoformat()}, later than the build date {today.isoformat()} "
                     f"(the sample file is date-shifted); all rows are included as given.")
    countries_n = Counter(o["Country/Region"] for o in orders)
    return {
        "meta": {
            "file": xlsx.name, "sha256": hashlib.sha256(xlsx.read_bytes()).hexdigest(), "rows": len(orders),
            "firstOrder": first.isoformat(), "lastOrder": last.isoformat(), "totalUnits": sum(cols["s"]), "units": UNITS,
            "countries": dict(sorted(countries_n.items())), "notes": notes,
            "manufacturerRule": "reference workbook's manufacturer group (1,871 product names); unlisted names by first word, else Other",
            "manufacturerFallback": dict(sorted(fallback.items())),
        },
        "years": years,
        "dims": {
            "state": states, "stateRegion": [rg_i[state_of[s]["Region"]] for s in states],
            "stateCountry": [ct_i[state_of[s]["Country/Region"]] for s in states],
            "region": regions, "country": countries, "city": cities, "segment": segments, "category": categories,
            "subcat": subcats, "subcatCategory": [ca_i[sub_cat[s]] for s in subcats],
            "product": products, "productMfr": [mf_i[mfr_of(p)] for p in products], "mfr": mfrs,
            "customer": customers, "order": order_ids, "zip": zips,
        },
        "rows": cols,
    }


# ----------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--xlsx", type=Path, default=ROOT / "data" / "Sample - Superstore.xlsx")
    ap.add_argument("--template", type=Path, default=ROOT / "dashboard_template.html")
    ap.add_argument("--map", type=Path, default=ROOT / "assets" / "na_map.json")
    ap.add_argument("--groups", type=Path, default=ROOT / "assets" / "manufacturer_groups.json")
    ap.add_argument("--out", type=Path, default=ROOT / "dashboard.html")
    args = ap.parse_args()

    try:
        map_asset = json.loads(args.map.read_text(encoding="utf-8"))
        groups = json.loads(args.groups.read_text(encoding="utf-8"))["groups"]
        orders, notes = load_orders(args.xlsx)
        data = build_data(orders, notes, args.xlsx, map_asset, groups)
    except DataError as e:
        print(f"DATA ERROR - dashboard not written: {e}", file=sys.stderr)
        return 1

    def embed(obj) -> str:  # safe inside <script type="application/json">
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")

    html = args.template.read_text(encoding="utf-8")
    for marker, payload in (("/*__DATA__*/", embed(data)), ("/*__MAP__*/", embed(map_asset))):
        if html.count(marker) != 1:
            raise SystemExit(f"template must contain {marker} exactly once")
        html = html.replace(marker, payload)
    args.out.write_text(html, encoding="utf-8")

    m = data["meta"]
    print(f"source      {m['file']}  (sha256 {m['sha256'][:12]}...)")
    print(f"rows        {m['rows']:,}  ({', '.join(f'{k} {v:,}' for k, v in m['countries'].items())})")
    print(f"order dates {m['firstOrder']} .. {m['lastOrder']}")
    print(f"total sales ${m['totalUnits'] / UNITS:,.2f}")
    od, s_ = data["rows"]["od"], data["rows"]["s"]
    for y in data["years"]:
        lo, hi = (dt.date(y, 1, 1) - dt.date(1970, 1, 1)).days, (dt.date(y + 1, 1, 1) - dt.date(1970, 1, 1)).days
        print(f"  {y}      ${sum(v for d, v in zip(od, s_) if lo <= d < hi) / UNITS:,.2f}")
    print("checks      columns, missing values, types, dates, key consistency, exact row export: all passed")
    for note in m["notes"]:
        print(f"note        {note}")
    print(f"wrote       {args.out}  ({args.out.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
