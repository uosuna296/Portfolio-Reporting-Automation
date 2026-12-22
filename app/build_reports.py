"""UO Capital - client portfolio report builder.

Reads holdings (and, if present, performance history) and builds a branded
portfolio review for each selected portfolio, as PowerPoint, PDF or interactive HTML.

The PowerPoint is built on app/templates/UO_Capital_Template.pptx (see app/make_template.py):
titles, tables and native charts go into the template's placeholders, so the deck
stays editable and new slides can use the same layouts.

    pip install -r app/requirements.txt
    python app/generate_data.py      # creates the sample data (first time only)
    python app/build_reports.py

The PDF is drawn directly with matplotlib, so no other software is needed.
"""
import io
import re
import subprocess
import sys
import textwrap
from datetime import date, datetime
from pathlib import Path

from bond_calendar import business_days, closed_reason, dated_folder, is_business_day, previous_business_day

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import questionary
from matplotlib.backends.backend_pdf import PdfPages
from matplotlib.patches import Rectangle
from matplotlib.ticker import FuncFormatter

plt.rcParams["font.family"] = ["Calibri", "Helvetica Neue", "Arial", "DejaVu Sans"]
import logging
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import (XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION,
                            XL_MARKER_STYLE, XL_TICK_LABEL_POSITION, XL_TICK_MARK)
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

APP = Path(__file__).resolve().parent           # the code lives in app/
BASE = APP.parent                                # the project folder: data/ and output/ sit here

# ---------- Branding ----------
FIRM = "UO Capital"
NAVY, GOLD, GREY, LIGHT, INK = "#0B2545", "#C9A227", "#5C6B7A", "#F2F4F7", "#1F2933"
GREEN, RED = "#1E7B4A", "#B42318"
PALETTE = ["#0B2545", "#3E6C9C", "#C9A227", "#8DA9C4",
           "#13315C", "#E3C86F", "#5C6B7A", "#B8C2CC"]
PORTFOLIO_NAMES = {
    "SHORT_DUR": "Short Duration Fixed Income",
    "MED_DUR": "Intermediate Duration Fixed Income",
    "LONG_DUR": "Long Duration Fixed Income",
}
STRATEGY_FOLDERS = {  # reports are filed as output/<strategy>/<YYYY>/<MM>/
    "SHORT_DUR": "Short Duration",
    "MED_DUR": "Intermediate Duration",
    "LONG_DUR": "Long Duration",
}

RATING_SCALE = ["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-"]
RATING_ORDER = ["AAA", "AA", "A", "BBB", "NR"]   # NR = not rated or unrecognized
MAT_BINS = [0, 1, 3, 5, 7, 10, 20, 100]
MAT_LABELS = ["<1y", "1-3y", "3-5y", "5-7y", "7-10y", "10-20y", "20y+"]
PERIODS = ["MTD", "QTD", "YTD", "1 Yr", "3 Yr", "5 Yr", "10 Yr", "Since Incep."]
ROWS_PER_TABLE_SLIDE = 15

COLUMNS = [  # header, width (in), formatter, alignment
    ("Issuer", 2.9, lambda r: r.issuer, PP_ALIGN.LEFT),
    ("Type", 1.0, lambda r: r.asset_class, PP_ALIGN.LEFT),
    ("Coupon", 0.8, lambda r: f"{r.coupon:.3f}", PP_ALIGN.RIGHT),
    ("Maturity", 1.1, lambda r: f"{r.maturity:%m/%d/%Y}", PP_ALIGN.RIGHT),
    ("Rating", 0.7, lambda r: r.rating, PP_ALIGN.CENTER),
    ("Par", 1.1, lambda r: f"{r.par:,.0f}", PP_ALIGN.RIGHT),
    ("Price", 0.8, lambda r: f"{r.dollar_price:.2f}", PP_ALIGN.RIGHT),
    ("Market Value", 1.3, lambda r: f"${r.market_value:,.0f}", PP_ALIGN.RIGHT),
    ("% Port", 0.8, lambda r: f"{r.pct:.1%}", PP_ALIGN.RIGHT),
    ("Book Yld", 0.85, lambda r: f"{r.book_yield:.2f}%", PP_ALIGN.RIGHT),
    ("Eff Dur", 0.8, lambda r: f"{r.effective_duration:.2f}", PP_ALIGN.RIGHT),
]


def nice_date(ts):
    return f"{ts:%B} {ts.day}, {ts.year}"


# ---------- Menu ----------
STYLE = questionary.Style([
    ("qmark", "fg:#C9A227 bold"), ("question", "bold"),
    ("pointer", "fg:#C9A227 bold"), ("highlighted", "fg:#C9A227 bold"),
    ("selected", "fg:#8DA9C4"), ("instruction", "fg:#8DA9C4 italic"),
    ("answer", "fg:#C9A227 bold"),
])


def answer(question):
    """Run a prompt; exit cleanly if the user presses Ctrl+C."""
    result = question.ask()
    if result is None:
        raise SystemExit("\nCancelled. Nothing was built.")
    return result


BACK = "← Back"
BACK_HINT = "(type b and press Enter to go back)"
ARROWS = "(↑/↓ to move, Enter to choose)"


def is_back(text):
    return text.strip().lower() in ("b", "back")


DATE_FORMATS = ("%m/%d/%y", "%m-%d-%y", "%m%d%y", "%m/%d/%Y")


def parse_date(text):
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            pass
    raise ValueError(text)


AVAILABLE_DATES = set()   # filled from the holdings files at start-up


def valid_date(text):
    """Accept only SIFMA US bond market business days that have holdings files."""
    try:
        d = parse_date(text)
    except ValueError:
        return "Please type the date as MM/DD/YY (for example 12/31/26), or b to go back"
    if not is_business_day(d):
        prior = previous_business_day(d)
        return (f"{d:%m/%d/%y} is {closed_reason(d)}, not a SIFMA business day. "
                f"Try {prior:%m/%d/%y} (the prior business day)")
    if AVAILABLE_DATES and d not in AVAILABLE_DATES:
        return (f"No holdings files for {d:%m/%d/%y}. Holdings run from "
                f"{min(AVAILABLE_DATES):%m/%d/%y} to {max(AVAILABLE_DATES):%m/%d/%y}")
    return True


def menu(message, choices, default=None, back=True):
    """Arrow-key menu. choices: list of (label, value). Returns the value, or BACK."""
    items = [questionary.Choice(label, value=value) for label, value in choices]
    if back:
        items += [questionary.Separator(), questionary.Choice(BACK, value=BACK)]
    return answer(questionary.select(message, choices=items, default=default,
                                     instruction=ARROWS, style=STYLE))


def typed(message, default, validate=None, back=True):
    """Text prompt showing the current value in brackets. Enter keeps it,
    typing replaces it, and b goes back. Returns the text, or BACK."""
    hint = BACK_HINT if back else None

    def check(text):
        if not text.strip() or (back and is_back(text)) or validate is None:
            return True
        return validate(text)

    value = answer(questionary.text(f"{message} [{default}]", validate=check,
                                    instruction=hint, style=STYLE)).strip()
    if back and is_back(value):
        return BACK
    return value or default


def banner():
    print("\n" + "=" * 62)
    print("   UO CAPITAL  |  Portfolio Report Builder")
    print("=" * 62)
    print("   A few quick questions and your reports will be built.")
    print("   Tips:  Enter keeps the value shown  |  ← Back or b goes back  |  Ctrl+C quits\n")


# ---------- Holdings files: data/holdings/<strategy>/YYYY/MM/Holdings. <strategy>. MM.DD.YY.csv ----------
HOLDINGS = BASE / "data" / "holdings"
FILE_DATE = re.compile(r"(\d\d\.\d\d\.\d\d)\.csv$")


