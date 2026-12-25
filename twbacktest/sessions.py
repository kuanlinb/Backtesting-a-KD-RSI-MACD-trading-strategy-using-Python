"""Exchange prices for the trading days that Yahoo does not have."""

import pickle

import pandas as pd

from .actions import day, get, number
from .data import BENCHMARK, DATA, END, OHLC, START

CACHE = DATA / "cache" / "twse.pkl"


def daily(code, months):
    """The traded days of a stock with the exchange's own prices.

    Months are downloaded one at a time and kept, so that a stopped run can go on later.
    """
    cache = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    for month in months:
        if (code, month) in cache:
            continue
        print(f"TWSE prices: {code} {month}", flush=True)
        date = month.replace("-", "") + "01"
        try:
            rows = get(f"afterTrading/STOCK_DAY?date={date}&stockNo={code}&response=json")
            if not rows or {f"{day(r[0]):%Y-%m}" for r in rows} != {month}:
                raise RuntimeError("the answer has no days of this month")
        except (OSError, ValueError, RuntimeError) as error:
            raise RuntimeError(
                f"No TWSE prices for {code} in {month}: {error}. The backtest needs every trading day, "
                f"so it stops here. Run it again later, the months so far are kept"
            ) from error
        cache[code, month] = rows
        CACHE.parent.mkdir(exist_ok=True)
        CACHE.write_bytes(pickle.dumps(cache))
    # A stock that did not trade on a day has "--" as its prices.
    rows = [r for month in months for r in cache[code, month] if r[3] != "--"]
    return pd.DataFrame([[number(x) for x in r[3:7]] for r in rows], columns=OHLC, dtype=float,
                        index=pd.DatetimeIndex([day(r[0]) for r in rows], name="Date"))


def missing_days(raw):
    """For every stock, the days it traded on the exchange but not in Yahoo's data.

    0050 traded on every trading day of the period, so its days are the calendar.
    """
    months = pd.period_range(START, END, freq="M")[:-1].astype(str)
    calendar = daily(BENCHMARK, months).index
    found = {}
    for code, df in raw.items():
        days = calendar.difference(df.index[df["Volume"] > 0])
        px = daily(code, sorted(set(days.strftime("%Y-%m"))))
        found[code] = px[px.index.isin(days)]
    return found
