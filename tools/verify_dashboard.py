#!/usr/bin/env python3
"""Independent audit of dashboard.html against the Excel workbook.

    node tools/render_check.mjs dashboard.html /tmp/rendered.json
    python tools/verify_dashboard.py "data/Sample - Superstore.xlsx" /tmp/rendered.json

Shares no code with build_dashboard.py or the page.  The workbook is re-read with pandas/openpyxl and, for every
filter scenario the render step produced, the filtering rules are re-applied and every figure recomputed in exact
integer arithmetic.  It then compares (a) the row data embedded in the page, (b) the numbers the page calculates,
(c) the labels, tables, order-detail rows and CSV the page shows, and (d) mark counts and highlighting.

Filtering rules being checked (the Tableau filter-action model):
  * the year buttons filter every chart;
  * a selection in one chart filters every *other* chart (never itself); several selected marks are OR-ed,
    the fields of one mark (e.g. category + month) are AND-ed;
  * % change = latest selected year vs. the year before, on all rows matching the other charts' selections
    with their date parts (month / week) ignored, regardless of the year buttons.
"""
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import pandas as pd

xlsx, rendered_path = sys.argv[1], sys.argv[2]
ROOT = Path(__file__).resolve().parent.parent
R = json.load(open(rendered_path, encoding="utf-8"))
DATA = R["data"]
problems: list[str] = []
compared = 0


def same(label, got, want):
    """Exact deep comparison (all money is integer units, ratios are compared as formatted text)."""
    global compared
    if isinstance(want, dict):
        if not isinstance(got, dict) or set(got) != set(want):
            problems.append(f"{label}: keys differ: {sorted(set(got) ^ set(want)) if isinstance(got, dict) else repr(got)[:120]}")
            return
        for k in want:
            same(f"{label}.{k}", got[k], want[k])
    elif isinstance(want, (list, tuple)):
        if not isinstance(got, list) or len(got) != len(want):
            problems.append(f"{label}: length {len(got) if isinstance(got, list) else repr(got)[:80]} != {len(want)}")
            return
        for i, (g, w) in enumerate(zip(got, want)):
            same(f"{label}[{i}]", g, w)
    else:
        compared += 1
        if got != want or type(got) is bool and type(want) is not bool:
            problems.append(f"{label}: page {got!r} != workbook {want!r}")


# ----------------------------------------------------------------------------- workbook
df = pd.read_excel(xlsx, sheet_name="Orders")
UNITS = 10_000
# Sales are stored as binary floats (e.g. 0.44399999999999995 for 0.444): round to 4 decimals and prove nothing is lost
df["u"] = [int((Decimal(repr(float(v))) * UNITS).quantize(Decimal(1), rounding=ROUND_HALF_UP)) for v in df["Sales"]]
worst = max(abs(Decimal(repr(float(v))) - Decimal(u) / UNITS) for v, u in zip(df["Sales"], df["u"]))
assert worst < Decimal("1e-9"), f"Sales has more than 4 decimal places (max deviation {worst})"
for c in ("Order Date", "Ship Date"):
    df[c] = pd.to_datetime(df[c])
df["year"] = df["Order Date"].dt.year
df["month"] = df["Order Date"].dt.strftime("%Y-%m")
df["week"] = (df["Order Date"] - pd.to_timedelta((df["Order Date"].dt.day_of_week + 1) % 7, unit="D")).dt.strftime("%Y-%m-%d")
df["od"] = df["Order Date"].dt.strftime("%Y-%m-%d")
df["sd"] = df["Ship Date"].dt.strftime("%Y-%m-%d")
df["ship"] = (df["Ship Date"] - df["Order Date"]).dt.days
df["zip"] = df["Postal Code"].astype(str)
groups = json.loads((ROOT / "assets" / "manufacturer_groups.json").read_text(encoding="utf-8"))["groups"]
norm_groups = {" ".join(k.split()): v for k, v in groups.items()}
group_names = {g.lower(): g for g in set(groups.values()) if g != "Other"}


def manufacturer(name):
    key = " ".join(str(name).split())
    return norm_groups.get(key) or group_names.get(key.split()[0].lower(), "Other")


