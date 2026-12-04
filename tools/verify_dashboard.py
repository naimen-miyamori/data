#!/usr/bin/env python3
"""Independent audit of dashboard.html against the Excel workbook.

    node tools/render_check.mjs dashboard.html /tmp/rendered.json
    python tools/verify_dashboard.py "data/Sample - Superstore.xlsx" /tmp/rendered.json

Shares no code with build_dashboard.py or the page: the workbook is re-read with pandas/openpyxl and every
figure is recomputed in exact decimal arithmetic, then compared with (a) the data embedded in the page,
(b) the numbers the page calculates, and (c) the text the page actually renders, for every combination of years.
"""
import json
import sys
from decimal import Decimal, ROUND_HALF_UP
from itertools import combinations

import pandas as pd

xlsx, rendered_path = sys.argv[1], sys.argv[2]
R = json.load(open(rendered_path, encoding="utf-8"))
DATA = R["data"]
problems: list[str] = []
compared = 0


def same(label, got, want, tol=1e-6):
    """Deep comparison; numbers within tol (dollars or ratio), everything else exact."""
    global compared
    if isinstance(want, dict):
        if not isinstance(got, dict) or set(got) != set(want):
            problems.append(f"{label}: keys differ: {sorted(set(got) ^ set(want)) if isinstance(got, dict) else got}")
            return
        for k in want:
            same(f"{label}.{k}", got[k], want[k], tol)
    elif isinstance(want, (list, tuple)):
        if not isinstance(got, list) or len(got) != len(want):
            problems.append(f"{label}: length {len(got) if isinstance(got, list) else got} != {len(want)}")
            return
        for i, (g, w) in enumerate(zip(got, want)):
            same(f"{label}[{i}]", g, w, tol)
    elif isinstance(want, (Decimal, float)) and not isinstance(want, bool):
        compared += 1
        if not isinstance(got, (int, float)) or abs(Decimal(repr(float(got))) - Decimal(want)) > Decimal(repr(tol)):
            problems.append(f"{label}: page {got!r} != workbook {want}")
    else:
        compared += 1
        if got != want:
            problems.append(f"{label}: page {got!r} != workbook {want!r}")


# ----------------------------------------------------------------------------- workbook, exact decimals
df = pd.read_excel(xlsx, sheet_name="Orders")
assert len(df) == DATA["meta"]["rows"], (len(df), DATA["meta"]["rows"])
df["S"] = [Decimal(repr(float(v))).quantize(Decimal("0.0001")) for v in df["Sales"]]
assert all(abs(float(s) - float(v)) < 1e-9 for s, v in zip(df["S"], df["Sales"])), "Sales has more than 4 decimals"
df["Order Date"] = pd.to_datetime(df["Order Date"])
df["year"] = df["Order Date"].dt.year
df["ym"] = df["Order Date"].dt.strftime("%Y-%m")
df["week"] = (df["Order Date"] - pd.to_timedelta(df["Order Date"].dt.day_of_week, unit="D")).dt.strftime("%Y-%m-%d")
first_word = df["Product Name"].str.split().str[0]
hp = first_word.str.lower().isin(["hp", "hewlett", "hewlett-packard"])
assert (df.loc[first_word == "Hewlett", "Product Name"].str.split().str[1] == "Packard").all()
df["mfr_spelling"] = first_word.where(~hp, "Hewlett-Packard")
df["mfr_key"] = df["mfr_spelling"].str.lower()
spell = df.groupby(["mfr_key", "mfr_spelling"]).size().reset_index(name="n").sort_values(["mfr_key", "n", "mfr_spelling"], ascending=[True, False, True])
df["mfr"] = df["mfr_key"].map(spell.drop_duplicates("mfr_key").set_index("mfr_key")["mfr_spelling"])

YEARS = list(range(int(df["year"].min()), int(df["year"].max()) + 1))
MONTHS = [f"{y}-{m:02d}" for y in YEARS for m in range(1, 13)]
ZERO = Decimal(0)


def dsum(series):
    return sum(series, ZERO)


