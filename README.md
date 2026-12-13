# Portfolio Reporting Automation

[![tests](https://github.com/uosuna296/Portfolio-Reporting-Automation/actions/workflows/tests.yml/badge.svg)](https://github.com/uosuna296/Portfolio-Reporting-Automation/actions/workflows/tests.yml)

Automated fixed income client reporting in Python. One command turns a holdings file into branded, client-ready portfolio reviews — as an **editable PowerPoint deck** and a **PDF** — for any portfolio and as-of date.

This is a from-scratch rebuild of a reporting tool I built and use in production on a fixed income investment team. The firm (**UO Capital**), issuers, holdings and returns here are all fictional; the workflow and analytics mirror the real thing.

![Portfolio summary with unrealized and realized gains/losses](docs/screenshots/summary.png)

## What it does

- **Interactive menu** – pick the as-of date, portfolios, output format and client name with arrow keys; go back at any step
- **Bond market calendar** – as-of dates must be SIFMA US bond market business days (holidays like Veterans Day are rejected with the prior business day suggested)
- **Daily holdings and trade archive** – one holdings file per strategy per SIFMA business day (plus a transactions file on any day with trades): `data/holdings/Long Duration/2026/12/Holdings. Long Duration. 12.11.26.csv`; pick any as-of date and the report uses that day's file
- **Organized output** – reports are filed by client, strategy, year and month, so two clients never overwrite each other: `output/Sample Client/Long Duration/2026/12/UO Capital. Long Duration. 12.11.26.pdf`
- **Data checks before anything is built** – required columns, duplicate positions, missing prices or durations, call dates after maturity and market value vs. par × price; a portfolio that fails is skipped with the reasons listed, and unrated bonds show as NR
- **Stale-data guard** – if the as-of date has no holdings file, the report uses the most recent file within 5 business days and says so in the footer ("Holdings valued 12/10/26"); older data is refused
- **Portfolio analytics** – market and par value, book yield, yield to worst, modified and effective duration (call-adjusted), average maturity and credit quality, coupon and yield income
- **Performance** – MTD, QTD, YTD, 1/3/5/10-year and since-inception returns vs. a benchmark, growth of $10,000, calendar-year returns
- **Composition** – asset class, sector, credit quality, maturity distribution and contribution to duration
- **Holdings detail** – paginated holdings tables with price, market value, weight, yield and duration
- **Gains and losses** – unrealized G/L from cost basis, plus realized G/L for the current tax year and the last 3 months, on the summary page
- **Transactions** – buys, sales and maturities over the last 3 months with trade/settle dates, price, principal, accrued, net amount and realized G/L per trade
- **Editable PowerPoint** – built on a branded slide-master template with native PowerPoint charts and tables (right-click → Edit Data), not pictures
- **PDF** – drawn directly in Python, no Office or LibreOffice needed

## Report pages

Every report is a branded deck (editable PowerPoint and PDF) for one strategy and as-of date: shown here for the Intermediate Duration strategy as of 12/11/26.

| Cover | Performance vs. benchmark |
|---|---|
| ![Cover](docs/screenshots/cover.png) | ![Performance](docs/screenshots/performance.png) |
| **Composition: sector and credit quality** | **Maturity and duration profile** |
| ![Composition](docs/screenshots/composition.png) | ![Maturity](docs/screenshots/maturity.png) |
| **Holdings detail** | **Transactions with realized gain/loss (last 3 months)** |
| ![Holdings](docs/screenshots/holdings.png) | ![Transactions](docs/screenshots/transactions.png) |

## Quick start

```bash
git clone https://github.com/uosuna296/Portfolio-Reporting-Automation.git
cd Portfolio-Reporting-Automation
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python generate_data.py      # builds the sample holdings and transactions archive
                             # (later runs need --overwrite to replace it)
python build_reports.py
```

```
==============================================================
   UO CAPITAL  |  Portfolio Report Builder
==============================================================
   Holdings files: 238 business days, 12/31/25 to 12/11/26

? As-of date (SIFMA business day)? Enter keeps it, or type MM/DD/YY: [12/11/26]
? Which portfolio? All portfolios
? Which output format? PowerPoint and PDF
? Client name for the cover page? [Sample Client]

Building Intermediate Duration Fixed Income...
   ✓ PowerPoint: output/Sample Client/Intermediate Duration/2026/12/UO Capital. Intermediate Duration. 12.11.26.pptx
   ✓ PDF:        output/Sample Client/Intermediate Duration/2026/12/UO Capital. Intermediate Duration. 12.11.26.pdf
```

## Methodology notes

- Holdings, issuers, trades and returns are synthetic; UO Capital is a fictional firm.
- Prices use a Treasury curve plus spreads (muni ratio and credit spreads by rating); yields are modeled yield to worst with one call date per bond.
- Modified duration holds the cash flows fixed; effective duration re-prices with the call decision re-evaluated, so callable munis show the difference.
- Performance is hypothetical, simulated to match each strategy's average effective duration, and shown gross of fees through the last month-end.
- Cost basis is the clean purchase price with no amortization; realized G/L covers the current tax year and the last 3 months.

The full disclosures are on the last page of every report.

## Tests

```bash
pip install pytest
pytest
```

19 tests cover bond pricing and accrued interest, modified vs. effective duration for callable bonds, trailing and annualized returns, holdings validation, file naming and the SIFMA calendar. They run automatically on every push via GitHub Actions.

## How it works

```
data/holdings/<strategy>/… ─┐
data/Performance History ──┼─► analytics ─┬─► PowerPoint (template placeholders + native charts)
templates/UO_Capital_…pptx ─┘              └─► PDF (matplotlib)
```

| File | Purpose |
|---|---|
| `build_reports.py` | Menu, analytics, PowerPoint and PDF builders |
| `generate_data.py` | Simulates each strategy day by day over SIFMA business days (rates and spreads move, bonds are repriced, mature and are traded monthly) and writes the daily holdings and transactions archive (with cost basis and realized/unrealized G/L) plus the monthly performance history |
| `bond_calendar.py` | SIFMA business-day calendar (pandas_market_calendars) and dated folders |
| `make_template.py` | Builds the branded PowerPoint template: theme colors, slide master, and named layouts |
| `templates/` | The template the decks are built on — restyle it in PowerPoint (View → Slide Master) and every report follows |
| `tests/` | pytest suite (runs in GitHub Actions) |
| `data/` | `holdings/` and `transactions/` by strategy, year and month, plus `Performance History.csv` |

## Built with

Python · pandas · NumPy · matplotlib · python-pptx · questionary · pandas_market_calendars · pytest · GitHub Actions

Developed with [Claude Code](https://www.anthropic.com/claude-code) as an AI pair programmer.

## Roadmap

- [ ] Live market data from the FRED API (Treasury curve and corporate spreads) to price holdings daily
- [ ] Market chart pack: rates, curve and spread charts in the same branded format
- [x] Unit tests and continuous integration
- [ ] Split into a package

## About

Built by **Ulises Osuna** — Senior Analyst, Fixed Income Investments, focused on municipal and Treasury portfolios and on automating investment workflows with Python.

*All data is synthetic and for demonstration only. Independently developed; not affiliated with any employer. Not investment advice.*
