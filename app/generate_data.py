"""Generate the mock holdings history and performance for the UO Capital demo.

    python app/generate_data.py              # first time
    python app/generate_data.py --overwrite  # regenerate (replaces only the files this script made)

Simulates each strategy day by day over SIFMA US bond market business days:
the Treasury curve, credit spreads and muni ratios move every day, every
position is repriced, bonds mature and drop out, and on the first business day
of each month the portfolio sells two positions and buys replacements.

Writes one holdings file per strategy per business day, filed like this:
    data/holdings/Long Duration/2026/12/Holdings. Long Duration. 12.11.26.csv
a transactions file for each day with buys, sales or maturities:
    data/transactions/Long Duration/2026/12/Transactions. Long Duration. 12.01.26.csv
plus monthly returns in data/Performance History.csv.

Every position carries its purchase date and cost; holdings files show cost basis and
unrealized gain/loss, and each sale or maturity records its realized gain/loss. Cost basis
is the clean purchase price (not adjusted for premium/discount amortization).

All issuers, holdings and returns are fictional. The simulated rate path ends at
the illustrative curve below, so the latest files reflect "today's" market.
"""
import random
from datetime import date
from functools import lru_cache
from math import ceil
from pathlib import Path

import numpy as np
import pandas as pd
from dateutil.relativedelta import relativedelta

from bond_calendar import business_days, dated_folder, previous_business_day

SEED = 7
START = date(2025, 12, 31)                       # first holdings date (prior year-end)
END = previous_business_day()                    # latest SIFMA business day
DATA = Path(__file__).resolve().parent.parent / "data"   # the project folder's data/ (code is in app/)
HOLDINGS = DATA / "holdings"
TRANSACTIONS = DATA / "transactions"

# ---------- Market assumptions at END (percent) ----------
CURVE = {0.25: 3.70, 0.5: 3.65, 1: 3.55, 2: 3.50, 3: 3.55,
         5: 3.70, 7: 3.90, 10: 4.10, 20: 4.60, 30: 4.65}
CORP_OAS = {"AA": 0.55, "A": 0.75, "BBB": 1.05}
MUNI_RATIO = 0.70
MUNI_SPREAD = {"AAA": 0.00, "AA": 0.10, "A": 0.30, "BBB": 0.70}
MUNI_REVENUE_SPREAD = 0.10
BUMP = 0.0025
TRADES_PER_MONTH = 2

