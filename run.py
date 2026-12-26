"""Download prices, run every backtest and write results/."""

import argparse
import itertools
import json
import pickle
import platform
from datetime import date
from importlib.metadata import version
from pathlib import Path

import pandas as pd

from twbacktest import data, engine, metrics, sessions
from twbacktest.chart import draw
from twbacktest.strategy import next_open, readings, signals

ROOT = Path(__file__).parent
CACHE = ROOT / "data" / "cache" / "yahoo.pkl"
RESULTS = ROOT / "results"
PERIODS = {
    "2013-2022": ("2013", "2022"),
    "2013-2017": ("2013", "2017"),
    "2018-2022": ("2018", "2022"),
}
KD_NAMES = {"close": "Strategy, close-only KD (2023)", "highlow": "Strategy, high/low KD"}


def load_prices(refresh=False):
    """Yahoo prices plus the trading days it lacks, from the local cache or from the network."""
    if refresh or not CACHE.exists():
        raw = data.download(data.all_codes())
        data.save(CACHE, (date.today().isoformat(), raw))
    downloaded, raw = pickle.loads(CACHE.read_bytes())
    actions, exchange = data.load_actions(), sessions.months_with_gaps(raw)
    return downloaded, {c: data.clean(df, c, actions, exchange[c]) for c, df in raw.items()}


def strategy(frames, codes, kd_type, period="2013-2022", fill="open", tax=engine.TAX):
    """The strategy with the same starting cash in every stock."""
    first, last = PERIODS[period]
    accounts = []
    for code in codes:
        px = frames[code]
        close = px["Close"] * px["Factor"]
        # Filling "at the open" of the last close is the same as filling at the signal's close.
        open_ = px["Open"] * px["Factor"] if fill == "open" else close.shift().bfill()
        buy, sell = signals(px, kd_type)
        parts = [s.loc[first:last] for s in (open_, close, next_open(buy), next_open(sell))]
        accounts.append(engine.simulate(*parts, tax=tax))
    return accounts


def hold(frames, codes, period="2013-2022", tax=engine.TAX):
    first, last = PERIODS[period]
    accounts = []
    for code in codes:
        px = frames[code].loc[first:last]
        factor = px["Factor"]
        accounts.append(engine.buy_and_hold(px["Open"] * factor, px["Close"] * factor, tax=tax))
    return accounts


def total(account):
    return account.equity.iloc[-1] / account.cash - 1


def summary_table(frames, codes):
    rows, curves = [], {}

    def add(period, name, returns, share, trades=None):
        row = {"period": period, "portfolio": name, **metrics.summary(returns), "exposure": share}
        if trades is not None:
            row |= {"round_trips": len(trades), "forced_closes": int(trades["forced"].sum())}
        rows.append(row)
        if period == "2013-2022":
            curves[name] = (1 + returns).cumprod()

    for period in PERIODS:
        market = engine.combine(hold(frames, codes, period))
        etf = engine.combine(hold(frames, [data.BENCHMARK], period))
        market_returns = metrics.daily_returns(market)
        for kd_type, name in KD_NAMES.items():
            result = engine.combine(strategy(frames, codes, kd_type, period))
            share = metrics.exposure(result)
            add(period, name, metrics.daily_returns(result), share, result.trades)
            # Hold the same stocks with the strategy's average share in stocks every day. This looks
            # back: the average is known only at the end. Rebalancing costs nothing here.
            add(period, f"Buy and hold at the exposure of: {name}", market_returns * share, share)
        add(period, "Buy and hold, 15 stocks", market_returns, metrics.exposure(market), market.trades)
        add(period, "Buy and hold, 0050", metrics.daily_returns(etf), metrics.exposure(etf), etf.trades)
    table = pd.DataFrame(rows).astype({"round_trips": "Int64", "forced_closes": "Int64"})
    return table, pd.DataFrame(curves)


def stock_tables(frames, universe):
    """Full-period result of every stock, and the list of all trades."""
    codes = universe["code"]
    held = hold(frames, codes)
    table = universe[["code", "name"]].assign(buy_and_hold=[total(a) for a in held])
    trades = []
    for kd_type in KD_NAMES:
        accounts = strategy(frames, codes, kd_type)
        table[f"strategy_{kd_type}"] = [total(a) for a in accounts]
        table[f"days_held_{kd_type}"] = [(a.held > 0).mean() for a in accounts]
        table[f"round_trips_{kd_type}"] = [len(a.trades) for a in accounts]
        trades += [a.trades.assign(kd=kd_type, code=c) for c, a in zip(codes, accounts, strict=True)]
    trades = pd.concat([t for t in trades if len(t)] or trades[:1], ignore_index=True)
    return table, trades[["kd", "code", "entry", "exit", "return", "forced"]]


