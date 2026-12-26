import numpy as np
import pandas as pd
import pytest

from twbacktest import strategy


@pytest.mark.parametrize("side, d, hist", [(0, 10.0, 1.0), (1, 90.0, -1.0)], ids=["buy", "sell"])
def test_rsi_of_exactly_50_gives_no_signal(monkeypatch, side, d, hist):
    # Let KD and MACD agree with one side, so that only RSI decides.
    n = 7
    monkeypatch.setattr(strategy, "macd_hist", lambda close, *_: pd.Series(hist, close.index))
    monkeypatch.setattr(strategy, "kd", lambda h, low, close, days, flat: (None, pd.Series(d, close.index)))
    rng = np.random.default_rng(0)
    for _ in range(200):
        # The same total rise and fall, with the float32 noise of Yahoo's prices.
        steps = rng.permutation([0.1, 0.2, 0.3, -0.1, -0.2, -0.3])
        close = 174.3 + np.concatenate([[0], steps.cumsum()])
        prices = pd.DataFrame({"Close": close.astype("float32").astype(float)}, pd.RangeIndex(n))
        assert not strategy.signals(prices)[side].iloc[-1]


def test_flat_prices_lower_only_the_2023_kd():
    # After 30 days at one price the 2023 KD is near 0, and the standard KD is still 50.
    close = pd.Series([10.0] * 30 + [11.0])
    prices = pd.DataFrame({"High": close, "Low": close, "Close": close})
    assert strategy.signals(prices, "close")[0].iloc[-1]
    assert not strategy.signals(prices, "highlow")[0].iloc[-1]
