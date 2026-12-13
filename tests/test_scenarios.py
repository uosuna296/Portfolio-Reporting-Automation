"""Rate scenario engine: shifts, full repricing, call options, muni beta and key-rate durations."""
from datetime import date

import pytest

import scenarios as sc

SETTLE = date(2026, 12, 11)


def bond(cls="Treasury", cpn=4.0, mat=date(2036, 12, 11), call=None, y=4.0, par=1_000_000):
    b = {"security_id": "X", "asset_class": cls, "coupon": cpn, "maturity": mat, "call_date": call,
         "par": par, "market_yield": y}
    b["market_value"] = par * (sc.dirty_worst(b, y / 100, SETTLE)) / 100
    return b


def test_shift_profile_interpolates_and_is_flat_outside():
    s = (10, 50, 90)
    assert sc.shift_at(0.5, s) == 10 and sc.shift_at(2, s) == 10
    assert sc.shift_at(6, s) == pytest.approx(30)
    assert sc.shift_at(20, s) == pytest.approx(70)
    assert sc.shift_at(40, s) == 90


def test_zero_shock_changes_nothing():
    assert sc.bond_change(bond(), SETTLE, (0, 0, 0)) == pytest.approx(0, abs=1e-6)


def test_parallel_100_matches_duration_and_convexity():
    b = bond()
    down = sc.portfolio_scenario([b], SETTLE, (-100,) * 3)["pct"]
    up = sc.portfolio_scenario([b], SETTLE, (100,) * 3)["pct"]
    assert -8.6 < up < -7.4                      # 10-year 4% par bond: duration about 8.1
    assert down > -up                            # positive convexity: gains beat losses


def test_callable_premium_bond_has_capped_upside():
    b = bond("Corporate", cpn=5.0, mat=date(2046, 12, 1), call=date(2028, 12, 1), y=4.9)   # near the call: worst-to-call
    gain = sc.bond_change(b, SETTLE, (-100,) * 3)
    loss = sc.bond_change(b, SETTLE, (100,) * 3)
    assert gain < -loss                          # negative convexity: the call caps the gain


def test_muni_moves_by_beta():
    m = bond("Muni")
    t = bond("Treasury")
    assert sc.bond_change(m, SETTLE, (100,) * 3) == pytest.approx(sc.bond_change(t, SETTLE, (70,) * 3), rel=1e-9)
    assert sc.bond_change(m, SETTLE, (100,) * 3, muni_beta=1.0) == pytest.approx(sc.bond_change(t, SETTLE, (100,) * 3))


def test_bear_steepener_hurts_long_bonds_more():
    short, long_ = bond(mat=date(2028, 12, 11)), bond(mat=date(2056, 12, 11))
    shock = sc.SCENARIOS["Bear steepener"]
    s = sc.portfolio_scenario([short], SETTLE, shock)["pct"]
    l = sc.portfolio_scenario([long_], SETTLE, shock)["pct"]
    assert l < s < 0


def test_key_rate_durations_add_up_to_duration():
    bonds = [bond(mat=date(2029, 6, 1)), bond(mat=date(2036, 12, 11)), bond(mat=date(2050, 2, 15))]
    krd = sc.key_rate_durations(bonds, SETTLE)
    mv = sum(b["market_value"] for b in bonds)
    dv = (sc.portfolio_scenario(bonds, SETTLE, (-1,) * 3)["change"] - sc.portfolio_scenario(bonds, SETTLE, (1,) * 3)["change"]) / 2
    duration = dv / mv * 10000
    assert sum(krd.values()) == pytest.approx(duration, rel=0.02)
    assert krd[1] == pytest.approx(0, abs=0.05)  # nothing shorter than two years


def test_twelve_month_estimate_adds_yield():
    b = bond(y=4.0)
    r = sc.portfolio_scenario([b], SETTLE, (0, 0, 0))
    assert r["horizon_12m"] == pytest.approx(4.0)