df["mfr"] = df["Product Name"].map(manufacturer)
df = df.rename(columns={"Region": "region", "State/Province": "state", "Category": "category", "Sub-Category": "subcat",
                        "Segment": "segment", "City": "city", "Country/Region": "country"})
YEARS = list(range(int(df["year"].min()), int(df["year"].max()) + 1))

# ---- (a) embedded rows reproduce the workbook row by row
rows, dims = DATA["rows"], DATA["dims"]
emb = pd.DataFrame({
    "od": pd.to_datetime(pd.Series(rows["od"]), unit="D").dt.strftime("%Y-%m-%d"),
    "ship": rows["ship"], "state": [dims["state"][i] for i in rows["st"]], "city": [dims["city"][i] for i in rows["city"]],
    "segment": [dims["segment"][i] for i in rows["seg"]], "subcat": [dims["subcat"][i] for i in rows["sub"]],
    "Product Name": [dims["product"][i] for i in rows["prod"]], "Customer Name": [dims["customer"][i] for i in rows["cust"]],
    "Order ID": [dims["order"][i] for i in rows["oid"]], "zip": [dims["zip"][i] for i in rows["zip"]],
    "Quantity": rows["qty"], "u": rows["s"],
    "region": [dims["region"][dims["stateRegion"][i]] for i in rows["st"]],
    "country": [dims["country"][dims["stateCountry"][i]] for i in rows["st"]],
    "category": [dims["category"][dims["subcatCategory"][i]] for i in rows["sub"]],
    "mfr": [dims["mfr"][dims["productMfr"][i]] for i in rows["prod"]],
})
for col in emb.columns:
    want = df[col].astype(str).tolist() if col in ("zip",) else df[col].tolist()
    got = emb[col].tolist()
    bad = [i for i, (g, w) in enumerate(zip(got, want)) if g != w]
    compared += len(want)
    if len(got) != len(want) or bad:
        problems.append(f"embedded rows, column {col}: {len(bad)} row(s) differ, first at row {bad[0] + 2 if bad else '?'}")
same("meta.totalUnits", DATA["meta"]["totalUnits"], int(df["u"].sum()))
same("years", DATA["years"], YEARS)
missing = sorted(set(df["state"]) - set(R["map"]))
if missing:
    problems.append(f"states without a map shape: {missing}")


# ----------------------------------------------------------------------------- formatting, written independently
def q(d, places):
    return Decimal(d).quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def full(u):
    return f"${q(Decimal(u) / UNITS, 2):,}"


def compact(u):
    if u >= 9_999_500_000:
        return f"${q(Decimal(u) / 10**10, 2):,}M"
    if u >= 10**7:
        return f"${q(Decimal(u) / 10**7, 1):,}K"
    return f"${q(Decimal(u) / UNITS, 0):,}"


def plain(u):
    s = format(Decimal(u) / UNITS, "f")
    return s.rstrip("0").rstrip(".") if "." in s else s


def share(part, whole):
    return f"{q(Decimal(part) * 100 / whole, 1):,}%" if whole > 0 else "–"


def delta_text(d):
    if d is None:
        return "–"
    cur, pre = d
    t = q(Decimal(abs(cur - pre)) * 100 / pre, 1)
    return "0.0%" if t == 0 else ("▲" if cur > pre else "▼") + f"{t:,}%"


def month_label(m):
    return pd.Timestamp(m + "-01").strftime("%b %Y")


def day_label(d):
    t = pd.Timestamp(d)
    return f"{t.strftime('%b')} {t.day}, {t.year}"


def years_label(sel):
    if len(sel) == 1:
        return str(sel[0])
    return f"{sel[0]} - {sel[-1]}" if sel == list(range(sel[0], sel[-1] + 1)) else ", ".join(map(str, sel))


# ----------------------------------------------------------------------------- the filtering rules, re-implemented
CHARTS = ["banner", "region", "state", "category", "trend", "subcat", "segment", "mfr"]
FIELDS = ["region", "state", "category", "subcat", "segment", "mfr", "month", "week"]
TIME = {"month", "week"}
VALID = {f: set(df[f]) for f in FIELDS if f not in TIME}


