"""One long-only, all-in engine used for the strategy and for buy and hold."""

from dataclasses import dataclass

import pandas as pd

FEE = 0.001425  # broker fee, on buys and on sells
TAX = 0.003  # securities transaction tax on stocks, on sells only


@dataclass
class Result:
    cash: float  # starting cash
    equity: pd.Series  # cash plus shares at the close
    held: pd.Series  # value of the shares alone at the close
    trades: pd.DataFrame


def simulate(open_, close, enter, exit_, cash=100_000.0, fee=FEE, tax=TAX):
    """`enter` and `exit_` mark the days whose open is traded.

    Shares can be fractional. A position still open on the last day is sold
    at the last close and marked forced.
    """
    start, shares = cash, 0.0
    equity, held, trades = [], [], []
    entry = None
    last = len(close) - 1
    rows = zip(close.index, open_, close, enter, exit_, strict=True)
    for i, (day, o, c, buy, sell) in enumerate(rows):
        if buy and shares == 0:
            entry = (day, cash)
            shares, cash = cash / (o * (1 + fee)), 0.0
        elif sell and shares > 0:
            cash, shares = shares * o * (1 - fee - tax), 0.0
            trades.append((entry[0], day, cash / entry[1] - 1, False))
        value = shares * c
        if i == last and shares > 0:
            # Held until the close, so it still counts as stocks, at what the sale brings in.
            value, shares = value * (1 - fee - tax), 0.0
            trades.append((entry[0], day, value / entry[1] - 1, True))
        held.append(value)
        equity.append(cash + value)
    return Result(
        start,
        pd.Series(equity, close.index, dtype=float),
        pd.Series(held, close.index, dtype=float),
        pd.DataFrame(trades, columns=["entry", "exit", "return", "forced"]),
    )


def buy_and_hold(open_, close, **kwargs):
    never = pd.Series(False, close.index)
    first_day = never.copy()
    first_day.iloc[0] = True
    return simulate(open_, close, first_day, never, **kwargs)


def combine(results):
    """Add up accounts that never move cash between each other.

    A stock that is halted keeps its last value until it trades again.
    """
    equity = pd.concat([r.equity for r in results], axis=1).sort_index().ffill()
    held = pd.concat([r.held for r in results], axis=1).sort_index().ffill()
    for i, r in enumerate(results):
        equity.isetitem(i, equity.iloc[:, i].fillna(r.cash))
    traded = [r.trades for r in results if len(r.trades)]
    return Result(
        sum(r.cash for r in results),
        equity.sum(axis=1),
        held.fillna(0).sum(axis=1),
        pd.concat(traded or [results[0].trades], ignore_index=True),
    )
