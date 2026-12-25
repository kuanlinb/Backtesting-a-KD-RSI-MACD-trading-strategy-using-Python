"""RSI, KD and MACD with the same parameters as the 2023 notebook."""

import numpy as np
import pandas as pd


def rsi(close, period=6):
    """RSI from simple moving averages of the daily gains and losses."""
    change = close.diff()
    gain = change.clip(lower=0).rolling(period, min_periods=1).mean()
    loss = (-change).clip(lower=0).rolling(period, min_periods=1).mean()
    return 100 * gain / (gain + loss)


def kd(high, low, close, period=9, flat=50.0):
    """KD with 1/3 smoothing, both lines starting at 50.

    `flat` is the RSV used when the high and low of the window are equal.
    The 2023 notebook is kd(close, close, close, flat=0).
    """
    top = high.rolling(period, min_periods=1).max()
    bottom = low.rolling(period, min_periods=1).min()
    rsv = (100 * (close - bottom) / (top - bottom)).fillna(flat).to_numpy()
    k = np.full(len(close), 50.0)
    d = np.full(len(close), 50.0)
    for i in range(1, len(close)):
        k[i] = k[i - 1] * 2 / 3 + rsv[i] / 3
        d[i] = d[i - 1] * 2 / 3 + k[i] / 3
    return pd.Series(k, close.index), pd.Series(d, close.index)


def macd_hist(close, signal=9, fast=12, slow=26):
    """MACD histogram: (fast EMA - slow EMA) minus its own signal EMA."""
    dif = close.ewm(span=fast, adjust=False).mean() - close.ewm(span=slow, adjust=False).mean()
    return dif - dif.ewm(span=signal, adjust=False).mean()
