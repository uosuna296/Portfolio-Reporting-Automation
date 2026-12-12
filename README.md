# Portfolio Reporting Automation

Automated fixed income client reporting in Python. One command turns a holdings file into branded, client-ready portfolio reviews — as an **editable PowerPoint deck** and a **PDF** — for any portfolio and as-of date.

This is a from-scratch rebuild of a reporting tool I built and use in production on a fixed income investment team. The firm (**UO Capital**), issuers, holdings and returns here are all fictional; the workflow and analytics mirror the real thing.

![Performance page](docs/screenshots/performance.png)

## What it does

- **Interactive menu** – pick the as-of date, portfolios, output format and client name with arrow keys; go back at any step
- **Portfolio analytics** – market and par value, book yield, yield to worst, modified and effective duration (call-adjusted), average maturity and credit quality, coupon and yield income
- **Performance** – MTD, QTD, YTD, 1/3/5/10-year and since-inception returns vs. a benchmark, growth of $10,000, calendar-year returns
- **Composition** – asset class, sector, credit quality, maturity distribution and contribution to duration
- **Holdings detail** – paginated holdings tables with price, market value, weight, yield and duration
- **Editable PowerPoint** – built on a branded slide-master template with native PowerPoint charts and tables (right-click → Edit Data), not pictures
- **PDF** – drawn directly in Python, no Office or LibreOffice needed

| Summary | Composition |
|---|---|
| ![Summary](docs/screenshots/summary.png) | ![Composition](docs/screenshots/composition.png) |
| **Maturity & duration** | **Holdings** |
| ![Maturity](docs/screenshots/maturity.png) | ![Holdings](docs/screenshots/holdings.png) |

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
data/sample_portfolios.csv ─┐
data/performance.csv ───────┼─► analytics ─┬─► PowerPoint (template placeholders + native charts)
templates/UO_Capital_…pptx ─┘              └─► PDF (matplotlib)
```

| File | Purpose |
|---|---|
| `build_reports.py` | Menu, analytics, PowerPoint and PDF builders |
| `generate_data.py` | Creates the mock portfolios (130 munis, corporates and Treasuries) and monthly return history; prices and durations come from a Treasury curve plus spreads |
| `make_template.py` | Builds the branded PowerPoint template: theme colors, slide master, and named layouts |
| `templates/` | The template the decks are built on — restyle it in PowerPoint (View → Slide Master) and every report follows |
| `data/` | Sample holdings and performance |

## Built with

Python · pandas · NumPy · matplotlib · python-pptx · questionary

## Roadmap

- [ ] Live market data from the FRED API (Treasury curve and corporate spreads) to price holdings daily
- [ ] Market chart pack: rates, curve and spread charts in the same branded format
- [ ] Split into a package with unit tests

## About

Built by **Ulises Osuna** — Senior Analyst, Fixed Income Investments, focused on municipal and Treasury portfolios and on automating investment workflows with Python.

*All data is synthetic and for demonstration only. Not investment advice.*
