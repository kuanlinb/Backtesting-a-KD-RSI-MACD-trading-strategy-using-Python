"""Download Yahoo prices and repair the known errors for Taiwan stocks."""

import hashlib
import os
import pickle
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
START, END = "2013-01-01", "2023-01-01"
OHLC = ["Open", "High", "Low", "Close"]
BENCHMARK = "0050"
# Yahoo applies the 4-for-1 split of 0050 (June 2025) only from this day on.
SPLIT_0050 = pd.Timestamp("2014-01-02")
# The daily price limit went from 7% to 10% on this day.
LIMIT_10 = pd.Timestamp("2015-06-01")


def load_universe(path=DATA / "universe.csv"):
    return pd.read_csv(path, dtype=str)


def load_actions(path=DATA / "corporate_actions.csv"):
    return pd.read_csv(path, dtype={"code": str}, parse_dates=["day"])


def all_codes():
    """Every code the run needs: corrected list, 2023 list and 0050."""
    universe = load_universe()
    return sorted({*universe["code"], *universe["code_2023"], BENCHMARK})


def save(path, value):
    """Pickle to a temporary file and then replace the old one, so that a stopped run keeps it."""
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(pickle.dumps(value))
    os.replace(temporary, path)


def download(codes, start=START, end=END):
    import yfinance as yf

    raw = yf.download([f"{c}.TW" for c in codes], start=start, end=end, auto_adjust=False,
                      actions=True, group_by="ticker", progress=False, threads=2)
    raw = {c: raw[f"{c}.TW"].dropna(subset=OHLC) for c in codes}
    empty = [c for c, df in raw.items() if df.empty]
    if empty:
        raise RuntimeError(f"Yahoo returned no prices for {empty}, try again later")
    return raw


def clean(raw, code, actions, exchange):
    """Return the traded days with `Scale` and `Factor` columns.

    `exchange` has the exchange's prices for the months in which Yahoo lacks a day (see sessions.py).

    Close is Yahoo's price, adjusted for changes in the number of shares. Close * Scale is
    the price that was really traded and Close * Factor is the total-return price. Both
    come from corporate_actions.csv, so a later Yahoo price cannot change an earlier row.
    The factor covers cash and stock dividends, rights issues and capital reductions.
    Yahoo's dividends, splits and "Adj Close" are not used, because some of them are
    missing or have the wrong size.
    """
    # Yahoo repeats the last price with zero volume on halts and market holidays.
    raw = raw[raw["Volume"] > 0].copy()
    if code == "0050" and raw.index[0] < SPLIT_0050 <= raw.index[-1]:
        jump = raw.loc[raw.index >= SPLIT_0050, "Close"].iloc[0] / raw.loc[raw.index < SPLIT_0050, "Close"].iloc[-1]
        if jump < 0.5:  # do nothing if Yahoo has fixed the series
            raw.loc[raw.index < SPLIT_0050, OHLC] /= 4

    # The scale is constant between two actions. `ratio` is the fall in value of a share on the ex day.
    table = actions[actions["code"] == code]
    missing = exchange.loc[exchange.index.difference(raw.index), OHLC]
    px = pd.concat([raw[OHLC], missing]).sort_index()
    if table.empty or table["day"].iloc[-1] <= px.index[-1]:
        raise ValueError(f"{code}: corporate_actions.csv has no last close for this period")
    px["Scale"] = table["scale"].to_numpy()[table["day"].searchsorted(px.index, side="right")]
    added = px.index.isin(missing.index)
    px.loc[added, OHLC] = px.loc[added, OHLC].div(px.loc[added, "Scale"], axis=0)
    ratio, gaps = pd.Series(1.0, px.index), []
    for a in table.itertuples():
        i = px.index.searchsorted(a.day)
        if i > 0:
            gap = px["Close"].iloc[i - 1] * px["Scale"].iloc[i - 1] / a.close_before
            gaps.append((a.day, gap, not added[i - 1]))
        if 0 < i < len(px):
            ratio.iloc[i] *= a.reference / a.close_before
    if not added.all():
        both = raw.index.intersection(exchange.index)
        start = (px["Close"] * px["Scale"] / exchange["Close"]).loc[both]
        start = start[both.to_period("M") == both.to_period("M").min()]
        gaps = pd.DataFrame(gaps, columns=["day", "gap", "yahoo"]).astype({"yahoo": bool})
        moved = rescaled(gaps.loc[gaps["yahoo"], "gap"], start)
        px.loc[~added, OHLC] /= moved
        gaps.loc[gaps["yahoo"], "gap"] /= moved
        check_scale(code, gaps)
    later = ratio[::-1].cumprod()[::-1].shift(-1, fill_value=1.0)
    px["Factor"] = px["Scale"] * later
    check_moves(px, code)
    return px


def rescaled(gaps, start):
    """The number by which Yahoo has multiplied a whole series since the scales were measured, or 1.

    Yahoo does this after a new stock dividend. The first month with exchange prices (`start`) and
    both halves of the closes in the table have to agree on it, so that a change in a part of the
    series does not move the rest.
    """
    half = len(gaps) // 2
    parts = pd.Series([start.median(), gaps.iloc[:half].median(), gaps.iloc[half:].median()])
    agree = parts.max(skipna=False) - parts.min(skipna=False) <= 0.0001
    return gaps.median() if agree and abs(gaps.median() - 1) > 0.0001 else 1.0


def check_scale(code, gaps):
    """Stop if the closes before the actions are not the exchange's closes in the table.

    `gap` is the close times the scale, divided by the exchange's close. A few single closes
    in Yahoo are slightly wrong, but the median of Yahoo's (`yahoo` is False for the days added
    from the exchange) shows whether many are.
    """
    yahoo = gaps.loc[gaps["yahoo"], "gap"]
    if yahoo.empty:
        raise ValueError(f"{code}: Yahoo has none of the closes that its scale is checked against")
    if not abs(yahoo.median() - 1) <= 0.0001:
        raise ValueError(
            f"{code}: Yahoo's closes times the scale are {yahoo.median():.6f} times the exchange's closes "
            f"(median of {len(yahoo)}), and not by the same number in the whole period"
        )
    for row in gaps.itertuples():
        if not abs(row.gap - 1) <= 0.005:
            raise ValueError(f"{code}: the close times the scale is {row.gap:.4f} times the exchange's close "
                             f"before {row.day.date()}")


def check_moves(px, code):
    """Stop on any daily move that the price limit of the exchange does not allow."""
    move = (px["Close"] * px["Factor"]).pct_change()
    limit = pd.Series(0.07, px.index).where(px.index < LIMIT_10, 0.10)
    bad = move[move.abs() > limit + 0.005]
    if len(bad):
        days = ", ".join(f"{d.date()} {m:+.1%}" for d, m in bad.items())
        raise ValueError(f"{code}: daily move beyond the price limit: {days}")


def checksum(frames):
    """SHA-256 of the cleaned prices, rounded so that float noise does not matter."""
    h = hashlib.sha256()
    for code in sorted(frames):
        h.update(code.encode())
        h.update(frames[code].to_csv(float_format="%.4f", lineterminator="\n").encode())
    return h.hexdigest()
