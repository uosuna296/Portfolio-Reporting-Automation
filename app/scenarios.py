"""Rate scenario engine: full revaluation of every bond under a Treasury curve shock.

The interactive page runs the same math in JavaScript (portal_template.html); this module is
the reference implementation the tests check, and build_portal.py uses it to cross-check the
page's numbers.

Conventions
- A scenario is a Treasury shift in basis points at the 2, 10 and 30 year points, linear in
  maturity between them and flat outside them (shorter than 2 years moves with the 2-year,
  longer than 30 years with the 30-year).
- Each bond's yield moves with the Treasury shift at its maturity. Corporate spreads are held
  constant; municipal yields move by `muni_beta` x the Treasury shift (muni yields are modeled
  as a ratio of Treasuries, 70% by default).
- Every bond is repriced to worst after the shock, so callable bonds keep their call option:
  gains are capped when rates fall and the bond extends to maturity when rates rise.
- The shock is instantaneous. The 12-month return estimate adds the portfolio's current yield
  to the price impact (no roll-down, reinvestment or spread change).
"""
from datetime import date
from functools import lru_cache

from dateutil.relativedelta import relativedelta

MUNI_BETA = 0.70
KEY_TENORS = (1, 2, 5, 10, 20, 30)
BUMP_BP = 25

SCENARIOS = {   # name: (2y, 10y, 30y) shift in bp
    "No change": (0, 0, 0),
    "Parallel -200": (-200, -200, -200), "Parallel -100": (-100, -100, -100),
    "Parallel -50": (-50, -50, -50), "Parallel -25": (-25, -25, -25),
    "Parallel +25": (25, 25, 25), "Parallel +50": (50, 50, 50),
    "Parallel +100": (100, 100, 100), "Parallel +200": (200, 200, 200),
    "Bull steepener": (-100, -50, -25), "Bear steepener": (25, 75, 100),
    "Bull flattener": (-25, -75, -100), "Bear flattener": (100, 50, 25),
}


def shift_at(years, shock):
    """Treasury shift in bp at a maturity, from (2y, 10y, 30y) shift points."""
    s2, s10, s30 = shock
    if years <= 2:
        return s2
    if years <= 10:
        return s2 + (s10 - s2) * (years - 2) / 8
    if years <= 30:
        return s10 + (s30 - s10) * (years - 10) / 20
    return s30


@lru_cache(maxsize=None)
def _schedule(end, settle):
    k = 0
    while end - relativedelta(months=6 * (k + 1)) > settle:
        k += 1
    nxt, prev = end - relativedelta(months=6 * k), end - relativedelta(months=6 * (k + 1))
    return k + 1, (nxt - settle).days / (nxt - prev).days


def dirty_to(end, coupon, y, settle):
    """Dirty price per 100 for a semiannual bond redeemed at par on `end` (y in decimal)."""
    n, w = _schedule(end, settle)
    v = 1 / (1 + y / 2)
    annuity = v ** w * (1 - v ** n) / (1 - v) if abs(1 - v) > 1e-12 else n
    return coupon / 2 * annuity + 100 * v ** (n - 1 + w)


def dirty_worst(bond, y, settle):
    p = dirty_to(bond["maturity"], bond["coupon"], y, settle)
    call = bond.get("call_date")
    if call and call > settle:
        p = min(p, dirty_to(call, bond["coupon"], y, settle))
    return p


def years_between(a, b):
    return (b - a).days / 365.25


def yield_move(bond, settle, shock, muni_beta=MUNI_BETA):
    """Bond yield change in decimal for a Treasury shock."""
    bp = shift_at(years_between(settle, bond["maturity"]), shock)
    if bond["asset_class"] == "Muni":
        bp *= muni_beta
    return bp / 10000


def bond_change(bond, settle, shock, muni_beta=MUNI_BETA):
    """Change in market value ($) of one position."""
    y = bond["market_yield"] / 100
    base = dirty_worst(bond, y, settle)
    new = dirty_worst(bond, y + yield_move(bond, settle, shock, muni_beta), settle)
    return bond["par"] * (new - base) / 100


def portfolio_scenario(bonds, settle, shock, muni_beta=MUNI_BETA):
    mv = sum(b["market_value"] for b in bonds)
    change = sum(bond_change(b, settle, shock, muni_beta) for b in bonds)
    ytw = sum(b["market_yield"] * b["market_value"] for b in bonds) / mv
    return {"change": change, "pct": 100 * change / mv, "horizon_12m": ytw + 100 * change / mv}


def key_rate_durations(bonds, settle, muni_beta=MUNI_BETA, bump=BUMP_BP):
    """Treasury key-rate durations: +/- bump at one key tenor, fading linearly to the neighbors.
    Their sum is the portfolio's Treasury-equivalent duration (munis count at muni_beta)."""
    mv = sum(b["market_value"] for b in bonds)
    out = {}
    for i, k in enumerate(KEY_TENORS):
        lo = KEY_TENORS[i - 1] if i else None
        hi = KEY_TENORS[i + 1] if i + 1 < len(KEY_TENORS) else None

        def weight(t):
            if t <= k:
                return 1.0 if lo is None or t >= k else max(0.0, (t - lo) / (k - lo))
            return 1.0 if hi is None else max(0.0, (hi - t) / (hi - k))

        total = 0.0
        for b in bonds:
            t = years_between(settle, b["maturity"])
            beta = muni_beta if b["asset_class"] == "Muni" else 1.0
            dy = bump / 10000 * weight(t) * beta
            if dy == 0:
                continue
            y = b["market_yield"] / 100
            up, dn = dirty_worst(b, y + dy, settle), dirty_worst(b, y - dy, settle)
            total += b["par"] * (dn - up) / 100 / (2 * bump / 10000)
        out[k] = total / mv
    return out


def as_bonds(frame):
    """Holdings DataFrame -> list of dicts with python dates, ready for the functions above."""
    rows = []
    for r in frame.itertuples(index=False):
        call = r.call_date.date() if hasattr(r.call_date, "date") and str(r.call_date) != "NaT" else None
        rows.append({"security_id": r.security_id, "asset_class": r.asset_class, "coupon": float(r.coupon),
                     "maturity": r.maturity.date() if hasattr(r.maturity, "date") else r.maturity,
                     "call_date": call, "par": float(r.par), "market_yield": float(r.market_yield),
                     "market_value": float(r.market_value)})
    return rows
