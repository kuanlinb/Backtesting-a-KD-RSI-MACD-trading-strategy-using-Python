"""Check the results in two independent ways.

python verify.py                       repeat every return in plain pandas
python verify.py --twse 0050 2409 ...  compare prices and returns with the exchange (slow)
"""

import argparse
import pickle

import numpy as np
import pandas as pd

from run import PERIODS, RESULTS, ROOT, load_prices
from twbacktest.actions import day, get, number
from twbacktest.data import load_actions, load_universe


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


def official_prices(months, code, ours, actions):
    """Exchange prices in the same form as the cleaned Yahoo prices."""
    table = [r for (c, _), data in months.items() if c == code for r in data if r[3] != "--"]
    px = pd.DataFrame([[number(x) for x in r[3:7]] for r in table],
                      columns=["Open", "High", "Low", "Close"], index=[day(r[0]) for r in table]).sort_index()
    # The factor comes from the reference prices alone.
    ratio = pd.Series(1.0, px.index)
    for a in actions[actions["code"] == code].itertuples():
        i = px.index.searchsorted(a.day)
        if 0 < i < len(px):
            ratio.iloc[i] *= a.reference / a.close_before
    later = ratio[::-1].cumprod()[::-1].shift(-1, fill_value=1.0)
    # Signals need prices without jumps from share changes, so use Yahoo's scale for those.
    scale = ours["Scale"].reindex(px.index)
    if not np.allclose(scale.ffill(), scale.bfill(), rtol=1e-3):
        raise ValueError(f"{code}: Yahoo has no price right next to a share change")
    px = px.div(scale.ffill(), axis=0)
    return px.assign(Scale=scale.ffill(), Factor=scale.ffill() * later)


def check_twse(frames, codes):
    """Compare ten years of prices, and the returns from them, with exchange data."""
    cache = ROOT / "data" / "cache" / "twse.pkl"
    months = pickle.loads(cache.read_bytes()) if cache.exists() else {}
    actions = load_actions()
    rows = []
    for code in codes:
        for month in pd.period_range("2013-01", "2022-12", freq="M").astype(str):
            if (code, month) not in months:
                date = month.replace("-", "") + "01"
                months[code, month] = get(f"afterTrading/STOCK_DAY?date={date}&stockNo={code}&response=json")
                cache.write_bytes(pickle.dumps(months))
        ours = frames[code]
        official = official_prices(months, code, ours, actions)
        both = official.index.intersection(ours.index)
        gap = (ours.loc[both] / official.loc[both] - 1).abs()
        row = {
            "code": code,
            "days_compared": len(both),
            "missing_in_yahoo": len(official) - len(both),
            "extra_in_yahoo": len(ours) - len(both),
            "largest_close_gap": gap["Close"].max(),
            "largest_open_gap": gap["Open"].max(),
        }
        for kd_type in ("close", "highlow"):
            row[f"strategy_{kd_type}_yahoo"] = recompute(ours, kd_type)[0].iloc[-1] - 1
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
