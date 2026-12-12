"""Generate mock holdings and performance history for the UO Capital demo.

    python generate_data.py

Writes data/sample_portfolios.csv and data/performance.csv. All issuers,
holdings and returns are fictional. Prices and durations are calculated
from an illustrative Treasury curve plus spreads.
"""
import random
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

SEED = 7
AS_OF = pd.Timestamp("2026-12-11")
DATA = Path(__file__).resolve().parent / "data"

# ---------- Market assumptions (percent) ----------
CURVE = {0.25: 3.70, 0.5: 3.65, 1: 3.55, 2: 3.50, 3: 3.55,
         5: 3.70, 7: 3.90, 10: 4.10, 20: 4.60, 30: 4.65}
CORP_OAS = {"AA": 0.55, "A": 0.75, "BBB": 1.05}
MUNI_RATIO = 0.70
MUNI_SPREAD = {"AAA": 0.00, "AA": 0.10, "A": 0.30, "BBB": 0.70}
MUNI_REVENUE_SPREAD = 0.10
BUMP = 0.0025

# ---------- Portfolio setup ----------
# mix = (Treasury, Muni, Corporate) share of holdings
PORTFOLIOS = {
    "SHORT_DUR": dict(code="SD", n=40, years=(0.3, 5.0), mix=(0.30, 0.40, 0.30),
                      inception="2012-06-30", duration=2.3, pickup=0.15,
                      bench="UO Short Blend Index"),
    "MED_DUR": dict(code="MD", n=45, years=(3.0, 12.0), mix=(0.25, 0.45, 0.30),
                    inception="2015-03-31", duration=5.6, pickup=0.25,
                    bench="UO Intermediate Blend Index"),
    "LONG_DUR": dict(code="LD", n=45, years=(10.0, 30.0), mix=(0.25, 0.40, 0.35),
                     inception="2019-09-30", duration=12.5, pickup=0.35,
                     bench="UO Long Blend Index"),
}

# ---------- Fictional names ----------
PREFIX = ["Ash", "Bay", "Briar", "Cedar", "Elm", "Fair", "Glen", "Hawk", "Iron", "Lake",
          "Maple", "North", "Oak", "Pine", "Red", "River", "Silver", "Stone", "West", "Willow"]
SUFFIX = ["brook", "field", "haven", "mont", "ridge", "ton", "vale", "wood", "port", "crest"]
MUNI_TYPES = [
    ("{} County", "GO"), ("City of {}", "GO"),
    ("{} Unified School District", "GO - School District"),
    ("{} Water Authority", "Revenue - Water"),
    ("{} Regional Transit Authority", "Revenue - Transit"),
    ("{} Health Facilities Authority", "Revenue - Hospital"),
    ("{} Turnpike Authority", "Revenue - Toll Road"),
    ("{} Public Power Agency", "Revenue - Electric"),
    ("{} University", "Revenue - Higher Ed"),
    ("Port of {}", "Revenue - Airport"),
    ("{} Housing Finance Agency", "Revenue - Housing"),
]
STATES = ["NY", "CA", "TX", "FL", "IL", "PA", "MA", "NJ", "WA", "OH", "MN", "GA", "NC", "VA", "CO", "MD"]
CORP_TYPES = [
    ("Industrial Corp", "Industrials"), ("Rail Holdings", "Industrials"),
    ("Power & Light", "Utilities"), ("Financial Group", "Financials"), ("Bancorp", "Financials"),
    ("Telecom Inc", "Communications"), ("Health Systems", "Health Care"),
    ("Pharmaceuticals", "Health Care"), ("Energy Partners", "Energy"),
    ("Consumer Brands", "Consumer Staples"), ("Retail Holdings", "Consumer Discretionary"),
    ("Technologies Inc", "Technology"),
]
MUNI_RATINGS = (["AAA", "AA+", "AA", "AA-", "A+", "A", "A-", "BBB+"], [15, 15, 20, 15, 12, 10, 8, 5])
CORP_RATINGS = (["AA-", "A+", "A", "A-", "BBB+", "BBB", "BBB-"], [5, 10, 15, 20, 20, 18, 12])