def normalize(spec):
    years = [y for y in YEARS if y in (spec.get("years") or [])]
    sel = {}
    for c in CHARTS:
        items = []
        for it in (spec.get("sel") or {}).get(c, []):
            keys = sorted(k for k in it if k in FIELDS)
            if not keys:
                continue
            ok = all((len(it[k]) == 7 and it[k][4] == "-") if k == "month" else (len(it[k]) == 10) if k == "week" else it[k] in VALID[k] for k in keys)
            clean = {k: it[k] for k in keys}
            if ok and clean not in items:
                items.append(clean)
        if items:
            sel[c] = items
    cust = spec.get("customer") if spec.get("customer") in set(df["Customer Name"]) else None
    return {"years": years, "sel": sel, "customer": cust, "page": max(0, int(spec.get("page") or 0))}


def selection_mask(sel, skip, ignore_time):
    m = pd.Series(True, index=df.index)
    for c, items in sel.items():
        if c == skip:
            continue
        any_item = pd.Series(False, index=df.index)
        for it in items:
            one = pd.Series(True, index=df.index)
            for k, v in it.items():
                if ignore_time and k in TIME:
                    continue
                one &= df[k] == v
            any_item |= one
        m &= any_item
    return m


def ranked(frame, key):
    s = frame.groupby(key)["u"].sum()
    return sorted(((n, int(v)) for n, v in s.items() if v > 0), key=lambda t: (-t[1], t[0]))


def points(frame):
    s = frame.groupby("month")["u"].sum().sort_index()
    return [{"m": m, "v": int(v)} for m, v in s.items()]


def first_extreme(pts, pick):
    if not pts:
        return None
    target = pick(p["v"] for p in pts)
    return next(p for p in pts if p["v"] == target)


