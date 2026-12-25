"""The 2023 rule: RSI, KD and MACD must all agree on the same day."""

from .indicators import kd, macd_hist, rsi


def readings(prices, kd_type="close"):
    """RSI, D and the MACD histogram of every day.

    kd_type "close" is the KD of the 2023 notebook, "highlow" is the standard one.
    """
    close = prices["Close"]
    if kd_type == "close":
        _, d = kd(close, close, close, flat=0.0)
    elif kd_type == "highlow":
        _, d = kd(prices["High"], prices["Low"], close)
    else:
        raise ValueError(f"unknown kd_type: {kd_type}")
    # Equal gains and losses give an RSI of 50 plus rounding noise, which is not a signal.
    return rsi(close).round(2), d, macd_hist(close)


def signals(prices, kd_type="close"):
    """Buy and sell signals, known only after that day's close."""
    r, d, hist = readings(prices, kd_type)
    buy = (r > 50) & (d < 20) & (hist > 0)
    sell = (r < 50) & (d > 80) & (hist < 0)
    return buy, sell


def next_open(signal):
    """Move a signal to the next traded day, where it is filled at the open."""
    return signal.shift(1, fill_value=False)