def holdings_index():
    """{portfolio_id: {date: path}} for every daily holdings file on disk."""
    index = {}
    for pid, folder in STRATEGY_FOLDERS.items():
        files = {}
        for f in (HOLDINGS / folder).rglob("Holdings. *.csv"):
            m = FILE_DATE.search(f.name)
            if m:
                files[datetime.strptime(m.group(1), "%m.%d.%y").date()] = f
        if files:
            index[pid] = files
    if not index:
        raise SystemExit("No holdings files found. Run `python app/generate_data.py` first.")
    return index


MAX_HOLDINGS_AGE = 5   # business days: older holdings are never presented as current


def load_holdings(index, pid, as_of):
    """(holdings, valuation date) for as_of. Falls back to the latest earlier file only if it is at
    most MAX_HOLDINGS_AGE business days old; the report then shows that valuation date."""
    files = index.get(pid, {})
    dates = [d for d in files if d <= as_of]
    if not dates:
        return None, None
    d = max(dates)
    if d != as_of:
        age = len(business_days(d, as_of)) - 1
        if age > MAX_HOLDINGS_AGE:
            print(f"   ! Latest {STRATEGY_FOLDERS[pid]} holdings are from {d:%m/%d/%y}, {age} business days "
                  f"before {as_of:%m/%d/%y}; skipped rather than shown as current.")
            return None, None
        print(f"   ! No {STRATEGY_FOLDERS[pid]} holdings for {as_of:%m/%d/%y}; using {d:%m/%d/%y} "
              "(the report shows this valuation date).")
    return pd.read_csv(files[d], parse_dates=["maturity", "call_date"]), d


REQUIRED_COLUMNS = ["portfolio_id", "security_id", "asset_class", "issuer", "sector", "coupon", "maturity",
                    "rating", "par", "book_yield", "market_yield", "dollar_price", "market_value",
                    "modified_duration", "effective_duration"]


def validate_holdings(h, as_of):
    """Checks a holdings file before it reaches a client report. Returns (errors, warnings):
    errors stop that portfolio's report; warnings are printed and the report continues."""
    errors, warnings = [], []
    missing = [c for c in REQUIRED_COLUMNS if c not in h.columns]
    if missing:
        return [f"missing columns: {', '.join(missing)}"], warnings
    if h.empty:
        return ["no positions"], warnings
    dupes = h.security_id[h.security_id.duplicated()].unique()
    if len(dupes):
        errors.append(f"duplicate security IDs: {', '.join(map(str, dupes[:5]))}")
    if h.market_value.sum() <= 0:
        errors.append("total market value is zero or negative")
    for col in ("market_yield", "effective_duration", "dollar_price", "market_value"):
        n = int(h[col].isna().sum())
        if n:
            errors.append(f"{n} position(s) missing {col}")
    if (h.par <= 0).any():
        errors.append("non-positive par amounts")
    if (h.maturity <= pd.Timestamp(as_of)).any():
        warnings.append(f"{int((h.maturity <= pd.Timestamp(as_of)).sum())} matured position(s) excluded")
    if "call_date" in h and (h.call_date.notna() & (h.call_date >= h.maturity)).any():
        errors.append("call date on or after maturity")
    implied = h.par * h.dollar_price / 100
    off = (implied - h.market_value).abs() > (0.01 * h.market_value.abs() + 1)
    if off.any():
        errors.append(f"{int(off.sum())} position(s) where market value doesn't match par × price")
    unknown = sorted(set(h.rating.dropna()) - set(RATING_SCALE))
    if unknown or h.rating.isna().any():
        warnings.append(f"unrated/unknown ratings shown as NR: {', '.join(unknown) or 'blank'}")
    return errors, warnings


TRANSACTIONS = BASE / "data" / "transactions"


def load_transactions(pid):
    """All trades for a strategy from data/transactions/<strategy>/YYYY/MM/Transactions. ... .csv"""
    files = sorted((TRANSACTIONS / STRATEGY_FOLDERS.get(pid, pid)).rglob("Transactions. *.csv"))
    if not files:
        return None
    return pd.concat([pd.read_csv(f, parse_dates=["trade_date", "settle_date", "maturity"]) for f in files],
                     ignore_index=True).sort_values(["trade_date", "type", "security_id"])


def gains_and_trades(pid, as_of, h):
    """Unrealized G/L from the holdings, realized G/L for the tax year and last 3 months, and those trades."""
    as_of = pd.Timestamp(as_of)
    q_start = as_of - pd.DateOffset(months=3) + pd.Timedelta(days=1)      # trailing 3 months
    y_start = pd.Timestamp(as_of.year, 1, 1)
    tx = load_transactions(pid)
    tx = tx[tx.trade_date <= as_of] if tx is not None else None
    gl = lambda df: float(df.realized_gain_loss.fillna(0).sum()) if df is not None else None
    return {
        "q_start": q_start, "y_start": y_start, "tax_year": as_of.year,
        "unrealized": float(h.unrealized_gain_loss.sum()) if "unrealized_gain_loss" in h else None,
        "realized_ytd": gl(tx[tx.trade_date >= y_start]) if tx is not None else None,
        "realized_qtd": gl(tx[tx.trade_date >= q_start]) if tx is not None else None,
        "trades_qtd": tx[tx.trade_date >= q_start] if tx is not None else None,
    }


def money(v, signed=False):
    """$1,234 / ($1,234); signed adds + for gains."""
    if v is None or pd.isna(v):
        return "—"
    s = f"${abs(v):,.0f}"
    return f"({s})" if v < 0 else (f"+{s}" if signed and v > 0 else s)


def gl_color(v):
    return INK if v is None or pd.isna(v) or abs(v) < 0.5 else (GREEN if v > 0 else RED)


def load_performance():
    for name in ("Performance History.csv", "performance.csv"):
        path = BASE / "data" / name
        if path.exists():
            return pd.read_csv(path, parse_dates=["month_end"])
    return None


FORMATS = [("PowerPoint and PDF", "both"), ("PowerPoint only", "pptx"), ("PDF only", "pdf"),
           ("Interactive HTML only", "html"), ("All formats (PowerPoint, PDF and HTML)", "all")]
HTML_SECTIONS = {"scen": "Rate shocks and scenarios", "krd": "Key-rate durations",
                 "hold": "Holdings and security details", "returns": "Performance table",
                 "perf": "Growth of $10,000 chart"}


def choose_portfolio(ports, default="all", *, back=True):
    port_choices = [("All portfolios", "all")] + [(PORTFOLIO_NAMES.get(p, p), p) for p in ports]
    return menu("Which portfolio?", port_choices, default=default, back=back)


