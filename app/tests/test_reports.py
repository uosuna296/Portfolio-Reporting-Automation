"""Tests for bond math, return calculations, validation and naming. Run: pytest"""
from datetime import date

import numpy as np
import pandas as pd
import pytest

import bond_calendar as cal
import build_reports as br
import generate_data as gd

BASE_MKT = {"level": 0.0, "twist": 0.0, "oas": 1.0, "ratio": 0.70}


# ---------- bond pricing ----------
def test_par_bond_prices_at_100_on_a_coupon_date():
    price, accrued = gd.price_to(date(2036, 6, 15), 4.0, 0.04, date(2026, 6, 15))
    assert price == pytest.approx(100.0, abs=1e-9)
    assert accrued == pytest.approx(0.0, abs=1e-9)


def test_zero_coupon_price_is_discounted_par():
    price, _ = gd.price_to(date(2028, 6, 15), 0.0, 0.04, date(2026, 6, 15))
    assert price == pytest.approx(100 / 1.02 ** 4)


def test_accrued_interest_halfway_through_a_period():
    _, accrued = gd.price_to(date(2036, 6, 15), 4.0, 0.04, date(2026, 9, 14))
    assert accrued == pytest.approx(1.0, abs=0.03)           # ~half of a 2.00 semiannual coupon


def test_price_falls_as_yield_rises():
    prices = [gd.price_to(date(2036, 6, 15), 4.0, y, date(2026, 6, 15))[0] for y in (0.03, 0.04, 0.05)]
    assert prices[0] > prices[1] > prices[2]


def make_bond(**kw):
    h = dict(asset_class="Treasury", rating="AA+", sector="Government", coupon=4.0,
             maturity=date(2036, 6, 15), call_date=None, par=1_000_000)
    h.update(kw)
    return h


def test_modified_duration_of_a_10_year_par_bond():
    a = gd.analytics(make_bond(), date(2026, 6, 15), BASE_MKT)
    assert 7.5 < a["modified_duration"] < 8.5
    assert a["effective_duration"] == pytest.approx(a["modified_duration"], abs=0.05)   # no call option
    assert a["market_value"] == pytest.approx(1_000_000 * a["dollar_price"] / 100, abs=10)  # price rounded to 3dp


def test_callable_premium_muni_has_shorter_effective_duration():
    muni = make_bond(asset_class="Muni", rating="AA", sector="GO", coupon=5.0,
                     maturity=date(2046, 6, 15), call_date=date(2031, 6, 15))
    a = gd.analytics(muni, date(2026, 6, 15), BASE_MKT)
    assert a["effective_duration"] < a["modified_duration"] - 2


# ---------- returns ----------
def returns_frame(n, r=0.01):
    months = pd.date_range("2020-01-31", periods=n, freq="ME")
    return pd.DataFrame({"month_end": months, "portfolio_return": r})


def test_trailing_and_annualized_returns():
    p = returns_frame(60)
    out = br.period_returns(p, "portfolio_return")
    assert out["1 Yr"] == pytest.approx(1.01 ** 12 - 1)
    assert out["3 Yr"] == pytest.approx(1.01 ** 12 - 1)     # annualized
    assert out["5 Yr"] == pytest.approx(1.01 ** 12 - 1)
    assert out["10 Yr"] is None                              # not enough history


def test_short_history_since_inception_is_not_annualized():
    out = br.period_returns(returns_frame(6), "portfolio_return")
    assert out["Since Incep."] == pytest.approx(1.01 ** 6 - 1)


# ---------- validation ----------
def holdings(n=3):
    return pd.DataFrame({
        "portfolio_id": "SHORT_DUR", "security_id": [f"S{i}" for i in range(n)], "asset_class": "Treasury",
        "issuer": "US Treasury Note", "sector": "Government", "coupon": 4.0,
        "maturity": pd.Timestamp("2030-01-01"), "call_date": pd.NaT, "rating": "AA+", "par": 1_000_000.0,
        "book_yield": 4.0, "market_yield": 4.0, "dollar_price": 100.0, "market_value": 1_000_000.0,
        "modified_duration": 3.0, "effective_duration": 3.0})


def test_clean_holdings_pass_validation():
    assert br.validate_holdings(holdings(), date(2026, 12, 11)) == ([], [])


def test_validation_catches_bad_holdings():
    h = holdings()
    h.loc[2, "security_id"] = "S0"                  # duplicate
    h.loc[1, "market_value"] = 5.0                  # doesn't match par x price
    h.loc[0, "rating"] = "Baa1"                     # unknown rating -> NR warning
    errors, warnings = br.validate_holdings(h, date(2026, 12, 11))
    assert any("duplicate" in e for e in errors)
    assert any("par × price" in e for e in errors)
    assert any("NR" in w for w in warnings)


def test_validation_requires_columns():
    errors, _ = br.validate_holdings(holdings().drop(columns=["market_value"]), date(2026, 12, 11))
    assert errors and "missing columns" in errors[0]


# ---------- naming, dates, formatting ----------
def test_client_folder_is_filesystem_safe():
    assert br.client_folder("Fastrack Wealth Partners, Inc.") == "Fastrack Wealth Partners Inc"
    assert br.client_folder("///") == "Client"


@pytest.mark.parametrize("text", ["12/11/26", "12-11-26", "121126", "12/11/2026"])
def test_parse_date_formats(text):
    assert br.parse_date(text) == date(2026, 12, 11)


def test_as_of_dates_must_be_bond_market_days():
    assert br.valid_date("12/11/26") is True
    assert "Veterans Day" in br.valid_date("11/11/26")


def test_money_formatting():
    assert br.money(1234.4) == "$1,234"
    assert br.money(-1234.4) == "($1,234)"
    assert br.money(50, signed=True) == "+$50"


def test_calendar_is_installed():
    assert cal.CALENDAR_OK, "pandas_market_calendars must be installed"
