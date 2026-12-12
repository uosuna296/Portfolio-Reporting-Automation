# Portfolio Reporting Automation

Automated fixed income client reporting in Python. One command turns a holdings file into branded, client-ready portfolio reviews — as an **editable PowerPoint deck** and a **PDF** — for any portfolio and as-of date.

This is a from-scratch rebuild of a reporting tool I built and use in production on a fixed income investment team. The firm (**UO Capital**), issuers, holdings and returns here are all fictional; the workflow and analytics mirror the real thing.

![Portfolio summary with unrealized and realized gains/losses](docs/screenshots/summary.png)

## What it does

- **Interactive menu** – pick the as-of date, portfolios, output format and client name with arrow keys; go back at any step
- **Bond market calendar** – as-of dates must be SIFMA US bond market business days (holidays like Veterans Day are rejected with the prior business day suggested)
- **Daily holdings and trade archive** – one holdings file per strategy per SIFMA business day (plus a transactions file on any day with trades): `data/holdings/Long Duration/2026/12/Holdings. Long Duration. 12.11.26.csv`; pick any as-of date and the report uses that day's file
- **Organized output** – reports are filed by strategy, year and month: `output/Long Duration/2026/12/UO Capital. Long Duration. 12.11.26.pdf`
- **Portfolio analytics** – market and par value, book yield, yield to worst, modified and effective duration (call-adjusted), average maturity and credit quality, coupon and yield income
- **Performance** – MTD, QTD, YTD, 1/3/5/10-year and since-inception returns vs. a benchmark, growth of $10,000, calendar-year returns
- **Composition** – asset class, sector, credit quality, maturity distribution and contribution to duration
- **Holdings detail** – paginated holdings tables with price, market value, weight, yield and duration
- **Gains and losses** – unrealized G/L from cost basis, and realized G/L for the current tax year and quarter, on the summary page
- **Transactions** – quarter-to-date buys, sales and maturities with trade/settle dates, price, principal, accrued, net amount and realized G/L per trade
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

python build_reports.py
```

```
==============================================================
   UO CAPITAL  |  Portfolio Report Builder
==============================================================
? As-of date? Enter keeps it, or type MM/DD/YY: [12/11/26]
? Which portfolio? All portfolios
? Which output format? PowerPoint and PDF
? Client name for the cover page? [Sample Client]

Building Intermediate Duration Fixed Income...
   ✓ PowerPoint: output/UO_Capital_MED_DUR_12-11-26.pptx
   ✓ PDF:        output/UO_Capital_MED_DUR_12-11-26.pdf
```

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
| `data/` | `holdings/` and `transactions/` by strategy, year and month, plus `Performance History.csv` |

## Built with

Python · pandas · NumPy · matplotlib · python-pptx · questionary · pandas_market_calendars

## Roadmap

- [ ] Live market data from the FRED API (Treasury curve and corporate spreads) to price holdings daily
- [ ] Market chart pack: rates, curve and spread charts in the same branded format
- [ ] Split into a package with unit tests

## About

Built by **Ulises Osuna** — Senior Analyst, Fixed Income Investments, focused on municipal and Treasury portfolios and on automating investment workflows with Python.

*All data is synthetic and for demonstration only. Not investment advice.*