def get_settings(ports):
    """Step-by-step questions. Every step after the first can go back to the one before."""
    default_day = max(d for d in AVAILABLE_DATES if d <= previous_business_day()) if any(
        d <= previous_business_day() for d in AVAILABLE_DATES) else max(AVAILABLE_DATES)
    a = {"as_of": default_day.strftime("%m/%d/%y"), "portfolio": "all", "format": "both",
         "client": "Sample Client", "out_dir": "output", "sections": list(HTML_SECTIONS)}

    def step_date():
        return typed("As-of date (SIFMA business day)? Enter keeps it, or type MM/DD/YY:", a["as_of"], valid_date,
                     back=False)

    def step_portfolio():
        return choose_portfolio(ports, a["portfolio"])

    def step_format():
        return menu("Which output format?", FORMATS, default=a["format"])

    def step_sections():
        choices = [questionary.Choice(label, value=k, checked=k in a["sections"])
                   for k, label in HTML_SECTIONS.items()]
        choices.append(questionary.Choice("Restrict data to the selected date (exclude later history)",
                                          value="restrict", checked="restrict" in a["sections"]))
        choices.append(questionary.Choice(BACK, value=BACK))
        result = answer(questionary.checkbox(
            "HTML sections (portfolio snapshot always included)?", choices=choices,
            instruction="Space toggles, Enter confirms. Select Back to change format.", style=STYLE))
        return BACK if BACK in result else result

    def step_client():
        return typed("Client name for the report? Enter keeps it, or type a new one:",
                     a["client"])

    def step_folder():
        return typed("Save reports to which folder? Enter keeps it, or type a new one:",
                     a["out_dir"])

    def step_confirm():
        chosen = ports if a["portfolio"] == "all" else [a["portfolio"]]
        print("\n   Ready to build:")
        print(f"     As of:       {a['as_of']}")
        print(f"     Portfolios:  {', '.join(PORTFOLIO_NAMES.get(p, p) for p in chosen)}")
        print(f"     Format:      {dict((v, k) for k, v in FORMATS)[a['format']]}")
        print(f"     Client:      {a['client']}")
        if a["format"] in ("html", "all"):
            print("     HTML:        Snapshot" + "".join(", " + HTML_SECTIONS[k] for k in a["sections"] if k in HTML_SECTIONS))
            print("     History:     " + ("Through the selected date only" if "restrict" in a["sections"]
                                           else "Full archive, including later dates"))
        print(f"     Saved to:    {a['out_dir']}/{client_folder(a['client'])}/")
        choice = menu("Build these reports now?",
                      [("Yes, build them", "build"), ("Cancel and quit", "quit")], back=True)
        if choice == "quit":
            raise SystemExit("OK, nothing was built.")
        return choice

    steps = [("as_of", step_date), ("portfolio", step_portfolio), ("format", step_format),
             ("sections", step_sections), ("client", step_client), ("out_dir", step_folder), (None, step_confirm)]
    i = 0
    while i < len(steps):
        key, ask_step = steps[i]
        result = ask_step()
        if result == BACK:
            i = max(0, i - 1)
            if steps[i][0] == "sections" and a["format"] not in ("html", "all"):
                i -= 1
            continue
        if key:
            a[key] = result
        i += 1
        if key == "format" and result not in ("html", "all"):
            i += 1

    return {
        "sections": [k for k in a["sections"] if k in HTML_SECTIONS],
        "restrict": "restrict" in a["sections"],
        "as_of": parse_date(a["as_of"]),
        "portfolios": ports if a["portfolio"] == "all" else [a["portfolio"]],
        "format": a["format"], "client": a["client"], "out_dir": BASE / a["out_dir"],
    }


# ---------- Analytics ----------
def summary_metrics(h, as_of, gl=None):
    mv = h.market_value.sum()
    w = h.market_value / mv

    def wavg(col):
        return (h[col] * w).sum()

    years = (h.maturity - as_of).dt.days / 365.25
    score = h.rating.map({r: i for i, r in enumerate(RATING_SCALE)})
    rated = w[score.notna()].sum()          # average quality uses rated holdings only (NR excluded)
    avg_quality = RATING_SCALE[int(round((score * w).sum() / rated))] if rated > 0 else "NR"
    return [
        ("Market Value", f"${mv:,.0f}"),
        ("Par Value", f"${h.par.sum():,.0f}"),
        ("Holdings", f"{len(h)}"),
        ("Avg. Credit Quality", avg_quality),
        ("Avg. Coupon", f"{wavg('coupon'):.2f}%"),
        ("Book Yield", f"{wavg('book_yield'):.2f}%"),
        ("Yield to Worst", f"{wavg('market_yield'):.2f}%"),
        ("Avg. Maturity", f"{(years * w).sum():.1f} yrs"),
        ("Modified Duration", f"{wavg('modified_duration'):.2f} yrs"),
        ("Effective Duration", f"{wavg('effective_duration'):.2f} yrs"),
        ("Annual Coupon Income", f"${(h.par * h.coupon / 100).sum():,.0f}"),
        ("Est. Annual Yield Income", f"${(h.market_value * h.market_yield / 100).sum():,.0f}"),
    ] + ([] if not gl else [
        ("Unrealized Gain/Loss", money(gl["unrealized"], True), gl_color(gl["unrealized"])),
        (f"Realized G/L · {gl['tax_year']} Tax Year", money(gl["realized_ytd"], True), gl_color(gl["realized_ytd"])),
        ("Realized G/L · Last 3 Months", money(gl["realized_qtd"], True), gl_color(gl["realized_qtd"])),
    ])


def weights_by(h, col, order=None, top=7):
    w = h.groupby(col, observed=False)["market_value"].sum() / h.market_value.sum()
    if order is not None:
        return w.reindex(order).fillna(0)
    w = w.sort_values(ascending=False)
    if len(w) > top:
        w = pd.concat([w.iloc[:top], pd.Series({"Other": w.iloc[top:].sum()})])
    return w


def trailing(r, months):
    if len(r) < months:
        return None
    growth = (1 + r.iloc[-months:]).prod()
    return growth ** (12 / months) - 1 if months > 12 else growth - 1


def period_returns(p, col):
    r = p[col]
    end = p.month_end.iloc[-1]
    same_year = p.month_end.dt.year == end.year
    same_qtr = same_year & (p.month_end.dt.quarter == end.quarter)
    n = len(r)
    growth = (1 + r).prod()
    return {
        "MTD": r.iloc[-1],
        "QTD": (1 + r[same_qtr]).prod() - 1,
        "YTD": (1 + r[same_year]).prod() - 1,
        "1 Yr": trailing(r, 12), "3 Yr": trailing(r, 36),
        "5 Yr": trailing(r, 60), "10 Yr": trailing(r, 120),
        "Since Incep.": growth ** (12 / n) - 1 if n >= 12 else growth - 1,
    }


def fmt_pct(v):
    return "—" if v is None else f"{v * 100:.2f}%"


# ---------- Charts (rendered in memory as PNG bytes, nothing saved to disk) ----------
def to_png(fig, tight=False):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor="white", bbox_inches="tight" if tight else None)
    plt.close(fig)
    return buf.getvalue()


def style_axes(ax, title):
    ax.set_title(title, loc="left", fontsize=11, color=NAVY, weight="bold", pad=12)
    ax.spines[["top", "right"]].set_visible(False)
    ax.tick_params(labelsize=8, colors=GREY)
    ax.tick_params(axis="x", which="both", length=0, pad=5)


def donut(weights, center_label):
    colors = [PALETTE[i % len(PALETTE)] for i, v in enumerate(weights) if v > 0]  # fixed per category
    weights = weights[weights > 0]
    colors = ["#B8C2CC" if k == "NR" else c for k, c in zip(weights.index, colors)]   # unrated in grey
    fig, ax = plt.subplots(figsize=(4.6, 6.0), dpi=200)
    wedges, _ = ax.pie(weights.values, colors=colors, startangle=90,
                       counterclock=False,
                       wedgeprops={"width": 0.32, "edgecolor": "white", "linewidth": 2})
    ax.text(0, 0, center_label, ha="center", va="center", fontsize=13, color=NAVY, weight="bold")
    ax.legend(wedges, [f"{k}   {v:.1%}" for k, v in weights.items()],
              loc="upper center", bbox_to_anchor=(0.5, 0.02), frameon=False, fontsize=10)
    ax.set_aspect("equal")
    return to_png(fig, tight=True)


