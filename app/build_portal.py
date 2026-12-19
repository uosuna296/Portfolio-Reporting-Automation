"""Interactive portfolio analytics page: rate scenarios, key-rate durations and growth of $10,000.

Builds one HTML page with embedded portfolio data per client from the daily holdings archive and the
performance history (the same data the PDF and PowerPoint reports use):

    python app/build_portal.py                                 # choose one portfolio or all
    python app/build_portal.py --client "Fastrack Wealth Partners" --portfolios LONG_DUR MED_DUR
    python app/build_portal.py --as-of 11/30/26 --no-open
    python app/build_portal.py --portfolios SHORT_DUR

The page has an as-of picker covering every business day in the archive, a portfolio switcher,
preset and custom rate shocks, key-rate durations and a growth chart with adjustable dates.
Every chart exports as a PNG image or a branded PDF page.

Output: output/<Client>/YYYY/MM/UO Capital. Portfolio Analytics. MM.DD.YY.html
"""
import argparse
import json
import math
import sys
import webbrowser
from datetime import date, datetime
from pathlib import Path

import re

import pandas as pd

import scenarios as sc
from bond_calendar import dated_folder, previous_business_day
from build_reports import HTML_SECTIONS, PORTFOLIO_NAMES, STRATEGY_FOLDERS, choose_portfolio, client_folder

APP = Path(__file__).resolve().parent           # the code lives in app/
BASE = APP.parent                                # the project folder: data/ and output/ sit here
TEMPLATE = APP / "portal_template.html"
OUTPUT = BASE / "output"


FILE_DATE = re.compile(r"(\d\d\.\d\d\.\d\d)\.csv$")


def holdings_index(data):
    """{portfolio_id: {date: path}} for every daily holdings file under data/holdings/<strategy>/."""
    index = {}
    for pid, folder in STRATEGY_FOLDERS.items():
        files = {}
        for f in (data / "holdings" / folder).rglob("Holdings. *.csv"):
            m = FILE_DATE.search(f.name)
            if m:
                files[datetime.strptime(m.group(1), "%m.%d.%y").date()] = f
        if files:
            index[pid] = files
    return index


def load_performance(data):
    for name in ("Performance History.csv", "performance.csv"):
        if (data / name).exists():
            frame = pd.read_csv(data / name, dtype={"month_end": str})
            frame["month_end"] = pd.to_datetime(frame.month_end, format="mixed", errors="coerce")
            return frame
    return None