def cube(keys, period, periods):
    out = {}
    for key, g in df.groupby(keys):
        by = g.groupby(period)["S"].agg(dsum).to_dict()
        assert set(by) <= set(periods)
        out[key] = [by.get(p, ZERO) for p in periods]
    return out


region, category = cube("Region", "ym", MONTHS), cube("Category", "ym", MONTHS)
subcat, segment = cube("Sub-Category", "ym", MONTHS), cube("Segment", "ym", MONTHS)
state = cube("State/Province", "ym", MONTHS)
city = cube(["State/Province", "City"], "year", YEARS)
mfr = cube("mfr", "year", YEARS)
state_info = df.groupby("State/Province")[["Country/Region", "Region"]].agg(lambda s: s.unique().tolist())
assert all(len(v) == 1 for col in state_info for v in state_info[col])
sub_cat = df.groupby("Sub-Category")["Category"].agg(lambda s: s.unique().tolist())
weekly = df.groupby("week")["S"].agg(dsum).to_dict()
TOTAL = dsum(df["S"])

# ---- (a) data embedded in the page
same("meta.total", DATA["meta"]["total"], TOTAL)
same("meta.firstOrder", DATA["meta"]["firstOrder"], df["Order Date"].min().strftime("%Y-%m-%d"))
same("meta.lastOrder", DATA["meta"]["lastOrder"], df["Order Date"].max().strftime("%Y-%m-%d"))
same("meta.countries", DATA["meta"]["countries"], {k: int(v) for k, v in df["Country/Region"].value_counts().items()})
same("years", DATA["years"], YEARS)
same("months", DATA["months"], MONTHS)
for name, got, want in (("region", DATA["region"], region), ("category", DATA["category"], category),
                        ("subcat", DATA["subcat"], subcat), ("segment", DATA["segment"], segment),
                        ("manufacturers", DATA["manufacturers"], mfr)):
    same(f"data.{name}", got, want)
same("data.states", DATA["states"], {s: {"country": state_info.loc[s, "Country/Region"][0], "region": state_info.loc[s, "Region"][0], "m": v}
                                     for s, v in state.items()})
want_cities: dict = {}
for (s, c), v in city.items():
    want_cities.setdefault(s, {})[c] = v
same("data.cities", DATA["cities"], want_cities)
same("data.subcatCategory", DATA["subcatCategory"], {k: v[0] for k, v in sub_cat.items()})
same("data.weekly.dates", [w[0] for w in DATA["weekly"] if w[1] != 0], sorted(weekly))
same("data.weekly.values", {w[0]: w[1] for w in DATA["weekly"] if w[1] != 0}, weekly)
same("data.weekly.total", sum(w[1] for w in DATA["weekly"]), TOTAL)
missing_shapes = sorted(set(state) - set(R["map"]))
if missing_shapes:
    problems.append(f"states without a map shape: {missing_shapes}")


# ----------------------------------------------------------------------------- formatting, written independently
def q(d, places):
    return d.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def full(d):
    return f"${q(d, 2):,}"


def compact(d):
    if d >= Decimal("999950"):
        return f"${q(d / Decimal(10**6), 2)}M"
    if d >= 1000:
        return f"${q(d / Decimal(1000), 1)}K"
    return f"${q(d, 0)}"


def share(part, whole):
    return f"{q(part / whole * 100, 1)}%"


def delta_text(d):
    if d is None:
        return "–"
    pct = q(abs(d) * 100, 1)
    return f"{pct}%" if pct == 0 else ("▲" if d > 0 else "▼") + f"{pct}%"


def month_label(ym):
    return pd.Timestamp(ym + "-01").strftime("%b %Y")


def years_label(sel):
    if len(sel) == 1:
        return str(sel[0])
    return f"{sel[0]} - {sel[-1]}" if sel == list(range(sel[0], sel[-1] + 1)) else ", ".join(map(str, sel))


# ---- (b) + (c) every combination of years
by_combo = {tuple(c["selected"]): c for c in R["combos"]}
all_combos = [list(c) for n in range(1, len(YEARS) + 1) for c in combinations(YEARS, n)]
same("combos rendered", sorted(list(k) for k in by_combo), sorted(all_combos))