# ---------- Rate history used for performance (approximate, percent) ----------
YEAR_LEVEL = {2012: 1.0, 2013: 1.5, 2014: 1.8, 2015: 1.6, 2016: 1.5, 2017: 1.9, 2018: 2.7,
              2019: 2.0, 2020: 0.6, 2021: 1.0, 2022: 3.0, 2023: 4.2, 2024: 4.2, 2025: 4.0, 2026: 3.8}
YEAR_CHANGE = {2012: 0.0, 2013: 1.0, 2014: -0.3, 2015: 0.1, 2016: 0.2, 2017: 0.1, 2018: 0.3,
               2019: -0.8, 2020: -1.0, 2021: 0.6, 2022: 2.3, 2023: 0.0, 2024: 0.2, 2025: -0.4, 2026: -0.3}


# ---------- Pricing ----------
def tsy_yield(years):
    pts = sorted(CURVE.items())
    if years <= pts[0][0]:
        return pts[0][1]
    if years >= pts[-1][0]:
        return pts[-1][1]
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= years <= x1:
            return y0 + (y1 - y0) * (years - x0) / (x1 - x0)


def market_yield(asset_class, rating, sector, years):
    base = tsy_yield(years)
    bucket = rating.rstrip("+-")
    if asset_class == "Treasury":
        return base
    if asset_class == "Corporate":
        return base + CORP_OAS[bucket]
    y = base * MUNI_RATIO + MUNI_SPREAD[bucket]
    return y + (MUNI_REVENUE_SPREAD if sector.startswith("Revenue") else 0)


def price_to(end, coupon, y, settle=AS_OF):
    """Clean price and accrued interest for a semiannual bond redeemed at par on `end`."""
    dates, k = [], 0
    while True:
        d = end - relativedelta(months=6 * k)
        if d <= settle:
            prev = d
            break
        dates.append(d)
        k += 1
    dates.reverse()
    nxt = dates[0]
    w = (nxt - settle).days / (nxt - prev).days
    cpn = coupon / 2
    dirty = sum(cpn / (1 + y / 2) ** (i + w) for i in range(len(dates)))
    dirty += 100 / (1 + y / 2) ** (len(dates) - 1 + w)
    accrued = cpn * (1 - w)
    return dirty - accrued, accrued


def price_worst(maturity, call_date, coupon, y):
    p, ai = price_to(maturity, coupon, y)
    if pd.notna(call_date):
        pc, aic = price_to(call_date, coupon, y)
        if pc < p:
            return pc, aic
    return p, ai


# ---------- Holdings ----------
def make_holding(rng, asset_class, years_range, names):
    years = rng.uniform(*years_range)
    maturity = (AS_OF + relativedelta(months=int(round(years * 12)))).replace(day=rng.choice([1, 15]))
    years = (maturity - AS_OF).days / 365.25
    call_date, state = pd.NaT, ""

    if asset_class == "Treasury":
        rating, sector = "AA+", "Government"
        if years < 1:
            issuer, coupon = "US Treasury Bill", 0.0
        else:
            issuer = "US Treasury Note" if years <= 10 else "US Treasury Bond"
            coupon = round(tsy_yield(years) * 8 + rng.uniform(-2, 2)) / 8
        par = rng.choice([1_000_000, 1_500_000, 2_000_000])
    elif asset_class == "Muni":
        template, sector = rng.choice(MUNI_TYPES)
        issuer, state = template.format(names.pop()), rng.choice(STATES)
        rating = rng.choices(*MUNI_RATINGS)[0]
        coupon = rng.choices([5.0, 4.0, 3.0], [70, 25, 5])[0]
        if years > 8:  # 10-year-style call, between 1.5 and 9.5 years from now
            k = rng.randint(max(2, ceil(years - 9.5)), int(years - 1.5))
            call_date = maturity - relativedelta(years=k)
        par = rng.choice([250_000, 500_000, 750_000, 1_000_000, 1_500_000])
    else:
        kind, sector = rng.choice(CORP_TYPES)
        issuer = f"{names.pop()} {kind}"
        rating = rng.choices(*CORP_RATINGS)[0]
        coupon = round(market_yield("Corporate", rating, sector, years) * 8 + rng.uniform(-3, 3)) / 8
        par = rng.choice([250_000, 500_000, 750_000, 1_000_000, 1_500_000])

    y = market_yield(asset_class, rating, sector, years) / 100
    price, accrued = price_worst(maturity, call_date, coupon, y)
    dirty = price + accrued

    # Modified duration: to maturity. Effective duration: to worst, re-evaluated at each shift.
    up = sum(price_to(maturity, coupon, y + BUMP))
    dn = sum(price_to(maturity, coupon, y - BUMP))
    mid = sum(price_to(maturity, coupon, y))
    mod_dur = (dn - up) / (2 * mid * BUMP)
    up_e = sum(price_worst(maturity, call_date, coupon, y + BUMP))
    dn_e = sum(price_worst(maturity, call_date, coupon, y - BUMP))
    eff_dur = (dn_e - up_e) / (2 * dirty * BUMP)

    return {
        "asset_class": asset_class, "issuer": issuer, "sector": sector, "state": state,
        "coupon": coupon, "maturity": maturity.date(), "rating": rating,
        "call_date": call_date.date() if pd.notna(call_date) else "", "par": par,
        "book_yield": round(max(0.5, y * 100 + rng.gauss(0.15, 0.35)), 2),
        "market_yield": round(y * 100, 2), "dollar_price": round(price, 3),
        "market_value": round(par * price / 100, 2),
        "modified_duration": round(mod_dur, 2), "effective_duration": round(eff_dur, 2),
    }