def parse_us(text):
    for fmt in ("%m/%d/%y", "%m/%d/%Y", "%m-%d-%y", "%m-%d-%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            pass
    raise argparse.ArgumentTypeError(f"could not read the date {text!r}; use MM/DD/YY")


def validate_holdings(h, pid, day):
    numeric = ("coupon", "par", "cost_price", "market_yield", "dollar_price", "market_value",
               "effective_duration", "modified_duration", "book_yield")
    text = ("security_id", "asset_class", "issuer", "sector", "rating")
    dates = ("purchase_date", "maturity", "call_date")
    missing = set(numeric + text + dates) - set(h.columns)
    if missing or h.empty:
        reason = f"missing columns {sorted(missing)}" if missing else "empty holdings"
        raise ValueError(f"{pid} {day}: {reason}")

    def reject(mask, field):
        if mask.any():
            idx = mask[mask].index[0]
            raise ValueError(f"{pid} {day} security {h.at[idx, 'security_id']} (row {idx + 2}): invalid {field}")

    for field in text:
        reject(h[field].isna() | h[field].astype(str).str.strip().eq(""), field)
        h[field] = h[field].astype(str)
    reject(~h.asset_class.isin(["Treasury", "Corporate", "Muni"]), "asset_class")
    for field in numeric:
        h[field] = pd.to_numeric(h[field], errors="coerce")
        reject(~h[field].map(math.isfinite), field)
    for field in ("par", "cost_price", "dollar_price", "market_value"):
        reject(h[field] <= 0, field)
    for field in dates:
        parsed = pd.to_datetime(h[field].astype("string"), errors="coerce", format="mixed")
        reject(parsed.isna() & (h[field].notna() if field == "call_date" else True), field)
        h[field] = parsed
    reject(h.purchase_date > pd.Timestamp(day), "purchase_date")
    reject(h.maturity <= pd.Timestamp(day), "maturity")


def load_holdings(path, pid, day):
    h = pd.read_csv(path, dtype={"security_id": str})
    validate_holdings(h, pid, day)
    return h


def portfolio_payload(pid, files, perf, as_of):
    """Securities once, then one compact row per position per day, plus monthly returns."""
    days = sorted(d for d in files if d <= as_of)
    if not days:
        return None, None
    secs, sec_index, rows = [], {}, {}
    for d in days:
        h = load_holdings(files[d], pid, d)
        day_rows = []
        for r in h.itertuples(index=False):
            key = (r.security_id, r.purchase_date)
            if key not in sec_index:
                sec_index[key] = len(secs)
                secs.append({
                    "id": r.security_id, "cls": r.asset_class, "issuer": r.issuer, "sector": r.sector,
                    "cpn": float(r.coupon), "mat": r.maturity.date().isoformat(), "rating": r.rating,
                    "call": None if pd.isna(r.call_date) else r.call_date.date().isoformat(),
                    "bought": r.purchase_date.date().isoformat(),
                })
            day_rows.append([sec_index[key], r.par, r.market_yield, r.dollar_price, r.market_value,
                             r.effective_duration, r.modified_duration, r.book_yield, r.cost_price])
        rows[d.isoformat()] = day_rows
    p = perf[perf.portfolio_id == pid].sort_values("month_end") if perf is not None else None
    if p is not None:
        if p.month_end.isna().any():
            raise ValueError(f"{pid}: missing or invalid performance month_end")
        p = p[p.month_end <= pd.Timestamp(days[-1])].copy()
        for field in ("portfolio_return", "benchmark_return"):
            p[field] = pd.to_numeric(p[field], errors="coerce")
            bad = ~p[field].map(math.isfinite)
            if bad.any():
                raise ValueError(f"{pid} {p.loc[bad, 'month_end'].iloc[0]}: invalid {field}")
        p["benchmark_name"] = p.benchmark_name.fillna("Benchmark").astype(str)
    payload = {
        "name": PORTFOLIO_NAMES.get(pid, pid), "strategy": STRATEGY_FOLDERS.get(pid, pid),
        "secs": secs, "days": [d.isoformat() for d in days], "rows": rows,
        "bench": None if p is None or p.empty else p.benchmark_name.iloc[0],
        "perf": [] if p is None else [[m.date().isoformat(), float(a), float(b)]
                                      for m, a, b in zip(p.month_end, p.portfolio_return, p.benchmark_return)],
    }
    return payload, days[-1]


def reference_check(files, day):
    """Python numbers for the last day, so the page can be checked against the reference engine."""
    h = load_holdings(files[day], files[day].name, day)
    bonds = sc.as_bonds(h)
    out = {name: round(sc.portfolio_scenario(bonds, day, shock)["pct"], 4) for name, shock in sc.SCENARIOS.items()}
    out["krd"] = {str(k): round(v, 4) for k, v in sc.key_rate_durations(bonds, day).items()}
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--client", default="Sample Client", help="client name for the page header and folder")
    ap.add_argument("--portfolios", nargs="+", choices=list(STRATEGY_FOLDERS),
                    help="portfolio IDs, e.g. LONG_DUR MED_DUR (default: all)")
    ap.add_argument("--as-of", type=parse_us, default=None, help="opening date (default: previous business day)")
    ap.add_argument("--restrict", action="store_true", help="exclude records after the opening date")
    ap.add_argument("--data", type=Path, default=BASE / "data",
                    help="folder with holdings/ and Performance History.csv (default: ./data)")
    ap.add_argument("--no-open", action="store_true", help="don't open the page in a browser")
    args = ap.parse_args()

    data_dir = args.data.expanduser().resolve()
    selected = args.portfolios
    if selected is None and len(sys.argv) == 1 and sys.stdin.isatty():
        choice = choose_portfolio(holdings_index(data_dir), back=False)
        if choice != "all":
            selected = [choice]
    try:
        path = export_html(data_dir, OUTPUT, args.client, args.as_of or previous_business_day(),
                           selected, list(HTML_SECTIONS), restrict=args.restrict)
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc
    if not args.no_open:
        webbrowser.open(path.resolve().as_uri())


def export_html(data_dir, output, client, as_of, selected, sections, *, restrict=False):
    index = holdings_index(data_dir)
    perf = load_performance(data_dir) if {"perf", "returns"}.intersection(sections) else None
    if not index:
        raise ValueError(f"No holdings files in {data_dir}/holdings.")
    selected = selected or list(index)
    ports, last_days, checks = {}, [], {}
    for pid in selected:
        if pid not in index:
            print(f"   ! No holdings for {pid}; skipped.")
            continue
        opening = max((d for d in index[pid] if d <= as_of), default=None)
        if opening is None:
            print(f"   ! No {pid} holdings on or before {as_of:%m/%d/%y}; skipped.")
            continue
        cutoff = as_of if restrict else max(index[pid])
        payload, last = portfolio_payload(pid, index[pid], perf, cutoff)
        ports[pid], checks[pid] = payload, reference_check(index[pid], last)
        if "scen" not in sections:
            checks[pid] = {"krd": checks[pid]["krd"]}
        if "krd" not in sections:
            checks[pid].pop("krd")
        last_days.append(opening)
    if not ports:
        raise ValueError("Nothing to build for those portfolios and dates.")

    page_date = max(last_days)
    data = {
        "restricted": restrict, "sections": sections, "client": client, "built": date.today().isoformat(), "asOf": page_date.isoformat(),
        "portfolios": ports, "scenarios": {k: list(v) for k, v in sc.SCENARIOS.items() if "scen" in sections},
        "muniBeta": sc.MUNI_BETA, "keyTenors": list(sc.KEY_TENORS), "bumpBp": sc.BUMP_BP, "check": checks,
    }
    html = TEMPLATE.read_text().replace("__PORTAL_DATA__", json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c"))
    folder = dated_folder(output / client_folder(client), page_date)
    suffix = "" if set(ports) == set(STRATEGY_FOLDERS) else " " + " + ".join(
        STRATEGY_FOLDERS[pid] for pid in STRATEGY_FOLDERS if pid in ports
    ) + "."
    if restrict:
        suffix += " Restricted."
    path = folder / f"UO Capital. Portfolio Analytics.{suffix} {page_date:%m.%d.%y}.html"
    path.write_text(html)
    size = path.stat().st_size / 1e6
    print(f"Built {path}  ({len(ports)} portfolio(s), "
          f"{min(len(p['days']) for p in ports.values())}+ business days, {size:.1f} MB)")
    return path


if __name__ == "__main__":
    main()