def signals_table(frames, codes):
    """How often the conditions of a buy signal are true on the same day."""
    rows = []
    for kd_type in KD_NAMES:
        counts = pd.DataFrame(0, codes, ["stock_days", "rsi_and_d", "buy_signals", "buys_at_9_day_high"])
        for code in codes:
            r, d, _ = readings(frames[code], kd_type)
            buy, _ = signals(frames[code], kd_type)
            close = frames[code]["Close"]
            highest = close == close.rolling(9, min_periods=1).max()
            counts.loc[code] = [len(d), ((r > 50) & (d < 20)).sum(), buy.sum(), (buy & highest).sum()]
        rows.append({"kd": kd_type, **counts.sum()})
    return pd.DataFrame(rows)


def corrections_table(frames, universe):
    """Put one 2023 mistake at a time back into the corrected backtest."""
    codes = list(universe["code"])
    old_codes = list(universe["code_2023"])  # 2337 is in the list twice, as in 2023
    # No dividends, but also no rights issues and no cash refunds of capital reductions.
    price_only = {c: px.assign(Factor=1.0) for c, px in frames.items()}
    cases = {
        "Corrected": (frames, codes, "close", {}),
        "With the wrong 2023 codes": (frames, old_codes, "close", {}),
        "Filled at the close of the signal day": (frames, codes, "close", {"fill": "close"}),
        "Yahoo's split-adjusted prices only": (price_only, codes, "close", {}),
        "Without the 0.3% sell tax": (frames, codes, "close", {"tax": 0.0}),
        "With standard high/low KD": (frames, codes, "highlow", {}),
    }
    rows = []
    for name, (prices, used, kd_type, options) in cases.items():
        ours = strategy(prices, used, kd_type, **options)
        market = hold(prices, used, tax=options.get("tax", engine.TAX))
        rows.append({
            "case": name,
            "strategy": total(engine.combine(ours)),
            "buy_and_hold": total(engine.combine(market)),
            "stocks": len(used),
            "stocks_beating_hold": sum(total(a) > total(b) for a, b in zip(ours, market, strict=True)),
            "round_trips": sum(len(a.trades) for a in ours),
        })
    return pd.DataFrame(rows)


def sensitivity_table(frames, codes):
    """Total return in every period with other parameters. Nothing is chosen from it."""
    rows = []
    for kd_type, rsi_days, kd_days, low, macd in itertools.product(
            KD_NAMES, (6, 9, 14), (5, 9, 14), (20, 25, 30), ((12, 26, 9), (6, 13, 5), (24, 52, 18))):
        returns = pd.DataFrame(0.0, codes, list(PERIODS))
        for code in codes:
            px = frames[code]
            buy, sell = signals(px, kd_type, low, rsi_days=rsi_days, kd_days=kd_days, macd=macd)
            prices = px["Open"] * px["Factor"], px["Close"] * px["Factor"], next_open(buy), next_open(sell)
            for period, (first, last) in PERIODS.items():
                returns.loc[code, period] = total(engine.simulate(*(s.loc[first:last] for s in prices)))
        rows.append({"kd": kd_type, "rsi_days": rsi_days, "kd_days": kd_days, "low": low, "high": 100 - low,
                     **dict(zip(("macd_fast", "macd_slow", "macd_signal"), macd, strict=True)), **returns.mean()})
    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh", action="store_true", help="download the prices again")
    downloaded, frames = load_prices(parser.parse_args().refresh)
    universe = data.load_universe()
    RESULTS.mkdir(exist_ok=True)

    summary, curves = summary_table(frames, list(universe["code"]))
    stocks, trades = stock_tables(frames, universe)
    month_end = curves.groupby(curves.index.to_period("M")).tail(1)
    for name, table, index in (
        ("summary", summary, False),
        ("per_stock", stocks, False),
        ("trades", trades, False),
        ("signals", signals_table(frames, list(universe["code"])), False),
        ("corrections", corrections_table(frames, universe), False),
        ("sensitivity", sensitivity_table(frames, list(universe["code"])), False),
        ("equity_monthly", month_end, True),
    ):
        table.to_csv(RESULTS / f"{name}.csv", index=index, float_format="%.4f", lineterminator="\n")

    info = {
        "prices_downloaded": downloaded,
        "clean_prices_sha256": data.checksum(frames),
        "python": platform.python_version(),
        **{p: version(p) for p in ("numpy", "pandas", "matplotlib", "yfinance")},
    }
    (RESULTS / "run_info.json").write_text(json.dumps(info, indent=2) + "\n", newline="\n")

    draw(curves, RESULTS / "equity.png")
    print(summary.drop(columns="forced_closes").round(3).to_string(index=False))


if __name__ == "__main__":
    main()
