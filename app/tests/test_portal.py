"""Portal data validation and browser-side calculations."""
import subprocess
import sys
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import build_portal as portal

DAY = date(2026, 6, 30)
BOND = dict(security_id="001", issuer="A & <i>Trust</i>", sector="Government", rating="AA",
            asset_class="Treasury", coupon=4, maturity="2030-06-30", call_date=None,
            purchase_date="2024-06-30", cost_price=100, par=1000, market_yield=3.5,
            dollar_price=110, market_value=1100, effective_duration=3.6,
            modified_duration=3.7, book_yield=4)


@pytest.mark.parametrize("field,value", [
    ("purchase_date", None), ("rating", None), ("market_yield", None),
    ("market_value", 0), ("cost_price", float("inf")), ("book_yield", "oops"),
    ("call_date", "bad"), ("purchase_date", "2027-01-01"),
])
def test_invalid_holdings(tmp_path, field, value):
    path = tmp_path / "bad.csv"
    pd.DataFrame([{**BOND, field: value}]).to_csv(path, index=False)
    with pytest.raises(ValueError, match=f"SHORT_DUR {DAY} security 001 .*{field}"):
        portal.portfolio_payload("SHORT_DUR", {DAY: path}, None, DAY)


def test_portal(tmp_path, monkeypatch):
    for folder in portal.STRATEGY_FOLDERS.values():
        dest = tmp_path / "holdings" / folder
        dest.mkdir(parents=True)
        pd.DataFrame([BOND, dict(BOND, security_id="002", dollar_price=90, market_value=900,
                                 asset_class="Muni", call_date="2028-06-30")]).to_csv(
            dest / "Holdings. Test. 06.30.26.csv", index=False)
    pd.DataFrame([dict(portfolio_id="SHORT_DUR", month_end=month, portfolio_return=.01,
                       benchmark_return=.02, benchmark_name="Index")
                  for month in ["2026-06-30", "2026-07-31"]]).to_csv(tmp_path / "performance.csv", index=False)
    monkeypatch.setattr(portal, "BASE", tmp_path)
    monkeypatch.setattr(portal, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(sys, "argv", ["build_portal", "--no-open", "--data", str(tmp_path),
                                      "--as-of", "07/31/26", "--client", "Smith </script><i>Trust</i>"])
    portal.main()
    page, = tmp_path.rglob("*.html")
    subprocess.run(["node", Path(__file__).with_name("portal.cjs"), page, "fixture"], check=True)


def test_cost_revision_keeps_history_and_numeric_dates(tmp_path):
    files = {}
    for day, cost in [(date(2026, 6, 29), 99), (DAY, 100)]:
        files[day] = tmp_path / f"{day}.csv"
        pd.DataFrame([dict(BOND, purchase_date=20240630, cost_price=cost)]).to_csv(files[day], index=False)
    payload, _ = portal.portfolio_payload("SHORT_DUR", files, None, DAY)
    security, = payload["secs"]
    assert security["bought"] == "2024-06-30"
    assert [rows[0][-1] for rows in payload["rows"].values()] == [99, 100]


def test_interactive_portfolio_selection(tmp_path, monkeypatch):
    import build_reports

    for folder in portal.STRATEGY_FOLDERS.values():
        dest = tmp_path / "data" / "holdings" / folder
        dest.mkdir(parents=True)
        pd.DataFrame([BOND]).to_csv(dest / "Holdings. Test. 06.30.26.csv", index=False)
    monkeypatch.setattr(portal, "BASE", tmp_path)
    monkeypatch.setattr(portal, "OUTPUT", tmp_path / "output")
    monkeypatch.setattr(sys, "argv", ["build_portal.py"])
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(portal.webbrowser, "open", lambda url: None)
    pages = set()
    for choice in ["all", *portal.STRATEGY_FOLDERS]:
        def select(message, choices, default, back):
            assert default == "all" and not back
            assert choice in dict(choices).values()
            return choice
        monkeypatch.setattr(build_reports, "menu", select)
        portal.main()
        page, = set(tmp_path.rglob("*.html")) - pages
        pages.add(page)
        expected = list(portal.STRATEGY_FOLDERS) if choice == "all" else [choice]
        subprocess.run(["node", Path(__file__).with_name("portal.cjs"), page,
                        "selection", *expected], check=True)


@pytest.mark.parametrize("sections", [[], ["returns"], ["perf"], ["hold"], ["krd", "hold", "perf"], ["scen"]])
def test_html_sections(tmp_path, sections):
    dest = tmp_path / "holdings" / portal.STRATEGY_FOLDERS["SHORT_DUR"]
    dest.mkdir(parents=True)
    pd.DataFrame([BOND]).to_csv(dest / "Holdings. Test. 06.30.26.csv", index=False)
    page = portal.export_html(tmp_path, tmp_path, "Test", DAY, ["SHORT_DUR"], sections)
    subprocess.run(["node", Path(__file__).with_name("portal.cjs"), page, "sections"], check=True)


@pytest.mark.parametrize("fmt", ["html", "all", "both", "pdf", "pptx"])
def test_format_menu(monkeypatch, fmt):
    import build_reports as reports

    monkeypatch.setattr(reports, "AVAILABLE_DATES", {DAY})
    monkeypatch.setattr(reports, "typed", lambda prompt, default, *args, **kwargs: default)
    answers = iter(["SHORT_DUR", fmt, "build"])
    monkeypatch.setattr(reports, "menu", lambda *args, **kwargs: next(answers))
    prompts = []
    def checkbox(*args, **kwargs):
        prompts.append(args[0])
        return ["hold"]
    monkeypatch.setattr(reports.questionary, "checkbox", checkbox)
    monkeypatch.setattr(reports, "answer", lambda result: result)
    settings = reports.get_settings(["SHORT_DUR"])
    assert settings["format"] == fmt
    assert len(prompts) == int(fmt in ("html", "all"))
    if prompts:
        assert settings["sections"] == ["hold"]


@pytest.mark.parametrize("restricted", [False, True])
def test_opening_date_and_cutoff(tmp_path, restricted):
    dest = tmp_path / "holdings" / portal.STRATEGY_FOLDERS["SHORT_DUR"]
    dest.mkdir(parents=True)
    for stamp, name in [("06.30.26", "Initial"), ("07.31.26", "LaterOnly")]:
        pd.DataFrame([dict(BOND, issuer=name, security_id=name)]).to_csv(
            dest / f"Holdings. Test. {stamp}.csv", index=False)
    pd.DataFrame([dict(portfolio_id="SHORT_DUR", month_end=month, portfolio_return=ret,
                       benchmark_return=.01, benchmark_name="Index")
                  for month, ret in [("2026-06-30", .02), ("2026-07-31", .03)]]).to_csv(
                      tmp_path / "performance.csv", index=False)
    page = portal.export_html(tmp_path, tmp_path, "Test", DAY, ["SHORT_DUR"],
                              ["returns", "perf", "hold"], restrict=restricted)
    assert ("LaterOnly" in page.read_text()) == (not restricted)
    assert ("2026-07-31" in page.read_text()) == (not restricted)
    subprocess.run(["node", Path(__file__).with_name("portal.cjs"), page, "dates"], check=True)