def build_holdings(rng):
    names = [p + s for p in PREFIX for s in SUFFIX]
    rng.shuffle(names)
    rows = []
    for pid, cfg in PORTFOLIOS.items():
        n_tsy = round(cfg["n"] * cfg["mix"][0])
        n_muni = round(cfg["n"] * cfg["mix"][1])
        classes = ["Treasury"] * n_tsy + ["Muni"] * n_muni + ["Corporate"] * (cfg["n"] - n_tsy - n_muni)
        holdings = [make_holding(rng, c, cfg["years"], names) for c in classes]
        holdings.sort(key=lambda h: (h["asset_class"], h["maturity"]))
        for i, h in enumerate(holdings, 1):
            rows.append({"portfolio_id": pid, "security_id": f"{cfg['code']}{i:02d}", **h})
    cols = ["portfolio_id", "security_id", "asset_class", "issuer", "sector", "state", "coupon",
            "maturity", "rating", "call_date", "par", "book_yield", "market_yield", "dollar_price",
            "market_value", "modified_duration", "effective_duration"]
    return pd.DataFrame(rows)[cols]


# ---------- Performance ----------
def build_performance(nprng):
    months = pd.date_range("2012-06-30", "2026-11-30", freq="ME")
    dy = np.array([YEAR_CHANGE[m.year] / 12 for m in months]) + nprng.normal(0, 0.06, len(months))
    level = np.array([YEAR_LEVEL[m.year] for m in months])
    rows = []
    for pid, cfg in PORTFOLIOS.items():
        d = cfg["duration"]
        carry = (level + 0.05 * d) / 1200
        bench_noise = nprng.normal(0, 0.0004 + 0.0001 * d, len(months))
        bench = carry - d * dy / 100 + bench_noise
        port = carry + cfg["pickup"] / 1200 - 0.95 * d * dy / 100 + bench_noise \
            + nprng.normal(0, 0.0006, len(months))
        start = pd.Timestamp(cfg["inception"])
        for i, m in enumerate(months):
            if m > start:
                rows.append({"portfolio_id": pid, "month_end": m.date(),
                             "portfolio_return": round(port[i], 6),
                             "benchmark_return": round(bench[i], 6),
                             "benchmark_name": cfg["bench"]})
    return pd.DataFrame(rows)


def main():
    DATA.mkdir(exist_ok=True)
    holdings = build_holdings(random.Random(SEED))
    holdings.to_csv(DATA / "sample_portfolios.csv", index=False)
    perf = build_performance(np.random.default_rng(SEED))
    perf.to_csv(DATA / "performance.csv", index=False)
    print(f"Saved {len(holdings)} holdings to data/sample_portfolios.csv")
    print(f"Saved {len(perf)} monthly returns to data/performance.csv")
    print(holdings.groupby("portfolio_id").market_value.sum().map("${:,.0f}".format))


if __name__ == "__main__":
    main()
