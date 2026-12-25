"""Check the results in two independent ways.

python verify.py                       repeat every return in plain pandas
python verify.py --twse 0050 2409 ...  compare daily prices with the exchange (slow)
"""

import argparse
import pickle

import numpy as np
import pandas as pd

from run import PERIODS, RESULTS, ROOT, load_prices
from twbacktest.actions import day, get, number
from twbacktest.data import load_universe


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


def check_twse(frames, codes):
    """Compare ten years of open and close with the daily prices of the exchange."""
    cache = ROOT / "data" / "cache" / "twse.pkl"
    months = pickle.loads(cache.read_bytes()) if cache.exists() else {}
    rows = []
    for code in codes:
        for month in pd.period_range("2013-01", "2022-12", freq="M"):
            if (code, str(month)) not in months:
                path = f"afterTrading/STOCK_DAY?date={month.strftime('%Y%m')}01&stockNo={code}&response=json"
                months[code, str(month)] = get(path)
                cache.write_bytes(pickle.dumps(months))
        table = [r for (c, _), data in months.items() if c == code for r in data if r[3] != "--"]
        official = pd.DataFrame(
            {"Open": [number(r[3]) for r in table], "Close": [number(r[6]) for r in table]},
            index=[day(r[0]) for r in table],
        ).sort_index()
        ours = frames[code][["Open", "Close"]].mul(frames[code]["Scale"], axis=0)
        both = official.index.intersection(ours.index)
        gap = (ours.loc[both] / official.loc[both] - 1).abs()
        rows.append((code, len(both), len(official) - len(both), len(ours) - len(both),
                     gap["Close"].max(), gap["Open"].max(), int((gap["Open"] > 0.001).sum())))
    return pd.DataFrame(rows, columns=["code", "days_compared", "missing_in_yahoo", "extra_in_yahoo",
                                       "largest_close_gap", "largest_open_gap", "opens_off_by_0.1%"])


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