def bar(values, title, pct=True):
    vals = values.values * (100 if pct else 1)
    fig, ax = plt.subplots(figsize=(6.2, 4.6), dpi=200)
    ax.bar([str(i) for i in values.index], vals, color=NAVY, width=0.6)
    for x, v in enumerate(vals):
        ax.text(x, v, f"{v:.1f}%" if pct else f"{v:.2f}",
                ha="center", va="bottom", fontsize=8, color=GREY)
    style_axes(ax, title)
    fig.tight_layout()
    return to_png(fig)


def growth_chart(p, bench_name):
    start = p.month_end.iloc[0] - pd.offsets.MonthEnd(1)
    dates = [start] + list(p.month_end)
    fig, ax = plt.subplots(figsize=(6.2, 3.4), dpi=200)
    for col, color, label in [("portfolio_return", NAVY, "Portfolio"),
                              ("benchmark_return", GOLD, bench_name)]:
        ax.plot(dates, [10000] + list(10000 * (1 + p[col]).cumprod()),
                color=color, linewidth=1.8, label=label)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"${v:,.0f}"))
    months = len(dates)
    ax.set_xticks([dates[i] for i in np.linspace(0, months - 1, min(8, months), dtype=int)])
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))       # e.g. "Sep 19"
    ax.legend(frameon=False, fontsize=8, loc="best")
    style_axes(ax, "Growth of $10,000 Since Inception")
    fig.tight_layout()
    return to_png(fig)


def calendar_chart(p, bench_name):
    cols = ["portfolio_return", "benchmark_return"]
    yearly = p.groupby(p.month_end.dt.year)[cols].agg(lambda s: (1 + s).prod() - 1).tail(8)
    labels = [str(y) for y in yearly.index]
    if p.month_end.iloc[-1].month != 12:
        labels[-1] += " YTD"
    x = np.arange(len(yearly))
    fig, ax = plt.subplots(figsize=(6.2, 3.4), dpi=200)
    ax.bar(x - 0.2, yearly.portfolio_return * 100, width=0.38, color=NAVY, label="Portfolio")
    ax.bar(x + 0.2, yearly.benchmark_return * 100, width=0.38, color=GOLD, label=bench_name)
    ax.axhline(0, color=GREY, linewidth=0.6)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.yaxis.set_major_formatter(FuncFormatter(lambda v, _: f"{v:.0f}%"))
    ax.legend(frameon=False, fontsize=8)
    style_axes(ax, "Calendar Year Returns")
    fig.tight_layout()
    return to_png(fig)


# ---------- Shared report content ----------
PERF_NOTE = ("Hypothetical performance, simulated separately from the holdings, shown gross of fees. "
             "Periods longer than one year are annualized. — indicates the portfolio "
             "has not existed for the full period.")


def perf_view(perf, pid, as_of):
    """Returns table rows and data for the performance page (None if no history)."""
    if perf is None:
        return None
    p = perf[(perf.portfolio_id == pid) & (perf.month_end <= as_of)]
    p = p.sort_values("month_end").reset_index(drop=True)
    if p.empty:
        return None
    end = p.month_end.iloc[-1]
    inception = p.month_end.iloc[0] - pd.offsets.MonthEnd(1)
    bench = p.benchmark_name.iloc[0]
    port = period_returns(p, "portfolio_return")
    bmk = period_returns(p, "benchmark_return")
    excess = {k: None if port[k] is None or bmk[k] is None else port[k] - bmk[k] for k in PERIODS}
    return {
        "subtitle": f"Returns as of {nice_date(end)}  |  Inception {nice_date(inception)}",
        "rows": [("Portfolio (gross)", port), (bench, bmk), ("Excess Return", excess)],
        "p": p,
        "bench": bench,
    }


def perf_cell_color(label, v):
    if label == "Excess Return" and v is not None:
        return GREEN if v >= 0 else RED
    return INK


def holdings_chunks(h):
    t = h.sort_values(["asset_class", "maturity"]).copy()
    t["pct"] = t.market_value / t.market_value.sum()
    chunks = [t.iloc[i:i + ROWS_PER_TABLE_SLIDE] for i in range(0, len(t), ROWS_PER_TABLE_SLIDE)]
    for n, chunk in enumerate(chunks):
        title = "Holdings" + (f" ({n + 1} of {len(chunks)})" if len(chunks) > 1 else "")
        yield title, chunk


TXN_COLUMNS = [  # header, width (in), alignment
    ("Trade Date", 0.85, PP_ALIGN.LEFT), ("Settle", 0.8, PP_ALIGN.LEFT), ("Type", 0.75, PP_ALIGN.LEFT),
    ("Security", 2.4, PP_ALIGN.LEFT), ("Coupon", 0.6, PP_ALIGN.RIGHT), ("Maturity", 0.85, PP_ALIGN.RIGHT),
    ("Par", 1.0, PP_ALIGN.RIGHT), ("Price", 0.7, PP_ALIGN.RIGHT), ("Principal", 1.05, PP_ALIGN.RIGHT),
    ("Accrued", 0.8, PP_ALIGN.RIGHT), ("Net Amount", 1.1, PP_ALIGN.RIGHT), ("Realized G/L", 1.05, PP_ALIGN.RIGHT),
]
TXN_ROWS_PER_PAGE = 14