def expected(spec):
    spec = normalize(spec)
    years = spec["years"] or YEARS
    latest = years[-1]
    prev = latest - 1 if latest - 1 in YEARS else None
    in_years = df["year"].isin(years)

    def rows_for(skip):
        return df[in_years & selection_mask(spec["sel"], skip, False)]

    def delta_rows(skip):
        return df[df["year"].isin([latest, prev]) & selection_mask(spec["sel"], skip, True)]

    def deltas(frame, key):
        cur = frame[frame["year"] == latest].groupby(key)["u"].sum()
        pre = frame[frame["year"] == prev].groupby(key)["u"].sum() if prev is not None else pd.Series(dtype=int)
        return lambda k: None if prev is None or int(pre.get(k, 0)) == 0 else [int(cur.get(k, 0)), int(pre.get(k, 0))]

    def total_delta(frame):
        cur, pre = int(frame.loc[frame["year"] == latest, "u"].sum()), int(frame.loc[frame["year"] == prev, "u"].sum()) if prev else 0
        return None if prev is None or pre == 0 else [cur, pre]

    out = {"spec": spec, "years": years, "latest": latest, "prev": prev,
           "months": [f"{y}-{m:02d}" for y in years for m in range(1, 13)], "showing": years_label(years)}
    allr = rows_for(None)
    out["total"] = int(allr["u"].sum())

    f = rows_for("region"); dl = deltas(delta_rows("region"), "region")
    reg = []
    for name in sorted(set(df["region"])):
        g = f[f["region"] == name]
        if g["u"].sum() > 0:
            pts = points(g)
            reg.append({"name": name, "sales": int(g["u"].sum()), "delta": dl(name), "points": pts,
                        "min": first_extreme(pts, min), "max": first_extreme(pts, max)})
    out["region"] = {"rows": reg, "monthMax": max([r["max"]["v"] for r in reg], default=0)}

    f = rows_for("state"); dl = deltas(delta_rows("state"), "state")
    st = []
    for name, v in ranked(f, "state"):
        cities = ranked(f[f["state"] == name], "city")
        info = df[df["state"] == name].iloc[0]
        st.append({"name": name, "sales": v, "country": info["country"], "region": info["region"], "delta": dl(name),
                   "cityCount": len(cities), "topCities": [{"name": c, "sales": s} for c, s in cities[:5]]})
    out["state"] = {"rows": st, "min": st[-1]["sales"] if st else 0, "max": st[0]["sales"] if st else 0}
    dl = deltas(delta_rows(None), "state")
    out["tiles"] = [{"name": n, "sales": v, "delta": dl(n)} for n, v in ranked(allr, "state")[:4]]

    f = rows_for("category"); dl = deltas(delta_rows("category"), "category")
    out["category"] = {"total": int(f["u"].sum()), "rows": [{"name": n, "sales": v, "delta": dl(n)} for n, v in ranked(f, "category")]}

    f = rows_for("trend"); tr = []
    for n, _ in ranked(f, "category"):
        pts = points(f[f["category"] == n])
        tr.append({"name": n, "points": pts, "peak": first_extreme(pts, max)})
    out["trend"] = {"rows": tr, "monthMax": max([r["peak"]["v"] for r in tr], default=0)}

    f = rows_for("subcat")
    cat_of = df.groupby("subcat")["category"].first()
    sb = [{"name": n, "sales": v, "category": cat_of[n], "points": points(f[f["subcat"] == n])} for n, v in ranked(f, "subcat")]
    out["subcat"] = {"total": int(f["u"].sum()), "rows": sb, "monthMax": max([p["v"] for r in sb for p in r["points"]], default=0)}

    f = rows_for("segment"); dr = delta_rows("segment"); dl = deltas(dr, "segment")
    out["segment"] = {"total": int(f["u"].sum()), "totalDelta": total_delta(dr),
                      "rows": [{"name": n, "sales": v, "delta": dl(n)} for n, v in ranked(f, "segment")]}

    f = rows_for("mfr"); allm = ranked(f, "mfr")
    out["mfr"] = {"count": len(allm), "rows": [{"name": n, "sales": v, "topProducts": [{"name": p, "sales": s} for p, s in ranked(f[f["mfr"] == n], "Product Name")[:5]]}
                                              for n, v in allm[:10]]}

    f = rows_for("banner")
    wk = lambda d: (d - pd.Timedelta(days=(d.day_of_week + 1) % 7)).strftime("%Y-%m-%d")
    out["banner"] = {"domain": [wk(pd.Timestamp(years[0], 1, 1)), wk(pd.Timestamp(latest, 12, 31))],
                     "weeks": [{"w": w, "v": int(v)} for w, v in f.groupby("week")["u"].sum().sort_index().items()]}

    o = allr if spec["customer"] is None else allr[allr["Customer Name"] == spec["customer"]]
    keys = ["Order ID", "Customer Name", "segment", "od", "state", "zip", "category", "sd", "ship"]
    lines = o.groupby(keys, sort=False).agg(qty=("Quantity", "sum"), u=("u", "sum")).reset_index()
    lines = lines.sort_values(["od", "Order ID", "Customer Name", "segment", "state", "zip", "category", "ship"],
                              ascending=[False, False, True, True, True, True, True, True], kind="mergesort")
    line_list = [[r["Order ID"], r["Customer Name"], r["segment"], r["od"], r["state"], r["zip"], r["category"], r["sd"],
                  int(r["ship"]), int(r["qty"]), int(r["u"])] for _, r in lines.iterrows()]
    pages = max(1, -(-len(line_list) // 50))
    page = min(spec["page"], pages - 1)
    out["orders"] = {"lines": len(line_list), "orders": int(o["Order ID"].nunique()), "quantity": int(o["Quantity"].sum()), "sales": int(o["u"].sum()),
                     "customers": sorted(set(allr["Customer Name"])), "customer": spec["customer"], "page": page, "pages": pages,
                     "rows": line_list[page * 50:(page + 1) * 50]}
    out["_lines"] = line_list
    return out


def active(sel, chart, mark):
    items = sel.get(chart, [])
    return not items or any(all(mark.get(k) == v for k, v in it.items()) for it in items)


CHART_LABEL = {"banner": "Weekly sales", "region": "Region", "state": "State", "category": "Category", "trend": "Category trend",
               "subcat": "Sub-Category", "segment": "Segment", "mfr": "Manufacturer"}


def item_label(it):
    parts = []
    for k in sorted(it, key=FIELDS.index):
        parts.append(month_label(it[k]) if k == "month" else "week of " + day_label(it[k]) if k == "week" else it[k])
    return " · ".join(parts)


# ----------------------------------------------------------------------------- compare every scenario
for sc in R["scenarios"]:
    tag = f"[{sc['name']} {json.dumps(sc['input'], separators=(',', ':'))[:90]}]"
    w = expected(sc["input"])
    lines = w.pop("_lines")
    same(tag + " view", sc["view"], w)
    V, sel = w, w["spec"]["sel"]
    yy = "Change (no prior year)" if V["prev"] is None else f"Change {V['latest']} vs. {V['prev']}"

    checks = {"showing": V["showing"], "legend|max": compact(V["state"]["max"]), "legend|min": compact(V["state"]["min"]),
              "orders|summary": f"{V['orders']['lines']:,} order lines · {V['orders']['orders']:,} orders · {V['orders']['quantity']:,} items · {full(V['orders']['sales'])}"}
    if V["subcat"]["rows"]:
        checks["dotkey|max"] = compact(V["subcat"]["monthMax"])
    for r in V["region"]["rows"]:
        checks[f"region|{r['name']}|sales"], checks[f"region|{r['name']}|delta"] = compact(r["sales"]), delta_text(r["delta"])
    for i, t in enumerate(V["tiles"], 1):
        checks[f"state-top|{i}|name"], checks[f"state-top|{i}|sales"], checks[f"state-top|{i}|delta"] = t["name"], compact(t["sales"]), delta_text(t["delta"])
    for r in V["category"]["rows"]:
        checks[f"category|{r['name']}|sales"], checks[f"category|{r['name']}|share"] = compact(r["sales"]), f"({share(r['sales'], V['category']['total'])})"
        checks[f"category|{r['name']}|delta"] = delta_text(r["delta"])
    if V["segment"]["rows"]:
        checks.update({"total|sales": compact(V["segment"]["total"]), "total|share": f"({share(V['segment']['total'], V['segment']['total'])})",
                       "total|delta": delta_text(V["segment"]["totalDelta"])})
    for r in V["segment"]["rows"]:
        checks[f"segment|{r['name']}|sales"], checks[f"segment|{r['name']}|share"] = compact(r["sales"]), f"({share(r['sales'], V['segment']['total'])})"
        checks[f"segment|{r['name']}|delta"] = delta_text(r["delta"])
    for r in V["subcat"]["rows"]:
        checks[f"subcat|{r['name']}|sales"] = compact(r["sales"])
    for i, m in enumerate(V["mfr"]["rows"], 1):
        checks[f"mfr|{i}|name"], checks[f"mfr|{i}|sales"] = m["name"], compact(m["sales"])
    for c in CHARTS:
        if c in sel:
            checks[f"chip|{c}"] = CHART_LABEL[c] + ": " + ", ".join(item_label(it) for it in sel[c]) + "×"
    same(tag + " labels", sc["checks"], checks)

    val = lambda pts, m: full(next((p["v"] for p in pts if p["m"] == m), 0))
    tables = {
        "TOTAL AND SEGMENTS": [["Segment", "Sales", "Share", yy], ["Grand Total", full(V["segment"]["total"]), share(V["segment"]["total"], V["segment"]["total"]), delta_text(V["segment"]["totalDelta"])]]
        + [[g["name"], full(g["sales"]), share(g["sales"], V["segment"]["total"]), delta_text(g["delta"])] for g in V["segment"]["rows"]],
        "REGIONS": [["Region", "Sales", yy, "Min month", "Min month sales", "Max month", "Max month sales"]]
        + [[r["name"], full(r["sales"]), delta_text(r["delta"]), month_label(r["min"]["m"]), full(r["min"]["v"]), month_label(r["max"]["m"]), full(r["max"]["v"])] for r in V["region"]["rows"]],
        "CATEGORIES": [["Category", "Sales", "Share", yy]] + [[c["name"], full(c["sales"]), share(c["sales"], V["category"]["total"]), delta_text(c["delta"])] for c in V["category"]["rows"]],
        "CATEGORY PEAK MONTHS": [["Category", "Peak month", "Peak month sales"]] + [[c["name"], month_label(c["peak"]["m"]), full(c["peak"]["v"])] for c in V["trend"]["rows"]],
        "SUB-CATEGORIES": [["Sub-Category", "Category", "Sales", "Share"]] + [[r["name"], r["category"], full(r["sales"]), share(r["sales"], V["subcat"]["total"])] for r in V["subcat"]["rows"]],
        "TOP 10 MANUFACTURERS": [["Rank", "Manufacturer", "Sales", "Top product", "Top product sales"]]
        + [[str(i), m["name"], full(m["sales"]), m["topProducts"][0]["name"], full(m["topProducts"][0]["sales"])] for i, m in enumerate(V["mfr"]["rows"], 1)],
        "TOP STATES": [["Rank", "State / Province", "Sales", yy]] + [[str(i), t["name"], full(t["sales"]), delta_text(t["delta"])] for i, t in enumerate(V["tiles"], 1)],
        "STATES AND PROVINCES (MAP)": [["State / Province", "Country", "Region", "Sales", yy, "Cities", "Top city", "Top city sales"]]
        + [[s["name"], s["country"], s["region"], full(s["sales"]), delta_text(s["delta"]), str(s["cityCount"]), s["topCities"][0]["name"], full(s["topCities"][0]["sales"])] for s in V["state"]["rows"]],
        "MONTHLY SALES": [["Month"] + [r["name"] for r in V["region"]["rows"]] + [c["name"] for c in V["trend"]["rows"]] + [r["name"] for r in V["subcat"]["rows"]]]
        + [[month_label(m)] + [val(r["points"], m) for r in V["region"]["rows"]] + [val(c["points"], m) for c in V["trend"]["rows"]] + [val(r["points"], m) for r in V["subcat"]["rows"]] for m in V["months"]],
    }
    same(tag + " tables", sc["tables"], tables)

    head = ["Order ID", "Customer Name", "Segment", "Order Date", "State/Province", "Postal Code", "Category", "Ship Date", "Days to Ship", "Quantity", "Sales"]
    body = [[str(c) for c in r[:10]] + [full(r[10])] for r in V["orders"]["rows"]] or [["No order lines for the current filters."]]
    same(tag + " order rows", sc["orderRows"], [head] + body)
    if "csv" in sc:
        def cell(v):
            s = str(v)
            return '"' + s.replace('"', '""') + '"' if any(ch in s for ch in '",\n\r') else s
        want_csv = "\r\n".join(",".join(cell(c) for c in r) for r in [head] + [l[:10] + [plain(l[10])] for l in lines]) + "\r\n"
        same(tag + " csv", sc["csv"], want_csv)

    pts = lambda rows: sum(len(r["points"]) for r in rows)
    same(tag + " marks", sc["marks"], {
        "shadedStates": len(V["state"]["rows"]), "bubbles": len(V["state"]["rows"]) + 1,
        "dimStates": sum(1 for s in V["state"]["rows"] if not active(sel, "state", {"state": s["name"]})),
        "dots": pts(V["subcat"]["rows"]), "trendBars": pts(V["trend"]["rows"]), "pressed": w["spec"]["years"],
        "dimRows": {"region": sum(1 for r in V["region"]["rows"] if not any(it.get("region") == r["name"] for it in sel.get("region", [])) and "region" in sel),
                    "category": sum(1 for r in V["category"]["rows"] if not active(sel, "category", {"category": r["name"]})),
                    "segment": sum(1 for r in V["segment"]["rows"] if not active(sel, "segment", {"segment": r["name"]})),
                    "mfr": sum(1 for r in V["mfr"]["rows"] if not active(sel, "mfr", {"mfr": r["name"]}))},
    })

print(f"workbook rows {len(df):,}, total ${Decimal(int(df['u'].sum())) / UNITS:,.4f}; {len(R['scenarios'])} filter scenarios; {compared:,} values compared")
if problems:
    print(f"FAILED: {len(problems)} mismatch(es)")
    for p in problems[:40]:
        print("  " + p)
    sys.exit(1)
print("OK: every embedded, calculated and displayed value matches the workbook")
