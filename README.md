# Portfolio Reporting Automation

[![tests](https://github.com/uosuna296/Portfolio-Reporting-Automation/actions/workflows/tests.yml/badge.svg)](https://github.com/uosuna296/Portfolio-Reporting-Automation/actions/workflows/tests.yml)

Generate fixed income reports from one holdings archive. Choose a date, one strategy or all three, and the formats you need.

| Format | Use it for |
|---|---|
| Interactive HTML | Explore holdings, switch dates, compare benchmark returns and model yield curve shifts |
| PowerPoint | Edit slides and native charts for a client meeting |
| PDF | Share a fixed report for a specific valuation date |

[Quick start](#quick-start) · [Export menu](#unified-export-menu) · [HTML guide](#interactive-html-analytics) · [Sample reports](#report-pages) · [Tests](#tests)

I developed this project independently, drawing on my experience building and using a fixed income client reporting tool at work.

The public project goes beyond the workflow I implemented at work. It explores how a detailed history of holdings and transactions can support interactive portfolio analysis, interest rate scenario modeling and reporting across multiple formats.

**UO Capital** is a fictional firm. All holdings, transactions, issuers, prices, returns and client details in this project are synthetic. This project is not affiliated with or endorsed by my employer.

![Portfolio summary with unrealized and realized gains/losses](app/docs/screenshots/summary.png)

## Unified export menu

Double-click **Build Reports.command** (or run `python app/build_reports.py`) for the full menu. Choose the date and portfolio, then PowerPoint, PDF, both, interactive HTML, or all three formats. HTML exports include a snapshot. Press Space to toggle rate scenarios, key-rate durations, holdings, the performance table and the growth chart, then Enter to continue. All sections start selected.

The HTML opens on the selected holdings date or the most recent prior date. **By default the file includes later records in the archive.** Latest jumps to the final available holdings date and Reset all returns to the opening date. Monthly performance runs through the last available month-end on or before the displayed date. Regenerate to include new data.

To exclude later holdings and performance, check **Restrict data to the selected date** in the HTML options or run `python app/build_portal.py --as-of 09/30/26 --restrict`. Restricted files have a separate filename. PDF and PowerPoint reports continue to use the requested date.

Section choices control presentation. The HTML contains underlying position data for interactive calculations even when the holdings table is off. Rebuilding the same portfolio selection for the same client and date replaces its HTML file.

## Interactive HTML analytics

The dashboard opens in a browser without a Python server. It embeds the selected portfolios and loads Plotly, fonts and the PDF export library over the internet.

- Switch between Short, Intermediate and Long Duration strategies when included.
- Apply parallel shifts, steepeners, flatteners or custom 2-, 10- and 30-year shocks. Expand **Methodology and assumptions** to inspect the modeled Treasury and municipal shifts.
- Review key-rate durations and price impacts by maturity or asset class. Select a holding to inspect its price, yield and return history.
- Compare portfolio, benchmark and excess returns from month-to-date through inception. Adjust the growth chart dates independently.
- Expand charts to export PNG images or PDF pages.

Double-click **Build HTML Portal.command** (or run `python app/build_portal.py` in the project terminal). Use the arrow keys to select one portfolio or **All portfolios**, then press Enter. The page opens in your browser. Subset filenames include the strategies so the combined page stays intact.

Both builders use the same holdings archive, portfolio menu, calendar and virtual environment. Run `python app/build_reports.py` for PowerPoint and PDF.

For automation, passing options or running without a terminal skips the menu. All portfolios are included unless you specify IDs.

```sh
python app/build_portal.py --portfolios SHORT_DUR --no-open
python app/build_portal.py --client "Sample Client" --as-of 11/30/26
```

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

PowerPoint and PDF exports produce one report per strategy. These examples show Intermediate Duration on December 11, 2026.

| Cover | Performance vs. benchmark |
|---|---|
| ![Cover](app/docs/screenshots/cover.png) | ![Performance](app/docs/screenshots/performance.png) |
| **Composition: sector and credit quality** | **Maturity and duration profile** |
| ![Composition](app/docs/screenshots/composition.png) | ![Maturity](app/docs/screenshots/maturity.png) |
| **Holdings detail** | **Transactions with realized gain/loss (last 3 months)** |
| ![Holdings](app/docs/screenshots/holdings.png) | ![Transactions](app/docs/screenshots/transactions.png) |

## Quick start

The repository includes synthetic data. These commands use Python 3.11 on macOS or Linux. Node.js is only needed for tests.

```bash
git clone https://github.com/uosuna296/Portfolio-Reporting-Automation.git
cd Portfolio-Reporting-Automation
python3 -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt

python app/build_reports.py
```

```
==============================================================
   UO CAPITAL  |  Portfolio Report Builder
==============================================================
   Holdings files: 238 business days, 12/31/25 to 12/11/26

? As-of date (SIFMA business day)? Enter keeps it, or type MM/DD/YY: [12/11/26]
? Which portfolio? All portfolios
? Which output format? PowerPoint and PDF
? Client name for the report? [Sample Client]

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

Use the project virtual environment and Node.js 22. GitHub Actions runs these checks on pushes and pull requests.

```bash
cd app
python -m pip install pytest
npm ci
python -m pytest -q
```

The suite checks bond pricing, duration, returns, validation and calendar rules. It also runs the dashboard JavaScript in jsdom with chart drawing stubbed, compares scenario calculations against Python, and verifies navigation and restricted exports.

## How it works

The menu passes a common date, portfolio selection, client name and destination to each builder. The static reports use holdings for the valuation date. HTML packages daily positions and monthly returns for browser-side exploration.

The project folder holds only what you use: the `.command` launchers, `data/` and `output/`. All the code is in `app/`:

| File | Purpose |
|---|---|
| `app/build_reports.py` | Shared export menu, analytics, PowerPoint and PDF builders |
| `app/build_portal.py` | Packages holdings and performance into the selected HTML views |
| `app/portal_template.html` | Browser controls, charts, tables and export actions |
| `app/scenarios.py` | Reference calculations for rate shocks and key-rate durations |
| `app/generate_data.py` | Simulates each strategy day by day over SIFMA business days (rates and spreads move, bonds are repriced, mature and are traded monthly) and writes the daily holdings and transactions archive (with cost basis and realized/unrealized G/L) plus the monthly performance history |
| `app/bond_calendar.py` | SIFMA business-day calendar (pandas_market_calendars) and dated folders |
| `app/make_template.py` | Builds the branded PowerPoint template: theme colors, slide master, and named layouts |
| `app/templates/` | The template the decks are built on — restyle it in PowerPoint (View → Slide Master) and every report follows |
| `app/tests/` | pytest suite (runs in GitHub Actions) |
| `data/` | `holdings/` and `transactions/` by strategy, year and month, plus `Performance History.csv` |

## Built with

Python · pandas · NumPy · matplotlib · python-pptx · questionary · pandas_market_calendars · Plotly.js · jsPDF · jsdom · pytest · GitHub Actions

Developed with [Claude Code](https://www.anthropic.com/claude-code) as an AI pair programmer.

## Roadmap

- [ ] Live market data from the FRED API (Treasury curve and corporate spreads) to price holdings daily
- [ ] Market chart pack: rates, curve and spread charts in the same branded format
- [x] Unit tests and continuous integration
- [ ] Split into a package

## About

Built by **Ulises Osuna** — Senior Analyst, Fixed Income Investments, focused on municipal and Treasury portfolios and on automating investment workflows with Python.

*All data is synthetic and for demonstration only. Independently developed; not affiliated with any employer. Not investment advice.*