def transaction_pages(gl, as_of):
    """Yields (title, rows) pages; rows are lists of (text, color, bold) cells, with a totals row last."""
    period = f"{gl['q_start']:%m/%d}–{pd.Timestamp(as_of):%m/%d/%y}"
    tx = gl["trades_qtd"]
    if tx is None or tx.empty:
        yield f"Transactions · Last 3 Months · {period}", [[("No buys, sales or maturities in the last 3 months", GREY, False)]
                                               + [("", INK, False)] * (len(TXN_COLUMNS) - 1)]
        return
    rows = []
    for r in tx.itertuples(index=False):
        g = r.realized_gain_loss
        rows.append([(f"{r.trade_date:%m/%d/%y}", INK, False), (f"{r.settle_date:%m/%d/%y}", INK, False),
                     (r.type, INK, r.type != "Buy"), (r.issuer, INK, False), (f"{r.coupon:.3f}", INK, False),
                     (f"{r.maturity:%m/%d/%Y}", INK, False), (f"{r.par:,.0f}", INK, False),
                     (f"{r.price:.3f}", INK, False), (money(r.principal), INK, False),
                     (money(r.accrued), INK, False), (money(r.net_amount), INK, False),
                     ("—" if pd.isna(g) else money(g, True), gl_color(g), not pd.isna(g))])
    buys, sells = (tx.type == "Buy").sum(), (tx.type != "Buy").sum()
    total = [(f"Total · {buys} buys · {sells} sales/maturities", NAVY, True)] + [("", INK, False)] * 9 + \
            [(money(tx.net_amount.sum()), NAVY, True),
             (money(tx.realized_gain_loss.fillna(0).sum(), True), gl_color(tx.realized_gain_loss.sum()), True)]
    pages = -(-(len(rows) + 1) // TXN_ROWS_PER_PAGE)          # +1 leaves room for the totals row
    size = -(-len(rows) // pages)                               # spread trades evenly across pages
    chunks = [rows[i:i + size] for i in range(0, len(rows), size)]
    for n, chunk in enumerate(chunks):
        page = f" ({n + 1}/{len(chunks)})" if len(chunks) > 1 else ""
        yield f"Transactions · Last 3 Months · {period}{page}", chunk + ([total] if n == len(chunks) - 1 else [])


DISCLOSURE = (
    f"{FIRM} is a fictional firm created for a demonstration project. All issuers, "
    "holdings, benchmarks and figures in this report are illustrative and do not represent "
    "any real portfolio, client, index or security. Performance is hypothetical, simulated "
    "separately from the holdings using each strategy's average effective duration, and shown "
    "gross of fees; it is measured through the last month-end before the report date. Holdings are "
    "valued on the report date unless the footer shows a different valuation date. Market values "
    "reflect clean prices and exclude accrued interest. Yields are modeled market yields to worst; "
    "effective duration reflects a single modeled call date. Yields and durations are market-value "
    "weighted. Average credit quality maps ratings to a numeric scale, averages rated holdings by "
    "market value and rounds to the nearest rating; unrated holdings appear as NR. Annual coupon "
    "income is par × coupon; estimated yield income is market value × yield. "
    "Cost basis is the clean purchase price, not adjusted for premium or discount amortization. "
    "Realized gains and losses are shown for the current tax year (calendar year to date) and the "
    "last 3 months; gain and loss figures are estimates and not tax advice. "
    "This report is not investment advice."
)


# ---------- PDF (drawn directly with matplotlib, no other software needed) ----------
PAGE_W, PAGE_H = 13.333, 7.5
ALIGN_NAMES = {PP_ALIGN.LEFT: "left", PP_ALIGN.RIGHT: "right", PP_ALIGN.CENTER: "center"}


class PdfPage:
    """One landscape page, positioned in inches from the top-left like the slides."""

    def __init__(self, pdf):
        self.pdf = pdf
        self.fig = plt.figure(figsize=(PAGE_W, PAGE_H))
        self.fig.patch.set_facecolor("white")

    def rect(self, left, top, width, height, fill):
        self.fig.add_artist(Rectangle(
            (left / PAGE_W, 1 - (top + height) / PAGE_H), width / PAGE_W, height / PAGE_H,
            transform=self.fig.transFigure, facecolor=fill, edgecolor="none", zorder=0))

    def text(self, s, x, top, size=12, color=NAVY, bold=False, ha="left", va="top", **kw):
        self.fig.text(x / PAGE_W, 1 - top / PAGE_H, s, fontsize=size, color=color,
                      weight="bold" if bold else "normal", ha=ha, va=va, zorder=2, **kw)

    def image(self, png, left, top, width=None, height=None):
        img = plt.imread(io.BytesIO(png), format="png")
        ih, iw = img.shape[:2]
        if width is None:
            width = height * iw / ih
        else:
            height = width * ih / iw
        ax = self.fig.add_axes([left / PAGE_W, 1 - (top + height) / PAGE_H,
                                width / PAGE_W, height / PAGE_H])
        ax.imshow(img, aspect="auto")
        ax.axis("off")

    def save(self):
        self.pdf.savefig(self.fig)
        plt.close(self.fig)


def pdf_frame(pdf, title, ctx):
    ctx["page"] += 1
    pg = PdfPage(pdf)
    pg.rect(0, 0, PAGE_W, 0.95, NAVY)
    pg.rect(0, 0.95, PAGE_W, 0.05, GOLD)
    pg.text(title, 0.6, 0.475, 24, "#FFFFFF", True, va="center")
    pg.text(FIRM.upper(), 12.7, 0.475, 14, GOLD, True, ha="right", va="center")
    pg.text(f"{ctx['name']}  |  As of {ctx['as_of_label']}{ctx.get('holdings_note', '')}", 0.6, 7.15, 9, GREY, va="center")
    pg.text(f"Fictional data for illustration only  |  {ctx['page']}",
            12.7, 7.15, 9, GREY, ha="right", va="center")
    return pg


def pdf_table(pg, left, top, widths, row_h, header, header_aligns, rows, aligns, size):
    """rows: list of rows, each a list of (text, color, bold) cells."""
    def draw_row(cells, y, fill, row_aligns):
        pg.rect(left, y, sum(widths), row_h, fill)
        x = left
        for (text, color, bold), w, align in zip(cells, widths, row_aligns):
            tx = {"left": x + 0.08, "right": x + w - 0.08, "center": x + w / 2}[align]
            pg.text(str(text), tx, y + row_h / 2, size, color, bold, ha=align, va="center")
            x += w

    draw_row([(h, "#FFFFFF", True) for h in header], top, NAVY, header_aligns)
    for i, cells in enumerate(rows, start=1):
        draw_row(cells, top + i * row_h, LIGHT if i % 2 == 0 else "#FFFFFF", aligns)


def build_pdf(path, h, pv, views, ctx):
    ctx = dict(ctx, page=0)
    charts = {
        "asset_class": donut(views["asset_class"], "Asset\nClass"),
        "sector": donut(views["sector"], "Sector"),
        "rating": donut(views["rating"], "Credit\nQuality"),
        "maturity": bar(views["maturity"], "Maturity Distribution (% of market value)"),
        "duration": bar(views["duration"], "Contribution to Effective Duration (years)", pct=False),
    }
    if pv:
        pv = dict(pv, growth=growth_chart(pv["p"], pv["bench"]),
                  calendar=calendar_chart(pv["p"], pv["bench"]))
    meta = {"Title": f"{FIRM} Portfolio Review - {ctx['name']}", "Author": FIRM}
    with PdfPages(path, metadata=meta) as pdf:
        # Cover
        ctx["page"] += 1
        pg = PdfPage(pdf)
        pg.rect(0, 0, PAGE_W, PAGE_H, NAVY)
        pg.text(FIRM.upper(), 0.9, 1.7, 20, GOLD, True)
        pg.text("Portfolio Review", 0.9, 2.2, 40, "#FFFFFF", True)
        pg.rect(0.8, 3.1, 1.2, 0.06, GOLD)
        pg.text(ctx["name"], 0.9, 3.4, 22, "#FFFFFF")
        pg.text(f"Prepared for {ctx['client']}", 0.9, 4.1, 16, "#8DA9C4")
        pg.text(f"As of {ctx['as_of_label']}", 0.9, 4.6, 16, "#8DA9C4")
        pg.save()

        # Summary
        pg = pdf_frame(pdf, "Portfolio Summary", ctx)
        metrics = summary_metrics(h, ctx["as_of"], ctx.get("gl"))
        rows_n = -(-len(metrics) // 3)
        pitch = 5.5 / rows_n
        for i, (label, value, *color) in enumerate(metrics):
            r, c = divmod(i, 3)
            left, top = 0.45 + c * 2.45, 1.3 + r * pitch
            pg.rect(left, top, 2.33, pitch - 0.1, LIGHT)
            pg.rect(left, top, 0.07, pitch - 0.1, GOLD)
            pg.text(label.upper(), left + 0.3, top + 0.18, 8.5, GREY, True)
            pg.text(value, left + 0.3, top + 0.48, 17 if rows_n > 4 else 19, color[0] if color else NAVY, True)
        pg.image(charts["asset_class"], 8.4, 1.25, height=5.6)
        pg.save()

        # Performance
        if pv:
            pg = pdf_frame(pdf, "Performance", ctx)
            pg.text(pv["subtitle"], 0.65, 1.15, 12, GREY)
            rows = []
            for i, (label, vals) in enumerate(pv["rows"], start=1):
                bold = i != 2
                rows.append([(label, INK, bold)] + [
                    (fmt_pct(vals[p]), perf_cell_color(label, vals[p]), bold) for p in PERIODS])
            widths = [3.0] + [1.15] * len(PERIODS)
            aligns = ["left"] + ["center"] * len(PERIODS)
            pdf_table(pg, 0.55, 1.5, widths, 0.37, ["Period"] + PERIODS, aligns, rows, aligns, 11)
            pg.image(pv["growth"], 0.45, 3.3, width=6.1)
            pg.image(pv["calendar"], 6.8, 3.3, width=6.1)
            pg.text(PERF_NOTE, 0.65, 6.72, 8, GREY)
            pg.save()

        # Composition
        pg = pdf_frame(pdf, "Portfolio Composition", ctx)
        pg.image(charts["sector"], 1.2, 1.25, height=5.6)
        pg.image(charts["rating"], 7.6, 1.25, height=5.6)
        pg.save()

        # Maturity & duration
        pg = pdf_frame(pdf, "Maturity & Duration Profile", ctx)
        pg.image(charts["maturity"], 0.4, 1.5, width=6.2)
        pg.image(charts["duration"], 6.8, 1.5, width=6.2)
        pg.save()

        # Holdings
        aligns = [ALIGN_NAMES[c[3]] for c in COLUMNS]
        for title, chunk in holdings_chunks(h):
            pg = pdf_frame(pdf, title, ctx)
            rows = [[(fmt(r), INK, False) for _, _, fmt, _ in COLUMNS]
                    for r in chunk.itertuples(index=False)]
            pdf_table(pg, 0.6, 1.25, [c[1] for c in COLUMNS], 0.34,
                      [c[0] for c in COLUMNS], aligns, rows, aligns, 9)
            pg.save()

        # Transactions
        if ctx.get("gl"):
            widths = [c[1] for c in TXN_COLUMNS]
            aligns = [ALIGN_NAMES[c[2]] for c in TXN_COLUMNS]
            for title, rows in transaction_pages(ctx["gl"], ctx["as_of"]):
                pg = pdf_frame(pdf, title, ctx)
                pdf_table(pg, 0.6, 1.25, widths, 0.34, [c[0] for c in TXN_COLUMNS], aligns, rows, aligns, 8.5)
                pg.save()

        # Disclosures
        pg = pdf_frame(pdf, "Important Information", ctx)
        pg.text(textwrap.fill(DISCLOSURE, 115), 0.9, 1.7, 14, GREY, linespacing=1.6)
        pg.save()


# ---------- PowerPoint (fills the template's placeholders with native, editable content) ----------
TEMPLATE = APP / "templates" / "UO_Capital_Template.pptx"


def rgb(hex_color):
    return RGBColor.from_string(hex_color.lstrip("#"))


def style_cell(cell, text, fill, color, bold, align, size=10):
    cell.fill.solid()
    cell.fill.fore_color.rgb = rgb(fill)
    cell.margin_left = cell.margin_right = Inches(0.06)
    cell.margin_top = cell.margin_bottom = Inches(0.03)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = cell.text_frame.paragraphs[0]
    p.alignment = align
    run = p.add_run()
    run.text = str(text)
    f = run.font
    f.size, f.bold = Pt(size), bold
    f.color.rgb = rgb(color)


def new_slide(prs, layout, title, ctx):
    s = prs.slides.add_slide(ctx["layouts"][layout])
    if s.shapes.title is not None:
        s.shapes.title.text = title
    for ph in s.placeholders:
        if ph.placeholder_format.idx == 20:
            ph.text = f"{ctx['name']}  |  As of {ctx['as_of_label']}{ctx.get('holdings_note', '')}"
    return s


def ph(slide, idx):
    return next(p for p in slide.placeholders if p.placeholder_format.idx == idx)


def insert_table(placeholder, rows, cols, widths, row_h):
    frame = placeholder.insert_table(rows, cols)
    tbl = frame.table
    tbl.first_row, tbl.horz_banding = True, False
    for j, w in enumerate(widths):
        tbl.columns[j].width = Inches(w)
    for row in tbl.rows:
        row.height = Inches(row_h)
    frame.width, frame.height = Inches(sum(widths)), Inches(row_h * rows)
    return tbl


# ---------- Native chart helpers ----------
def chart_title(chart, text):
    chart.has_title = True
    tf = chart.chart_title.text_frame
    tf.text = text
    font = tf.paragraphs[0].runs[0].font
    font.size, font.bold = Pt(12), True
    font.color.rgb = rgb(NAVY)


def style_axes_native(chart, number_format):
    va, ca = chart.value_axis, chart.category_axis
    va.has_major_gridlines = True
    va.major_gridlines.format.line.color.rgb = rgb("#E4E7EB")
    va.format.line.fill.background()
    va.tick_labels.number_format = number_format
    va.tick_labels.number_format_is_linked = False
    ca.format.line.color.rgb = rgb("#B8C2CC")
    ca.major_tick_mark = ca.minor_tick_mark = XL_TICK_MARK.NONE
    for axis in (va, ca):
        axis.tick_labels.font.size = Pt(9)
        axis.tick_labels.font.color.rgb = rgb(GREY)


LEGEND_CODES = {XL_LEGEND_POSITION.BOTTOM: "b", XL_LEGEND_POSITION.RIGHT: "r",
                XL_LEGEND_POSITION.TOP: "t", XL_LEGEND_POSITION.LEFT: "l"}


def legend(chart, position=XL_LEGEND_POSITION.BOTTOM, size=10):
    chart.has_legend = True
    chart.legend.position = position
    chart.legend._element.find(qn("c:legendPos")).set("val", LEGEND_CODES[position])
    chart.legend.include_in_layout = False
    chart.legend.font.size = Pt(size)
    chart.legend.font.color.rgb = rgb(INK)


def month_labels(chart, n, rotate=True, target=30):
    """'Sep 19' style category labels: show about `target` of them, optionally rotated vertical."""
    ax = chart.category_axis._element
    skip = str(max(1, -(-n // target)))
    no_multi = ax.find(qn("c:noMultiLvlLbl"))
    for tag in ("c:tickLblSkip", "c:tickMarkSkip"):
        node = ax.find(qn(tag))
        if node is None:
            node = etree.Element(qn(tag))
            if no_multi is not None:
                no_multi.addprevious(node)
            else:
                ax.append(node)
        node.set("val", skip)
    if rotate:
        body = ax.find(qn("c:txPr")).find(qn("a:bodyPr"))
        body.set("rot", "-5400000")
        body.set("vert", "horz")


def fix_layout(element, x, y, w, h, inner=False):
    """Pin a chart part (plot area or legend) to a fixed position, as fractions of the chart,
    so PowerPoint does not reflow it."""
    layout = element.find(qn("c:layout"))
    if layout is None:
        layout = etree.SubElement(element, qn("c:layout"))
        element.insert(0, layout)
    for child in list(layout):
        layout.remove(child)
    manual = etree.SubElement(layout, qn("c:manualLayout"))
    if inner:
        etree.SubElement(manual, qn("c:layoutTarget")).set("val", "inner")
    for tag, val in (("xMode", "edge"), ("yMode", "edge"), ("x", x), ("y", y), ("w", w), ("h", h)):
        etree.SubElement(manual, qn(f"c:{tag}")).set("val", str(val))


def native_donut(placeholder, weights, title, legend_right=True):
    colors = [PALETTE[i % len(PALETTE)] for i, v in enumerate(weights) if v > 0]  # fixed per category
    weights = weights[weights > 0]
    colors = ["#B8C2CC" if k == "NR" else c for k, c in zip(weights.index, colors)]   # unrated in grey
    data = CategoryChartData(number_format="0.0%")
    labels = [f"{k}   {v:.1%}" for k, v in weights.items()]
    data.categories = labels
    data.add_series(title, [float(v) for v in weights.values])
    chart = placeholder.insert_chart(XL_CHART_TYPE.DOUGHNUT, data).chart
    chart_title(chart, title)
    plot = chart.plots[0]
    plot.vary_by_categories = True
    plot._element.find(qn("c:holeSize")).set("val", "62")
    for i, point in enumerate(plot.series[0].points):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = rgb(colors[i])
        point.format.line.color.rgb = rgb("#FFFFFF")
        point.format.line.width = Pt(1.5)

    # Standard layouts only: manual positioning isn't supported by every viewer (Keynote, Quick Look)
    legend(chart, XL_LEGEND_POSITION.RIGHT if legend_right else XL_LEGEND_POSITION.BOTTOM, 11)


def native_columns(placeholder, values, title, number_format):
    data = CategoryChartData(number_format=number_format)
    data.categories = [str(i) for i in values.index]
    data.add_series(title, [float(v) for v in values.values])
    chart = placeholder.insert_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, data).chart
    chart_title(chart, title)
    chart.has_legend = False
    plot = chart.plots[0]
    plot.gap_width = 60
    plot.has_data_labels = True
    labels = plot.data_labels
    labels.number_format, labels.number_format_is_linked = number_format, False
    labels.position = XL_LABEL_POSITION.OUTSIDE_END
    labels.font.size = Pt(9)
    labels.font.color.rgb = rgb(GREY)
    series = plot.series[0]
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = rgb(NAVY)
    style_axes_native(chart, number_format)


def native_growth(placeholder, p, bench):
    start = (p.month_end.iloc[0] - pd.offsets.MonthEnd(1)).date()
    data = CategoryChartData(number_format="$#,##0")
    dates = [start] + [d.date() for d in p.month_end]
    data.categories = [f"{d:%b %y}" for d in dates]                  # e.g. "Sep 19"
    lows = []
    for col, label in [("portfolio_return", "Portfolio"), ("benchmark_return", bench)]:
        values = [10000.0] + list(10000 * (1 + p[col]).cumprod())
        lows.append(min(values))
        data.add_series(label, values)
    chart = placeholder.insert_chart(XL_CHART_TYPE.LINE, data).chart
    chart_title(chart, "Growth of $10,000 Since Inception")
    legend(chart, XL_LEGEND_POSITION.BOTTOM, 9)
    for series, color in zip(chart.plots[0].series, (NAVY, GOLD)):
        series.smooth = False
        series.marker.style = XL_MARKER_STYLE.NONE
        series.format.line.color.rgb = rgb(color)
        series.format.line.width = Pt(1.75)
    style_axes_native(chart, "$#,##0")
    chart.value_axis.minimum_scale = float(np.floor(min(lows) / 1000) * 1000)
    month_labels(chart, len(dates), rotate=False, target=8)


def native_calendar(placeholder, p, bench):
    cols = ["portfolio_return", "benchmark_return"]
    yearly = p.groupby(p.month_end.dt.year)[cols].agg(lambda s: (1 + s).prod() - 1).tail(8)
    labels = [str(y) for y in yearly.index]
    if p.month_end.iloc[-1].month != 12:
        labels[-1] += " YTD"
    data = CategoryChartData(number_format="0.0%")
    data.categories = labels
    data.add_series("Portfolio", [float(v) for v in yearly.portfolio_return])
    data.add_series(bench, [float(v) for v in yearly.benchmark_return])
    chart = placeholder.insert_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, data).chart
    chart_title(chart, "Calendar Year Returns")
    legend(chart, XL_LEGEND_POSITION.BOTTOM, 9)
    plot = chart.plots[0]
    plot.gap_width, plot.overlap = 70, -10
    for series, color in zip(plot.series, (NAVY, GOLD)):
        series.format.fill.solid()
        series.format.fill.fore_color.rgb = rgb(color)
        series.invert_if_negative = False
    style_axes_native(chart, "0%")
    chart.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW


# ---------- Slides ----------
def cover_slide(prs, ctx):
    s = prs.slides.add_slide(ctx["layouts"]["UO Cover"])
    s.shapes.title.text = "Portfolio Review"
    ph(s, 1).text = ctx["name"]
    ph(s, 10).text = f"Prepared for {ctx['client']}"
    ph(s, 11).text = f"As of {ctx['as_of_label']}"


def summary_slide(prs, h, ctx, views):
    s = new_slide(prs, "UO Summary", "Portfolio Summary", ctx)
    metrics = summary_metrics(h, ctx["as_of"], ctx.get("gl"))
    rows_n = -(-len(metrics) // 3)
    tbl = insert_table(ph(s, 10), rows_n, 3, [2.45, 2.45, 2.45], 5.4 / rows_n)
    tbl.first_row = False
    for i, (label, value, *color) in enumerate(metrics):
        cell = tbl.cell(*divmod(i, 3))
        cell.fill.solid()
        cell.fill.fore_color.rgb = rgb(LIGHT)
        cell.margin_left = Inches(0.22)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        big = 17 if rows_n > 4 else 19
        for k, (text, size, color) in enumerate([(label.upper(), 9, GREY), (value, big, color[0] if color else NAVY)]):
            para = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            run = para.add_run()
            run.text = text
            run.font.size, run.font.bold = Pt(size), True
            run.font.color.rgb = rgb(color)
    native_donut(ph(s, 11), views["asset_class"], "Asset Class", legend_right=False)


def performance_slide(prs, pv, ctx):
    s = new_slide(prs, "UO Table and Two Charts", "Performance", ctx)
    ph(s, 12).text = pv["subtitle"]
    ph(s, 14).text = PERF_NOTE
    tbl = insert_table(ph(s, 10), 4, len(PERIODS) + 1, [3.0] + [1.15] * len(PERIODS), 0.37)
    style_cell(tbl.cell(0, 0), "Period", NAVY, "#FFFFFF", True, PP_ALIGN.LEFT, 11)
    for j, period in enumerate(PERIODS, start=1):
        style_cell(tbl.cell(0, j), period, NAVY, "#FFFFFF", True, PP_ALIGN.CENTER, 11)
    for i, (label, vals) in enumerate(pv["rows"], start=1):
        fill = LIGHT if i % 2 == 0 else "#FFFFFF"
        style_cell(tbl.cell(i, 0), label, fill, INK, i != 2, PP_ALIGN.LEFT, 11)
        for j, period in enumerate(PERIODS, start=1):
            v = vals[period]
            style_cell(tbl.cell(i, j), fmt_pct(v), fill, perf_cell_color(label, v),
                       i != 2, PP_ALIGN.CENTER, 11)
    native_growth(ph(s, 11), pv["p"], pv["bench"])
    native_calendar(ph(s, 13), pv["p"], pv["bench"])


def composition_slide(prs, ctx, views):
    s = new_slide(prs, "UO Two Charts", "Portfolio Composition", ctx)
    native_donut(ph(s, 10), views["sector"], "Sector")
    native_donut(ph(s, 11), views["rating"], "Credit Quality")


def maturity_slide(prs, ctx, views):
    s = new_slide(prs, "UO Two Charts", "Maturity & Duration Profile", ctx)
    native_columns(ph(s, 10), views["maturity"], "Maturity Distribution (% of market value)", "0.0%")
    native_columns(ph(s, 11), views["duration"], "Contribution to Effective Duration (years)", "0.00")


def holdings_slides(prs, h, ctx):
    widths = [c[1] for c in COLUMNS]
    for title, chunk in holdings_chunks(h):
        s = new_slide(prs, "UO Table", title, ctx)
        tbl = insert_table(ph(s, 10), len(chunk) + 1, len(COLUMNS), widths, 0.33)
        for j, (head, _, _, align) in enumerate(COLUMNS):
            style_cell(tbl.cell(0, j), head, NAVY, "#FFFFFF", True, align, 9)
        for i, r in enumerate(chunk.itertuples(index=False), start=1):
            fill = LIGHT if i % 2 == 0 else "#FFFFFF"
            for j, (_, _, fmt, align) in enumerate(COLUMNS):
                style_cell(tbl.cell(i, j), fmt(r), fill, INK, False, align, 9)


def transactions_slides(prs, ctx):
    widths = [c[1] for c in TXN_COLUMNS]
    for title, rows in transaction_pages(ctx["gl"], ctx["as_of"]):
        s = new_slide(prs, "UO Table", title, ctx)
        tbl = insert_table(ph(s, 10), len(rows) + 1, len(TXN_COLUMNS), widths, 0.33)
        for j, (head, _, align) in enumerate(TXN_COLUMNS):
            style_cell(tbl.cell(0, j), head, NAVY, "#FFFFFF", True, align, 9)
        for i, row in enumerate(rows, start=1):
            fill = LIGHT if i % 2 == 0 else "#FFFFFF"
            for j, ((text, color, bold), (_, _, align)) in enumerate(zip(row, TXN_COLUMNS)):
                style_cell(tbl.cell(i, j), text, fill, color, bold, align, 8.5)
        if len(rows) == 1 and rows[0][0][0].startswith("No "):        # no trades: one wide message cell
            tbl.cell(1, 0).merge(tbl.cell(1, len(TXN_COLUMNS) - 1))
        if rows[-1][0][0].startswith("Total"):                        # totals label spans the text columns
            tbl.cell(len(rows), 0).merge(tbl.cell(len(rows), 7))


def disclosures_slide(prs, ctx):
    s = new_slide(prs, "UO Text", "Important Information", ctx)
    ph(s, 10).text = DISCLOSURE


def build_pptx(path, h, pv, views, ctx):
    if not TEMPLATE.exists():
        import make_template
        make_template.build()
    prs = Presentation(TEMPLATE)
    ctx = dict(ctx, layouts={layout.name: layout for layout in prs.slide_layouts})
    cover_slide(prs, ctx)
    summary_slide(prs, h, ctx, views)
    if pv:
        performance_slide(prs, pv, ctx)
    composition_slide(prs, ctx, views)
    maturity_slide(prs, ctx, views)
    holdings_slides(prs, h, ctx)
    if ctx.get("gl"):
        transactions_slides(prs, ctx)
    disclosures_slide(prs, ctx)
    prs.save(path)


# ---------- Build ----------
def client_folder(name):
    """Folder-safe client name (letters, digits, spaces, . _ -)."""
    return re.sub(r"[^\w .-]", "", name).strip(" .") or "Client"


def build_portfolio(df, perf, pid, cfg, holdings_date=None):
    as_of = pd.Timestamp(cfg["as_of"])
    h = df[(df.portfolio_id == pid) & (df.maturity > as_of)].copy()
    hd = pd.Timestamp(holdings_date or as_of)
    ctx = {"name": PORTFOLIO_NAMES.get(pid, pid), "client": cfg["client"],
           "as_of": as_of, "as_of_label": nice_date(as_of), "page": 0,
           "holdings_note": "" if hd == as_of else f"  |  Holdings valued {hd:%m/%d/%y}"}

    grp = h.rating.fillna("").str.rstrip("+-")
    h["rating_group"] = grp.where(grp.isin(RATING_ORDER[:-1]), "NR")
    h["sector_group"] = np.where(
        h.asset_class == "Muni",
        np.where(h.sector.str.startswith("Revenue"), "Muni Revenue", "Muni GO"),
        h.sector)
    years = (h.maturity - as_of).dt.days / 365.25
    h["maturity_bucket"] = pd.cut(years, MAT_BINS, labels=MAT_LABELS)
    mv = h.market_value.sum()
    dur_contrib = (h.effective_duration * h.market_value / mv).groupby(h.asset_class).sum()

    views = {
        "asset_class": weights_by(h, "asset_class"),
        "sector": weights_by(h, "sector_group"),
        "rating": weights_by(h, "rating_group", RATING_ORDER),
        "maturity": weights_by(h, "maturity_bucket", MAT_LABELS),
        "duration": dur_contrib,
    }
    pv = perf_view(perf, pid, as_of)
    ctx["gl"] = gains_and_trades(pid, as_of, h)

    folder = dated_folder(cfg["out_dir"] / client_folder(cfg["client"]) / STRATEGY_FOLDERS.get(pid, pid), as_of)
    stem = folder / f"UO Capital. {STRATEGY_FOLDERS.get(pid, pid)}. {as_of:%m.%d.%y}"
    if cfg["format"] in ("pptx", "both", "all"):
        build_pptx(stem.parent / (stem.name + ".pptx"), h, pv, views, ctx)
        print(f"   ✓ PowerPoint: {(stem.parent / (stem.name + '.pptx'))}")
    if cfg["format"] in ("pdf", "both", "all"):
        build_pdf(stem.parent / (stem.name + ".pdf"), h, pv, views, ctx)
        print(f"   ✓ PDF:        {(stem.parent / (stem.name + '.pdf'))}")


def main():
    banner()
    index = holdings_index()
    AVAILABLE_DATES.update(d for files in index.values() for d in files)
    print(f"   Holdings files: {len(AVAILABLE_DATES)} business days, "
          f"{min(AVAILABLE_DATES):%m/%d/%y} to {max(AVAILABLE_DATES):%m/%d/%y}\n")
    perf = load_performance()
    if perf is None:
        print("   (No Performance History.csv found, so the performance page is skipped.)\n")

    ports = [p for p in STRATEGY_FOLDERS if p in index]
    cfg = get_settings(ports)
    cfg["out_dir"].mkdir(parents=True, exist_ok=True)

    print()
    built, failed = 0, []
    static_ports = [] if cfg["format"] == "html" else cfg["portfolios"]
    for pid in static_ports:
        print(f"Building {PORTFOLIO_NAMES.get(pid, pid)}...")
        df, hdate = load_holdings(index, pid, cfg["as_of"])
        if df is None:
            failed.append(pid)
            continue
        errors, warnings = validate_holdings(df, cfg["as_of"])
        for w in warnings:
            print(f"   ! {w}")
        if errors:
            print("   ✗ Holdings failed validation, report not built: " + "; ".join(errors))
            failed.append(pid)
            continue
        try:                                     # one bad portfolio never stops the others
            build_portfolio(df, perf, pid, cfg, hdate)
            built += 2 if cfg["format"] in ("both", "all") else 1
        except Exception as e:
            print(f"   ✗ Could not build this report: {type(e).__name__}: {e}")
            failed.append(pid)

    where = cfg["out_dir"] / client_folder(cfg["client"])
    if cfg["format"] in ("html", "all"):
        from build_portal import export_html
        try:
            export_html(BASE / "data", cfg["out_dir"], cfg["client"], cfg["as_of"],
                        cfg["portfolios"], cfg["sections"], restrict=cfg["restrict"])
            built += 1
        except Exception as exc:
            print(f"   ✗ HTML export failed: {exc}")
            failed.append("HTML")
    print(f"Completed {built} export(s) under {where}" if built else "No reports built.")
    if failed:
        print("Skipped: " + ", ".join(failed))
    if not built:
        return
    if sys.platform == "darwin" and menu(
            "Open the folder now?", [("Yes, open it", True), ("No, I'm done", False)], back=False):
        target = where
        if len(cfg["portfolios"]) == 1 and cfg["format"] not in ("html", "all"):
            pid = cfg["portfolios"][0]
            target = target / STRATEGY_FOLDERS.get(pid, pid) / f"{cfg['as_of']:%Y}" / f"{cfg['as_of']:%m}"
        subprocess.run(["open", str(target)])


if __name__ == "__main__":
    main()
