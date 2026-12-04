#!/usr/bin/env python3
"""Build the Superstore "Sales Performance" dashboard from the Excel workbook.

    python3 build_dashboard.py                      # uses the defaults below
    python3 build_dashboard.py --xlsx data/other.xlsx --out dashboard.html

Standard library only (no pandas / openpyxl needed).  The script

  1. reads the "Orders" sheet straight from the .xlsx (zip + XML),
  2. validates every row and stops on anything that would make a number wrong,
  3. aggregates sales into small cubes (month x dimension),
  4. reconciles every cube against the grand total,
  5. writes one self-contained, interactive HTML file.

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
# The workbook has no manufacturer column.  Same rule Tableau users apply to this dataset:
# manufacturer = first word of the product name (case-insensitive), plus these spelling aliases.
MANUFACTURER_ALIASES = {"hp": "Hewlett-Packard", "hewlett": "Hewlett-Packard", "hewlett-packard": "Hewlett-Packard"}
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


# ----------------------------------------------------------------------------- aggregate
def manufacturer_key(product_name: str) -> str:
    first = product_name.split()[0]
    return MANUFACTURER_ALIASES.get(first.lower(), first).lower()


def fsum_round(values) -> float:
    return round(math.fsum(values), 4)


def build_data(orders: list[dict], notes: list[str], xlsx: Path, map_asset: dict) -> dict:
    first, last = min(o["order_date"] for o in orders), max(o["order_date"] for o in orders)
    years = list(range(first.year, last.year + 1))
    months = [f"{y}-{m:02d}" for y in years for m in range(1, 13)]
    midx = {m: i for i, m in enumerate(months)}

    def month_cube(key: str) -> dict[str, list[float]]:
        buckets: dict[str, list[list[float]]] = defaultdict(lambda: [[] for _ in months])
        for o in orders:
            buckets[o[key]][midx[o["order_date"].strftime("%Y-%m")]].append(o["Sales"])
        return {k: [fsum_round(c) for c in v] for k, v in sorted(buckets.items())}

    def year_cube(keyfn) -> dict:
        buckets: dict = defaultdict(lambda: [[] for _ in years])
        for o in orders:
            buckets[keyfn(o)][o["order_date"].year - years[0]].append(o["Sales"])
        return {k: [fsum_round(c) for c in v] for k, v in buckets.items()}

    region, category = month_cube("Region"), month_cube("Category")
    subcat, segment = month_cube("Sub-Category"), month_cube("Segment")
    state_m = month_cube("State/Province")
    state_info = {o["State/Province"]: (o["Country/Region"], o["Region"]) for o in orders}
    states = {s: {"country": state_info[s][0], "region": state_info[s][1], "m": v} for s, v in state_m.items()}

    city_raw = year_cube(lambda o: (o["State/Province"], o["City"]))
    cities: dict[str, dict[str, list[float]]] = defaultdict(dict)
    for (s, c), v in sorted(city_raw.items()):
        cities[s][c] = v

    # manufacturers: merge case variants, display the most common spelling
    spelling: dict[str, Counter] = defaultdict(Counter)
    for o in orders:
        first_word = o["Product Name"].split()[0]
        spelling[manufacturer_key(o["Product Name"])][MANUFACTURER_ALIASES.get(first_word.lower(), first_word)] += 1
    display = {k: sorted(c.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] for k, c in spelling.items()}
    mfr_raw = year_cube(lambda o: manufacturer_key(o["Product Name"]))
    manufacturers = {display[k]: v for k, v in sorted(mfr_raw.items(), key=lambda kv: display[kv[0]].lower())}
    if len(manufacturers) != len(mfr_raw):
        raise DataError("manufacturer display names collide")

    week_buckets: dict[dt.date, list[float]] = defaultdict(list)
    for o in orders:
        week_buckets[o["order_date"] - dt.timedelta(days=o["order_date"].weekday())].append(o["Sales"])
    w, weekly = min(week_buckets), []
    while w <= max(week_buckets):
        weekly.append([w.isoformat(), fsum_round(week_buckets.get(w, []))])
        w += dt.timedelta(days=7)

    total = fsum_round(o["Sales"] for o in orders)

    # ---- reconciliation: every cube must add back to the grand total
    def check(name: str, value: float) -> None:
        if abs(value - total) > TOLERANCE:
            raise DataError(f"reconciliation failed: {name} sums to {value:.4f}, grand total is {total:.4f}")

    for name, cube in (("region", region), ("category", category), ("sub-category", subcat),
                       ("segment", segment), ("state", state_m), ("manufacturer", manufacturers)):
        check(name, math.fsum(math.fsum(v) for v in cube.values()))
    check("city", math.fsum(math.fsum(v) for c in cities.values() for v in c.values()))
    check("weekly", math.fsum(v for _, v in weekly))
    for s, c in cities.items():
        by_year = [math.fsum(states[s]["m"][i * 12:(i + 1) * 12]) for i in range(len(years))]
        for i, y in enumerate(years):
            if abs(math.fsum(v[i] for v in c.values()) - by_year[i]) > TOLERANCE:
                raise DataError(f"reconciliation failed: cities of {s} in {y}")
    sub_to_cat = {o["Sub-Category"]: o["Category"] for o in orders}
    for cat, series in category.items():
        for i in range(len(months)):
            if abs(math.fsum(v[i] for s, v in subcat.items() if sub_to_cat[s] == cat) - series[i]) > TOLERANCE:
                raise DataError(f"reconciliation failed: sub-categories of {cat} in {months[i]}")

    drawn = {r["name"] for r in map_asset["regions"]}
    not_on_map = sorted(set(states) - drawn)
    if not_on_map:
        raise DataError(f"states/provinces with sales but no map shape: {not_on_map}")

    today = dt.date.today()
    if last > today:
        notes.append(f"Order dates run to {last.isoformat()}, later than the build date {today.isoformat()} "
                     f"(the sample file is date-shifted); all rows are included as given.")
    countries = Counter(o["Country/Region"] for o in orders)
    return {
        "meta": {
            "file": xlsx.name, "sha256": hashlib.sha256(xlsx.read_bytes()).hexdigest(), "rows": len(orders),
            "firstOrder": first.isoformat(), "lastOrder": last.isoformat(), "total": total,
            "countries": dict(sorted(countries.items())), "notes": notes,
            "manufacturerRule": "first word of Product Name (case-insensitive; HP / Hewlett Packard = Hewlett-Packard)",
        },
        "years": years, "months": months, "weekly": weekly,
        "region": region, "category": category, "subcat": subcat, "subcatCategory": dict(sorted(sub_to_cat.items())),
        "segment": segment, "states": states, "cities": dict(cities), "manufacturers": manufacturers,
    }


# ----------------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--xlsx", type=Path, default=ROOT / "data" / "Sample - Superstore.xlsx")
    ap.add_argument("--template", type=Path, default=ROOT / "dashboard_template.html")
    ap.add_argument("--map", type=Path, default=ROOT / "assets" / "na_map.json")
    ap.add_argument("--out", type=Path, default=ROOT / "dashboard.html")
    args = ap.parse_args()

    try:
        map_asset = json.loads(args.map.read_text(encoding="utf-8"))
        orders, notes = load_orders(args.xlsx)
        data = build_data(orders, notes, args.xlsx, map_asset)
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
    print(f"total sales ${m['total']:,.2f}")
    for i, y in enumerate(data["years"]):
        print(f"  {y}      ${math.fsum(math.fsum(v[i * 12:(i + 1) * 12]) for v in data['region'].values()):,.2f}")
    print("checks      columns, missing values, types, dates, key consistency, 9 reconciliations: all passed")
    for note in m["notes"]:
        print(f"note        {note}")
    print(f"wrote       {args.out}  ({args.out.stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
