#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
generate_website.py
===================
Builds index.html for the VHHH (Hong Kong International Airport) ADS-B
surface-movement research page.

Folder layout (everything is relative to this script, nothing is hard-coded):

    generate_website.py
    index.html              <- written by this script
    README.md
    figures/                <- the 8 original research figures (never modified)
        vhhh_animated_replay.html        Figure 1  (Leaflet replay)
        Gate_Grouping.jpeg               Figure 2  (gate regions map)
        vhhh_stop_hotspots.html          Figure 3  (Leaflet stop map)
        vhhh_hotspot_lorenz_pareto.html  Figure 4  (Plotly)
        vhhh_rot_ret_utilization.html    Figure 5  (Plotly)
        vhhh_gate_zone_runway_matrix.html Figure 6 (Plotly)
        vhhh_queueing_curves.html        Figure 7  (Plotly)
        vhhh_queueing_curves_norm.html   Figure 8  (Plotly)
    data/                   <- CSV audits that feed the tables
        vhhh_hotspot_lorenz_audit.csv
        vhhh_queueing_audit.csv
        vhhh_queueing_inflection.csv

Usage
-----
    python generate_website.py                      # check files, write index.html
    python generate_website.py --import-from <dir>  # first copy the files out of <dir>
                                                    # (tolerates "name (1).html" and hash-prefixed names)
    python generate_website.py --check              # only verify that the files exist

