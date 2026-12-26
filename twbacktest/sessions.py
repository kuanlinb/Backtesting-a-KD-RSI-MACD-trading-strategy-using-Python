"""Exchange prices for the trading days that Yahoo does not have."""

import pickle

import pandas as pd

from .actions import day, get, number
from .data import DATA, OHLC, save

CACHE = DATA / "cache" / "twse.pkl"
# First and last day without trading before a capital reduction. TWSE gives no rows for these days.
SUSPENDED = {
    "2317": ("2018-10-18", "2018-10-25"),
    "2337": ("2017-08-15", "2017-08-25"),
    "2409": ("2022-09-29", "2022-10-07"),
    "3481": ("2022-09-29", "2022-10-07"),
}


def load_calendar(path=DATA / "trading_days.csv"):
    """Every trading day of the exchange from 2013 to 2022, Saturday sessions included."""
    return pd.DatetimeIndex(pd.read_csv(path, parse_dates=["day"])["day"])


def wrong_days(rows, expected):
    """Say how the days of an answer differ from the expected trading days, or return ""."""
    days = pd.DatetimeIndex([day(r[0]) for r in rows])
    problems = [
        f"{verb} {', '.join(found.strftime('%Y-%m-%d'))}"
        for verb, found in (("lacks", expected.difference(days)), ("has the unexpected", days.difference(expected)),
                            ("repeats", days[days.duplicated()]))
        if len(found)
    ]
    return " and ".join(problems)


def daily(code, months):
    """The traded days of a stock with the exchange's own prices.

    Months are downloaded one at a time and kept, so that a stopped run can go on later.
    """
    cache = pickle.loads(CACHE.read_bytes()) if CACHE.exists() else {}
    calendar = load_calendar()
    if code in SUSPENDED:
        first, last = SUSPENDED[code]
        calendar = calendar[(calendar < first) | (calendar > last)]
    calendar = calendar.groupby(calendar.strftime("%Y-%m"))
    for month in months:
        if (code, month) in cache and not wrong_days(cache[code, month], calendar[month]):
            continue
        print(f"TWSE prices: {code} {month}", flush=True)
        date = month.replace("-", "") + "01"
        try:
            rows = get(f"afterTrading/STOCK_DAY?date={date}&stockNo={code}&response=json")
            if wrong := wrong_days(rows, calendar[month]):
                raise RuntimeError(f"the answer {wrong}")
        except (OSError, ValueError, RuntimeError) as error:
            raise RuntimeError(
                f"No TWSE prices for {code} in {month}: {error}. The backtest needs every trading day, "
                f"so it stops here. Run it again later, the months so far are kept"
            ) from error
        cache[code, month] = rows
        save(CACHE, cache)
    # A stock that did not trade on a day has "--" as its prices.
    rows = [r for month in months for r in cache[code, month] if r[3] != "--"]
    return pd.DataFrame([[number(x) for x in r[3:7]] for r in rows], columns=OHLC, dtype=float,
                        index=pd.DatetimeIndex([day(r[0]) for r in rows], name="Date"))


def months_with_gaps(raw):
    """For every stock, the exchange's prices for the months in which Yahoo lacks a trading day."""
    calendar, found = load_calendar(), {}
    for code, df in raw.items():
        days = calendar.difference(df.index[df["Volume"] > 0])
        found[code] = daily(code, sorted(set(days.strftime("%Y-%m"))))
    return found


def missing_days(raw):
    """For every stock, the days it traded on the exchange but not in Yahoo's data."""
    return {code: px[~px.index.isin(raw[code].index[raw[code]["Volume"] > 0])]
            for code, px in months_with_gaps(raw).items()}