# ---------- Strategies ----------
# mix = (Treasury, Muni, Corporate) share of holdings
PORTFOLIOS = {
    "SHORT_DUR": dict(name="Short Duration", code="SD", n=40, years=(0.3, 5.0), mix=(0.30, 0.40, 0.30),
                      inception="2012-06-30", duration=2.3, pickup=0.15, bench="UO Short Blend Index"),
    "MED_DUR": dict(name="Intermediate Duration", code="MD", n=45, years=(3.0, 12.0), mix=(0.25, 0.45, 0.30),
                    inception="2015-03-31", duration=5.6, pickup=0.25, bench="UO Intermediate Blend Index"),
    "LONG_DUR": dict(name="Long Duration", code="LD", n=45, years=(10.0, 30.0), mix=(0.25, 0.40, 0.35),
                     inception="2019-09-30", duration=12.5, pickup=0.35, bench="UO Long Blend Index"),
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

# ---------- Rate history used for the long performance record (approximate, percent) ----------
YEAR_LEVEL = {2012: 1.0, 2013: 1.5, 2014: 1.8, 2015: 1.6, 2016: 1.5, 2017: 1.9, 2018: 2.7,
              2019: 2.0, 2020: 0.6, 2021: 1.0, 2022: 3.0, 2023: 4.2, 2024: 4.2, 2025: 4.0, 2026: 3.8}
YEAR_CHANGE = {2012: 0.0, 2013: 1.0, 2014: -0.3, 2015: 0.1, 2016: 0.2, 2017: 0.1, 2018: 0.3,
               2019: -0.8, 2020: -1.0, 2021: 0.6, 2022: 2.3, 2023: 0.0, 2024: 0.2, 2025: -0.4, 2026: -0.3}

TXN_COLUMNS = ["trade_date", "settle_date", "portfolio_id", "type", "security_id", "asset_class", "issuer",
               "coupon", "maturity", "rating", "par", "price", "yield", "principal", "accrued",
               "net_amount", "cost_price", "realized_gain_loss"]
COLUMNS = ["as_of_date", "portfolio_id", "security_id", "asset_class", "issuer", "sector", "state",
           "coupon", "maturity", "rating", "call_date", "par", "purchase_date", "cost_price", "cost_basis",
           "book_yield", "market_yield", "dollar_price", "market_value", "unrealized_gain_loss",
           "modified_duration", "effective_duration"]


# ---------- Daily market path ----------
def bridge(nprng, n, sd):
    """Random walk that starts and ends at zero, so the last day lands on the base assumptions."""
    walk = np.concatenate([[0.0], np.cumsum(nprng.normal(0, sd, n - 1))])
    return walk - np.linspace(0, 1, n) * walk[-1]


def market_path(days, nprng):
    n = len(days)
    level, twist = bridge(nprng, n, 0.045), bridge(nprng, n, 0.015)   # percent
    oas, ratio = np.exp(bridge(nprng, n, 0.012)), bridge(nprng, n, 0.003)
    return {d: dict(level=level[i], twist=twist[i], oas=oas[i], ratio=MUNI_RATIO + ratio[i])
            for i, d in enumerate(days)}


# ---------- Pricing ----------
def tsy_yield(years, mkt):
    pts = sorted(CURVE.items())
    if years <= pts[0][0]:
        base = pts[0][1]
    elif years >= pts[-1][0]:
        base = pts[-1][1]
    else:
        base = next(y0 + (y1 - y0) * (years - x0) / (x1 - x0)
                    for (x0, y0), (x1, y1) in zip(pts, pts[1:]) if x0 <= years <= x1)
    return max(0.05, base + mkt["level"] + mkt["twist"] * (years - 5) / 25)


def market_yield(asset_class, rating, sector, years, mkt):
    base = tsy_yield(years, mkt)
    bucket = rating.rstrip("+-")
    if asset_class == "Treasury":
        return base
    if asset_class == "Corporate":
        return base + CORP_OAS[bucket] * mkt["oas"]
    y = base * mkt["ratio"] + MUNI_SPREAD[bucket]
    return y + (MUNI_REVENUE_SPREAD if sector.startswith("Revenue") else 0)


@lru_cache(maxsize=None)
def schedule(end, settle):
    """Remaining semiannual coupons and the fraction of a period to the next one."""
    k = 0
    while end - relativedelta(months=6 * (k + 1)) > settle:
        k += 1
    nxt, prev = end - relativedelta(months=6 * k), end - relativedelta(months=6 * (k + 1))
    return k + 1, (nxt - settle).days / (nxt - prev).days


def price_to(end, coupon, y, settle):
    """Clean price and accrued interest for a semiannual bond redeemed at par on `end`."""
    n, w = schedule(end, settle)
    v = 1 / (1 + y / 2)
    annuity = v ** w * (1 - v ** n) / (1 - v) if abs(1 - v) > 1e-12 else n
    dirty = coupon / 2 * annuity + 100 * v ** (n - 1 + w)
    accrued = coupon / 2 * (1 - w)
    return dirty - accrued, accrued


def price_worst(h, y, settle):
    p, ai = price_to(h["maturity"], h["coupon"], y, settle)
    if h["call_date"] and h["call_date"] > settle:
        pc, aic = price_to(h["call_date"], h["coupon"], y, settle)
        if pc < p:
            return pc, aic
    return p, ai


def analytics(h, day, mkt):
    years = (h["maturity"] - day).days / 365.25
    y = market_yield(h["asset_class"], h["rating"], h["sector"], years, mkt) / 100
    price, accrued = price_worst(h, y, day)
    dirty = price + accrued
    up = sum(price_to(h["maturity"], h["coupon"], y + BUMP, day))
    dn = sum(price_to(h["maturity"], h["coupon"], y - BUMP, day))
    mid = sum(price_to(h["maturity"], h["coupon"], y, day))
    up_e, dn_e = sum(price_worst(h, y + BUMP, day)), sum(price_worst(h, y - BUMP, day))
    return {
        "market_yield": round(y * 100, 3), "dollar_price": round(price, 3),
        "market_value": round(h["par"] * price / 100, 2), "accrued": accrued,
        "modified_duration": round((dn - up) / (2 * mid * BUMP), 2),
        "effective_duration": round((dn_e - up_e) / (2 * dirty * BUMP), 2),
    }


# ---------- Securities ----------
class Namer:
    def __init__(self, rng):
        self.rng, self.used = rng, []
        self.pool = [p + s for p in PREFIX for s in SUFFIX]
        rng.shuffle(self.pool)

    def take(self):
        name = self.pool.pop() if self.pool else self.rng.choice(self.used)  # reuse issuers once the pool runs out
        self.used.append(name)
        return name


def new_security(rng, asset_class, years_range, namer, day, mkt, seasoned):
    """A bond bought on `day`. Seasoned bonds (the starting portfolio) carry off-market coupons."""
    years = rng.uniform(*years_range)
    maturity = (day + relativedelta(months=int(round(years * 12)))).replace(day=rng.choice([1, 15]))
    if maturity <= day + relativedelta(months=2):
        maturity = day + relativedelta(months=3)
    years = (maturity - day).days / 365.25
    h = dict(asset_class=asset_class, state="", call_date=None, maturity=maturity)

    if asset_class == "Treasury":
        h.update(rating="AA+", sector="Government")
        y = tsy_yield(years, mkt)
        if years < 1:
            h.update(issuer="US Treasury Bill", coupon=0.0)
        else:
            h.update(issuer="US Treasury Note" if years <= 10 else "US Treasury Bond",
                     coupon=round(y * 8 + (rng.uniform(-2, 2) if seasoned else 0)) / 8)
        h["par"] = rng.choice([1_000_000, 1_500_000, 2_000_000])
    elif asset_class == "Muni":
        template, sector = rng.choice(MUNI_TYPES)
        h.update(issuer=template.format(namer.take()), sector=sector, state=rng.choice(STATES),
                 rating=rng.choices(*MUNI_RATINGS)[0], coupon=rng.choices([5.0, 4.0, 3.0], [70, 25, 5])[0],
                 par=rng.choice([250_000, 500_000, 750_000, 1_000_000, 1_500_000]))
        if years > 8:  # 10-year-style call, between 1.5 and 9.5 years out
            k = rng.randint(max(2, ceil(years - 9.5)), int(years - 1.5))
            h["call_date"] = maturity - relativedelta(years=k)
    else:
        kind, sector = rng.choice(CORP_TYPES)
        rating = rng.choices(*CORP_RATINGS)[0]
        y = market_yield("Corporate", rating, sector, years, mkt)
        h.update(issuer=f"{namer.take()} {kind}", sector=sector, rating=rating,
                 coupon=round(y * 8 + (rng.uniform(-3, 3) if seasoned else 0)) / 8,
                 par=rng.choice([250_000, 500_000, 750_000, 1_000_000, 1_500_000]))

    purchase_yield = market_yield(asset_class, h["rating"], h["sector"], years, mkt)
    h["book_yield"] = round(max(0.5, purchase_yield + (rng.gauss(0.15, 0.35) if seasoned else 0)), 3)
    return h


# ---------- Simulation ----------
def simulate(pid, cfg, days, path, rng, namer):
    counter, daily_duration = [0], []

    txns = {}                                                   # day -> list of trades

    def record(day, kind, h, a, price, trade_date=None):
        par = h["par"]
        principal = round(par * price / 100, 2)
        accrued = round(par * a.get("accrued", 0) / 100, 2) if kind != "Maturity" else 0.0
        sign = -1 if kind == "Buy" else 1                       # cash out for buys, in for sales/maturities
        trade = trade_date or day
        txns.setdefault(day, []).append({
            "trade_date": trade, "settle_date": trade if kind == "Maturity" else
            next(d for d in days + [trade + relativedelta(days=3)] if d > trade),
            "portfolio_id": pid, "type": kind, "security_id": h["security_id"],
            "asset_class": h["asset_class"], "issuer": h["issuer"], "coupon": h["coupon"],
            "maturity": h["maturity"], "rating": h["rating"], "par": par, "price": round(price, 3),
            "yield": a.get("market_yield"), "principal": principal, "accrued": accrued,
            "net_amount": round(sign * (principal + accrued), 2), "cost_price": round(h["cost_price"], 3),
            "realized_gain_loss": None if kind == "Buy" else round(par * (price - h["cost_price"]) / 100, 2),
        })

    def buy(cls, day, seasoned=False):
        counter[0] += 1
        h = new_security(rng, cls, cfg["years"], namer, day, path[day], seasoned)
        h["security_id"] = f"{cfg['code']}{counter[0]:03d}"
        if seasoned:   # bought before the history starts: cost = price at its book yield
            y = h["book_yield"] / 100
            h["cost_price"] = round(price_worst(h, y, day)[0], 3)
            h["purchase_date"] = day - relativedelta(days=rng.randint(200, 1400))
        else:          # bought today at the market; book yield = purchase yield
            a = analytics(h, day, path[day])
            h["cost_price"], h["purchase_date"], h["book_yield"] = a["dollar_price"], day, a["market_yield"]
            record(day, "Buy", h, a, a["dollar_price"])
        return h

    n_tsy, n_muni = round(cfg["n"] * cfg["mix"][0]), round(cfg["n"] * cfg["mix"][1])
    target = {"Treasury": n_tsy, "Muni": n_muni, "Corporate": cfg["n"] - n_tsy - n_muni}
    book = [buy(cls, days[0], seasoned=True) for cls, k in target.items() for _ in range(k)]

    folder_root = HOLDINGS / cfg["name"]
    last_month = days[0].month
    for day in days:
        for h in [h for h in book if h["maturity"] <= day]:        # matured bonds redeem at par
            record(day, "Maturity", h, {}, 100.0, trade_date=h["maturity"])
        book = [h for h in book if h["maturity"] > day]
        if day.month != last_month:                                # first business day of the month
            last_month = day.month
            for _ in range(TRADES_PER_MONTH):                      # sell a couple of positions
                sellable = [h for h in book if (h["maturity"] - day).days > 180]
                if sellable:
                    h = rng.choice(sellable)
                    a = analytics(h, day, path[day])
                    record(day, "Sell", h, a, a["dollar_price"])
                    book.remove(h)
            for cls, k in target.items():                          # buy back to the target mix
                have = sum(h["asset_class"] == cls for h in book)
                book += [buy(cls, day) for _ in range(max(0, k - have))]

        rows = []
        for h in sorted(book, key=lambda h: (h["asset_class"], h["maturity"])):
            a = analytics(h, day, path[day])
            a.pop("accrued")
            cost = round(h["par"] * h["cost_price"] / 100, 2)
            rows.append({"as_of_date": day, "portfolio_id": pid, **{k: h[k] for k in (
                "security_id", "asset_class", "issuer", "sector", "state", "coupon", "maturity",
                "rating", "call_date", "par", "purchase_date", "cost_price", "book_yield")},
                "cost_basis": cost, "unrealized_gain_loss": round(a["market_value"] - cost, 2), **a})
        out = pd.DataFrame(rows)[COLUMNS]
        daily_duration.append((out.effective_duration * out.market_value).sum() / out.market_value.sum())
        out.to_csv(dated_folder(folder_root, day) / f"Holdings. {cfg['name']}. {day:%m.%d.%y}.csv", index=False)
        if day in txns:
            pd.DataFrame(txns[day])[TXN_COLUMNS].to_csv(
                dated_folder(TRANSACTIONS / cfg["name"], day) / f"Transactions. {cfg['name']}. {day:%m.%d.%y}.csv",
                index=False)
    return len(book), sum(len(v) for v in txns.values()), float(np.mean(daily_duration))


# ---------- Long performance record (monthly) ----------
def build_performance(nprng, durations):
    """Hypothetical monthly returns. Simulated separately from the holdings, but driven by each
    strategy's actual average effective duration so returns and portfolio risk line up."""
    months = pd.date_range("2012-06-30", pd.Timestamp(END), freq="ME")
    dy = np.array([YEAR_CHANGE.get(m.year, 0.0) / 12 for m in months]) + nprng.normal(0, 0.06, len(months))
    level = np.array([YEAR_LEVEL.get(m.year, 3.8) for m in months])
    rows = []
    for pid, cfg in PORTFOLIOS.items():
        d = durations.get(pid, cfg["duration"])
        carry = (level + 0.05 * d) / 1200
        bench_noise = nprng.normal(0, 0.0004 + 0.0001 * d, len(months))
        bench = carry - d * dy / 100 + bench_noise
        port = carry + cfg["pickup"] / 1200 - 0.95 * d * dy / 100 + bench_noise \
            + nprng.normal(0, 0.0006, len(months))
        for i, m in enumerate(months):
            if m > pd.Timestamp(cfg["inception"]):
                rows.append({"portfolio_id": pid, "month_end": m.date(),
                             "portfolio_return": round(port[i], 6), "benchmark_return": round(bench[i], 6),
                             "benchmark_name": cfg["bench"]})
    return pd.DataFrame(rows)


def clear_generated(overwrite):
    """Never delete silently: refuse to touch existing data unless --overwrite is given, and even
    then remove only files this script generates (Holdings./Transactions. CSVs and the performance file)."""
    existing = [f for root, pattern in ((HOLDINGS, "Holdings. *.csv"), (TRANSACTIONS, "Transactions. *.csv"))
                for f in root.rglob(pattern)]
    if not existing:
        return
    if not overwrite:
        raise SystemExit(f"data/ already holds {len(existing)} holdings/transaction files. Nothing was changed.\n"
                         "To regenerate the sample data, run:  python app/generate_data.py --overwrite\n"
                         "(only the generated 'Holdings.' and 'Transactions.' files are replaced).")
    for f in existing:
        f.unlink()
    print(f"Removed {len(existing)} previously generated files.")


def main():
    import sys
    clear_generated("--overwrite" in sys.argv)
    days = [d.date() for d in business_days(START, END)]
    rng, nprng = random.Random(SEED), np.random.default_rng(SEED)
    path = market_path(days, nprng)
    namer = Namer(rng)
    durations = {}
    print(f"Simulating {len(days)} SIFMA business days, {days[0]:%m/%d/%y} to {days[-1]:%m/%d/%y}...")
    for pid, cfg in PORTFOLIOS.items():
        n, t, dur = simulate(pid, cfg, days, path, rng, namer)
        durations[pid] = dur
        print(f"  {cfg['name']:<22} {len(days)} daily holdings files, {t} transactions, {n} positions at the end, "
              f"avg effective duration {dur:.2f}")
    perf = build_performance(nprng, durations)
    perf.to_csv(DATA / "Performance History.csv", index=False)
    print(f"Saved data/holdings/<strategy>/YYYY/MM/Holdings. <strategy>. MM.DD.YY.csv")
    print(f"Saved data/transactions/<strategy>/YYYY/MM/Transactions. <strategy>. MM.DD.YY.csv")
    print(f"Saved data/Performance History.csv ({len(perf)} monthly returns)")


if __name__ == "__main__":
    main()
