"""Check the results in two independent ways.

python verify.py                       repeat every return in plain pandas
python verify.py --twse 0050 2409 ...  compare prices and returns with the exchange (slow)
"""

import argparse
import pickle

import numpy as np
import pandas as pd

from run import CACHE, PERIODS, RESULTS, load_prices
from twbacktest.data import END, START, load_actions, load_universe
from twbacktest.sessions import daily, missing_days


def recompute(px, kd_type, first=None, last=None):
    """Growth of 1 in the strategy, without the engine or the indicator module.

    Returns the daily growth and the number of round trips.
    """
    close = px["Close"]
    high, low = (close, close) if kd_type == "close" else (px["High"], px["Low"])
    up, down = close.diff().clip(lower=0), -close.diff().clip(upper=0)
    gain, loss = up.rolling(6, min_periods=1).sum(), down.rolling(6, min_periods=1).sum()

    strength = (100 * gain / (gain + loss) - 50).where(lambda x: x.abs() > 0.005, 0)

    top, bottom = high.rolling(9, min_periods=1).max(), low.rolling(9, min_periods=1).min()
    rsv = ((close - bottom) / (top - bottom) * 100).fillna(0 if kd_type == "close" else 50)
    rsv.iloc[0] = 50
    smooth = {"alpha": 1 / 3, "adjust": False}
    d = rsv.ewm(**smooth).mean().ewm(**smooth).mean()

    dif = close.ewm(alpha=2 / 13, adjust=False).mean() - close.ewm(alpha=2 / 27, adjust=False).mean()
    hist = dif - dif.ewm(alpha=0.2, adjust=False).mean()

    # 1 after a buy signal, 0 after a sell signal, held from the next open.
    target = pd.Series(np.nan, px.index)
    target[(strength > 0) & (d < 20) & (hist > 0)] = 1
    target[(strength < 0) & (d > 80) & (hist < 0)] = 0
    target = target.shift().loc[first:last].ffill().fillna(0)

    px = px.loc[first:last]
    open_, close = px["Open"] * px["Factor"], px["Close"] * px["Factor"]
    before = target.shift(fill_value=0)
    bought, sold = (target == 1) & (before == 0), (target == 0) & (before == 1)
    growth = pd.Series(1.0, px.index)
    growth[(target == 1) & (before == 1)] = close / close.shift()
    growth[bought] = close / open_ / 1.001425
    growth[sold] = open_ / close.shift() * (1 - 0.004425)
    if target.iloc[-1] == 1:
        growth.iloc[-1] *= 1 - 0.004425
    return growth.cumprod(), int(bought.sum())


def check_summary(frames):
    """Compare summary.csv with the second calculation."""
    codes = load_universe()["code"]
    published = pd.read_csv(RESULTS / "summary.csv").set_index(["period", "portfolio"])
    rows = []
    for period, (first, last) in PERIODS.items():
        returns = {}
        for name, kd_type in (("Strategy, close-only KD (2023)", "close"), ("Strategy, high/low KD", "highlow")):
            returns[name] = np.mean([recompute(frames[c], kd_type, first, last)[0].iloc[-1] for c in codes])
        for name, held in (("Buy and hold, 15 stocks", codes), ("Buy and hold, 0050", ["0050"])):
            growth = []
            for c in held:
                px = frames[c].loc[first:last]
                start, end = px.iloc[0], px.iloc[-1]
                growth.append(end["Close"] * end["Factor"] * 0.995575 / (start["Open"] * start["Factor"] * 1.001425))
            returns[name] = np.mean(growth)
        for name, growth in returns.items():
            engine = published.loc[(period, name), "total_return"]
            rows.append((period, name, engine, growth - 1, abs(engine - growth + 1) < 1e-4))
    return pd.DataFrame(rows, columns=["period", "portfolio", "engine", "second_calculation", "agree"])


def official_prices(code, table):
    """Exchange prices in the same form as the cleaned Yahoo prices."""
    px = daily(code, pd.period_range(START, END, freq="M")[:-1].astype(str)).sort_index()
    ratio = pd.Series(1.0, px.index)
    for a in table.itertuples():
        i = px.index.searchsorted(a.day)
        if 0 < i < len(px):
            ratio.iloc[i] *= a.reference / a.close_before
    later = ratio[::-1].cumprod()[::-1].shift(-1, fill_value=1.0)
    # Signals need prices without jumps from share changes.
    scale = table["scale"].to_numpy()[table["day"].searchsorted(px.index, side="right")]
    return px.div(scale, axis=0).assign(Scale=scale, Factor=scale * later)


def check_twse(frames, codes):
    """Compare ten years of prices, and the returns from them, with exchange data."""
    _, raw = pickle.loads(CACHE.read_bytes())
    missing = missing_days(raw)
    actions = load_actions()
    rows = []
    for code in codes:
        ours, table = frames[code], actions[actions["code"] == code]
        official = official_prices(code, table)
        # The added days have the exchange's prices already, so only Yahoo's own days are compared.
        both = official.index.intersection(ours.index.difference(missing[code].index))
        gap = ours.loc[both] / official.loc[both] - 1
        # The scale of an interval is right if most days in it agree.
        interval = table["day"].searchsorted(both, side="right")
        row = {
            "code": code,
            "days_compared": len(both),
            "added_from_twse": len(missing[code]),
            "still_missing": len(official.index.difference(ours.index)),
            "extra_in_yahoo": len(ours.index.difference(official.index)),
            "largest_close_gap": gap["Close"].abs().max(),
            "largest_open_gap": gap["Open"].abs().max(),
            "largest_scale_gap": gap["Close"].groupby(interval).median().abs().max(),
        }
        for kd_type in ("close", "highlow"):
            row[f"strategy_{kd_type}"] = recompute(ours, kd_type)[0].iloc[-1] - 1
            row[f"strategy_{kd_type}_twse"] = recompute(official, kd_type)[0].iloc[-1] - 1
        rows.append(row)
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--twse", nargs="+", metavar="CODE")
    args = parser.parse_args()
    _, frames = load_prices()
    if args.twse:
        table, name = check_twse(frames, args.twse), "check_twse"
    else:
        table, name = check_summary(frames), "check_engine"
    table.to_csv(RESULTS / f"{name}.csv", index=False, float_format="%.5f", lineterminator="\n")
    print(table.to_string(index=False))
    if "agree" in table and not table["agree"].all():
        raise SystemExit("the two calculations differ")


if __name__ == "__main__":
    main()