Python 3.8+, standard library only. Figures are referenced by relative path
(figures/<name>), so the folder works when opened locally and on GitHub Pages.
The two Leaflet maps (Figures 1 and 3) load map tiles from the internet.
"""
from __future__ import annotations

import argparse
import csv
import datetime as _dt
import html
import json
import re
import shutil
import sys
from pathlib import Path

# ----------------------------------------------------------------------------
# CONFIG
# ----------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parent
FIG_DIR = ROOT / "figures"
DATA_DIR = ROOT / "data"
OUTPUT = ROOT / "index.html"

AUTHOR_NAME = "Shlok Misra"
AUTHOR_TITLE = "PhD Student in Industrial and Systems Engineering"
AUTHOR_AFFILIATION = "The Hong Kong Polytechnic University"
AI_TOOLS = ["Claude (Anthropic)", "Google Antigravity", "Google Gemini"]

# key -> (figure number, file name inside figures/, kind)
# To add another figure, append a row here, add the file, and put a
# {{IFRAME:key:height}}, {{PLOTLY:key}} or {{IMG:key}} token in PAGE_TEMPLATE.
FIGURES = {
    "replay":      (1, "vhhh_animated_replay.html",            "leaflet"),
    "gate_image":  (2, "Gate_Grouping.jpeg",                   "image"),
    "hotspot_map": (3, "vhhh_stop_hotspots.html",              "leaflet"),
    "lorenz":      (4, "vhhh_hotspot_lorenz_pareto.html",      "plotly"),
    "rot":         (5, "vhhh_rot_ret_utilization.html",        "plotly"),
    "matrix":      (6, "vhhh_gate_zone_runway_matrix.html",    "plotly"),
    "qraw":        (7, "vhhh_queueing_curves.html",            "plotly"),
    "qnorm":       (8, "vhhh_queueing_curves_norm.html",       "plotly"),
}
DATA_FILES = {
    "lorenz_csv":  "vhhh_hotspot_lorenz_audit.csv",
    "audit_csv":   "vhhh_queueing_audit.csv",
    "inflect_csv": "vhhh_queueing_inflection.csv",
}
OPTIONAL_DATA = {"tests_json": "vhhh_hypothesis_tests.json"}   # used only if present
PLOTLY_PAD_PX = 24      # iframe body margin around a Plotly figure


def fig_path(key):
    return FIG_DIR / FIGURES[key][1]


def data_path(key):
    return DATA_DIR / DATA_FILES[key]


# ----------------------------------------------------------------------------
# File checks and import
# ----------------------------------------------------------------------------
def _norm(name: str) -> str:
    """Lower-case file name without an 8-hex-digit upload prefix or a ' (1)' copy suffix."""
    n = re.sub(r"^[0-9a-f]{8}-", "", name.lower())
    return re.sub(r"\s*\(\d+\)(?=\.[^.]+$)", "", n)


def import_files(src: Path):
    """Copy the figure and data files out of `src` into figures/ and data/ under their exact names."""
    if not src.is_dir():
        sys.exit(f"[error] --import-from folder not found: {src}")
    FIG_DIR.mkdir(exist_ok=True)
    DATA_DIR.mkdir(exist_ok=True)
    cands = [p for p in src.rglob("*") if p.is_file()]
    targets = [(FIG_DIR / f, f) for _, f, _ in FIGURES.values()]
    targets += [(DATA_DIR / f, f) for f in DATA_FILES.values()]
    targets += [(DATA_DIR / f, f) for f in OPTIONAL_DATA.values()]
    for dest, canon in targets:
        hits = [p for p in cands if _norm(p.name) == canon.lower()]
        if not hits and canon.lower().startswith("gate_grouping"):
            hits = [p for p in cands if "gate_grouping" in p.name.lower()
                    and p.suffix.lower() in (".jpeg", ".jpg", ".png")]
        if hits:
            best = sorted(hits, key=lambda p: (len(p.name), str(p)))[0]
            if best.resolve() != dest.resolve():
                shutil.copyfile(best, dest)
            print(f"  imported {canon}  <-  {best.name}")


def verify_inputs() -> bool:
    ok = True
    print(f"Checking the {len(FIGURES)} figure files in {FIG_DIR.name}/ ...")
    for key, (num, fname, _kind) in sorted(FIGURES.items(), key=lambda kv: kv[1][0]):
        p = FIG_DIR / fname
        good = p.is_file() and p.stat().st_size > 0
        ok &= good
        print(f"  [{'ok' if good else 'MISSING'}] Figure {num}: figures/{fname}")
    print(f"Checking the {len(DATA_FILES)} CSV files in {DATA_DIR.name}/ ...")
    for key, fname in DATA_FILES.items():
        good = (DATA_DIR / fname).is_file()
        ok &= good
        print(f"  [{'ok' if good else 'MISSING'}] data/{fname}")
    return ok


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def esc(x) -> str:
    return html.escape(str(x), quote=True)


def read_csv(path):
    if path is None or not Path(path).is_file():
        return []
    with open(path, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def fnum(v, default=float("nan")):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def plotly_height(path: Path) -> int:
    """Height (px) the figure was exported with: layout.height of its Plotly.newPlot call."""
    s = path.read_text(encoding="utf-8")
    i = s.find("Plotly.newPlot(")
    if i < 0:
        return 600
    pos, dec, objs = i + len("Plotly.newPlot("), json.JSONDecoder(), []
    try:
        for _ in range(4):
            while pos < len(s) and s[pos] in " \t\r\n,":
                pos += 1
            if s[pos] == ")":
                break
            obj, pos = dec.raw_decode(s, pos)
            objs.append(obj)
        return int(objs[2].get("height", 560))
    except Exception:
        m = re.search(r'<div style="height:(\d+)px', s)
        return int(m.group(1)) if m else 600


# ----------------------------------------------------------------------------
# Tables (rebuilt from the CSV files)
# ----------------------------------------------------------------------------
def html_table(headers, rows, cls="", numeric_from=1):
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = []
    for r in rows:
        tds = []
        for j, c in enumerate(r):
            klass = ' class="num"' if j >= numeric_from else ""
            tds.append(f"<td{klass}>{c if isinstance(c, _Raw) else esc(c)}</td>")
        body.append("<tr>" + "".join(tds) + "</tr>")
    return f'<div class="tablewrap"><table class="{cls}"><thead><tr>{th}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


class _Raw(str):
    """Marks a string that is already HTML."""


def fmt(v, nd=1):
    return "–" if v != v else f"{v:,.{nd}f}"


def table_hotspots(rows, top=8):
    if not rows:
        return ""
    tot = sum(fnum(r["total_stop_s"]) for r in rows)
    out, cum = [], 0.0
    for rank, r in enumerate(rows[:top], 1):
        s = fnum(r["total_stop_s"])
        cum += s
        out.append([rank, f"#{r['hotspot_id']}", f"{int(fnum(r['n_stops'])):,}", fmt(s / 3600, 1),
                    fmt(fnum(r["median_stop_s"]), 0), fmt(fnum(r["max_stop_s"]), 0),
                    r["dominant_zone"], f"{s / tot * 100:.1f}%", f"{cum / tot * 100:.1f}%"])
    return html_table(["Rank", "Hotspot", "Stops", "Stop time (aircraft-h)", "Median stop (s)",
                       "Longest stop (s)", "Dominant zone", "Share", "Cumulative"], out, numeric_from=2)


def table_audit(rows):
    if not rows:
        return ""
    out = [[r["route_cluster"], int(fnum(r["n_bin"])), int(fnum(r["n"])), fmt(fnum(r["med_dist_km"]), 2),
            fmt(fnum(r["p10_min"]), 2), fmt(fnum(r["p50_min"]), 2), fmt(fnum(r["p90_min"]), 2),
            fmt(fnum(r["med_excess_min"]), 2), fmt(fnum(r["med_pace_min_km"]), 2)] for r in rows]
    return html_table(["Corridor", "Load bin", "Flights", "Median distance (km)", "P10 (min)", "P50 (min)",
                       "P90 (min)", "Median excess (min)", "Median pace (min/km)"], out, numeric_from=1)


def corridor_summary(audit, infl):
    """Derived table: per corridor, n-weighted pace and the inflection reading."""
    if not infl:
        return ""
    by = {}
    for r in audit:
        by.setdefault(r["route_cluster"], []).append(r)
    out = []
    for r in infl:
        rc = r["route_cluster"]
        bins = by.get(rc, [])
        w = sum(fnum(b["n"]) for b in bins)
        pace = (sum(fnum(b["n"]) * fnum(b["med_pace_min_km"]) for b in bins) / w) if w else float("nan")
        kt = 60.0 / pace / 1.852 if pace == pace and pace > 0 else float("nan")
        p50 = [fnum(b["p50_min"]) for b in bins]
        infl_v = fnum(r.get("inflection_n_ground"))
        if infl_v != infl_v:
            reading = "No inflection: P50 stays within 1.5x of P10"
        elif infl_v == 0:
            reading = "Triggered at the lowest load bin"
        else:
            reading = f"First triggered at {int(infl_v)}+ aircraft on the ground"
        op, rwy = rc.split("_")[0], rc.split("_")[1]
        out.append([rc, op, rwy, int(fnum(r["n_flights"])), fmt(fnum(r["med_dist_km"]), 2),
                    (f"{min(p50):.1f}-{max(p50):.1f}" if p50 else "–"), fmt(pace, 2), fmt(kt, 1), reading])
    return html_table(["Corridor", "Operation", "Runway", "Flights", "Median distance (km)", "P50 range (min)",
                       "Mean pace (min/km)", "Mean taxi speed (kt)", "Inflection proxy"], out, numeric_from=3)


def table_tests(path):
    if path is None:
        return ""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return ""
    rows = []
    for name, d in data.items():
        if isinstance(d, dict):
            for k, v in d.items():
                if isinstance(v, (int, float, str)):
                    rows.append([name, k, f"{v:.4g}" if isinstance(v, float) else v])
    if not rows:
        return ""
    return ('<h4>Hypothesis tests exported by the pipeline</h4>'
            + html_table(["Test", "Quantity", "Value"], rows, numeric_from=2))


# ---- Hero drawing -----------------------------------------------------------

# ----------------------------------------------------------------------------
# Static content
# ----------------------------------------------------------------------------
FOUNDATIONS_ROWS = [
    ["Projection", "Latitude and longitude are converted to east and north metres around 22.3080°N, 113.9185°E, then rotated by the runway bearing of 73.6° into an along-runway coordinate s and a cross-track coordinate d. The three runway centrelines sit at d = +1,490 m (07L/25R), 0 m (07C/25C) and −980 m (07R/25L)."],
    ["Segmentation", "Records are split into trajectories per aircraft whenever the time gap exceeds 90 s or time runs backwards. Trajectories need at least 8 fixes and 45 s."],
    ["Kinematics", "Speed is the reported ground speed when it exceeds 0.5 m/s and the speed implied by successive positions otherwise, smoothed with a 5-point centred rolling median. The taxi phase uses on-ground fixes at 35 kt or less; faster roll-out fixes are kept only for runway classification."],
    ["Runway and operation", "Each trajectory is scored against the three runway corridors (±75 m plus a 45 m tolerance). The runway end (07 or 25) comes from the median heading against 73.6° or 253.6°. Arrival or departure is decided from the altitude trend (more than 150 m), then from the speed trend, then from on-ground transitions, then from geometry."],
    ["Runway occupancy", "ROT is the time between the first and last fix within ±95 m of the runway centreline; for arrivals, the exit position is the along-track coordinate of the last such fix."],
]
ZONE_RULES_ROWS = [
    ["1", "DBSCAN label −1 (no dense cluster)", "Unassigned / Remote"],
    ["2", "d > 650 m", "3RS North / Remote Stands"],
    ["3", "d < −1,090 m", "South Cargo Apron"],
    ["4", "−1,090 m ≤ d < −450 m", "South Cargo Apron if s > 1,200 m, otherwise South-West / Business Apron"],
    ["5", "d ≥ −450 m and s < 400 m", "Midfield / West Apron"],
    ["6", "400 m ≤ s < 1,200 m", "Midfield / West Concourse"],
    ["7", "s ≥ 1,200 m", "T1 North if d ≥ 80 m; T1 South if d ≤ −260 m; otherwise T1 West"],
]
ROT_ROWS = [
    ["07L/25R", "248", "23.0", "60.3", "6", "26.5"],
    ["07C/25C", "338", "47.0", "136.3", "208", "42.0"],
    ["07R/25L", "102", "50.0", "128.3", "37", "41.0"],
]


def static_table(headers, rows, cls=""):
    return html_table(headers, rows, cls=cls, numeric_from=99)


# ----------------------------------------------------------------------------
# Build
# ----------------------------------------------------------------------------


HERO_HTML = r'''<header class="hero">
  <div class="hero-in">
    <h1>Surface Movement at Hong Kong International Airport: Gate Grouping, Taxi-Route Clustering and Congestion Diagnostics from ADS-B Data</h1>
    <p class="deck">ADS-B state vectors from the OpenSky Network, 1 to 5 December 2026, used to locate where aircraft start and end their ground movement, which taxi corridors they use, and where time is lost on the way to and from the three runways.</p>
    <p class="byline"><strong>Shlok Misra</strong><span>PhD Student in Industrial and Systems Engineering, The Hong Kong Polytechnic University</span></p>
    <svg class="hero-svg" viewBox="0 0 1100 320" role="img" aria-label="Dataset summary metrics and hourly distribution of 5,519 surface trajectories at Hong Kong International Airport">
  <defs>
    <pattern id="g" width="40" height="40" patternUnits="userSpaceOnUse">
      <path d="M40 0H0V40" fill="none" stroke="#14202B" stroke-opacity=".06" stroke-width="1"/>
    </pattern>
  </defs>
  <rect width="1100" height="320" fill="url(#g)"/>

  <!-- Top KPI Strip (4 cards) -->
  <g transform="translate(40,18)">
    <!-- Card 1 -->
    <rect x="0" y="0" width="242" height="76" rx="3" fill="#F8FAFC" stroke="#C5CED6" stroke-width="1"/>
    <rect x="0" y="0" width="5" height="76" rx="1" fill="#F5C400"/>
    <text x="16" y="21" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="700" letter-spacing=".04em" fill="#53606D">SURFACE TRAJECTORIES</text>
    <text x="16" y="51" font-family="Barlow Condensed, sans-serif" font-size="32" font-weight="700" fill="#14202B">5,519</text>
    <text x="16" y="67" font-family="Source Serif 4, serif" font-size="12.5" fill="#53606D">872,353 ADS-B state vectors</text>

    <!-- Card 2 -->
    <rect x="259" y="0" width="242" height="76" rx="3" fill="#F8FAFC" stroke="#C5CED6" stroke-width="1"/>
    <rect x="259" y="0" width="5" height="76" rx="1" fill="#14202B"/>
    <text x="275" y="21" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="700" letter-spacing=".04em" fill="#53606D">UNIQUE FLEET &amp; CALLSIGNS</text>
    <text x="275" y="51" font-family="Barlow Condensed, sans-serif" font-size="32" font-weight="700" fill="#14202B">1,114 <tspan font-size="18" font-weight="500" fill="#53606D">airframes</tspan></text>
    <text x="275" y="67" font-family="Source Serif 4, serif" font-size="12.5" fill="#53606D">1,714 distinct flight callsigns</text>

    <!-- Card 3 -->
    <rect x="518" y="0" width="242" height="76" rx="3" fill="#F8FAFC" stroke="#C5CED6" stroke-width="1"/>
    <rect x="518" y="0" width="5" height="76" rx="1" fill="#1E5AA8"/>
    <text x="534" y="21" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="700" letter-spacing=".04em" fill="#53606D">MEDIAN TAXI DURATION</text>
    <text x="534" y="51" font-family="Barlow Condensed, sans-serif" font-size="32" font-weight="700" fill="#14202B">11.1 min</text>
    <text x="534" y="67" font-family="Source Serif 4, serif" font-size="12.5" fill="#53606D">IQR 6.6–14.9 min · median 2.80 km</text>

    <!-- Card 4 -->
    <rect x="777" y="0" width="243" height="76" rx="3" fill="#F8FAFC" stroke="#C5CED6" stroke-width="1"/>
    <rect x="777" y="0" width="5" height="76" rx="1" fill="#3B4654"/>
    <text x="793" y="21" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="700" letter-spacing=".04em" fill="#53606D">MEDIAN TAXI SPEED &amp; STOPS</text>
    <text x="793" y="51" font-family="Barlow Condensed, sans-serif" font-size="32" font-weight="700" fill="#14202B">8.1 kt</text>
    <text x="793" y="67" font-family="Source Serif 4, serif" font-size="12.5" fill="#53606D">254 stops · 113 conflict holds (2.0%)</text>
  </g>

  <!-- Chart Section Header -->
  <text x="40" y="114" font-family="Barlow Condensed, sans-serif" font-size="15" font-weight="700" letter-spacing=".03em" fill="#14202B">HOURLY DISTRIBUTION OF CAPTURED SURFACE TRAJECTORIES (ALL 5,519 TRACKS BY START HOUR)</text>
  <g transform="translate(815,103)">
    <rect x="0" y="0" width="12" height="12" rx="1.5" fill="#14202B"/>
    <rect x="0" y="0" width="12" height="2.5" fill="#F5C400"/>
    <text x="17" y="10.5" font-family="Source Serif 4, serif" font-size="12" fill="#53606D">Peak waves (≥270/hr)</text>
    <rect x="148" y="0" width="12" height="12" rx="1.5" fill="#64748B"/>
    <text x="165" y="10.5" font-family="Source Serif 4, serif" font-size="12" fill="#53606D">Off-peak</text>
  </g>

  <!-- Bars -->
  <line x1="40" y1="224.5" x2="1060" y2="224.5" stroke="#14202B" stroke-opacity=".08" stroke-width="1" stroke-dasharray="3 3"/><text x="34" y="228.5" text-anchor="end" font-family="Barlow Condensed, sans-serif" font-size="12" fill="#53606D">100</text><line x1="40" y1="188.9" x2="1060" y2="188.9" stroke="#14202B" stroke-opacity=".08" stroke-width="1" stroke-dasharray="3 3"/><text x="34" y="192.9" text-anchor="end" font-family="Barlow Condensed, sans-serif" font-size="12" fill="#53606D">200</text><line x1="40" y1="153.4" x2="1060" y2="153.4" stroke="#14202B" stroke-opacity=".08" stroke-width="1" stroke-dasharray="3 3"/><text x="34" y="157.4" text-anchor="end" font-family="Barlow Condensed, sans-serif" font-size="12" fill="#53606D">300</text><rect x="40.0" y="180.8" width="36.8" height="79.2" rx="2" fill="#64748B"/><text x="58.4" y="175.8" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">223</text><text x="58.4" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">00</text><rect x="82.8" y="191.4" width="36.8" height="68.6" rx="2" fill="#64748B"/><text x="101.1" y="186.4" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">193</text><text x="101.1" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">01</text><rect x="125.5" y="216.7" width="36.8" height="43.3" rx="2" fill="#64748B"/><text x="143.9" y="211.7" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">122</text><text x="143.9" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">02</text><rect x="168.2" y="216.7" width="36.8" height="43.3" rx="2" fill="#64748B"/><text x="186.6" y="211.7" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">122</text><text x="186.6" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">03</text><rect x="211.0" y="206.0" width="36.8" height="54.0" rx="2" fill="#64748B"/><text x="229.4" y="201.0" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">152</text><text x="229.4" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">04</text><rect x="253.8" y="213.5" width="36.8" height="46.5" rx="2" fill="#64748B"/><text x="272.1" y="208.5" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">131</text><text x="272.1" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">05</text><rect x="296.5" y="199.6" width="36.8" height="60.4" rx="2" fill="#64748B"/><text x="314.9" y="194.6" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">170</text><text x="314.9" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">06</text><rect x="339.2" y="186.8" width="36.8" height="73.2" rx="2" fill="#64748B"/><text x="357.6" y="181.8" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">206</text><text x="357.6" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">07</text><rect x="382.0" y="134.2" width="36.8" height="125.8" rx="2" fill="#14202B"/><rect x="382.0" y="134.2" width="36.8" height="3" fill="#F5C400"/><text x="400.4" y="129.2" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="700" fill="#14202B">354</text><text x="400.4" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">08</text><rect x="424.8" y="134.9" width="36.8" height="125.1" rx="2" fill="#14202B"/><rect x="424.8" y="134.9" width="36.8" height="3" fill="#F5C400"/><text x="443.1" y="129.9" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="700" fill="#14202B">352</text><text x="443.1" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">09</text><rect x="467.5" y="151.3" width="36.8" height="108.7" rx="2" fill="#14202B"/><rect x="467.5" y="151.3" width="36.8" height="3" fill="#F5C400"/><text x="485.9" y="146.3" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="700" fill="#14202B">306</text><text x="485.9" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">10</text><rect x="510.2" y="159.5" width="36.8" height="100.5" rx="2" fill="#14202B"/><rect x="510.2" y="159.5" width="36.8" height="3" fill="#F5C400"/><text x="528.6" y="154.5" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="700" fill="#14202B">283</text><text x="528.6" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">11</text><rect x="553.0" y="170.5" width="36.8" height="89.5" rx="2" fill="#64748B"/><text x="571.4" y="165.5" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">252</text><text x="571.4" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">12</text><rect x="595.8" y="174.0" width="36.8" height="86.0" rx="2" fill="#64748B"/><text x="614.1" y="169.0" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">242</text><text x="614.1" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">13</text><rect x="638.5" y="184.3" width="36.8" height="75.7" rx="2" fill="#64748B"/><text x="656.9" y="179.3" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">213</text><text x="656.9" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">14</text><rect x="681.2" y="178.6" width="36.8" height="81.4" rx="2" fill="#64748B"/><text x="699.6" y="173.6" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">229</text><text x="699.6" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">15</text><rect x="724.0" y="175.1" width="36.8" height="84.9" rx="2" fill="#64748B"/><text x="742.4" y="170.1" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">239</text><text x="742.4" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">16</text><rect x="766.8" y="179.4" width="36.8" height="80.6" rx="2" fill="#64748B"/><text x="785.1" y="174.4" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">227</text><text x="785.1" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">17</text><rect x="809.5" y="182.9" width="36.8" height="77.1" rx="2" fill="#64748B"/><text x="827.9" y="177.9" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">217</text><text x="827.9" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">18</text><rect x="852.2" y="163.0" width="36.8" height="97.0" rx="2" fill="#14202B"/><rect x="852.2" y="163.0" width="36.8" height="3" fill="#F5C400"/><text x="870.6" y="158.0" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="700" fill="#14202B">273</text><text x="870.6" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">19</text><rect x="895.0" y="165.1" width="36.8" height="94.9" rx="2" fill="#64748B"/><text x="913.4" y="160.1" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">267</text><text x="913.4" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">20</text><rect x="937.8" y="162.7" width="36.8" height="97.3" rx="2" fill="#14202B"/><rect x="937.8" y="162.7" width="36.8" height="3" fill="#F5C400"/><text x="956.1" y="157.7" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="700" fill="#14202B">274</text><text x="956.1" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">21</text><rect x="980.5" y="174.4" width="36.8" height="85.6" rx="2" fill="#64748B"/><text x="998.9" y="169.4" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">241</text><text x="998.9" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">22</text><rect x="1023.2" y="177.9" width="36.8" height="82.1" rx="2" fill="#64748B"/><text x="1041.6" y="172.9" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="12" font-weight="500" fill="#14202B">231</text><text x="1041.6" y="276" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" fill="#53606D">23</text><line x1="40" y1="260" x2="1060" y2="260" stroke="#14202B" stroke-width="1.2"/>

  <text x="550" y="298" text-anchor="middle" font-family="Barlow Condensed, sans-serif" font-size="13" font-weight="600" letter-spacing=".05em" fill="#53606D">HOUR OF DAY (00:00 – 23:59)</text>
</svg>
    <p class="hero-note">Summary across all 5,519 segmented surface trajectories in VHHH_Aircraft.csv (872,353 position reports across 1,114 unique ICAO24 airframes). Highlighted bars indicate peak traffic waves (08:00–11:59 and 19:00–21:59).</p>
  </div>
</header>'''


PAGE_TITLE = 'Surface Movement at Hong Kong International Airport: Gate Grouping, Taxi-Route Clustering and Congestion Diagnostics from ADS-B Data'


PAGE_TEMPLATE = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{PAGE_TITLE}}</title>
<meta name="description" content="Gate grouping, taxi-route clustering and congestion diagnostics for Hong Kong International Airport (VHHH) from OpenSky ADS-B data, 1-5 December 2026.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Barlow+Condensed:wght@500;600;700&family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;0,8..60,700;1,8..60,400&display=swap" rel="stylesheet">
<style>
:root{
  --paper:#EDF1F3; --paper2:#E2E8EC; --ink:#14202B; --muted:#53606D; --rule:#C5CED6;
  --asphalt:#3B4654; --sign:#F5C400; --signink:#14202B; --edge:#1E5AA8; --edge-soft:#DCE8F5;
  --plate:#0E1620; --plate2:#16212E; --plate-line:#27364A; --warn:#8A4B00; --warn-bg:#FBF1DC;
  --display:"Barlow Condensed","Arial Narrow","Helvetica Neue",Arial,sans-serif;
  --text:"Source Serif 4",Georgia,"Times New Roman",serif;
}
*{box-sizing:border-box}
html{scroll-behavior:smooth;scroll-padding-top:20px}
body{margin:0;background:var(--paper);color:var(--ink);font:400 18px/1.72 var(--text);-webkit-font-smoothing:antialiased}
a{color:var(--edge);text-underline-offset:3px}
a:focus-visible,button:focus-visible,summary:focus-visible,iframe:focus-visible{outline:3px solid var(--edge);outline-offset:2px}
code{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.82em;background:var(--paper2);padding:.08em .35em;border-radius:3px}
#progress{position:fixed;top:0;left:0;height:3px;width:0;background:var(--sign);z-index:60}

/* ---------- hero ---------- */
.hero{border-bottom:1px solid var(--rule);background:linear-gradient(180deg,#F4F7F8 0%,var(--paper) 100%)}
.hero-in{max-width:1280px;margin:0 auto;padding:56px 28px 28px;display:grid;grid-template-columns:minmax(0,1fr);gap:8px}
.hero h1{font:600 clamp(36px,5.4vw,66px)/1.02 var(--display);letter-spacing:-.005em;margin:0 0 6px;max-width:19ch}
.hero .deck{font:400 clamp(18px,1.7vw,21px)/1.55 var(--text);color:var(--muted);max-width:62ch;margin:10px 0 22px}
.byline{display:flex;flex-wrap:wrap;align-items:baseline;gap:4px 28px;margin:0 0 4px}
.byline strong{font:600 26px/1.2 var(--display)}
.byline span{color:var(--muted);font-size:16.5px}
.hero-svg{width:100%;height:auto;display:block;margin-top:14px}
.hero-svg .sg{font:700 13px var(--display);fill:#F5C400;letter-spacing:.04em}
.hero-svg .an-h{font:600 21px var(--display);fill:#14202B}
.hero-svg .an-b{font:400 15px var(--text);fill:#2B3946}
.hero-svg .an-n{font:700 17px var(--display);fill:#14202B}
.hero-svg .sc{font:500 13px var(--display);fill:#14202B}
.hero-note{font-size:14.5px;color:var(--muted);margin:2px 0 0;max-width:80ch}

/* ---------- layout ---------- */
.layout{max-width:1280px;margin:0 auto;padding:0 28px;display:grid;grid-template-columns:232px minmax(0,1fr);gap:0 64px}
.rail{position:sticky;top:0;align-self:start;padding:36px 0}
.rail ol{list-style:none;margin:0;padding:0 0 0 17px;position:relative}
.rail ol::before{content:"";position:absolute;left:0;top:4px;bottom:4px;border-left:2px dashed #9AA7B3}
.rail li{margin:0 0 4px;position:relative}
.rail a{display:flex;gap:11px;align-items:center;text-decoration:none;color:var(--muted);font:500 18px/1.2 var(--display);padding:6px 0}
.rail .sign{flex:none}
.rail a:hover{color:var(--ink)}
.rail a.on{color:var(--ink);font-weight:700}
.rail a.on .sign{background:var(--sign);color:var(--signink);border-color:var(--signink)}
.rail ol ol{padding:2px 0 4px 8px}
.rail ol ol::before{display:none}
.rail ol ol a{font-size:16px;padding:3px 0;font-weight:500}
.sign{display:inline-grid;place-items:center;min-width:28px;height:28px;padding:0 6px;background:var(--signink);color:var(--sign);border:2px solid var(--sign);border-radius:3px;font:700 17px/1 var(--display)}
main{min-width:0;padding:30px 0 40px}
section{padding:46px 0 14px;border-top:1px solid var(--rule)}
section:first-of-type{border-top:0;padding-top:16px}
h2{display:flex;align-items:center;gap:14px;font:600 clamp(30px,3.4vw,42px)/1.08 var(--display);margin:0 0 18px;letter-spacing:-.003em}
h2 .sign{height:40px;min-width:40px;font-size:25px;border-width:2.5px}
h3{font:600 27px/1.2 var(--display);margin:36px 0 8px}
h4{font:600 21px/1.25 var(--display);margin:26px 0 6px}
p{margin:0 0 15px}
.prose>p,.prose>ul,.prose>ol,.prose>dl{max-width:68ch}
.lede{font-size:20px;line-height:1.65}
ul,ol.plain{padding-left:1.15em;margin:0 0 16px}
li{margin:0 0 6px}
.eq{background:#fff;border-left:4px solid var(--edge);padding:12px 18px;margin:16px 0 18px;max-width:68ch;font-size:19px;overflow-x:auto;font-style:italic}
.eq small{display:block;font-style:normal;font-size:14.5px;color:var(--muted);margin-top:4px}
.note{border-left:4px solid var(--edge);background:var(--edge-soft);padding:12px 16px;margin:18px 0;max-width:72ch;font-size:16.5px;line-height:1.6}
.note.warn{border-left-color:var(--warn);background:var(--warn-bg)}
.note b:first-child{font-family:var(--display);font-size:18px;font-weight:700}

/* pipeline (a real sequence) */
.flow{list-style:none;margin:22px 0 8px;padding:0;display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:0;counter-reset:s}
.flow li{position:relative;padding:34px 10px 0 0;margin:0;font-size:15px;line-height:1.4;color:var(--muted)}
.flow li::before{counter-increment:s;content:counter(s);position:absolute;top:0;left:0;z-index:1}
.flow li::before{display:grid;place-items:center;width:26px;height:26px;background:var(--signink);color:var(--sign);border:2px solid var(--sign);border-radius:3px;font:700 16px var(--display)}
.flow li::after{content:"";position:absolute;top:13px;left:30px;right:6px;border-top:2px dashed #9AA7B3}
.flow li:last-child::after{display:none}
.flow b{display:block;color:var(--ink);font:600 18px/1.2 var(--display);margin-bottom:2px}

/* tables */
.tablewrap{overflow-x:auto;margin:14px 0 22px;border-top:2px solid var(--ink);border-bottom:1px solid var(--ink)}
table{border-collapse:collapse;width:100%;font-size:15.5px;line-height:1.4;font-variant-numeric:tabular-nums}
th{font:600 16px/1.2 var(--display);text-align:left;padding:9px 12px;border-bottom:1px solid var(--ink);white-space:nowrap;vertical-align:bottom}
td{padding:8px 12px;border-bottom:1px solid var(--rule);vertical-align:top}
tr:last-child td{border-bottom:0}
td.num{text-align:right}
th:not(:first-child){text-align:left}
td.num{text-align:left}
table.rules td:first-child{white-space:nowrap}
details{margin:12px 0 22px}
summary{cursor:pointer;font:600 19px var(--display);padding:6px 0}

/* figures */
figure.fig{margin:28px 0 8px;padding:0}
.fig-head{display:flex;align-items:center;gap:12px;margin-bottom:8px}
.fig-tag{background:var(--signink);color:var(--sign);border:2px solid var(--sign);border-radius:3px;padding:2px 10px;font:700 17px/1.3 var(--display);white-space:nowrap}
.fig-head h4{margin:0;font-size:22px}
.plate{background:var(--plate);border:1px solid var(--plate-line);border-radius:3px;position:relative;overflow:hidden}
.plate .plot{width:100%}
.plate.light{background:#fff}
.plate iframe{display:block;width:100%;height:100%;border:0;background:#0b101b}
.plate img{display:block;width:100%;height:auto;cursor:zoom-in}
.fs{position:absolute;right:10px;bottom:10px;z-index:5;background:var(--plate2);color:#E6EDF3;border:1px solid var(--plate-line);border-radius:3px;padding:5px 10px;font:600 15px var(--display);cursor:pointer}
.fs:hover{background:#22344A}
figcaption{font-size:15px;line-height:1.55;color:var(--muted);margin-top:8px;max-width:84ch}
.missing{padding:28px;color:#E6EDF3;font:16px/1.5 var(--text)}
.missing code{background:#22344A;color:#E6EDF3}
.facts{display:flex;flex-wrap:wrap;gap:6px 30px;margin:14px 0 0;padding:12px 0;border-top:1px solid var(--rule);border-bottom:1px solid var(--rule)}
.facts div{font-size:15.5px;line-height:1.35;color:var(--muted)}
.facts b{display:block;font:700 27px/1.1 var(--display);color:var(--ink)}
.guide{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));margin:18px 0 10px}
.guide>div{padding:0 22px 0 0}
.guide>div+div{padding-left:22px;border-left:1px solid var(--rule)}
.guide h5{font:600 21px/1.2 var(--display);margin:0 0 6px}
.guide p{font-size:16.5px;line-height:1.62;margin-bottom:10px}
.guide ul{font-size:16.5px;line-height:1.55}

/* take-aways */
.take{margin:0 0 6px;padding:0;list-style:none;counter-reset:t}
.take>li{position:relative;padding:20px 0 14px 62px;border-top:1px solid var(--rule);margin:0;max-width:78ch}
.take>li::before{counter-increment:t;content:counter(t);position:absolute;left:0;top:22px;display:grid;place-items:center;width:40px;height:40px;background:var(--signink);color:var(--sign);border:2.5px solid var(--sign);border-radius:3px;font:700 25px var(--display)}
.take h4{margin:0 0 4px;font-size:25px;line-height:1.2}
.take p{margin:0 0 8px}
.cols2{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:0 44px;max-width:1000px}
.refs{font-size:15.5px;line-height:1.55;max-width:84ch}
.refs li{margin-bottom:8px}
footer{border-top:1px solid var(--ink);margin-top:40px;padding:22px 0 60px;color:var(--muted);font-size:15px}
.zoom{position:fixed;inset:0;background:rgba(10,16,24,.92);z-index:100;display:none;place-items:center;padding:18px;cursor:zoom-out}
.zoom.on{display:grid}
.zoom img{max-width:100%;max-height:100%}

@media (max-width:1060px){
  .layout{grid-template-columns:minmax(0,1fr);padding:0 18px}
  .rail{position:sticky;top:0;z-index:50;background:var(--paper);padding:8px 0;border-bottom:1px solid var(--rule);margin:0 -18px;padding-inline:18px}
  .rail ol{display:flex;gap:4px 16px;overflow-x:auto;padding:0}
  .rail ol::before{display:none}
  .rail ol ol{display:none}
  .rail a{white-space:nowrap}
  .guide{grid-template-columns:minmax(0,1fr)}
  .guide>div,.guide>div+div{padding:0 0 14px;border-left:0}
  .flow{grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 0}
  .flow li::after{display:none}
  .cols2{grid-template-columns:minmax(0,1fr)}
  .hero-in{padding:34px 18px 20px}
}
@media (max-width:640px){
  body{font-size:17px}
  .hero-svg .an-b{font-size:17px}
  .fig-head{flex-wrap:wrap}
}
@media print{.rail,#progress,.fs{display:none}.layout{display:block}section{break-inside:avoid-page}}
</style>
</head>
<body>
<div id="progress"></div>

{{HERO}}

<div class="layout">
<nav class="rail" aria-label="Sections">
  <ol>
    <li><a href="#overview"><span class="sign">1</span>Data and objectives</a></li>
    <li><a href="#replay"><span class="sign">2</span>Traffic replay</a></li>
    <li><a href="#gates"><span class="sign">3</span>Gate grouping</a></li>
    <li><a href="#routes"><span class="sign">4</span>Route clusters</a></li>
    <li><a href="#results"><span class="sign">5</span>Statistical results</a>
      <ol>
        <li><a href="#r-stops">Stops and conflicts</a></li>
        <li><a href="#r-lorenz">Hotspot concentration</a></li>
        <li><a href="#r-rot">Runway occupancy and exits</a></li>
        <li><a href="#r-matrix">Gate zone by runway</a></li>
        <li><a href="#r-queue">Taxi time versus load</a></li>
      </ol></li>
    <li><a href="#limits"><span class="sign">6</span>Limitations</a></li>
    <li><a href="#takeaways"><span class="sign">7</span>Key take-aways</a></li>
    <li><a href="#ai"><span class="sign">8</span>AI acknowledgement</a></li>
  </ol>
</nav>

<main>

<!-- ======================= 1 ======================= -->
<section id="overview" class="prose">
  <h2><span class="sign">1</span>Data source and objectives</h2>
  <p class="lede">This project studies how aircraft move on the surface at Hong Kong International Airport (ICAO code VHHH) under the three-runway system (3RS), using only publicly receivable ADS-B broadcasts.</p>
  <p><b>Data.</b> The records are ADS-B state vectors from the <a href="https://opensky-network.org" target="_blank" rel="noopener">OpenSky Network</a>, a community-operated network of 1090 MHz receivers. They were retrieved for 1 to 5 December 2026 from OpenSky's historical database through its Trino interface, under an academic licence. Each state vector carries the aircraft's ICAO 24-bit address, callsign, timestamp, latitude and longitude, ground speed, track, barometric altitude and an on-ground flag. Times are shown in Hong Kong Time (UTC+8).</p>
  <p><b>Objectives.</b> The analysis, written in Python (pandas, NumPy, SciPy, scikit-learn, Plotly, Folium), answers five questions about the airfield surface:</p>
  <ul>
    <li>Where do flights begin and end their ground movement, and can those places be grouped into gate regions without a stand database?</li>
    <li>Which taxi corridors connect each gate region with each runway end?</li>
    <li>Where do aircraft stop, for how long, and is that delay spread evenly or concentrated?</li>
    <li>How long do aircraft occupy each runway, and which exits do arrivals use?</li>
    <li>Does taxi time rise with the number of aircraft on the ground?</li>
  </ul>
  <p>The work follows the sequence below. Sections 3 and 4 explain the grouping and clustering steps in detail; Section 5 presents each statistical result with its interpretation.</p>
  <ol class="flow">
    <li><b>Project</b>Latitude and longitude to runway-aligned metres</li>
    <li><b>Segment</b>Split tracks into trajectories</li>
    <li><b>Classify</b>Runway, arrival or departure</li>
    <li><b>Group gates</b>Density clustering of apron endpoints</li>
    <li><b>Cluster routes</b>Shape clustering of taxi paths</li>
    <li><b>Detect stops</b>Holds, peers, hotspots</li>
    <li><b>Diagnose</b>ROT, delay, queueing</li>
  </ol>
</section>

<!-- ======================= 2 ======================= -->
<section id="replay" class="prose">
  <h2><span class="sign">2</span>Traffic replay</h2>
  <p>The replay below animates surface traffic on 2 December 2026 from 16:50 to 19:50 HKT: 198 tracks (104 arrivals, 52 departures and 42 tracks not classified as either), sampled every 10 seconds. It is the quickest way to see the geometry that the later sections quantify.</p>
  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 1</span><h4>Surface movement replay, 2 December 2026, 16:50 to 19:50 HKT</h4></div>
    {{IFRAME:replay:660}}
    <figcaption>Cyan icons are arrivals, orange are departures and violet are other tracks; dashed lines are the three runway axes. Controls: play or pause, speed from 2x to 60x, runway filter, operation filters, trails and a time scrubber. Click an aircraft for callsign, speed, runway, gate zone and route cluster. The satellite and street tiles need an internet connection. Note: this animation displays aircraft movement for a short duration only; the full analysis has been completed for the entire duration described in the study.</figcaption>
  </figure>
  <div class="guide">
    <div><h5>What to look for</h5><p>Arrivals decelerate along the runway, leave at a rapid exit and then follow a few repeated paths to the apron. Departures converge on the line-up points at the runway ends, which is where queues form.</p></div>
    <div><h5>Runway use in this window</h5><p>The runway filter shows 07L (53 tracks), 25R (40), 07R (31), 25C (18) and 25L (15), with 41 tracks without a runway. Both 07 and 25 directions appear, so this window is useful for comparing routing between directions.</p></div>
    <div><h5>A note on labels</h5><p>Gate-zone and route labels in the replay (for example <code>G0: T1 South / West Wing</code>, <code>ARR_25R_R0</code>) come from an earlier run of the grouping. The final names are explained in Sections 3 and 4.</p></div>
  </div>
</section>

<!-- ======================= 3 ======================= -->
<section id="gates" class="prose">
  <h2><span class="sign">3</span>Gate grouping</h2>
  <p class="lede">No stand-allocation data were available, so gate regions were inferred from where trajectories begin or end on the apron, then named with fixed geometric rules.</p>

  <h3>3.1 From state vectors to taxi trajectories</h3>
  {{TABLE:foundations}}

  <h3>3.2 The grouping mechanism</h3>
  <p><b>Step 1, the apron anchor.</b> Each trajectory is reduced to one point that marks its gate area: the last on-ground position for an arrival (where it parks) and the first on-ground position for a departure (where it starts moving). Only arrivals and departures with a taxi path of at least 300 m, and an anchor between -1,650 m and +1,950 m cross-track, are eligible. This removes runway-only fragments and points far from the apron.</p>
  <p><b>Step 2, density clustering.</b> The anchors, in local east and north metres, are clustered with DBSCAN (Ester et al., 1996) using a neighbourhood radius ε = 110 m and a minimum of 5 anchors. DBSCAN is used because the number of gate regions is unknown, apron clusters are irregular in shape, and sparse remote-stand anchors should be treated as noise instead of being forced into a cluster.</p>
  <div class="eq">N<sub>ε</sub>(p) = { q : ‖q − p‖ ≤ 110 m },&nbsp; p is a core point if |N<sub>ε</sub>(p)| ≥ 5
    <small>Core points connected through overlapping neighbourhoods form one cluster. Anchors that are not within ε of any core point receive label −1.</small></div>
  <p><b>Step 3, naming.</b> Anchors labelled −1 become <i>Unassigned / Remote</i>. Every other cluster inherits a descriptive zone name from the position of its anchors in the runway-aligned frame, where <i>s</i> is distance along the runway axis from the reference point (22.3080°N, 113.9185°E) and <i>d</i> is cross-track distance, positive toward the north. The rules are applied in this order:</p>
  {{TABLE:zonerules}}
  <p>A cluster whose anchors fall in more than one zone is flagged with an asterisk (for example <code>G3*: …</code>), so mixed clusters stay visible instead of being silently relabelled. The zone name (<code>zone_base</code>) is then carried through the Sankey flows, the delay baselines, the hotspot attribution and the zone-by-runway matrix.</p>

  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 2</span><h4>Discovered gate regions and stand clusters</h4></div>
    {{IMG:gate_image}}
    <figcaption>Gate regions drawn over satellite imagery: T1 North, T1 West, T1 South, Midfield Concourse, West Apron / Remote Stands and South Cargo Apron. Yellow lines mark the three 3RS runway axes. Polygons are the outer boundary of the anchor points in each region. Region names in the figure are display names; the analysis tables use the zone names in the table above. Click the image to enlarge it.</figcaption>
  </figure>
  <div class="guide">
    <div><h5>What it shows</h5><p>Anchor points form compact, separate groups along the terminal, the midfield concourse, the west apron and the south cargo apron. Each polygon is one region the clustering recovered from movement data alone.</p></div>
    <div><h5>Why it matters</h5><p>Delay depends on where a flight starts or ends. The regions give every later test a stratum (an origin or destination), so that a flight is compared with others from the same area and runway.</p></div>
    <div><h5>Caution</h5><p>The regions are inferred from ADS-B endpoints. They approximate stand areas and should not be read as official stand or gate numbers. The <i>Unassigned / Remote</i> class is large because DBSCAN labels sparse anchors as noise.</p></div>
  </div>
</section>

<!-- ======================= 4 ======================= -->
<section id="routes" class="prose">
  <h2><span class="sign">4</span>Route clusters</h2>
  <p class="lede">Taxi routes were clustered by shape, so flights that follow the same corridor receive the same label regardless of how long they took.</p>
  <h3>4.1 How the groupings were made</h3>
  <ol class="plain">
    <li><b>Stratify.</b> Clustering runs separately for each combination of operation (arrival or departure) and runway end, for example arrivals on 07C. A corridor therefore never mixes arrivals with departures or two different runways.</li>
    <li><b>Select path points.</b> For each trajectory, fixes at 50 kt or less are used (the 35 kt taxi limit plus 15 kt so the turn-off from the runway is kept). Paths shorter than 250 m, or with fewer than 6 points, are skipped.</li>
    <li><b>Resample by arc length.</b> Each path is resampled to 60 points evenly spaced along its own length (0 to 100 percent of distance), giving a 120-dimensional vector of x and y positions. Because the parameter is distance and not time, stopped or slow aircraft do not change the shape; this matters because duration is the quantity analysed afterwards.</li>
    <li><b>Cluster.</b> DBSCAN is applied to the vectors with a radius equal to a root-mean-square coordinate difference of 220 m between two paths (about 311 m of RMS point-to-point distance). The minimum cluster size is min(3, max(2, n/4)) for a stratum of n paths, so small strata can still form clusters.</li>
    <li><b>Label.</b> Clusters are named <code>OPERATION_RUNWAY_Ck</code>. Paths that join no cluster become <code>…_NOISE</code>; paths that could not be processed are <code>UNCLUSTERED</code>. The index <i>k</i> is arbitrary and only meaningful inside its own operation and runway stratum.</li>
  </ol>
  <div class="eq">d(a, b) = √( (1 / 2N) · Σ<sub>k=1..N</sub> [ (x<sub>a</sub>(u<sub>k</sub>) − x<sub>b</sub>(u<sub>k</sub>))² + (y<sub>a</sub>(u<sub>k</sub>) − y<sub>b</sub>(u<sub>k</sub>))² ] ) ≤ 220 m,&nbsp; N = 60
    <small>u<sub>k</sub> is the fraction of path length travelled. Two paths are neighbours when their shapes stay within this RMS distance along their whole length.</small></div>
  <h3>4.2 Statistical rationale</h3>
  <ul>
    <li><b>Density-based, not centroid-based.</b> The number of corridors is not known in advance, corridors are curved and of unequal size, and one-off routings (towing, remote stands, go-around recoveries) should become noise. k-means would force all of them into a cluster.</li>
    <li><b>Same space, same units.</b> All coordinates share one metric scale, so a single radius has a physical meaning (metres of path separation).</li>
    <li><b>Separation of shape from delay.</b> Clustering on geometry leaves duration free to vary within a corridor. The queueing analysis in Section 5.5 then measures how taxi time varies inside a corridor, which is a like-for-like comparison.</li>
  </ul>
  <h3>4.3 The six corridors analysed</h3>
  <p>The queueing diagnostics use the six most frequent clusters. The table summarises them; pace is taxi duration divided by taxi distance, averaged over flights, and the equivalent speed includes time spent stopped.</p>
  {{TABLE:corridors}}
  <div class="note"><b>Reading the table.</b> Corridors on the north runway pair (ARR_07L_C0, ARR_25R_C0) are long, between 5 and 7 km, and are driven at roughly 15 kt on average. The corridors that serve the centre and south runways are short, under 3 km, and move at 7 to 12 kt on average. That difference in pace is the first sign that delay is tied to where the route sits in the airfield layout.</div>
</section>

<!-- ======================= 5 ======================= -->
<section id="results" class="prose">
  <h2><span class="sign">5</span>Statistical results</h2>
  <p class="lede">Six figures follow. Each is introduced with what was computed, how to read it and what it implies, and numbers quoted in the text are taken from the exported tables or read directly from the figure data.</p>

  <h3>Definitions used throughout</h3>
  <ul>
    <li><b>Taxi phase.</b> On-ground fixes at 35 kt or less; the taxi duration runs from the first to the last such fix.</li>
    <li><b>Stop.</b> A run of taxi fixes with smoothed speed of 2 kt or less lasting at least 10 s. Runway line-ups (within 45 m of a centreline) are excluded.</li>
    <li><b>Peers.</b> Other aircraft within 300 m of the stop, found in ±5 s windows.</li>
    <li><b>Stop category,</b> in this order: <i>Apron / Pushback / Gate-Alley Hold</i> (gate zones and under 45 s); <i>Runway Crossing Hold (07C/25C)</i> (within 120 m of the centre runway); <i>Taxiway Conflict / Separation Hold</i> (at least one peer); <i>ATC / Metering Hold</i> (90 s or longer, no peers); otherwise <i>Other Ground Stop</i>.</li>
    <li><b>Hotspot.</b> DBSCAN (ε = 95 m, at least 5 stops) on the positions of all non-apron stops.</li>
    <li><b>Unimpeded time and excess taxi time.</b> The unimpeded time is the 10th percentile of taxi duration within the flight's stratum (operation, runway, gate zone; the median if the stratum has fewer than 3 flights). Excess time is what the flight took above that benchmark, never below zero, in the spirit of the additional taxi time used in A-CDM performance work.</li>
  </ul>
  <div class="eq">Excess<sub>i</sub> = max( 0, T<sub>i</sub> − P<sub>10</sub>( T | operation, runway, zone ) )</div>

  <!-- 5.1 -->
  <h3 id="r-stops">5.1 Where aircraft stop</h3>
  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 3</span><h4>Stop and conflict map</h4></div>
    {{IFRAME:hotspot_map:640}}
    <figcaption>Heat layer weighted by stop duration, plus one marker per stop (radius scales with duration). Use the layer control to switch categories on and off.</figcaption>
  </figure>
  <div class="facts">
    <div><b>468</b>stops in this map</div>
    <div><b>171</b>apron or pushback holds</div>
    <div><b>170</b>runway line-up or departure queue</div>
    <div><b>41</b>taxiway conflict holds</div>
    <div><b>11</b>runway crossing holds</div>
  </div>
  <div class="guide">
    <div><h5>What was computed</h5><p>Every detected stop is placed at its mid-point and coloured by category. The layer control lists seven categories: apron or pushback hold (171), runway line-up or departure queue (170), ATC or metering hold, isolated (71), taxiway conflict or separation hold (41), runway crossing hold on 07C/25C (6) and on 07R/25L (5), and runway vacate or hold-short (4).</p></div>
    <div><h5>How to read it</h5><p>Bright areas of the heat layer are where stopped time accumulates, not just where stops are frequent, because each point is weighted by duration. Large markers are long stops. Switching categories off one by one shows which operations create each cluster.</p></div>
    <div><h5>What it implies</h5><p>Almost three in four stops (341 of 468) are operational waiting, either at the gate or in the departure queue. Taxiway conflicts (9 percent) and runway crossings (2 percent) are rarer but sit on shared infrastructure, so they delay more than one aircraft at a time.</p></div>
  </div>
  <div class="note warn"><b>Provenance.</b> This map was exported from an earlier iteration of the stop classifier, which used a finer category list than the final pipeline. It covers 468 stops, whereas the hotspot audit in Section 5.2 comes from the final pipeline (11,762 stops in hotspots). Use the map for spatial patterns, and the audit for totals.</div>

  <!-- 5.2 -->
  <h3 id="r-lorenz">5.2 How concentrated is delay?</h3>
  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 4</span><h4>Hotspot delay Lorenz curve</h4></div>
    {{PLOTLY:lorenz}}
    <figcaption>Hotspots are sorted from smallest to largest total stop time. Hover a marker for the hotspot's zone, category, stops, total, median and longest stop.</figcaption>
  </figure>
  <div class="facts">
    <div><b>32</b>non-apron hotspots</div>
    <div><b>0.892</b>Gini coefficient</div>
    <div><b>68.3%</b>of stop time in hotspot #1</div>
    <div><b>86.5%</b>in the top three</div>
    <div><b>1.1%</b>in the lower half (16 hotspots)</div>
  </div>
  <div class="guide">
    <div><h5>What was computed</h5><p>Stop time (seconds) was summed per hotspot for all non-apron stops, the 32 hotspots were ranked, and their cumulative share was plotted against the cumulative share of hotspots. The Gini coefficient is twice the area between the curve and the diagonal.</p>
      <div class="eq" style="font-size:16px;padding:8px 12px">G = 2·Σ i·x<sub>i</sub> / (n·Σ x<sub>i</sub>) − (n+1)/n</div></div>
    <div><h5>How to read it</h5><p>The dashed diagonal is perfect equality, where every hotspot carries the same delay. The further the curve sags below it, the more the total is held by a few places. Here the curve stays near zero until the last few points and then rises almost vertically.</p></div>
    <div><h5>What it implies</h5><p>With G = 0.892, delay is extremely concentrated. The 16 smallest hotspots together hold 1.1 percent of stop time, and the 26 smallest hold 6.7 percent. A small number of locations therefore decide the total, so fixes aimed at those locations pay off more than network-wide measures.</p></div>
  </div>
  <h4>The largest hotspots</h4>
  {{TABLE:hotspots}}
  <div class="note warn"><b>Interpret the largest hotspot with care.</b> Hotspot #1 holds 8,217 stops and 159 aircraft-hours, including a single stop of 11,658 s (3.2 h), and 96.5 percent of the stop time across all 32 hotspots sits in <i>Unassigned / Remote</i>. That pattern suggests a large merged cluster that includes long stand or remote-area dwelling, not only congestion. Its median stop is 41 s, so most of its stops are short. Because the Gini coefficient depends heavily on this one cluster, it is worth re-running with a longer-stop cap or a smaller ε to see how stable the result is. Every one of the 32 hotspots has <i>Taxiway Conflict / Separation Hold</i> as its dominant category.</div>

  <!-- 5.3 -->
  <h3 id="r-rot">5.3 Runway occupancy time and exit use</h3>
  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 5</span><h4>Runway occupancy time and rapid-exit utilisation</h4></div>
    {{PLOTLY:rot}}
    <figcaption>Left: split violins of runway occupancy time (ROT) for each runway pair; the left half is arrivals (ROTT) and the right half is departures (ROTD). The white diamond and circle mark the median. Right: histogram of arrival exit positions in 250 m bins.</figcaption>
  </figure>
  <div class="facts">
    <div><b>23 s</b>median arrival ROT, 07L/25R</div>
    <div><b>47 s</b>median arrival ROT, 07C/25C</div>
    <div><b>50 s</b>median arrival ROT, 07R/25L</div>
    <div><b>136 s</b>P90 arrival ROT, 07C/25C</div>
    <div><b>69%</b>of 07L/25R arrivals at two exit positions</div>
  </div>
  <div class="guide">
    <div><h5>What was computed</h5><p>ROT is the time between the first and last position fix inside ±95 m of a runway centreline, for ROT values from 5 to 180 s. Violin width shows the density of values. The exit position is the along-track coordinate of the last fix on the runway (arrivals); the 25-end values are sign-flipped so both directions can be drawn together.</p></div>
    <div><h5>How to read it</h5><p>Compare the left and right halves of each violin for arrivals against departures, and the position of the median against the long upper tail. In the histogram, tall narrow bars are exits used again and again; a wide spread means no dominant exit.</p></div>
    <div><h5>What it implies</h5><p>Arrivals on the north pair clear the runway fastest (median 23 s, P90 60 s) and use a few exits: 171 of 248 arrivals fall in just two 10 m position bins, near +1.07 km and +0.94 km. On the centre and south pairs the medians are about twice as long and the tails reach 128 to 136 s. Centre-runway exits are spread out, with the two most used bins holding 29 percent of arrivals.</p></div>
  </div>
  <div class="cols2">
    <div>{{TABLE:rot}}</div>
    <div class="note"><b>Why the centre runway is slower.</b> The centre runway is used by arrivals and departures (it carries 508 arrivals and 262 departures on the 07 end in the zone matrix) and is crossed by traffic moving between the terminal and the north side. Because the ROT window is based on position inside the corridor, crossings and line-up holds can lengthen it. This explanation is consistent with the long tails but is not tested directly here. Departures on 07L/25R (n = 6) are too few to interpret.</div>
  </div>
  <div class="note warn"><b>Exit coordinates are not threshold distances.</b> The axis is the runway-aligned coordinate measured from the airport reference point, with 25-end values sign-flipped. No threshold offsets were applied, so the numbers describe where exits are relative to each other within a runway, not rollout distance from the touchdown point. The north-pair histogram has two groups of exits on opposite sides of zero for this reason, in a ratio (188 to 60) close to the 07L to 25R arrival split. Supplying threshold offsets to the plotting function would turn this into true rollout distance.</div>

  <!-- 5.4 -->
  <h3 id="r-matrix">5.4 Which gate zone and runway pairs lose the most time?</h3>
  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 6</span><h4>Gate zone by runway: median excess taxi time</h4></div>
    {{PLOTLY:matrix}}
    <figcaption>Median excess taxi time in minutes for arrivals (left) and departures (right), on one colour scale from 0 to 13 min. Each cell shows the median and the number of flights; an asterisk marks cells with fewer than 5 flights. Empty cells have no flights.</figcaption>
  </figure>
  <div class="facts">
    <div><b>1,290</b>movements (926 arrivals, 364 departures)</div>
    <div><b>65%</b>on the centre pair 07C/25C</div>
    <div><b>90%</b>of arrivals use a 07 runway</div>
    <div><b>12.3 min</b>highest cell (Midfield/West Concourse, 25C, n = 10)</div>
    <div><b>230</b>flights in the busiest cell (Midfield/West Apron to 07C)</div>
  </div>
  <div class="guide">
    <div><h5>What was computed</h5><p>For every combination of gate zone and runway end, the median excess taxi time of arrivals and of departures. This is the origin-destination view of delay: the same zone can perform very differently depending on which runway it serves.</p></div>
    <div><h5>How to read it</h5><p>Read across a row to see how one zone fares on different runways, and down a column to see how one runway treats different zones. Darker cells mean more delay beyond the zone's own best-case taxi time. Trust cells with large n; treat starred cells as anecdotes.</p></div>
    <div><h5>What it implies</h5><p>The 07C column is the hottest for arrivals in nearly every zone: 9.0 min from Midfield/West Concourse (n = 75), 6.3 min from T1 West, 5.8 min from the 3RS North/Remote stands and 4.7 min from T1 North, against 2.1 to 2.4 min on 07L for the zones that use it (T1 North, Midfield/West Concourse and 3RS North/Remote). Departures show the same pattern, led by T1 West (7.0 min) and Midfield/West Concourse (5.3 min) on 07C. Delay is tied to the centre-runway corridors, not to a single gate zone.</p></div>
  </div>
  <div class="note"><b>Baseline caveat.</b> Excess time is measured against the best 10 percent within the same operation, runway and zone. A stratum that is uniformly slow would show little excess, so these values rank relative loss inside each stratum and do not compare absolute taxi times between zones. Cells with fewer than 3 flights use the median as the baseline and often read 0.0.</div>

  <!-- 5.5 -->
  <h3 id="r-queue">5.5 Does taxi time rise with the number of aircraft on the ground?</h3>
  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 7</span><h4>Taxi queueing curves by corridor (raw duration)</h4></div>
    {{PLOTLY:qraw}}
    <figcaption>For the six most frequent corridors: P10 (blue dotted, unimpeded), P50 (yellow solid, median) and P90 (red dashed, congested) taxi duration against the number of other aircraft taxiing when the flight started, in bins of 3. Bins with fewer than 3 flights are dropped. Hover for the bin size and median distance.</figcaption>
  </figure>
  <div class="guide">
    <div><h5>What was computed</h5><p>For each flight, the number of other aircraft with a taxi window covering its start time was counted, then grouped in bins of 3 (0, 3, 6, …). Within a corridor and bin, the 10th, 50th and 90th percentile of taxi duration were calculated. Doing this inside one corridor keeps route length roughly constant, so differences reflect load.</p></div>
    <div><h5>How to read it</h5><p>The P10 line is the floor: what a flight needs when little stands in its way. The gap between P10 and P50 is typical delay, and P90 shows the bad days. A queueing system shows a floor that stays flat while the upper lines fan out as load grows.</p></div>
    <div><h5>What it implies</h5><p>The floor is stable: on ARR_07C_C3 the P10 stays between 2.0 and 2.6 min across bins. The median rises from 3.2 min in the lowest bin (n = 4) to between 4.4 and 6.7 min above that, while P90 stays between 12.6 and 16.2 min from bin 3 to bin 15 and reaches 24.6 min in the busiest bin (n = 8). So load mostly stretches the tail. Long corridors on the north pair are tightly bunched (ARR_07L_C0: P10 8.5 to 9.5, P90 11.5 to 14.2 min).</p></div>
  </div>

  <figure class="fig">
    <div class="fig-head"><span class="fig-tag">Figure 8</span><h4>Length-normalised queueing curves: excess time and pace</h4></div>
    {{PLOTLY:qnorm}}
    <figcaption>Same bins as Figure 7. Orange solid: median excess taxi time (minutes). Cyan dashed: median pace (minutes per kilometre), which removes the effect of route length.</figcaption>
  </figure>
  <div class="guide">
    <div><h5>What was computed</h5><p>Raw durations cannot be compared across corridors of different length, so two normalised measures were added: median excess time against the stratum benchmark, and median pace (duration divided by taxi distance, for distances over 0.2 km).</p></div>
    <div><h5>How to read it</h5><p>If congestion mattered smoothly, both lines would climb to the right. A flat pace line means flights are moving at a steady rate whatever the load; a rising one means they are slowing down as the airfield fills.</p></div>
    <div><h5>What it implies</h5><p>Pace is nearly flat with load on every corridor (fitted slope between 0.00 and 0.07 min/km per extra aircraft, weighted by flights), and excess time is not monotonic: ARR_07R_C1 is highest in its lowest-load bin, and DEP_07C_C0 moves between 1.7 and 3.8 min with no trend. Pace differs far more between corridors (2.1 against 4.3 min/km) than within one. Corridor design, rather than the instantaneous count of aircraft, appears to set taxi speed in this sample.</p></div>
  </div>
  <h4>Corridor summary and inflection proxy</h4>
  <p>The inflection proxy flags the first load bin where the median exceeds 1.5 times the P10 or exceeds it by 5 min or more.</p>
  {{TABLE:summary}}
  <div class="note"><b>Reading the inflection column.</b> The ratio rule triggers at once on short routes, because their P10 is only 2 to 3 min and a 1.5x ratio is a gap of about one minute. Values of 0 or 3 therefore show how variable short corridors are, not a congestion threshold. ARR_07L_C0 never triggers, so it behaves close to free flow. The value of 15 for ARR_25R_C0 comes from the +5 min rule in a bin of only 7 flights.</div>
  <details>
    <summary>Full audit table behind Figures 7 and 8</summary>
    {{TABLE:audit}}
  </details>
  {{TABLE:tests}}
</section>

<!-- ======================= 6 ======================= -->
<section id="limits" class="prose">
  <h2><span class="sign">6</span>Limitations</h2>
  <div class="cols2">
    <ul>
      <li><b>Short window, one flow.</b> Five days, with about 90 percent of movements on the 07 runways. Results for the 25 direction, other weather and other traffic levels are not covered.</li>
      <li><b>ADS-B coverage.</b> Surface reception is uneven and update rates vary. Missing fixes shorten or split trajectories, which affects ROT, taxi times and stop durations.</li>
      <li><b>Taxi time is a proxy.</b> Durations are measured from the first to the last taxi-phase fix, not from off-block to take-off as in airport collaborative decision making (A-CDM) records.</li>
      <li><b>Inferred gates.</b> Gate zones come from endpoints and rules, not from stand allocation. The <i>Unassigned / Remote</i> class is large.</li>
    </ul>
    <ul>
      <li><b>Small samples.</b> Many matrix cells and queueing bins have fewer than 10 flights. No confidence intervals are drawn, so the curves are descriptive.</li>
      <li><b>Hotspot chaining.</b> DBSCAN can merge neighbouring dense areas into one large cluster, and stops at 2 kt or less include parked or stand-side dwelling.</li>
      <li><b>Figure provenance.</b> The replay and the stop map come from earlier iterations of the classifier and use older labels; the other figures come from the final pipeline.</li>
      <li><b>Exit coordinates.</b> Not threshold-referenced (Section 5.3).</li>
    </ul>
  </div>
</section>

<!-- ======================= 7 ======================= -->
<section id="takeaways" class="prose">
  <h2><span class="sign">7</span>Key take-aways</h2>
  <ol class="take">
    <li><h4>Delay sits in a handful of places.</h4>
      <p>Hotspot stop time is highly unequal (Gini 0.892): the top hotspot holds 68.3 percent, the top three 86.5 percent and the lower half of the 32 hotspots only 1.1 percent. Monitoring and mitigation can focus on a few locations. The top hotspot mixes long dwelling with congestion, so check its composition first.</p></li>
    <li><h4>The centre runway pair is the operational pivot.</h4>
      <p>07C/25C carries 65 percent of the 1,290 zone-assigned movements, has the longest runway-occupancy tails (P90 131 to 136 s against 60 s on the north pair), and has the highest median excess taxi times, up to 9.0 min for arrivals from the Midfield/West Concourse and 7.0 min for departures from T1 West.</p></li>
    <li><h4>Corridor layout matters more than momentary load.</h4>
      <p>Pace barely changes with the number of aircraft on the ground, but it differs by a factor of two between corridors: about 15 kt on the long north-runway corridors against 7.6 to 11.4 kt on the short centre-side ones. The load effect shows up in the tail (P90) more than in the median.</p></li>
    <li><h4>The north-runway arrival corridor behaves like free flow.</h4>
      <p>ARR_07L_C0 never triggers the inflection rule, its P10 to P90 spread is narrow and its pace is steady. This may indicate spare ground capacity there, and rebalancing arrivals toward it is a candidate to test with longer data.</p></li>
    <li><h4>Arrivals use few exits on the north runway, many on the centre runway.</h4>
      <p>69 percent of north-pair arrivals vacate at two exit positions, against 29 percent on the centre pair. A wider spread of exits goes together with longer and more variable occupancy, so exit availability on 07C/25C is worth examining.</p></li>
    <li><h4>Most stops are waiting, not conflict.</h4>
      <p>In the stop map, 73 percent of stops are apron or departure-queue holds, 9 percent taxiway conflicts and 2 percent runway crossings. The small categories sit on shared infrastructure, so one stop can delay several aircraft.</p></li>
  </ol>
  <h3>Operational insights</h3>
  <div class="cols2">
    <ul>
      <li>Give crossing and hold management on the centre runway priority; the largest gains in the data are there.</li>
      <li>Track P90 taxi time and pace by corridor as service indicators, as they react to disruption where means do not.</li>
      <li>Review sequencing of Midfield/West Concourse and T1 West flows onto 07C, the highest-excess pairs.</li>
    </ul>
    <ul>
      <li>Review the stability of the top hotspot before using it in targeting.</li>
      <li>Next steps: add threshold offsets for true rollout distance; repeat for the 25 direction and other weather; validate taxi times against A-CDM milestones; add confidence intervals.</li>
    </ul>
  </div>
  <h3>References</h3>
  <ol class="refs plain">
    <li>Ester, M., Kriegel, H.-P., Sander, J., &amp; Xu, X. (1996). A density-based algorithm for discovering clusters in large spatial databases with noise. <i>Proceedings of KDD-96</i>, 226–231.</li>
    <li>Schäfer, M., Strohmeier, M., Lenders, V., Martinovic, I., &amp; Wilhelm, M. (2014). Bringing up OpenSky: A large-scale ADS-B sensor network for research. <i>Proceedings of IPSN 2014</i>, 83–94.</li>
    <li>Lorenz, M. O. (1905). Methods of measuring the concentration of wealth. <i>Publications of the American Statistical Association</i>, 9(70), 209–219.</li>
    <li>Pedregosa, F., et al. (2011). Scikit-learn: Machine learning in Python. <i>Journal of Machine Learning Research</i>, 12, 2825–2830.</li>
    <li>EUROCONTROL. <i>Airport CDM Implementation Manual</i> (concept of unimpeded and additional taxi time).</li>
  </ol>
</section>

<!-- ======================= 8 ======================= -->
<section id="ai" class="prose">
  <h2><span class="sign">8</span>AI usage acknowledgement</h2>
  <p>{{AI_LIST}} were used in this project to support code development, data visualisation and the drafting of this web page. The research design, the interpretation of the results and the conclusions are the author's, who reviewed the AI-assisted output and is responsible for the content.</p>
</section>

<footer>
  {{AUTHOR_NAME}}, {{AUTHOR_TITLE}}, {{AUTHOR_AFFILIATION}}. Data: OpenSky Network, VHHH, 1 to 5 December 2026. Page generated on {{GENERATED_ON}} with <code>generate_website.py</code>.
</footer>
</main>
</div>

<div class="zoom" id="zoom" role="dialog" aria-label="Enlarged image"><img alt=""></div>

<script>
(function(){
  var reduce = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (reduce) document.querySelectorAll('animateMotion').forEach(function(a){ a.remove(); });

  // fullscreen buttons
  document.querySelectorAll('.fs').forEach(function(b){
    b.addEventListener('click', function(){ var t = b.parentElement.querySelector('iframe'); if(t && t.requestFullscreen) t.requestFullscreen(); });
  });
  // image zoom
  var z = document.getElementById('zoom'), zi = z.querySelector('img');
  document.querySelectorAll('.plate img').forEach(function(im){ im.addEventListener('click', function(){ zi.src = im.src; z.classList.add('on'); }); });
  z.addEventListener('click', function(){ z.classList.remove('on'); });
  document.addEventListener('keydown', function(e){ if(e.key === 'Escape') z.classList.remove('on'); });

  // progress bar + scroll-spy
  var bar = document.getElementById('progress');
  var links = Array.prototype.slice.call(document.querySelectorAll('.rail > ol > li > a'));
  var secs = links.map(function(a){ return document.querySelector(a.getAttribute('href')); });
  function onScroll(){
    var h = document.documentElement; var p = h.scrollTop / Math.max(1, h.scrollHeight - h.clientHeight);
    bar.style.width = (p * 100) + '%';
    var cur = 0; secs.forEach(function(s,i){ if(s && s.getBoundingClientRect().top < window.innerHeight * 0.35) cur = i; });
    links.forEach(function(a,i){ a.classList.toggle('on', i === cur); });
  }
  window.addEventListener('scroll', onScroll, {passive:true}); onScroll();
})();
</script>
</body>
</html>
'''


# ----------------------------------------------------------------------------
# Build
# ----------------------------------------------------------------------------
def build() -> Path:
    lorenz_rows = read_csv(data_path("lorenz_csv"))
    audit_rows = read_csv(data_path("audit_csv"))
    infl_rows = read_csv(data_path("inflect_csv"))
    corridors_rows = []
    for r in infl_rows:
        rc = r["route_cluster"]
        corridors_rows.append([rc, rc.split("_")[0], rc.split("_")[1], int(fnum(r["n_flights"])),
                               fmt(fnum(r["med_dist_km"]), 2)])
    tests_file = DATA_DIR / OPTIONAL_DATA["tests_json"]
    tables = {
        "foundations": static_table(["Step", "What was done"], FOUNDATIONS_ROWS, "rules"),
        "zonerules": static_table(["Order", "Condition", "Zone name"], ZONE_RULES_ROWS, "rules"),
        "corridors": html_table(["Corridor", "Operation", "Runway", "Flights", "Median distance (km)"],
                                corridors_rows, numeric_from=3),
        "hotspots": table_hotspots(lorenz_rows),
        "rot": static_table(["Runway pair", "Arrivals (n)", "Arrival P50 (s)", "Arrival P90 (s)",
                             "Departures (n)", "Departure P50 (s)"], ROT_ROWS),
        "summary": corridor_summary(audit_rows, infl_rows),
        "audit": table_audit(audit_rows),
        "tests": table_tests(tests_file if tests_file.is_file() else None),
    }

    def rel(key):                       # relative URL, forward slashes (works on Windows, GitHub Pages)
        return "figures/" + FIGURES[key][1]

    def iframe_for(key, height):
        return (f'<div class="plate" style="height:{height}px"><iframe src="{esc(rel(key))}" loading="lazy" '
                f'allowfullscreen title="Figure {FIGURES[key][0]}"></iframe>'
                f'<button class="fs" type="button">Full screen</button></div>')

    def plotly_for(key):
        return iframe_for(key, plotly_height(fig_path(key)) + PLOTLY_PAD_PX).replace("<iframe ", '<iframe scrolling="no" ', 1)

    def img_for(key):
        return (f'<div class="plate"><img alt="Map of gate regions and stand clusters at VHHH" '
                f'src="{esc(rel(key))}"></div>')

    page = PAGE_TEMPLATE.replace("{{HERO}}", HERO_HTML)
    page = re.sub(r"\{\{TABLE:(\w+)\}\}", lambda m: tables.get(m.group(1), ""), page)
    page = re.sub(r"\{\{IFRAME:(\w+):(\d+)\}\}", lambda m: iframe_for(m.group(1), int(m.group(2))), page)
    page = re.sub(r"\{\{PLOTLY:(\w+)\}\}", lambda m: plotly_for(m.group(1)), page)
    page = re.sub(r"\{\{IMG:(\w+)\}\}", lambda m: img_for(m.group(1)), page)
    ai_list = (", ".join(AI_TOOLS[:-1]) + ", and " + AI_TOOLS[-1]) if len(AI_TOOLS) > 1 else AI_TOOLS[0]
    for k, v in {"{{PAGE_TITLE}}": esc(PAGE_TITLE), "{{AUTHOR_NAME}}": esc(AUTHOR_NAME),
                 "{{AUTHOR_TITLE}}": esc(AUTHOR_TITLE), "{{AUTHOR_AFFILIATION}}": esc(AUTHOR_AFFILIATION),
                 "{{AI_LIST}}": esc(ai_list),
                 "{{GENERATED_ON}}": _dt.date.today().strftime("%d %B %Y").lstrip("0")}.items():
        page = page.replace(k, v)
    left = re.findall(r"\{\{[A-Z_]+[^}]*\}\}", page)
    if left:
        sys.exit(f"[error] unresolved template tokens: {left}")
    OUTPUT.write_text(page, encoding="utf-8")
    (ROOT / ".nojekyll").touch()        # lets GitHub Pages serve the folder as-is
    print(f"\nWrote {OUTPUT.name}  ({OUTPUT.stat().st_size / 1e3:.0f} kB). Open it in a browser, or publish with GitHub Pages.")
    return OUTPUT


def main():
    ap = argparse.ArgumentParser(description="Generate index.html for the VHHH surface-movement page.")
    ap.add_argument("--import-from", metavar="DIR", help="copy figures/CSVs from DIR into figures/ and data/ first")
    ap.add_argument("--check", action="store_true", help="only check that all input files exist")
    args = ap.parse_args()
    if args.import_from:
        print(f"Importing from {args.import_from} ...")
        import_files(Path(args.import_from).expanduser())
    if not verify_inputs():
        sys.exit("\n[error] Some files are missing. Put them in figures/ and data/ (or use --import-from DIR) and run again.")
    if not args.check:
        build()


if __name__ == "__main__":
    main()