for sel in all_combos:
    page, tag = by_combo[tuple(sel)], "[" + years_label(sel) + "]"
    latest = sel[-1]
    prev = latest - 1 if latest - 1 in YEARS else None
    idx = [i for i, m in enumerate(MONTHS) if int(m[:4]) in sel]
    yidx = [y - YEARS[0] for y in sel]

    def of_months(m):
        return sum((m[i] for i in idx), ZERO)

    def of_year(m, y):
        return sum((m[i] for i, mm in enumerate(MONTHS) if int(mm[:4]) == y), ZERO)

    def delta(m):
        if prev is None or of_year(m, prev) <= 0:
            return None
        return of_year(m, latest) / of_year(m, prev) - 1

    def pts(m):
        return [{"i": i, "v": m[i]} for i in idx]

    def first_extreme(m, pick):
        target = pick(m[i] for i in idx)
        i = next(i for i in idx if m[i] == target)
        return {"i": i, "v": m[i]}

    def ranked(items):
        return sorted(items, key=lambda r: (-r["sales"], r["name"]))

    tot_m = [sum((v[i] for v in region.values()), ZERO) for i in range(len(MONTHS))]
    total = of_months(tot_m)
    regs = [{"name": n, "sales": of_months(m), "delta": delta(m), "points": pts(m), "min": first_extreme(m, min), "max": first_extreme(m, max)}
            for n, m in sorted(region.items())]
    cats = ranked([{"name": n, "sales": of_months(m), "share": of_months(m) / total, "delta": delta(m), "points": pts(m), "max": first_extreme(m, max)}
                   for n, m in category.items()])
    subs = ranked([{"name": n, "category": sub_cat[n][0], "sales": of_months(m), "points": pts(m)} for n, m in subcat.items() if of_months(m) > 0])
    segs = [{"name": n, "sales": of_months(m), "share": of_months(m) / total, "delta": delta(m)} for n, m in sorted(segment.items())]
    sts = []
    for n, m in state.items():
        if of_months(m) <= 0:
            continue
        cs = ranked([{"name": c, "sales": sum((v[i] for i in yidx), ZERO)} for (s, c), v in city.items() if s == n and sum((v[i] for i in yidx), ZERO) > 0])
        sts.append({"name": n, "country": state_info.loc[n, "Country/Region"][0], "region": state_info.loc[n, "Region"][0],
                    "sales": of_months(m), "delta": delta(m), "cityCount": len(cs), "topCities": cs[:5]})
    sts = ranked(sts)
    mfrs = ranked([{"name": n, "sales": sum((v[i] for i in yidx), ZERO)} for n, v in mfr.items() if sum((v[i] for i in yidx), ZERO) > 0])
    assert sum((r["sales"] for r in regs), ZERO) == total == sum((s["sales"] for s in sts), ZERO) == sum((m["sales"] for m in mfrs), ZERO)

    # (b) numbers the page calculated
    same(tag + " view", page["view"], {
        "selected": sel, "latest": latest, "prev": prev, "monthIdx": idx,
        "total": {"sales": total, "delta": delta(tot_m)}, "regions": regs, "states": sts, "categories": cats, "subcats": subs,
        "segments": segs, "manufacturers": mfrs[:10], "manufacturerCount": len(mfrs),
        "stateMin": sts[-1]["sales"], "stateMax": sts[0]["sales"],
        "regionMonthMax": max(r["max"]["v"] for r in regs), "categoryMonthMax": max(c["max"]["v"] for c in cats),
        "subcatMonthMax": max(p["v"] for s in subs for p in s["points"]),
    })

    # (c) text on the page
    want = {"showing": years_label(sel), "legend|max": compact(sts[0]["sales"]), "legend|min": compact(sts[-1]["sales"]),
            "dotkey|max": compact(max(p["v"] for s in subs for p in s["points"])), "total|sales": compact(total), "total|share": "(100.0%)", "total|delta": delta_text(delta(tot_m))}
    for r in regs:
        want[f"region|{r['name']}|sales"], want[f"region|{r['name']}|delta"] = compact(r["sales"]), delta_text(r["delta"])
    for i, s in enumerate(sts[:4], 1):
        want[f"state-top|{i}|name"], want[f"state-top|{i}|sales"], want[f"state-top|{i}|delta"] = s["name"], compact(s["sales"]), delta_text(s["delta"])
    for kind, rows in (("category", cats), ("segment", segs)):
        for r in rows:
            want[f"{kind}|{r['name']}|sales"], want[f"{kind}|{r['name']}|share"] = compact(r["sales"]), f"({share(r['sales'], total)})"
            want[f"{kind}|{r['name']}|delta"] = delta_text(r["delta"])
    for r in subs:
        want[f"subcat|{r['name']}|sales"] = compact(r["sales"])
    for i, m in enumerate(mfrs[:10], 1):
        want[f"mfr|{i}|name"], want[f"mfr|{i}|sales"] = m["name"], compact(m["sales"])
    same(tag + " labels", page["checks"], want)

    yy = "Change (no prior year)" if prev is None else f"Change {latest} vs. {prev}"
    reg_names, cat_names, sub_names = [r["name"] for r in regs], [c["name"] for c in cats], [s["name"] for s in subs]
    tables = {
        "TOTAL AND SEGMENTS": [["Segment", "Sales", "Share", yy], ["Grand Total", full(total), "100.0%", delta_text(delta(tot_m))]]
        + [[g["name"], full(g["sales"]), share(g["sales"], total), delta_text(g["delta"])] for g in segs],
        "REGIONS": [["Region", "Sales", yy, "Min month", "Min month sales", "Max month", "Max month sales"]]
        + [[r["name"], full(r["sales"]), delta_text(r["delta"]), month_label(MONTHS[r["min"]["i"]]), full(r["min"]["v"]),
            month_label(MONTHS[r["max"]["i"]]), full(r["max"]["v"])] for r in regs],
        "CATEGORIES": [["Category", "Sales", "Share", yy, "Peak month", "Peak month sales"]]
        + [[c["name"], full(c["sales"]), share(c["sales"], total), delta_text(c["delta"]), month_label(MONTHS[c["max"]["i"]]), full(c["max"]["v"])] for c in cats],
        "SUB-CATEGORIES": [["Sub-Category", "Category", "Sales", "Share"]] + [[s["name"], s["category"], full(s["sales"]), share(s["sales"], total)] for s in subs],
        "TOP 10 MANUFACTURERS": [["Rank", "Manufacturer", "Sales"]] + [[str(i), m["name"], full(m["sales"])] for i, m in enumerate(mfrs[:10], 1)],
        "STATES AND PROVINCES": [["State / Province", "Country", "Region", "Sales", yy, "Cities", "Top city", "Top city sales"]]
        + [[s["name"], s["country"], s["region"], full(s["sales"]), delta_text(s["delta"]), str(s["cityCount"]), s["topCities"][0]["name"],
            full(s["topCities"][0]["sales"])] for s in sts],
        "MONTHLY SALES": [["Month"] + reg_names + cat_names + sub_names]
        + [[month_label(MONTHS[i])] + [full(region[n][i]) for n in reg_names] + [full(category[n][i]) for n in cat_names]
           + [full(subcat[n][i]) for n in sub_names] for i in idx],
    }
    same(tag + " tables", page["tables"], tables)
    same(tag + " marks", page["marks"], {
        "shadedStates": len(sts), "bubbles": len(sts) + 1,   # + 1 bubble in the legend
        "dots": sum(1 for s in subs for p in s["points"] if p["v"] > 0),
        "trendBars": sum(1 for c in cats for p in c["points"] if p["v"] > 0), "pressed": sel,
    })

print(f"workbook rows {len(df):,}, total ${TOTAL:,.4f}; {len(all_combos)} year combinations; {compared:,} values compared")
if problems:
    print(f"FAILED: {len(problems)} mismatch(es)")
    for p in problems[:40]:
        print("  " + p)
    sys.exit(1)
print("OK: every embedded, calculated and displayed value matches the workbook")
